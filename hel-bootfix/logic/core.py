"""
Helwan BootFix core (no Qt, no root needed to import).

* validation of every value that ends up in a root command
* parsers for lsblk / fstab / os-release / efibootmgr / passwd
* "planners": turn a named repair into a list of steps (argv lists, never shell strings)
* `diagnose()`: look at a mounted system and list what is wrong
"""
import json
import os
import re
import stat

VERSION = "2.0.0"
MOUNT_ROOT = "/mnt/helbootfix"
ESP_PARTTYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
ROOT_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "jfs", "reiserfs"}
SAFE_BIND_MOUNTS = ("/boot", "/boot/efi", "/efi", "/usr", "/var")
KERNEL_PKGS = ("linux", "linux-lts", "linux-zen", "linux-hardened", "linux-rt")
PATH_ENV = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class ValidationError(ValueError):
    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


class PlanError(ValueError):
    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
_DEV_RE = re.compile(r"^/dev/[A-Za-z0-9][A-Za-z0-9/_.:+-]{0,60}$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_BOOTID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_BOOTNUM_RE = re.compile(r"^[0-9A-Fa-f]{4}$")
_SUBVOL_RE = re.compile(r"^[A-Za-z0-9_.@/-]{1,80}$")
_MAPPER_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _is_block(path):
    try:
        return stat.S_ISBLK(os.stat(path).st_mode)
    except OSError:
        return False


BLOCK_CHECK = _is_block  # replaced in tests / demo


def validate_device(path):
    path = (path or "").strip()
    if not _DEV_RE.match(path) or ".." in path:
        raise ValidationError("err_device", path)
    if not BLOCK_CHECK(path):
        raise ValidationError("err_device", path)
    return path


def validate_user(name):
    if not _USER_RE.match(name or ""):
        raise ValidationError("err_user", name or "")
    return name


def validate_password(pw):
    if not pw or "\n" in pw or "\r" in pw or "\x00" in pw or len(pw) > 200:
        raise ValidationError("err_password")
    return pw


def validate_bootid(v):
    v = (v or "").strip() or "Helwan"
    if not _BOOTID_RE.match(v):
        raise ValidationError("err_bootid", v)
    return v


def validate_bootnum(v):
    if not _BOOTNUM_RE.match(v or ""):
        raise ValidationError("err_bootnum", v or "")
    return v.upper()


def validate_subvol(v):
    v = (v or "").strip()
    if not v:
        return ""
    if not _SUBVOL_RE.match(v) or ".." in v:
        raise ValidationError("err_subvol", v)
    return v


def validate_mapper(v):
    if not _MAPPER_RE.match(v or ""):
        raise ValidationError("err_mapper", v or "")
    return v


def human_size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# --------------------------------------------------------------------------
# Parsers
# --------------------------------------------------------------------------
def parse_lsblk(text):
    """Flatten `lsblk -J` output. Each node gets depth and its top-level disk."""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        return []
    out = []

    def walk(nodes, depth, disk):
        for n in nodes or []:
            mp = n.get("mountpoints")
            if mp is None:
                mp = [n.get("mountpoint")]
            mp = [m for m in mp if m]
            path = n.get("path") or ("/dev/" + n.get("name", ""))
            top = disk or path
            try:
                size = int(n.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            out.append({
                "name": n.get("name", ""), "path": path, "type": n.get("type", ""),
                "size": size, "fstype": n.get("fstype") or "", "label": n.get("label") or "",
                "uuid": n.get("uuid") or "", "mountpoints": mp, "model": (n.get("model") or "").strip(),
                "pttype": n.get("pttype") or "", "parttype": (n.get("parttype") or "").lower(),
                "rm": bool(n.get("rm")), "ro": bool(n.get("ro")), "depth": depth, "disk": top,
            })
            walk(n.get("children"), depth + 1, top)
    walk(data.get("blockdevices"), 0, None)
    return out


def parse_os_release(text):
    d = {}
    for line in (text or "").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def parse_fstab(text):
    entries = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        p = s.split()
        if len(p) < 3:
            continue
        p = [x.replace("\\040", " ") for x in p]
        entries.append({"spec": p[0], "mount": p[1], "fstype": p[2],
                        "opts": p[3] if len(p) > 3 else "defaults",
                        "dump": p[4] if len(p) > 4 else "0", "pass": p[5] if len(p) > 5 else "0"})
    return entries


_SPEC_RE = re.compile(r"^(UUID|LABEL|PARTUUID|PARTLABEL)=(.+)$")


def split_spec(spec):
    """'UUID=abc' -> ('UUID','abc'); '/dev/sda1' -> ('PATH','/dev/sda1'); else (None,None)."""
    m = _SPEC_RE.match(spec or "")
    if m:
        return m.group(1), m.group(2).strip('"')
    if (spec or "").startswith("/dev/"):
        return "PATH", spec
    return None, None


def parse_efibootmgr(text):
    info = {"current": "", "order": [], "entries": []}
    for line in (text or "").splitlines():
        if line.startswith("BootCurrent:"):
            info["current"] = line.split(":", 1)[1].strip()
        elif line.startswith("BootOrder:"):
            info["order"] = [x for x in line.split(":", 1)[1].strip().split(",") if x]
        else:
            m = re.match(r"^Boot([0-9A-Fa-f]{4})(\*?)\s+(.*)$", line)
            if m:
                label, _, path = m.group(3).partition("\t")
                info["entries"].append({"num": m.group(1).upper(), "active": bool(m.group(2)),
                                        "label": label.strip(), "path": path.strip()})
    return info


def parse_passwd(text):
    users = []
    for line in (text or "").splitlines():
        p = line.split(":")
        if len(p) < 7:
            continue
        try:
            uid = int(p[2])
        except ValueError:
            continue
        shell = p[6].strip()
        if (uid == 0 or 1000 <= uid < 60000) and not shell.endswith(("nologin", "false")):
            users.append({"name": p[0], "uid": uid, "home": p[5], "shell": shell})
    users.sort(key=lambda u: u["uid"])
    return users


# --------------------------------------------------------------------------
# Target description helpers
# --------------------------------------------------------------------------
def detect_family(root):
    def has(*rels):
        return any(os.path.exists(os.path.join(root, r)) for r in rels)
    if has("usr/bin/pacman"):
        return "arch"
    if has("usr/bin/apt-get", "usr/bin/dpkg"):
        return "debian"
    if has("usr/bin/dnf", "usr/bin/rpm", "usr/bin/yum"):
        return "fedora"
    return "unknown"


def tool_in(root, name):
    for d in ("usr/sbin", "usr/bin", "sbin", "bin", "usr/local/sbin", "usr/local/bin"):
        if os.path.exists(os.path.join(root, d, name)):
            return True
    return False


def boot_files(root):
    """Return (kernels, initramfs_by_kernel) found in <root>/boot."""
    boot = os.path.join(root, "boot")
    try:
        names = sorted(os.listdir(boot))
    except OSError:
        return [], {}
    kernels = [n[len("vmlinuz-"):] for n in names if n.startswith("vmlinuz-")]
    initrd = {}
    for k in kernels:
        for cand in (f"initramfs-{k}.img", f"initrd.img-{k}", f"initramfs-{k}", f"initrd-{k}.img"):
            if cand in names:
                initrd[k] = cand
                break
    return kernels, initrd


# --------------------------------------------------------------------------
# Planners -> list of steps
# --------------------------------------------------------------------------
def _run(desc, argv, chroot=True, input=None, secret=False, ignore_fail=False, timeout=900):
    return {"kind": "run", "desc": desc, "argv": list(argv), "chroot": chroot, "input": input,
            "secret": secret, "ignore_fail": ignore_fail, "timeout": timeout}


def _func(desc, name, **args):
    return {"kind": "func", "desc": desc, "name": name, "args": args}


class Planner:
    """Builds repair plans for one target.  `t` is the service's target dict:
    root, chroot, family, firmware, arch, esp_mount, boot_disk."""

    def __init__(self, t):
        self.t = t
        self.root = t["root"]
        self.in_chroot = t.get("chroot", True)

    def has(self, tool):
        return tool_in(self.root, tool)

    def _first(self, *names):
        for n in names:
            if self.has(n):
                return n
        return None

    # ---- generic pieces
    def backup(self):
        return _func("Backup fstab, GRUB config and EFI entries", "backup_boot")

    def mkconfig_steps(self, osprober=False):
        steps = []
        fam = self.t["family"]
        if osprober:
            steps.append(_func("Enable detection of other operating systems", "set_grub_default",
                               key="GRUB_DISABLE_OS_PROBER", value="false"))
        if fam == "debian" and self.has("update-grub"):
            steps.append(_run("Regenerate GRUB menu", ["update-grub"], self.in_chroot))
            return steps
        tool = self._first("grub-mkconfig", "grub2-mkconfig")
        if not tool:
            raise PlanError("err_no_grub_tool")
        out = "/boot/grub/grub.cfg"
        if tool == "grub2-mkconfig" and os.path.isdir(os.path.join(self.root, "boot/grub2")):
            out = "/boot/grub2/grub.cfg"
        steps.append(_run("Regenerate GRUB menu", [tool, "-o", out], self.in_chroot))
        return steps

    def initramfs(self):
        fam = self.t["family"]
        if self.has("mkinitcpio") and fam in ("arch", "unknown"):
            return [self.backup(), _run("Rebuild initramfs (all kernels)", ["mkinitcpio", "-P"], self.in_chroot)]
        if self.has("update-initramfs"):
            return [self.backup(), _run("Rebuild initramfs (all kernels)", ["update-initramfs", "-u", "-k", "all"], self.in_chroot)]
        if self.has("dracut"):
            return [self.backup(), _run("Rebuild initramfs (all kernels)", ["dracut", "--regenerate-all", "--force"], self.in_chroot)]
        if self.has("mkinitcpio"):
            return [self.backup(), _run("Rebuild initramfs (all kernels)", ["mkinitcpio", "-P"], self.in_chroot)]
        raise PlanError("err_no_initramfs_tool")

    def grub_config(self, osprober=False):
        return [self.backup()] + self.mkconfig_steps(osprober)

    def grub_install(self, opts):
        opts = opts or {}
        fw = opts.get("mode") or self.t["firmware"]
        if fw not in ("uefi", "bios"):
            raise PlanError("err_mode")
        tool = self._first("grub-install", "grub2-install")
        if not tool:
            raise PlanError("err_no_grub_tool")
        steps = [self.backup()]
        arch = self.t.get("arch", "x86_64")
        if fw == "uefi":
            target = {"x86_64": "x86_64-efi", "i686": "i386-efi", "i386": "i386-efi",
                      "aarch64": "arm64-efi"}.get(arch)
            if not target:
                raise PlanError("err_arch", arch)
            esp = self.t.get("esp_mount")
            if not esp:
                steps.append(_func("Find and mount the EFI System Partition", "mount_esp"))
                esp = "/boot/efi"
            bid = validate_bootid(opts.get("bootloader_id"))
            argv = [tool, f"--target={target}", f"--efi-directory={esp}", f"--bootloader-id={bid}", "--recheck"]
            if opts.get("removable"):
                argv.append("--removable")
            steps.append(_run("Install GRUB for UEFI", argv, self.in_chroot))
        else:
            if arch not in ("x86_64", "i686", "i386"):
                raise PlanError("err_arch", arch)
            disk = validate_device(opts.get("disk"))
            steps.append(_run(f"Install GRUB to {disk} (BIOS)", [tool, "--target=i386-pc", "--recheck", disk],
                              self.in_chroot))
        steps += self.mkconfig_steps(bool(opts.get("osprober")))
        return steps

    def kernel(self, opts):
        if self.t["family"] != "arch":
            raise PlanError("err_unsupported_family", self.t["family"])
        pkgs = [p for p in (opts or {}).get("packages", []) if p in KERNEL_PKGS]
        if not pkgs:
            raise PlanError("err_no_kernel_pkg")
        pkgs += [p + "-headers" for p in pkgs if (opts or {}).get("headers")]
        return [self.backup(),
                _run("Reinstall kernel package(s): " + ", ".join(pkgs), ["pacman", "-S", "--noconfirm"] + pkgs,
                     self.in_chroot, timeout=1800),
                _run("Rebuild initramfs", ["mkinitcpio", "-P"], self.in_chroot, ignore_fail=True)]

    def pacman(self, opts):
        if self.t["family"] != "arch":
            raise PlanError("err_unsupported_family", self.t["family"])
        steps = [_func("Remove stale pacman lock", "rm_file", path="/var/lib/pacman/db.lck"),
                 _run("Initialise the keyring", ["pacman-key", "--init"], self.in_chroot),
                 _run("Populate the keyring", ["pacman-key", "--populate"], self.in_chroot, timeout=1200),
                 _run("Refresh package databases", ["pacman", "-Syy", "--noconfirm"], self.in_chroot, timeout=1200),
                 _run("Verify package database", ["pacman", "-Dk"], self.in_chroot, ignore_fail=True)]
        if (opts or {}).get("upgrade"):
            steps.append(_run("Full system upgrade", ["pacman", "-Syu", "--noconfirm"], self.in_chroot, timeout=3600))
        return steps

    def fstab(self):
        return [self.backup(), _func("Regenerate /etc/fstab from the mounted partitions", "genfstab")]

    def password(self, opts):
        user = validate_user((opts or {}).get("user"))
        pw = validate_password((opts or {}).get("password"))
        steps = [_run(f"Set new password for {user}", ["chpasswd"], self.in_chroot, input=f"{user}:{pw}\n", secret=True)]
        if (opts or {}).get("unlock", True):
            steps.append(_run("Unlock the account", ["passwd", "-u", user], self.in_chroot, ignore_fail=True))
            steps.append(_run("Reset failed-login counter", ["faillock", "--user", user, "--reset"],
                              self.in_chroot, ignore_fail=True))
        return steps

    def efi_delete(self, opts):
        num = validate_bootnum((opts or {}).get("num"))
        return [_run(f"Delete boot entry {num}", ["efibootmgr", "-B", "-b", num], False)]

    def efi_first(self, opts, current_order):
        num = validate_bootnum((opts or {}).get("num"))
        order = [num] + [o for o in (x.upper() for x in current_order) if o != num]
        return [_run(f"Make entry {num} boot first", ["efibootmgr", "-o", ",".join(order)], False)]

    def mount_esp(self):
        return [_func("Find and mount the EFI System Partition", "mount_esp")]

    def recommended(self, fix_ids, opts=None):
        """Combine several finding fixes into one ordered plan without repeats."""
        opts = opts or {}
        order = ["mount_esp", "pacman", "kernel", "initramfs", "grub_install", "grub_config"]
        steps, seen_backup = [], False
        for fid in [f for f in order if f in fix_ids]:
            if fid == "mount_esp":
                part = self.mount_esp()
            elif fid == "pacman":
                part = self.pacman({})
            elif fid == "kernel":
                part = self.kernel(opts.get("kernel", {"packages": ["linux"]}))
            elif fid == "initramfs":
                part = self.initramfs()
            elif fid == "grub_install":
                part = self.grub_install(opts.get("grub", {}))
            else:
                part = self.grub_config(opts.get("osprober", False))
            for s in part:
                if s.get("name") == "backup_boot":
                    if seen_backup:
                        continue
                    seen_backup = True
                if s["kind"] == "run" and steps and s["argv"] == steps[-1].get("argv") and s["chroot"] == steps[-1].get("chroot"):
                    continue
                steps.append(s)
        # a full grub_install already regenerates the config; drop the duplicate tail
        seen, dedup = set(), []
        for s in steps:
            key = (s["kind"], tuple(s.get("argv", [])), s.get("name"))
            if s["kind"] == "run" and key in seen:
                continue
            seen.add(key)
            dedup.append(s)
        return dedup


def step_to_text(step, root=None):
    if step["kind"] == "func":
        return f"# {step['desc']}"
    argv = " ".join(_q(a) for a in step["argv"])
    pre = f"chroot {root or MOUNT_ROOT} " if step.get("chroot") else ""
    return f"{pre}{argv}"


def _q(a):
    return a if re.fullmatch(r"[\w@%+=:,./-]+", a) else "'" + a.replace("'", "'\\''") + "'"


# --------------------------------------------------------------------------
# Diagnosis
# --------------------------------------------------------------------------
def _read(path, limit=2_000_000):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return None


def _usage(path):
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return int(100 * (total - free) / total) if total else 0
    except OSError:
        return 0


def esp_has_bootloader(esp_dir):
    efi = os.path.join(esp_dir, "EFI")
    try:
        for d in os.listdir(efi):
            for dirpath, _, files in os.walk(os.path.join(efi, d)):
                if any(f.lower().endswith(".efi") for f in files):
                    return True
    except OSError:
        pass
    return False


def diagnose(root, ctx):
    """Return (score, findings).  ctx keys: firmware, esp_dir, esp_mounted,
    efi_labels (list|None), spec_exists (callable), distro_name."""
    F = []

    def add(level, key, fix=None, **args):
        F.append({"level": level, "key": key, "args": args, "fix": fix})

    kernels, initrd = boot_files(root)
    fam = detect_family(root)
    if not kernels:
        add("bad", "d_no_kernel", "kernel" if fam == "arch" else None)
    else:
        add("ok", "d_kernel_ok", n=len(kernels))
        missing = [k for k in kernels if k not in initrd]
        for k in missing:
            add("bad", "d_no_initramfs", "initramfs", kernel=k)
        if not missing:
            add("ok", "d_initramfs_ok")

    cfg = None
    for rel in ("boot/grub/grub.cfg", "boot/grub2/grub.cfg"):
        cfg = _read(os.path.join(root, rel))
        if cfg is not None:
            break
    if cfg is None:
        add("bad", "d_no_grubcfg", "grub_config")
    else:
        stale = [k for k in kernels if f"vmlinuz-{k}" not in cfg and f"initrd.img-{k}" not in cfg]
        if stale and kernels:
            add("warn", "d_grubcfg_stale", "grub_config", kernel=stale[0])
        else:
            add("ok", "d_grubcfg_ok")

    fw = ctx.get("firmware", "bios")
    if fw == "uefi":
        esp = ctx.get("esp_dir")
        if not esp or not ctx.get("esp_mounted"):
            add("warn", "d_esp_not_mounted", "mount_esp")
        elif not esp_has_bootloader(esp):
            add("bad", "d_no_efi_loader", "grub_install")
        else:
            add("ok", "d_efi_loader_ok")
        labels = ctx.get("efi_labels")
        name = (ctx.get("distro_name") or "").lower()
        if labels is not None:
            low = [l.lower() for l in labels]
            if not low:
                add("bad", "d_no_efi_entry", "grub_install")
            elif name and not any(name.split()[0] in l or "grub" in l or "helwan" in l for l in low):
                add("warn", "d_no_efi_entry_distro", "grub_install")
            else:
                add("ok", "d_efi_entry_ok")
    else:
        add("ok", "d_bios_mode")

    fstab = _read(os.path.join(root, "etc/fstab"))
    if fstab is None:
        add("bad", "d_no_fstab", "fstab")
    else:
        broken = []
        for e in parse_fstab(fstab):
            kind, _ = split_spec(e["spec"])
            if kind and e["fstype"] not in ("swap", "nfs", "nfs4", "cifs", "tmpfs", "proc", "sysfs") \
                    and "noauto" not in e["opts"] and "nofail" not in e["opts"]:
                if not ctx["spec_exists"](e["spec"]):
                    broken.append(e["spec"])
        for spec in broken[:5]:
            add("bad", "d_fstab_missing", "fstab", spec=spec)
        if not broken:
            add("ok", "d_fstab_ok")

    if os.path.exists(os.path.join(root, "var/lib/pacman/db.lck")):
        add("warn", "d_pacman_lock", "pacman")

    ru = _usage(root)
    if ru >= 97:
        add("bad", "d_root_full", None, pct=ru)
    elif ru >= 90:
        add("warn", "d_root_full", None, pct=ru)
    bu = _usage(os.path.join(root, "boot")) if os.path.ismount(os.path.join(root, "boot")) else 0
    if bu >= 90:
        add("warn", "d_boot_full", None, pct=bu)

    score = 100
    for f in F:
        score -= {"bad": 25, "warn": 8, "ok": 0}[f["level"]]
    return max(0, min(100, score)), F
