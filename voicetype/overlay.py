"""The VoiceType bar: a small always-on-top pill that never takes keyboard focus,
so whatever you say lands in the document, chat or form you were already in."""

import getpass
import math
import sys
import threading
import time
from collections import deque

from PySide6 import QtCore, QtGui, QtNetwork, QtSvg, QtWidgets  # noqa: F401  (QtSvg: dropdown arrows)

from . import __version__, config

COLORS = {
    "loading": "#8A8A96",
    "idle": "#3DDC97",
    "listening": "#FF4D5E",
    "working": "#F5B942",
    "error": "#FF7A45",
}
TEXT = QtGui.QColor("#EDEDF2")
MUTED = QtGui.QColor("#9A9AA8")
PRIMARY = "#6E8BFF"

LANGUAGES = [
    ("English", "en"), ("Detect automatically", "auto"), ("Arabic", "ar"), ("Chinese", "zh"),
    ("Dutch", "nl"), ("French", "fr"), ("German", "de"), ("Hindi", "hi"), ("Indonesian", "id"),
    ("Italian", "it"), ("Japanese", "ja"), ("Korean", "ko"), ("Polish", "pl"), ("Portuguese", "pt"),
    ("Russian", "ru"), ("Spanish", "es"), ("Swahili", "sw"), ("Turkish", "tr"), ("Ukrainian", "uk"),
]
ACCURACY = [
    ("Fast · 75 MB · fine for quick messages", "tiny"),
    ("Balanced · 145 MB · good on older laptops", "base"),
    ("Accurate · 480 MB · recommended", "small"),
    ("Best · 1.5 GB · needs a strong PC", "medium"),
]
TIP = "Click where you want the words (Docs, Word, Notepad, WhatsApp…), then press {key}."


def pretty_hotkey(hotkey):
    mac = sys.platform == "darwin"
    names = {"ctrl": "Ctrl", "alt": "Option" if mac else "Alt", "shift": "Shift",
             "cmd": "Cmd" if mac else "Win", "space": "Space"}
    parts = hotkey.replace("<", "").replace(">", "").split("+")
    return "+".join(names.get(p, p.upper() if len(p) <= 3 else p.title()) for p in parts)


def qt_to_pynput(seq):
    """QKeySequence from the shortcut picker -> pynput hotkey string (None if unusable)."""
    if seq.isEmpty():
        return None
    combo = seq[0]
    mods = combo.keyboardModifiers()
    key = combo.key()
    Qt = QtCore.Qt
    mac = sys.platform == "darwin"
    parts = []
    if mods & Qt.ControlModifier:
        parts.append("<cmd>" if mac else "<ctrl>")  # Qt reports Cmd as Control on macOS
    if mods & Qt.MetaModifier:
        parts.append("<ctrl>" if mac else "<cmd>")
    if mods & Qt.AltModifier:
        parts.append("<alt>")
    if mods & Qt.ShiftModifier:
        parts.append("<shift>")

    k = key.value if hasattr(key, "value") else int(key)
    special = {Qt.Key_Space: "<space>", Qt.Key_Tab: "<tab>", Qt.Key_Insert: "<insert>",
               Qt.Key_Home: "<home>", Qt.Key_End: "<end>", Qt.Key_PageUp: "<page_up>",
               Qt.Key_PageDown: "<page_down>", Qt.Key_Pause: "<pause>",
               Qt.Key_ScrollLock: "<scroll_lock>", Qt.Key_Menu: "<menu>"}
    special = {(s.value if hasattr(s, "value") else int(s)): v for s, v in special.items()}
    f1 = Qt.Key_F1.value if hasattr(Qt.Key_F1, "value") else int(Qt.Key_F1)
    if f1 <= k < f1 + 24:
        parts.append(f"<f{k - f1 + 1}>")
        return "+".join(parts)
    if k in special:
        parts.append(special[k])
    elif 0x30 <= k <= 0x39 or 0x41 <= k <= 0x5A:
        parts.append(chr(k).lower())
    else:
        return None
    # a bare letter or Space would fire every time you type it
    if len(parts) < 2:
        return None
    return "+".join(parts)


def mic_icon(color, size=64):
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(24, 24, 30))
    p.drawEllipse(2, 2, size - 4, size - 4)
    s = size / 64
    p.setBrush(QtGui.QColor(color))
    p.drawRoundedRect(QtCore.QRectF(25 * s, 13 * s, 14 * s, 24 * s), 7 * s, 7 * s)
    pen = QtGui.QPen(QtGui.QColor(color), 3.2 * s)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawArc(QtCore.QRectF(19 * s, 20 * s, 26 * s, 24 * s), 200 * 16, 140 * 16)
    p.drawLine(QtCore.QPointF(32 * s, 44 * s), QtCore.QPointF(32 * s, 51 * s))
    p.end()
    return QtGui.QIcon(pm)


class Bridge(QtCore.QObject):
    """Background threads only ever talk to the UI through these signals."""

    state = QtCore.Signal(str, str)
    level = QtCore.Signal(float)
    text = QtCore.Signal(str, str)
    ui = QtCore.Signal(str)


class Meter(QtWidgets.QWidget):
    BARS = 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(70, 22)
        self.levels = deque([0.0] * self.BARS, maxlen=self.BARS)
        self.color = QtGui.QColor(COLORS["idle"])

    def push(self, value):
        self.levels.append(max(0.0, min(1.0, value)))
        self.update()

    def decay(self):
        if any(v > 0.001 for v in self.levels):
            self.levels.append(self.levels[-1] * 0.6)
            self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtCore.Qt.NoPen)
        gap = 2
        bw = (self.width() - gap * (self.BARS - 1)) / self.BARS
        h = self.height()
        for i, v in enumerate(self.levels):
            bh = max(3.0, (h - 2) * math.sqrt(v))
            c = QtGui.QColor(self.color)
            c.setAlphaF(0.3 + 0.7 * v)
            p.setBrush(c)
            p.drawRoundedRect(QtCore.QRectF(i * (bw + gap), (h - bh) / 2, bw, bh), bw / 2, bw / 2)


class _Button(QtWidgets.QAbstractButton):
    def __init__(self, size, tooltip, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setToolTip(tooltip)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class RecordButton(_Button):
    def __init__(self, parent=None):
        super().__init__(32, "Start / stop dictation", parent)
        self.listening = False
        self.phase = 0.0

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        c = r.center()
        red = QtGui.QColor(COLORS["listening"])
        if not self.isEnabled():
            red = QtGui.QColor(90, 90, 100)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 80 if self.underMouse() else 38), 1.4))
        p.setBrush(QtGui.QColor(255, 255, 255, 16))
        p.drawEllipse(r)
        p.setPen(QtCore.Qt.NoPen)
        if self.listening:
            halo = QtGui.QColor(red)
            halo.setAlphaF(0.12 + 0.18 * (0.5 + 0.5 * math.sin(self.phase)))
            p.setBrush(halo)
            p.drawEllipse(c, 12.5, 12.5)
            p.setBrush(red)
            p.drawRoundedRect(QtCore.QRectF(c.x() - 5, c.y() - 5, 10, 10), 2.5, 2.5)
        else:
            p.setBrush(red)
            p.drawEllipse(c, 6.5, 6.5)


class IconButton(_Button):
    def __init__(self, kind, tooltip, parent=None):
        super().__init__(26, tooltip, parent)
        self.kind = kind

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(255, 255, 255, 24))
            p.drawEllipse(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1))
        col = TEXT if self.underMouse() else MUTED
        pen = QtGui.QPen(col, 1.6)
        pen.setCapStyle(QtCore.Qt.RoundCap)
        p.setPen(pen)
        w = self.width()
        if self.kind == "settings":
            for y, knob in ((9, 15.5), (13, 10.5), (17, 14.5)):
                p.drawLine(QtCore.QPointF(7.5, y), QtCore.QPointF(w - 7.5, y))
                p.setBrush(QtGui.QColor(30, 30, 38))
                p.drawEllipse(QtCore.QPointF(knob, y), 2.0, 2.0)
        elif self.kind == "hide":
            p.drawLine(QtCore.QPointF(8.5, 13), QtCore.QPointF(w - 8.5, 13))
        else:
            p.drawLine(QtCore.QPointF(9, 9), QtCore.QPointF(w - 9, w - 9))
            p.drawLine(QtCore.QPointF(w - 9, 9), QtCore.QPointF(9, w - 9))


class Overlay(QtWidgets.QWidget):
    toggle_requested = QtCore.Signal()
    settings_requested = QtCore.Signal()
    hide_requested = QtCore.Signal()

    WIDTH = 452

    def __init__(self, hotkey_label="", mode="toggle", can_hide=True):
        super().__init__(None)
        self.setWindowTitle("VoiceType")
        self.setWindowFlags(QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint
                            | QtCore.Qt.Tool | QtCore.Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.setAttribute(QtCore.Qt.WA_MacAlwaysShowToolWindow)
        self.setFocusPolicy(QtCore.Qt.NoFocus)

        self.hotkey_label = hotkey_label
        self.mode = mode
        self.state = "loading"
        self.phase = 0.0
        self.dictated = False
        self._drag = None

        self.dot = QtWidgets.QLabel()
        self.dot.setFixedSize(8, 8)
        self.status = QtWidgets.QLabel()
        self.status.setStyleSheet(f"color: {TEXT.name()}; font-size: 13px; font-weight: 600;")
        self.hint = QtWidgets.QLabel()
        self.hint.setStyleSheet(f"color: {MUTED.name()}; font-size: 12px;")
        self.meter = Meter()
        self.record = RecordButton()
        self.record.clicked.connect(self.toggle_requested.emit)
        self.settings_btn = IconButton("settings", "Settings")
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        self.hide_btn = IconButton("hide" if can_hide else "close",
                                   "Hide (keeps running in the tray)" if can_hide else "Quit")
        self.hide_btn.clicked.connect(self.hide_requested.emit)

        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(9)
        top.addWidget(self.dot)
        top.addWidget(self.status)
        top.addWidget(self.hint)
        top.addStretch(1)
        top.addWidget(self.meter)
        top.addSpacing(2)
        top.addWidget(self.record)
        top.addWidget(self.settings_btn)
        top.addWidget(self.hide_btn)

        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        self.note.setVisible(False)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(18, 10, 10, 10)
        root.setSpacing(5)
        root.addLayout(top)
        root.addWidget(self.note)
        self.setFixedWidth(self.WIDTH)

        self.anim = QtCore.QTimer(self, interval=33, timeout=self._tick)
        self.anim.start()
        self.fade = QtCore.QTimer(self, singleShot=True, interval=8000, timeout=self._clear_note)
        self.set_state("loading")

    # --- state ------------------------------------------------------------
    def set_hotkey(self, label, mode):
        self.hotkey_label, self.mode = label, mode
        self.set_state(self.state)

    def set_state(self, state, detail=""):
        self.state = state
        color = COLORS.get(state, COLORS["idle"])
        self.dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
        self.meter.color = QtGui.QColor(color)
        self.record.listening = state == "listening"
        self.record.setEnabled(state != "loading")
        verb = "Hold" if self.mode == "hold" else "Press"
        titles = {
            "loading": ("Getting ready…", ""),
            "idle": ("Ready", f"{verb} {self.hotkey_label}"),
            "listening": ("Listening", "talk naturally"),
            "working": ("Writing…", ""),
            "error": ("Needs attention", ""),
        }
        title, hint = titles.get(state, (state, ""))
        self.status.setText(title)
        badge = {"caps": "ALL CAPS", "title": "Title Case"}.get(getattr(self, "text_mode", None))
        self.hint.setText(f"{hint}  ·  {badge}" if badge and hint else (badge or hint))
        if state != "listening":
            self.meter.push(0.0)

        if state == "error":
            self._set_note(detail or "Something went wrong.", COLORS["error"], fade=False)
        elif state == "loading" and detail:
            self._set_note(detail, MUTED.name(), fade=False)
        elif state == "idle" and not self.dictated:
            self._set_note(TIP.format(key=self.hotkey_label), MUTED.name(), fade=False)
        elif state == "listening" and not self.dictated:
            self._set_note("Each time you pause, your words appear where the cursor is.", MUTED.name(), fade=False)
        elif state in ("idle", "loading") and not self.fade.isActive():
            self._clear_note()
        self.update()

    def set_level(self, value):
        if self.state == "listening":
            self.meter.push(value)

    def show_text(self, kind, text):
        self.dictated = True
        metrics = QtGui.QFontMetrics(self.note.font())
        flat = " ".join(text.split())
        if kind == "partial":
            # words so far, while you're still talking: newest words stay visible
            self._set_note(metrics.elidedText(flat, QtCore.Qt.ElideLeft, self.WIDTH - 60) + " …",
                           MUTED.name(), fade=4000)
            return
        if kind == "text":
            shown = "“" + metrics.elidedText(flat, QtCore.Qt.ElideLeft, self.WIDTH - 60) + "”"
            color = TEXT.name()
        elif kind == "cmd":
            shown = "› " + metrics.elidedText(flat, QtCore.Qt.ElideRight, self.WIDTH - 60)
            color = PRIMARY
        else:
            shown, color = flat, COLORS["error"]  # problems are shown in full, wrapped
        self._set_note(shown, color, fade=15000 if kind == "warn" else True)

    def set_mode(self, mode):
        self.text_mode = None if mode == "none" else mode
        self.set_state(self.state)

    def _set_note(self, text, color, fade):
        self.note.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.note.setText(text)
        self.note.setVisible(True)
        if fade:
            self.fade.start(fade if fade is not True else 8000)
        else:
            self.fade.stop()
        self.adjustSize()

    def _clear_note(self):
        if self.state == "idle" and not self.dictated:
            return
        self.note.setVisible(False)
        self.adjustSize()

    def _tick(self):
        self.phase += 0.16
        self.record.phase = self.phase
        if self.state == "listening":
            self.record.update()
        elif self.state in ("working", "loading"):
            self.meter.push(0.12 * (0.55 + 0.45 * math.sin(self.phase * 1.5)))
        else:
            self.meter.decay()

    # --- look & drag --------------------------------------------------------
    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        grad.setColorAt(0, QtGui.QColor(36, 36, 44, 238))
        grad.setColorAt(1, QtGui.QColor(20, 20, 26, 238))
        p.setBrush(grad)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 36), 1))
        radius = 21 if not self.note.isVisible() else 18
        p.drawRoundedRect(r, radius, radius)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        if self._drag is not None:
            config.save({"bar_x": self.x(), "bar_y": self.y()})
        self._drag = None

    def place(self):
        self.adjustSize()
        saved = config.load()
        if "bar_x" in saved:
            pos = QtCore.QPoint(saved["bar_x"], saved["bar_y"])
            if any(s.availableGeometry().contains(pos) for s in QtGui.QGuiApplication.screens()):
                self.move(pos)
                return
        screen = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2, screen.top() + 24)


DIALOG_STYLE = f"""
QDialog {{ background: #17171D; }}
QLabel {{ color: #EDEDF2; font-size: 13px; }}
QLabel[muted="true"] {{ color: #9A9AA8; font-size: 12px; }}
QLabel[heading="true"] {{ font-size: 17px; font-weight: 600; }}
QComboBox, QKeySequenceEdit, QLineEdit {{
    background: #23232B; color: #EDEDF2; border: 1px solid #34343F; border-radius: 8px;
    padding: 6px 10px; font-size: 13px; min-height: 20px;
}}
QComboBox:focus, QKeySequenceEdit:focus, QLineEdit:focus {{ border-color: {PRIMARY}; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-position: right center; }}
QComboBox::down-arrow {{ image: url("{{arrow}}"); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: #23232B; color: #EDEDF2; selection-background-color: {PRIMARY}; }}
QCheckBox {{ color: #EDEDF2; font-size: 13px; spacing: 8px; }}
QPushButton {{
    background: #26262F; color: #EDEDF2; border: 1px solid #34343F; border-radius: 8px;
    padding: 7px 16px; font-size: 13px;
}}
QPushButton:hover {{ background: #2E2E38; }}
QPushButton[primary="true"] {{ background: {PRIMARY}; border-color: {PRIMARY}; color: white; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: #8299FF; }}
QPushButton[danger="true"] {{ color: #FF7A85; border-color: transparent; background: transparent; }}
QListWidget, QTableWidget {{
    background: #1E1E26; color: #EDEDF2; border: 1px solid #2B2B35; border-radius: 8px;
    font-size: 13px; gridline-color: #2B2B35; outline: none;
}}
QListWidget::item, QTableWidget::item {{ padding: 5px 8px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: #2F3A66; color: #FFFFFF; }}
QHeaderView::section {{
    background: #1E1E26; color: #9A9AA8; border: none; border-bottom: 1px solid #2B2B35;
    padding: 6px 8px; font-size: 12px;
}}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent; color: #9A9AA8; padding: 7px 14px; font-size: 13px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: #EDEDF2; border-bottom-color: {PRIMARY}; }}
QFrame#card {{ background: #1E1E26; border: 1px solid #2B2B35; border-radius: 10px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3A3A46; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4A4A58; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
"""


def _dialog_style():
    arrow = config.HOME / "chevron.svg"
    if not arrow.exists():
        arrow.parent.mkdir(parents=True, exist_ok=True)
        arrow.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">'
                         '<path d="M1 1l4 4 4-4" fill="none" stroke="#9A9AA8" stroke-width="1.6" '
                         'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return DIALOG_STYLE.replace("{arrow}", arrow.as_posix())


class SettingsDialog(QtWidgets.QDialog):
    quit_requested = QtCore.Signal()

    def __init__(self, args, parent=None):
        super().__init__(parent)
        self.setWindowTitle("VoiceType settings")
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint)
        self.setStyleSheet(_dialog_style())
        self.setMinimumWidth(560)
        self.args = args

        heading = QtWidgets.QLabel("Settings")
        heading.setProperty("heading", True)

        self.mic = QtWidgets.QComboBox()
        self.mic.addItem("System default", None)
        from .cli import input_devices

        for _, name in input_devices():
            self.mic.addItem(name, name)
        self._select(self.mic, args.input_device)

        self.hotkey = args.hotkey
        self.key_edit = QtWidgets.QKeySequenceEdit()
        self.key_edit.setMaximumSequenceLength(1)
        self.key_edit.setToolTip("Click here, then press the keys you want to use")
        self.key_label = QtWidgets.QLabel(pretty_hotkey(args.hotkey))
        self.key_label.setProperty("muted", True)
        self.key_edit.editingFinished.connect(self._key_changed)
        reset = QtWidgets.QPushButton("Default")
        reset.clicked.connect(self._key_reset)
        key_row = QtWidgets.QHBoxLayout()
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(reset)

        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("Press once to start, press again to stop", "toggle")
        self.mode.addItem("Hold the keys while you talk", "hold")
        self._select(self.mode, args.mode)

        english_model = args.model.endswith(".en")
        self.language = QtWidgets.QComboBox()
        for label, code in LANGUAGES:
            self.language.addItem(label, code)
        self._select(self.language, "en" if english_model else (args.language or "auto"))

        self.accuracy = QtWidgets.QComboBox()
        for label, size in ACCURACY:
            self.accuracy.addItem(label, size)
        size = args.model.removesuffix(".en")
        if self.accuracy.findData(size) < 0:
            self.accuracy.addItem(f"Custom: {args.model}", size)
        self._select(self.accuracy, size)

        self.insert = QtWidgets.QComboBox()
        self.insert.addItem("Paste: fast, works in Docs, Word, WhatsApp", "paste")
        self.insert.addItem("Type key by key: for apps that block pasting", "type")
        self._select(self.insert, args.insert)

        self.beep = QtWidgets.QCheckBox("Play a short sound when dictation starts and stops")
        self.beep.setChecked(not args.no_beep)
        self.punct = QtWidgets.QCheckBox("Treat everyday words like “comma”, “period”, “dash” as punctuation")
        self.punct.setChecked(args.spoken_punctuation)
        self.live = QtWidgets.QCheckBox("Show my words on the bar while I'm still talking")
        self.live.setToolTip("Turn off on a slow computer if typing starts to lag behind you")
        self.live.setChecked(getattr(args, "live_preview", True))
        dict_btn = QtWidgets.QPushButton("Personal dictionary…")
        dict_btn.setToolTip("Names and words you want spelled your way")
        dict_btn.clicked.connect(lambda: show_dictionary(self))

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.addRow("Microphone", self.mic)
        form.addRow("Shortcut", key_row)
        form.addRow("", self.key_label)
        form.addRow("Shortcut works by", self.mode)
        form.addRow("Language", self.language)
        form.addRow("Accuracy", self.accuracy)
        form.addRow("Put text in by", self.insert)
        form.addRow("", self.beep)
        form.addRow("", self.punct)
        form.addRow("", self.live)
        form.addRow("Spelling", dict_btn)

        card = QtWidgets.QFrame(objectName="card")
        card_l = QtWidgets.QVBoxLayout(card)
        card_l.setContentsMargins(14, 12, 14, 12)
        title = QtWidgets.QLabel("Things you can say")
        title.setStyleSheet("font-weight: 600;")
        cmds = QtWidgets.QLabel(
            "“new paragraph”  ·  “scratch that”  ·  “select that”  ·  “bold that”  ·  “question mark”  ·  "
            "“press enter”  ·  “press control z”  ·  “open google”  ·  “spell bravo oscar bravo”")
        cmds.setWordWrap(True)
        cmds.setProperty("muted", True)
        all_cmds = QtWidgets.QPushButton("See all voice commands")
        all_cmds.clicked.connect(lambda: show_commands(self))
        card_l.addWidget(title)
        card_l.addWidget(cmds)
        card_l.addWidget(all_cmds, 0, QtCore.Qt.AlignLeft)

        self.note = QtWidgets.QLabel("Changing language or accuracy downloads a new model the first time.")
        self.note.setProperty("muted", True)
        self.note.setWordWrap(True)

        quit_btn = QtWidgets.QPushButton("Quit VoiceType")
        quit_btn.setProperty("danger", True)
        quit_btn.clicked.connect(self._quit)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QtWidgets.QPushButton("Save")
        save.setProperty("primary", True)
        save.setDefault(True)
        save.clicked.connect(self.accept)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(quit_btn)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)
        root.addWidget(heading)
        root.addLayout(form)
        root.addWidget(card)
        root.addWidget(self.note)
        root.addLayout(buttons)

    @staticmethod
    def _select(combo, value):
        i = combo.findData(value)
        combo.setCurrentIndex(max(0, i))

    def _key_changed(self):
        hk = qt_to_pynput(self.key_edit.keySequence())
        if hk:
            self.hotkey = hk
            self.key_label.setText(pretty_hotkey(hk))
            self.key_label.setStyleSheet("")
        else:
            self.key_label.setText("Use a modifier (Ctrl, Alt, Shift) with a key, or an F-key on its own.")
            self.key_label.setStyleSheet(f"color: {COLORS['error']};")
        self.key_edit.clear()

    def _key_reset(self):
        from .cli import DEFAULT_HOTKEY

        self.hotkey = DEFAULT_HOTKEY
        self.key_label.setText(pretty_hotkey(DEFAULT_HOTKEY))
        self.key_label.setStyleSheet("")

    def _quit(self):
        self.reject()
        self.quit_requested.emit()

    def values(self):
        lang = self.language.currentData()
        size = self.accuracy.currentData()
        if lang == "en" and size not in ("large-v3", "large-v2", "turbo"):
            model, language = f"{size}.en", None
        else:
            model, language = size, (None if lang == "auto" else lang)
        return dict(
            input_device=self.mic.currentData(),
            hotkey=self.hotkey,
            mode=self.mode.currentData(),
            model=model,
            language=language,
            insert=self.insert.currentData(),
            no_beep=not self.beep.isChecked(),
            spoken_punctuation=self.punct.isChecked(),
            live_preview=self.live.isChecked(),
        )


class CommandsDialog(QtWidgets.QDialog):
    """Every voice command, grouped and searchable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from .commands import HELP

        self.setWindowTitle("VoiceType voice commands")
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint)
        self.setStyleSheet(_dialog_style() + """
            QTextBrowser { background: #17171D; border: none; color: #EDEDF2; font-size: 13px; }
        """)
        self.resize(640, 640)
        heading = QtWidgets.QLabel("Things you can say")
        heading.setProperty("heading", True)
        sub = QtWidgets.QLabel("Say a command on its own, with a short pause before and after. "
                               "Punctuation and symbols also work in the middle of a sentence.")
        sub.setProperty("muted", True)
        sub.setWordWrap(True)
        self.search = QtWidgets.QLineEdit(placeholderText="Search, e.g. bold, quote, undo")
        self.search.textChanged.connect(self._render)
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenLinks(False)
        close = QtWidgets.QPushButton("Close")
        close.setProperty("primary", True)
        close.clicked.connect(self.accept)
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(10)
        root.addWidget(heading)
        root.addWidget(sub)
        root.addWidget(self.search)
        root.addWidget(self.view, 1)
        root.addWidget(close, 0, QtCore.Qt.AlignRight)
        self.help = HELP
        self._render()

    def _render(self):
        import html

        q = self.search.text().strip().lower()
        parts = []
        for group, rows in self.help:
            hits = [r for r in rows if not q or q in r[0].lower() or q in r[1].lower() or q in group.lower()]
            if not hits:
                continue
            parts.append(f"<h3 style='color:#EDEDF2;margin:14px 0 6px 0'>{html.escape(group)}</h3>"
                         "<table width='100%' cellspacing='0' cellpadding='5'>")
            for say, does in hits:
                parts.append(
                    f"<tr><td width='55%' style='color:{PRIMARY}'>{html.escape(say)}</td>"
                    f"<td style='color:#9A9AA8'>{html.escape(does)}</td></tr>")
            parts.append("</table>")
        self.view.setHtml("".join(parts) or "<p style='color:#9A9AA8'>No commands match that.</p>")


_open_commands = []


class DictionaryDialog(QtWidgets.QDialog):
    """Words to spell your way, and "when you hear this, type that" swaps."""

    def __init__(self, dictionary, parent=None):
        super().__init__(parent)
        self.dictionary = dictionary
        self.setWindowTitle("VoiceType dictionary")
        self.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint)
        self.setStyleSheet(_dialog_style())
        self.resize(560, 560)

        heading = QtWidgets.QLabel("Your dictionary")
        heading.setProperty("heading", True)
        sub = QtWidgets.QLabel("Teach VoiceType the names, brands and jargon you use. Tip: select a word in any "
                               "app and say “add that to my dictionary”.")
        sub.setProperty("muted", True)
        sub.setWordWrap(True)

        # words
        words_page = QtWidgets.QWidget()
        wl = QtWidgets.QVBoxLayout(words_page)
        wl.setContentsMargins(0, 10, 0, 0)
        w_hint = QtWidgets.QLabel("VoiceType listens out for these and spells them exactly like this.")
        w_hint.setProperty("muted", True)
        w_hint.setWordWrap(True)
        self.word_input = QtWidgets.QLineEdit(placeholderText="Add a word or name, e.g. McAllister, Kubernetes")
        self.word_input.returnPressed.connect(self._add_word)
        add = QtWidgets.QPushButton("Add")
        add.clicked.connect(self._add_word)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.word_input, 1)
        row.addWidget(add)
        self.word_list = QtWidgets.QListWidget()
        self.word_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        for w in dictionary.words:
            self.word_list.addItem(w)
        remove_w = QtWidgets.QPushButton("Remove selected")
        remove_w.clicked.connect(lambda: [self.word_list.takeItem(self.word_list.row(i))
                                          for i in self.word_list.selectedItems()])
        wl.addWidget(w_hint)
        wl.addLayout(row)
        wl.addWidget(self.word_list, 1)
        wl.addWidget(remove_w, 0, QtCore.Qt.AlignLeft)

        # swaps
        swaps_page = QtWidgets.QWidget()
        sl = QtWidgets.QVBoxLayout(swaps_page)
        sl.setContentsMargins(0, 10, 0, 0)
        s_hint = QtWidgets.QLabel("When VoiceType hears the words on the left, it types the right side instead. "
                                  "Good for a name it keeps getting wrong, or “my email” → your address.")
        s_hint.setProperty("muted", True)
        s_hint.setWordWrap(True)
        self.swaps = QtWidgets.QTableWidget(0, 2)
        self.swaps.setHorizontalHeaderLabels(["When it hears", "Type this"])
        self.swaps.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.swaps.verticalHeader().setVisible(False)
        for heard, typed in dictionary.swaps:
            self._add_swap(heard, typed)
        add_s = QtWidgets.QPushButton("Add a swap")
        add_s.clicked.connect(lambda: self._add_swap("", "", edit=True))
        remove_s = QtWidgets.QPushButton("Remove selected")
        remove_s.clicked.connect(lambda: [self.swaps.removeRow(r) for r in
                                          sorted({i.row() for i in self.swaps.selectedIndexes()}, reverse=True)])
        s_buttons = QtWidgets.QHBoxLayout()
        s_buttons.addWidget(add_s)
        s_buttons.addWidget(remove_s)
        s_buttons.addStretch(1)
        sl.addWidget(s_hint)
        sl.addWidget(self.swaps, 1)
        sl.addLayout(s_buttons)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(words_page, "Words")
        self.tabs.addTab(swaps_page, "Swaps")

        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QtWidgets.QPushButton("Save")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(10)
        root.addWidget(heading)
        root.addWidget(sub)
        root.addWidget(self.tabs, 1)
        root.addLayout(buttons)

    def _add_word(self):
        word = " ".join(self.word_input.text().split())
        if word and not self.word_list.findItems(word, QtCore.Qt.MatchFixedString):
            self.word_list.addItem(word)
        self.word_input.clear()

    def _add_swap(self, heard, typed, edit=False):
        r = self.swaps.rowCount()
        self.swaps.insertRow(r)
        self.swaps.setItem(r, 0, QtWidgets.QTableWidgetItem(heard))
        self.swaps.setItem(r, 1, QtWidgets.QTableWidgetItem(typed))
        if edit:
            self.swaps.setCurrentCell(r, 0)
            self.swaps.editItem(self.swaps.item(r, 0))

    def entries(self):
        words = [self.word_list.item(i).text() for i in range(self.word_list.count())]
        swaps = []
        for r in range(self.swaps.rowCount()):
            cells = [self.swaps.item(r, c) for c in (0, 1)]
            swaps.append(tuple(c.text() if c else "" for c in cells))
        return words, swaps

    def _save(self):
        self._add_word()  # something typed but not added yet still counts
        self.dictionary.set(*self.entries())
        self.dictionary.save()
        self.accept()


_open_dictionary = []


def show_dictionary(parent=None):
    if _open_dictionary and _open_dictionary[0].isVisible():
        _open_dictionary[0].raise_()
        _open_dictionary[0].activateWindow()
        return
    from .dictionary import shared

    dlg = DictionaryDialog(shared(), parent)
    _open_dictionary[:] = [dlg]
    dlg.show()


def show_commands(parent=None):
    if _open_commands and _open_commands[0].isVisible():
        _open_commands[0].raise_()
        _open_commands[0].activateWindow()
        return
    dlg = CommandsDialog(parent)
    _open_commands[:] = [dlg]
    dlg.show()


class Controller(QtCore.QObject):
    """Owns the speech engine, the dictation pipeline and the global shortcut."""

    def __init__(self, args, engine, bridge):
        super().__init__()
        self.args = args
        self.engine = engine
        self.bridge = bridge
        self.app = None
        self.listener = None
        self._busy = threading.Lock()

    def start(self):
        threading.Thread(target=self._boot, daemon=True).start()

    def _boot(self):
        from .cli import Dictation, make_engine, make_hotkey_listener

        with self._busy:
            self.bridge.state.emit("loading", "")
            try:
                a, e = self.args, self.engine
                same_model = e is not None and e.model is not None and \
                    (e.model_name, e.device, e.compute_type) == (a.model, a.device, a.compute_type)
                if same_model:
                    e.language = "en" if (a.language is None and a.model.endswith(".en")) else a.language
                    e.prompt = a.prompt
                else:
                    e = make_engine(a)
                    e.load(on_status=lambda m: self.bridge.state.emit("loading", m))
                    self.engine = e
                from .engine import bundled_model

                print(f"[engine] model {e.model_name} ({bundled_model(e.model_name) or e.models_dir}) "
                      f"on {e.active_device}, {e.compute_type}", file=sys.stderr)

                from .output import Writer

                self.app = Dictation(a, e, Writer(a.insert),
                                     on_state=lambda s: self.bridge.state.emit(s, ""),
                                     on_level=self.bridge.level.emit,
                                     on_text=self.bridge.text.emit,
                                     on_error=lambda m: self.bridge.state.emit("error", m),
                                     on_ui=self.bridge.ui.emit)
                self.listener = make_hotkey_listener(self.app, a.hotkey, a.mode)
                self.listener.start()
                self.bridge.state.emit("idle", "")
            except Exception as exc:
                import traceback

                print(f"[error] startup: {exc}\n{traceback.format_exc(limit=6)}", file=sys.stderr)
                self.bridge.state.emit("error", str(exc)[:300])

    def toggle(self):
        if self.app:
            self.app.request("toggle")
        else:
            self.start()  # retry after a failed start

    def apply(self, values):
        self.shutdown()
        for k, v in values.items():
            setattr(self.args, k, v)
        config.save_args(self.args)
        self.start()

    def shutdown(self):
        if self.listener:
            self.listener.stop()
            self.listener = None
        if self.app:
            self.app.close()
            self.app = None


def _single_instance(qt, on_ping):
    """Two copies would type everything twice. A second launch just shows the first one's bar."""
    name = f"voicetype-{getpass.getuser()}"
    sock = QtNetwork.QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        return None
    QtNetwork.QLocalServer.removeServer(name)
    server = QtNetwork.QLocalServer(qt)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), on_ping()))
    server.listen(name)
    return server


LOG_PATH = config.HOME / "voicetype.log"


def _log_to_file_if_no_console():
    """The installed app has no console, so problems go to ~/.voicetype/voicetype.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    config.HOME.mkdir(parents=True, exist_ok=True)
    try:
        if LOG_PATH.stat().st_size > 1_000_000:
            LOG_PATH.replace(LOG_PATH.with_suffix(".old.log"))
    except OSError:
        pass
    log = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log
    try:
        import faulthandler

        faulthandler.enable(log)  # a hard crash in a native library still leaves a trace
    except Exception:
        pass
    import platform

    print(f"\n==== VoiceType {__version__} started {time.strftime('%Y-%m-%d %H:%M:%S')} on "
          f"{platform.platform()} ====", file=log)


def open_log():
    config.HOME.mkdir(parents=True, exist_ok=True)
    LOG_PATH.touch(exist_ok=True)
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(LOG_PATH)))


def run_overlay(args, engine):
    _log_to_file_if_no_console()
    qt = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    qt.setApplicationName("VoiceType")
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(mic_icon(COLORS["idle"]))

    has_tray = QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
    overlay = Overlay(pretty_hotkey(args.hotkey), args.mode, can_hide=has_tray)

    def show_bar():
        overlay.show()
        overlay.raise_()

    server = _single_instance(qt, show_bar)
    if server is None:
        print("VoiceType is already running.")
        return 0

    bridge = Bridge()
    ctl = Controller(args, engine, bridge)

    tray = None
    if has_tray:
        tray = QtWidgets.QSystemTrayIcon(mic_icon(COLORS["idle"]), qt)
        menu = QtWidgets.QMenu()
        act_toggle = menu.addAction("Start dictation", ctl.toggle)
        menu.addAction("Show / hide bar", lambda: overlay.setVisible(not overlay.isVisible()))
        menu.addAction("Settings…", lambda: open_settings())
        menu.addAction("Voice commands…", lambda: show_commands())
        menu.addAction("Personal dictionary…", lambda: show_dictionary())
        menu.addAction("Open log file", open_log)
        menu.addSeparator()
        menu.addAction("Quit VoiceType", qt.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: show_bar() if reason == QtWidgets.QSystemTrayIcon.Trigger else None)
        tray.setToolTip("VoiceType")
        tray.show()

    def on_state(state, detail):
        overlay.set_state(state, detail)
        if tray:
            tray.setIcon(mic_icon(COLORS.get(state, COLORS["idle"])))
            act_toggle.setText("Stop dictation" if state == "listening" else "Start dictation")
            tray.setToolTip(f"VoiceType: {overlay.status.text()}")

    bridge.state.connect(on_state)
    bridge.level.connect(overlay.set_level)
    bridge.text.connect(overlay.show_text)

    def on_ui(name):
        if name == "settings":
            QtCore.QTimer.singleShot(0, open_settings)
        elif name == "help":
            show_commands()
        elif name == "dictionary":
            show_dictionary()
        elif name.startswith("mode:"):
            overlay.set_mode(name.split(":", 1)[1])

    bridge.ui.connect(on_ui)

    hint_shown = [False]

    def hide_bar():
        if not has_tray:
            qt.quit()
            return
        overlay.hide()
        if not hint_shown[0]:
            hint_shown[0] = True
            tray.showMessage("VoiceType is still on",
                             f"Your shortcut ({pretty_hotkey(ctl.args.hotkey)}) still works. "
                             "Click the tray icon to bring the bar back.",
                             mic_icon(COLORS["idle"]), 4000)

    def open_settings():
        dlg = SettingsDialog(ctl.args)
        dlg.quit_requested.connect(qt.quit)
        if dlg.exec() == QtWidgets.QDialog.Accepted:
            values = dlg.values()
            overlay.set_hotkey(pretty_hotkey(values["hotkey"]), values["mode"])
            ctl.apply(values)

    overlay.toggle_requested.connect(ctl.toggle)
    overlay.settings_requested.connect(open_settings)
    overlay.hide_requested.connect(hide_bar)
    overlay.place()
    overlay.show()
    # some window managers move new windows when they first appear; put it back where it belongs
    QtCore.QTimer.singleShot(150, overlay.place)
    ctl.start()

    code = qt.exec()
    ctl.shutdown()
    return code
