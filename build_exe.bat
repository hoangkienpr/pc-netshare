@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

title PC NetShare - Build EXE

echo ============================================================
echo            PC NetShare - DONG GOI THANH EXE
echo ============================================================
echo.

REM Dat BUILD_WINDOWS_DESKTOP=1 neu muon build them app Flutter Windows.
set "BUILD_WINDOWS_DESKTOP=1"

where dart >nul 2>nul
if errorlevel 1 (
  echo [LOI] Khong tim thay "dart" trong PATH.
  echo       Cai Dart/Flutter roi chay lai script nay.
  goto :fail
)

where flutter >nul 2>nul
if errorlevel 1 (
  echo [LOI] Khong tim thay "flutter" trong PATH.
  goto :fail
)

echo [1/5] Dung tien trinh pc_netshare.exe dang chay (neu co)...
taskkill /IM pc_netshare.exe /F >nul 2>nul

echo [2/5] Build giao dien web (Flutter release)...
call flutter build web --release
if errorlevel 1 (
  echo [LOI] Build Flutter web that bai.
  goto :fail
)

echo [3/5] Cap nhat thu muc web_assets...
robocopy "build\web" "web_assets" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  echo [LOI] Khong the dong bo web_assets.
  goto :fail
)

echo [4/5] Compile pc_netshare.exe...
call dart compile exe bin/main.dart -o pc_netshare.exe
if errorlevel 1 (
  echo [LOI] Compile EXE that bai.
  goto :fail
)

echo [5/5] Dong goi vao dist\PC_NetShare...
set "DIST=%~dp0dist\PC_NetShare"
if exist "%DIST%" rmdir /S /Q "%DIST%"
mkdir "%DIST%\web_assets" >nul 2>nul

copy /Y "pc_netshare.exe" "%DIST%\" >nul
xcopy /E /I /Y "web_assets" "%DIST%\web_assets" >nul
copy /Y "app_window.ps1" "%DIST%\" >nul
copy /Y "README.md" "%DIST%\" >nul

echo       Tim ffmpeg de tao thumbnail...
set "FFMPEG="
if exist "%USERPROFILE%\Documents\ai-media-studio\node_modules\ffmpeg-static\ffmpeg.exe" set "FFMPEG=%USERPROFILE%\Documents\ai-media-studio\node_modules\ffmpeg-static\ffmpeg.exe"
if exist "%USERPROFILE%\Documents\AImesiaStudio\node_modules\ffmpeg-static\ffmpeg.exe" set "FFMPEG=%USERPROFILE%\Documents\AImesiaStudio\node_modules\ffmpeg-static\ffmpeg.exe"
if defined FFMPEG (
  mkdir "%DIST%\tools" >nul 2>nul
  copy /Y "%FFMPEG%" "%DIST%\tools\ffmpeg.exe" >nul
  echo            Da them ffmpeg vao goi - thumbnail anh/video/album cover.
) else (
  echo            Khong co ffmpeg: anh va album cover ID3 van hoat dong.
)

echo       Tao file ZIP...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path '%DIST%\*' -DestinationPath '%~dp0dist\PC_NetShare.zip' -Force" >nul 2>nul
if errorlevel 1 (
  echo [CANH BAO] Khong tao duoc ZIP, nhung thu muc dist\PC_NetShare van san sang.
)

if "%BUILD_WINDOWS_DESKTOP%"=="1" (
  echo.
  echo [TUY CHON] Build Flutter Windows desktop...
  call flutter build windows --release
  if errorlevel 1 (
    echo [CANH BAO] Build Windows desktop that bai, bo qua.
  ) else (
    if exist "%~dp0dist\PC_NetShare_Desktop" rmdir /S /Q "%~dp0dist\PC_NetShare_Desktop" >nul
    xcopy /E /I /Y "build\windows\x64\runner\Release" "%~dp0dist\PC_NetShare_Desktop" >nul
    REM Backend chay kem app desktop: tu khoi dong khi mo app.
    copy /Y "%~dp0pc_netshare.exe" "%~dp0dist\PC_NetShare_Desktop\pc_netshare_backend.exe" >nul
    copy /Y "%~dp0app_window.ps1" "%~dp0dist\PC_NetShare_Desktop\" >nul
    copy /Y "%~dp0README.md" "%~dp0dist\PC_NetShare_Desktop\" >nul
    xcopy /E /I /Y "%~dp0web_assets" "%~dp0dist\PC_NetShare_Desktop\web_assets" >nul
    if exist "%~dp0dist\PC_NetShare_Desktop\pc_netshare.exe" ren "%~dp0dist\PC_NetShare_Desktop\pc_netshare.exe" "PC NetShare.exe" >nul
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path '%~dp0dist\PC_NetShare_Desktop\*' -DestinationPath '%~dp0dist\PC_NetShare_Desktop.zip' -Force" >nul 2>nul
    echo            Da co: dist\PC_NetShare_Desktop (va file ZIP)
  )
)

echo.
echo ============================================================
echo   HOAN TAT!
echo   EXE     : %DIST%\pc_netshare.exe
echo   ZIP     : %~dp0dist\PC_NetShare.zip
echo   Cach dung: chay pc_netshare.exe - backend se mo Portal tren trinh duyet.
echo   Go localhost:8080 de xem Dashboard, hoac IP LAN:8080 tren dien thoai.
echo ============================================================
echo.
if not "%PCNS_NO_PAUSE%"=="1" pause
exit /b 0

:fail
echo.
echo [DUNG] Build that bai. Kiem tra lai cac buoc tren.
echo.
if not "%PCNS_NO_PAUSE%"=="1" pause
exit /b 1
