@echo off
echo FusionAlign installeren voor Autodesk Fusion...
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Rendermaster69/FusionAlign/main/installer/install-windows.ps1 | iex"
echo.
pause
