"""İş kuralları: oturum, yetki, fatura/finans kayıtları. UI'dan bağımsızdır."""
import calendar
import ctypes
import hashlib
import hmac
import os
import base64
import json
import re
import sys
import uuid
from datetime import date, datetime, timedelta
from collections import Counter, defaultdict
from bisect import bisect_right
from itertools import groupby
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from . import db, ebelge as eb

KURUS = Decimal("0.01")
EKRANLAR = [  # (ekran, özel yetki adı) — Rol & Yetki matrisinin satırları
    ("Satın Alma - Talep / Sipariş", "Onay Limiti Sınırsız"),
    ("Satın Alma - Alış Faturası", "Maliyet Güncelleyebilir"),
    ("Satış & Fatura - Fatura Girişi", "Fiyat Değiştirebilir"),
    ("Satış & Fatura - Fatura İptal", "Geriye Dönük İşlem"),
    ("Stok & Depo - Stok Kartları", "Maliyet Görebilir"),
    ("Stok & Depo - Depo Transfer", "Onaysız Sevk"),
    ("Cari Hesaplar - Cari Kartlar", "Risk Limiti Değiştirebilir"),
    ("Finans - Banka & Kasa", "Ödeme Onayı Verebilir"),
    ("Finans - Personel & Bordro", "Bordro Ödemesi Yapabilir"),
    ("Raporlar - Mali Analizler", "Excel'e Aktarabilir"),
    ("Sistem - Kullanıcı Yetkileri", "Sadece Admin"),
]

kullanici = None  # oturumdaki kullanıcı (dict)


# --- Oturum & yetki ---------------------------------------------------------
def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"


def check_pw(pw, stored):
    return hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)


KILIT_DENEME, KILIT_DAKIKA = 5, 15


def izinli_depolar(kullanici_id=None):
    """Kullanıcının işlem yapabildiği depo id'leri; kısıt tanımlanmamışsa None (tüm depolar)."""
    ids = [r["depo_id"] for r in db.q("SELECT depo_id FROM kullanici_depo WHERE kullanici_id = ?",
                                      kullanici_id or kullanici["id"])]
    return ids or None


def depo_kontrol(*depo_ids):
    izinli = izinli_depolar()
    for d in depo_ids:
        if izinli is not None and d is not None and d not in izinli:
            ad = db.val("SELECT ad FROM depo WHERE id = ?", d)
            raise PermissionError(f"{ad} deposunda işlem yetkiniz yok (Sistem → Şube ve Depo Yetkileri).")


def depo_yetki_kaydet(kullanici_id, depo_ids):
    """Boş liste: kısıt kaldırılır, kullanıcı tüm depolarda işlem yapar."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    with db.tx() as c:
        c.execute("DELETE FROM kullanici_depo WHERE kullanici_id = ?", kullanici_id)
        for d in depo_ids:
            c.execute("INSERT INTO kullanici_depo (kullanici_id, depo_id) VALUES (?, ?)", kullanici_id, d)
    kadi = db.val("SELECT kullanici_adi FROM kullanici WHERE id = ?", kullanici_id)
    adlar = ", ".join(r["ad"] for r in db.q(f"SELECT ad FROM depo WHERE id IN ({','.join('?' * len(depo_ids))})",
                                            *depo_ids)) if depo_ids else "tüm depolar"
    log("Sistem", kadi, f"Depo yetkisi: {adlar}"[:200], "Güncellendi")
    return True


def login(kadi, pw):
    """Başarılıysa kullanıcıyı, hatalıysa None döner; kilitli hesapta PermissionError fırlatır."""
    global kullanici
    u = db.one("""SELECT k.*, r.ad AS rol, s.ad AS sube FROM kullanici k
                  JOIN rol r ON r.id = k.rol_id LEFT JOIN sube s ON s.id = k.sube_id
                  WHERE k.kullanici_adi = ? AND k.aktif = 1""", kadi)
    simdi = datetime.now()
    _kilit_kontrol(u, kadi)
    if not u or not check_pw(pw, u["sifre_hash"]):
        if u:
            sayi = u["hatali_giris"] + 1
            kilit = simdi + timedelta(minutes=KILIT_DAKIKA) if sayi >= KILIT_DENEME else None
            db.save("kullanici", {"hatali_giris": 0 if kilit else sayi, "kilit_bitis": kilit}, u["id"])
            log("Sistem", kadi, f"Hesap kilitlendi ({KILIT_DENEME} hatalı deneme)" if kilit else
                f"Hatalı şifre ({sayi}/{KILIT_DENEME})", "Başarısız", u["id"])
        else:
            log("Sistem", kadi[:50], "Bilinmeyen ya da pasif kullanıcıyla giriş denemesi", "Başarısız", None)
        return None
    if u["hatali_giris"] or u["kilit_bitis"]:
        db.save("kullanici", {"hatali_giris": 0, "kilit_bitis": None}, u["id"])
    kullanici = u
    log("Sistem", u["kullanici_adi"], "Oturum açıldı", "Başarılı")
    return u


def _kilit_kontrol(u, kadi):
    if u and u["kilit_bitis"] and u["kilit_bitis"] > datetime.now():
        log("Sistem", kadi, "Kilitli hesaba giriş denemesi", "Başarısız", u["id"])
        raise PermissionError(f"Hesap çok sayıda hatalı deneme nedeniyle {u['kilit_bitis']:%H:%M}'e kadar kilitli. "
                              "Yönetici şifre sıfırlayarak kilidi açabilir.")


def windows_hesabi():
    """Programı çalıştıran Windows oturumunun hesabı (ALAN\\KULLANICI, büyük harf); Windows dışında None."""
    if sys.platform != "win32":
        return None
    boy = ctypes.c_ulong(512)
    tampon = ctypes.create_unicode_buffer(512)
    return tampon.value.upper() if ctypes.windll.secur32.GetUserNameExW(2, tampon, ctypes.byref(boy)) else None


def windows_bagla(kullanici_id, hesap):
    """Yönetici bir kullanıcıya Windows hesabı bağlar (boş = bağlantıyı kaldırır)."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    hesap = (hesap or "").strip().upper() or None
    if hesap and not re.fullmatch(r"[^\\\s]+\\[^\\\s]+", hesap):
        raise ValueError("Windows hesabı ALAN\\kullanıcı biçiminde girilmeli (ör. FIRMA\\AHMET).")
    kadi = db.val("SELECT kullanici_adi FROM kullanici WHERE id = ?", kullanici_id)
    if not kadi:
        raise ValueError("Kullanıcı bulunamadı.")
    if hesap and (diger := db.val("SELECT MAX(kullanici_adi) FROM kullanici WHERE windows_hesap = ? AND id <> ?",
                                  hesap, kullanici_id)):
        raise ValueError(f"{hesap} zaten {diger} kullanıcısına bağlı.")
    db.save("kullanici", {"windows_hesap": hesap}, kullanici_id)
    log("Sistem", kadi, f"Windows hesabı bağlandı: {hesap}" if hesap else "Windows hesabı bağlantısı kaldırıldı",
        "Güncellendi")
    return True


def windows_login():
    """Kurumsal giriş (SSO): Windows oturumunun hesabı etkin bir kullanıcıya bağlıysa şifresiz oturum açar.
    Bağlı değilse None; kilitli hesapta PermissionError."""
    global kullanici
    hesap = windows_hesabi()
    u = hesap and db.one("""SELECT k.*, r.ad AS rol, s.ad AS sube FROM kullanici k
                            JOIN rol r ON r.id = k.rol_id LEFT JOIN sube s ON s.id = k.sube_id
                            WHERE k.windows_hesap = ? AND k.aktif = 1""", hesap)
    if not u:
        log("Sistem", (hesap or "?")[:50], "Windows hesabıyla giriş: bağlı etkin kullanıcı yok", "Başarısız", None)
        return None
    _kilit_kontrol(u, u["kullanici_adi"])
    kullanici = u
    log("Sistem", u["kullanici_adi"], f"Oturum açıldı (Windows hesabı {hesap})", "Başarılı")
    return u


def sifre_kontrol(pw, ad="Şifre"):
    if len(pw) < 8 or not any(ch.isalpha() for ch in pw) or not any(ch.isdigit() for ch in pw):
        raise ValueError(f"{ad} en az 8 karakter olmalı ve en az bir harf ile bir rakam içermeli.")


SURUM = "v5.0.0"


def profil_guncelle(ad_soyad):
    """Oturumdaki kullanıcı kendi ad soyadını değiştirir (yetki gerekmez; başkasınınki Kullanıcı Yetkileri'nden)."""
    ad_soyad = (ad_soyad or "").strip()
    if not kullanici:
        raise PermissionError("Oturum açılmamış.")
    if not 3 <= len(ad_soyad) <= 100:
        raise ValueError("Ad soyad 3-100 karakter olmalı.")
    with db.tx() as c:
        c.execute("UPDATE kullanici SET ad_soyad = ? WHERE id = ?", ad_soyad, kullanici["id"])
    kullanici["ad_soyad"] = ad_soyad
    log("Sistem", kullanici["kullanici_adi"], "Profil güncellendi", "Güncellendi")
    return True


def sistem_bilgisi():
    """Hakkında / lisans ekranı için [(bileşen, değer)]."""
    import sys
    import pyodbc
    import PySide6
    sql = db.val("SELECT @@VERSION").splitlines()[0].strip()
    son = db.one("SELECT TOP 1 ad FROM schema_surum ORDER BY ad DESC")
    return [("Uygulama", f"KALEMRA ERP {SURUM}"), ("Python", sys.version.split()[0]), ("PySide6 (Qt)", PySide6.__version__),
            ("pyodbc", pyodbc.version), ("Veritabanı Sunucusu", f"{db.SERVER} — {sql}"), ("Veritabanı", db.DATABASE),
            ("Şema Sürümü", f"{son['ad'] if son else '-'} ({db.val('SELECT COUNT(*) FROM schema_surum')} migration)"),
            ("Aktif Kullanıcı", f"{db.val('SELECT COUNT(*) FROM kullanici WHERE aktif = 1')}"),
            ("Lisans", "Kurum içi kullanım — lisans anahtarı ya da kullanıcı sayısı sınırı denetlenmez"),
            ("Bileşen lisansları", "Qt / PySide6: LGPL v3 · pyodbc: MIT · python-barcode: MIT · SQL Server Express: Microsoft")]


def sifre_degistir(eski, yeni):
    if not check_pw(eski, kullanici["sifre_hash"]):
        raise ValueError("Mevcut şifre hatalı.")
    sifre_kontrol(yeni, "Yeni şifre")
    if yeni == eski:
        raise ValueError("Yeni şifre mevcut şifreyle aynı olamaz.")
    kullanici["sifre_hash"], kullanici["sifre_degismeli"] = hash_pw(yeni), False
    db.save("kullanici", {"sifre_hash": kullanici["sifre_hash"], "sifre_degismeli": False}, kullanici["id"])
    log("Sistem", kullanici["kullanici_adi"], "Şifre değiştirildi", "Güncellendi")
    return True


def sifre_sifirla(kullanici_id, yeni):
    """Yönetici başka bir kullanıcıya geçici şifre verir; kullanıcı ilk girişte değiştirmek zorunda kalır."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    sifre_kontrol(yeni, "Geçici şifre")
    kadi = db.val("SELECT kullanici_adi FROM kullanici WHERE id = ?", kullanici_id)
    if not kadi:
        raise ValueError("Kullanıcı bulunamadı.")
    db.save("kullanici", {"sifre_hash": hash_pw(yeni), "sifre_degismeli": True, "hatali_giris": 0,
                          "kilit_bitis": None}, kullanici_id)
    log("Sistem", kadi, "Şifre sıfırlandı (giriş kilidi açıldı)", "Güncellendi")
    return True


def kullanici_aktif(kullanici_id, aktif):
    """Pasif kullanıcı giriş yapamaz; kayıtları ve geçmiş işlemleri korunur."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    if not aktif and kullanici_id == kullanici["id"]:  # yönetici kendini kilitleyip sistemi sahipsiz bırakmasın
        raise ValueError("Kendi hesabınızı pasife alamazsınız.")
    kadi = db.val("SELECT kullanici_adi FROM kullanici WHERE id = ?", kullanici_id)
    if not kadi:
        raise ValueError("Kullanıcı bulunamadı.")
    db.save("kullanici", {"aktif": bool(aktif)}, kullanici_id)
    log("Sistem", kadi, "Kullanıcı aktif edildi" if aktif else "Kullanıcı pasife alındı", "Güncellendi")
    return True


LOGO_MAX = 512 * 1024


def sirket_logo(veri):
    """Şirket logosunu kaydeder (PNG/JPEG bayt) ya da None ile kaldırır."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    if veri is not None:
        if not (veri.startswith(b"\x89PNG\r\n\x1a\n") or veri.startswith(b"\xff\xd8\xff")):
            raise ValueError("Logo PNG ya da JPEG olmalı.")
        if len(veri) > LOGO_MAX:
            raise ValueError(f"Logo en fazla {LOGO_MAX // 1024} KB olabilir.")
    if veri is None:
        db.conn().execute("UPDATE sirket SET logo = NULL")
    else:
        db.conn().execute("UPDATE sirket SET logo = ?", veri)
    db.conn().commit()
    log("Dosya", "Şirket", "Şirket logosu güncellendi" if veri else "Şirket logosu kaldırıldı", "Güncellendi")
    return True


def yetkili(ekran_veya_modul, islem="okuma"):
    """ekran tam adı ya da modül öneki ('Finans') kabul eder."""
    if kullanici is None:
        return False
    # aktif şartı: pasife alınan kullanıcının açık oturumu da hemen hiçbir işlem yapamaz
    return bool(db.val(f"""SELECT COUNT(*) FROM yetki y JOIN kullanici k ON k.rol_id = y.rol_id AND k.aktif = 1
                           WHERE k.id = ? AND y.{islem} = 1 AND (y.ekran = ? OR y.ekran LIKE ? + ' - %')""",
                       kullanici["id"], ekran_veya_modul, ekran_veya_modul))


def gerekli(ekran, islem):
    assert islem in ("okuma", "yazma", "guncelleme", "silme", "onay")
    if not yetkili(ekran, islem):
        raise PermissionError(f"'{ekran}' ekranında {islem} yetkiniz yok.")
    return True


def log(modul, belge, islem, durum, kullanici_id=0):
    """kullanici_id: verilmezse oturumdaki kullanıcı (giriş denemelerinde deneyen hesap verilir)."""
    if kullanici_id == 0:
        kullanici_id = kullanici and kullanici["id"]
    db.save("islem_log", {"kullanici_id": kullanici_id, "modul": modul,
                          "belge": belge, "islem": islem, "durum": durum})


# --- Numara & hesap ---------------------------------------------------------
def yeni_no(onek, tablo="fatura", kolon="no", yil=None, c=None):
    """FT-2026-1048 biçiminde bir sonraki belge numarası. c (transaction imleci) verilirse aralık kilitlenir:
    transaction bitene kadar başka bir kayıt aynı numarayı alamaz. c olmadan dönen numara yalnızca öneridir."""
    yil = yil or date.today().year
    sql = f"SELECT MAX({kolon}) FROM {tablo}{' WITH (UPDLOCK, HOLDLOCK)' if c else ''} WHERE {kolon} LIKE ?"
    son = (c.execute(sql, f"{onek}-{yil}-%").fetchone()[0] if c else db.val(sql, f"{onek}-{yil}-%"))
    sira = int(son.rsplit("-", 1)[1]) + 1 if son else 1
    return f"{onek}-{yil}-{sira:04d}"


# --- Sistem parametreleri: (anahtar, ad, tür 'b' evet/hayır | 'm' tutar, varsayılan, açıklama) ---
PARAMETRELER = [
    ("eksi_stok", "Eksi stoğa izin ver", "b", "0",
     "Hayır: satış ve iade, depodaki stoktan fazla çıkış yapamaz."),
    ("eksi_kasa", "Kasa eksiye düşebilir", "b", "0", "Hayır: kasa bakiyesinden fazla ödeme yapılamaz."),
    ("eksi_banka", "Banka kullanılabilir bakiyeyi aşabilir", "b", "0",
     "Hayır: çıkış, bakiye - bloke + KMH limitini aşamaz."),
    ("risk_engel", "Risk limiti aşımı yetki ister", "b", "1",
     "Evet: limiti aşan satış yalnızca 'Risk Limiti Değiştirebilir' yetkisiyle ve onayla kaydedilir."),
    ("talep_onay_limiti", "Talep onay limiti (₺)", "m", "100000",
     "'Onay Limiti Sınırsız' yetkisi olmayanın onaylayabileceği en yüksek talep tutarı."),
    ("yedek_klasoru", "Yedek klasörü", "t", "",
     "Boş: SQL Server'ın varsayılan klasörü. Klasör sunucuda olmalı ve SQL Server hizmetinin yazma izni olmalı."),
    ("yedek_saklama_gun", "Yedek saklama süresi (gün)", "n", "30",
     "0: yedekler hiç silinmez. Her yedekten sonra bu süreden eski otomatik yedekler silinir; en yeni 7 yedek "
     "her durumda kalır. Elle adlandırılmış yedeklere dokunulmaz."),
    ("oto_yedek_saat", "Otomatik yedek aralığı (saat)", "n", "24",
     "0: kapalı. Uygulama açıkken son yedek bu süreden eskiyse otomatik yedek alınır."),
    ("e_aktif", "e-Dönüşüm kullanılıyor", "b", "0",
     "Evet: kesinleşen satış faturası e-Fatura / e-Arşiv, satış irsaliyesi e-İrsaliye olarak gönderilebilir."),
    ("e_ticari", "e-Fatura ticari senaryo (TICARIFATURA)", "b", "0",
     "Evet: alıcı 8 gün içinde kabul / red yanıtı verir. Hayır: temel fatura (TEMELFATURA), yanıt beklenmez."),
    ("e_seri_fatura", "e-Fatura seri öneki", "t", "NXF", "3 karakter (A-Z, 0-9); numara: seri + yıl + 9 hane."),
    ("e_seri_arsiv", "e-Arşiv seri öneki", "t", "NXA", "3 karakter (A-Z, 0-9)."),
    ("e_seri_irsaliye", "e-İrsaliye seri öneki", "t", "NXI", "3 karakter (A-Z, 0-9)."),
    ("e_klasor", "e-Belge giden klasörü", "t", "",
     "Dosya entegrasyonu: UBL-TR XML buraya yazılır, entegratör portalına yüklenir. Boş: Belgeler\\KALEMRA e-Belge."),
    ("smtp_sunucu", "SMTP sunucusu", "t", "", "Ör. smtp.gmail.com, smtp.office365.com, mail.sirketiniz.com.tr"),
    ("smtp_port", "SMTP portu", "n", "587", "587: STARTTLS (önerilen), 465: SSL, 25: şifresiz."),
    ("smtp_tls", "STARTTLS kullan", "b", "1", "Evet: 587 / 25 portunda bağlantı TLS ile şifrelenir (465'te SSL kendiliğinden)."),
    ("smtp_kullanici", "SMTP kullanıcı adı", "t", "", "Genellikle e-posta adresi. Boş: kimlik doğrulama yapılmaz."),
    ("smtp_sifre", "SMTP şifresi", "p", "",
     "Bu bilgisayara bağlı (Windows DPAPI) şifrelenerek saklanır; başka bilgisayarda yeniden girilmeli. "
     "Gmail / Office 365'te uygulama şifresi kullanın."),
    ("smtp_gonderen", "Gönderen adresi", "t", "", "Gönderen e-posta adresi. Boş: SMTP kullanıcı adı."),
    # varsayılanlar 2026 mevzuatı; yıl yıl değerler bordro_parametre tablosunda (Bordro Parametreleri ekranı).
    # shortcut: yıl içinde değişen oran (ör. Temmuz ara zammı) desteklenmez, ay bazlı parametre gerekirse eklenmeli
    ("bordro_asgari", "Asgari ücret, brüt (₺)", "m", "33030",
     "GV ve damga vergisi istisnası bu tutar üzerinden; SGK tavanı = asgari × tavan katsayısı."),
    ("bordro_dilimler", "Gelir vergisi tarifesi (ücret)", "t", "190000:15;400000:20;1500000:27;5300000:35;*:40",
     "Kümülatif matrah üst sınırı:oran; son dilim *:oran. Ör. 190000:15;400000:20;...;*:40"),
    ("bordro_sgk_isci", "SGK işçi payı (%)", "m", "14", "Kısa ve uzun vadeli sigorta + GSS işçi payı."),
    ("bordro_issizlik_isci", "İşsizlik sigortası işçi payı (%)", "m", "1", ""),
    ("bordro_sgk_isveren", "SGK işveren payı (%)", "m", "20.75",
     "5 puanlık hazine teşviki uygulanıyorsa 15.75 girin."),
    ("bordro_issizlik_isveren", "İşsizlik sigortası işveren payı (%)", "m", "2", ""),
    ("bordro_damga", "Damga vergisi (binde)", "m", "7.59", "Brüt ücret üzerinden; asgari ücrete isabet eden kısım istisna."),
    ("bordro_tavan", "SGK tavan katsayısı (× asgari)", "m", "7.5", "SGK prime esas kazanç üst sınırı."),
]
_PARAM = {p[0]: p for p in PARAMETRELER}


def _dpapi(veri, coz=False):
    """SMTP şifresi DPAPI ile saklanır (db.dpapi).
    shortcut: istemciler farklı bilgisayardaysa her birinde şifre yeniden girilmeli, merkezi gizli anahtar deposu
    gerekince (ör. sunucu tarafı gönderim servisi) oraya taşınmalı"""
    try:
        return db.dpapi(veri, coz)
    except ValueError:
        raise ValueError("Şifre bu bilgisayarda çözülemedi; E-posta Ayarları'ndan SMTP şifresini yeniden girin."
                         if coz else "Şifre şifrelenemedi.") from None


def param(anahtar):
    deger = db.one("SELECT deger FROM parametre WHERE anahtar = ?", anahtar)
    deger = deger["deger"] if deger else _PARAM[anahtar][3]
    tur = _PARAM[anahtar][2]
    if tur == "p":
        return _dpapi(base64.b64decode(deger), coz=True).decode("utf-8") if deger else ""
    return deger == "1" if tur == "b" else deger if tur == "t" else int(deger) if tur == "n" else Decimal(deger)


def param_kaydet(anahtar, deger):
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    _, ad, tur, *_ = _PARAM[anahtar]
    deger = _param_metin(anahtar, deger)
    with db.tx() as c:
        c.execute("DELETE FROM parametre WHERE anahtar = ?", anahtar)
        c.execute("INSERT INTO parametre (anahtar, deger) VALUES (?, ?)", anahtar, deger)
    log("Sistem", anahtar, f"Parametre: {ad} = {'(gizli)' if tur == 'p' else deger}", "Güncellendi")
    return True


def _param_metin(anahtar, deger):
    """Girilen değeri doğrular ve veritabanında saklanacak metne çevirir."""
    _, ad, tur, *_ = _PARAM[anahtar]
    if tur == "b":
        deger = "1" if deger else "0"
    elif tur == "p":
        deger = base64.b64encode(_dpapi(deger.encode("utf-8"))).decode() if deger else ""
    elif tur == "t":
        deger = (deger or "").strip().rstrip("\\/")
    elif tur == "n":
        if int(deger) != Decimal(str(deger)) or int(deger) < 0:
            raise ValueError(f"{ad} sıfır ya da pozitif bir tam sayı olmalı.")
        deger = str(int(deger))
    else:
        deger = Decimal(str(deger))
        if deger < 0:
            raise ValueError(f"{ad} negatif olamaz.")
        deger = str(deger.quantize(KURUS))
    return deger


def eposta_gonder(alici, konu, metin, ekler=()):
    """SMTP ayarlarıyla e-posta gönderir. ekler: [(dosya adı, bytes)] (PDF)."""
    import smtplib
    import ssl
    from email.message import EmailMessage
    sunucu, port = param("smtp_sunucu"), param("smtp_port")
    kullanici_, gonderen = param("smtp_kullanici"), param("smtp_gonderen") or param("smtp_kullanici")
    if not sunucu or not gonderen:
        raise ValueError("E-posta ayarları eksik: Sistem → E-posta Ayarları'ndan SMTP sunucusu ve gönderen adresini girin.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", alici or ""):
        raise ValueError(f"Geçerli bir alıcı e-posta adresi yok ('{alici or ''}').")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = gonderen, alici, konu
    m.set_content(metin)
    for ad, veri in ekler:
        m.add_attachment(veri, maintype="application", subtype="pdf", filename=ad)
    baglam = ssl.create_default_context()
    try:
        with (smtplib.SMTP_SSL(sunucu, port, timeout=30, context=baglam) if port == 465 else
              smtplib.SMTP(sunucu, port, timeout=30)) as smtp:
            if port != 465 and param("smtp_tls"):
                smtp.starttls(context=baglam)
            if kullanici_:
                smtp.login(kullanici_, param("smtp_sifre"))
            smtp.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("SMTP kullanıcı adı ya da şifresi kabul edilmedi.")
    except (smtplib.SMTPException, OSError) as e:
        raise ValueError(f"E-posta gönderilemedi ({sunucu}:{port}): {e}")
    return True


MALIYET_KURUS = Decimal("0.0001")


def _maliyet_yenile(c, stok_ids):
    """Hareketli ağırlıklı ortalama maliyet (şirket geneli, depo ayrımı yok). Stoğun tüm hareketleri tarih sırasıyla
    yeniden değerlenir: alış belgesi (iptali dahil) ve açılış devri kendi birim fiyatıyla ortalamayı değiştirir;
    satış, alış / satış iadesi, sayım, fire / sarf ve transfer o anki ortalamayla işlenir (iade fiyatı maliyeti bozmaz); iptalin ters kaydı ilk kaydın
    maliyetiyle geri alınır. Her hareketin maliyeti saklanır, stok kartındaki birim maliyet son ortalamadır."""
    # shortcut: geriye tarihli kayıtta stoğun bütün geçmişi yeniden hesaplanır; yüz binlerce harekette son kapalı
    # dönemden başlayan artımlı hesaba geçilmeli
    ids = sorted({i for i in stok_ids if i})
    if not ids:
        return
    yer = ",".join("?" * len(ids))
    # fiyatı girilmemiş açılış devri bir kez kart maliyetiyle değerlenir; sonraki hesaplar aynı sonucu verir
    c.execute(f"""UPDATE h SET birim_fiyat = s.birim_maliyet FROM stok_hareket h JOIN stok s ON s.id = h.stok_id
                  WHERE h.belge_no = 'DEVIR' AND h.birim_fiyat = 0 AND h.stok_id IN ({yer})""", *ids)
    rows = c.execute(f"""SELECT h.id, h.stok_id, h.belge_no, h.giris - h.cikis miktar, h.birim_fiyat, h.ters, h.maliyet,
                                s.birim_maliyet kart,
                                CASE WHEN h.belge_no = 'DEVIR'
                                       OR EXISTS (SELECT 1 FROM fatura f WHERE f.no = h.belge_no AND f.tip = 'A' AND f.iade = 0)
                                       OR EXISTS (SELECT 1 FROM irsaliye i WHERE i.no = h.belge_no AND i.tip = 'A')
                                     THEN 1 ELSE 0 END sabit
                         FROM stok_hareket h JOIN stok s ON s.id = h.stok_id WHERE h.stok_id IN ({yer})
                         ORDER BY h.stok_id, h.tarih, h.id""", *ids).fetchall()
    hareket, kart = [], []
    for sid, grup in groupby(rows, key=lambda r: r.stok_id):
        grup = list(grup)
        q = v = Decimal(0)
        ort = next((r.birim_fiyat for r in grup if r.sabit), grup[0].kart)  # ilk alıştan önceki çıkışlar için
        ilk = {}
        for r in grup:
            if r.sabit:
                birim = r.birim_fiyat
            elif r.ters and r.belge_no in ilk:
                birim = ilk[r.belge_no]
            else:
                birim = ort
            if not r.ters:
                ilk[r.belge_no] = birim
            m = r.miktar
            v = (q + m) * birim if m > 0 and q <= 0 else v + m * birim  # eksiden dönen stok giriş fiyatıyla başlar
            q += m
            if q > 0:
                v = max(v, Decimal(0))
                ort = v / q
            else:
                v = q * ort
            yeni = Decimal(birim).quantize(MALIYET_KURUS)
            if yeni != r.maliyet:  # yalnız değişen satır yazılır (binlerce hareketli stokta yazma süresi)
                hareket.append((yeni, r.id))
        kart.append((Decimal(ort).quantize(MALIYET_KURUS), sid))
    cur = c.cursor()
    cur.fast_executemany = True
    if hareket:
        cur.executemany("UPDATE stok_hareket SET maliyet = ? WHERE id = ?", hareket)
    cur.executemany("UPDATE stok SET birim_maliyet = ? WHERE id = ?", kart)


def maliyet_yenile_hepsi():
    """Tüm stokların ortalama maliyetini geçmişten yeniden kurar (O6 güncellemesi ve ilk kurulum için)."""
    with db.tx() as c:
        _maliyet_yenile(c, [r[0] for r in c.execute("SELECT id FROM stok").fetchall()])


def lot_no(stok_id, lot):
    """Lot / seri takipli stokta temizlenmiş lot no; takipsiz stokta None (girilen yok sayılır)."""
    takip = db.val("SELECT lot_takip FROM stok WHERE id = ?", stok_id) if stok_id else False
    return ((lot or "").strip()[:50] or None) if takip else None


def _lot_listesi(c, stok_id, depo_id):
    rows = c.execute("""SELECT TOP 10 lot, SUM(giris - cikis) m FROM stok_hareket WHERE stok_id = ? AND depo_id = ?
                        AND lot IS NOT NULL GROUP BY lot HAVING SUM(giris - cikis) > 0 ORDER BY MIN(tarih), lot""",
                     stok_id, depo_id).fetchall()
    return (" Depodaki lotlar (eskiden yeniye): " + ", ".join(f"{r.lot} ({float(r.m):g})" for r in rows) if rows
            else " Bu depoda stoğun lotlu bakiyesi yok.")


def _lot_kontrol(c, belge_no):
    """Lot takipli stokta her hareket lot no taşımalı; çıkış yapılan lotun depodaki bakiyesi eksiye düşemez
    (eksi stok parametresi lotu kapsamaz)."""
    r = c.execute("""SELECT TOP 1 s.id, s.kod, h.depo_id FROM stok_hareket h JOIN stok s ON s.id = h.stok_id
                     WHERE h.belge_no = ? AND s.lot_takip = 1 AND h.lot IS NULL""", belge_no).fetchone()
    if r:
        raise ValueError(f"{r.kod} lot / seri takipli; satırda lot / seri no girilmeli." + _lot_listesi(c, r.id, r.depo_id))
    r = c.execute("""SELECT TOP 1 s.id, s.kod, x.depo_id, d.ad, x.lot, SUM(h.giris - h.cikis) kalan
                     FROM (SELECT DISTINCT stok_id, depo_id, lot FROM stok_hareket
                           WHERE belge_no = ? AND cikis > 0 AND lot IS NOT NULL) x
                     JOIN stok s ON s.id = x.stok_id AND s.lot_takip = 1 JOIN depo d ON d.id = x.depo_id
                     JOIN stok_hareket h ON h.stok_id = x.stok_id AND h.depo_id = x.depo_id AND h.lot = x.lot
                     GROUP BY s.id, s.kod, x.depo_id, d.ad, x.lot HAVING SUM(h.giris - h.cikis) < 0""",
                  belge_no).fetchone()
    if r:
        raise ValueError(f"{r.kod}: {r.ad} deposunda '{r.lot}' lotunda yeterli miktar yok (bu işlemle {float(r.kalan):g} "
                         "olur)." + _lot_listesi(c, r.id, r.depo_id))


def lot_takip_kontrol(stok_id, takip):
    """Takibi açarken lotsuz bakiye kalmamalı: önce sayımla sıfırlanır, sonra lotlu sayım fazlasıyla girilir."""
    if takip and stok_id:
        lotsuz = db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM stok_hareket WHERE stok_id = ? AND lot IS NULL",
                        stok_id)
        if lotsuz and not db.val("SELECT lot_takip FROM stok WHERE id = ?", stok_id):
            raise ValueError(f"Stokta lotsuz {float(lotsuz):g} bakiye var. Lot takibini açmadan önce sayım fişiyle sıfırlayın; "
                             "takip açıldıktan sonra mevcut malı lot numarasıyla sayım fazlası olarak girin.")
    return True


def _stok_kontrol(c, belge_no):
    """Belgenin çıkış yaptığı stok/depo çiftlerinden eksiye düşen varsa reddeder (parametre izin vermiyorsa)."""
    _lot_kontrol(c, belge_no)
    if param("eksi_stok"):
        return
    r = c.execute("""SELECT TOP 1 s.kod, d.ad, SUM(h2.giris - h2.cikis) kalan
                     FROM (SELECT DISTINCT stok_id, depo_id FROM stok_hareket WHERE belge_no = ? AND cikis > 0) x
                     JOIN stok_hareket h2 ON h2.stok_id = x.stok_id AND h2.depo_id = x.depo_id
                     JOIN stok s ON s.id = x.stok_id JOIN depo d ON d.id = x.depo_id
                     GROUP BY s.kod, d.ad HAVING SUM(h2.giris - h2.cikis) < 0""", belge_no).fetchone()
    if r:
        raise ValueError(f"{r.kod}: {r.ad} deposunda yeterli stok yok (bu işlemle {r.kalan:g} olur). "
                         "Eksi stoğa izin Sistem Parametreleri'nden verilir.")


def _nakit_kontrol(c, belge_no):
    """Belgenin çıkış yaptığı kasa/banka hesapları izin verilen sınırın altına düşüyorsa reddeder."""
    for r in c.execute("SELECT DISTINCT hesap_tip, hesap_id FROM finans_hareket WHERE belge_no = ? AND cikis > 0",
                       belge_no).fetchall():
        if r.hesap_tip == "K":
            k = c.execute("SELECT ad, bakiye FROM v_kasa WHERE id = ?", r.hesap_id).fetchone()
            if k.bakiye < 0 and not param("eksi_kasa"):
                raise ValueError(f"{k.ad} bakiyesi yetersiz (bu işlemle {k.bakiye:,.2f} olur).")
        else:
            b = c.execute("SELECT banka, bakiye, blokeli, kmh_limit FROM v_banka WHERE id = ?", r.hesap_id).fetchone()
            kullanilabilir = b.bakiye - b.blokeli + b.kmh_limit
            if kullanilabilir < 0 and not param("eksi_banka"):
                raise ValueError(f"{b.banka}: kullanılabilir bakiye yetersiz (bloke {b.blokeli:,.2f}, KMH limiti "
                                 f"{b.kmh_limit:,.2f}; bu işlemle {b.bakiye:,.2f} olur).")


def donem_kontrol(tarih, ileri_tarih=False, c=None):
    """Kayıt tarihi açık bir çalışma dönemine düşmeli; ileri_tarih=False ise bugünden sonra olamaz."""
    if not isinstance(tarih, date):
        raise ValueError("Tarih girilmedi.")
    if not ileri_tarih and tarih > date.today():
        raise ValueError(f"{tarih:%d.%m.%Y} ileri bir tarih; bugünden sonraki tarihle kayıt yapılamaz.")
    sql = "SELECT ad, durum FROM donem WHERE ? BETWEEN baslangic AND bitis"
    d = c.execute(sql, tarih).fetchone() if c else db.one(sql, tarih)
    if not d:
        raise ValueError(f"{tarih:%d.%m.%Y} tanımlı bir çalışma dönemine ait değil. "
                         "Dosya → Çalışma Dönemleri'nden dönem açın.")
    ad, durum = (d.ad, d.durum) if c else (d["ad"], d["durum"])
    if durum != "AÇIK":
        raise ValueError(f"'{ad}' dönemi kapalı; bu döneme kayıt yapılamaz ve kayıtlar değiştirilemez.")
    sql = "SELECT COUNT(*) FROM edefter WHERE yil = ? AND ay = ?"
    if (c.execute(sql, tarih.year, tarih.month).fetchone()[0] if c else db.val(sql, tarih.year, tarih.month)):
        raise ValueError(f"{tarih:%m/%Y} ayının e-Defteri oluşturuldu; bu aya kayıt yapılamaz ve kayıtlar değiştirilemez.")


def donem_ekle(ad, baslangic, bitis):
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    if not ad or bitis < baslangic:
        raise ValueError("Dönem adı girilmeli ve bitiş başlangıçtan önce olmamalı.")
    if db.val("SELECT COUNT(*) FROM donem WHERE baslangic <= ? AND bitis >= ?", bitis, baslangic):
        raise ValueError("Bu tarih aralığı mevcut bir dönemle çakışıyor.")
    db.save("donem", {"ad": ad, "baslangic": baslangic, "bitis": bitis, "durum": "AÇIK"})
    log("Dosya", ad, "Çalışma dönemi açıldı", "AÇIK")
    return True


def donem_durum(donem_id, acik):
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    ad = db.val("SELECT ad FROM donem WHERE id = ?", donem_id)
    if not ad:
        raise ValueError("Dönem bulunamadı.")
    durum = "AÇIK" if acik else "KAPALI"
    if not acik:
        muhasebelestir()  # kapanan dönemin fişleri son hâliyle donsun
    db.conn().execute("UPDATE donem SET durum = ? WHERE id = ?", durum, donem_id)
    db.conn().commit()
    log("Dosya", ad, f"Çalışma dönemi {'açıldı' if acik else 'kapatıldı'}", durum)
    return True


def _irsaliye_maliyeti(c, irsaliye_satir_id, birim_net=None):
    """İrsaliye satırının stok hareketine birim maliyet yazar (birim_net yoksa irsaliyedeki fiyata döndürür); stok_id
    döner. Hareket, stoğun irsaliyedeki kaçıncı satırı olduğuna göre bulunur (satırlar sırayla hareket yazar)."""
    y = c.execute("""SELECT y.irsaliye_id, y.stok_id, y.miktar, y.birim_fiyat, y.isk, y.kdv_oran, y.katsayi, i.no
                     FROM irsaliye_satir y JOIN irsaliye i ON i.id = y.irsaliye_id WHERE y.id = ?""",
                  irsaliye_satir_id).fetchone()
    if birim_net is None:
        birim_net = satir_hesapla({"miktar": y.miktar, "birim_fiyat": y.birim_fiyat, "isk": y.isk})[3] / \
            (y.miktar * y.katsayi)
    c.execute("""WITH hs AS (SELECT id, ROW_NUMBER() OVER (ORDER BY id) rn FROM stok_hareket
                             WHERE belge_no = ? AND stok_id = ? AND ters = 0),
                      ys AS (SELECT id, ROW_NUMBER() OVER (ORDER BY sira, id) rn FROM irsaliye_satir
                             WHERE irsaliye_id = ? AND stok_id = ?)
                 UPDATE h SET birim_fiyat = ? FROM stok_hareket h JOIN hs ON hs.id = h.id JOIN ys ON ys.rn = hs.rn
                 WHERE ys.id = ?""", y.no, y.stok_id, y.irsaliye_id, y.stok_id, birim_net, irsaliye_satir_id)
    return y.stok_id


def _irsaliye_maliyet_geri(c, fatura_no):
    """Alış faturasının irsaliyeden gelen satırlarında stok maliyetini irsaliye fiyatına döndürür; stok_id'leri döner."""
    return {_irsaliye_maliyeti(c, r[0]) for r in c.execute(
        """SELECT y.irsaliye_satir_id FROM fatura_satir y JOIN fatura f ON f.id = y.fatura_id
           WHERE f.no = ? AND f.tip = 'A' AND y.irsaliye_satir_id IS NOT NULL""", fatura_no).fetchall()}


def satir_hesapla(s):
    """(brüt, iskonto, kdv, net) — net: iskonto sonrası, KDV hariç."""
    brut = (Decimal(str(s["miktar"])) * Decimal(str(s["birim_fiyat"]))).quantize(KURUS, ROUND_HALF_UP)
    isk = (brut * Decimal(str(s.get("isk") or 0)) / 100).quantize(KURUS, ROUND_HALF_UP)
    net = brut - isk
    kdv = (net * Decimal(str(s.get("kdv_oran") or 0)) / 100).quantize(KURUS, ROUND_HALF_UP)
    return brut, isk, kdv, net


def toplamlar(satirlar):
    ara = isk = kdv = Decimal(0)
    for s in satirlar:
        b, i, k, _ = satir_hesapla(s)
        ara, isk, kdv = ara + b, isk + i, kdv + k
    return {"ara_toplam": ara, "iskonto": isk, "kdv": kdv, "genel_toplam": ara - isk + kdv}


# --- Belgeler: talep → sipariş → irsaliye → fatura (→ iade) ------------------
# tablo: (ek başlık kolonları, satır bağlantı kolonları, satırlarına bağlanan (tablo.kolon)lar)
BELGE = {
    "talep": (["ihtiyac_tarihi"], [], ["siparis_satir.talep_satir_id"]),
    "teklif": (["belge_no", "gecerlilik", "odeme_sarti"], [], ["siparis_satir.teklif_satir_id"]),
    "siparis": (["teslim_tarihi", "odeme_sarti"], ["talep_satir_id", "teklif_satir_id"],
                ["irsaliye_satir.siparis_satir_id", "fatura_satir.siparis_satir_id"]),
    "irsaliye": ([], ["siparis_satir_id", "lot"], ["fatura_satir.irsaliye_satir_id"]),
    "fatura": (["belge_no", "vade", "doviz", "kur", "doviz_toplam", "odeme_sarti", "fatura_turu", "durum", "iade"],
               ["siparis_satir_id", "irsaliye_satir_id", "iade_satir_id", "doviz_fiyat", "lot"],
               ["fatura_satir.iade_satir_id"]),
}
BAG = {"talep_satir_id": "talep", "teklif_satir_id": "teklif", "siparis_satir_id": "siparis", "irsaliye_satir_id": "irsaliye",
       "iade_satir_id": "fatura"}  # satır bağlantı kolonu -> kaynak belge tablosu
KOLON = {v: k for k, v in BAG.items()}
# belge türü: tablo adı; iade faturası fatura tablosunda tutulur ama ayrı tür sayılır
BELGE_AD = {("talep", "A"): "Satın Alma Talebi",
            ("teklif", "S"): "Satış Teklifi", ("teklif", "A"): "Tedarikçi Teklifi",
            ("siparis", "S"): "Satış Siparişi", ("siparis", "A"): "Satın Alma Siparişi",
            ("irsaliye", "S"): "Satış İrsaliyesi", ("irsaliye", "A"): "Alış İrsaliyesi",
            ("fatura", "S"): "Satış Faturası", ("fatura", "A"): "Alış Faturası",
            ("iade", "S"): "Satış İade Faturası", ("iade", "A"): "Alış İade Faturası"}
BELGE_ONEK = {("talep", "A"): "TLP", ("teklif", "S"): "TKL", ("teklif", "A"): "TTK", ("siparis", "S"): "SIP", ("siparis", "A"): "SAS", ("irsaliye", "S"): "IRS",
              ("irsaliye", "A"): "AIR", ("fatura", "S"): "FT", ("fatura", "A"): "AF",
              ("iade", "S"): "SIF", ("iade", "A"): "AIF"}
TALEP_EKRAN = "Satın Alma - Talep / Sipariş"
RISK_EKRAN = "Cari Hesaplar - Cari Kartlar"  # özel yetkisi: 'Risk Limiti Değiştirebilir'


def _risk_kontrol(c, h):
    """Satış sonrası bakiye risk limitini aşıyorsa: parametre açıksa özel yetki ve h['risk_onay'] gerekir."""
    r = c.execute("SELECT bakiye, risk_limiti FROM v_cari WHERE id = ?", h["cari_id"]).fetchone()
    if not (r.risk_limiti and r.bakiye > r.risk_limiti) or not param("risk_engel"):
        return
    if not yetkili(RISK_EKRAN, "ozel"):
        raise PermissionError(f"Cari risk limiti aşılıyor (bakiye {r.bakiye:,.2f} / limit {r.risk_limiti:,.2f}); "
                              "'Risk Limiti Değiştirebilir' yetkisi olan bir kullanıcı kaydetmeli.")
    if not h.get("risk_onay"):
        raise ValueError(f"Cari risk limiti aşılıyor (bakiye {r.bakiye:,.2f} / limit {r.risk_limiti:,.2f}); "
                         "kaydetmek için aşımı onaylayın.")


def belge_turu(tablo, iade=False):
    return "iade" if tablo == "fatura" and iade else tablo


def _ekran(tur, tip):
    if tip == "S":
        return "Satış & Fatura - Fatura İptal" if tur == "iade" else "Satış & Fatura - Fatura Girişi"
    return TALEP_EKRAN if tur in ("talep", "teklif", "siparis") else "Satın Alma - Alış Faturası"


def stok_birimleri(stok_id):
    """[(birim, katsayı)]: önce ana birim (1), sonra tanımlı birimler."""
    ana = db.val("SELECT birim FROM stok WHERE id = ?", stok_id)
    return [(ana, Decimal(1))] + [(r["birim"], r["katsayi"]) for r in db.q(
        "SELECT birim, katsayi FROM stok_birim WHERE stok_id = ? ORDER BY katsayi", stok_id)]


def stok_birim_kaydet(stok_id, birim, katsayi, barkod=None):
    """Ana birim dışında birim tanımlar ya da günceller; katsayı boş / 0 ise siler. Kayıtlı satırlar kendi
    katsayısını sakladığı için değişiklik geçmiş belgeleri etkilemez."""
    gerekli("Stok & Depo - Stok Kartları", "guncelleme")
    birim, barkod = (birim or "").strip()[:20], (barkod or "").strip()[:50] or None
    ana = db.val("SELECT birim FROM stok WHERE id = ?", stok_id)
    if not birim or birim.lower() == ana.lower():
        raise ValueError(f"Birim adı girilmeli ve ana birimden ({ana}) farklı olmalı.")
    katsayi = Decimal(str(katsayi or 0))
    with db.tx() as c:
        if katsayi <= 0:
            c.execute("DELETE FROM stok_birim WHERE stok_id = ? AND birim = ?", stok_id, birim)
            return True
        if barkod and c.execute("""SELECT (SELECT COUNT(*) FROM stok WHERE barkod = ?) + (SELECT COUNT(*) FROM stok_birim
                                   WHERE barkod = ? AND NOT (stok_id = ? AND birim = ?))""",
                                barkod, barkod, stok_id, birim).fetchone()[0]:
            raise ValueError(f"{barkod} barkodu başka bir stokta ya da birimde kullanılıyor.")
        if not c.execute("UPDATE stok_birim SET katsayi = ?, barkod = ? WHERE stok_id = ? AND birim = ?",
                         katsayi, barkod, stok_id, birim).rowcount:
            c.execute("INSERT INTO stok_birim (stok_id, birim, katsayi, barkod) VALUES (?, ?, ?, ?)",
                      stok_id, birim, katsayi, barkod)
    log("Stok & Depo", birim, f"Stok birimi: 1 {birim} = {float(katsayi):g} {ana}", "Kaydedildi")
    return True


def _birim_coz(satirlar):
    """Satır birimini çözer: ana birim (ya da boş) -> birim None, katsayı 1; tanımlı birim -> katsayısı."""
    for s in satirlar:
        b = (s.get("birim") or "").strip()
        birimler = stok_birimleri(s["stok_id"])
        bul = next(((ad, k) for ad, k in birimler if ad.lower() == b.lower()), None) if b else birimler[0]
        if not bul:
            raise ValueError(f"{s.get('kod', '')}: '{b}' birimi bu stokta tanımlı değil. Tanımlı birimler: "
                             + ", ".join(f"{ad} ({float(k):g})" for ad, k in birimler))
        s["birim"], s["katsayi"] = (None, Decimal(1)) if bul == birimler[0] else bul


IHRACAT = "İhracat Faturası"
IHRACAT_ISTISNA = "3065 sayılı KDV Kanunu 11/1-a maddesi gereğince KDV'den istisnadır (mal ihracatı)."


def _belge_kaydet(tablo, h, satirlar):
    """Belgeyi kaydeder. İrsaliye ve (irsaliyesiz satırlar için) fatura stoğu, fatura cariyi işler;
    iade faturası ikisini de ters yönde işler.
    h["id"] yoksa yeni belgedir: numara transaction içinde kilitlenerek verilir (h["no"] boşsa, alınmışsa ya da
    yılı tutmuyorsa bir sonraki boş numara). h["id"] varsa o kayıt güncellenir: eski kayıt ve hareketleri silinip
    yeniden işlenir; bu arada başkası kaydettiyse (id değiştiyse) reddedilir.
    Başarıda h["id"] ve h["no"] kayıtlı değerlerle güncellenir; yeni id döner."""
    tip, iade = h["tip"], bool(h.get("iade"))
    tur = belge_turu(tablo, iade)
    ad = BELGE_AD[tur, tip]
    gerekli(_ekran(tur, tip), "yazma")
    if tablo != "talep" and not h.get("cari_id"):
        raise ValueError("Cari seçilmedi.")
    satirlar = [s for s in satirlar if s.get("stok_id")]
    if not satirlar:
        raise ValueError(f"{ad} en az bir stok satırı içermeli.")
    for s in satirlar:
        if Decimal(str(s["miktar"])) <= 0 or Decimal(str(s["birim_fiyat"])) < 0:
            raise ValueError(f"{s.get('kod', '')}: miktar sıfırdan büyük, fiyat negatif olmamalı.")
        if not 0 <= Decimal(str(s.get("isk") or 0)) <= 100:
            raise ValueError(f"{s.get('kod', '')}: iskonto %0-100 arasında olmalı.")
        if iade:
            s["siparis_satir_id"] = s["irsaliye_satir_id"] = None  # iade yalnızca faturaya bağlanır
        else:
            s["iade_satir_id"] = None
        if s.get("irsaliye_satir_id"):
            s["siparis_satir_id"] = None  # sipariş teslimi irsaliyede sayıldı; iki kez sayılmasın
    _birim_coz(satirlar)
    if tablo == "fatura" and tip == "S" and not iade and h.get("fatura_turu") == IHRACAT:
        for s in satirlar:  # mal ihracatı KDV'den istisna: satır KDV oranı ne girilmiş olursa olsun %0
            s["kdv_oran"] = 0
    ek, baglar, bagimlilar = BELGE[tablo]
    doviz = h.get("doviz") or "TRY"
    if doviz != "TRY":  # satır fiyatı dövizdir; tutar kolonları ve hareketler TL'ye çevrilir
        if tablo != "fatura" or iade:
            raise ValueError("Dövizli belge yalnızca fatura için kullanılabilir.")
        kur = Decimal(str(h.get("kur") or 0))
        if kur <= 0:
            raise ValueError(f"{doviz} kuru girilmeli.")
        h["kur"], h["doviz_toplam"] = kur, toplamlar(satirlar)["genel_toplam"]
        for s in satirlar:
            s["doviz_fiyat"] = Decimal(str(s["birim_fiyat"]))
            s["birim_fiyat"] = (s["doviz_fiyat"] * kur).quantize(Decimal("0.0001"), ROUND_HALF_UP)
    else:
        h["kur"], h["doviz_toplam"] = 1, None
        for s in satirlar:
            s["doviz_fiyat"] = None
    t = toplamlar(satirlar)
    stok_isle = tablo in ("irsaliye", "fatura")
    for s in satirlar if stok_isle else ():
        s["lot"] = lot_no(s["stok_id"], s.get("lot"))
    giris = (tip == "A") != iade  # alış ve satış iadesi stoğa girer
    tarih = h.get("tarih")
    for k, ad_ in (("vade", "Vade"), ("teslim_tarihi", "Teslim"), ("ihtiyac_tarihi", "İhtiyaç")):
        if isinstance(h.get(k), date) and isinstance(tarih, date) and h[k] < tarih:
            raise ValueError(f"{ad_} tarihi belge tarihinden önce olamaz.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        eski = None
        if h.get("id"):
            eski = c.execute(f"SELECT * FROM {tablo} WITH (UPDLOCK) WHERE id = ?", h["id"]).fetchone()
            if not eski:
                raise ValueError("Belge siz açtıktan sonra başka bir kullanıcı tarafından değiştirildi ya da silindi. "
                                 "Değişiklikleriniz kaydedilmedi; belgeyi yeniden açın.")
            no = eski.no
            donem_kontrol(eski.tarih, ileri_tarih=True, c=c)  # kapalı dönemdeki belge başka döneme taşınamaz
            if tablo == "fatura" and eski.durum != "Kaydedildi":
                raise ValueError(f"{no} '{eski.durum}' durumunda; değiştirilemez. "
                                 "Düzeltme için faturayı iptal edin ya da iade faturası kesin.")
            e = c.execute("SELECT tur, gib_no FROM ebelge WHERE kaynak = ? AND belge_no = ? AND durum <> N'Hata'",
                          tablo, no).fetchone()
            if e:
                raise ValueError(f"{no} {e.tur} olarak gönderildi ({e.gib_no}); değiştirilemez.")
        else:
            onek, no = BELGE_ONEK[tur, tip], h.get("no")
            if not no or not no.startswith(f"{onek}-{tarih.year}-") or \
                    c.execute(f"SELECT COUNT(*) FROM {tablo} WITH (UPDLOCK, HOLDLOCK) WHERE no = ?", no).fetchone()[0]:
                no = yeni_no(onek, tablo, yil=tarih.year, c=c)
        depo_kontrol(h.get("depo_id"), eski and eski.depo_id)
        if tablo == "talep":
            onay = c.execute("SELECT onay_durum FROM talep WHERE no = ?", no).fetchone()
            if onay and onay[0] in ("Onay Bekliyor", "Onaylandı"):
                raise ValueError(f"{no} {onay[0].lower()}; değiştirmek için önce reddedilmeli.")
        if tablo == "teklif" and eski and eski.reddedildi:
            raise ValueError(f"{no} reddedildi; değiştirilemez. Yeni teklif hazırlayın.")
        for ref in bagimlilar:
            alt, kolon = ref.split(".")
            if c.execute(f"""SELECT COUNT(*) FROM {alt} x JOIN {tablo}_satir y ON y.id = x.{kolon}
                             JOIN {tablo} b ON b.id = y.{tablo}_id WHERE b.no = ?""", no).fetchone()[0]:
                raise ValueError(f"{no} sonraki bir belgeye aktarılmış; değiştirilemez.")
        etkilenen = {r[0] for r in c.execute("SELECT DISTINCT stok_id FROM stok_hareket WHERE belge_no = ?",
                                              no).fetchall()}
        if tablo == "fatura" and eski:  # düzenlenen alış faturasının irsaliye satırları önce irsaliye fiyatına döner
            etkilenen |= _irsaliye_maliyet_geri(c, no)
        c.execute(f"DELETE FROM {tablo} WHERE no = ?", no)
        c.execute("DELETE FROM stok_hareket WHERE belge_no = ?", no)
        c.execute("DELETE FROM cari_hareket WHERE belge_no = ?", no)
        kol = ["tip", "no", "cari_id", "tarih", "depo_id", "aciklama", *ek, *t, "kullanici_id"]
        deger = {**h, **t, "no": no, "durum": "Kaydedildi", "doviz": doviz, "iade": iade,
                 "kullanici_id": kullanici and kullanici["id"]}
        bid = c.execute(f"INSERT INTO {tablo} ({', '.join(kol)}) OUTPUT INSERTED.id VALUES ({', '.join('?' * len(kol))})",
                        *[deger.get(k) for k in kol]).fetchone()[0]
        skol = [f"{tablo}_id", "sira", "stok_id", "miktar", "birim_fiyat", "isk", "kdv_oran", "birim", "katsayi",
                *baglar]
        for sira, s in enumerate(satirlar, 1):
            for kolon, kaynak in BAG.items():  # kalan miktar kaynağın biriminde izlenir: birim değişemez
                kb = s.get(kolon) and c.execute(f"SELECT ISNULL(birim, '') FROM {kaynak}_satir WHERE id = ?",
                                                s[kolon]).fetchone()
                if kb and kb[0] != (s["birim"] or ""):
                    raise ValueError(f"{s.get('kod', '')}: aktarılan satırın birimi kaynak belgedeki gibi "
                                     f"'{kb[0] or 'ana birim'}' olmalı.")
            # stok hareketi ana birimle: miktar × katsayı, birim maliyet ÷ katsayı
            miktar = Decimal(str(s["miktar"])) * s["katsayi"]
            birim_net = satir_hesapla(s)[3] / miktar
            c.execute(f"INSERT INTO {tablo}_satir ({', '.join(skol)}) VALUES ({', '.join('?' * len(skol))})",
                      bid, sira, s["stok_id"], s["miktar"], s["birim_fiyat"], s.get("isk") or 0, s.get("kdv_oran") or 0,
                      s["birim"], s["katsayi"], *[s.get(b) for b in baglar])
            if stok_isle and not s.get("irsaliye_satir_id"):
                c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, cikis, "
                          "birim_fiyat, lot) VALUES (?,?,?,?,?,?,?,?,?)", s["stok_id"], h["depo_id"], h["tarih"], no, ad,
                          miktar if giris else 0, 0 if giris else miktar, birim_net, s.get("lot"))
            if stok_isle and not s.get("irsaliye_satir_id"):
                etkilenen.add(s["stok_id"])
            elif tur == "fatura" and tip == "A" and s.get("irsaliye_satir_id"):
                # irsaliyeli alışta maliyet fatura fiyatıdır (yalnız bu satırın irsaliye hareketine yazılır)
                etkilenen.add(_irsaliye_maliyeti(c, s["irsaliye_satir_id"], birim_net))
        if tablo == "fatura":
            borc = (tip == "S") != iade  # satış ve alış iadesi cariyi borçlandırır
            c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,?,?)",
                      h["cari_id"], h["tarih"], no, ad, t["genel_toplam"] if borc else 0,
                      0 if borc else t["genel_toplam"])
            kapanan = c.execute("SELECT ISNULL(SUM(tutar), 0) FROM kapama WHERE borc_no = ? OR alacak_no = ?",
                                no, no).fetchone()[0]
            if kapanan and eski and (eski.cari_id != h["cari_id"] or t["genel_toplam"] < kapanan):
                raise ValueError(f"{no} faturasına {kapanan:,.2f} tutarında ödeme eşleşmiş; cari değiştirilemez ve "
                                 "toplam bu tutarın altına düşürülemez. Düzeltme için iade faturası kesin.")
            _taksit_bol(c, no, t["genel_toplam"])
            ids = [s["iade_satir_id"] for s in satirlar if s.get("iade_satir_id")]
            asil = [r[0] for r in c.execute(  # iade önce iade edilen faturayı kapatsın
                f"SELECT DISTINCT f.no FROM fatura_satir y JOIN fatura f ON f.id = y.fatura_id WHERE y.id IN "
                f"({','.join('?' * len(ids))})", *ids).fetchall()] if ids else []
            _eslestir(c, h["cari_id"], (no, *asil) if asil else ())
        _baglanti_dogrula(c, h, satirlar)
        if stok_isle:
            _stok_kontrol(c, no)
        _maliyet_yenile(c, etkilenen)
        if tur == "fatura" and tip == "S" and (not eski or t["genel_toplam"] > eski.genel_toplam):
            _risk_kontrol(c, h)
    islem = (f"{ad} güncellendi (önceki toplam {eski.genel_toplam:,.2f} → {t['genel_toplam']:,.2f})" if eski
             else f"{ad} Kaydedildi")
    log("Satış & Fatura" if tip == "S" else "Satın Alma", no, islem, "Güncellendi" if eski else "Kaydedildi")
    h["id"], h["no"] = bid, no
    return bid


ENGEL = {  # kaynak belge aktarılamaz durumdaysa 1 dönen SQL ifadesi ve mesajı
    "teklif": ("CASE WHEN b.reddedildi = 1 OR b.gecerlilik < CAST(GETDATE() AS DATE) THEN 1 ELSE 0 END",
               "{} reddedilmiş ya da geçerlilik süresi dolmuş; aktarılamaz."),
    "talep": ("CASE WHEN b.onay_durum = N'Onaylandı' THEN 0 ELSE 1 END", "{} onaylı değil; aktarılamaz."),
    "siparis": ("CAST(b.iptal AS INT)", "{} iptal edilmiş; aktarılamaz."),
    "irsaliye": ("0", ""),
    "fatura": ("CASE WHEN b.iade = 1 OR b.durum = N'İptal' THEN 1 ELSE 0 END",
               "{} iade faturası ya da iptal edilmiş; iade edilemez."),
}


# --- Açık kalem eşleştirmesi (kapama) ------------------------------------------
def _ay_ekle(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _eslestir(c, cari_id, tercih=()):
    """Carinin açık borç kalemlerini açık alacak kalemleriyle eşler. Önce geçersizleşen eşleşmeler (kalemi iptal
    edilen ya da tutarı düşen) silinir; tercih edilen belgeler (ör. tahsilat ve seçilen fatura) önce, kalanlar en
    eski kalemden başlayarak (FIFO) eşlenir. Aynı transaction içinde çağrılır."""
    c.execute("""DELETE x FROM kapama x WHERE x.cari_id = ? AND (
                   NOT EXISTS (SELECT 1 FROM v_cari_kalem k WHERE k.cari_id = x.cari_id AND k.belge_no = x.borc_no
                               AND k.yon = 'B' AND k.kalan >= 0) OR
                   NOT EXISTS (SELECT 1 FROM v_cari_kalem k WHERE k.cari_id = x.cari_id AND k.belge_no = x.alacak_no
                               AND k.yon = 'A' AND k.kalan >= 0))""", cari_id)
    acik = c.execute("SELECT belge_no, yon, kalan FROM v_cari_kalem WHERE cari_id = ? AND kalan > 0 "
                     "ORDER BY tarih, belge_no", cari_id).fetchall()
    tercih = set(tercih)
    sira = lambda yon: sorted(([r.belge_no, r.kalan] for r in acik if r.yon == yon),
                              key=lambda x: x[0] not in tercih)  # sorted kararlı: tarih sırası korunur
    borclar, alacaklar = sira("B"), sira("A")
    kid = kullanici and kullanici["id"]
    i = j = 0
    while i < len(borclar) and j < len(alacaklar):
        tutar = min(borclar[i][1], alacaklar[j][1])
        c.execute("INSERT INTO kapama (cari_id, borc_no, alacak_no, tutar, kullanici_id) VALUES (?,?,?,?,?)",
                  cari_id, borclar[i][0], alacaklar[j][0], tutar, kid)
        borclar[i][1] -= tutar
        alacaklar[j][1] -= tutar
        i += not borclar[i][1]
        j += not alacaklar[j][1]


def eslestir_hepsi():
    """Tüm carilerde eşleştirmeyi yeniler (ilk kurulum ve kapama tablosunun eklendiği güncelleme için)."""
    with db.tx() as c:
        for (cid,) in c.execute("SELECT DISTINCT cari_id FROM cari_hareket").fetchall():
            _eslestir(c, cid)


def kalem(no, cari_id=None):
    """Belgenin cari kalemi: tutar, kapanan (ödenen), kalan. İptal edilmiş ya da carisiz belgede None."""
    return db.one("SELECT * FROM v_cari_kalem WHERE belge_no = ?" + (" AND cari_id = ?" if cari_id else ""),
                  no, *([cari_id] if cari_id else []))


def _taksit_bol(c, no, toplam, vadeler=None):
    """Taksit tutarlarını eşit böler, kuruş farkı son taksite. vadeler verilmezse mevcut plan yeniden bölünür."""
    if vadeler is None:
        vadeler = [r[0] for r in c.execute("SELECT vade FROM fatura_taksit WHERE fatura_no = ? ORDER BY sira",
                                           no).fetchall()]
    c.execute("DELETE FROM fatura_taksit WHERE fatura_no = ?", no)
    if len(vadeler) < 2:
        return
    pay = (toplam / len(vadeler)).quantize(KURUS, ROUND_DOWN)
    for sira, vade in enumerate(vadeler, 1):
        c.execute("INSERT INTO fatura_taksit (fatura_no, sira, vade, tutar) VALUES (?,?,?,?)", no, sira, vade,
                  pay if sira < len(vadeler) else toplam - pay * (len(vadeler) - 1))


def taksit_kaydet(no, adet, ilk_vade, aralik_ay=1):
    """Faturayı adet taksite böler; adet 1 ise plan kaldırılır ve tek vade (faturanın vadesi) geçerli olur."""
    with db.tx() as c:
        f = _fatura(no, c)
        gerekli(_ekran(belge_turu("fatura", f.iade), f.tip), "guncelleme")
        if f.durum == "İptal" or f.iade:
            raise ValueError("İptal edilmiş ya da iade faturasına taksit planı yapılamaz.")
        adet, aralik_ay = int(adet), int(aralik_ay)
        if not 1 <= adet <= 36 or not 1 <= aralik_ay <= 12:
            raise ValueError("Taksit sayısı 1-36, aralık 1-12 ay olmalı.")
        if ilk_vade < f.tarih:
            raise ValueError("İlk taksit vadesi fatura tarihinden önce olamaz.")
        # fatura kaydı değişmez (kesinleşmiş faturaya da plan yapılabilir); yaşlandırma plan varsa taksit vadesini kullanır
        _taksit_bol(c, no, f.genel_toplam, [_ay_ekle(ilk_vade, i * aralik_ay) for i in range(adet)])
    log("Satış & Fatura" if f.tip == "S" else "Satın Alma", no,
        f"Taksit planı: {adet} taksit, ilk vade {ilk_vade:%d.%m.%Y}" if adet > 1 else "Taksit planı kaldırıldı",
        "Güncellendi")
    return True


def taksitler(no):
    """Taksit planı; ödenen tutar en erken vadeli taksitten başlayarak dağıtılır."""
    plan = db.q("SELECT sira, vade, tutar FROM fatura_taksit WHERE fatura_no = ? ORDER BY sira", no)
    k = kalem(no)
    odenen = k["kapanan"] if k else Decimal(0)
    for t in plan:
        t["odenen"] = min(t["tutar"], odenen)
        odenen -= t["odenen"]
        t["kalan"] = t["tutar"] - t["odenen"]
    return plan


def _baglanti_dogrula(c, h, satirlar):
    """Aktarılan satırlar aynı cari/tür/stoğa ait olmalı ve kaynağın kalan miktarını aşmamalı.
    Yeni satırlar eklendikten sonra, aynı transaction içinde çalışır; hata tümünü geri alır."""
    for s in satirlar:
        for kolon, kaynak in BAG.items():
            sid = s.get(kolon)
            if not sid:
                continue
            ifade, mesaj = ENGEL[kaynak]
            r = c.execute(f"""SELECT v.kalan, v.stok_id, b.cari_id, b.tip, b.no, {ifade} AS engel
                              FROM v_{kaynak}_satir v JOIN {kaynak} b ON b.id = v.{kaynak}_id WHERE v.id = ?""",
                          sid).fetchone()
            ayni_cari = r is not None and (kaynak == "talep" or r.cari_id == h["cari_id"])  # talepte tedarikçi öneridir
            if not ayni_cari or (r.tip, r.stok_id) != (h["tip"], s["stok_id"]):
                raise ValueError(f"{s.get('kod', '')}: aktarılan satır bu belgenin carisi/türü/stoğuyla uyuşmuyor.")
            if r.engel:
                raise ValueError(mesaj.format(r.no))
            if r.kalan < 0:
                raise ValueError(f"{s.get('kod', '')}: {r.no} belgesinde kalan miktar {-r.kalan:g} aşıldı.")


def fatura_kaydet(h, satirlar):
    return _belge_kaydet("fatura", h, satirlar)


def iade_kaydet(h, satirlar):
    h["iade"] = True
    return _belge_kaydet("fatura", h, satirlar)


def siparis_kaydet(h, satirlar):
    return _belge_kaydet("siparis", h, satirlar)


def irsaliye_kaydet(h, satirlar):
    return _belge_kaydet("irsaliye", h, satirlar)


def kur_kaydet(doviz, kur):
    """Döviz kurunu (1 birim = ? TL) günceller; yeni belgelerde ve TL dışı rapor gösteriminde kullanılır."""
    gerekli("Finans - Banka & Kasa", "guncelleme")
    kur = Decimal(str(kur or 0))
    if kur <= 0:
        raise ValueError("Kur sıfırdan büyük olmalı.")
    with db.tx() as c:
        if not c.execute("UPDATE doviz_kur SET kur = ? WHERE doviz = ?", kur, doviz).rowcount:
            raise ValueError(f"{doviz} tanımlı değil.")
        if doviz != "TRY":  # günün kuru geçmişe yazılır (gün içindeki son güncelleme geçerli)
            c.execute("DELETE FROM doviz_kur_gecmis WHERE doviz = ? AND tarih = ?", doviz, date.today())
            c.execute("INSERT INTO doviz_kur_gecmis (doviz, tarih, kur) VALUES (?, ?, ?)", doviz, date.today(), kur)
    log("Finans", doviz, f"Kur güncellendi: {kur:g}", "Güncellendi")
    return True


def kur_bulucu():
    """(döviz, tarih) -> o tarihte geçerli kur: o günün ya da önceki en yakın günün kaydı. Tarih kur geçmişinin
    başlangıcından önceyse ilk kayıt (eski hareketler geçmiş tutulmaya başlandığı günün kuruyla sabit kalır);
    dövizin hiç geçmişi yoksa güncel kur, o da yoksa 0 (kur girilmemiş)."""
    gecmis = defaultdict(list)
    for r in db.q("SELECT doviz, tarih, kur FROM doviz_kur_gecmis ORDER BY doviz, tarih"):
        gecmis[r["doviz"]].append((r["tarih"], r["kur"]))
    guncel = {r["doviz"]: r["kur"] for r in db.q("SELECT doviz, kur FROM doviz_kur")}

    def bul(doviz, tarih):
        if not doviz or doviz == "TRY":
            return Decimal(1)
        g = gecmis.get(doviz)
        if not g:
            return guncel.get(doviz) or Decimal(0)
        t = tarih.date() if isinstance(tarih, datetime) else tarih
        i = bisect_right([x[0] for x in g], t)
        return g[max(i - 1, 0)][1]
    return bul


def teklif_kaydet(h, satirlar):
    return _belge_kaydet("teklif", h, satirlar)


def teklif_reddet(no, neden):
    """Müşteri teklifi kabul etmedi / tedarikçi teklifi seçilmedi. Siparişe aktarılmış kısım korunur."""
    t = db.one("SELECT * FROM v_teklif WHERE no = ?", no)
    if not t:
        raise ValueError("Önce teklifi kaydedin.")
    gerekli(_ekran("teklif", t["tip"]), "guncelleme")
    if t["durum"] in ("Reddedildi", "Siparişleşti"):
        raise ValueError(f"{no} '{t['durum']}' durumunda; reddedilemez.")
    if not (neden or "").strip():
        raise ValueError("Ret nedeni yazılmalı.")
    db.save("teklif", {"reddedildi": True, "ret_nedeni": neden.strip()[:300]}, t["id"])
    log("Satış & Fatura" if t["tip"] == "S" else "Satın Alma", no, f"Teklif reddedildi: {neden.strip()[:80]}",
        "Reddedildi")
    return True


def teklif_karsilastirma():
    """Açık tedarikçi tekliflerinde her stok için fiyat sırası (1 = en uygun net birim fiyat)."""
    return db.q("""SELECT s.kod, s.ad, c.unvan, t.no, t.gecerlilik, v.miktar, v.birim_fiyat, v.isk,
                          v.birim_fiyat * (1 - v.isk / 100.0) net_fiyat, ISNULL(v.birim, s.birim) birim,
                          RANK() OVER (PARTITION BY v.stok_id ORDER BY v.birim_fiyat * (1 - v.isk / 100.0) / v.katsayi) sira
                   FROM v_teklif_satir v JOIN v_teklif t ON t.id = v.teklif_id JOIN stok s ON s.id = v.stok_id
                   JOIN cari c ON c.id = t.cari_id
                   WHERE t.tip = 'A' AND t.durum IN (N'Açık', N'Kısmi Siparişleşti') AND v.kalan > 0
                   ORDER BY s.kod, sira, t.no""")


# --- Fiyat listeleri ---------------------------------------------------------
def fiyat_listesi_kaydet(h, satirlar=None, liste_id=None):
    """h: ad, tip (S|A), baslangic, bitis, aktif. satirlar: [{stok_id, fiyat, isk}] verilirse liste fiyatları
    bunlarla değiştirilir (fiyatı boş satır listeden çıkar)."""
    gerekli("Stok & Depo - Stok Kartları", "guncelleme")
    if not (h.get("ad") or "").strip() or h.get("tip") not in ("S", "A"):
        raise ValueError("Liste adı ve türü (satış / alış) girilmeli.")
    if h.get("baslangic") and h.get("bitis") and h["bitis"] < h["baslangic"]:
        raise ValueError("Bitiş tarihi başlangıçtan önce olamaz.")
    temiz = []
    for s in satirlar or []:
        if s.get("fiyat") in (None, ""):
            continue
        fiyat, isk = Decimal(str(s["fiyat"])), Decimal(str(s.get("isk") or 0))
        if fiyat < 0 or not 0 <= isk <= 100:
            raise ValueError(f"{s.get('kod', '')}: fiyat negatif olamaz, iskonto %0-100 olmalı.")
        temiz.append((s["stok_id"], fiyat, isk))
    with db.tx() as c:
        kol = {"ad": h["ad"].strip(), "tip": h["tip"], "baslangic": h.get("baslangic"), "bitis": h.get("bitis"),
               "aktif": h.get("aktif", True)}
        if liste_id:
            c.execute("UPDATE fiyat_listesi SET ad = ?, tip = ?, baslangic = ?, bitis = ?, aktif = ? WHERE id = ?",
                      *kol.values(), liste_id)
        else:
            liste_id = c.execute("INSERT INTO fiyat_listesi (ad, tip, baslangic, bitis, aktif) OUTPUT INSERTED.id "
                                 "VALUES (?, ?, ?, ?, ?)", *kol.values()).fetchone()[0]
        if satirlar is not None:
            c.execute("DELETE FROM fiyat_listesi_satir WHERE liste_id = ?", liste_id)
            for sid, fiyat, isk in temiz:
                c.execute("INSERT INTO fiyat_listesi_satir (liste_id, stok_id, fiyat, isk) VALUES (?, ?, ?, ?)",
                          liste_id, sid, fiyat, isk)
    log("Stok & Depo", kol["ad"], f"Fiyat listesi kaydedildi ({len(temiz)} stok)", "Kaydedildi")
    return liste_id


def liste_fiyati(cari_id, stok_id, tip, tarih=None):
    """Carinin fiyat listesinde (türü belgeyle aynı, aktif, tarih aralığında) stoğun (fiyat, iskonto)'su; yoksa None."""
    if not cari_id:
        return None
    r = db.one("""SELECT s.fiyat, s.isk FROM cari c JOIN fiyat_listesi l ON l.id = c.fiyat_listesi_id
                  JOIN fiyat_listesi_satir s ON s.liste_id = l.id AND s.stok_id = ?
                  WHERE c.id = ? AND l.tip = ? AND l.aktif = 1 AND (l.baslangic IS NULL OR l.baslangic <= ?)
                  AND (l.bitis IS NULL OR l.bitis >= ?)""", stok_id, cari_id, tip, tarih or date.today(),
               tarih or date.today())
    return r and (r["fiyat"], r["isk"])


def talep_kaydet(h, satirlar):
    h["tip"] = "A"
    return _belge_kaydet("talep", h, satirlar)


def siparis_iptal(no):
    s = db.one("SELECT * FROM v_siparis WHERE no = ?", no)
    gerekli(_ekran("siparis", s["tip"]), "silme")
    if s["durum"] in ("Tamamlandı", "İptal"):
        raise ValueError(f"{no} zaten '{s['durum']}' durumunda.")  # str.lower() Türkçe 'İ'yi bozar
    db.save("siparis", {"iptal": True}, s["id"])  # teslim edilmiş kısım korunur, kalan kapanır
    log("Satış & Fatura" if s["tip"] == "S" else "Satın Alma", no, "Sipariş iptal edildi", "İptal")
    return True


# --- Fatura yaşam döngüsü: Kaydedildi (düzenlenebilir) → Kesinleşti → (İptal) ------
def _fatura(no, c=None):
    sql = "SELECT * FROM fatura WITH (UPDLOCK) WHERE no = ?"
    f = c.execute(sql, no).fetchone() if c else db.one(sql, no)
    if not f:
        raise ValueError("Önce faturayı kaydedin.")
    return f


def fatura_kesinlestir(no):
    """Kesinleşen fatura artık düzenlenemez; düzeltme yalnızca iptal ya da iade faturasıyla yapılır."""
    f = _fatura(no)
    gerekli(_ekran(belge_turu("fatura", f["iade"]), f["tip"]), "yazma")
    if f["durum"] != "Kaydedildi":
        raise ValueError(f"{no} zaten '{f['durum']}' durumunda.")
    donem_kontrol(f["tarih"], ileri_tarih=True)
    db.save("fatura", {"durum": "Kesinleşti", "kesin_tarihi": datetime.now()}, f["id"])
    log("Satış & Fatura" if f["tip"] == "S" else "Satın Alma", no, "Fatura kesinleştirildi", "Kesinleşti")
    return True


def fatura_iptal(no, neden):
    """Faturanın stok ve cari hareketlerini kendi tarihinde ters kayıtla kapatır, numarayı korur.
    Satırların sipariş/irsaliye/iade bağlantıları çözülür: kaynak belgelerin kalanı geri açılır."""
    if not (neden or "").strip():
        raise ValueError("İptal nedeni yazılmalı.")
    with db.tx() as c:
        f = _fatura(no, c)
        ad = BELGE_AD[belge_turu("fatura", f.iade), f.tip]
        gerekli(_ekran(belge_turu("fatura", f.iade), f.tip), "silme")
        if f.durum == "İptal":
            raise ValueError(f"{no} zaten iptal edilmiş.")
        donem_kontrol(f.tarih, ileri_tarih=True, c=c)
        depo_kontrol(f.depo_id)
        iade = c.execute("""SELECT TOP 1 b.no FROM fatura_satir x JOIN fatura_satir y ON y.id = x.iade_satir_id
                            JOIN fatura b ON b.id = x.fatura_id WHERE y.fatura_id = ? AND b.durum <> N'İptal'""",
                         f.id).fetchone()
        if iade:
            raise ValueError(f"{no} için {iade[0]} iade faturası kesilmiş; önce iade faturasını iptal edin.")
        kf = c.execute("SELECT TOP 1 no FROM kur_farki WHERE fatura_no = ?", no).fetchone()
        if kf:
            raise ValueError(f"{no} için {kf[0]} kur farkı belgesi var (ödemesi yapılmış dövizli fatura); "
                             "iptal edilemez. Düzeltme için iade faturası kesin.")
        e = c.execute("SELECT id, tur, gib_no, durum FROM ebelge WHERE kaynak = 'fatura' AND belge_no = ?",
                      no).fetchone()
        if e and e.tur == "e-Fatura" and e.durum not in ("Hata", "Reddedildi"):
            raise ValueError(f"{no} e-Fatura olarak gönderildi ({e.gib_no}); alıcı reddetmedikçe iptal edilemez. "
                             "Düzeltme için iade faturası kesin.")
        if e and e.durum not in ("Reddedildi", "İptal"):
            # shortcut: e-Arşiv iptali entegratör üzerinden GİB'e bildirilmeli; dosya entegrasyonunda portaldan yapılır
            c.execute("UPDATE ebelge SET durum = N'İptal', yanit_tarihi = GETDATE(), yanit = ? WHERE id = ?",
                      f"Fatura iptal edildi: {neden.strip()}"[:400], e.id)
        aciklama = f"{ad} iptali: {neden.strip()[:120]}"
        c.execute("""INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, cikis, birim_fiyat, ters, lot)
                     SELECT stok_id, depo_id, tarih, belge_no, ?, cikis, giris, birim_fiyat, 1, lot
                     FROM stok_hareket WHERE belge_no = ?""", aciklama, no)
        _maliyet_yenile(c, [r[0] for r in c.execute("SELECT DISTINCT stok_id FROM stok_hareket WHERE belge_no = ?",
                                                    no).fetchall()] + list(_irsaliye_maliyet_geri(c, no)))
        c.execute("""INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak)
                     SELECT cari_id, tarih, belge_no, ?, alacak, borc FROM cari_hareket WHERE belge_no = ?""",
                  aciklama, no)
        _stok_kontrol(c, no)  # alış faturası iptali satılmış malı eksiye düşürebilir
        c.execute("DELETE FROM fatura_taksit WHERE fatura_no = ?", no)
        _eslestir(c, f.cari_id)  # faturaya eşleşmiş ödemeler serbest kalır, açık kalemlere yeniden eşlenir
        c.execute("UPDATE fatura_satir SET siparis_satir_id = NULL, irsaliye_satir_id = NULL, iade_satir_id = NULL "
                  "WHERE fatura_id = ?", f.id)
        c.execute("UPDATE fatura SET durum = N'İptal', iptal_nedeni = ?, iptal_tarihi = ? WHERE id = ?",
                  neden.strip()[:200], datetime.now(), f.id)
    log("Satış & Fatura" if f.tip == "S" else "Satın Alma", no, aciklama, "İptal")
    return True


# --- Talep onay akışı: Taslak → Onay Bekliyor → Onaylandı / Reddedildi ------
def _talep(no, beklenen):
    t = db.one("SELECT * FROM talep WHERE no = ?", no)
    if not t:
        raise ValueError("Önce talebi kaydedin.")
    if t["onay_durum"] not in beklenen:
        raise ValueError(f"{no} durumu '{t['onay_durum']}'; bu işlem yapılamaz.")
    return t


def talep_onaya_gonder(no):
    gerekli(TALEP_EKRAN, "yazma")
    t = _talep(no, ("Taslak", "Reddedildi"))
    db.save("talep", {"onay_durum": "Onay Bekliyor", "ret_nedeni": None}, t["id"])
    log("Satın Alma", no, "Talep onaya gönderildi", "Onay Bekliyor")
    return True


def talep_onayla(no):
    gerekli(TALEP_EKRAN, "onay")
    t = _talep(no, ("Onay Bekliyor",))
    if t["kullanici_id"] == kullanici["id"]:  # görevler ayrılığı: talep eden onaylayamaz (admin dahil)
        raise PermissionError("Kendi oluşturduğunuz talebi onaylayamazsınız; başka bir yetkili onaylamalı.")
    limit = param("talep_onay_limiti")
    if t["genel_toplam"] > limit and not yetkili(TALEP_EKRAN, "ozel"):
        raise PermissionError(f"Tutar onay limitinizi ({limit:,.0f} ₺) aşıyor; 'Onay Limiti Sınırsız' yetkisi gerekli.")
    db.save("talep", {"onay_durum": "Onaylandı", "onaylayan_id": kullanici["id"], "onay_tarihi": datetime.now()}, t["id"])
    log("Satın Alma", no, "Talep onaylandı", "Onaylandı")
    return True


def talep_reddet(no, neden):
    gerekli(TALEP_EKRAN, "onay")
    t = _talep(no, ("Onay Bekliyor",))
    if not (neden or "").strip():
        raise ValueError("Ret nedeni yazılmalı.")
    db.save("talep", {"onay_durum": "Reddedildi", "ret_nedeni": neden.strip()[:300],
                      "onaylayan_id": kullanici["id"], "onay_tarihi": datetime.now()}, t["id"])
    log("Satın Alma", no, f"Talep reddedildi: {neden.strip()[:80]}", "Reddedildi")
    return True


# --- Aktarma ----------------------------------------------------------------
ACIK = {  # aktarılabilir (kalanı olan) belgeler
    "teklif": "SELECT * FROM v_teklif WHERE tip = ? AND durum IN (N'Açık', N'Kısmi Siparişleşti')",
    "talep": "SELECT * FROM v_talep WHERE tip = ? AND durum IN (N'Onaylandı', N'Kısmi Siparişleşti')",
    "siparis": "SELECT * FROM v_siparis WHERE tip = ? AND durum IN (N'Açık', N'Kısmi Teslim')",
    "irsaliye": "SELECT * FROM v_irsaliye WHERE tip = ? AND durum <> N'Faturalandı'",
    "fatura": """SELECT * FROM v_fatura f WHERE tip = ? AND iade = 0 AND durum <> N'İptal'
                 AND EXISTS (SELECT 1 FROM v_fatura_satir s WHERE s.fatura_id = f.id AND s.kalan > 0)""",
}


def acik_belgeler(kaynak, tip):
    return db.q(ACIK[kaynak] + " ORDER BY tarih, no", tip)


def aktar_satirlari(kaynak, belge_id):
    """Kaynak belgenin kalan satırları; hedef belgeye bağlantı kimliğiyle eklenir."""
    return db.q(f"""SELECT v.id AS {KOLON[kaynak]}, v.stok_id, v.kalan AS miktar, v.birim_fiyat, v.isk, v.kdv_oran,
                    {'v.lot' if kaynak in ('irsaliye', 'fatura') else 'NULL'} lot, v.katsayi, s.kod, s.ad, ISNULL(v.birim, s.birim) birim FROM v_{kaynak}_satir v JOIN stok s ON s.id = v.stok_id
                    WHERE v.{kaynak}_id = ? AND v.kalan > 0 ORDER BY v.sira""", belge_id)


def toplu_fatura(tarih, son_tarih=None, cari_id=None, birlestir=True, vade_gun=30):
    """Faturalanmamış satış irsaliyelerinin kalan satırlarından fatura keser. birlestir=True: cari + depo başına
    tek fatura, False: irsaliye başına fatura. Her fatura ayrı kaydedilir; biri reddedilirse (risk, dönem, yetki)
    diğerleri kesilir. ([(fatura no, irsaliye nolar, genel toplam)], [(irsaliye nolar, hata)]) döner."""
    gerekli(FATURA_EKRAN, "yazma")
    son_tarih = son_tarih or tarih
    irs = [b for b in acik_belgeler("irsaliye", "S") if b["tarih"] <= son_tarih and (not cari_id or b["cari_id"] == cari_id)]
    if not irs:
        raise ValueError(f"{son_tarih:%d.%m.%Y} tarihine kadar faturalanmamış satış irsaliyesi yok.")
    anahtar = (lambda b: (b["cari_id"], b["depo_id"])) if birlestir else (lambda b: b["id"])
    gruplar = {}
    for b in irs:
        gruplar.setdefault(anahtar(b), []).append(b)
    kesilen, hatalar = [], []
    for grup in gruplar.values():
        nolar = [b["no"] for b in grup]
        try:
            satirlar = [x for b in grup for x in aktar_satirlari("irsaliye", b["id"])]
            h = {"tip": "S", "cari_id": grup[0]["cari_id"], "tarih": tarih, "depo_id": grup[0]["depo_id"],
                 "vade": tarih + timedelta(days=vade_gun), "fatura_turu": "Toptan Satış Faturası", "odeme_sarti": None,
                 "belge_no": nolar[0] if len(nolar) == 1 else None,
                 "aciklama": f"Toplu fatura - irsaliyeler: {', '.join(nolar)}"[:200]}
            if max(b["tarih"] for b in grup) > tarih:
                raise ValueError("fatura tarihi irsaliye tarihinden önce olamaz.")
            fatura_kaydet(h, satirlar)
            kesilen.append((h["no"], nolar, db.val("SELECT genel_toplam FROM fatura WHERE id = ?", h["id"])))
        except (ValueError, PermissionError) as e:
            hatalar.append((nolar, str(e)))
    log("Satış & Fatura", f"{len(kesilen)} fatura", f"Toplu fatura: {len(kesilen)} kesildi, {len(hatalar)} hata", "Kaydedildi")
    return kesilen, hatalar


def risk_asimi(cari_id, ek_tutar):
    """Satış sonrası bakiye risk limitini aşıyorsa (bakiye, limit) döner."""
    c = db.one("SELECT bakiye, risk_limiti FROM v_cari WHERE id = ?", cari_id)
    yeni = c["bakiye"] + Decimal(str(ek_tutar))
    return (yeni, c["risk_limiti"]) if c["risk_limiti"] and yeni > c["risk_limiti"] else None


# --- Finans -----------------------------------------------------------------
def _kur_farki(c, cari_id, fatura_no, tarih, odeme_no, hesap_doviz, tutar, kur, tl_tutar, islem_kur):
    """Dövizli fatura ödemeyle kapatılırken kur farkı belgesi (KFR) yazar; no ya da None döner.
    Ödeme aynı dövizdeki bankadan (kendi kuru) ya da TL hesaptan (işlem kuru) yapılabilir. Kapanan döviz tutarı
    faturanın açık döviz tutarıyla sınırlıdır; fark = kapanan döviz × (ödeme kuru - fatura kuru), KDV dahil."""
    # shortcut: çek cirosunda ve farklı dövizli hesaptan (ör. EUR hesaptan USD fatura) ödemede hesaplanmaz; kur farkı
    # faturası e-Fatura olarak kesilmez, dekont olarak cariye yazılır
    f = c.execute("""SELECT tip, iade, doviz, kur, genel_toplam, ara_toplam - iskonto net FROM fatura
                     WHERE no = ? AND cari_id = ? AND durum <> N'İptal'""", fatura_no, cari_id).fetchone()
    if not f or (f.doviz or "TRY") == "TRY" or f.iade:
        return None
    if hesap_doviz == f.doviz:
        odeme_kur, doviz_tutar = kur, tutar
    elif hesap_doviz == "TRY":
        odeme_kur = Decimal(str(islem_kur)) if islem_kur else kur_bulucu()(f.doviz, tarih)
        if odeme_kur <= 0:
            raise ValueError(f"{fatura_no} {f.doviz} faturası; işlem kuru girilmeli.")
        doviz_tutar = tl_tutar / odeme_kur
    else:
        return None
    kalan = c.execute("SELECT kalan FROM v_cari_kalem WHERE cari_id = ? AND belge_no = ?", cari_id,
                      fatura_no).fetchone()
    d = min(doviz_tutar, (kalan[0] if kalan else 0) / f.kur).quantize(KURUS, ROUND_HALF_UP)
    fark = (d * (odeme_kur - f.kur)).quantize(KURUS, ROUND_HALF_UP)
    if d <= 0 or not fark:
        return None
    m = fark if f.tip == "S" else -fark  # cari tarafı: + borç, - alacak
    net = (abs(m) * f.net / f.genel_toplam).quantize(KURUS, ROUND_HALF_UP) if f.genel_toplam else abs(m)
    no = yeni_no("KFR", "kur_farki", "no", tarih.year, c)
    c.execute("""INSERT INTO kur_farki (no, fatura_no, odeme_no, cari_id, tarih, doviz, doviz_tutar, fatura_kur,
                 odeme_kur, tutar, kdv, kullanici_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
              no, fatura_no, odeme_no, cari_id, tarih, f.doviz, d, f.kur, odeme_kur, m, abs(m) - net,
              kullanici and kullanici["id"])
    c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,?,?)",
              cari_id, tarih, no, f"Kur farkı: {fatura_no} {d:,.2f} {f.doviz} × ({odeme_kur:g} - {f.kur:g})"[:200],
              max(m, 0), max(-m, 0))
    return no


def _fifo_kur_farki(c, cari_id, tarih, odeme_no, hesap_doviz, kur, tl_tutar, islem_kur, yon):
    """Fatura seçilmeden yapılan tahsilat / ödeme açık kalemlere en eskiden başlayarak dağıtılır; payına düşen dövizli
    faturalar için kur farkı yazılır. Dövizli kalemin payı ödeme kuruyla hesaplanır (kalan döviz × ödeme kuru).
    Dağıtılan kalemler ve KFR belgeleri eşleştirmede öncelik için döner."""
    out, kalan_tl = [], tl_tutar
    for r in c.execute("""SELECT k.belge_no, k.kalan, f.doviz, f.kur FROM v_cari_kalem k
                          LEFT JOIN fatura f ON f.no = k.belge_no AND f.cari_id = k.cari_id AND f.iade = 0
                               AND f.durum <> N'İptal'
                          WHERE k.cari_id = ? AND k.yon = ? AND k.kalan > 0 AND k.belge_no <> ?
                          ORDER BY k.tarih, k.belge_no""", cari_id, yon, odeme_no).fetchall():
        if kalan_tl <= 0:
            break
        out.append(r.belge_no)
        dvz = r.doviz if r.doviz and r.doviz != "TRY" and hesap_doviz in ("TRY", r.doviz) else None
        odeme_kur = dvz and (kur if hesap_doviz == dvz else
                             Decimal(str(islem_kur)) if islem_kur else kur_bulucu()(dvz, tarih))
        if not odeme_kur:
            kalan_tl -= r.kalan
            continue
        pay_tl = min(kalan_tl, (r.kalan / r.kur * odeme_kur).quantize(KURUS, ROUND_HALF_UP))
        pay = pay_tl if hesap_doviz == "TRY" else (pay_tl / kur).quantize(KURUS, ROUND_HALF_UP)
        kf = _kur_farki(c, cari_id, r.belge_no, tarih, odeme_no, hesap_doviz, pay, kur, pay_tl, islem_kur)
        out += [kf] if kf else []
        kalan_tl -= pay_tl
    return out


def finans_fis(tur, hesap_tip, hesap_id, tutar, tarih, cari_id=None, aciklama="", kapat=None, kur=None):
    """tur: 'Tahsilat' (para girer, cari alacaklanır) | 'Ödeme' (para çıkar, cari borçlanır).
    tutar hesabın para birimindedir; dövizli banka hesabında cariye tutar × kur (TL) yazılır.
    kapat dövizli faturaysa TL hesaptan ödemede kur işlem kurudur (boş = güncel) ve kur farkı belgesi yazılır.
    kapat: önce kapatılacak fatura no; kalan tutar carinin diğer açık kalemlerine en eskiden başlayarak eşlenir."""
    gerekli("Finans - Banka & Kasa", "yazma")
    tutar = Decimal(str(tutar)).quantize(KURUS)
    if tutar <= 0:
        raise ValueError("Tutar sıfırdan büyük olmalı.")
    doviz = "TRY" if hesap_tip == "K" else db.val("SELECT doviz FROM banka_hesap WHERE id = ?", hesap_id)
    islem_kur = kur
    if doviz == "TRY":
        kur = Decimal(1)
    else:  # kur girilmediyse fiş tarihindeki kur (kur geçmişi yoksa güncel kur)
        kur = Decimal(str(kur)) if kur else kur_bulucu()(doviz, tarih)
    if kur <= 0:
        raise ValueError(f"{doviz} hesabı için kur girilmeli.")
    tl_tutar = (tutar * kur).quantize(KURUS, ROUND_HALF_UP)
    if kapat and not cari_id:
        raise ValueError("Fatura kapatmak için cari seçilmeli.")
    giris = tutar if tur == "Tahsilat" else 0
    aciklama = aciklama or tur
    if doviz != "TRY":
        aciklama = f"{aciklama} ({tutar:,.2f} {doviz} × {kur:g})"[:200]
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("THS" if tur == "Tahsilat" else "ODM", "finans_hareket", "belge_no", tarih.year, c)
        c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, cari_id, belge_no, aciklama, giris, cikis) "
                  "VALUES (?,?,?,?,?,?,?,?)", tarih, hesap_tip, hesap_id, cari_id, no, aciklama,
                  giris, tutar - giris)
        if cari_id:
            c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,?,?)",
                      cari_id, tarih, no, aciklama, 0 if giris else tl_tutar, tl_tutar if giris else 0)
            if kapat and not c.execute("SELECT 1 FROM v_cari_kalem WHERE cari_id = ? AND belge_no = ? AND kalan > 0 "
                                       "AND yon = ?", cari_id, kapat, "B" if giris else "A").fetchone():
                raise ValueError(f"{kapat} bu carinin bu fişle kapatılabilecek açık (ödenmemiş) kalemi değil.")
            if kapat:
                kf = _kur_farki(c, cari_id, kapat, tarih, no, doviz, tutar, kur, tl_tutar, islem_kur)
                tercih = (no, kapat, kf) if kf else (no, kapat)
            else:
                tercih = (no, *_fifo_kur_farki(c, cari_id, tarih, no, doviz, kur, tl_tutar, islem_kur,
                                               "B" if giris else "A"))
            _eslestir(c, cari_id, tercih)
        _nakit_kontrol(c, no)
    log("Finans", no, f"{tur} Fişi", "Onaylandı")
    return no


# --- POS (kredi kartı) --------------------------------------------------------
def pos_kaydet(h, pos_id=None):
    """h: ad, banka_hesap_id (TL), komisyon (%), valor_gun, aktif."""
    gerekli("Finans - Banka & Kasa", "guncelleme")
    if not (h.get("ad") or "").strip() or not h.get("banka_hesap_id"):
        raise ValueError("POS adı ve bağlı banka hesabı girilmeli.")
    if db.val("SELECT doviz FROM banka_hesap WHERE id = ?", h["banka_hesap_id"]) != "TRY":
        raise ValueError("POS yalnız TL banka hesabına bağlanabilir.")
    kom, gun = Decimal(str(h.get("komisyon") or 0)), int(h.get("valor_gun") or 0)
    if not 0 <= kom < 100 or not 0 <= gun <= 365:
        raise ValueError("Komisyon %0-100, valör 0-365 gün olmalı.")
    if db.val("SELECT COUNT(*) FROM pos_tanim WHERE ad = ? AND id <> ?", h["ad"].strip(), pos_id or 0):
        raise ValueError(f"'{h['ad'].strip()}' adında bir POS zaten var.")
    kol = {"ad": h["ad"].strip(), "banka_hesap_id": h["banka_hesap_id"], "komisyon": kom, "valor_gun": gun,
           "aktif": h.get("aktif", True)}
    pos_id = db.save("pos_tanim", kol, pos_id)
    log("Finans", kol["ad"], f"POS tanımı kaydedildi (%{kom:g}, {gun} gün valör)", "Kaydedildi")
    return pos_id


def pos_tahsilat(pos_id, tutar, tarih, cari_id, aciklama="", kapat=None):
    """Kredi kartı tahsilatı: cari alacaklanır, tutar valör gününe kadar POS'ta (108) bekler."""
    gerekli("Finans - Banka & Kasa", "yazma")
    tutar = Decimal(str(tutar or 0)).quantize(KURUS)
    if tutar <= 0:
        raise ValueError("Tutar sıfırdan büyük olmalı.")
    if not cari_id:
        raise ValueError("POS tahsilatında cari seçilmeli.")
    p = db.one("SELECT * FROM pos_tanim WHERE id = ? AND aktif = 1", pos_id)
    if not p:
        raise ValueError("POS seçilmeli (aktif POS tanımı).")
    komisyon = (tutar * p["komisyon"] / 100).quantize(KURUS, ROUND_HALF_UP)
    aciklama = (aciklama or "Kredi kartı tahsilatı") + f" ({p['ad']})"
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("POS", "pos_hareket", "no", tarih.year, c)
        c.execute("""INSERT INTO pos_hareket (no, pos_id, cari_id, tarih, tutar, komisyon, valor, aciklama, kullanici_id)
                     VALUES (?,?,?,?,?,?,?,?,?)""", no, pos_id, cari_id, tarih, tutar, komisyon,
                  tarih + timedelta(days=p["valor_gun"]), aciklama[:200], kullanici and kullanici["id"])
        c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,0,?)",
                  cari_id, tarih, no, aciklama[:200], tutar)
        if kapat and not c.execute("SELECT 1 FROM v_cari_kalem WHERE cari_id = ? AND belge_no = ? AND kalan > 0 "
                                   "AND yon = 'B'", cari_id, kapat).fetchone():
            raise ValueError(f"{kapat} bu carinin tahsil edilecek açık kalemi değil.")
        _eslestir(c, cari_id, (no, kapat) if kapat else (no,))
    log("Finans", no, f"POS tahsilatı {tutar:,.2f} (komisyon {komisyon:,.2f})", "Onaylandı")
    return no


def pos_iptal(no, neden):
    """Bankaya geçmemiş POS tahsilatını iptal eder (cari ters kayıtla borçlanır)."""
    gerekli("Finans - Banka & Kasa", "silme")
    if not (neden or "").strip():
        raise ValueError("İptal nedeni yazılmalı.")
    with db.tx() as c:
        h = c.execute("SELECT * FROM pos_hareket WITH (UPDLOCK) WHERE no = ?", no).fetchone()
        if not h or h.durum != "Bekliyor":
            raise ValueError(f"{no} {'bulunamadı' if not h else h.durum}; yalnız bankaya geçmemiş tahsilat iptal edilir.")
        donem_kontrol(h.tarih, ileri_tarih=True, c=c)
        c.execute("UPDATE pos_hareket SET durum = N'İptal' WHERE id = ?", h.id)
        c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,?,0)",
                  h.cari_id, h.tarih, no, f"POS iptali: {neden.strip()}"[:200], h.tutar)
        _eslestir(c, h.cari_id)
    log("Finans", no, f"POS tahsilatı iptal: {neden.strip()[:80]}", "İptal")
    return True


def pos_aktar(tarih, nolar=None):
    """Valörü tarihe kadar gelen (ya da seçilen) bekleyen POS tahsilatlarını POS başına tek fişle (PSA) bankaya
    aktarır: bankaya komisyon düşülmüş net tutar girer. Aktarılan fiş numaraları döner."""
    gerekli("Finans - Banka & Kasa", "yazma")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        kosul, par = ("no IN (" + ",".join("?" * len(nolar)) + ")", list(nolar)) if nolar else ("valor <= ?", [tarih])
        rows = c.execute(f"""SELECT h.*, p.ad, p.banka_hesap_id FROM pos_hareket h WITH (UPDLOCK)
                             JOIN pos_tanim p ON p.id = h.pos_id WHERE h.durum = N'Bekliyor' AND {kosul}
                             ORDER BY h.pos_id, h.id""", *par).fetchall()
        if any(r.tarih > tarih for r in rows):
            raise ValueError("Aktarım tarihi tahsilat tarihinden önce olamaz.")
        cikan = []
        for pid, grup in groupby(rows, key=lambda r: r.pos_id):
            grup = list(grup)
            brut, kom = sum(r.tutar for r in grup), sum(r.komisyon for r in grup)
            no = yeni_no("PSA", "finans_hareket", "belge_no", tarih.year, c)
            c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, belge_no, aciklama, giris) "
                      "VALUES (?, 'B', ?, ?, ?, ?)", tarih, grup[0].banka_hesap_id, no,
                      f"{grup[0].ad} POS aktarımı: {len(grup)} işlem, brüt {brut:,.2f}, komisyon {kom:,.2f}"[:200],
                      brut - kom)
            c.execute(f"UPDATE pos_hareket SET durum = N'Hesaba Geçti', aktarim_no = ?, aktarim_tarihi = ? "
                      f"WHERE id IN ({','.join('?' * len(grup))})", no, tarih, *[r.id for r in grup])
            cikan.append(no)
    for no in cikan:
        log("Finans", no, "POS bakiyesi bankaya aktarıldı", "Onaylandı")
    return cikan


def virman(kaynak, hedef, tutar, tarih, aciklama="Virman"):
    """kaynak/hedef: ('K'|'B', id)."""
    gerekli("Finans - Banka & Kasa", "yazma")
    tutar = Decimal(str(tutar)).quantize(KURUS)
    if tutar <= 0 or kaynak == hedef:
        raise ValueError("Geçerli tutar ve iki farklı hesap seçin.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("VRM", "finans_hareket", "belge_no", tarih.year, c)
        for (tip, hid), g, ck in ((kaynak, 0, tutar), (hedef, tutar, 0)):
            c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, belge_no, aciklama, giris, cikis) "
                      "VALUES (?,?,?,?,?,?,?)", tarih, tip, hid, no, aciklama, g, ck)
        _nakit_kontrol(c, no)
    log("Finans", no, "Virman / Havale", "Onaylandı")
    return no


def doviz_alim_satim(islem, tl_hesap, doviz_hesap_id, doviz_tutar, kur, tarih, aciklama=""):
    """islem: 'Alış' (TL hesaptan dövizli bankaya) / 'Satış' (dövizli bankadan TL hesaba). tl_hesap: ('K'|'B', id).
    TL tutar = döviz × kur; dövizli hesaptaki hareket bu TL karşılığıyla muhasebeleşir (tl_tutar)."""
    gerekli("Finans - Banka & Kasa", "yazma")
    if islem not in ("Alış", "Satış"):
        raise ValueError("İşlem Alış ya da Satış olmalı.")
    dvz = Decimal(str(doviz_tutar or 0)).quantize(KURUS)
    kur = Decimal(str(kur or 0))
    if dvz <= 0 or kur <= 0:
        raise ValueError("Döviz tutarı ve kur sıfırdan büyük olmalı.")
    b = db.one("SELECT doviz FROM banka_hesap WHERE id = ?", doviz_hesap_id)
    if not b or b["doviz"] == "TRY":
        raise ValueError("Dövizli bir banka hesabı seçilmeli.")
    tl_doviz = db.val("SELECT doviz FROM kasa WHERE id = ?" if tl_hesap[0] == "K" else
                      "SELECT doviz FROM banka_hesap WHERE id = ?", tl_hesap[1])
    if tl_doviz != "TRY":
        raise ValueError("Karşı hesap TL kasa ya da TL banka hesabı olmalı.")
    tl = (dvz * kur).quantize(KURUS, ROUND_HALF_UP)
    ad = (aciklama or f"Döviz {islem.lower()}ı: {dvz:,.2f} {b['doviz']} × {kur:g}")[:200]
    alis = islem == "Alış"
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("DVZ", "finans_hareket", "belge_no", tarih.year, c)
        for (tip, hid), g, ck, t in ((tl_hesap, 0 if alis else tl, tl if alis else 0, None),
                                     (("B", doviz_hesap_id), dvz if alis else 0, 0 if alis else dvz, tl)):
            c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, belge_no, aciklama, giris, cikis, tl_tutar) "
                      "VALUES (?,?,?,?,?,?,?,?)", tarih, tip, hid, no, ad, g, ck, t)
        _nakit_kontrol(c, no)
    log("Finans", no, ad, "Onaylandı")
    return no, tl


def grup_kaydet(ad, aciklama=None, grup_id=None):
    gerekli("Cari Hesaplar - Cari Kartlar", "guncelleme" if grup_id else "yazma")
    ad = (ad or "").strip()
    if not ad:
        raise ValueError("Grup adı girilmeli.")
    if db.val("SELECT COUNT(*) FROM cari_grup WHERE ad = ? AND id <> ?", ad, grup_id or 0):
        raise ValueError(f"'{ad}' adında bir grup zaten var.")
    gid = db.save("cari_grup", {"ad": ad, "aciklama": (aciklama or "").strip() or None}, grup_id)
    log("Cari Hesaplar", ad, "Cari grubu kaydedildi", "Kaydedildi")
    return gid


def grup_sil(grup_id):
    """Grup silinir; caris grupsuz kalır (cari kartları silinmez)."""
    gerekli("Cari Hesaplar - Cari Kartlar", "silme")
    ad = db.val("SELECT ad FROM cari_grup WHERE id = ?", grup_id)
    with db.tx() as c:
        c.execute("DELETE FROM cari_grup WHERE id = ?", grup_id)
    log("Cari Hesaplar", ad, "Cari grubu silindi", "Silindi")
    return True


def departman_kaydet(h, departman_id=None):
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    ad = (h.get("ad") or "").strip()
    if not ad:
        raise ValueError("Departman adı girilmeli.")
    if db.val("SELECT COUNT(*) FROM departman WHERE ad = ? AND id <> ?", ad, departman_id or 0):
        raise ValueError(f"'{ad}' adında bir departman zaten var.")
    did = db.save("departman", {"ad": ad, "sorumlu": (h.get("sorumlu") or "").strip() or None,
                                "aktif": h.get("aktif", True)}, departman_id)
    log("Dosya", ad, "Departman kaydedildi", "Kaydedildi")
    return did


def departman_sil(departman_id):
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    if db.val("SELECT COUNT(*) FROM masraf WHERE departman_id = ?", departman_id):
        raise ValueError("Departmana masraf yazılmış; silinemez. Pasife alın.")
    ad = db.val("SELECT ad FROM departman WHERE id = ?", departman_id)
    with db.tx() as c:
        c.execute("DELETE FROM departman WHERE id = ?", departman_id)
    log("Dosya", ad, "Departman silindi", "Silindi")
    return True


# --- Çek & senet: Alınan: Portföyde → Tahsil / Ciro / Karşılıksız / İade; Verilen: Ödenecek → Ödendi / İade --
CEK_GECIS = {("Alınan", "Portföyde"): {"tahsil": "Tahsil Edildi", "ciro": "Ciro Edildi",
                                      "karsiliksiz": "Karşılıksız", "iade": "İade Edildi"},
             ("Verilen", "Ödenecek"): {"ode": "Ödendi", "iade": "İade Alındı"}}


def _cari_har(c, cari_id, tarih, belge, aciklama, borc=0, alacak=0):
    c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) VALUES (?,?,?,?,?,?)",
              cari_id, tarih, belge, aciklama, borc, alacak)


def _fin_har(c, hesap, tarih, belge, aciklama, giris=0, cikis=0, cari_id=None):
    c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, cari_id, belge_no, aciklama, giris, cikis) "
              "VALUES (?,?,?,?,?,?,?,?)", tarih, hesap[0], hesap[1], cari_id, belge, aciklama, giris, cikis)


def cek_kaydet(h):
    """Alınan çek/senet müşterinin borcunu düşürür (cari alacak); verilen, tedarikçiye borcumuzu düşürür (cari borç)."""
    gerekli("Finans - Banka & Kasa", "yazma")
    tutar = Decimal(str(h.get("tutar") or 0)).quantize(KURUS)
    if tutar <= 0:
        raise ValueError("Tutar sıfırdan büyük olmalı.")
    if not h.get("cari_id"):
        raise ValueError("Cari hesap seçilmeli.")
    if h["tip"] not in ("Alınan", "Verilen") or h.get("tur", "Çek") not in ("Çek", "Senet"):
        raise ValueError("Geçersiz çek/senet türü.")
    alinan = h["tip"] == "Alınan"
    if not isinstance(h.get("vade"), date) or (isinstance(h.get("tarih"), date) and h["vade"] < h["tarih"]):
        raise ValueError("Vade tarihi giriş tarihinden önce olamaz.")
    with db.tx() as c:
        donem_kontrol(h["tarih"], c=c)
        cid = c.execute("INSERT INTO cek_senet (tip, tur, no, banka, cari_id, vade, tutar, durum, kayit_tarihi, aciklama) "
                        "OUTPUT INSERTED.id VALUES (?,?,?,?,?,?,?,?,?,?)", h["tip"], h.get("tur", "Çek"), h.get("no"),
                        h.get("banka"), h["cari_id"], h["vade"], tutar, "Portföyde" if alinan else "Ödenecek",
                        h["tarih"], h.get("aciklama")).fetchone()[0]
        ref = f"CS-{cid:05d}"
        _cari_har(c, h["cari_id"], h["tarih"], ref, f"{h['tip']} {h.get('tur', 'Çek')} {h.get('no') or ''}".strip(),
                  borc=0 if alinan else tutar, alacak=tutar if alinan else 0)
        _eslestir(c, h["cari_id"])
    log("Finans", ref, f"{h['tip']} {h.get('tur', 'Çek')} girişi", "Kaydedildi")
    return cid


def cek_islem(cek_id, islem, tarih, hesap=None, ciro_cari_id=None):
    """hesap: ('K'|'B', id) — tahsil / ödeme için; ciro_cari_id: ciro edilen tedarikçi."""
    gerekli("Finans - Banka & Kasa", "yazma")
    cs = db.one("SELECT * FROM cek_senet WHERE id = ?", cek_id)
    if not cs:
        raise ValueError("Çek/senet bulunamadı.")
    yeni = CEK_GECIS.get((cs["tip"], cs["durum"]), {}).get(islem)
    if not yeni:
        raise ValueError(f"'{cs['durum']}' durumundaki {cs['tip'].lower()} {cs['tur'].lower()} için bu işlem yapılamaz.")
    if islem in ("tahsil", "ode") and not hesap:
        raise ValueError("Kasa / banka hesabı seçilmeli.")
    if islem == "ciro" and (not ciro_cari_id or ciro_cari_id == cs["cari_id"]):
        raise ValueError("Ciro için çeki veren cariden farklı bir cari seçilmeli.")
    ref, t = f"CS-{cek_id:05d}", cs["tutar"]
    ad = f"{cs['tur']} {cs['no'] or ''}".strip()
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        # durum koşullu güncellenir: aynı çek iki kullanıcı tarafından aynı anda işlenemez
        if c.execute("UPDATE cek_senet SET durum = ?, islem_tarihi = ?, ciro_cari_id = ? WHERE id = ? AND durum = ?",
                     yeni, tarih, ciro_cari_id, cek_id, cs["durum"]).rowcount != 1:
            raise ValueError("Çek bu arada başka bir işlemle değişti; listeyi yenileyin.")
        if islem == "tahsil":
            _fin_har(c, hesap, tarih, ref, f"{ad} tahsilatı", giris=t, cari_id=cs["cari_id"])
        elif islem == "ode":
            _fin_har(c, hesap, tarih, ref, f"{ad} ödemesi", cikis=t, cari_id=cs["cari_id"])
            _nakit_kontrol(c, ref)
        elif islem == "ciro":
            _cari_har(c, ciro_cari_id, tarih, ref, f"{ad} ciro edildi", borc=t)
        elif cs["tip"] == "Alınan":  # karşılıksız / iade: müşteri yeniden borçlanır
            _cari_har(c, cs["cari_id"], tarih, ref, f"{ad} {yeni.lower()}", borc=t)
        else:  # verilen çek iade alındı: tedarikçiye borcumuz geri gelir
            _cari_har(c, cs["cari_id"], tarih, ref, f"{ad} iade alındı", alacak=t)
        for cid in {cs["cari_id"], ciro_cari_id} - {None}:
            _eslestir(c, cid)
    log("Finans", ref, f"{cs['tip']} {cs['tur']}: {yeni}", yeni)
    return True


# --- Masraf / gider belgeleri ---------------------------------------------------
MASRAF_KATEGORI = ["Kira", "Elektrik / Su / Doğalgaz", "Personel", "Yakıt & Ulaşım", "Kırtasiye & Ofis",
                   "Bakım & Onarım", "Danışmanlık & Hizmet", "Vergi & Harç", "Haberleşme", "Diğer"]


def masraf_kaydet(h):
    """Peşin masraf kasa/bankadan çıkar; veresiye masraf tedarikçiye borç yazar (cari alacak)."""
    gerekli("Finans - Banka & Kasa", "yazma")
    if h.get("kategori") not in MASRAF_KATEGORI:
        raise ValueError("Masraf kategorisi seçilmeli.")
    if bool(h.get("hesap")) == bool(h.get("cari_id")):
        raise ValueError("Masraf ya kasa/bankadan peşin ödenir ya da bir tedarikçiye borç yazılır.")
    tutar = Decimal(str(h.get("tutar") or 0)).quantize(KURUS)
    if tutar <= 0:
        raise ValueError("Tutar sıfırdan büyük olmalı.")
    oran = Decimal(str(h.get("kdv_oran") or 0))
    kdv = (tutar * oran / 100).quantize(KURUS, ROUND_HALF_UP)
    hesap = h.get("hesap")
    aciklama = f"{h['kategori']}: {h.get('aciklama') or ''}".strip(": ")
    with db.tx() as c:
        donem_kontrol(h.get("tarih"), c=c)
        no = yeni_no("MSF", "masraf", yil=h["tarih"].year, c=c)
        c.execute("INSERT INTO masraf (no, tarih, kategori, aciklama, belge_no, tutar, kdv_oran, kdv, toplam, hesap_tip, "
                  "hesap_id, cari_id, kullanici_id, departman_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", no, h["tarih"],
                  h["kategori"], h.get("aciklama"), h.get("belge_no"), tutar, oran, kdv, tutar + kdv, hesap and hesap[0],
                  hesap and hesap[1], h.get("cari_id"), kullanici and kullanici["id"], h.get("departman_id"))
        if hesap:
            _fin_har(c, hesap, h["tarih"], no, aciklama, cikis=tutar + kdv)
            _nakit_kontrol(c, no)
        else:
            _cari_har(c, h["cari_id"], h["tarih"], no, aciklama, alacak=tutar + kdv)
            _eslestir(c, h["cari_id"])
    log("Finans", no, f"Masraf: {h['kategori']}", "Kaydedildi")
    return no


# --- e-Defter (XBRL-GL yevmiye ve büyük defter) ---------------------------------
EDEFTER_BELGE = {"THS": "Tahsilat Makbuzu", "ODM": "Tediye Makbuzu", "AVN": "Tediye Makbuzu", "MSF": "Masraf Fişi", "BRD": "Ücret Bordrosu",
                 "BRO": "Banka Dekontu", "VRM": "Banka Dekontu", "DVZ": "Banka Dekontu", "PSA": "Banka Dekontu",
                 "POS": "Kredi Kartı Slibi", "KFR": "Kur Farkı Faturası"}


def _edefter_maddeleri(c, yil, ay):
    """Yılın fişleri (tarih, fiş no) sırasıyla numaralanır; ayın maddeleri ve ilk madde numarası döner."""
    fisler = c.execute("""SELECT tarih, fis_no FROM yevmiye WHERE YEAR(tarih) = ? GROUP BY tarih, fis_no
                          ORDER BY tarih, fis_no""", yil).fetchall()
    sira = {(f.tarih, f.fis_no): i for i, f in enumerate(fisler, 1)}
    rows = c.execute("""SELECT y.*, h.ad hesap_ad, LEFT(y.hesap_kod, 3) ana, a.ad ana_ad, cr.kod cari_kod,
                               cr.unvan cari_unvan, f.no fatura_no, f.tarih fatura_tarih, k.ad_soyad giren
                        FROM yevmiye y JOIN hesap h ON h.kod = y.hesap_kod
                        LEFT JOIN hesap a ON a.kod = LEFT(y.hesap_kod, 3) LEFT JOIN cari cr ON cr.id = y.cari_id
                        LEFT JOIN fatura f ON f.no = y.fis_no LEFT JOIN kullanici k ON k.id = y.kullanici_id
                        WHERE YEAR(y.tarih) = ? AND MONTH(y.tarih) = ?
                        ORDER BY y.tarih, y.fis_no, CASE WHEN y.borc > 0 THEN 0 ELSE 1 END, y.hesap_kod, y.id""",
                     yil, ay).fetchall()
    maddeler = {}
    for r in rows:
        maddeler.setdefault(sira[r.tarih, r.fis_no], []).append(r)
    return maddeler


def _edefter_xml(tur, yil, ay, sirket, maddeler):
    """tur: 'Y' yevmiye (entryHeader = madde) | 'K' büyük defter (entryHeader = ana hesap, maddeler tarih sırasıyla).
    shortcut: yapı GİB e-Defter Uygulama Kılavuzu (XBRL-GL 2006-10-25) iskeletine göre kuruldu, şema / şematron
    doğrulaması ve berat (mali mühür imzası) yapılmaz; dosyalar entegratöre ya da GİB e-Defter kontrol aracına
    verilmeli, entegratör seçilince onun doğrulama servisinden geçirilmeli"""
    import xml.etree.ElementTree as ET
    ns = {"xbrli": "http://www.xbrl.org/2003/instance", "gl-cor": "http://www.xbrl.org/int/gl/cor/2006-10-25",
          "gl-bus": "http://www.xbrl.org/int/gl/bus/2006-10-25", "gl-plt": "http://www.xbrl.org/int/gl/plt/2006-10-25",
          "iso4217": "http://www.xbrl.org/2003/iso4217", "iso639": "http://www.xbrl.org/2005/iso639",
          "link": "http://www.xbrl.org/2003/linkbase", "xlink": "http://www.w3.org/1999/xlink",
          "edefter": "http://www.edefter.gov.tr"}
    for k, v in ns.items():
        ET.register_namespace(k, v)
    q = lambda t: "{%s}%s" % (ns[t.split(":")[0]], t.split(":")[1])  # noqa: E731

    def e(parent, tag, text=None, ctx=True, **attr):
        el = ET.SubElement(parent, q(tag), {**({"contextRef": "journal_context"} if ctx and text is not None else {}),
                                            **{q(k.replace("_", ":")) if "_" in k else k: v for k, v in attr.items()}})
        if text is not None:
            el.text = str(text)
        return el
    ilk, son = min(maddeler), max(maddeler)
    bas, bit = date(yil, ay, 1), (date(yil, ay, 1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    kok = ET.Element(q("xbrli:xbrl"))
    ET.SubElement(kok, q("link:schemaRef"), {q("xlink:type"): "simple",
                                             q("xlink:href"): "../xsd/2006-10-25/plt/case-c-b-m-u-t/gl-plt-2006-10-25.xsd"})
    ctx = ET.SubElement(kok, q("xbrli:context"), id="journal_context")
    ent = ET.SubElement(ctx, q("xbrli:entity"))
    ET.SubElement(ent, q("xbrli:identifier"), scheme="http://www.gib.gov.tr").text = sirket["vergi_no"]
    ET.SubElement(ET.SubElement(ctx, q("xbrli:period")), q("xbrli:instant")).text = bit.isoformat()
    ET.SubElement(ET.SubElement(kok, q("xbrli:unit"), id="try"), q("xbrli:measure")).text = "iso4217:TRY"
    ae = e(kok, "gl-cor:accountingEntries", ctx=False)
    di = e(ae, "gl-cor:documentInfo", ctx=False)
    e(di, "gl-cor:entriesType", "journal" if tur == "Y" else "ledger")
    e(di, "gl-cor:uniqueID", f"{'YEV' if tur == 'Y' else 'KEB'}{yil}{ay:02d}{ilk:06d}")
    e(di, "gl-cor:language", "iso639:tr")
    e(di, "gl-cor:creationDate", date.today().isoformat())
    e(di, "gl-bus:creator", sirket["unvan"])
    e(di, "gl-cor:entriesComment", f"{ay:02d}/{yil} {'yevmiye defteri' if tur == 'Y' else 'büyük defter'}; "
                                   f"madde {ilk}-{son}")
    e(di, "gl-cor:periodCoveredStart", bas.isoformat())
    e(di, "gl-cor:periodCoveredEnd", bit.isoformat())
    e(di, "gl-bus:sourceApplication", f"KALEMRA ERP {SURUM}")
    ei = e(ae, "gl-cor:entityInformation", ctx=False)
    if sirket.get("telefon"):
        e(e(ei, "gl-bus:entityPhoneNumber", ctx=False), "gl-bus:phoneNumber", sirket["telefon"])
    oi = e(ei, "gl-bus:organizationIdentifiers", ctx=False)
    e(oi, "gl-bus:organizationIdentifier", sirket["vergi_no"])
    e(oi, "gl-bus:organizationDescription", sirket["unvan"])
    if sirket.get("adres"):
        e(e(ei, "gl-bus:organizationAddress", ctx=False), "gl-bus:organizationAddressStreet", sirket["adres"])
    e(ei, "gl-bus:fiscalYearStart", date(yil, 1, 1).isoformat())
    e(ei, "gl-bus:fiscalYearEnd", date(yil, 12, 31).isoformat())

    def detay(eh, n, no, r):
        d = e(eh, "gl-cor:entryDetail", ctx=False)
        e(d, "gl-cor:lineNumber", n)
        e(d, "gl-cor:lineNumberCounter", n)
        a = e(d, "gl-cor:account", ctx=False)
        e(a, "gl-cor:accountMainID", r.ana)
        e(a, "gl-cor:accountMainDescription", r.ana_ad or r.hesap_ad)
        if r.hesap_kod != r.ana or r.cari_id:
            sub = e(a, "gl-cor:accountSub", ctx=False)
            e(sub, "gl-cor:accountSubDescription", r.cari_unvan or r.hesap_ad)
            e(sub, "gl-cor:accountSubID", f"{r.hesap_kod}.{r.cari_kod}" if r.cari_kod else r.hesap_kod)
        tutar = r.borc or r.alacak
        e(d, "gl-cor:amount", f"{tutar:.2f}", decimals="INF", unitRef="try")
        e(d, "gl-cor:debitCreditCode", "D" if r.borc else "C")
        e(d, "gl-cor:postingDate", r.tarih.isoformat())
        onek = (r.fis_no.split("-")[0] if "-" in r.fis_no else r.fis_no)
        if r.fatura_no:
            e(d, "gl-cor:documentType", "invoice")
        elif onek == "CS":
            e(d, "gl-cor:documentType", "check")
        else:
            e(d, "gl-cor:documentType", "other")
            e(d, "gl-cor:documentTypeDescription", EDEFTER_BELGE.get(onek, "Mahsup Fişi"))
        e(d, "gl-cor:documentNumber", r.fis_no)
        e(d, "gl-cor:documentDate", (r.fatura_tarih or r.tarih).isoformat())
        e(d, "gl-cor:detailComment", (r.aciklama or "")[:200] + (f" (madde {no})" if tur == "K" else ""))

    if tur == "Y":
        for no in sorted(maddeler):
            rows = maddeler[no]
            eh = e(ae, "gl-cor:entryHeader", ctx=False)
            e(eh, "gl-cor:enteredBy", rows[0].giren or "KALEMRA ERP (otomatik)")
            e(eh, "gl-cor:enteredDate", rows[0].tarih.isoformat())
            e(eh, "gl-cor:entryNumber", no)
            e(eh, "gl-cor:entryComment", (rows[0].aciklama or rows[0].fis_no)[:200])
            e(eh, "gl-bus:totalDebit", f"{sum(r.borc for r in rows):.2f}", decimals="INF", unitRef="try")
            e(eh, "gl-bus:totalCredit", f"{sum(r.alacak for r in rows):.2f}", decimals="INF", unitRef="try")
            e(eh, "gl-cor:entryNumberCounter", no)
            for n, r in enumerate(rows, 1):
                detay(eh, n, no, r)
    else:
        hesaplar_ = {}
        for no in sorted(maddeler):
            for r in maddeler[no]:
                hesaplar_.setdefault(r.ana, []).append((no, r))
        for ana in sorted(hesaplar_):
            rows = hesaplar_[ana]
            eh = e(ae, "gl-cor:entryHeader", ctx=False)
            e(eh, "gl-cor:entryComment", f"{ana} {rows[0][1].ana_ad or rows[0][1].hesap_ad}")
            e(eh, "gl-bus:totalDebit", f"{sum(r.borc for _, r in rows):.2f}", decimals="INF", unitRef="try")
            e(eh, "gl-bus:totalCredit", f"{sum(r.alacak for _, r in rows):.2f}", decimals="INF", unitRef="try")
            for n, (no, r) in enumerate(rows, 1):
                detay(eh, n, no, r)
    ET.indent(kok)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(kok, encoding="unicode")


def edefter_olustur(yil, ay, klasor=None):
    """Ayın yevmiye ve büyük defter XBRL-GL dosyalarını yazar; ay kayda kapanır (fişler donar).
    Aylar sırayla oluşturulur; madde numaraları yıl başından kesintisiz devam eder."""
    import hashlib
    import os
    gerekli("Finans - Banka & Kasa", "yazma")
    bit = (date(yil, ay, 1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    if bit >= date.today():
        raise ValueError(f"{ay:02d}/{yil} henüz bitmedi; e-Defter ay bittikten sonra oluşturulur.")
    sirket = db.one("SELECT TOP 1 * FROM sirket") or {}
    if not re.fullmatch(r"\d{10,11}", sirket.get("vergi_no") or ""):
        raise ValueError("Şirket Tanımları'nda 10 haneli vergi no (şahıs işletmesinde 11 haneli TC) girilmeli.")
    # yıl içinde önceki aylarda kayıt (ya da oluşturulmuş e-Defter) varsa aylar sırayla gider
    if ay > 1 and not db.val("SELECT COUNT(*) FROM edefter WHERE yil = ? AND ay = ?", yil, ay - 1) and (
            db.val("SELECT COUNT(*) FROM edefter WHERE yil = ?", yil) or
            db.val("SELECT COUNT(*) FROM yevmiye WHERE tarih >= ? AND tarih < ?", date(yil, 1, 1), date(yil, ay, 1))):
        raise ValueError(f"Önce {ay - 1:02d}/{yil} e-Defteri oluşturulmalı (aylar sırayla).")
    muhasebelestir()
    klasor = os.path.join(klasor or param("e_klasor") or os.path.join(os.path.expanduser("~"), "Documents", "KALEMRA e-Belge"),
                          "e-Defter", f"{yil}-{ay:02d}")
    with db.tx() as c:
        c.execute("SELECT TOP 0 1 FROM yevmiye WITH (TABLOCKX, HOLDLOCK)")
        if c.execute("SELECT COUNT(*) FROM edefter WHERE yil = ? AND ay = ?", yil, ay).fetchone()[0]:
            raise ValueError(f"{ay:02d}/{yil} e-Defteri zaten oluşturuldu.")
        maddeler = _edefter_maddeleri(c, yil, ay)
        onceki = c.execute("SELECT son_madde FROM edefter WHERE yil = ? AND ay = ?", yil, ay - 1).fetchone()
        if not maddeler:  # kaydı olmayan ay da kapanır ki sonraki aylar oluşturulabilsin; dosya yazılmaz
            n = onceki[0] if onceki else 0
            c.execute("""INSERT INTO edefter (yil, ay, ilk_madde, son_madde, satir, borc, alacak, yevmiye_yol, kebir_yol,
                         yevmiye_sha, kebir_sha, kullanici_id) VALUES (?, ?, ?, ?, 0, 0, 0, '', '', '', '', ?)""",
                      yil, ay, n, n, kullanici and kullanici["id"])
            log("Muhasebe", f"e-Defter {ay:02d}/{yil}", "Kayıt yok; ay kapatıldı", "Oluşturuldu")
            return {"klasor": None, "ilk": n, "son": n, "satir": 0, "borc": 0}
        satirlar = [r for m in maddeler.values() for r in m]
        borc, alacak = sum(r.borc for r in satirlar), sum(r.alacak for r in satirlar)
        dengesiz = [no for no, m in maddeler.items() if sum(r.borc for r in m) != sum(r.alacak for r in m)]
        if dengesiz or borc != alacak:
            raise ValueError(f"Dengesiz yevmiye maddesi var (madde {dengesiz[:5]}); e-Defter oluşturulamaz.")
        if onceki and min(maddeler) != onceki[0] + 1:
            raise ValueError("Madde numaraları önceki ayın e-Defteriyle kesintisiz devam etmiyor "
                             "(önceki aya sonradan kayıt girilmiş olabilir).")
        os.makedirs(klasor, exist_ok=True)
        yollar, ozet = {}, {}
        for tur in ("Y", "K"):
            xml = _edefter_xml(tur, yil, ay, sirket, maddeler).encode("utf-8")
            yollar[tur] = os.path.join(klasor, f"{sirket['vergi_no']}-{yil}{ay:02d}-{tur}-000000.xml")
            with open(yollar[tur], "wb") as f:
                f.write(xml)
            ozet[tur] = hashlib.sha256(xml).hexdigest()
        c.execute("""INSERT INTO edefter (yil, ay, ilk_madde, son_madde, satir, borc, alacak, yevmiye_yol, kebir_yol,
                     yevmiye_sha, kebir_sha, kullanici_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                  yil, ay, min(maddeler), max(maddeler), len(satirlar), borc, alacak, yollar["Y"], yollar["K"],
                  ozet["Y"], ozet["K"], kullanici and kullanici["id"])
    log("Muhasebe", f"e-Defter {ay:02d}/{yil}", f"Madde {min(maddeler)}-{max(maddeler)}, {len(satirlar)} satır", "Oluşturuldu")
    return {"klasor": klasor, "ilk": min(maddeler), "son": max(maddeler), "satir": len(satirlar), "borc": borc}


def edefter_geri_al(yil, ay):
    """Yalnız son oluşturulan ay geri alınır (GİB'e / entegratöre yüklenmeden önceki hatalar için); ay kayda açılır."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    son = db.one("SELECT TOP 1 yil, ay FROM edefter ORDER BY yil DESC, ay DESC")
    if not son or (son["yil"], son["ay"]) != (yil, ay):
        raise ValueError("Yalnız en son oluşturulan ayın e-Defteri geri alınabilir.")
    with db.tx() as c:
        c.execute("DELETE FROM edefter WHERE yil = ? AND ay = ?", yil, ay)
    log("Muhasebe", f"e-Defter {ay:02d}/{yil}", "e-Defter geri alındı; ay kayda açıldı", "Silindi")
    return True


# --- Personel & bordro -----------------------------------------------------------
BORDRO = "Finans - Personel & Bordro"


def personel_kaydet(h, personel_id=None):
    gerekli(BORDRO, "guncelleme" if personel_id else "yazma")
    sicil, ad = (h.get("sicil") or "").strip(), (h.get("ad_soyad") or "").strip()
    if not sicil or not ad:
        raise ValueError("Sicil no ve ad soyad girilmeli.")
    tc = (h.get("tc") or "").strip() or None
    if tc and not re.fullmatch(r"[1-9]\d{10}", tc):
        raise ValueError("TC kimlik no 11 haneli olmalı.")
    iban = (h.get("iban") or "").replace(" ", "").upper() or None
    if iban and not re.fullmatch(r"TR\d{24}", iban):
        raise ValueError("IBAN TR ile başlayan 26 karakter olmalı.")
    brut = Decimal(str(h.get("brut") or 0)).quantize(KURUS)
    devir = Decimal(str(h.get("devir_matrah") or 0)).quantize(KURUS)
    if devir < 0:
        raise ValueError("Devreden matrah eksi olamaz.")
    if brut <= 0:
        raise ValueError("Brüt ücret sıfırdan büyük olmalı.")
    if not isinstance(h.get("giris"), date):
        raise ValueError("İşe giriş tarihi girilmeli.")
    if h.get("cikis") and h["cikis"] < h["giris"]:
        raise ValueError("Çıkış tarihi girişten önce olamaz.")
    if db.val("SELECT COUNT(*) FROM personel WHERE sicil = ? AND id <> ?", sicil, personel_id or 0):
        raise ValueError(f"{sicil} sicil numarası başka bir personelde.")
    pid = db.save("personel", {"sicil": sicil, "ad_soyad": ad, "tc": tc, "departman_id": h.get("departman_id"),
                               "gorev": (h.get("gorev") or "").strip() or None, "giris": h["giris"],
                               "cikis": h.get("cikis"), "brut": brut, "iban": iban, "devir_matrah": devir}, personel_id)
    log("Personel", sicil, f"Personel kartı: {ad}", "Kaydedildi")
    return pid


def personel_sil(personel_id):
    gerekli(BORDRO, "silme")
    if db.val("SELECT COUNT(*) FROM bordro_satir WHERE personel_id = ?", personel_id):
        raise ValueError("Personelin bordrosu var; silinemez. İşten çıkış tarihi girin.")
    if db.val("SELECT COUNT(*) FROM finans_hareket WHERE personel_id = ?", personel_id):
        raise ValueError("Personele avans verilmiş; silinemez. İşten çıkış tarihi girin.")
    with db.tx() as c:
        c.execute("DELETE FROM personel WHERE id = ?", personel_id)
    return True


def _tarife(matrah, dilimler):
    vergi, alt = Decimal(0), Decimal(0)
    for ust, oran in dilimler:
        if ust is None or matrah <= ust:
            return vergi + (matrah - alt) * oran / 100
        vergi, alt = vergi + (ust - alt) * oran / 100, ust
    return vergi


BORDRO_PARAM = [k for k, *_ in PARAMETRELER if k.startswith("bordro_")]


def bordro_param(yil, anahtar):
    """(değer, kaynak yılı): yılın kendi değeri, yoksa önceki en yakın yılınki; hiçbiri yoksa genel parametre (None)."""
    r = db.one("SELECT TOP 1 yil, deger FROM bordro_parametre WHERE anahtar = ? AND yil <= ? ORDER BY yil DESC",
               anahtar, yil)
    if not r:
        return param(anahtar), None
    return (r["deger"] if _PARAM[anahtar][2] == "t" else Decimal(r["deger"])), r["yil"]


def _dilimler(metin):
    try:
        d = [(None if u.strip() == "*" else Decimal(u), Decimal(o))
             for u, o in (x.split(":") for x in metin.split(";") if x.strip())]
        assert d and d[-1][0] is None and all(a[0] < b[0] for a, b in zip(d, d[1:-1]))
        return d
    except (ValueError, ArithmeticError, AssertionError):
        raise ValueError("Bordro parametreleri: gelir vergisi tarifesi hatalı (ör. 190000:15;400000:20;*:40).")


def bordro_parametreleri(yil=None):
    """Bordronun yılına ait oranlar (yıl verilmezse bu yıl)."""
    yil = yil or date.today().year
    return {"dilimler": _dilimler(bordro_param(yil, "bordro_dilimler")[0]), **{k: bordro_param(yil, f"bordro_{k}")[0] for k in (
        "asgari", "sgk_isci", "issizlik_isci", "sgk_isveren", "issizlik_isveren", "damga", "tavan")}}


def bordro_param_kaydet(yil, anahtar, deger):
    """Bordro parametresini yalnız verilen yıl (ve kendi değeri olmayan sonraki yıllar değil) için değiştirir."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    yil = int(yil)
    if anahtar not in BORDRO_PARAM or not 2000 <= yil <= 2100:
        raise ValueError("Geçersiz bordro parametresi ya da yıl.")
    metin = _param_metin(anahtar, deger)
    if anahtar == "bordro_dilimler":
        _dilimler(metin)
    with db.tx() as c:
        # sonraki yıllardan bu değeri devralanlar eski değerini korusun
        eski = bordro_param(yil, anahtar)[0]
        for (z,) in c.execute("""SELECT DISTINCT yil FROM bordro_parametre WHERE yil > ? AND yil NOT IN
                                 (SELECT yil FROM bordro_parametre WHERE anahtar = ?)""", yil, anahtar).fetchall():
            kaynak = bordro_param(z, anahtar)[1]
            if kaynak is None or kaynak <= yil:
                c.execute("INSERT INTO bordro_parametre (yil, anahtar, deger) VALUES (?, ?, ?)", z, anahtar,
                          _param_metin(anahtar, eski))
        c.execute("DELETE FROM bordro_parametre WHERE yil = ? AND anahtar = ?", yil, anahtar)
        c.execute("INSERT INTO bordro_parametre (yil, anahtar, deger) VALUES (?, ?, ?)", yil, anahtar, metin)
    log("Personel", anahtar, f"{yil} bordro parametresi: {_PARAM[anahtar][1]} = {metin}", "Güncellendi")
    return True


def bordro_hesapla(brut, gun, ay, kum_matrah, p, ek=0):
    """Bir personelin aylık bordrosu. brut: aylık brüt ücret; gun: çalışılan gün (tam ay 30);
    kum_matrah: yıl içinde önceki ayların (ve devreden) GV matrahı toplamı; ek: brüt ek ödeme (prim / fazla mesai,
    SGK ve vergiye tabi). Asgari ücret GV / DV istisnası uygulanır."""
    y = lambda v: Decimal(v).quantize(KURUS, ROUND_HALF_UP)  # noqa: E731
    oran = (p["sgk_isci"] + p["issizlik_isci"]) / 100
    ek = y(ek)
    brut_ = y(brut * gun / 30) + ek
    sgk_matrah = min(brut_, y(p["asgari"] * p["tavan"] * gun / 30))
    sgk_isci, issizlik = y(sgk_matrah * p["sgk_isci"] / 100), y(sgk_matrah * p["issizlik_isci"] / 100)
    gv_matrah = brut_ - sgk_isci - issizlik
    gv = y(_tarife(kum_matrah + gv_matrah, p["dilimler"]) - _tarife(kum_matrah, p["dilimler"]))
    # istisna: asgari ücretin (çalışılan güne düşen) matrahının, asgari ücretin kümülatif matrahıyla hesaplanan vergisi
    asg_ay = p["asgari"] * (1 - oran)
    asg_m = asg_ay * gun / 30
    gv_ist = min(gv, y(_tarife(asg_ay * (ay - 1) + asg_m, p["dilimler"]) - _tarife(asg_ay * (ay - 1), p["dilimler"])))
    dv = y(brut_ * p["damga"] / 1000)
    dv_ist = min(dv, y(p["asgari"] * gun / 30 * p["damga"] / 1000))
    net = brut_ - sgk_isci - issizlik - (gv - gv_ist) - (dv - dv_ist)
    return {"gun": gun, "ek_odeme": ek, "brut": brut_, "sgk_matrah": sgk_matrah, "sgk_isci": sgk_isci, "issizlik_isci": issizlik,
            "gv_matrah": gv_matrah, "kum_matrah": kum_matrah, "gelir_vergisi": gv - gv_ist, "gv_istisna": gv_ist,
            "damga": dv - dv_ist, "dv_istisna": dv_ist, "net": net,
            "sgk_isveren": y(sgk_matrah * p["sgk_isveren"] / 100),
            "issizlik_isveren": y(sgk_matrah * p["issizlik_isveren"] / 100)}


def bordro_olustur(yil, ay):
    """Ayın bordrosu: o ay çalışan (giriş / çıkış tarihine göre) tüm personel. Tarih ay sonudur."""
    gerekli(BORDRO, "yazma")
    ay1 = date(yil, ay, 1)
    son = (ay1 + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    p = bordro_parametreleri(yil)
    no = f"BRD-{yil}-{ay:02d}"
    with db.tx() as c:
        donem_kontrol(son, ileri_tarih=True, c=c)
        if c.execute("SELECT COUNT(*) FROM bordro WHERE yil = ? AND ay = ?", yil, ay).fetchone()[0]:
            raise ValueError(f"{ay:02d}/{yil} bordrosu zaten hesaplanmış; yeniden hesaplamak için önce silin.")
        personel = c.execute("SELECT id, giris, cikis, brut, devir_matrah FROM personel WHERE giris <= ? "
                             "AND (cikis IS NULL OR cikis >= ?)",
                             son, ay1).fetchall()
        if not personel:
            raise ValueError(f"{ay:02d}/{yil} döneminde çalışan personel yok.")
        bid = c.execute("INSERT INTO bordro (no, yil, ay, tarih, kullanici_id) OUTPUT INSERTED.id VALUES (?,?,?,?,?)",
                        no, yil, ay, son, kullanici and kullanici["id"]).fetchone()[0]
        for r in personel:
            bas, bit = max(r.giris, ay1), min(r.cikis or son, son)
            gun = 30 if (bas, bit) == (ay1, son) else min(30, (bit - bas).days + 1)
            kum = (r.devir_matrah if r.giris.year == yil else 0) + c.execute("""SELECT ISNULL(SUM(s.gv_matrah), 0) FROM bordro_satir s JOIN bordro b ON b.id = s.bordro_id
                               WHERE s.personel_id = ? AND b.yil = ? AND b.ay < ?""", r.id, yil, ay).fetchone()[0]
            h = bordro_hesapla(r.brut, gun, ay, kum, p)
            c.execute(f"INSERT INTO bordro_satir (bordro_id, personel_id, {', '.join(h)}) VALUES (?, ?{', ?' * len(h)})",
                      bid, r.id, *h.values())
    log("Personel", no, f"{ay:02d}/{yil} bordrosu: {len(personel)} personel", "Kaydedildi")
    return no


def bordro_satir_duzelt(no, personel_id, gun, ek_odeme=0, kesinti=0, kesinti_aciklama=None, avans=0):
    """Hesaplanmış bordroda bir personelin satırını düzeltir: çalışılan gün (izin / rapor düşülür),
    brüt ek ödeme (prim / fazla mesai), netten avans kesintisi (196'dan düşer, açık avansı aşamaz) ve diğer
    netten kesinti (icra / BES; 369'a tahakkuk eder). Satırın kesinti kolonu ikisinin toplamıdır."""
    gerekli(BORDRO, "guncelleme")
    para = lambda v: Decimal(str(v or 0)).quantize(KURUS)  # noqa: E731
    gun, ek, kes, avn = int(gun), para(ek_odeme), para(kesinti), para(avans)
    if not 0 <= gun <= 30:
        raise ValueError("Gün 0 ile 30 arasında olmalı.")
    if ek < 0 or kes < 0 or avn < 0:
        raise ValueError("Ek ödeme ve kesinti eksi olamaz.")
    with db.tx() as c:
        b = c.execute("SELECT * FROM bordro WHERE no = ?", no).fetchone()
        if not b:
            raise ValueError(f"{no} bordrosu yok.")
        if b.net_odeme_no or b.vergi_odeme_no or b.sgk_odeme_no:
            raise ValueError("Ödemesi yapılmış bordro düzeltilemez; önce ödemeleri geri alın.")
        if c.execute("SELECT COUNT(*) FROM bordro WHERE yil = ? AND ay > ?", b.yil, b.ay).fetchone()[0]:
            raise ValueError("Sonraki ayların bordrosu var (kümülatif matrah bu aya dayanıyor); önce onları silin.")
        donem_kontrol(b.tarih, ileri_tarih=True, c=c)
        p = bordro_parametreleri(b.yil)
        s = c.execute("""SELECT s.id, s.kum_matrah, s.avans, p.brut FROM bordro_satir s
                         JOIN personel p ON p.id = s.personel_id
                         WHERE s.bordro_id = ? AND s.personel_id = ?""", b.id, personel_id).fetchone()
        if not s:
            raise ValueError("Personel bu bordroda yok.")
        acik = avans_bakiye(personel_id, c) + s.avans  # bu satırın eski kesintisi geri açılır
        if avn > acik:
            raise ValueError(f"Avans kesintisi ({avn:,.2f}) personelin açık avansını ({acik:,.2f}) aşamaz.")
        h = bordro_hesapla(s.brut, gun, b.ay, s.kum_matrah, p, ek)
        if kes + avn > h["net"]:
            raise ValueError(f"Kesintiler ({kes + avn:,.2f}) net ücreti ({h['net']:,.2f}) aşamaz.")
        h.update(kesinti=kes + avn, avans=avn, kesinti_aciklama=(kesinti_aciklama or "").strip()[:100] or None)
        c.execute(f"UPDATE bordro_satir SET {', '.join(f'{k} = ?' for k in h)} WHERE id = ?", *h.values(), s.id)
    log("Personel", no, f"Bordro satırı düzeltildi (personel {personel_id}): {gun} gün, ek {ek:,.2f}, "
                        f"avans {avn:,.2f}, kesinti {kes:,.2f}",
        "Güncellendi")
    return h


def avans_bakiye(personel_id, c=None):
    """Personelin açık avansı: verilen avans - iade - bordrodan kesilen."""
    return (c or db.conn()).execute(
        """SELECT ISNULL((SELECT SUM(cikis - giris) FROM finans_hareket WHERE personel_id = ?), 0)
                - ISNULL((SELECT SUM(avans) FROM bordro_satir WHERE personel_id = ?), 0)""",
        personel_id, personel_id).fetchone()[0]


def personel_avans(personel_id, hesap_tip, hesap_id, tutar, tarih, iade=False):
    """Kasa / TL bankadan personele avans verir (iade=True: personel avansı geri öder). 196'ya muhasebeleşir;
    bordroda Satır Düzelt → Avans Kesintisi ile kapanır."""
    gerekli(BORDRO, "yazma")
    tutar = Decimal(str(tutar or 0)).quantize(KURUS)
    if tutar <= 0:
        raise ValueError("Tutar sıfırdan büyük olmalı.")
    if hesap_tip == "B" and db.val("SELECT doviz FROM banka_hesap WHERE id = ?", hesap_id) != "TRY":
        raise ValueError("Avans TL kasa ya da TL banka hesabından verilir.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        p = c.execute("SELECT ad_soyad FROM personel WHERE id = ?", personel_id).fetchone()
        if not p:
            raise ValueError("Personel bulunamadı.")
        if iade and tutar > avans_bakiye(personel_id, c):
            raise ValueError(f"İade ({tutar:,.2f}) açık avansı ({avans_bakiye(personel_id, c):,.2f}) aşamaz.")
        no = yeni_no("AVN", "finans_hareket", "belge_no", tarih.year, c)
        c.execute("INSERT INTO finans_hareket (tarih, hesap_tip, hesap_id, personel_id, belge_no, aciklama, giris, cikis) "
                  "VALUES (?,?,?,?,?,?,?,?)", tarih, hesap_tip, hesap_id, personel_id, no,
                  f"{'Avans iadesi' if iade else 'Personel avansı'}: {p.ad_soyad}"[:200],
                  tutar if iade else 0, 0 if iade else tutar)
        _nakit_kontrol(c, no)
    log("Personel", no, f"{'Avans iadesi' if iade else 'Personel avansı'} {tutar:,.2f} (personel {personel_id})",
        "Kaydedildi")
    return no


def netten_brut(net, yil, ay=1):
    """Aylık net ücreti veren brüt ücret: yıl başından aynı brütle çalışıldığı varsayılır (kümülatif matrah
    önceki aylarla birikir, ileriki aylarda vergi dilimi yükselince brüt artar). (brüt, bordro_hesapla sonucu) döner."""
    net = Decimal(str(net or 0)).quantize(KURUS)
    if net <= 0:
        raise ValueError("Net ücret sıfırdan büyük olmalı.")
    p = bordro_parametreleri(yil)

    def hesap(brut):
        m = bordro_hesapla(brut, 30, 1, 0, p)["gv_matrah"]
        return bordro_hesapla(brut, 30, ay, m * (ay - 1), p)
    alt, ust = net, net * 2
    while hesap(ust)["net"] < net:
        alt, ust = ust, ust * 2
    while ust - alt > KURUS:  # net brütle artar: ikiye bölerek kuruşa kadar daralt
        orta = ((alt + ust) / 2).quantize(KURUS)
        alt, ust = (orta, ust) if hesap(orta)["net"] < net else (alt, orta)
    return ust, hesap(ust)


BORDRO_ODEME = {"net": ("net_odeme_no", "335", "Net maaş ödemesi", "SUM(s.net - s.kesinti)"),
                "vergi": ("vergi_odeme_no", "360", "Gelir ve damga vergisi ödemesi", "SUM(s.gelir_vergisi + s.damga)"),
                "sgk": ("sgk_odeme_no", "361", "SGK ve işsizlik primi ödemesi",
                        "SUM(s.sgk_isci + s.issizlik_isci + s.sgk_isveren + s.issizlik_isveren)")}


def bordro_ode(no, kalem, hesap, tarih):
    """kalem: net (personele) | vergi (muhtasar: GV + DV) | sgk (işçi + işveren primleri). Kasa / bankadan tek çıkış."""
    gerekli(BORDRO, "yazma")
    if not yetkili(BORDRO, "ozel"):
        raise PermissionError("Bordro ödemesi için 'Bordro Ödemesi Yapabilir' yetkisi gerekir.")
    kolon, _, ad, toplam = BORDRO_ODEME[kalem]
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        b = c.execute(f"SELECT b.id, b.ay, b.yil, b.{kolon} odeme, {toplam} t FROM bordro b JOIN bordro_satir s "
                      f"ON s.bordro_id = b.id WHERE b.no = ? GROUP BY b.id, b.ay, b.yil, b.{kolon}", no).fetchone()
        if b.odeme:
            raise ValueError(f"{no}: {ad.lower()} zaten yapıldı ({b.odeme}).")
        if b.t <= 0:
            raise ValueError(f"{no}: ödenecek tutar yok.")
        ono = yeni_no("BRO", "finans_hareket", "belge_no", tarih.year, c)
        _fin_har(c, hesap, tarih, ono, f"{b.ay:02d}/{b.yil} {ad.lower()}", cikis=b.t)
        _nakit_kontrol(c, ono)
        c.execute(f"UPDATE bordro SET {kolon} = ? WHERE id = ?", ono, b.id)
    log("Personel", no, f"{ad}: {b.t:,.2f} ({ono})", "Ödendi")
    return ono


def bordro_odeme_geri_al(no, kalem):
    gerekli(BORDRO, "silme")
    kolon = BORDRO_ODEME[kalem][0]
    with db.tx() as c:
        b = c.execute(f"SELECT id, {kolon} odeme FROM bordro WHERE no = ?", no).fetchone()
        if not b.odeme:
            raise ValueError("Bu ödeme yapılmamış.")
        donem_kontrol(c.execute("SELECT MIN(tarih) FROM finans_hareket WHERE belge_no = ?", b.odeme).fetchone()[0], c=c)
        c.execute("DELETE FROM finans_hareket WHERE belge_no = ?", b.odeme)
        c.execute(f"UPDATE bordro SET {kolon} = NULL WHERE id = ?", b.id)
    log("Personel", no, f"Ödeme geri alındı: {b.odeme}", "Silindi")
    return True


def bordro_sil(no):
    gerekli(BORDRO, "silme")
    with db.tx() as c:
        b = c.execute("SELECT * FROM bordro WHERE no = ?", no).fetchone()
        if b.net_odeme_no or b.vergi_odeme_no or b.sgk_odeme_no:
            raise ValueError("Ödemesi yapılmış bordro silinemez; önce ödemeleri geri alın.")
        if c.execute("SELECT COUNT(*) FROM bordro WHERE yil = ? AND ay > ?", b.yil, b.ay).fetchone()[0]:
            raise ValueError("Sonraki ayların bordrosu var (kümülatif matrah bu aya dayanıyor); önce onları silin.")
        donem_kontrol(b.tarih, ileri_tarih=True, c=c)
        c.execute("DELETE FROM bordro WHERE id = ?", b.id)
    log("Personel", no, "Bordro silindi", "Silindi")
    return True


# --- Yaşlandırma & mutabakat ----------------------------------------------------
YAS_DILIM = [("vadesi_gelmemis", None, 0), ("g1_30", 1, 30), ("g31_60", 31, 60), ("g61_90", 61, 90), ("g90", 91, None)]


def yaslandirma(bugun=None):
    """Açık (eşleşmemiş) cari kalemlerini vadesine göre dilimler. Vade: taksit planı varsa her taksitin vadesi
    (ödenen tutar en erken taksitten düşülür), yoksa faturanın vadesi, o da yoksa kalemin tarihi.
    Bir carinin açık kalemleri eşleştirme gereği tek yöndedir; bakiye yönü kalemlerden gelir."""
    bugun = bugun or date.today()
    acik = db.q("""SELECT k.cari_id, c.kod, c.unvan, c.tur, k.belge_no, k.yon, k.kalan, k.tutar,
                          COALESCE(f.vade, k.tarih) vade
                   FROM v_cari_kalem k JOIN cari c ON c.id = k.cari_id LEFT JOIN fatura f ON f.no = k.belge_no
                   WHERE k.kalan > 0 ORDER BY k.cari_id, vade""")
    plan = {}
    for t in db.q("SELECT fatura_no, vade, tutar FROM fatura_taksit ORDER BY fatura_no, sira"):
        plan.setdefault(t["fatura_no"], []).append(t)
    sonuc = {}
    for k in acik:
        r = sonuc.setdefault(k["cari_id"], {**{x: k[x] for x in ("cari_id", "kod", "unvan", "tur")},
                                            "B": [], "A": []})
        if k["belge_no"] in plan:  # ödenen (tutar - kalan) en erken taksitten düşülür
            odenen = k["tutar"] - k["kalan"]
            for t in plan[k["belge_no"]]:
                pay = min(t["tutar"], odenen)
                odenen -= pay
                if t["tutar"] - pay:
                    r[k["yon"]].append((t["vade"], t["tutar"] - pay))
        else:
            r[k["yon"]].append((k["vade"], k["kalan"]))
    rapor = []
    for r in sonuc.values():
        net = sum(t for _, t in r["B"]) - sum(t for _, t in r["A"])
        if net == 0:
            continue
        kalemler = r["B"] if net > 0 else r["A"]
        satir = {k: Decimal(0) for k, _, _ in YAS_DILIM}
        gecikme = Decimal(0)
        for vade, kalan in kalemler:
            gun = (bugun - vade).days
            for k, alt, ust in YAS_DILIM:
                if (alt is None and gun < 1) or (alt is not None and gun >= alt and (ust is None or gun <= ust)):
                    satir[k] += kalan
                    break
            gecikme += kalan * max(gun, 0)
        rapor.append({"cari_id": r["cari_id"], "kod": r["kod"], "unvan": r["unvan"], "tur": r["tur"],
                      "yon": "Alacağımız" if net > 0 else "Borcumuz", "bakiye": abs(net),
                      "ort_gecikme": int(gecikme / abs(net)), **satir})
    return sorted(rapor, key=lambda x: -x["bakiye"])


def cari_bakiye(cari_id, tarih):
    """Tarih itibarıyla (o gün dahil) borç, alacak ve bakiye."""
    return db.one("""SELECT ISNULL(SUM(borc), 0) borc, ISNULL(SUM(alacak), 0) alacak,
                            ISNULL(SUM(borc - alacak), 0) bakiye FROM cari_hareket WHERE cari_id = ? AND tarih <= ?""",
                  cari_id, tarih)


# --- Genel muhasebe -----------------------------------------------------------
def _cari_hesap(tur):
    return "320" if (tur or "").startswith("Tedarik") else "120"


def _cift(borc_h, alacak_h, m, cb=None, ca=None):
    """İşaretli tutar için iki madde: m > 0 ise borc_h borçlu / alacak_h alacaklı, m < 0 ise tersi."""
    return ((borc_h, cb, m, 0), (alacak_h, ca, 0, m)) if m > 0 else ((alacak_h, ca, -m, 0), (borc_h, cb, 0, -m))


def _oto_fisler():
    """Belgelerden yevmiye maddeleri: (tarih, fis_no, hesap, cari_id, aciklama, borc, alacak).
    Her fiş kuruluşu gereği dengelidir (borç = alacak)."""
    out = []

    def fis(tarih, no, aciklama, *satirlar):
        for h, cid, b, a in satirlar:
            if b or a:
                out.append((tarih, no, h, cid, (aciklama or "")[:200], b, a))

    kur = kur_bulucu()
    # dövizli hesap hareketi (cari karşılığı olmayan) hareket tarihindeki kurla TL'ye çevrilir; dönem sonu farkı
    # Kur Değerleme ile 646 / 656'ya alınır
    tl_ = lambda v, d, t: (Decimal(v) * (kur(d, t) or 1)).quantize(KURUS, ROUND_HALF_UP)  # noqa: E731
    yuv = lambda v: Decimal(v or 0).quantize(KURUS, ROUND_HALF_UP)

    # 1) Faturalar (iptal edilenler hiç muhasebeleşmez)
    for f in db.q("SELECT f.*, c.unvan FROM fatura f JOIN cari c ON c.id = f.cari_id WHERE f.durum <> N'İptal'"):
        net, kdv, genel, cid = f["ara_toplam"] - f["iskonto"], f["kdv"], f["genel_toplam"], f["cari_id"]
        ad = f"{f['unvan']} - {BELGE_AD[belge_turu('fatura', f['iade']), f['tip']]}"
        if f["tip"] == "S" and not f["iade"]:
            gelir = "601" if f["fatura_turu"] == IHRACAT else "600"
            fis(f["tarih"], f["no"], ad, ("120", cid, genel, 0), (gelir, None, 0, net), ("391", None, 0, kdv))
        elif f["tip"] == "S":
            fis(f["tarih"], f["no"], ad, ("610", None, net, 0), ("391", None, kdv, 0), ("120", cid, 0, genel))
        elif not f["iade"]:
            fis(f["tarih"], f["no"], ad, ("153", None, net, 0), ("191", None, kdv, 0), ("320", cid, 0, genel))
        else:
            fis(f["tarih"], f["no"], ad, ("320", cid, genel, 0), ("153", None, 0, net), ("191", None, 0, kdv))

    # 2) Satılan malın maliyeti: satış irsaliyesi/faturasının stok çıkışı (satış iadesinde giriş, ters)
    # maliyet hareket anındaki ağırlıklı ortalamadır (O6)
    for r in db.q("""SELECT h.belge_no, MIN(h.tarih) tarih, SUM((h.cikis - h.giris) * ISNULL(h.maliyet, s.birim_maliyet)) m
                     FROM stok_hareket h JOIN stok s ON s.id = h.stok_id
                     WHERE h.belge_no IN (SELECT no FROM fatura WHERE tip = 'S' UNION SELECT no FROM irsaliye WHERE tip = 'S')
                     GROUP BY h.belge_no"""):
        m = yuv(r["m"])
        if m:
            fis(r["tarih"], r["belge_no"], "Satılan malın maliyeti", *_cift("621", "153", m))

    # 3) Açılış stoğu ve sayım farkları
    for r in db.q("""SELECT h.belge_no, MIN(h.tarih) tarih, SUM((h.giris - h.cikis) * ISNULL(h.maliyet, s.birim_maliyet)) m
                     FROM stok_hareket h JOIN stok s ON s.id = h.stok_id
                     WHERE h.belge_no = 'DEVIR' OR h.belge_no LIKE 'SAY-%' OR h.belge_no LIKE 'FIR-%'
                        OR h.belge_no LIKE 'SRF-%' GROUP BY h.belge_no"""):
        m = yuv(r["m"])
        if r["belge_no"] == "DEVIR":
            fis(r["tarih"], "DEVIR", "Açılış stoğu", *_cift("153", "500", m))
        elif r["belge_no"][:3] in ("FIR", "SRF"):
            gider = "659" if r["belge_no"].startswith("FIR") else "770"
            fis(r["tarih"], r["belge_no"], "Fire" if gider == "659" else "Sarf malzeme", *_cift(gider, "153", -m))
        elif m > 0:
            fis(r["tarih"], r["belge_no"], "Sayım fazlası", ("153", None, m, 0), ("397", None, 0, m))
        elif m < 0:
            fis(r["tarih"], r["belge_no"], "Sayım noksanı", ("197", None, -m, 0), ("153", None, 0, -m))

    # 4) Kasa / banka hareketleri
    cari_tl = {(r["belge_no"], r["cari_id"]): r["t"] for r in db.q(
        "SELECT belge_no, cari_id, SUM(borc + alacak) t FROM cari_hareket "
        "WHERE belge_no LIKE 'THS-%' OR belge_no LIKE 'ODM-%' GROUP BY belge_no, cari_id")}
    virman = {}
    bordro_odeme = {r[k]: h for r in db.q("SELECT * FROM bordro") for k, h, *_ in BORDRO_ODEME.values() if r[k]}
    for h in db.q("""SELECT h.*, b.doviz, c.tur cari_tur, cs.tip cek_tip, cs.tur cek_tur FROM finans_hareket h
                     LEFT JOIN banka_hesap b ON h.hesap_tip = 'B' AND b.id = h.hesap_id
                     LEFT JOIN cari c ON c.id = h.cari_id
                     LEFT JOIN cek_senet cs ON h.belge_no LIKE 'CS-%'
                          AND cs.id = TRY_CAST(SUBSTRING(h.belge_no, 4, 10) AS INT) ORDER BY h.id"""):
        no, k = h["belge_no"] or "", "100" if h["hesap_tip"] == "K" else "102"
        tutar = (h["tl_tutar"] if h["giris"] > h["cikis"] else -h["tl_tutar"]) if h["tl_tutar"] is not None else \
            tl_(h["giris"] - h["cikis"], h["doviz"], h["tarih"])  # + giriş, - çıkış; döviz alım / satımda işlem TL karşılığı
        if no.startswith(("MSF-", "PSA-")) or not tutar:
            continue  # masraf ve POS aktarımı kendi kurallarıyla
        if no in bordro_odeme:
            fis(h["tarih"], no, h["aciklama"], *_cift(bordro_odeme[no], k, -tutar))
            continue
        if no == "DEVIR":
            fis(h["tarih"], no, "Açılış bakiyesi", *_cift(k, "500", tutar))
        elif no.startswith(("VRM-", "DVZ-")):
            virman.setdefault(no, []).append((h, k, tutar))
        elif no.startswith("CS-"):
            cek = ("121" if h["cek_tur"] == "Senet" else "101") if h["cek_tip"] == "Alınan" else \
                ("321" if h["cek_tur"] == "Senet" else "103")
            fis(h["tarih"], no, h["aciklama"], *_cift(k, cek, tutar))
        elif h["personel_id"]:  # personel avansı / iadesi
            fis(h["tarih"], no, h["aciklama"], *_cift(k, "196", tutar) if tutar > 0 else _cift("196", k, -tutar))
        elif h["cari_id"]:  # tahsilat / ödeme: cariye yazılan TL tutar esas alınır
            t = cari_tl.get((no, h["cari_id"]), abs(tutar))
            fis(h["tarih"], no, h["aciklama"], *_cift(k, _cari_hesap(h["cari_tur"]), t if tutar > 0 else -t,
                                                       ca=h["cari_id"]))
        else:  # carisiz tahsilat / ödeme
            fis(h["tarih"], no, h["aciklama"], *_cift(k, "649", tutar) if tutar > 0 else _cift("659", k, -tutar))
    for no, rows in virman.items():
        cik = next((r for r in rows if r[2] < 0), None)
        gir = next((r for r in rows if r[2] > 0), None)
        if cik and gir:
            fis(cik[0]["tarih"], no, cik[0]["aciklama"], (gir[1], None, -cik[2], 0), (cik[1], None, 0, -cik[2]))

    # 5) Çek / senet: cari tarafı (giriş, ciro, karşılıksız, iade)
    for r in db.q("""SELECT h.*, c.tur cari_tur, cs.tip cek_tip, cs.tur cek_tur FROM cari_hareket h
                     JOIN cari c ON c.id = h.cari_id
                     JOIN cek_senet cs ON cs.id = TRY_CAST(SUBSTRING(h.belge_no, 4, 10) AS INT)
                     WHERE h.belge_no LIKE 'CS-%'"""):
        cek = ("121" if r["cek_tur"] == "Senet" else "101") if r["cek_tip"] == "Alınan" else \
            ("321" if r["cek_tur"] == "Senet" else "103")
        fis(r["tarih"], r["belge_no"], r["aciklama"],
            *_cift(_cari_hesap(r["cari_tur"]), cek, r["borc"] - r["alacak"], cb=r["cari_id"]))

    # 6) Cari açılış bakiyeleri
    for r in db.q("""SELECT h.*, c.tur cari_tur FROM cari_hareket h JOIN cari c ON c.id = h.cari_id
                     WHERE h.belge_no = 'DEVIR'"""):
        fis(r["tarih"], "DEVIR", "Cari açılış bakiyesi",
            *_cift(_cari_hesap(r["cari_tur"]), "500", r["borc"] - r["alacak"], cb=r["cari_id"]))

    # 7) Kur farkı: lehimize 646 + 391 (KDV), aleyhimize 656 + 191
    for r in db.q("SELECT k.*, c.tur cari_tur FROM kur_farki k JOIN cari c ON c.id = k.cari_id"):
        m, kdv, ch = r["tutar"], r["kdv"], _cari_hesap(r["cari_tur"])
        ad = f"Kur farkı: {r['fatura_no']} ({r['doviz']})"
        if m > 0:
            fis(r["tarih"], r["no"], ad, (ch, r["cari_id"], m, 0), ("646", None, 0, m - kdv), ("391", None, 0, kdv))
        else:
            fis(r["tarih"], r["no"], ad, ("656", None, -m - kdv, 0), ("191", None, kdv, 0), (ch, r["cari_id"], 0, -m))

    # 8) POS: tahsilat 108 / cari; aktarım 102 (net) + 653 (komisyon) / 108 (brüt). İptal edilen hiç işlenmez.
    for r in db.q("""SELECT h.*, c.tur cari_tur FROM pos_hareket h JOIN cari c ON c.id = h.cari_id
                     WHERE h.durum <> N'İptal'"""):
        fis(r["tarih"], r["no"], r["aciklama"], ("108", None, r["tutar"], 0),
            (_cari_hesap(r["cari_tur"]), r["cari_id"], 0, r["tutar"]))
    for r in db.q("""SELECT aktarim_no, MIN(aktarim_tarihi) tarih, SUM(tutar) brut, SUM(komisyon) kom FROM pos_hareket
                     WHERE durum = N'Hesaba Geçti' GROUP BY aktarim_no"""):
        fis(r["tarih"], r["aktarim_no"], "POS bakiyesi bankaya aktarıldı", ("102", None, r["brut"] - r["kom"], 0),
            ("653", None, r["kom"], 0), ("108", None, 0, r["brut"]))

    # 9) Dönem sonu kur değerlemesi: değerleme günü fark 646 / 656'ya, ertesi gün ters kayıt (gerçekleşen kur farkı
    # fatura kuru üzerinden hesaplandığı için değerleme kalıcı bırakılmaz)
    for r in db.q("""SELECT s.*, d.no, d.tarih, c.tur cari_tur FROM kur_degerleme_satir s
                     JOIN kur_degerleme d ON d.id = s.degerleme_id LEFT JOIN cari c ON c.id = s.cari_id"""):
        h = "102" if r["tur"] == "banka" else _cari_hesap(r["cari_tur"])
        t, ad = r["tutar"], f"Kur değerlemesi: {r['belge_no'] or 'banka'} {r['doviz_tutar']:,.2f} {r['doviz']}"
        ileri = (("646", None, 0, t), (h, r["cari_id"], t, 0)) if t > 0 else (("656", None, -t, 0), (h, r["cari_id"], 0, -t))
        fis(r["tarih"], r["no"], ad, *ileri)
        fis(r["tarih"] + timedelta(days=1), f"{r['no']}-T", f"{ad} (ters kayıt)", *[(hsp, cid, alacak, borc) for hsp, cid, borc, alacak in ileri])

    # 10) Masraf belgeleri
    for m in db.q("SELECT * FROM masraf"):
        karsi = ("100" if m["hesap_tip"] == "K" else "102", None) if m["hesap_tip"] else ("320", m["cari_id"])
        fis(m["tarih"], m["no"], f"{m['kategori']}: {m['aciklama'] or ''}".strip(": "),
            ("770", None, m["tutar"], 0), ("191", None, m["kdv"], 0), (karsi[0], karsi[1], 0, m["toplam"]))

    # 11) Ücret bordrosu tahakkuku: brüt + işveren payları 770 / net (kesinti hariç) 335, avans kesintisi 196,
    # diğer kesinti 369, GV + DV 360, primler 361
    for b in db.q("""SELECT b.no, b.tarih, b.ay, b.yil, SUM(s.brut + s.sgk_isveren + s.issizlik_isveren) gider,
                            SUM(s.net - s.kesinti) net, SUM(s.kesinti - s.avans) kesinti, SUM(s.avans) avans,
                            SUM(s.gelir_vergisi + s.damga) vergi,
                            SUM(s.sgk_isci + s.issizlik_isci + s.sgk_isveren + s.issizlik_isveren) sgk
                     FROM bordro b JOIN bordro_satir s ON s.bordro_id = b.id GROUP BY b.no, b.tarih, b.ay, b.yil"""):
        fis(b["tarih"], b["no"], f"{b['ay']:02d}/{b['yil']} ücret bordrosu tahakkuku", ("770", None, b["gider"], 0),
            ("335", None, 0, b["net"]), ("196", None, 0, b["avans"]), ("369", None, 0, b["kesinti"]),
            ("360", None, 0, b["vergi"]),
            ("361", None, 0, b["sgk"]))
    return out


def muhasebelestir():
    """Açık dönemlerin otomatik yevmiye maddelerini belgelerden yeniden kurar; kapalı dönemdeki maddeler donar.
    Belgeyi değiştiren, iptal eden her işlem bir sonraki muhasebeleştirmede yansır. Madde sayısını döner."""
    global _son_kurulum
    zaman = _son_degisiklik()
    if zaman is not None and zaman == _son_kurulum:  # son kurulumdan beri hiçbir tabloya yazılmadı
        return db.val("SELECT COUNT(*) FROM yevmiye WHERE kaynak = 'OTO'")
    with db.tx() as c:
        c.execute("SELECT TOP 0 1 FROM yevmiye WITH (TABLOCKX, HOLDLOCK)")  # eşzamanlı iki yeniden kurulum çakışmasın
        # donan dönem: kapalı ve fişleri kurulmuş; hiç kurulmadan kapanmış dönem (ör. güncellemeden önce) bir kez kurulur
        donuk = [(r.baslangic, r.bitis) for r in c.execute(
            """SELECT baslangic, bitis FROM donem d WHERE durum <> N'AÇIK' AND EXISTS (SELECT 1 FROM yevmiye y
               WHERE y.kaynak = 'OTO' AND y.tarih BETWEEN d.baslangic AND d.bitis)
               UNION ALL SELECT DATEFROMPARTS(yil, ay, 1), EOMONTH(DATEFROMPARTS(yil, ay, 1)) FROM edefter""").fetchall()]
        satirlar = [s for s in _oto_fisler() if not any(b <= s[0] <= e for b, e in donuk)]
        acik = "".join(" AND tarih NOT BETWEEN ? AND ?" for _ in donuk)
        aralik = [x for d in donuk for x in d]
        # yalnız değişen fişler yeniden yazılır: on binlerce maddede tümünü silip yazmak saniyeler sürüyor
        yeni, eski = defaultdict(Counter), defaultdict(Counter)
        for s in satirlar:
            yeni[s[1]][_madde(*s)] += 1
        for r in c.execute("SELECT tarih, fis_no, hesap_kod, cari_id, aciklama, borc, alacak FROM yevmiye "
                           "WHERE kaynak = 'OTO'" + acik, *aralik).fetchall():
            eski[r.fis_no][_madde(*r)] += 1
        degisen = [f for f in yeni.keys() | eski.keys() if yeni.get(f) != eski.get(f)]
        for i in range(0, len(degisen), 1000):  # SQL Server parametre sınırı 2100
            parca = degisen[i:i + 1000]
            c.execute(f"DELETE FROM yevmiye WHERE kaynak = 'OTO' AND fis_no IN ({','.join('?' * len(parca))})" + acik,
                      *parca, *aralik)
        degisen_k = set(degisen)
        yaz = [s for s in satirlar if s[1] in degisen_k]
        if yaz:
            cur = c.cursor()
            cur.fast_executemany = True
            cur.executemany("INSERT INTO yevmiye (tarih, fis_no, kaynak, hesap_kod, cari_id, aciklama, borc, alacak) "
                            "VALUES (?, ?, 'OTO', ?, ?, ?, ?, ?)", yaz)
    _son_kurulum = zaman  # kurulum sırasında yapılan bir yazma daha yeni zaman taşır; sonraki çağrı yeniden kurar
    return len(satirlar)


_son_kurulum = None


def _son_degisiklik():
    """Veritabanında yevmiye ve log dışındaki tablolara son yazma zamanı (SQL Server kullanım istatistiği; sunucu
    yeniden başlarsa ya da yetki yoksa None: o zaman her çağrıda yeniden kurulur)."""
    try:
        return db.val("""SELECT MAX(s.last_user_update) FROM sys.dm_db_index_usage_stats s
                         JOIN sys.tables t ON t.object_id = s.object_id
                         WHERE s.database_id = DB_ID() AND t.name NOT IN ('yevmiye', 'islem_log')""")
    except Exception:  # noqa: BLE001 — VIEW SERVER STATE yetkisi olmayan kullanıcı
        return None


def _madde(tarih, fis_no, hesap_kod, cari_id, aciklama, borc, alacak):
    """Karşılaştırma anahtarı: veritabanından gelen ve yeni hesaplanan madde aynı biçimde."""
    return (tarih.date() if isinstance(tarih, datetime) else tarih, hesap_kod, cari_id, aciklama or "",
            Decimal(borc or 0), Decimal(alacak or 0))


def mahsup_kaydet(tarih, satirlar, aciklama=""):
    """Elle mahsup fişi. satirlar: [{hesap_kod, aciklama, borc, alacak}]; fiş dengeli olmalı."""
    gerekli("Finans - Banka & Kasa", "yazma")
    rows = [s for s in satirlar if (s.get("hesap_kod") or "").strip()]
    if len(rows) < 2:
        raise ValueError("Mahsup fişi en az iki satır içermeli.")
    tb = ta = Decimal(0)
    hesaplar = {r["kod"] for r in db.q("SELECT kod FROM hesap WHERE aktif = 1")}
    for s in rows:
        s["hesap_kod"] = s["hesap_kod"].strip()
        s["borc"] = Decimal(str(s.get("borc") or 0)).quantize(KURUS)
        s["alacak"] = Decimal(str(s.get("alacak") or 0)).quantize(KURUS)
        if s["hesap_kod"] not in hesaplar:
            raise ValueError(f"{s['hesap_kod']} hesap planında tanımlı (ve aktif) değil.")
        if s["borc"] < 0 or s["alacak"] < 0 or bool(s["borc"]) == bool(s["alacak"]):
            raise ValueError(f"{s['hesap_kod']}: her satırda yalnızca borç ya da yalnızca alacak tutarı olmalı.")
        tb, ta = tb + s["borc"], ta + s["alacak"]
    if tb != ta:
        raise ValueError(f"Fiş dengesiz: borç {tb:,.2f} ≠ alacak {ta:,.2f}.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("MHS", "yevmiye", "fis_no", tarih.year, c)
        for s in rows:
            c.execute("INSERT INTO yevmiye (tarih, fis_no, kaynak, hesap_kod, aciklama, borc, alacak, kullanici_id) "
                      "VALUES (?, ?, 'MAN', ?, ?, ?, ?, ?)", tarih, no, s["hesap_kod"],
                      (s.get("aciklama") or aciklama or "Mahsup fişi")[:200], s["borc"], s["alacak"],
                      kullanici and kullanici["id"])
    log("Muhasebe", no, f"Mahsup fişi ({tb:,.2f})", "Kaydedildi")
    return no


def _degerleme_satirlari(c, tarih, kurlar):
    """Tarih itibarıyla açık dövizli fatura kalemleri ve dövizli banka bakiyeleri için değerleme satırları."""
    satirlar = []
    # fatura kalanı = toplam - karşı kalemi tarihe kadar oluşmuş eşleşmeler (sonraki ödemeler dahil edilmez)
    for f in c.execute("""SELECT f.no, f.tip, f.cari_id, f.doviz, f.kur, f.genel_toplam - ISNULL((
                              SELECT SUM(k.tutar) FROM kapama k WHERE k.cari_id = f.cari_id
                              AND (k.borc_no = f.no OR k.alacak_no = f.no)
                              AND (SELECT MIN(h.tarih) FROM cari_hareket h WHERE h.cari_id = k.cari_id
                                   AND h.belge_no = CASE WHEN k.borc_no = f.no THEN k.alacak_no ELSE k.borc_no END)
                                  <= ?), 0) kalan
                          FROM fatura f WHERE f.doviz IS NOT NULL AND f.doviz <> 'TRY' AND f.iade = 0
                          AND f.durum <> N'İptal' AND f.tarih <= ?""", tarih, tarih).fetchall():
        kur = kurlar.get(f.doviz)
        if not kur or f.kalan <= 0:
            continue
        dvz = (f.kalan / f.kur).quantize(KURUS, ROUND_HALF_UP)
        degerli = (dvz * kur).quantize(KURUS, ROUND_HALF_UP)
        fark = degerli - f.kalan  # alacak (S) artarsa lehimize, borç (A) artarsa aleyhimize
        if fark:
            satirlar.append({"tur": "cari", "belge_no": f.no, "cari_id": f.cari_id, "banka_id": None, "doviz": f.doviz,
                             "doviz_tutar": dvz, "eski_kur": f.kur, "kur": kur, "defter_tl": f.kalan,
                             "degerli_tl": degerli, "tutar": fark if f.tip == "S" else -fark})
    kur_t = kur_bulucu()
    for b in c.execute("SELECT id, doviz FROM banka_hesap WHERE doviz <> 'TRY'").fetchall():
        kur = kurlar.get(b.doviz)
        if not kur:
            continue
        # defter değeri muhasebedeki kuralla: cari tahsilat / ödemesi cariye yazılan TL, diğerleri hareket tarihi kuru
        bakiye = defter = Decimal(0)
        for h in c.execute("""SELECT h.giris - h.cikis net, h.tarih, h.belge_no, h.tl_tutar, (SELECT SUM(x.borc + x.alacak)
                                     FROM cari_hareket x WHERE x.belge_no = h.belge_no AND x.cari_id = h.cari_id) cari_tl
                              FROM finans_hareket h WHERE h.hesap_tip = 'B' AND h.hesap_id = ? AND h.tarih <= ?""",
                           b.id, tarih).fetchall():
            bakiye += h.net
            tl_ = h.tl_tutar if h.tl_tutar is not None else \
                h.cari_tl if h.cari_tl and (h.belge_no or "")[:4] in ("THS-", "ODM-") else \
                (abs(h.net) * (kur_t(b.doviz, h.tarih) or 1)).quantize(KURUS, ROUND_HALF_UP)
            defter += tl_ if h.net > 0 else -tl_
        degerli = (bakiye * kur).quantize(KURUS, ROUND_HALF_UP)
        if bakiye and degerli != defter:
            satirlar.append({"tur": "banka", "belge_no": None, "cari_id": None, "banka_id": b.id, "doviz": b.doviz,
                             "doviz_tutar": bakiye, "eski_kur": None, "kur": kur, "defter_tl": defter,
                             "degerli_tl": degerli, "tutar": degerli - defter})
    return satirlar


def kur_degerleme(tarih, kurlar, kaydet=True):
    """kurlar: {döviz: değerleme kuru}. kaydet=False önizleme satırlarını döner; kaydet=True (no, satırlar)."""
    gerekli("Finans - Banka & Kasa", "yazma")
    kurlar = {d: Decimal(str(k)) for d, k in kurlar.items() if k not in (None, "")}
    if not kurlar or any(k <= 0 for k in kurlar.values()):
        raise ValueError("Değerleme kurları sıfırdan büyük girilmeli.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        if c.execute("SELECT COUNT(*) FROM kur_degerleme WHERE tarih = ?", tarih).fetchone()[0]:
            raise ValueError(f"{tarih:%d.%m.%Y} için değerleme zaten yapılmış; önce onu silin.")
        satirlar = _degerleme_satirlari(c, tarih, kurlar)
        if not kaydet:
            return satirlar
        if not satirlar:
            raise ValueError("Değerlenecek açık dövizli kalem ya da kur farkı yok.")
        no = yeni_no("KDG", "kur_degerleme", "no", tarih.year, c)
        did = c.execute("INSERT INTO kur_degerleme (no, tarih, kurlar, kullanici_id) OUTPUT INSERTED.id VALUES (?,?,?,?)",
                        no, tarih, ", ".join(f"{d} {k:g}" for d, k in sorted(kurlar.items())),
                        kullanici and kullanici["id"]).fetchone()[0]
        for s in satirlar:
            c.execute("""INSERT INTO kur_degerleme_satir (degerleme_id, tur, belge_no, cari_id, banka_id, doviz,
                         doviz_tutar, eski_kur, kur, defter_tl, degerli_tl, tutar) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                      did, *[s[k] for k in ("tur", "belge_no", "cari_id", "banka_id", "doviz", "doviz_tutar", "eski_kur",
                                            "kur", "defter_tl", "degerli_tl", "tutar")])
    log("Muhasebe", no, f"Kur değerlemesi ({len(satirlar)} kalem, net {sum(s['tutar'] for s in satirlar):,.2f})",
        "Kaydedildi")
    return no, satirlar


def kur_degerleme_sil(no):
    gerekli("Finans - Banka & Kasa", "silme")
    with db.tx() as c:
        r = c.execute("SELECT tarih FROM kur_degerleme WHERE no = ?", no).fetchone()
        if not r:
            raise ValueError(f"{no} bulunamadı.")
        donem_kontrol(r.tarih, ileri_tarih=True, c=c)
        c.execute("DELETE FROM kur_degerleme WHERE no = ?", no)
    log("Muhasebe", no, "Kur değerlemesi silindi", "Silindi")
    return True


DEVIR_FISLERI = ("GTK", "KPN", "ACL")  # gelir tablosu kapanışı, bilanço kapanışı, açılış


def _devir_satirlari(c, sart, *p):
    """(hesap, cari) bazında sıfırdan farklı bakiyeler."""
    return [(r.hesap_kod, r.cari_id, r.b) for r in c.execute(
        f"""SELECT hesap_kod, cari_id, SUM(borc - alacak) b FROM yevmiye WHERE {sart}
            GROUP BY hesap_kod, cari_id HAVING SUM(borc - alacak) <> 0 ORDER BY hesap_kod, cari_id""", *p).fetchall()]


def donem_devri(yil):
    """Yıl sonu devri: 31.12'de gelir tablosu hesapları 690 üzerinden 590 / 591'e (GTK), bilanço hesapları kapanış
    fişiyle (KPN) kapanır; 01.01'de açılış fişi (ACL) açılır, dönem sonucu 570 / 580'e devreder. Cari kırılımı korunur.
    Ardından yılın dönemleri kapatılır, yeni yılın dönemi yoksa açılır."""
    gerekli("Sistem - Kullanıcı Yetkileri", "guncelleme")
    son, ilk = date(yil, 12, 31), date(yil + 1, 1, 1)
    if son >= date.today():
        raise ValueError(f"{yil} yılı henüz bitmedi; devir {ilk:%d.%m.%Y} ve sonrasında yapılır.")
    if db.val("SELECT COUNT(*) FROM yevmiye WHERE fis_no = ?", f"KPN-{yil}"):
        raise ValueError(f"{yil} yılının devri zaten yapılmış.")
    acik = db.q("SELECT id FROM donem WHERE baslangic <= ? AND bitis >= ? AND durum = N'AÇIK'", son, date(yil, 1, 1))
    donem_kontrol(son, c=None)  # kapanış fişi yılın son gününe yazılır: o gün açık dönemde olmalı
    if not db.one("SELECT id FROM donem WHERE ? BETWEEN baslangic AND bitis", ilk):
        donem_ekle(f"{yil + 1} Mali Yılı", ilk, date(yil + 1, 12, 31))
    donem_kontrol(ilk, ileri_tarih=True)
    muhasebelestir()
    uid = kullanici and kullanici["id"]
    with db.tx() as c:
        ins = lambda t, no, ad, h, cid, b: c.execute(  # noqa: E731
            "INSERT INTO yevmiye (tarih, fis_no, kaynak, hesap_kod, cari_id, aciklama, borc, alacak, kullanici_id) "
            "VALUES (?, ?, 'MAN', ?, ?, ?, ?, ?, ?)", t, no, h, cid, ad, max(b, 0), max(-b, 0), uid)
        gelir = _devir_satirlari(c, "tarih <= ? AND LEFT(hesap_kod, 1) IN ('6', '7')", son)
        net = sum(b for _, _, b in gelir)  # borç bakiyesi (gider fazlası) = zarar
        for h, cid, b in gelir:
            ins(son, f"GTK-{yil}", f"{yil} gelir tablosu hesaplarının kapanışı", h, cid, -b)
        if net:
            ins(son, f"GTK-{yil}", f"{yil} gelir tablosu hesaplarının kapanışı", "690", None, net)
            ins(son, f"GTK-{yil}", f"{yil} dönem sonucu", "690", None, -net)
            ins(son, f"GTK-{yil}", f"{yil} dönem sonucu", "591" if net > 0 else "590", None, net)
        bilanco_ = _devir_satirlari(c, "tarih <= ? AND LEFT(hesap_kod, 1) IN ('1', '2', '3', '4', '5')", son)
        for h, cid, b in bilanco_:
            ins(son, f"KPN-{yil}", f"{yil} kapanış fişi", h, cid, -b)
        for h, cid, b in bilanco_:
            h = {"590": "570", "591": "580"}.get(h, h)  # shortcut: dönem sonucu açılışta doğrudan geçmiş yıllara; kâr dağıtımı ayrı mahsupla
            ins(ilk, f"ACL-{yil + 1}", f"{yil + 1} açılış fişi", h, cid, b)
    for d in acik:
        donem_durum(d["id"], False)
    log("Muhasebe", f"KPN-{yil}", f"{yil} dönem devri ({len(bilanco_)} bakiye, dönem sonucu {-net:,.2f})", "Kaydedildi")
    return {"gelir": len(gelir), "bakiye": len(bilanco_), "sonuc": -net}


def mahsup_sil(no):
    gerekli("Finans - Banka & Kasa", "silme")
    if no.split("-")[0] in DEVIR_FISLERI:
        raise ValueError("Dönem devri fişleri tek tek silinemez.")
    with db.tx() as c:
        r = c.execute("SELECT TOP 1 tarih FROM yevmiye WHERE fis_no = ? AND kaynak = 'MAN'", no).fetchone()
        if not r:
            raise ValueError("Yalnızca elle girilen mahsup fişleri silinebilir; otomatik fişler belgeden gelir.")
        donem_kontrol(r.tarih, ileri_tarih=True, c=c)
        c.execute("DELETE FROM yevmiye WHERE fis_no = ? AND kaynak = 'MAN'", no)
    log("Muhasebe", no, "Mahsup fişi silindi", "Silindi")
    return True


def hesap_kaydet(kod, ad, aktif=True, yeni=True):
    gerekli("Finans - Banka & Kasa", "guncelleme")
    kod, ad = (kod or "").strip(), (ad or "").strip()
    if not re.fullmatch(r"\d{3}(\.[0-9A-Za-z]+)*", kod):
        raise ValueError("Hesap kodu 3 haneli ana hesap ya da alt hesap (ör. 770 veya 770.01) olmalı.")
    if not ad:
        raise ValueError("Hesap adı girilmeli.")
    if yeni and db.one("SELECT kod FROM hesap WHERE kod = ?", kod):
        raise ValueError(f"{kod} hesabı zaten var.")
    if "." in kod and not db.one("SELECT kod FROM hesap WHERE kod = ?", kod.rsplit(".", 1)[0]):
        raise ValueError(f"Üst hesap {kod.rsplit('.', 1)[0]} tanımlı değil.")
    if not aktif and kod in KULLANILAN_HESAPLAR:
        raise ValueError(f"{kod} otomatik fişlerde kullanılıyor; pasife alınamaz.")
    with db.tx() as c:
        if yeni:
            c.execute("INSERT INTO hesap (kod, ad, aktif) VALUES (?, ?, ?)", kod, ad, aktif)
        else:
            c.execute("UPDATE hesap SET ad = ?, aktif = ? WHERE kod = ?", ad, aktif, kod)
    log("Muhasebe", kod, f"Hesap {'tanımlandı' if yeni else 'güncellendi'}: {ad}"[:200], "Kaydedildi")
    return True


KULLANILAN_HESAPLAR = {"100", "101", "102", "103", "120", "121", "153", "191", "197", "320", "321", "391", "397",
                       "500", "600", "601", "610", "621", "646", "649", "653", "656", "659", "770", "108", "570",
                       "580", "590", "591", "690", "335", "360", "361", "369"}


def mizan(bas, bit):
    """Tarih aralığındaki maddelerden hesap bazında borç, alacak ve bakiye; alt hesaplar kendi satırında."""
    rows = db.q("""SELECT h.kod, h.ad, SUM(y.borc) borc, SUM(y.alacak) alacak FROM yevmiye y
                   JOIN hesap h ON h.kod = y.hesap_kod WHERE y.tarih BETWEEN ? AND ?
                   AND NOT ((y.fis_no LIKE 'GTK-%' OR y.fis_no LIKE 'KPN-%') AND y.tarih = ?)
                   GROUP BY h.kod, h.ad ORDER BY h.kod""", bas, bit, bit)
    for r in rows:
        fark = r["borc"] - r["alacak"]
        r["borc_bakiye"], r["alacak_bakiye"] = max(fark, 0), max(-fark, 0)
    return rows


def _bakiyeler(sart, *p):
    return {r["ana"]: r["b"] for r in db.q(f"""SELECT LEFT(hesap_kod, 3) ana, SUM(borc - alacak) b FROM yevmiye
                                               WHERE {sart} GROUP BY LEFT(hesap_kod, 3)""", *p)}


BILANCO_GRUP = {"1": "I. DÖNEN VARLIKLAR", "2": "II. DURAN VARLIKLAR", "3": "III. KISA VADELİ YABANCI KAYNAKLAR",
                "4": "IV. UZUN VADELİ YABANCI KAYNAKLAR", "5": "V. ÖZKAYNAKLAR"}


def bilanco(tarih):
    """Tarih itibarıyla bilanço. Gelir tablosu hesapları (6, 7) kapanış fişi beklemeden özkaynağa taşınır:
    yıl içindeki sonuç 590/591, önceki yılların sonucu 570/580 olarak gösterilir."""
    yil = date(tarih.year, 1, 1)
    kapanis_haric = " AND NOT ((fis_no LIKE 'GTK-%' OR fis_no LIKE 'KPN-%') AND tarih = ?)"  # raporun günündeki kapanış
    bak = _bakiyeler("tarih <= ?" + kapanis_haric, tarih, tarih)
    adlar = {r["kod"]: r["ad"] for r in db.q("SELECT kod, ad FROM hesap")}
    sonuc = lambda d: -sum(v for k, v in d.items() if k[0] in "67")  # kâr pozitif
    donem = sonuc(_bakiyeler("tarih BETWEEN ? AND ?" + kapanis_haric, yil, tarih, tarih))
    gecmis = sonuc(_bakiyeler("tarih < ?", yil))
    satirlar = []
    for k in sorted(bak):
        if k[0] in "12345" and bak[k]:
            tutar = bak[k] if k[0] in "12" else -bak[k]
            satirlar.append({"taraf": "AKTİF" if k[0] in "12" else "PASİF", "grup": BILANCO_GRUP[k[0]],
                             "kod": k, "ad": adlar.get(k, k), "tutar": tutar})
    for kod, tutar in (("570" if gecmis >= 0 else "580", gecmis), ("590" if donem >= 0 else "591", donem)):
        if tutar:
            satirlar.append({"taraf": "PASİF", "grup": BILANCO_GRUP["5"], "kod": kod, "ad": adlar[kod], "tutar": tutar})
    aktif = sum(r["tutar"] for r in satirlar if r["taraf"] == "AKTİF")
    pasif = sum(r["tutar"] for r in satirlar if r["taraf"] == "PASİF")
    return {"satirlar": satirlar, "aktif": aktif, "pasif": pasif, "donem_kari": donem}


GELIR_TABLOSU = [  # (kalem, hesap grupları, işaret: +1 gelir (alacak - borç), None ara toplam)
    ("A. BRÜT SATIŞLAR", ("60",), 1), ("B. SATIŞ İNDİRİMLERİ (-)", ("61",), 1), ("C. NET SATIŞLAR", None, None),
    ("D. SATIŞLARIN MALİYETİ (-)", ("62",), 1), ("BRÜT SATIŞ KÂRI / ZARARI", None, None),
    ("E. FAALİYET GİDERLERİ (-)", ("63", "76", "77"), 1), ("FAALİYET KÂRI / ZARARI", None, None),
    ("F. DİĞER FAALİYETLERDEN OLAĞAN GELİR VE KÂRLAR", ("64",), 1),
    ("G. DİĞER FAALİYETLERDEN OLAĞAN GİDER VE ZARARLAR (-)", ("65",), 1),
    ("H. FİNANSMAN GİDERLERİ (-)", ("66", "78"), 1), ("OLAĞAN KÂR / ZARAR", None, None),
    ("I. OLAĞANDIŞI GELİR VE KÂRLAR", ("67",), 1), ("J. OLAĞANDIŞI GİDER VE ZARARLAR (-)", ("68",), 1),
    ("DÖNEM KÂRI / ZARARI", None, None)]


def gelir_tablosu(bas, bit):
    """Tarih aralığının gelir tablosu; gider kalemleri negatif, ara toplamlar kümülatif."""
    iki = {}
    for k, v in _bakiyeler("tarih BETWEEN ? AND ? AND LEFT(hesap_kod, 1) IN ('6', '7') AND fis_no NOT LIKE 'GTK-%'",
                           bas, bit).items():
        iki[k[:2]] = iki.get(k[:2], 0) + v
    out, toplam = [], Decimal(0)
    for kalem, gruplar, _ in GELIR_TABLOSU:
        if gruplar is None:
            out.append({"kalem": kalem, "tutar": toplam, "ara": True})
        else:
            tutar = -sum(iki.get(g, 0) for g in gruplar)
            toplam += tutar
            out.append({"kalem": kalem, "tutar": tutar, "ara": False})
    return out


# --- Pivot rapor ----------------------------------------------------------------
# Kullanıcı SQL yazmaz: kaynak, alan ve değerler bu beyaz listeden seçilir (SQL enjeksiyonu yok).
_AY = "FORMAT({t}, 'yyyy-MM')"
_FATURA_NET = "(CASE WHEN f.iade = 1 THEN -1 ELSE 1 END) * fs.miktar * fs.birim_fiyat * (1 - fs.isk / 100.0)"
_FATURA_MAL = ("(CASE WHEN f.iade = 1 THEN -1 ELSE 1 END) * fs.miktar * fs.katsayi * "
               "ISNULL(vm.maliyet, s.birim_maliyet)")
_FATURA_KAYNAK = """FROM fatura_satir fs JOIN fatura f ON f.id = fs.fatura_id JOIN stok s ON s.id = fs.stok_id
                    JOIN cari c ON c.id = f.cari_id LEFT JOIN cari_grup g ON g.id = c.grup_id
                    JOIN depo d ON d.id = f.depo_id LEFT JOIN v_satir_maliyet vm ON vm.fatura_satir_id = fs.id
                    WHERE f.tip = '{tip}' AND f.durum <> N'İptal'"""
_FATURA_ALAN = {"ay": ("Ay", _AY.format(t="f.tarih")), "yil": ("Yıl", "YEAR(f.tarih)"),
                "cari": ("Cari", "c.kod + ' - ' + c.unvan"), "grup": ("Cari Grubu", "ISNULL(g.ad, N'(grupsuz)')"),
                "sehir": ("Şehir", "ISNULL(c.sehir, '-')"), "stok": ("Stok", "s.kod + ' - ' + s.ad"),
                "kategori": ("Kategori", "ISNULL(s.kategori, '-')"), "depo": ("Depo", "d.ad"),
                "tur": ("Fatura Türü", "CASE WHEN f.iade = 1 THEN N'İade' ELSE ISNULL(f.fatura_turu, N'Alış') END"),
                "doviz": ("Döviz", "ISNULL(f.doviz, 'TRY')")}
PIVOT_KAYNAKLARI = {
    "satis": ("Satışlar (fatura satırları)", "f.tarih", _FATURA_KAYNAK.format(tip="S"), _FATURA_ALAN, {
        "net": ("Net Satış (₺)", f"SUM({_FATURA_NET})", "tl"), "maliyet": ("Satış Maliyeti (₺)", f"SUM({_FATURA_MAL})", "tl"),
        "kar": ("Brüt Kâr (₺)", f"SUM({_FATURA_NET} - {_FATURA_MAL})", "tl"),
        "miktar": ("Miktar (ana birim)", "SUM((CASE WHEN f.iade = 1 THEN -1 ELSE 1 END) * fs.miktar * fs.katsayi)", "n"),
        "adet": ("Fatura Adedi", "COUNT(DISTINCT f.id)", "n")}),
    "alis": ("Alışlar (fatura satırları)", "f.tarih", _FATURA_KAYNAK.format(tip="A"), _FATURA_ALAN, {
        "net": ("Net Alış (₺)", f"SUM({_FATURA_NET})", "tl"),
        "miktar": ("Miktar (ana birim)", "SUM((CASE WHEN f.iade = 1 THEN -1 ELSE 1 END) * fs.miktar * fs.katsayi)", "n"),
        "adet": ("Fatura Adedi", "COUNT(DISTINCT f.id)", "n")}),
    "stok": ("Stok hareketleri", "h.tarih",
             """FROM stok_hareket h JOIN stok s ON s.id = h.stok_id JOIN depo d ON d.id = h.depo_id WHERE 1 = 1""",
             {"ay": ("Ay", _AY.format(t="h.tarih")), "stok": ("Stok", "s.kod + ' - ' + s.ad"),
              "kategori": ("Kategori", "ISNULL(s.kategori, '-')"), "depo": ("Depo", "d.ad"),
              "belge": ("Belge Türü", "CASE WHEN h.belge_no = 'DEVIR' THEN 'DEVIR' ELSE LEFT(h.belge_no, 3) END")},
             {"giris": ("Giriş Miktarı", "SUM(h.giris)", "n"), "cikis": ("Çıkış Miktarı", "SUM(h.cikis)", "n"),
              "net": ("Net Miktar", "SUM(h.giris - h.cikis)", "n"),
              "deger": ("Net Değer (₺, maliyetle)", "SUM((h.giris - h.cikis) * ISNULL(h.maliyet, s.birim_maliyet))", "tl")}),
    "cari": ("Cari hareketleri", "h.tarih",
             """FROM cari_hareket h JOIN cari c ON c.id = h.cari_id LEFT JOIN cari_grup g ON g.id = c.grup_id WHERE 1 = 1""",
             {"ay": ("Ay", _AY.format(t="h.tarih")), "cari": ("Cari", "c.kod + ' - ' + c.unvan"),
              "cari_tur": ("Cari Türü", "c.tur"), "grup": ("Cari Grubu", "ISNULL(g.ad, N'(grupsuz)')"),
              "belge": ("Belge Türü", "CASE WHEN h.belge_no = 'DEVIR' THEN 'DEVIR' ELSE LEFT(h.belge_no, 3) END")},
             {"borc": ("Borç (₺)", "SUM(h.borc)", "tl"), "alacak": ("Alacak (₺)", "SUM(h.alacak)", "tl"),
              "net": ("Bakiye Değişimi (₺)", "SUM(h.borc - h.alacak)", "tl")}),
    "masraf": ("Masraflar", "m.tarih", """FROM masraf m LEFT JOIN departman dp ON dp.id = m.departman_id WHERE 1 = 1""",
               {"ay": ("Ay", _AY.format(t="m.tarih")), "kategori": ("Kategori", "m.kategori"),
                "departman": ("Departman", "ISNULL(dp.ad, '-')"),
                "odeme": ("Ödeme", "CASE WHEN m.hesap_tip IS NULL THEN N'Veresiye' WHEN m.hesap_tip = 'K' THEN 'Kasa' "
                                   "ELSE 'Banka' END")},
               {"tutar": ("Tutar (KDV hariç, ₺)", "SUM(m.tutar)", "tl"), "kdv": ("KDV (₺)", "SUM(m.kdv)", "tl"),
                "toplam": ("Toplam (₺)", "SUM(m.toplam)", "tl"), "adet": ("Belge Adedi", "COUNT(*)", "n")}),
    "yevmiye": ("Yevmiye (muhasebe)", "y.tarih", """FROM yevmiye y JOIN hesap hs ON hs.kod = y.hesap_kod WHERE 1 = 1""",
                {"ay": ("Ay", _AY.format(t="y.tarih")), "hesap": ("Hesap", "hs.kod + ' - ' + hs.ad"),
                 "ana": ("Ana Hesap", "LEFT(y.hesap_kod, 3)"), "grup": ("Hesap Grubu", "LEFT(y.hesap_kod, 1)"),
                 "kaynak": ("Fiş Kaynağı", "CASE WHEN y.kaynak = 'OTO' THEN N'Otomatik' ELSE N'Elle' END")},
                {"borc": ("Borç (₺)", "SUM(y.borc)", "tl"), "alacak": ("Alacak (₺)", "SUM(y.alacak)", "tl"),
                 "bakiye": ("Bakiye (B - A, ₺)", "SUM(y.borc - y.alacak)", "tl")}),
}
PIVOT_SUTUN_SINIRI = 60


def pivot(kaynak, satir, deger, bas, bit, sutun=None):
    """Seçilen alan(lar)a göre toplanmış tablo. ({"kolonlar": [(başlık, anahtar, tür)], "satirlar": [dict]}) döner;
    sütun alanı verilirse her değeri ayrı kolon olur, son kolon ve son satır toplamdır."""
    gerekli("Raporlar - Mali Analizler", "okuma")
    if kaynak not in PIVOT_KAYNAKLARI:
        raise ValueError("Geçersiz rapor kaynağı.")
    ad, tarih, from_, alanlar, degerler = PIVOT_KAYNAKLARI[kaynak]
    if satir not in alanlar or deger not in degerler or (sutun and (sutun not in alanlar or sutun == satir)):
        raise ValueError("Satır, sütun ve değer bu kaynağın alanlarından seçilmeli; satır ve sütun farklı olmalı.")
    if bit < bas:
        raise ValueError("Bitiş tarihi başlangıçtan önce olamaz.")
    if kaynak == "yevmiye":
        muhasebelestir()
    d_ad, d_ifade, d_tur = degerler[deger]
    sx = alanlar[sutun][1] if sutun else "''"
    rows = db.q(f"""SELECT {alanlar[satir][1]} r, {sx} c, {d_ifade} v {from_} AND {tarih} BETWEEN ? AND ?
                    GROUP BY {alanlar[satir][1]}{', ' + sx if sutun else ''}""", bas, bit)
    agg_toplam = d_ifade.startswith("SUM")  # COUNT(DISTINCT) toplanamaz: toplam satırı / kolonu kaynaktan hesaplanır
    toplam = lambda grup: db.q(f"SELECT {grup + ' g, ' if grup else ''}{d_ifade} v {from_} AND {tarih} BETWEEN ? AND ?"  # noqa: E731
                               f"{' GROUP BY ' + grup if grup else ''}", bas, bit)
    kolonlar_ = sorted({r["c"] for r in rows}, key=lambda x: (x is None, str(x)))
    if len(kolonlar_) > PIVOT_SUTUN_SINIRI:
        raise ValueError(f"Sütun alanında {len(kolonlar_)} farklı değer var (en çok {PIVOT_SUTUN_SINIRI}); "
                         "daha az değerli bir sütun alanı seçin ya da tarih aralığını daraltın.")
    tablo = {}
    for r in rows:
        tablo.setdefault(r["r"], {})[r["c"]] = r["v"] or 0
    satir_t = {x["g"]: x["v"] for x in toplam(alanlar[satir][1])} if not agg_toplam else None
    sutun_t = {x["g"]: x["v"] for x in toplam(sx)} if sutun and not agg_toplam else None
    genel = toplam("")[0]["v"] or 0
    anahtar = {c: f"k{i}" for i, c in enumerate(kolonlar_)}
    out = []
    for r in sorted(tablo, key=lambda x: (x is None, str(x))):
        satir_ = {"satir": "(boş)" if r is None else str(r)}
        for c in kolonlar_:
            satir_[anahtar[c]] = tablo[r].get(c, 0)
        satir_["toplam"] = sum(tablo[r].values()) if agg_toplam else satir_t[r]
        out.append(satir_)
    if sutun:
        alt = {"satir": "TOPLAM"}
        for c in kolonlar_:
            alt[anahtar[c]] = sum(tablo[r].get(c, 0) for r in tablo) if agg_toplam else sutun_t.get(c, 0)
        alt["toplam"] = genel
        out.append(alt)
        kolonlar = [(alanlar[satir][0], "satir", "t")] + [("(boş)" if c is None else str(c), anahtar[c], d_tur)
                                                         for c in kolonlar_] + [("Toplam", "toplam", d_tur)]
    else:
        out.append({"satir": "TOPLAM", "toplam": genel})
        kolonlar = [(alanlar[satir][0], "satir", "t"), (d_ad, "toplam", d_tur)]
    return {"kolonlar": kolonlar, "satirlar": out, "baslik": f"{ad}: {d_ad} — {alanlar[satir][0]}"
            + (f" × {alanlar[sutun][0]}" if sutun else "") + f" ({bas:%d.%m.%Y} - {bit:%d.%m.%Y})"}


def ozel_rapor_kaydet(ad, tanim, paylasimli=False):
    """Pivot tasarımını kullanıcının adıyla kaydeder (aynı adla ikinci kayıt üzerine yazar)."""
    gerekli("Raporlar - Mali Analizler", "okuma")
    ad = (ad or "").strip()[:100]
    if not ad:
        raise ValueError("Rapor adı girilmeli.")
    k = PIVOT_KAYNAKLARI.get(tanim.get("kaynak"))
    if not k or tanim.get("satir") not in k[3] or tanim.get("deger") not in k[4]:
        raise ValueError("Kaydedilecek tasarım geçersiz.")
    metin = json.dumps({x: tanim.get(x) for x in ("kaynak", "satir", "sutun", "deger", "donem")}, ensure_ascii=False)
    with db.tx() as c:
        if not c.execute("UPDATE ozel_rapor SET tanim = ?, paylasimli = ? WHERE kullanici_id = ? AND ad = ?",
                         metin, paylasimli, kullanici["id"], ad).rowcount:
            c.execute("INSERT INTO ozel_rapor (kullanici_id, ad, tanim, paylasimli) VALUES (?, ?, ?, ?)",
                      kullanici["id"], ad, metin, paylasimli)
    log("Raporlar", ad, "Özel rapor kaydedildi", "Kaydedildi")
    return True


def ozel_raporlar():
    """Kullanıcının kendi raporları ve başkalarının paylaştıkları."""
    rows = db.q("""SELECT r.*, k.ad_soyad sahip FROM ozel_rapor r JOIN kullanici k ON k.id = r.kullanici_id
                   WHERE r.kullanici_id = ? OR r.paylasimli = 1 ORDER BY r.ad""", kullanici["id"])
    for r in rows:
        r["tanim_"] = json.loads(r["tanim"])
        k = PIVOT_KAYNAKLARI.get(r["tanim_"]["kaynak"])
        r["kaynak_ad"] = k[0] if k else "?"
        r["paylasim"] = "Paylaşımlı" if r["paylasimli"] else "Yalnız ben"
    return rows


def ozel_rapor_sil(rapor_id):
    with db.tx() as c:
        if not c.execute("DELETE FROM ozel_rapor WHERE id = ? AND kullanici_id = ?", rapor_id, kullanici["id"]).rowcount:
            raise ValueError("Yalnız kendi kaydettiğiniz rapor silinebilir.")
    return True


# --- e-Dönüşüm (e-Fatura / e-Arşiv / e-İrsaliye) --------------------------------
FATURA_EKRAN = "Satış & Fatura - Fatura Girişi"


def _il_ilce(adres, sehir=None, ilce_=None):
    """'... Şişli / İstanbul' → ('Şişli', 'İstanbul'); ilçe / il verilmemişse adresin sonundan okunur."""
    parca = [p.strip() for p in re.split(r"[/,]", adres or "") if p.strip()]
    il = sehir or (parca[-1] if len(parca) > 1 else "")
    ilce = ilce_ or (parca[-2].split()[-1] if len(parca) > 1 else il)
    return ilce or il, il


def _vkn(no, kim, bos=None):
    no = re.sub(r"\s", "", no or "") or bos
    if not no or not re.fullmatch(r"\d{10}|[1-9]\d{10}", no):
        raise ValueError(f"{kim} vergi numarası 10 haneli VKN ya da 11 haneli TCKN olmalı.")
    return no


def _satici():
    s = db.one("SELECT * FROM sirket")
    if not s or not s["unvan"] or not s["vergi_dairesi"] or not s["adres"]:
        raise ValueError("Şirket unvanı, vergi dairesi ve adresi girilmeli (Dosya → Şirket Tanımları).")
    ilce, il = _il_ilce(s["adres"], s.get("sehir"), s.get("ilce"))
    if not il:
        raise ValueError("Şirket kartında il ve ilçe girilmeli (ya da adres '... İlçe / İl' biçiminde bitmeli).")
    return {**s, "vergi_no": _vkn(s["vergi_no"], "Şirket"), "ilce": ilce, "sehir": il}


def _alici(cari, bos_vkn=None):
    ilce, il = _il_ilce(cari["adres"], cari["sehir"], cari.get("ilce"))
    return {**cari, "vergi_no": _vkn(cari["vergi_no"], cari["unvan"], bos_vkn), "ilce": ilce, "sehir": il or "-"}


def _seri(anahtar):
    s = (param(anahtar) or "").upper()
    if not re.fullmatch(r"[A-Z0-9]{3}", s):
        raise ValueError(f"'{_PARAM[anahtar][1]}' 3 karakter (A-Z, 0-9) olmalı (Sistem → E-Dönüşüm Ayarları).")
    return s


def _ebelge_gonder(kaynak, no, tur, senaryo, seri, tarih, xml_fn):
    """Numarayı ve ETTN'yi ayırır (hata olsa da korunur), XML'i üretir, entegratöre verir.
    'Hata'daki belge aynı numara ve ETTN ile yeniden gönderilir."""
    if not param("e_aktif"):
        raise ValueError("e-Dönüşüm kapalı (Sistem → E-Dönüşüm Ayarları).")
    with db.tx() as c:
        e = c.execute("SELECT * FROM ebelge WITH (UPDLOCK, HOLDLOCK) WHERE kaynak = ? AND belge_no = ?",
                      kaynak, no).fetchone()
        if e and e.durum != "Hata":
            raise ValueError(f"{no} zaten {e.tur} olarak gönderildi ({e.gib_no}, {e.durum}).")
        if e:
            eid, gib_no, ettn = e.id, e.gib_no, str(e.ettn).lower()
        else:
            on = f"{seri}{tarih.year}"
            son = c.execute("SELECT MAX(gib_no) FROM ebelge WITH (UPDLOCK, HOLDLOCK) WHERE gib_no LIKE ?",
                            on + "%").fetchone()[0]
            gib_no, ettn = f"{on}{int(son[7:]) + 1 if son else 1:09d}", str(uuid.uuid4())
        xml = xml_fn({"gib_no": gib_no, "ettn": ettn, "senaryo": senaryo, "tarih": tarih, "saat": datetime.now()})
        if e:
            c.execute("UPDATE ebelge SET xml = ?, senaryo = ? WHERE id = ?", xml, senaryo, eid)
        else:
            eid = c.execute("INSERT INTO ebelge (kaynak, belge_no, tur, senaryo, ettn, gib_no, durum, xml, yanit, "
                            "kullanici_id) OUTPUT INSERTED.id VALUES (?, ?, ?, ?, ?, ?, N'Hata', ?, N'Gönderilmedi', ?)",
                            kaynak, no, tur, senaryo, ettn, gib_no, xml, kullanici and kullanici["id"]).fetchone()[0]
    try:
        yanit = eb.DosyaEntegrator(param("e_klasor")).gonder(tur, gib_no, xml)
    except OSError as ex:
        db.save("ebelge", {"yanit": f"Gönderilemedi: {ex}"[:400]}, eid)
        log("e-Dönüşüm", gib_no, f"{tur} gönderilemedi: {no}", "Hata")
        raise ValueError(f"{tur} gönderilemedi: {ex}\nNumara ({gib_no}) ayrıldı; e-Belge listesinden yeniden gönderin.")
    durum = "Yanıt Bekliyor" if senaryo == "TICARIFATURA" else "Gönderildi"
    db.save("ebelge", {"durum": durum, "gonderim": datetime.now(), "yanit": yanit[:400]}, eid)
    log("e-Dönüşüm", gib_no, f"{tur} gönderildi: {no}", durum)
    return gib_no


def efatura_gonder(no):
    """Kesinleşmiş satış faturasını alıcının e-Fatura etiketi varsa e-Fatura, yoksa e-Arşiv olarak gönderir."""
    gerekli(FATURA_EKRAN, "yazma")
    f = db.one("SELECT * FROM fatura WHERE no = ?", no)
    if not f:
        raise ValueError("Fatura bulunamadı.")
    if f["tip"] != "S" or f["iade"]:
        raise ValueError("Yalnızca satış faturası e-belge olarak gönderilebilir.")
    if f["durum"] != "Kesinleşti":
        raise ValueError("Önce faturayı kesinleştirin; e-belge kesinleşmiş faturadan oluşturulur.")
    if f["fatura_turu"] == IHRACAT:
        raise ValueError("İhracat e-Faturası (gümrük ve teslim bilgileri) henüz desteklenmiyor.")
    cari = db.one("SELECT * FROM cari WHERE id = ?", f["cari_id"])
    efatura = bool((cari["e_fatura_etiket"] or "").strip())
    tur = "e-Fatura" if efatura else "e-Arşiv"
    senaryo = ("TICARIFATURA" if param("e_ticari") else "TEMELFATURA") if efatura else "EARSIVFATURA"
    satici, alici = _satici(), _alici(cari, None if efatura else "11111111111")  # nihai tüketici
    para = f["doviz"] or "TRY"
    satirlar, oranlar = [], {}
    for x in db.q("""SELECT x.*, s.kod, s.ad, ISNULL(x.birim, s.birim) birim FROM fatura_satir x JOIN stok s ON s.id = x.stok_id
                     WHERE x.fatura_id = ? ORDER BY x.sira""", f["id"]):
        fiyat = x["doviz_fiyat"] if para != "TRY" else x["birim_fiyat"]
        brut, isk, kdv, net = satir_hesapla({**x, "birim_fiyat": fiyat})
        satirlar.append({**x, "sira": len(satirlar) + 1, "fiyat": fiyat, "brut": brut, "isk": isk,
                         "isk_oran": x["isk"], "net": net, "kdv": kdv})
        m, k = oranlar.get(x["kdv_oran"], (0, 0))
        oranlar[x["kdv_oran"]] = (m + net, k + kdv)
    t = {"brut": sum(s["brut"] for s in satirlar), "iskonto": sum(s["isk"] for s in satirlar),
         "net": sum(s["net"] for s in satirlar), "kdv": sum(s["kdv"] for s in satirlar), "kdv_oranlar": oranlar}
    t["genel"] = t["net"] + t["kdv"]
    if (t["genel"] != f["doviz_toplam"]) if para != "TRY" else (t["genel"], t["kdv"]) != (f["genel_toplam"], f["kdv"]):
        raise ValueError(f"{no} toplamı satırlarla tutmuyor; e-belge oluşturulamadı.")
    notlar = [n for n in (f["aciklama"], f["odeme_sarti"] and f"Ödeme şartı: {f['odeme_sarti']}",
                          para != "TRY" and f"TL karşılığı: {f['genel_toplam']:,.2f} TL (kur {f['kur']:.4f})",
                          f"Belge no: {no}") if n]
    return _ebelge_gonder("fatura", no, tur, senaryo, _seri("e_seri_fatura" if efatura else "e_seri_arsiv"),
                          f["tarih"], lambda m: eb.fatura_xml(
                              {**m, "para": para, "kur": f["kur"], "vade": f["vade"], "notlar": notlar},
                              satici, alici, satirlar, t))


def eirsaliye_gonder(no, plaka, sofor, sofor_tckn):
    """Satış irsaliyesini e-İrsaliye olarak gönderir; alıcının e-İrsaliye etiketi olmalı."""
    i = db.one("SELECT * FROM irsaliye WHERE no = ?", no)
    if not i:
        raise ValueError("İrsaliye bulunamadı.")
    gerekli(_ekran("irsaliye", i["tip"]), "yazma")
    if i["tip"] != "S":
        raise ValueError("Yalnızca satış irsaliyesi e-İrsaliye olarak gönderilir.")
    cari = db.one("SELECT * FROM cari WHERE id = ?", i["cari_id"])
    if not (cari["e_irsaliye_etiket"] or "").strip():
        raise ValueError(f"{cari['unvan']} e-İrsaliye mükellefi değil (cari kartta e-İrsaliye posta kutusu yok); "
                         "kağıt irsaliye kullanılır.")
    plaka = re.sub(r"\s", "", plaka or "").upper()
    if not re.fullmatch(r"\d{2}[A-Z]{1,3}\d{2,4}", plaka):
        raise ValueError("Araç plakası geçerli değil (ör. 34ABC123).")
    ad, _, soyad = (sofor or "").strip().rpartition(" ")
    if not ad or not soyad:
        raise ValueError("Şoförün adı ve soyadı girilmeli.")
    tckn = _vkn(sofor_tckn, "Şoför")
    if len(tckn) != 11:
        raise ValueError("Şoför için 11 haneli TCKN girilmeli.")
    satici, alici = _satici(), _alici(cari)
    satirlar = [{**x, "sira": n} for n, x in enumerate(db.q(
        """SELECT x.miktar, s.kod, s.ad, ISNULL(x.birim, s.birim) birim FROM irsaliye_satir x JOIN stok s ON s.id = x.stok_id
           WHERE x.irsaliye_id = ? ORDER BY x.sira""", i["id"]), 1)]
    simdi = datetime.now()
    sevk = {"plaka": plaka, "sofor_ad": ad, "sofor_soyad": soyad, "sofor_tckn": tckn, "tarih": i["tarih"], "saat": simdi}
    return _ebelge_gonder("irsaliye", no, "e-İrsaliye", "TEMELIRSALIYE", _seri("e_seri_irsaliye"), i["tarih"],
                          lambda m: eb.irsaliye_xml({**m, "notlar": [f"Belge no: {no}"]}, satici, alici, satirlar, sevk))


def ebelge_yeniden_gonder(ebelge_id):
    e = db.one("SELECT kaynak, belge_no, durum, yanit FROM ebelge WHERE id = ?", ebelge_id)
    if not e or e["durum"] != "Hata":
        raise ValueError("Yalnızca gönderilemeyen (Hata) e-belge yeniden gönderilir.")
    if e["kaynak"] == "fatura":
        return efatura_gonder(e["belge_no"])
    raise ValueError("e-İrsaliye sevk bilgileriyle yeniden gönderilmeli: irsaliye listesinden 'e-İrsaliye Gönder'.")


def ebelge_yanit(ebelge_id, kabul, aciklama=""):
    """Ticari faturaya alıcının yanıtı (entegratör portalından bakılıp işlenir). Reddedilen fatura iptal edilebilir."""
    gerekli(FATURA_EKRAN, "guncelleme")
    e = db.one("SELECT * FROM ebelge WHERE id = ?", ebelge_id)
    if not e or e["durum"] != "Yanıt Bekliyor":
        raise ValueError("Yalnızca yanıt bekleyen ticari e-Fatura için yanıt işlenir.")
    if not kabul and not (aciklama or "").strip():
        raise ValueError("Red nedeni yazılmalı.")
    durum = "Kabul Edildi" if kabul else "Reddedildi"
    db.save("ebelge", {"durum": durum, "yanit_tarihi": datetime.now(),
                       "yanit": (aciklama or "").strip()[:400] or durum}, ebelge_id)
    log("e-Dönüşüm", e["gib_no"], f"Alıcı yanıtı: {durum} ({e['belge_no']})", durum)
    return True


# --- Stok -------------------------------------------------------------------
def depo_transfer(stok_id, kaynak, hedef, miktar, tarih, lot=None):
    gerekli("Stok & Depo - Depo Transfer", "yazma")
    miktar = Decimal(str(miktar))
    if miktar <= 0 or kaynak == hedef:
        raise ValueError("Geçerli miktar ve iki farklı depo seçin.")
    depo_kontrol(kaynak)  # çıkış deposu yetkisi yeter: kendi deposundan başka depoya sevk edebilir
    lot = lot_no(stok_id, lot)
    mevcut = db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM stok_hareket WHERE stok_id = ? AND depo_id = ? "
                    "AND (? IS NULL OR lot = ?)", stok_id, kaynak, lot, lot)
    if mevcut < miktar:
        raise ValueError(f"Kaynak depoda yeterli stok yok (mevcut: {mevcut:g}).")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("TRF", "stok_hareket", "belge_no", tarih.year, c)
        for depo, g, ck in ((kaynak, 0, miktar), (hedef, miktar, 0)):
            c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, cikis, lot) "
                      "VALUES (?,?,?,?,?,?,?,?)", stok_id, depo, tarih, no, "Depolar Arası Sevk", g, ck, lot)
        _lot_kontrol(c, no)
        _maliyet_yenile(c, [stok_id])
    log("Stok & Depo", no, "Depo Transferi", "Onaylandı")
    return no


FIRE_TUR = {"Fire": ("FIR", "659"), "Sarf": ("SRF", "770")}  # tür: (belge öneki, gider hesabı)


def fire_fisi(tur, stok_id, depo_id, miktar, tarih, aciklama, lot=None):
    """Fire (bozulan, kırılan) ya da sarf (işletme içi kullanım) çıkışı: stoktan düşer, muhasebede gidere yazılır."""
    gerekli("Stok & Depo - Stok Kartları", "guncelleme")
    if tur not in FIRE_TUR:
        raise ValueError("Fiş türü Fire ya da Sarf olmalı.")
    miktar = Decimal(str(miktar or 0))
    if miktar <= 0:
        raise ValueError("Miktar sıfırdan büyük olmalı.")
    if not (aciklama or "").strip():
        raise ValueError(f"{tur} nedeni / açıklaması yazılmalı.")
    depo_kontrol(depo_id)
    s = db.one("SELECT kod, birim_maliyet FROM stok WHERE id = ?", stok_id)
    if not s:
        raise ValueError("Stok seçilmeli.")
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no(FIRE_TUR[tur][0], "stok_hareket", "belge_no", tarih.year, c)
        c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, cikis, birim_fiyat, lot) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", stok_id, depo_id, tarih, no,
                  f"{tur}: {aciklama.strip()}"[:200], miktar, s["birim_maliyet"], lot_no(stok_id, lot))
        _stok_kontrol(c, no)
        _maliyet_yenile(c, [stok_id])
    log("Stok & Depo", no, f"{tur} fişi: {s['kod']} × {miktar:g}", "Kaydedildi")
    return no


def sayim_fisi(stok_id, depo_id, sayilan, tarih, lot=None):
    """Sayılan miktar ile sistem miktarı arasındaki farkı fark fişi olarak işler (lot takipli stokta lot bazında)."""
    gerekli("Stok & Depo - Stok Kartları", "guncelleme")
    depo_kontrol(depo_id)
    lot = lot_no(stok_id, lot)
    mevcut = db.val("SELECT ISNULL(SUM(giris - cikis), 0) FROM stok_hareket WHERE stok_id = ? AND depo_id = ? "
                    "AND (? IS NULL OR lot = ?)", stok_id, depo_id, lot, lot)
    if Decimal(str(sayilan)) < 0:
        raise ValueError("Sayılan miktar negatif olamaz.")
    fark = Decimal(str(sayilan)) - mevcut
    if fark == 0:
        return None
    with db.tx() as c:
        donem_kontrol(tarih, c=c)
        no = yeni_no("SAY", "stok_hareket", "belge_no", tarih.year, c)
        c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, cikis, lot) "
                  "VALUES (?,?,?,?,?,?,?,?)", stok_id, depo_id, tarih, no, "Sayım Fark Fişi", max(fark, 0), max(-fark, 0),
                  lot)
        _lot_kontrol(c, no)
        _maliyet_yenile(c, [stok_id])
    log("Stok & Depo", no, "Sayım Fark Fişi", "Onaylandı")
    return no


def kart_sil(tablo, id, hareket_sql, ekran):
    gerekli(ekran, "silme")
    if db.val(hareket_sql, id):
        raise ValueError("Hareketi olan kart silinemez; pasife alın.")
    with db.tx() as c:
        c.execute(f"DELETE FROM {tablo} WHERE id = ?", id)
    return True


def _bitir(cur):
    while cur.nextset():  # BACKUP/RESTORE mesajları tükenene kadar bekle
        pass


def yedek_al(aciklama="Hızlı yedek alındı"):
    """Parametredeki (boşsa sunucunun varsayılan) yedek klasörüne tam yedek alır; dosya yolunu döner."""
    m = db._connect("master", autocommit=True)
    klasor = param("yedek_klasoru") or m.execute(
        "SELECT CAST(SERVERPROPERTY('InstanceDefaultBackupPath') AS NVARCHAR(400))").fetchone()[0]
    # milisaniye: aynı saniyedeki iki yedek (ör. geri yükleme öncesi güvenlik yedeği) birbirinin üzerine yazmasın
    yol = f"{klasor.rstrip(chr(92))}\\{db.DATABASE}_{datetime.now():%Y%m%d_%H%M%S_%f}"[:-3] + ".bak"
    try:
        _bitir(m.execute(f"BACKUP DATABASE [{db.DATABASE}] TO DISK = ? WITH INIT, CHECKSUM", yol))
    except Exception as e:
        log("Sistem", db.DATABASE, f"Yedek alınamadı: {yol}"[:200], "Başarısız")
        raise ValueError(f"Yedek alınamadı ({yol}). Klasörün sunucuda var olduğunu ve SQL Server hizmetinin "
                         f"yazma izni olduğunu kontrol edin.\n\n{e}") from e
    log("Sistem", db.DATABASE, aciklama, "Başarılı")
    try:
        eski_yedekleri_sil()
    except Exception as e:  # noqa: BLE001 — yedek alındı; temizlik başarısızlığı yedeği geçersiz kılmaz
        log("Sistem", db.DATABASE, f"Eski yedekler silinemedi: {e}"[:200], "Başarısız")
    return yol


YEDEK_EN_AZ = 7


def silinecek_yedekler(rows, gun, simdi=None):
    """Saklama süresini aşan otomatik yedekler (yedekler() sırasıyla, yeniden eskiye). Yalnız KALEMRA'nın adlandırdığı
    (VERITABANI_YYYYAAGG_SSDDSS_mmm.bak) ve diskte duran dosyalar; en yeni YEDEK_EN_AZ yedek hiç silinmez."""
    if not gun:
        return []
    sinir = (simdi or datetime.now()) - timedelta(days=gun)
    desen = re.compile(rf"(^|[\\/]){re.escape(db.DATABASE)}_\d{{8}}_\d{{6}}_\d{{3}}\.bak$", re.I)
    oto = [r for r in rows if r["var"] and desen.search(r["yol"])]
    return [r["yol"] for r in oto[YEDEK_EN_AZ:] if r["tarih"] < sinir]


def eski_yedekleri_sil():
    """Saklama süresinden eski otomatik yedek dosyalarını sunucuda siler; silinen yolları döner."""
    sil = silinecek_yedekler(yedekler(), param("yedek_saklama_gun"))
    m = db._connect("master", autocommit=True)
    for yol in sil:
        m.execute("EXEC master.sys.xp_delete_files ?", yol)
    if sil:
        log("Sistem", db.DATABASE, f"{len(sil)} eski yedek silindi (saklama {param('yedek_saklama_gun')} gün)", "Başarılı")
    return sil


def yedekler():
    """Bu veritabanının SQL Server'ın kayıtlarındaki tam yedekleri, yeniden eskiye."""
    m = db._connect("master", autocommit=True)
    cur = m.execute("""SELECT s.backup_finish_date tarih, f.physical_device_name yol,
                              CAST(s.backup_size / 1048576.0 AS DECIMAL(18,1)) boyut
                       FROM msdb.dbo.backupset s JOIN msdb.dbo.backupmediafamily f ON f.media_set_id = s.media_set_id
                       WHERE s.database_name = ? AND s.type = 'D' ORDER BY s.backup_finish_date DESC""", db.DATABASE)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:  # yedek klasörünü Windows kullanıcısı göremeyebilir; varlığı sunucuya sorulur
        r["var"] = bool(m.execute("EXEC master.sys.xp_fileexist ?", r["yol"]).fetchone()[0])
    return rows


def oto_yedek():
    """Aralık parametresi doluysa ve son yedek bu süreden eskiyse yedek alır; alınan yolu ya da None döner."""
    saat = param("oto_yedek_saat")
    if not saat:
        return None
    son = next((y["tarih"] for y in yedekler() if y["var"]), None)
    if son and datetime.now() - son < timedelta(hours=saat):
        return None
    return yedek_al("Otomatik yedek alındı")


def geri_yukle(yol):
    """Yedeği bu veritabanının üzerine yükler. Önce mevcut halin güvenlik yedeği alınır; açık oturumlar düşer.
    Yedek eski bir sürümden ise eksik migration'lar ardından uygulanır. Güvenlik yedeğinin yolunu döner."""
    gerekli("Sistem - Kullanıcı Yetkileri", "silme")
    m = db._connect("master", autocommit=True)
    try:
        baslik = m.execute("RESTORE HEADERONLY FROM DISK = ?", yol).fetchone()
        dosyalar = m.execute("RESTORE FILELISTONLY FROM DISK = ?", yol).fetchall()
    except Exception as e:
        raise ValueError(f"Yedek dosyası okunamadı: {yol}\n\n{e}") from e
    if baslik.BackupType != 1:
        raise ValueError("Yalnızca tam (full) veritabanı yedeği geri yüklenebilir.")
    hedef = {r[0]: r[1] for r in m.execute("SELECT type_desc, physical_name FROM sys.master_files "
                                           "WHERE database_id = DB_ID(?)", db.DATABASE).fetchall()}
    move = [(f.LogicalName, hedef["LOG" if f.Type == "L" else "ROWS"]) for f in dosyalar]
    if len({h for _, h in move}) != len(move):
        raise ValueError("Yedekte birden fazla veri/log dosyası var; bu yedek buradan geri yüklenemez.")
    guvenlik = yedek_al("Geri yükleme öncesi güvenlik yedeği alındı")
    db.drop_connection()
    m.execute(f"ALTER DATABASE [{db.DATABASE}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
    try:
        _bitir(m.execute(f"RESTORE DATABASE [{db.DATABASE}] FROM DISK = ? WITH REPLACE, CHECKSUM, "
                         + ", ".join("MOVE ? TO ?" for _ in move), yol, *[x for p in move for x in p]))
    finally:
        m.execute(f"ALTER DATABASE [{db.DATABASE}] SET MULTI_USER")
    db.migrate()
    log("Sistem", db.DATABASE, f"Yedekten geri yüklendi: {yol}"[:200], "Başarılı", None)
    return guvenlik
