@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/3] Cai dat dependencies...
python -m pip install -q -r requirements_py.txt
if errorlevel 1 goto :fail

echo [2/3] Dong goi bang PyInstaller...
python -m PyInstaller --noconfirm --onedir --windowed ^
  --name "PC NetShare Python" ^
  --icon "pc_netshare_py\assets\app.ico" ^
  --add-data "pc_netshare_py\assets;pc_netshare_py\assets" ^
  main_py.py
if errorlevel 1 goto :fail

echo [3/3] Copy ra dist...
taskkill /F /IM "PC NetShare Python.exe" >nul 2>&1
ping -n 3 127.0.0.1 >nul
if exist "dist\PC_NetShare_Python" rmdir /S /Q "dist\PC_NetShare_Python"
mkdir "dist\PC_NetShare_Python" >nul
xcopy /E /I /Y "dist\PC NetShare Python\*" "dist\PC_NetShare_Python" >nul
if errorlevel 1 goto :fail

echo HOAN TAT: dist\PC_NetShare_Python\PC NetShare Python.exe
exit /b 0

:fail
echo BUILD PY THAT BAI
exit /b 1
