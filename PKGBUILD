# Maintainer: Saeed Badrelden <saeedbadrelden2021@gmail.com>
pkgname=hel-bootfix
pkgver=2.0.0
pkgrel=1
pkgdesc="Rescue and repair tool for Helwan Linux: fix boot problems from a live USB or the installed system"
arch=('any')
url="https://github.com/helwan-linux/helwan-bootfix"
license=('GPL3')
depends=('python' 'python-pyqt5' 'util-linux' 'polkit')
optdepends=('grub: bootloader reinstall'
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
            'ntfs-3g: NTFS repair')
makedepends=('git')
source=("$pkgname::git+$url.git")
md5sums=('SKIP')

package() {
  cd "$srcdir/$pkgname/hel-bootfix"

  # application files (the privileged helper runs from logic/service.py)
  install -d "$pkgdir/usr/share/helwan-bootfix"
  cp -r assets logic tabs "$pkgdir/usr/share/helwan-bootfix"
  find "$pkgdir/usr/share/helwan-bootfix" -name '__pycache__' -prune -exec rm -rf {} +
  chmod 755 "$pkgdir/usr/share/helwan-bootfix/logic/service.py"

  # launcher
  install -Dm755 helbootfix.py "$pkgdir/usr/bin/hel-bootfix"

  # desktop entry + icon
  install -Dm644 hel-bootfix.desktop "$pkgdir/usr/share/applications/hel-bootfix.desktop"
  install -Dm644 assets/icon_256.png "$pkgdir/usr/share/pixmaps/hel-bootfix.png"
}
