"""Ana pencere kabuğu: ribbon, Modüller & Navigasyon ağacı, belge sekmeleri, durum çubuğu; giriş ekranı."""
import ctypes
import re
import sys
import tempfile
from html import escape as html_esc
from pathlib import Path
from datetime import date

from PySide6.QtCore import QPointF, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSplitter, QTabWidget, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import db, services as sv
from .pages import MODULES, sifre_dialog
from .ui import NAVY, combo, esc, export_csv, hata, icon, yakinda
from .yazdir import logo_resmi

VERSION = sv.SURUM


GIRIS_RENK = {  # giriş ekranının sağ paneli: aydınlık / karanlık tema (sol marka paneli her iki temada koyu)
    False: dict(zemin1="#f7f9fc", zemin2="#e9eff7", kart="#ffffff", kenar="#e2e8f0", yazi="#16233a", ikincil="#5f6f82",
                alan="#ffffff", alan_kenar="#cfd8e3", ayir="#dde4ec", link="#2563eb"),
    True: dict(zemin1="#0b1324", zemin2="#121d33", kart="#16213a", kenar="#27354f", yazi="#e6edf7", ikincil="#94a3b8",
               alan="#0f1a2e", alan_kenar="#33445f", ayir="#2a3852", link="#60a5fa"),
}

_GIRIS_SABLON = """
#girissol QLabel {{ color: #dbe6f2; background: transparent; }}
#girissol QLabel#grozet {{ color: #b8c7d9; background: rgba(255, 255, 255, 18); border: 1px solid rgba(255, 255, 255, 50);
    border-radius: 6px; padding: 3px 9px; font-size: 9pt; }}
#gamblem {{ background: rgba(255, 255, 255, 14); border: 1px solid rgba(56, 189, 248, 120); border-radius: 20px; }}
#girissag {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {zemin1}, stop:1 {zemin2}); }}
#girissag QLabel {{ color: {yazi}; background: transparent; }}
#girissag QLabel#gikincil {{ color: {ikincil}; font-size: 10.5pt; }}
#girissag QLabel#galt {{ color: {ikincil}; font-size: 8.5pt; }}
#girissag QLabel#gaktif {{ color: #067647; background: #dcfae6; border-radius: 8px; padding: 1px 7px; font-size: 8.5pt; }}
#giriskart {{ background: {kart}; border: 1px solid {kenar}; border-radius: 14px; }}
#gbaslik {{ font-size: 21pt; font-weight: 700; }}
#getiket {{ font-size: 10.5pt; font-weight: 600; }}
#gvurgu {{ background: #22c3e6; border: none; }}
#girissag QLineEdit, #girissag QComboBox {{ padding: 7px 10px; border: 1px solid {alan_kenar}; border-radius: 8px;
    font-size: 11pt; background: {alan}; color: {yazi}; }}
#girissag QComboBox {{ padding-left: 8px; }}
#girissag QComboBox QAbstractItemView {{ background: {alan}; color: {yazi}; selection-background-color: #2f6fe4; }}
#girissag QComboBox::drop-down {{ border: none; width: 34px; }}
#girissag QComboBox::down-arrow {{ image: url("{{ok}}"); width: 14px; height: 14px; }}
#girissag QLineEdit:focus, #girissag QComboBox:focus {{ border: 1px solid #2f6fe4; }}
#girissag QCheckBox {{ color: {yazi}; font-size: 10.5pt; background: transparent; spacing: 8px; }}
#girissag QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {alan_kenar}; border-radius: 4px;
    background: {alan}; }}
#girissag QCheckBox::indicator:checked {{ background: #2f6fe4; border-color: #2f6fe4; image: url("{{tik}}"); }}
#girisdugme {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1f4fd8, stop:1 #3b82f6); color: white;
    border: none; border-radius: 8px; padding: 11px; font: bold 12.5pt "Segoe UI"; }}
#girisdugme:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1a44bd, stop:1 #2f73e0); }}
#girisdugme:pressed {{ background: #1a3fa8; }}
#girissso {{ background: {kart}; color: {yazi}; border: 1px solid {alan_kenar}; border-radius: 8px; padding: 8px;
    font: 600 11pt "Segoe UI"; }}
#girissso:hover {{ border-color: #2f6fe4; }}
#glink {{ color: {link}; border: none; background: transparent; font-size: 10pt; font-weight: 600; padding: 0; }}
#gust {{ color: {yazi}; background: {kart}; border: 1px solid {alan_kenar}; border-radius: 8px; padding: 5px 9px;
    font-size: 10pt; }}
#gust::menu-indicator {{ image: none; width: 0; }}
#gyardim {{ color: {ikincil}; border: none; background: transparent; font-size: 10.5pt; }}
#girisayir {{ background: {ayir}; border: none; }}
#girissol #girisayir {{ background: rgba(255, 255, 255, 55); }}
#girishata, #girissag QLabel#girishata {{ color: #b42318; background: #fef3f2; border: 1px solid #fecdca;
    border-radius: 6px; padding: 7px 10px; }}
#giriscaps, #girissag QLabel#giriscaps {{ color: #b54708; }}
"""


def giris_stil(koyu=False):
    return _GIRIS_SABLON.format(**GIRIS_RENK[koyu])


GIRIS_STIL = giris_stil()


def cizgi_ikon(ad, renk="#5f6f82", boyut=20):
    """Giriş ekranının ince çizgi simgeleri (kişi, kilit, takvim, göz, dişli, aşağı ok); dosya gerektirmez."""
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
    olcek = 3
    pm = QPixmap(boyut * olcek, boyut * olcek)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(olcek)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(renk), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    b = boyut
    if ad == "kisi":
        p.drawEllipse(b * .34, b * .14, b * .32, b * .32)
        yol = QPainterPath()
        yol.moveTo(b * .18, b * .86)
        yol.cubicTo(b * .18, b * .56, b * .82, b * .56, b * .82, b * .86)
        p.drawPath(yol)
    elif ad == "kilit":
        p.drawRoundedRect(b * .2, b * .44, b * .6, b * .42, 2, 2)
        p.drawArc(int(b * .32), int(b * .14), int(b * .36), int(b * .5), 0, 180 * 16)
        p.drawLine(int(b * .32), int(b * .39), int(b * .32), int(b * .44))
        p.drawLine(int(b * .68), int(b * .39), int(b * .68), int(b * .44))
        p.drawPoint(int(b * .5), int(b * .64))
    elif ad == "takvim":
        p.drawRoundedRect(b * .16, b * .22, b * .68, b * .62, 2, 2)
        p.drawLine(int(b * .16), int(b * .4), int(b * .84), int(b * .4))
        p.drawLine(int(b * .34), int(b * .12), int(b * .34), int(b * .28))
        p.drawLine(int(b * .66), int(b * .12), int(b * .66), int(b * .28))
    elif ad == "goz":
        yol = QPainterPath()
        yol.moveTo(b * .08, b * .5)
        yol.quadTo(b * .5, b * .1, b * .92, b * .5)
        yol.quadTo(b * .5, b * .9, b * .08, b * .5)
        p.drawPath(yol)
        p.drawEllipse(b * .39, b * .39, b * .22, b * .22)
    elif ad == "disli":
        from math import cos, radians, sin
        m = b / 2
        for a in range(0, 360, 45):
            p.drawLine(int(m + cos(radians(a)) * b * .3), int(m + sin(radians(a)) * b * .3),
                       int(m + cos(radians(a)) * b * .42), int(m + sin(radians(a)) * b * .42))
        p.drawEllipse(b * .22, b * .22, b * .56, b * .56)
        p.drawEllipse(b * .4, b * .4, b * .2, b * .2)
    elif ad == "ok":
        p.drawPolyline([QPointF(b * .25, b * .38), QPointF(b * .5, b * .63), QPointF(b * .75, b * .38)])
    elif ad in ("kutu", "grafik", "simsek", "anahtar", "sag_ok", "insanlar", "dunya", "ay", "soru", "vt"):
        from PySide6.QtCore import QRectF
        nk = lambda *xy: [QPointF(b * xy[i], b * xy[i + 1]) for i in range(0, len(xy), 2)]  # noqa: E731
        if ad == "kutu":
            p.drawPolygon(nk(.5, .1, .88, .3, .5, .5, .12, .3))
            p.drawPolyline(nk(.12, .3, .12, .72, .5, .92, .88, .72, .88, .3))
            p.drawLine(*nk(.5, .5, .5, .92))
        elif ad == "grafik":
            for x, y in ((.2, .62), (.4, .44), (.6, .3), (.8, .14)):
                p.drawLine(*nk(x, .86, x, y))
        elif ad == "simsek":
            p.drawPolygon(nk(.58, .08, .2, .56, .48, .56, .4, .92, .8, .42, .52, .42))
        elif ad == "anahtar":
            p.drawEllipse(QRectF(b * .1, b * .32, b * .36, b * .36))
            p.drawPolyline(nk(.46, .5, .9, .5, .9, .64))
            p.drawLine(*nk(.74, .5, .74, .62))
        elif ad == "sag_ok":
            p.drawLine(*nk(.18, .5, .82, .5))
            p.drawPolyline(nk(.56, .24, .82, .5, .56, .76))
        elif ad == "insanlar":
            p.drawEllipse(QRectF(b * .16, b * .16, b * .28, b * .28))
            p.drawArc(QRectF(b * .04, b * .54, b * .52, b * .6), 0, 180 * 16)
            p.drawArc(QRectF(b * .56, b * .2, b * .24, b * .24), -60 * 16, 300 * 16)
            p.drawArc(QRectF(b * .56, b * .56, b * .4, b * .56), 0, 90 * 16)
        elif ad == "dunya":
            p.drawEllipse(QRectF(b * .1, b * .1, b * .8, b * .8))
            p.drawEllipse(QRectF(b * .32, b * .1, b * .36, b * .8))
            p.drawLine(*nk(.1, .5, .9, .5))
        elif ad == "ay":
            yol = QPainterPath()
            yol.addEllipse(QRectF(b * .14, b * .14, b * .72, b * .72))
            kes = QPainterPath()
            kes.addEllipse(QRectF(b * .38, b * .02, b * .66, b * .66))
            p.drawPath(yol.subtracted(kes))
        elif ad == "soru":
            p.drawEllipse(QRectF(b * .1, b * .1, b * .8, b * .8))
            f = p.font()
            f.setPixelSize(int(b * .52))
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(0, 0, b, b), Qt.AlignCenter, "?")
        elif ad == "vt":
            p.drawEllipse(QRectF(b * .2, b * .1, b * .6, b * .22))
            p.drawLine(*nk(.2, .21, .2, .79))
            p.drawLine(*nk(.8, .21, .8, .79))
            p.drawArc(QRectF(b * .2, b * .39, b * .6, b * .22), 180 * 16, 180 * 16)
            p.drawArc(QRectF(b * .2, b * .68, b * .6, b * .22), 180 * 16, 180 * 16)
    elif ad == "gunes":
        p.drawEllipse(QPointF(b * .5, b * .5), b * .18, b * .18)
        from math import cos, radians, sin
        for a in range(0, 360, 45):
            p.drawLine(QPointF(b * (.5 + cos(radians(a)) * .3), b * (.5 + sin(radians(a)) * .3)),
                       QPointF(b * (.5 + cos(radians(a)) * .42), b * (.5 + sin(radians(a)) * .42)))
    elif ad == "beyaztik":
        p.drawPolyline([QPointF(b * .22, b * .52), QPointF(b * .42, b * .72), QPointF(b * .78, b * .3)])
    elif ad == "tik":  # dolu turkuaz daire içinde beyaz tik
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#38bdf8"))
        p.drawEllipse(0, 0, b, b)
        p.setPen(QPen(QColor("#0b1f36"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(b * .28, b * .52), QPointF(b * .44, b * .67), QPointF(b * .72, b * .36)])
    p.end()
    return pm


class AgPanel(QFrame):
    """Sol panel: lacivert geçişli zemin üzerinde soluk ağ deseni (düğümler ve bağlantılar)."""

    def paintEvent(self, e):
        import random
        from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor("#17345a"))
        g.setColorAt(.55, QColor("#0f2440"))
        g.setColorAt(1, QColor("#0a1628"))
        p.fillRect(self.rect(), g)
        r = random.Random(7)  # her açılışta aynı desen
        nok = [QPointF(r.uniform(-.05, 1.05) * w, r.uniform(-.05, 1.05) * h) for _ in range(26)]
        for i, a in enumerate(nok):
            for b in nok[i + 1:]:
                d = ((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** .5
                if d < w * .42:
                    p.setPen(QPen(QColor(120, 170, 220, int(46 * (1 - d / (w * .42)))), 1))
                    p.drawLine(a, b)
        p.setPen(Qt.NoPen)
        for a in nok:
            k = r.uniform(2.5, 6.5)
            p.setBrush(QColor(90, 160, 220, r.randint(40, 90)))
            p.drawEllipse(a, k, k)
        p.end()


class BaglantiDialog(QDialog):
    """Veritabanı sunucusu bağlantı ayarları (kalemra.ini). Kaydetmeden önce bağlantı sınanır."""

    def __init__(self, parent=None, mesaj=""):
        super().__init__(parent)
        self.setWindowTitle("KALEMRA ERP - Bağlantı Ayarları")
        self.setMinimumWidth(480)
        self.setStyleSheet(GIRIS_STIL + "QLineEdit:disabled { background: #eef1f5; color: #98a2b3; }")
        a = db.ayar_oku()
        v = QVBoxLayout(self)
        if mesaj:
            v.addWidget(QLabel(html_esc(mesaj), objectName="girishata", wordWrap=True))
        f = QFormLayout()
        self.sunucu = QLineEdit(a["sunucu"], placeholderText=r"ör. SUNUCU\SQLEXPRESS ya da 192.168.1.10,1433")
        self.vt = QLineEdit(a["veritabani"])
        self.kimlik = combo([("Windows kimlik doğrulaması", "windows"), ("SQL Server kimlik doğrulaması", "sql")])
        self.kimlik.setCurrentIndex(self.kimlik.findData(a["kimlik"]))
        self.kul = QLineEdit(a["kullanici"])
        self.sifre = QLineEdit(a["sifre"], echoMode=QLineEdit.Password)
        for etiket, alan in (("Sunucu:", self.sunucu), ("Veritabanı:", self.vt), ("Kimlik doğrulama:", self.kimlik),
                             ("Kullanıcı:", self.kul), ("Şifre:", self.sifre)):
            f.addRow(etiket, alan)
        v.addLayout(f)
        self.durum = QLabel(wordWrap=True)
        v.addWidget(self.durum)
        b = QHBoxLayout()
        b.addStretch()
        for ad, islev in (("Bağlantıyı Sına", self.sina), ("Kaydet", self.kaydet), ("Vazgeç", self.reject)):
            d = QPushButton(ad)
            d.clicked.connect(islev)
            b.addWidget(d)
        v.addLayout(b)
        self.kimlik.currentIndexChanged.connect(self._kimlik)
        self._kimlik()

    def _kimlik(self):
        sql = self.kimlik.currentData() == "sql"
        self.kul.setEnabled(sql)
        self.sifre.setEnabled(sql)

    def ayar(self):
        return {"sunucu": self.sunucu.text().strip(), "veritabani": self.vt.text().strip(),
                "kimlik": self.kimlik.currentData(), "kullanici": self.kul.text().strip(), "sifre": self.sifre.text()}

    def sina(self):
        """Bağlanabiliyorsa True; sonucu pencerede gösterir."""
        self.durum.setText("Bağlanılıyor…")
        self.repaint()
        try:
            surum, var = db.baglanti_dene(self.ayar())
        except Exception as e:  # sürücü hatası metni kullanıcıya olduğu gibi gösterilir
            self.durum.setText(f"<span style='color:#b42318'>✗ Bağlanılamadı: {html_esc(str(e)[:300])}</span>")
            return False
        self.durum.setText(f"<span style='color:#067647'>✓ Bağlantı başarılı (SQL Server {html_esc(surum)}). "
                           + ("Veritabanı mevcut." if var else "Veritabanı yok; ilk açılışta oluşturulacak.")
                           + "</span>")
        return True

    def kaydet(self):
        if self.sina() and hata(self, db.ayar_kaydet, self.ayar()):
            db.ayarla(self.ayar())
            self.accept()


class LoginDialog(QDialog):
    """Giriş ekranı: solda marka paneli, sağda oturum formu (hatalar pencere içinde gösterilir)."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"KALEMRA ERP Enterprise • Oturum Aç  ({VERSION})")
        self.setFixedSize(1040, 680)  # 1366×768 ekranda görev çubuğu ve başlıkla sığar
        self._ayar = QSettings("KALEMRA", "ERP")
        ok = Path(tempfile.gettempdir()) / "kalemra_giris_ok.png"  # stil sayfası resmi dosyadan okur
        cizgi_ikon("ok", "#5f6f82", 14).save(str(ok))
        tik = ok.with_name("kalemra_giris_tik.png")
        cizgi_ikon("beyaztik", "white", 14).save(str(tik))
        self._resim = {"{ok}": ok.as_posix(), "{tik}": tik.as_posix()}
        ana = QHBoxLayout(self)
        ana.setContentsMargins(0, 0, 0, 0)
        ana.setSpacing(0)
        ana.addWidget(self._sol())
        ana.addWidget(self._sag(), 1)
        self.koyu = self._ayar.value("giris/koyu_tema", False, type=bool)
        self._tema_uygula()
        self._anahtar = f"son_kullanici/{db.DATABASE}"  # test veritabanı kullanıcının kaydını ezmesin
        son = self._ayar.value(self._anahtar, "")
        self.hatirla.setChecked(bool(son))
        self.user.setText(son)
        (self.pw if son else self.user).setFocus()
        self._caps = QTimer(self, interval=300, timeout=self._caps_kontrol)
        self._caps.start()

    def _sol(self):
        sol = AgPanel(objectName="girissol")
        sol.setFixedWidth(430)
        v = QVBoxLayout(sol)
        v.setContentsMargins(40, 44, 34, 28)
        ust = QHBoxLayout()
        ust.setSpacing(18)
        amblem = QLabel(objectName="gamblem", alignment=Qt.AlignCenter)
        amblem.setFixedSize(112, 112)
        amblem.setPixmap(QIcon(str(Path(db.__file__).with_name("kalemra.ico"))).pixmap(QSize(80, 80),
                                                                                    self.devicePixelRatioF()))
        isik = QGraphicsDropShadowEffect(amblem, blurRadius=30, offset=QPointF(0, 0))
        isik.setColor(QColor(56, 189, 248, 110))
        amblem.setGraphicsEffect(isik)
        ust.addWidget(amblem, 0, Qt.AlignTop)
        yazi = QVBoxLayout()
        yazi.setSpacing(1)
        yazi.addWidget(QLabel("<span style='font-size:24pt; font-weight:700; color:white'>KALEMRA ERP</span>"))
        yazi.addWidget(QLabel("<span style='font-size:11.5pt; font-weight:600; color:#a9bdd3'>ENTERPRISE EDITION</span>"))
        yazi.addWidget(QLabel("<span style='font-size:10pt; color:#9fb3c8'>Kurumsal Kaynak Planlama Sistemi</span>"))
        yazi.addSpacing(6)
        yazi.addWidget(QLabel(f"Sürüm {VERSION}", objectName="grozet"), 0, Qt.AlignLeft)
        yazi.addStretch()
        ust.addLayout(yazi, 1)
        v.addLayout(ust)
        v.addSpacing(34)
        # shortcut: yalnız programda olan modüller yazılır; Üretim/MRP, izin, bütçe eklenince buraya da eklenmeli
        for ikon_ad, baslik, alt in (
                ("kutu", "Satış, Satın Alma & Stok", "Teklif, sipariş, irsaliye, fatura ve depo yönetimi"),
                ("grafik", "Finans & Muhasebe", "Kasa, banka, çek/senet, mizan ve e-Defter"),
                ("insanlar", "Personel & Bordro", "Personel kartı, ücret bordrosu, avans ve ücret pusulası"),
                ("simsek", "e-Dönüşüm & Raporlar", "e-Fatura, e-Arşiv, e-İrsaliye, pivot ve özel raporlar")):
            satir = QHBoxLayout()
            satir.setSpacing(12)
            isaret = QLabel()
            isaret.setPixmap(cizgi_ikon(ikon_ad, "#38bdf8", 22))
            isaret.setFixedWidth(26)
            satir.addWidget(isaret, 0, Qt.AlignTop)
            satir.addWidget(QLabel(f"<div style='font-size:12pt; font-weight:600; color:white'>{html_esc(baslik)}</div>"
                                   f"<div style='font-size:9.5pt; color:#9fb3c8'>{html_esc(alt)}</div>"), 1)
            v.addLayout(satir)
            v.addSpacing(16)
        v.addStretch()
        v.addWidget(QFrame(objectName="girisayir", fixedHeight=1))
        v.addSpacing(14)
        sirket = (db.one("SELECT TOP 1 unvan FROM sirket") or {}).get("unvan")
        img = logo_resmi()
        if img:
            logo = QLabel()
            logo.setPixmap(QPixmap.fromImage(img).scaled(200, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            v.addWidget(logo)
        if sirket:
            v.addWidget(QLabel(f"<div style='font-size:11pt; color:white'>{html_esc(sirket)}</div>", wordWrap=True))
        v.addWidget(QLabel(f"<div style='font-size:9.5pt; color:#7f97b0'>Sürüm {VERSION} Enterprise · "
                           f"© {date.today().year}</div>"))
        return sol

    def _sag(self):
        sag = QFrame(objectName="girissag")
        v = QVBoxLayout(sag)
        v.setContentsMargins(36, 16, 26, 12)
        v.setSpacing(0)
        ust = QHBoxLayout()
        ust.setSpacing(10)
        ust.addStretch()
        self.dil = QToolButton(objectName="gust", text=" TR ▾", popupMode=QToolButton.InstantPopup,
                               toolButtonStyle=Qt.ToolButtonTextBesideIcon, cursor=Qt.PointingHandCursor)
        self.dil.setIcon(QIcon(cizgi_ikon("dunya")))
        menu = QMenu(self.dil)
        tr = menu.addAction("Türkçe")
        tr.setCheckable(True)
        tr.setChecked(True)
        menu.addAction("English (çeviri henüz yok)").setEnabled(False)  # shortcut: arayüz yalnız Türkçe; çeviri eklenince açılır
        self.dil.setMenu(menu)
        self.tema = QToolButton(objectName="gust", cursor=Qt.PointingHandCursor)
        self.tema.setIcon(QIcon(cizgi_ikon("ay")))
        self.tema.clicked.connect(self.tema_degistir)
        yardim = QToolButton(objectName="gyardim", text=" Yardım", toolButtonStyle=Qt.ToolButtonTextBesideIcon,
                             cursor=Qt.PointingHandCursor, toolTip="Kullanım kılavuzunu açar")
        yardim.setIcon(QIcon(cizgi_ikon("soru")))
        yardim.clicked.connect(self.yardim)
        for d in (self.dil, self.tema, yardim):
            ust.addWidget(d)
        v.addLayout(ust)
        v.addSpacing(12)

        kart = QFrame(objectName="giriskart")
        golge = QGraphicsDropShadowEffect(kart, blurRadius=34, offset=QPointF(0, 8))
        golge.setColor(QColor(15, 23, 42, 45))
        kart.setGraphicsEffect(golge)
        k = QVBoxLayout(kart)
        k.setContentsMargins(30, 22, 30, 20)
        k.setSpacing(5)
        k.addWidget(QLabel("Hoş Geldiniz", objectName="gbaslik"))
        k.addWidget(QLabel("Devam etmek için kurumsal hesabınızla oturum açın.", objectName="gikincil"))
        k.addSpacing(8)
        vurgu = QFrame(objectName="gvurgu")
        vurgu.setFixedSize(48, 3)
        k.addWidget(vurgu)
        k.addSpacing(12)
        self.user = QLineEdit(placeholderText="Kullanıcı adınızı girin")
        self.user.addAction(QIcon(cizgi_ikon("kisi")), QLineEdit.LeadingPosition)
        self.pw = QLineEdit(echoMode=QLineEdit.Password, placeholderText="Şifrenizi girin")
        self.pw.addAction(QIcon(cizgi_ikon("kilit")), QLineEdit.LeadingPosition)
        self.goster = self.pw.addAction(QIcon(cizgi_ikon("goz")), QLineEdit.TrailingPosition)
        self.goster.setToolTip("Şifreyi göster / gizle")
        self.goster.triggered.connect(lambda: self.pw.setEchoMode(
            QLineEdit.Normal if self.pw.echoMode() == QLineEdit.Password else QLineEdit.Password))
        self.donem = combo([d["ad"] for d in db.q("SELECT ad FROM donem ORDER BY baslangic DESC")])
        self.donem.setIconSize(QSize(20, 20))
        for i in range(self.donem.count()):
            self.donem.setItemIcon(i, QIcon(cizgi_ikon("vt")))
        k.addWidget(QLabel("Kullanıcı Adı", objectName="getiket"))
        k.addWidget(self.user)
        k.addSpacing(8)
        satir = QHBoxLayout()
        satir.addWidget(QLabel("Şifre", objectName="getiket"))
        satir.addStretch()
        unuttum = QPushButton("Şifremi Unuttum?", objectName="glink", cursor=Qt.PointingHandCursor)
        unuttum.clicked.connect(self.sifremi_unuttum)
        satir.addWidget(unuttum)
        k.addLayout(satir)
        k.addWidget(self.pw)
        self.caps = QLabel("⚠ Caps Lock açık", objectName="giriscaps")
        self.caps.hide()
        k.addWidget(self.caps)
        k.addSpacing(8)
        k.addWidget(QLabel("Çalışma Dönemi", objectName="getiket"))
        k.addWidget(self.donem)
        k.addSpacing(6)
        self.hatirla = QCheckBox("Kullanıcı adını hatırla")
        k.addWidget(self.hatirla)
        self.hata = QLabel(objectName="girishata", wordWrap=True)
        self.hata.hide()
        k.addWidget(self.hata)
        k.addSpacing(6)
        b = QPushButton("Giriş Yap", objectName="girisdugme", cursor=Qt.PointingHandCursor)
        b.setDefault(True)
        ok = QLabel(b)
        ok.setPixmap(cizgi_ikon("sag_ok", "white", 18))
        ok.setAttribute(Qt.WA_TransparentForMouseEvents)
        ic = QHBoxLayout(b)
        ic.setContentsMargins(0, 0, 18, 0)
        ic.addStretch()
        ic.addWidget(ok)
        isik = QGraphicsDropShadowEffect(b, blurRadius=20, offset=QPointF(0, 5))
        isik.setColor(QColor(37, 99, 235, 85))
        b.setGraphicsEffect(isik)
        b.clicked.connect(self.giris)
        self.pw.returnPressed.connect(self.giris)
        self.user.returnPressed.connect(self.pw.setFocus)
        for alan in (self.user, self.pw):
            alan.textEdited.connect(self.hata.hide)  # yeniden yazmaya başlayınca eski uyarı kalkar
        k.addWidget(b)
        k.addSpacing(4)
        veya = QHBoxLayout()
        veya.addWidget(QFrame(objectName="girisayir", fixedHeight=1), 1)
        veya.addWidget(QLabel("veya", objectName="galt"))
        veya.addWidget(QFrame(objectName="girisayir", fixedHeight=1), 1)
        k.addLayout(veya)
        k.addSpacing(4)
        sso = QPushButton(" Kurumsal Giriş (SSO)", objectName="girissso", cursor=Qt.PointingHandCursor,
                          toolTip="Windows oturumunuzun hesabıyla şifresiz giriş (yöneticinin bağlaması gerekir)")
        sso.setIcon(QIcon(cizgi_ikon("anahtar", "#2563eb")))
        sso.clicked.connect(self.sso)
        k.addWidget(sso)
        v.addWidget(kart)
        v.addStretch()

        alt = QHBoxLayout()
        bilgiler = QVBoxLayout()
        bilgiler.setSpacing(3)
        s1 = QHBoxLayout()
        s1.setSpacing(8)
        s1.addWidget(QLabel(f"<span style='color:#12b76a'>●</span> Sunucu: {html_esc(db.SERVER.upper())} / "
                            f"{html_esc(db.DATABASE)}", objectName="galt"))
        s1.addWidget(QLabel("Bağlantı Aktif", objectName="gaktif"))
        s1.addStretch()
        bilgiler.addLayout(s1)
        sifreli = db.sifreli_mi()
        s2 = QHBoxLayout()
        s2.setSpacing(5)
        kilit = QLabel()
        kilit.setPixmap(cizgi_ikon("kilit", "#12b76a" if sifreli else "#8a99ab", 14))
        s2.addWidget(kilit)
        s2.addWidget(QLabel({True: "Şifreli bağlantı (TLS)", False: "Bağlantı şifrelenmiyor (yerel ağ)"}.get(
            sifreli, "Bağlantı şifreleme durumu okunamadı"), objectName="galt"))
        s2.addStretch()
        bilgiler.addLayout(s2)
        alt.addLayout(bilgiler, 1)
        ayar = QPushButton(" Bağlantı Ayarları", objectName="glink", cursor=Qt.PointingHandCursor)
        ayar.setIcon(QIcon(cizgi_ikon("disli", "#2f5fd0")))
        ayar.clicked.connect(self.baglanti)
        alt.addWidget(ayar, 0, Qt.AlignVCenter)
        v.addLayout(alt)
        return sag

    AYAR_DEGISTI = 2  # exec() sonucu: bağlantı değişti, giriş ekranı yeni veritabanıyla yeniden açılmalı

    def _tema_uygula(self):
        stil = giris_stil(self.koyu)
        for k, v in self._resim.items():
            stil = stil.replace(k, v)
        self.setStyleSheet(stil)
        self.tema.setIcon(QIcon(cizgi_ikon("gunes" if self.koyu else "ay", "#e6edf7" if self.koyu else "#5f6f82")))
        self.tema.setToolTip("Aydınlık temaya geç" if self.koyu else "Karanlık temaya geç")

    def tema_degistir(self):
        self.koyu = not self.koyu
        self._ayar.setValue("giris/koyu_tema", self.koyu)
        self._tema_uygula()

    def yardim(self):
        kok = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
        kilavuz = kok / "KULLANIM_KILAVUZU.md"
        if not (kilavuz.exists() and QDesktopServices.openUrl(QUrl.fromLocalFile(str(kilavuz)))):
            QMessageBox.information(self, "Yardım", f"Kullanım kılavuzu bulunamadı ya da açılamadı:\n{kilavuz}")

    def sifremi_unuttum(self):
        QMessageBox.information(
            self, "Şifremi Unuttum",
            "Şifreyi sistem yöneticiniz sıfırlar: Kullanıcı Listesi ekranında sizi seçip \"Şifre Sıfırla\" ile geçici "
            "bir şifre verir. İlk girişte kendi şifrenizi belirlersiniz.\n\nHesabınız hatalı denemeler yüzünden "
            "kilitlendiyse şifre sıfırlama kilidi de açar.")

    def baglanti(self):
        if BaglantiDialog(self).exec():
            self.done(self.AYAR_DEGISTI)

    def _caps_kontrol(self):
        if sys.platform == "win32":
            self.caps.setVisible(bool(ctypes.windll.user32.GetKeyState(0x14) & 1))

    def _hata(self, metin):
        self.hata.setText(metin)
        self.hata.show()
        self.pw.clear()
        (self.pw if self.user.text().strip() else self.user).setFocus()

    def giris(self):
        if not self.user.text().strip() or not self.pw.text():
            return self._hata("Kullanıcı adı ve şifre girin.")
        try:
            u = sv.login(self.user.text().strip(), self.pw.text())
        except PermissionError as e:  # hesap kilitli
            return self._hata(str(e))
        if not u:
            return self._hata("Kullanıcı adı veya şifre hatalı.")
        if u["sifre_degismeli"]:
            QMessageBox.information(self, "KALEMRA ERP", "İlk girişiniz: devam etmek için şifrenizi değiştirmelisiniz.")
            if not sifre_dialog(self, "Şifre Değiştir (Zorunlu)"):
                sv.kullanici = None  # şifre değişmeden oturum açılmaz
                self.pw.clear()
                return
        self._tamamla(u["kullanici_adi"])

    def sso(self):
        """Kurumsal giriş: şifre sorulmaz; geçici şifre değiştirme zorunluluğu şifreyle girişte uygulanır."""
        try:
            u = sv.windows_login()
        except PermissionError as e:
            return self._hata(str(e))
        if not u:
            return self._hata(f"Windows hesabınız ({html_esc(sv.windows_hesabi() or '?')}) bir KALEMRA kullanıcısına "
                              "bağlı değil. Yönetici, Kullanıcı Listesi → Windows Hesabı ile bağlayabilir.")
        self._tamamla(u["kullanici_adi"])

    def _tamamla(self, kadi):
        if self.hatirla.isChecked():
            self._ayar.setValue(self._anahtar, kadi)
        else:
            self._ayar.remove(self._anahtar)
        self._caps.stop()
        self.accept()

def _sar(t):
    """Uzun ribbon yazısını iki dengeli satıra böler; '/' ve '&' satır başına düşmez, '(kısayol)' alta iner."""
    if len(t) <= 12:
        return t
    if " (" in t:
        return t.replace(" (", "\n(", 1)
    bosluk = [i for i, c in enumerate(t) if c == " " and t[i + 1] not in "/&"]
    if not bosluk:
        return t
    i = min(bosluk, key=lambda i: max(i, len(t) - i - 1))
    return t[:i] + "\n" + t[i + 1:]


assert _sar("Kâr / Zarar Raporu") == "Kâr / Zarar\nRaporu" and _sar("Satın Alma Talebi") == "Satın Alma\nTalebi"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.logged_out = False
        self.modules = MODULES()
        self.factories = {label: (mod, f) for mod, _, _, nav in self.modules for label, f in nav}
        self.pages = {}  # navigasyon adı -> açık sayfa
        self.resize(1360, 780)

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.ribbon = QTabWidget(objectName="ribbon")
        self.ribbon.setFixedHeight(136)  # +8: dar ekranda şeridin yatay kaydırma çubuğu
        self.ribbon.setAttribute(Qt.WA_StyledBackground, True)  # sekme şeridinin tamamı lacivert
        for mod, _, groups, _ in self.modules:
            self.ribbon.addTab(self._ribbon_page(groups), esc(mod))
        self.ribbon.currentChanged.connect(self._module_changed)
        v.addWidget(self.ribbon)

        split = QSplitter()
        nav = QWidget()
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(4, 4, 0, 4)
        nl.setSpacing(0)
        head = QFrame(objectName="navhead")
        hl = QHBoxLayout(head)
        hl.addWidget(QLabel("<b>Modüller & Navigasyon</b>"))
        nl.addWidget(head)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(lambda it: it.parent() and self.open(it.text(0)))
        nl.addWidget(self.tree)
        self.docs = QTabWidget(objectName="docs")
        self.docs.setTabsClosable(True)
        self.docs.tabCloseRequested.connect(self._close_requested)
        self.docs.currentChanged.connect(self._tab_changed)
        split.addWidget(nav)
        # küçük ekranda (ör. 1366x768 ve %125 ölçek) pencere ekrandan taşmasın: sayfa sığmazsa belge alanı kayar
        kaydir = QScrollArea(objectName="docsscroll", widgetResizable=True, frameShape=QFrame.NoFrame)
        kaydir.setWidget(self.docs)
        split.addWidget(kaydir)
        split.setSizes([255, 1100])
        v.addWidget(split, 1)
        self.setCentralWidget(central)

        u = sv.kullanici
        for t in (f"Kullanıcı: {u['ad_soyad']}", f"Şube: {u['sube'] or '-'}", "Dönem: 2026", "Bağlantı: Aktif",
                  f"Sunucu: {db.SERVER.upper()}", f"Versiyon: {VERSION}", f"Rol: {u['rol']}"):
            self.statusBar().addWidget(QLabel(t))
        self.yetkileri_uygula()
        self._module_changed(0)
        # shortcut: 30 sn'de bir yoklama; anlık kapatma gerekirse sunucu taraflı oturum tablosuna geçilir
        self.oturum_timer = QTimer(self, interval=30_000, timeout=self.oturum_kontrol)
        self.oturum_timer.start()
        # uygulama açıkken saatlik yoklama; kapalıyken gece_yedek.py görevi alır
        self.yedek_timer = QTimer(self, interval=3_600_000, timeout=self.oto_yedek)
        self.yedek_timer.start()
        QTimer.singleShot(5_000, self.oto_yedek)

    def oto_yedek(self):
        try:
            yol = sv.oto_yedek()
        except Exception as e:  # yedek hatası çalışmayı durdurmaz; kullanıcı bilgilendirilir
            self.statusBar().showMessage(f"Otomatik yedek alınamadı: {e}"[:200], 15_000)
            return
        if yol:
            self.statusBar().showMessage(f"Otomatik yedek alındı: {yol}", 15_000)

    def oturum_kontrol(self):
        """Yönetici kullanıcıyı pasife aldıysa açık oturumu kapatır."""
        try:
            aktif = db.val("SELECT aktif FROM kullanici WHERE id = ?", sv.kullanici["id"])
        except Exception:
            return  # bağlantı kopukluğu oturumu kapatma nedeni değil
        if not aktif:
            self.oturum_timer.stop()
            sv.log("Sistem", sv.kullanici["kullanici_adi"], "Pasif kullanıcı oturumu kapatıldı", "Güncellendi")
            kayitsiz = self._kayitsiz_belgeler()
            QMessageBox.warning(self, "KALEMRA ERP", "Hesabınız yönetici tarafından pasife alındı. Oturum kapatılıyor."
                                + ("\n\nKAYDEDİLMEMİŞ DEĞİŞİKLİKLER KAYBOLACAK:\n• " + "\n• ".join(kayitsiz)
                                   if kayitsiz else ""))
            self.logout(zorla=True)
        else:
            self.yetkileri_uygula()

    def yetkileri_uygula(self):
        """Ribbon sekmelerini güncel yetkilere göre açar/kapatır; yetkisi kalkan modülün açık ekranlarını kapatır."""
        izin = {mod: mod == "Dosya" or sv.yetkili(mod) for mod, *_ in self.modules}
        for i, (mod, *_) in enumerate(self.modules):
            self.ribbon.setTabEnabled(i, izin[mod])
        kapanacak = [i for i in range(self.docs.count())
                     if not izin[self.factories[self.docs.widget(i).property("nav")][0]]]
        if kapanacak:
            adlar = [self.docs.tabText(i).replace("&&", "&") for i in kapanacak]
            kayitsiz = [a for i, a in zip(kapanacak, adlar) if getattr(self.docs.widget(i), "degisti", lambda: False)()]
            # yetki kalktığı için kaydetmek de mümkün değil; yalnızca bilgilendirilir
            QMessageBox.warning(self, "KALEMRA ERP", "Yetkiniz yönetici tarafından değiştirildi. Şu ekranlar kapatılıyor:\n• "
                                + "\n• ".join(adlar)
                                + ("\n\nKAYDEDİLMEMİŞ DEĞİŞİKLİKLER KAYBOLACAK:\n• " + "\n• ".join(kayitsiz) if kayitsiz else ""))
            for i in reversed(kapanacak):
                self._close_tab(i)
        if not izin[self.modules[self.ribbon.currentIndex()][0]]:
            self.ribbon.setCurrentIndex(0)  # Dosya her zaman açık

    # ribbon
    def _ribbon_page(self, groups):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(6, 2, 6, 0)
        h.setSpacing(4)
        for gi, (gname, buttons) in enumerate(groups):
            g = QWidget()
            gl = QVBoxLayout(g)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setSpacing(0)
            row = QHBoxLayout()
            row.setSpacing(2)
            for text, ch, action in buttons:
                b = QToolButton()
                t = esc(text)
                b.setText(_sar(t))
                b.setIcon(icon(ch))
                b.setIconSize(QSize(32, 32))
                b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                b.setMinimumWidth(max(58, b.sizeHint().width()))  # sığmazsa yazı kesilmez, şerit kayar
                b.clicked.connect(lambda _=False, a=action, t=text: self._run(a, t))
                tus = re.search(r"\((F[12])\)", text)  # F4 / Del / Ctrl ekranların kendi kısayollarıyla çakışır
                if tus:
                    # düğmenin kendi kısayolu setText'te silinir; ayrı QShortcut yalnız görünen şerit sekmesinde çalışır
                    QShortcut(QKeySequence(tus[1]), b, b.click, context=Qt.WindowShortcut)
                row.addWidget(b, 0, Qt.AlignTop)
            gl.addLayout(row)
            gl.addStretch()
            cap = QLabel(gname, objectName="grpcap", alignment=Qt.AlignCenter)
            gl.addWidget(cap)
            h.addWidget(g)
            if gi < len(groups) - 1:
                sep = QFrame(objectName="vsep")
                sep.setFrameShape(QFrame.VLine)
                h.addWidget(sep)
        h.addStretch()
        s = QScrollArea(objectName="ribbonscroll", widgetResizable=True, frameShape=QFrame.NoFrame)
        s.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.setWidget(w)
        return s

    def _run(self, action, text):
        if action is None:
            yakinda(self, text)
        elif isinstance(action, str):
            self.open(action)
        elif isinstance(action, tuple):
            page = self.open(action[0])
            if page:
                getattr(page, action[1])()
        else:
            action(self)

    def _module_changed(self, i):
        self._fill_tree(i)
        self.open(self.modules[i][3][0][0])

    # belgeler
    def open(self, label):
        mod, factory = self.factories[label]
        if mod != "Dosya" and not sv.yetkili(mod):
            QMessageBox.warning(self, "KALEMRA ERP", f"'{mod}' modülüne erişim yetkiniz yok.")
            return None
        page = self.pages.get(label)
        if page is None:
            page = hata(self, factory, self)
            if page is None:
                return None
            page.setProperty("nav", label)
            page.taze = True  # kurulurken veriyi yükledi; sekme açılışında ikinci kez yüklenmesin
            self.pages[label] = page
            self.docs.addTab(page, esc(label))
        self.docs.setCurrentWidget(page)
        ribbon_i = next(i for i, m in enumerate(self.modules) if m[0] == mod)
        if self.ribbon.currentIndex() != ribbon_i:
            self.ribbon.blockSignals(True)
            self.ribbon.setCurrentIndex(ribbon_i)
            self.ribbon.blockSignals(False)
            self._fill_tree(ribbon_i)
        return page

    def _fill_tree(self, i):
        self.tree.blockSignals(True)
        _, tree_title, _, nav = self.modules[i]
        self.tree.clear()
        root = QTreeWidgetItem([tree_title])
        root.setIcon(0, icon("📂"))
        for label, _ in nav:
            it = QTreeWidgetItem([label])
            it.setIcon(0, icon("📄"))
            root.addChild(it)
        self.tree.addTopLevelItem(root)
        root.setExpanded(True)
        self.tree.blockSignals(False)

    def set_title(self, page, text):
        i = self.docs.indexOf(page)
        if i >= 0:
            self.docs.setTabText(i, esc(text))
            self._tab_changed(self.docs.currentIndex())

    def _close_requested(self, i):
        """Kullanıcı sekmeyi × ile kapatırken kaydedilmemiş değişiklik varsa sorar."""
        page = self.docs.widget(i)
        if getattr(page, "degisti", lambda: False)() and QMessageBox.question(
                self, "KALEMRA ERP", f"{self.docs.tabText(i).replace('&&', '&')} kaydedilmemiş değişiklikler içeriyor.\n"
                                   "Kaydetmeden kapatılsın mı? Değişiklikler kaybolacak.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._close_tab(i)

    def _close_tab(self, i):
        page = self.docs.widget(i)
        self.pages.pop(page.property("nav"), None)
        self.docs.removeTab(i)
        page.deleteLater()

    def _tab_changed(self, i):
        page = self.docs.widget(i)
        if page is None:
            return
        label = page.property("nav")
        mod = self.factories[label][0]
        self.setWindowTitle(f"KALEMRA ERP - Kurumsal Kaynak Planlama [{mod} - {self.docs.tabText(i).replace(chr(38) * 2, chr(38))}]")
        for it in self.tree.findItems(label, Qt.MatchExactly | Qt.MatchRecursive):
            self.tree.setCurrentItem(it)
        if getattr(page, "taze", False):
            page.taze = False
        elif hasattr(page, "refresh"):
            hata(self, page.refresh)

    def refresh_current(self):
        page = self.docs.currentWidget()
        if page is not None and hasattr(page, "refresh"):
            hata(self, page.refresh)

    def export(self):
        page = self.docs.currentWidget()
        grid = getattr(page, "grid", None) or getattr(page, "t", None)
        if grid is None:
            return QMessageBox.information(self, "KALEMRA ERP", "Bu ekranda aktarılacak liste yok.")
        if sv.yetkili("Raporlar - Mali Analizler", "ozel") or sv.kullanici["rol"].startswith("Yönetici"):
            export_csv(self, grid)
        else:
            QMessageBox.warning(self, "KALEMRA ERP", "Excel'e aktarma yetkiniz yok.")

    def _kayitsiz_belgeler(self):
        return [self.docs.tabText(i).replace("&&", "&") for i in range(self.docs.count())
                if getattr(self.docs.widget(i), "degisti", lambda: False)()]

    def _kapatilabilir(self):
        """Kaydedilmemiş belge varsa kullanıcıya sorar; kapatmaya izin verilirse True."""
        kayitsiz = self._kayitsiz_belgeler()
        return not kayitsiz or QMessageBox.question(
            self, "KALEMRA ERP", "Şu belgelerde kaydedilmemiş değişiklikler var:\n• " + "\n• ".join(kayitsiz)
            + "\n\nKaydetmeden çıkılsın mı? Değişiklikler kaybolacak.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def closeEvent(self, e):
        if not getattr(self, "_zorla", False) and not self._kapatilabilir():
            return e.ignore()
        super().closeEvent(e)

    def logout(self, zorla=False):
        """zorla: pasife alınan kullanıcı; kaydetmek mümkün olmadığından sorulmaz."""
        if not zorla and not self._kapatilabilir():
            return
        sv.log("Sistem", sv.kullanici["kullanici_adi"], "Oturum kapatıldı", "Başarılı")
        sv.kullanici = None
        self.logged_out = self._zorla = True
        self.close()
