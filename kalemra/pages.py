"""Modül ekranları ve ribbon/navigasyon tanımları."""
import calendar
import os
from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QLineSeries, QValueAxis
from PySide6.QtCore import QDate, QMargins, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QProgressBar, QTableWidget, QTableWidgetItem, QTextEdit, QToolButton, QVBoxLayout,
                               QWidget)

from . import db, services as sv, yazdir as yz
from .ui import (Card, FormDialog, Grid, ListPage, Picker, Placeholder, bilgi, box, button, combo, date_edit, esc,
                 export_csv, hata, hrow, num, onay, parse_num, tl, yakinda, NAVY)

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
# iade faturaları satıştan düşülür
ISARET = "(CASE WHEN f.iade = 1 THEN -1 ELSE 1 END)"
NET = f"{ISARET} * fs.miktar * fs.birim_fiyat * (1 - fs.isk / 100.0)"
MALIYET = f"{ISARET} * fs.miktar * fs.katsayi * ISNULL(vm.maliyet, s.birim_maliyet)"  # satış anındaki ortalama maliyet (O6)
SATIR_MALIYET = "LEFT JOIN v_satir_maliyet vm ON vm.fatura_satir_id = fs.id"
CARI_COLS = [("Cari Kodu", "kod", "t"), ("Cari Unvanı", "unvan", "t"), ("Cari Türü", "tur", "t"),
             ("Şehir", "sehir", "t")]
STOK_COLS = [("Stok Kodu", "kod", "t"), ("Ürün Adı", "ad", "t"), ("Kategori", "kategori", "t"),
             ("Birim", "birim", "t"), ("Mevcut", "miktar", "n")]


def depolar(hepsi=False):
    """Seçim kutuları için depolar; hepsi=False iken yalnızca kullanıcının işlem yetkisi olanlar."""
    izinli = None if hepsi else sv.izinli_depolar()
    return [(d["ad"], d["id"]) for d in db.q("SELECT id, ad FROM depo ORDER BY id")
            if izinli is None or d["id"] in izinli]


def cari_gruplari(w):
    def form(r=None):
        v = FormDialog.ask(w, "Cari Grubu", [("ad", "Grup Adı *:", "t"), ("aciklama", "Açıklama:", "t")], r)
        if v and hata(w, sv.grup_kaydet, v["ad"], v["aciklama"], r and r["id"]):
            page.refresh()

    def cariler(r):
        Picker(w, f"{r['ad']} - Grup Carileri", CARI_LIST_COLS,
               db.q("SELECT * FROM v_cari WHERE grup_id = ? ORDER BY kod", r["id"])).exec()

    def sil():
        r = page.grid.current()
        if r and onay(w, f"'{r['ad']}' grubu silinsin mi? {r['adet']} cari grupsuz kalır.") and hata(w, sv.grup_sil, r["id"]):
            page.refresh()
    page = ListPage("Cari Grupları (çift tıkla: gruptaki cariler)", [
        ("Grup", "ad", "t"), ("Açıklama", "aciklama", "t"), ("Cari Sayısı", "adet", "n"), ("Borç", "borc", "tl"),
        ("Alacak", "alacak", "tl"), ("Bakiye", "bakiye", "tl")],
        lambda: db.q("""SELECT g.id, g.ad, g.aciklama, COUNT(c.id) adet, ISNULL(SUM(c.borc), 0) borc,
                        ISNULL(SUM(c.alacak), 0) alacak, ISNULL(SUM(c.bakiye), 0) bakiye
                        FROM cari_grup g LEFT JOIN v_cari c ON c.grup_id = g.id GROUP BY g.id, g.ad, g.aciklama ORDER BY g.ad"""),
        [("Yeni Grup", "➕", form), ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()), lambda r: None),
         ("Cariler", "👥", lambda: page.grid.current() and cariler(page.grid.current()), lambda r: None),
         ("Sil", "❌", sil, lambda r: None)], on_open=cariler)
    return page


def departmanlar(w):
    def form(r=None):
        v = FormDialog.ask(w, "Departman", [("ad", "Departman Adı *:", "t"), ("sorumlu", "Sorumlu:", "t"),
                                            ("aktif", "Durum:", "c", [("Aktif", True), ("Pasif", False)])], r)
        if v and hata(w, sv.departman_kaydet, v, r and r["id"]):
            page.refresh()

    def masraflar(r):
        Picker(w, f"{r['ad']} - Masraflar", [("Tarih", "tarih", "d"), ("No", "no", "t"), ("Kategori", "kategori", "t"),
                                            ("Açıklama", "aciklama", "t"), ("Tutar", "tutar", "tl"), ("Toplam", "toplam", "tl")],
               db.q("SELECT * FROM masraf WHERE departman_id = ? ORDER BY tarih DESC", r["id"])).exec()

    def sil():
        r = page.grid.current()
        if r and onay(w, f"'{r['ad']}' departmanı silinsin mi?") and hata(w, sv.departman_sil, r["id"]):
            page.refresh()
    page = ListPage("Departmanlar (masraf merkezi; çift tıkla: masraflar)", [
        ("Departman", "ad", "t"), ("Sorumlu", "sorumlu", "t"), ("Durum", "durum", "t"), ("Masraf Adedi", "adet", "n"),
        ("Bu Yıl Masraf (KDV hariç)", "yil", "tl"), ("Toplam Masraf (KDV hariç)", "toplam", "tl")],
        lambda: db.q("""SELECT d.id, d.ad, d.sorumlu, d.aktif, CASE WHEN d.aktif = 1 THEN N'Aktif' ELSE N'Pasif' END durum,
                        COUNT(m.id) adet, ISNULL(SUM(CASE WHEN YEAR(m.tarih) = YEAR(GETDATE()) THEN m.tutar END), 0) yil,
                        ISNULL(SUM(m.tutar), 0) toplam FROM departman d LEFT JOIN masraf m ON m.departman_id = d.id
                        GROUP BY d.id, d.ad, d.sorumlu, d.aktif ORDER BY d.ad"""),
        [("Yeni Departman", "➕", form), ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()),
                                          lambda r: None),
         ("Masraflar", "🧾", lambda: page.grid.current() and masraflar(page.grid.current()), lambda r: None),
         ("Sil", "❌", sil, lambda r: None)], on_open=masraflar)
    return page


def personel_listesi(w):
    def form(r=None):
        v = FormDialog.ask(w, "Personel Kartı", [
            ("sicil", "Sicil No *:", "t"), ("ad_soyad", "Ad Soyad *:", "t"), ("tc", "TC Kimlik No:", "t"),
            ("departman_id", "Departman:", "c", [("(yok)", None)] + [(d["ad"], d["id"]) for d in db.q(
                "SELECT id, ad FROM departman WHERE aktif = 1 ORDER BY ad")]),
            ("gorev", "Görev:", "t"), ("giris", "İşe Giriş:", "d"), ("brut", "Aylık Brüt Ücret (₺) *:", "m"),
            ("iban", "IBAN:", "t"), ("devir_matrah", "Önceki İşverenden Devreden GV Matrahı (₺):", "m")], r)
        if v and hata(w, sv.personel_kaydet, {**v, "cikis": r["cikis"] if r else None}, r["id"] if r else None):
            page.refresh()

    def avans():
        r = page.grid.current()
        v = FormDialog.ask(w, f"{r['ad_soyad']} - Avans (açık avans {tl(r['avans'])})", [
            ("tur", "İşlem:", "c", [("Avans ver (kasa / bankadan ödenir)", False),
                                    ("Avans iadesi (personel geri öder)", True)]),
            ("hesap", "Kasa / Banka:", "c", hesaplar()), ("tutar", "Tutar (₺):", "m"), ("tarih", "Tarih:", "d")])
        if v:
            hesap = v["hesap"].split(":")
            no = hata(w, sv.personel_avans, r["id"], hesap[0], int(hesap[1]), v["tutar"], v["tarih"], v["tur"])
            if no:
                bilgi(w, f"{no} kaydedildi (196 Personel Avansları). Bordroda Satır Düzelt → Avans Kesintisi ile "
                         "maaştan düşülür.")
                page.refresh()

    def netten_brut():
        bugun = date.today()
        v = FormDialog.ask(w, "Netten Brüte Ücret Hesabı", [
            ("net", "İstenen Aylık Net Ücret (₺):", "m"),
            ("yil", "Yıl:", "c", [str(y) for y in (bugun.year, bugun.year + 1)]),
            ("ay", "Ay (vergi dilimi yıl içinde yükselir):", "c", [(f"{a:02d}", a) for a in range(1, 13)])],
            {"ay": bugun.month})
        sonuc = v and hata(w, sv.netten_brut, v["net"], int(v["yil"]), v["ay"])
        if sonuc:
            brut, h = sonuc
            bilgi(w, f"{v['ay']:02d}/{v['yil']} için {tl(h['net'])} net ücretin brütü: {tl(brut)}\n\n"
                     f"SGK + işsizlik işçi: {tl(h['sgk_isci'] + h['issizlik_isci'])}\n"
                     f"Gelir vergisi: {tl(h['gelir_vergisi'])}   Damga: {tl(h['damga'])}\n"
                     f"İşverene maliyet: {tl(h['brut'] + h['sgk_isveren'] + h['issizlik_isveren'])}\n\n"
                     "Yıl başından aynı brütle çalışıldığı varsayılır; personel kartına brüt olarak girin.")

    def cikis():
        r = page.grid.current()
        v = r and FormDialog.ask(w, f"{r['ad_soyad']} - İşten Çıkış", [("cikis", "Çıkış Tarihi (son çalışma günü):", "d")])
        if v and hata(w, sv.personel_kaydet, {**r, **v}, r["id"]):
            page.refresh()

    def sil():
        r = page.grid.current()
        if r and onay(w, f"{r['ad_soyad']} silinsin mi?") and hata(w, sv.personel_sil, r["id"]):
            page.refresh()
    page = ListPage("Personel Kartları", [
        ("Sicil", "sicil", "t"), ("Ad Soyad", "ad_soyad", "t"), ("TC Kimlik", "tc", "t"), ("Departman", "departman", "t"),
        ("Görev", "gorev", "t"), ("Giriş", "giris", "d"), ("Çıkış", "cikis", "d"), ("Brüt Ücret", "brut", "tl"),
        ("Açık Avans", "avans", "tl"), ("Durum", "durum", "st")],
        lambda: db.q("""SELECT p.*, d.ad departman, CASE WHEN p.cikis IS NULL THEN N'Aktif' ELSE N'Pasif' END durum,
                               ISNULL((SELECT SUM(cikis - giris) FROM finans_hareket WHERE personel_id = p.id), 0)
                               - ISNULL((SELECT SUM(avans) FROM bordro_satir WHERE personel_id = p.id), 0) avans
                        FROM personel p LEFT JOIN departman d ON d.id = p.departman_id
                        ORDER BY CASE WHEN p.cikis IS NULL THEN 0 ELSE 1 END, p.sicil"""),
        [("Yeni Personel", "➕", form), ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()),
                                         lambda r: None),
         ("İşten Çıkış", "🚪", cikis, lambda r: "Personel zaten çıkmış." if r["cikis"] else None),
         ("Avans", "💵", avans, lambda r: None), ("Netten Brüt", "🧮", netten_brut),
         ("Sil", "❌", sil, lambda r: None)], on_open=form)
    return page


def bordro_hesapla_dialog(win):
    bugun = date.today()
    v = FormDialog.ask(win, "Bordro Hesapla", [
        ("yil", "Yıl:", "c", [str(y) for y in (bugun.year, bugun.year - 1)]),
        ("ay", "Ay:", "c", [(f"{a:02d}", a) for a in range(1, 13)])], {"ay": bugun.month})
    if v:
        no = hata(win, sv.bordro_olustur, int(v["yil"]), v["ay"])
        if no:
            bilgi(win, f"{no} bordrosu hesaplandı ve muhasebeleşecek (770 / 335-360-361).")
            win.refresh_current()
        return no


BORDRO_SATIR_COLS = [("Sicil", "sicil", "t"), ("Ad Soyad", "ad_soyad", "t"), ("Gün", "gun", "n"),
                     ("Ek Ödeme", "ek_odeme", "tl"), ("Brüt", "brut", "tl"),
                     ("SGK İşçi", "sgk_isci", "tl"), ("İşsizlik İşçi", "issizlik_isci", "tl"),
                     ("GV Matrahı", "gv_matrah", "tl"), ("Gelir Vergisi", "gelir_vergisi", "tl"),
                     ("GV İstisnası", "gv_istisna", "tl"), ("Damga", "damga", "tl"), ("Net", "net", "tl"),
                     ("Avans Kesintisi", "avans", "tl"), ("Kesinti Toplamı", "kesinti", "tl"), ("Ödenecek", "odenecek", "tl"),
                     ("SGK İşveren", "sgk_isveren", "tl"), ("İşsizlik İşveren", "issizlik_isveren", "tl")]


def bordro_listesi(w):
    def rows():
        out = db.q("""SELECT b.*, COUNT(s.id) kisi, SUM(s.brut) brut, SUM(s.net - s.kesinti) net,
                             SUM(s.gelir_vergisi + s.damga) vergi,
                             SUM(s.sgk_isci + s.issizlik_isci + s.sgk_isveren + s.issizlik_isveren) sgk,
                             SUM(s.brut + s.sgk_isveren + s.issizlik_isveren) maliyet
                      FROM bordro b JOIN bordro_satir s ON s.bordro_id = b.id
                      GROUP BY b.id, b.no, b.yil, b.ay, b.tarih, b.net_odeme_no, b.vergi_odeme_no, b.sgk_odeme_no,
                               b.olusturma, b.kullanici_id ORDER BY b.yil DESC, b.ay DESC""")
        for r in out:
            n = sum(bool(r[k]) for k, *_ in sv.BORDRO_ODEME.values())
            r["donem"], r["durum"] = f"{r['ay']:02d}/{r['yil']}", ("Bekliyor", "Kısmi", "Kısmi", "Ödendi")[n]
        return out

    def detay(r):
        Picker(w, f"{r['no']} - Bordro Detayı", BORDRO_SATIR_COLS, db.q(
            """SELECT s.*, s.net - s.kesinti odenecek, p.sicil, p.ad_soyad FROM bordro_satir s
               JOIN personel p ON p.id = s.personel_id WHERE s.bordro_id = ? ORDER BY p.sicil""", r["id"])).exec()

    def duzelt():
        r = page.grid.current()
        satirlar = db.q("""SELECT s.*, p.sicil, p.ad_soyad FROM bordro_satir s JOIN personel p ON p.id = s.personel_id
                           WHERE s.bordro_id = ? ORDER BY p.sicil""", r["id"])
        v = FormDialog.ask(w, f"{r['no']} - Satır Düzelt", [
            ("pid", "Personel:", "c", [(f"{s['sicil']} - {s['ad_soyad']}", s["personel_id"]) for s in satirlar])])
        s = v and next(s for s in satirlar if s["personel_id"] == v["pid"])
        v = s and FormDialog.ask(w, f"{r['no']} - {s['ad_soyad']}", [
            ("gun", "Çalışılan Gün (izin / rapor düşülmüş, 0-30):", "c", [str(g) for g in range(30, -1, -1)]),
            ("ek_odeme", "Ek Ödeme - prim / fazla mesai (brüt ₺):", "m"),
            ("avans", f"Avans Kesintisi (netten ₺; açık avans {tl(sv.avans_bakiye(s['personel_id']) + s['avans'])}):",
             "m"),
            ("kesinti", "Diğer Kesinti - icra / BES (netten ₺):", "m"), ("kesinti_aciklama", "Kesinti Açıklaması:", "t")],
            {"gun": str(s["gun"]), "ek_odeme": s["ek_odeme"], "avans": s["avans"], "kesinti": s["kesinti"] - s["avans"],
             "kesinti_aciklama": s["kesinti_aciklama"] or ""})
        if v and hata(w, sv.bordro_satir_duzelt, r["no"], s["personel_id"], int(v["gun"]), v["ek_odeme"], v["kesinti"],
                      v["kesinti_aciklama"], v["avans"]):
            page.refresh()

    def ode():
        r = page.grid.current()
        acik = [(f"{ad} ({h}) - {tl(r[{'net': 'net', 'vergi': 'vergi', 'sgk': 'sgk'}[k]])}", k)
                for k, (kolon, h, ad, _) in sv.BORDRO_ODEME.items() if not r[kolon]]
        if not acik:
            return bilgi(w, "Bu bordronun tüm ödemeleri yapılmış.")
        v = FormDialog.ask(w, f"{r['no']} - Ödeme", [("kalem", "Ödeme:", "c", acik), ("hesap", "Kasa / Banka:", "c", hesaplar()),
                                                    ("tarih", "Ödeme Tarihi:", "d")])
        if v:
            hesap = (v["hesap"].split(":")[0], int(v["hesap"].split(":")[1]))
            ono = hata(w, sv.bordro_ode, r["no"], v["kalem"], hesap, v["tarih"])
            if ono:
                bilgi(w, f"Ödeme kaydedildi: {ono}")
                page.refresh()
            return ono

    def geri_al():
        r = page.grid.current()
        yapilan = [(f"{ad} ({r[kolon]})", k) for k, (kolon, _, ad, _) in sv.BORDRO_ODEME.items() if r[kolon]]
        v = FormDialog.ask(w, f"{r['no']} - Ödemeyi Geri Al", [("kalem", "Ödeme:", "c", yapilan)])
        if v and hata(w, sv.bordro_odeme_geri_al, r["no"], v["kalem"]):
            page.refresh()

    def sil():
        r = page.grid.current()
        if r and onay(w, f"{r['no']} bordrosu silinsin mi?") and hata(w, sv.bordro_sil, r["no"]):
            page.refresh()

    def pusula():
        r = page.grid.current()
        html = hata(w, yz.bordro_pusulasi_html, r["no"])
        if html:
            yz.onizleme(w, html, f"Ucret_Pusulasi_{r['yil']}_{r['ay']:02d}").exec()
    page = ListPage("Ücret Bordroları (çift tıkla: detay)", [
        ("Bordro No", "no", "t"), ("Dönem", "donem", "t"), ("Personel", "kisi", "n"), ("Brüt Toplam", "brut", "tl"),
        ("Net Ödenecek", "net", "tl"), ("Vergi (GV + DV)", "vergi", "tl"), ("SGK + İşsizlik", "sgk", "tl"),
        ("İşveren Maliyeti", "maliyet", "tl"), ("Ödeme", "durum", "st")], rows,
        [("Bordro Hesapla", "🧮", lambda: bordro_hesapla_dialog(w) and page.refresh()),
         ("Detay", "🔍", lambda: page.grid.current() and detay(page.grid.current()), lambda r: None),
         ("Satır Düzelt", "✏️", duzelt,
          lambda r: "Ödemesi yapılmış bordro düzeltilemez." if r["durum"] != "Bekliyor" else None),
         ("Ücret Pusulası", "🖨️", pusula, lambda r: None),
         ("Ödeme Yap", "💸", ode, lambda r: "Tüm ödemeler yapılmış." if r["durum"] == "Ödendi" else None),
         ("Ödemeyi Geri Al", "↩️", geri_al, lambda r: "Ödeme yok." if r["durum"] == "Bekliyor" else None),
         ("Sil", "❌", sil, lambda r: "Önce ödemeleri geri alın." if r["durum"] != "Bekliyor" else None)], on_open=detay)
    return page


def edefter_listesi(w):
    def sonraki():
        son = db.one("SELECT TOP 1 yil, ay FROM edefter ORDER BY yil DESC, ay DESC")
        if not son:
            ilk = db.one("SELECT MIN(tarih) t FROM yevmiye")["t"] or date.today()
            return ilk.year, ilk.month
        return (son["yil"] + 1, 1) if son["ay"] == 12 else (son["yil"], son["ay"] + 1)

    def olustur():
        sv.muhasebelestir()  # ilk ay, yevmiyedeki en eski kayıttan bulunur
        y, a = sonraki()
        if not onay(w, f"{a:02d}/{y} e-Defteri (yevmiye + büyük defter) oluşturulsun mu?\n\n"
                       "Oluşturulan aya artık kayıt yapılamaz ve o ayın belgeleri değiştirilemez."):
            return
        r = hata(w, sv.edefter_olustur, y, a)
        if r:
            bilgi(w, f"{a:02d}/{y} e-Defteri oluşturuldu: madde {r['ilk']}-{r['son']}, {r['satir']} satır."
                  + (f"\n\nDosyalar: {r['klasor']}\nMali mühürle imzalanıp beratı alınmak üzere entegratörünüze "
                     "yükleyin." if r["klasor"] else "\n\nBu ayda kayıt yok; dosya yazılmadı, ay kapatıldı."))
            page.refresh()
        return r

    def geri_al():
        r = page.grid.current()
        if r and onay(w, f"{r['donem']} e-Defteri geri alınsın mı? Ay yeniden kayda açılır.\n"
                         "GİB'e / entegratöre yüklenmiş defter geri alınmamalıdır."):
            if hata(w, sv.edefter_geri_al, r["yil"], r["ay"]):
                page.refresh()

    def klasor():
        r = page.grid.current()
        if r and r["yevmiye_yol"]:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(r["yevmiye_yol"])))

    def rows():
        out = db.q("SELECT e.*, k.ad_soyad olusturan FROM edefter e LEFT JOIN kullanici k ON k.id = e.kullanici_id "
                   "ORDER BY e.yil DESC, e.ay DESC")
        for r in out:
            r["donem"] = f"{r['ay']:02d}/{r['yil']}"
            r["maddeler"] = f"{r['ilk_madde']} - {r['son_madde']}" if r["satir"] else "(kayıt yok)"
            r["dosya"] = os.path.basename(r["yevmiye_yol"]) if r["yevmiye_yol"] else ""
        return out
    page = ListPage("e-Defter (XBRL-GL yevmiye ve büyük defter; oluşturulan ay kayda kapanır)", [
        ("Dönem", "donem", "t"), ("Madde No", "maddeler", "t"), ("Satır", "satir", "n"), ("Borç", "borc", "tl"),
        ("Alacak", "alacak", "tl"), ("Yevmiye Dosyası", "dosya", "t"), ("Oluşturan", "olusturan", "t"),
        ("Oluşturma", "olusturma", "d")], rows,
        [("Sonraki Ayı Oluştur", "📚", olustur), ("Klasörü Aç", "📂", klasor,
                                                 lambda r: None if r["yevmiye_yol"] else "Bu ay için dosya yok."),
         ("Son Ayı Geri Al", "↩️", geri_al, lambda r: None)], on_open=lambda r: klasor())
    return page


def doviz_dialog(win):
    dovizli = [(f"{b['banka']} - {b['iban'][-7:]} ({b['doviz']})", b["id"])
               for b in db.q("SELECT id, banka, iban, doviz FROM banka_hesap WHERE doviz <> 'TRY' ORDER BY doviz, id")]
    if not dovizli:
        return bilgi(win, "Dövizli banka hesabı tanımlı değil.")
    v = FormDialog.ask(win, "Döviz Alım / Satım", [
        ("islem", "İşlem:", "c", [("Döviz Alış (TL → döviz)", "Alış"), ("Döviz Satış (döviz → TL)", "Satış")]),
        ("doviz_hesap", "Dövizli Banka Hesabı:", "c", dovizli), ("tl_hesap", "TL Kasa / Banka:", "c", hesaplar()),
        ("doviz_tutar", "Döviz Tutarı *:", "m"), ("kur", "İşlem Kuru (₺) *:", "m"), ("tarih", "Tarih:", "d"),
        ("aciklama", "Açıklama:", "t")])
    if not v:
        return
    tl_hesap = (v["tl_hesap"].split(":")[0], int(v["tl_hesap"].split(":")[1]))
    r = hata(win, sv.doviz_alim_satim, v["islem"], tl_hesap, v["doviz_hesap"], v["doviz_tutar"], v["kur"], v["tarih"],
             v["aciklama"])
    if r:
        bilgi(win, f"Döviz {v['islem'].lower()} fişi kaydedildi: {r[0]} (TL karşılığı {tl(r[1])})")
        win.refresh_current()
    return r


def donem_araligi(donem, bugun=None):
    """Kayıtlı rapor dönemleri göreli tutulur; her açılışta bugüne göre aralık verir."""
    b = bugun or date.today()
    ay1 = b.replace(day=1)
    onceki = (ay1 - timedelta(days=1)).replace(day=1)
    return {"bu_ay": (ay1, b), "gecen_ay": (onceki, ay1 - timedelta(days=1)), "bu_yil": (date(b.year, 1, 1), b),
            "gecen_yil": (date(b.year - 1, 1, 1), date(b.year - 1, 12, 31)),
            "son_30": (b - timedelta(days=29), b)}.get(donem)


DONEMLER = [("Bu Yıl", "bu_yil"), ("Bu Ay", "bu_ay"), ("Geçen Ay", "gecen_ay"), ("Geçen Yıl", "gecen_yil"),
            ("Son 30 Gün", "son_30"), ("Özel Aralık", None)]


class PivotPage(QWidget):
    """Pivot rapor tasarımcısı: kaynak, satır / sütun alanı, değer ve dönem seçilir; sonuç Excel'e aktarılabilir."""

    def __init__(self, win):
        super().__init__()
        self.win, self._sorgu = win, None
        lay = QVBoxLayout(self)
        g, f = box("Rapor Tasarımı", QGridLayout)
        self.kaynak = combo([(v[0], k) for k, v in sv.PIVOT_KAYNAKLARI.items()])
        self.satir, self.sutun, self.deger = QComboBox(), QComboBox(), QComboBox()
        self.donem = combo(DONEMLER)
        self.bas, self.bit = date_edit(date(date.today().year, 1, 1)), date_edit()
        for i, (ad, w) in enumerate((("Veri Kaynağı:", self.kaynak), ("Satır Alanı:", self.satir),
                                     ("Sütun Alanı:", self.sutun), ("Değer:", self.deger))):
            f.addWidget(QLabel(ad), 0, i * 2)
            f.addWidget(w, 0, i * 2 + 1)
        f.addWidget(QLabel("Dönem:"), 1, 0); f.addWidget(self.donem, 1, 1)
        f.addWidget(QLabel("Başlangıç:"), 1, 2); f.addWidget(self.bas, 1, 3)
        f.addWidget(QLabel("Bitiş:"), 1, 4); f.addWidget(self.bit, 1, 5)
        f.addWidget(hrow(button("Raporu Oluştur", "▶️", self.olustur), button("Özel Rapor Olarak Kaydet", "⭐", self.kaydet),
                         button("Excel'e Aktar", "📊", lambda: self.win.export())), 1, 6, 1, 2)
        lay.addWidget(g)
        g2, l2 = box("Sonuç")
        self.baslik = QLabel("Alanları seçip 'Raporu Oluştur'a basın.")
        self.grid = Grid([])
        l2.addWidget(self.baslik)
        l2.addWidget(self.grid)
        lay.addWidget(g2, 1)
        self.kaynak.currentIndexChanged.connect(self._alanlar)
        self.donem.currentIndexChanged.connect(self._donem)
        self._alanlar()
        self._donem()

    def _alanlar(self):
        _, _, _, alanlar, degerler = sv.PIVOT_KAYNAKLARI[self.kaynak.currentData()]
        for cb, ogeler in ((self.satir, [(v[0], k) for k, v in alanlar.items()]),
                           (self.sutun, [("— Yok —", None)] + [(v[0], k) for k, v in alanlar.items()]),
                           (self.deger, [(v[0], k) for k, v in degerler.items()])):
            cb.clear()
            for ad, k in ogeler:
                cb.addItem(ad, k)

    def _donem(self):
        aralik = donem_araligi(self.donem.currentData())
        for e in (self.bas, self.bit):
            e.setEnabled(aralik is None)
        if aralik:
            self.bas.setDate(QDate(aralik[0]))
            self.bit.setDate(QDate(aralik[1]))

    def tanim(self):
        return {"kaynak": self.kaynak.currentData(), "satir": self.satir.currentData(), "sutun": self.sutun.currentData(),
                "deger": self.deger.currentData(), "donem": self.donem.currentData()}

    def uygula(self, t):
        """Kayıtlı tasarımı ekrana yükleyip raporu oluşturur."""
        for cb, k in ((self.kaynak, "kaynak"), (self.satir, "satir"), (self.sutun, "sutun"), (self.deger, "deger"),
                      (self.donem, "donem")):
            i = cb.findData(t.get(k))
            if i >= 0:
                cb.setCurrentIndex(i)
        return self.olustur()

    def olustur(self):
        t = self.tanim()
        r = hata(self, sv.pivot, t["kaynak"], t["satir"], t["deger"], self.bas.date().toPython(),
                 self.bit.date().toPython(), t["sutun"])
        if r:
            self.grid.cols = r["kolonlar"]
            self.grid.setColumnCount(len(r["kolonlar"]) + 1)
            self.grid.setHorizontalHeaderLabels(["Sıra"] + [c[0] for c in r["kolonlar"]])
            self.grid.PARCA = max(len(r["satirlar"]), 1)  # toplam satırı (sonda) kalın yazılabilsin diye hepsi yüklenir
            self.grid.load(r["satirlar"])
            if r["satirlar"]:  # son satır toplam
                for c in range(self.grid.columnCount()):
                    it = self.grid.item(len(r["satirlar"]) - 1, c)
                    if it:
                        fnt = it.font(); fnt.setBold(True); it.setFont(fnt)
                self.grid.resizeColumnsToContents()  # kalın toplam satırı kesilmesin
            self.baslik.setText(f"{r['baslik']}  —  {len(r['satirlar']) - 1} satır")
        return r

    def kaydet(self):
        ad, ok = QInputDialog.getText(self, "Özel Rapor", "Rapor adı (aynı ad varsa üzerine yazılır):")
        if not ok:
            return
        paylas = onay(self, "Rapor diğer kullanıcılarla paylaşılsın mı?\n(Hayır: yalnız siz görürsünüz)")
        if hata(self, sv.ozel_rapor_kaydet, ad, self.tanim(), paylas):
            bilgi(self, f"'{ad.strip()}' Özel Raporlarım'a kaydedildi.")
            return True

    def refresh(self):
        pass


def ozel_raporlarim(w):
    def ac(r):
        p = w.open("Pivot Rapor Tasarımcısı")
        return p and p.uygula(r["tanim_"])

    def sil():
        r = page.grid.current()
        if r and onay(w, f"'{r['ad']}' raporu silinsin mi?") and hata(w, sv.ozel_rapor_sil, r["id"]):
            page.refresh()
    page = ListPage("Özel Raporlarım (çift tıkla: raporu aç)", [
        ("Rapor Adı", "ad", "t"), ("Kaynak", "kaynak_ad", "t"), ("Paylaşım", "paylasim", "t"), ("Sahibi", "sahip", "t"),
        ("Oluşturma", "olusturma", "d")], sv.ozel_raporlar,
        [("Raporu Aç", "▶️", lambda: page.grid.current() and ac(page.grid.current()), lambda r: None),
         ("Yeni Pivot Rapor", "🧩", lambda: w.open("Pivot Rapor Tasarımcısı")),
         ("Sil", "❌", sil, lambda r: None)], on_open=ac)
    return page


def hesaplar(doviz=False, pos=False):
    """Finans fişlerinde seçilebilen hesaplar: 'K:1' / 'B:3' / 'P:2'. doviz=True: dövizli banka hesapları da (kur ile);
    pos=True: kredi kartı tahsilatı için aktif POS'lar."""
    return ([(f"Kasa: {k['ad']}", f"K:{k['id']}") for k in db.q("SELECT id, ad FROM kasa")] +
            ([(f"POS (kredi kartı): {p['ad']}", f"P:{p['id']}") for p in db.q(
                "SELECT id, ad FROM pos_tanim WHERE aktif = 1 ORDER BY ad")] if pos else []) +
            [(f"Banka: {b['banka']} - {b['iban'][-7:]}" + ("" if b["doviz"] == "TRY" else f" ({b['doviz']})"),
              f"B:{b['id']}")
             for b in db.q("SELECT id, banka, iban, doviz FROM banka_hesap" + ("" if doviz else " WHERE doviz = 'TRY'")
                           + " ORDER BY CASE WHEN doviz = 'TRY' THEN 0 ELSE 1 END, id")])


def bar(label, value, maximum, color, text):
    """Tasarımdaki yatay çubuk satırı (ürün grupları, nakit akışı)."""
    p = QProgressBar()
    p.setRange(0, max(int(maximum), 1))
    p.setValue(max(int(value), 0))
    p.setTextVisible(False)
    p.setFixedHeight(12)
    p.setStyleSheet(f"QProgressBar::chunk {{ background: {color}; }}")
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.addWidget(QLabel(label), 0, 0)
    t = QLabel(f"<b>{text}</b>")
    t.setAlignment(Qt.AlignRight)
    g.addWidget(t, 0, 1)
    g.addWidget(p, 1, 0, 1, 2)
    return w


def clear(layout):
    while layout.count():
        w = layout.takeAt(0).widget()
        if w:
            w.hide()  # silinene kadar yenisinin altında görünmesin
            w.deleteLater()


# --- Ortak diyaloglar --------------------------------------------------------
def finans_dialog(win, tur="Tahsilat", cari_id=None, hesap=None):
    v = FormDialog.ask(win, f"{tur} Fişi", [
        ("tur", "Fiş Türü:", "c", ["Tahsilat", "Ödeme"]),
        ("hesap", "Kasa / Banka / POS:", "c", hesaplar(doviz=True, pos=True)),
        ("cari_id", "Cari Hesap:", "c", [("— Cari yok —", None)] +
         [(f"{c['kod']} - {c['unvan']}", c["id"]) for c in db.q("SELECT id, kod, unvan FROM cari ORDER BY kod")]),
        ("tarih", "Tarih:", "d"), ("tutar", "Tutar (hesabın para birimi) *:", "m"),
        ("kur", "Kur (dövizli hesap; boş = fiş tarihindeki kur):", "m"), ("aciklama", "Açıklama:", "t")],
        {"tur": tur, "cari_id": cari_id, "hesap": hesap})
    if v:
        tip, hid = v["hesap"].split(":")
        if tip == "P" and v["tur"] != "Tahsilat":
            return bilgi(win, "POS yalnız tahsilatta kullanılır.")
        no = hata(win, sv.pos_tahsilat, int(hid), v["tutar"], v["tarih"], v["cari_id"], v["aciklama"]) if tip == "P" \
            else hata(win, sv.finans_fis, v["tur"], tip, int(hid), v["tutar"], v["tarih"], v["cari_id"], v["aciklama"],
                      None, v["kur"])
        if no:
            bilgi(win, f"{v['tur']} fişi kaydedildi: {no}")
            win.refresh_current()


def ekstre(win, title, sql, id):
    rows = db.q(sql, id)
    Picker(win, title, [("Tarih", "tarih", "d"), ("Belge No", "belge_no", "t"), ("Açıklama", "aciklama", "t"),
                        ("Borç / Giriş", "borc", "tl"), ("Alacak / Çıkış", "alacak", "tl"),
                        ("Bakiye", "bakiye", "tl")], rows).exec()


CARI_EKSTRE = """SELECT tarih, belge_no, aciklama, borc, alacak,
    SUM(borc - alacak) OVER (ORDER BY tarih, id) bakiye FROM cari_hareket WHERE cari_id = ? ORDER BY tarih, id"""


def cari_form(win, row=None):
    v = FormDialog.ask(win, "Cari Kart" if row else "Yeni Cari Kart", [
        ("kod", "Cari Kodu *:", "t"), ("unvan", "Cari Unvanı *:", "t"),
        ("tur", "Cari Türü:", "c", ["Müşteri (Alıcı)", "Tedarikçi (Satıcı)"]),
        ("telefon", "Telefon:", "t"), ("sehir", "Şehir:", "t"), ("ilce", "İlçe:", "t"), ("adres", "Adres:", "t"),
        ("vergi_dairesi", "Vergi Dairesi:", "t"), ("vergi_no", "Vergi No (VKN / TCKN):", "t"),
        ("e_fatura_etiket", "e-Fatura Posta Kutusu (boş: e-Arşiv):", "t"),
        ("e_irsaliye_etiket", "e-İrsaliye Posta Kutusu:", "t"), ("eposta", "E-posta:", "t"),
        ("fiyat_listesi_id", "Fiyat Listesi:", "c", [("— Yok (stok kartı fiyatı) —", None)] + [
            (f"{r['ad']} ({'Satış' if r['tip'] == 'S' else 'Alış'})", r["id"])
            for r in db.q("SELECT id, ad, tip FROM fiyat_listesi WHERE aktif = 1 ORDER BY ad")]),
        ("grup_id", "Cari Grubu:", "c", [("— Grupsuz —", None)] + [
            (r["ad"], r["id"]) for r in db.q("SELECT id, ad FROM cari_grup ORDER BY ad")]),
        ("risk_limiti", "Risk Limiti (₺):", "m"), ("aktif", "Durum:", "c", [("Aktif", True), ("Pasif", False)])], row)
    if v and hata(win, sv.gerekli, "Cari Hesaplar - Cari Kartlar", "guncelleme" if row else "yazma"):
        if hata(win, db.save, "cari", v, row and row["id"]):
            sv.log("Cari Hesaplar", v["kod"], "Cari Kart Kaydedildi", "Kaydedildi")
            win.refresh_current()


def stok_form(win, row=None):
    v = FormDialog.ask(win, "Stok Kartı" if row else "Yeni Stok Kartı", [
        ("kod", "Stok Kodu *:", "t"), ("ad", "Ürün Adı *:", "t"),
        ("kategori", "Kategori:", "c", ["Hammadde", "Yedek Parça", "Sarf Malzeme", "Makine", "Otomasyon"]),
        ("birim", "Birim:", "c", ["Adet", "Kutu", "Kg", "Metre", "Litre"]),
        ("kritik", "Kritik Seviye:", "m"), ("birim_maliyet", "Birim Maliyet (₺):", "m"),
        ("satis_fiyati", "Satış Fiyatı (₺):", "m"), ("kdv", "KDV %:", "c", [("20", 20), ("10", 10), ("1", 1), ("0", 0)]),
        ("barkod", "Barkod:", "t"), ("lot_takip", "Lot / Seri Takibi:", "c", [("Hayır", False), ("Evet", True)])], row)
    if v and hata(win, sv.gerekli, "Stok & Depo - Stok Kartları", "guncelleme" if row else "yazma") \
            and hata(win, sv.lot_takip_kontrol, row and row["id"], v["lot_takip"]):
        if hata(win, db.save, "stok", v, row and row["id"]):
            sv.log("Stok & Depo", v["kod"], "Stok Kartı Kaydedildi", "Güncellendi")
            win.refresh_current()


def birim_dialog(win, stok):
    """Stokun ana birim dışındaki birimleri: aynı adla katsayı girilirse güncellenir, 0 girilirse silinir."""
    if not stok:
        return bilgi(win, "Önce bir stok seçin.")
    tanimli = sv.stok_birimleri(stok["id"])
    liste = "\n".join(f"  1 {ad} = {float(k):g} {stok['birim']}" for ad, k in tanimli[1:]) or "  (yok)"
    v = FormDialog.ask(win, f"{stok['kod']} - Birimler (ana birim: {stok['birim']})", [
        ("birim", f"Tanımlı birimler:\n{liste}\n\nBirim Adı *:", "c", [(b, b) for b in ("Koli", "Kutu", "Paket", "Palet", "Düzine", "Adet", "Kg",
                                                         "Ton", "Metre", "Litre")]),
        ("katsayi", f"Katsayı (1 birim = ? {stok['birim']}; 0 = sil) *:", "m"), ("barkod", "Birim Barkodu:", "t")])
    if v and hata(win, sv.stok_birim_kaydet, stok["id"], v["birim"], v["katsayi"], v["barkod"]):
        bilgi(win, f"{v['birim']} birimi {'silindi' if not v['katsayi'] else 'kaydedildi'}.")
        return True


def toplu_fatura_dialog(win):
    cariler = [("Tüm müşteriler", None)] + [(f"{r['kod']} - {r['unvan']}", r["id"]) for r in db.q(
        """SELECT DISTINCT c.id, c.kod, c.unvan FROM v_irsaliye i JOIN cari c ON c.id = i.cari_id
           WHERE i.tip = 'S' AND i.durum <> N'Faturalandı' ORDER BY c.kod""")]
    v = FormDialog.ask(win, "Toplu Fatura Kes (faturalanmamış satış irsaliyeleri)", [
        ("tarih", "Fatura Tarihi:", "d"), ("son_tarih", "Bu tarihe kadarki irsaliyeler:", "d"),
        ("cari_id", "Cari:", "c", cariler),
        ("birlestir", "Gruplama:", "c", [("Cari ve depo başına tek fatura", True), ("Her irsaliyeye ayrı fatura", False)]),
        ("vade_gun", "Vade (gün):", "m")], {"vade_gun": 30})
    if not v:
        return
    sonuc = hata(win, sv.toplu_fatura, v["tarih"], v["son_tarih"], v["cari_id"], v["birlestir"], int(v["vade_gun"] or 0))
    if sonuc:
        kesilen, hatalar = sonuc
        metin = f"{len(kesilen)} fatura kesildi, toplam {tl(sum(t for _, _, t in kesilen))}."
        metin += "".join(f"\n• {no}: {', '.join(n)}" for no, n, _ in kesilen[:15])
        if hatalar:
            metin += f"\n\nKesilemeyen {len(hatalar)} grup:" + "".join(f"\n• {', '.join(n)}: {e}" for n, e in hatalar)
        bilgi(win, metin)
        win.refresh_current()
    return sonuc


def stok_sec(win, title="Stok Rehberi (F10)"):
    return Picker.ask(win, title, STOK_COLS + [("Satış Fiyatı", "satis_fiyati", "tl")],
                      db.q("SELECT * FROM v_stok ORDER BY kod"))


def transfer_dialog(win, stok_id=None):
    v = FormDialog.ask(win, "Depolar Arası Sevk", [
        ("stok_id", "Stok:", "c", [(f"{s['kod']} - {s['ad']}", s["id"]) for s in db.q("SELECT id, kod, ad FROM stok ORDER BY kod")]),
        ("kaynak", "Çıkış Deposu:", "c", depolar()), ("hedef", "Giriş Deposu:", "c", depolar(hepsi=True)),
        ("miktar", "Miktar *:", "m"), ("tarih", "Tarih:", "d"), ("lot", "Lot / Seri No (takipli stokta):", "t")],
        {"stok_id": stok_id})
    if v and (no := hata(win, sv.depo_transfer, v["stok_id"], v["kaynak"], v["hedef"], v["miktar"], v["tarih"], v.get("lot"))):
        bilgi(win, f"Transfer fişi kaydedildi: {no}")
        win.refresh_current()


def sayim_dialog(win):
    v = FormDialog.ask(win, "Stok Sayım ve Fark Fişi", [
        ("stok_id", "Stok:", "c", [(f"{s['kod']} - {s['ad']}", s["id"]) for s in db.q("SELECT id, kod, ad FROM stok ORDER BY kod")]),
        ("depo_id", "Depo:", "c", depolar()), ("sayilan", "Sayılan Miktar *:", "m"), ("tarih", "Tarih:", "d"),
        ("lot", "Lot / Seri No (takipli stokta):", "t")])
    if v:
        no = hata(win, sv.sayim_fisi, v["stok_id"], v["depo_id"], v["sayilan"], v["tarih"], v.get("lot"))
        bilgi(win, f"Fark fişi kaydedildi: {no}" if no else "Sayım ile sistem miktarı aynı; fark yok.")
        win.refresh_current()


def kullanici_form(win):
    if not hata(win, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "yazma"):
        return
    v = FormDialog.ask(win, "Yeni Kullanıcı", [
        ("kullanici_adi", "Kullanıcı Adı *:", "t"), ("ad_soyad", "Ad Soyad *:", "t"), ("sifre", "Şifre *:", "p"),
        ("rol_id", "Rol:", "c", [(r["ad"], r["id"]) for r in db.q("SELECT id, ad FROM rol")]),
        ("sube_id", "Şube:", "c", [(s["ad"], s["id"]) for s in db.q("SELECT id, ad FROM sube")])])
    if v:
        try:
            sv.sifre_kontrol(v["sifre"])
        except ValueError as e:
            return bilgi(win, str(e))
        v["sifre_hash"] = sv.hash_pw(v.pop("sifre"))
        if hata(win, db.save, "kullanici", v):
            sv.log("Sistem", v["kullanici_adi"], "Yeni kullanıcı tanımlandı", "Kaydedildi")
            win.refresh_current()


def kullanici_listesi(win):
    def sifirla():
        k = lp.grid.current()
        if not k:
            return bilgi(win, "Önce listeden bir kullanıcı seçin.")
        if not hata(win, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "guncelleme"):
            return
        v = FormDialog.ask(win, f"Şifre Sıfırla - {k['kullanici_adi']} ({k['ad_soyad']})",
                           [("yeni", "Geçici Şifre *:", "p"), ("tekrar", "Geçici Şifre (Tekrar) *:", "p")])
        if v:
            if v["yeni"] != v["tekrar"]:
                return bilgi(win, "Şifreler eşleşmiyor.")
            if hata(win, sv.sifre_sifirla, k["id"], v["yeni"]):
                bilgi(win, f"{k['kullanici_adi']} şifresi sıfırlandı. Kullanıcı ilk girişte yeni şifre belirleyecek.")
                lp.refresh()

    def aktiflik():
        k = lp.grid.current()
        if not k:
            return bilgi(win, "Önce listeden bir kullanıcı seçin.")
        aktif = k["durum"] != "Aktif"
        soru = (f"{k['kullanici_adi']} ({k['ad_soyad']}) tekrar aktif edilsin mi?" if aktif else
                f"{k['kullanici_adi']} ({k['ad_soyad']}) pasife alınsın mı?\nGiriş yapamaz; kayıtları ve geçmiş işlemleri korunur.")
        if onay(win, soru) and hata(win, sv.kullanici_aktif, k["id"], aktif):
            lp.refresh()

    def windows():
        k = lp.grid.current()
        if not k:
            return bilgi(win, "Önce listeden bir kullanıcı seçin.")
        v = FormDialog.ask(win, f"Kurumsal Giriş (SSO) - {k['kullanici_adi']}",
                           [("hesap", "Windows Hesabı (ALAN\\kullanıcı, boş = kaldır):", "t")],
                           {"hesap": k["windows_hesap"] or ""})
        if v and hata(win, sv.windows_bagla, k["id"], v.get("hesap")):
            lp.refresh()

    lp = ListPage("Kullanıcı Listesi", [("Kullanıcı Adı", "kullanici_adi", "t"), ("Ad Soyad", "ad_soyad", "t"),
                                        ("Rol", "rol", "t"), ("Şube", "sube", "t"), ("Şifre", "sifre", "t"),
                                        ("Windows Hesabı", "windows_hesap", "t"), ("Durum", "durum", "st")],
                  lambda: db.q("""SELECT k.id, k.kullanici_adi, k.ad_soyad, r.ad rol, s.ad sube, k.windows_hesap,
                                         CASE WHEN k.sifre_degismeli = 1 THEN N'Değişmeli' ELSE N'Güncel' END sifre,
                                         CASE WHEN k.aktif = 1 THEN N'Aktif' ELSE N'Pasif' END durum
                                  FROM kullanici k JOIN rol r ON r.id = k.rol_id LEFT JOIN sube s ON s.id = k.sube_id"""),
                  [("Yeni Kullanıcı", "➕", lambda: kullanici_form(win)), ("Şifre Sıfırla", "🔑", sifirla),
                   ("Windows Hesabı", "🪪", windows), ("Pasife Al / Aktif Et", "⏯️", aktiflik)])
    return lp


def sifre_dialog(win, baslik="Şifre Değiştir"):
    v = FormDialog.ask(win, baslik, [("eski", "Mevcut Şifre *:", "p"), ("yeni", "Yeni Şifre *:", "p"),
                                               ("tekrar", "Yeni Şifre (Tekrar) *:", "p")])
    if v:
        if v["yeni"] != v["tekrar"]:
            return bilgi(win, "Yeni şifreler eşleşmiyor.")
        if hata(win, sv.sifre_degistir, v["eski"], v["yeni"]):
            bilgi(win, "Şifreniz değiştirildi.")
            return True


def profil_sayfasi(w):
    u = sv.kullanici or {}
    depolar_ = [r["ad"] for r in db.q("""SELECT d.ad FROM kullanici_depo kd JOIN depo d ON d.id = kd.depo_id
                                         WHERE kd.kullanici_id = ? ORDER BY d.ad""", u.get("id") or 0)]

    def duzenle():
        ad, ok = QInputDialog.getText(w, "Profil", "Ad Soyad:", text=sv.kullanici["ad_soyad"])
        if ok and hata(w, sv.profil_guncelle, ad):
            bilgi(w, "Profiliniz güncellendi. Üst bilgi çubuğu bir sonraki girişte yenilenir.")
            page.refresh()
    page = ListPage(f"Kullanıcı Profili: {u.get('ad_soyad')} ({u.get('kullanici_adi')}) · Rol: {u.get('rol')} · "
                    f"Şube: {u.get('sube') or '-'} · Depolar: {', '.join(depolar_) or 'tümü'}  —  son işlemleriniz", [
        ("Tarih", "tarih", "d"), ("Modül", "modul", "t"), ("Belge / Kayıt", "belge", "t"), ("İşlem", "islem", "t"),
        ("Durum", "durum", "t")],
        lambda: db.q("SELECT TOP 200 * FROM islem_log WHERE kullanici_id = ? ORDER BY id DESC", u.get("id") or 0),
        [("Ad Soyad Değiştir", "✏️", duzenle), ("Şifre Değiştir", "🔑", lambda: sifre_dialog(w))])
    return page


def hakkinda(w):
    def kopyala():
        QApplication.clipboard().setText("\n".join(f"{r['bilesen']}: {r['deger']}" for r in page.grid.rows))
        bilgi(w, "Sürüm bilgisi panoya kopyalandı.")
    page = ListPage("Lisans & Hakkında — KALEMRA ERP", [("Bileşen", "bilesen", "t"), ("Değer", "deger", "t")],
                    lambda: [{"bilesen": a, "deger": b} for a, b in sv.sistem_bilgisi()],
                    [("Bilgileri Kopyala", "📋", kopyala)])
    return page


def yedek(win):
    if onay(win, f"{db.DATABASE} veritabanının tam yedeği alınsın mı?"):
        yol = hata(win, sv.yedek_al)
        if yol:
            bilgi(win, f"Yedek alındı:\n{yol}")


def yedek_listesi(win):
    """Yedek geçmişi, elle yedek, geri yükleme ve otomatik yedek ayarı."""
    def fetch():
        return [{**y, "durum": "Mevcut" if y["var"] else "Dosya yok", "boyut_t": f"{y['boyut']:g} MB"}
                for y in sv.yedekler()]

    def al():
        yedek(win)
        lp.refresh()

    def yukle(yol):
        if not yol or not hata(win, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "silme"):
            return
        if not onay(win, f"{db.DATABASE} veritabanı şu yedekteki haline döndürülecek:\n{yol}\n\n"
                         "Yedekten sonra yapılan TÜM kayıtlar kaybolur ve açık bütün oturumlar kapanır. "
                         "Önce mevcut halin güvenlik yedeği alınır.\n\nDevam edilsin mi?"):
            return
        guvenlik = hata(win, sv.geri_yukle, yol)
        if guvenlik:
            bilgi(win, f"Geri yükleme tamamlandı. Önceki hal şu dosyada saklandı:\n{guvenlik}\n\n"
                       "Oturum kapatılıyor; yeniden giriş yapın.")
            win.logout(zorla=True)

    def dosyadan():
        yol, _ = QFileDialog.getOpenFileName(win, "Yedek Dosyası Seç", sv.param("yedek_klasoru"),
                                             "SQL Server Yedeği (*.bak)")
        yukle(yol.replace("/", "\\"))

    saat = sv.param("oto_yedek_saat")
    lp = ListPage("Yedekleme ve Geri Yükleme", [("Yedek Tarihi", "tarih", "d"), ("Dosya", "yol", "t"),
                                                ("Boyut", "boyut_t", "t"), ("Durum", "durum", "st")], fetch,
                  [("Yedek Al", "💾", al), ("Seçili Yedeğe Geri Dön", "⏪", lambda: yukle(lp.grid.current()["yol"]),
                                            lambda r: None if r["var"] else "Yedek dosyası artık yok."),
                   ("Dosyadan Geri Yükle", "📂", dosyadan),
                   ("Yedek Ayarları", "⚙️", lambda: win.open("Sistem Parametreleri"))])
    lp.setToolTip(f"Otomatik yedek: {'her ' + str(saat) + ' saatte bir (uygulama açıkken)' if saat else 'kapalı'}")
    return lp


def kur_dialog(win):
    kurlar = {k["doviz"]: k["kur"] for k in db.q("SELECT * FROM doviz_kur")}
    v = FormDialog.ask(win, "Kur Güncelle", [("USD", "USD (₺) *:", "m"), ("EUR", "EUR (₺) *:", "m")], kurlar)
    if v and all(hata(win, sv.kur_kaydet, d, k) for d, k in v.items()):  # kur geçmişine de yazılır
        win.refresh_current()


def banka_form(win, row=None):
    v = FormDialog.ask(win, "Banka Hesabı", [
        ("banka", "Banka Adı *:", "t"), ("sube", "Şube Adı:", "t"),
        ("tur", "Hesap Türü:", "c", ["TL Ticari Cari", "USD Döviz Hesabı", "EUR Döviz Hesabı", "POS Havuz Hesabı",
                                     "Kredi Ödeme Hesabı"]),
        ("iban", "IBAN *:", "t"), ("doviz", "Döviz:", "c", ["TRY", "USD", "EUR"]), ("blokeli", "Blokeli Tutar:", "m"),
        ("kmh_limit", "KMH (Eksi Bakiye) Limiti:", "m")], row)
    if v and hata(win, sv.gerekli, "Finans - Banka & Kasa", "guncelleme" if row else "yazma"):
        if hata(win, db.save, "banka_hesap", v, row and row["id"]):
            win.refresh_current()


def virman_dialog(win):
    v = FormDialog.ask(win, "Havale / EFT / Virman", [
        ("kaynak", "Çıkış Hesabı:", "c", hesaplar()), ("hedef", "Giriş Hesabı:", "c", hesaplar()),
        ("tutar", "Tutar (₺) *:", "m"), ("tarih", "Tarih:", "d"), ("aciklama", "Açıklama:", "t")])
    if v:
        k, h = [(x.split(":")[0], int(x.split(":")[1])) for x in (v["kaynak"], v["hedef"])]
        no = hata(win, sv.virman, k, h, v["tutar"], v["tarih"], v["aciklama"] or "Virman")
        if no:
            bilgi(win, f"Virman fişi kaydedildi: {no}")
            win.refresh_current()


# --- Belge ekranı: sipariş / irsaliye / fatura (satış & alış aynı tasarım) -----
def talep_engeli(t, islem):
    """Talep ekranı ve listesi için ortak kural: işlem yapılamıyorsa nedeni, yapılabiliyorsa None.
    t: onay_durum, kullanici_id (listede ayrıca durum) içeren satır; kaydedilmemişse None."""
    if not t:
        return "Önce talebi kaydedin."
    od = t["onay_durum"]
    if islem == "gonder":
        return None if od in ("Taslak", "Reddedildi") else f"Talep zaten '{od}' durumunda."
    if islem == "aktar":
        return None if t["durum"] in ("Onaylandı", "Kısmi Siparişleşti") else \
            f"Yalnızca onaylı ve tamamı siparişe dönmemiş talep aktarılır (durum: {t['durum']})."
    if od != "Onay Bekliyor":
        return "Yalnızca onay bekleyen talep onaylanır veya reddedilir."
    if not sv.yetkili(sv.TALEP_EKRAN, "onay"):
        return "Talep onaylama yetkiniz yok."
    if islem == "onayla" and t["kullanici_id"] == sv.kullanici["id"]:
        return "Kendi oluşturduğunuz talebi onaylayamazsınız."
    return None


def fatura_engeli(f, islem):
    """Fatura ekranı ve listesi için ortak kural: 'kesinlestir' | 'iptal'. f: durum, tip, iade; kaydedilmemişse None."""
    if not f:
        return "Önce faturayı kaydedin."
    if f["durum"] == "İptal":
        return "Fatura iptal edilmiş."
    ekran = sv._ekran(sv.belge_turu("fatura", f["iade"]), f["tip"])
    if islem == "kesinlestir":
        if f["durum"] != "Kaydedildi":
            return "Fatura zaten kesinleşmiş."
        return None if sv.yetkili(ekran, "yazma") else "Fatura kesinleştirme yetkiniz yok."
    if islem == "taksit":
        return None if sv.yetkili(ekran, "guncelleme") else "Taksit planı için güncelleme yetkiniz yok."
    if islem == "tahsilat":
        k = sv.kalem(f["no"], f["cari_id"])
        if not k or not k["kalan"] or k["yon"] != ("B" if (f["tip"] == "S") != bool(f["iade"]) else "A"):
            return "Faturanın ödenmemiş tutarı yok."
        return None if sv.yetkili("Finans - Banka & Kasa", "yazma") else "Tahsilat / ödeme yetkiniz yok."
    return None if sv.yetkili(ekran, "silme") else "Fatura iptal yetkiniz yok."


def taksit_dialog(win, no):
    plan = sv.taksitler(no)
    f = db.one("SELECT tarih, vade, genel_toplam FROM fatura WHERE no = ?", no)
    mevcut = "\n".join(f"{t['sira']}. {t['vade']:%d.%m.%Y}  {tl(t['tutar'])}  (kalan {tl(t['kalan'])})" for t in plan)
    v = FormDialog.ask(win, f"{no} - Taksit Planı ({tl(f['genel_toplam'])})", [
        ("adet", "Taksit Sayısı (1 = plan yok) *:", "m"), ("ilk_vade", "İlk Taksit Vadesi:", "d"),
        ("aralik", "Aralık (ay) *:", "m")],
        {"adet": len(plan) or 1, "ilk_vade": plan[0]["vade"] if plan else f["vade"] or f["tarih"], "aralik": 1})
    if v and hata(win, sv.taksit_kaydet, no, v["adet"], v["ilk_vade"], v["aralik"]):
        plan = sv.taksitler(no)
        bilgi(win, "Taksit planı:\n" + "\n".join(f"{t['sira']}. {t['vade']:%d.%m.%Y}  {tl(t['tutar'])}"
                                                 for t in plan) if plan else "Taksit planı kaldırıldı."
              + (f"\n\nÖnceki plan:\n{mevcut}" if mevcut and not plan else ""))
        return True


def tahsilat_dialog(win, no):
    """Seçili faturanın kalanını tahsil eder / öder; fiş önce bu faturayı kapatır."""
    f = db.one("SELECT * FROM v_fatura WHERE no = ?", no)
    k = sv.kalem(no, f["cari_id"])
    tur = "Tahsilat" if k["yon"] == "B" else "Ödeme"
    dvz = f.get("doviz") or "TRY"
    kalan = f"kalan {tl(k['kalan'])}" + (f" ≈ {num(k['kalan'] / f['kur'], 2)} {dvz}, fatura kuru {num(f['kur'], 4)}"
                                         if dvz != "TRY" else "")
    v = FormDialog.ask(win, f"{no} - {tur} ({f['unvan']})", [
        ("hesap", "Kasa / Banka / POS:" if tur == "Tahsilat" else "Kasa / Banka:", "c",
         hesaplar(doviz=True, pos=tur == "Tahsilat")), ("tutar", f"Tutar ({kalan}) *:", "m"),
        ("kur", "Kur (dövizli hesap ya da dövizli fatura işlem kuru; boş = güncel):" if dvz != "TRY" else
         "Kur (dövizli hesap; boş = güncel):", "m"), ("tarih", "Tarih:", "d"),
        ("aciklama", "Açıklama:", "t")], {"tutar": k["kalan"], "aciklama": f"{no} {tur.lower()}ı"})
    if not v:
        return False
    tip, hid = v["hesap"].split(":")
    fis = hata(win, sv.pos_tahsilat, int(hid), v["tutar"], v["tarih"], f["cari_id"], v["aciklama"], no) \
        if tip == "P" else hata(win, sv.finans_fis, tur, tip, int(hid), v["tutar"], v["tarih"], f["cari_id"],
                                v["aciklama"], no, v["kur"])
    if fis:
        kf = db.one("SELECT no, tutar FROM kur_farki WHERE odeme_no = ?", fis)
        bilgi(win, f"{tur} fişi kaydedildi: {fis}" + (
            f"\nKur farkı belgesi: {kf['no']} ({tl(kf['tutar'])}, {'lehimize' if kf['tutar'] > 0 else 'aleyhimize'})"
            if kf else ""))
    return bool(fis)


def fatura_islem(win, islem, no):
    """Kesinleştir / İptal Et / Taksit / Tahsilat: onay, neden ya da form sorar; başarıda True."""
    if islem == "kesinlestir":
        return onay(win, f"{no} kesinleştirilsin mi?\nKesinleşen fatura düzenlenemez; düzeltme yalnızca iptal ya da "
                         "iade faturasıyla yapılır.") and bool(hata(win, sv.fatura_kesinlestir, no))
    if islem == "taksit":
        return bool(taksit_dialog(win, no))
    if islem == "tahsilat":
        return tahsilat_dialog(win, no)
    k = sv.kalem(no)
    serbest = (f"\n{tl(k['kapanan'])} tutarında eşleşmiş ödeme serbest kalır ve carinin diğer açık kalemlerine eşlenir."
               if k and k["kapanan"] else "")
    neden, ok = QInputDialog.getText(win, f"{no} - Fatura İptali",
                                     "İptal nedeni (stok ve cari hareketleri ters kayıtla kapatılır):" + serbest)
    return ok and bool(hata(win, sv.fatura_iptal, no, neden))


class BelgePage(QWidget):
    COLS =["Stok Kodu", "Ürün Açıklaması", "Miktar", "Birim", "Birim Fiyat", "İsk. %", "KDV %", "KDV Tutarı", "Net Tutar"]
    EDITABLE = {0, 2, 3, 4, 5, 6}

    def __init__(self, win, tip, tablo="fatura", iade=False):
        super().__init__()
        self.win, self.tip, self.tablo, self.iade, self.cari_id, self._busy = win, tip, tablo, iade, None, False
        self.stok_ids, self.links = [], []  # satır başına stok id ve kaynak belge bağlantısı
        if tablo in ("irsaliye", "fatura"):
            self.COLS, self.EDITABLE = self.COLS + ["Lot / Seri"], self.EDITABLE | {9}
        S, F, T = tip == "S", tablo == "fatura", tablo == "talep"
        self.tur_ = sv.belge_turu(tablo, iade)
        self.ad = sv.BELGE_AD[self.tur_, tip]
        kisa = self.ad.split()[-1]  # Faturası / Siparişi / İrsaliyesi / Talebi
        kisa = {"Faturası": "Fatura", "Siparişi": "Sipariş", "İrsaliyesi": "İrsaliye", "Talebi": "Talep",
                "Teklifi": "Teklif"}[kisa]
        lay = QVBoxLayout(self)

        g, f = box("Fatura Üst Bilgileri" if F and S and not iade else f"{self.ad} Üst Bilgileri", QGridLayout)
        self.cari_kod = QLineEdit()
        self.cari_kod.editingFinished.connect(self.cari_bul)
        dots = QToolButton(text="...")
        dots.clicked.connect(self.cari_sec)
        self.unvan = QLineEdit(readOnly=True)
        self.no, self.belge = QLineEdit(readOnly=True), QLineEdit()
        self.tarih, self.vade = date_edit(), date_edit(date.today() + timedelta(days=30))
        self.depo = combo(depolar())
        self.doviz = combo([("TRY (₺)", "TRY"), ("USD ($)", "USD"), ("EUR (€)", "EUR")] if F and not iade
                           else [("TRY (₺)", "TRY")])
        self.kur = QLineEdit(placeholderText="Kur (₺)")
        self.kur.setMaximumWidth(110)
        self.doviz.currentIndexChanged.connect(self._doviz_degisti)
        self.kur.editingFinished.connect(self._recalc)
        self.odeme = combo(["30 Gün Vadeli Havale", "Peşin", "60 Gün Vadeli", "Çek", "30 Gün Vadeli"])
        self.tur = combo(["Toptan Satış Faturası", "Perakende Satış Faturası", "İhracat Faturası"])
        self.durum = QLabel()
        f.addWidget(QLabel("Cari Kodu:" if S else "Önerilen Tedarikçi:" if T else "Tedarikçi Kodu:"), 0, 0)
        f.addWidget(hrow(self.cari_kod, dots), 0, 1)
        f.addWidget(QLabel("Müşteri Unvanı:" if S else "Tedarikçi Unvanı:"), 0, 2)
        f.addWidget(self.unvan, 0, 3, 1, 3)
        f.addWidget(self.durum, 0, 6)
        f.addWidget(QLabel(f"{kisa} No:"), 1, 0); f.addWidget(self.no, 1, 1)
        f.addWidget(QLabel(f"{kisa} Tarihi:"), 1, 2); f.addWidget(self.tarih, 1, 3)
        if tablo != "irsaliye":
            f.addWidget(QLabel({"fatura": "Vade Tarihi:", "siparis": "Teslim Tarihi:", "talep": "İhtiyaç Tarihi:",
                                "teklif": "Geçerlilik Tarihi:"}[tablo]), 1, 4)
            f.addWidget(self.vade, 1, 5)
        f.addWidget(QLabel("Depo Seçimi:" if S else "Hedef Depo:"), 2, 2); f.addWidget(self.depo, 2, 3)
        if F:
            f.addWidget(QLabel("İade Edilen Fatura:" if iade else "Belge No:" if S else "İrsaliye No:"), 2, 0)
            f.addWidget(self.belge, 2, 1)
            f.addWidget(QLabel("Döviz:"), 3, 0); f.addWidget(hrow(self.doviz, self.kur), 3, 1)
        elif tablo == "teklif" and not S:
            f.addWidget(QLabel("Tedarikçi Teklif No:"), 2, 0); f.addWidget(self.belge, 2, 1)
        if tablo in ("fatura", "siparis", "teklif"):
            f.addWidget(QLabel("Ödeme Şartı:"), 3, 2); f.addWidget(self.odeme, 3, 3)
        if F and S and not iade:
            f.addWidget(QLabel("Fatura Türü:"), 2, 4); f.addWidget(self.tur, 2, 5)
        self.tur.currentTextChanged.connect(self._ihracat_kdv)
        lay.addWidget(g)

        self.t = QTableWidget(0, len(self.COLS))
        self.t.setHorizontalHeaderLabels(self.COLS)
        # ürün açıklaması kalan genişliği alır; tutar sütunları kaydırmadan görünür
        self.t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.t.horizontalHeader().setMinimumSectionSize(70)
        for c, gen in ((0, 100), (2, 80), (3, 70), (4, 110), (5, 70), (6, 70), (7, 110), (8, 120)):
            self.t.setColumnWidth(c, gen)
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.cellChanged.connect(self._changed)
        # dar pencerede ürün açıklaması 70 px'e ezilmesin; sığmazsa sayfa kayar
        self.t.setMinimumWidth(sum(self.t.columnWidth(c) for c in range(self.t.columnCount()) if c != 1) + 200)
        self.kalem = QLabel()
        btns = [button("Satır Ekle (Ins)", "➕", self.satir_ekle), button("Satır Sil (Del)", "➖", self.satir_sil),
                button("Stok Rehberi (F10)", "📦", self.rehber)]
        if not S:
            btns.append(button("Kritik Stokları Getir", "⚠️", self.kritikler))
        btns.append(button("Barkod Ara", "🔍", self.barkod))  # okuyucu klavye gibi yazar, Enter ile ekler
        if iade:
            btns.append(button("Faturadan Aktar", "🧾", self.faturadan))
        elif tablo in ("irsaliye", "fatura"):
            btns.append(button("Siparişten Aktar", "🛒", self.siparisten))
        if F and not iade:
            btns.append(button("İrsaliyeden Aktar", "🚚", self.irsaliyeden))
        if tablo == "siparis" and not S:
            btns.append(button("Talepten Aktar", "📥", self.talepten))
        if tablo == "siparis":
            btns.append(button("Tekliften Aktar", "💬", self.tekliften))
        lay.addWidget(self.t, 1)
        lay.addWidget(hrow(*btns, self.kalem, stretch_at=len(btns)))

        g1, l1 = box("Açıklama / Sevk Bilgileri" if S else "Talep Gerekçesi" if T else "Açıklama / Mal Kabul Notları")
        self.aciklama = QTextEdit()
        self.aciklama.setMaximumHeight(90)
        l1.addWidget(self.aciklama)
        g2, l2 = box(f"{kisa} Toplamları", QGridLayout)
        self.lbl = {}
        for i, (k, t) in enumerate((("ara_toplam", "Ara Toplam:"), ("iskonto", "İskonto Toplamı:"),
                                    ("kdv", "KDV Toplamı:"), ("genel_toplam", "Genel Toplam:"))):
            self.lbl[k] = QLabel()
            self.lbl[k].setAlignment(Qt.AlignRight)
            l2.addWidget(QLabel(f"<b>{t}</b>" if k == "genel_toplam" else t), i, 0)
            l2.addWidget(self.lbl[k], i, 1)
        self.lbl["genel_toplam"].setStyleSheet("font-size: 14pt; font-weight: bold;")
        self.odeme_lbl = QLabel()  # faturada: TL karşılığı, ödenen ve kalan
        self.odeme_lbl.setAlignment(Qt.AlignRight)
        l2.addWidget(self.odeme_lbl, 4, 0, 1, 2)
        g2.setMinimumWidth(300)
        g2.setMaximumHeight(215)
        bottom = QHBoxLayout()
        bottom.addWidget(g1, 1)
        bottom.addWidget(g2)
        lay.addLayout(bottom)
        self.kaydet_btn = button("Kaydet (Ctrl+S)", "💾", self.kaydet)
        alt = [button("Yazdır / PDF (Ctrl+P)", "🖨️", self.yazdir), self.kaydet_btn,
               button(f"Yeni {kisa}", "📄", self.yeni)]
        if tablo == "siparis":
            alt.insert(0, button("Siparişi İptal Et", "🚫", self.iptal))
        if F:
            self.fatura_btn = {"kesinlestir": button("Kesinleştir", "🔒", lambda: self._fatura_islem("kesinlestir")),
                               "iptal": button("Faturayı İptal Et", "🚫", lambda: self._fatura_islem("iptal"))}
            if not iade:
                self.fatura_btn["taksit"] = button("Taksit Planı", "📅", lambda: self._fatura_islem("taksit"))
            alt[:0] = list(self.fatura_btn.values())
        if T:
            self.onay_btn = {"gonder": button("Onaya Gönder", "📨", self.onaya_gonder),
                             "onayla": button("Onayla", "✅", self.onayla), "reddet": button("Reddet", "⛔", self.reddet)}
            alt[:0] = list(self.onay_btn.values())
        lay.addWidget(hrow(*alt, stretch_at=0))
        for key, fn in (("Ctrl+S", self.kaydet), ("Ctrl+P", self.yazdir), ("Insert", self.satir_ekle),
                        ("F10", self.rehber)):
            QShortcut(QKeySequence(key), self, fn, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Delete"), self.t, self.satir_sil, context=Qt.WidgetShortcut)
        self.yeni()

    # durum
    def yeni(self):
        self.cari_id = self.belge_id = None
        for w in (self.cari_kod, self.unvan, self.belge):
            w.clear()
        self.aciklama.clear()
        self.doviz.setCurrentIndex(0)
        self._doviz_degisti()
        # öneri numarası: kesin numara kayıtta verilir (aynı anda açılan başka belge almışsa bir sonraki)
        self.no.setText(sv.yeni_no(sv.BELGE_ONEK[self.tur_, self.tip], self.tablo))
        self.no.setToolTip("Kesin numara kayıt anında verilir.")
        self.tarih.setDate(QDate.currentDate())
        self.vade.setDate(QDate.currentDate().addDays({"fatura": 30, "teklif": 15}.get(self.tablo, 7)))
        self.t.setRowCount(0)
        self.stok_ids, self.links = [], []
        self._durum("Taslak")
        self._recalc()
        self._kayitli = self._ozet()

    def _ozet(self):
        """Ekrandaki belgenin karşılaştırılabilir hali; değişiklik takibi için."""
        hucre = lambda r, c: self.t.item(r, c).text() if self.t.item(r, c) else ""
        return (self.cari_id, self.depo.currentData(), self.belge.text(), self.aciklama.toPlainText(),
                self.tarih.date(), self.vade.date(), self.doviz.currentData(), self.kur.text(),
                tuple(tuple(hucre(r, c) for c in self.EDITABLE) for r in range(self.t.rowCount())))

    def degisti(self):
        return self._ozet() != self._kayitli

    def _durum(self, d):
        renk = {"Taslak": "#dbe6f2", "Kaydedildi": "#cdebd5", "Tamamlandı": "#cdebd5", "Faturalandı": "#cdebd5",
                "Onaylandı": "#cdebd5", "Siparişleşti": "#cdebd5", "İptal": "#f3c7c4", "Kesinleşti": "#b9d7f0",
                "Reddedildi": "#f3c7c4", "Süresi Doldu": "#f3c7c4"}.get(d, "#f8e3a3")
        self.durum.setText(f"Durum: {d}")
        self.durum.setStyleSheet(f"background: {renk}; padding: 4px 8px; border-radius: 3px;")
        self.win.set_title(self, f"{self.ad} [{self.no.text()}]")
        if self.tablo == "talep":
            self._onay_dugmeleri()
        if self.tablo == "fatura":
            f = self.belge_id and db.one("SELECT no, cari_id, durum, tip, iade, iptal_nedeni, genel_toplam, doviz, "
                                         "doviz_toplam FROM fatura WHERE id = ?", self.belge_id)
            k = f and sv.kalem(f["no"], f["cari_id"])
            plan = f and sv.taksitler(f["no"])
            self.odeme_lbl.setText(
                "" if not f else
                (f"TL karşılığı: <b>{tl(f['genel_toplam'])}</b><br>" if f["doviz"] != "TRY" else "")
                + (f"Ödenen: {tl(k['kapanan'])} &nbsp; Kalan: <b>{tl(k['kalan'])}</b>" if k else
                   "İptal edildi" if f["durum"] == "İptal" else "")
                + (f"<br>{len(plan)} taksit, sonraki: {next((t['vade'] for t in plan if t['kalan']), plan[-1]['vade']):%d.%m.%Y}"
                   if plan else ""))
            for k, b in self.fatura_btn.items():
                neden = fatura_engeli(f, k)
                b.setEnabled(neden is None)
                b.setToolTip(neden or "")
            kilit = f and f["durum"] != "Kaydedildi"
            self.doviz.setEnabled(not kilit)
            self.kaydet_btn.setEnabled(not kilit)
            self.kaydet_btn.setToolTip(f"Fatura '{f['durum']}'; değiştirilemez." if kilit else "")
            if f and f["iptal_nedeni"]:
                self.durum.setToolTip(f"İptal nedeni: {f['iptal_nedeni']}")

    def _fatura_islem(self, islem):
        if self.degisti():
            return bilgi(self, "Belgede kaydedilmemiş değişiklikler var; önce kaydedin ya da değişikliklerden vazgeçin.")
        if fatura_islem(self, islem, self.no.text()):
            self.load(self.no.text())

    def _doviz_degisti(self):
        d = self.doviz.currentData()
        self.kur.setVisible(d != "TRY")
        if d != "TRY":
            self.kur.setText(num(db.val("SELECT ISNULL(MAX(kur), 0) FROM doviz_kur WHERE doviz = ?", d), 4))
        self._recalc()

    def para(self, v):
        d = self.doviz.currentData()
        return tl(v) if d in (None, "TRY") else f"{num(v, 2)} {d}"

    def _onay_dugmeleri(self):
        """Talep onay düğmelerini kayıtlı onay durumuna ve kullanıcının yetkisine göre açar; neden ipucunda yazar."""
        t = db.one("SELECT onay_durum, kullanici_id FROM talep WHERE no = ?", self.no.text())
        for k, b in self.onay_btn.items():
            neden = talep_engeli(t, k)
            b.setEnabled(neden is None)
            b.setToolTip(neden or "")

    def load(self, no):
        tablo = self.tablo
        b = db.one(f"SELECT * FROM {'fatura' if tablo == 'fatura' else 'v_' + tablo} WHERE no = ?", no)
        if not b:
            return
        c = db.one("SELECT id, kod, unvan FROM cari WHERE id = ?", b["cari_id"])
        self._set_cari(c)
        self.belge_id = b["id"]
        self.no.setText(b["no"])
        self.no.setToolTip("")
        self.belge.setText(b.get("belge_no") or "")
        self.tarih.setDate(QDate(b["tarih"]))
        vade = b.get("vade") or b.get("teslim_tarihi") or b.get("ihtiyac_tarihi") or b.get("gecerlilik")
        if vade:
            self.vade.setDate(QDate(vade))
        if self.depo.findData(b["depo_id"]) < 0:  # yetkisiz depodaki belge görüntülenir; kaydı servis reddeder
            self.depo.addItem(db.val("SELECT ad FROM depo WHERE id = ?", b["depo_id"]), b["depo_id"])
        self.depo.setCurrentIndex(self.depo.findData(b["depo_id"]))
        for cb, k in ((self.odeme, "odeme_sarti"), (self.tur, "fatura_turu")):
            if b.get(k) and cb.findText(b[k]) >= 0:
                cb.setCurrentText(b[k])
        self.aciklama.setPlainText(b["aciklama"] or "")
        dovizli = b.get("doviz", "TRY") != "TRY"
        self.doviz.blockSignals(True)
        self.doviz.setCurrentIndex(max(self.doviz.findData(b.get("doviz", "TRY")), 0))
        self.doviz.blockSignals(False)
        self.kur.setVisible(dovizli)
        self.kur.setText(num(b["kur"], 4) if dovizli else "")
        self.t.setRowCount(0)
        self.stok_ids, self.links = [], []
        baglar = [k for k in sv.BELGE[tablo][1] if k in sv.BAG]
        for s in db.q(f"""SELECT x.*, s.kod, s.ad, ISNULL(x.birim, s.birim) birim FROM {tablo}_satir x JOIN stok s ON s.id = x.stok_id
                          WHERE {tablo}_id = ? ORDER BY sira""", b["id"]):
            fiyat = s["doviz_fiyat"] if dovizli and s.get("doviz_fiyat") is not None else s["birim_fiyat"]
            self._add_row({**s, "id": s["stok_id"]}, s["miktar"], fiyat, s["isk"], s["kdv_oran"],
                          {k: s[k] for k in baglar})
        self.durum.setToolTip(f"Ret nedeni: {b['ret_nedeni']}" if b.get("ret_nedeni") else "")
        self._durum(b["durum"])  # iptal nedeni varsa ipucunu bu yazar
        self._recalc()
        self._kayitli = self._ozet()

    # cari
    def _set_cari(self, c):
        self.cari_id = c and c["id"]
        self.cari_kod.setText(c["kod"] if c else "")
        self.unvan.setText(c["unvan"] if c else "")

    def cari_bul(self):
        kod = self.cari_kod.text().strip()
        if kod:
            self._set_cari(db.one("SELECT id, kod, unvan FROM cari WHERE kod = ?", kod))

    def cari_sec(self):
        tur = "Müşteri%" if self.tip == "S" else "Tedarikçi%"
        c = Picker.ask(self, "Cari Rehberi", CARI_COLS + [("Bakiye", "bakiye", "tl")],
                       db.q("SELECT * FROM v_cari WHERE tur LIKE ? AND aktif = 1 ORDER BY kod", tur))
        if c:
            self._set_cari(c)

    # satırlar
    def _add_row(self, s, miktar=1, fiyat=None, isk=0, kdv=None, link=None):
        self._busy = True
        r = self.t.rowCount()
        self.t.insertRow(r)
        self.stok_ids.append(None)
        self.links.append(link or {})
        bagli = any((link or {}).values())
        for c in range(len(self.COLS)):
            it = QTableWidgetItem()
            if c not in self.EDITABLE or (c in (0, 3) and bagli):  # aktarılan satırın stoğu ve birimi değişemez
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            if c >= 2 and c != 3:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if bagli and c == 0:
                it.setBackground(QColor("#e8f0fa"))
                it.setToolTip("Kaynak belgeden aktarıldı")
            self.t.setItem(r, c, it)
        if s:
            self._fill(r, s, miktar, fiyat, isk, kdv)
            if len(self.COLS) > 9:
                self.t.item(r, 9).setText(s.get("lot") or "")
        self._busy = False
        return r

    def _fill(self, r, s, miktar=1, fiyat=None, isk=0, kdv=None):
        if fiyat is None:  # carinin fiyat listesi (TL) varsa oradan, yoksa stok kartından
            lf = self.doviz.currentData() == "TRY" and sv.liste_fiyati(self.cari_id, s["id"], self.tip,
                                                                     self.tarih.date().toPython())
            fiyat, isk = lf or (s["satis_fiyati"] if self.tip == "S" else s["birim_maliyet"], isk)
        self.stok_ids[r] = s["id"]
        for c, v in ((0, s["kod"]), (1, s["ad"]), (2, num(miktar, 0 if float(miktar).is_integer() else 3)),
                     (3, s["birim"]), (4, num(fiyat, 2)), (5, num(isk, 0)), (6, str(kdv if kdv is not None else s["kdv"]))):
            self.t.item(r, c).setText(str(v))
        self.t.item(r, 3).setData(Qt.UserRole, s.get("katsayi") or 1)
        if self._ihracat():
            self.t.item(r, 6).setText("0")  # birim değişince fiyat bu katsayıyla ölçeklenir

    def _ihracat(self):
        return self.tablo == "fatura" and self.tip == "S" and not self.iade and self.tur.currentText() == sv.IHRACAT

    def _ihracat_kdv(self, *_):
        """İhracat faturasında KDV sütunu %0 ve kilitli; tür değişirse stok kartı oranına döner."""
        busy, self._busy = self._busy, True
        for r, sid in enumerate(self.stok_ids):
            it = self.t.item(r, 6)
            if sid and it:
                ihr = self._ihracat()
                it.setText("0" if ihr else str(db.val("SELECT kdv FROM stok WHERE id = ?", sid)))
                it.setFlags(it.flags() & ~Qt.ItemIsEditable if ihr else it.flags() | Qt.ItemIsEditable)
                it.setToolTip(sv.IHRACAT_ISTISNA if ihr else "")
        self._busy = busy
        self._recalc()

    def satir_ekle(self):
        self.t.setCurrentCell(self._add_row(None), 0)

    def satir_sil(self):
        r = self.t.currentRow()
        if r >= 0:
            self.t.removeRow(r)
            del self.stok_ids[r]
            del self.links[r]
            self._recalc()

    def rehber(self):
        s = stok_sec(self)
        if s:
            self._add_row(db.one("SELECT * FROM stok WHERE id = ?", s["id"]))
            self._recalc()

    def barkod(self):
        kod, ok = QInputDialog.getText(self, "Barkod Ara", "Barkod:")
        s = ok and db.one("SELECT * FROM stok WHERE barkod = ? OR kod = ?", kod.strip(), kod.strip())
        b = ok and not s and db.one("SELECT stok_id, birim FROM stok_birim WHERE barkod = ?", kod.strip())
        if b:  # birim barkodu (ör. koli): satır o birimle, fiyatı katsayıyla eklenir
            s = db.one("SELECT * FROM stok WHERE id = ?", b["stok_id"])
        if s:
            r = self._add_row(s)
            if b:
                self.t.item(r, 3).setText(b["birim"])
            self._recalc()
        elif ok:
            bilgi(self, "Barkod bulunamadı.")

    def kritikler(self):
        for s in db.q("SELECT * FROM v_stok WHERE miktar < kritik ORDER BY kod"):
            self._add_row(s, s["kritik"] * 2 - s["miktar"])
        self._recalc()

    def aktar(self, kaynak):
        """Talepten / Siparişten / İrsaliyeden / Faturadan Aktar: kaynağın kalan satırlarını bağlantılı ekler."""
        belgeler = [b for b in sv.acik_belgeler(kaynak, self.tip)
                    if kaynak == "talep" or not self.cari_id or b["cari_id"] == self.cari_id]
        baslik = {"talep": "Onaylı Talepler", "teklif": "Açık Teklifler", "siparis": "Açık Siparişler", "irsaliye": "Faturalanmamış İrsaliyeler",
                  "fatura": "İade Edilebilir Faturalar"}[kaynak]
        b = Picker.ask(self, baslik,
                       [("Belge No", "no", "t"), ("Tarih", "tarih", "d"), ("Cari Kodu", "cari_kod", "t"),
                        ("Cari Unvanı", "unvan", "t"), ("Depo", "depo", "t"), ("Durum", "durum", "t")], belgeler)
        if b:
            self.aktar_belge(kaynak, b)

    def siparisten(self):
        self.aktar("siparis")

    def irsaliyeden(self):
        self.aktar("irsaliye")

    def talepten(self):
        self.aktar("talep")

    def tekliften(self):
        self.aktar("teklif")

    def faturadan(self):
        self.aktar("fatura")

    def aktar_belge(self, kaynak, b):
        """b: v_talep / v_siparis / v_irsaliye / v_fatura satırı. Talepteki tedarikçi yalnızca öneridir."""
        if kaynak != "talep" and self.cari_id and self.cari_id != b["cari_id"]:
            return bilgi(self, "Seçilen belge bu belgenin carisine ait değil.")
        if not self.cari_id and b["cari_id"]:
            self._set_cari({"id": b["cari_id"], "kod": b["cari_kod"], "unvan": b["unvan"]})
        self.depo.setCurrentIndex(self.depo.findData(b["depo_id"]))
        if kaynak in ("irsaliye", "fatura") and not self.belge.text():
            self.belge.setText(b["no"])
        kolon = sv.KOLON[kaynak]
        mevcut = {l.get(kolon) for l in self.links}
        for s in sv.aktar_satirlari(kaynak, b["id"]):
            if s[kolon] not in mevcut:  # aynı satır iki kez aktarılmasın
                self._add_row({**s, "id": s["stok_id"]}, s["miktar"], s["birim_fiyat"], s["isk"], s["kdv_oran"],
                              {kolon: s[kolon]})
        self._recalc()

    def _changed(self, r, c):
        if self._busy:
            return
        self._busy = True
        try:
            if c == 0:
                s = db.one("SELECT * FROM stok WHERE kod = ?", self.t.item(r, 0).text().strip())
                if s:
                    self._fill(r, s)
                else:
                    self.stok_ids[r] = None
                    self.t.item(r, 1).setText("⚠ Stok bulunamadı")
            elif c == 3 and self.stok_ids[r]:
                yeni = next((k for ad, k in sv.stok_birimleri(self.stok_ids[r])
                             if ad.lower() == self.t.item(r, 3).text().strip().lower()), None)
                eski = Decimal(str(self.t.item(r, 3).data(Qt.UserRole) or 1))
                if yeni and yeni != eski:  # birim fiyatı yeni birime çevrilir (ör. adet fiyatı × 12 = koli fiyatı)
                    try:
                        fiyat = parse_num(self.t.item(r, 4).text())
                    except ValueError:
                        fiyat = None
                    if fiyat is not None:
                        self.t.item(r, 4).setText(num(Decimal(str(fiyat)) / eski * yeni, 2))
                    self.t.item(r, 3).setData(Qt.UserRole, yeni)
            self._recalc()
        finally:
            self._busy = False

    def satirlar(self):
        out = []
        for r, sid in enumerate(self.stok_ids):
            if sid:
                cell = lambda c: self.t.item(r, c).text()
                out.append({"stok_id": sid, "kod": cell(0), "miktar": parse_num(cell(2)), "birim": cell(3).strip(),
                            "birim_fiyat": parse_num(cell(4)), "isk": parse_num(cell(5)),
                            "kdv_oran": int(parse_num(cell(6))), **self.links[r],
                            **({"lot": cell(9).strip() or None} if len(self.COLS) > 9 else {})})
        return out

    def _recalc(self):
        busy, self._busy = self._busy, True
        try:
            rows = self.satirlar()
        except ValueError:
            rows = []
        for r, s in zip([r for r, sid in enumerate(self.stok_ids) if sid], rows):
            _, _, kdv, net = sv.satir_hesapla(s)
            self.t.item(r, 7).setText(self.para(kdv))
            self.t.item(r, 8).setText(self.para(net))
        for k, v in sv.toplamlar(rows).items():
            self.lbl[k].setText(self.para(v))
        self.kalem.setText(f"Toplam: {len(rows)} Kalem")
        self._busy = busy

    def kaydet(self):
        try:
            satirlar = self.satirlar()
        except ValueError as e:
            return bilgi(self, str(e))
        F = self.tablo == "fatura"
        h = {"id": self.belge_id, "tip": self.tip, "no": self.no.text(), "cari_id": self.cari_id, "tarih": self.tarih.date().toPython(),
             "depo_id": self.depo.currentData(), "aciklama": self.aciklama.toPlainText(),
             "odeme_sarti": self.odeme.currentText(), "belge_no": self.belge.text().strip() or None,
             {"fatura": "vade", "siparis": "teslim_tarihi", "talep": "ihtiyac_tarihi",
              "teklif": "gecerlilik"}.get(self.tablo, "_"):
                 self.vade.date().toPython(),
             "fatura_turu": self.tur.currentText() if self.tip == "S" and not self.iade else None,
             "doviz": self.doviz.currentData()}
        if h["doviz"] != "TRY":
            try:
                h["kur"] = parse_num(self.kur.text())
            except ValueError as e:
                return bilgi(self, str(e))
        if F and self.tip == "S" and not self.iade and self.cari_id and satirlar:
            eski = db.val("SELECT ISNULL(MAX(genel_toplam), 0) FROM fatura WHERE id = ?", self.belge_id or 0)
            risk = sv.risk_asimi(self.cari_id, sv.toplamlar(satirlar)["genel_toplam"] * h.get("kur", 1) - eski)
            if risk:
                if sv.param("risk_engel") and not sv.yetkili(sv.RISK_EKRAN, "ozel"):
                    return bilgi(self, f"Cari risk limiti aşılıyor (yeni bakiye {tl(risk[0])}, limit {tl(risk[1])}).\n"
                                       "Bu satışı 'Risk Limiti Değiştirebilir' yetkisi olan bir kullanıcı kaydetmeli.")
                if not onay(self, f"Cari risk limiti aşılıyor!\nYeni bakiye: {tl(risk[0])}  Limit: {tl(risk[1])}\n"
                                  "Yine de kaydedilsin mi?"):
                    return
                h["risk_onay"] = True
        kaydet = sv.iade_kaydet if self.iade else getattr(sv, f"{self.tablo}_kaydet")
        oneri = self.no.text()
        if hata(self, kaydet, h, satirlar):
            self.load(h["no"])  # bağlantılar ve hesaplanan durum veritabanından gelsin
            self.win.statusBar().showMessage(f"{h['no']} kaydedildi.", 5000)
            if h["no"] != oneri:
                bilgi(self, f"{oneri} numarası bu arada başka bir belgeye verildiği için belge {h['no']} "
                            "numarasıyla kaydedildi.")

    def yazdir(self):
        """Kayıtlı hali basılır; ekranda kaydedilmemiş değişiklik varsa önce kaydetmek gerekir."""
        no = self.no.text()
        if not db.val(f"SELECT COUNT(*) FROM {self.tablo} WHERE no = ?", no):
            return bilgi(self, "Kaydedilmemiş belge yazdırılamaz. Önce kaydedin (Ctrl+S).")
        if self.degisti():
            return bilgi(self, "Belgede kaydedilmemiş değişiklikler var. Çıktı kayıtlı halden alınır; önce kaydedin.")
        html = hata(self, yz.belge_html, self.tablo, no)
        if html:
            yz.onizleme(self, html, no).exec()

    # talep onay akışı
    def _talep_islem(self, fn, *a):
        if hata(self, fn, self.no.text(), *a):
            self.load(self.no.text())

    def onaya_gonder(self):
        self._talep_islem(sv.talep_onaya_gonder)

    def onayla(self):
        self._talep_islem(sv.talep_onayla)

    def reddet(self):
        neden, ok = QInputDialog.getText(self, "Talebi Reddet", "Ret nedeni:")
        if ok:
            self._talep_islem(sv.talep_reddet, neden)

    def iptal(self):
        no = self.no.text()
        if not db.val("SELECT COUNT(*) FROM siparis WHERE no = ?", no):
            return bilgi(self, "Kaydedilmemiş sipariş iptal edilemez.")
        if onay(self, f"{no} iptal edilsin mi? Teslim edilmiş kısım korunur, kalan miktar kapanır.") and \
                hata(self, sv.siparis_iptal, no):
            self.load(no)


# --- Cari --------------------------------------------------------------------
class CariPage(QWidget):
    def __init__(self, win, tur=None):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        self.ara = QLineEdit(placeholderText="Müşteri adı, unvan veya cari kod ara...")
        self.tur = combo(["Tümü", "Müşteri (Alıcı)", "Tedarikçi (Satıcı)"], tur)
        self.bak = combo(["Tümü", "Borçlu", "Alacaklı", "Bakiyesiz"])
        self.sehir = combo(["Tüm Şehirler"] + [r["sehir"] for r in db.q(
            "SELECT DISTINCT sehir FROM cari WHERE sehir IS NOT NULL ORDER BY sehir")])
        for w in (self.tur, self.bak, self.sehir):
            w.currentIndexChanged.connect(self.refresh)
        self.ara.textChanged.connect(self.refresh)
        g0, l0 = box("")
        l0.addWidget(hrow("Cari Arama:", self.ara, "Türü:", self.tur, "Bakiye:", self.bak, "Şehir:", self.sehir))
        lay.addWidget(g0)

        g, gl = box("Cari Hesaplar Listesi")
        self.grid = Grid([("Cari Kodu", "kod", "t"), ("Cari Unvanı", "unvan", "t"), ("Cari Türü", "tur", "t"),
                          ("Telefon", "telefon", "t"), ("Şehir", "sehir", "t"), ("Borç", "borc", "tl"),
                          ("Alacak", "alacak", "tl"), ("Bakiye", "bakiye_txt", "t"), ("Risk Limiti", "risk_limiti", "tl"),
                          ("Durum", "durum", "st")])
        self.grid.itemSelectionChanged.connect(self.ozet)
        self.grid.doubleClicked.connect(self.duzenle)
        self.sayac = QLabel()
        gl.addWidget(self.grid)
        gl.addWidget(hrow(button("Hesap Ekstresi (F4)", "📄", self.ekstre),
                          button("Tahsilat / Ödeme Gir", "💵", lambda: self.secili() and finans_dialog(
                              win, "Tahsilat" if self.secili()["tur"].startswith("M") else "Ödeme", self.secili()["id"])),
                          button("Yeni Fatura Kes", "🧾", self.fatura),
                          button("Mutabakat Gönder", "✉️", lambda: self.secili() and mutabakat_gonder(win, self.secili()["id"])),
                          self.sayac, stretch_at=4))
        lay.addWidget(g, 1)
        QShortcut(QKeySequence("F4"), self, self.ekstre, context=Qt.WidgetWithChildrenShortcut)

        g1, self.ozet_l = box("Seçili Cari Kart Özeti")
        self.ozet_lbl = QLabel()
        self.ozet_l.addWidget(self.ozet_lbl)
        g2, l2 = box("Cari Hesap Genel Bakiyesi")
        self.genel = QLabel()
        l2.addWidget(self.genel)
        row = QHBoxLayout()
        row.addWidget(g1, 2)
        row.addWidget(g2, 1)
        lay.addLayout(row)
        self.refresh()

    def secili(self):
        return self.grid.current()

    def refresh(self):
        rows = db.q("SELECT * FROM v_cari ORDER BY kod")
        for r in rows:
            b = r["bakiye"]
            r["bakiye_txt"] = f"{tl(abs(b))} ({'B' if b > 0 else 'A'})" if b else tl(0)
            r["durum"] = ("Pasif" if not r["aktif"] else
                          "Risk Aşımı" if r["risk_limiti"] and b > r["risk_limiti"] else "Aktif")
        self.genel.setText(
            f"<table width='100%'><tr><td>Toplam Borç Bakiyesi (Alacaklarımız):</td><td align=right>"
            f"{tl(sum(r['bakiye'] for r in rows if r['bakiye'] > 0))}</td></tr>"
            f"<tr><td>Toplam Alacak Bakiyesi (Borçlarımız):</td><td align=right>"
            f"{tl(-sum(r['bakiye'] for r in rows if r['bakiye'] < 0))}</td></tr>"
            f"<tr><td><b>Net Durum (Net Alacağımız):</b></td><td align=right><b>"
            f"{tl(sum(r['bakiye'] for r in rows))}</b></td></tr></table>")
        t, b, s, text = self.tur.currentText(), self.bak.currentText(), self.sehir.currentText(), self.ara.text().casefold()
        rows = [r for r in rows if (t == "Tümü" or r["tur"] == t) and (s == "Tüm Şehirler" or r["sehir"] == s)
                and (b == "Tümü" or (b == "Borçlu") == (r["bakiye"] > 0) and (b == "Alacaklı") == (r["bakiye"] < 0))
                and (not text or text in f"{r['kod']} {r['unvan']}".casefold())]
        self.grid.load(rows)
        self.sayac.setText(f"Kayıt: {len(rows)} | Borçlu: {sum(r['bakiye'] > 0 for r in rows)} | "
                           f"Alacaklı: {sum(r['bakiye'] < 0 for r in rows)} | Bakiyesiz: {sum(r['bakiye'] == 0 for r in rows)}")
        self.ozet()

    def ozet(self):
        c = self.secili()
        if not c:
            return self.ozet_lbl.setText("")
        self.ozet_l.parentWidget().setTitle(esc(f"Seçili Cari Kart Özeti ({c['kod']} - {kirp(c['unvan'], 40)})"))
        oran = max(c["bakiye"], 0) / c["risk_limiti"] * 100 if c["risk_limiti"] else 0  # alacaklı cari limiti kullanmaz
        risk = f"{'Riskli' if oran > 100 else 'Güvenli'} (Limit %{num(oran, 1)} kullanıldı)"
        self.ozet_lbl.setText(f"<b>Adres:</b><br>{c['adres'] or '-'}<br><br><table><tr><td><b>Vergi Dairesi:</b><br>"
                              f"{c['vergi_dairesi'] or '-'}</td><td width=30></td><td><b>Vergi No:</b><br>"
                              f"{c['vergi_no'] or '-'}</td><td width=30></td><td><b>Risk Durumu:</b><br>{risk}</td></tr></table>")

    def yeni(self):
        cari_form(self.win)

    def duzenle(self):
        if self.secili():
            cari_form(self.win, self.secili())

    def sil(self):
        c = self.secili()
        if c and onay(self, f"{c['kod']} - {c['unvan']} silinsin mi?"):
            if hata(self, sv.kart_sil, "cari", c["id"], "SELECT COUNT(*) FROM cari_hareket WHERE cari_id = ?",
                    "Cari Hesaplar - Cari Kartlar"):
                self.refresh()

    def ekstre(self):
        c = self.secili()
        if c:
            ekstre(self.win, f"Hesap Ekstresi - {c['kod']} {c['unvan']}", CARI_EKSTRE, c["id"])

    def fatura(self):
        c = self.secili()
        if c:
            p = self.win.open("Satış Faturası" if c["tur"].startswith("M") else "Alış Faturası")
            p.yeni()
            p._set_cari(c)


# --- Stok --------------------------------------------------------------------
class StokPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        self.ara = QLineEdit(placeholderText="Stok kodu veya ürün adı ara...")
        self.depo = combo([("Tüm Depolar", None)] + depolar())
        self.kat = combo(["Tüm Kategoriler"] + [r["kategori"] for r in db.q(
            "SELECT DISTINCT kategori FROM stok WHERE kategori IS NOT NULL ORDER BY kategori")])
        self.ara.textChanged.connect(self.refresh)
        self.depo.currentIndexChanged.connect(self.refresh)
        self.kat.currentIndexChanged.connect(self.refresh)
        g0, l0 = box("")
        l0.addWidget(hrow("Arama:", self.ara, self.depo, "Kategori:", self.kat))
        lay.addWidget(g0)
        g, gl = box("Stok Kartları Listesi")
        self.grid = Grid([("Stok Kodu", "kod", "t"), ("Ürün Adı", "ad", "t"), ("Kategori", "kategori", "t"),
                          ("Birim", "birim", "t"), ("Toplam Stok", "miktar", "n"), ("Kritik", "kritik", "n"),
                          ("Birim Maliyet", "birim_maliyet", "tl"), ("Satış Fiyatı", "satis_fiyati", "tl"),
                          ("Toplam Değer", "deger", "tl"), ("Durum", "durum", "st")])
        self.grid.itemSelectionChanged.connect(self.dagilim)
        self.grid.doubleClicked.connect(self.duzenle)
        self.sayac = QLabel()
        gl.addWidget(self.grid)
        gl.addWidget(hrow(button("Hareket Göster (F4)", "📋", self.hareket),
                          button("Satın Alma Talebi Oluştur", "🛒", self.talep),
                          button("Depo Transferi", "🔁", lambda: transfer_dialog(win, self.grid.current() and self.grid.current()["id"])),
                          button("Barkod Yazdır", "🏷️", lambda: barkod_yazdir(win, self.grid.rows)),
                          button("Birimler", "📐", lambda: birim_dialog(win, self.grid.current())),
                          self.sayac, stretch_at=4))
        lay.addWidget(g, 1)
        QShortcut(QKeySequence("F4"), self, self.hareket, context=Qt.WidgetWithChildrenShortcut)
        g1, self.dl = box("Depo Dağılımı", QGridLayout)
        g2, self.ol = box("Envanter Genel Özet", QGridLayout)
        row = QHBoxLayout()
        row.addWidget(g1, 3)
        row.addWidget(g2, 2)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        rows = db.q("""SELECT s.*, ISNULL((SELECT SUM(giris - cikis) FROM stok_hareket h WHERE h.stok_id = s.id
                       AND (CAST(? AS INT) IS NULL OR h.depo_id = CAST(? AS INT))), 0) miktar
                       FROM stok s ORDER BY kod""", self.depo.currentData(), self.depo.currentData())
        for r in rows:
            r["deger"] = r["miktar"] * r["birim_maliyet"]
            r["durum"] = "Kritik Seviye" if r["miktar"] < r["kritik"] else "Normal"
        k, text = self.kat.currentText(), self.ara.text().casefold()
        rows = [r for r in rows if (k == "Tüm Kategoriler" or r["kategori"] == k)
                and (not text or text in f"{r['kod']} {r['ad']}".casefold())]
        self.grid.load(rows)
        self.sayac.setText(f"Kayıt Sayısı: {len(rows)}")
        o = db.one("SELECT COUNT(*) adet, SUM(deger) deger, SUM(CASE WHEN miktar < kritik THEN 1 ELSE 0 END) kritik FROM v_stok")
        sevk = db.val("SELECT COUNT(*) FROM v_siparis WHERE tip = 'S' AND durum IN (N'Açık', N'Kısmi Teslim')")
        clear(self.ol)
        for i, (a, b) in enumerate((("Toplam Stok Kalemi:", num(o["adet"])), ("Kritik Stoktaki Ürünler:", f"{o['kritik']} Kalem"),
                                    ("Toplam Envanter Değeri:", tl(o["deger"])), ("Bekleyen Sevkler:", num(sevk)))):
            self.ol.addWidget(QLabel(a), i % 2, (i // 2) * 2)
            self.ol.addWidget(QLabel(f"<b>{b}</b>"), i % 2, (i // 2) * 2 + 1)
        self.dagilim()

    def dagilim(self):
        s = self.grid.current()
        clear(self.dl)
        if not s:
            return
        self.dl.parentWidget().setTitle(f"Depo Dağılımı (Seçili Ürün: {s['kod']})")
        rows = db.q("""SELECT d.ad, ISNULL(SUM(h.giris - h.cikis), 0) miktar FROM depo d
                       LEFT JOIN stok_hareket h ON h.depo_id = d.id AND h.stok_id = ? GROUP BY d.id, d.ad ORDER BY d.id""", s["id"])
        for i, r in enumerate(rows):
            self.dl.addWidget(QLabel(f"{r['ad']}:"), i % 2, (i // 2) * 2)
            self.dl.addWidget(QLabel(f"<b>{num(r['miktar'])} {s['birim']}</b>"), i % 2, (i // 2) * 2 + 1)
        rezerve = db.val("""SELECT ISNULL(SUM(v.kalan), 0) FROM v_siparis_satir v JOIN siparis sp ON sp.id = v.siparis_id
                            WHERE sp.tip = 'S' AND sp.iptal = 0 AND v.kalan > 0 AND v.stok_id = ?""", s["id"])
        col = (len(rows) + 1) // 2 * 2
        toplam = sum(r["miktar"] for r in rows)
        for i, (a, b) in enumerate((("Rezerve Sipariş:", rezerve), ("Kullanılabilir:", toplam - rezerve))):
            self.dl.addWidget(QLabel(a), i, col)
            self.dl.addWidget(QLabel(f"<b>{num(b)} {s['birim']}</b>"), i, col + 1)

    def yeni(self):
        stok_form(self.win)

    def duzenle(self):
        if self.grid.current():
            stok_form(self.win, db.one("SELECT * FROM stok WHERE id = ?", self.grid.current()["id"]))

    def sil(self):
        s = self.grid.current()
        if s and onay(self, f"{s['kod']} - {s['ad']} silinsin mi?"):
            if hata(self, sv.kart_sil, "stok", s["id"], "SELECT COUNT(*) FROM stok_hareket WHERE stok_id = ?",
                    "Stok & Depo - Stok Kartları"):
                self.refresh()

    def hareket(self):
        s = self.grid.current()
        if s:
            ekstre(self.win, f"Stok Hareketleri - {s['kod']} {s['ad']}",
                   """SELECT tarih, belge_no, aciklama, giris borc, cikis alacak,
                      SUM(giris - cikis) OVER (ORDER BY tarih, id) bakiye
                      FROM stok_hareket WHERE stok_id = ? ORDER BY tarih, id""", s["id"])

    def talep(self):
        s = self.grid.current()
        if s:
            p = self.win.open("Satın Alma Talebi")
            p.yeni()
            p._add_row(db.one("SELECT * FROM stok WHERE id = ?", s["id"]), max(s["kritik"] * 2 - s["miktar"], 1))
            p._recalc()


# --- Finans ------------------------------------------------------------------
class BankaPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        self.kur = QLabel()
        self.kur.setAlignment(Qt.AlignRight)
        lay.addWidget(self.kur)
        cards = QHBoxLayout()
        self.c = {k: Card(t) for k, t in (("kasa", "Kasa Toplamı"), ("banka", "Banka Toplamı"),
                                          ("cek", "Portföy Çek/Senet"), ("lik", "Toplam Likidite"))}
        for c in self.c.values():
            cards.addWidget(c)
        lay.addLayout(cards)
        g, gl = box("Banka Hesap Listesi")
        self.grid = Grid([("Banka Adı", "banka", "t"), ("Şube Adı", "sube", "t"), ("Hesap Türü", "tur", "t"),
                          ("Hesap No / IBAN", "iban", "t"), ("Döviz", "doviz", "t"), ("Giren (Borç)", "giris_t", "t"),
                          ("Çıkan (Alacak)", "cikis_t", "t"), ("Güncel Bakiye", "bakiye_t", "t"), ("Blokeli Tutar", "blokeli", "tl")])
        self.grid.doubleClicked.connect(lambda: banka_form(win, self.grid.current()))
        self.ozet = QLabel()
        gl.addWidget(self.grid)
        gl.addWidget(hrow(button("Yeni Hesap", "➕", lambda: banka_form(win)),
                          button("Düzenle", "✏️", lambda: self.grid.current() and banka_form(win, self.grid.current())),
                          button("Hesap Ekstresi", "📄", self.ekstre), button("Havale/EFT Yap", "🔁", lambda: virman_dialog(win)),
                          button("Kur Güncelle", "🔄", lambda: kur_dialog(win)), self.ozet, stretch_at=5))
        lay.addWidget(g, 1)
        row = QHBoxLayout()
        self.boxes = []
        for t in ("Son Finansal Hareketler", "Vadesi Yaklaşan Çek/Senetler", "Nakit Akışı (Aylık Özet)"):
            b, bl = box(t)
            self.boxes.append(bl)
            row.addWidget(b)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        sym = {"TRY": "₺", "USD": "$", "EUR": "€"}
        kur = {k["doviz"]: k["kur"] for k in db.q("SELECT * FROM doviz_kur")}
        self.kur.setText(f"TCMB Kurları: USD {tl(kur['USD'])} | EUR {tl(kur['EUR'])}")
        rows = db.q("SELECT * FROM v_banka ORDER BY id")
        for r in rows:
            s = sym.get(r["doviz"], "")
            r["giris_t"], r["cikis_t"] = tl(r["giris"], s), tl(r["cikis"], s)
            r["bakiye_t"] = tl(r["bakiye"], s) + ("" if r["doviz"] == "TRY" else f" ({tl(r['bakiye_tl'])})")
        self.grid.load(rows)
        kasa = db.val("SELECT ISNULL(SUM(bakiye), 0) FROM v_kasa")
        banka = sum(r["bakiye_tl"] for r in rows)
        blokeli = sum(r["blokeli"] for r in rows)
        cek = db.val("SELECT ISNULL(SUM(tutar), 0) FROM cek_senet WHERE tip = N'Alınan' AND durum = N'Portföyde'")
        self.c["kasa"].set(tl(kasa))
        self.c["banka"].set(tl(banka), f"Kullanılabilir: {tl(banka - blokeli)}")
        self.c["cek"].set(tl(cek))
        self.c["lik"].set(tl(kasa + banka + cek))
        self.ozet.setText(f"Banka: <b>{len(rows)} Hesap</b> &nbsp; Blokeli: <b>{tl(blokeli)}</b> &nbsp; "
                          f"Toplam Nakit: <b>{tl(kasa + banka)}</b>")
        son, cekler, akis = self.boxes
        for l in self.boxes:
            clear(l)
        for h in db.q("""SELECT TOP 3 h.tarih, h.giris - h.cikis tutar, ISNULL(c.unvan, h.aciklama) ad FROM finans_hareket h
                         LEFT JOIN cari c ON c.id = h.cari_id WHERE h.belge_no <> 'DEVIR' ORDER BY h.tarih DESC, h.id DESC"""):
            renk = "#2e9e4f" if h["tutar"] >= 0 else "#d9443a"
            son.addWidget(QLabel(f"• {h['tarih']:%d.%m} - {kirp(h['ad'], 28)}: <b style='color:{renk}'>"
                                 f"{'+' if h['tutar'] >= 0 else ''}{tl(h['tutar'])}</b>"))
        for c in db.q("""SELECT TOP 3 cs.vade, cs.tip, cs.tutar, c.unvan FROM cek_senet cs JOIN cari c ON c.id = cs.cari_id
                         WHERE cs.durum IN (N'Portföyde', N'Ödenecek') AND cs.vade >= CAST(GETDATE() AS DATE) ORDER BY cs.vade"""):
            renk, isaret = ("#2e9e4f", "+") if c["tip"] == "Alınan" else ("#d9443a", "-")
            cekler.addWidget(QLabel(f"• {c['vade']:%d.%m} - {kirp(c['unvan'], 24)} ({c['tip']}): "
                                    f"<b style='color:{renk}'>{isaret}{tl(c['tutar'])}</b>"))
        a = db.one("""SELECT ISNULL(SUM(giris), 0) gelir, ISNULL(SUM(cikis), 0) gider FROM finans_hareket
                      WHERE belge_no <> 'DEVIR' AND belge_no NOT LIKE 'VRM%'
                      AND tarih >= DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)""")
        m = max(a["gelir"], a["gider"], 1)
        akis.addWidget(bar("Gelir:", a["gelir"], m, "#3fae5a", tl(a["gelir"])))
        akis.addWidget(bar("Gider:", a["gider"], m, "#d9443a", tl(a["gider"])))
        akis.addWidget(bar("Net Fark:", a["gelir"] - a["gider"], m, "#3fae5a", tl(a["gelir"] - a["gider"])))

    def ekstre(self):
        b = self.grid.current()
        if b:
            ekstre(self.win, f"Hesap Ekstresi - {b['banka']}", """SELECT tarih, belge_no, aciklama, giris borc, cikis alacak,
                   SUM(giris - cikis) OVER (ORDER BY tarih, id) bakiye FROM finans_hareket
                   WHERE hesap_tip = 'B' AND hesap_id = ? ORDER BY tarih, id""", b["id"])


# --- Raporlar ----------------------------------------------------------------
class DashboardPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        y = date.today().year
        self.d1, self.d2 = date_edit(date(y, 1, 1)), date_edit(date(y, 12, 31))
        self.kars = combo([("Önceki Yıl", "yil"), ("Önceki Dönem", "donem"), ("Karşılaştırma Yok", None)])
        self.dvz = combo([("TRY (₺)", "TRY")] + [(f"{r['doviz']} ({SIMGE.get(r['doviz'], r['doviz'])})", r["doviz"])
                                                for r in db.q("SELECT doviz FROM doviz_kur WHERE kur > 0 AND doviz <> 'TRY' ORDER BY doviz")])
        for c in (self.kars, self.dvz):
            c.currentIndexChanged.connect(self.refresh)
        lay.addWidget(hrow("Tarih Aralığı:", self.d1, "-", self.d2, "Karşılaştırma:", self.kars,
                           "Döviz:", self.dvz, button("Yenile / Hesapla", "🔄", self.refresh), stretch_at=8))
        cards = QHBoxLayout()
        self.c = {k: Card(t) for k, t in (("ciro", "Yıllık Ciro"), ("kar", "Toplam Brüt Kâr"),
                                          ("env", "Envanter Değeri"), ("alacak", "Alacak Bakiyesi"))}
        for c in self.c.values():
            cards.addWidget(c)
        lay.addLayout(cards)
        mid = QHBoxLayout()
        g1, l1 = box("Aylık Satış & Kâr Analizi - Çubuk ve Çizgi Grafik")
        self.chart = QChartView()
        self.chart.setRenderHint(QPainter.Antialiasing)
        self.chart.setMinimumHeight(230)
        l1.addWidget(self.chart)
        g2, self.top = box("En Çok Satan Ürün Grupları (İlk 5)")
        mid.addWidget(g1, 3)
        mid.addWidget(g2, 2)
        lay.addLayout(mid, 1)
        g3, l3 = box("Özet Performans Verileri")
        self.grid = Grid([("Ay", "ay", "t"), ("Toplam Satış", "satis", "tl"), ("Toplam Maliyet", "maliyet", "tl"),
                          ("Brüt Kâr", "kar", "tl"), ("Kâr Oranı", "oran", "t"), ("Tahsilat Oranı", "tahsilat", "t"),
                          ("Durum", "durum", "st")])
        self.grid.setMaximumHeight(170)
        l3.addWidget(self.grid)
        lay.addWidget(g3)
        self.refresh()

    @staticmethod
    def _aylik(d1, d2):
        return db.q(f"""SELECT YEAR(f.tarih) yil, MONTH(f.tarih) ay, SUM({NET}) satis, SUM({MALIYET}) maliyet
                        FROM fatura f JOIN fatura_satir fs ON fs.fatura_id = f.id JOIN stok s ON s.id = fs.stok_id {SATIR_MALIYET}
                        WHERE f.tip = 'S' AND f.durum <> N'İptal' AND f.tarih BETWEEN ? AND ? GROUP BY YEAR(f.tarih), MONTH(f.tarih)
                        ORDER BY 1, 2""", d1, d2)

    def _onceki(self, d1, d2):
        """Karşılaştırma aralığı: önceki yılın aynı günleri ya da hemen önceki eşit uzunlukta dönem."""
        if self.kars.currentData() == "yil":
            geri = lambda d: d.replace(year=d.year - 1) if (d.month, d.day) != (2, 29) else d.replace(  # noqa: E731
                year=d.year - 1, day=28)
            return "Önceki yıl", geri(d1), geri(d2)
        if self.kars.currentData() == "donem":
            return "Önceki dönem", d1 - (d2 - d1) - timedelta(days=1), d1 - timedelta(days=1)
        return None

    def refresh(self):
        d1, d2 = self.d1.date().toPython(), self.d2.date().toPython()
        dvz = self.dvz.currentData()
        # akışlar (ciro, maliyet, tahsilat) her ayın son günündeki kurla, bakiyeler (stok, cari) bugünkü kurla çevrilir
        kur_t = sv.kur_bulucu()
        ay_kur = lambda y, a: kur_t(dvz, min(date(y, a, calendar.monthrange(y, a)[1]), date.today()))  # noqa: E731
        kur = kur_t(dvz, date.today())
        sym = "₺" if dvz == "TRY" else SIMGE.get(dvz, dvz + " ")
        para = lambda v: tl(Decimal(v or 0) / kur, sym)  # noqa: E731
        cevir = lambda rows: [{**r, "satis": r["satis"] / ay_kur(r["yil"], r["ay"]),  # noqa: E731
                               "maliyet": r["maliyet"] / ay_kur(r["yil"], r["ay"])} for r in rows]
        aylik = cevir(self._aylik(d1, d2))
        tahsil = {(r["yil"], r["ay"]): r["t"] / ay_kur(r["yil"], r["ay"]) for r in db.q(
            """SELECT YEAR(tarih) yil, MONTH(tarih) ay, SUM(giris) t FROM finans_hareket
               WHERE cari_id IS NOT NULL AND tarih BETWEEN ? AND ? GROUP BY YEAR(tarih), MONTH(tarih)""", d1, d2)}
        ciro = sum(r["satis"] for r in aylik)
        maliyet = sum(r["maliyet"] for r in aylik)
        kars = self._onceki(d1, d2)
        degisim = lambda simdi, once: (  # noqa: E731
            f" ({'+' if simdi >= once else ''}{num((simdi - once) / abs(once) * 100, 1)}%)" if once else "")
        marj = f"%{num((ciro - maliyet) / ciro * 100 if ciro else 0, 1)} brüt kâr marjı"
        if kars:
            ad, o1, o2 = kars
            o = cevir(self._aylik(o1, o2))
            o_ciro = sum(r["satis"] for r in o)
            o_kar = o_ciro - sum(r["maliyet"] for r in o)
            self.c["ciro"].set(tl(ciro, sym) + degisim(ciro, o_ciro),
                               f"{ad} ({o1:%d.%m.%Y}-{o2:%d.%m.%Y}): {tl(o_ciro, sym)}")
            self.c["kar"].set(tl(ciro - maliyet, sym) + degisim(ciro - maliyet, o_kar),
                              f"{marj} · {ad.lower()}: {tl(o_kar, sym)}")
        else:
            self.c["ciro"].set(tl(ciro, sym), f"{d1:%d.%m.%Y}-{d2:%d.%m.%Y}")
            self.c["kar"].set(tl(ciro - maliyet, sym), marj)
        e = db.one("SELECT ISNULL(SUM(deger), 0) deger, COUNT(*) adet FROM v_stok")
        self.c["env"].set(para(e["deger"]), f"{num(e['adet'])} Kalem")
        b = db.one("""SELECT ISNULL(SUM(CASE WHEN bakiye > 0 THEN bakiye END), 0) alacak,
                      ISNULL(SUM(CASE WHEN bakiye < 0 THEN -bakiye END), 0) borc FROM v_cari""")
        self.c["alacak"].set(para(b["alacak"]), f"Borç: {para(b['borc'])}")

        ch = QChart()
        ch.setAnimationOptions(QChart.NoAnimation)
        s1, s2 = QBarSet("Satış Cirosu"), QBarSet("Maliyet")
        s1.setColor(QColor(NAVY))
        s2.setColor(QColor("#d9534f"))
        line = QLineSeries()
        line.setName("Net Kâr")
        line.setColor(QColor("#3fae5a"))
        cats = []
        tepe = max((float(r["satis"]) for r in aylik), default=0)
        bolen, ek = (1e6, "M") if tepe >= 1e6 else (1e3, "K") if tepe >= 1e3 else (1, "")  # eksen ölçeği
        for i, r in enumerate(aylik):
            s1.append(float(r["satis"]) / bolen)
            s2.append(float(r["maliyet"]) / bolen)
            line.append(i, float(r["satis"] - r["maliyet"]) / bolen)
            cats.append(AYLAR[r["ay"] - 1][:3])
        bars = QBarSeries()
        bars.append(s1)
        bars.append(s2)
        ch.addSeries(bars)
        ch.addSeries(line)
        ax, ay = QBarCategoryAxis(), QValueAxis()
        ax.append(cats)
        kucuk = QFont(self.font().family(), 8)  # dar ekranda ay adları "O…" diye kısalmasın
        ax.setLabelsFont(kucuk)
        ay.setLabelsFont(kucuk)
        ch.setMargins(QMargins(2, 2, 2, 2))
        ay.setLabelFormat("%.1f")  # biçim metni Latin-1 dışı karakteri (₺, €) '?' yapar; birim eksen başlığında
        ay.setTitleText({"M": "Milyon ", "K": "Bin "}.get(ek, "") + sym.strip())
        ch.addAxis(ax, Qt.AlignBottom)
        ch.addAxis(ay, Qt.AlignLeft)
        for s in (bars, line):
            s.attachAxis(ax)
            s.attachAxis(ay)
        ch.legend().setAlignment(Qt.AlignBottom)
        self.chart.setChart(ch)

        clear(self.top)
        gruplar = db.q(f"""SELECT TOP 5 s.kategori, SUM({NET}) tutar FROM fatura f JOIN fatura_satir fs ON fs.fatura_id = f.id
                           JOIN stok s ON s.id = fs.stok_id WHERE f.tip = 'S' AND f.durum <> N'İptal' AND f.tarih BETWEEN ? AND ?
                           GROUP BY s.kategori ORDER BY 2 DESC""", d1, d2)
        for i, g in enumerate(gruplar, 1):
            self.top.addWidget(bar(f"{i}. {g['kategori']}", g["tutar"], gruplar[0]["tutar"], NAVY,
                                   f"{para(g['tutar'])} (%{num(g['tutar'] / kur / ciro * 100 if ciro else 0, 1)})"))
        self.top.addStretch()

        rows = []
        for r in reversed(aylik):
            oran = (r["satis"] - r["maliyet"]) / r["satis"] * 100 if r["satis"] else 0
            t = tahsil.get((r["yil"], r["ay"]), 0) / r["satis"] * 100 if r["satis"] else 0
            rows.append({"ay": f"{AYLAR[r['ay'] - 1]} {r['yil']}", "satis": r["satis"], "maliyet": r["maliyet"],
                         "kar": r["satis"] - r["maliyet"], "oran": f"%{num(oran, 1)}", "tahsilat": f"%{num(t, 1)}",
                         "durum": "Başarılı" if oran >= 20 else "Normal"})
        self.grid.sym = sym
        self.grid.load(rows)


# --- Sistem ------------------------------------------------------------------
class RolPage(QWidget):
    PERMS = ["okuma", "yazma", "guncelleme", "silme", "onay"]

    def __init__(self, win):
        super().__init__()
        self.win, self.degisen = win, 0
        lay = QVBoxLayout(self)
        g, gl = box("Seçili Rol / Kullanıcı Grubu", QGridLayout)
        self.rol = combo([])
        self.rol.currentIndexChanged.connect(self.yukle)
        self.tanim = QLabel()
        self.sablon = combo(["Şablon Seçiniz...", "Tam Yetki", "Salt Okuma", "Yetkisiz"])
        self.ara = QLineEdit(placeholderText="Modül veya ekran ara...")
        self.ara.textChanged.connect(lambda t: [self.t.setRowHidden(r, t.casefold() not in self.t.item(r, 0).text().casefold())
                                                for r in range(self.t.rowCount())])
        gl.addWidget(QLabel("Rol Seçimi:"), 0, 0); gl.addWidget(self.rol, 0, 1); gl.addWidget(self.tanim, 0, 2, 1, 3)
        gl.addWidget(QLabel("Hızlı Yetki Şablonu:"), 1, 0); gl.addWidget(self.sablon, 1, 1)
        gl.addWidget(button("Uygula", None, self.sablon_uygula), 1, 2)
        gl.addWidget(QLabel("Ekran Ara:"), 1, 3); gl.addWidget(self.ara, 1, 4)
        gl.addWidget(button("Kaydet (Ctrl+S)", None, self.kaydet), 1, 5); gl.addWidget(button("İptal", None, self.yukle), 1, 6)
        lay.addWidget(g)
        self.t = QTableWidget(0, 7)
        self.t.setHorizontalHeaderLabels(["Modül / Ekran", "Okuma (Görüntüle)", "Yazma (Ekle)", "Güncelleme", "Silme",
                                          "Onaylama", "Özel Yetkiler"])
        self.t.horizontalHeader().setStretchLastSection(True)
        self.t.setColumnWidth(0, 260)
        for c in range(1, 6):
            self.t.setColumnWidth(c, 135)
        self.t.itemChanged.connect(self._degisti)
        self.dlbl = QLabel()
        lay.addWidget(self.t, 1)
        lay.addWidget(hrow(button("Tümünü Seç", None, lambda: self._hepsi(True)),
                           button("Tümünü Kaldır", None, lambda: self._hepsi(False)),
                           button("Rol Kopyala", None, self.kopyala), button("Varsayılana Dön", None, self.yukle),
                           self.dlbl, stretch_at=4))
        QShortcut(QKeySequence("Ctrl+S"), self, self.kaydet, context=Qt.WidgetWithChildrenShortcut)
        row = QHBoxLayout()
        b1, self.logl = box("Kullanıcı İşlem Logları (Son Aktivite)")
        b2, self.sisl = box("Sistem Güvenlik & Entegrasyon Özeti", QGridLayout)
        row.addWidget(b1, 3)
        row.addWidget(b2, 2)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        cur = self.rol.currentData()
        self.rol.blockSignals(True)
        self.rol.clear()
        for r in db.q("SELECT id, ad FROM rol ORDER BY id"):
            self.rol.addItem(r["ad"], r["id"])
        self.rol.setCurrentIndex(max(self.rol.findData(cur), 0))
        self.rol.blockSignals(False)
        self.yukle()
        clear(self.logl)
        for l in db.q("""SELECT TOP 3 l.tarih, k.ad_soyad, l.islem, l.belge FROM islem_log l
                         LEFT JOIN kullanici k ON k.id = l.kullanici_id ORDER BY l.id DESC"""):
            self.logl.addWidget(QLabel(f"{l['tarih']:%d.%m %H:%M} - {l['ad_soyad'] or 'Sistem'}: {l['islem']} ({l['belge']})"))
        clear(self.sisl)
        yedek = db.val("SELECT MAX(tarih) FROM islem_log WHERE islem = N'Hızlı yedek alındı'")
        for i, t in enumerate((f"Sunucu Durumu: Aktif ({db.SERVER.split(chr(92))[-1]})",
                               f"Kullanıcı: {db.val('SELECT COUNT(*) FROM kullanici WHERE aktif = 1')} aktif",
                               "GİB e-Dönüşüm: " + ("Dosya entegrasyonu" if sv.param("e_aktif") else "Kapalı"),
                               f"Son Yedek: {yedek:%d.%m.%Y %H:%M}" if yedek else "Son Yedek: Alınmadı")):
            self.sisl.addWidget(QLabel(t), i // 2, i % 2)

    def yukle(self):
        rid = self.rol.currentData()
        if rid is None:
            return
        r = db.one("SELECT tanim, (SELECT COUNT(*) FROM kullanici WHERE rol_id = rol.id) n FROM rol WHERE id = ?", rid)
        self.tanim.setText(f"Tanım: {r['tanim'] or '-'}     Kullanıcı Sayısı: {r['n']}")
        rows = {y["ekran"]: y for y in db.q("SELECT * FROM yetki WHERE rol_id = ?", rid)}
        self.t.blockSignals(True)
        self.t.setRowCount(len(sv.EKRANLAR))
        for i, (ekran, ozel_ad) in enumerate(sv.EKRANLAR):
            y = rows.get(ekran, {})
            it = QTableWidgetItem(ekran)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.t.setItem(i, 0, it)
            for c, p in enumerate(self.PERMS + ["ozel"], 1):
                it = QTableWidgetItem(ozel_ad if p == "ozel" else "")
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if y.get(p) else Qt.Unchecked)
                self.t.setItem(i, c, it)
        self.t.blockSignals(False)
        self.degisen = 0
        self.dlbl.setText("Değiştirilen Yetki: 0")

    def _degisti(self, _):
        self.degisen += 1
        self.dlbl.setText(f"Değiştirilen Yetki: {self.degisen}")

    def _hepsi(self, on, cols=range(1, 7)):
        for r in range(self.t.rowCount()):
            for c in range(1, 7):
                self.t.item(r, c).setCheckState(Qt.Checked if on and c in cols else Qt.Unchecked)

    def sablon_uygula(self):
        s = self.sablon.currentText()
        if s != "Şablon Seçiniz...":
            self._hepsi(s != "Yetkisiz", range(1, 7) if s == "Tam Yetki" else [1])

    def kaydet(self):
        if not hata(self, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "guncelleme"):
            return
        rid = self.rol.currentData()
        with db.tx() as c:
            c.execute("DELETE FROM yetki WHERE rol_id = ?", rid)
            for i, (ekran, ozel_ad) in enumerate(sv.EKRANLAR):
                vals = [self.t.item(i, col).checkState() == Qt.Checked for col in range(1, 7)]
                c.execute("INSERT INTO yetki (rol_id, ekran, okuma, yazma, guncelleme, silme, onay, ozel_ad, ozel) "
                          "VALUES (?,?,?,?,?,?,?,?,?)", rid, ekran, *vals[:5], ozel_ad, vals[5])
        sv.log("Sistem", self.rol.currentText(), "Rol yetkileri güncellendi", "Güncellendi")
        bilgi(self, "Yetkiler kaydedildi ve açık oturumlar dahil hemen geçerli oldu.\n"
                    "Diğer kullanıcıların menüleri en geç 30 saniye içinde güncellenir.")
        self.win.yetkileri_uygula()
        self.refresh()

    def kopyala(self):
        if not hata(self, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "yazma"):
            return
        ad, ok = QInputDialog.getText(self, "Rol Kopyala", "Yeni rol adı:")
        if ok and ad.strip():
            rid = hata(self, db.save, "rol", {"ad": ad.strip(), "tanim": f"{self.rol.currentText()} kopyası"})
            if rid:
                db.conn().execute("""INSERT INTO yetki SELECT ?, ekran, okuma, yazma, guncelleme, silme, onay, ozel_ad, ozel
                                     FROM yetki WHERE rol_id = ?""", rid, self.rol.currentData())
                db.conn().commit()
                self.refresh()
                self.rol.setCurrentIndex(self.rol.findData(rid))


class SirketPage(QWidget):
    FIELDS = [("unvan", "Şirket Unvanı:"), ("vergi_dairesi", "Vergi Dairesi:"), ("vergi_no", "Vergi No:"),
              ("ticaret_sicil", "Ticaret Sicil No:"), ("adres", "Adres:"), ("ilce", "İlçe:"), ("sehir", "İl:"),
              ("telefon", "Telefon:"), ("eposta", "E-posta:")]

    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        g, gl = box("Aktif Şirket & Şube Bilgileri", QGridLayout)
        self.e = {k: QLineEdit(readOnly=True) for k, _ in self.FIELDS}
        pos = {"unvan": (0, 0, 5), "vergi_dairesi": (1, 0, 1), "vergi_no": (1, 2, 1), "ticaret_sicil": (1, 4, 1),
               "adres": (2, 0, 5), "ilce": (3, 0, 1), "sehir": (3, 2, 1), "telefon": (4, 0, 1), "eposta": (4, 2, 3)}
        for k, label in self.FIELDS:
            r, c, span = pos[k]
            gl.addWidget(QLabel(label), r, c)
            gl.addWidget(self.e[k], r, c + 1, 1, span)
        gl.addWidget(hrow(button("Düzenle", "✏️", self.duzenle), button("Kaydet (Ctrl+S)", "💾", self.kaydet)), 4, 6)
        QShortcut(QKeySequence("Ctrl+S"), self, self.kaydet, context=Qt.WidgetWithChildrenShortcut)
        self.logo = QLabel(alignment=Qt.AlignCenter)
        self.logo.setFixedSize(220, 70)
        self.logo.setStyleSheet("border: 1px dashed #b8c4d2; background: white;")
        gl.addWidget(self.logo, 0, 6, 2, 1)
        gl.addWidget(hrow(button("Logo Seç", "🖼️", self.logo_sec), button("Logo Kaldır", "🗑️", self.logo_kaldir)), 2, 6)
        lay.addWidget(g)
        g2, self.dl = box("Çalışma Dönemi & Veritabanı Durumu", QGridLayout)
        lay.addWidget(g2)
        g3, l3 = box("Son Kullanılan Belgeler & Hızlı Erişim")
        self.grid = Grid([("Belge / İşlem", "belge", "t"), ("İşlem", "islem", "t"), ("Tarih", "tarih", "d"),
                          ("Modül", "modul", "t"), ("Kullanıcı", "ad_soyad", "t"), ("Durum", "durum", "t")])
        self.grid.doubleClicked.connect(self.ac)
        l3.addWidget(self.grid)
        lay.addWidget(g3, 1)
        self.refresh()

    def refresh(self):
        self.s = db.one("SELECT TOP 1 * FROM sirket")
        for k, e in self.e.items():
            e.setText(self.s[k] or "")
            e.setReadOnly(True)
        img = yz.logo_resmi()
        if img:
            self.logo.setPixmap(QPixmap.fromImage(img).scaled(self.logo.size() - QSize(8, 8), Qt.KeepAspectRatio,
                                                               Qt.SmoothTransformation))
        else:
            self.logo.setPixmap(QPixmap())
            self.logo.setText("Logo yok")
        clear(self.dl)
        d = db.one("SELECT TOP 1 * FROM donem ORDER BY baslangic DESC")
        yedek = db.val("SELECT MAX(tarih) FROM islem_log WHERE islem = N'Hızlı yedek alındı'")
        items = [("Aktif Dönem:", f"{d['ad']} ({d['baslangic']:%d.%m.%Y} - {d['bitis']:%d.%m.%Y})"),
                 ("Durum:", f"{d['durum']} (Aktif)"), ("Veritabanı Sunucusu:", db.SERVER.upper()),
                 ("Veritabanı Adı:", db.DATABASE),
                 ("Son Yedekleme Zamanı:", f"{yedek:%d.%m.%Y %H:%M} (Başarılı)" if yedek else "Henüz yedek alınmadı"),
                 ("Yedekleme Türü:", "Manuel (Hızlı Yedek)"), ("Lisans Durumu:", "Kurum içi kullanım (denetim yok)"),
                 ("Aktif Kullanıcı:", f"{db.val('SELECT COUNT(*) FROM kullanici WHERE aktif = 1')} kullanıcı")]
        for i, (a, b) in enumerate(items):
            self.dl.addWidget(QLabel(a), i // 2, (i % 2) * 2)
            self.dl.addWidget(QLineEdit(b, readOnly=True), i // 2, (i % 2) * 2 + 1)
        self.dl.addWidget(button("Dönem Devri Başlat", "🔄", lambda: donem_devri_dialog(self.window())), 3, 4)
        self.grid.load(db.q("""SELECT TOP 20 l.*, k.ad_soyad FROM islem_log l LEFT JOIN kullanici k ON k.id = l.kullanici_id
                               WHERE l.modul <> 'Sistem' ORDER BY l.id DESC"""))

    def duzenle(self):
        if hata(self, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "guncelleme"):
            for e in self.e.values():
                e.setReadOnly(False)

    def kaydet(self):
        if self.e["unvan"].isReadOnly():
            return
        v = {k: e.text().strip() for k, e in self.e.items()}
        if not v["unvan"]:
            return bilgi(self, "Şirket unvanı zorunludur.")
        if hata(self, db.save, "sirket", v, self.s["id"]):
            sv.log("Dosya", "Şirket", "Şirket bilgileri güncellendi", "Güncellendi")
            self.refresh()

    def logo_sec(self):
        if not hata(self, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "guncelleme"):
            return
        yol, _ = QFileDialog.getOpenFileName(self, "Logo Seç", "", "Resim (*.png *.jpg *.jpeg *.bmp)")
        if not yol:
            return
        veri = yz.logo_hazirla(yol)
        if veri is None:
            return bilgi(self, "Seçilen dosya okunamadı ya da geçerli bir resim değil.")
        if hata(self, sv.sirket_logo, veri):
            self.refresh()

    def logo_kaldir(self):
        if db.val("SELECT COUNT(*) FROM sirket WHERE logo IS NOT NULL") and \
                onay(self, "Şirket logosu kaldırılsın mı? Belge çıktılarında logo yer almaz.") and \
                hata(self, sv.sirket_logo, None):
            self.refresh()

    def ac(self):
        b = self.grid.current()
        for (tablo, tip), onek in sv.BELGE_ONEK.items():
            if b and (b["belge"] or "").startswith(onek + "-"):
                return self.win.open(sv.BELGE_AD[tablo, tip]).load(b["belge"])


# --- Liste ekranları ---------------------------------------------------------
def fatura_listesi(tip, iade=False):
    sql = """SELECT f.id, f.no, f.cari_id, f.tarih, f.vade, f.belge_no, c.kod, c.unvan, f.ara_toplam - f.iskonto net,
             f.kdv, f.genel_toplam, f.durum, f.doviz, f.doviz_toplam, ISNULL(k.kapanan, 0) odenen, ISNULL(k.kalan, 0) kalan,
             CASE WHEN k.belge_no IS NULL THEN N'—' WHEN k.kalan = 0 THEN N'Ödendi'
                  WHEN k.kapanan > 0 THEN N'Kısmi' ELSE N'Açık' END odeme,
             e.durum edurum, e.gib_no, e.tur + N': ' + e.durum ebelge
             FROM fatura f JOIN cari c ON c.id = f.cari_id
             LEFT JOIN v_cari_kalem k ON k.cari_id = f.cari_id AND k.belge_no = f.no
             LEFT JOIN ebelge e ON e.kaynak = 'fatura' AND e.belge_no = f.no
             WHERE f.tip = ? AND f.iade = ? ORDER BY f.tarih DESC, f.no DESC"""
    tur = sv.belge_turu("fatura", iade)

    def fetch():
        return [{**r, "dvz": f"{num(r['doviz_toplam'], 2)} {r['doviz']}" if r["doviz"] != "TRY" else ""}
                for r in db.q(sql, tip, iade)]

    def page(w):
        def iade_olustur():
            r = lp.grid.current()
            if r:
                p = w.open(sv.BELGE_AD["iade", tip])
                p.yeni()
                p.aktar_belge("fatura", db.one("SELECT * FROM v_fatura WHERE id = ?", r["id"]))

        def islem(k):
            r = lp.grid.current()
            if r and fatura_islem(w, k, r["no"]):
                lp.refresh()

        satir = lambda r: {**r, "tip": tip, "iade": iade}
        buttons = [("Yeni İade Faturası" if iade else "Yeni Fatura", "📄", lambda: w.open(sv.BELGE_AD[tur, tip]).yeni())]
        if not iade:
            buttons.append(("İade Oluştur", "↩️", iade_olustur,
                            lambda r: "İptal edilmiş fatura iade edilemez." if r["durum"] == "İptal" else None))
        buttons += [("Kesinleştir", "🔒", lambda: islem("kesinlestir"), lambda r: fatura_engeli(satir(r), "kesinlestir")),
                    ("İptal Et", "🚫", lambda: islem("iptal"), lambda r: fatura_engeli(satir(r), "iptal")),
                    ("Tahsilat" if (tip == "S") != iade else "Ödeme Yap", "💰", lambda: islem("tahsilat"),
                     lambda r: fatura_engeli(satir(r), "tahsilat"))]
        if not iade:
            buttons.append(("Taksit Planı", "📅", lambda: islem("taksit"), lambda r: fatura_engeli(satir(r), "taksit")))
        if tip == "S" and not iade:
            buttons.append(("e-Belge Gönder", "📤", lambda: ebelge_gonder(w, "fatura", lp.grid.current(), lp.refresh),
                            lambda r: ebelge_engeli(r, "fatura")))
        lp = ListPage("İade Faturaları" if iade else "Fatura Listesi", [
            ("Fatura No", "no", "t"), ("Tarih", "tarih", "d"),
            ("İade Edilen Fatura", "belge_no", "t") if iade else ("Vade", "vade", "d"), ("Cari Kodu", "kod", "t"),
            ("Cari Unvanı", "unvan", "t"), ("Net Tutar", "net", "tl"), ("KDV", "kdv", "tl"),
            ("Genel Toplam", "genel_toplam", "tl"), ("Döviz Tutarı", "dvz", "t"), ("Ödenen", "odenen", "tl"),
            ("Kalan", "kalan", "tl"), ("Ödeme", "odeme", "st"), ("Durum", "durum", "st"),
            *([("e-Belge", "ebelge", "t")] if tip == "S" and not iade else [])], fetch, buttons,
            on_open=lambda r: w.open(sv.BELGE_AD[tur, tip]).load(r["no"]))
        return lp
    return page


LISTE_AD = {("talep", "A"): "Satın Alma Talepleri", ("teklif", "S"): "Satış Teklifleri",
            ("teklif", "A"): "Tedarikçi Teklifleri", ("siparis", "S"): "Satış Siparişleri",
            ("siparis", "A"): "Satın Alma Siparişleri", ("irsaliye", "S"): "Satış İrsaliyeleri",
            ("irsaliye", "A"): "Alış İrsaliyeleri"}


def belge_listesi(tablo, tip):
    """Talep / sipariş / irsaliye listesi: çift tık açar, butonlar onaylar ya da sonraki belgeye aktarır."""
    def page(w):
        def aktar(hedef):
            b = lp.grid.current()
            if b:
                p = w.open(sv.BELGE_AD[hedef, tip])
                p.yeni()
                p.aktar_belge(tablo, b)

        def islem(fn, soru=None):
            b = lp.grid.current()
            if b and (soru is None or onay(w, soru.format(b["no"]))) and hata(w, fn, b["no"]):
                lp.refresh()

        def reddet():
            b = lp.grid.current()
            neden, ok = QInputDialog.getText(w, "Talebi Reddet", "Ret nedeni:") if b else ("", False)
            if ok and hata(w, sv.talep_reddet, b["no"], neden):
                lp.refresh()

        tarih2 = {"siparis": ("Teslim Tarihi", "teslim_tarihi", "d"), "talep": ("İhtiyaç Tarihi", "ihtiyac_tarihi", "d"),
                  "teklif": ("Geçerlilik", "gecerlilik", "d"),
                  "irsaliye": ("Depo", "depo", "t")}[tablo]
        kisa = {"talep": "Talep", "siparis": "Sipariş", "irsaliye": "İrsaliye", "teklif": "Teklif"}[tablo]
        buttons = [(f"Yeni {kisa}", "📄", lambda: w.open(sv.BELGE_AD[tablo, tip]).yeni())]
        if tablo == "talep":
            engel = lambda k: lambda r: talep_engeli(r, k)
            buttons += [("Onaya Gönder", "📨", lambda: islem(sv.talep_onaya_gonder), engel("gonder")),
                        ("Onayla", "✅", lambda: islem(sv.talep_onayla, "{} onaylansın mı?"), engel("onayla")),
                        ("Reddet", "⛔", reddet, engel("reddet")),
                        ("Siparişe Aktar", "🛒", lambda: aktar("siparis"), engel("aktar"))]
        elif tablo == "teklif":
            def teklif_reddet():
                b = lp.grid.current()
                neden, ok = QInputDialog.getText(w, f"{b['no']} - Teklifi Reddet", "Ret nedeni:") if b else ("", False)
                if ok and hata(w, sv.teklif_reddet, b["no"], neden):
                    lp.refresh()
            buttons += [("Siparişe Aktar", "🛒", lambda: aktar("siparis"),
                         lambda r: None if r["durum"] in ("Açık", "Kısmi Siparişleşti") else
                         f"Teklif '{r['durum']}'; siparişe aktarılamaz."),
                        ("Reddet", "⛔", teklif_reddet,
                         lambda r: f"Teklif '{r['durum']}'." if r["durum"] in ("Reddedildi", "Siparişleşti") else
                         None if sv.yetkili(sv._ekran("teklif", tip), "guncelleme") else "Güncelleme yetkiniz yok.")]
        elif tablo == "siparis":
            acik_siparis = lambda r: None if r["durum"] in ("Açık", "Kısmi Teslim") else \
                f"Sipariş '{r['durum']}' durumunda; aktarılacak kalan miktar yok."
            iptal_engel = lambda r: acik_siparis(r) or (
                None if sv.yetkili(sv._ekran("siparis", tip), "silme") else "Sipariş iptal yetkiniz yok.")
            buttons += [("İrsaliye Oluştur", "🚚", lambda: aktar("irsaliye"), acik_siparis),
                        ("Faturaya Aktar", "🧾", lambda: aktar("fatura"), acik_siparis),
                        ("İptal Et", "🚫", lambda: islem(sv.siparis_iptal, "{} iptal edilsin mi? Teslim edilmiş kısım "
                                                                         "korunur, kalan miktar kapanır."), iptal_engel)]
        else:
            buttons.append(("Faturaya Aktar", "🧾", lambda: aktar("fatura"),
                            lambda r: None if r["durum"] != "Faturalandı" else "İrsaliye tamamen faturalandı."))
            if tip == "S":
                buttons.append(("e-İrsaliye Gönder", "📤",
                                lambda: ebelge_gonder(w, "irsaliye", lp.grid.current(), lp.refresh),
                                lambda r: ebelge_engeli(r, "irsaliye")))
        cari = [("Talep Eden", "talep_eden", "t"), ("Önerilen Tedarikçi", "unvan", "t")] if tablo == "talep" else \
            [("Cari Kodu", "cari_kod", "t"), ("Cari Unvanı", "unvan", "t")]
        lp = ListPage(LISTE_AD[tablo, tip], [("Belge No", "no", "t"), ("Tarih", "tarih", "d"), tarih2, *cari,
                                            ("Miktar", "miktar", "n"), ("Genel Toplam", "genel_toplam", "tl"),
                                            ("Durum", "durum", "st"),
                                            *([("e-İrsaliye", "ebelge", "t")] if tablo == "irsaliye" and tip == "S" else [])],
                      lambda: db.q(f"""SELECT v.*, e.durum edurum, e.gib_no, e.gib_no + N': ' + e.durum ebelge
                                      FROM v_{tablo} v LEFT JOIN ebelge e ON e.kaynak = ? AND e.belge_no = v.no
                                      WHERE v.tip = ? ORDER BY v.tarih DESC, v.no DESC""", tablo, tip), buttons,
                      on_open=lambda r: w.open(sv.BELGE_AD[tablo, tip]).load(r["no"]))
        return lp
    return page


def yazdir_aktif(w):
    """Ribbon Yazdır: açık belgeyi ya da ekrandaki listeyi (arama süzgeciyle) önizler, yazdırır, PDF'e kaydeder."""
    p = w.docs.currentWidget()
    if isinstance(p, BelgePage):
        return p.yazdir()
    grid = getattr(p, "grid", None)
    if not hasattr(grid, "cols"):
        return bilgi(w, "Bu ekranda yazdırılacak belge ya da liste yok.")
    # liste çıktısı veri dışa aktarımıdır: Excel'e aktarma ile aynı yetki
    if not (sv.yetkili("Raporlar - Mali Analizler", "ozel") or sv.kullanici["rol"].startswith("Yönetici")):
        return bilgi(w, "Liste yazdırma / PDF yetkiniz yok (Excel'e Aktarabilir özel yetkisi gerekir).")
    baslik = p.property("nav")
    yz.onizleme(w, yz.liste_html(baslik, grid), baslik, yatay=len(grid.cols) > 6).exec()


def kaydet_aktif(w):
    """Ribbon Kaydet: açık belge ekranını kaydeder."""
    p = w.docs.currentWidget()
    if isinstance(p, BelgePage):
        p.kaydet()
    else:
        bilgi(w, "Kaydedilecek açık bir belge yok.")


def lst(title, cols, sql, *params, buttons=()):
    return lambda w: ListPage(title, cols, lambda: db.q(sql, *params), buttons)


def cari_bazli(tip):
    return lambda w: tarihli("Cari Bazlı Analiz", CARI_COLS[:2] + [
        ("Fatura Adedi", "adet", "n"), ("Net Tutar", "net", "tl"), ("Genel Toplam", "toplam", "tl")],
        lambda b, e: db.q(f"""SELECT c.kod, c.unvan, COUNT(*) adet, SUM({ISARET} * (f.ara_toplam - f.iskonto)) net,
                                SUM({ISARET} * f.genel_toplam) toplam
                         FROM fatura f JOIN cari c ON c.id = f.cari_id WHERE f.tip = ? AND f.durum <> N'İptal'
                         AND f.tarih BETWEEN ? AND ? GROUP BY c.kod, c.unvan ORDER BY 4 DESC""", tip, b, e),
        muhasebe=False)


def aylik_rapor(w):
    def fetch(b, e):
        rows = db.q(f"""SELECT YEAR(f.tarih) yil, MONTH(f.tarih) ay, COUNT(DISTINCT f.id) adet, SUM({NET}) satis,
                        SUM({MALIYET}) maliyet FROM fatura f JOIN fatura_satir fs ON fs.fatura_id = f.id
                        JOIN stok s ON s.id = fs.stok_id {SATIR_MALIYET} WHERE f.tip = 'S' AND f.durum <> N'İptal' AND f.tarih BETWEEN ? AND ?
                        GROUP BY YEAR(f.tarih), MONTH(f.tarih) ORDER BY 1 DESC, 2 DESC""", b, e)
        for r in rows:
            r["donem"], r["kar"] = f"{AYLAR[r['ay'] - 1]} {r['yil']}", r["satis"] - r["maliyet"]
            r["oran"] = f"%{num(r['kar'] / r['satis'] * 100 if r['satis'] else 0, 1)}"
        return rows
    return tarihli("Aylık Satış / Kâr-Zarar Analizi", [("Dönem", "donem", "t"), ("Fatura Adedi", "adet", "n"),
                   ("Satış", "satis", "tl"), ("Maliyet", "maliyet", "tl"), ("Brüt Kâr", "kar", "tl"), ("Kâr Oranı", "oran", "t")],
                   fetch, muhasebe=False)


def nakit_rapor(w):
    def fetch(b, e):
        rows = db.q("""SELECT YEAR(tarih) yil, MONTH(tarih) ay, SUM(giris) giris, SUM(cikis) cikis FROM finans_hareket
                       WHERE belge_no <> 'DEVIR' AND belge_no NOT LIKE 'VRM%' AND tarih BETWEEN ? AND ?
                       GROUP BY YEAR(tarih), MONTH(tarih) ORDER BY 1 DESC, 2 DESC""", b, e)
        for r in rows:
            r["donem"], r["net"] = f"{AYLAR[r['ay'] - 1]} {r['yil']}", r["giris"] - r["cikis"]
        return rows
    return tarihli("Nakit Akış Raporu", [("Dönem", "donem", "t"), ("Gelir (Giriş)", "giris", "tl"),
                                         ("Gider (Çıkış)", "cikis", "tl"), ("Net", "net", "tl")], fetch, muhasebe=False)


FIN_COLS = [("Tarih", "tarih", "d"), ("Belge No", "belge_no", "t"), ("Hesap", "hesap", "t"), ("Cari", "unvan", "t"),
            ("Açıklama", "aciklama", "t"), ("Giriş", "giris", "tl"), ("Çıkış", "cikis", "tl")]
FIN_SQL = """SELECT h.*, CASE h.hesap_tip WHEN 'K' THEN (SELECT ad FROM kasa WHERE id = h.hesap_id)
             ELSE (SELECT banka FROM banka_hesap WHERE id = h.hesap_id) END hesap, c.unvan
             FROM finans_hareket h LEFT JOIN cari c ON c.id = h.cari_id WHERE {} ORDER BY h.tarih DESC, h.id DESC"""
STOK_HAR_SQL = """SELECT h.*, s.kod, s.ad, d.ad depo FROM stok_hareket h JOIN stok s ON s.id = h.stok_id
                  JOIN depo d ON d.id = h.depo_id WHERE {} ORDER BY h.tarih DESC, h.id DESC"""
STOK_HAR_COLS = [("Tarih", "tarih", "d"), ("Belge No", "belge_no", "t"), ("Stok Kodu", "kod", "t"), ("Ürün", "ad", "t"),
                 ("Depo", "depo", "t"), ("Lot / Seri", "lot", "t"), ("Açıklama", "aciklama", "t"), ("Giriş", "giris", "n"),
                 ("Çıkış", "cikis", "n")]
CARI_LIST_COLS = CARI_COLS + [("Telefon", "telefon", "t"), ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl"),
                              ("Bakiye", "bakiye", "tl"), ("Risk Limiti", "risk_limiti", "tl")]
LOG = lst("Kullanıcı İşlem Logları", [("Tarih", "tarih", "d"), ("Kullanıcı", "ad_soyad", "t"), ("Modül", "modul", "t"),
                                       ("Belge", "belge", "t"), ("İşlem", "islem", "t"), ("Durum", "durum", "t")],
          "SELECT l.*, k.ad_soyad FROM islem_log l LEFT JOIN kullanici k ON k.id = l.kullanici_id ORDER BY l.id DESC")
KRITIK = lst("Kritik Stok Uyarıları", STOK_COLS + [("Kritik", "kritik", "n"), ("Eksik", "eksik", "n")],
             "SELECT *, kritik - miktar eksik FROM v_stok WHERE miktar < kritik ORDER BY kod")
ENVANTER = lst("Envanter Değer Raporu", STOK_COLS + [("Birim Maliyet", "birim_maliyet", "tl"), ("Toplam Değer", "deger", "tl")],
               "SELECT * FROM v_stok ORDER BY deger DESC")

SIPARIS_TAKIP = lst("Müşteri Sipariş Takibi", [
    ("Sipariş No", "no", "t"), ("Teslim Tarihi", "teslim_tarihi", "d"), ("Cari Unvanı", "unvan", "t"),
    ("Stok Kodu", "kod", "t"), ("Ürün", "ad", "t"), ("Sipariş", "miktar", "n"), ("Teslim", "teslim", "n"),
    ("Kalan", "kalan", "n")],
    """SELECT s.no, s.teslim_tarihi, c.unvan, st.kod, st.ad, v.miktar, v.teslim, v.kalan FROM v_siparis_satir v
       JOIN siparis s ON s.id = v.siparis_id JOIN cari c ON c.id = s.cari_id JOIN stok st ON st.id = v.stok_id
       WHERE s.tip = 'S' AND s.iptal = 0 AND v.kalan > 0 ORDER BY s.teslim_tarihi, s.no""")
P = Placeholder


def ph(title):
    return lambda w: P(title)


# --- e-Dönüşüm -----------------------------------------------------------------------
def ebelge_engeli(r, kaynak):
    if not sv.param("e_aktif"):
        return "e-Dönüşüm kapalı (Sistem → E-Dönüşüm Ayarları)."
    if r.get("edurum") and r["edurum"] != "Hata":
        return f"Zaten gönderildi ({r['gib_no']}, {r['edurum']})."
    if kaynak == "fatura" and r.get("durum") != "Kesinleşti":
        return "Önce faturayı kesinleştirin." if r.get("durum") == "Kaydedildi" else "İptal edilmiş fatura gönderilemez."
    return None


def ebelge_gonder(win, kaynak, r, sonra=None):
    if not r:
        return
    if kaynak == "fatura":
        if not onay(win, f"{r['no']} e-belge olarak gönderilsin mi?\nAlıcının e-Fatura posta kutusu varsa e-Fatura, "
                         "yoksa e-Arşiv faturası oluşturulur; gönderilen belge değiştirilemez."):
            return
        gib = hata(win, sv.efatura_gonder, r["no"])
    else:
        v = FormDialog.ask(win, f"{r['no']} - e-İrsaliye Sevk Bilgileri", [
            ("plaka", "Araç Plakası *:", "t"), ("sofor", "Şoför Adı Soyadı *:", "t"), ("tckn", "Şoför TCKN *:", "t")])
        gib = v and hata(win, sv.eirsaliye_gonder, r["no"], v["plaka"], v["sofor"], v["tckn"])
    if gib:
        bilgi(win, f"{r['no']} gönderildi: {gib}\n{db.val('SELECT yanit FROM ebelge WHERE gib_no = ?', gib)}")
    if sonra:
        sonra()  # hata olsa da numara ayrılmış olabilir; liste güncellensin


def ebelge_aktif(w):
    """Ribbon 'e-Fatura Gönder': açık satış faturasını gönderir; yoksa giden kutusunu açar."""
    p = w.docs.currentWidget()
    if isinstance(p, BelgePage) and p.tablo == "fatura" and p.tip == "S" and not p.iade and p.no.text():
        f = db.one("""SELECT f.no, f.durum, e.durum edurum, e.gib_no FROM fatura f
                      LEFT JOIN ebelge e ON e.kaynak = 'fatura' AND e.belge_no = f.no WHERE f.no = ?""", p.no.text())
        if f:
            neden = ebelge_engeli(f, "fatura")
            return bilgi(w, neden) if neden else ebelge_gonder(w, "fatura", f)
    w.open("e-Belge Giden Kutusu")


def ebelge_listesi(w):
    def secili():
        return lp.grid.current()

    def xml_kaydet():
        r = secili()
        yol, _ = QFileDialog.getSaveFileName(w, "UBL-TR XML Kaydet", f"{r['gib_no']}.xml", "XML (*.xml)")
        if yol:
            with open(yol, "w", encoding="utf-8") as f:
                f.write(db.val("SELECT xml FROM ebelge WHERE id = ?", r["id"]))
            bilgi(w, f"Kaydedildi:\n{yol}")

    def yanit(kabul):
        r = secili()
        neden, ok = ("", True) if kabul else QInputDialog.getText(w, f"{r['gib_no']} - Red", "Alıcının red nedeni:")
        if ok and hata(w, sv.ebelge_yanit, r["id"], kabul, neden):
            lp.refresh()

    def yeniden():
        gib = hata(w, sv.ebelge_yeniden_gonder, secili()["id"])
        lp.refresh()
        if gib:
            bilgi(w, f"{gib} gönderildi.")

    bekleyen = lambda r: None if r["durum"] == "Yanıt Bekliyor" else "Yalnızca yanıt bekleyen ticari faturada."
    lp = ListPage("e-Belge Giden Kutusu (dosya entegrasyonu)", [
        ("Tarih", "olusturma", "d"), ("GİB No", "gib_no", "t"), ("Tür", "tur", "t"), ("Senaryo", "senaryo", "t"),
        ("Belge No", "belge_no", "t"), ("Cari Unvanı", "unvan", "t"), ("Tutar", "tutar", "tl"),
        ("Durum", "durum", "st"), ("Yanıt / Açıklama", "yanit", "t")],
        lambda: db.q("""SELECT e.id, e.olusturma, e.gib_no, e.tur, e.senaryo, e.belge_no, e.kaynak, e.durum, e.yanit,
                        c.unvan, COALESCE(f.genel_toplam, i.genel_toplam) tutar FROM ebelge e
                        LEFT JOIN fatura f ON e.kaynak = 'fatura' AND f.no = e.belge_no
                        LEFT JOIN irsaliye i ON e.kaynak = 'irsaliye' AND i.no = e.belge_no
                        LEFT JOIN cari c ON c.id = COALESCE(f.cari_id, i.cari_id) ORDER BY e.id DESC"""),
        [("XML Kaydet", "💾", xml_kaydet, lambda r: None),
         ("Yeniden Gönder", "🔁", yeniden,
          lambda r: None if r["durum"] == "Hata" and r["kaynak"] == "fatura" else
          "Yalnızca gönderilemeyen faturada (e-İrsaliye listeden yeniden gönderilir)."),
         ("Kabul Edildi", "✅", lambda: yanit(True), bekleyen),
         ("Reddedildi", "⛔", lambda: yanit(False), bekleyen)],
        on_open=lambda r: w.open("Satış Faturası" if r["kaynak"] == "fatura" else "Satış İrsaliyesi").load(r["belge_no"]))
    return lp


# --- Teklif, fiyat listesi, fire / sarf, barkod, veri aktarımı ------------------------
TEKLIF_KARSILASTIRMA = lambda w: ListPage(  # noqa: E731
    "Tedarikçi Teklif Karşılaştırma (açık teklifler; 1 = en uygun net fiyat)", [
        ("Stok Kodu", "kod", "t"), ("Ürün", "ad", "t"), ("Fiyat Sırası", "sira", "n"), ("Tedarikçi", "unvan", "t"),
        ("Teklif No", "no", "t"), ("Geçerlilik", "gecerlilik", "d"), ("Miktar", "miktar", "n"),
        ("Birim Fiyat", "birim_fiyat", "tl"), ("İsk. %", "isk", "n"), ("Net Birim Fiyat", "net_fiyat", "tl")],
    sv.teklif_karsilastirma, on_open=lambda r: w.open("Tedarikçi Teklifi").load(r["no"]))


SIMGE = {"USD": "$", "EUR": "€", "GBP": "£"}


def kirp(s, n):
    """Uzun adı n karaktere kısaltır; kesildiğini '…' ile belli eder."""
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"
DEGERLEME_COLS = [("Tür", "tur", "t"), ("Belge / Hesap", "ad", "t"), ("Döviz Tutar", "doviz_tutar", "n"),
                  ("Döviz", "doviz", "t"), ("Eski Kur", "eski_kur", "n"), ("Değerleme Kuru", "kur", "n"),
                  ("Defter (TL)", "defter_tl", "tl"), ("Değerlenmiş (TL)", "degerli_tl", "tl"), ("Fark", "tutar", "tl")]


def _degerleme_adlari(rows):
    for r in rows:
        r["ad"] = r["belge_no"] or db.val("SELECT banka + ' - ' + RIGHT(iban, 7) FROM banka_hesap WHERE id = ?", r["banka_id"])
        r["tur"] = "Cari (fatura)" if r["tur"] == "cari" else "Banka"
    return rows


def kur_degerleme_listesi(w):
    def yeni():
        dovizler = db.q("SELECT doviz, kur FROM doviz_kur WHERE doviz <> 'TRY' ORDER BY doviz")
        v = FormDialog.ask(w, "Dönem Sonu Kur Değerlemesi", [("tarih", "Değerleme Tarihi:", "d")] +
                           [(d["doviz"], f"{d['doviz']} değerleme kuru (₺):", "m") for d in dovizler],
                           {d["doviz"]: d["kur"] for d in dovizler})
        if not v:
            return
        kurlar = {d["doviz"]: v[d["doviz"]] for d in dovizler}
        satirlar = hata(w, sv.kur_degerleme, v["tarih"], kurlar, False)
        if satirlar is None:
            return
        if not satirlar:
            return bilgi(w, "Değerlenecek açık dövizli kalem ya da kur farkı yok.")
        lehte = sum(x["tutar"] for x in satirlar if x["tutar"] > 0)
        aleyhte = -sum(x["tutar"] for x in satirlar if x["tutar"] < 0)
        if onay(w, f"{len(satirlar)} kalem değerlenecek.\nLehimize (646): {tl(lehte)}\nAleyhimize (656): {tl(aleyhte)}"
                   f"\nNet: {tl(lehte - aleyhte)}\n\nKayıt değerleme gününe, ters kaydı ertesi güne yazılır. Kaydedilsin mi?"):
            if hata(w, sv.kur_degerleme, v["tarih"], kurlar):
                page.refresh()

    def detay():
        r = page.grid.current()
        if r:
            Picker(w, f"{r['no']} - Kur Değerlemesi ({r['kurlar']})", DEGERLEME_COLS, _degerleme_adlari(db.q(
                "SELECT * FROM kur_degerleme_satir WHERE degerleme_id = ? ORDER BY tur, belge_no", r["id"]))).exec()

    def sil():
        r = page.grid.current()
        if r and onay(w, f"{r['no']} kur değerlemesi ve ters kaydı silinsin mi?") and hata(w, sv.kur_degerleme_sil, r["no"]):
            page.refresh()
    page = ListPage("Dönem Sonu Kur Değerlemesi (fark 646 / 656; ertesi gün ters kayıt)", [
        ("No", "no", "t"), ("Tarih", "tarih", "d"), ("Kurlar", "kurlar", "t"), ("Kalem", "kalem", "n"),
        ("Lehimize", "lehte", "tl"), ("Aleyhimize", "aleyhte", "tl"), ("Net", "net", "tl")],
        lambda: db.q("""SELECT d.*, COUNT(s.id) kalem, SUM(CASE WHEN s.tutar > 0 THEN s.tutar ELSE 0 END) lehte,
                        SUM(CASE WHEN s.tutar < 0 THEN -s.tutar ELSE 0 END) aleyhte, SUM(s.tutar) net
                        FROM kur_degerleme d LEFT JOIN kur_degerleme_satir s ON s.degerleme_id = d.id
                        GROUP BY d.id, d.no, d.tarih, d.kurlar, d.olusturma, d.kullanici_id ORDER BY d.tarih DESC"""),
        [("Yeni Değerleme", "💱", yeni), ("Detay", "🔍", detay, lambda r: None),
         ("Sil", "❌", sil, lambda r: None if sv.yetkili("Finans - Banka & Kasa", "silme") else "Silme yetkiniz yok.")],
        on_open=lambda r: detay())
    return page


def pos_listesi(w):
    def yeni():
        ilk = db.one("SELECT TOP 1 id FROM pos_tanim WHERE aktif = 1 ORDER BY ad")
        if not ilk:
            return bilgi(w, "Önce 'POS Tanımları'ndan bir POS tanımlayın.")
        finans_dialog(w, "Tahsilat", hesap=f"P:{ilk['id']}")
        page.refresh()

    def aktar():
        v = FormDialog.ask(w, "POS Bakiyesini Bankaya Aktar", [("tarih", "Aktarım (valör) tarihi:", "d")])
        if not v:
            return
        bekleyen = db.one("""SELECT COUNT(*) adet, ISNULL(SUM(tutar - komisyon), 0) net FROM pos_hareket
                             WHERE durum = N'Bekliyor' AND valor <= ?""", v["tarih"])
        if not bekleyen["adet"]:
            return bilgi(w, f"{v['tarih']:%d.%m.%Y} tarihine kadar valörü gelen bekleyen POS tahsilatı yok.")
        if onay(w, f"{bekleyen['adet']} tahsilat, net {tl(bekleyen['net'])} bankaya aktarılsın mı?"):
            nolar = hata(w, sv.pos_aktar, v["tarih"])
            if nolar:
                bilgi(w, "Aktarım fişleri: " + ", ".join(nolar))
                page.refresh()

    def iptal():
        r = page.grid.current()
        neden, ok = QInputDialog.getText(w, f"{r['no']} - POS İptali", "İptal nedeni:") if r else ("", False)
        if ok and hata(w, sv.pos_iptal, r["no"], neden):
            page.refresh()
    page = ListPage("Banka POS Hareketleri (valörü gelen tahsilat komisyon düşülerek bankaya aktarılır)", [
        ("Belge No", "no", "t"), ("Tarih", "tarih", "d"), ("POS", "pos", "t"), ("Cari", "unvan", "t"),
        ("Tutar", "tutar", "tl"), ("Komisyon", "komisyon", "tl"), ("Net", "net", "tl"), ("Valör", "valor", "d"),
        ("Durum", "durum", "st"), ("Aktarım", "aktarim_no", "t")],
        lambda: db.q("""SELECT h.*, p.ad pos, c.unvan, h.tutar - h.komisyon net FROM pos_hareket h
                        JOIN pos_tanim p ON p.id = h.pos_id JOIN cari c ON c.id = h.cari_id
                        ORDER BY h.tarih DESC, h.id DESC"""),
        [("Yeni POS Tahsilatı", "💳", yeni), ("Vadesi Gelenleri Bankaya Aktar", "🏦", aktar),
         ("İptal Et", "⛔", iptal, lambda r: None if r["durum"] == "Bekliyor" else f"Tahsilat '{r['durum']}'."),
         ("POS Tanımları", "⚙️", lambda: w.open("POS Tanımları"))])
    return page


def pos_tanimlari(w):
    def form(r=None):
        bankalar = [(f"{b['banka']} - {b['iban'][-7:]}", b["id"])
                    for b in db.q("SELECT id, banka, iban FROM banka_hesap WHERE doviz = 'TRY' ORDER BY id")]
        v = FormDialog.ask(w, "POS Tanımı", [("ad", "POS Adı *:", "t"), ("banka_hesap_id", "Bağlı Banka Hesabı:", "c",
                                                                        bankalar),
                                             ("komisyon", "Komisyon (%):", "m"), ("valor_gun", "Valör (gün):", "m"),
                                             ("aktif", "Durum:", "c", [("Aktif", True), ("Pasif", False)])],
                           r and {k: r[k] for k in ("ad", "banka_hesap_id", "komisyon", "valor_gun")} | {
                               "aktif": bool(r["aktif"])})
        if v and hata(w, sv.pos_kaydet, v, r and r["id"]):
            page.refresh()
    page = ListPage("POS Tanımları", [("POS", "ad", "t"), ("Banka Hesabı", "banka", "t"), ("Komisyon %", "komisyon", "n"),
                                      ("Valör (gün)", "valor_gun", "n"), ("Bekleyen", "bekleyen", "tl"),
                                      ("Durum", "durum", "st")],
                    lambda: db.q("""SELECT p.*, b.banka + ' - ' + RIGHT(b.iban, 7) banka,
                                    CASE p.aktif WHEN 1 THEN N'Aktif' ELSE N'Pasif' END durum,
                                    (SELECT ISNULL(SUM(tutar), 0) FROM pos_hareket h WHERE h.pos_id = p.id
                                     AND h.durum = N'Bekliyor') bekleyen
                                    FROM pos_tanim p JOIN banka_hesap b ON b.id = p.banka_hesap_id ORDER BY p.ad"""),
                    [("Yeni POS", "➕", lambda: form()),
                     ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()), lambda r: None)],
                    on_open=form)
    return page

KUR_FARKI = lambda w: tarihli("Kur Farkı Belgeleri (+ lehimize: 646, - aleyhimize: 656; KDV dahil)", [  # noqa: E731
    ("Belge No", "no", "t"), ("Tarih", "tarih", "d"), ("Cari", "unvan", "t"), ("Fatura", "fatura_no", "t"),
    ("Ödeme", "odeme_no", "t"), ("Kapanan Döviz", "doviz_tutar", "n"), ("Döviz", "doviz", "t"),
    ("Fatura Kuru", "fatura_kur", "n"), ("Ödeme Kuru", "odeme_kur", "n"), ("Kur Farkı", "tutar", "tl"),
    ("KDV", "kdv", "tl")],
    lambda b, e: db.q("""SELECT k.*, c.unvan FROM kur_farki k JOIN cari c ON c.id = k.cari_id
                         WHERE k.tarih BETWEEN ? AND ? ORDER BY k.tarih DESC, k.id DESC""", b, e), muhasebe=False)


def doviz_kurlari(w):
    def guncelle():
        r = page.grid.current()
        v = r and FormDialog.ask(w, f"{r['doviz']} Kuru", [("kur", f"1 {r['doviz']} = ? ₺:", "m")], {"kur": r["kur"]})
        if v and hata(w, sv.kur_kaydet, r["doviz"], v["kur"]):
            page.refresh()
    page = ListPage("Döviz Kurları (yeni belgelerde ve rapor döviz gösteriminde kullanılır)",
                    [("Döviz", "doviz", "t"), ("Kur (₺)", "kur", "n")], lambda: db.q("SELECT * FROM doviz_kur ORDER BY doviz"),
                    [("Kur Güncelle", "✏️", guncelle,
                      lambda r: None if sv.yetkili("Finans - Banka & Kasa", "guncelleme") else "Güncelleme yetkiniz yok.")],
                    on_open=lambda r: guncelle())
    return page


def fire_dialog(win, stok_id=None):
    stoklar = [(f"{r['kod']} - {r['ad']}", r["id"]) for r in db.q("SELECT id, kod, ad FROM stok ORDER BY kod")]
    v = FormDialog.ask(win, "Fire / Sarf Çıkış Fişi", [
        ("tur", "Fiş Türü:", "c", [("Fire (bozulan, kırılan, kayıp) → 659", "Fire"),
                                   ("Sarf (işletme içi kullanım) → 770", "Sarf")]),
        ("stok_id", "Stok *:", "c", stoklar), ("depo_id", "Depo:", "c", depolar()), ("miktar", "Miktar *:", "m"),
        ("tarih", "Tarih:", "d"), ("aciklama", "Neden / Açıklama *:", "t"), ("lot", "Lot / Seri No (takipli stokta):", "t")],
        {"stok_id": stok_id} if stok_id else None)
    no = v and hata(win, sv.fire_fisi, v["tur"], v["stok_id"], v["depo_id"], v["miktar"], v["tarih"], v["aciklama"],
                    v.get("lot"))
    if no:
        bilgi(win, f"{v['tur']} fişi kaydedildi: {no}")
        win.refresh_current()
    return no


def lot_listesi(w):
    def hareketler(r):
        Picker(w, f"{r['kod']} / {r['lot']} - Lot Hareketleri", STOK_HAR_COLS, db.q(
            STOK_HAR_SQL.format("h.stok_id = ? AND h.lot = ?"), r["stok_id"], r["lot"])).exec()
    page = ListPage("Lot / Seri Takibi (depo bazında lot bakiyeleri; çift tıkla: hareketler)", [
        ("Stok Kodu", "kod", "t"), ("Ürün", "ad", "t"), ("Depo", "depo", "t"), ("Lot / Seri", "lot", "t"),
        ("İlk Giriş", "ilk", "d"), ("Son Hareket", "son", "d"), ("Giriş", "giris", "n"), ("Çıkış", "cikis", "n"),
        ("Bakiye", "bakiye", "n")],
        lambda: db.q("""SELECT h.stok_id, s.kod, s.ad, d.ad depo, h.lot, MIN(h.tarih) ilk, MAX(h.tarih) son,
                        SUM(h.giris) giris, SUM(h.cikis) cikis, SUM(h.giris - h.cikis) bakiye
                        FROM stok_hareket h JOIN stok s ON s.id = h.stok_id JOIN depo d ON d.id = h.depo_id
                        WHERE h.lot IS NOT NULL GROUP BY h.stok_id, s.kod, s.ad, d.ad, h.lot
                        ORDER BY CASE WHEN SUM(h.giris - h.cikis) <> 0 THEN 0 ELSE 1 END, s.kod, MIN(h.tarih)"""),
        [("Hareketler", "🔍", lambda: page.grid.current() and hareketler(page.grid.current()), lambda r: None)],
        on_open=hareketler)
    return page


def fire_listesi(w):
    def fetch():
        rows = db.q(STOK_HAR_SQL.format("(h.belge_no LIKE 'FIR-%' OR h.belge_no LIKE 'SRF-%')"))
        for r in rows:
            r["tur"], r["tutar"] = ("Fire" if r["belge_no"].startswith("FIR") else "Sarf"), r["cikis"] * r["birim_fiyat"]
        return rows
    return ListPage("Fire & Ambar (Sarf) Fişleri", [STOK_HAR_COLS[0], STOK_HAR_COLS[1], ("Tür", "tur", "t"),
                                                    *STOK_HAR_COLS[2:7], ("Miktar", "cikis", "n"),
                                                    ("Maliyet Tutarı", "tutar", "tl")], fetch,
                    [("Yeni Fire / Sarf Fişi", "🗑️", lambda: fire_dialog(w))])


def _fiyat_dialog(win, liste):
    """Listedeki stok fiyatları: boş bırakılan stok listeden çıkar."""
    d = QDialog(win, windowTitle=f"Fiyat Listesi - {liste['ad']}")
    d.resize(820, 560)
    lay = QVBoxLayout(d)
    ara = QLineEdit(placeholderText="Stok kodu ya da adı ara...")
    lay.addWidget(hrow("Arama:", ara))
    mevcut = {r["stok_id"]: r for r in db.q("SELECT * FROM fiyat_listesi_satir WHERE liste_id = ?", liste["id"])}
    stoklar = db.q("SELECT id, kod, ad, satis_fiyati, birim_maliyet FROM stok ORDER BY kod")
    t = QTableWidget(len(stoklar), 5)
    t.setHorizontalHeaderLabels(["Stok Kodu", "Ürün", "Kart Fiyatı" if liste["tip"] == "S" else "Kart Maliyeti",
                                 "Liste Fiyatı", "İsk. %"])
    t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    for r, s in enumerate(stoklar):
        m = mevcut.get(s["id"])
        for c, v in enumerate((s["kod"], s["ad"], num(s["satis_fiyati" if liste["tip"] == "S" else "birim_maliyet"], 2),
                               num(m["fiyat"], 2) if m else "", num(m["isk"], 0) if m else "")):
            it = QTableWidgetItem(v)
            if c < 3:
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            t.setItem(r, c, it)
    ara.textChanged.connect(lambda x: [t.setRowHidden(r, x.casefold() not in f"{s['kod']} {s['ad']}".casefold())
                                       for r, s in enumerate(stoklar)])
    lay.addWidget(t)
    bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Save).setText("Kaydet")
    bb.button(QDialogButtonBox.Cancel).setText("İptal")
    lay.addWidget(bb)
    bb.rejected.connect(d.reject)

    def kaydet():
        try:
            satirlar = [{"stok_id": s["id"], "kod": s["kod"],
                         "fiyat": parse_num(t.item(r, 3).text()) if t.item(r, 3).text().strip() else None,
                         "isk": parse_num(t.item(r, 4).text()) if t.item(r, 4).text().strip() else 0}
                        for r, s in enumerate(stoklar)]
        except ValueError as e:
            return bilgi(d, str(e))
        if hata(d, sv.fiyat_listesi_kaydet, liste, satirlar, liste["id"]):
            d.accept()
    bb.accepted.connect(kaydet)
    d.tablo, d.kaydet = t, kaydet  # testler için
    return d


def fiyat_listeleri(w):
    def form(r=None):
        v = FormDialog.ask(w, "Fiyat Listesi", [("ad", "Liste Adı *:", "t"),
                                                ("tip", "Türü:", "c", [("Satış", "S"), ("Alış", "A")]),
                                                ("aktif", "Durum:", "c", [("Aktif", True), ("Pasif", False)])],
                           r and {"ad": r["ad"], "tip": r["tip"], "aktif": bool(r["aktif"])})
        if v and hata(w, sv.fiyat_listesi_kaydet, {**(r or {}), **v}, None, r and r["id"]):
            page.refresh()

    def fiyatlar():
        r = page.grid.current()
        if r and _fiyat_dialog(w, r).exec():
            page.refresh()
    page = ListPage("Fiyat Listeleri (cari kartta atanır; belgeye stok eklenince fiyat ve iskonto listeden gelir)", [
        ("Liste Adı", "ad", "t"), ("Türü", "tur", "t"), ("Stok Sayısı", "stok", "n"), ("Atanan Cari", "cari", "n"),
        ("Durum", "durum", "st")],
        lambda: db.q("""SELECT l.*, CASE l.tip WHEN 'S' THEN N'Satış' ELSE N'Alış' END tur,
                        CASE l.aktif WHEN 1 THEN N'Aktif' ELSE N'Pasif' END durum,
                        (SELECT COUNT(*) FROM fiyat_listesi_satir WHERE liste_id = l.id) stok,
                        (SELECT COUNT(*) FROM cari WHERE fiyat_listesi_id = l.id) cari FROM fiyat_listesi l ORDER BY l.ad"""),
        [("Yeni Liste", "➕", lambda: form()),
         ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()), lambda r: None),
         ("Fiyatları Düzenle", "🏷️", fiyatlar, lambda r: None)],
        on_open=lambda r: fiyatlar())
    return page


def barkod_yazdir(win, rows=None):
    """Listedeki (arama süzgeci uygulanmış) stokların etiketleri; liste yoksa tüm stok kartları."""
    if rows is None:
        grid = getattr(win.docs.currentWidget(), "grid", None)
        rows = getattr(grid, "rows", None)
        if not rows or "kod" not in rows[0]:
            p = win.open("Stok Kartları")
            rows = p.grid.rows if p else []
    kodlar = [r["kod"] for r in rows if r.get("kod")]
    if not kodlar:
        return bilgi(win, "Etiketi basılacak stok yok.")
    if len(kodlar) > 300 and not onay(win, f"{len(kodlar)} etiket basılacak. Devam edilsin mi?"):
        return
    stoklar = db.q(f"SELECT kod, ad, barkod, satis_fiyati FROM stok WHERE kod IN ({','.join('?' * len(kodlar))}) "
                   "ORDER BY kod", *kodlar)
    return yz.onizleme(win, yz.etiket_html(stoklar), "Barkod Etiketleri").exec()


def _aktarim_dialog(win):
    from . import aktarim
    d = QDialog(win, windowTitle="Veri Aktarımı (Excel / CSV)")
    d.resize(720, 480)
    lay = QVBoxLayout(d)
    tur = combo([(ad, k) for k, (ad, _) in aktarim.TURLER.items()])
    yol, tarih = QLineEdit(placeholderText=".xlsx ya da .csv dosyası"), date_edit(date(date.today().year, 1, 1))
    sonuc = QTextEdit(readOnly=True)

    def sec():
        p, _ = QFileDialog.getOpenFileName(d, "Dosya Seç", "", "Excel / CSV (*.xlsx *.csv)")
        if p:
            yol.setText(p)

    def sablon():
        alanlar = aktarim.TURLER[tur.currentData()][1]
        p, _ = QFileDialog.getSaveFileName(d, "Örnek Şablon", f"{tur.currentData()}_sablon.csv", "CSV (*.csv)")
        if p:
            with open(p, "w", encoding="utf-8-sig") as f:
                f.write(";".join(takma[0] for takma, _ in alanlar.values()) + "\n")
            sonuc.setPlainText(f"Şablon kaydedildi: {p}\nZorunlu sütunlar: " +
                               ", ".join(t[0] for t, z in alanlar.values() if z))

    def onizle():
        r = hata(d, aktarim.onizle, tur.currentData(), yol.text())
        if r:
            adet, yeni, hatalar = r
            sonuc.setPlainText(f"{adet} geçerli satır ({yeni} yeni, {adet - yeni} güncelleme).\n" +
                               (f"\n{len(hatalar)} satırda hata — düzeltmeden aktarılmaz:\n" +
                                "\n".join(f"Satır {n}: {m}" for n, m in hatalar[:50]) if hatalar else
                                "Hata yok; 'Aktar' ile kaydedebilirsiniz."))

    def aktar():
        n = hata(d, aktarim.aktar, tur.currentData(), yol.text(), tarih.date().toPython())
        if n:
            sonuc.setPlainText(f"{n} kayıt aktarıldı.")
            win.refresh_current()
    tur.currentIndexChanged.connect(lambda: tarih.setEnabled(tur.currentData().endswith("acilis")))
    tarih.setEnabled(False)
    lay.addWidget(hrow("Aktarılacak:", tur, "Açılış Tarihi:", tarih))
    lay.addWidget(hrow("Dosya:", yol, button("Dosya Seç", "📂", sec), button("Örnek Şablon", "📄", sablon)))
    lay.addWidget(QLabel("İlk satır başlık olmalı. Stok / cari kodu varsa kart güncellenir, yoksa eklenir. "
                         "Tek satırda hata varsa hiçbir kayıt yazılmaz."))
    lay.addWidget(sonuc, 1)
    lay.addWidget(hrow(button("Önizle / Doğrula", "🔍", onizle), button("Aktar", "📥", aktar),
                       button("Kapat", None, d.reject), stretch_at=0))
    d.tur, d.yol, d.tarih, d.sonuc, d.onizle, d.aktar = tur, yol, tarih, sonuc, onizle, aktar  # testler için
    return d


def aktarim_dialog(win):
    return _aktarim_dialog(win).exec()


# --- Genel muhasebe -----------------------------------------------------------------
def tarihli(title, cols, fetch, tek=False, buttons=(), on_open=None, muhasebe=True, bas_gun=None):
    """Tarih aralıklı rapor: fetch(bas, bit). muhasebe=True: açılışta ve 'Muhasebeleştir' ile belgelerden fişler
    yeniden kurulur. tek=True: yalnız bitiş tarihi (bilanço gibi 'tarih itibarıyla' raporlar). bas_gun: varsayılan
    başlangıç (boş: yıl başı)."""
    # shortcut: son kurulumdan beri yazma varsa fişler belgelerden yeniden hesaplanıp karşılaştırılır (24 bin faturada
    # ~3 sn); yüz binlerce belgede belge kaydında artımlı yazılmalı
    if muhasebe:
        hata(None, sv.muhasebelestir)
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    bas, bit = date_edit(bas_gun or date(date.today().year, 1, 1)), date_edit()
    page = ListPage(title, cols, lambda: fetch(bas.date().toPython(), bit.date().toPython()), buttons, on_open)

    def yenile():
        if hata(w, sv.muhasebelestir) is not None:
            page.refresh()
    for d in (bas, bit):
        d.dateChanged.connect(page.refresh)
    ust = [] if tek else ["Başlangıç:", bas]
    lay.addWidget(hrow(*ust, "Tarih:" if tek else "Bitiş:", bit,
                       button("Muhasebeleştir / Yenile", "🔄", yenile) if muhasebe else
                       button("Yenile", "🔄", lambda: page.refresh()), stretch_at=len(ust) + 3))
    lay.addWidget(page)
    w.page, w.grid, w.bas, w.bit, w.refresh = page, page.grid, bas, bit, page.refresh  # export/yazdır ve testler ListPage gibi kullanır
    return w


def hesap_listesi(w):
    def form(r=None):
        v = FormDialog.ask(w, "Hesap Tanımı", [("kod", "Hesap Kodu *:", "t"), ("ad", "Hesap Adı *:", "t"),
                                                ("aktif", "Durum:", "c", [("Aktif", True), ("Pasif", False)])],
                           r and {"kod": r["kod"], "ad": r["ad"], "aktif": bool(r["aktif"])})
        if v and hata(w, sv.hesap_kaydet, r["kod"] if r else v["kod"], v["ad"], v["aktif"], yeni=r is None):
            page.refresh()
    yetki = lambda r: None if sv.yetkili("Finans - Banka & Kasa", "guncelleme") else "Hesap tanımlama yetkiniz yok."
    page = ListPage("Hesap Planı (Tekdüzen)", [("Hesap Kodu", "kod", "t"), ("Hesap Adı", "ad", "t"),
                                                ("Durum", "durum", "st"), ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl"),
                                                ("Bakiye", "bakiye", "tl")],
                    lambda: db.q("""SELECT h.*, CASE h.aktif WHEN 1 THEN N'Aktif' ELSE N'Pasif' END durum,
                                    ISNULL(SUM(y.borc), 0) borc, ISNULL(SUM(y.alacak), 0) alacak,
                                    ISNULL(SUM(y.borc - y.alacak), 0) bakiye
                                    FROM hesap h LEFT JOIN yevmiye y ON y.hesap_kod = h.kod
                                    GROUP BY h.kod, h.ad, h.aktif ORDER BY h.kod"""),
                    [("Yeni Hesap", "➕", lambda: form()),
                     ("Düzenle", "✏️", lambda: page.grid.current() and form(page.grid.current()), yetki)],
                    on_open=lambda r: yetki(r) is None and form(r))
    return page


def mahsup_dialog(win, sonra=None):
    return _mahsup_dialog(win, sonra).exec()


def _mahsup_dialog(win, sonra=None):
    d = QDialog(win, windowTitle="Mahsup Fişi")
    d.resize(760, 420)
    lay = QVBoxLayout(d)
    tarih, aciklama = date_edit(), QLineEdit(placeholderText="Fiş açıklaması")
    lay.addWidget(hrow("Tarih:", tarih, "Açıklama:", aciklama))
    hesaplar_ = [("", None)] + [(f"{r['kod']} - {r['ad']}", r["kod"])
                                for r in db.q("SELECT kod, ad FROM hesap WHERE aktif = 1 ORDER BY kod")]
    t = QTableWidget(8, 4)
    t.setHorizontalHeaderLabels(["Hesap", "Açıklama", "Borç", "Alacak"])
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    for r in range(t.rowCount()):
        t.setCellWidget(r, 0, combo(hesaplar_))
    toplam = QLabel()
    lay.addWidget(t)
    lay.addWidget(toplam)

    def satirlar():
        out = []
        for r in range(t.rowCount()):
            hucre = lambda c: (t.item(r, c).text() if t.item(r, c) else "").strip()
            out.append({"hesap_kod": t.cellWidget(r, 0).currentData(), "aciklama": hucre(1),
                        "borc": parse_num(hucre(2)), "alacak": parse_num(hucre(3))})
        return out

    def ozet():
        try:
            s = satirlar()
        except ValueError as e:
            return toplam.setText(str(e))
        b, a = sum(x["borc"] for x in s), sum(x["alacak"] for x in s)
        toplam.setText(f"Borç: {tl(b)}   Alacak: {tl(a)}   Fark: {tl(b - a)}")
    t.itemChanged.connect(ozet)
    ozet()
    bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Save).setText("Kaydet")
    bb.button(QDialogButtonBox.Cancel).setText("İptal")
    lay.addWidget(bb)
    bb.rejected.connect(d.reject)

    def kaydet():
        no = hata(d, lambda: sv.mahsup_kaydet(tarih.date().toPython(), satirlar(), aciklama.text()))
        if no:
            bilgi(d, f"Mahsup fişi kaydedildi: {no}")
            d.accept()
            sonra and sonra()
    bb.accepted.connect(kaydet)
    d.tablo, d.kaydet = t, kaydet  # testler için
    return d


def donem_devri_dialog(win):
    yil = date.today().year - 1
    if not onay(win, f"{yil} yılı devredilecek:\n\n• 31.12.{yil}: gelir tablosu hesapları 690 üzerinden 590 / 591'e ve "
                     f"bilanço hesapları kapanış fişiyle kapanır.\n• 01.01.{yil + 1}: açılış fişi; dönem sonucu 570 / 580'e "
                     f"devreder.\n• {yil} dönemleri kapatılır, {yil + 1} dönemi yoksa açılır.\n\nDevam edilsin mi?"):
        return
    r = hata(win, sv.donem_devri, yil)
    if r:
        bilgi(win, f"{yil} devri tamamlandı: {r['gelir']} gelir tablosu, {r['bakiye']} bilanço bakiyesi devredildi. "
                   f"Dönem {'kârı' if r['sonuc'] >= 0 else 'zararı'}: {tl(abs(r['sonuc']))}")
        win.refresh_current()
    return r


def donem_devirleri(w):
    def fisler(r):
        Picker(w, f"{r['fis_no']} - {r['aciklama']}", [("Hesap", "hesap_kod", "t"), ("Hesap Adı", "ad", "t"),
                                                       ("Cari", "unvan", "t"), ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl")],
               db.q("""SELECT y.*, h.ad, c.unvan FROM yevmiye y JOIN hesap h ON h.kod = y.hesap_kod
                       LEFT JOIN cari c ON c.id = y.cari_id WHERE y.fis_no = ? ORDER BY y.id""", r["fis_no"])).exec()
    page = ListPage("Dönem Açılış / Devir (yıl sonu kapanış ve açılış fişleri)", [
        ("Fiş No", "fis_no", "t"), ("Tarih", "tarih", "d"), ("Açıklama", "aciklama", "t"), ("Madde", "madde", "n"),
        ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl")],
        lambda: db.q("""SELECT fis_no, tarih, MIN(aciklama) aciklama, COUNT(*) madde, SUM(borc) borc, SUM(alacak) alacak
                        FROM yevmiye WHERE fis_no LIKE 'GTK-%' OR fis_no LIKE 'KPN-%' OR fis_no LIKE 'ACL-%'
                        GROUP BY fis_no, tarih ORDER BY tarih DESC, fis_no DESC"""),
        [("Dönem Devri Yap", "🔄", lambda: donem_devri_dialog(w) and page.refresh()),
         ("Fiş Detayı", "🔍", lambda: page.grid.current() and fisler(page.grid.current()), lambda r: None)],
        on_open=fisler)
    return page


def yevmiye_defteri(w):
    def sil():
        r = page.page.grid.current()
        if r and onay(w, f"{r['fis_no']} mahsup fişi silinsin mi?") and hata(w, sv.mahsup_sil, r["fis_no"]):
            page.page.refresh()
    page = tarihli("Yevmiye Defteri (belgelerden otomatik + mahsup fişleri)", [
        ("Tarih", "tarih", "d"), ("Fiş No", "fis_no", "t"), ("Kaynak", "kaynak_ad", "t"), ("Hesap", "hesap_kod", "t"),
        ("Hesap Adı", "ad", "t"), ("Cari", "unvan", "t"), ("Açıklama", "aciklama", "t"), ("Borç", "borc", "tl"),
        ("Alacak", "alacak", "tl")],
        lambda b, e: db.q("""SELECT y.*, h.ad, c.unvan, CASE y.kaynak WHEN 'MAN' THEN N'Mahsup' ELSE N'Belge' END kaynak_ad
                             FROM yevmiye y JOIN hesap h ON h.kod = y.hesap_kod LEFT JOIN cari c ON c.id = y.cari_id
                             WHERE y.tarih BETWEEN ? AND ? ORDER BY y.tarih, y.fis_no, y.id""", b, e),
        buttons=[("Yeni Mahsup Fişi", "➕", lambda: mahsup_dialog(w, page.page.refresh)),
                 ("Mahsup Fişini Sil", "🗑️", sil,
                  lambda r: "Otomatik fiş belgeden gelir; belgeyi düzeltin ya da iptal edin." if r["kaynak"] != "MAN"
                  else None if sv.yetkili("Finans - Banka & Kasa", "silme") else "Silme yetkiniz yok.")],
        bas_gun=date.today().replace(day=1))  # defter ay ay okunur; tüm yılın maddeleri on binleri bulur
    return page


MIZAN = lambda w: tarihli("Genel Geçici Mizan", [  # noqa: E731
    ("Hesap Kodu", "kod", "t"), ("Hesap Adı", "ad", "t"), ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl"),
    ("Borç Bakiye", "borc_bakiye", "tl"), ("Alacak Bakiye", "alacak_bakiye", "tl")], _mizan_toplamli)


def _mizan_toplamli(b, e):
    rows = sv.mizan(b, e)
    if rows:
        rows.append({"kod": "", "ad": "TOPLAM", **{k: sum(r[k] for r in rows)
                                                   for k in ("borc", "alacak", "borc_bakiye", "alacak_bakiye")}})
    return rows


def _bilanco(b, e):
    s = sv.bilanco(e)
    rows = [r for r in s["satirlar"] if r["taraf"] == "AKTİF"]
    rows.append({"taraf": "AKTİF", "grup": "", "kod": "", "ad": "AKTİF TOPLAMI", "tutar": s["aktif"]})
    rows += [r for r in s["satirlar"] if r["taraf"] == "PASİF"]
    rows.append({"taraf": "PASİF", "grup": "", "kod": "", "ad": "PASİF TOPLAMI", "tutar": s["pasif"]})
    return rows


BILANCO = lambda w: tarihli("Bilanço (tarih itibarıyla; dönem sonucu 590/591'de)", [  # noqa: E731
    ("Taraf", "taraf", "t"), ("Grup", "grup", "t"), ("Hesap", "kod", "t"), ("Hesap Adı", "ad", "t"),
    ("Tutar", "tutar", "tl")], _bilanco, tek=True)
GELIR_TABLOSU = lambda w: tarihli("Gelir Tablosu", [  # noqa: E731
    ("Kalem", "kalem", "t"), ("Tutar", "tutar", "tl")],
    lambda b, e: [{**r, "kalem": r["kalem"] if not r["ara"] else f"   ▶ {r['kalem']}"} for r in sv.gelir_tablosu(b, e)])


def depo_sec(win, baslik, secili):
    """İşaretlenebilir depo listesi; iptalde None, yoksa seçilen depo id'leri."""
    d = QDialog(win, windowTitle=baslik)
    lay = QVBoxLayout(d)
    lay.addWidget(QLabel("İşlem yapabileceği depoları işaretleyin.\nHiçbiri işaretli değilse tüm depolarda işlem yapar."))
    lw = QListWidget()
    for ad, did in depolar(hepsi=True):
        it = QListWidgetItem(ad)
        it.setData(Qt.UserRole, did)
        it.setCheckState(Qt.Checked if did in secili else Qt.Unchecked)
        lw.addItem(it)
    lay.addWidget(lw)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, accepted=d.accept, rejected=d.reject)
    lay.addWidget(bb)
    if d.exec() != QDialog.Accepted:
        return None
    return [lw.item(i).data(Qt.UserRole) for i in range(lw.count()) if lw.item(i).checkState() == Qt.Checked]


def depo_yetkileri(win):
    def fetch():
        return db.q("""SELECT k.id, k.kullanici_adi, k.ad_soyad, s.ad sube,
                              ISNULL(STUFF((SELECT ', ' + d.ad FROM kullanici_depo kd JOIN depo d ON d.id = kd.depo_id
                                            WHERE kd.kullanici_id = k.id ORDER BY d.id FOR XML PATH('')), 1, 2, ''),
                                     N'Tüm depolar') depolar
                       FROM kullanici k LEFT JOIN sube s ON s.id = k.sube_id WHERE k.aktif = 1 ORDER BY k.kullanici_adi""")

    def duzenle():
        k = lp.grid.current()
        if not hata(win, sv.gerekli, "Sistem - Kullanıcı Yetkileri", "guncelleme"):
            return
        secim = depo_sec(win, f"Depo Yetkileri - {k['kullanici_adi']} ({k['ad_soyad']})",
                         sv.izinli_depolar(k["id"]) or [])
        if secim is not None and hata(win, sv.depo_yetki_kaydet, k["id"], secim):
            lp.refresh()

    lp = ListPage("Şube ve Depo Yetkileri", [("Kullanıcı Adı", "kullanici_adi", "t"), ("Ad Soyad", "ad_soyad", "t"),
                                             ("Şube", "sube", "t"), ("İşlem Yapabildiği Depolar", "depolar", "t")],
                  fetch, [("Depoları Düzenle", "🏬", duzenle, lambda r: None)], on_open=lambda r: duzenle())
    return lp


PARAM_ONEKLERI = ("e_", "smtp_", "bordro_")


def parametre_listesi(win, onek=None, baslik="Sistem Parametreleri", dugmeler=()):
    """İş kurallarının açılıp kapandığı ve limitlerin girildiği sistem parametreleri.
    onek verilirse yalnız o önekli parametreler (e_: e-Dönüşüm), verilmezse e-Dönüşüm dışındakiler."""
    def fetch():
        out = []
        for k, ad, tur, _, aciklama in sv.PARAMETRELER:
            if not (k.startswith(onek) if onek else not k.startswith(PARAM_ONEKLERI)):
                continue
            v = sv.param(k)
            out.append({"anahtar": k, "ad": ad, "tur": tur, "aciklama": aciklama,
                        "deger": ("Evet" if v else "Hayır") if tur == "b" else
                        (tl(v) if "₺" in ad else f"{float(v):g}") if tur == "m" else
                        ("•••••••• (kayıtlı)" if v else "(girilmedi)") if tur == "p" else
                        str(v) if tur == "n" else v or "(varsayılan)"})
        return out

    def degistir():
        r = lp.grid.current()
        if r["tur"] == "b":
            v = FormDialog.ask(win, r["ad"], [("deger", f"{r['ad']}:", "c", [("Evet", True), ("Hayır", False)])],
                               {"deger": sv.param(r["anahtar"])})
        elif r["tur"] == "t":
            v = FormDialog.ask(win, r["ad"], [("deger", f"{r['ad']}:", "t")], {"deger": sv.param(r["anahtar"])})
        elif r["tur"] == "p":  # kayıtlı şifre gösterilmez; boş bırakmak şifreyi siler
            v = FormDialog.ask(win, r["ad"], [("deger", f"{r['ad']} (boş: sil):", "p")])
        else:
            v = FormDialog.ask(win, r["ad"], [("deger", f"{r['ad']} *:", "m")], {"deger": sv.param(r["anahtar"])})
        if v and hata(win, sv.param_kaydet, r["anahtar"], v["deger"]):
            lp.refresh()

    lp = ListPage(baslik, [("Parametre", "ad", "t"), ("Değer", "deger", "t"),
                                           ("Açıklama", "aciklama", "t")], fetch,
                  [("Değiştir", "✏️", degistir, lambda r: None), *dugmeler], on_open=lambda r: degistir())
    return lp


def bordro_parametre_listesi(win):
    """Bordro oranları yıl yıl: seçilen yılın değeri; kendi değeri yoksa hangi yıldan devraldığı gösterilir."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    bu = date.today().year
    yillar = sorted({bu - 1, bu, bu + 1, *(r["yil"] for r in db.q("SELECT DISTINCT yil FROM bordro_parametre"))},
                    reverse=True)
    yil = combo([(str(y), y) for y in yillar])
    yil.setCurrentIndex(yil.findData(bu))

    def fetch():
        y = yil.currentData()
        out = []
        for k in sv.BORDRO_PARAM:
            _, ad, tur, _, aciklama = sv._PARAM[k]
            v, kaynak = sv.bordro_param(y, k)
            out.append({"anahtar": k, "ad": ad, "tur": tur, "aciklama": aciklama,
                        "deger": v if tur == "t" else tl(v) if "₺" in ad else f"{float(v):g}",
                        "kaynak": f"{y} (kendi değeri)" if kaynak == y else
                        f"{kaynak} yılından" if kaynak else "Genel değer"})
        return out

    def degistir():
        r = page.grid.current()
        y = yil.currentData()
        v = FormDialog.ask(win, f"{y} - {r['ad']}", [("deger", f"{r['ad']} ({y}) *:", "t" if r["tur"] == "t" else "m")],
                           {"deger": sv.bordro_param(y, r["anahtar"])[0]})
        if v and hata(win, sv.bordro_param_kaydet, y, r["anahtar"], v["deger"]):
            page.refresh()

    page = ListPage("Bordro Parametreleri (yıl yıl oranlar ve vergi tarifesi)",
                    [("Parametre", "ad", "t"), ("Değer", "deger", "t"), ("Geçerli Değerin Kaynağı", "kaynak", "t"),
                     ("Açıklama", "aciklama", "t")], fetch,
                    [("Değiştir", "✏️", degistir, lambda r: None if sv.yetkili("Sistem - Kullanıcı Yetkileri", "guncelleme")
                      else "Parametre değiştirme yetkiniz yok.")], on_open=lambda r: degistir())
    yil.currentIndexChanged.connect(page.refresh)
    lay.addWidget(hrow("Bordro Yılı:", yil, QLabel("Seçilen yılın bordroları bu oranlarla hesaplanır; değiştirmek yalnız "
                                                  "o yılı (ve kendi değeri olmayan sonraki yılları değil) etkiler."),
                       stretch_at=3))
    lay.addWidget(page)
    w.page, w.grid, w.yil, w.refresh = page, page.grid, yil, page.refresh
    return w


def test_epostasi(win):
    adres = sv.param("smtp_gonderen") or sv.param("smtp_kullanici")
    adres, ok = QInputDialog.getText(win, "Test E-postası", "Alıcı adresi:", text=adres)
    if ok and hata(win, sv.eposta_gonder, adres.strip(), "KALEMRA ERP test e-postası",
                   "Bu e-posta KALEMRA ERP e-posta ayarlarını denemek için gönderildi."):
        bilgi(win, f"Test e-postası gönderildi: {adres.strip()}")
        return True


def mutabakat_gonder(win, cari_ids, baslik="Mutabakat E-postası"):
    v = FormDialog.ask(win, baslik, [("tarih", "Mutabakat Tarihi:", "d")])
    if not v:
        return
    r = hata(win, yz.mutabakat_eposta, cari_ids, v["tarih"])
    if r:
        giden, hatalar = r
        bilgi(win, f"{len(giden)} cariye mutabakat e-postası gönderildi." + (
            f"\n\nGönderilemeyen {len(hatalar)} cari:" + "".join(f"\n• {k}: {e}" for k, e in hatalar[:20])
            if hatalar else ""))
    return r


def donem_listesi(win):
    """Çalışma dönemleri: kayıtlar yalnızca açık döneme yapılır; kapatılan dönemdeki belgeler değiştirilemez."""
    def yeni():
        yil = (db.val("SELECT MAX(YEAR(bitis)) FROM donem") or date.today().year - 1) + 1
        v = FormDialog.ask(win, "Yeni Çalışma Dönemi", [
            ("ad", "Dönem Adı *:", "t"), ("baslangic", "Başlangıç:", "d"), ("bitis", "Bitiş:", "d")],
            {"ad": f"{yil} Mali Yılı", "baslangic": date(yil, 1, 1), "bitis": date(yil, 12, 31)})
        if v and hata(win, sv.donem_ekle, v["ad"], v["baslangic"], v["bitis"]):
            lp.refresh()

    def degistir():
        r = lp.grid.current()
        acik = r["durum"] != "AÇIK"
        soru = (f"'{r['ad']}' yeniden açılsın mı? Döneme yeniden kayıt yapılabilir ve belgeleri değiştirilebilir." if acik
                else f"'{r['ad']}' kapatılsın mı?\nBu döneme yeni kayıt yapılamaz, mevcut belgeler değiştirilemez ve "
                     "iptal edilemez.")
        if onay(win, soru) and hata(win, sv.donem_durum, r["id"], acik):
            lp.refresh()

    lp = ListPage("Çalışma Dönemleri", [("Dönem", "ad", "t"), ("Başlangıç", "baslangic", "d"), ("Bitiş", "bitis", "d"),
                                        ("Durum", "durum", "st")],
                  lambda: db.q("SELECT * FROM donem ORDER BY baslangic DESC"),
                  [("Yeni Dönem", "📅", yeni), ("Dönemi Kapat / Aç", "🔒", degistir, lambda r: None)])
    return lp


# --- Çek & senet, masraf, yaşlandırma, mutabakat ------------------------------------
def _cariler():
    return [(f"{c['kod']} - {c['unvan']}", c["id"]) for c in db.q("SELECT id, kod, unvan FROM cari ORDER BY kod")]


def cek_girisi(win, tip="Alınan"):
    v = FormDialog.ask(win, "Çek / Senet Girişi", [
        ("tip", "Tür:", "c", ["Alınan", "Verilen"]), ("tur", "Evrak:", "c", ["Çek", "Senet"]),
        ("cari_id", "Cari Hesap:", "c", _cariler()), ("no", "Çek / Senet No:", "t"), ("banka", "Banka / Şube:", "t"),
        ("tarih", "Giriş Tarihi:", "d"), ("vade", "Vade Tarihi:", "d"), ("tutar", "Tutar (₺) *:", "m"),
        ("aciklama", "Açıklama:", "t")], {"tip": tip})
    if v and hata(win, sv.cek_kaydet, v):
        bilgi(win, f"{v['tip']} {v['tur'].lower()} kaydedildi; cari hesaba işlendi.")
        win.refresh_current()


def cek_listesi(win):
    def fetch():
        return db.q("""SELECT cs.*, c.unvan, cc.unvan ciro_unvan, DATEDIFF(day, CAST(GETDATE() AS DATE), cs.vade) kalan_gun
                       FROM cek_senet cs JOIN cari c ON c.id = cs.cari_id LEFT JOIN cari cc ON cc.id = cs.ciro_cari_id
                       ORDER BY CASE WHEN cs.durum IN (N'Portföyde', N'Ödenecek') THEN 0 ELSE 1 END, cs.vade""")

    def engel(*islemler):
        return lambda r: None if set(islemler) & set(sv.CEK_GECIS.get((r["tip"], r["durum"]), {})) else \
            f"'{r['durum']}' durumundaki {r['tip'].lower()} evrak için bu işlem yapılamaz."

    def islem(ad, kod, alanlar=()):
        def calis():
            r = page.grid.current()
            v = FormDialog.ask(win, f"{r['tur']} {r['no'] or ''} - {ad}", [("tarih", "İşlem Tarihi:", "d"), *alanlar])
            if v is None:
                return
            hesap = v.get("hesap") and v["hesap"].split(":")
            if hata(win, sv.cek_islem, r["id"], kod, v["tarih"], hesap and (hesap[0], int(hesap[1])), v.get("ciro")):
                page.refresh()
        return calis

    hesap = [("hesap", "Kasa / Banka:", "c", hesaplar())]
    page = ListPage("Çek & Senet Portföyü", [
        ("Tür", "tip", "t"), ("Evrak", "tur", "t"), ("No", "no", "t"), ("Banka", "banka", "t"), ("Cari", "unvan", "t"),
        ("Vade", "vade", "d"), ("Kalan Gün", "kalan_gun", "n"), ("Tutar", "tutar", "tl"), ("Durum", "durum", "t"),
        ("Ciro Edilen", "ciro_unvan", "t")], fetch, [
        ("Yeni Çek / Senet", "✍️", lambda: cek_girisi(win)),
        ("Tahsil Et", "💵", lambda: islem("Tahsil", "tahsil", hesap)(), engel("tahsil")),
        ("Öde", "💸", lambda: islem("Ödeme", "ode", hesap)(), engel("ode")),
        ("Ciro Et", "🔁", lambda: islem("Ciro", "ciro", [("ciro", "Ciro Edilen Cari:", "c", _cariler())])(),
         engel("ciro")),
        ("Karşılıksız", "⛔", lambda: onay(win, "Evrak karşılıksız işaretlensin mi? Tutar cariye yeniden borç yazılır.")
         and islem("Karşılıksız", "karsiliksiz")(), engel("karsiliksiz")),
        ("İade", "↩️", lambda: islem("İade", "iade")(), engel("iade"))])
    return page


def masraf_girisi(win):
    v = FormDialog.ask(win, "Masraf / Gider Belgesi", [
        ("kategori", "Kategori:", "c", sv.MASRAF_KATEGORI), ("aciklama", "Açıklama:", "t"),
        ("belge_no", "Fatura / Fiş No:", "t"), ("tarih", "Tarih:", "d"), ("tutar", "Tutar (KDV Hariç) *:", "m"),
        ("kdv_oran", "KDV %:", "c", [("%20", 20), ("%10", 10), ("%1", 1), ("%0", 0)]),
        ("hesap", "Ödeme:", "c", [("Veresiye (cariye borç)", None)] + hesaplar()),
        ("cari_id", "Tedarikçi (veresiye):", "c", [("—", None)] + _cariler()),
        ("departman_id", "Departman (masraf merkezi):", "c", [("—", None)] + [
            (r["ad"], r["id"]) for r in db.q("SELECT id, ad FROM departman WHERE aktif = 1 ORDER BY ad")])])
    if v is None:
        return
    v["hesap"] = v["hesap"] and (v["hesap"].split(":")[0], int(v["hesap"].split(":")[1]))
    if v["hesap"]:
        v["cari_id"] = None  # peşin masrafta tedarikçi seçimi yok sayılır
    no = hata(win, sv.masraf_kaydet, v)
    if no:
        bilgi(win, f"Masraf belgesi kaydedildi: {no}")
        win.refresh_current()


MASRAF = lambda w: ListPage("Masraf / Gider Belgeleri", [  # noqa: E731
    ("Tarih", "tarih", "d"), ("Masraf No", "no", "t"), ("Kategori", "kategori", "t"), ("Açıklama", "aciklama", "t"),
    ("Belge No", "belge_no", "t"), ("Ödeme", "odeme", "t"), ("Tutar", "tutar", "tl"), ("KDV", "kdv", "tl"),
    ("Toplam", "toplam", "tl")],
    lambda: db.q("""SELECT m.*, COALESCE(c.unvan, k.ad, b.banka) odeme FROM masraf m LEFT JOIN cari c ON c.id = m.cari_id
                    LEFT JOIN kasa k ON m.hesap_tip = 'K' AND k.id = m.hesap_id
                    LEFT JOIN banka_hesap b ON m.hesap_tip = 'B' AND b.id = m.hesap_id ORDER BY m.tarih DESC, m.id DESC"""),
    [("Yeni Masraf", "🧾", lambda: masraf_girisi(w))])

GIDER_RAPOR = lambda w: tarihli("Gider Analizi", [  # noqa: E731
    ("Kategori", "kategori", "t"), ("Belge Adedi", "adet", "n"), ("KDV Hariç", "tutar", "tl"), ("KDV", "kdv", "tl"),
    ("Toplam", "toplam", "tl")],
    lambda b, e: db.q("""SELECT kategori, COUNT(*) adet, SUM(tutar) tutar, SUM(kdv) kdv, SUM(toplam) toplam FROM masraf
                         WHERE tarih BETWEEN ? AND ? GROUP BY kategori ORDER BY 5 DESC""", b, e), muhasebe=False)

YAS_COLS = [("Cari Kodu", "kod", "t"), ("Cari Unvanı", "unvan", "t"), ("Yön", "yon", "t"), ("Bakiye", "bakiye", "tl"),
            ("Vadesi Gelmemiş", "vadesi_gelmemis", "tl"), ("1-30 Gün", "g1_30", "tl"), ("31-60 Gün", "g31_60", "tl"),
            ("61-90 Gün", "g61_90", "tl"), ("90+ Gün", "g90", "tl"), ("Ort. Gecikme (Gün)", "ort_gecikme", "n")]


def yaslandirma_sayfasi(win):
    page = ListPage("Borç / Alacak Yaşlandırma (açık kalemler; taksitli faturada taksit vadesi)", YAS_COLS,
                    sv.yaslandirma, [("Mutabakat Mektubu", "🤝", lambda: mutabakat(win, page.grid.current()),
                                      lambda r: None)], on_open=lambda r: mutabakat(win, r))
    return page


def mutabakat(win, r):
    v = FormDialog.ask(win, f"Mutabakat Mektubu - {r['unvan']}", [("tarih", "Mutabakat Tarihi:", "d")])
    if v:
        yz.onizleme(win, yz.mutabakat_html(r["cari_id"], v["tarih"]), f"Mutabakat_{r['kod']}").exec()


def toplu_mutabakat(win):
    v = FormDialog.ask(win, "Toplu Mutabakat", [("tarih", "Mutabakat Tarihi:", "d"),
                                                ("kapsam", "Kapsam:", "c", ["Bakiyesi olan tüm cariler", "Müşteriler",
                                                                            "Tedarikçiler"]),
                                                ("cikti", "Çıktı:", "c", [("Yazdır / PDF", "pdf"),
                                                                          ("Her cariye e-posta (PDF ekli)", "eposta")])])
    if not v:
        return
    tur = {"Müşteriler": "Müşteri (Alıcı)", "Tedarikçiler": "Tedarikçi (Satıcı)"}.get(v["kapsam"])
    ids = [c["id"] for c in db.q("SELECT id, tur FROM cari ORDER BY kod") if (not tur or c["tur"] == tur) and
           sv.cari_bakiye(c["id"], v["tarih"])["bakiye"] != 0]
    if not ids:
        return bilgi(win, "Seçilen tarihte bakiyesi olan cari yok.")
    if v.get("cikti") == "eposta":
        if onay(win, f"{len(ids)} cariye mutabakat e-postası gönderilsin mi?"):
            r = hata(win, yz.mutabakat_eposta, ids, v["tarih"])
            if r:
                bilgi(win, f"{len(r[0])} cariye gönderildi." + (f"\n\nGönderilemeyen {len(r[1])} cari:" + "".join(
                    f"\n• {k}: {e}" for k, e in r[1][:20]) if r[1] else ""))
            return r
        return
    # tek önizlemede yazdırılır / tek PDF olarak kaydedilir
    yz.onizleme(win, yz.mutabakat_html(ids, v["tarih"]), f"Mutabakat_{v['tarih']:%Y%m%d}").exec()


# --- Modül tanımları: (ribbon sekmesi, ağaç başlığı, ribbon grupları, navigasyon) ---
# Ribbon eylemi: navigasyon adı (sayfa açar) | (navigasyon adı, metot) | callable(win) | None (sonraki faz)
def MODULES():
    excel = ("Excel'e Aktar", "📊", lambda w: w.export())
    return [
        ("Dosya", "Dosya & Genel Tanımlar", [
            ("Şirket & Şube", [("Şirket Seç (F1)", "🏢", "Şirket Tanımları"), ("Şube Tanımları", "🏬", "Şube & Depo Tanımları"),
                               ("Departmanlar", "👥", "Departmanlar"), ("Çalışma Dönemi", "📅", "Çalışma Dönemleri"),
                               ("Dönem Devir / Açılış", "🗂️", "Dönem Açılış / Devir")]),
            ("Oturum & Veri", [("Hızlı Yedek Al", "💾", yedek), ("Veri Aktarımı (İçe/Dışa)", "🔀", aktarim_dialog),
                               ("Profil Ayarları", "🪪", "Kullanıcı Profil Ayarları"), ("Şifre Değiştir", "🔐", sifre_dialog)]),
            ("Çıkış", [("Oturumu Kapat", "🚪", lambda w: w.logout()), ("Uygulamadan Çık", "⛔", lambda w: w.close())])],
         [("Şirket Tanımları", SirketPage), ("Departmanlar", departmanlar),
          ("Şube & Depo Tanımları", lst("Şube & Depo Tanımları", [("Depo", "depo", "t"), ("Şube", "sube", "t")],
                                        "SELECT d.ad depo, s.ad sube FROM depo d LEFT JOIN sube s ON s.id = d.sube_id")),
          ("Çalışma Dönemleri", donem_listesi),
          ("Dönem Açılış / Devir", donem_devirleri), ("Veritabanı Yönetimi", yedek_listesi),
          ("Yedekleme Planları", yedek_listesi),
          ("Kullanıcı Profil Ayarları", profil_sayfasi), ("Lisans & Hakkında", hakkinda)]),

        ("Satın Alma", "Satın Alma & Tedarik", [
            ("Yeni Belge / İşlem", [("Yeni Talep (F2)", "📝", ("Satın Alma Talebi", "yeni")),
                                    ("Tedarikçi Teklifi", "💬", ("Tedarikçi Teklifi", "yeni")), ("Yeni Sipariş", "📋", ("Satın Alma Siparişi", "yeni")),
                                    ("Alış İrsaliyesi", "🚚", ("Alış İrsaliyesi", "yeni")),
                                    ("Alış Faturası", "🧾", ("Alış Faturası", "yeni"))]),
            ("Kayıt & Çıktı", [("Kaydet (Ctrl+S)", "💾", kaydet_aktif), ("Onaya Gönder", "✅", ("Satın Alma Talebi", "onaya_gonder")),
                               ("Yazdır (Ctrl+P)", "🖨️", yazdir_aktif), excel]),
            ("Dönüşüm & Listeler", [("Talepten Aktar", "📥", ("Satın Alma Siparişi", "talepten")), ("Siparişten Aktar", "🛒", ("Alış Faturası", "siparisten")),
                                    ("İade Faturası", "↩️", ("Alış İade Faturası", "faturadan")),
                                    ("Mal Kabul Bekleyenler", "📦", "Satın Alma Siparişleri"),
                                    ("Kritik Stoklar", "⚠️", "Kritik Stok Uyarıları"),
                                    ("Alış Listesi", "📑", "Alış Fatura Listesi"),
                                    ("Teklif Karşılaştırma", "⚖️", "Teklif Karşılaştırma")])],
         [("Alış Faturası", lambda w: BelgePage(w, "A")), ("Alış Fatura Listesi", fatura_listesi("A")),
          ("Satın Alma Siparişi", lambda w: BelgePage(w, "A", "siparis")),
          ("Alış İrsaliyesi", lambda w: BelgePage(w, "A", "irsaliye")),
          ("Satın Alma Talebi", lambda w: BelgePage(w, "A", "talep")),
          ("Alış İade Faturası", lambda w: BelgePage(w, "A", iade=True)),
          ("Satın Alma Talepleri", belge_listesi("talep", "A")), ("Satın Alma Siparişleri", belge_listesi("siparis", "A")),
          ("Alış İrsaliyeleri (Mal Kabul)", belge_listesi("irsaliye", "A")), ("Alış İade Faturaları", fatura_listesi("A", iade=True)),
          ("Tedarikçi Teklifi", lambda w: BelgePage(w, "A", "teklif")),
          ("Tedarikçi Teklifleri", belge_listesi("teklif", "A")), ("Teklif Karşılaştırma", TEKLIF_KARSILASTIRMA),
          ("Satın Alma Raporları", cari_bazli("A"))]),

        ("Satış & Fatura", "Satış & Fatura", [
            ("Yeni Belge / İşlem", [("Yeni Fatura (F2)", "🧾", ("Satış Faturası", "yeni")),
                                    ("Yeni Sipariş", "📋", ("Satış Siparişi", "yeni")),
                                    ("Yeni İrsaliye", "🚚", ("Satış İrsaliyesi", "yeni")),
                                    ("Yeni Teklif", "💬", ("Satış Teklifi", "yeni")),
                                    ("Siparişten Aktar", "🛒", ("Satış Faturası", "siparisten"))]),
            ("Kayıt & Çıktı", [("Kaydet (Ctrl+S)", "💾", kaydet_aktif), ("Yazdır (Ctrl+P)", "🖨️", yazdir_aktif),
                               ("e-Fatura Gönder", "📤", ebelge_aktif), excel]),
            ("Belge Listeleri", [("Fatura Listesi", "📑", "Satış Fatura Listesi"),
                                 ("Teklif Listesi", "💬", "Satış Teklifleri"), ("Sipariş Havuzu", "🗃️", "Satış Siparişleri"),
                                 ("İrsaliye Listesi", "🚚", "Satış İrsaliyeleri"),
                                 ("e-Belge Giden Kutusu", "📨", "e-Belge Giden Kutusu")]),
            ("İşlemler", [("İade Faturası", "↩️", ("Satış İade Faturası", "faturadan")), ("Toplu Fatura Kes", "📚", toplu_fatura_dialog)])],
         [("Satış Faturası", lambda w: BelgePage(w, "S")), ("Satış Fatura Listesi", fatura_listesi("S")),
          ("Satış Siparişi", lambda w: BelgePage(w, "S", "siparis")),
          ("Satış İrsaliyesi", lambda w: BelgePage(w, "S", "irsaliye")),
          ("Satış Siparişleri", belge_listesi("siparis", "S")), ("Satış İrsaliyeleri", belge_listesi("irsaliye", "S")),
          ("Satış Teklifi", lambda w: BelgePage(w, "S", "teklif")), ("Satış Teklifleri", belge_listesi("teklif", "S")),
          ("Satış İade Faturası", lambda w: BelgePage(w, "S", iade=True)),
          ("Satış İade Faturaları", fatura_listesi("S", iade=True)),
          ("Müşteri Sipariş Takibi", SIPARIS_TAKIP), ("Satış Raporları", cari_bazli("S")),
          ("e-Belge Giden Kutusu", ebelge_listesi)]),

        ("Stok & Depo", "Stok & Depo Yönetimi", [
            ("Stok Kart İşlemleri", [("Yeni Stok Kartı (F2)", "📦", ("Stok Kartları", "yeni")),
                                     ("Stok Hareketleri", "🔁", "Stok Hareket Fişleri"), ("Düzenle", "✏️", ("Stok Kartları", "duzenle")),
                                     ("Sil (Del)", "❌", ("Stok Kartları", "sil")), ("Barkod Yazdır", "🏷️", barkod_yazdir)]),
            ("Depo & Envanter", [("Depo Tanımları", "🏭", "Depo Envanter Listesi"), ("Sayım Fişi", "📋", sayim_dialog),
                                 ("Depolar Arası Sevk", "🚚", transfer_dialog), ("Stok Fark Fişi", "🎚️", sayim_dialog),
                                 ("Fire / Sarf Fişi", "🗑️", fire_dialog), ("Lot / Seri Takibi", "🔖", "Lot / Seri Takibi")]),
            ("Analiz & Uyarı", [("Kritik Stok Listesi", "🔔", "Kritik Stok Uyarıları"), ("Maliyet Analizi", "🧮", "Maliyet Analizi"),
                                ("Satın Alma Talebi", "🛒", ("Stok Kartları", "talep")),
                                ("Fiyat Listeleri", "🏷️", "Fiyat Listeleri"), excel])],
         [("Stok Kartları", StokPage),
          ("Stok Hareket Fişleri", lst("Stok Hareket Fişleri", STOK_HAR_COLS, STOK_HAR_SQL.format("1 = 1"))),
          ("Depo Envanter Listesi", lst("Depo Envanter Listesi", [("Depo", "depo", "t")] + STOK_COLS[:2] + [("Miktar", "miktar", "n")],
                                        """SELECT d.ad depo, s.kod, s.ad, SUM(h.giris - h.cikis) miktar FROM stok_hareket h
                                           JOIN stok s ON s.id = h.stok_id JOIN depo d ON d.id = h.depo_id
                                           GROUP BY d.ad, s.kod, s.ad HAVING SUM(h.giris - h.cikis) <> 0 ORDER BY d.ad, s.kod""")),
          ("Depolar Arası Sevk", lst("Depolar Arası Sevk", STOK_HAR_COLS, STOK_HAR_SQL.format("h.belge_no LIKE 'TRF%'"))),
          ("Stok Sayım ve Fark Fişi", lst("Stok Sayım ve Fark Fişi", STOK_HAR_COLS, STOK_HAR_SQL.format("h.belge_no LIKE 'SAY%'"))),
          ("Fire & Ambar Fişleri", fire_listesi), ("Lot / Seri Takibi", lot_listesi), ("Fiyat Listeleri", fiyat_listeleri), ("Kritik Stok Uyarıları", KRITIK),
          ("Maliyet Analizi", lst("Maliyet Analizi", STOK_COLS[:3] + [("Birim Maliyet", "birim_maliyet", "tl"),
                                  ("Satış Fiyatı", "satis_fiyati", "tl"), ("Marj %", "marj", "n")],
                                  """SELECT *, CASE WHEN satis_fiyati > 0 THEN (satis_fiyati - birim_maliyet) * 100 / satis_fiyati
                                     ELSE 0 END marj FROM stok ORDER BY kod""")),
          ("Barkod & Etiket Tanımları", lst("Barkod & Etiket Tanımları", STOK_COLS[:2] + [("Barkod", "barkod", "t")],
                                            "SELECT * FROM stok ORDER BY kod"))]),

        ("Cari Hesaplar", "Cari Hesaplar", [
            ("Cari Kart İşlemleri", [("Yeni Cari Kart (F2)", "👤", ("Cari Hesap Kartları", "yeni")),
                                     ("Cari Hareketler", "🔁", "Cari Hesap Hareketleri"),
                                     ("Düzenle", "✏️", ("Cari Hesap Kartları", "duzenle")), ("Sil (Del)", "❌", ("Cari Hesap Kartları", "sil")),
                                     ("Hesap Ekstresi (F4)", "🔍", ("Cari Hesap Kartları", "ekstre")),
                                     ("Tahsilat / Ödeme", "💵", lambda w: finans_dialog(w))]),
            ("Risk & Analiz", [("Borç / Alacak Yaşlandırma", "📅", "Yaşlandırma & Bakiye Raporu"),
                               ("Cari Risk Yönetimi", "🛡️", "Risk Limit Aşımı Uyarıları"),
                               ("Cari Limit Aşımı", "❗", "Risk Limit Aşımı Uyarıları"), ("Toplu Mutabakat", "🤝", toplu_mutabakat)]),
            ("Gruplar & Çıktı", [("Cari Grupları", "👥", "Cari Grupları"), excel])],
         [("Cari Hesap Kartları", CariPage), ("Cari Grupları", cari_gruplari), ("Müşteri Kartları (Alıcılar)", lambda w: CariPage(w, "Müşteri (Alıcı)")),
          ("Tedarikçi Kartları (Satıcılar)", lambda w: CariPage(w, "Tedarikçi (Satıcı)")),
          ("Cari Hesap Hareketleri", lst("Cari Hesap Hareketleri", [("Tarih", "tarih", "d"), ("Belge No", "belge_no", "t"),
                                         ("Cari Kodu", "kod", "t"), ("Cari Unvanı", "unvan", "t"), ("Açıklama", "aciklama", "t"),
                                         ("Borç", "borc", "tl"), ("Alacak", "alacak", "tl")],
                                         """SELECT h.*, c.kod, c.unvan FROM cari_hareket h JOIN cari c ON c.id = h.cari_id
                                            ORDER BY h.tarih DESC, h.id DESC""")),
          ("Cari Hesap Ekstreleri", CariPage),
          ("Yaşlandırma & Bakiye Raporu", yaslandirma_sayfasi),
          ("Risk Limit Aşımı Uyarıları", lst("Risk Limit Aşımı Uyarıları", CARI_LIST_COLS,
                                             "SELECT * FROM v_cari WHERE risk_limiti > 0 AND bakiye > risk_limiti ORDER BY bakiye DESC")),
          ("Mutabakat İşlemleri", yaslandirma_sayfasi)]),

        ("Finans", "Finans & Nakit Yönetimi", [
            ("Nakit & Banka İşlemleri", [("Kasa İşlemleri", "🗄️", "Kasa Hesapları & Hareketleri"),
                                         ("Banka Havale / EFT", "🏦", virman_dialog), ("Banka Hesapları", "💳", "Banka Hesapları & EFT/Havale"),
                                         ("Kasa Hareketleri", "💱", "Kasa Hesapları & Hareketleri"), ("Virman Fişi", "🔀", virman_dialog)]),
            ("Tahsilat & Ödeme", [("Tahsilat Fişi (F2)", "💵", lambda w: finans_dialog(w, "Tahsilat")),
                                  ("Ödeme Fişi", "💸", lambda w: finans_dialog(w, "Ödeme")), ("Kredi Kartı / POS", "🏧", "Banka POS Hareketleri"),
                                  ("Döviz Alım/Satım", "💱", doviz_dialog)]),
            ("Çek & Senet", [("Çek & Senet Girişi", "✍️", cek_girisi), ("Portföy Çekleri", "💼", "Çek & Senet Bordroları"),
                             ("Masraf Belgesi", "🧾", masraf_girisi), excel]),
            ("Genel Muhasebe", [("Hesap Planı", "📒", "Hesap Planı"), ("Yevmiye Defteri", "📖", "Yevmiye Defteri"),
                                ("Mahsup Fişi", "✍️", mahsup_dialog), ("Mizan", "⚖️", "Genel Geçici Mizan"),
                                ("Bilanço", "🏛️", "Bilanço"), ("Gelir Tablosu", "💹", "Gelir Tablosu"),
                                ("Kur Farkı Belgeleri", "💱", "Kur Farkı Belgeleri"),
                                ("Kur Değerleme", "📉", "Dönem Sonu Kur Değerlemesi"), ("e-Defter", "📚", "e-Defter")]),
            ("Personel & Bordro", [("Personel Kartları", "👥", "Personel Kartları"),
                                   ("Bordro Hesapla", "🧮", bordro_hesapla_dialog), ("Bordrolar", "📑", "Ücret Bordroları"),
                                   ("Bordro Parametreleri", "⚙️", "Bordro Parametreleri")])],
         [("Kasa Hesapları & Hareketleri", lst("Kasa Hareketleri", FIN_COLS, FIN_SQL.format("h.hesap_tip = 'K'"))),
          ("Banka Hesapları & EFT/Havale", BankaPage),
          ("Tahsilat Fişleri", lst("Tahsilat Fişleri", FIN_COLS, FIN_SQL.format("h.belge_no LIKE 'THS%'"))),
          ("Ödeme Fişleri", lst("Ödeme Fişleri", FIN_COLS, FIN_SQL.format("h.belge_no LIKE 'ODM%'"))),
          ("Döviz Alım / Satım Fişleri", lst("Döviz Alım / Satım Fişleri", FIN_COLS, FIN_SQL.format("h.belge_no LIKE 'DVZ%'"))),
          ("Personel Kartları", personel_listesi), ("Ücret Bordroları", bordro_listesi),
          ("Bordro Parametreleri", bordro_parametre_listesi),
          ("Çek & Senet Bordroları", cek_listesi),
          ("Banka POS Hareketleri", pos_listesi), ("POS Tanımları", pos_tanimlari), ("Günlük Nakit Akışı", nakit_rapor),
          ("Döviz Kasası & Kurlar", doviz_kurlari),
          ("Masraf / Gider Belgeleri", MASRAF), ("Gider Analizi", GIDER_RAPOR),
          ("Hesap Planı", hesap_listesi), ("Yevmiye Defteri", yevmiye_defteri), ("Genel Geçici Mizan", MIZAN),
          ("Bilanço", BILANCO), ("Gelir Tablosu", GELIR_TABLOSU), ("Kur Farkı Belgeleri", KUR_FARKI),
          ("Dönem Sonu Kur Değerlemesi", kur_degerleme_listesi), ("e-Defter", edefter_listesi)]),

        ("Raporlar", "Raporlar & İş Zekası", [
            ("Analiz Panelleri", [("Yönetici Özeti (BI)", "📈", "Yönetici Özet Paneli"),
                                  ("Satış Analiz Raporu", "📊", "Aylık Satış Analizi"), ("Mali Tablolar", "💰", "Bilanço"),
                                  ("Kâr / Zarar Raporu", "💹", "Kâr / Zarar Analizi")]),
            ("Modül Raporları", [("Envanter Durumu", "📋", "Envanter Değer Raporu"), ("Cari Bakiye Raporu", "👥", "Cari Bazlı Satışlar"),
                                 ("Kasa & Banka Raporu", "🏦", "Nakit Akış Raporu"), ("Gider Raporları", "🧾", "Gider Analizi")]),
            ("Rapor Araçları", [("Pivot Rapor Tasarımcısı", "🧩", "Pivot Rapor Tasarımcısı"),
                                ("Özel Raporlarım", "⭐", "Özel Raporlarım"),
                                ("Yazdır / PDF Kaydet", "🖨️", yazdir_aktif), ("Excel'e Gönder", "📊", lambda w: w.export())])],
         [("Yönetici Özet Paneli", DashboardPage), ("Pivot Rapor Tasarımcısı", PivotPage),
          ("Özel Raporlarım", ozel_raporlarim), ("Aylık Satış Analizi", aylik_rapor),
          ("Cari Bazlı Satışlar", cari_bazli("S")),
          ("Ürün Satış Performansı", lambda w: tarihli("Ürün Satış Performansı", STOK_COLS[:3] + [
                                         ("Satılan Miktar", "miktar", "n"), ("Ciro", "ciro", "tl"), ("Maliyet", "maliyet", "tl")],
                                         lambda b, e: db.q(f"""SELECT s.kod, s.ad, s.kategori, SUM({ISARET} * fs.miktar * fs.katsayi) miktar, SUM({NET}) ciro,
                                             SUM({MALIYET}) maliyet FROM fatura f
                                             JOIN fatura_satir fs ON fs.fatura_id = f.id JOIN stok s ON s.id = fs.stok_id {SATIR_MALIYET}
                                             WHERE f.tip = 'S' AND f.durum <> N'İptal' AND f.tarih BETWEEN ? AND ?
                                             GROUP BY s.kod, s.ad, s.kategori ORDER BY ciro DESC""", b, e),
                                         muhasebe=False)),
          ("Tedarikçi Alış Analizi", cari_bazli("A")), ("Kâr / Zarar Analizi", aylik_rapor),
          ("Nakit Akış Raporu", nakit_rapor), ("Gelir-Gider Tablosu", nakit_rapor),
          ("Envanter Değer Raporu", ENVANTER), ("Kritik Stok Raporu", KRITIK), ("Kullanıcı İşlem Logları", LOG)]),

        ("Sistem", "Sistem Yönetimi & Güvenlik", [
            ("Kullanıcı & Güvenlik", [("Kullanıcı Tanımları", "👤", "Kullanıcı Listesi"), ("Rol & Yetki Matrisi", "🛡️", "Rol ve Yetki Matrisi"),
                                      ("Yeni Kullanıcı", "➕", kullanici_form), ("Şifre Değiştir", "🔑", sifre_dialog),
                                      ("Şifre Sıfırla", "🔓", "Kullanıcı Listesi"), ("İşlem Logları (Audit)", "📜", "İşlem Logları & Güvenlik Audit")]),
            ("Sistem Ayarları", [("Sistem Parametreleri", "⚙️", "Sistem Parametreleri"), ("e-Dönüşüm Ayarları", "🌐", "E-Dönüşüm Ayarları (GİB)"), ("E-posta Ayarları", "📧", "E-posta Ayarları (SMTP)"),
                                 ("Şube & Depo Yetkileri", "🏢", "Şube ve Depo Yetkileri"), ("Otomatik Yedekleme", "⏱️", "Otomatik Yedekleme Ayarları")]),
            ("Veritabanı & Lisans", [("Veritabanı Araçları", "🗄️", "Otomatik Yedekleme Ayarları"), ("Lisans Yönetimi", "📜", "Sistem Lisans Bilgisi")])],
         [("Kullanıcı Listesi", kullanici_listesi),
          ("Rol ve Yetki Matrisi", RolPage), ("Şube ve Depo Yetkileri", depo_yetkileri),
          ("Sistem Parametreleri", parametre_listesi), ("E-Dönüşüm Ayarları (GİB)", lambda w: parametre_listesi(w, "e_", "E-Dönüşüm Ayarları (GİB)")),
          ("E-posta Ayarları (SMTP)", lambda w: parametre_listesi(w, "smtp_", "E-posta Ayarları (SMTP) — mutabakat gönderimi",
                                                                  [("Test E-postası Gönder", "📨", lambda: test_epostasi(w))])),
          ("İşlem Logları & Güvenlik Audit", LOG), ("Otomatik Yedekleme Ayarları", yedek_listesi),
          ("API ve Dış Entegrasyonlar", ph("API ve Dış Entegrasyonlar")), ("Sistem Lisans Bilgisi", hakkinda)]),
    ]
