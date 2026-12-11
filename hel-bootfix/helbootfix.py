
#!/usr/bin/env python3
"""Helwan BootFix - Linux rescue and repair."""

import os
import sys

SYSTEM_DIR = "/usr/share/helwan-bootfix"
LOCAL_DIR = os.path.dirname(os.path.abspath(__file__))


def valid_install(path):
    return (
        os.path.isfile(os.path.join(path, "logic", "__init__.py"))
        and os.path.isfile(os.path.join(path, "tabs", "__init__.py"))
        and os.path.isfile(os.path.join(path, "tabs", "main_window.py"))
    )


if valid_install(SYSTEM_DIR):
    BASE_DIR = SYSTEM_DIR
else:
    BASE_DIR = LOCAL_DIR

sys.path.insert(0, BASE_DIR)


def main():
    args = sys.argv[1:]

    from logic import core

    if "--version" in args:
        print(f"Helwan BootFix {core.VERSION}")
        return 0

    try:
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        sys.stderr.write(
            "Helwan BootFix needs PyQt5: sudo pacman -S python-pyqt5\n"
        )
        return 1

    from logic import service
    from tabs.main_window import MainWindow

    demo = "--demo" in args

    if demo:
        client = service.LocalClient(service.MockService())
    elif os.geteuid() == 0:
        client = service.LocalClient(service.Service())
    else:
        client = service.HelperClient()

    app = QApplication(sys.argv)
    app.setApplicationName("Helwan BootFix")
    app.setOrganizationName("Helwan")

    win = MainWindow(client, demo=demo)
    win.show()

    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
