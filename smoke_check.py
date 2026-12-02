import compileall, sys, subprocess
from pathlib import Path
root = Path(__file__).resolve().parent
print('py_compile...')
ok = compileall.compile_dir(str(root/'pc_netshare_py'), quiet=1)
print('compileall', ok)
# basic imports
mods = [
    'pc_netshare_py.main','pc_netshare_py.ui.main_window','pc_netshare_py.pages.tweaks',
    'pc_netshare_py.pages.settingspage','pc_netshare_py.services.tweaks','pc_netshare_py.services.system'
]
for m in mods:
    try:
        __import__(m)
        print('OK', m)
    except Exception as e:
        print('ERR', m, e)
        ok = False
sys.exit(0 if ok else 1)
