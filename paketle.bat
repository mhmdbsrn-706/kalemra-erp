@echo off
rem KALEMRA ERP kurulum paketini derler: dist\KALEMRA (Python gerekmez). Gerekli: pip install pyinstaller
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --windowed --name KALEMRA --icon kalemra\kalemra.ico ^
  --add-data "kalemra\schema.sql;kalemra" --add-data "kalemra\kalemra.ico;kalemra" --add-data "kalemra\migrations;kalemra\migrations" ^
  --exclude-module tests main.py || exit /b 1
copy /y kurulum.bat dist\KALEMRA\ >nul
copy /y README.md dist\KALEMRA\ >nul
mkdir dist\KALEMRA\logo
copy /y logo\kalemra_logo.png dist\KALEMRA\logo\ >nul
copy /y KULLANIM_KILAVUZU.md dist\KALEMRA\ >nul
copy /y SURUM_NOTLARI.md dist\KALEMRA\ >nul
echo.
echo Paket hazir: %~dp0dist\KALEMRA  (klasoru hedef bilgisayara kopyalayip kurulum.bat'i yonetici olarak calistirin)
