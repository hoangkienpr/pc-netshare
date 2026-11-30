@echo off
chcp 65001 >nul
cd /d "%~dp0"

pythonw.exe main_py.py 2>error_py.log
if errorlevel 1 (
  echo Co loi, xem error_py.log
  notepad error_py.log
)
