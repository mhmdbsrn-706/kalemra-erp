"""Ayrı bir test veritabanında iş kurallarını doğrular: python -m unittest discover tests"""
import os
import shutil
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

os.environ["KALEMRA_DB"] = "ERP_KALEMRA_TEST"
from kalemra import db, ebelge, services as sv  # noqa: E402


def sil_yedek(yol):
    """Test yedeğini siler; dosya SQL Server hizmetine aitse sunucuya sildirir."""
    try:
        os.remove(yol)
    except OSError:
        try:
            db._connect("master", autocommit=True).execute("EXEC master.sys.xp_delete_files ?", yol)
        except Exception:
            pass


class ServisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        assert sv.login("admin", "admin")

    @classmethod
    def tearDownClass(cls):
        db.drop_database()

    def stok(self, kod):
        return db.one("SELECT * FROM v_stok WHERE kod = ?", kod)

    def test_satis_faturasi_stok_ve_cariyi_isler(self):
        s = self.stok("STK-00289")
        cari = db.one("SELECT * FROM v_cari WHERE kod = 'M-10024'")
        no = sv.yeni_no("FT")
        h = {"tip": "S", "no": no, "cari_id": cari["id"], "tarih": date.today(), "depo_id": 1}
        satir = [{"stok_id": s["id"], "miktar": 10, "birim_fiyat": 180, "isk": 10, "kdv_oran": 20}]
        sv.fatura_kaydet(h, satir)
        sv.fatura_kaydet(h, satir)  # tekrar kayıt hareketleri çiftlememeli
        f = db.one("SELECT * FROM fatura WHERE no = ?", no)
        self.assertEqual(f["ara_toplam"], Decimal("1800.00"))
        self.assertEqual(f["iskonto"], Decimal("180.00"))
        self.assertEqual(f["genel_toplam"], Decimal("1944.00"))  # 1620 + %20 KDV
        self.assertEqual(self.stok("STK-00289")["miktar"], s["miktar"] - 10)
        self.assertEqual(db.one("SELECT bakiye FROM v_cari WHERE id = ?", cari["id"])["bakiye"],
                         cari["bakiye"] + Decimal("1944.00"))

    def test_tahsilat_cari_bakiyeyi_dusurur(self):
        cari = db.one("SELECT * FROM v_cari WHERE kod = 'M-10089'")
        sv.finans_fis("Tahsilat", "K", 1, 1000, date.today(), cari["id"])
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", cari["id"]), cari["bakiye"] - 1000)

    def test_gecersiz_fatura_reddedilir(self):
        with self.assertRaises(ValueError):
            sv.fatura_kaydet({"tip": "S", "no": "FT-X", "cari_id": 1, "tarih": date.today(), "depo_id": 1}, [])

    def test_yetkisiz_kullanici_fatura_kesemez(self):
        admin = sv.kullanici
        try:
            self.assertTrue(sv.login("ali", "123456"))  # Depo rolü: satış yetkisi yok
            with self.assertRaises(PermissionError):
                sv.fatura_kaydet({"tip": "S", "no": "FT-Y", "cari_id": 1, "tarih": date.today(), "depo_id": 1},
                                 [{"stok_id": 1, "miktar": 1, "birim_fiyat": 1}])
        finally:
            sv.kullanici = admin

    def test_kurumsal_giris_bagli_windows_hesabiyla_sifresiz_acilir(self):
        admin = sv.kullanici
        ayse = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'ayse'")
        mehmet = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'mehmet'")
        hesap = sv.windows_hesabi()
        self.assertIn("\\", hesap)
        self.addCleanup(lambda: db.save("kullanici", {"windows_hesap": None, "aktif": True}, ayse))
        try:
            self.assertIsNone(sv.windows_login())  # hiçbir kullanıcıya bağlı değil
            with self.assertRaises(ValueError):
                sv.windows_bagla(ayse, "ayse")  # ALAN\\ kısmı yok
            sv.windows_bagla(ayse, hesap.lower())
            with self.assertRaises(ValueError):
                sv.windows_bagla(mehmet, hesap)  # aynı hesap iki kullanıcıya bağlanamaz
            self.assertEqual(sv.windows_login()["kullanici_adi"], "ayse")
            db.save("kullanici", {"aktif": False}, ayse)
            self.assertIsNone(sv.windows_login())  # pasif kullanıcı giremez
        finally:
            sv.kullanici = admin

    def test_ilk_giriste_sifre_degismeli(self):
        admin = sv.kullanici
        try:
            u = sv.login("ayse", "123456")
            self.assertTrue(u["sifre_degismeli"])  # yeni kullanıcı varsayılan olarak işaretli
            with self.assertRaises(ValueError):
                sv.sifre_degistir("123456", "123456")  # aynı şifre kabul edilmez
            sv.sifre_degistir("123456", "yeni-sifre1")
            self.assertFalse(sv.login("ayse", "yeni-sifre1")["sifre_degismeli"])
        finally:
            sv.kullanici = admin

    def test_admin_sifre_sifirlar_ve_degisiklik_zorunlu_olur(self):
        admin = sv.kullanici
        uid = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'mehmet'")
        try:
            with self.assertRaises(ValueError):
                sv.sifre_sifirla(uid, "12345678")  # harf şart
            with self.assertRaises(ValueError):
                sv.sifre_sifirla(uid, "gecici1")  # en az 8 karakter
            sv.sifre_sifirla(uid, "gecici12")
            u = sv.login("mehmet", "gecici12")
            self.assertTrue(u["sifre_degismeli"])
            with self.assertRaises(PermissionError):  # Muhasebe rolü başkasının şifresini sıfırlayamaz
                sv.sifre_sifirla(admin["id"], "hack123")
        finally:
            sv.kullanici = admin

    # --- Faz 4: kapama, taksit, döviz ---
    def kalan(self, no):
        k = sv.kalem(no)
        return k and k["kalan"]

    def test_odeme_faturalari_eskiden_baslayarak_ve_secilene_oncelikle_kapatir(self):
        m = self.yeni_cari("M-KPM")
        a = self._fatura(miktar=10, cari_id=m, tarih=date.today() - timedelta(days=3))  # 1.200
        b = self._fatura(miktar=5, cari_id=m)  # 600
        sv.finans_fis("Tahsilat", "K", 1, 1500, date.today(), m)
        self.assertEqual((self.kalan(a["no"]), self.kalan(b["no"])), (0, 300))  # FIFO: önce eski fatura
        c = self._fatura(miktar=5, cari_id=m)  # 600, açık
        sv.finans_fis("Tahsilat", "K", 1, 100, date.today(), m, kapat=c["no"])  # seçilen fatura önce kapanır
        self.assertEqual((self.kalan(b["no"]), self.kalan(c["no"])), (300, 500))
        with self.assertRaisesRegex(ValueError, "açık"):
            sv.finans_fis("Tahsilat", "K", 1, 10, date.today(), m, kapat=a["no"])  # kapalı fatura seçilemez
        satir = [{"stok_id": self.deneme_stok(), "miktar": 1, "birim_fiyat": 100, "kdv_oran": 20}]
        with self.assertRaisesRegex(ValueError, "ödeme eşleşmiş"):
            sv.fatura_kaydet(dict(a), satir)  # 1.200 ödenmiş fatura 120'ye düşürülemez
        sv.fatura_kaydet(dict(a), [{**satir[0], "miktar": 11}])  # artırmak serbest; eşleşme korunur
        self.assertEqual(self.kalan(a["no"]), 120)
        sv.fatura_iptal(b["no"], "Test")  # b'ye eşleşen 300 serbest kalır, açık kalemlere (a, c) gider
        self.assertIsNone(sv.kalem(b["no"]))
        self.assertEqual(self.kalan(a["no"]) + self.kalan(c["no"]), 620 - 300)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", m),
                         db.val("SELECT SUM(CASE yon WHEN 'B' THEN kalan ELSE -kalan END) FROM v_cari_kalem "
                                "WHERE cari_id = ?", m))  # açık kalemler bakiyeyi verir

    def test_taksit_plani_odemeyi_erken_taksitten_duser_ve_yaslandirmaya_girer(self):
        m = self.yeni_cari("M-TKS")
        f = self._fatura(miktar=10, cari_id=m)  # 1.200
        ilk = date.today() - timedelta(days=40)
        with self.assertRaisesRegex(ValueError, "önce"):
            sv.taksit_kaydet(f["no"], 3, ilk)  # vade fatura tarihinden önce olamaz
        ilk = date.today() + timedelta(days=1)
        sv.taksit_kaydet(f["no"], 3, ilk)
        self.assertEqual([t["tutar"] for t in sv.taksitler(f["no"])], [400, 400, 400])
        sv.finans_fis("Tahsilat", "K", 1, 500, date.today(), m, kapat=f["no"])
        self.assertEqual([t["kalan"] for t in sv.taksitler(f["no"])], [0, 300, 400])
        r = next(x for x in sv.yaslandirma() if x["cari_id"] == m)
        self.assertEqual((r["bakiye"], r["vadesi_gelmemis"]), (700, 700))
        sv.fatura_kaydet(dict(f), [{"stok_id": self.deneme_stok(), "miktar": 11, "birim_fiyat": 100,
                                    "kdv_oran": 20}])  # tutar değişince plan yeniden bölünür
        self.assertEqual([t["tutar"] for t in sv.taksitler(f["no"])], [440, 440, 440])
        sv.taksit_kaydet(f["no"], 1, ilk)
        self.assertEqual(sv.taksitler(f["no"]), [])

    def test_dovizli_fatura_tl_kaydedilir_dovizli_hesaptan_tahsil_edilir(self):
        m = self.yeni_cari("M-USD")
        with self.assertRaisesRegex(ValueError, "kuru"):
            self._fatura(cari_id=m, doviz="USD", kur=0)
        f = self._fatura(miktar=1, fiyat=10, cari_id=m, doviz="USD", kur=30)
        r = db.one("SELECT genel_toplam, doviz_toplam, kur FROM fatura WHERE no = ?", f["no"])
        self.assertEqual((r["genel_toplam"], r["doviz_toplam"], r["kur"]), (360, 12, 30))  # 10 $ + %20 KDV
        self.assertEqual(db.val("SELECT doviz_fiyat FROM fatura_satir s JOIN fatura f ON f.id = s.fatura_id "
                                "WHERE f.no = ?", f["no"]), 10)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", m), 360)
        usd = db.val("SELECT id FROM banka_hesap WHERE doviz = 'USD'")
        once = db.val("SELECT bakiye FROM v_banka WHERE id = ?", usd)
        sv.finans_fis("Tahsilat", "B", usd, 12, date.today(), m, kapat=f["no"], kur=31)
        self.assertEqual(db.val("SELECT bakiye FROM v_banka WHERE id = ?", usd), once + 12)  # hesap dövizle
        self.assertEqual(self.kalan(f["no"]), 0)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", m), 0)  # 12 ₺ kur farkı belgesiyle kapandı
        kf = db.one("SELECT * FROM kur_farki WHERE fatura_no = ?", f["no"])
        self.assertEqual((kf["tutar"], kf["kdv"], kf["doviz_tutar"]), (12, 2, 12))  # 12 $ × (31 - 30), KDV dahil
        self.assertEqual(self.kalan(kf["no"]), 0)
        with self.assertRaisesRegex(ValueError, "Dövizli belge"):
            sv.siparis_kaydet({"tip": "S", "cari_id": m, "tarih": date.today(), "depo_id": 1, "doviz": "USD",
                               "kur": 30}, [{"stok_id": self.deneme_stok(), "miktar": 1, "birim_fiyat": 1}])

    def test_kur_farki_tl_odemede_islem_kuruyla_alista_ters_yonde_ve_muhasebede(self):
        m = self.yeni_cari("M-KF")
        f = self._fatura(miktar=10, fiyat=10, cari_id=m, doviz="USD", kur=30)  # 120 $ = 3.600 ₺
        sv.finans_fis("Tahsilat", "K", 1, 1450, date.today(), m, kapat=f["no"], kur=29)  # 50 $ × 29
        kf = db.one("SELECT * FROM kur_farki WHERE fatura_no = ?", f["no"])
        self.assertEqual((kf["doviz_tutar"], kf["tutar"]), (50, -50))  # aleyhimize: 50 $ × (29 - 30)
        self.assertEqual(self.kalan(f["no"]), 2100)  # kalan 70 $ fatura kuruyla
        sv.finans_fis("Tahsilat", "K", 1, 2500, date.today(), m, kapat=f["no"], kur=32)  # 78,13 $; açık 70 $
        kf2 = db.one("SELECT * FROM kur_farki WHERE fatura_no = ? AND tutar > 0", f["no"])
        self.assertEqual((kf2["doviz_tutar"], kf2["tutar"]), (70, 140))
        self.assertEqual(self.kalan(f["no"]), 0)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", m), -260)  # fazla ödenen 260 ₺ alacakta
        with self.assertRaisesRegex(ValueError, "kur farkı"):
            sv.fatura_iptal(f["no"], "deneme")
        t = self.yeni_cari("T-KF", "Tedarikçi (Satıcı)")
        a = {"tip": "A", "cari_id": t, "tarih": date.today(), "depo_id": 1, "doviz": "EUR", "kur": 35}
        sv.fatura_kaydet(a, [{"stok_id": self.deneme_stok(), "miktar": 1, "birim_fiyat": 100, "kdv_oran": 20}])
        sv.finans_fis("Ödeme", "K", 1, 4320, date.today(), t, kapat=a["no"], kur=36)  # 120 € × 36
        kfa = db.one("SELECT * FROM kur_farki WHERE fatura_no = ?", a["no"])
        self.assertEqual((kfa["tutar"], kfa["kdv"]), (-120, 20))  # ödemede kur arttı: aleyhimize, carimize borç
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", t), 0)
        sv.muhasebelestir()
        fis = lambda no: {(r["hesap_kod"], r["borc"], r["alacak"]) for r in db.q(  # noqa: E731
            "SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = ?", no)}
        self.assertEqual(fis(kf["no"]), {("656", Decimal("41.67"), 0), ("191", Decimal("8.33"), 0), ("120", 0, 50)})
        self.assertEqual(fis(kf2["no"]), {("120", 140, 0), ("646", 0, Decimal("116.67")),
                                          ("391", 0, Decimal("23.33"))})
        self.assertEqual(fis(kfa["no"]), {("656", 100, 0), ("191", 20, 0), ("320", 0, 120)})
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])

    def test_pos_tahsilati_valorde_komisyonla_bankaya_gecer_ve_muhasebelesir(self):
        banka = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'TRY'")
        usd = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'USD'")
        if usd:
            with self.assertRaisesRegex(ValueError, "TL banka"):
                sv.pos_kaydet({"ad": "Döviz POS", "banka_hesap_id": usd, "komisyon": 1, "valor_gun": 1})
        pid = sv.pos_kaydet({"ad": "Test POS", "banka_hesap_id": banka, "komisyon": Decimal("2.5"), "valor_gun": 1})
        with self.assertRaisesRegex(ValueError, "zaten var"):
            sv.pos_kaydet({"ad": "Test POS", "banka_hesap_id": banka, "komisyon": 1, "valor_gun": 1})
        m = self.yeni_cari("M-POS")
        f = self._fatura(miktar=10, fiyat=100, cari_id=m)  # 1.200
        with self.assertRaisesRegex(ValueError, "cari"):
            sv.pos_tahsilat(pid, 100, date.today(), None)
        no = sv.pos_tahsilat(pid, 1200, date.today(), m, kapat=f["no"])
        self.assertEqual(self.kalan(f["no"]), 0)
        h = db.one("SELECT * FROM pos_hareket WHERE no = ?", no)
        self.assertEqual((h["komisyon"], h["valor"], h["durum"]), (30, date.today() + timedelta(days=1), "Bekliyor"))
        self.assertEqual(sv.pos_aktar(date.today()), [])  # valör yarın
        iptal = sv.pos_tahsilat(pid, 50, date.today(), m)
        sv.pos_iptal(iptal, "Yanlış kart")
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", m), 0)
        once = db.val("SELECT bakiye FROM v_banka WHERE id = ?", banka)
        psa = sv.pos_aktar(date.today(), [no])  # banka erken ödedi: seçilerek aktarılır
        self.assertEqual(db.val("SELECT bakiye FROM v_banka WHERE id = ?", banka), once + 1170)
        with self.assertRaisesRegex(ValueError, "Hesaba Geçti"):
            sv.pos_iptal(no, "geç")
        sv.muhasebelestir()
        fis = lambda n: {(r["hesap_kod"], r["borc"], r["alacak"]) for r in db.q(  # noqa: E731
            "SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = ?", n)}
        self.assertEqual(fis(no), {("108", 1200, 0), ("120", 0, 1200)})
        self.assertEqual(fis(psa[0]), {("102", 1170, 0), ("653", 30, 0), ("108", 0, 1200)})
        self.assertEqual(fis(iptal), set())
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])

    def test_pivot_rapor_toplamlari_ve_ozel_rapor(self):
        bugun = date.today()
        yil = (date(bugun.year, 1, 1), bugun)
        cid = self.yeni_cari("M-PVT")
        self._fatura(miktar=2, fiyat=100, cari_id=cid)
        self._fatura(miktar=1, fiyat=50, cari_id=cid)
        r = sv.pivot("satis", "cari", "net", *yil)
        satir = next(x for x in r["satirlar"] if x["satir"].startswith("M-PVT"))
        self.assertEqual(satir["toplam"], 250)
        self.assertEqual(r["satirlar"][-1]["toplam"], sum(x["toplam"] for x in r["satirlar"][:-1]))
        adet = sv.pivot("satis", "cari", "adet", *yil, sutun="ay")
        satir = next(x for x in adet["satirlar"] if x["satir"].startswith("M-PVT"))
        self.assertEqual(satir["toplam"], 2)
        self.assertEqual(adet["satirlar"][-1]["toplam"], db.val(
            "SELECT COUNT(*) FROM fatura WHERE tip = 'S' AND durum <> N'İptal' AND tarih BETWEEN ? AND ? "
            "AND EXISTS (SELECT 1 FROM fatura_satir WHERE fatura_id = fatura.id)", *yil))
        self.assertEqual([k[0] for k in adet["kolonlar"]][-1], "Toplam")
        for kotu in (("satis", "1; DROP TABLE cari", "net"), ("satis", "cari", "x"), ("yok", "cari", "net")):
            with self.assertRaises(ValueError):
                sv.pivot(*kotu, *yil)
        with self.assertRaisesRegex(ValueError, "farklı"):
            sv.pivot("satis", "cari", "net", *yil, sutun="cari")
        t = {"kaynak": "satis", "satir": "cari", "sutun": "ay", "deger": "net", "donem": "bu_yil"}
        sv.ozel_rapor_kaydet("Cari aylık satış", t)
        sv.ozel_rapor_kaydet("Cari aylık satış", {**t, "deger": "kar"}, paylasimli=True)  # üzerine yazar
        r = next(x for x in sv.ozel_raporlar() if x["ad"] == "Cari aylık satış")
        self.assertEqual((r["tanim_"]["deger"], r["paylasim"]), ("kar", "Paylaşımlı"))
        with self.assertRaises(ValueError):
            sv.ozel_rapor_kaydet("Bozuk", {**t, "satir": "yok"})
        sv.ozel_rapor_sil(r["id"])
        self.assertNotIn("Cari aylık satış", [x["ad"] for x in sv.ozel_raporlar()])

    def test_edefter_aylik_dosyalar_madde_numarasi_ve_kilit(self):
        import hashlib
        import tempfile
        import xml.etree.ElementTree as ET
        kl = tempfile.mkdtemp()
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM edefter"), db.conn().commit()))
        with self.assertRaisesRegex(ValueError, "Önce 01/2026"):
            sv.edefter_olustur(2026, 2, kl)
        with self.assertRaisesRegex(ValueError, "bitmedi"):
            sv.edefter_olustur(date.today().year + 1, 1, kl)
        r1, r2 = sv.edefter_olustur(2026, 1, kl), sv.edefter_olustur(2026, 2, kl)
        self.assertEqual((r1["ilk"], r2["ilk"]), (1, r1["son"] + 1))
        e = db.one("SELECT * FROM edefter WHERE yil = 2026 AND ay = 1")
        cor = "{http://www.xbrl.org/int/gl/cor/2006-10-25}"
        with open(e["yevmiye_yol"], "rb") as f:
            veri = f.read()
        self.assertEqual(hashlib.sha256(veri).hexdigest(), e["yevmiye_sha"])
        kok = ET.fromstring(veri)
        self.assertEqual([int(x.text) for x in kok.iter(cor + "entryNumber")], list(range(r1["ilk"], r1["son"] + 1)))
        borc = sum(Decimal(d.find(cor + "amount").text) for d in kok.iter(cor + "entryDetail")
                   if d.find(cor + "debitCreditCode").text == "D")
        self.assertEqual(borc, e["borc"])
        self.assertTrue(any(x.text == "invoice" for x in kok.iter(cor + "documentType")))
        kebir = ET.parse(e["kebir_yol"]).getroot()
        self.assertEqual(len(list(kebir.iter(cor + "entryHeader"))), db.val(
            "SELECT COUNT(DISTINCT LEFT(hesap_kod, 3)) FROM yevmiye WHERE tarih BETWEEN '2026-01-01' AND '2026-01-31'"))
        self.assertTrue(e["yevmiye_yol"].endswith("-202601-Y-000000.xml"))
        with self.assertRaisesRegex(ValueError, "e-Defteri oluşturuldu"):
            sv.donem_kontrol(date(2026, 1, 15))
        n = db.val("SELECT COUNT(*) FROM yevmiye WHERE tarih BETWEEN '2026-01-01' AND '2026-01-31'")
        sv.muhasebelestir()
        self.assertEqual(db.val("SELECT COUNT(*) FROM yevmiye WHERE tarih BETWEEN '2026-01-01' AND '2026-01-31'"), n)
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.edefter_olustur(2026, 2, kl)
        with self.assertRaisesRegex(ValueError, "en son"):
            sv.edefter_geri_al(2026, 1)
        sv.edefter_geri_al(2026, 2), sv.edefter_geri_al(2026, 1)
        sv.donem_kontrol(date(2026, 1, 15))
        bos = sv.edefter_olustur(2019, 1, kl)  # kaydı olmayan ay: dosyasız kapanır
        self.assertEqual((bos["satir"], bos["klasor"]), (0, None))
        sv.edefter_geri_al(2019, 1)

    def test_muhasebelestir_degisiklik_yoksa_atlar_varsa_yalniz_degisen_fisi_yazar(self):
        sv.muhasebelestir()
        with mock.patch.object(sv, "_oto_fisler", side_effect=AssertionError("yeniden kurulmamalı")):
            sv.muhasebelestir()  # arada hiçbir tabloya yazılmadı
        idler = {r["id"] for r in db.q("SELECT id FROM yevmiye WHERE kaynak = 'OTO'")}
        f = self._fatura(fiyat=321)
        sv.muhasebelestir()
        yeni = db.q("SELECT id, fis_no FROM yevmiye WHERE kaynak = 'OTO'")
        self.assertEqual({r["fis_no"] for r in yeni if r["id"] not in idler}, {f["no"]})  # diğer fişlere dokunulmadı
        self.assertLessEqual(idler - {r["id"] for r in yeni}, set())
        self.assertEqual(db.val("SELECT SUM(borc) - SUM(alacak) FROM yevmiye WHERE fis_no = ?", f["no"]), 0)

    def test_yedek_saklama_suresi_yalniz_eski_otomatik_yedekleri_siler(self):
        from datetime import datetime
        simdi = datetime(2027, 3, 1, 2, 0)
        ad = lambda g, ek="_020000_000": rf"C:\Yedek\{db.DATABASE}_{(simdi - timedelta(days=g)):%Y%m%d}{ek}.bak"  # noqa: E731
        rows = [{"tarih": simdi - timedelta(days=g), "yol": ad(g), "var": True} for g in range(0, 60, 5)]  # 12 yedek
        rows += [{"tarih": simdi - timedelta(days=90), "yol": ad(90, "_gecis_oncesi_COPYONLY"), "var": True},  # elle
                 {"tarih": simdi - timedelta(days=95), "yol": ad(95), "var": False},  # diskte yok
                 {"tarih": simdi - timedelta(days=99), "yol": r"C:\Yedek\BASKA_DB_20261101_020000_000.bak", "var": True}]
        sil = sv.silinecek_yedekler(rows, 30, simdi)
        self.assertEqual(sil, [ad(g) for g in (35, 40, 45, 50, 55)])  # 0..30: süre içinde; en yeni 7 = 0..30
        self.assertEqual(sv.silinecek_yedekler(rows, 0, simdi), [])  # 0: kapalı
        self.assertEqual(len(sv.silinecek_yedekler(rows, 1, simdi)), 12 - sv.YEDEK_EN_AZ)  # en yeni 7 her durumda kalır
        with mock.patch.object(sv, "eski_yedekleri_sil", side_effect=RuntimeError("izin yok")):
            yol = sv.yedek_al("Test yedeği")  # temizlik hatası yedeği bozmaz
        self.addCleanup(lambda: db._connect("master", autocommit=True).execute("EXEC master.sys.xp_delete_files ?", yol))
        self.assertTrue(yol.endswith(".bak"))
        self.assertEqual(db.val("SELECT TOP 1 durum FROM islem_log ORDER BY id DESC"), "Başarısız")

    def test_bordro_parametreleri_yila_bagli_ve_onceki_yili_bozmaz(self):
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM bordro_parametre"), db.conn().commit()))
        y = date.today().year
        genel = sv.param("bordro_asgari")
        self.assertEqual(sv.bordro_param(y + 1, "bordro_asgari"), (genel, None))  # yıl değeri yok: genel
        sv.bordro_param_kaydet(y + 1, "bordro_asgari", 40000)
        self.assertEqual(sv.bordro_parametreleri(y + 1)["asgari"], 40000)
        self.assertEqual(sv.bordro_parametreleri(y)["asgari"], genel)  # bu yılın bordrosu eski oranla
        self.assertEqual(sv.bordro_param(y + 3, "bordro_asgari"), (40000, y + 1))  # sonraki yıl devralır
        sv.bordro_param_kaydet(y + 1, "bordro_sgk_isci", 15)
        sv.bordro_param_kaydet(y, "bordro_asgari", 35000)  # geriye dönük düzeltme sonraki yılı değiştirmez
        self.assertEqual(sv.bordro_param(y + 1, "bordro_asgari"), (40000, y + 1))
        sv.bordro_param_kaydet(y, "bordro_sgk_isci", 13)  # y+1 kendi değeri olmasa da y'den devraldığı korunur
        self.assertEqual(sv.bordro_param(y + 1, "bordro_sgk_isci")[0], 15)
        sv.bordro_param_kaydet(y, "bordro_damga", 8)
        self.assertEqual(sv.bordro_param(y + 1, "bordro_damga"), (sv.param("bordro_damga"), y + 1))  # dondu
        with self.assertRaisesRegex(ValueError, "tarifesi"):
            sv.bordro_param_kaydet(y, "bordro_dilimler", "400000:20;190000:15;*:40")  # sırasız
        with self.assertRaisesRegex(ValueError, "negatif"):
            sv.bordro_param_kaydet(y, "bordro_asgari", -1)

    def test_bordro_devir_matrahi_ek_odeme_ve_kesinti(self):
        def temizle():
            with db.tx() as c:
                c.execute("DELETE FROM finans_hareket WHERE belge_no LIKE 'BRO-%'")
                c.execute("DELETE FROM bordro WHERE no LIKE 'BRD-%'")
                c.execute("DELETE FROM personel WHERE sicil LIKE 'T-%'")
        self.addCleanup(temizle)
        y, p = date.today().year, sv.bordro_parametreleri()
        sv.personel_kaydet({"sicil": "T-8", "ad_soyad": "Devirli", "giris": date(y, 3, 1), "brut": 100000,
                            "devir_matrah": 170000})
        pid = sv.personel_kaydet({"sicil": "T-9", "ad_soyad": "Primli", "giris": date(y - 1, 1, 1), "brut": 100000})
        no = sv.bordro_olustur(y, 3)
        satir = lambda s: db.one("SELECT s.* FROM bordro_satir s JOIN personel p ON p.id = s.personel_id "  # noqa: E731
                                 "WHERE p.sicil = ?", s)
        self.assertEqual((satir("T-8")["kum_matrah"], satir("T-8")["gelir_vergisi"]),
                         (170000, Decimal("11788.67")))  # devreden matrah üst dilime taşır
        h = sv.bordro_satir_duzelt(no, pid, 25, 5000, 2000, "Avans")
        self.assertEqual((h["brut"], h["ek_odeme"]), (Decimal("88333.33"), 5000))  # 25 gün + prim
        self.assertEqual(h, {k: v for k, v in sv.bordro_hesapla(Decimal(100000), 25, 3, Decimal(0), p, 5000).items()}
                         | {"kesinti": 2000, "avans": 0, "kesinti_aciklama": "Avans"})
        self.assertEqual((satir("T-9")["kesinti"], satir("T-9")["gun"]), (2000, 25))
        with self.assertRaisesRegex(ValueError, "aşamaz"):
            sv.bordro_satir_duzelt(no, pid, 30, 0, 10 ** 6)
        with self.assertRaisesRegex(ValueError, "Gün"):
            sv.bordro_satir_duzelt(no, pid, 31)
        sv.muhasebelestir()
        fis = {r["hesap_kod"]: r for r in db.q("SELECT hesap_kod, SUM(borc) b, SUM(alacak) a FROM yevmiye "
                                                "WHERE fis_no = ? GROUP BY hesap_kod", no)}
        net = db.val("SELECT SUM(net) FROM bordro_satir s JOIN bordro b ON b.id = s.bordro_id WHERE b.no = ?", no)
        self.assertEqual((fis["369"]["a"], fis["335"]["a"]), (2000, net - 2000))
        self.assertEqual(sum(r["b"] for r in fis.values()), sum(r["a"] for r in fis.values()))
        banka = db.val("SELECT TOP 1 id FROM v_banka WHERE doviz = 'TRY' ORDER BY bakiye DESC")
        ono = sv.bordro_ode(no, "net", ("B", banka), date.today())
        self.assertEqual(db.val("SELECT cikis FROM finans_hareket WHERE belge_no = ?", ono), net - 2000)
        with self.assertRaisesRegex(ValueError, "Ödemesi"):
            sv.bordro_satir_duzelt(no, pid, 30)
        sv.bordro_odeme_geri_al(no, "net")

    def test_personel_avansi_196_ya_yazilir_bordrodan_kesilir_ve_netten_brut(self):
        def temizle():
            with db.tx() as c:
                c.execute("DELETE FROM finans_hareket WHERE belge_no LIKE 'AVN-%'")
                c.execute("DELETE FROM bordro WHERE no LIKE 'BRD-%'")
                c.execute("DELETE FROM personel WHERE sicil LIKE 'T-%'")
        self.addCleanup(temizle)
        y = date.today().year
        pid = sv.personel_kaydet({"sicil": "T-AV", "ad_soyad": "Avanslı", "giris": date(y - 1, 1, 1), "brut": 60000})
        kasa = self.kasa()
        avn = sv.personel_avans(pid, "K", 1, 5000, date(y, 3, 10))
        self.assertEqual((self.kasa(), sv.avans_bakiye(pid)), (kasa - 5000, 5000))
        with self.assertRaisesRegex(ValueError, "açık avansı"):
            sv.personel_avans(pid, "K", 1, 6000, date(y, 3, 11), iade=True)
        sv.personel_avans(pid, "K", 1, 1000, date(y, 3, 12), iade=True)  # 1.000 geri ödedi: açık 4.000
        no = sv.bordro_olustur(y, 3)
        with self.assertRaisesRegex(ValueError, "açık avansını"):
            sv.bordro_satir_duzelt(no, pid, 30, avans=4001)
        with self.assertRaisesRegex(ValueError, "bordrosu var"):
            sv.personel_sil(pid)
        sv.bordro_satir_duzelt(no, pid, 30, 0, 500, "İcra", avans=4000)
        sv.bordro_satir_duzelt(no, pid, 30, 0, 500, "İcra", avans=4000)  # aynı satırı yeniden düzeltmek kendi avansını sayar
        self.assertEqual((sv.avans_bakiye(pid), db.val("SELECT kesinti FROM bordro_satir WHERE personel_id = ?", pid)),
                         (0, 4500))
        sv.muhasebelestir()
        fis = {r["hesap_kod"]: r for r in db.q("SELECT hesap_kod, SUM(borc) b, SUM(alacak) a FROM yevmiye "
                                                "WHERE fis_no = ? GROUP BY hesap_kod", no)}
        self.assertEqual((fis["196"]["a"], fis["369"]["a"]), (4000, 500))
        self.assertEqual(db.one("SELECT SUM(borc) b, SUM(alacak) a FROM yevmiye WHERE fis_no = ? AND hesap_kod = '196'",
                                avn), {"b": 5000, "a": 0})
        self.assertEqual(db.val("SELECT SUM(borc - alacak) FROM yevmiye WHERE hesap_kod = '196'"), 0)  # avans kapandı
        p = sv.bordro_parametreleri(y)
        for ay in (1, 12):  # yıl sonunda vergi dilimi yükselir: aynı net için brüt artar
            hedef = sv.bordro_hesapla(Decimal(100000), 30, ay, sv.bordro_hesapla(Decimal(100000), 30, 1, 0, p)["gv_matrah"]
                                      * (ay - 1), p)["net"]
            brut, h = sv.netten_brut(hedef, y, ay)
            self.assertLessEqual(abs(brut - 100000), Decimal("0.02"))
            self.assertGreaterEqual(h["net"], hedef)
        self.assertGreater(sv.netten_brut(50000, y, 12)[0], sv.netten_brut(50000, y, 1)[0])
        with self.assertRaises(ValueError):
            sv.netten_brut(0, y)

    def test_sirket_ilce_il_kartindan_alinir(self):
        s = db.one("SELECT * FROM sirket")
        self.addCleanup(db.save, "sirket", {"ilce": s["ilce"], "sehir": s["sehir"], "adres": s["adres"]}, s["id"])
        db.save("sirket", {"ilce": "Kadıköy", "sehir": "İstanbul", "adres": "Caferağa Mah. Moda Cad. No:1"}, s["id"])
        self.assertEqual((sv._satici()["ilce"], sv._satici()["sehir"]), ("Kadıköy", "İstanbul"))
        db.save("sirket", {"ilce": None, "sehir": None}, s["id"])
        with self.assertRaisesRegex(ValueError, "il ve ilçe"):
            sv._satici()

    def test_bordro_hesabi_muhasebe_ve_odeme(self):
        def temizle():
            with db.tx() as c:
                c.execute("DELETE FROM finans_hareket WHERE belge_no LIKE 'BRO-%'")
                c.execute("DELETE FROM bordro WHERE no LIKE 'BRD-%'")
                c.execute("DELETE FROM personel WHERE sicil LIKE 'T-%'")
        self.addCleanup(temizle)
        y = date.today().year
        a = sv.personel_kaydet({"sicil": "T-1", "ad_soyad": "Asgari Ücretli", "giris": date(y - 1, 3, 1), "brut": 33030})
        b = sv.personel_kaydet({"sicil": "T-2", "ad_soyad": "Ay Ortası Giren", "giris": date(y, 2, 15), "brut": 100000,
                                "iban": "TR33 0006 1005 1978 6457 8413 26"})
        with self.assertRaisesRegex(ValueError, "sicil"):
            sv.personel_kaydet({"sicil": "T-1", "ad_soyad": "X", "giris": date(y, 1, 1), "brut": 1})
        with self.assertRaisesRegex(ValueError, "TC"):
            sv.personel_kaydet({"sicil": "T-3", "ad_soyad": "X", "tc": "123", "giris": date(y, 1, 1), "brut": 1})
        sv.bordro_olustur(y, 1)
        sv.bordro_olustur(y, 2)
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.bordro_olustur(y, 2)
        satir = {(r["sicil"], r["ay"]): r for r in db.q(
            "SELECT s.*, p.sicil, b.ay FROM bordro_satir s JOIN personel p ON p.id = s.personel_id "
            "JOIN bordro b ON b.id = s.bordro_id WHERE p.sicil LIKE 'T-%'")}
        self.assertEqual(set(satir), {("T-1", 1), ("T-1", 2), ("T-2", 2)})  # T-2 ocakta çalışmıyor
        self.assertEqual((satir["T-1", 1]["net"], satir["T-1", 1]["gelir_vergisi"], satir["T-1", 1]["damga"]),
                         (Decimal("28075.50"), 0, 0))  # 2026 asgari ücret neti
        self.assertEqual(satir["T-1", 2]["kum_matrah"], Decimal("28075.50"))
        t2 = satir["T-2", 2]
        self.assertEqual((t2["gun"], t2["brut"]), (14, Decimal("46666.67")))  # 15-28 şubat
        self.assertEqual(t2["net"], t2["brut"] - t2["sgk_isci"] - t2["issizlik_isci"] - t2["gelir_vergisi"] - t2["damga"])
        self.assertGreater(t2["gelir_vergisi"], 0)
        # elle hesap: 100.000 brüt, ilk ay -> GV 12.750 - 4.211,33 istisna, DV 759 - 250,70
        p = sv.bordro_parametreleri()
        h = sv.bordro_hesapla(Decimal(100000), 30, 1, Decimal(0), p)
        self.assertEqual((h["gelir_vergisi"], h["damga"], h["net"]), (Decimal("8538.67"), Decimal("508.30"), Decimal("75953.03")))
        self.assertEqual(sv.bordro_hesapla(Decimal(100000), 30, 3, Decimal(170000), p)["gelir_vergisi"], Decimal("11788.67"))
        self.assertEqual(sv.bordro_hesapla(Decimal(400000), 30, 1, Decimal(0), p)["sgk_matrah"], Decimal("247725.00"))
        with self.assertRaisesRegex(ValueError, "Sonraki"):
            sv.bordro_sil(f"BRD-{y}-01")
        sv.muhasebelestir()
        fis = db.one("SELECT SUM(borc) b, SUM(alacak) a, SUM(CASE WHEN hesap_kod = '770' THEN borc END) gider "
                     "FROM yevmiye WHERE fis_no = ?", f"BRD-{y}-02")
        maliyet = db.val("SELECT SUM(brut + sgk_isveren + issizlik_isveren) FROM bordro_satir s JOIN bordro b "
                         "ON b.id = s.bordro_id WHERE b.no = ?", f"BRD-{y}-02")
        self.assertEqual((fis["b"], fis["gider"]), (fis["a"], maliyet))
        banka = db.val("SELECT TOP 1 id FROM v_banka WHERE doviz = 'TRY' ORDER BY bakiye DESC")
        ono = sv.bordro_ode(f"BRD-{y}-02", "net", ("B", banka), date.today())
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.bordro_ode(f"BRD-{y}-02", "net", ("B", banka), date.today())
        with self.assertRaisesRegex(ValueError, "geri alın"):
            sv.bordro_sil(f"BRD-{y}-02")
        sv.muhasebelestir()
        net = db.val("SELECT SUM(s.net) FROM bordro_satir s JOIN bordro b ON b.id = s.bordro_id WHERE b.no = ?", f"BRD-{y}-02")
        self.assertEqual(db.val("SELECT borc FROM yevmiye WHERE fis_no = ? AND hesap_kod = '335'", ono), net)
        self.assertEqual(db.val("SELECT alacak FROM yevmiye WHERE fis_no = ? AND hesap_kod = '102'", ono), net)
        sv.bordro_odeme_geri_al(f"BRD-{y}-02", "net")
        self.assertEqual(db.val("SELECT COUNT(*) FROM finans_hareket WHERE belge_no = ?", ono), 0)
        with self.assertRaisesRegex(ValueError, "bordrosu var"):
            sv.personel_sil(a)
        sv.bordro_sil(f"BRD-{y}-02")
        sv.bordro_sil(f"BRD-{y}-01")
        sv.personel_sil(a), sv.personel_sil(b)

    def test_smtp_sifresi_sifreli_saklanir_ve_eposta_ekle_gonderilir(self):
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM parametre WHERE anahtar LIKE 'smtp[_]%'"), db.conn().commit()))
        with self.assertRaisesRegex(ValueError, "ayarları eksik"):
            sv.eposta_gonder("a@example.com", "Konu", "Metin")
        for k, v in (("smtp_sunucu", "smtp.example.com"), ("smtp_kullanici", "erp@example.com"), ("smtp_sifre", "Gizli-123")):
            sv.param_kaydet(k, v)
        ham = db.val("SELECT deger FROM parametre WHERE anahtar = 'smtp_sifre'")
        self.assertNotIn("Gizli", ham)
        self.assertEqual((sv.param("smtp_sifre"), sv.param("smtp_port"), sv.param("smtp_tls")), ("Gizli-123", 587, True))
        self.assertNotIn("Gizli", db.val("SELECT TOP 1 islem FROM islem_log WHERE belge = 'smtp_sifre' ORDER BY id DESC"))
        with self.assertRaisesRegex(ValueError, "alıcı"):
            sv.eposta_gonder("gecersiz", "Konu", "Metin")
        with mock.patch("smtplib.SMTP") as smtp:
            sv.eposta_gonder("musteri@example.com", "Mutabakat", "Metin", [("m.pdf", b"%PDF-1.4")])
        oturum = smtp.return_value.__enter__.return_value
        smtp.assert_called_once_with("smtp.example.com", 587, timeout=30)
        self.assertTrue(oturum.starttls.called)
        oturum.login.assert_called_once_with("erp@example.com", "Gizli-123")
        mesaj = oturum.send_message.call_args[0][0]
        self.assertEqual((mesaj["To"], mesaj["From"]), ("musteri@example.com", "erp@example.com"))
        self.assertEqual([e.get_filename() for e in mesaj.iter_attachments()], ["m.pdf"])
        import smtplib
        with mock.patch("smtplib.SMTP", side_effect=smtplib.SMTPAuthenticationError(535, b"no")):
            with self.assertRaisesRegex(ValueError, "kabul edilmedi"):
                sv.eposta_gonder("musteri@example.com", "K", "M")
        sv.param_kaydet("smtp_sifre", "")
        self.assertEqual(sv.param("smtp_sifre"), "")

    def test_profil_guncelle_ve_sistem_bilgisi(self):
        eski = sv.kullanici["ad_soyad"]
        self.addCleanup(lambda: sv.profil_guncelle(eski))
        with self.assertRaises(ValueError):
            sv.profil_guncelle(" a ")
        sv.profil_guncelle("  Yeni Ad Soyad ")
        self.assertEqual((sv.kullanici["ad_soyad"], db.val("SELECT ad_soyad FROM kullanici WHERE id = ?",
                                                             sv.kullanici["id"])), ("Yeni Ad Soyad", "Yeni Ad Soyad"))
        bilgi = dict(sv.sistem_bilgisi())
        self.assertEqual(bilgi["Uygulama"], f"KALEMRA ERP {sv.SURUM}")
        self.assertIn("migration", bilgi["Şema Sürümü"])
        self.assertIn("Microsoft SQL Server", bilgi["Veritabanı Sunucusu"])

    def test_cari_grubu_ve_departman_kaydi_kurallari(self):
        gid = sv.grup_kaydet("Bayiler", "Yetkili bayiler")
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.grup_kaydet(" Bayiler ")
        cid = self.yeni_cari("M-GRP")
        db.save("cari", {"grup_id": gid}, cid)
        self.assertEqual(db.val("SELECT grup_id FROM v_cari WHERE id = ?", cid), gid)
        sv.grup_sil(gid)
        self.assertIsNone(db.val("SELECT grup_id FROM cari WHERE id = ?", cid))  # cari silinmez, grupsuz kalır
        did = sv.departman_kaydet({"ad": "Üretim", "sorumlu": "Ahmet"})
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.departman_kaydet({"ad": "Üretim"})
        no = sv.masraf_kaydet({"kategori": sv.MASRAF_KATEGORI[0], "tarih": date.today(), "tutar": 100, "kdv_oran": 20,
                               "hesap": ("K", 1), "departman_id": did})
        self.assertEqual(db.val("SELECT departman_id FROM masraf WHERE no = ?", no), did)
        with self.assertRaisesRegex(ValueError, "Pasife"):
            sv.departman_sil(did)
        sv.departman_kaydet({"ad": "Üretim", "aktif": False}, did)
        self.assertTrue(sv.departman_sil(sv.departman_kaydet({"ad": "Boş Departman"})))

    def test_doviz_alim_satim_islem_kuruyla_muhasebelesir(self):
        bugun = date.today()
        usd = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'USD'")
        tl_banka = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'TRY'")
        bakiye = lambda tip, i: db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM finans_hareket "  # noqa: E731
                                       "WHERE hesap_tip = ? AND hesap_id = ?", tip, i)
        k0, u0 = bakiye("K", 1), bakiye("B", usd)
        with self.assertRaisesRegex(ValueError, "Dövizli"):
            sv.doviz_alim_satim("Alış", ("K", 1), tl_banka, 10, 30, bugun)
        with self.assertRaisesRegex(ValueError, "TL kasa"):
            sv.doviz_alim_satim("Alış", ("B", usd), usd, 10, 30, bugun)
        with self.assertRaises(ValueError):
            sv.doviz_alim_satim("Alış", ("K", 1), usd, 10 ** 9, 30, bugun)  # kasa eksiye düşemez
        alis, tl1 = sv.doviz_alim_satim("Alış", ("K", 1), usd, 100, Decimal("30.5"), bugun)
        satis, tl2 = sv.doviz_alim_satim("Satış", ("K", 1), usd, 40, 32, bugun)
        self.assertEqual((tl1, tl2), (3050, 1280))
        self.assertEqual((bakiye("K", 1) - k0, bakiye("B", usd) - u0), (-1770, 60))
        sv.muhasebelestir()
        for no, t in ((alis, 3050), (satis, 1280)):
            fis = db.q("SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = ?", no)
            self.assertEqual((sum(r["borc"] for r in fis), sum(r["alacak"] for r in fis)), (t, t))
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])

    def test_ihracat_faturasi_kdvden_istisna_ve_601e_yazilir(self):
        h = self._fatura(miktar=2, fiyat=50, fatura_turu=sv.IHRACAT, doviz="USD", kur=30)
        f = db.one("SELECT * FROM fatura WHERE no = ?", h["no"])
        self.assertEqual((f["kdv"], f["genel_toplam"]), (0, 3000))
        self.assertEqual(db.val("SELECT MAX(kdv_oran) FROM fatura_satir WHERE fatura_id = ?", f["id"]), 0)
        sv.muhasebelestir()
        fis = {r["hesap_kod"]: r["alacak"] for r in db.q("SELECT hesap_kod, alacak FROM yevmiye WHERE fis_no = ?", h["no"])}
        self.assertEqual(fis.get("601"), 3000)
        self.assertNotIn("391", fis)
        from kalemra import yazdir as yz  # Qt gerektirir; yalnız bu testte
        self.assertIn("11/1-a", yz.belge_html("fatura", h["no"]))
        normal = self._fatura(miktar=1, fiyat=100)
        self.assertEqual(db.val("SELECT kdv FROM fatura WHERE no = ?", normal["no"]), 20)

    def test_toplu_fatura_irsaliyeleri_cari_bazinda_faturalar(self):
        bugun, dun = date.today(), date.today() - timedelta(days=1)
        a, b = self.yeni_cari("M-TPL1"), self.yeni_cari("M-TPL2")
        sid = self.deneme_stok()
        irs = lambda cari, miktar, tarih=bugun: sv.irsaliye_kaydet(  # noqa: E731
            h := {"tip": "S", "cari_id": cari, "tarih": tarih, "depo_id": 1},
            [{"stok_id": sid, "miktar": miktar, "birim_fiyat": 10, "kdv_oran": 20}]) and h["no"]
        a1, a2, b1, b2 = irs(a, 1, dun), irs(a, 2), irs(b, 3), irs(b, 4)
        stok = db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ?", sid)
        with self.assertRaisesRegex(ValueError, "irsaliyesi yok"):
            sv.toplu_fatura(bugun, cari_id=self.yeni_cari("M-TPL3"))
        kesilen, hatalar = sv.toplu_fatura(bugun, cari_id=a)
        self.assertEqual(hatalar, [])
        self.assertEqual([(n, t) for _, n, t in kesilen], [([a1, a2], 36)])  # 3 × 10 + %20 KDV
        f = db.one("SELECT * FROM fatura WHERE no = ?", kesilen[0][0])
        self.assertEqual((f["vade"], f["cari_id"]), (bugun + timedelta(days=30), a))
        self.assertEqual({r["durum"] for r in db.q("SELECT durum FROM v_irsaliye WHERE no IN (?, ?)", a1, a2)},
                         {"Faturalandı"})
        self.assertEqual(db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ?", sid), stok)
        kesilen, hatalar = sv.toplu_fatura(dun, son_tarih=bugun, cari_id=b, birlestir=False)
        self.assertEqual((kesilen, [n for n, _ in hatalar]), ([], [[b1], [b2]]))  # fatura irsaliyeden önce olamaz
        kesilen, _ = sv.toplu_fatura(bugun, cari_id=b, birlestir=False)
        self.assertEqual([n for _, n, _ in kesilen], [[b1], [b2]])
        self.assertEqual(db.val("SELECT belge_no FROM fatura WHERE no = ?", kesilen[0][0]), b1)

    def test_birim_cevrimi_koliyi_stoga_adet_olarak_isler(self):
        bugun = date.today()
        sid = db.save("stok", {"kod": "BR-1", "ad": "Kolili Ürün", "birim": "Adet"})
        with self.assertRaisesRegex(ValueError, "ana birimden"):
            sv.stok_birim_kaydet(sid, "adet", 5)
        sv.stok_birim_kaydet(sid, "Koli", 12, "KOLI-BR1")
        with self.assertRaisesRegex(ValueError, "barkodu"):
            sv.stok_birim_kaydet(sid, "Paket", 6, "KOLI-BR1")
        self.assertEqual(sv.stok_birimleri(sid), [("Adet", 1), ("Koli", 12)])
        t, m = self.yeni_cari("T-BR", "Tedarikçi (Satıcı)"), self.yeni_cari("M-BR")
        satir = lambda miktar, fiyat, birim=None, **k: [{"stok_id": sid, "kod": "BR-1", "miktar": miktar,  # noqa: E731
                                                         "birim_fiyat": fiyat, "kdv_oran": 20, "birim": birim, **k}]
        belge = lambda tip, cari: {"tip": tip, "cari_id": cari, "tarih": bugun, "depo_id": 1}  # noqa: E731
        stok = lambda: db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ?", sid)  # noqa: E731
        with self.assertRaisesRegex(ValueError, r"'Palet' birimi .* Adet \(1\), Koli \(12\)"):
            sv.fatura_kaydet(belge("A", t), satir(1, 100, "Palet"))
        sv.fatura_kaydet(belge("A", t), satir(2, 120, "koli"))  # 2 koli × 120 = 24 adet × 10
        self.assertEqual((stok(), db.val("SELECT birim_maliyet FROM stok WHERE id = ?", sid)), (24, 10))
        self.assertEqual(db.one("SELECT birim, katsayi FROM fatura_satir WHERE stok_id = ?", sid),
                         {"birim": "Koli", "katsayi": 12})
        i = belge("S", m)
        sv.irsaliye_kaydet(i, satir(1, 200, "Koli"))
        self.assertEqual(stok(), 12)
        kaynak = sv.aktar_satirlari("irsaliye", i["id"])
        self.assertEqual((kaynak[0]["birim"], kaynak[0]["katsayi"]), ("Koli", 12))
        bag = kaynak[0]["irsaliye_satir_id"]
        with self.assertRaisesRegex(ValueError, "birimi kaynak belgedeki gibi 'Koli'"):
            sv.fatura_kaydet(belge("S", m), satir(12, 20, irsaliye_satir_id=bag))
        sv.fatura_kaydet(belge("S", m), satir(1, 200, "Koli", irsaliye_satir_id=bag))
        self.assertEqual(stok(), 12)  # irsaliyeli faturada stok ikinci kez düşmez
        sv.fatura_kaydet(belge("S", m), satir(6, 20))  # ana birim
        self.assertEqual(stok(), 6)
        self.assertEqual(db.val("SELECT SUM(cikis * maliyet) FROM stok_hareket WHERE stok_id = ? AND cikis > 0", sid), 180)

    def test_lot_takipli_stok_lot_bakiyesiyle_hareket_eder(self):
        bugun = date.today()
        sid = db.save("stok", {"kod": "LOT-1", "ad": "Lotlu Ürün", "birim": "Adet", "lot_takip": True})
        self.assertTrue(sv.lot_takip_kontrol(sid, True))
        t, m = self.yeni_cari("T-LOT", "Tedarikçi (Satıcı)"), self.yeni_cari("M-LOT")
        satir = lambda miktar, lot=None: [{"stok_id": sid, "miktar": miktar, "birim_fiyat": 10, "kdv_oran": 20, "lot": lot}]  # noqa: E731
        belge = lambda tip, cari: {"tip": tip, "cari_id": cari, "tarih": bugun, "depo_id": 1}  # noqa: E731
        with self.assertRaisesRegex(ValueError, "lot / seri no girilmeli"):
            sv.fatura_kaydet(belge("A", t), satir(10))
        sv.fatura_kaydet(belge("A", t), satir(10, " L-01 "))
        sv.fatura_kaydet(belge("A", t), satir(5, "L-02"))
        with self.assertRaisesRegex(ValueError, r"L-01 \(10\), L-02 \(5\)"):
            sv.fatura_kaydet(belge("S", m), satir(3))
        with self.assertRaisesRegex(ValueError, "'L-02' lotunda yeterli"):
            sv.fatura_kaydet(belge("S", m), satir(6, "L-02"))
        sv.fatura_kaydet(f := belge("S", m), satir(8, "L-01"))
        lot = lambda l, depo=1: db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM stok_hareket WHERE stok_id = ? "  # noqa: E731
                                       "AND lot = ? AND depo_id = ?", sid, l, depo)
        self.assertEqual((lot("L-01"), lot("L-02")), (2, 5))
        with self.assertRaisesRegex(ValueError, "yeterli"):
            sv.depo_transfer(sid, 1, 2, 3, bugun, "L-01")
        sv.depo_transfer(sid, 1, 2, 3, bugun, "L-02")
        self.assertEqual((lot("L-02"), lot("L-02", 2)), (2, 3))
        sv.fatura_iptal(f["no"], "Lot testi")
        self.assertEqual(lot("L-01"), 10)
        sv.sayim_fisi(sid, 1, 9, bugun, "L-01")
        sv.fire_fisi("Fire", sid, 1, 1, bugun, "Kırık", "L-01")
        self.assertEqual(lot("L-01"), 8)
        with self.assertRaisesRegex(ValueError, "lot / seri no girilmeli"):
            sv.fire_fisi("Fire", sid, 1, 1, bugun, "Kırık")
        with self.assertRaisesRegex(ValueError, "lotsuz"):
            sv.lot_takip_kontrol(self.deneme_stok(), True)

    def test_kur_degerlemesi_acik_dovizli_kalemleri_degerler_ertesi_gun_ters_kayit(self):
        bugun = date.today()
        m, t = self.yeni_cari("M-KDG"), self.yeni_cari("T-KDG", "Tedarikçi (Satıcı)")
        f = self._fatura(miktar=10, fiyat=10, cari_id=m, doviz="USD", kur=30)  # 120 $ = 3.600 ₺
        usd = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'USD'")
        sv.finans_fis("Tahsilat", "B", usd, 60, bugun, m, kapat=f["no"], kur=30)  # yarısı, kur farkı yok
        a = {"tip": "A", "cari_id": t, "tarih": bugun, "depo_id": 1, "doviz": "EUR", "kur": 35}
        sv.fatura_kaydet(a, [{"stok_id": self.deneme_stok(), "miktar": 1, "birim_fiyat": 100, "kdv_oran": 20}])
        with self.assertRaises(ValueError):
            sv.kur_degerleme(bugun, {"USD": 0})
        onizleme = sv.kur_degerleme(bugun, {"USD": 32, "EUR": 36}, kaydet=False)
        self.assertEqual(db.val("SELECT COUNT(*) FROM kur_degerleme"), 0)
        satir = {x["belge_no"]: x for x in onizleme if x["tur"] == "cari"}
        self.assertEqual((satir[f["no"]]["doviz_tutar"], satir[f["no"]]["tutar"]), (60, 120))  # 60 $ × (32 - 30)
        self.assertEqual((satir[a["no"]]["doviz_tutar"], satir[a["no"]]["tutar"]), (120, -120))  # borcumuz arttı
        banka = next(x for x in onizleme if x["banka_id"] == usd)
        self.assertEqual(banka["tutar"], banka["doviz_tutar"] * 32 - banka["defter_tl"])
        no, _ = sv.kur_degerleme(bugun, {"USD": 32, "EUR": 36})
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.kur_degerleme(bugun, {"USD": 33})
        sv.muhasebelestir()
        satirlar = lambda n: db.q("SELECT tarih, hesap_kod, cari_id, borc, alacak FROM yevmiye WHERE fis_no = ?", n)  # noqa: E731
        ileri, ters = satirlar(no), satirlar(f"{no}-T")
        self.assertIn({"tarih": bugun, "hesap_kod": "120", "cari_id": m, "borc": 120, "alacak": 0}, ileri)
        self.assertIn({"tarih": bugun, "hesap_kod": "320", "cari_id": t, "borc": 0, "alacak": 120}, ileri)
        self.assertIn({"tarih": bugun + timedelta(days=1), "hesap_kod": "120", "cari_id": m, "borc": 0, "alacak": 120}, ters)
        self.assertEqual(sum(r["borc"] - r["alacak"] for r in ileri + ters if r["hesap_kod"] in ("646", "656")), 0)
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])
        sv.kur_degerleme_sil(no)
        sv.muhasebelestir()
        self.assertEqual(satirlar(no), [])

    def test_kur_gecmisi_hareket_tarihindeki_kurla_degerler(self):
        bugun = date.today()
        d1, d2 = bugun - timedelta(days=2), bugun - timedelta(days=1)
        guncel = db.val("SELECT kur FROM doviz_kur WHERE doviz = 'USD'")

        def geri():
            db.conn().execute("DELETE FROM doviz_kur_gecmis")
            db.conn().execute("UPDATE doviz_kur SET kur = ? WHERE doviz = 'USD'", guncel)
            db.conn().commit()
        geri()
        self.addCleanup(geri)
        self.assertEqual(sv.kur_bulucu()("USD", d1), guncel)  # geçmiş yoksa güncel kur
        self.assertEqual(sv.kur_bulucu()("XYZ", d1), 0)  # kuru olmayan döviz: 0 (fiş "kur girilmeli" der)
        with db.tx() as c:
            c.execute("INSERT INTO doviz_kur_gecmis VALUES ('USD', ?, 30), ('USD', ?, 33)", d1, d2)
        bul = sv.kur_bulucu()
        self.assertEqual([bul("USD", d1 - timedelta(days=40)), bul("USD", d1), bul("USD", d2), bul("USD", bugun),
                          bul("TRY", d1)], [30, 30, 33, 33, 1])  # ilk kayıttan önce: ilk kayıt
        sv.kur_kaydet("USD", 36)
        self.assertEqual((sv.kur_bulucu()("USD", bugun), sv.kur_bulucu()("USD", d2)), (36, 33))
        usd = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'USD'")
        no = sv.finans_fis("Tahsilat", "B", usd, 100, d1)  # carisiz, kur girilmedi: fiş tarihindeki kur
        self.assertIn("× 30", db.val("SELECT aciklama FROM finans_hareket WHERE belge_no = ?", no))
        sv.muhasebelestir()
        tl102 = lambda: db.val("SELECT SUM(borc) FROM yevmiye WHERE fis_no = ? AND hesap_kod = '102'", no)  # noqa: E731
        self.assertEqual(tl102(), 3000)
        sv.kur_kaydet("USD", 40)  # bugünkü kur değişse de geçmiş hareketin TL karşılığı değişmez
        sv.muhasebelestir()
        self.assertEqual(tl102(), 3000)
        banka = next(x for x in sv.kur_degerleme(bugun, {"USD": 40}, kaydet=False) if x["banka_id"] == usd)
        self.assertEqual(banka["tutar"], banka["degerli_tl"] - banka["defter_tl"])
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])

    def test_irsaliyeli_alista_maliyet_yalniz_faturalanan_satira_yazilir_iptalde_geri_doner(self):
        bugun = date.today()
        t = self.yeni_cari("T-IRM", "Tedarikçi (Satıcı)")
        sid = db.save("stok", {"kod": "IRM-1", "ad": "İrsaliye maliyet", "birim": "Adet"})
        belge = lambda: {"tip": "A", "cari_id": t, "tarih": bugun, "depo_id": 1}  # noqa: E731
        i = belge()
        sv.irsaliye_kaydet(i, [{"stok_id": sid, "miktar": 10, "birim_fiyat": 10, "kdv_oran": 20},
                               {"stok_id": sid, "miktar": 10, "birim_fiyat": 20, "kdv_oran": 20}])  # aynı stok iki satır
        ikinci = sv.aktar_satirlari("irsaliye", i["id"])[1]["irsaliye_satir_id"]
        fiyat = lambda: [r["birim_fiyat"] for r in db.q(  # noqa: E731
            "SELECT birim_fiyat FROM stok_hareket WHERE belge_no = ? ORDER BY id", i["no"])]
        maliyet = lambda: db.val("SELECT birim_maliyet FROM stok WHERE id = ?", sid)  # noqa: E731
        self.assertEqual((fiyat(), maliyet()), ([10, 20], 15))
        f = belge()
        satir = lambda p: [{"stok_id": sid, "miktar": 10, "birim_fiyat": p, "kdv_oran": 20,  # noqa: E731
                            "irsaliye_satir_id": ikinci}]
        sv.fatura_kaydet(f, satir(26))
        self.assertEqual((fiyat(), maliyet()), ([10, 26], 18))  # ilk satır irsaliye fiyatında kalır
        sv.fatura_kaydet({**belge(), "id": f["id"]}, satir(30))  # düzenleme
        self.assertEqual((fiyat(), maliyet()), ([10, 30], 20))
        sv.fatura_iptal(f["no"], "test")
        self.assertEqual((fiyat(), maliyet()), ([10, 20], 15))  # iptalde irsaliye fiyatına döner

    def test_fatura_secilmeden_yapilan_tahsilat_dovizli_faturada_kur_farki_yazar(self):
        m = self.yeni_cari("M-FKF")
        tl_f = self._fatura(miktar=1, fiyat=1000, cari_id=m)  # 1.200 ₺, önce kapanır (FIFO)
        usd_f = self._fatura(miktar=1, fiyat=100, cari_id=m, doviz="USD", kur=30)  # 120 $ = 3.600 ₺
        no = sv.finans_fis("Tahsilat", "K", 1, 1200 + 120 * 32, date.today(), m, kur=32)  # fatura seçilmedi
        kf = db.one("SELECT * FROM kur_farki WHERE odeme_no = ?", no)
        self.assertEqual((kf["fatura_no"], kf["doviz_tutar"], kf["tutar"]), (usd_f["no"], 120, 240))
        self.assertEqual([sv.kalem(n)["kalan"] for n in (tl_f["no"], usd_f["no"])], [0, 0])
        self.assertEqual(self.bakiye(m), 0)
        m2 = self.yeni_cari("M-FKF2")  # kısmi ödeme: yalnız ödenen döviz için fark
        f2 = self._fatura(miktar=1, fiyat=100, cari_id=m2, doviz="USD", kur=30)
        no2 = sv.finans_fis("Tahsilat", "K", 1, 60 * 32, date.today(), m2, kur=32)
        self.assertEqual(db.one("SELECT doviz_tutar, tutar FROM kur_farki WHERE odeme_no = ?", no2),
                         {"doviz_tutar": 60, "tutar": 120})
        self.assertEqual(self.bakiye(m2), 120 * 30 + 120 - 60 * 32)  # kalan 60 $ fatura kuruyla açık
        self.assertTrue(f2)

    def test_baglanti_ayari_dosyaya_sifreli_yazilir_ve_sinanir(self):
        yol = Path(tempfile.mkdtemp()) / "kalemra.ini"
        self.addCleanup(shutil.rmtree, yol.parent, True)
        self.assertEqual(db.ayar_oku(yol), db.VARSAYILAN)  # dosya yok: varsayılanlar
        for hatali, mesaj in (({"sunucu": ""}, "Sunucu"), ({"veritabani": "ERP; DROP"}, "Veritabanı adı"),
                              ({"kimlik": "sql", "kullanici": ""}, "kullanıcı adı")):
            with self.assertRaisesRegex(ValueError, mesaj):
                db.ayar_kaydet({**db.VARSAYILAN, **hatali}, yol)
        a = {"sunucu": r"SRV\SQLEXPRESS", "veritabani": "ERP_X", "kimlik": "sql", "kullanici": "kalemra",
             "sifre": "Gizli}Sifre;1"}
        db.ayar_kaydet(a, yol)
        self.assertNotIn("Gizli", yol.read_text(encoding="utf-8"))  # şifre DPAPI ile
        self.assertEqual(db.ayar_oku(yol), a)
        self.assertIn("PWD={Gizli}}Sifre;1}", db._baglanti_metni(a, a["sunucu"], "master"))  # ; ve } kaçışlı
        db.ayar_kaydet({**a, "kimlik": "windows"}, yol)
        self.assertEqual({k: v for k, v in db.ayar_oku(yol).items() if k in ("kullanici", "sifre")},
                         {"kullanici": "", "sifre": ""})
        self.assertEqual(db.baglanti_dene(db._ayar), (db.val("SELECT SERVERPROPERTY('ProductVersion')"), True))
        with self.assertRaises(Exception):  # yanlış SQL kullanıcısı
            db.baglanti_dene({**db._ayar, "kimlik": "sql", "kullanici": "kalemra_olmayan", "sifre": "x"})

    def test_gece_yedegi_logu_ortak_veri_klasorune_yazilir(self):
        import gece_yedek  # paketlenmiş programda KALEMRA.exe --gece-yedek bu modülü yükler
        kl = Path(tempfile.mkdtemp()) / "KALEMRA"
        self.addCleanup(shutil.rmtree, kl.parent, True)
        with mock.patch.object(db, "VERI", kl):
            gece_yedek.yaz("deneme")
        self.assertTrue((kl / "gece_yedek.log").read_text(encoding="utf-8").rstrip().endswith("deneme"))

    def test_belgeler_dengeli_yevmiyeye_doner_ve_cari_kasa_ile_tutar(self):
        f = self._fatura(miktar=10, fiyat=100)  # 1.000 + 200 KDV
        sv.muhasebelestir()
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye GROUP BY fis_no HAVING SUM(borc) <> SUM(alacak)"), [])
        fis = {(r["hesap_kod"], r["borc"], r["alacak"]) for r in db.q(
            "SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = ? AND hesap_kod <> '621' "
            "AND hesap_kod <> '153'", f["no"])}
        self.assertEqual(fis, {("120", 1200, 0), ("600", 0, 1000), ("391", 0, 200)})
        self.assertEqual(db.q("""SELECT c.id FROM v_cari c OUTER APPLY (SELECT SUM(borc - alacak) b FROM yevmiye
                                 WHERE cari_id = c.id) y WHERE c.bakiye <> ISNULL(y.b, 0)"""), [])
        self.assertEqual(db.val("SELECT SUM(bakiye) FROM v_kasa"),
                         db.val("SELECT SUM(borc - alacak) FROM yevmiye WHERE hesap_kod = '100'"))
        b = sv.bilanco(date.today())
        self.assertEqual(b["aktif"], b["pasif"])
        gt = {r["kalem"]: r["tutar"] for r in sv.gelir_tablosu(date(date.today().year, 1, 1), date.today())}
        self.assertEqual(gt["DÖNEM KÂRI / ZARARI"], b["donem_kari"])
        sv.fatura_iptal(f["no"], "Test iptali")
        sv.muhasebelestir()
        self.assertFalse(db.val("SELECT COUNT(*) FROM yevmiye WHERE fis_no = ? AND hesap_kod = '600'", f["no"]))

    def test_donem_devri_kapanis_ve_acilis_fisleriyle_bakiyeleri_devreder(self):
        sv.donem_ekle("Test 2021", date(2021, 1, 1), date(2021, 12, 31))
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM yevmiye WHERE YEAR(tarih) IN (2021, 2022)"),
                                 db.conn().execute("DELETE FROM donem WHERE YEAR(baslangic) IN (2021, 2022)"),
                                 db.conn().commit()))
        sv.mahsup_kaydet(date(2021, 3, 1), [{"hesap_kod": "100", "borc": 1000}, {"hesap_kod": "600", "alacak": 1000}])
        sv.mahsup_kaydet(date(2021, 4, 1), [{"hesap_kod": "770", "borc": 300}, {"hesap_kod": "100", "alacak": 300}])
        son = date(2021, 12, 31)
        once = (sv.bilanco(son), sv.gelir_tablosu(date(2021, 1, 1), son), sv.mizan(date(2021, 1, 1), son))
        with self.assertRaisesRegex(ValueError, "bitmedi"):
            sv.donem_devri(date.today().year)
        r = sv.donem_devri(2021)
        self.assertEqual(r["sonuc"], 700)
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.donem_devri(2021)
        self.assertEqual((sv.bilanco(son), sv.gelir_tablosu(date(2021, 1, 1), son)), once[:2])  # kapanış öncesi görünüm
        self.assertEqual(sv.mizan(date(2021, 1, 1), son), once[2])
        kalan = db.q("""SELECT hesap_kod FROM yevmiye WHERE YEAR(tarih) = 2021 GROUP BY hesap_kod, cari_id
                        HAVING SUM(borc - alacak) <> 0""")
        self.assertEqual(kalan, [])  # 31.12 kapanıştan sonra her hesap sıfır
        acilis = {x["hesap_kod"]: x["borc"] - x["alacak"] for x in db.q(
            "SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = 'ACL-2022'")}
        self.assertEqual((acilis["100"], acilis["570"]), (700, -700))
        self.assertNotIn("590", acilis)
        self.assertEqual(db.q("SELECT fis_no FROM yevmiye WHERE YEAR(tarih) IN (2021, 2022) GROUP BY fis_no "
                              "HAVING SUM(borc) <> SUM(alacak)"), [])
        self.assertEqual(db.val("SELECT durum FROM donem WHERE ad = 'Test 2021'"), "KAPALI")
        self.assertTrue(db.val("SELECT COUNT(*) FROM donem WHERE ad = '2022 Mali Yılı'"))
        b = sv.bilanco(date(2022, 1, 1))
        self.assertEqual((b["aktif"], b["pasif"]), (700, 700))  # açılışla çift sayım yok
        with self.assertRaisesRegex(ValueError, "devri"):
            sv.mahsup_sil("KPN-2021")

    def test_mahsup_fisi_dengeli_olmali_ve_kapali_donemde_silinemez(self):
        with self.assertRaisesRegex(ValueError, "dengesiz"):
            sv.mahsup_kaydet(date.today(), [{"hesap_kod": "770", "borc": 100}, {"hesap_kod": "100", "alacak": 90}])
        with self.assertRaisesRegex(ValueError, "tanımlı"):
            sv.mahsup_kaydet(date.today(), [{"hesap_kod": "999", "borc": 1}, {"hesap_kod": "100", "alacak": 1}])
        with self.assertRaisesRegex(ValueError, "yalnızca borç"):
            sv.mahsup_kaydet(date.today(), [{"hesap_kod": "770", "borc": 1, "alacak": 1},
                                            {"hesap_kod": "100", "alacak": 0}])
        bas = date(date.today().year, 1, 1)
        once = {r["kalem"]: r["tutar"] for r in sv.gelir_tablosu(bas, date.today())}
        no = sv.mahsup_kaydet(date.today(), [{"hesap_kod": "770", "borc": 250}, {"hesap_kod": "100", "alacak": 250}],
                              "Kira tahakkuku")
        self.assertTrue(no.startswith("MHS-"))
        sonra = {r["kalem"]: r["tutar"] for r in sv.gelir_tablosu(bas, date.today())}
        self.assertEqual(sonra["E. FAALİYET GİDERLERİ (-)"], once["E. FAALİYET GİDERLERİ (-)"] - 250)
        self.assertEqual(sonra["DÖNEM KÂRI / ZARARI"], once["DÖNEM KÂRI / ZARARI"] - 250)
        sv.muhasebelestir()  # yeniden kurulum elle fişe dokunmaz
        self.assertEqual(db.val("SELECT SUM(borc) FROM yevmiye WHERE fis_no = ?", no), 250)
        m = {r["kod"]: r for r in sv.mizan(bas, date.today())}
        self.assertEqual(sum(r["borc"] for r in m.values()), sum(r["alacak"] for r in m.values()))
        with self.assertRaisesRegex(ValueError, "otomatik"):
            sv.mahsup_sil(db.val("SELECT TOP 1 fis_no FROM yevmiye WHERE kaynak = 'OTO'"))
        sv.donem_ekle("Test 2020", date(2020, 1, 1), date(2020, 12, 31))
        did = db.val("SELECT id FROM donem WHERE ad = 'Test 2020'")
        try:
            eski = sv.mahsup_kaydet(date(2020, 6, 1), [{"hesap_kod": "100", "borc": 5}, {"hesap_kod": "500", "alacak": 5}])
            sv.donem_durum(did, False)
            with self.assertRaisesRegex(ValueError, "kapalı"):
                sv.mahsup_sil(eski)
        finally:
            db.conn().execute("DELETE FROM yevmiye WHERE tarih BETWEEN '2020-01-01' AND '2020-12-31'")
            db.conn().execute("DELETE FROM donem WHERE id = ?", did)
            db.conn().commit()
        sv.mahsup_sil(no)
        self.assertFalse(db.val("SELECT COUNT(*) FROM yevmiye WHERE fis_no = ?", no))

    def ebelge_ortam(self, ticari=False):
        klasor = tempfile.mkdtemp()
        for k, v in (("e_aktif", True), ("e_klasor", klasor), ("e_ticari", ticari)):
            sv.param_kaydet(k, v)
        self.addCleanup(shutil.rmtree, klasor, True)
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM parametre WHERE anahtar LIKE 'e[_]%'"),
                                 db.conn().commit()))
        return klasor

    def test_efatura_earsiv_gonderimi_kurallari_ve_ubl(self):
        klasor = self.ebelge_ortam(ticari=True)
        m = self.yeni_cari("M-EFT")
        db.save("cari", {"vergi_no": "1234567890", "adres": "Merkez Mah. 1 Kadıköy / İstanbul",
                         "e_fatura_etiket": "urn:mail:defaultpk@example.com"}, m)
        f = self._fatura(miktar=2, fiyat=100, cari_id=m)
        with self.assertRaisesRegex(ValueError, "kesinleştirin"):
            sv.efatura_gonder(f["no"])
        sv.fatura_kesinlestir(f["no"])
        gib = sv.efatura_gonder(f["no"])
        self.assertRegex(gib, rf"^NXF{date.today().year}\d{{9}}$")
        e = db.one("SELECT * FROM ebelge WHERE gib_no = ?", gib)
        self.assertEqual((e["tur"], e["senaryo"], e["durum"]), ("e-Fatura", "TICARIFATURA", "Yanıt Bekliyor"))
        self.assertTrue(Path(klasor, "e-Fatura", f"{gib}.xml").exists())
        x = ET.fromstring(e["xml"])
        ns = {"cbc": ebelge.NS["cbc"], "cac": ebelge.NS["cac"]}
        self.assertEqual(x.tag, "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice")
        self.assertEqual(x.find("cbc:UUID", ns).text, str(e["ettn"]).lower())
        self.assertEqual(Decimal(x.find("cac:LegalMonetaryTotal/cbc:PayableAmount", ns).text), 240)
        self.assertEqual(x.find("cac:AccountingCustomerParty//cbc:ID", ns).text, "1234567890")
        with self.assertRaisesRegex(ValueError, "zaten"):
            sv.efatura_gonder(f["no"])
        with self.assertRaisesRegex(ValueError, "reddetmedikçe"):
            sv.fatura_iptal(f["no"], "Test")
        with self.assertRaisesRegex(ValueError, "Red nedeni"):
            sv.ebelge_yanit(e["id"], False)
        sv.ebelge_yanit(e["id"], False, "Fiyat hatalı")
        sv.fatura_iptal(f["no"], "Alıcı reddetti")  # reddedilen e-Fatura iptal edilebilir
        # etiketsiz cari: e-Arşiv; iptal e-belgeyi de iptal eder
        a = self._fatura(cari_id=db.val("SELECT id FROM cari WHERE kod = 'M-10024'"))
        sv.fatura_kesinlestir(a["no"])
        arsiv = sv.efatura_gonder(a["no"])
        self.assertTrue(arsiv.startswith("NXA"))
        self.assertEqual(db.val("SELECT durum FROM ebelge WHERE gib_no = ?", arsiv), "Gönderildi")
        sv.fatura_iptal(a["no"], "Test")
        self.assertEqual(db.val("SELECT durum FROM ebelge WHERE gib_no = ?", arsiv), "İptal")

    def test_gonderilemeyen_ebelge_ayni_numarayla_yeniden_gonderilir(self):
        klasor = self.ebelge_ortam()
        engel = Path(klasor, "dosya")
        engel.write_text("klasör değil")
        sv.param_kaydet("e_klasor", str(engel))  # yazılamayan klasör
        f = self._fatura()
        sv.fatura_kesinlestir(f["no"])
        with self.assertRaisesRegex(ValueError, "gönderilemedi"):
            sv.efatura_gonder(f["no"])
        e = db.one("SELECT id, gib_no, ettn, durum FROM ebelge WHERE belge_no = ?", f["no"])
        self.assertEqual(e["durum"], "Hata")
        sv.param_kaydet("e_klasor", klasor)
        self.assertEqual(sv.ebelge_yeniden_gonder(e["id"]), e["gib_no"])
        self.assertEqual(db.val("SELECT ettn FROM ebelge WHERE id = ?", e["id"]), e["ettn"])
        self.assertEqual(db.val("SELECT durum FROM ebelge WHERE id = ?", e["id"]), "Gönderildi")
        sv.param_kaydet("e_aktif", False)
        g = self._fatura()
        sv.fatura_kesinlestir(g["no"])
        with self.assertRaisesRegex(ValueError, "kapalı"):
            sv.efatura_gonder(g["no"])

    def test_eirsaliye_etiket_ve_sevk_bilgisi_ister_sonra_kilitlenir(self):
        self.ebelge_ortam()
        m = self.yeni_cari("M-EIR")
        db.save("cari", {"vergi_no": "1234567890", "adres": "Sanayi Sit. Çiğli / İzmir"}, m)
        i = {"tip": "S", "cari_id": m, "tarih": date.today(), "depo_id": 1}
        satir = [{"stok_id": self.deneme_stok(), "miktar": 2, "birim_fiyat": 10, "kdv_oran": 20}]
        sv.irsaliye_kaydet(i, satir)
        with self.assertRaisesRegex(ValueError, "mükellefi değil"):
            sv.eirsaliye_gonder(i["no"], "34ABC123", "Ali Veli", "12345678901")
        db.save("cari", {"e_irsaliye_etiket": "urn:mail:irsaliyepk@example.com"}, m)
        with self.assertRaisesRegex(ValueError, "plaka"):
            sv.eirsaliye_gonder(i["no"], "ABC", "Ali Veli", "12345678901")
        with self.assertRaisesRegex(ValueError, "TCKN"):
            sv.eirsaliye_gonder(i["no"], "34ABC123", "Ali Veli", "1234567890")
        gib = sv.eirsaliye_gonder(i["no"], "34 abc 123", "Ali Veli", "12345678901")
        x = ET.fromstring(db.val("SELECT xml FROM ebelge WHERE gib_no = ?", gib))
        ns = {"cbc": ebelge.NS["cbc"]}
        self.assertEqual(x.find(".//cbc:LicensePlateID", ns).text, "34ABC123")
        self.assertEqual(x.find(".//cbc:DeliveredQuantity", ns).text, "2")
        with self.assertRaisesRegex(ValueError, "değiştirilemez"):
            sv.irsaliye_kaydet(i, satir)

    def test_hatali_girislerde_hesap_kilitlenir_ve_loglanir(self):
        admin = sv.kullanici
        uid = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'ali'")
        hash_ = db.val("SELECT sifre_hash FROM kullanici WHERE id = ?", uid)
        try:
            for _ in range(sv.KILIT_DENEME):
                self.assertIsNone(sv.login("ali", "yanlis"))
            with self.assertRaisesRegex(PermissionError, "kilitli"):
                sv.login("ali", "123456")  # doğru şifre de kilitte reddedilir
            self.assertGreaterEqual(db.val("SELECT COUNT(*) FROM islem_log WHERE kullanici_id = ? AND "
                                           "durum = N'Başarısız'", uid), sv.KILIT_DENEME + 1)
            self.assertIsNone(sv.login("yok-boyle-biri", "x"))
            sv.kullanici = admin
            sv.sifre_sifirla(uid, "gecici12")  # yönetici sıfırlayınca kilit açılır
            self.assertTrue(sv.login("ali", "gecici12"))
        finally:
            db.save("kullanici", {"sifre_hash": hash_, "sifre_degismeli": False, "hatali_giris": 0,
                                  "kilit_bitis": None}, uid)
            sv.kullanici = admin

    def test_depo_yetkisi_kisitli_kullanici_baska_depoda_islem_yapamaz(self):
        admin = sv.kullanici
        sid = self.deneme_stok()
        try:
            sv.depo_yetki_kaydet(admin["id"], [2])
            self.assertEqual(sv.izinli_depolar(), [2])
            with self.assertRaisesRegex(PermissionError, "işlem yetkiniz yok"):
                self._fatura()  # depo 1
            with self.assertRaisesRegex(PermissionError, "işlem yetkiniz yok"):
                sv.depo_transfer(sid, 1, 2, 1, date.today())
            with self.assertRaisesRegex(PermissionError, "işlem yetkiniz yok"):
                sv.sayim_fisi(sid, 1, 5, date.today())
        finally:
            sv.depo_yetki_kaydet(admin["id"], [])
        self.assertIsNone(sv.izinli_depolar())
        self._fatura()  # kısıt kalkınca tüm depolar

    def test_yedekten_geri_yukleme_ve_otomatik_yedek(self):
        yollar = [sv.yedek_al()]
        self.addCleanup(lambda: [sil_yedek(y) for y in yollar])
        isaret = sv.yeni_no("FT")
        self._fatura(no=isaret)  # yedekten sonra kesilen fatura
        self.assertTrue(db.one("SELECT id FROM fatura WHERE no = ?", isaret))
        yollar.append(sv.geri_yukle(yollar[0]))
        self.assertIsNone(db.one("SELECT id FROM fatura WHERE no = ?", isaret))  # yedekteki hale döndü
        self.assertTrue(next(y["var"] for y in sv.yedekler() if y["yol"] == yollar[1]))  # önceki halin güvenlik yedeği
        self.assertEqual(db.val("SELECT COUNT(*) FROM schema_surum"),
                         len(list((Path(sv.__file__).parent / "migrations").glob("*.sql"))))
        self.assertIsNone(sv.oto_yedek())  # son yedek yeni: tekrar alınmaz
        with self.assertRaisesRegex(ValueError, "okunamadı"):
            sv.geri_yukle(r"C:\yok\boyle.bak")

    def test_pasif_kullanici_giris_yapamaz(self):
        uid = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'ali'")
        with self.assertRaises(ValueError):
            sv.kullanici_aktif(sv.kullanici["id"], False)  # kendini pasife alamaz
        admin = sv.kullanici
        try:
            sv.kullanici_aktif(uid, False)
            self.assertIsNone(sv.login("ali", "123456"))
            sv.kullanici_aktif(uid, True)
            ali = sv.login("ali", "123456")
            self.assertTrue(sv.yetkili("Stok & Depo"))
            db.conn().execute("UPDATE kullanici SET aktif = 0 WHERE id = ?", uid)  # oturum açıkken pasife alındı
            db.conn().commit()
            self.assertFalse(sv.yetkili("Stok & Depo"))  # açık oturum artık işlem yapamaz
            with self.assertRaises(PermissionError):
                sv.depo_transfer(1, 1, 2, 1, date.today())
        finally:
            db.conn().execute("UPDATE kullanici SET aktif = 1 WHERE id = ?", uid)
            db.conn().commit()
            sv.kullanici = admin

    # --- Veri bütünlüğü: numara, eşzamanlı kayıt, dönem, kesinleştirme, iptal ---
    def test_teklif_siparise_aktarilir_reddedilen_ve_suresi_dolan_aktarilamaz(self):
        sid, m = self.deneme_stok(), db.val("SELECT id FROM cari WHERE kod = 'M-10024'")
        t = self._belge("teklif", {"tip": "S", "cari_id": m}, [{"stok_id": sid, "miktar": 10, "birim_fiyat": 50}])
        t_id = db.val("SELECT id FROM teklif WHERE no = ?", t["no"])
        self.assertEqual(self._durum("teklif", t_id), "Açık")
        sat = sv.aktar_satirlari("teklif", t_id)
        sat[0]["miktar"] = 4
        self._belge("siparis", {"tip": "S", "cari_id": m}, sat)
        self.assertEqual(self._durum("teklif", t_id), "Kısmi Siparişleşti")
        self._belge("siparis", {"tip": "S", "cari_id": m}, sv.aktar_satirlari("teklif", t_id))
        self.assertEqual(self._durum("teklif", t_id), "Siparişleşti")
        with self.assertRaisesRegex(ValueError, "reddedilemez"):
            sv.teklif_reddet(t["no"], "geç kaldı")
        r = self._belge("teklif", {"tip": "S", "cari_id": m}, [{"stok_id": sid, "miktar": 1, "birim_fiyat": 50}])
        r_id = db.val("SELECT id FROM teklif WHERE no = ?", r["no"])
        with self.assertRaises(ValueError):
            sv.teklif_reddet(r["no"], " ")
        sv.teklif_reddet(r["no"], "Fiyat yüksek bulundu")
        self.assertEqual(self._durum("teklif", r_id), "Reddedildi")
        with self.assertRaisesRegex(ValueError, "reddedil"):
            self._belge("siparis", {"tip": "S", "cari_id": m}, [{**sv.aktar_satirlari("teklif", r_id)[0]}])
        with self.assertRaisesRegex(ValueError, "reddedildi"):
            sv.teklif_kaydet({**r, "id": r_id}, [{"stok_id": sid, "miktar": 2, "birim_fiyat": 40}])
        e = self._belge("teklif", {"tip": "S", "cari_id": m}, [{"stok_id": sid, "miktar": 1, "birim_fiyat": 50}])
        e_id = db.val("SELECT id FROM teklif WHERE no = ?", e["no"])
        db.conn().execute("UPDATE teklif SET gecerlilik = DATEADD(DAY, -1, CAST(GETDATE() AS DATE)) WHERE id = ?", e_id)
        db.conn().commit()
        self.assertEqual(self._durum("teklif", e_id), "Süresi Doldu")
        with self.assertRaises(ValueError):
            self._belge("siparis", {"tip": "S", "cari_id": m}, sv.aktar_satirlari("teklif", e_id))

    def test_tedarikci_teklif_karsilastirmasi_en_uygun_net_fiyati_one_alir(self):
        sid = self.deneme_stok()
        for kod, fiyat, isk in (("TK-1", 100, 0), ("TK-2", 110, 20)):  # 100 ile 88 net
            c = db.save(
                "cari", {"kod": kod, "unvan": f"Teklif Tedarikçisi {kod}", "tur": "Tedarikçi (Satıcı)"})
            self._belge("teklif", {"tip": "A", "cari_id": c},
                        [{"stok_id": sid, "miktar": 5, "birim_fiyat": fiyat, "isk": isk}])
        r = [x for x in sv.teklif_karsilastirma() if x["kod"] == "T-STK" and x["unvan"].startswith("Teklif Ted")]
        self.assertEqual([x["unvan"][-4:] for x in sorted(r, key=lambda x: x["sira"])], ["TK-2", "TK-1"])
        self.assertEqual(r[0]["sira"] if r[0]["unvan"].endswith("TK-2") else r[1]["sira"], 1)

    def test_fiyat_listesi_cariye_gore_fiyat_ve_iskonto_verir(self):
        sid, m = self.deneme_stok(), db.val("SELECT id FROM cari WHERE kod = 'M-10024'")
        lid = sv.fiyat_listesi_kaydet({"ad": "Bayi Listesi", "tip": "S", "aktif": True},
                                      [{"stok_id": sid, "fiyat": 75, "isk": 5}])
        self.assertIsNone(sv.liste_fiyati(m, sid, "S"))  # cariye atanmadı
        db.save("cari", {"fiyat_listesi_id": lid}, m)
        self.assertEqual(sv.liste_fiyati(m, sid, "S"), (75, 5))
        self.assertIsNone(sv.liste_fiyati(m, sid, "A"))  # alış belgesinde satış listesi kullanılmaz
        sv.fiyat_listesi_kaydet({"ad": "Bayi Listesi", "tip": "S", "aktif": False}, None, lid)
        self.assertIsNone(sv.liste_fiyati(m, sid, "S"))
        with self.assertRaises(ValueError):
            sv.fiyat_listesi_kaydet({"ad": "X", "tip": "S"}, [{"stok_id": sid, "fiyat": 1, "isk": 150}], lid)
        db.save("cari", {"fiyat_listesi_id": None}, m)

    def test_fire_ve_sarf_fisi_stoktan_duser_ve_gidere_yazilir(self):
        sid = db.save("stok", {"kod": "FS-1", "ad": "Fire Stok", "birim": "Adet"})
        db.conn().execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, birim_fiyat) "
                          "VALUES (?, 1, '2026-01-01', 'DEVIR', N'Açılış', 100, 10)", sid)
        db.conn().commit()
        once = db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ?", sid)
        with self.assertRaises(ValueError):
            sv.fire_fisi("Fire", sid, 1, 3, date.today(), "  ")
        with self.assertRaises(ValueError):
            sv.fire_fisi("Fire", sid, 1, 10 ** 9, date.today(), "Fazla")  # eksi stok
        f = sv.fire_fisi("Fire", sid, 1, 3, date.today(), "Kırıldı")
        s = sv.fire_fisi("Sarf", sid, 1, 2, date.today(), "Bakımda kullanıldı")
        self.assertEqual(db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ?", sid), once - 5)
        sv.muhasebelestir()
        fis = lambda no: {(r["hesap_kod"], r["borc"], r["alacak"]) for r in db.q(  # noqa: E731
            "SELECT hesap_kod, borc, alacak FROM yevmiye WHERE fis_no = ?", no)}
        self.assertEqual(fis(f), {("659", 30, 0), ("153", 0, 30)})
        self.assertEqual(fis(s), {("770", 20, 0), ("153", 0, 20)})

    def test_agirlikli_ortalama_maliyet_satis_maliyetine_ve_iptale_yansir(self):
        sid = db.save("stok", {"kod": "O6-STK", "ad": "Ortalama Stok", "birim": "Adet", "kdv": 20})
        ted, mus = (db.val("SELECT id FROM cari WHERE kod = ?", k) for k in ("T-20092", "M-10024"))
        kart = lambda: db.val("SELECT birim_maliyet FROM stok WHERE id = ?", sid)  # noqa: E731

        def belge(tip, miktar, fiyat):
            h = {"tip": tip, "cari_id": ted if tip == "A" else mus, "tarih": date.today(), "depo_id": 1}
            sv.fatura_kaydet(h, [{"stok_id": sid, "miktar": miktar, "birim_fiyat": fiyat, "kdv_oran": 20}])
            return h["no"]
        a1 = belge("A", 10, 100)
        self.assertEqual(kart(), 100)
        a2 = belge("A", 10, 130)
        self.assertEqual(kart(), 115)  # (10×100 + 10×130) / 20
        s1 = belge("S", 5, 200)
        self.assertEqual(db.val("SELECT maliyet FROM stok_hareket WHERE belge_no = ?", s1), 115)
        a3 = belge("A", 5, 85)
        self.assertEqual(kart(), 107.5)  # (15×115 + 5×85) / 20
        sv.muhasebelestir()
        self.assertEqual(db.val("SELECT borc FROM yevmiye WHERE fis_no = ? AND hesap_kod = '621'", s1), 575)
        self.assertEqual(db.val("SELECT vm.maliyet FROM v_satir_maliyet vm JOIN fatura_satir fs ON fs.id = "
                                "vm.fatura_satir_id JOIN fatura f ON f.id = fs.fatura_id WHERE f.no = ?", s1), 115)
        sv.fatura_iptal(s1, "Test iptali")  # ters kayıt satıştaki maliyetle (115) geri girer
        self.assertEqual(db.q("SELECT maliyet FROM stok_hareket WHERE belge_no = ? ORDER BY id", s1),
                         [{"maliyet": 115}, {"maliyet": 115}])
        self.assertEqual(kart(), 109)  # satış hiç olmamış gibi: (10×100 + 10×130 + 5×85) / 25
        sv.fatura_iptal(a3, "Test iptali")  # alış iptali ortalamayı geri alır
        self.assertEqual(kart(), 115)
        for no in (a2, a1):
            sv.fatura_iptal(no, "Test iptali")

    def test_excel_csv_ice_aktarma_dogrular_sonra_yazar(self):
        from kalemra import aktarim
        import zipfile
        d = tempfile.mkdtemp()
        try:
            yol = os.path.join(d, "stok.csv")
            with open(yol, "w", encoding="utf-8-sig") as f:
                f.write("Stok Kodu;Ürün Adı;Birim;KDV;Satış Fiyatı\nIA-1;Aktarılan 1;Adet;20;12,50\n"
                        "IA-2;Aktarılan 2;Koli;20;5\n")
            adet, yeni, hatalar = aktarim.onizle("stok", yol)
            self.assertEqual((adet, yeni, [n for n, _ in hatalar]), (1, 1, [3]))
            with self.assertRaisesRegex(ValueError, "hiçbir kayıt"):
                aktarim.aktar("stok", yol)
            self.assertIsNone(db.one("SELECT id FROM stok WHERE kod = 'IA-1'"))
            with open(yol, "w", encoding="utf-8-sig") as f:
                f.write("kod;ad;satis_fiyati\nIA-1;Aktarılan 1;12,50\nIA-2;Aktarılan 2;5\n")
            self.assertEqual(aktarim.aktar("stok", yol), 2)
            self.assertEqual(db.val("SELECT satis_fiyati FROM stok WHERE kod = 'IA-1'"), Decimal("12.50"))
            # en küçük xlsx: paylaşılan metin + sayı; açılış miktarı
            x = os.path.join(d, "acilis.xlsx")
            ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
            with zipfile.ZipFile(x, "w") as z:
                z.writestr("xl/sharedStrings.xml", f'<sst {ns}><si><t>Kod</t></si><si><t>Depo</t></si>'
                           f'<si><t>Miktar</t></si><si><t>IA-1</t></si></sst>')
                depo = db.val("SELECT ad FROM depo WHERE id = 1")
                z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>'
                           '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
                           f'<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2" t="inlineStr"><is><t>{depo}</t></is></c>'
                           '<c r="C2"><v>7.0</v></c></row></sheetData></worksheet>')
            self.assertEqual(aktarim.aktar("stok_acilis", x, date(date.today().year, 1, 1)), 1)
            self.assertEqual(db.val("SELECT SUM(giris) FROM stok_hareket h JOIN stok s ON s.id = h.stok_id "
                                    "WHERE s.kod = 'IA-1' AND h.belge_no = 'DEVIR'"), 7)
            with self.assertRaisesRegex(ValueError, "zaten var"):
                aktarim.aktar("stok_acilis", x, date(date.today().year, 1, 1))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def deneme_stok(self):
        if not db.one("SELECT id FROM stok WHERE kod = 'T-STK'"):
            sid = db.save("stok", {"kod": "T-STK", "ad": "Test Stok", "birim": "Adet"})
            db.conn().execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris) "
                              "VALUES (?, 1, '2026-01-01', 'DEVIR', N'Test açılış', 100000)", sid)
            db.conn().commit()
        return db.val("SELECT id FROM stok WHERE kod = 'T-STK'")

    def test_eksi_stok_kasa_banka_ve_risk_kurallari(self):
        sid = self.deneme_stok()
        mevcut = db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ? AND depo_id = 1", sid)
        with self.assertRaisesRegex(ValueError, "yeterli stok yok"):
            self._fatura(miktar=mevcut + 1)
        self.assertEqual(db.val("SELECT SUM(giris - cikis) FROM stok_hareket WHERE stok_id = ? AND depo_id = 1", sid),
                         mevcut)  # reddedilen fatura hiçbir hareket bırakmadı
        kasa = db.val("SELECT bakiye FROM v_kasa WHERE id = 1")
        with self.assertRaisesRegex(ValueError, "bakiyesi yetersiz"):
            sv.finans_fis("Ödeme", "K", 1, kasa + 1, date.today())
        b = db.one("SELECT id, bakiye, blokeli FROM v_banka WHERE blokeli > 0 AND doviz = 'TRY'")
        with self.assertRaisesRegex(ValueError, "kullanılabilir bakiye"):  # bloke düşülür
            sv.virman(("B", b["id"]), ("K", 1), b["bakiye"] - b["blokeli"] + 1, date.today())
        sv.param_kaydet("eksi_kasa", True)
        try:
            sv.finans_fis("Ödeme", "K", 1, kasa + 1, date.today())  # izinle geçer
        finally:
            sv.param_kaydet("eksi_kasa", False)
            sv.finans_fis("Tahsilat", "K", 1, kasa + 1, date.today())
        cari = db.one("SELECT id, bakiye, risk_limiti FROM v_cari WHERE kod = 'M-10024'")
        db.save("cari", {"risk_limiti": cari["bakiye"] + 50}, cari["id"])
        try:
            with self.assertRaisesRegex(ValueError, "aşımı onaylayın"):
                self._fatura(fiyat=100)
            self._fatura(fiyat=100, risk_onay=True)  # yetkili kullanıcı onaylayınca kaydedilir
        finally:
            db.save("cari", {"risk_limiti": cari["risk_limiti"]}, cari["id"])
        self.assertEqual(sv.param("talep_onay_limiti"), 100000)

    def _fatura(self, miktar=1, fiyat=100, **k):
        h = {"tip": "S", "no": sv.yeni_no("FT"), "cari_id": db.val("SELECT id FROM cari WHERE kod = 'M-10024'"),
             "tarih": date.today(), "depo_id": 1, **k}
        sv.fatura_kaydet(h, [{"stok_id": self.deneme_stok(), "miktar": miktar, "birim_fiyat": fiyat,
                              "kdv_oran": 20}])
        return h

    def test_ayni_oneri_numarasiyla_iki_yeni_fatura_birbirini_ezmez(self):
        oneri = sv.yeni_no("FT")  # iki kullanıcı ekranı aynı anda açtı
        a, b = self._fatura(fiyat=111, no=oneri), self._fatura(fiyat=222, no=oneri)
        self.assertEqual(a["no"], oneri)
        self.assertNotEqual(b["no"], oneri)
        self.assertEqual(db.val("SELECT genel_toplam FROM fatura WHERE no = ?", a["no"]), Decimal("133.20"))
        self.assertEqual(db.val("SELECT genel_toplam FROM fatura WHERE no = ?", b["no"]), Decimal("266.40"))
        self.assertEqual(sv.yeni_no("FT", yil=2025), "FT-2025-0001")  # yıl belge tarihinden

    def test_baskasinin_guncelledigi_belge_eski_halinden_kaydedilemez(self):
        h = self._fatura()
        ekran_a, ekran_b = dict(h), dict(h)  # iki kullanıcı aynı faturayı açtı
        satir = [{"stok_id": self.deneme_stok(), "miktar": 2, "birim_fiyat": 100, "kdv_oran": 20}]
        sv.fatura_kaydet(ekran_a, satir)
        with self.assertRaises(ValueError):
            sv.fatura_kaydet(ekran_b, satir)
        self.assertEqual(db.val("SELECT COUNT(*) FROM fatura WHERE no = ?", h["no"]), 1)
        self.assertTrue(db.val("SELECT COUNT(*) FROM islem_log WHERE belge = ? AND islem LIKE N'%güncellendi%'", h["no"]))

    def test_donem_ve_tarih_kurallari(self):
        for k, mesaj in (({"tarih": date.today() + timedelta(days=1)}, "ileri"),
                         ({"tarih": date(2019, 5, 5)}, "dönemine ait değil"),
                         ({"vade": date.today() - timedelta(days=1)}, "Vade")):
            with self.assertRaisesRegex(ValueError, mesaj):
                self._fatura(**k)
        h = self._fatura()
        did = db.val("SELECT id FROM donem WHERE ? BETWEEN baslangic AND bitis", date.today())
        sv.donem_durum(did, False)
        try:
            with self.assertRaisesRegex(ValueError, "kapalı"):
                self._fatura()
            with self.assertRaisesRegex(ValueError, "kapalı"):  # kapalı dönemdeki belge değiştirilemez
                sv.fatura_kaydet(h, [{"stok_id": self.deneme_stok(), "miktar": 9, "birim_fiyat": 1}])
            with self.assertRaisesRegex(ValueError, "kapalı"):
                sv.finans_fis("Tahsilat", "K", 1, 10, date.today())
            with self.assertRaisesRegex(ValueError, "kapalı"):
                sv.fatura_iptal(h["no"], "deneme")
        finally:
            sv.donem_durum(did, True)
        with self.assertRaises(ValueError):  # çakışan dönem
            sv.donem_ekle("Çakışan", date.today(), date.today())
        with self.assertRaises(ValueError):
            sv.sayim_fisi(self.deneme_stok(), 1, -1, date.today())
        with self.assertRaises(ValueError):
            self.cek_vade_once()

    def cek_vade_once(self):
        return sv.cek_kaydet({"tip": "Alınan", "cari_id": 1, "tarih": date.today(),
                              "vade": date.today() - timedelta(days=1), "tutar": 1})

    def test_kesinlesen_fatura_degismez_iptal_hareketleri_ters_kapatir(self):
        h, sid = self._siparis(kalemler=(("STK-01041", 5),))
        stok_once = self.stok("STK-01041")["miktar"]
        cari_once = db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"])
        f = self._belge("fatura", h, sv.aktar_satirlari("siparis", sid))
        self.assertEqual(self._durum("siparis", sid), "Tamamlandı")
        sv.fatura_kesinlestir(f["no"])
        with self.assertRaisesRegex(ValueError, "Kesinleşti"):
            sv.fatura_kaydet(f, [{"stok_id": self.stok("STK-01041")["id"], "miktar": 1, "birim_fiyat": 1}])
        with self.assertRaises(ValueError):
            sv.fatura_iptal(f["no"], "  ")  # neden zorunlu
        sv.fatura_iptal(f["no"], "Yanlış cari")
        self.assertEqual(self.stok("STK-01041")["miktar"], stok_once)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"]), cari_once)
        self.assertEqual(db.val("SELECT durum FROM fatura WHERE no = ?", f["no"]), "İptal")
        self.assertEqual(self._durum("siparis", sid), "Açık")  # sipariş kalanı geri açıldı
        self.assertNotIn(f["no"], [b["no"] for b in sv.acik_belgeler("fatura", "S")])
        with self.assertRaises(ValueError):
            sv.fatura_iptal(f["no"], "tekrar")

    def test_iadesi_olan_fatura_iade_iptal_edilmeden_iptal_edilemez(self):
        f = self._fatura(miktar=10)
        fid = db.val("SELECT id FROM fatura WHERE no = ?", f["no"])
        satir = sv.aktar_satirlari("fatura", fid)
        satir[0]["miktar"] = 2
        i = {**f, "id": None, "no": None}
        sv.iade_kaydet(i, satir)
        with self.assertRaisesRegex(ValueError, i["no"]):
            sv.fatura_iptal(f["no"], "deneme")
        sv.fatura_iptal(i["no"], "Yanlış iade")
        self.assertEqual(sv.aktar_satirlari("fatura", fid)[0]["miktar"], 10)  # iade iptali kalanı geri verdi
        sv.fatura_iptal(f["no"], "deneme")

    def yeni_cari(self, kod, tur="Müşteri (Alıcı)"):
        db.conn().execute("INSERT INTO cari (kod, unvan, tur) VALUES (?, ?, ?)", kod, f"Test {kod}", tur)
        db.conn().commit()
        return db.val("SELECT id FROM cari WHERE kod = ?", kod)

    def bakiye(self, cari_id):
        return db.val("SELECT bakiye FROM v_cari WHERE id = ?", cari_id)

    def kasa(self):
        return db.val("SELECT bakiye FROM v_kasa WHERE id = 1")

    def test_alinan_cek_tahsil_ve_karsiliksiz(self):
        m = self.yeni_cari("T-CEK1")
        bugun = date.today()
        c1 = sv.cek_kaydet({"tip": "Alınan", "tur": "Çek", "no": "A1", "cari_id": m, "tarih": bugun, "vade": bugun,
                            "tutar": 5000})
        self.assertEqual(self.bakiye(m), Decimal("-5000.00"))  # müşteri çek verdi: alacaklandı
        kasa = self.kasa()
        sv.cek_islem(c1, "tahsil", bugun, ("K", 1))
        self.assertEqual(self.kasa(), kasa + 5000)
        self.assertEqual(self.bakiye(m), Decimal("-5000.00"))  # tahsil cariyi tekrar etkilemez
        with self.assertRaises(ValueError):
            sv.cek_islem(c1, "tahsil", bugun, ("K", 1))  # iki kez tahsil edilemez
        c2 = sv.cek_kaydet({"tip": "Alınan", "tur": "Senet", "cari_id": m, "tarih": bugun, "vade": bugun, "tutar": 700})
        sv.cek_islem(c2, "karsiliksiz", bugun)
        self.assertEqual(self.bakiye(m), Decimal("-5000.00"))  # karşılıksız: müşteri yeniden borçlandı
        self.assertEqual(db.val("SELECT durum FROM cek_senet WHERE id = ?", c2), "Karşılıksız")
        with self.assertRaises(ValueError):
            sv.cek_islem(c2, "ode", bugun, ("K", 1))  # alınan evrak ödenmez

    def test_cek_ciro_ve_verilen_cek_odeme(self):
        m, t = self.yeni_cari("T-CEK2"), self.yeni_cari("T-CEK3", "Tedarikçi (Satıcı)")
        bugun = date.today()
        c = sv.cek_kaydet({"tip": "Alınan", "cari_id": m, "tarih": bugun, "vade": bugun, "tutar": 1200})
        with self.assertRaises(ValueError):
            sv.cek_islem(c, "ciro", bugun, ciro_cari_id=m)  # çeki verene ciro edilemez
        sv.cek_islem(c, "ciro", bugun, ciro_cari_id=t)
        self.assertEqual(self.bakiye(t), Decimal("1200.00"))  # tedarikçiye borcumuz düştü (borç kaydı)
        v = sv.cek_kaydet({"tip": "Verilen", "cari_id": t, "tarih": bugun, "vade": bugun, "tutar": 300})
        self.assertEqual(self.bakiye(t), Decimal("1500.00"))
        self.assertEqual(db.val("SELECT durum FROM cek_senet WHERE id = ?", v), "Ödenecek")
        kasa = self.kasa()
        sv.cek_islem(v, "ode", bugun, ("K", 1))
        self.assertEqual(self.kasa(), kasa - 300)
        self.assertEqual(self.bakiye(t), Decimal("1500.00"))

    def test_masraf_pesin_ve_veresiye(self):
        bugun = date.today()
        kasa = self.kasa()
        no = sv.masraf_kaydet({"kategori": "Kira", "tarih": bugun, "tutar": 1000, "kdv_oran": 20, "hesap": ("K", 1)})
        self.assertEqual(self.kasa(), kasa - 1200)
        self.assertEqual(db.val("SELECT toplam FROM masraf WHERE no = ?", no), Decimal("1200.00"))
        t = self.yeni_cari("T-MSF", "Tedarikçi (Satıcı)")
        sv.masraf_kaydet({"kategori": "Danışmanlık & Hizmet", "tarih": bugun, "tutar": 500, "kdv_oran": 20,
                          "cari_id": t})
        self.assertEqual(self.bakiye(t), Decimal("-600.00"))  # tedarikçiye borçlandık
        for hatali in ({"kategori": "Kira", "tarih": bugun, "tutar": 10, "kdv_oran": 20},  # ödeme yok
                       {"kategori": "Kira", "tarih": bugun, "tutar": 10, "kdv_oran": 20, "hesap": ("K", 1),
                        "cari_id": t},  # ikisi birden
                       {"kategori": "Yok", "tarih": bugun, "tutar": 10, "hesap": ("K", 1)},
                       {"kategori": "Kira", "tarih": bugun, "tutar": 0, "hesap": ("K", 1)}):
            with self.assertRaises(ValueError):
                sv.masraf_kaydet(hatali)

    def test_yaslandirma_odemeyi_en_eski_borca_dusurur(self):
        from datetime import timedelta
        m = self.yeni_cari("T-YAS")
        bugun = date(2026, 12, 18)
        with db.tx() as c:
            for i, (gun, borc, alacak) in enumerate(((100, 1000, 0), (45, 500, 0), (10, 300, 0), (-5, 200, 0),
                                                     (2, 0, 1200))):
                c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) "
                          "VALUES (?, ?, ?, 'T', ?, ?)", m, bugun - timedelta(days=gun), f"T{i}", borc, alacak)
            sv._eslestir(c, m)
        r = next(x for x in sv.yaslandirma(bugun) if x["cari_id"] == m)
        # 1200 ödeme: 100 günlük 1000'i kapatır, 45 günlükten 200 düşer
        self.assertEqual((r["yon"], r["bakiye"], r["g90"], r["g31_60"], r["g1_30"], r["vadesi_gelmemis"]),
                         ("Alacağımız", Decimal("800.00"), 0, Decimal("300.00"), Decimal("300.00"), Decimal("200.00")))
        self.assertEqual(sv.cari_bakiye(m, bugun - timedelta(days=50))["bakiye"], Decimal("1000.00"))

    def test_sirket_logosu_dogrulanir(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
        with self.assertRaises(ValueError):
            sv.sirket_logo(b"GIF89a....")  # yalnızca PNG/JPEG
        with self.assertRaises(ValueError):
            sv.sirket_logo(png + b"0" * sv.LOGO_MAX)  # boyut sınırı
        sv.sirket_logo(png)
        self.assertEqual(bytes(db.val("SELECT logo FROM sirket")), png)
        admin = sv.kullanici
        try:
            self.assertTrue(sv.login("ali", "123456"))  # Depo rolü: sistem yetkisi yok
            with self.assertRaises(PermissionError):
                sv.sirket_logo(None)
        finally:
            sv.kullanici = admin
        sv.sirket_logo(None)
        self.assertIsNone(db.val("SELECT logo FROM sirket"))

    def test_depo_transfer_yetersiz_stokta_reddedilir(self):
        s = self.stok("STK-00824")
        with self.assertRaises(ValueError):
            sv.depo_transfer(s["id"], 1, 2, s["miktar"] + 1, date.today())

    def _siparis(self, tip="S", cari="M-10204", kalemler=(("STK-01041", 10),)):
        h = {"tip": tip, "no": sv.yeni_no(sv.BELGE_ONEK["siparis", tip], "siparis"),
             "cari_id": db.val("SELECT id FROM cari WHERE kod = ?", cari), "tarih": date.today(), "depo_id": 1}
        sid = sv.siparis_kaydet(h, [{"stok_id": self.stok(k)["id"], "miktar": m, "birim_fiyat": 100, "kdv_oran": 20}
                                    for k, m in kalemler])
        return h, sid

    def _belge(self, tablo, h, satirlar):
        hh = {"tip": h["tip"], "no": sv.yeni_no(sv.BELGE_ONEK[tablo, h["tip"]], tablo), "cari_id": h["cari_id"],
              "tarih": date.today(), "depo_id": 1}
        getattr(sv, f"{tablo}_kaydet")(hh, satirlar)
        return hh

    def test_siparis_irsaliye_fatura_akisi_stogu_bir_kez_isler(self):
        once = self.stok("STK-01041")["miktar"]
        h, sid = self._siparis()
        self.assertEqual(self.stok("STK-01041")["miktar"], once)  # sipariş stok hareketi üretmez
        satir = sv.aktar_satirlari("siparis", sid)
        satir[0]["miktar"] = 4
        irs = self._belge("irsaliye", h, satir)
        self.assertEqual(db.val("SELECT durum FROM v_siparis WHERE id = ?", sid), "Kısmi Teslim")
        self.assertEqual(self.stok("STK-01041")["miktar"], once - 4)
        irs_id = db.val("SELECT id FROM irsaliye WHERE no = ?", irs["no"])
        cari_once = db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"])
        self._belge("fatura", h, sv.aktar_satirlari("irsaliye", irs_id))
        self.assertEqual(self.stok("STK-01041")["miktar"], once - 4)  # fatura stoğu tekrar düşmedi
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"]), cari_once + 480)
        self.assertEqual(db.val("SELECT durum FROM v_irsaliye WHERE id = ?", irs_id), "Faturalandı")
        with self.assertRaises(ValueError):  # teslimatı başlamış sipariş değiştirilemez
            sv.siparis_kaydet(h, [{"stok_id": self.stok("STK-01041")["id"], "miktar": 1, "birim_fiyat": 1}])
        # kalan 6 doğrudan faturayla karşılanınca sipariş kapanır
        self._belge("fatura", h, sv.aktar_satirlari("siparis", sid))
        self.assertEqual(db.val("SELECT durum FROM v_siparis WHERE id = ?", sid), "Tamamlandı")

    def test_kalandan_fazla_aktarim_reddedilir(self):
        h, sid = self._siparis()
        satir = sv.aktar_satirlari("siparis", sid)
        satir[0]["miktar"] = 11
        with self.assertRaises(ValueError):
            self._belge("irsaliye", h, satir)
        self.assertEqual(db.val("SELECT COUNT(*) FROM irsaliye i JOIN irsaliye_satir s ON s.irsaliye_id = i.id "
                                "WHERE s.siparis_satir_id = ?", satir[0]["siparis_satir_id"]), 0)  # rollback

    def test_baska_cariye_aktarim_reddedilir(self):
        h, sid = self._siparis()
        with self.assertRaises(ValueError):
            self._belge("irsaliye", {**h, "cari_id": db.val("SELECT id FROM cari WHERE kod = 'M-10089'")},
                        sv.aktar_satirlari("siparis", sid))

    def test_iptal_edilen_siparis_aktarilamaz(self):
        h, sid = self._siparis()
        sv.siparis_iptal(db.val("SELECT no FROM siparis WHERE id = ?", sid))
        self.assertNotIn(sid, [s["id"] for s in sv.acik_belgeler("siparis", "S")])
        with self.assertRaises(ValueError):
            self._belge("irsaliye", h, sv.aktar_satirlari("siparis", sid))

    def test_migration_tekrar_calisinca_bozulmaz(self):
        n = db.val("SELECT COUNT(*) FROM schema_surum")
        db.migrate()
        self.assertEqual(db.val("SELECT COUNT(*) FROM schema_surum"), n)

    # --- Satın alma talebi ---
    def _talep(self, kalemler=(("STK-00824", 6),), fiyat=100, talep_eden="mehmet"):
        h = {"no": sv.yeni_no("TLP", "talep"), "tarih": date.today(), "depo_id": 1}
        sv.talep_kaydet(h, [{"stok_id": self.stok(k)["id"], "miktar": m, "birim_fiyat": fiyat, "kdv_oran": 20}
                            for k, m in kalemler])
        if talep_eden:  # talebi başka kullanıcı açmış say; kendi talebini onaylama yasak
            db.conn().execute("UPDATE talep SET kullanici_id = (SELECT id FROM kullanici WHERE kullanici_adi = ?) "
                              "WHERE no = ?", talep_eden, h["no"])
            db.conn().commit()
        return h["no"], db.val("SELECT id FROM talep WHERE no = ?", h["no"])

    def test_kendi_talebini_onaylayamaz(self):
        no, tid = self._talep(talep_eden=None)
        sv.talep_onaya_gonder(no)
        with self.assertRaises(PermissionError):
            sv.talep_onayla(no)
        self.assertEqual(self._durum("talep", tid), "Onay Bekliyor")

    def _durum(self, tablo, id):
        return db.val(f"SELECT durum FROM v_{tablo} WHERE id = ?", id)

    def test_talep_onay_ve_siparise_aktarim(self):
        no, tid = self._talep()
        with self.assertRaises(ValueError):  # onaysız talep siparişe aktarılamaz
            self._belge("siparis", {"tip": "A", "cari_id": db.val("SELECT id FROM cari WHERE kod = 'T-20092'")},
                        sv.aktar_satirlari("talep", tid))
        sv.talep_onaya_gonder(no)
        with self.assertRaises(ValueError):  # onay bekleyen talep değiştirilemez
            sv.talep_kaydet({"id": tid, "no": no, "tarih": date.today(), "depo_id": 1},
                            [{"stok_id": self.stok("STK-00824")["id"], "miktar": 1, "birim_fiyat": 1}])
        sv.talep_onayla(no)
        self.assertEqual(self._durum("talep", tid), "Onaylandı")
        satir = sv.aktar_satirlari("talep", tid)
        satir[0]["miktar"] = 4
        h = self._belge("siparis", {"tip": "A", "cari_id": db.val("SELECT id FROM cari WHERE kod = 'T-20092'")}, satir)
        self.assertEqual(self._durum("talep", tid), "Kısmi Siparişleşti")
        self.assertEqual(sv.aktar_satirlari("talep", tid)[0]["miktar"], 2)
        sv.siparis_iptal(h["no"])  # iptal edilen sipariş miktarı talebe geri döner
        self.assertEqual(self._durum("talep", tid), "Onaylandı")
        self.assertEqual(sv.aktar_satirlari("talep", tid)[0]["miktar"], 6)

    def test_talep_red_neden_ister_ve_tekrar_duzenlenebilir(self):
        no, tid = self._talep()
        sv.talep_onaya_gonder(no)
        with self.assertRaises(ValueError):
            sv.talep_reddet(no, "  ")
        sv.talep_reddet(no, "Bütçe yok")
        self.assertEqual(self._durum("talep", tid), "Reddedildi")
        sv.talep_kaydet({"id": tid, "no": no, "tarih": date.today(), "depo_id": 1},
                        [{"stok_id": self.stok("STK-00824")["id"], "miktar": 1, "birim_fiyat": 1}])
        self.assertEqual(db.val("SELECT onay_durum FROM talep WHERE no = ?", no), "Taslak")

    def test_onay_yetkisi_ve_limit(self):
        admin = sv.kullanici
        no_kucuk, _ = self._talep(fiyat=100)
        no_buyuk, _ = self._talep(fiyat=50000)  # 6 x 50.000 + KDV > limit
        sv.talep_onaya_gonder(no_kucuk)
        sv.talep_onaya_gonder(no_buyuk)
        rol = db.val("SELECT rol_id FROM kullanici WHERE kullanici_adi = 'ali'")
        try:
            self.assertTrue(sv.login("ali", "123456"))  # Depo: onay yetkisi yok
            with self.assertRaises(PermissionError):
                sv.talep_onayla(no_kucuk)
            db.conn().execute("UPDATE yetki SET onay = 1 WHERE rol_id = ? AND ekran = ?", rol, sv.TALEP_EKRAN)
            db.conn().commit()
            sv.talep_onayla(no_kucuk)  # limit altı onaylanır
            with self.assertRaises(PermissionError):  # limit üstü özel yetki ister
                sv.talep_onayla(no_buyuk)
        finally:
            db.conn().execute("UPDATE yetki SET onay = 0 WHERE rol_id = ? AND ekran = ?", rol, sv.TALEP_EKRAN)
            db.conn().commit()
            sv.kullanici = admin

    # --- İade ---
    def test_satis_iadesi_stok_ve_cariyi_ters_isler(self):
        h, sid = self._siparis()
        f = self._belge("fatura", h, sv.aktar_satirlari("siparis", sid))  # 10 adet x 100 + KDV
        fid = db.val("SELECT id FROM fatura WHERE no = ?", f["no"])
        stok_once = self.stok("STK-01041")["miktar"]
        cari_once = db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"])
        satir = sv.aktar_satirlari("fatura", fid)
        satir[0]["miktar"] = 3
        iade = {**f, "id": None, "no": None}
        sv.iade_kaydet(iade, satir)
        self.assertEqual(self.stok("STK-01041")["miktar"], stok_once + 3)
        self.assertEqual(db.val("SELECT bakiye FROM v_cari WHERE id = ?", h["cari_id"]), cari_once - 360)
        self.assertEqual(sv.aktar_satirlari("fatura", fid)[0]["miktar"], 7)
        with self.assertRaises(ValueError):  # iade edilmiş fatura değiştirilemez
            sv.fatura_kaydet(f, [{"stok_id": self.stok("STK-01041")["id"], "miktar": 1, "birim_fiyat": 1}])
        fazla = sv.aktar_satirlari("fatura", fid)
        fazla[0]["miktar"] = 8
        with self.assertRaises(ValueError):  # kalan 7'den fazlası iade edilemez
            sv.iade_kaydet({**f, "id": None, "no": None}, fazla)
        iade_id = db.val("SELECT id FROM fatura WHERE no = ?", iade["no"])
        self.assertNotIn(iade_id, [b["id"] for b in sv.acik_belgeler("fatura", "S")])  # iadenin iadesi yok

    def test_alis_iadesi_stoktan_duser_maliyeti_bozmaz(self):
        s = self.stok("STK-00511")
        cari = db.val("SELECT id FROM cari WHERE kod = 'T-20045'")
        f = self._belge("fatura", {"tip": "A", "cari_id": cari},
                        [{"stok_id": s["id"], "miktar": 5, "birim_fiyat": 500, "kdv_oran": 20}])
        ortalama = self.stok("STK-00511")["birim_maliyet"]
        satir = sv.aktar_satirlari("fatura", db.val("SELECT id FROM fatura WHERE no = ?", f["no"]))
        satir[0]["birim_fiyat"] = 1  # iade fiyatı maliyeti değiştirmemeli
        sv.iade_kaydet({**f, "id": None, "no": None}, satir)
        self.assertEqual(self.stok("STK-00511")["miktar"], s["miktar"])
        self.assertEqual(self.stok("STK-00511")["birim_maliyet"], ortalama)

    def test_seed_tasarim_miktarlari(self):
        self.assertEqual(self.stok("STK-00142")["miktar"], 12)
        self.assertEqual(self.stok("STK-01205")["miktar"], 5200)


if __name__ == "__main__":
    unittest.main()
