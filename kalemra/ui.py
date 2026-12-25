"""Tasarım mimarisinin ortak parçaları: ikon, para biçimi, grid, kart, liste sayfası, form diyaloğu."""
import csv
from decimal import Decimal, InvalidOperation

import pyodbc
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

NAVY = "#1f3b5c"
DURUM_RENK = {"Aktif": "#2e9e4f", "Normal": "#2e9e4f", "Başarılı": "#2e9e4f", "Risk Aşımı": "#d9443a",
              "Kritik Seviye": "#f2b233", "Pasif": "#8a8a8a", "Açık": "#2f6fb3", "Kısmi Teslim": "#f2b233",
              "Tamamlandı": "#2e9e4f", "İptal": "#8a8a8a", "Faturalanmadı": "#f2b233",
              "Kısmi Faturalandı": "#f2b233", "Faturalandı": "#2e9e4f", "Taslak": "#8a8a8a",
              "Onay Bekliyor": "#f2b233", "Onaylandı": "#2f6fb3", "Reddedildi": "#d9443a",
              "Gönderildi": "#2e9e4f", "Yanıt Bekliyor": "#f2b233", "Kabul Edildi": "#2e9e4f", "Hata": "#d9443a",
              "Kısmi Siparişleşti": "#f2b233", "Siparişleşti": "#2e9e4f",
              "Kesinleşti": "#2f6fb3", "Ödendi": "#2e9e4f", "Kısmi": "#f2b233", "AÇIK": "#2e9e4f", "KAPALI": "#8a8a8a",
              "Portföyde": "#2f6fb3", "Ödenecek": "#f2b233", "Tahsil Edildi": "#2e9e4f", "Ödendi": "#2e9e4f",
              "Ciro Edildi": "#2e9e4f", "Bekliyor": "#f2b233", "Hesaba Geçti": "#2e9e4f", "Karşılıksız": "#d9443a", "İade Edildi": "#8a8a8a", "İade Alındı": "#8a8a8a"}

STYLE = f"""
QWidget {{ font-family: 'Segoe UI'; font-size: 9pt; color: #1d1d1d; }}
QMainWindow, QDialog {{ background: #eef1f5; }}
QTabWidget#ribbon {{ background: {NAVY}; }}
QTabWidget#ribbon::pane {{ background: #f7f8fa; border: none; border-bottom: 1px solid #c9d0d8; }}
QTabWidget#ribbon > QTabBar {{ background: {NAVY}; }}
QTabWidget#ribbon > QTabBar::tab {{ background: {NAVY}; color: white; padding: 7px 16px; border: none; }}
QTabWidget#ribbon > QTabBar::tab:selected {{ background: #f7f8fa; color: {NAVY}; border-top-left-radius: 3px;
    border-top-right-radius: 3px; }}
QTabWidget#ribbon > QTabBar::tab:disabled {{ color: #7d8ea3; }}
QScrollArea#ribbonscroll, QScrollArea#ribbonscroll > QWidget > QWidget, QScrollArea#docsscroll > QWidget {{ background: transparent; }}
QScrollArea#ribbonscroll QScrollBar:horizontal {{ height: 8px; background: #e8edf2; border: none; }}
QScrollArea#ribbonscroll QScrollBar::handle:horizontal {{ background: #9fb3c8; border-radius: 3px; min-width: 40px; }}
QScrollArea#ribbonscroll QScrollBar::add-line, QScrollArea#ribbonscroll QScrollBar::sub-line {{ width: 0; }}
QToolButton {{ border: 1px solid transparent; border-radius: 3px; padding: 3px; }}
QToolButton:hover {{ background: #dde6f0; border-color: #b9c8d8; }}
QLabel#grpcap {{ color: #555; }}
QFrame#vsep {{ color: #cfd5dc; }}
QFrame#navhead {{ background: #e4e8ee; border-bottom: 1px solid #c9d0d8; }}
QTreeWidget {{ border: none; background: white; }}
QTreeWidget::item {{ padding: 3px; }}
QTreeWidget::item:selected {{ background: {NAVY}; color: white; }}
QTabWidget#docs::pane {{ border: 1px solid #c9d0d8; background: #f4f6f9; }}
QTabWidget#docs > QTabBar::tab {{ background: #e4e8ee; padding: 6px 14px; border: 1px solid #c9d0d8;
    border-bottom: none; margin-right: 2px; }}
QTabWidget#docs > QTabBar::tab:selected {{ background: #f4f6f9; font-weight: bold; border-top: 2px solid {NAVY}; }}
QGroupBox {{ border: 1px solid #c9d0d8; border-radius: 4px; margin-top: 22px; background: white; padding-top: 4px; }}
QGroupBox#basliksiz {{ margin-top: 4px; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; top: 2px; left: 4px; padding: 0 2px;
                   background: transparent; font-weight: 600; color: #1f3a5f; }}
QFrame#card {{ background: white; border: 1px solid #c9d0d8; border-radius: 5px; }}
QPushButton {{ background: white; border: 1px solid #aab4bf; border-radius: 3px; padding: 4px 12px; }}
QPushButton:hover {{ background: #e8eef5; }}
QLineEdit, QComboBox, QDateEdit, QTextEdit {{ background: white; border: 1px solid #aab4bf; border-radius: 2px;
    padding: 2px 4px; }}
QLineEdit:read-only {{ background: #f0f2f5; }}
QTableWidget {{ background: white; gridline-color: #dde2e8; selection-background-color: #dce8f6;
    selection-color: black; border: 1px solid #c9d0d8; }}
QHeaderView::section {{ background: #eef1f5; border: none; border-right: 1px solid #d3d9e0;
    border-bottom: 1px solid #c9d0d8; padding: 4px; }}
QStatusBar {{ background: #e4e8ee; border-top: 1px solid #c9d0d8; }}
QStatusBar QLabel {{ padding: 0 8px; border-right: 1px solid #b5bec8; }}
QProgressBar {{ border: none; background: #e6e9ee; height: 10px; text-align: right; }}
"""

_icons = {}


def icon(ch):
    """Ribbon/buton ikonu: renkli emoji glifinden üretilir (harici görsel gerekmez)."""
    if ch not in _icons:
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        f = QFont("Segoe UI Emoji")
        f.setPixelSize(46)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, ch)
        p.end()
        _icons[ch] = QIcon(pm)
    return _icons[ch]


def num(v, d=0):
    return f"{float(v or 0):,.{d}f}".translate(str.maketrans(",.", ".,"))


def tl(v, sym="₺"):
    v = float(v or 0)
    return f"{'-' if v < 0 else ''}{sym}{num(abs(v), 2)}"


def parse_num(s):
    """'4.500,50' ya da '4500.5' → Decimal."""
    s = str(s).replace("₺", "").replace("%", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s or 0)
    except InvalidOperation:
        raise ValueError(f"Geçersiz sayı: {s}")


def hata(parent, fn, *a, **kw):
    """İş kuralı hatalarını kullanıcıya mesaj olarak gösterir."""
    try:
        return fn(*a, **kw)
    except (ValueError, PermissionError) as e:
        QMessageBox.warning(parent, "KALEMRA ERP", str(e))
    except pyodbc.IntegrityError as e:
        msg = str(e)
        QMessageBox.warning(parent, "KALEMRA ERP",
                            "Bu kod / numara zaten kullanılıyor; benzersiz bir değer girin." if "UNIQUE" in msg or
                            "duplicate key" in msg else
                            "Kayıt, başka kayıtlarla bağlantısı nedeniyle kaydedilemedi ya da silinemedi.")
    except Exception as e:  # beklenmeyen DB hatası: kayıt rollback edilmiştir
        QMessageBox.critical(parent, "KALEMRA ERP", f"İşlem tamamlanamadı:\n{e}")


def bilgi(parent, msg):
    QMessageBox.information(parent, "KALEMRA ERP", msg)


def onay(parent, msg):
    return QMessageBox.question(parent, "KALEMRA ERP", msg) == QMessageBox.Yes


def yakinda(parent, ad="Bu özellik"):
    bilgi(parent, f"{ad} tasarım mimarisine eklendi; iş mantığı sonraki fazda tamamlanacak.")


def esc(text):
    """Qt '&' karakterini kısayol işareti sayar; metinde olduğu gibi görünsün."""
    return text.replace("&", "&&")


def button(text, ch=None, cb=None):
    b = QPushButton(icon(ch), esc(text)) if ch else QPushButton(esc(text))
    if cb:
        b.clicked.connect(cb)
    return b


def box(title, layout=QVBoxLayout):
    g = QGroupBox(esc(title), objectName="" if title else "basliksiz")
    return g, layout(g)


def hrow(*widgets, stretch_at=None):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    for i, x in enumerate(widgets):
        if i == stretch_at:
            lay.addStretch()
        lay.addWidget(x) if isinstance(x, QWidget) else lay.addWidget(QLabel(x))
    if stretch_at is None or stretch_at >= len(widgets):
        lay.addStretch()
    return w


def combo(items, current=None):
    """items: metin listesi ya da (metin, değer) çiftleri. Değer currentData() ile okunur."""
    c = QComboBox()
    for it in items:
        text, data = it if isinstance(it, tuple) else (it, it)
        c.addItem(text, data)
    if current is not None:
        i = c.findData(current)
        c.setCurrentIndex(max(i, 0))
    return c


def date_edit(d=None):
    e = QDateEdit(QDate(d) if d else QDate.currentDate())
    e.setCalendarPopup(True)
    e.setDisplayFormat("dd.MM.yyyy")
    return e


class Card(QFrame):
    """Üstteki özet kartları (Yıllık Ciro, Kasa Toplamı ...)."""

    def __init__(self, title):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(title))
        self.value, self.sub = QLabel(), QLabel()
        self.value.setStyleSheet("font-size: 17pt; font-weight: bold;")
        self.sub.setStyleSheet("color: #666; font-size: 8pt;")
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, value, sub=""):
        self.value.setText(value)
        self.sub.setText(sub)


class Grid(QTableWidget):
    """Salt okunur liste. cols: [(başlık, anahtar, tür)] tür: t metin, tl para, n sayı, d tarih, st durum."""

    def __init__(self, cols):
        super().__init__(0, len(cols) + 1)
        self.cols, self.rows = cols, []
        self.sym = "₺"  # "tl" sütunlarının para simgesi (gösterim dövizi)
        self.setHorizontalHeaderLabels(["Sıra"] + [c[0] for c in cols])
        self.verticalHeader().hide()
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setDefaultSectionSize(24)
        self.verticalScrollBar().valueChanged.connect(self._kaydirildi)

    PARCA = 1000  # on binlerce satırda tablo bir anda doldurulmaz; kaydırdıkça bu kadar satır eklenir

    def load(self, rows):
        self.rows = list(rows)
        self.setRowCount(0)
        self._ekle()
        self.resizeColumnsToContents()
        if self.rows:
            self.selectRow(0)

    def _kaydirildi(self, v):
        if v >= self.verticalScrollBar().maximum() - 2 and self.rowCount() < len(self.rows):
            self._ekle()

    def selectRow(self, r):
        while r >= self.rowCount() and self.rowCount() < len(self.rows):  # henüz yüklenmemiş satır seçilirse
            self._ekle()
        super().selectRow(r)

    def _ekle(self):
        bas = self.rowCount()
        bit = min(len(self.rows), bas + self.PARCA)
        self.setRowCount(bit)
        for r in range(bas, bit):
            row = self.rows[r]
            self.setItem(r, 0, _item(str(r + 1), Qt.AlignRight))
            for c, (_, key, kind) in enumerate(self.cols, 1):
                v = row.get(key)
                if kind == "tl":
                    it = _item(tl(v, self.sym), Qt.AlignRight)
                elif kind == "n":
                    it = _item(num(v, 0 if float(v or 0).is_integer() else 2), Qt.AlignRight)
                elif kind == "d":
                    it = _item(v.strftime("%d.%m.%Y %H:%M" if hasattr(v, "hour") else "%d.%m.%Y") if v else "")
                elif kind == "st":
                    it = _item(str(v or ""), Qt.AlignCenter)
                    if v in DURUM_RENK:
                        it.setBackground(QColor(DURUM_RENK[v]))
                        it.setForeground(QColor("black" if DURUM_RENK[v] == "#f2b233" else "white"))
                else:
                    it = _item("" if v is None else str(v))
                self.setItem(r, c, it)

    def current(self):
        r = self.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else None


def _item(text, align=Qt.AlignLeft):
    it = QTableWidgetItem(text)
    it.setTextAlignment(align | Qt.AlignVCenter)
    return it


def export_csv(parent, grid):
    """Excel'e Aktar: Excel'in doğrudan açtığı ; ayraçlı UTF-8 CSV."""
    path, _ = QFileDialog.getSaveFileName(parent, "Excel'e Aktar", "liste.csv", "Excel CSV (*.csv)")
    if not path:
        return
    if isinstance(grid, Grid):
        while grid.rowCount() < len(grid.rows):  # kaydırılmamış satırlar da aktarılsın
            grid._ekle()
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(grid.horizontalHeaderItem(c).text() for c in range(grid.columnCount()))
        for r in range(grid.rowCount()):
            w.writerow(grid.item(r, c).text() if grid.item(r, c) else "" for c in range(grid.columnCount()))
    bilgi(parent, f"{grid.rowCount()} kayıt aktarıldı:\n{path}")


class ListPage(QWidget):
    """Tasarımdaki 'Arama + liste kutusu + buton satırı + kayıt sayısı' kalıbı.
    fetch: () -> satırlar. Arama istemci tarafında yapılır.
    buttons: (metin, ikon, fn) ya da (metin, ikon, fn, engel); engel(seçili satır) -> pasif nedeni veya None."""

    def __init__(self, title, cols, fetch, buttons=(), on_open=None):
        super().__init__()
        self.fetch, self.on_open = fetch, on_open
        self.engeller = [(button(*b[:3]), b[3] if len(b) > 3 else None) for b in buttons]
        lay = QVBoxLayout(self)
        self.search = QLineEdit(placeholderText="Ara...")
        self.search.textChanged.connect(self.suz)
        g, gl = box(title)
        self.grid = Grid(cols)
        if on_open:
            self.grid.doubleClicked.connect(lambda: self.grid.current() and on_open(self.grid.current()))
        gl.addWidget(self.grid)
        self.count = QLabel()
        gl.addWidget(hrow(*[b for b, _ in self.engeller], self.count, stretch_at=len(buttons)))
        self.grid.itemSelectionChanged.connect(self.dugmeleri_guncelle)
        lay.addWidget(hrow("Arama:", self.search))
        lay.addWidget(g)
        self.refresh()

    def refresh(self):
        self._tum = self.fetch()
        self.suz()

    def suz(self):
        # shortcut: arama bellekteki son sorgu sonucunda süzülür (her tuşta veritabanına gidilmez); yüz binlerce
        # kayıtta SQL WHERE'e taşınmalı
        text = self.search.text().casefold()
        rows = [r for r in self._tum if not text or any(text in str(v).casefold() for v in r.values())]
        self.grid.load(rows)
        self.count.setText(f"Kayıt Sayısı: {len(rows)}")
        self.dugmeleri_guncelle()

    def dugmeleri_guncelle(self):
        r = self.grid.current()
        for b, engel in self.engeller:
            if engel:
                neden = engel(r) if r else "Önce listeden bir kayıt seçin."
                b.setEnabled(neden is None)
                b.setToolTip(neden or "")


class Placeholder(QWidget):
    def __init__(self, title):
        super().__init__()
        lay = QVBoxLayout(self)
        g, gl = box(title)
        lbl = QLabel(f"<h3>{title}</h3><p>Bu modül henüz kullanıma açılmadı.</p>")
        lbl.setAlignment(Qt.AlignCenter)
        gl.addWidget(lbl)
        lay.addWidget(g)


class FormDialog(QDialog):
    """Kart/fiş diyaloğu. fields: [(anahtar, etiket, tür, seçenekler)] tür: t, m (tutar), c (combo), p (şifre), d (tarih).
    Etiketi '*' ile biten alan zorunludur."""

    def __init__(self, parent, title, fields, data=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        data = data or {}
        form = QFormLayout(self)
        self.fields, self.w = fields, {}
        for key, label, kind, *opts in fields:
            v = data.get(key)
            if kind == "c":
                w = combo(opts[0], v)
            elif kind == "d":
                w = date_edit(v)
            else:
                w = QLineEdit("" if v is None else (num(v, 2) if kind == "m" else str(v)))
                if kind == "p":
                    w.setEchoMode(QLineEdit.Password)
            self.w[key] = w
            form.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Kaydet")
        bb.button(QDialogButtonBox.Cancel).setText("İptal")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self):
        try:
            self.result_ = self.values()
            self.accept()
        except ValueError as e:
            QMessageBox.warning(self, "KALEMRA ERP", str(e))

    def values(self):
        out = {}
        for key, label, kind, *_ in self.fields:
            w = self.w[key]
            if kind == "c":
                out[key] = w.currentData()
            elif kind == "d":
                out[key] = w.date().toPython()
            else:
                text = w.text().strip()
                if label.endswith("*") and not text:
                    raise ValueError(f"{label.rstrip(' *:')} zorunludur.")
                out[key] = parse_num(text) if kind == "m" else text
        return out

    @classmethod
    def ask(cls, parent, title, fields, data=None):
        d = cls(parent, title, fields, data)
        return d.result_ if d.exec() else None


class Picker(QDialog):
    """Cari/Stok rehberi: ara, çift tıkla seç."""

    def __init__(self, parent, title, cols, rows):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 460)
        lay = QVBoxLayout(self)
        self.all = rows
        s = QLineEdit(placeholderText="Ara...")
        self.grid = Grid(cols)
        self.grid.load(rows)
        s.textChanged.connect(lambda t: self.grid.load(
            [r for r in self.all if t.casefold() in " ".join(map(str, r.values())).casefold()]))
        self.grid.doubleClicked.connect(self.accept)
        lay.addWidget(s)
        lay.addWidget(self.grid)
        lay.addWidget(hrow(button("Seç", None, self.accept), stretch_at=0))
        g = self.grid  # sütunlar sığacak kadar geniş aç (ekranı aşmadan)
        gerek = g.verticalHeader().width() + g.horizontalHeader().length() + g.verticalScrollBar().sizeHint().width() + 40
        ekran = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry().width()
        self.resize(min(max(720, gerek), int(ekran * 0.95)), 460)

    @classmethod
    def ask(cls, parent, title, cols, rows):
        d = cls(parent, title, cols, rows)
        return d.grid.current() if d.exec() else None
