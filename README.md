# 🛟 Helwan BootFix 2.0

**Rescue a Linux system that will not boot — from a live USB or from the installed system.**
English + Arabic (RTL), light/dark themes.

```
hel-bootfix            # start (one password prompt per session; passwordless sudo on live ISOs is used automatically)
hel-bootfix --demo     # try the whole GUI with a fake system — nothing is touched
```

## How it works (3 steps)
1. **Find** – scans every disk and lists each Linux installation (ext4, Btrfs incl. `@` subvolumes, XFS, F2FS, LVM, and LUKS-encrypted disks after you unlock them).
2. **Diagnose** – the *Boot Doctor* checks kernel, initramfs, GRUB config, EFI partition & loader, firmware boot entries, fstab, pacman lock, full disks, and gives a health score.
3. **Repair** – *Fix everything* applies the recommended repairs, or use single tools.

## What changed vs 1.0
| | 1.0 | 2.0 |
|---|---|---|
| Rescue from a Live USB | only generated 3 lines of text | real: scan → unlock → mount (+ /boot, ESP, /usr, /var) → chroot → repair → safe unmount |
| "Fix Boot" | rebuilt initramfs + grub.cfg of the *running* system only; never reinstalled GRUB | reinstall GRUB (UEFI / BIOS / fallback path), os-prober, initramfs, kernel reinstall, pacman keyring, fstab regeneration |
| Safety | `pkexec bash -c "<string>"`; recovery ran `rm -rf /tmp/*` | no shell strings: a root helper accepts only validated, named operations; backups of fstab/grub/EFI before each change; command preview |
| Passwords | prompt per action | one prompt (or passwordless sudo on live media) |
| Extras | – | UEFI boot-entry manager, disk health (SMART), filesystem check/repair, password reset/unlock, chroot terminal, report export, live task window |
| Dependencies | psutil, distro | only Python + PyQt5 (+ optional system tools) |

## Layout
- `logic/core.py` – validation, parsers, repair planners, Boot Doctor (no Qt)
- `logic/service.py` – privileged helper, mount/chroot engine, demo service
- `tabs/` – PyQt5 interface
- `tests/` – `python3 tests/test_core.py` and `python3 tests/test_ui_smoke.py`

Optional tools (used when present): `grub efibootmgr os-prober arch-install-scripts cryptsetup lvm2 smartmontools e2fsprogs btrfs-progs xfsprogs dosfstools ntfs-3g`
