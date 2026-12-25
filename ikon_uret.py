"""logo/kalemra_logo.svg'den uygulama ikonunu ve yazılı logoyu üretir:
kalemra/kalemra.png (256), kalemra/kalemra.ico (16-256), logo/kalemra_logo.png (README için).
Kullanım: python ikon_uret.py"""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

KOK = Path(__file__).resolve().parent
BOYUTLAR = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def ciz(svg, boyut):
    img = QImage(boyut, boyut, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    svg.render(p, QRectF(0, 0, boyut, boyut))
    p.end()
    return img


def png(img):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def ico_yaz(svg, yol):
    """PNG gömülü çok boyutlu ICO (Windows Vista+)."""
    veriler = [png(ciz(svg, b)) for b in BOYUTLAR]
    ofs, dizin = 6 + 16 * len(BOYUTLAR), b""
    for b, v in zip(BOYUTLAR, veriler):
        dizin += struct.pack("<BBBBHHII", b % 256, b % 256, 0, 0, 1, 32, len(v), ofs)
        ofs += len(v)
    Path(yol).write_bytes(struct.pack("<HHH", 0, 1, len(BOYUTLAR)) + dizin + b"".join(veriler))


def yazili_logo(svg):
    img = QImage(1120, 320, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    svg.render(p, QRectF(40, 40, 240, 240))
    f = QFont("Segoe UI", weight=QFont.Bold)
    f.setPixelSize(132)
    p.setFont(f)
    p.setPen(QColor("#0f2a33"))
    p.drawText(QRectF(320, 40, 780, 160), Qt.AlignLeft | Qt.AlignVCenter, "KALEMRA")
    f.setPixelSize(44)
    p.setFont(f)
    p.setPen(QColor("#0d9488"))
    p.drawText(QRectF(326, 196, 780, 70), Qt.AlignLeft | Qt.AlignVCenter, "ERP · Kurumsal Kaynak Planlama")
    p.end()
    return img


if __name__ == "__main__":
    app = QApplication(sys.argv)
    svg = QSvgRenderer(str(KOK / "logo" / "kalemra_logo.svg"))
    assert svg.isValid(), "logo okunamadı"
    assert ciz(svg, 256).save(str(KOK / "kalemra" / "kalemra.png"))
    ico_yaz(svg, KOK / "kalemra" / "kalemra.ico")
    assert QImage(str(KOK / "kalemra" / "kalemra.ico")).width() > 0
    assert yazili_logo(svg).save(str(KOK / "logo" / "kalemra_logo.png"))
    print("ikon yazıldı")
