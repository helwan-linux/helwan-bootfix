"""Tiny fake PyQt5 so the UI's Python logic can be smoke-tested without Qt.
It only checks OUR code paths (names, attributes, call flow), not real Qt behaviour."""
import sys, types

class Sig:
    def __init__(self): self.slots=[]
    def connect(self, f): self.slots.append(f)
    def emit(self, *a):
        for f in list(self.slots): f(*a)
class pyqtSignal:
    def __init__(self,*a): pass
    def __set_name__(self, o, n): self.n="_sig_"+n
    def __get__(self, obj, t=None):
        if obj is None: return self
        if self.n not in obj.__dict__: obj.__dict__[self.n]=Sig()
        return obj.__dict__[self.n]

class Const:
    def __getattr__(self, n): return hash(n) & 0xffff
Qt = Const()

class _Meta(type):
    def __getattr__(cls, n):
        if n.startswith('__'): raise AttributeError(n)
        return hash(n) & 0xffff

class W(metaclass=_Meta):
    def __init__(self,*a,**k):
        self._text=""; self._items=[]; self._idx=0; self._checked=False; self._props={}; self._layout=None
        self._rows=[]; self._cols=0; self._val=0; self._hidden=set(); self._sel=[]; self._enabled=True
        if a and isinstance(a[0], str): self._text=a[0]
        if len(a)>=2 and isinstance(a[0], int): self._cols=a[1]
        self.destroyed_ok=True
    def __getattr__(self, n):
        if n.startswith("__"): raise AttributeError(n)
        def f(*a,**k): return W()
        return f
    # sigs
    def _s(self,n):
        if "_sg_"+n not in self.__dict__: self.__dict__["_sg_"+n]=Sig()
        return self.__dict__["_sg_"+n]
    clicked=property(lambda s:s._s("clicked")); activated=property(lambda s:s._s("act")); textChanged=property(lambda s:s._s("tc"))
    currentIndexChanged=property(lambda s:s._s("cic")); toggled=property(lambda s:s._s("tg")); timeout=property(lambda s:s._s("to"))
    valueChanged=property(lambda s:s._s("vc")); editTextChanged=property(lambda s:s._s("etc")); itemSelectionChanged=property(lambda s:s._s("isc"))
    customContextMenuRequested=property(lambda s:s._s("ccm")); currentRowChanged=property(lambda s:s._s("crc"))
    accepted=property(lambda s:s._s("acc")); rejected=property(lambda s:s._s("rej"))
    # text/state
    def setText(s,t): s._text=t
    def text(s): return s._text
    def setPlainText(s,t): s._text=t
    def addItem(s,*a):
        if len(a)==2 and not isinstance(a[1], W) : s._items.append((a[0],a[1]))
        elif len(a)==1 and isinstance(a[0], str): s._items.append((a[0],None))
    def addItems(s,l): [s._items.append((x,None)) for x in l]
    def currentData(s): return s._items[s._idx][1] if s._items else None
    def currentText(s): return s._items[s._idx][0] if s._items else s._text
    def setCurrentText(s,t): s._text=t
    def findData(s,d):
        for i,(_,v) in enumerate(s._items):
            if v==d: return i
        return -1
    def setCurrentIndex(s,i): s._idx=i
    def currentIndex(s): return s._idx
    def isChecked(s): return s._checked
    def setChecked(s,b): s._checked=b
    def setProperty(s,k,v): s._props[k]=v
    def property(s,k): return s._props.get(k)
    def value(s): return s._val
    def setEnabled(s,b): s._enabled=b
    def isEnabled(s): return s._enabled
    def style(s): return W()
    def layout(s): return s._layout
    def setLayout(s,l): s._layout=l
    def setCurrentRow(s,r): s._idx=r; s._s("crc").emit(r)
    def currentRow(s): return s._idx
    def exec_(s): return 1
    # table
    def rowCount(s): return len(s._rows)
    def setRowCount(s,n): s._rows=[[None]*s._cols for _ in range(n)]
    def insertRow(s,r): s._rows.insert(r,[None]*s._cols)
    def setItem(s,r,c,it): s._rows[r][c]=it
    def item(s,r,c): return s._rows[r][c]
    def setRowHidden(s,r,h): s._hidden.add(r) if h else s._hidden.discard(r)
    def selectionModel(s): return types.SimpleNamespace(selectedRows=lambda: [])
    def count(s): return 0
    def takeAt(s,i): return W()
    def width(s): return 100
    def height(s): return 100
    def font(s): return W()
    def flags(s): return 0

class Item(W):
    def __init__(s,text="",*a):
        super().__init__(); s._text=str(text); s._data={}
        if a and isinstance(a[0], W): pass
    def setData(s,r,v): s._data[r]=v
    def data(s,r): return s._data.get(r)
    def flags(s): return 0xff
class Settings(W):
    _d={}
    def value(s,k,d=None): return Settings._d.get(k,d)
    def setValue(s,k,v): Settings._d[k]=v
class Runnable:
    def __init__(s,*a): pass
class Pool:
    def setMaxThreadCount(s,n): pass
    def start(s,r): r.run()
class QApp:
    @staticmethod
    def palette(): 
        w=W(); w.window=lambda: W(); w.color=lambda: W(); return types.SimpleNamespace(window=lambda: types.SimpleNamespace(color=lambda: types.SimpleNamespace(lightness=lambda: 250)))
    setOverrideCursor=staticmethod(lambda *a: None); restoreOverrideCursor=staticmethod(lambda *a: None)
class Timer(W):
    @staticmethod
    def singleShot(ms,f): pass
class MsgBox(W):
    Warning=Question=1; AcceptRole=RejectRole=2
    warned=[]
    @staticmethod
    def warning(*a): MsgBox.warned.append(a[2]); return 0
    @staticmethod
    def information(*a): return 0
    def addButton(s,*a):
        b=W(); s.__dict__.setdefault('_b',[]).append(b); return b
    def buttons(s): return s.__dict__['_b']
    def clickedButton(s): return s.__dict__['_b'][0]
class Dlg(W):
    Accepted=1; Rejected=0
    def exec_(s): return 1
class InputDlg(W):
    answer=("", False)
    @staticmethod
    def getText(*a): return InputDlg.answer
class FileDlg(W):
    @staticmethod
    def getSaveFileName(*a): return FileDlg.path
    @staticmethod
    def getOpenFileName(*a): return FileDlg.path
    path=("", "")

def install():
    names = {
     "PyQt5.QtCore": dict(Qt=Qt, QTimer=Timer, QObject=W, pyqtSignal=pyqtSignal, QRunnable=Runnable, QThreadPool=Pool, QSettings=Settings, QRectF=W),
     "PyQt5.QtGui": dict(QIcon=W, QPainter=W, QColor=W, QPen=W, QFont=W, QGuiApplication=types.SimpleNamespace(clipboard=lambda: W())),
     "PyQt5.QtWidgets": {n:W for n in "QWidget QVBoxLayout QHBoxLayout QGridLayout QPushButton QLabel QFrame QListWidget QStackedWidget QTableWidget QHeaderView QAbstractItemView QProgressBar QLineEdit QComboBox QDialogButtonBox QFormLayout QGroupBox QCheckBox QPlainTextEdit QScrollArea QSpinBox QMenu QSizePolicy".split()},
    }
    names["PyQt5.QtWidgets"].update(QListWidgetItem=Item, QTableWidgetItem=Item, QDialog=Dlg, QMessageBox=MsgBox, QInputDialog=InputDlg, QFileDialog=FileDlg, QApplication=QApp)
    names["PyQt5.QtWidgets"]["QAbstractItemView"]=Const(); names["PyQt5.QtWidgets"]["QHeaderView"]=Const()
    names["PyQt5.QtWidgets"]["QDialogButtonBox"]=type("DBB",(W,),{"AcceptRole":1,"RejectRole":2})
    names["PyQt5.QtWidgets"]["QSizePolicy"]=Const()
    root = types.ModuleType("PyQt5"); sys.modules["PyQt5"]=root
    for k,v in names.items():
        m=types.ModuleType(k); m.__dict__.update(v); sys.modules[k]=m; setattr(root,k.split(".")[1],m)
