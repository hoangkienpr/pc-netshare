@echo off
set PCNS_NO_PAUSE=1
cd /d "C:\Users\HKPC\Documents\pc_netshare"
call build_exe.bat > "C:\Users\HKPC\Documents\pc_netshare\build_admin.log" 2>&1
echo BUILD_DONE_%ERRORLEVEL% > "C:\Users\HKPC\Documents\pc_netshare\build_admin.done"
