@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/3] Cai dat dependencies...
python -m pip install -q -r requirements_py.txt
if errorlevel 1 goto :fail

echo [2/3] Dong goi 1 FILE (onefile) de mang sang may khac...
taskkill /F /IM "PC NetShare Python.exe" >nul 2>&1
ping -n 3 127.0.0.1 >nul
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "PC NetShare Python" ^
  --icon "pc_netshare_py\assets\app.ico" ^
  --add-data "pc_netshare_py\assets;pc_netshare_py\assets" ^
  main_py.py
if errorlevel 1 goto :fail

echo [3/3] Copy ra dist\PC_NetShare_Python_Full...
if exist "dist\PC_NetShare_Python_Full" rmdir /S /Q "dist\PC_NetShare_Python_Full"
mkdir "dist\PC_NetShare_Python_Full" >nul
copy /Y "dist\PC NetShare Python.exe" "dist\PC_NetShare_Python_Full\PC NetShare Python.exe" >nul
if errorlevel 1 goto :fail
if not exist "dist\PC_NetShare_Python_Full\PC NetShare Python.exe" goto :fail

echo HOAN TAT: dist\PC_NetShare_Python_Full\PC NetShare Python.exe
exit /b 0

:fail
echo BUILD FULL THAT BAI
exit /b 1
