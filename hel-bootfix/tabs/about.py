from PyQt5.QtWidgets import QMessageBox

from logic.core import VERSION


def show_about_dialog(parent):
    QMessageBox.information(parent, "About Helwan BootFix",
                            f"Helwan BootFix {VERSION}\n\nRescue and repair tool for Linux systems.\n"
                            "Original author: Saeed Badrelden\nGPL-3.0")
