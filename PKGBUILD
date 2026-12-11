
# Maintainer: Saeed Badrelden <saeedbadrelden2021@gmail.com>

pkgname=hel-bootfix
pkgver=2.0.0
pkgrel=1
pkgdesc="Rescue and repair tool for Helwan Linux: fix boot problems from a live USB or the installed system"
arch=('any')
url="https://github.com/helwan-linux/helwan-bootfix"
license=('GPL3')

depends=(
  'python'
  'python-pyqt5'
  'util-linux'
  'polkit'
)

optdepends=(
  'grub: bootloader reinstall'
  'efibootmgr: manage UEFI boot entries'
  'os-prober: detect Windows and other systems'
  'arch-install-scripts: regenerate fstab (genfstab)'
  'cryptsetup: unlock encrypted disks'
  'lvm2: activate LVM volumes'
  'smartmontools: disk health checks'
  'e2fsprogs: ext4 filesystem repair'
  'btrfs-progs: Btrfs scanning and checks'
  'xfsprogs: XFS repair'
  'dosfstools: FAT / EFI partition repair'
  'ntfs-3g: NTFS repair'
)

makedepends=('git')

source=("$pkgname::git+$url.git")
md5sums=('SKIP')

package() {
  cd "$srcdir/$pkgname/hel-bootfix"

  # Application files
  install -d "$pkgdir/usr/share/helwan-bootfix"
  cp -r assets logic tabs "$pkgdir/usr/share/helwan-bootfix"

  # Remove Python cache files
  find "$pkgdir/usr/share/helwan-bootfix" -type d -name '__pycache__' -prune -exec rm -rf {} +

  # Python application entry point
  install -Dm644 helbootfix.py \
    "$pkgdir/usr/share/helwan-bootfix/helbootfix.py"

  # Launcher
  install -Dm755 /dev/stdin "$pkgdir/usr/bin/hel-bootfix" <<'LAUNCHER'
#!/bin/sh
exec /usr/bin/python3 /usr/share/helwan-bootfix/helbootfix.py "$@"
LAUNCHER

  # Privileged helper
  chmod 755 "$pkgdir/usr/share/helwan-bootfix/logic/service.py"

  # Desktop entry
  install -Dm644 /dev/stdin \
    "$pkgdir/usr/share/applications/hel-bootfix.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Helwan BootFix
Comment=Linux rescue and repair
Exec=/usr/bin/hel-bootfix
Icon=hel-bootfix
Terminal=false
Categories=System;Utility;
StartupNotify=true
DESKTOP

  # Application icon
  install -Dm644 assets/icon_256.png \
    "$pkgdir/usr/share/pixmaps/hel-bootfix.png"
}

