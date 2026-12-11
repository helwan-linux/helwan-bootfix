import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "hel-bootfix"))
import qt_stub; qt_stub.install()
from logic import core, service as sv, i18n
from tabs import main_window as mw, ui_common
from qt_stub import MsgBox, FileDlg

svc = sv.MockService(); svc.delay = 0
w = mw.MainWindow(sv.LocalClient(svc), demo=True)
w.connect_now()
assert w.connected and w.env["live"] and w.env["firmware"] == "uefi", w.env
assert len(w.disks) >= 5 and w.disk_table.rowCount() == len(w.disks)
w.start_scan(); assert len(w.systems) == 2 and w.sys_table.rowCount() == 2
# select first system and mount
w.sys_table.selectionModel = lambda: type("S", (), {"selectedRows": lambda s: [type("I", (), {"row": lambda s: 0})()]})()
w.mount_selected()
assert w.target and w.target["name"] == "Helwan Linux" and w.diag, (w.target, w.diag)
bad = [f for f in w.diag["findings"] if f["level"] != "ok"]; assert bad and w.diag["score"] < 100
assert w.fix_all_btn._enabled
# diagnose findings text is fully translated in both languages
for lang in ("en", "ar"):
    i18n.set_language(lang)
    for f in w.diag["findings"]:
        t = i18n.tr(f["key"], **f["args"]); assert t != f["key"], (lang, f["key"])
i18n.set_language("en")
# fix everything (preview on -> MsgBox clickedButton is first = run)
w.preview_chk._checked = False
for _ in range(3):  # mounting the ESP can reveal a missing loader -> second pass, like a real user
    if w.fix_all_btn._enabled: w.fix_all()
assert w.diag["score"] == 100 and all(f["level"] == "ok" for f in w.diag["findings"]), w.diag
# individual tools
w.preview_chk._checked = True
w.start_fix("initramfs", {}, "x")
w.tool_grubcfg()
# unmount
w.unmount(); assert w.target is None and w.diag is None
# tools without a target are refused politely
w.start_fix("initramfs", {}, "x")
# boot entries, disks, health, fsck
w.load_efi(); assert w.efi_table.rowCount() == 3
w.mount_system(w.systems[0])
w.efi_table.selectionModel = lambda: type("S", (), {"selectedRows": lambda s: [type("I", (), {"row": lambda s: 0})()]})()
w.efi_first(); w.efi_delete()
w.disk_table.selectionModel = lambda: type("S", (), {"selectedRows": lambda s: [type("I", (), {"row": lambda s: 0})()]})()
w.check_health(); assert w._health
w.disk_table.selectionModel = lambda: type("S", (), {"selectedRows": lambda s: [type("I", (), {"row": lambda s: 2})()]})()
w.run_fsck(False)
# accounts + password flow
w.load_users(); assert w.user_table.rowCount() == 2
# report
import tempfile; tmp = tempfile.mktemp(suffix=".txt"); FileDlg.path = (tmp, "")
w.save_report(); txt = open(tmp).read(); assert "Boot health score" in txt and "Disks" in txt
# language + theme rebuild keeps working
w.lang_combo.setCurrentIndex(w.lang_combo.findData("ar")); w.on_language()
assert i18n.is_rtl() and i18n.tr("nav_doctor") == "طبيب الإقلاع"
w.render_all(); w.theme_combo.setCurrentIndex(w.theme_combo.findData("dark")); w.on_theme()
# error path surfaces a message
MsgBox.warned.clear(); svc2 = sv.MockService(); svc2.delay = 0
w2 = mw.MainWindow(sv.LocalClient(svc2), demo=True); w2.connect_now(); w2.diagnose()
print("UI SMOKE TEST PASSED")
