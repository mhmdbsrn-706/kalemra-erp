"""Arayüz davranışları: ekranı göstermeden (offscreen) gerçek pencere ve sayfalarla.
python -m unittest discover tests"""
import os
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

os.environ["KALEMRA_DB"] = "ERP_KALEMRA_TEST"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QTableWidgetItem  # noqa: E402

from kalemra import db, pages, services as sv, ui  # noqa: E402

app = QApplication.instance() or QApplication([])


class ArayuzTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        db.conn().execute("INSERT INTO parametre (anahtar, deger) VALUES ('oto_yedek_saat', '0')")  # testte yedek yok
        db.conn().commit()
        from kalemra.shell import LoginDialog, MainWindow
        cls.LoginDialog, cls.MainWindow = LoginDialog, MainWindow

    @classmethod
    def tearDownClass(cls):
        db.drop_database()

    def setUp(self):
        # Mesaj kutuları kullanıcı beklemesin: gösterilenler kaydedilir, sorulara self.cevap verilir
        self.mesajlar, self.cevap = [], QMessageBox.No
        for tur in ("warning", "information", "critical"):
            p = mock.patch.object(QMessageBox, tur, staticmethod(lambda *a, t=tur: self.mesajlar.append((t, a[2]))))
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(QMessageBox, "question",
                              staticmethod(lambda *a: (self.mesajlar.append(("question", a[2])), self.cevap)[1]))
        p.start()
        self.addCleanup(p.stop)

    def pencere(self, kadi="admin", pw="admin"):
        self.assertTrue(sv.login(kadi, pw))
        w = self.MainWindow()
        w.show()
        app.processEvents()

        def kapat():
            w._zorla = True
            w.oturum_timer.stop()
            w.close()
        self.addCleanup(kapat)
        return w

    def kirli_talep(self, w):
        t = w.open("Satın Alma Talebi")
        t.yeni()
        t._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-00142'"), 5)
        t._recalc()
        return t

    @staticmethod
    def sekmeler(w):
        return [w.docs.widget(i).property("nav") for i in range(w.docs.count())]

    def sorular(self):
        return [m for t, m in self.mesajlar if t == "question"]

    def yetki_degistir(self, kadi, ekran_like, okuma):
        rol = db.val("SELECT rol_id FROM kullanici WHERE kullanici_adi = ?", kadi)
        eski = db.q("SELECT ekran, okuma FROM yetki WHERE rol_id = ? AND ekran LIKE ?", rol, ekran_like)
        db.conn().execute("UPDATE yetki SET okuma = ? WHERE rol_id = ? AND ekran LIKE ?", okuma, rol, ekran_like)
        db.conn().commit()

        def geri():
            for e in eski:
                db.conn().execute("UPDATE yetki SET okuma = ? WHERE rol_id = ? AND ekran = ?", e["okuma"], rol, e["ekran"])
            db.conn().commit()
        self.addCleanup(geri)

    def pasife_al(self, kadi):
        db.conn().execute("UPDATE kullanici SET aktif = 0 WHERE kullanici_adi = ?", kadi)
        db.conn().commit()
        self.addCleanup(lambda: (db.conn().execute("UPDATE kullanici SET aktif = 1 WHERE kullanici_adi = ?", kadi),
                                 db.conn().commit()))

    # --- genel ---
    def test_tum_ekranlar_hatasiz_acilir(self):
        w = self.pencere()
        for label in w.factories:
            self.assertIsNotNone(w.open(label), label)
            app.processEvents()
        self.assertEqual([m for t, m in self.mesajlar if t == "critical"], [])

    # --- kaydedilmemiş değişiklik takibi ---
    def test_belge_degisiklik_takibi(self):
        w = self.pencere()
        s = w.open("Satın Alma Siparişi")
        s.load("SAS-2026-0001")
        self.assertFalse(s.degisti())
        s.aciklama.setPlainText(s.aciklama.toPlainText())  # aynı metin değişiklik sayılmaz
        self.assertFalse(s.degisti())
        t = w.open("Satın Alma Talebi")
        t.yeni()
        self.assertFalse(t.degisti())
        t._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-00142'"), 5)
        self.assertTrue(t.degisti())

    def test_sekme_kapatirken_kaydedilmemis_belge_sorulur(self):
        w = self.pencere()
        t = self.kirli_talep(w)
        w.docs.tabCloseRequested.emit(w.docs.indexOf(t))
        self.assertIn("Satın Alma Talebi", self.sekmeler(w))  # Hayır: açık kalır
        self.cevap = QMessageBox.Yes
        w.docs.tabCloseRequested.emit(w.docs.indexOf(t))
        self.assertNotIn("Satın Alma Talebi", self.sekmeler(w))
        self.assertEqual(len(self.sorular()), 2)
        f = w.open("Satış Faturası")
        f.yeni()
        w.docs.tabCloseRequested.emit(w.docs.indexOf(f))  # değişmemiş belge soru sormadan kapanır
        self.assertNotIn("Satış Faturası", self.sekmeler(w))
        self.assertEqual(len(self.sorular()), 2)

    def test_oturum_ve_pencere_kapatirken_sorulur(self):
        w = self.pencere()
        self.kirli_talep(w)
        w.logout()
        self.assertTrue(w.isVisible())
        self.assertIsNotNone(sv.kullanici)  # Hayır: oturum sürer
        w.close()
        self.assertTrue(w.isVisible())
        self.cevap = QMessageBox.Yes
        w.logout()
        self.assertFalse(w.isVisible())
        self.assertTrue(w.logged_out)
        self.assertIsNone(sv.kullanici)
        self.assertEqual(len(self.sorular()), 3)  # Evet sonrası pencere kapanışında ikinci kez sorulmaz

    def test_temiz_pencere_sormadan_kapanir(self):
        w = self.pencere()
        w.close()
        self.assertFalse(w.isVisible())
        self.assertEqual(self.sorular(), [])

    # --- canlı yetki / oturum ---
    def test_yetki_kalkinca_ribbon_ve_ekranlar_guncellenir(self):
        w = self.pencere("ali", "123456")  # Depo: Stok & Depo, Satın Alma
        w.open("Stok Kartları")
        self.kirli_talep(w)
        sa = next(i for i, m in enumerate(w.modules) if m[0] == "Satın Alma")
        fin = next(i for i, m in enumerate(w.modules) if m[0] == "Finans")
        self.assertTrue(w.ribbon.isTabEnabled(sa))
        self.assertFalse(w.ribbon.isTabEnabled(fin))
        self.yetki_degistir("ali", "Satın Alma%", 0)
        self.yetki_degistir("ali", "Finans%", 1)
        w.oturum_kontrol()
        app.processEvents()
        self.assertFalse(w.ribbon.isTabEnabled(sa))
        self.assertTrue(w.ribbon.isTabEnabled(fin))
        self.assertNotIn("Satın Alma Talebi", self.sekmeler(w))
        self.assertIn("Stok Kartları", self.sekmeler(w))
        uyari = [m for t, m in self.mesajlar if t == "warning"]
        self.assertEqual(len(uyari), 1)
        self.assertIn("KAYBOLACAK", uyari[0])
        self.assertIn("Satın Alma Talebi", uyari[0].split("KAYBOLACAK")[1])
        w.oturum_kontrol()  # değişiklik yoksa tekrar uyarmaz
        self.assertEqual(len([m for t, m in self.mesajlar if t == "warning"]), 1)

    def test_pasif_kullanicinin_oturumu_kapanir(self):
        w = self.pencere("ali", "123456")
        self.kirli_talep(w)
        w.oturum_kontrol()
        self.assertTrue(w.isVisible())
        self.pasife_al("ali")
        w.oturum_kontrol()
        self.assertFalse(w.isVisible())
        self.assertTrue(w.logged_out)
        self.assertIsNone(sv.kullanici)
        self.assertEqual(self.sorular(), [])  # kaydetmek mümkün olmadığından sorulmaz
        uyari = " ".join(m for t, m in self.mesajlar if t == "warning")
        self.assertIn("pasife alındı", uyari)
        self.assertIn("Satın Alma Talebi", uyari)

    # --- giriş & kullanıcı yönetimi ---
    def test_ilk_giriste_sifre_degistirmeden_girilmez(self):
        uid = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'can'")
        self.addCleanup(lambda: db.save("kullanici", {"sifre_hash": sv.hash_pw("123456"), "sifre_degismeli": True}, uid))
        d = self.LoginDialog()
        d.user.setText("can")
        with mock.patch.object(ui.FormDialog, "ask", return_value=None):  # şifre penceresi iptal
            d.pw.setText("123456")
            d.giris()
        self.assertEqual(d.result(), 0)
        self.assertIsNone(sv.kullanici)
        with mock.patch.object(ui.FormDialog, "ask", return_value={"eski": "123456", "yeni": "guclu-123",
                                                                   "tekrar": "guclu-123"}):
            d.pw.setText("123456")
            d.giris()
        self.assertEqual(d.result(), 1)
        d2 = self.LoginDialog()
        d2.user.setText("can")
        d2.pw.setText("guclu-123")
        with mock.patch.object(ui.FormDialog, "ask") as ask:
            d2.giris()
        ask.assert_not_called()
        self.assertEqual(d2.result(), 1)

    def test_baglanti_ayarlari_sinanmadan_kaydetmez_kaydedince_giris_ekrani_yenilenir(self):
        from kalemra.shell import BaglantiDialog
        yol = os.path.join(tempfile.mkdtemp(), "kalemra.ini")
        self.addCleanup(shutil.rmtree, os.path.dirname(yol), True)
        eski = dict(db._ayar)
        self.addCleanup(db.ayarla, eski)
        with mock.patch.object(db, "AYAR", yol):
            d = BaglantiDialog()
            self.assertFalse(d.kul.isEnabled())  # Windows kimlik doğrulamasında kullanıcı / şifre kapalı
            d.kimlik.setCurrentIndex(d.kimlik.findData("sql"))
            self.assertTrue(d.sifre.isEnabled())
            d.kul.setText("kalemra_olmayan")
            d.sifre.setText("x")
            d.kaydet()
            self.assertIn("Bağlanılamadı", d.durum.text())
            self.assertFalse(os.path.exists(yol))  # bağlanamayan ayar kaydedilmez
            d.kimlik.setCurrentIndex(d.kimlik.findData("windows"))
            d.kaydet()
            self.assertEqual(d.result(), 1)
            self.assertIn("Veritabanı mevcut", d.durum.text())
            self.assertEqual(db.ayar_oku(yol)["sunucu"], eski["sunucu"])
            g = self.LoginDialog()
            with mock.patch("kalemra.shell.BaglantiDialog.exec", return_value=1):
                g.baglanti()
            self.assertEqual(g.result(), g.AYAR_DEGISTI)  # main.py giriş ekranını yeni bağlantıyla yeniden açar

    def test_serit_f2_gorunen_sekmenin_yeni_belge_dugmesini_calistirir(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w = self.pencere()
        w.activateWindow()
        w.ribbon.setCurrentIndex(next(i for i, m in enumerate(w.modules) if m[0] == "Satış & Fatura"))
        app.processEvents()
        QTest.keyClick(w, Qt.Key_F2)
        self.assertEqual(w.docs.currentWidget().property("nav"), "Satış Faturası")
        w.ribbon.setCurrentIndex(next(i for i, m in enumerate(w.modules) if m[0] == "Satın Alma"))
        app.processEvents()
        QTest.keyClick(w, Qt.Key_F2)  # aynı tuş, başka sekmede o sekmenin düğmesi
        self.assertEqual(w.docs.currentWidget().property("nav"), "Satın Alma Talebi")

    def test_giris_ekrani_hatayi_icinde_gosterir_ve_kullanici_adini_hatirlar(self):
        d = self.LoginDialog()
        self.addCleanup(lambda: d._ayar.remove(d._anahtar))
        d.giris()
        self.assertEqual((d.result(), d.hata.text()), (0, "Kullanıcı adı ve şifre girin."))
        d.user.setText("admin")
        d.pw.setText("yanlis-sifre")
        d.giris()
        self.assertEqual((d.result(), d.hata.text(), d.pw.text()), (0, "Kullanıcı adı veya şifre hatalı.", ""))
        d.pw.textEdited.emit("a")  # kullanıcı yeniden yazınca uyarı kalkar
        self.assertTrue(d.hata.isHidden())
        db.conn().execute("UPDATE kullanici SET hatali_giris = 0, kilit_bitis = NULL, sifre_degismeli = 0 "
                          "WHERE kullanici_adi = 'admin'")  # zorunlu şifre akışı ayrı testte
        db.conn().commit()
        d.hatirla.setChecked(True)
        d.pw.setText("admin")
        d.giris()
        self.assertEqual(d.result(), 1)
        d2 = self.LoginDialog()
        self.assertEqual((d2.user.text(), d2.hatirla.isChecked()), ("admin", True))
        self.assertNotIn("ERP_GLOBAL", d2._anahtar)  # anahtar veritabanına özel: test gerçek kaydı ezmez

    def test_giris_ekrani_tema_yardim_sifremi_unuttum_ve_kurumsal_giris(self):
        d = self.LoginDialog()
        koyu = d.koyu
        self.addCleanup(lambda: d._ayar.setValue("giris/koyu_tema", koyu))
        d.tema_degistir()
        self.assertNotEqual(d.koyu, koyu)
        self.assertEqual(self.LoginDialog().koyu, d.koyu)  # tercih saklanır
        self.assertIn("#16213a" if d.koyu else "#ffffff", d.styleSheet())
        with mock.patch("kalemra.shell.QDesktopServices.openUrl", return_value=True) as ac:
            d.yardim()
        self.assertTrue(ac.call_args[0][0].toLocalFile().endswith("KULLANIM_KILAVUZU.md"))
        with mock.patch("kalemra.shell.QMessageBox.information") as m:
            d.sifremi_unuttum()
        self.assertIn("Şifre Sıfırla", m.call_args[0][2])
        d.sso()  # test kullanıcılarına Windows hesabı bağlı değil
        self.assertEqual(d.result(), 0)
        self.assertIn("bağlı değil", d.hata.text())

    def test_kullanici_listesinden_sifre_sifirlama_ve_pasife_alma(self):
        w = self.pencere()
        lp = w.open("Kullanıcı Listesi")
        dugme = {b.text(): b for b in lp.findChildren(QPushButton)}
        sec = lambda kadi: lp.grid.selectRow([r["kullanici_adi"] for r in lp.grid.rows].index(kadi))
        mehmet = db.val("SELECT id FROM kullanici WHERE kullanici_adi = 'mehmet'")
        self.addCleanup(lambda: db.save("kullanici", {"sifre_hash": sv.hash_pw("123456")}, mehmet))
        db.save("kullanici", {"sifre_degismeli": False}, mehmet)
        sec("mehmet")
        with mock.patch.object(ui.FormDialog, "ask", return_value={"yeni": "gecici99", "tekrar": "gecici99"}):
            next(b for t, b in dugme.items() if "Sıfırla" in t).click()
        self.assertEqual(next(r["sifre"] for r in lp.grid.rows if r["kullanici_adi"] == "mehmet"), "Değişmeli")
        self.assertTrue(sv.check_pw("gecici99", db.val("SELECT sifre_hash FROM kullanici WHERE id = ?", mehmet)))

        self.cevap = QMessageBox.Yes
        self.addCleanup(lambda: (db.conn().execute("UPDATE kullanici SET aktif = 1 WHERE kullanici_adi = 'ali'"),
                                 db.conn().commit()))
        pasif = next(b for t, b in dugme.items() if "Pasife" in t)
        sec("ali")
        pasif.click()
        self.assertEqual(next(r["durum"] for r in lp.grid.rows if r["kullanici_adi"] == "ali"), "Pasif")
        sec("admin")
        pasif.click()  # kendini pasife alamaz
        self.assertEqual(next(r["durum"] for r in lp.grid.rows if r["kullanici_adi"] == "admin"), "Aktif")
        self.assertIn("Kendi hesabınızı", " ".join(m for t, m in self.mesajlar if t == "warning"))

    def test_talep_onay_dugmeleri_duruma_gore_acilir(self):
        acik = lambda p: {k: b.isEnabled() for k, b in p.onay_btn.items()}
        w = self.pencere()
        t = self.kirli_talep(w)
        self.assertEqual(acik(t), {"gonder": False, "onayla": False, "reddet": False})  # kaydedilmemiş
        t.kaydet()
        self.assertEqual(acik(t), {"gonder": True, "onayla": False, "reddet": False})  # Taslak
        t.onaya_gonder()
        # admin kendi talebi: reddedebilir ama onaylayamaz
        self.assertEqual(acik(t), {"gonder": False, "onayla": False, "reddet": True})
        self.assertIn("Kendi", t.onay_btn["onayla"].toolTip())
        no = t.no.text()
        w2 = self.pencere("can", "123456")
        t2 = w2.open("Satın Alma Talebi")
        t2.load(no)
        self.assertEqual(acik(t2), {"gonder": False, "onayla": True, "reddet": True})
        t2.onayla()
        self.assertEqual(acik(t2), {"gonder": False, "onayla": False, "reddet": False})  # Onaylandı
        w3 = self.pencere("ali", "123456")  # Depo: onay yetkisi yok
        t3 = w3.open("Satın Alma Talebi")
        t3.load(db.val("SELECT TOP 1 no FROM talep WHERE onay_durum = N'Onay Bekliyor'"))
        self.assertEqual(acik(t3), {"gonder": False, "onayla": False, "reddet": False})
        self.assertIn("yetkiniz yok", t3.onay_btn["onayla"].toolTip())

    def test_talep_listesi_dugmeleri_secili_satira_gore(self):
        w = self.pencere()
        t = self.kirli_talep(w)
        t.kaydet()  # admin'in Taslak talebi
        taslak = t.no.text()
        lp = w.open("Satın Alma Talepleri")
        lp.refresh()
        dugme = {b.text().split()[0]: b for b, _ in lp.engeller}
        acik = lambda: {k: b.isEnabled() for k, b in dugme.items()}
        sec = lambda no: lp.grid.selectRow([r["no"] for r in lp.grid.rows].index(no))
        sec(taslak)
        self.assertEqual(acik(), {"Yeni": True, "Onaya": True, "Onayla": False, "Reddet": False, "Siparişe": False})
        dugme["Onaya"].click()
        sec(taslak)
        self.assertEqual(acik(), {"Yeni": True, "Onaya": False, "Onayla": False, "Reddet": True, "Siparişe": False})
        self.assertIn("Kendi", dugme["Onayla"].toolTip())
        w2 = self.pencere("can", "123456")
        lp2 = w2.open("Satın Alma Talepleri")
        lp2.grid.selectRow([r["no"] for r in lp2.grid.rows].index(taslak))
        d2 = {b.text().split()[0]: b for b, _ in lp2.engeller}
        self.assertTrue(d2["Onayla"].isEnabled())
        self.cevap = QMessageBox.Yes
        d2["Onayla"].click()
        lp2.grid.selectRow([r["no"] for r in lp2.grid.rows].index(taslak))
        self.assertTrue(d2["Siparişe"].isEnabled())
        self.assertFalse(d2["Onayla"].isEnabled())
        lp2.search.setText("bulunmayan-kayıt")  # seçim yokken hepsi pasif, Yeni hariç
        self.assertFalse(any(b.isEnabled() for k, b in d2.items() if k != "Yeni"))

    def test_siparis_ve_irsaliye_listesi_dugmeleri_duruma_gore(self):
        w = self.pencere()
        lp = w.open("Satış Siparişleri")
        dugme = {b.text(): b for b, _ in lp.engeller}
        acik = lambda: {k: b.isEnabled() for k, b in dugme.items() if not k.startswith("Yeni")}
        durumlar = {}
        for i, r in enumerate(lp.grid.rows):
            lp.grid.selectRow(i)
            durumlar.setdefault(r["durum"], acik())
        self.assertEqual(durumlar["Açık"], {"İrsaliye Oluştur": True, "Faturaya Aktar": True, "İptal Et": True})
        self.assertEqual(durumlar["Kısmi Teslim"], {"İrsaliye Oluştur": True, "Faturaya Aktar": True, "İptal Et": True})
        # iptal edilince düğmeler kapanır
        acik_no = next(r["no"] for r in lp.grid.rows if r["durum"] == "Açık")
        lp.grid.selectRow([r["no"] for r in lp.grid.rows].index(acik_no))
        self.cevap = QMessageBox.Yes
        dugme["İptal Et"].click()
        lp.grid.selectRow([r["no"] for r in lp.grid.rows].index(acik_no))
        self.assertFalse(any(acik().values()))
        self.assertIn("'İptal' durumunda", dugme["İptal Et"].toolTip())

        il = w.open("Satış İrsaliyeleri")
        fa = next(b for b, _ in il.engeller if b.text() == "Faturaya Aktar")
        for i, r in enumerate(il.grid.rows):
            il.grid.selectRow(i)
            self.assertEqual(fa.isEnabled(), r["durum"] != "Faturalandı", r["no"])

    # --- yazdırma & PDF ---
    def test_tutar_yazi_ve_turkce_buyuk_harf(self):
        from kalemra.yazdir import tr_upper, tutar_yazi
        self.assertEqual(tutar_yazi(0), "sıfır Türk Lirası")
        self.assertEqual(tutar_yazi(1000), "bin Türk Lirası")
        self.assertEqual(tutar_yazi("1234.50"), "bin iki yüz otuz dört Türk Lirası elli Kuruş")
        self.assertEqual(tutar_yazi(101001.01), "yüz bir bin bir Türk Lirası bir Kuruş")
        self.assertEqual(tutar_yazi(2_000_000), "iki milyon Türk Lirası")
        self.assertEqual(tutar_yazi(-360), "eksi üç yüz altmış Türk Lirası")
        self.assertEqual(tr_upper("Satın Alma Talebi"), "SATIN ALMA TALEBİ")
        self.assertEqual(tr_upper("Satış İrsaliyesi"), "SATIŞ İRSALİYESİ")

    def test_belge_ciktilari_kayitli_veriden_uretilir(self):
        from kalemra.yazdir import belge_html, pdf_yaz, tutar_yazi
        from PySide6.QtPdf import QPdfDocument
        import tempfile
        sv.login("admin", "admin")
        f = db.one("SELECT TOP 1 * FROM v_fatura WHERE tip = 'S' AND iade = 0 ORDER BY id DESC")
        h = belge_html("fatura", f["no"])
        for beklenen in ("SATIŞ FATURASI", f["no"], f["unvan"], "Genel Toplam", tutar_yazi(f["genel_toplam"]),
                         db.val("SELECT unvan FROM sirket")):
            self.assertIn(beklenen.replace("&", "&amp;"), h)
        irs = belge_html("irsaliye", db.val("SELECT TOP 1 no FROM irsaliye"))
        self.assertIn("İRSALİYESİ", irs)
        self.assertNotIn("Genel Toplam", irs)  # irsaliye fiyatsız
        self.assertIn("Teslim Alan", irs)
        tal = belge_html("talep", db.val("SELECT TOP 1 no FROM talep"))
        self.assertIn("SATIN ALMA TALEBİ", tal)
        self.assertIn("ÖNERİLEN TEDARİKÇİ", tal)
        with self.assertRaises(ValueError):
            belge_html("fatura", "YOK-0001")
        # QPdfDocument close() sonrası da dosyayı tutuyor (yalnızca testteki okuyucu; pdf_yaz kilit bırakmaz)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            yol = pdf_yaz(h, os.path.join(d, "f.pdf"))
            with open(yol, "rb") as fh:
                self.assertEqual(fh.read(4), b"%PDF")
            pdf = QPdfDocument()
            pdf.load(yol)
            self.assertGreaterEqual(pdf.pageCount(), 1)
            pdf.close()

    def test_logo_secilir_kucultulur_ve_ciktida_yer_alir(self):
        import tempfile
        from PySide6.QtGui import QImage, QColor
        from kalemra import yazdir as yz
        w = self.pencere()
        sp = w.open("Şirket Tanımları")
        self.addCleanup(lambda: db.conn().execute("UPDATE sirket SET logo = NULL") and db.conn().commit())
        with tempfile.TemporaryDirectory() as d:
            yol = os.path.join(d, "logo.jpg")
            img = QImage(1800, 400, QImage.Format_RGB32)
            img.fill(QColor("#1f3a5f"))
            img.save(yol, "JPG")
            with mock.patch("kalemra.pages.QFileDialog.getOpenFileName", return_value=(yol, "")):
                sp.logo_sec()
        kayitli = yz.logo_resmi()
        self.assertEqual(kayitli.width(), yz.LOGO_GENISLIK)  # geniş logo küçültüldü
        self.assertTrue(bytes(db.val("SELECT logo FROM sirket")).startswith(b"\x89PNG"))  # PNG olarak saklanır
        self.assertFalse(sp.logo.pixmap().isNull())
        html = yz.belge_html("fatura", db.val("SELECT TOP 1 no FROM fatura"))
        self.assertIn(yz.LOGO_URL, html)
        doc = yz._belge(html)
        self.assertFalse(doc.resource(yz._belge.__globals__["QTextDocument"].ImageResource,
                                      yz._belge.__globals__["QUrl"](yz.LOGO_URL)) is None)
        with mock.patch("kalemra.pages.QFileDialog.getOpenFileName", return_value=(__file__, "")):
            sp.logo_sec()  # resim olmayan dosya reddedilir, mevcut logo korunur
        self.assertTrue(any("geçerli bir resim değil" in m for k, m in self.mesajlar if k == "information"))
        self.assertIsNotNone(yz.logo_resmi())
        self.cevap = QMessageBox.Yes
        sp.logo_kaldir()
        self.assertIsNone(yz.logo_resmi())
        self.assertEqual(sp.logo.text(), "Logo yok")
        self.assertNotIn(yz.LOGO_URL, yz.belge_html("fatura", db.val("SELECT TOP 1 no FROM fatura")))

    def test_cek_portfoyu_dugmeleri_ve_tahsil(self):
        w = self.pencere()
        lp = w.open("Çek & Senet Bordroları")
        dugme = {b.text(): b for b, _ in lp.engeller}
        sec = lambda durum: lp.grid.selectRow(next(i for i, r in enumerate(lp.grid.rows) if r["durum"] == durum))
        sec("Portföyde")
        self.assertTrue(dugme["Tahsil Et"].isEnabled() and dugme["Ciro Et"].isEnabled())
        self.assertFalse(dugme["Öde"].isEnabled())
        sec("Ödenecek")
        self.assertTrue(dugme["Öde"].isEnabled())
        self.assertFalse(dugme["Tahsil Et"].isEnabled() or dugme["Karşılıksız"].isEnabled())
        sec("Portföyde")
        cek = lp.grid.current()
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"tarih": date.today(), "hesap": "K:1"}):
            dugme["Tahsil Et"].click()
        self.assertEqual(db.val("SELECT durum FROM cek_senet WHERE id = ?", cek["id"]), "Tahsil Edildi")
        self.assertFalse(dugme["Tahsil Et"].isEnabled() and lp.grid.current()["id"] == cek["id"])

    def test_mutabakat_mektubu_ve_toplu_mutabakat(self):
        from kalemra import yazdir as yz
        from kalemra.pages import toplu_mutabakat
        w = self.pencere()
        yp = w.open("Yaşlandırma & Bakiye Raporu")
        self.assertTrue(yp.grid.rows)
        r = yp.grid.rows[0]
        html = yz.mutabakat_html(r["cari_id"], date.today())
        self.assertIn("MUTABAKAT MEKTUBU", html)
        self.assertIn(r["unvan"].split()[0], html)
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"tarih": date.today(), "kapsam": "Müşteriler"}), \
                mock.patch("kalemra.yazdir.onizleme") as on:
            toplu_mutabakat(w)
        html = on.call_args[0][1]
        musteri = db.val("SELECT COUNT(*) FROM v_cari WHERE tur = N'Müşteri (Alıcı)' AND bakiye <> 0")
        self.assertEqual(html.count("MUTABAKAT MEKTUBU"), musteri)
        self.assertEqual(html.count("page-break-before"), musteri - 1)

    def test_fatura_kesinlestir_iptal_ve_numara_cakismasi(self):
        w = self.pencere()
        f = w.open("Satış Faturası")
        f.yeni()
        oneri = f.no.text()
        cari = db.one("SELECT id, kod, unvan FROM cari WHERE kod = 'M-10024'")
        f._set_cari(cari)
        f._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-00289'"), 1, 100)
        f._recalc()
        # başka bir kullanıcı aynı öneri numarasıyla önce kaydetti
        sv.fatura_kaydet({"tip": "S", "no": oneri, "cari_id": cari["id"], "tarih": date.today(), "depo_id": 1},
                         [{"stok_id": f.stok_ids[0], "miktar": 1, "birim_fiyat": 1, "kdv_oran": 20}])
        self.cevap = QMessageBox.Yes  # risk sorusu çıkarsa
        f.kaydet()
        self.assertNotEqual(f.no.text(), oneri)
        self.assertTrue(any("başka bir belgeye verildiği" in m for k, m in self.mesajlar))
        self.assertEqual(db.val("SELECT COUNT(*) FROM fatura WHERE no IN (?, ?)", oneri, f.no.text()), 2)
        self.assertTrue(f.fatura_btn["kesinlestir"].isEnabled() and f.kaydet_btn.isEnabled())
        f._fatura_islem("kesinlestir")
        self.assertFalse(f.kaydet_btn.isEnabled() or f.fatura_btn["kesinlestir"].isEnabled())
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("Hatalı tutar", True)):
            f._fatura_islem("iptal")
        self.assertIn("İptal", f.durum.text())
        self.assertFalse(f.fatura_btn["iptal"].isEnabled())
        lp = w.open("Satış Fatura Listesi")
        dugme = {b.text(): b for b, _ in lp.engeller}
        lp.grid.selectRow(next(i for i, r in enumerate(lp.grid.rows) if r["no"] == f.no.text()))
        self.assertFalse(dugme["İptal Et"].isEnabled() or dugme["İade Oluştur"].isEnabled())
        lp.grid.selectRow(next(i for i, r in enumerate(lp.grid.rows) if r["no"] == oneri))
        self.assertTrue(dugme["Kesinleştir"].isEnabled() and dugme["İptal Et"].isEnabled())

    def test_donem_listesinden_kapatma_ve_yeni_donem(self):
        w = self.pencere()
        lp = w.open("Çalışma Dönemleri")
        lp.grid.selectRow(0)
        did = lp.grid.current()["id"]
        self.addCleanup(lambda: db.conn().execute("UPDATE donem SET durum = N'AÇIK'") and db.conn().commit())
        self.cevap = QMessageBox.Yes
        dugme = {b.text(): b for b, _ in lp.engeller}
        dugme["Dönemi Kapat / Aç"].click()
        self.assertEqual(db.val("SELECT durum FROM donem WHERE id = ?", did), "KAPALI")
        yil = db.val("SELECT MAX(YEAR(bitis)) FROM donem") + 1
        with mock.patch("kalemra.pages.FormDialog.ask",
                        return_value={"ad": f"{yil} Mali Yılı", "baslangic": date(yil, 1, 1), "bitis": date(yil, 12, 31)}):
            next(b for b in lp.findChildren(QPushButton) if b.text() == "Yeni Dönem").click()
        self.assertEqual(db.val("SELECT durum FROM donem WHERE ad = ?", f"{yil} Mali Yılı"), "AÇIK")
        db.conn().execute("DELETE FROM donem WHERE ad = ?", f"{yil} Mali Yılı")
        db.conn().commit()

    def test_sistem_parametresi_degistirilir(self):
        w = self.pencere()
        lp = w.open("Sistem Parametreleri")
        self.assertEqual(lp.grid.rowCount(), sum(not p[0].startswith(pages.PARAM_ONEKLERI) for p in sv.PARAMETRELER))
        lp.grid.selectRow(next(i for i, p in enumerate(sv.PARAMETRELER) if p[0] == "talep_onay_limiti"))
        self.addCleanup(lambda: db.conn().execute("DELETE FROM parametre WHERE anahtar = 'talep_onay_limiti'")
                        and db.conn().commit())
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"deger": Decimal("250000")}):
            next(b for b in lp.findChildren(QPushButton) if b.text() == "Değiştir").click()
        self.assertEqual(sv.param("talep_onay_limiti"), 250000)

    def test_depo_yetkisi_ekrani_ve_kisitli_depo_secimi(self):
        w = self.pencere()
        lp = w.open("Şube ve Depo Yetkileri")
        satir = next(i for i, r in enumerate(lp.grid.rows) if r["id"] == sv.kullanici["id"])
        lp.grid.selectRow(satir)
        self.addCleanup(lambda: db.conn().execute("DELETE FROM kullanici_depo") and db.conn().commit())
        with mock.patch("kalemra.pages.depo_sec", return_value=[2]):
            next(b for b in lp.findChildren(QPushButton) if b.text() == "Depoları Düzenle").click()
        self.assertEqual(lp.grid.rows[satir]["depolar"], db.val("SELECT ad FROM depo WHERE id = 2"))
        f = w.open("Satış Faturası")
        self.assertEqual([f.depo.itemData(i) for i in range(f.depo.count())], [2])  # yalnızca yetkili depo

    def test_yedekleme_ekrani_acilir_ve_ayarlara_gider(self):
        w = self.pencere()
        lp = w.open("Otomatik Yedekleme Ayarları")
        self.assertIn("kapalı", lp.toolTip())
        next(b for b in lp.findChildren(QPushButton) if b.text() == "Yedek Ayarları").click()
        self.assertIn("Sistem Parametreleri", w.docs.tabText(w.docs.currentIndex()))

    def test_dovizli_fatura_ekrani_ve_listeden_tahsilat(self):
        w = self.pencere()
        f = w.open("Satış Faturası")
        f.yeni()
        f._set_cari(db.one("SELECT id, kod, unvan FROM cari WHERE kod = 'M-10024'"))
        f.doviz.setCurrentIndex(f.doviz.findData("USD"))
        self.assertTrue(f.kur.isVisibleTo(f))
        f.kur.setText("30")
        f._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-01041'"), 1, 10, 0, 20)
        f._recalc()
        self.assertEqual(f.lbl["genel_toplam"].text(), "12,00 USD")
        f.kaydet()
        no = f.no.text()
        self.assertEqual(db.val("SELECT genel_toplam FROM fatura WHERE no = ?", no), 360)
        f.load(no)
        self.assertEqual(f.t.item(0, 4).text(), "10,00")  # döviz fiyatıyla açılır
        self.assertIn("Kalan", f.odeme_lbl.text())
        self.assertFalse(f.degisti())
        lp = w.open("Satış Fatura Listesi")
        lp.grid.selectRow(next(i for i, r in enumerate(lp.grid.rows) if r["no"] == no))
        self.assertEqual(lp.grid.current()["odeme"], "Açık")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "hesap": "K:1", "tutar": Decimal("360"), "kur": Decimal(0), "tarih": date.today(), "aciklama": ""}):
            next(b for b in lp.findChildren(QPushButton) if b.text() == "Tahsilat").click()
        self.assertEqual(next(r["odeme"] for r in lp.grid.rows if r["no"] == no), "Ödendi")

    def test_muhasebe_ekranlari_ve_mahsup_fisi(self):
        w = self.pencere()
        y = w.open("Yevmiye Defteri")
        self.assertTrue(y.grid.rows)
        d = pages._mahsup_dialog(w, y.refresh)
        for satir, (kod, b, a) in enumerate((("770", "100", ""), ("100", "", "100"))):
            cb = d.tablo.cellWidget(satir, 0)
            cb.setCurrentIndex(cb.findData(kod))
            d.tablo.setItem(satir, 2, QTableWidgetItem(b))
            d.tablo.setItem(satir, 3, QTableWidgetItem(a))
        with mock.patch("kalemra.pages.bilgi"):
            d.kaydet()
        no = next(r["fis_no"] for r in reversed(y.grid.rows) if r["kaynak"] == "MAN")
        y.grid.selectRow(next(i for i, r in enumerate(y.grid.rows) if r["fis_no"] == no))
        sil = next(b for b in y.findChildren(QPushButton) if b.text() == "Mahsup Fişini Sil")
        self.assertTrue(sil.isEnabled())
        y.grid.selectRow(next(i for i, r in enumerate(y.grid.rows) if r["kaynak"] == "OTO"))
        self.assertFalse(sil.isEnabled())  # otomatik fiş belgeden gelir
        m = w.open("Genel Geçici Mizan")
        top = m.grid.rows[-1]
        self.assertEqual((top["ad"], top["borc"]), ("TOPLAM", top["alacak"]))
        b = w.open("Bilanço")
        aktif, pasif = (next(r["tutar"] for r in b.grid.rows if r["ad"] == ad) for ad in ("AKTİF TOPLAMI", "PASİF TOPLAMI"))
        self.assertEqual(aktif, pasif)
        self.assertTrue(w.open("Gelir Tablosu").grid.rows)
        self.assertTrue(w.open("Hesap Planı").grid.rows)
        sv.mahsup_sil(no)

    def test_teklif_fiyat_listesi_fire_barkod_ve_ice_aktarma_ekranlari(self):
        w = self.pencere()
        cari = db.one("SELECT id, kod, unvan FROM cari WHERE kod = 'M-10024'")
        stok = db.one("SELECT * FROM stok WHERE kod = 'STK-01041'")
        lid = sv.fiyat_listesi_kaydet({"ad": "UI Liste", "tip": "S", "aktif": True},
                                      [{"stok_id": stok["id"], "fiyat": 77, "isk": 3}])
        db.save("cari", {"fiyat_listesi_id": lid}, cari["id"])
        self.addCleanup(lambda: db.save("cari", {"fiyat_listesi_id": None}, cari["id"]))
        t = w.open("Satış Teklifi")
        t.yeni()
        t._set_cari(cari)
        t._add_row(stok)
        self.assertEqual((t.t.item(0, 4).text(), t.t.item(0, 5).text()), ("77,00", "3"))  # listeden
        t._recalc()
        t.kaydet()
        no = t.no.text()
        self.assertEqual(db.val("SELECT durum FROM v_teklif WHERE no = ?", no), "Açık")
        html = pages.yz.belge_html("teklif", no)
        self.assertIn("SATIŞ TEKLİFİ", html)
        self.assertIn("Geçerlilik Tarihi", html)
        liste = w.open("Satış Teklifleri")
        liste.grid.selectRow(next(i for i, r in enumerate(liste.grid.rows) if r["no"] == no))
        dugme = {b.text(): b for b in liste.findChildren(QPushButton)}
        self.assertTrue(dugme["Siparişe Aktar"].isEnabled() and dugme["Reddet"].isEnabled())
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("Müşteri vazgeçti", True)):
            dugme["Reddet"].click()
        self.assertEqual(db.val("SELECT durum FROM v_teklif WHERE no = ?", no), "Reddedildi")
        self.assertFalse(dugme["Siparişe Aktar"].isEnabled())
        self.assertIsNotNone(w.open("Tedarikçi Teklifi"))
        self.assertIsNotNone(w.open("Teklif Karşılaştırma"))
        fl = w.open("Fiyat Listeleri")
        fl.grid.selectRow(next(i for i, r in enumerate(fl.grid.rows) if r["id"] == lid))
        d = pages._fiyat_dialog(w, fl.grid.current())
        r = next(i for i in range(d.tablo.rowCount()) if d.tablo.item(i, 0).text() == "STK-01041")
        self.assertEqual(d.tablo.item(r, 3).text(), "77,00")
        d.tablo.item(r, 3).setText("80")
        d.kaydet()
        self.assertEqual(sv.liste_fiyati(cari["id"], stok["id"], "S"), (80, 3))
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "tur": "Fire", "stok_id": stok["id"], "depo_id": 1, "miktar": Decimal(1), "tarih": date.today(),
                "aciklama": "UI kırılma"}), mock.patch("kalemra.pages.bilgi"):
            fno = pages.fire_dialog(w)
        self.assertTrue(fno.startswith("FIR-"))
        self.assertIn(fno, [r["belge_no"] for r in w.open("Fire & Ambar Fişleri").grid.rows])
        with mock.patch("kalemra.yazdir.onizleme") as on:
            pages.barkod_yazdir(w, [{"kod": "STK-01041"}])
        html = on.call_args[0][1]
        self.assertIn("kalemra://barkod/", html)
        doc = pages.yz._belge(html)
        self.assertFalse(doc.resource(QTextDocument.ImageResource, QUrl(
            next(u for u in html.split("'") if u.startswith("kalemra://barkod/")))).isNull())
        a = pages._aktarim_dialog(w)
        klasor = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, klasor, True)
        yol = os.path.join(klasor, "cari.csv")
        with open(yol, "w", encoding="utf-8-sig") as f:
            f.write("kod;unvan;tur\nUI-AKT;UI Aktarılan Cari;Müşteri\n")
        a.tur.setCurrentIndex(a.tur.findData("cari"))
        a.yol.setText(yol)
        a.onizle()
        self.assertIn("Hata yok", a.sonuc.toPlainText())
        a.aktar()
        self.assertTrue(db.one("SELECT id FROM cari WHERE kod = 'UI-AKT'"))
        for ad in ("Gider Analizi", "Nakit Akış Raporu", "Kâr / Zarar Analizi", "Ürün Satış Performansı",
                   "Satış Raporları"):
            sayfa = w.open(ad)
            sayfa.bas.setDate(sayfa.bit.date().addDays(1))  # boş aralık
            self.assertEqual(sayfa.grid.rows, [], ad)

    def test_yonetici_ozeti_karsilastirma_ve_doviz_gosterimi(self):
        w = self.pencere()
        d = w.open("Yönetici Özet Paneli")
        self.assertIn("Önceki yıl", d.c["ciro"].sub.text())
        d.kars.setCurrentIndex(d.kars.findData("donem"))
        y = date.today().year
        self.assertIn(f"Önceki dönem (01.01.{y - 1}-31.12.{y - 1})", d.c["ciro"].sub.text())
        d.kars.setCurrentIndex(d.kars.findData(None))
        self.assertNotIn("Önceki", d.c["ciro"].sub.text())
        tl_ciro = sum(r["satis"] for r in d.grid.rows)
        oranlar = [r["tahsilat"] for r in d.grid.rows]
        kur = db.val("SELECT kur FROM doviz_kur WHERE doviz = 'USD'")
        d.dvz.setCurrentIndex(d.dvz.findData("USD"))
        self.assertTrue(d.c["ciro"].value.text().startswith("$"))
        self.assertAlmostEqual(float(sum(r["satis"] for r in d.grid.rows)), float(tl_ciro / kur), places=2)
        self.assertTrue(d.grid.item(0, 2).text().startswith("$"))
        self.assertEqual([r["tahsilat"] for r in d.grid.rows], oranlar)  # oranlar dövizden bağımsız
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM doviz_kur_gecmis"), db.conn().commit()))
        with db.tx() as c:  # ciro ayın kuruyla çevrilir: kur geçmişi varsa bugünkü kur kullanılmaz
            c.execute("INSERT INTO doviz_kur_gecmis VALUES ('USD', ?, ?)", date(y - 1, 1, 1), kur * 2)
        d.refresh()
        self.assertAlmostEqual(float(sum(r["satis"] for r in d.grid.rows)), float(tl_ciro / kur / 2), places=2)
        k = w.open("Döviz Kasası & Kurlar")
        k.grid.selectRow(next(i for i, r in enumerate(k.grid.rows) if r["doviz"] == "USD"))
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"kur": Decimal("40")}):
            next(b for b in k.findChildren(QPushButton) if b.text() == "Kur Güncelle").click()
        self.assertEqual(db.val("SELECT kur FROM doviz_kur WHERE doviz = 'USD'"), 40)
        with self.assertRaises(ValueError):
            sv.kur_kaydet("USD", 0)
        sv.kur_kaydet("USD", kur)

    def test_dovizli_fatura_tahsilatinda_kur_farki_belgesi_olusur_ve_listelenir(self):
        w = self.pencere()
        cari = db.one("SELECT id FROM cari WHERE kod = 'M-10024'")["id"]
        h = {"tip": "S", "cari_id": cari, "tarih": date.today(), "depo_id": 1, "doviz": "USD", "kur": 30}
        sv.fatura_kaydet(h, [{"stok_id": db.val("SELECT id FROM stok WHERE kod = 'STK-01041'"), "miktar": 1,
                              "birim_fiyat": 10, "kdv_oran": 20}])
        alanlar = {}

        def ask(win, baslik, fields, data=None):
            alanlar.update({k: etiket for k, etiket, *_ in fields})
            return {"hesap": "K:1", "tutar": Decimal("384"), "kur": Decimal("32"), "tarih": date.today(),
                    "aciklama": "UI kur farkı"}
        with mock.patch("kalemra.pages.FormDialog.ask", side_effect=ask), mock.patch("kalemra.pages.bilgi") as b:
            self.assertTrue(pages.tahsilat_dialog(w, h["no"]))
        self.assertIn("12,00 USD", alanlar["tutar"])
        self.assertIn("işlem kuru", alanlar["kur"])
        self.assertIn("Kur farkı belgesi: KFR-", b.call_args[0][1])
        liste = w.open("Kur Farkı Belgeleri")
        r = next(r for r in liste.grid.rows if r["fatura_no"] == h["no"])
        self.assertEqual((r["tutar"], r["odeme_kur"]), (24, 32))

    def test_pos_tanimi_tahsilat_penceresinde_secilir_ve_listede_iptal_edilir(self):
        w = self.pencere()
        t = w.open("POS Tanımları")
        banka = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'TRY'")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "ad": "UI POS", "banka_hesap_id": banka, "komisyon": Decimal("1.5"), "valor_gun": 3, "aktif": True}):
            next(b for b in t.findChildren(QPushButton) if b.text() == "Yeni POS").click()
        pid = db.val("SELECT id FROM pos_tanim WHERE ad = 'UI POS'")
        cari = db.one("SELECT id FROM cari WHERE kod = 'M-10024'")["id"]
        h = {"tip": "S", "cari_id": cari, "tarih": date.today(), "depo_id": 1}
        sv.fatura_kaydet(h, [{"stok_id": db.val("SELECT id FROM stok WHERE kod = 'STK-01041'"), "miktar": 1,
                              "birim_fiyat": 100, "kdv_oran": 20}])
        secenek = {}

        def ask(win, baslik, fields, data=None):
            secenek.update({x[0]: x[3] for x in fields if len(x) > 3})  # seçim kutusu seçenekleri
            return {"hesap": f"P:{pid}", "tutar": Decimal("120"), "kur": None, "tarih": date.today(), "aciklama": ""}
        with mock.patch("kalemra.pages.FormDialog.ask", side_effect=ask), mock.patch("kalemra.pages.bilgi"):
            self.assertTrue(pages.tahsilat_dialog(w, h["no"]))
        self.assertIn(f"P:{pid}", [d for _, d in secenek["hesap"]])
        p = w.open("Banka POS Hareketleri")
        i = next(i for i, r in enumerate(p.grid.rows) if r["cari_id"] == cari and r["pos"] == "UI POS")
        self.assertEqual((p.grid.rows[i]["net"], p.grid.rows[i]["valor"]), (Decimal("118.20"), date.today() + timedelta(days=3)))
        p.grid.selectRow(i)
        iptal = next(b for b in p.findChildren(QPushButton) if b.text() == "İptal Et")
        self.assertTrue(iptal.isEnabled())
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("Yanlış tutar", True)):
            iptal.click()
        self.assertEqual(db.val("SELECT durum FROM pos_hareket WHERE pos_id = ?", pid), "İptal")

    def test_edefter_ekrani_sonraki_ayi_olusturur(self):
        kl = tempfile.mkdtemp()
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM edefter"),
                                 db.conn().execute("DELETE FROM parametre WHERE anahtar = 'e_klasor'"), db.conn().commit()))
        w = self.pencere()
        sv.param_kaydet("e_klasor", kl)
        p = w.open("e-Defter")
        sv.muhasebelestir()
        ilk = db.val("SELECT MIN(tarih) FROM yevmiye")
        with mock.patch("kalemra.pages.onay", return_value=True), mock.patch("kalemra.pages.bilgi") as bl:
            {b.text(): b for b in p.findChildren(QPushButton)}["Sonraki Ayı Oluştur"].click()
        self.assertIn(f"{ilk.month:02d}/{ilk.year} e-Defteri oluşturuldu", bl.call_args[0][1])
        r = p.grid.rows[0]
        self.assertEqual((r["donem"], r["maddeler"].split(" - ")[0]), (f"{ilk.month:02d}/{ilk.year}", "1"))
        self.assertTrue(os.path.exists(r["yevmiye_yol"]) and r["yevmiye_yol"].startswith(kl))
        with mock.patch("kalemra.pages.onay", return_value=True):
            {b.text(): b for b in p.findChildren(QPushButton)}["Son Ayı Geri Al"].click()
        self.assertEqual(p.grid.rows, [])

    def test_personel_ve_bordro_ekranlari(self):
        def temizle():
            with db.tx() as c:
                c.execute("DELETE FROM finans_hareket WHERE belge_no LIKE 'BRO-%' OR belge_no LIKE 'AVN-%'")
                c.execute("DELETE FROM bordro WHERE no LIKE 'BRD-%'")
                c.execute("DELETE FROM personel WHERE sicil LIKE 'U-%'")
        self.addCleanup(temizle)
        w = self.pencere()
        y = date.today().year
        p = w.open("Personel Kartları")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "sicil": "U-1", "ad_soyad": "Ekran Personeli", "tc": "", "departman_id": None, "gorev": "Uzman",
                "giris": date(y, 1, 1), "brut": 60000, "iban": ""}):
            {b.text(): b for b in p.findChildren(QPushButton)}["Yeni Personel"].click()
        self.assertEqual([r["durum"] for r in p.grid.rows if r["sicil"] == "U-1"], ["Aktif"])
        p.grid.selectRow(next(i for i, r in enumerate(p.grid.rows) if r["sicil"] == "U-1"))
        pd = {x.text(): x for x in p.findChildren(QPushButton)}
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"tur": False, "hesap": "K:1", "tutar": 300,
                                                                    "tarih": date(y, 1, 5)}), mock.patch("kalemra.pages.bilgi"):
            pd["Avans"].click()
        self.assertEqual([r["avans"] for r in p.grid.rows if r["sicil"] == "U-1"], [300])
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"net": 40000, "yil": str(y), "ay": 1}), \
                mock.patch("kalemra.pages.bilgi") as goster:
            pd["Netten Brüt"].click()
        self.assertIn("net ücretin brütü", goster.call_args[0][1])
        b = w.open("Ücret Bordroları")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"yil": str(y), "ay": 1}), mock.patch("kalemra.pages.bilgi"):
            {x.text(): x for x in b.findChildren(QPushButton)}["Bordro Hesapla"].click()
        r = next(x for x in b.grid.rows if x["no"] == f"BRD-{y}-01")
        self.assertEqual((r["durum"], r["donem"]), ("Bekliyor", f"01/{y}"))
        b.grid.selectRow(b.grid.rows.index(r))
        dugme = {x.text(): x for x in b.findChildren(QPushButton)}
        self.assertFalse(dugme["Ödemeyi Geri Al"].isEnabled())
        pid = db.val("SELECT id FROM personel WHERE sicil = 'U-1'")
        with mock.patch("kalemra.pages.FormDialog.ask", side_effect=[
                {"pid": pid}, {"gun": "28", "ek_odeme": 1000, "avans": 300, "kesinti": 500, "kesinti_aciklama": "İcra"}]):
            dugme["Satır Düzelt"].click()
        s = db.one("SELECT gun, ek_odeme, kesinti FROM bordro_satir WHERE personel_id = ?", pid)
        self.assertEqual((s["gun"], s["ek_odeme"], s["kesinti"]), (28, 1000, 800))
        pusula = pages.yz.bordro_pusulasi_html(r["no"])
        self.assertIn("Diğer Kesinti (İcra)", pusula)
        self.assertIn("Avans Kesintisi", pusula)
        r = next(x for x in b.grid.rows if x["no"] == f"BRD-{y}-01")
        b.grid.selectRow(b.grid.rows.index(r))
        banka = db.val("SELECT TOP 1 id FROM v_banka WHERE doviz = 'TRY' ORDER BY bakiye DESC")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"kalem": "sgk", "hesap": f"B:{banka}",
                                                                    "tarih": date.today()}), mock.patch("kalemra.pages.bilgi"), \
                mock.patch("kalemra.ui.QMessageBox.warning") as uyari:
            dugme["Ödeme Yap"].click()
        self.assertFalse(uyari.called, uyari.call_args)
        r = next(x for x in b.grid.rows if x["no"] == f"BRD-{y}-01")
        self.assertEqual(r["durum"], "Kısmi")
        b.grid.selectRow(b.grid.rows.index(r))
        self.assertFalse(dugme["Sil"].isEnabled())
        html = pages.yz.bordro_pusulasi_html(r["no"])
        self.assertIn("ÜCRET PUSULASI", html)
        self.assertIn("Ekran Personeli", html)
        bp = w.open("Bordro Parametreleri")
        self.assertIn("bordro_sgk_isveren", {x["anahtar"] for x in bp.grid.rows})
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM bordro_parametre"), db.conn().commit()))
        bp.yil.setCurrentIndex(bp.yil.findData(y + 1))
        bp.grid.selectRow(next(i for i, x in enumerate(bp.grid.rows) if x["anahtar"] == "bordro_asgari"))
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"deger": 40000}):
            {x.text(): x for x in bp.findChildren(QPushButton)}["Değiştir"].click()
        r = next(x for x in bp.grid.rows if x["anahtar"] == "bordro_asgari")
        self.assertEqual((r["deger"], r["kaynak"]), (pages.tl(40000), f"{y + 1} (kendi değeri)"))
        bp.yil.setCurrentIndex(bp.yil.findData(y))
        self.assertEqual(next(x for x in bp.grid.rows if x["anahtar"] == "bordro_asgari")["kaynak"], "Genel değer")

    def test_pivot_tasarimci_raporu_kurar_kaydeder_ve_ozel_rapordan_acilir(self):
        w = self.pencere()
        p = w.open("Pivot Rapor Tasarımcısı")
        p.kaynak.setCurrentIndex(p.kaynak.findData("masraf"))
        self.assertGreaterEqual(p.deger.findData("toplam"), 0)
        p.satir.setCurrentIndex(p.satir.findData("kategori"))
        p.sutun.setCurrentIndex(p.sutun.findData("ay"))
        p.donem.setCurrentIndex(p.donem.findData("bu_yil"))
        self.assertFalse(p.bas.isEnabled())
        r = p.olustur()
        self.assertEqual(p.grid.columnCount(), len(r["kolonlar"]) + 1)
        self.assertEqual(p.grid.rows[-1]["satir"], "TOPLAM")
        self.assertTrue(p.grid.item(p.grid.rowCount() - 1, 1).font().bold())
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("UI Masraf Pivot", True)), \
                mock.patch("kalemra.pages.onay", return_value=False), mock.patch("kalemra.pages.bilgi"):
            self.assertTrue(p.kaydet())
        p.kaynak.setCurrentIndex(p.kaynak.findData("satis"))
        o = w.open("Özel Raporlarım")
        satir = next(x for x in o.grid.rows if x["ad"] == "UI Masraf Pivot")
        self.assertEqual(satir["paylasim"], "Yalnız ben")
        o.grid.selectRow(o.grid.rows.index(satir))
        {b.text(): b for b in o.findChildren(QPushButton)}["Raporu Aç"].click()
        self.assertEqual((p.kaynak.currentData(), p.satir.currentData(), p.sutun.currentData()),
                         ("masraf", "kategori", "ay"))
        self.assertIs(w.docs.currentWidget(), p)
        sv.ozel_rapor_sil(satir["id"])

    def test_eposta_ayarlari_ve_mutabakat_gonderimi(self):
        w = self.pencere()
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM parametre WHERE anahtar LIKE 'smtp[_]%'"),
                                 db.conn().commit()))
        for k, v in (("smtp_sunucu", "smtp.example.com"), ("smtp_gonderen", "erp@example.com"), ("smtp_sifre", "S1fre-x")):
            sv.param_kaydet(k, v)
        p = w.open("E-posta Ayarları (SMTP)")
        satir = {r["anahtar"]: r["deger"] for r in p.grid.rows}
        self.assertEqual(set(satir), {k for k, *_ in sv.PARAMETRELER if k.startswith("smtp_")})
        self.assertEqual(satir["smtp_sifre"], "•••••••• (kayıtlı)")
        self.assertNotIn("smtp_sunucu", {r["anahtar"] for r in w.open("Sistem Parametreleri").grid.rows})
        with mock.patch("smtplib.SMTP") as smtp, mock.patch("kalemra.pages.bilgi"), \
                mock.patch("kalemra.pages.QInputDialog.getText", return_value=("test@example.com", True)):
            {b.text(): b for b in p.findChildren(QPushButton)}["Test E-postası Gönder"].click()
        self.assertEqual(smtp.return_value.__enter__.return_value.send_message.call_args[0][0]["To"], "test@example.com")
        a, b = (db.val("SELECT id FROM cari WHERE kod = ?", k) for k in ("M-10024", "M-10089"))
        db.save("cari", {"eposta": "muhasebe@example.com"}, a)
        db.save("cari", {"eposta": None}, b)
        with mock.patch("smtplib.SMTP") as smtp, mock.patch("kalemra.pages.bilgi") as bl, \
                mock.patch("kalemra.pages.FormDialog.ask", return_value={"tarih": date.today()}):
            giden, hatalar = pages.mutabakat_gonder(w, [a, b])
        self.assertEqual((giden, [k for k, _ in hatalar]), (["M-10024"], ["M-10089"]))
        mesaj = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
        ek = next(mesaj.iter_attachments())
        self.assertTrue(ek.get_content().startswith(b"%PDF"))
        self.assertIn("1 cariye", bl.call_args[0][1])

    def test_profil_ve_hakkinda_ekranlari(self):
        w = self.pencere()
        eski = sv.kullanici["ad_soyad"]
        self.addCleanup(lambda: sv.profil_guncelle(eski))
        p = w.open("Kullanıcı Profil Ayarları")
        self.assertNotIsInstance(p, ui.Placeholder)
        dugme = {b.text(): b for b in p.findChildren(QPushButton)}
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("UI Profil Adı", True)), \
                mock.patch("kalemra.pages.bilgi"):
            dugme["Ad Soyad Değiştir"].click()
        self.assertEqual(db.val("SELECT ad_soyad FROM kullanici WHERE id = ?", sv.kullanici["id"]), "UI Profil Adı")
        self.assertIn("Profil güncellendi", [r["islem"] for r in p.grid.rows])
        with mock.patch("kalemra.pages.sifre_dialog") as sd:
            dugme["Şifre Değiştir"].click()
        self.assertTrue(sd.called)
        for ekran in ("Lisans & Hakkında", "Sistem Lisans Bilgisi"):
            h = w.open(ekran)
            self.assertIn(f"KALEMRA ERP {sv.SURUM}", [r["deger"] for r in h.grid.rows])
        with mock.patch("kalemra.pages.bilgi"):
            {b.text(): b for b in h.findChildren(QPushButton)}["Bilgileri Kopyala"].click()
        self.assertIn("Lisans:", QApplication.clipboard().text())

    def test_cari_gruplari_departmanlar_ve_doviz_alim_satim_ekranlari(self):
        w = self.pencere()
        p = w.open("Cari Grupları")
        dugme = {b.text(): b for b in p.findChildren(QPushButton)}
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"ad": "UI Grup", "aciklama": None}):
            dugme["Yeni Grup"].click()
        gid = db.val("SELECT id FROM cari_grup WHERE ad = 'UI Grup'")
        db.save("cari", {"grup_id": gid}, db.val("SELECT id FROM cari WHERE kod = 'M-10024'"))
        p.refresh()
        r = next(x for x in p.grid.rows if x["ad"] == "UI Grup")
        self.assertEqual(r["adet"], 1)
        p.grid.selectRow(p.grid.rows.index(r))
        with mock.patch("kalemra.pages.Picker") as pk:
            dugme["Cariler"].click()
        self.assertEqual([x["kod"] for x in pk.call_args[0][3]], ["M-10024"])
        with mock.patch("kalemra.pages.onay", return_value=True):
            dugme["Sil"].click()
        self.assertFalse(db.val("SELECT COUNT(*) FROM cari_grup WHERE ad = 'UI Grup'"))
        d = w.open("Departmanlar")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"ad": "UI Dep", "sorumlu": "", "aktif": True}):
            {b.text(): b for b in d.findChildren(QPushButton)}["Yeni Departman"].click()
        self.assertIn("UI Dep", [x["ad"] for x in d.grid.rows])
        usd = db.val("SELECT MIN(id) FROM banka_hesap WHERE doviz = 'USD'")
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "islem": "Alış", "doviz_hesap": usd, "tl_hesap": "K:1", "doviz_tutar": Decimal("10"),
                "kur": Decimal("30"), "tarih": date.today(), "aciklama": ""}), mock.patch("kalemra.pages.bilgi") as b:
            no, tutar = pages.doviz_dialog(w)
        self.assertEqual(tutar, 300)
        self.assertIn(no, b.call_args[0][1])
        self.assertIn(no, [x["belge_no"] for x in w.open("Döviz Alım / Satım Fişleri").grid.rows])

    def test_ihracat_turu_kdv_sutununu_sifirlar_ve_kilitler(self):
        w = self.pencere()
        f = w.open("Satış Faturası")
        f.yeni()
        f._set_cari(db.one("SELECT id, kod, unvan FROM cari WHERE kod = 'M-10024'"))
        f._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-01041'"), 1, 100)
        self.assertEqual(f.t.item(0, 6).text(), "20")
        f.tur.setCurrentText(sv.IHRACAT)
        self.assertEqual(f.t.item(0, 6).text(), "0")
        self.assertFalse(f.t.item(0, 6).flags() & ui.Qt.ItemIsEditable)
        self.assertEqual(f.lbl["genel_toplam"].text(), f.lbl["ara_toplam"].text())
        f._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-01041'"), 1, 100)
        self.assertEqual(f.t.item(1, 6).text(), "0")
        f.tur.setCurrentIndex(0)
        self.assertEqual((f.t.item(0, 6).text(), f.t.item(1, 6).text()), ("20", "20"))

    def test_toplu_fatura_dialogu_irsaliyeleri_faturalar_ve_sonucu_gosterir(self):
        w = self.pencere()
        cari = db.one("SELECT id FROM cari WHERE kod = 'M-10024'")["id"]
        h = {"tip": "S", "cari_id": cari, "tarih": date.today(), "depo_id": 1}
        sv.irsaliye_kaydet(h, [{"stok_id": db.val("SELECT id FROM stok WHERE kod = 'STK-01041'"), "miktar": 1,
                                "birim_fiyat": 10, "kdv_oran": 20}])
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={
                "tarih": date.today(), "son_tarih": date.today(), "cari_id": cari, "birlestir": True,
                "vade_gun": Decimal("0")}), mock.patch("kalemra.pages.bilgi") as b:
            kesilen, _ = pages.toplu_fatura_dialog(w)
        self.assertIn(h["no"], kesilen[-1][1])
        self.assertIn("fatura kesildi", b.call_args[0][1])
        self.assertEqual(db.val("SELECT vade FROM fatura WHERE no = ?", kesilen[-1][0]), date.today())
        for no, _, _ in kesilen:
            sv.fatura_iptal(no, "UI testi")

    def test_birim_sutunu_fiyati_katsayiyla_cevirir_ve_koli_barkodu_okunur(self):
        w = self.pencere()
        sid = db.save("stok", {"kod": "UI-BR", "ad": "UI Kolili", "birim": "Adet", "satis_fiyati": 5, "kdv": 20})
        db.conn().execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, birim_fiyat) "
                          "VALUES (?, 1, '2026-01-01', 'DEVIR', N'Test açılış', 100, 1)", sid)
        db.conn().commit()
        st = w.open("Stok Kartları")
        st.refresh()
        st.grid.selectRow(next(i for i, r in enumerate(st.grid.rows) if r["kod"] == "UI-BR"))
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"birim": "Koli", "katsayi": Decimal("12"),
                                                                    "barkod": "UI-KOLI"}), mock.patch("kalemra.pages.bilgi"):
            {b.text(): b for b in st.findChildren(QPushButton)}["Birimler"].click()
        self.assertEqual(sv.stok_birimleri(sid)[1], ("Koli", 12))
        f = w.open("Satış Faturası")
        f.yeni()
        f._set_cari(db.one("SELECT id, kod, unvan FROM cari WHERE kod = 'M-10024'"))
        r = f._add_row(db.one("SELECT * FROM stok WHERE id = ?", sid), 2)
        self.assertEqual((f.t.item(r, 3).text(), f.t.item(r, 4).text()), ("Adet", "5,00"))
        f.t.item(r, 3).setText("Koli")
        self.assertEqual(f.t.item(r, 4).text(), "60,00")  # 5 × 12
        with mock.patch("kalemra.pages.QInputDialog.getText", return_value=("UI-KOLI", True)):
            f.barkod()
        self.assertEqual((f.t.item(1, 3).text(), f.t.item(1, 4).text()), ("Koli", "60,00"))
        with mock.patch("kalemra.ui.QMessageBox.warning") as uyari:
            f.kaydet()
        self.assertFalse(uyari.called, uyari.call_args)
        self.assertEqual(db.val("SELECT -SUM(giris - cikis) FROM stok_hareket WHERE belge_no = ?", f.no.text()), 36)
        f.load(f.no.text())
        self.assertEqual(f.t.item(0, 3).text(), "Koli")
        sv.fatura_iptal(f.no.text(), "UI testi")

    def test_lot_sutunu_belgeye_yazilir_ve_lot_takip_ekraninda_gorunur(self):
        w = self.pencere()
        sid = db.save("stok", {"kod": "UI-LOT", "ad": "UI Lotlu", "birim": "Adet", "lot_takip": True})
        self.assertEqual(w.open("Satış Siparişi").t.columnCount(), 9)  # siparişte stok hareketi yok, lot sütunu yok
        f = w.open("Alış Faturası")
        f.yeni()
        f._set_cari(db.one("SELECT id, kod, unvan FROM cari WHERE tur LIKE 'Tedarik%'"))
        r = f._add_row(db.one("SELECT * FROM stok WHERE id = ?", sid), 4, 10, 0, 20)
        with mock.patch("kalemra.ui.QMessageBox.warning") as b:
            f.kaydet()
        self.assertIn("lot / seri no girilmeli", b.call_args[0][2])
        f.t.item(r, 9).setText("UL-7")
        f.kaydet()
        self.assertEqual(db.val("SELECT lot FROM stok_hareket WHERE belge_no = ?", f.no.text()), "UL-7")
        f.load(f.no.text())
        self.assertEqual(f.t.item(0, 9).text(), "UL-7")
        p = w.open("Lot / Seri Takibi")
        satir = next(x for x in p.grid.rows if x["kod"] == "UI-LOT")
        self.assertEqual((satir["lot"], satir["bakiye"]), ("UL-7", 4))
        with mock.patch("kalemra.pages.Picker") as pk:
            p.grid.selectRow(p.grid.rows.index(satir))
            {b.text(): b for b in p.findChildren(QPushButton)}["Hareketler"].click()
        self.assertEqual(pk.call_args[0][3][0]["belge_no"], f.no.text())
        sv.fatura_iptal(f.no.text(), "UI testi")

    def test_donem_devri_ekrani_devri_yapar_ve_fisleri_listeler(self):
        w = self.pencere()
        yil = date.today().year - 1
        sv.donem_ekle(f"UI {yil}", date(yil, 1, 1), date(yil, 12, 31))
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM yevmiye WHERE fis_no IN (?, ?, ?)", f"GTK-{yil}",
                                                   f"KPN-{yil}", f"ACL-{yil + 1}"),
                                 db.conn().execute("UPDATE donem SET durum = N'AÇIK' WHERE YEAR(baslangic) = ?", yil),
                                 db.conn().execute("DELETE FROM donem WHERE ad = ?", f"UI {yil}"), db.conn().commit()))
        sv.mahsup_kaydet(date(yil, 5, 1), [{"hesap_kod": "100", "borc": 50}, {"hesap_kod": "600", "alacak": 50}])
        p = w.open("Dönem Açılış / Devir")
        dugme = {b.text(): b for b in p.findChildren(QPushButton)}
        with mock.patch("kalemra.pages.onay", return_value=True), mock.patch("kalemra.pages.bilgi") as b:
            dugme["Dönem Devri Yap"].click()
        self.assertIn("devri tamamlandı", b.call_args[0][1])
        self.assertLessEqual({f"GTK-{yil}", f"KPN-{yil}", f"ACL-{yil + 1}"}, {r["fis_no"] for r in p.grid.rows})
        p.grid.selectRow(next(i for i, r in enumerate(p.grid.rows) if r["fis_no"] == f"ACL-{yil + 1}"))
        with mock.patch("kalemra.pages.Picker") as pk:
            dugme["Fiş Detayı"].click()
        self.assertIn("570", [x["hesap_kod"] for x in pk.call_args[0][3]])

    def test_kur_degerleme_ekrani_onizler_kaydeder_ve_siler(self):
        w = self.pencere()
        cari = db.one("SELECT id FROM cari WHERE kod = 'M-10024'")["id"]
        h = {"tip": "S", "cari_id": cari, "tarih": date.today(), "depo_id": 1, "doviz": "EUR", "kur": 35}
        sv.fatura_kaydet(h, [{"stok_id": db.val("SELECT id FROM stok WHERE kod = 'STK-01041'"), "miktar": 1,
                              "birim_fiyat": 100, "kdv_oran": 20}])
        self.addCleanup(lambda: sv.fatura_iptal(h["no"], "UI testi"))
        p = w.open("Dönem Sonu Kur Değerlemesi")
        dugme = {b.text(): b for b in p.findChildren(QPushButton)}
        with mock.patch("kalemra.pages.FormDialog.ask", return_value={"tarih": date.today(), "USD": None,
                                                                    "EUR": Decimal("36")}), \
                mock.patch("kalemra.pages.onay", return_value=True) as o:
            dugme["Yeni Değerleme"].click()
        self.assertIn("Lehimize (646): ₺", o.call_args[0][1])
        r = next(r for r in p.grid.rows if r["tarih"] == date.today())
        satir = db.one("SELECT * FROM kur_degerleme_satir WHERE belge_no = ?", h["no"])
        self.assertEqual(satir["tutar"], 120)  # 120 € × (36 - 35)
        p.grid.selectRow(p.grid.rows.index(r))
        with mock.patch("kalemra.pages.Picker") as pk:
            dugme["Detay"].click()
        self.assertIn(h["no"], [x["ad"] for x in pk.call_args[0][3]])
        with mock.patch("kalemra.pages.onay", return_value=True):
            dugme["Sil"].click()
        self.assertFalse(db.val("SELECT COUNT(*) FROM kur_degerleme WHERE no = ?", r["no"]))

    def test_ebelge_listeden_gonderilir_ve_giden_kutusunda_gorunur(self):
        klasor = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, klasor, True)
        self.addCleanup(lambda: (db.conn().execute("DELETE FROM parametre WHERE anahtar LIKE 'e[_]%'"),
                                 db.conn().commit()))
        w = self.pencere()
        ayar = w.open("E-Dönüşüm Ayarları (GİB)")
        self.assertTrue(all(r["anahtar"].startswith("e_") for r in ayar.grid.rows))
        self.assertFalse(any(r["anahtar"].startswith("e_") for r in w.open("Sistem Parametreleri").grid.rows))
        sv.param_kaydet("e_klasor", klasor)
        cari = db.one("SELECT id FROM cari WHERE kod = 'M-10024'")["id"]
        h = {"tip": "S", "cari_id": cari, "tarih": date.today(), "depo_id": 1}
        sv.fatura_kaydet(h, [{"stok_id": db.val("SELECT id FROM stok WHERE kod = 'STK-01041'"), "miktar": 1,
                              "birim_fiyat": 10, "kdv_oran": 20}])
        sv.fatura_kesinlestir(h["no"])
        lp = w.open("Satış Fatura Listesi")
        gonder = next(b for b in lp.findChildren(QPushButton) if b.text() == "e-Belge Gönder")
        sec = lambda: lp.grid.selectRow(next(i for i, r in enumerate(lp.grid.rows) if r["no"] == h["no"]))
        sec()
        self.assertFalse(gonder.isEnabled())
        self.assertIn("kapalı", gonder.toolTip())
        sv.param_kaydet("e_aktif", True)
        lp.refresh()
        sec()
        self.assertTrue(gonder.isEnabled())
        with mock.patch("kalemra.pages.onay", return_value=True), mock.patch("kalemra.pages.bilgi"):
            gonder.click()
        sec()
        self.assertEqual(lp.grid.current()["ebelge"], "e-Arşiv: Gönderildi")
        self.assertFalse(gonder.isEnabled())
        kutu = w.open("e-Belge Giden Kutusu")
        r = next(r for r in kutu.grid.rows if r["belge_no"] == h["no"])
        self.assertTrue(r["gib_no"].startswith("NXA"))
        sv.fatura_iptal(h["no"], "Test")

    def test_yazdir_kaydedilmemis_belgeyi_basmaz(self):
        w = self.pencere()
        with mock.patch("kalemra.yazdir.onizleme") as on:
            t = self.kirli_talep(w)
            t.yazdir()  # hiç kaydedilmemiş
            t.kaydet()
            t._add_row(db.one("SELECT * FROM stok WHERE kod = 'STK-01430'"), 1)
            t.yazdir()  # kayıtlı ama değişmiş
            on.assert_not_called()
            t.kaydet()
            t.yazdir()
            on.assert_called_once()
            self.assertIn(t.no.text(), on.call_args.args[1])
        bilgiler = [m for k, m in self.mesajlar if k == "information"]
        self.assertTrue(any("Kaydedilmemiş belge" in m for m in bilgiler))
        self.assertTrue(any("kaydedilmemiş değişiklikler" in m for m in bilgiler))

    def test_liste_yazdirma_yetkiye_bagli(self):
        from kalemra.pages import yazdir_aktif
        w = self.pencere("ali", "123456")  # Excel'e aktarma özel yetkisi yok
        w.open("Stok Kartları")
        with mock.patch("kalemra.yazdir.onizleme") as on:
            yazdir_aktif(w)
            on.assert_not_called()
            w2 = self.pencere()
            lp = w2.open("Satış Fatura Listesi")
            lp.search.setText("M-10089")  # çıktı süzülmüş listeyi basar
            yazdir_aktif(w2)
            html = on.call_args.args[1]
            self.assertEqual(html.count("M-10089"), len(lp.grid.rows))
            self.assertNotIn("M-10024", html)
            self.assertTrue(on.call_args.kwargs["yatay"])
        self.assertTrue(any("yetkiniz yok" in m for k, m in self.mesajlar if k == "information"))

    # --- talep & iade ekran akışları ---
    def test_talep_onaylanir_ve_siparise_aktarilir(self):
        w = self.pencere("can", "123456")  # Satın Alma Müdürü; örnek talebi admin açtı
        no = db.val("SELECT TOP 1 no FROM v_talep WHERE durum = N'Onay Bekliyor' ORDER BY id")
        t = w.open("Satın Alma Talebi")
        t.load(no)
        t.onayla()
        self.assertIn("Onaylandı", t.durum.text())
        s = w.open("Satın Alma Siparişi")
        s.yeni()
        s.aktar_belge("talep", db.one("SELECT * FROM v_talep WHERE no = ?", no))
        self.assertIsNone(s.cari_id)  # talepte tedarikçi yok
        s.cari_kod.setText("T-20092")
        s.cari_bul()
        s.kaydet()
        self.assertFalse(s.degisti())
        self.assertEqual(db.val("SELECT durum FROM v_talep WHERE no = ?", no), "Siparişleşti")

    def test_satis_iadesi_faturadan_aktarilir(self):
        w = self.pencere()
        f = db.one("SELECT TOP 1 * FROM v_fatura WHERE tip = 'S' AND iade = 0 AND durum <> N'İptal' ORDER BY id DESC")
        bakiye = lambda: db.val("SELECT bakiye FROM v_cari WHERE id = ?", f["cari_id"])
        once = bakiye()
        i = w.open("Satış İade Faturası")
        i.yeni()
        i.aktar_belge("fatura", f)
        self.assertEqual(i.belge.text(), f["no"])
        while i.t.rowCount() > 1:  # tek kalem, 1 adet iade
            i.t.setCurrentCell(1, 0)
            i.satir_sil()
        i.t.item(0, 2).setText("1")
        i.kaydet()
        iade = db.one("SELECT * FROM fatura WHERE no = ?", i.no.text())
        self.assertTrue(iade["iade"])
        self.assertEqual(bakiye(), once - iade["genel_toplam"])
        lp = w.open("Satış İade Faturaları")
        self.assertIn(i.no.text(), [r["no"] for r in lp.grid.rows])


if __name__ == "__main__":
    unittest.main()
