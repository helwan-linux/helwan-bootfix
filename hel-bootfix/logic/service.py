"""
Privileged side of Helwan BootFix.

The GUI starts ONE root helper (`service.py --helper`, through sudo/pkexec) and
talks to it with JSON lines.  Every request is a named operation with validated
parameters; the helper builds the commands itself (argv lists, no shell).
Long operations stream events back: {"ev": "step"|"cmd"|"out", ...}.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from logic import core  # type: ignore
else:
    from . import core

from logic.core import (MOUNT_ROOT, ESP_PARTTYPE, ROOT_FS, SAFE_BIND_MOUNTS, PATH_ENV, ValidationError,
                        PlanError, Planner, validate_device, validate_subvol, validate_mapper)

SCAN_DIR = "/run/helbootfix/scan"


# --------------------------------------------------------------------------
# Executors
# --------------------------------------------------------------------------
class RealExec:
    def _env(self):
        return dict(os.environ, PATH=PATH_ENV, LC_ALL="C", LANG="C", HOME="/root")

    def capture(self, argv, input=None, timeout=60):
        try:
            p = subprocess.run(argv, capture_output=True, text=True, input=input, timeout=timeout, env=self._env())
            return p.returncode, p.stdout, p.stderr
        except FileNotFoundError:
            return 127, "", f"{argv[0]}: command not found"
        except subprocess.TimeoutExpired:
            return 124, "", "timeout"

    def stream(self, argv, input=None, timeout=900, emit=None):
        emit = emit or (lambda e: None)
        try:
            p = subprocess.Popen(argv, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                 env=self._env())
        except FileNotFoundError:
            emit({"ev": "out", "d": f"{argv[0]}: command not found"})
            return 127
        timer = threading.Timer(timeout, p.kill)
        timer.start()
        try:
            if input is not None:
                try:
                    p.stdin.write(input)
                    p.stdin.close()
                except OSError:
                    pass
            for line in p.stdout:
                emit({"ev": "out", "d": line.rstrip("\n")})
            return p.wait()
        finally:
            timer.cancel()


# --------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------
class Service:
    def __init__(self, ex=None):
        self.ex = ex or RealExec()
        self.target = None
        self.luks_opened = []
        self.fw_override = None

    # ---- environment ----------------------------------------------------
    def firmware(self):
        if self.fw_override:
            return self.fw_override
        return "uefi" if os.path.isdir("/sys/firmware/efi") else "bios"

    def is_live(self):
        try:
            cmd = open("/proc/cmdline").read()
        except OSError:
            cmd = ""
        return (os.path.exists("/run/archiso") or any(k in cmd for k in ("archiso", "boot=live", "casper", "rd.live.image", "misobasedir")))

    def lsblk(self):
        cols = "NAME,PATH,TYPE,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS,MODEL,PTTYPE,PARTTYPE,RM,RO"
        rc, out, err = self.ex.capture(["lsblk", "-J", "-b", "-o", cols])
        if rc != 0:
            rc, out, err = self.ex.capture(["lsblk", "-J", "-b", "-o", cols.replace("MOUNTPOINTS", "MOUNTPOINT")])
        return core.parse_lsblk(out) if rc == 0 else []

    def op_env(self, p):
        tools = {}
        for t in ("grub-install", "grub-mkconfig", "mkinitcpio", "efibootmgr", "os-prober", "cryptsetup",
                  "smartctl", "genfstab", "pacman", "e2fsck", "btrfs", "xfs_repair", "ntfsfix", "fsck.fat", "chpasswd"):
            tools[t] = shutil.which(t) is not None
        net = False
        try:
            for n in os.listdir("/sys/class/net"):
                if n != "lo" and open(f"/sys/class/net/{n}/operstate").read().strip() == "up":
                    net = True
        except OSError:
            pass
        return {"euid": os.geteuid(), "firmware": self.firmware(), "live": self.is_live(),
                "arch": platform.machine(), "kernel": platform.release(), "network": net, "tools": tools,
                "version": core.VERSION}

    # ---- disks ------------------------------------------------------------
    def op_disks(self, p):
        devs = self.lsblk()
        for d in devs:
            d["esp"] = d["parttype"] == ESP_PARTTYPE
        return devs

    def op_smart(self, p):
        dev = validate_device(p.get("device"))
        if not shutil.which("smartctl") and not isinstance(self.ex, RealExec):
            pass
        rc, out, err = self.ex.capture(["smartctl", "-H", dev], timeout=30)
        if rc == 127:
            return {"status": "unavailable", "text": ""}
        low = out.lower()
        status = "passed" if "passed" in low or "ok" in low.split("result:")[-1][:12] else \
                 "failed" if "failed" in low else "unknown"
        return {"status": status, "text": out.strip()}

    # ---- LUKS / LVM -------------------------------------------------------
    def op_luks_open(self, p):
        dev = validate_device(p.get("device"))
        name = validate_mapper(p.get("name") or "helbf_" + re.sub(r"[^A-Za-z0-9_-]", "_", os.path.basename(dev)))
        pw = p.get("passphrase") or ""
        if not pw or len(pw) > 512 or "\x00" in pw:
            raise ValidationError("err_password")
        rc, out, err = self.ex.capture(["cryptsetup", "open", "--type", "luks", dev, name, "--key-file=-"], input=pw)
        if rc != 0:
            raise PlanError("err_luks", (err or out).strip())
        self.luks_opened.append(name)
        self.ex.capture(["vgchange", "-ay"])
        return {"mapper": f"/dev/mapper/{name}"}

    def op_lvm_activate(self, p):
        rc, out, err = self.ex.capture(["vgchange", "-ay"])
        return {"output": (out + err).strip()}

    # ---- scanning installed systems --------------------------------------
    def _read_system(self, base):
        osr = core._read(os.path.join(base, "etc/os-release")) or core._read(os.path.join(base, "usr/lib/os-release"))
        if osr is None:
            return None
        info = core.parse_os_release(osr)
        kernels, _ = core.boot_files(base)
        return {"name": info.get("PRETTY_NAME") or info.get("NAME") or "Linux", "id": info.get("ID", ""),
                "has_fstab": os.path.exists(os.path.join(base, "etc/fstab")), "kernels": len(kernels),
                "hostname": (core._read(os.path.join(base, "etc/hostname")) or "").strip()}

    def _ro_opts(self, fstype):
        return {"ext4": "ro,noload", "ext3": "ro,noload", "xfs": "ro,norecovery,nouuid"}.get(fstype, "ro")

    def op_scan(self, p):
        found = []
        os.makedirs(SCAN_DIR, exist_ok=True)
        for i, d in enumerate(self.lsblk()):
            if d["type"] not in ("part", "lvm", "crypt", "disk") or d["fstype"] not in ROOT_FS:
                continue
            if d["mountpoints"] and MOUNT_ROOT in d["mountpoints"]:
                continue
            base, mounted_here, subvol = None, False, ""
            if d["mountpoints"]:
                base = d["mountpoints"][0]
                info = self._read_system(base)
                current = "/" in d["mountpoints"]
            else:
                current = False
                tmp = os.path.join(SCAN_DIR, str(i))
                os.makedirs(tmp, exist_ok=True)
                attempts = [("", self._ro_opts(d["fstype"])), ("", "ro")]
                if d["fstype"] == "btrfs":
                    attempts += [("@", "ro,subvol=@"), ("root", "ro,subvol=root")]
                info = None
                for sv, opts in attempts:
                    rc, _, _ = self.ex.capture(["mount", "-o", opts, d["path"], tmp])
                    if rc != 0:
                        continue
                    info = self._read_system(tmp)
                    self.ex.capture(["umount", tmp])
                    if info:
                        subvol = sv
                        break
                try:
                    os.rmdir(tmp)
                except OSError:
                    pass
            if info:
                found.append(dict(info, device=d["path"], fstype=d["fstype"], size=d["size"], label=d["label"],
                                  subvol=subvol, current=current, disk=d["disk"]))
        return found

    # ---- mounting a system -------------------------------------------------
    def _findfs(self, spec):
        kind, val = core.split_spec(spec)
        if kind == "PATH":
            return val if os.path.exists(val) else None
        if not kind:
            return None
        rc, out, _ = self.ex.capture(["findfs", f"{kind}={val}"])
        return out.strip() if rc == 0 and out.strip() else None

    def _mount(self, argv, target):
        rc, out, err = self.ex.capture(argv)
        if rc == 0:
            target["mounts"].append(argv[-1])
        return rc, (err or out).strip()

    def op_mount_system(self, p):
        dev = validate_device(p.get("device"))
        subvol = validate_subvol(p.get("subvol"))
        if self.target:
            self.op_unmount({})
        os.makedirs(MOUNT_ROOT, exist_ok=True)
        t = {"root": MOUNT_ROOT, "device": dev, "chroot": True, "mounts": [], "warnings": [],
             "resolv_backup": None, "esp_mount": None, "firmware": self.firmware(),
             "arch": platform.machine()}
        opts = "rw" + (f",subvol={subvol}" if subvol else "")
        rc, msg = self._mount(["mount", "-o", opts, dev, MOUNT_ROOT], t)
        if rc != 0:
            raise PlanError("err_mount", msg)
        if self._read_system(MOUNT_ROOT) is None:
            self._umount_all(t)
            raise PlanError("err_not_linux", dev)
        self.target = t
        t["family"] = core.detect_family(MOUNT_ROOT)
        # fstab-driven mounts (boot, ESP, /usr, /var)
        fstab = core.parse_fstab(core._read(os.path.join(MOUNT_ROOT, "etc/fstab")) or "")
        wanted = sorted((e for e in fstab if e["mount"] in SAFE_BIND_MOUNTS), key=lambda e: e["mount"].count("/"))
        for e in wanted:
            real = self._findfs(e["spec"])
            if not real:
                t["warnings"].append(f"{e['mount']}: device {e['spec']} not found")
                continue
            if not core.BLOCK_CHECK(real):
                continue
            where = os.path.join(MOUNT_ROOT, e["mount"].lstrip("/"))
            os.makedirs(where, exist_ok=True)
            mopts = [o for o in e["opts"].split(",") if re.fullmatch(r"subvol=[A-Za-z0-9_.@/-]+", o)]
            argv = ["mount"] + (["-o", ",".join(mopts)] if mopts else []) + [real, where]
            rc, msg = self._mount(argv, t)
            if rc != 0:
                t["warnings"].append(f"{e['mount']}: {msg}")
            elif e["fstype"] in ("vfat", "fat", "fat32") or e["mount"] in ("/boot/efi", "/efi"):
                t["esp_mount"] = e["mount"]
        if not t["esp_mount"]:
            t["esp_mount"] = self._detect_esp_mount(t)
        # API filesystems for chroot
        for b in ("dev", "dev/pts", "proc", "sys", "run"):
            where = os.path.join(MOUNT_ROOT, b)
            os.makedirs(where, exist_ok=True)
            self._mount(["mount", "--bind", "/" + b, where], t)
        if self.firmware() == "uefi" and os.path.isdir("/sys/firmware/efi/efivars"):
            where = os.path.join(MOUNT_ROOT, "sys/firmware/efi/efivars")
            if os.path.isdir(where):
                self._mount(["mount", "--bind", "/sys/firmware/efi/efivars", where], t)
        self._setup_resolv(t)
        return self._target_info()

    def _detect_esp_mount(self, t):
        for m in ("/boot/efi", "/efi", "/boot"):
            full = os.path.join(t["root"], m.lstrip("/"))
            if os.path.ismount(full) and os.path.isdir(os.path.join(full, "EFI")):
                return m
        return None

    def _setup_resolv(self, t):
        rp = os.path.join(t["root"], "etc/resolv.conf")
        try:
            ns = core._read("/etc/resolv.conf") or ""
            if not re.search(r"^nameserver\s+\S+", ns, re.M) or "127.0.0." in ns.split("nameserver")[1][:20]:
                ns = "nameserver 1.1.1.1\nnameserver 9.9.9.9\n"
            if os.path.islink(rp) or os.path.exists(rp):
                bak = rp + ".helbootfix"
                os.replace(rp, bak)
                t["resolv_backup"] = bak
            with open(rp, "w") as f:
                f.write(ns)
        except OSError as e:
            t["warnings"].append(f"resolv.conf: {e}")

    def _umount_all(self, t):
        self.ex.capture(["sync"])
        if t.get("resolv_backup"):
            rp = os.path.join(t["root"], "etc/resolv.conf")
            try:
                os.replace(t["resolv_backup"], rp)
            except OSError:
                pass
        for m in reversed(t["mounts"]):
            rc, _, _ = self.ex.capture(["umount", m])
            if rc != 0:
                self.ex.capture(["umount", "-l", m])
        t["mounts"] = []

    def op_unmount(self, p):
        t = self.target
        if t and t.get("mounts"):
            self._umount_all(t)
        self.target = None
        return {"unmounted": True}

    def op_close_all(self, p):
        self.op_unmount({})
        for name in self.luks_opened:
            self.ex.capture(["cryptsetup", "close", name])
        self.luks_opened = []
        return {}

    def op_use_current(self, p):
        if self.target:
            self.op_unmount({})
        t = {"root": "/", "device": None, "chroot": False, "mounts": [], "warnings": [],
             "resolv_backup": None, "esp_mount": None, "firmware": self.firmware(),
             "arch": platform.machine(), "family": core.detect_family("/")}
        t["esp_mount"] = self._detect_esp_mount(t)
        self.target = t
        return self._target_info()

    def _target_info(self):
        t = self.target
        if not t:
            return None
        sysinfo = self._read_system(t["root"]) or {}
        return {"root": t["root"], "device": t["device"], "chroot": t["chroot"], "family": t["family"],
                "esp_mount": t["esp_mount"], "warnings": t["warnings"], "name": sysinfo.get("name", ""),
                "kernels": core.boot_files(t["root"])[0]}

    def _need_target(self):
        if not self.target:
            raise PlanError("err_no_target")
        return self.target

    # ---- diagnosis -------------------------------------------------------
    def op_target(self, p):
        return self._target_info()

    def op_diagnose(self, p):
        t = self._need_target()
        root = t["root"]
        esp_dir = os.path.join(root, t["esp_mount"].lstrip("/")) if t.get("esp_mount") else None
        labels = None
        if t["firmware"] == "uefi":
            rc, out, _ = self.ex.capture(["efibootmgr", "-v"])
            if rc == 0:
                labels = [e["label"] for e in core.parse_efibootmgr(out)["entries"]]
        cache = {}

        def spec_exists(spec):
            if spec not in cache:
                cache[spec] = self._findfs(spec) is not None
            return cache[spec]
        osr = core.parse_os_release(core._read(os.path.join(root, "etc/os-release")) or "")
        ctx = {"firmware": t["firmware"], "esp_dir": esp_dir,
               "esp_mounted": bool(esp_dir) and (os.path.ismount(esp_dir) or root == "/"),
               "efi_labels": labels, "spec_exists": spec_exists, "distro_name": osr.get("NAME", "")}
        score, findings = core.diagnose(root, ctx)
        return {"score": score, "findings": findings, "info": self._target_info()}

    def op_users(self, p):
        t = self._need_target()
        return core.parse_passwd(core._read(os.path.join(t["root"], "etc/passwd")) or "")

    def op_efi_list(self, p):
        rc, out, err = self.ex.capture(["efibootmgr", "-v"])
        if rc != 0:
            raise PlanError("err_no_efi", (err or out).strip())
        return core.parse_efibootmgr(out)

    def op_chroot_cmd(self, p):
        t = self._need_target()
        return {"argv": ["chroot", t["root"], "/bin/bash"] if t["chroot"] else ["/bin/bash"]}

    # ---- plan execution ----------------------------------------------------
    def _planner(self):
        return Planner(self._need_target())

    def _build_plan(self, fid, opts):
        pl = self._planner()
        if fid == "initramfs":
            return pl.initramfs()
        if fid == "grub_config":
            return pl.grub_config(bool(opts.get("osprober")))
        if fid == "grub_install":
            return pl.grub_install(opts)
        if fid == "kernel":
            return pl.kernel(opts)
        if fid == "pacman":
            return pl.pacman(opts)
        if fid == "fstab":
            return pl.fstab()
        if fid == "password":
            return pl.password(opts)
        if fid == "mount_esp":
            return pl.mount_esp()
        if fid == "efi_delete":
            return pl.efi_delete(opts)
        if fid == "efi_first":
            rc, out, _ = self.ex.capture(["efibootmgr"])
            return pl.efi_first(opts, core.parse_efibootmgr(out)["order"])
        if fid == "recommended":
            return pl.recommended(set(opts.get("ids", [])), opts)
        raise PlanError("err_unknown_fix", fid)

    def op_preview(self, p):
        plan = self._build_plan(p.get("fix"), p.get("opts") or {})
        t = self.target
        return [core.step_to_text(s, t["root"]) for s in plan]

    def op_run_fix(self, p, emit=None):
        emit = emit or (lambda e: None)
        fid = p.get("fix")
        opts = p.get("opts") or {}
        plan = self._build_plan(fid, opts)
        t = self.target
        n = len(plan)
        for i, s in enumerate(plan, 1):
            emit({"ev": "step", "i": i, "n": n, "d": s["desc"]})
            if s["kind"] == "func":
                self._func(s["name"], s.get("args", {}), emit)
                continue
            argv = list(s["argv"])
            if s["chroot"] and t["chroot"]:
                argv = ["chroot", t["root"]] + argv
            emit({"ev": "cmd", "d": "$ " + " ".join(argv)})
            rc = self.ex.stream(argv, input=s.get("input"), timeout=s.get("timeout", 900), emit=emit)
            if rc != 0:
                if s.get("ignore_fail"):
                    emit({"ev": "out", "d": f"(exit code {rc}, continuing)"})
                else:
                    raise PlanError("err_step_failed", f"{s['desc']} (exit code {rc})")
        return {"steps": n}

    # ---- internal functions used by plans ---------------------------------
    def _func(self, name, args, emit):
        t = self._need_target()
        root = t["root"]
        if name == "backup_boot":
            d = os.path.join(root, "var/lib/helbootfix/backups", time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(d, exist_ok=True)
            for rel in ("etc/fstab", "etc/default/grub", "boot/grub/grub.cfg", "boot/grub2/grub.cfg"):
                src = os.path.join(root, rel)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(d, rel.replace("/", "_")))
            if t["firmware"] == "uefi":
                rc, out, _ = self.ex.capture(["efibootmgr", "-v"])
                if rc == 0:
                    with open(os.path.join(d, "efibootmgr.txt"), "w") as f:
                        f.write(out)
            emit({"ev": "out", "d": f"Backup saved in {d[len(root):] if root != '/' else d}"})
        elif name == "set_grub_default":
            path = os.path.join(root, "etc/default/grub")
            text = core._read(path) or ""
            key, value = args["key"], args["value"]
            if not re.fullmatch(r"[A-Z_]+", key) or not re.fullmatch(r"[A-Za-z0-9_.-]*", value):
                raise PlanError("err_unknown_fix", key)
            line = f"{key}={value}"
            pat = re.compile(rf"^#?\s*{key}=.*$", re.M)
            text = pat.sub(line, text, count=1) if pat.search(text) else text + ("\n" if text and not text.endswith("\n") else "") + line + "\n"
            with open(path, "w") as f:
                f.write(text)
            emit({"ev": "out", "d": f"/etc/default/grub: {line}"})
        elif name == "rm_file":
            rel = args["path"]
            if rel not in ("/var/lib/pacman/db.lck",):
                raise PlanError("err_unknown_fix", rel)
            if root == "/" and self.ex.capture(["pgrep", "-x", "pacman"])[0] == 0:
                raise PlanError("err_pacman_running")
            full = os.path.join(root, rel.lstrip("/"))
            if os.path.exists(full):
                os.remove(full)
                emit({"ev": "out", "d": f"Removed {rel}"})
            else:
                emit({"ev": "out", "d": "No lock file present"})
        elif name == "genfstab":
            rc, out, err = self.ex.capture(["genfstab", "-U", root])
            if rc != 0 or not out.strip():
                raise PlanError("err_no_genfstab", (err or "").strip())
            kept = []
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1].startswith(("/dev", "/proc", "/sys", "/run", "/etc/resolv")):
                    continue
                kept.append(line)
            if not any(len(l.split()) >= 2 and l.split()[1] == "/" for l in kept):
                raise PlanError("err_no_genfstab", "no root entry generated")
            with open(os.path.join(root, "etc/fstab"), "w") as f:
                f.write("# Generated by Helwan BootFix\n" + "\n".join(kept) + "\n")
            emit({"ev": "out", "d": f"/etc/fstab rewritten ({len(kept)} lines)"})
        elif name == "mount_esp":
            self._mount_esp(t, emit)
        else:
            raise PlanError("err_unknown_fix", name)

    def _mount_esp(self, t, emit):
        if t.get("esp_mount") and (t["root"] == "/" or os.path.ismount(os.path.join(t["root"], t["esp_mount"].lstrip("/")))):
            emit({"ev": "out", "d": f"ESP already mounted at {t['esp_mount']}"})
            return
        devs = self.lsblk()
        root_disk = next((d["disk"] for d in devs if d["path"] == t.get("device")), None)
        cands = [d for d in devs if d["parttype"] == ESP_PARTTYPE and d["fstype"] in ("vfat", "fat", "")]
        if not cands:
            raise PlanError("err_no_esp")
        cands.sort(key=lambda d: d["disk"] != root_disk)
        esp = cands[0]
        mp = "/efi" if os.path.isdir(os.path.join(t["root"], "efi")) else "/boot/efi"
        where = os.path.join(t["root"], mp.lstrip("/"))
        os.makedirs(where, exist_ok=True)
        rc, msg = self._mount(["mount", esp["path"], where], t)
        if rc != 0:
            raise PlanError("err_mount", msg)
        t["esp_mount"] = mp
        emit({"ev": "out", "d": f"Mounted {esp['path']} at {mp}"})

    # ---- filesystem check (works on unmounted partitions only) ------------
    def op_fsck(self, p, emit=None):
        emit = emit or (lambda e: None)
        dev = validate_device(p.get("device"))
        repair = bool(p.get("repair"))
        node = next((d for d in self.lsblk() if d["path"] == dev), None)
        if not node or not node["fstype"]:
            raise PlanError("err_no_fs")
        if node["mountpoints"]:
            raise PlanError("err_mounted", ", ".join(node["mountpoints"]))
        fs = node["fstype"]
        table = {
            "ext2": (["e2fsck", "-f", "-n"], ["e2fsck", "-f", "-y"]), "ext3": (["e2fsck", "-f", "-n"], ["e2fsck", "-f", "-y"]),
            "ext4": (["e2fsck", "-f", "-n"], ["e2fsck", "-f", "-y"]),
            "xfs": (["xfs_repair", "-n"], ["xfs_repair"]),
            "vfat": (["fsck.fat", "-n"], ["fsck.fat", "-a"]),
            "ntfs": (["ntfsfix", "-n"], ["ntfsfix", "-d"]),
            "f2fs": (["fsck.f2fs", "--dry-run"], ["fsck.f2fs", "-f"]),
            "btrfs": (["btrfs", "check", "--readonly"], None),
        }
        if fs not in table:
            raise PlanError("err_fs_unsupported", fs)
        chk, rep = table[fs]
        cmd = rep if repair else chk
        if cmd is None:
            raise PlanError("err_btrfs_repair")
        argv = cmd + [dev]
        emit({"ev": "step", "i": 1, "n": 1, "d": f"{'Repair' if repair else 'Check'} {dev} ({fs})"})
        emit({"ev": "cmd", "d": "$ " + " ".join(argv)})
        rc = self.ex.stream(argv, timeout=3600, emit=emit)
        okcodes = (0, 1, 2) if fs.startswith("ext") else (0,)
        if rc not in okcodes:
            raise PlanError("err_fsck", f"exit code {rc}")
        return {"rc": rc, "clean": rc == 0}

    # ---- dispatcher --------------------------------------------------------
    def handle(self, op, params, emit=None):
        try:
            fn = getattr(self, "op_" + op, None)
            if not fn or op.startswith("_"):
                return {"ok": False, "error": f"unknown operation: {op}"}
            if op in ("run_fix", "fsck"):
                data = fn(params, emit)
            else:
                data = fn(params)
            return {"ok": True, "data": data}
        except (ValidationError, PlanError) as e:
            return {"ok": False, "error": str(e), "key": e.key, "detail": e.detail}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "timeout", "key": "err_timeout"}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# --------------------------------------------------------------------------
# Demo service (no root, nothing touched)
# --------------------------------------------------------------------------
class MockService:
    def __init__(self):
        self.target = None
        self.fixed = set()
        self.delay = 0.12

    def handle(self, op, params, emit=None):
        emit = emit or (lambda e: None)
        try:
            return {"ok": True, "data": getattr(self, "op_" + op)(params, emit)}
        except (ValidationError, PlanError) as e:
            return {"ok": False, "error": str(e), "key": e.key, "detail": e.detail}
        except AttributeError:
            return {"ok": False, "error": f"unknown operation: {op}"}

    def op_env(self, p, e):
        return {"euid": 0, "firmware": "uefi", "live": True, "arch": "x86_64", "kernel": "6.12.1-demo",
                "network": True, "version": core.VERSION,
                "tools": {t: True for t in ("grub-install", "mkinitcpio", "efibootmgr", "os-prober", "cryptsetup", "smartctl", "genfstab")}}

    def op_disks(self, p, e):
        def n(name, typ, size, fs="", label="", mp=None, model="", depth=1, disk="/dev/nvme0n1", pt=""):
            return {"name": name, "path": "/dev/" + name, "type": typ, "size": size, "fstype": fs, "label": label, "uuid": "",
                    "mountpoints": mp or [], "model": model, "pttype": "gpt", "parttype": pt, "rm": False, "ro": False,
                    "depth": depth, "disk": "/dev/" + disk.split("/")[-1], "esp": pt == core.ESP_PARTTYPE}
        return [n("nvme0n1", "disk", 512110190592, model="Samsung SSD 980", depth=0, disk="nvme0n1"),
                n("nvme0n1p1", "part", 536870912, "vfat", "EFI", pt=core.ESP_PARTTYPE, disk="nvme0n1"),
                n("nvme0n1p2", "part", 214748364800, "ext4", "Helwan", disk="nvme0n1"),
                n("nvme0n1p3", "part", 8589934592, "swap", "", disk="nvme0n1"),
                n("sda", "disk", 1000204886016, model="WDC WD10EZEX", depth=0, disk="sda"),
                n("sda1", "part", 500107862016, "btrfs", "Data", disk="sda"),
                n("sda2", "part", 100000000000, "crypto_LUKS", "", disk="sda")]

    def op_smart(self, p, e):
        return {"status": "passed" if "sda" not in p.get("device", "") else "failed", "text": "SMART overall-health: demo"}

    def op_scan(self, p, e):
        time.sleep(self.delay * 3)
        return [
            {"device": "/dev/nvme0n1p2", "fstype": "ext4", "size": 214748364800, "label": "Helwan", "name": "Helwan Linux",
             "id": "helwan", "subvol": "", "current": False, "has_fstab": True, "kernels": 1, "hostname": "helwan-pc", "disk": "/dev/nvme0n1"},
            {"device": "/dev/sda1", "fstype": "btrfs", "size": 500107862016, "label": "Data", "name": "Arch Linux",
             "id": "arch", "subvol": "@", "current": False, "has_fstab": True, "kernels": 2, "hostname": "archbox", "disk": "/dev/sda"}]

    def op_luks_open(self, p, e):
        if p.get("passphrase") != "demo":
            raise PlanError("err_luks", "No key available with this passphrase.")
        return {"mapper": "/dev/mapper/helbf_sda2"}

    def op_lvm_activate(self, p, e):
        return {"output": ""}

    def _info(self):
        return {"root": core.MOUNT_ROOT, "device": self.target["device"], "chroot": True, "family": "arch",
                "esp_mount": "/boot/efi" if "mount_esp" in self.fixed or "esp" not in self.target else None,
                "warnings": [], "name": self.target["name"], "kernels": ["linux"]}

    def op_mount_system(self, p, e):
        time.sleep(self.delay * 2)
        self.target = {"device": p["device"], "name": "Helwan Linux" if "nvme" in p["device"] else "Arch Linux", "esp": 1}
        self.fixed = set()
        return self._info()

    def op_use_current(self, p, e):
        self.target = {"device": None, "name": "Current system (demo)"}
        return self._info()

    def op_unmount(self, p, e):
        self.target = None
        return {"unmounted": True}

    op_close_all = op_unmount
    op_target = lambda self, p, e: self._info() if self.target else None

    def op_diagnose(self, p, e):
        if not self.target:
            raise PlanError("err_no_target")
        F = []

        def add(level, key, fix=None, **a):
            F.append({"level": level, "key": key, "args": a, "fix": fix})
        add("ok", "d_kernel_ok", n=1)
        if "initramfs" in self.fixed:
            add("ok", "d_initramfs_ok")
        else:
            add("bad", "d_no_initramfs", "initramfs", kernel="linux")
        if "grub_config" in self.fixed or "grub_install" in self.fixed:
            add("ok", "d_grubcfg_ok")
        else:
            add("warn", "d_grubcfg_stale", "grub_config", kernel="linux")
        if "mount_esp" in self.fixed or "grub_install" in self.fixed:
            add("ok", "d_efi_loader_ok") if "grub_install" in self.fixed else add("bad", "d_no_efi_loader", "grub_install")
        else:
            add("warn", "d_esp_not_mounted", "mount_esp")
        add("ok", "d_fstab_ok")
        if "pacman" not in self.fixed:
            add("warn", "d_pacman_lock", "pacman")
        score = 100 - sum({"bad": 25, "warn": 8, "ok": 0}[f["level"]] for f in F)
        return {"score": max(0, score), "findings": F, "info": self._info()}

    def op_users(self, p, e):
        return [{"name": "root", "uid": 0, "home": "/root", "shell": "/bin/bash"},
                {"name": "saeed", "uid": 1000, "home": "/home/saeed", "shell": "/bin/bash"}]

    def op_efi_list(self, p, e):
        return {"current": "0001", "order": ["0001", "0000", "0002"], "entries": [
            {"num": "0001", "active": True, "label": "Helwan", "path": "HD(1,GPT)/File(\\EFI\\Helwan\\grubx64.efi)"},
            {"num": "0000", "active": True, "label": "Windows Boot Manager", "path": "HD(1,GPT)/File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)"},
            {"num": "0002", "active": False, "label": "UEFI: USB Flash", "path": "PciRoot(0x0)/USB(1,0)"}]}

    def op_chroot_cmd(self, p, e):
        return {"argv": ["chroot", core.MOUNT_ROOT, "/bin/bash"]}

    def op_preview(self, p, e):
        return [f"# demo preview for {p.get('fix')}"]

    def op_run_fix(self, p, e):
        fid = p.get("fix")
        if fid == "password" and not p.get("opts", {}).get("password"):
            raise ValidationError("err_password")
        ids = p.get("opts", {}).get("ids", []) if fid == "recommended" else [fid]
        script = {"initramfs": ["mkinitcpio -P", "==> Building image from preset: /etc/mkinitcpio.d/linux.preset: 'default'",
                                "  -> Running build hook: [base]", "  -> Running build hook: [udev]", "==> Image generation successful"],
                  "grub_install": ["grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=Helwan",
                                   "Installing for x86_64-efi platform.", "Installation finished. No error reported."],
                  "grub_config": ["grub-mkconfig -o /boot/grub/grub.cfg", "Generating grub configuration file ...",
                                  "Found linux image: /boot/vmlinuz-linux", "Found initrd image: /boot/initramfs-linux.img", "done"],
                  "pacman": ["pacman-key --init", "gpg: keybox created", "pacman-key --populate", "==> Updating trust database..."],
                  "mount_esp": ["Mounted /dev/nvme0n1p1 at /boot/efi"]}
        n = len(ids)
        for i, fid2 in enumerate(ids, 1):
            e({"ev": "step", "i": i, "n": n, "d": fid2})
            for line in script.get(fid2, [f"demo: {fid2} done"]):
                time.sleep(self.delay)
                e({"ev": "cmd" if line.startswith(("mkinitcpio", "grub-", "pacman-")) else "out", "d": ("$ " + line) if line.startswith(("mkinitcpio", "grub-", "pacman-")) else line})
            self.fixed.add(fid2)
        return {"steps": n}

    def op_fsck(self, p, e):
        e({"ev": "step", "i": 1, "n": 1, "d": f"Check {p['device']}"})
        for l in ("Pass 1: Checking inodes, blocks, and sizes", "Pass 2: Checking directory structure", "Pass 5: Checking group summary information", "Helwan: 123456/13107200 files, 4310231/52428800 blocks"):
            time.sleep(self.delay)
            e({"ev": "out", "d": l})
        return {"rc": 0, "clean": True}


# --------------------------------------------------------------------------
# Clients
# --------------------------------------------------------------------------
class LocalClient:
    def __init__(self, service):
        self.service = service
        self.lock = threading.Lock()

    def start(self):
        return {"ok": True}

    def call(self, op, on_event=None, **params):
        with self.lock:
            return self.service.handle(op, params, on_event) if on_event else self.service.handle(op, params)

    def close(self):
        try:
            self.service.handle("close_all", {})
        except Exception:
            pass


class HelperClient:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()

    def _candidates(self):
        script = os.path.abspath(__file__)
        base = [sys.executable, script, "--helper"]
        c = []
        sudo, pk = shutil.which("sudo"), shutil.which("pkexec")
        if sudo and subprocess.run([sudo, "-n", "true"], capture_output=True).returncode == 0:
            c.append([sudo, "-n"] + base)  # passwordless sudo (typical for live ISOs)
        if pk:
            c.append([pk] + base)
        return c

    def start(self):
        cands = self._candidates()
        if not cands:
            return {"ok": False, "error": "no_privilege_tool", "key": "err_no_priv"}
        last = ""
        for argv in cands:
            try:
                self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True, bufsize=1)
                line = self.proc.stdout.readline()
                if line:
                    hello = json.loads(line)
                    if hello.get("ready"):
                        return {"ok": True, "data": hello}
                rc = self.proc.poll()
                last = "cancelled" if rc in (126, 127) else (self.proc.stderr.read() or "").strip()
            except Exception as e:
                last = str(e)
        return {"ok": False, "error": last or "helper_failed", "key": "err_cancelled" if last == "cancelled" else "err_helper"}

    def call(self, op, on_event=None, **params):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return {"ok": False, "error": "disconnected", "key": "err_disconnected"}
            try:
                self.proc.stdin.write(json.dumps({"op": op, "params": params}) + "\n")
                self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        return {"ok": False, "error": "disconnected", "key": "err_disconnected"}
                    obj = json.loads(line)
                    if "ev" in obj:
                        if on_event:
                            on_event(obj)
                        continue
                    return obj
            except Exception as e:
                return {"ok": False, "error": str(e)}

    def close(self):
        try:
            self.call("close_all")
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def helper_main(service=None):
    if os.geteuid() != 0 and not os.environ.get("HELBOOTFIX_ALLOW_NONROOT"):
        sys.stderr.write("helper must run as root\n")
        sys.exit(2)
    service = service or (MockService() if os.environ.get("HELBOOTFIX_MOCK") else Service())
    out = sys.stdout

    def send(obj):
        out.write(json.dumps(obj) + "\n")
        out.flush()
    send({"ready": True, "version": core.VERSION, "uid": os.geteuid()})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = service.handle(str(req.get("op", "")), req.get("params") or {}, send)
        except Exception as e:
            resp = {"ok": False, "error": f"bad request: {e}"}
        send(resp)
    service.handle("close_all", {})


if __name__ == "__main__":
    if "--helper" in sys.argv:
        helper_main()
