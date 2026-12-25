@echo off
rem Çift tıklayınca KALEMRA ERP'yi konsol penceresi açmadan başlatır.
cd /d "%~dp0"
start "" pythonw main.py
