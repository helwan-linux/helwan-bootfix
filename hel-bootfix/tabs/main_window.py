"""Main window of Helwan BootFix: Rescue Center, Systems, Doctor, Repair, Boot entries, Disks, Accounts, Log."""
import os
import shutil
import subprocess
from datetime import datetime

from PyQt5.QtCore import Qt, QTimer, QSettings
from PyQt5.QtGui import QIcon, QFont, QGuiApplication
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel, QFrame, QListWidget,
    QListWidgetItem, QStackedWidget, QLineEdit, QComboBox, QDialog, QFormLayout, QGroupBox,
    QMessageBox, QFileDialog, QCheckBox, QPlainTextEdit, QScrollArea, QApplication, QInputDialog,
)

from logic import core
from logic.i18n import tr, set_language, LANGUAGES, is_rtl
from tabs.ui_common import (Api, ScoreRing, TaskDialog, build_qss, LIGHT, DARK, error_text, label, make_card,
                            make_table, selected_row, set_prop, table_item)

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAV = [("🏠", "nav_home"), ("💽", "nav_systems"), ("🩺", "nav_doctor"), ("🛠️", "nav_repair"),
       ("🚀", "nav_boot"), ("🗂️", "nav_disks"), ("👤", "nav_accounts"), ("📜", "nav_log"), ("⚙️", "nav_settings")]
PAGE = {k: i for i, (_, k) in enumerate(NAV)}


# ----------------------------------------------------------------------------
# Dialogs
# ----------------------------------------------------------------------------
class GrubDialog(QDialog):
    def __init__(self, parent, firmware, disks, default_disk, family_id):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_grub"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addWidget(label(tr("dlg_grub"), "h2"))
        lay.addWidget(label(tr("grub_help"), "muted", wrap=True))
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem(tr("mode_uefi"), "uefi")
        self.mode.addItem(tr("mode_bios"), "bios")
        self.mode.setCurrentIndex(0 if firmware == "uefi" else 1)
        form.addRow(tr("f_mode"), self.mode)
        self.bid = QLineEdit((family_id or "Helwan").capitalize() if family_id else "Helwan")
        form.addRow(tr("f_bootid"), self.bid)
        self.disk = QComboBox()
        for d in disks:
            if d["type"] == "disk":
                self.disk.addItem(f"{d['path']}  ·  {d['model'] or '?'}  ·  {core.human_size(d['size'])}", d["path"])
        idx = self.disk.findData(default_disk)
        self.disk.setCurrentIndex(max(0, idx))
        form.addRow(tr("f_disk"), self.disk)
        lay.addLayout(form)
        self.removable = QCheckBox(tr("opt_removable"))
        self.osprober = QCheckBox(tr("opt_osprober"))
        self.osprober.setChecked(True)
        lay.addWidget(self.removable)
        lay.addWidget(self.osprober)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.clicked.connect(self.reject)
        go = QPushButton(tr("btn_continue"))
        go.setObjectName("primary")
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addLayout(row)

    def opts(self):
        return {"mode": self.mode.currentData(), "bootloader_id": self.bid.text(), "removable": self.removable.isChecked(),
                "osprober": self.osprober.isChecked(), "disk": self.disk.currentData()}


class KernelDialog(QDialog):
    def __init__(self, parent, installed):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_kernel"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(tr("dlg_kernel"), "h2"))
        lay.addWidget(label(tr("kernel_help"), "muted", wrap=True))
        self.boxes = {}
        for pkg in core.KERNEL_PKGS:
            cb = QCheckBox(pkg)
            cb.setChecked(pkg in installed or (not installed and pkg == "linux"))
            self.boxes[pkg] = cb
            lay.addWidget(cb)
        self.headers = QCheckBox(tr("opt_headers"))
        lay.addWidget(self.headers)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.clicked.connect(self.reject)
        go = QPushButton(tr("btn_continue"))
        go.setObjectName("primary")
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addLayout(row)

    def opts(self):
        return {"packages": [p for p, cb in self.boxes.items() if cb.isChecked()], "headers": self.headers.isChecked()}


class PasswordDialog(QDialog):
    def __init__(self, parent, users, preselect=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_password"))
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(tr("dlg_password"), "h2"))
        form = QFormLayout()
        self.user = QComboBox()
        for u in users:
            self.user.addItem(u["name"], u["name"])
        if preselect:
            self.user.setCurrentIndex(max(0, self.user.findData(preselect)))
        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        form.addRow(tr("f_user"), self.user)
        form.addRow(tr("f_new_password"), self.pw1)
        form.addRow(tr("f_repeat_password"), self.pw2)
        lay.addLayout(form)
        self.err = label("", None, wrap=True)
        lay.addWidget(self.err)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.clicked.connect(self.reject)
        self.go = QPushButton(tr("btn_set_password"))
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._check)
        row.addWidget(cancel)
        row.addWidget(self.go)
        lay.addLayout(row)

    def _check(self):
        if not self.pw1.text():
            self.err.setText("⚠ " + tr("err_password"))
        elif self.pw1.text() != self.pw2.text():
            self.err.setText("⚠ " + tr("err_pw_mismatch"))
        else:
            self.accept()

    def values(self):
        return {"user": self.user.currentData(), "password": self.pw1.text(), "unlock": True}


class UnlockDialog(QDialog):
    def __init__(self, parent, luks_devices):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_unlock"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(tr("dlg_unlock"), "h2"))
        lay.addWidget(label(tr("unlock_help"), "muted", wrap=True))
        form = QFormLayout()
        self.dev = QComboBox()
        for d in luks_devices:
            self.dev.addItem(f"{d['path']}  ·  {core.human_size(d['size'])}", d["path"])
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        form.addRow(tr("f_device"), self.dev)
        form.addRow(tr("f_passphrase"), self.pw)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.clicked.connect(self.reject)
        go = QPushButton(tr("btn_unlock"))
        go.setObjectName("primary")
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addLayout(row)


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------
class MainWindow(QWidget):
    def __init__(self, client, demo=False):
        super().__init__()
        self.setObjectName("root")
        self.settings = QSettings("Helwan", "BootFix")
        self.demo = demo
        self.client = client
        self.api = Api(client)
        self.connected = False
        self.env, self.disks, self.systems = {}, [], []
        self.target = None
        self.diag = None
        self.users, self.efi = [], None
        self._health = {}
        self.log_lines = []
        set_language(self.settings.value("lang", "en"))
        self.setWindowTitle("Helwan BootFix — " + tr("app_subtitle"))
        self.resize(1180, 760)
        icon = os.path.join(APP_DIR, "assets", "icon.png")
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(lambda: self.toast_lbl.hide())
        self.build_ui()
        QTimer.singleShot(150, self.connect_now)

    # ------------------------------------------------------------ theme / build
    def is_dark(self):
        mode = self.settings.value("theme", "auto")
        if mode in ("dark", "light"):
            return mode == "dark"
        return QApplication.palette().window().color().lightness() < 128

    def pal(self):
        return DARK if self.is_dark() else LIGHT

    def build_ui(self):
        old = self.layout()
        if old is not None:
            QWidget().setLayout(old)
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.root_stack = QStackedWidget()
        root.addWidget(self.root_stack)
        self.root_stack.addWidget(self.build_connect_page())
        self.root_stack.addWidget(self.build_main())
        self.setStyleSheet(build_qss(self.pal()))
        if self.connected:
            self.root_stack.setCurrentIndex(1)
            self.render_all()

    def build_connect_page(self):
        page = QWidget()
        page.setObjectName("content")
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        emoji = label("🛟")
        emoji.setStyleSheet("font-size: 84px;")
        emoji.setAlignment(Qt.AlignCenter)
        title = label("Helwan BootFix", "h1")
        title.setAlignment(Qt.AlignCenter)
        self.connect_msg = label(tr("connect_msg"), "muted", wrap=True)
        self.connect_msg.setAlignment(Qt.AlignCenter)
        self.connect_msg.setMaximumWidth(480)
        self.connect_btn = QPushButton(tr("btn_unlock_app"))
        self.connect_btn.setObjectName("primary")
        self.connect_btn.setMinimumWidth(240)
        self.connect_btn.clicked.connect(self.connect_now)
        lay.addWidget(emoji)
        lay.addWidget(title)
        lay.addWidget(self.connect_msg, 0, Qt.AlignCenter)
        lay.addSpacing(14)
        lay.addWidget(self.connect_btn, 0, Qt.AlignCenter)
        return page

    def build_main(self):
        page = QWidget()
        page.setObjectName("content")
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(224)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.addWidget(label("🛟 BootFix", "logo"))
        sl.addSpacing(8)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFocusPolicy(Qt.NoFocus)
        for icon, key in NAV:
            QListWidgetItem(f"{icon}   {tr(key)}", self.nav)
        sl.addWidget(self.nav, 1)
        ver = label(f"v{core.VERSION}" + ("  •  DEMO" if self.demo else ""), "version")
        ver.setAlignment(Qt.AlignCenter)
        sl.addWidget(ver)
        h.addWidget(side)

        right = QVBoxLayout()
        right.setContentsMargins(22, 16, 22, 14)
        right.setSpacing(10)
        chips = QHBoxLayout()
        self.chip_env = label("…", "chip")
        self.chip_fw = label("…", "chip")
        self.chip_net = label("…", "chip")
        self.chip_target = label(tr("chip_no_target"), "chip")
        for c in (self.chip_env, self.chip_fw, self.chip_net):
            chips.addWidget(c)
        chips.addStretch()
        chips.addWidget(self.chip_target)
        self.unmount_btn = QPushButton(tr("btn_unmount"))
        self.unmount_btn.setEnabled(False)
        self.unmount_btn.clicked.connect(self.unmount)
        chips.addWidget(self.unmount_btn)
        right.addLayout(chips)
        self.stack = QStackedWidget()
        for build in (self.page_home, self.page_systems, self.page_doctor, self.page_repair, self.page_boot,
                      self.page_disks, self.page_accounts, self.page_log, self.page_settings):
            self.stack.addWidget(build())
        right.addWidget(self.stack, 1)
        self.toast_lbl = label("", "toast", wrap=True)
        self.toast_lbl.hide()
        right.addWidget(self.toast_lbl)
        h.addLayout(right, 1)
        self.nav.currentRowChanged.connect(self.on_nav)
        self.nav.setCurrentRow(0)
        return page

    def on_nav(self, row):
        self.stack.setCurrentIndex(row)
        if not self.connected:
            return
        if row == PAGE["nav_boot"]:
            self.load_efi()
        elif row == PAGE["nav_disks"]:
            self.load_disks()
        elif row == PAGE["nav_accounts"] and self.target:
            self.load_users()

    def go(self, key):
        self.nav.setCurrentRow(PAGE[key])

    # ----------------------------------------------------------------- pages
    def scroll_page(self, title, subtitle=None):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(14)
        lay.addWidget(label(title, "h1"))
        if subtitle:
            lay.addWidget(label(subtitle, "muted", wrap=True))
        scroll.setWidget(body)
        return scroll, lay

    def simple_page(self, title, subtitle=None):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(label(title, "h1"))
        if subtitle:
            lay.addWidget(label(subtitle, "muted", wrap=True))
        return page, lay

    def step_card(self, number, title, text, button_text, handler, primary=False):
        c = make_card()
        cl = QHBoxLayout(c)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(14)
        n = label(str(number), "step")
        n.setAlignment(Qt.AlignCenter)
        cl.addWidget(n, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.addWidget(label(title, "h2"))
        col.addWidget(label(text, "muted", wrap=True))
        cl.addLayout(col, 1)
        b = QPushButton(button_text)
        if primary:
            b.setObjectName("primary")
        b.clicked.connect(handler)
        cl.addWidget(b, 0, Qt.AlignVCenter)
        return c, b

    # --- home
    def page_home(self):
        scroll, lay = self.scroll_page(tr("home_title"), tr("home_sub"))
        self.home_banner = label("", None, wrap=True)
        lay.addWidget(self.home_banner)
        c1, self.home_btn1 = self.step_card(1, tr("step1_title"), tr("step1_text"), "🔍  " + tr("btn_scan"),
                                            self.start_scan, primary=True)
        c2, _ = self.step_card(2, tr("step2_title"), tr("step2_text"), "🩺  " + tr("btn_diagnose"),
                               lambda: self.go("nav_doctor"))
        c3, _ = self.step_card(3, tr("step3_title"), tr("step3_text"), "🛠️  " + tr("btn_repair_now"),
                               lambda: self.go("nav_repair"))
        for c in (c1, c2, c3):
            lay.addWidget(c)
        quick = QGroupBox(tr("grp_quick"))
        ql = QHBoxLayout(quick)
        b1 = QPushButton("⚡  " + tr("btn_auto_rescue"))
        b1.setObjectName("primary")
        b1.clicked.connect(self.auto_rescue)
        b2 = QPushButton("💻  " + tr("btn_use_running"))
        b2.clicked.connect(self.use_current)
        b3 = QPushButton("📄  " + tr("btn_report"))
        b3.clicked.connect(self.save_report)
        for b in (b1, b2, b3):
            ql.addWidget(b)
        lay.addWidget(quick)
        self.tools_lbl = label("", "muted", wrap=True)
        lay.addWidget(self.tools_lbl)
        lay.addStretch()
        return scroll

    # --- systems
    def page_systems(self):
        page, lay = self.simple_page(tr("nav_systems"), tr("systems_help"))
        bar = QHBoxLayout()
        self.scan_btn = QPushButton("🔍  " + tr("btn_scan"))
        self.scan_btn.setObjectName("primary")
        self.scan_btn.clicked.connect(self.start_scan)
        self.unlock_btn = QPushButton("🔓  " + tr("btn_unlock_disk"))
        self.unlock_btn.clicked.connect(self.unlock_disk)
        self.use_btn = QPushButton("✅  " + tr("btn_mount_use"))
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self.mount_selected)
        cur = QPushButton("💻  " + tr("btn_use_running"))
        cur.clicked.connect(self.use_current)
        for b in (self.scan_btn, self.unlock_btn, self.use_btn, cur):
            bar.addWidget(b)
        bar.addStretch()
        lay.addLayout(bar)
        self.sys_table = make_table([tr("col_system"), tr("col_device"), tr("col_fs"), tr("col_size"),
                                     tr("col_kernels"), tr("col_label")], 0)
        self.sys_table.itemSelectionChanged.connect(
            lambda: self.use_btn.setEnabled(selected_row(self.sys_table) is not None))
        lay.addWidget(self.sys_table, 1)
        self.sys_empty = label(tr("systems_empty"), "muted", wrap=True)
        self.sys_empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.sys_empty)
        return page

    # --- doctor
    def page_doctor(self):
        scroll, lay = self.scroll_page(tr("nav_doctor"), tr("doctor_help"))
        hero = make_card()
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(24, 18, 24, 18)
        hl.setSpacing(22)
        self.ring = ScoreRing()
        hl.addWidget(self.ring)
        col = QVBoxLayout()
        self.doc_title = label(tr("doctor_none"), "big")
        self.doc_sub = label("", "muted", wrap=True)
        col.addStretch()
        col.addWidget(self.doc_title)
        col.addWidget(self.doc_sub)
        row = QHBoxLayout()
        self.fix_all_btn = QPushButton("⚡  " + tr("btn_fix_all"))
        self.fix_all_btn.setObjectName("primary")
        self.fix_all_btn.setEnabled(False)
        self.fix_all_btn.clicked.connect(self.fix_all)
        self.rediag_btn = QPushButton("⟳  " + tr("btn_rediagnose"))
        self.rediag_btn.clicked.connect(self.diagnose)
        row.addWidget(self.fix_all_btn)
        row.addWidget(self.rediag_btn)
        row.addStretch()
        col.addLayout(row)
        col.addStretch()
        hl.addLayout(col, 1)
        lay.addWidget(hero)
        box = QGroupBox(tr("grp_findings"))
        self.findings_lay = QVBoxLayout(box)
        self.findings_lay.setSpacing(8)
        lay.addWidget(box)
        lay.addStretch()
        return scroll

    # --- repair tools
    def page_repair(self):
        scroll, lay = self.scroll_page(tr("nav_repair"), tr("repair_help"))
        self.preview_chk = QCheckBox(tr("opt_preview"))
        self.preview_chk.setChecked(True)
        lay.addWidget(self.preview_chk)
        grid = QGridLayout()
        grid.setSpacing(14)
        tools = [("🥾", "tool_grub", "tool_grub_text", lambda: self.tool_grub()),
                 ("🧱", "tool_initramfs", "tool_initramfs_text", lambda: self.start_fix("initramfs", {}, tr("tool_initramfs"))),
                 ("📋", "tool_grubcfg", "tool_grubcfg_text", lambda: self.tool_grubcfg()),
                 ("🐧", "tool_kernel", "tool_kernel_text", lambda: self.tool_kernel()),
                 ("📦", "tool_pacman", "tool_pacman_text", lambda: self.start_fix("pacman", {}, tr("tool_pacman"))),
                 ("🗒️", "tool_fstab", "tool_fstab_text", lambda: self.tool_fstab()),
                 ("🔌", "tool_esp", "tool_esp_text", lambda: self.start_fix("mount_esp", {}, tr("tool_esp"))),
                 ("⌨️", "tool_terminal", "tool_terminal_text", lambda: self.open_terminal())]
        self.tool_buttons = []
        for i, (emoji, tkey, dkey, fn) in enumerate(tools):
            c = make_card("toolcard")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(18, 16, 18, 16)
            cl.setSpacing(6)
            cl.addWidget(label(emoji, "emoji"))
            cl.addWidget(label(tr(tkey), "h2"))
            cl.addWidget(label(tr(dkey), "muted", wrap=True), 1)
            b = QPushButton(tr("btn_run"))
            b.clicked.connect(fn)
            cl.addWidget(b)
            self.tool_buttons.append(b)
            grid.addWidget(c, i // 2, i % 2)
        lay.addLayout(grid)
        lay.addStretch()
        return scroll

    # --- boot entries
    def page_boot(self):
        page, lay = self.simple_page(tr("nav_boot"), tr("boot_help"))
        bar = QHBoxLayout()
        self.efi_first_btn = QPushButton("⬆  " + tr("btn_move_first"))
        self.efi_del_btn = QPushButton("🗑  " + tr("btn_delete"))
        self.efi_del_btn.setObjectName("danger")
        self.efi_first_btn.setEnabled(False)
        self.efi_del_btn.setEnabled(False)
        self.efi_first_btn.clicked.connect(self.efi_first)
        self.efi_del_btn.clicked.connect(self.efi_delete)
        ref = QPushButton("⟳  " + tr("btn_refresh"))
        ref.clicked.connect(self.load_efi)
        for b in (self.efi_first_btn, self.efi_del_btn):
            bar.addWidget(b)
        bar.addStretch()
        bar.addWidget(ref)
        lay.addLayout(bar)
        self.efi_table = make_table([tr("col_order"), tr("col_num"), tr("col_name"), tr("col_active"), tr("col_path")], 4)
        self.efi_table.itemSelectionChanged.connect(self._efi_sel)
        lay.addWidget(self.efi_table, 1)
        self.efi_msg = label("", "muted", wrap=True)
        lay.addWidget(self.efi_msg)
        return page

    def _efi_sel(self):
        on = selected_row(self.efi_table) is not None
        self.efi_first_btn.setEnabled(on)
        self.efi_del_btn.setEnabled(on)

    # --- disks
    def page_disks(self):
        page, lay = self.simple_page(tr("nav_disks"), tr("disks_help"))
        bar = QHBoxLayout()
        self.smart_btn = QPushButton("❤️  " + tr("btn_health"))
        self.chk_btn = QPushButton("🔎  " + tr("btn_fsck_check"))
        self.rep_btn = QPushButton("🧰  " + tr("btn_fsck_repair"))
        self.rep_btn.setObjectName("danger")
        for b in (self.smart_btn, self.chk_btn, self.rep_btn):
            b.setEnabled(False)
            bar.addWidget(b)
        self.smart_btn.clicked.connect(self.check_health)
        self.chk_btn.clicked.connect(lambda: self.run_fsck(False))
        self.rep_btn.clicked.connect(lambda: self.run_fsck(True))
        bar.addStretch()
        ref = QPushButton("⟳  " + tr("btn_refresh"))
        ref.clicked.connect(self.load_disks)
        bar.addWidget(ref)
        lay.addLayout(bar)
        self.disk_table = make_table([tr("col_device"), tr("col_type"), tr("col_size"), tr("col_fs"),
                                      tr("col_label"), tr("col_mounted"), tr("col_health")], 0)
        self.disk_table.itemSelectionChanged.connect(self._disk_sel)
        lay.addWidget(self.disk_table, 1)
        return page

    def _disk_sel(self):
        r = selected_row(self.disk_table)
        d = self.disk_table.item(r, 0).data(Qt.UserRole) if r is not None else None
        self.smart_btn.setEnabled(bool(d and d["type"] == "disk"))
        ok = bool(d and d["fstype"] and d["type"] != "disk")
        self.chk_btn.setEnabled(ok)
        self.rep_btn.setEnabled(ok)

    # --- accounts
    def page_accounts(self):
        page, lay = self.simple_page(tr("nav_accounts"), tr("accounts_help"))
        bar = QHBoxLayout()
        self.pw_btn = QPushButton("🔑  " + tr("btn_reset_password"))
        self.pw_btn.setObjectName("primary")
        self.pw_btn.setEnabled(False)
        self.pw_btn.clicked.connect(self.reset_password)
        bar.addWidget(self.pw_btn)
        bar.addStretch()
        lay.addLayout(bar)
        self.user_table = make_table([tr("col_user"), tr("col_uid"), tr("col_home"), tr("col_shell")], 2)
        self.user_table.itemSelectionChanged.connect(
            lambda: self.pw_btn.setEnabled(self.target is not None))
        lay.addWidget(self.user_table, 1)
        self.users_empty = label(tr("need_target"), "muted", wrap=True)
        self.users_empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.users_empty)
        return page

    # --- log
    def page_log(self):
        page, lay = self.simple_page(tr("nav_log"), tr("log_help"))
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("terminal")
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("monospace", 10))
        self.log_view.setPlainText("\n".join(self.log_lines))
        lay.addWidget(self.log_view, 1)
        bar = QHBoxLayout()
        bar.addStretch()
        clr = QPushButton(tr("btn_clear"))
        clr.clicked.connect(self.clear_log)
        sv = QPushButton("💾  " + tr("btn_report"))
        sv.clicked.connect(self.save_report)
        bar.addWidget(clr)
        bar.addWidget(sv)
        lay.addLayout(bar)
        return page

    # --- settings
    def page_settings(self):
        scroll, lay = self.scroll_page(tr("nav_settings"))
        look = QGroupBox(tr("grp_appearance"))
        lf = QFormLayout(look)
        lf.setSpacing(10)
        self.lang_combo = QComboBox()
        for code, name in LANGUAGES.items():
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.settings.value("lang", "en"))))
        self.lang_combo.activated.connect(self.on_language)
        lf.addRow(tr("f_language"), self.lang_combo)
        self.theme_combo = QComboBox()
        for k in ("auto", "light", "dark"):
            self.theme_combo.addItem(tr("theme_" + k), k)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.settings.value("theme", "auto"))))
        self.theme_combo.activated.connect(self.on_theme)
        lf.addRow(tr("f_theme"), self.theme_combo)
        lay.addWidget(look)
        about = QGroupBox(tr("grp_about"))
        al = QVBoxLayout(about)
        al.addWidget(label(f"<b>Helwan BootFix</b> v{core.VERSION} — {tr('app_subtitle')}<br>{tr('about_text')}"
                           f"<br><br>© Helwan Linux — GPL-3.0", None, wrap=True))
        lay.addWidget(about)
        lay.addStretch()
        return scroll

    # ------------------------------------------------------------- plumbing
    def toast(self, text, kind="ok"):
        set_prop(self.toast_lbl, "kind", kind)
        self.toast_lbl.setText(text)
        self.toast_lbl.show()
        self.toast_timer.start(6000 if kind == "err" else 3500)

    def log(self, text):
        line = f"[{datetime.now():%H:%M:%S}] {text}"
        self.log_lines.append(line)
        self.log_lines = self.log_lines[-3000:]
        try:
            self.log_view.appendPlainText(line)
        except RuntimeError:
            pass

    def clear_log(self):
        self.log_lines = []
        self.log_view.clear()

    def confirm(self, title, text, danger=False):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
        box.setWindowTitle(title)
        box.setText(text)
        yes = box.addButton(tr("btn_yes"), QMessageBox.AcceptRole)
        box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(box.buttons()[-1])
        box.exec_()
        return box.clickedButton() is yes

    def call(self, op, cb, busy=True, **params):
        if busy:
            QApplication.setOverrideCursor(Qt.BusyCursor)

        def done(res):
            if busy:
                QApplication.restoreOverrideCursor()
            if not res.get("ok"):
                self.log(f"✖ {op}: {res.get('error', '')}")
            cb(res)
        self.api.call(op, done, **params)

    def fail(self, res):
        msg = error_text(res)
        self.toast(msg.split("\n")[0], "err")
        QMessageBox.warning(self, tr("err_title"), msg)

    # ------------------------------------------------------------ connection
    def connect_now(self):
        if self.connected:
            return
        self.connect_btn.setEnabled(False)
        self.connect_msg.setText(tr("connect_wait"))

        def done(res):
            self.connect_btn.setEnabled(True)
            if res.get("ok"):
                self.connected = True
                self.root_stack.setCurrentIndex(1)
                self.load_env()
            else:
                self.connect_msg.setText(error_text(res) + "\n\n" + tr("connect_msg"))
        self.api.submit(self.client.start, done)

    def load_env(self):
        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.env = res["data"]
            self.render_env()
            self.load_disks()
        self.call("env", done)

    # --------------------------------------------------------------- render
    def render_all(self):
        self.render_env()
        self.render_target()
        self.render_systems()
        self.render_doctor()

    def render_env(self):
        e = self.env
        if not e:
            return
        live = e.get("live")
        self.chip_env.setText("💿 " + tr("env_live") if live else "🖥️ " + tr("env_installed"))
        set_prop(self.chip_env, "kind", "accent" if live else "ok")
        self.chip_fw.setText("⚙️ UEFI" if e["firmware"] == "uefi" else "⚙️ BIOS / Legacy")
        set_prop(self.chip_fw, "kind", "accent")
        self.chip_net.setText("🌐 " + (tr("net_up") if e.get("network") else tr("net_down")))
        set_prop(self.chip_net, "kind", "ok" if e.get("network") else "warn")
        banner = tr("banner_live") if live else tr("banner_installed")
        self.home_banner.setText("💡 " + banner)
        missing = [t for t, ok in e.get("tools", {}).items() if not ok and t in ("grub-install", "mkinitcpio", "efibootmgr", "genfstab")]
        self.tools_lbl.setText(("⚠ " + tr("tools_missing", tools=", ".join(missing))) if missing else "")

    def render_target(self):
        t = self.target
        if t:
            where = t["device"] or "/"
            self.chip_target.setText(f"🎯 {t['name'] or 'Linux'}  ({where})")
            set_prop(self.chip_target, "kind", "ok")
        else:
            self.chip_target.setText(tr("chip_no_target"))
            set_prop(self.chip_target, "kind", "warn")
        self.unmount_btn.setEnabled(bool(t))
        for b in getattr(self, "tool_buttons", []):
            b.setEnabled(bool(t))
        self.pw_btn.setEnabled(bool(t) and selected_row(self.user_table) is not None)
        self.users_empty.setVisible(not t)
        self.user_table.setVisible(bool(t))

    def render_systems(self):
        t = self.sys_table
        t.setRowCount(0)
        for s in self.systems:
            r = t.rowCount()
            t.insertRow(r)
            name = s["name"] + (f"  [{s['subvol']}]" if s.get("subvol") else "") + ("  ★" if s.get("current") else "")
            t.setItem(r, 0, table_item(name, bold=True, data=s))
            t.setItem(r, 1, table_item(s["device"]))
            t.setItem(r, 2, table_item(s["fstype"]))
            t.setItem(r, 3, table_item(core.human_size(s["size"])))
            t.setItem(r, 4, table_item(s["kernels"]))
            t.setItem(r, 5, table_item(s.get("label", ""), self.pal()["muted"]))
        self.sys_empty.setVisible(not self.systems)
        t.setVisible(bool(self.systems))

    def render_doctor(self):
        p = self.pal()
        while self.findings_lay.count():
            w = self.findings_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not self.diag:
            self.ring.set_score(0, p["border"], p["border"], p["muted"])
            self.doc_title.setText(tr("doctor_none"))
            self.doc_sub.setText(tr("need_target"))
            self.fix_all_btn.setEnabled(False)
            self.rediag_btn.setEnabled(bool(self.target))
            return
        score, findings = self.diag["score"], self.diag["findings"]
        color = p["ok"] if score >= 85 else p["warn"] if score >= 55 else p["bad"]
        self.ring.set_score(score, color, p["border"], p["text"])
        bad = sum(1 for f in findings if f["level"] == "bad")
        warn = sum(1 for f in findings if f["level"] == "warn")
        self.doc_title.setText(tr("doctor_ok") if not bad and not warn else tr("doctor_issues", n=bad + warn))
        self.doc_sub.setText(tr("doctor_sub", bad=bad, warn=warn))
        fixable = [f for f in findings if f["fix"] and f["level"] != "ok"]
        self.fix_all_btn.setEnabled(bool(fixable))
        self.rediag_btn.setEnabled(True)
        icons = {"ok": "✅", "warn": "⚠️", "bad": "❌"}
        order = {"bad": 0, "warn": 1, "ok": 2}
        for f in sorted(findings, key=lambda x: order[x["level"]]):
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.addWidget(label(icons[f["level"]]))
            rl.addWidget(label(tr(f["key"], **f["args"]), None, wrap=True), 1)
            if f["fix"] and f["level"] != "ok":
                b = QPushButton(tr("btn_fix"))
                b.setObjectName("fix")
                b.clicked.connect(lambda _c, fid=f["fix"]: self.fix_one(fid))
                rl.addWidget(b)
            self.findings_lay.addWidget(row)

    # --------------------------------------------------------------- actions
    def load_disks(self):
        def done(res):
            if res.get("ok"):
                self.disks = res["data"]
                self.render_disks()
        self.call("disks", done, busy=False)

    def render_disks(self, health=None):
        if health is not None:
            self._health = health
        health = self._health
        t = self.disk_table
        t.setRowCount(0)
        p = self.pal()
        for d in self.disks:
            r = t.rowCount()
            t.insertRow(r)
            indent = "    " * d["depth"] + ("└ " if d["depth"] else "")
            t.setItem(r, 0, table_item(indent + d["path"], bold=d["type"] == "disk", data=d))
            t.setItem(r, 1, table_item(d["type"], p["muted"]))
            t.setItem(r, 2, table_item(core.human_size(d["size"])))
            fs = d["fstype"] + ("  (ESP)" if d.get("esp") else "")
            t.setItem(r, 3, table_item(fs))
            t.setItem(r, 4, table_item(d["label"] or d["model"], p["muted"]))
            t.setItem(r, 5, table_item(", ".join(d["mountpoints"])))
            h = health.get(d["path"])
            col = {"passed": p["ok"], "failed": p["bad"]}.get(h, p["muted"])
            t.setItem(r, 6, table_item(tr("health_" + h) if h else "", col, bold=True))

    def start_scan(self):
        self.go("nav_systems")
        self.scan_btn.setEnabled(False)
        self.toast(tr("scanning"), "info")

        def done(res):
            self.scan_btn.setEnabled(True)
            if not res.get("ok"):
                return self.fail(res)
            self.systems = res["data"]
            self.render_systems()
            self.log(f"Scan finished: {len(self.systems)} system(s)")
            self.toast(tr("scan_done", n=len(self.systems)), "ok" if self.systems else "info")
        self.call("scan", done)

    def auto_rescue(self):
        """Guided flow: scan; when exactly one system is found, mount + diagnose it."""
        self.go("nav_systems")

        def scanned(res):
            if not res.get("ok"):
                return self.fail(res)
            self.systems = res["data"]
            self.render_systems()
            if len(self.systems) == 1:
                self.mount_system(self.systems[0])
            elif self.systems:
                self.toast(tr("pick_system"), "info")
            else:
                self.toast(tr("scan_done", n=0), "info")
        self.toast(tr("scanning"), "info")
        self.call("scan", scanned)

    def unlock_disk(self):
        luks = [d for d in self.disks if d["fstype"] == "crypto_LUKS"]
        if not luks:
            return self.toast(tr("no_luks"), "info")
        dlg = UnlockDialog(self, luks)
        if dlg.exec_() != QDialog.Accepted:
            return

        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.toast(tr("unlocked"), "ok")
            self.load_disks()
            self.start_scan()
        self.call("luks_open", done, device=dlg.dev.currentData(), passphrase=dlg.pw.text())

    def mount_selected(self):
        r = selected_row(self.sys_table)
        if r is not None:
            self.mount_system(self.sys_table.item(r, 0).data(Qt.UserRole))

    def mount_system(self, s):
        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.target = res["data"]
            self.log(f"Mounted {s['device']} -> {self.target['root']}")
            for w in self.target.get("warnings", []):
                self.log("⚠ " + w)
            self.render_target()
            self.toast(tr("mounted", name=self.target["name"]), "ok")
            self.diagnose()
            self.go("nav_doctor")
        self.call("mount_system", done, device=s["device"], subvol=s.get("subvol", ""))

    def use_current(self):
        if self.env.get("live") and not self.confirm(tr("btn_use_running"), tr("confirm_live_current"), danger=True):
            return

        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.target = res["data"]
            self.render_target()
            self.diagnose()
            self.go("nav_doctor")
        self.call("use_current", done)

    def unmount(self):
        def done(res):
            self.target, self.diag = None, None
            self.render_target()
            self.render_doctor()
            self.toast(tr("unmounted"), "ok")
        self.call("unmount", done)

    def diagnose(self):
        if not self.target:
            return self.toast(tr("need_target"), "info")

        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.diag = res["data"]
            self.target = res["data"]["info"]
            self.render_target()
            self.render_doctor()
            self.log(f"Diagnosis: score {self.diag['score']}")
        self.call("diagnose", done)

    # --- repairs
    def default_disk(self):
        dev = (self.target or {}).get("device")
        for d in self.disks:
            if d["path"] == dev:
                return d["disk"]
        return ""

    def installed_kernels(self):
        return [k for k in (self.target or {}).get("kernels", []) if k in core.KERNEL_PKGS]

    def tool_grub(self):
        dlg = GrubDialog(self, self.env.get("firmware", "uefi"), self.disks, self.default_disk(),
                         (self.target or {}).get("name", "Helwan").split()[0])
        if dlg.exec_() == QDialog.Accepted:
            self.start_fix("grub_install", dlg.opts(), tr("tool_grub"))

    def tool_grubcfg(self):
        osp = self.confirm(tr("tool_grubcfg"), tr("ask_osprober"))
        self.start_fix("grub_config", {"osprober": osp}, tr("tool_grubcfg"))

    def tool_kernel(self):
        dlg = KernelDialog(self, self.installed_kernels())
        if dlg.exec_() == QDialog.Accepted:
            if not self.env.get("network"):
                if not self.confirm(tr("tool_kernel"), tr("confirm_no_network"), danger=True):
                    return
            self.start_fix("kernel", dlg.opts(), tr("tool_kernel"))

    def tool_fstab(self):
        if self.confirm(tr("tool_fstab"), tr("confirm_fstab"), danger=True):
            self.start_fix("fstab", {}, tr("tool_fstab"))

    def fix_one(self, fid):
        if fid == "grub_install":
            return self.tool_grub()
        if fid == "kernel":
            return self.tool_kernel()
        if fid == "grub_config":
            return self.tool_grubcfg()
        if fid == "fstab":
            return self.tool_fstab()
        title = {"initramfs": tr("tool_initramfs"), "pacman": tr("tool_pacman"), "mount_esp": tr("tool_esp")}.get(fid, fid)
        self.start_fix(fid, {}, title)

    def fix_all(self):
        ids = sorted({f["fix"] for f in self.diag["findings"] if f["fix"] and f["level"] != "ok" and f["fix"] != "fstab"})
        if not ids:
            return self.toast(tr("nothing_to_fix"), "info")
        opts = {"ids": ids}
        if "grub_install" in ids:
            dlg = GrubDialog(self, self.env.get("firmware", "uefi"), self.disks, self.default_disk(),
                             (self.target or {}).get("name", "Helwan").split()[0])
            if dlg.exec_() != QDialog.Accepted:
                return
            opts["grub"] = dlg.opts()
            opts["osprober"] = dlg.opts()["osprober"]
        if "kernel" in ids:
            dlg = KernelDialog(self, self.installed_kernels())
            if dlg.exec_() != QDialog.Accepted:
                return
            opts["kernel"] = dlg.opts()
        self.start_fix("recommended", opts, tr("btn_fix_all"))

    def start_fix(self, fid, opts, title):
        if not self.target:
            self.toast(tr("need_target"), "info")
            return self.go("nav_systems")
        if self.preview_chk.isChecked():
            def shown(res):
                if not res.get("ok"):
                    return self.fail(res)
                box = QMessageBox(self)
                box.setWindowTitle(title)
                box.setText(tr("preview_text"))
                box.setDetailedText("\n".join(res["data"]))
                yes = box.addButton(tr("btn_run"), QMessageBox.AcceptRole)
                box.addButton(tr("btn_cancel"), QMessageBox.RejectRole)
                box.exec_()
                if box.clickedButton() is yes:
                    self._run_fix(fid, opts, title)
            return self.call("preview", shown, fix=fid, opts=opts)
        self._run_fix(fid, opts, title)

    def _run_fix(self, fid, opts, title, after=None):
        dlg = TaskDialog(self, title)
        self.log(f"▶ {title}")

        def on_event(ev):
            dlg.on_event(ev)
            if ev.get("ev") in ("cmd", "step"):
                self.log(ev["d"])

        def done(res):
            if res.get("ok"):
                dlg.finish(True, tr("task_ok"))
                self.log(f"✔ {title}")
            else:
                dlg.finish(False, error_text(res).replace("\n", " — "))
                self.log(f"✖ {title}: {res.get('error', '')}")
        self.api.call("run_fix", done, on_event=on_event, fix=fid, opts=opts)
        dlg.exec_()
        if dlg.finished_ok:
            self.diagnose()
            if after:
                after()

    def open_terminal(self):
        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            argv = res["data"]["argv"]
            cmd = " ".join(argv)
            QGuiApplication.clipboard().setText(cmd)
            for term, flag in (("konsole", "-e"), ("xfce4-terminal", "-x"), ("gnome-terminal", "--"), ("kitty", ""),
                               ("alacritty", "-e"), ("xterm", "-e")):
                path = shutil.which(term)
                if path:
                    full = ([path] + ([flag] if flag else []) + (["pkexec"] if os.geteuid() != 0 else []) + argv)
                    try:
                        subprocess.Popen(full)
                        return self.toast(tr("terminal_opened"), "ok")
                    except OSError:
                        break
            QMessageBox.information(self, tr("tool_terminal"), tr("terminal_manual", cmd=cmd))
        self.call("chroot_cmd", done)

    # --- boot entries
    def load_efi(self):
        if self.env.get("firmware") != "uefi":
            self.efi_table.setRowCount(0)
            self.efi_msg.setText(tr("boot_not_uefi"))
            return

        def done(res):
            self.efi_table.setRowCount(0)
            if not res.get("ok"):
                self.efi_msg.setText(error_text(res))
                return
            self.efi = res["data"]
            self.efi_msg.setText("")
            p = self.pal()
            order = self.efi["order"]
            for e in self.efi["entries"]:
                r = self.efi_table.rowCount()
                self.efi_table.insertRow(r)
                pos = order.index(e["num"]) + 1 if e["num"] in order else "–"
                self.efi_table.setItem(r, 0, table_item(pos, bold=True, data=e))
                self.efi_table.setItem(r, 1, table_item("Boot" + e["num"], p["muted"]))
                self.efi_table.setItem(r, 2, table_item(e["label"], bold=True))
                self.efi_table.setItem(r, 3, table_item("✔" if e["active"] else "—", p["ok"] if e["active"] else p["muted"]))
                self.efi_table.setItem(r, 4, table_item(e["path"], p["muted"]))
        self.call("efi_list", done, busy=False)

    def _selected_efi(self):
        r = selected_row(self.efi_table)
        return self.efi_table.item(r, 0).data(Qt.UserRole) if r is not None else None

    def efi_first(self):
        e = self._selected_efi()
        if e and self.target is not None:
            self._efi_op("efi_first", e)
        elif e:
            self.toast(tr("need_target"), "info")

    def efi_delete(self):
        e = self._selected_efi()
        if not e:
            return
        if self.target is None:
            return self.toast(tr("need_target"), "info")
        if self.confirm(tr("btn_delete"), tr("confirm_efi_delete", name=e["label"]), danger=True):
            self._efi_op("efi_delete", e)

    def _efi_op(self, fid, e):
        def done(res):
            if res.get("ok"):
                self.toast(tr("ok_done"), "ok")
            else:
                self.fail(res)
            self.load_efi()
        self.call("run_fix", done, fix=fid, opts={"num": e["num"]})

    # --- disks / fsck
    def _selected_disk(self):
        r = selected_row(self.disk_table)
        return self.disk_table.item(r, 0).data(Qt.UserRole) if r is not None else None

    def check_health(self):
        d = self._selected_disk()
        if not d:
            return

        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            st = res["data"]["status"]
            h = dict(self._health)
            h[d["path"]] = st
            self.render_disks(h)
            if st == "unavailable":
                self.toast(tr("health_unavailable_msg"), "info")
            else:
                self.toast(tr("health_" + st), "ok" if st == "passed" else "err")
        self.call("smart", done, device=d["path"])

    def run_fsck(self, repair):
        d = self._selected_disk()
        if not d:
            return
        if d["mountpoints"]:
            return self.toast(tr("err_mounted"), "err")
        if repair and not self.confirm(tr("btn_fsck_repair"), tr("confirm_fsck_repair", dev=d["path"]), danger=True):
            return
        title = tr("btn_fsck_repair" if repair else "btn_fsck_check") + f" — {d['path']}"
        dlg = TaskDialog(self, title)

        def done(res):
            if res.get("ok"):
                dlg.finish(True, tr("fsck_clean") if res["data"]["clean"] else tr("fsck_fixed"))
            else:
                dlg.finish(False, error_text(res).replace("\n", " — "))
        self.api.call("fsck", done, on_event=dlg.on_event, device=d["path"], repair=repair)
        dlg.exec_()
        self.load_disks()

    # --- accounts
    def load_users(self):
        def done(res):
            if not res.get("ok"):
                return self.fail(res)
            self.users = res["data"]
            self.user_table.setRowCount(0)
            for u in self.users:
                r = self.user_table.rowCount()
                self.user_table.insertRow(r)
                self.user_table.setItem(r, 0, table_item(u["name"], bold=True, data=u))
                self.user_table.setItem(r, 1, table_item(u["uid"]))
                self.user_table.setItem(r, 2, table_item(u["home"]))
                self.user_table.setItem(r, 3, table_item(u["shell"], self.pal()["muted"]))
        self.call("users", done, busy=False)

    def reset_password(self):
        if not self.users:
            return
        r = selected_row(self.user_table)
        pre = self.user_table.item(r, 0).data(Qt.UserRole)["name"] if r is not None else None
        dlg = PasswordDialog(self, self.users, pre)
        if dlg.exec_() != QDialog.Accepted:
            return
        vals = dlg.values()
        self._run_fix("password", vals, tr("dlg_password") + f" — {vals['user']}")

    # --- report
    def save_report(self):
        default = f"helwan-bootfix-report-{datetime.now():%Y%m%d-%H%M}.txt"
        path, _ = QFileDialog.getSaveFileName(self, tr("btn_report"), default, "Text (*.txt)")
        if not path:
            return
        lines = [f"Helwan BootFix {core.VERSION} report — {datetime.now():%Y-%m-%d %H:%M}", ""]
        e = self.env
        lines.append(f"Environment: {'Live' if e.get('live') else 'Installed'}, {e.get('firmware')}, "
                     f"{e.get('arch')}, kernel {e.get('kernel')}")
        if self.target:
            lines.append(f"Target: {self.target['name']} ({self.target['device'] or '/'})")
        if self.diag:
            lines.append(f"Boot health score: {self.diag['score']}/100")
            for f in self.diag["findings"]:
                lines.append(f"  [{f['level'].upper()}] {tr(f['key'], **f['args'])}")
        lines += ["", "--- Disks ---"]
        for d in self.disks:
            lines.append(f"{d['path']:<22}{d['type']:<7}{core.human_size(d['size']):>10}  {d['fstype']:<12}{d['label']}")
        lines += ["", "--- Log ---"] + self.log_lines
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            self.toast(tr("report_saved"), "ok")
        except OSError as ex:
            QMessageBox.warning(self, tr("err_title"), str(ex))

    # --- settings
    def on_language(self):
        code = self.lang_combo.currentData()
        self.settings.setValue("lang", code)
        set_language(code)
        self.setWindowTitle("Helwan BootFix — " + tr("app_subtitle"))
        self.build_ui()
        self.nav.setCurrentRow(PAGE["nav_settings"])

    def on_theme(self):
        self.settings.setValue("theme", self.theme_combo.currentData())
        self.setStyleSheet(build_qss(self.pal()))
        if self.connected:
            self.render_doctor()
            self.render_disks()

    def closeEvent(self, ev):
        try:
            self.client.close()  # unmounts the target and closes opened LUKS volumes
        finally:
            super().closeEvent(ev)
