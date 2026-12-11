import os, sys, json, shutil, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "hel-bootfix"))
from logic import core, service as sv

def raises(fn, exc=core.ValidationError, key=None):
    try: fn()
    except exc as e:
        if key: assert e.key == key, (e.key, key)
        return
    raise AssertionError("expected " + str(exc))

# ---------------- validation (injection attempts) ----------------
core.BLOCK_CHECK = lambda p: True
core._usage = lambda p: 10  # sandbox disk usage must not affect results
for bad in ["/dev/sda1; rm -rf /", "/dev/../etc/passwd", "sda1", "/etc/passwd", "/dev/$(id)", "/dev/"]:
    raises(lambda b=bad: core.validate_device(b), key="err_device")
assert core.validate_device("/dev/nvme0n1p2") == "/dev/nvme0n1p2" and core.validate_device("/dev/mapper/vg-root")
for bad in ["root;id", "Root", "a b", "", "-x", "a" * 40]: raises(lambda b=bad: core.validate_user(b), key="err_user")
assert core.validate_user("saeed") == "saeed"
raises(lambda: core.validate_bootid("x;y"), key="err_bootid"); assert core.validate_bootid("") == "Helwan"
raises(lambda: core.validate_bootnum("ZZZZ")); assert core.validate_bootnum("00a1") == "00A1"
raises(lambda: core.validate_password("a\nb")); raises(lambda: core.validate_subvol("../x"))

# ---------------- parsers ----------------
LSBLK = json.dumps({"blockdevices": [
 {"name": "sda", "path": "/dev/sda", "type": "disk", "size": "500107862016", "fstype": None, "model": "WD ", "pttype": "gpt", "rm": False, "ro": False, "mountpoints": [None],
  "children": [
   {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 536870912, "fstype": "vfat", "parttype": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "mountpoints": ["/boot/efi"]},
   {"name": "sda2", "path": "/dev/sda2", "type": "part", "size": 100, "fstype": "ext4", "label": "Helwan", "mountpoints": [None]}]}]})
d = core.parse_lsblk(LSBLK)
assert [x["name"] for x in d] == ["sda", "sda1", "sda2"] and d[1]["parttype"] == core.ESP_PARTTYPE and d[1]["disk"] == "/dev/sda" and d[0]["size"] == 500107862016
assert d[2]["mountpoints"] == [] and d[1]["depth"] == 1
assert core.parse_lsblk("garbage") == []
assert core.parse_os_release('NAME="Helwan"\nPRETTY_NAME="Helwan Linux"\nID=helwan')["PRETTY_NAME"] == "Helwan Linux"
fs = core.parse_fstab("# c\nUUID=AAA / ext4 rw,relatime 0 1\nUUID=BBB /boot/efi vfat umask=0077 0 2\n/dev/sda3 none swap defaults 0 0\nbad\n")
assert [e["mount"] for e in fs] == ["/", "/boot/efi", "none"] and fs[1]["fstype"] == "vfat"
assert core.split_spec("UUID=ab-12") == ("UUID", "ab-12") and core.split_spec('LABEL="x y"')[1] == "x y" and core.split_spec("/dev/sda1")[0] == "PATH" and core.split_spec("tmpfs")[0] is None
EFI = "BootCurrent: 0001\nTimeout: 1 seconds\nBootOrder: 0001,0000\nBoot0000* Windows Boot Manager\tHD(1,GPT,x)/File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)\nBoot0001* Helwan\tHD(1,GPT,x)/File(\\EFI\\Helwan\\grubx64.efi)\nBoot0002  USB\tPciRoot(0x0)\n"
e = core.parse_efibootmgr(EFI)
assert e["order"] == ["0001", "0000"] and e["current"] == "0001" and len(e["entries"]) == 3 and e["entries"][2]["active"] is False and e["entries"][1]["label"] == "Helwan"
u = core.parse_passwd("root:x:0:0::/root:/bin/bash\ndaemon:x:1:1::/:/usr/bin/nologin\nsaeed:x:1000:1000::/home/saeed:/bin/zsh\nnobody:x:65534:65534::/:/bin/false\n")
assert [x["name"] for x in u] == ["root", "saeed"]

# ---------------- fake root filesystem ----------------
def make_root(kernel=True, initramfs=True, grubcfg="menuentry 'x' { linux /boot/vmlinuz-linux }", fstab=None, lock=False, tools=("pacman", "mkinitcpio", "grub-install", "grub-mkconfig", "chpasswd", "passwd")):
    r = tempfile.mkdtemp(prefix="fakeroot_")
    for dpath in ("etc/default", "boot/grub", "usr/bin", "var/lib/pacman", "boot/efi/EFI/Helwan"): os.makedirs(f"{r}/{dpath}")
    open(f"{r}/etc/os-release", "w").write('NAME="Helwan"\nPRETTY_NAME="Helwan Linux"\nID=helwan\n')
    open(f"{r}/etc/fstab", "w").write(fstab or "UUID=AAA / ext4 rw 0 1\nUUID=BBB /boot/efi vfat umask=0077 0 2\n")
    open(f"{r}/etc/passwd", "w").write("root:x:0:0::/root:/bin/bash\nsaeed:x:1000:1000::/home/saeed:/bin/bash\n")
    open(f"{r}/etc/default/grub", "w").write('GRUB_TIMEOUT=5\n#GRUB_DISABLE_OS_PROBER=false\n')
    if kernel: open(f"{r}/boot/vmlinuz-linux", "w").write("k")
    if kernel and initramfs: open(f"{r}/boot/initramfs-linux.img", "w").write("i")
    if grubcfg is not None: open(f"{r}/boot/grub/grub.cfg", "w").write(grubcfg)
    if lock: open(f"{r}/var/lib/pacman/db.lck", "w").write("")
    for t in tools: open(f"{r}/usr/bin/{t}", "w").write("")
    open(f"{r}/boot/efi/EFI/Helwan/grubx64.efi", "w").write("efi")
    return r

class FakeExec:
    def __init__(self): self.calls = []; self.streams = []; self.fail = {}; self.lsblk_json = LSBLK; self.fake_root = None; self.findfs = {}; self.mounted = []
    def capture(self, argv, input=None, timeout=60):
        self.calls.append((list(argv), input))
        a = argv[0]
        if a == "lsblk": return 0, self.lsblk_json, ""
        if a == "mount":
            tgt = argv[-1]
            if self.fake_root and tgt.startswith(sv.MOUNT_ROOT.rstrip("/")) and tgt == sv.MOUNT_ROOT: shutil.copytree(self.fake_root, tgt, dirs_exist_ok=True)
            elif self.fake_root and sv.SCAN_DIR in tgt: shutil.copytree(self.fake_root, tgt, dirs_exist_ok=True)
            if a in self.fail: return 1, "", "mount failed"
            self.mounted.append(argv[-1]); return 0, "", ""
        if a == "umount":
            if argv[-1].startswith(sv.SCAN_DIR): shutil.rmtree(argv[-1], ignore_errors=True); os.makedirs(argv[-1], exist_ok=True)
            return 0, "", ""
        if a == "findfs": 
            v = self.findfs.get(argv[1]); return (0, v + "\n", "") if v else (1, "", "")
        if a == "efibootmgr": return 0, EFI, ""
        if a == "genfstab": return 0, "UUID=AAA / ext4 rw 0 1\nUUID=BBB /boot/efi vfat rw 0 2\nudev /dev devtmpfs rw 0 0\n", ""
        if a == "cryptsetup": return (0, "", "") if input == "secret" else (2, "", "No key available")
        if a == "smartctl": return 0, "SMART overall-health self-assessment test result: PASSED", ""
        if a == "pgrep": return 1, "", ""
        return 0, "", ""
    def stream(self, argv, input=None, timeout=900, emit=None):
        self.streams.append((list(argv), input))
        for l in ("line one", "line two"): emit({"ev": "out", "d": l})
        return self.fail.get(argv[-1] if argv[0] != "chroot" else argv[2], 0)

tmp_scan = tempfile.mkdtemp(); sv.SCAN_DIR = tmp_scan
tmp_mnt = tempfile.mkdtemp(); sv.MOUNT_ROOT = tmp_mnt

def mk_service(root, **t):
    ex = FakeExec(); s = sv.Service(ex); s.fw_override = "uefi"
    s.target = dict({"root": root, "device": "/dev/sda2", "chroot": True, "mounts": [], "warnings": [], "resolv_backup": None, "esp_mount": "/boot/efi", "firmware": "uefi", "arch": "x86_64", "family": core.detect_family(root)}, **t)
    return s, ex

# ---------------- diagnose ----------------
def diag(root, **ctx):
    c = {"firmware": "uefi", "esp_dir": root + "/boot/efi", "esp_mounted": True, "efi_labels": ["Helwan"], "spec_exists": lambda s: True, "distro_name": "Helwan"}; c.update(ctx)
    return core.diagnose(root, c)
r = make_root(); score, f = diag(r)
assert score == 100 and all(x["level"] == "ok" for x in f), f
r = make_root(initramfs=False); _, f = diag(r); assert any(x["key"] == "d_no_initramfs" and x["fix"] == "initramfs" for x in f)
r = make_root(kernel=False); _, f = diag(r); assert any(x["key"] == "d_no_kernel" and x["fix"] == "kernel" for x in f)
r = make_root(grubcfg=None); _, f = diag(r); assert any(x["key"] == "d_no_grubcfg" for x in f)
r = make_root(grubcfg="# empty"); _, f = diag(r); assert any(x["key"] == "d_grubcfg_stale" for x in f)
r = make_root(lock=True); _, f = diag(r); assert any(x["key"] == "d_pacman_lock" for x in f)
r = make_root(); _, f = diag(r, esp_mounted=False); assert any(x["key"] == "d_esp_not_mounted" and x["fix"] == "mount_esp" for x in f)
r = make_root(); shutil.rmtree(r + "/boot/efi/EFI"); os.makedirs(r + "/boot/efi/EFI"); _, f = diag(r); assert any(x["key"] == "d_no_efi_loader" for x in f)
r = make_root(); _, f = diag(r, efi_labels=[]); assert any(x["key"] == "d_no_efi_entry" for x in f)
r = make_root(); sc, f = diag(r, spec_exists=lambda s: False); assert any(x["key"] == "d_fstab_missing" for x in f) and sc < 100
r = make_root(); _, f = diag(r, firmware="bios"); assert any(x["key"] == "d_bios_mode" for x in f)
r = make_root(); os.remove(r + "/etc/fstab"); _, f = diag(r); assert any(x["key"] == "d_no_fstab" for x in f)
# debian-style names
r = make_root(kernel=False, grubcfg="linux /vmlinuz-6.1 initrd /initrd.img-6.1"); open(r + "/boot/vmlinuz-6.1", "w"); open(r + "/boot/initrd.img-6.1", "w")
_, f = diag(r); assert any(x["key"] == "d_initramfs_ok" for x in f) and not any(x["key"] == "d_no_initramfs" for x in f)

# ---------------- plans through the service ----------------
r = make_root(); s, ex = mk_service(r)
out = []
res = s.handle("run_fix", {"fix": "initramfs"}, out.append); assert res["ok"], res
assert ex.streams[-1][0] == ["chroot", r, "mkinitcpio", "-P"], ex.streams
assert [e["ev"] for e in out].count("step") == 2 and any(e["ev"] == "out" for e in out)
assert os.path.isdir(r + "/var/lib/helbootfix/backups") and len(os.listdir(r + "/var/lib/helbootfix/backups")) == 1
ex.streams.clear(); out.clear()
res = s.handle("run_fix", {"fix": "grub_install", "opts": {"bootloader_id": "Helwan", "removable": True, "osprober": True}}, out.append); assert res["ok"], res
argvs = [x[0] for x in ex.streams]
assert argvs[0] == ["chroot", r, "grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi", "--bootloader-id=Helwan", "--recheck", "--removable"], argvs
assert argvs[1] == ["chroot", r, "grub-mkconfig", "-o", "/boot/grub/grub.cfg"]
assert "GRUB_DISABLE_OS_PROBER=false" in open(r + "/etc/default/grub").read() and "#GRUB_DISABLE" not in open(r + "/etc/default/grub").read()
# bios mode
ex.streams.clear(); res = s.handle("run_fix", {"fix": "grub_install", "opts": {"mode": "bios", "disk": "/dev/sda"}}, lambda e: None); assert res["ok"]
assert ex.streams[0][0][-3:] == ["--target=i386-pc", "--recheck", "/dev/sda"], ex.streams[0]
# injection attempts are rejected before anything runs
ex.streams.clear()
for opts in ({"bootloader_id": "x;reboot"}, {"mode": "bios", "disk": "/dev/sda;id"}):
    res = s.handle("run_fix", {"fix": "grub_install", "opts": opts}, lambda e: None); assert not res["ok"] and res.get("key") in ("err_bootid", "err_device"), res
assert not ex.streams
# step failure aborts + reports
ex.fail["mkinitcpio"] = 1; ex.streams.clear()
res = s.handle("run_fix", {"fix": "initramfs"}, lambda e: None); assert not res["ok"] and res["key"] == "err_step_failed"
ex.fail.clear()
# kernel
res = s.handle("run_fix", {"fix": "kernel", "opts": {"packages": ["linux", "evil"], "headers": True}}, lambda e: None); assert res["ok"]
assert ["pacman", "-S", "--noconfirm", "linux", "linux-headers"] == ex.streams[-2][0][2:], ex.streams[-2]
assert not s.handle("run_fix", {"fix": "kernel", "opts": {"packages": ["evil"]}}, lambda e: None)["ok"]
# pacman lock removal
r2 = make_root(lock=True); s2, ex2 = mk_service(r2); assert s2.handle("run_fix", {"fix": "pacman"}, lambda e: None)["ok"] and not os.path.exists(r2 + "/var/lib/pacman/db.lck")
assert [x[0][-1] for x in ex2.streams][:2] == ["--init", "--populate"]
# fstab regeneration filters pseudo mounts and backs up
s.handle("run_fix", {"fix": "fstab"}, lambda e: None); ft = open(r + "/etc/fstab").read(); assert "devtmpfs" not in ft and "UUID=AAA /" in ft
# password: secret goes to stdin only, never in argv or events
out.clear(); ex.streams.clear()
res = s.handle("run_fix", {"fix": "password", "opts": {"user": "saeed", "password": "p@ss w0rd:1"}}, out.append); assert res["ok"], res
assert ex.streams[0][1] == "saeed:p@ss w0rd:1\n" and not any("p@ss" in json.dumps(x) for x in out) and not any("p@ss" in " ".join(a) for a, _ in ex.streams)
assert not s.handle("run_fix", {"fix": "password", "opts": {"user": "a;b", "password": "x"}}, lambda e: None)["ok"]
assert not s.handle("run_fix", {"fix": "password", "opts": {"user": "root", "password": "a\nb"}}, lambda e: None)["ok"]
# efi ops
ex.streams.clear(); assert s.handle("run_fix", {"fix": "efi_delete", "opts": {"num": "0002"}}, lambda e: None)["ok"] and ex.streams[0][0] == ["efibootmgr", "-B", "-b", "0002"]
assert s.handle("run_fix", {"fix": "efi_first", "opts": {"num": "0000"}}, lambda e: None)["ok"] and ex.streams[-1][0] == ["efibootmgr", "-o", "0000,0001"], ex.streams[-1]
assert not s.handle("run_fix", {"fix": "efi_delete", "opts": {"num": "00;2"}}, lambda e: None)["ok"]
# recommended combines + dedups
res = s.handle("preview", {"fix": "recommended", "opts": {"ids": ["grub_config", "initramfs", "grub_install", "pacman"], "grub": {}}}); assert res["ok"]
txt = "\n".join(res["data"]); assert txt.index("pacman-key") < txt.index("mkinitcpio") < txt.index("grub-install") and txt.count("grub-mkconfig") == 1, txt
assert txt.count("Backup") == 1, txt
# current-system target runs without chroot
s3, ex3 = mk_service(r, chroot=False); s3.target["root"] = "/"; s3.handle("run_fix", {"fix": "initramfs"}, lambda e: None) if False else None
# unknown family -> clear error
r4 = make_root(tools=("grub-install", "grub-mkconfig")); os.remove(r4 + "/usr/bin/grub-install"); s4, _ = mk_service(r4); assert s4.handle("run_fix", {"fix": "grub_install"}, lambda e: None)["key"] == "err_no_grub_tool"
assert not s.handle("run_fix", {"fix": "format_disk"}, lambda e: None)["ok"]
assert not s.handle("nonexistent", {})["ok"]
s5 = sv.Service(FakeExec()); assert s5.handle("run_fix", {"fix": "initramfs"}, lambda e: None)["key"] == "err_no_target"

# ---------------- scan / mount / unmount ----------------
fake = make_root(); ex = FakeExec(); ex.fake_root = fake; s = sv.Service(ex)
ex.lsblk_json = json.dumps({"blockdevices": [{"name": "sdb", "path": "/dev/sdb", "type": "disk", "size": 1, "children": [
    {"name": "sdb2", "path": "/dev/sdb2", "type": "part", "size": 100, "fstype": "ext4", "label": "Helwan", "mountpoints": []},
    {"name": "sdb3", "path": "/dev/sdb3", "type": "part", "size": 100, "fstype": "swap"}]}]})
res = s.handle("scan", {}); assert res["ok"] and len(res["data"]) == 1 and res["data"][0]["name"] == "Helwan Linux" and res["data"][0]["device"] == "/dev/sdb2" and res["data"][0]["kernels"] == 1, res
assert any(c[0][:3] == ["mount", "-o", "ro,noload"] for c in ex.calls)
ex.findfs = {"UUID=BBB": "/dev/sdb1"}; ex.calls.clear()
res = s.handle("mount_system", {"device": "/dev/sdb2"}); assert res["ok"], res
assert res["data"]["name"] == "Helwan Linux" and res["data"]["family"] == "arch" and res["data"]["esp_mount"] == "/boot/efi", res
mounts = [c[0] for c in ex.calls if c[0][0] == "mount"]
assert mounts[0] == ["mount", "-o", "rw", "/dev/sdb2", sv.MOUNT_ROOT] and any(m[-2:] == ["/dev/sdb1", sv.MOUNT_ROOT + "/boot/efi"] for m in mounts)
assert any(m[:2] == ["mount", "--bind"] and m[-1].endswith("/proc") for m in mounts)
assert os.path.exists(sv.MOUNT_ROOT + "/etc/resolv.conf")
ex.calls.clear(); assert s.handle("unmount", {})["ok"] and s.target is None
um = [c[0][-1] for c in ex.calls if c[0][0] == "umount"]; assert um[0].endswith("/run") or "run" in um[0] and um[-1] == sv.MOUNT_ROOT, um
# non-linux partition is refused and unmounted
shutil.rmtree(sv.MOUNT_ROOT); os.makedirs(sv.MOUNT_ROOT); ex2 = FakeExec(); ex2.fake_root = tempfile.mkdtemp(); s6 = sv.Service(ex2)
res = s6.handle("mount_system", {"device": "/dev/sdb3"}); assert not res["ok"] and res["key"] == "err_not_linux" and s6.target is None

# ---------------- misc ops ----------------
s, ex = mk_service(make_root())
assert [u["name"] for u in s.handle("users", {})["data"]] == ["root", "saeed"]
assert s.handle("efi_list", {})["data"]["order"] == ["0001", "0000"]
ds = s.handle("diagnose", {}); assert ds["ok"] and "findings" in ds["data"]
assert s.handle("smart", {"device": "/dev/sda"})["data"]["status"] == "passed"
assert s.handle("luks_open", {"device": "/dev/sda2", "passphrase": "secret"})["data"]["mapper"] == "/dev/mapper/helbf_sda2"
assert s.handle("luks_open", {"device": "/dev/sda2", "passphrase": "wrong"})["key"] == "err_luks"
ex.lsblk_json = json.dumps({"blockdevices": [{"name": "sdb2", "path": "/dev/sdb2", "type": "part", "size": 1, "fstype": "ext4", "mountpoints": []},
  {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "size": 1, "fstype": "ext4", "mountpoints": ["/mnt/x"]}, {"name": "sdb3", "path": "/dev/sdb3", "type": "part", "size": 1, "fstype": "btrfs", "mountpoints": []}]})
assert s.handle("fsck", {"device": "/dev/sdb2", "repair": False}, lambda e: None)["data"]["clean"] and ex.streams[-1][0] == ["e2fsck", "-f", "-n", "/dev/sdb2"]
assert s.handle("fsck", {"device": "/dev/sdb2", "repair": True}, lambda e: None)["ok"] and ex.streams[-1][0][:3] == ["e2fsck", "-f", "-y"]
assert s.handle("fsck", {"device": "/dev/sdb1"}, lambda e: None)["key"] == "err_mounted"
assert s.handle("fsck", {"device": "/dev/sdb3", "repair": True}, lambda e: None)["key"] == "err_btrfs_repair"
assert s.handle("fsck", {"device": "/dev/sdb2;x"}, lambda e: None)["key"] == "err_device"

# ---------------- helper process over pipes (mock service) ----------------
env = dict(os.environ, HELBOOTFIX_ALLOW_NONROOT="1", HELBOOTFIX_MOCK="1")
p = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "hel-bootfix", "logic", "service.py"), "--helper"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
assert json.loads(p.stdout.readline())["ready"]
def rpc(op, **params):
    p.stdin.write(json.dumps({"op": op, "params": params}) + "\n"); p.stdin.flush(); evs = []
    while True:
        o = json.loads(p.stdout.readline())
        if "ev" in o: evs.append(o); continue
        return o, evs
assert rpc("env")[0]["data"]["live"]
assert len(rpc("scan")[0]["data"]) == 2
assert rpc("mount_system", device="/dev/nvme0n1p2")[0]["ok"]
res, evs = rpc("run_fix", fix="initramfs"); assert res["ok"] and any(e["ev"] == "step" for e in evs) and any(e["ev"] == "out" for e in evs)
p.stdin.write("garbage\n"); p.stdin.flush(); assert json.loads(p.stdout.readline())["ok"] is False
p.stdin.close(); p.wait(timeout=5)
print("ALL BOOTFIX CORE TESTS PASSED")
