"""Excel (.xlsx) / CSV'den stok, cari ve açılış bakiyesi aktarımı.
Önce tüm satırlar doğrulanır; tek hata varsa hiçbir şey yazılmaz (hepsi ya da hiçbiri)."""
import csv
import re
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from . import db, services as sv

_TR = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iisSgGuUoOcC")
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _anahtar(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").translate(_TR).casefold())


def _xlsx(yol):
    """İlk çalışma sayfasının satırları (metin listeleri). Paylaşılan ve satır içi metin, sayı, mantıksal okunur."""
    with zipfile.ZipFile(yol) as z:
        ortak = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{X}si"):
                ortak.append("".join(t.text or "" for t in si.iter(f"{X}t")))
        sayfa = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sayfa:
            raise ValueError("Excel dosyasında çalışma sayfası bulunamadı.")
        rows = []
        for r in ET.fromstring(z.read(sayfa[0])).iter(f"{X}row"):
            satir = {}
            for c in r.iter(f"{X}c"):
                harf = re.match(r"[A-Z]+", c.get("r", "A")).group()
                i = 0
                for ch in harf:
                    i = i * 26 + ord(ch) - 64
                tip, v = c.get("t"), c.find(f"{X}v")
                if tip == "s":
                    deger = ortak[int(v.text)]
                elif tip == "inlineStr":
                    deger = "".join(t.text or "" for t in c.iter(f"{X}t"))
                else:
                    deger = v.text if v is not None else ""
                    if deger and tip is None and re.fullmatch(r"-?\d+\.0+", deger):
                        deger = deger.split(".")[0]  # 12.0 → 12 (kod / miktar)
                satir[i - 1] = deger
            if satir:
                rows.append([satir.get(i, "") for i in range(max(satir) + 1)])
        return rows


def oku(yol):
    """Dosyadaki satırlar: [{başlık: değer}]; başlık eşleşmesi büyük/küçük harf ve Türkçe karakterden bağımsızdır."""
    if yol.lower().endswith(".xlsx"):
        rows = _xlsx(yol)
    else:
        with open(yol, encoding="utf-8-sig", newline="") as f:
            metin = f.read()
        ayrac = ";" if metin.split("\n", 1)[0].count(";") >= metin.split("\n", 1)[0].count(",") else ","
        rows = list(csv.reader(metin.splitlines(), delimiter=ayrac))
    rows = [r for r in rows if any(str(x).strip() for x in r)]
    if len(rows) < 2:
        raise ValueError("Dosyada başlık satırı ve en az bir veri satırı olmalı.")
    basliklar = [_anahtar(b) for b in rows[0]]
    return [{b: str(v).strip() for b, v in zip(basliklar, r) if b} for r in rows[1:]]


# tür: (ad, alanlar {alan: (başlık takma adları, zorunlu)})
TURLER = {
    "stok": ("Stok Kartları", {
        "kod": (("kod", "stokkodu"), True), "ad": (("ad", "stokadi", "urunadi", "urun", "aciklama"), True),
        "kategori": (("kategori", "grup"), False), "birim": (("birim",), False), "kdv": (("kdv", "kdvorani"), False),
        "satis_fiyati": (("satisfiyati", "fiyat", "satis"), False),
        "birim_maliyet": (("birimmaliyet", "maliyet", "alisfiyati"), False), "kritik": (("kritik", "kritikstok"), False),
        "barkod": (("barkod",), False)}),
    "cari": ("Cari Kartlar", {
        "kod": (("kod", "carikodu"), True), "unvan": (("unvan", "cariunvani", "firma", "ad"), True),
        "tur": (("tur", "caritur", "tip"), False), "telefon": (("telefon", "tel"), False),
        "sehir": (("sehir", "il"), False), "ilce": (("ilce",), False), "adres": (("adres",), False),
        "vergi_dairesi": (("vergidairesi", "vd"), False), "vergi_no": (("vergino", "vkn", "tckn", "vkntckn"), False),
        "eposta": (("eposta", "email", "mail"), False), "risk_limiti": (("risklimiti", "limit"), False)}),
    "stok_acilis": ("Stok Açılış Miktarları", {
        "kod": (("kod", "stokkodu"), True), "depo": (("depo", "depoadi"), True), "miktar": (("miktar",), True),
        "birim_maliyet": (("birimmaliyet", "maliyet"), False), "lot": (("lot", "lotno", "seri", "serino"), False)}),
    "cari_acilis": ("Cari Açılış Bakiyeleri", {
        "kod": (("kod", "carikodu"), True), "bakiye": (("bakiye", "tutar"), False),
        "borc": (("borc",), False), "alacak": (("alacak",), False)}),
}
BIRIMLER = ["Adet", "Kutu", "Kg", "Metre", "Litre"]


def _sayi(v, alan):
    v = str(v or "").replace("₺", "").replace(" ", "")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    try:
        return Decimal(v or 0)
    except InvalidOperation:
        raise ValueError(f"{alan} sayı olmalı ('{v}')")


def _alanlar(tur, r):
    out, eksik = {}, []
    for alan, (takma, zorunlu) in TURLER[tur][1].items():
        v = next((r[t] for t in takma if r.get(t, "") != ""), "")
        if zorunlu and v == "":
            eksik.append(alan)
        out[alan] = v
    if eksik:
        raise ValueError("boş zorunlu alan: " + ", ".join(eksik))
    return out


def _hazirla(tur, rows):
    """Satırları doğrular ve yazılacak kayıtlara çevirir: (kayıtlar, hatalar[(satır no, mesaj)])."""
    kayit, hatalar, gorulen = [], [], set()
    depolar = {_anahtar(d["ad"]): d["id"] for d in db.q("SELECT id, ad FROM depo")}
    for n, r in enumerate(rows, 2):  # 1. satır başlık
        try:
            a = _alanlar(tur, r)
            if a["kod"] in gorulen and tur != "stok_acilis":
                raise ValueError(f"{a['kod']} dosyada iki kez var")
            gorulen.add(a["kod"])
            if tur == "stok":
                birim = next((b for b in BIRIMLER if _anahtar(b) == _anahtar(a["birim"])), None) if a["birim"] else "Adet"
                if not birim:
                    raise ValueError(f"birim {', '.join(BIRIMLER)} olmalı")
                h = {"kod": a["kod"], "ad": a["ad"], "kategori": a["kategori"] or None, "birim": birim,
                     "kdv": int(_sayi(a["kdv"] or 20, "KDV")), "satis_fiyati": _sayi(a["satis_fiyati"], "Satış fiyatı"),
                     "birim_maliyet": _sayi(a["birim_maliyet"], "Maliyet"), "kritik": _sayi(a["kritik"], "Kritik"),
                     "barkod": a["barkod"] or None}
                if h["kdv"] not in (0, 1, 10, 20) or min(h["satis_fiyati"], h["birim_maliyet"], h["kritik"]) < 0:
                    raise ValueError("KDV 0/1/10/20 olmalı; fiyat, maliyet ve kritik negatif olamaz")
            elif tur == "cari":
                t = _anahtar(a["tur"])
                h = {k: (a[k] or None) for k in ("kod", "unvan", "telefon", "sehir", "ilce", "adres", "vergi_dairesi",
                                                 "vergi_no", "eposta")}
                h["tur"] = "Tedarikçi (Satıcı)" if t.startswith(("t", "s")) else "Müşteri (Alıcı)"
                h["risk_limiti"] = _sayi(a["risk_limiti"], "Risk limiti")
                if h["vergi_no"] and not re.fullmatch(r"\d{10,11}", h["vergi_no"]):
                    raise ValueError("vergi no 10 (VKN) ya da 11 (TCKN) haneli olmalı")
            elif tur == "stok_acilis":
                s = db.one("SELECT id, lot_takip FROM stok WHERE kod = ?", a["kod"])
                depo = depolar.get(_anahtar(a["depo"]))
                if not s or not depo:
                    raise ValueError("stok kodu bulunamadı" if not s else f"depo '{a['depo']}' bulunamadı")
                lot = sv.lot_no(s["id"], a["lot"])
                if s["lot_takip"] and not lot:
                    raise ValueError("stok lot / seri takipli; lot sütunu dolu olmalı")
                if db.val("SELECT COUNT(*) FROM stok_hareket WHERE stok_id = ? AND depo_id = ? AND belge_no = 'DEVIR' "
                          "AND ISNULL(lot, '') = ?", s["id"], depo, lot or ""):
                    raise ValueError("bu depoda açılış miktarı zaten var")
                if (a["kod"], depo, lot) in gorulen:
                    raise ValueError("aynı stok, depo ve lot dosyada iki kez var")
                gorulen.add((a["kod"], depo, lot))
                h = {"stok_id": s["id"], "depo_id": depo, "miktar": _sayi(a["miktar"], "Miktar"), "lot": lot,
                     "birim_maliyet": _sayi(a["birim_maliyet"], "Maliyet") if a["birim_maliyet"] else None}
                if h["miktar"] <= 0:
                    raise ValueError("miktar sıfırdan büyük olmalı")
            else:
                c = db.one("SELECT id FROM cari WHERE kod = ?", a["kod"])
                if not c:
                    raise ValueError("cari kodu bulunamadı")
                if db.val("SELECT COUNT(*) FROM cari_hareket WHERE cari_id = ? AND belge_no = 'DEVIR'", c["id"]):
                    raise ValueError("carinin açılış bakiyesi zaten var")
                bakiye = (_sayi(a["bakiye"], "Bakiye") if a["bakiye"] else
                          _sayi(a["borc"], "Borç") - _sayi(a["alacak"], "Alacak"))
                if not bakiye:
                    raise ValueError("bakiye (ya da borç / alacak) girilmeli")
                h = {"cari_id": c["id"], "bakiye": bakiye}  # + : cari bize borçlu, - : biz cariye borçluyuz
            kayit.append(h)
        except ValueError as e:
            hatalar.append((n, str(e)))
    return kayit, hatalar


def onizle(tur, yol):
    """(kayıt sayısı, yeni kayıt sayısı, hatalar). Hiçbir şey yazmaz."""
    kayit, hatalar = _hazirla(tur, oku(yol))
    tablo = {"stok": "stok", "cari": "cari"}.get(tur)
    yeni = sum(not db.val(f"SELECT COUNT(*) FROM {tablo} WHERE kod = ?", k["kod"]) for k in kayit) if tablo else len(kayit)
    return len(kayit), yeni, hatalar


def aktar(tur, yol, tarih=None):
    """Kayıtları yazar; stok / cari kodu varsa günceller. Açılışlar 'DEVIR' belgesiyle verilen tarihe işlenir."""
    sv.gerekli("Cari Hesaplar - Cari Kartlar" if tur.startswith("cari") else "Stok & Depo - Stok Kartları",
               "guncelleme")
    kayit, hatalar = _hazirla(tur, oku(yol))
    if hatalar:
        raise ValueError(f"{len(hatalar)} satırda hata var; hiçbir kayıt aktarılmadı. İlk hata: "
                         f"satır {hatalar[0][0]}: {hatalar[0][1]}")
    with db.tx() as c:
        if tur.endswith("acilis"):
            sv.donem_kontrol(tarih, c=c)
        for h in kayit:
            if tur in ("stok", "cari"):
                kol = list(h)
                if c.execute(f"SELECT COUNT(*) FROM {tur} WHERE kod = ?", h["kod"]).fetchone()[0]:
                    c.execute(f"UPDATE {tur} SET {', '.join(k + ' = ?' for k in kol if k != 'kod')} WHERE kod = ?",
                              *[h[k] for k in kol if k != "kod"], h["kod"])
                else:
                    c.execute(f"INSERT INTO {tur} ({', '.join(kol)}) VALUES ({', '.join('?' * len(kol))})",
                              *h.values())
            elif tur == "stok_acilis":
                if h["birim_maliyet"] is not None:
                    c.execute("UPDATE stok SET birim_maliyet = ? WHERE id = ?", h["birim_maliyet"], h["stok_id"])
                c.execute("INSERT INTO stok_hareket (stok_id, depo_id, tarih, belge_no, aciklama, giris, birim_fiyat, lot) "
                          "SELECT ?, ?, ?, 'DEVIR', N'Açılış (içe aktarma)', ?, birim_maliyet, ? FROM stok WHERE id = ?",
                          h["stok_id"], h["depo_id"], tarih, h["miktar"], h["lot"], h["stok_id"])
                sv._maliyet_yenile(c, [h["stok_id"]])
            else:
                b = h["bakiye"]
                c.execute("INSERT INTO cari_hareket (cari_id, tarih, belge_no, aciklama, borc, alacak) "
                          "VALUES (?, ?, 'DEVIR', N'Açılış bakiyesi (içe aktarma)', ?, ?)",
                          h["cari_id"], tarih, max(b, 0), max(-b, 0))
                sv._eslestir(c, h["cari_id"])
    sv.log("Dosya", TURLER[tur][0], f"İçe aktarma: {len(kayit)} kayıt", "Kaydedildi")
    return len(kayit)
