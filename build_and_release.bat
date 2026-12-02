@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "TAG=v0.1.0"
set "ASSET=PC.NetShare.Python.Full.exe"
set "REPO_URL=https://github.com/hoangkienpr/pc-netshare.git"
set "RELEASE_URL=https://github.com/hoangkienpr/pc-netshare/releases/tag/%TAG%"

echo [1/6] Kiem tra gh / git remote...
where gh >nul 2>&1
if errorlevel 1 goto :fail
gh auth status >nul 2>&1
if errorlevel 1 goto :fail
git remote get-url origin >nul 2>&1
if errorlevel 1 git remote add origin %REPO_URL%

echo [2/6] Cai dat dependencies...
python -m pip install -q -r requirements_py.txt
if errorlevel 1 goto :fail

echo [3/6] Build full onefile...
taskkill /F /IM "PC NetShare Python.exe" >nul 2>&1
ping -n 3 127.0.0.1 >nul
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "PC NetShare Python" ^
  --icon "pc_netshare_py\assets\app.ico" ^
  --add-data "pc_netshare_py\assets;pc_netshare_py\assets" ^
  main_py.py
if errorlevel 1 goto :fail

echo [4/6] Copy exe ra folder release...
set "SRC=dist\PC NetShare Python.exe"
if not exist "%SRC%" goto :fail

set "DEST_DIR=dist\PC_NetShare_Python_Full"
set "DEST=%DEST_DIR%\PC NetShare Python.exe"
copy /Y "%SRC%" "%DEST%" >nul 2>&1
if not errorlevel 1 goto :copy_ok

echo Folder full dang bi khoa - copy sang folder co timestamp...
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format HHmmss"') do set "TS=%%i"
set "DEST_DIR=dist\PC_NetShare_Python_Full_!TS!"
mkdir "%DEST_DIR%" >nul 2>&1
copy /Y "%SRC%" "%DEST_DIR%\PC NetShare Python.exe" >nul 2>&1
if errorlevel 1 goto :fail

:copy_ok
set "EXE=%DEST_DIR%\PC NetShare Python.exe"
if not exist "%EXE%" goto :fail
echo EXE: %EXE%

echo [5/6] Commit va push source len GitHub...
git add .gitignore *.bat requirements_py.txt main_py.py pc_netshare_py smoke_check.py
git diff --cached --quiet
if errorlevel 1 (
  git commit -m "Update PC NetShare: Windows Tweaks, Settings, QR and update fixes"
  if errorlevel 1 goto :fail
) else (
  echo Khong co thay doi source de commit.
)
for /f "tokens=*" %%b in ('git branch --show-current') do set "BRANCH=%%b"
if "%BRANCH%"=="" set "BRANCH=master"
git push -u origin %BRANCH%
if errorlevel 1 goto :fail

echo [6/6] Upload exe len GitHub Release %TAG%...
echo Dang upload %ASSET% ...
set "UPLOAD_EXE=dist\%ASSET%"
copy /Y "%EXE%" "%UPLOAD_EXE%" >nul 2>&1
if errorlevel 1 goto :fail
gh release delete-asset %TAG% PC.NetShare.Python.exe --yes >nul 2>&1
gh release view %TAG% >nul 2>&1
if errorlevel 1 (
  gh release create %TAG% "%UPLOAD_EXE%" ^
    --title "PC NetShare Python %TAG%" ^
    --notes "Ban build onefile (full) cho Windows."
  if errorlevel 1 goto :fail
) else (
  gh release upload %TAG% "%UPLOAD_EXE%" --clobber
  if errorlevel 1 goto :fail
)
echo Da upload xong. Kiem tra release:
gh release view %TAG%

echo.
echo HOAN TAT:
echo  - Source: %REPO_URL% (branch %BRANCH%)
echo  - Release: %RELEASE_URL%
echo  - Asset: %ASSET%
exit /b 0

:fail
echo.
echo BUILD / RELEASE THAT BAI
exit /b 1
