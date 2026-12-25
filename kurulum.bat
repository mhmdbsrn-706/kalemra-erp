@echo off
rem KALEMRA ERP kurulumu: bu klasoru Program Files\KALEMRA ERP'ye kopyalar, masaustu ve Baslat menusu kisayolu olusturur.
rem Kullanim (yonetici olarak):  kurulum.bat          istemci bilgisayar
rem                              kurulum.bat /yedek   SQL Server'in oldugu bilgisayar: gece 02:00 yedek gorevi de kurulur
setlocal
net session >nul 2>&1 || (echo Yonetici olarak calistirin: sag tik ^> Yonetici olarak calistir & pause & exit /b 1)
if not exist "%~dp0KALEMRA.exe" (echo KALEMRA.exe bu klasorde yok; paketle.bat ile derlenen dist\KALEMRA klasorunden calistirin. & pause & exit /b 1)
set "HEDEF=%ProgramFiles%\KALEMRA ERP"
taskkill /im KALEMRA.exe >nul 2>&1
robocopy "%~dp0." "%HEDEF%" /e /purge /njh /njs /ndl /nfl /np >nul
if errorlevel 8 (echo Dosyalar kopyalanamadi. & pause & exit /b 1)
rem ayar ve gece yedegi logu: tum kullanicilar yazabilsin
if not exist "%ProgramData%\KALEMRA" mkdir "%ProgramData%\KALEMRA"
icacls "%ProgramData%\KALEMRA" /grant *S-1-5-32-545:(OI)(CI)M >nul
powershell -NoProfile -Command ^
  "$s=New-Object -ComObject WScript.Shell; foreach($k in @([Environment]::GetFolderPath('CommonDesktopDirectory'), [Environment]::GetFolderPath('CommonPrograms'))){ $l=$s.CreateShortcut((Join-Path $k 'KALEMRA ERP.lnk')); $l.TargetPath='%HEDEF%\KALEMRA.exe'; $l.WorkingDirectory='%HEDEF%'; $l.Save() }"
if /i "%~1"=="/yedek" (
  schtasks /create /f /tn "KALEMRA ERP Gece Yedegi" /tr "\"%HEDEF%\KALEMRA.exe\" --gece-yedek" /sc daily /st 02:00 >nul ^
    && echo Gece yedegi gorevi kuruldu: her gun 02:00, bu kullanicinin oturumu acikken.
)
echo.
echo KALEMRA ERP kuruldu: %HEDEF%
echo Ilk acilista baglanti kurulamazsa Baglanti Ayarlari penceresi acilir (sunucu, veritabani, kimlik dogrulama).
pause
