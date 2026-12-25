"""Örnek verilerle ilk kurulum. Varsayılan giriş: admin / admin
Bütün firma, kişi, banka, IBAN, vergi no ve telefonlar hayalîdir (numaralar bilerek geçersiz: TR00…, 000 00 0x)."""
import random
from datetime import date, timedelta

from . import db, services as sv

CARILER = [  # kod, ünvan, tür, telefon, şehir, risk limiti, adres, vergi dairesi, vergi no
    ("M-10024", "Demo Makine Sanayi A.Ş.", "Müşteri (Alıcı)", "0212 000 00 01", "İstanbul", 500000,
     "Örnek Mah. 1. Sok. No:1 Başakşehir/İstanbul", "Örnek V.D.", "0000000011"),
    ("T-20045", "Demo Lojistik Ltd. Şti.", "Tedarikçi (Satıcı)", "0216 000 00 02", "İstanbul", 400000,
     "Örnek Mah. 2. Sok. No:2 Tuzla/İstanbul", "Örnek V.D.", "0000000012"),
    ("M-10089", "Demo Metal Ticaret A.Ş.", "Müşteri (Alıcı)", "0232 000 00 03", "İzmir", 300000,
     "Örnek Mah. 3. Sok. No:3 Çiğli/İzmir", "Örnek V.D.", "0000000013"),
    ("M-10112", "Demo İnşaat Malzemeleri Ltd. Şti.", "Müşteri (Alıcı)", "0312 000 00 04", "Ankara", 450000,
     "Örnek Mah. 4. Sok. No:4 Yenimahalle/Ankara", "Örnek V.D.", "0000000014"),
    ("T-20092", "Demo Endüstriyel Çözümler Ltd. Şti.", "Tedarikçi (Satıcı)", "0212 000 00 05", "İstanbul", 250000,
     "Örnek Mah. 5. Sok. No:5 Esenyurt/İstanbul", "Örnek V.D.", "0000000015"),
    ("M-10156", "Demo Yapı Malzemeleri Ltd. Şti.", "Müşteri (Alıcı)", "0224 000 00 06", "Bursa", 150000,
     "Örnek Mah. 6. Sok. No:6 Nilüfer/Bursa", "Örnek V.D.", "0000000016"),
    ("M-10204", "Demo Proje ve İnşaat A.Ş.", "Müşteri (Alıcı)", "0212 000 00 07", "İstanbul", 400000,
     "Örnek Mah. 7. Sok. No:7 Sarıyer/İstanbul", "Örnek V.D.", "0000000017"),
]
STOKLAR = [  # kod, ad, kategori, birim, hedef miktar, kritik, maliyet, satış
    ("STK-00142", "Çelik Sac ST37 (210 kg)", "Hammadde", "Adet", 12, 25, 3600, 4500),
    ("STK-00289", "Rulman 6204-2RS", "Yedek Parça", "Adet", 50, 15, 140, 180),
    ("STK-00511", "Kaynak Elektrodu 3.25mm", "Sarf Malzeme", "Kutu", 15, 10, 500, 650),
    ("STK-00824", "Sanayi Tipi Redüktör 0.75kW", "Makine", "Adet", 2, 5, 11000, 14200),
    ("STK-01041", "Endüstriyel Kayış 13x1250", "Yedek Parça", "Adet", 120, 30, 160, 210),
    ("STK-01205", "Civata & Somun Seti M12", "Sarf Malzeme", "Adet", 5200, 1000, 2.5, 3.5),
    ("STK-01430", "Pnömatik Silindir 50x100", "Otomasyon", "Adet", 4, 10, 1900, 2450),
    ("STK-01588", "PLC Kontrol Ünitesi", "Otomasyon", "Adet", 15, 5, 10000, 12800),
]
BANKALAR = [  # banka, şube, tür, iban, döviz, giren, çıkan, blokeli
    ("Örnek Banka A", "Merkez Şubesi", "TL Ticari Cari", "TR00 0000 0000 0000 0000 0000 01", "TRY", 14250000, 10120000, 0),
    ("Örnek Banka B", "Kurumsal Şube", "TL Ticari Cari", "TR00 0000 0000 0000 0000 0000 02", "TRY", 9840000, 6640000, 50000),
    ("Örnek Banka C", "Ticari Şube", "USD Döviz Hesabı", "TR00 0000 0000 0000 0000 0000 03", "USD", 200000, 100000, 0),
    ("Örnek Banka D", "Kurumsal Şube", "EUR Döviz Hesabı", "TR00 0000 0000 0000 0000 0000 04", "EUR", 120000, 60000, 0),
    ("Örnek Banka E", "Merkez Şubesi", "POS Havuz Hesabı", "TR00 0000 0000 0000 0000 0000 05", "TRY", 2450000, 1320000, 120000),
    ("Örnek Banka F", "Ticari Şube", "Kredi Ödeme Hesabı", "TR00 0000 0000 0000 0000 0000 06", "TRY", 1150000, 950000, 0),
]


# Talep onaylar; 100.000 ₺ üstü için "Onay Limiti Sınırsız" özel yetkisi verilmedi
SATIN_ALMA_MUDURU = ("Satın Alma Müdürü", "Satın alma talebi onayı, sipariş ve tedarikçi işlemleri",
                     ("Satın Alma", "Stok & Depo", "Cari Hesaplar"), (sv.TALEP_EKRAN,))
SATIN_ALMA_KULLANICI = ("can", "Demo Satın Alma", SATIN_ALMA_MUDURU[0])


def rol_ekle(c, ad, tanim, izinli, onay_ekranlari=()):
    """izinli None ise tam yetki; değilse modüllerde okuma/yazma/güncelleme, onay yalnızca onay_ekranlari'nda."""
    rid = db.save("rol", {"ad": ad, "tanim": tanim})
    for ekran, ozel_ad in sv.EKRANLAR:
        ok = izinli is None or ekran.split(" - ")[0] in izinli
        c.execute("INSERT INTO yetki VALUES (?,?,?,?,?,?,?,?,?)", rid, ekran, ok, ok, ok,
                  ok and izinli is None, izinli is None or ekran in onay_ekranlari, ozel_ad, izinli is None)
    return rid


def run():
    random.seed(2026)
    c = db.conn()
    ins = lambda t, d: db.save(t, d)

    ins("sirket", {"unvan": "DEMO ENDÜSTRİ A.Ş.", "vergi_dairesi": "Örnek V.D.", "vergi_no": "0000000002",
                   "ticaret_sicil": "000000-0", "adres": "Örnek Mah. Demo Cad. No:1, Şişli / İstanbul",
                   "telefon": "0212 000 00 00", "eposta": "info@example.com"})
    sube = {ad: ins("sube", {"ad": ad}) for ad in ("İstanbul Merkez", "Ankara Şube", "İzmir Şube")}
    depolar = {ad: ins("depo", {"ad": ad, "sube_id": sube[s]}) for ad, s in (
        ("Merkez Lojistik Depo", "İstanbul Merkez"), ("Tuzla Lojistik", "İstanbul Merkez"),
        ("Ankara Şube Depo", "Ankara Şube"), ("İzmir Depo", "İzmir Şube"))}
    merkez = depolar["Merkez Lojistik Depo"]
    for yil in range(2026, max(2026, date.today().year) + 1):  # kurulum yılı da açık olsun; kayıtlar açık döneme yapılır
        ins("donem", {"ad": f"{yil} Mali Yılı", "baslangic": date(yil, 1, 1), "bitis": date(yil, 12, 31)})
    for d, k in (("TRY", 1), ("USD", 35), ("EUR", 38)):
        c.execute("INSERT INTO doviz_kur VALUES (?, ?)", d, k)  # doviz_kur'da id yok, save() kullanılamaz
    c.commit()

    roller = {}
    for ad, tanim, izinli in (
            ("Yönetici (Admin)", "Tam yetkili sistem yöneticisi", None),
            ("Muhasebe", "Finans, cari ve raporlar", ("Cari Hesaplar", "Finans", "Raporlar", "Satın Alma", "Satış & Fatura")),
            ("Satış", "Satış faturası ve cari işlemleri", ("Satış & Fatura", "Cari Hesaplar", "Stok & Depo")),
            ("Depo", "Stok ve depo işlemleri", ("Stok & Depo", "Satın Alma"))):
        roller[ad] = rol_ekle(c, ad, tanim, izinli)
    roller[SATIN_ALMA_MUDURU[0]] = rol_ekle(c, *SATIN_ALMA_MUDURU)
    c.commit()
    for kadi, ad, rol in (("admin", "Demo Yönetici", "Yönetici (Admin)"), ("mehmet", "Demo Muhasebe", "Muhasebe"),
                          ("ayse", "Demo Satış", "Satış"), ("ali", "Demo Depo", "Depo"), SATIN_ALMA_KULLANICI):
        ins("kullanici", {"kullanici_adi": kadi, "ad_soyad": ad, "sifre_hash": sv.hash_pw(kadi if kadi == "admin" else "123456"),
                          "rol_id": roller[rol], "sube_id": sube["İstanbul Merkez"]})
    sv.kullanici = db.one("SELECT * FROM kullanici WHERE kullanici_adi = 'admin'")

    cari = {}
    for kod, unvan, tur, tel, sehir, risk, adres, vd, vno in CARILER:
        cari[kod] = ins("cari", {"kod": kod, "unvan": unvan, "tur": tur, "telefon": tel, "sehir": sehir,
                                 "risk_limiti": risk, "adres": adres, "vergi_dairesi": vd, "vergi_no": vno})
    stok = {}
    for kod, ad, kat, birim, _, kritik, mal, sat in STOKLAR:
        stok[kod] = ins("stok", {"kod": kod, "ad": ad, "kategori": kat, "birim": birim, "kritik": kritik,
                                 "birim_maliyet": mal, "satis_fiyati": sat, "barkod": "200" + kod[-5:].zfill(10)})
    kasa = ins("kasa", {"ad": "Merkez Kasa"})
    bankalar = []
    for banka, sb, tur, iban, dvz, giren, cikan, blokeli in BANKALAR:
        bid = ins("banka_hesap", {"banka": banka, "sube": sb, "tur": tur, "iban": iban, "doviz": dvz, "blokeli": blokeli})
        bankalar.append(bid)
        c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, belge_no, aciklama, giris, cikis) "
                  "VALUES (?, 'B', ?, 'DEVIR', N'Açılış devri', ?, ?)", date(2026, 1, 1), bid, giren, cikan)
    c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, belge_no, aciklama, giris) "
              "VALUES (?, 'K', ?, 'DEVIR', N'Açılış devri', 480000)", date(2026, 1, 1), kasa)
    # örnek geçmiş stok sırasına ve risk limitine bakmadan üretilir; kurallar kurulum sonunda varsayılana döner
    c.execute("INSERT INTO parametre (anahtar, deger) VALUES ('eksi_stok', '1'), ('risk_engel', '0')")
    c.commit()

    # 2026 satış/alış geçmişi: dashboard ve raporlar dolu görünsün
    musteriler = [v for k, v in cari.items() if k.startswith("M")]
    tedarikciler = [v for k, v in cari.items() if k.startswith("T")]
    fiyat = {stok[k]: (mal, sat) for k, _, _, _, _, _, mal, sat in STOKLAR}
    for ay in range(1, 13):
        for i in range(6 if ay < 12 else 2):
            gun = date(2026, ay, min(2 + i * 4, 18 if ay == 12 else 28))
            satirlar = [{"stok_id": sid, "miktar": random.randint(1, 8) * (200 if fiyat[sid][1] < 10 else 1),
                         "birim_fiyat": fiyat[sid][1], "isk": 0, "kdv_oran": 20}
                        for sid in random.sample(list(fiyat), 3)]
            satirlar[0]["miktar"] *= 5 if fiyat[satirlar[0]["stok_id"]][1] > 1000 else 1
            cid = random.choice(musteriler)
            no = sv.yeni_no("FT")
            sv.fatura_kaydet({"tip": "S", "no": no, "belge_no": no.replace("FT", "IRS"), "cari_id": cid,
                              "tarih": gun, "vade": gun + timedelta(days=30), "depo_id": merkez,
                              "fatura_turu": "Toptan Satış Faturası", "odeme_sarti": "30 Gün Vadeli Havale"}, satirlar)
            genel = db.val("SELECT genel_toplam FROM fatura WHERE no = ?", no)
            if gun < date(2026, 12, 1):
                sv.finans_fis("Tahsilat", "B", random.choice(bankalar[:2]), genel * random.choice((80, 85, 90, 100)) / 100,
                              min(gun + timedelta(days=random.randint(5, 25)), date(2026, 12, 18)), cid, "Havale ile tahsilat")
        no = sv.yeni_no("AF")
        sid = random.choice(list(fiyat))
        sv.fatura_kaydet({"tip": "A", "no": no, "belge_no": no.replace("AF", "AIR"), "cari_id": random.choice(tedarikciler),
                          "tarih": date(2026, ay, 3), "vade": date(2026, ay, 3) + timedelta(days=30), "depo_id": merkez,
                          "odeme_sarti": "30 Gün Vadeli"},
                         [{"stok_id": sid, "miktar": 5, "birim_fiyat": fiyat[sid][0], "isk": 0, "kdv_oran": 20}])

    # Sipariş → irsaliye örnekleri: bekleyen siparişler, kısmi teslim, mal kabul bekleyen alış siparişi
    for tip, kod, kalemler, kismi in (("S", "M-10024", [("STK-00142", 4), ("STK-00289", 10)], True),
                                      ("S", "M-10112", [("STK-01588", 2)], False),
                                      ("A", "T-20092", [("STK-00824", 6), ("STK-01430", 12)], False)):
        sid = sv.siparis_kaydet({"tip": tip, "no": sv.yeni_no(sv.BELGE_ONEK["siparis", tip], "siparis"),
                                 "cari_id": cari[kod], "tarih": date(2026, 12, 10), "teslim_tarihi": date(2026, 12, 24),
                                 "depo_id": merkez, "odeme_sarti": "30 Gün Vadeli"},
                                [{"stok_id": stok[k], "miktar": m, "birim_fiyat": fiyat[stok[k]][1 if tip == "S" else 0],
                                  "kdv_oran": 20} for k, m in kalemler])
        if kismi:
            satir = sv.aktar_satirlari("siparis", sid)[:1]
            satir[0]["miktar"] = 2
            sv.irsaliye_kaydet({"tip": tip, "no": sv.yeni_no("IRS", "irsaliye"), "cari_id": cari[kod],
                                "tarih": date(2026, 12, 12), "depo_id": merkez}, satir)

    # Kritik stoklar için onay bekleyen satın alma talebi
    tno = sv.yeni_no("TLP", "talep")
    sv.talep_kaydet({"no": tno, "tarih": date(2026, 12, 16), "ihtiyac_tarihi": date(2026, 12, 30), "depo_id": merkez,
                     "aciklama": "Kritik seviyedeki ürünler için ikmal"},
                    [{"stok_id": stok[k], "miktar": m, "birim_fiyat": fiyat[stok[k]][0], "kdv_oran": 20}
                     for k, m in (("STK-00142", 15), ("STK-01430", 8))])  # onay limitinin altında: Satın Alma Müdürü onaylayabilsin
    sv.talep_onaya_gonder(tno)

    # Geçmiş hareketlerden sonra stokları tasarımdaki miktarlara getiren açılış devri
    for kod, _, _, _, hedef, *_ in STOKLAR:
        mevcut = db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM stok_hareket WHERE stok_id = ?", stok[kod])
        merkez_pay = hedef - (4 if kod == "STK-00142" else 0)
        c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, birim_fiyat) "
                  "VALUES (?, ?, ?, 'DEVIR', N'Açılış devri', ?, 0)", stok[kod], merkez, date(2026, 1, 1),
                  merkez_pay - mevcut)
        if kod == "STK-00142":
            c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris) "
                      "VALUES (?, ?, ?, 'DEVIR', N'Açılış devri', 4)", stok[kod], depolar["Tuzla Lojistik"], date(2026, 1, 1))

    for tip, kod, vade, tutar in (("Alınan", "M-10204", date(2026, 12, 21), 280000),
                                  ("Verilen", "T-20092", date(2026, 12, 23), 185000),
                                  ("Alınan", "M-10089", date(2026, 12, 26), 150000)):
        # açılış portföyü: cari etkisi devir bakiyesinde, bu yüzden hareket yazılmaz
        c.execute("INSERT INTO cek_senet (tip, no, cari_id, vade, tutar, durum, kayit_tarihi, aciklama) "
                  "VALUES (?,?,?,?,?,?,?,N'Açılış portföyü')", tip, f"CEK-{random.randint(100000, 999999)}",
                  cari[kod], vade, tutar, "Portföyde" if tip == "Alınan" else "Ödenecek", date(2026, 1, 1))
    c.execute("DELETE FROM parametre")
    c.commit()
    sv.maliyet_yenile_hepsi()  # örnek hareketler doğrudan yazıldı
    sv.log("Sistem", db.DATABASE, "İlk kurulum tamamlandı", "Başarılı")
    sv.kullanici = None
