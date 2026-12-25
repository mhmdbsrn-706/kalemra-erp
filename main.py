"""KALEMRA ERP giriş noktası: python main.py"""
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from kalemra import db
from kalemra.shell import BaglantiDialog, LoginDialog, MainWindow
from kalemra.ui import STYLE


def baglan():
    """Veritabanını hazırlar; bağlanamazsa bağlantı ayarlarını açar. Kullanıcı vazgeçerse False."""
    while True:
        try:
            db.init()
            return True
        except Exception as e:
            if not BaglantiDialog(mesaj=f"Veritabanına bağlanılamadı ({db.SERVER} / {db.DATABASE}):\n{e}"[:600]).exec():
                return False


def main():
    if "--gece-yedek" in sys.argv:  # kurulu programda Görev Zamanlayıcı: KALEMRA.exe --gece-yedek
        import gece_yedek
        return gece_yedek.main()
    if sys.platform == "win32":  # görev çubuğu pythonw.exe yerine KALEMRA ikonunu göstersin
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KALEMRA.ERP")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(Path(db.__file__).with_name("kalemra.ico"))))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if not baglan():
        return 1
    while sonuc := LoginDialog().exec():
        if sonuc == LoginDialog.AYAR_DEGISTI:
            if not baglan():
                return 1
            continue
        win = MainWindow()
        win.show()
        app.exec()
        if not win.logged_out:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
