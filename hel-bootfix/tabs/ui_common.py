"""Theme, async bridge and small reusable widgets for Helwan BootFix."""
from PyQt5.QtCore import Qt, QObject, pyqtSignal, QRunnable, QThreadPool, QRectF
from PyQt5.QtGui import QPainter, QColor, QPen, QFont
from PyQt5.QtWidgets import (QWidget, QLabel, QFrame, QTableWidget, QTableWidgetItem, QHeaderView,
                             QAbstractItemView, QVBoxLayout, QHBoxLayout, QPushButton, QDialog,
                             QProgressBar, QPlainTextEdit)

from logic.i18n import tr
from logic import core

LIGHT = dict(bg="#f3f5f9", card="#ffffff", text="#1b2433", muted="#667085", border="#e3e7ee",
             accent="#ea580c", accent_h="#c2410c", ok="#16a34a", bad="#dc2626", warn="#d97706",
             side="#1a1209", side_text="#d6c7b2", side_sel="#ea580c", input="#ffffff",
             row_alt="#faf7f4", sel="#ffedd5")
DARK = dict(bg="#0f1115", card="#181b22", text="#e8eaf0", muted="#8d95a5", border="#2a2f3a",
            accent="#fb923c", accent_h="#f97316", ok="#22c55e", bad="#f87171", warn="#fbbf24",
            side="#0a0b0e", side_text="#a9b0bf", side_sel="#ea580c", input="#12151b",
            row_alt="#14171d", sel="#7c2d12")


def build_qss(p):
    return f"""
    QWidget {{ font-size: 13px; color: {p['text']}; }}
    QWidget#root, QWidget#content {{ background: {p['bg']}; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QFrame#sidebar {{ background: {p['side']}; }}
    QLabel#logo {{ color: white; font-size: 19px; font-weight: 800; padding: 6px 4px; }}
    QLabel#version {{ color: {p['side_text']}; font-size: 11px; }}
    QListWidget#nav {{ background: transparent; border: none; outline: none; }}
    QListWidget#nav::item {{ color: {p['side_text']}; padding: 11px 14px; margin: 2px 0; border-radius: 9px; }}
    QListWidget#nav::item:hover {{ background: rgba(255,255,255,0.07); }}
    QListWidget#nav::item:selected {{ background: {p['side_sel']}; color: white; }}
    QLabel#chip {{ border-radius: 12px; padding: 5px 12px; font-weight: 600; background: {p['card']};
                   border: 1px solid {p['border']}; }}
    QLabel#chip[kind="ok"] {{ color: {p['ok']}; }}
    QLabel#chip[kind="warn"] {{ color: {p['warn']}; }}
    QLabel#chip[kind="bad"] {{ color: {p['bad']}; }}
    QLabel#chip[kind="accent"] {{ color: {p['accent']}; }}
    QFrame#card {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: 14px; }}
    QFrame#toolcard {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: 14px; }}
    QFrame#toolcard:hover {{ border-color: {p['accent']}; }}
    QLabel {{ background: transparent; }}
    QLabel#h1 {{ font-size: 24px; font-weight: 800; }}
    QLabel#h2 {{ font-size: 15px; font-weight: 700; }}
    QLabel#big {{ font-size: 28px; font-weight: 800; }}
    QLabel#emoji {{ font-size: 30px; }}
    QLabel#muted {{ color: {p['muted']}; }}
    QLabel#step {{ font-size: 12px; font-weight: 800; color: white; background: {p['accent']};
                   border-radius: 13px; min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; }}
    QPushButton {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: 8px;
                   padding: 8px 14px; font-weight: 600; }}
    QPushButton:hover {{ border-color: {p['accent']}; }}
    QPushButton:disabled {{ color: {p['muted']}; background: {p['bg']}; }}
    QPushButton#primary {{ background: {p['accent']}; color: white; border: none; }}
    QPushButton#primary:hover {{ background: {p['accent_h']}; }}
    QPushButton#primary:disabled {{ background: {p['border']}; color: {p['muted']}; }}
    QPushButton#danger {{ background: {p['bad']}; color: white; border: none; }}
    QPushButton#fix {{ background: {p['warn']}; color: #111; border: none; padding: 5px 12px; }}
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{ background: {p['input']}; border: 1px solid {p['border']};
                   border-radius: 8px; padding: 7px 9px; selection-background-color: {p['accent']}; }}
    QPlainTextEdit#terminal {{ background: #0b0d10; color: #d1d5db; font-family: monospace; border-radius: 10px; }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
    QComboBox QAbstractItemView {{ background: {p['card']}; selection-background-color: {p['sel']};
                   selection-color: {p['text']}; border: 1px solid {p['border']}; }}
    QTableWidget {{ background: {p['card']}; alternate-background-color: {p['row_alt']};
                   border: 1px solid {p['border']}; border-radius: 12px; gridline-color: transparent;
                   selection-background-color: {p['sel']}; selection-color: {p['text']}; }}
    QTableWidget::item {{ padding: 6px; border: none; }}
    QHeaderView::section {{ background: {p['bg']}; color: {p['muted']}; border: none;
                   border-bottom: 1px solid {p['border']}; padding: 9px 8px; font-weight: 700; }}
    QGroupBox {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: 12px;
                   margin-top: 14px; padding: 16px 12px 10px 12px; font-weight: 700; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px; color: {p['muted']}; }}
    QProgressBar {{ border: none; background: {p['border']}; border-radius: 6px; height: 12px; text-align: center; }}
    QProgressBar::chunk {{ background: {p['accent']}; border-radius: 6px; }}
    QLabel#toast {{ border-radius: 10px; padding: 11px 16px; font-weight: 600; color: white; }}
    QLabel#toast[kind="ok"] {{ background: {p['ok']}; }}
    QLabel#toast[kind="err"] {{ background: {p['bad']}; }}
    QLabel#toast[kind="info"] {{ background: {p['accent']}; }}
    QDialog, QMessageBox, QInputDialog {{ background: {p['bg']}; }}
    QMenu {{ background: {p['card']}; border: 1px solid {p['border']}; padding: 4px; }}
    QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {p['sel']}; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    """


# ---------------------------------------------------------------- async
class _Task(QRunnable):
    def __init__(self, fn, cb, api):
        super().__init__()
        self.fn, self.cb, self.api = fn, cb, api

    def run(self):
        try:
            res = self.fn()
        except Exception as e:  # pragma: no cover
            res = {"ok": False, "error": str(e)}
        self.api.finished.emit(self.cb, res)


class Api(QObject):
    finished = pyqtSignal(object, object)
    event = pyqtSignal(object, object)

    def __init__(self, client):
        super().__init__()
        self.client = client
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)  # privileged calls are serialised
        self.finished.connect(lambda cb, res: cb(res) if cb else None)
        self.event.connect(lambda cb, ev: cb(ev) if cb else None)

    def submit(self, fn, cb=None):
        self.pool.start(_Task(fn, cb, self))

    def call(self, op, cb=None, on_event=None, **params):
        def work():
            handler = (lambda ev: self.event.emit(on_event, ev)) if on_event else None
            return self.client.call(op, on_event=handler, **params) if handler else self.client.call(op, **params)
        self.submit(work, cb)


def error_text(res):
    key = res.get("key")
    if key:
        text = tr(key)
        detail = res.get("detail")
        if detail and key not in ("err_no_target",):
            text += f"\n{detail}"
        return text
    return str(res.get("error", "")) or tr("err_unknown")


# ---------------------------------------------------------------- widgets
def label(text, name=None, wrap=False):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def make_card(name="card"):
    f = QFrame()
    f.setObjectName(name)
    return f


def set_prop(widget, key, value):
    widget.setProperty(key, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def table_item(text, color=None, bold=False, data=None):
    it = QTableWidgetItem(str(text))
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    if color:
        it.setForeground(QColor(color))
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def make_table(headers, stretch_col, single=True):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection if single else QAbstractItemView.ExtendedSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    return t


def selected_row(table):
    rows = table.selectionModel().selectedRows()
    return rows[0].row() if rows else None


class ScoreRing(QWidget):
    def __init__(self):
        super().__init__()
        self.score, self.color = 0, QColor("#16a34a")
        self.track, self.text_color = QColor("#e3e7ee"), QColor("#1b2433")
        self.setMinimumSize(130, 130)
        self.setMaximumSize(130, 130)

    def set_score(self, score, color, track, text):
        self.score, self.color, self.track, self.text_color = score, QColor(color), QColor(track), QColor(text)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(12, 12, self.width() - 24, self.height() - 24)
        pen = QPen(self.track, 11)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        pen.setColor(self.color)
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, int(-360 * 16 * self.score / 100))
        p.setPen(self.text_color)
        f = QFont(self.font())
        f.setPointSize(24)
        f.setBold(True)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, str(self.score))


class TaskDialog(QDialog):
    """Live progress window for a repair: step label, progress bar, terminal output."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(720, 460)
        self.finished_ok = None
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(title, "h2"))
        self.step_lbl = label(tr("task_starting"), "muted")
        lay.addWidget(self.step_lbl)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)  # busy until we know the number of steps
        lay.addWidget(self.bar)
        self.term = QPlainTextEdit()
        self.term.setObjectName("terminal")
        self.term.setReadOnly(True)
        self.term.setFont(QFont("monospace", 10))
        lay.addWidget(self.term, 1)
        self.result_lbl = label("", None, wrap=True)
        lay.addWidget(self.result_lbl)
        row = QHBoxLayout()
        row.addStretch()
        self.close_btn = QPushButton(tr("btn_close"))
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        lay.addLayout(row)

    def on_event(self, ev):
        kind = ev.get("ev")
        if kind == "step":
            self.bar.setRange(0, ev["n"])
            self.bar.setValue(ev["i"] - 1)
            self.step_lbl.setText(f"{ev['i']}/{ev['n']}  —  {ev['d']}")
            self.term.appendPlainText(f"\n▶ {ev['d']}")
        elif kind == "cmd":
            self.term.appendPlainText(ev["d"])
        elif kind == "out":
            self.term.appendPlainText(ev["d"])

    def finish(self, ok, message):
        self.finished_ok = ok
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if ok else 0)
        self.result_lbl.setText(("✅  " if ok else "❌  ") + message)
        self.close_btn.setEnabled(True)
        self.term.appendPlainText(("\n✔ " if ok else "\n✖ ") + message)
