"""Belge ve liste çıktıları: HTML şablon → QTextDocument → baskı önizleme / yazıcı / PDF."""
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from html import escape
from urllib.parse import quote, unquote

import barcode

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, Qt, QUrl
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QFileDialog, QToolBar

from . import db, services as sv
from .ui import NAVY, num, tl

BIRLER = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
ONLAR = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
GRUPLAR = ["", "bin", "milyon", "milyar", "trilyon"]


def tr_upper(s):
    """str.upper() Türkçe i/ı'yı yanlış büyütür (i → I)."""
    return s.replace("i", "İ").replace("ı", "I").upper()


def _sayi_yazi(n):
    if n == 0:
        return "sıfır"
    parcalar, g = [], 0
    while n:
        n, uc = divmod(n, 1000)
        if uc:
            y, o, b = uc // 100, uc // 10 % 10, uc % 10
            kelime = [k for k in ((BIRLER[y] if y > 1 else ""), ("yüz" if y else ""), ONLAR[o], BIRLER[b]) if k]
            if g == 1 and uc == 1:
                kelime = []  # "bir bin" değil "bin"
            parcalar.insert(0, " ".join(kelime + ([GRUPLAR[g]] if GRUPLAR[g] else [])))
        g += 1
    return " ".join(parcalar)


def tutar_yazi(t):
    """Faturalardaki 'Yalnız' satırı: 1234.50 → 'bin iki yüz otuz dört Türk Lirası elli Kuruş'."""
    t = Decimal(str(t or 0)).quantize(Decimal("0.01"))
    isaret = "eksi " if t < 0 else ""
    lira, kurus = divmod(int(abs(t) * 100), 100)
    return f"{isaret}{_sayi_yazi(lira)} Türk Lirası" + (f" {_sayi_yazi(kurus)} Kuruş" if kurus else "")


def _t(v):
    if v is None:
        return ""
    if isinstance(v, (date, datetime)):
        return v.strftime("%d.%m.%Y %H:%M" if isinstance(v, datetime) else "%d.%m.%Y")
    return escape(str(v))


CSS = f"""
body {{ font-family: 'Segoe UI', Arial; font-size: 9pt; color: #222; }}
.baslik {{ font-size: 16pt; font-weight: bold; color: {NAVY}; }}
.kutu {{ border: 1px solid #b8c4d2; }}
th {{ background: {NAVY}; color: white; font-weight: bold; }}
.ara {{ color: #555; }}
.genel {{ font-size: 11pt; font-weight: bold; color: {NAVY}; }}
"""


LOGO_URL = "kalemra://logo"
LOGO_GENISLIK = 600  # px; çıktıda ~5 cm, büyük dosyalar bu genişliğe küçültülür


def logo_resmi():
    veri = db.val("SELECT TOP 1 logo FROM sirket")
    img = QImage.fromData(bytes(veri)) if veri else QImage()
    return None if img.isNull() else img


def logo_hazirla(yol):
    """Resim dosyasını okur, genişse küçültür ve PNG bayt olarak döndürür; okunamazsa None."""
    img = QImage(yol)
    if img.isNull():
        return None
    if img.width() > LOGO_GENISLIK:
        img = img.scaledToWidth(LOGO_GENISLIK, Qt.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _sirket_blok():
    s = db.one("SELECT TOP 1 unvan, adres, telefon, eposta, vergi_dairesi, vergi_no, "
               "CASE WHEN logo IS NULL THEN 0 ELSE 1 END logo_var FROM sirket") or {}
    vergi = " / ".join(x for x in (s.get("vergi_dairesi"), s.get("vergi_no")) if x)
    logo = f"<img src='{LOGO_URL}' height='55'><br>" if s.get("logo_var") else ""
    return (f"{logo}<b style='font-size:12pt'>{_t(s.get('unvan'))}</b><br>{_t(s.get('adres'))}<br>"
            f"Tel: {_t(s.get('telefon'))} &nbsp; {_t(s.get('eposta'))}<br>"
            + (f"V.D. / V.No: {_t(vergi)}" if vergi else ""))


def _cari_blok(baslik, c):
    if not c:
        return f"<b>{baslik}</b><br>-"
    vergi = " / ".join(x for x in (c.get("vergi_dairesi"), c.get("vergi_no")) if x)
    return (f"<b>{baslik}</b><br><b>{_t(c['unvan'])}</b> ({_t(c['kod'])})<br>{_t(c.get('adres'))} "
            f"{_t(c.get('sehir'))}<br>Tel: {_t(c.get('telefon'))}" + (f"<br>V.D. / V.No: {_t(vergi)}" if vergi else ""))


def _bilgi_satirlari(pairs):
    return "".join(f"<tr><td class='ara'>{k}</td><td><b>{v}</b></td></tr>" for k, v in pairs if v)


def belge_html(tablo, no):
    """Kayıtlı belgenin (veritabanındaki hali) çıktı HTML'i. Ekrandaki kaydedilmemiş değişiklikler yer almaz."""
    b = db.one(f"SELECT * FROM v_{tablo} WHERE no = ?", no)
    if not b:
        raise ValueError(f"{no} kayıtlı değil; önce kaydedin.")
    tip, iade = b["tip"], bool(b.get("iade"))
    ad = sv.BELGE_AD[sv.belge_turu(tablo, iade), tip]
    cari = db.one("SELECT * FROM cari WHERE id = ?", b["cari_id"]) if b["cari_id"] else None
    satirlar = db.q(f"""SELECT x.*, s.kod, s.ad, ISNULL(x.birim, s.birim) birim FROM {tablo}_satir x JOIN stok s ON s.id = x.stok_id
                        WHERE x.{tablo}_id = ? ORDER BY x.sira""", b["id"])
    fiyatli = tablo != "irsaliye"  # irsaliye fiyatsız basılır
    dvz = b.get("doviz") or "TRY"
    para = (lambda v: tl(v)) if dvz == "TRY" else (lambda v: tl(v, {"USD": "$", "EUR": "€"}.get(dvz, dvz)))
    if dvz != "TRY":  # dövizli fatura döviz fiyatlarla basılır, TL karşılığı altta
        satirlar = [{**s, "birim_fiyat": s["doviz_fiyat"] if s.get("doviz_fiyat") is not None else s["birim_fiyat"]}
                    for s in satirlar]

    cari_baslik = {"S": "SAYIN", "A": "TEDARİKÇİ"}[tip] if tablo != "talep" else "ÖNERİLEN TEDARİKÇİ"
    tarih_ad = {"fatura": "Vade Tarihi", "siparis": "Teslim Tarihi", "talep": "İhtiyaç Tarihi", "teklif": "Geçerlilik Tarihi"}.get(tablo)
    tarih2 = b.get("vade") or b.get("teslim_tarihi") or b.get("ihtiyac_tarihi") or b.get("gecerlilik")
    bilgi = _bilgi_satirlari([
        ("Belge No", _t(b["no"])), ("Tarih", _t(b["tarih"])), (tarih_ad, _t(tarih2) if tarih_ad else ""),
        ("Depo", _t(b.get("depo"))), ("Ödeme Şartı", _t(b.get("odeme_sarti"))),
        ("Fatura Türü", _t(b.get("fatura_turu")) if not iade else ""),
        ("İade Edilen Fatura" if iade else "İrsaliye No" if tip == "A" else "İrsaliye / Belge No",
         _t(b.get("belge_no")) if tablo == "fatura" else ""),
        ("Durum", _t(b.get("durum")) if tablo in ("talep", "teklif", "siparis") else ""),
        *([(e["tur"], _t(e["gib_no"])), ("ETTN", _t(str(e["ettn"]).lower()))] if (e := db.one(
            "SELECT tur, gib_no, ettn FROM ebelge WHERE kaynak = ? AND belge_no = ? AND durum <> N'Hata'",
            tablo, b["no"])) else [])])

    kolonlar = ["Sıra", "Stok Kodu", "Açıklama", "Miktar", "Birim"] + \
               (["Birim Fiyat", "İsk. %", "KDV %", "Tutar"] if fiyatli else [])
    sag = {"Miktar", "Birim Fiyat", "İsk. %", "KDV %", "Tutar"}
    th = "".join(f"<th align='{'right' if k in sag else 'left'}'>{k}</th>" for k in kolonlar)
    kdv_oran = defaultdict(Decimal)
    govde = []
    for i, s in enumerate(satirlar, 1):
        hucre = [str(i), _t(s["kod"]), _t(s["ad"] + (f" (Lot / Seri: {s['lot']})" if s.get("lot") else "")), num(s["miktar"], 2).rstrip("0").rstrip(","), _t(s["birim"])]
        if fiyatli:
            _, _, kdv, net = sv.satir_hesapla(s)
            kdv_oran[s["kdv_oran"] or 0] += kdv
            hucre += [num(s["birim_fiyat"], 2), num(s["isk"]), num(s["kdv_oran"]), para(net)]
        bg = " bgcolor='#f1f5fa'" if i % 2 == 0 else ""
        govde.append(f"<tr{bg}>" + "".join(f"<td align='{'right' if k in sag else 'left'}'>{h}</td>"
                                           for k, h in zip(kolonlar, hucre)) + "</tr>")

    toplam = ""
    if fiyatli:
        t = sv.toplamlar(satirlar)
        kdvler = "".join(f"<tr><td class='ara'>KDV %{num(o)}</td><td align='right'>{para(k)}</td></tr>"
                         for o, k in sorted(kdv_oran.items()) if k)
        tl_satir = (f"<tr><td class='ara'>TL Karşılığı (kur {num(b['kur'], 4)})</td>"
                    f"<td align='right'>{tl(b['genel_toplam'])}</td></tr>" if dvz != "TRY" else "")
        yazi = tutar_yazi(b["genel_toplam"] if dvz != "TRY" else t["genel_toplam"])
        toplam = f"""
        <table width='100%' cellspacing='0' cellpadding='3' style='margin-top:8px'><tr>
          <td width='60%' valign='top'><span class='ara'>Yalnız{' (TL karşılığı)' if dvz != 'TRY' else ''}:</span>
            <i>{yazi}</i></td>
          <td width='40%'><table width='100%' class='kutu' cellspacing='0' cellpadding='4'>
            <tr><td class='ara'>Ara Toplam</td><td align='right'>{para(t['ara_toplam'])}</td></tr>
            <tr><td class='ara'>İskonto</td><td align='right'>{para(t['iskonto'])}</td></tr>
            {kdvler}
            <tr><td class='genel'>Genel Toplam</td><td align='right' class='genel'>{para(t['genel_toplam'])}</td></tr>
            {tl_satir}
          </table></td></tr></table>"""

    imza = {"irsaliye": ("Teslim Eden", "Teslim Alan"), "siparis": ("Hazırlayan", "Onaylayan"),
            "talep": ("Talep Eden", "Onaylayan"), "teklif": ("Hazırlayan", "Kabul Eden (Kaşe / İmza)"), "fatura": ("Düzenleyen", "Teslim Alan")}[tablo]
    imza_ad = {"Talep Eden": _t(b.get("talep_eden"))}
    if tablo == "talep" and b.get("onaylayan_id"):
        imza_ad["Onaylayan"] = (_t(db.val("SELECT ad_soyad FROM kullanici WHERE id = ?", b["onaylayan_id"]))
                                + f"<br>{_t(b.get('onay_tarihi'))} - {_t(b['onay_durum'])}")
    imza_html = "".join(f"<td width='50%' align='center' class='kutu' height='70' valign='top'><b>{k}</b><br>"
                        f"{imza_ad.get(k, '')}</td>" for k in imza)
    aciklama = _t(b.get("aciklama")).replace("\n", "<br>")
    ret = f"<p><b>Ret nedeni:</b> {_t(b['ret_nedeni'])}</p>" if b.get("ret_nedeni") else ""
    if b.get("fatura_turu") == sv.IHRACAT:
        ret += f"<p><b>KDV İstisnası:</b> {escape(sv.IHRACAT_ISTISNA)}</p>"

    return f"""<html><head><style>{CSS}</style></head><body>
    <table width='100%' cellspacing='0' cellpadding='0'><tr>
      <td width='55%' valign='top'>{_sirket_blok()}</td>
      <td width='45%' valign='top' align='right'><span class='baslik'>{escape(tr_upper(ad))}</span><br><br>
        <table cellspacing='0' cellpadding='2'>{bilgi}</table></td></tr></table>
    <hr>
    <table width='100%' class='kutu' cellspacing='0' cellpadding='6'><tr><td>{_cari_blok(cari_baslik, cari)}</td></tr></table>
    <br>
    <table width='100%' cellspacing='0' cellpadding='4' border='0'><tr>{th}</tr>{''.join(govde)}</table>
    {toplam}
    {f"<p><b>Açıklama:</b> {aciklama}</p>" if aciklama else ""}{ret}
    <br><table width='100%' cellspacing='8' cellpadding='6'><tr>{imza_html}</tr></table>
    <p class='ara' align='right'>Yazdırılma: {datetime.now():%d.%m.%Y %H:%M} - {_t(sv.kullanici and sv.kullanici['ad_soyad'])}</p>
    </body></html>"""


def _mutabakat_govde(cari_id, tarih):
    c = db.one("SELECT * FROM cari WHERE id = ?", cari_id)
    b = sv.cari_bakiye(cari_id, tarih)
    yon = "BORÇ" if b["bakiye"] > 0 else "ALACAK" if b["bakiye"] < 0 else ""
    return f"""
    <table width='100%' cellspacing='0' cellpadding='0'><tr>
      <td width='55%' valign='top'>{_sirket_blok()}</td>
      <td width='45%' valign='top' align='right'><span class='baslik'>CARİ HESAP MUTABAKAT MEKTUBU</span><br><br>
        <table cellspacing='0' cellpadding='2'>{_bilgi_satirlari([("Mutabakat Tarihi", _t(tarih)),
                                                                  ("Cari Kodu", _t(c['kod']))])}</table></td></tr></table>
    <hr>
    <table width='100%' class='kutu' cellspacing='0' cellpadding='6'><tr><td>{_cari_blok("SAYIN", c)}</td></tr></table>
    <p>Kayıtlarımıza göre <b>{_t(tarih)}</b> tarihi itibarıyla firmanızın cari hesap durumu aşağıdadır.
    Kayıtlarınızla karşılaştırarak mutabık olup olmadığınızı belirtip imzalı ve kaşeli olarak
    tarafımıza iletmenizi rica ederiz.</p>
    <table width='60%' class='kutu' cellspacing='0' cellpadding='5'>
      <tr><td class='ara'>Toplam Borç</td><td align='right'>{tl(b['borc'])}</td></tr>
      <tr><td class='ara'>Toplam Alacak</td><td align='right'>{tl(b['alacak'])}</td></tr>
      <tr><td class='genel'>Bakiye</td><td align='right' class='genel'>{tl(abs(b['bakiye']))} {yon}</td></tr></table>
    <p><span class='ara'>Yalnız:</span> <i>{tutar_yazi(abs(b['bakiye']))}</i>
    {f"<b>{yon.lower()}</b> bakiyesi" if yon else "(hesap kapalı)"}
    {"(firmanızın tarafımıza borcu)." if b['bakiye'] > 0 else
     "(tarafımızın firmanıza borcu)." if b['bakiye'] < 0 else ""}</p>
    <br><table width='100%' cellspacing='8' cellpadding='6'><tr>
      <td width='50%' class='kutu' height='90' valign='top'><b>☐ Mutabıkız</b></td>
      <td width='50%' class='kutu' height='90' valign='top'><b>☐ Mutabık değiliz</b><br>
        <span class='ara'>Sizin kayıtlarınıza göre bakiye:</span></td></tr>
      <tr><td colspan='2' class='kutu' height='60' valign='top'><b>Kaşe / İmza / Tarih</b></td></tr></table>
    <p class='ara' align='right'>Yazdırılma: {datetime.now():%d.%m.%Y %H:%M} - {_t(sv.kullanici and sv.kullanici['ad_soyad'])}</p>"""


def mutabakat_html(cari_ids, tarih):
    """Bir ya da birden çok cari için mutabakat mektubu; her mektup yeni sayfadan başlar."""
    ids = [cari_ids] if isinstance(cari_ids, int) else list(cari_ids)
    sayfalar = "<div style='page-break-before:always'></div>".join(_mutabakat_govde(i, tarih) for i in ids)
    return f"<html><head><style>{CSS}</style></head><body>{sayfalar}</body></html>"


def mutabakat_eposta(cari_ids, tarih):
    """Her cariye kendi mutabakat mektubunu PDF ekiyle e-postalar. E-postası olmayan ya da gönderilemeyen cari
    diğerlerini durdurmaz. ([gönderilen cari kodu], [(cari kodu, hata)]) döner."""
    import os
    import tempfile
    sv.gerekli("Cari Hesaplar - Cari Kartlar", "okuma")
    sirket = (db.one("SELECT TOP 1 unvan FROM sirket") or {}).get("unvan") or "KALEMRA ERP"
    giden, hatalar = [], []
    for cid in ([cari_ids] if isinstance(cari_ids, int) else cari_ids):
        c = db.one("SELECT kod, unvan, eposta FROM cari WHERE id = ?", cid)
        b = sv.cari_bakiye(cid, tarih)["bakiye"]
        yon = "borç" if b > 0 else "alacak" if b < 0 else ""
        fd, yol = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            pdf_yaz(mutabakat_html(cid, tarih), yol)
            with open(yol, "rb") as f:
                veri = f.read()
            sv.eposta_gonder(c["eposta"], f"{sirket} - {tarih:%d.%m.%Y} tarihli cari hesap mutabakatı", (
                f"Sayın {c['unvan']},\n\n{tarih:%d.%m.%Y} tarihi itibarıyla kayıtlarımızda cari hesabınız "
                f"{tl(abs(b))} {yon} bakiye vermektedir.{'' if b else ' (bakiye yok)'}\n\n"
                "Mutabakat mektubu ektedir. Mutabık olup olmadığınızı imzalı mektupla ya da bu e-postayı yanıtlayarak "
                f"bildirmenizi rica ederiz.\n\nSaygılarımızla,\n{sirket}"),
                [(f"Mutabakat_{c['kod']}_{tarih:%Y%m%d}.pdf", veri)])
            sv.log("Cari Hesaplar", c["kod"], f"Mutabakat e-postası: {c['eposta']} ({tarih:%d.%m.%Y})", "Gönderildi")
            giden.append(c["kod"])
        except ValueError as e:
            hatalar.append((c["kod"], str(e)))
        finally:
            os.remove(yol)
    return giden, hatalar


def bordro_pusulasi_html(no):
    """Bordronun her personeli için ücret pusulası; her pusula yeni sayfadan başlar."""
    b = db.one("SELECT * FROM bordro WHERE no = ?", no)
    sayfalar = []
    for s in db.q("""SELECT s.*, p.sicil, p.ad_soyad, p.tc, p.gorev, p.iban, d.ad departman FROM bordro_satir s
                     JOIN personel p ON p.id = s.personel_id LEFT JOIN departman d ON d.id = p.departman_id
                     WHERE s.bordro_id = ? ORDER BY p.sicil""", b["id"]):
        kesinti = s["sgk_isci"] + s["issizlik_isci"] + s["gelir_vergisi"] + s["damga"]
        satir = lambda ad, v, cls="": f"<tr><td class='{cls}'>{ad}</td><td align='right' class='{cls}'>{tl(v)}</td></tr>"  # noqa: E731
        sayfalar.append(f"""
    <table width='100%' cellspacing='0' cellpadding='0'><tr>
      <td width='55%' valign='top'>{_sirket_blok()}</td>
      <td width='45%' valign='top' align='right'><span class='baslik'>ÜCRET PUSULASI</span><br><br>
        <table cellspacing='0' cellpadding='2'>{_bilgi_satirlari([("Dönem", f"{b['ay']:02d}/{b['yil']}"),
                                                                  ("Bordro No", _t(no))])}</table></td></tr></table>
    <hr>
    <table width='100%' class='kutu' cellspacing='0' cellpadding='4'>{_bilgi_satirlari([
        ("Sicil / Ad Soyad", f"{_t(s['sicil'])} - {_t(s['ad_soyad'])}"), ("TC Kimlik No", _t(s['tc'])),
        ("Departman / Görev", " / ".join(_t(x) for x in (s['departman'], s['gorev']) if x)), ("IBAN", _t(s['iban'])),
        ("Çalışılan Gün", str(s['gun']))])}</table><br>
    <table width='100%' cellspacing='6' cellpadding='0'><tr>
      <td width='50%' valign='top'><table width='100%' class='kutu' cellspacing='0' cellpadding='4'>
        <tr><td class='genel' colspan='2'>Kazanç ve Kesintiler</td></tr>
        {satir("Ek Ödeme (prim / fazla mesai)", s['ek_odeme']) if s['ek_odeme'] else ""}
        {satir("Brüt Kazanç", s['brut'])}{satir("SGK İşçi Payı", s['sgk_isci'])}
        {satir("İşsizlik Sigortası İşçi Payı", s['issizlik_isci'])}
        {satir("Gelir Vergisi (istisna sonrası)", s['gelir_vergisi'])}{satir("Damga Vergisi (istisna sonrası)", s['damga'])}
        {satir("Yasal Kesintiler Toplamı", kesinti, "ara")}{satir("Net Ücret", s['net'], "ara")}
        {satir("Avans Kesintisi", s['avans']) if s['avans'] else ""}
        {satir("Diğer Kesinti" + (f" ({_t(s['kesinti_aciklama'])})" if s['kesinti_aciklama'] else ""),
               s['kesinti'] - s['avans']) if s['kesinti'] - s['avans'] else ""}
        {satir("NET ÖDENEN", s['net'] - s['kesinti'], "genel")}</table></td>
      <td width='50%' valign='top'><table width='100%' class='kutu' cellspacing='0' cellpadding='4'>
        <tr><td class='genel' colspan='2'>Matrah ve İşveren Payları</td></tr>
        {satir("SGK Prime Esas Kazanç", s['sgk_matrah'])}{satir("Gelir Vergisi Matrahı", s['gv_matrah'])}
        {satir("Kümülatif GV Matrahı (bu ay dahil)", s['kum_matrah'] + s['gv_matrah'])}
        {satir("Asgari Ücret GV İstisnası", s['gv_istisna'])}{satir("Asgari Ücret DV İstisnası", s['dv_istisna'])}
        {satir("SGK İşveren Payı", s['sgk_isveren'])}{satir("İşsizlik Sigortası İşveren Payı", s['issizlik_isveren'])}
        {satir("İşverene Toplam Maliyet", s['brut'] + s['sgk_isveren'] + s['issizlik_isveren'], "ara")}</table></td>
    </tr></table>
    <p><span class='ara'>Yalnız:</span> <i>{tutar_yazi(s['net'] - s['kesinti'])}</i></p>
    <br><table width='100%' cellspacing='8' cellpadding='6'><tr>
      <td width='50%' class='kutu' height='70' valign='top'><b>İşveren Kaşe / İmza</b></td>
      <td width='50%' class='kutu' height='70' valign='top'><b>Personel İmza</b><br>
        <span class='ara'>Yukarıdaki ücreti eksiksiz aldım.</span></td></tr></table>""")
    if not sayfalar:
        raise ValueError("Bordroda personel yok.")
    return f"<html><head><style>{CSS}</style></head><body>" + \
        "<div style='page-break-before:always'></div>".join(sayfalar) + "</body></html>"


def liste_html(baslik, grid):
    """Ekrandaki listenin (arama süzgeci uygulanmış hali) çıktı HTML'i."""
    sag = {"tl", "n"}
    th = "<th>Sıra</th>" + "".join(f"<th align='{'right' if k in sag else 'left'}'>{escape(a)}</th>" for a, _, k in grid.cols)
    satir = []
    for i, r in enumerate(grid.rows, 1):
        h = []
        for _, key, kind in grid.cols:
            v = r.get(key)
            h.append(f"<td align='right'>{tl(v)}</td>" if kind == "tl" else
                     f"<td align='right'>{num(v)}</td>" if kind == "n" else f"<td>{_t(v)}</td>")
        bg = " bgcolor='#f1f5fa'" if i % 2 == 0 else ""
        satir.append(f"<tr{bg}><td>{i}</td>{''.join(h)}</tr>")
    s = db.one("SELECT TOP 1 unvan FROM sirket") or {}
    return f"""<html><head><style>{CSS}</style></head><body>
    <table width='100%'><tr><td><span class='baslik'>{escape(baslik)}</span></td>
      <td align='right' class='ara'>{_t(s.get('unvan'))}<br>{datetime.now():%d.%m.%Y %H:%M} - Kayıt: {len(grid.rows)}</td></tr></table>
    <hr><table width='100%' cellspacing='0' cellpadding='3'><tr>{th}</tr>{''.join(satir)}</table></body></html>"""


def _yazici(yatay=False):
    p = QPrinter(QPrinter.HighResolution)
    p.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape if yatay else QPageLayout.Portrait,
                                QMarginsF(12, 12, 12, 12), QPageLayout.Millimeter))
    return p


BARKOD_URL = "kalemra://barkod/"


def barkod_resmi(veri, yukseklik=60, modul=2):
    """Code128 barkod resmi (kod, barkod numarası; harf ve rakam). Sessiz bölge iki yanda 10 modül."""
    desen = barcode.get("code128", veri).build()[0]
    img = QImage((len(desen) + 20) * modul, yukseklik, QImage.Format_RGB32)
    img.fill(0xFFFFFFFF)
    p = QPainter(img)
    for i, bit in enumerate(desen):
        if bit == "1":
            p.fillRect((i + 10) * modul, 0, modul, yukseklik, Qt.black)
    p.end()
    return img


def etiket_html(stoklar, sutun=3):
    """Raf / ürün etiketleri: ürün adı, barkod (yoksa stok kodu) çizgisi ve numarası, satış fiyatı."""
    hucre = []
    for s in stoklar:
        veri = s.get("barkod") or s["kod"]
        hucre.append(f"<td align='center' style='border:1px solid #999; padding:6px'>"
                     f"<b>{_t(s['ad'])}</b><br><span class='ara'>{_t(s['kod'])}</span><br>"
                     f"<img src='{BARKOD_URL}{quote(veri, safe='')}' height='45'><br>{_t(veri)}<br>"
                     f"<b style='font-size:12pt'>{tl(s.get('satis_fiyati'))}</b></td>")
    satirlar = ["<tr>" + "".join(hucre[i:i + sutun]) + "</tr>" for i in range(0, len(hucre), sutun)]
    return f"""<html><head><style>{CSS}</style></head><body>
    <table width='100%' cellspacing='6' cellpadding='0'>{''.join(satirlar)}</table></body></html>"""


def _belge(html):
    d = QTextDocument()
    if LOGO_URL in html:
        img = logo_resmi()
        if img:
            d.addResource(QTextDocument.ImageResource, QUrl(LOGO_URL), img)
    for veri in set(re.findall(re.escape(BARKOD_URL) + r"([^'\"]+)", html)):
        d.addResource(QTextDocument.ImageResource, QUrl(BARKOD_URL + veri), barkod_resmi(unquote(veri)))
    d.setHtml(html)
    return d


def pdf_yaz(html, yol, yatay=False):
    p = _yazici(yatay)
    p.setOutputFormat(QPrinter.PdfFormat)
    p.setOutputFileName(yol)
    _belge(html).print_(p)
    return yol


def onizleme(parent, html, dosya_adi, yatay=False):
    """Baskı önizleme penceresi: araç çubuğundaki yazıcı düğmesi yazdırır, eklenen 'PDF Kaydet' PDF'e yazar."""
    dlg = QPrintPreviewDialog(_yazici(yatay), parent)
    dlg.setWindowTitle(f"Baskı Önizleme - {dosya_adi}")
    dlg.resize(1000, 800)
    dlg.paintRequested.connect(lambda p: _belge(html).print_(p))

    def pdf():
        yol, _ = QFileDialog.getSaveFileName(dlg, "PDF Kaydet", f"{dosya_adi}.pdf", "PDF (*.pdf)")
        if yol:
            pdf_yaz(html, yol, yatay)
            dlg.setWindowTitle(f"Baskı Önizleme - {dosya_adi} (PDF kaydedildi: {yol})")
    dlg.findChild(QToolBar).addAction("📄 PDF Kaydet", pdf)
    return dlg
