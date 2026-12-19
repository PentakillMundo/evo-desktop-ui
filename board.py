import argparse
import ctypes
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path
from ctypes import wintypes
from codex_activity import CodexActivity
from evo_desktop import DesktopUI, LAUNCHER_POSITIONS

from PySide6.QtCore import QEvent, QLockFile, QPointF, QProcess, QRectF, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QButtonGroup, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QColorDialog, QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

APP_VERSION = "1.0.0"
APP_NAME = "Evo Desktop UI"
ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
POWERSHELL = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) /
                 "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
CONFIG = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "EvoVisualizer" / "settings.json"

EYE_EFFECTS = {
    "peek": "Peek", "wink": "Wink", "sleepy": "Sleepy eyes", "bounce": "Bounce",
    "double blink": "Double blink", "curious": "Curious look", "crossed": "Crossed eyes",
    "look up": "Look up", "side-eye": "Side-eye", "happy": "Happy squint",
    "surprised": "Surprised eyes", "eye roll": "Eye roll",
}
EYE_DURATION_KEYS = {move: "eye_" + move.replace(" ", "_").replace("-", "_") for move in EYE_EFFECTS}

MANIFEST = json.loads((ASSETS / "manifest.json").read_text())
TRACE_LABELS = []
for side, name in enumerate(("Top", "Right", "Bottom", "Left")):
    count = sum(route[0] == side for route in MANIFEST["routes"])
    TRACE_LABELS.extend(f"{name} trace {number}" for number in range(1, count + 1))
TRACE_LABELS = tuple(TRACE_LABELS)

# (key, label, default, choices or numeric limits)
CHARACTERS = ("Ink Blot", "Goo Axolotl", "Axolotl Head", "Jellyfish",
              "Demon Blot", "Hologram AI", "Sentinel", "Circuit Moth", "Digital Eye",
              "Circuit Brain", "Circuit Heart", "Circuit Nexus",
              "Circuit Tree of Life", "Circuit Core", "Transparent Android")
BRAIN_HALF_ROUTES = (
    ((-2, -34), (-7, -39), (-14, -39), (-22, -31), (-30, -25), (-34, -15),
     (-34, 15), (-28, 26), (-21, 30), (-14, 38), (-5, 38), (-2, 34)),
    ((-3, -30), (-14, -30), (-21, -23), (-29, -23)),
    ((-3, -24), (-9, -24), (-16, -17), (-26, -17), (-31, -12)),
    ((-3, -18), (-7, -14), (-7, -8), (-13, -2), (-22, -2), (-29, 5), (-34, 5)),
    ((-3, -8), (-11, 0), (-11, 10), (-18, 17), (-27, 17), (-32, 12)),
    ((-3, 1), (-6, 4), (-6, 15), (-13, 22), (-24, 22), (-28, 26)),
    ((-3, 20), (-8, 25), (-17, 25), (-21, 30)),
    ((-3, 30), (-8, 35), (-13, 35), (-18, 30)),
    ((-29, -12), (-22, -12), (-16, -6), (-12, -6)),
    ((-31, -4), (-26, -8), (-22, -8)),
    ((-29, 9), (-23, 4), (-20, 4), (-16, 8), (-16, 11)),
)
BRAIN_FEEDER_ROUTES = (
    ((-34, -15), (-39, -20), (-46, -20)),
    ((-34, 5), (-42, 5), (-46, 1)),
    ((-34, 15), (-39, 20), (-46, 20)),
    ((-22, -31), (-29, -38), (-29, -44)),
    ((-14, -39), (-19, -44)),
    ((-21, 30), (-27, 36), (-27, 43)),
    ((-14, 38), (-19, 43)),
)
HEART_HALF_ROUTES = (
    ((0, -23), (-12, -35), (-26, -35), (-37, -24), (-37, -11),
     (-30, 0), (-30, 7), (-19, 18), (0, 39)),
    ((-29, -24), (-19, -24), (-11, -16), (-11, -9), (0, 2)),
    ((-34, -12), (-25, -12), (-18, -5), (-18, 5), (-7, 16), (-7, 24), (0, 31)),
    ((-30, 1), (-24, 1), (-24, 8), (-14, 18), (-14, 23)),
    ((-15, -29), (-8, -22), (-8, -18), (-2, -12)),
    ((-1, 8), (-7, 2), (-7, -4), (-13, -10)),
)

SECTIONS = {
    "Character": ("Choose an Evo character and preview its activity effects.", [
        ("character", "Evo character", "Ink Blot", CHARACTERS),
        ("character_music", "Music effects on character", True, None),
    ]),
    "Display": ("Choose the board's display and adjust the artwork independently of its lights.", [
        ("monitor", "Display", "Primary", "screens"),
        ("fullscreen", "Borderless fullscreen", True, None),
        ("dim", "Background dimming", .08, (0, .95)),
        ("always_show_circuits", "Always show circuit lines", False, None),
        ("always_animate_tracers", "Always animate tracers", False, None),
    ]),
    "Desktop": ("Configure Windows taskbar replacement, the Nav Bar, and quick-launch icons.", []),
    "Colors and brightness": ("The brightness cap applies to every animated lighting layer.", [
        ("palette", "Palette", "Purple", ("Purple", "RGB", "White", "Custom")),
        ("cap", "Maximum brightness", .42, (0, 1)),
        ("logo", "Custom eye color", "#a020ff", "color"),
        ("low", "Custom low band", "#7000ff", "color"),
        ("mid", "Custom mid band", "#9900ff", "color"),
        ("high", "Custom high band", "#c040ff", "color"),
    ]),
    "Speaking": ("The CPU rings respond to low, mid and high bands in ChatGPT audio.", [
        ("live_voice", "Enable live ChatGPT audio", True, None),
        ("sensitivity", "Sensitivity", 1., (.2, 2.)),
        ("fade", "Voice release (seconds)", .65, (.15, 1.6)),
    ]),
    "Silent work": ("Send staggered waves through the motherboard traces while the CPU stays at standby.", [
        ("work_text", "Enable text Silent Work", True, None),
        ("work_voice", "Enable voice Silent Work", True, None),
        ("chase", "Wave frequency", .65, (.2, 2.)),
        ("breathing", "Trace intensity", .38, (0., 1.)),
        ("width", "Trace pulse width", 1., (.4, 2.)),
        ("speed", "Trace travel speed", 1., (.4, 2.)),
    ]),
    "Idle and motion": ("The CPU particles drift gently at standby. Reduced motion holds them still.", [
        ("idle", "Idle mode", "Steady", ("Steady", "Slow breathe", "Dark")),
        ("idle_level", "Idle brightness", .18, (0., 1.)),
        ("reduced", "Reduced motion", False, None),
        ("trip_delay", "CPU trip delay (s, 0 disables)", 90., (0., 3600.)),
    ]),
    "CPU trip paths": ("Choose a departure trace and a different return trace.", [
        ("trip_departure", "Departure trace", "Automatic (longest right trace)",
         ("Automatic (longest right trace)", *TRACE_LABELS)),
        ("trip_return", "Return trace", "Automatic (longest left trace)",
         ("Automatic (longest left trace)", *TRACE_LABELS)),
    ]),
    "Idle eyes": ("Set each expression’s duration in seconds. Set it to 0 to skip that expression.", [
        ("idle_antics", "Playful idle eyes", True, None),
        ("eye_delay", "Idle time before first expression (s)", 20., (1., 300.)),
        ("eye_gap_min", "Shortest break (s)", 9., (1., 120.)),
        ("eye_gap_max", "Longest break (s)", 22., (1., 120.)),
        *((EYE_DURATION_KEYS[move], label, 2.4, (0., 10.)) for move, label in EYE_EFFECTS.items()),
    ]),
    "Window activity": ("Choose how each saved program or window triggers Evo.", []),
    "Music Visualizer": ("Tune the circuit bars for saved music sources.", [
        ("music_brightness", "Bar brightness", 1., (0., 1.)),
        ("music_thickness", "Line thickness", 2.9, (.5, 6.)),
        ("music_range", "Maximum circuit length (%)", 72., (5., 100.)),
        ("music_sensitivity", "Sensitivity", 1., (.1, 3.)),
        ("music_release", "Release time (seconds)", .65, (.08, 2.)),
        ("music_colors", "Bar colors", "Board palette", ("Board palette", "Single color", "Frequency colors")),
        ("music_low", "Single color or bass", "#c084fc", "color"),
        ("music_mid", "Midrange color", "#38e2ff", "color"),
        ("music_high", "Treble color", "#ff68bd", "color"),
    ]),
    "Providers": ("Add desktop assistants and view their connection settings.", []),
}
DEFAULTS = {key: default for _, controls in SECTIONS.values() for key, _, default, _ in controls}
PROVIDERS = ("ChatGPT", "Gemini", "Claude", "Microsoft Copilot", "Perplexity", "Grok", "DeepSeek", "Ollama")
DEFAULTS.update(watched_windows=(), window_audio_rules=(), window_music_rules=(),
                watch_windows_enabled=True, providers=("ChatGPT",))
PALETTES = {
    "Purple": ("#a020ff", "#7000ff", "#9900ff", "#c040ff"),
    "White": ("#f1f3ff", "#d2dcff", "#e6eaff", "#ffffff"),
    "RGB": ("#26eaff", "#e961ff", "#4dff78", "#ffad43"),
}

RGB_TRACE_COLORS = (
    ("#cb82ff", "#86a2ff", "#63f5ff"),
    ("#61c7ff", "#50ffcb", "#86ff66"),
    ("#ff7848", "#ffae50", "#ffe467"),
    ("#f08aff", "#ff67c2", "#ff627f"),
)
RGB_FRAME_COLORS = ("#23e7ff", "#50ff58", "#ffae43", "#ff45b0")


def rgb_character_brush(brightness=100, opacity=1., angle=0.):
    gradient = QConicalGradient(QPointF(), angle)
    for position, color in (
        (0., RGB_FRAME_COLORS[1]), (.25, RGB_FRAME_COLORS[0]),
        (.5, RGB_FRAME_COLORS[3]), (.75, RGB_FRAME_COLORS[2]),
        (1., RGB_FRAME_COLORS[1]),
    ):
        tint = QColor(color)
        if brightness < 100:
            tint = tint.darker(round(10000 / brightness))
        elif brightness > 100:
            tint = tint.lighter(brightness)
        tint.setAlphaF(opacity)
        gradient.setColorAt(position, tint)
    return QBrush(gradient)


# Synthetic syllable starts, lengths and levels for the Speaking preview.
PREVIEW_SYLLABLES = (
    (0., .18, .45), (.22, .17, .8), (.41, .28, .62),
    (.79, .14, .36), (.97, .26, .92), (1.29, .24, .58),
    (2.06, .17, .5), (2.26, .3, .95), (2.65, .14, .42),
    (2.83, .19, .72), (3.09, .31, .86),
)


def preview_voice_level(elapsed, release):
    phase = elapsed % 4.6
    level = 0.
    for start, length, peak in PREVIEW_SYLLABLES:
        age = phase - start
        if age <= 0.:
            break
        attack = min(1., age / .055)
        tail = math.exp(-4. * max(0., age - length) / release)
        level = max(level, peak * attack * tail)
    return level


CHATGPT_WINDOW_QUERY = (
    "$windows = @(Get-Process -Name ChatGPT -ErrorAction SilentlyContinue | Where-Object MainWindowHandle); "
    "$main = @($windows | Where-Object MainWindowTitle -eq 'ChatGPT'); "
    "if ($main.Count -eq 1) { $main[0].Id } else { $windows.Id }"
)


def find_chatgpt_pid():
    result = subprocess.run(
        [POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", CHATGPT_WINDOW_QUERY],
        capture_output=True, text=True, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    pids = result.stdout.split()
    if len(pids) == 1 and pids[0].isascii() and pids[0].isdigit():
        return pids[0]
    if len(pids) > 1:
        raise ValueError("Multiple ChatGPT windows found. Enter the PID of the window to test.")
    raise ValueError("No ChatGPT desktop window found. Open or restore the app and try again.")


def load_settings():
    try:
        raw = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    values = DEFAULTS.copy()
    if not isinstance(raw, dict):
        return values
    if raw.get("character") == "Circuit Tree":
        raw["character"] = "Circuit Nexus"
    if raw.get("character") == "Mechanical Face":
        raw["character"] = "Transparent Android"
    rules = raw.get("watched_windows")
    if isinstance(rules, list):
        values["watched_windows"] = tuple(dict.fromkeys(
            rule for rule in rules if isinstance(rule, str) and 0 < len(rule) <= 32767
        ))
    for key in ("window_audio_rules", "window_music_rules"):
        saved = raw.get(key)
        if isinstance(saved, list):
            values[key] = tuple(rule for rule in values["watched_windows"] if rule in saved)
    providers = raw.get("providers")
    if isinstance(providers, list):
        values["providers"] = tuple(dict.fromkeys(
            ["ChatGPT", *(name for name in providers if name in PROVIDERS)]
        ))
    if type(raw.get("watch_windows_enabled")) is bool:
        values["watch_windows_enabled"] = raw["watch_windows_enabled"]
    for _, controls in SECTIONS.values():
        for key, _, default, allowed in controls:
            value = raw.get(key, raw.get("work") if key in ("work_text", "work_voice") else None)
            if key == "character" and value in ("Wireframe AI", "Armored Orb"):
                value = "Digital Eye"
            if allowed is None and type(value) is bool:
                values[key] = value
            elif allowed == "screens" and isinstance(value, str) and len(value) <= 128:
                values[key] = value
            elif allowed == "color" and isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                values[key] = value
            elif isinstance(allowed, tuple) and isinstance(default, str) and value in allowed:
                values[key] = value
            elif isinstance(default, float) and type(value) in (float, int) and allowed[0] <= value <= allowed[1]:
                values[key] = float(value)
    return values


def windows_process_api():
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    )
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel


def process_executable(kernel, pid):
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        return path.value if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel.CloseHandle(handle)


def audio_program_roots(program_modes):
    if not program_modes or sys.platform != "win32":
        return {}, set()
    kernel = windows_process_api()

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]

    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
    kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return {}, set()
    names = {Path(path).name.casefold() for path in program_modes}
    matched = {}
    try:
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        present = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            if entry.name.casefold() in names:
                path = process_executable(kernel, entry.pid).casefold()
                if path in program_modes:
                    matched[entry.pid] = (entry.parent, path)
            present = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    roots = {pid: program_modes[path] for pid, (parent, path) in matched.items()
             if parent not in matched or matched[parent][1] != path}
    return roots, {path for _, path in matched.values()}


def open_window_programs(include_programs=True):
    """Return titled desktop windows and their executable paths, when accessible."""
    if sys.platform != "win32":
        return []
    user = ctypes.WinDLL("user32")
    kernel = windows_process_api()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    processes, windows = {}, []

    @callback_type
    def collect(hwnd, _):
        if not user.IsWindowVisible(hwnd):
            return True
        length = user.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        if not user.GetWindowTextW(hwnd, title, len(title)):
            return True
        if include_programs and pid.value not in processes:
            processes[pid.value] = process_executable(kernel, pid.value)
        windows.append((title.value, processes.get(pid.value, ""), pid.value))
        return True

    user.EnumWindows(collect, 0)
    return windows


def screen_id(screen):
    return screen.name().upper()


def target_screen(values):
    screens = QApplication.screens()
    primary = QApplication.primaryScreen()
    wanted = values["monitor"]
    if wanted in ("Primary", "All"):
        return primary
    if wanted == "Monitor 2":
        second = next((screen for screen in screens if screen_id(screen).endswith("DISPLAY2")), None)
        return second or next((screen for screen in screens if screen != primary), None)
    return next((screen for screen in screens if screen_id(screen) == wanted), None)


class Trace:
    def __init__(self, side, band, points):
        self.side = side
        self.band = band
        self.segments = []
        self.length = 0.
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            length = math.hypot(x2 - x1, y2 - y1)
            self.segments.append((self.length, length, x1, y1, x2 - x1, y2 - y1))
            self.length += length

    def draw_centerline(self, painter, color):
        painter.setPen(QPen(QColor(color), 1.1))
        for _, _, x, y, dx, dy in self.segments:
            painter.drawLine(QPointF(x, y), QPointF(x + dx, y + dy))
        _, _, x, y, dx, dy = self.segments[-1]
        painter.setBrush(QColor(color))
        painter.drawEllipse(QPointF(x + dx, y + dy), 2., 2.)


    def draw(self, painter, head, width, color, level, stroke_width=3.2):
        for start, length, x, y, dx, dy in self.segments:
            left = max(0., (head - width - start) / length)
            right = min(1., (head - start) / length)
            if left >= right:
                continue
            for piece in range(6):
                begin = left + (right - left) * piece / 6
                end = left + (right - left) * (piece + 1) / 6
                fraction = (start + (begin + end) * length / 2 - head + width) / width
                # Keep the pulse body solid while feathering its leading and trailing edges.
                profile = min(1., math.sin(math.pi * fraction) * 1.25) ** .8
                ink = QColor(color)
                ink.setAlphaF(level * profile)
                # This stroke supplies moving intensity. The artwork mask defines its visible edges.
                painter.setPen(QPen(ink, stroke_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
                painter.drawLine(QPointF(x + dx * begin, y + dy * begin),
                                 QPointF(x + dx * end, y + dy * end))


TREE_ROUTES = (Trace(0, 0, ((0, 42), (0, -31), (0, -58))),) + tuple(
    Trace(side, index % 3, [(direction * x, y) for x, y in route])
    for side, direction in enumerate((1, -1))
    for index, route in enumerate((
        ((0, -27), (-9, -36), (-9, -48)),
        ((0, -22), (-12, -22), (-23, -33), (-34, -33), (-44, -43)),
        ((-23, -33), (-23, -49), (-33, -59)),
        ((0, -9), (-19, -9), (-29, -19), (-44, -19), (-60, -35)),
        ((-29, -19), (-38, -10), (-52, -10)),
        ((0, 5), (-12, 5), (-22, -5), (-34, -5)),
        ((-60, 36), (-45, 36), (-34, 25), (-22, 25), (-11, 14), (0, 14)),
        ((-34, 52), (-34, 42), (-25, 33), (-17, 33), (-10, 26), (0, 26)),
        ((-17, 61), (-17, 49), (-7, 39), (0, 39)),
    ))
)


LIFE_TREE_ROUTES = tuple(
    Trace(side, index % 3, [(direction * x, y) for x, y in route])
    for side, direction in enumerate((1, -1))
    for index, route in enumerate((
        ((3, 62), (3, -34), (8, -39), (8, -57)),
        ((6, 62), (6, -5), (16, -15), (16, -38), (24, -46), (24, -54)),
        ((9, 62), (9, 9), (23, -5), (23, -22), (37, -36), (37, -45)),
        ((12, 62), (12, 16), (31, -3), (41, -3), (55, -17), (55, -26)),
        ((15, 62), (15, 23), (29, 9), (47, 9), (60, -4)),
        ((18, 62), (18, 29), (32, 15), (48, 15), (55, 8)),
        ((16, -28), (24, -36), (30, -36), (30, -48)),
        ((23, -16), (34, -27), (48, -27), (48, -34)),
        ((31, -3), (33, -13), (40, -20), (46, -20)),
        ((47, 9), (54, 16), (60, 16)),
        ((32, 15), (40, 23), (49, 23)),
        ((3, -22), (11, -30), (11, -45)),
    ))
)
CORE_ROUTES = tuple(
    Trace(quadrant % 2, index % 3, [
        (x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle))
        for x, y in ((12, offset * .22), (23, offset * .22), (36, offset), (49, offset), (63, offset * 1.2))
    ])
    for quadrant in range(4)
    for angle in (quadrant * math.pi / 2.,)
    for index, offset in enumerate((-30, -20, -10, 0, 10, 20, 30))
)
ANDROID_ROUTES = tuple(
    Trace(side, index % 3, [(direction * x, y) for x, y in route])
    for side, direction in enumerate((1, -1))
    for index, route in enumerate((
        ((8, -30), (8, -42), (18, -52), (36, -52), (48, -62)),
        ((24, -24), (32, -33), (47, -33), (62, -48)),
        ((43, -11), (54, -18), (63, -18)),
        ((43, 11), (54, 18), (63, 18)),
        ((29, 23), (35, 37), (49, 37), (61, 49)),
        ((17, 24), (17, 37), (26, 46), (26, 59)),
    ))
)


def light_output(level, cap):
    level = max(0., min(1., level))
    # Lift mid-level signals without changing black, full output, or the user's cap.
    return cap * (1. - (1. - level) ** 2)


def paint_line(painter, a, b, color, level, width):
    level = max(0., min(1., level))
    if not level:
        return
    # Source-over layers use the same hue. The core reaches the requested
    # opacity after compositing, with no additive white or lavender highlight.
    glow_layers = ((5.4, .08 * level), (3.3, .18 * level), (1.9, .38 * level))
    uncovered = math.prod(1. - opacity for _, opacity in glow_layers)
    core = 1. - (1. - level) / uncovered
    ink = QColor(color)
    for multiplier, opacity in (*glow_layers, (1., core)):
        ink.setAlphaF(opacity)
        painter.setPen(QPen(ink, width * multiplier, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(a, b)


class Board(QWidget):
    live_status_changed = Signal(str)
    voice_status_changed = Signal(str)
    window_audio_status_changed = Signal(str)
    codex_status_changed = Signal(str)

    def __init__(self, values, startup=False, source=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.values = values
        self.startup = startup
        self.source = source
        self.display_boards = {}
        self.restart_requested = False
        self.fallback = False
        self.preview = None
        self.show_full_paths = False
        self.live_work_since = None
        self.live_work_sources = set()
        self.window_audio_probes = {}
        self.window_audio_status = "No saved audio source running."
        self.window_activity_timer = QTimer(self, interval=1200)
        self.window_activity_timer.timeout.connect(self.check_window_activity)
        if self.source is None:
            self.window_activity_timer.start()
        self.live_status = "Waiting for ChatGPT…"
        self.live_watcher = QProcess(self)
        self.live_watcher.readyReadStandardOutput.connect(self.read_live_work)
        self.live_watcher.finished.connect(self.live_work_disconnected)
        self.live_watcher.errorOccurred.connect(self.live_work_disconnected)
        self.live_timer = QTimer(self, interval=2500)
        self.live_timer.timeout.connect(self.check_live_work)
        self.live_buffer = bytearray()
        self.live_last_report = 0.
        self.codex_activity = CodexActivity()
        self.codex_status = "Waiting for an active Codex task."
        self.codex_timer = QTimer(self, interval=750)
        self.codex_timer.timeout.connect(self.check_codex_work)
        self.voice_status = "Waiting for ChatGPT…"
        self.voice_watcher = QProcess(self)
        self.voice_watcher.finished.connect(self.voice_process_finished)
        self.voice_watcher.errorOccurred.connect(self.voice_process_error)
        self.voice_watcher.readyReadStandardOutput.connect(self.read_live_voice)
        self.voice_discovering = False
        self.voice_buffer = bytearray()
        self.voice_last_report = 0.
        self.voice_level = 0.
        self.music_active = False
        self.voice_target = 0.
        self.band_targets = (0., 0., 0.)
        self.voice_bands = [0., 0., 0.]
        self.voice_started = self.voice_tick = time.monotonic()
        self.voice_timer = QTimer(self, interval=3000)
        self.voice_timer.timeout.connect(self.check_live_voice)
        self.dialog = None
        self.started = time.monotonic()
        self.next_eye_play = self.started + values["eye_delay"]
        self.idle_since = self.started
        self.trip_started = None
        self.trip_taken = False
        self.eye_play = None
        self.last_eye_play = None
        self.manifest = MANIFEST
        self.plate = QPixmap(str(ASSETS / self.manifest["plate"]))
        self.trace_mask = QPixmap(str(ASSETS / "trace-mask.png"))
        self.purple_art = QPixmap(str(ASSETS / "evo-motherboard-glow-purple.png"))
        self.light_art_cache = {}
        if self.plate.isNull():
            raise RuntimeError("Missing board-plate.png. Restore the assets folder.")
        if self.trace_mask.isNull() or self.trace_mask.size() != self.plate.size():
            raise RuntimeError("Missing or invalid trace-mask.png. Restore the assets folder.")
        if self.purple_art.isNull() or self.purple_art.size() != self.plate.size():
            raise RuntimeError("Missing or invalid original purple artwork. Restore the assets folder.")
        self.trace_tints = {}
        self.routes = [Trace(*route) for route in self.manifest["routes"]]
        self.brain_traces = tuple(
            Trace(side, index % 3, [(direction * x, y) for x, y in points])
            for side, direction in enumerate((1, -1))
            for index, points in enumerate(BRAIN_HALF_ROUTES)
        )
        self.brain_feeders = tuple(
            Trace(side, index % 3, [(direction * x, y) for x, y in points])
            for side, direction in enumerate((1, -1))
            for index, points in enumerate(BRAIN_FEEDER_ROUTES)
        )
        self.heart_traces = tuple(
            Trace(side, index % 3, [(direction * x, y) for x, y in points])
            for side, direction in enumerate((1, -1))
            for index, points in enumerate(HEART_HALF_ROUTES)
        )
        self.cpu_center = QRectF(*self.manifest["logo"]["rect"]).center()
        self.trip_traces = dict(zip(TRACE_LABELS, self.routes))
        for side, key in ((1, "trip_departure"), (3, "trip_return")):
            self.trip_traces[DEFAULTS[key]] = max(
                (trace for trace in self.routes if trace.side == side), key=lambda trace: trace.length
            )
        self.timer = QTimer(self, interval=25)
        self.timer.timeout.connect(self.advance)
        self.timer.start()
        if self.source is None:
            app = QApplication.instance()
            app.screenAdded.connect(self.screen_changed)
            app.screenRemoved.connect(self.screen_changed)
            app.primaryScreenChanged.connect(self.schedule_place)
            for screen in app.screens():
                screen.geometryChanged.connect(self.schedule_place)
                screen.availableGeometryChanged.connect(self.schedule_place)

        self.desktop = DesktopUI(self, CONFIG.with_name("desktop.json"), self.desktop_palette)

    def desktop_palette(self):
        values = self.settings()
        return PALETTES.get(values["palette"]) or tuple(
            values[key] for key in ("logo", "low", "mid", "high")
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "desktop"):
            self.desktop.place()

    def mouseReleaseEvent(self, event):
        width, height = self.manifest["canvas"]
        scale = min(self.width() / width, self.height() / height)
        origin = QPointF((self.width() - width * scale) / 2,
                         (self.height() - height * scale) / 2)
        point = (event.position() - origin) / scale
        if (event.button() == Qt.MouseButton.LeftButton
                and (point - self.cpu_center).manhattanLength() <= 67):
            self.desktop.open()
            return
        super().mouseReleaseEvent(event)

    def eventFilter(self, watched, event):
        if hasattr(self, "desktop") and watched is self.desktop.list:
            if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = watched.currentItem()
                if item is not None:
                    self.desktop.launch(item.data(Qt.ItemDataRole.UserRole))
                return True
            return super().eventFilter(watched, event)
        if hasattr(self, "desktop") and event.type() == QEvent.Type.Wheel:
            delta = event.angleDelta()
            amount = delta.x() or delta.y()
            if amount:
                self.desktop.scroll(-1 if amount > 0 else 1)
                return True
        return super().eventFilter(watched, event)

    def screen_changed(self, screen):
        if screen in QApplication.screens():
            screen.geometryChanged.connect(self.schedule_place)
        self.schedule_place()

    def schedule_place(self, *_):
        QTimer.singleShot(0, self.place)

    def settings(self):
        if self.source is not None:
            return self.source.settings()
        return self.preview[1] if self.preview else self.values

    def place(self):
        values = self.settings()
        primary = QApplication.primaryScreen()
        screen = target_screen(values)
        self.place_on_screen(screen or primary, values, fallback=screen is None)
        extra_screens = [other for other in QApplication.screens()
                         if values["monitor"] == "All" and other != primary]
        for old_screen in tuple(self.display_boards):
            if old_screen not in extra_screens:
                old_board = self.display_boards.pop(old_screen)
                old_board.hide()
                old_board.deleteLater()
        for other in extra_screens:
            if other not in self.display_boards:
                self.display_boards[other] = Board(self.values, source=self)
            self.display_boards[other].place_on_screen(other, values)

    def place_on_screen(self, screen, values, fallback=False):
        self.fallback = fallback
        fullscreen = values["fullscreen"] and not fallback
        area = screen.geometry() if fullscreen else screen.availableGeometry()
        if not fullscreen:
            area.setSize((area.size() * .68).boundedTo(area.size()))
            area.moveCenter(screen.availableGeometry().center())
        self.winId()
        self.windowHandle().setScreen(screen)
        self.setGeometry(area)
        self.desktop.theme()
        self.desktop.place()
        self.show()
        self.desktop.refresh()
        self.update()

    def stop_preview(self):
        self.preview = None
        self.update()

    def set_live_work(self, detected, source="test"):
        if detected:
            self.live_work_sources.add(source)
        else:
            self.live_work_sources.discard(source)
        active = bool(self.live_work_sources)
        if active == (self.live_work_since is not None):
            return
        self.live_work_since = time.monotonic() if active else None
        self.update()

    def check_window_activity(self):
        rules = self.values["watched_windows"] if self.values["watch_windows_enabled"] else ()
        audio_rules = set(self.values["window_audio_rules"])
        music_rules = set(self.values["window_music_rules"])
        modes = {rule.casefold(): "music" if rule in music_rules else "voice" if rule in audio_rules else "open"
                 for rule in rules}
        programs = {rule[4:]: mode for rule, mode in modes.items()
                    if rule.startswith("app:") and mode == "music"}
        audio_pids, covered_paths = audio_program_roots(programs)
        active = False
        if modes:
            for title, path, pid in open_window_programs(
                include_programs=any(rule.startswith("app:") for rule in modes)
            ):
                mode = modes.get(f"title:{title}".casefold(), modes.get(f"app:{path}".casefold()))
                if mode in ("music", "voice") and (
                    f"title:{title}".casefold() in modes or path.casefold() not in covered_paths
                ):
                    audio_pids[pid] = "music" if mode == "music" else audio_pids.get(pid, "voice")
                elif mode == "open":
                    active = True
        self.set_live_work(active, "saved_windows")
        self.update_window_audio_probes(audio_pids)
        status = "No saved audio source running."
        if audio_pids:
            if not (ROOT / "voice-probe.exe").is_file():
                status = "Audio helper is missing. Build voice-probe.exe to enable playback effects."
            elif any(probe.audio_sample[0] > 0. and time.monotonic() - probe.last_audio_report < .55
                     for probe in self.window_audio_probes.values()):
                status = "Playback detected."
            else:
                status = next((probe.audio_error for probe in self.window_audio_probes.values()
                               if probe.audio_error), "Listening for playback from the saved source.")
        if status != self.window_audio_status:
            self.window_audio_status = status
            self.window_audio_status_changed.emit(status)

    def update_window_audio_probes(self, pids):
        helper = ROOT / "voice-probe.exe"
        if not helper.is_file():
            pids = {}
        for pid in self.window_audio_probes.keys() - pids.keys():
            probe = self.window_audio_probes.pop(pid)
            if probe.state() != QProcess.ProcessState.NotRunning:
                probe.kill()
            else:
                probe.deleteLater()
        for pid in pids:
            if pid not in self.window_audio_probes:
                probe = QProcess(self)
                probe.started.connect(lambda p=probe: self.reset_window_audio(p))
                probe.readyReadStandardOutput.connect(lambda p=probe: self.read_window_audio(p))
                probe.readyReadStandardError.connect(lambda p=probe: self.read_window_audio_error(p))
                probe.errorOccurred.connect(lambda _, p=probe: self.read_window_audio_error(p))
                probe.finished.connect(lambda *_args, p=probe: self.window_audio_finished(p))
                probe.audio_error = ""
                self.reset_window_audio(probe)
                self.window_audio_probes[pid] = probe
            probe = self.window_audio_probes[pid]
            probe.effect_mode = pids[pid]
            if probe.state() == QProcess.ProcessState.NotRunning:
                self.reset_window_audio(probe)
                probe.start(str(helper), [str(pid), "900", "--saved-app"])
            elif time.monotonic() - probe.last_audio_report > 10.:
                probe.kill()

    def reset_window_audio(self, probe):
        probe.audio_buffer = bytearray()
        probe.audio_sample = (0., (0., 0., 0.))
        probe.last_audio_report = time.monotonic()

    def window_audio_finished(self, probe):
        self.reset_window_audio(probe)
        if probe not in self.window_audio_probes.values():
            probe.deleteLater()

    def read_window_audio_error(self, probe):
        message = bytes(probe.readAllStandardError()).decode(errors="replace").strip()
        if message:
            probe.audio_error = message.splitlines()[-1]
            if probe.audio_error.startswith("Usage:"):
                probe.audio_error = "Update voice-probe.exe to enable saved-program audio."
        elif probe.error() == QProcess.ProcessError.FailedToStart:
            probe.audio_error = "The audio helper could not start."

    def read_window_audio(self, probe):
        probe.audio_buffer.extend(bytes(probe.readAllStandardOutput()))
        while b"\n" in probe.audio_buffer:
            line, _, remainder = probe.audio_buffer.partition(b"\n")
            probe.audio_buffer[:] = remainder
            try:
                report = json.loads(line)
                if report.get("voice") == "playback":
                    rms = max(0., float(report.get("rms", 0.)))
                    bands = tuple(max(0., min(1., float(report.get(band, 0.))))
                                  for band in ("low", "mid", "high"))
                    probe.audio_sample = (min(1., rms * 8.) ** .65, bands)
                else:
                    probe.audio_sample = (0., (0., 0., 0.))
            except (ValueError, TypeError, AttributeError):
                continue
            probe.last_audio_report = time.monotonic()
            probe.audio_error = ""
    def update_live_status(self, message):
        if message != self.live_status:
            self.live_status = message
            self.live_status_changed.emit(message)

    def check_live_work(self):
        if not self.values["work_text"]:
            self.update_live_status("Text Silent Work is disabled.")
            if self.live_watcher.state() != QProcess.ProcessState.NotRunning:
                self.live_watcher.kill()
            self.set_live_work(False, "watcher")
            return
        if self.live_watcher.state() == QProcess.ProcessState.NotRunning:
            self.live_buffer.clear()
            self.live_last_report = time.monotonic()
            self.live_watcher.start(POWERSHELL, [
                "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "text-probe.ps1"), "-Seconds", "900", "-Heartbeat",
            ])
        elif time.monotonic() - self.live_last_report > 8.:
            self.set_live_work(False, "watcher")
            self.update_live_status("Text probe stopped responding. Reconnecting…")
            self.live_watcher.kill()

    def read_live_work(self):
        self.live_buffer.extend(bytes(self.live_watcher.readAllStandardOutput()))
        while b"\n" in self.live_buffer:
            line, _, remaining = self.live_buffer.partition(b"\n")
            self.live_buffer[:] = remaining
            try:
                report = json.loads(line)
            except ValueError:
                continue
            state = report.get("text")
            if not state:
                continue
            self.live_last_report = time.monotonic()
            self.set_live_work(state == "candidate" and self.values["work_text"], "watcher")
            if state == "candidate":
                message = "ChatGPT reply detected."
            elif state == "not-observed":
                message = "Watching ChatGPT for replies."
            else:
                message = report.get("reason") or "Waiting for ChatGPT…"
            if self.values["work_text"]:
                self.update_live_status(message)

    def live_work_disconnected(self, *_):
        self.read_live_work()
        self.set_live_work(False, "watcher")

    def check_codex_work(self):
        enabled = {mode for mode in ("text", "voice") if self.values[f"work_{mode}"]}
        modes = self.codex_activity.poll(time.time()) if enabled else set()
        active = modes & enabled
        for mode in sorted(("text", "voice"), key=lambda mode: mode not in active):
            self.set_live_work(mode in active, f"codex_{mode}")
        if active:
            message = "Codex " + " and ".join(sorted(active)) + " task active."
        elif enabled:
            message = "Waiting for an enabled Codex task."
        else:
            message = "Silent Work is disabled."
        if message != self.codex_status:
            self.codex_status = message
            self.codex_status_changed.emit(message)

    def stop_live_work(self):
        self.live_timer.stop()
        self.codex_timer.stop()
        if self.live_watcher.state() != QProcess.ProcessState.NotRunning:
            self.live_watcher.kill()
            self.live_watcher.waitForFinished(500)

    def update_voice_status(self, message):
        if self.voice_status != message:
            self.voice_status = message
            self.voice_status_changed.emit(message)

    def check_live_voice(self):
        helper = ROOT / "voice-probe.exe"
        if not self.values["live_voice"]:
            self.update_voice_status("Live Voice is disabled.")
            self.voice_target = 0.
            if self.voice_watcher.state() != QProcess.ProcessState.NotRunning:
                self.voice_watcher.kill()
            return
        if not helper.is_file():
            self.update_voice_status("Build voice-probe.exe to enable live Voice.")
            return
        if self.voice_watcher.state() == QProcess.ProcessState.NotRunning:
            self.voice_buffer.clear()
            self.voice_last_report = time.monotonic()
            self.voice_discovering = True
            self.voice_watcher.start(POWERSHELL, [
                "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", CHATGPT_WINDOW_QUERY,
            ])
        elif time.monotonic() - self.voice_last_report > (5. if self.voice_discovering else 12.):
            self.voice_target = 0.
            self.voice_watcher.kill()

    def voice_process_finished(self, code, _status):
        if self.voice_discovering:
            pids = bytes(self.voice_watcher.readAllStandardOutput()).split()
            self.voice_discovering = False
            if self.values["live_voice"] and self.voice_timer.isActive() and code == 0 and len(pids) == 1 and pids[0].isdigit():
                self.voice_last_report = time.monotonic()
                self.update_voice_status(f"Connecting to ChatGPT PID {pids[0].decode()}…")
                self.voice_watcher.start(str(ROOT / "voice-probe.exe"), [pids[0].decode(), "900"])
            elif self.values["live_voice"]:
                self.update_voice_status("Waiting for one ChatGPT desktop window…")
            return
        self.read_live_voice()
        self.voice_target = 0.
        error = bytes(self.voice_watcher.readAllStandardError()).decode(errors="replace").strip()
        if self.values["live_voice"]:
            self.update_voice_status(error.splitlines()[-1] if error else "Waiting to reconnect to ChatGPT Voice…")

    def voice_process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart and self.values["live_voice"]:
            self.voice_target = 0.
            self.update_voice_status("The Voice helper could not start.")

    def read_live_voice(self):
        if self.voice_discovering:
            return
        self.voice_buffer.extend(bytes(self.voice_watcher.readAllStandardOutput()))
        while b"\n" in self.voice_buffer:
            line, _, remaining = self.voice_buffer.partition(b"\n")
            self.voice_buffer[:] = remaining
            try:
                report = json.loads(line)
            except ValueError:
                continue
            self.voice_last_report = time.monotonic()
            state = report.get("voice")
            if state == "playback":
                rms = max(0., float(report.get("rms", 0.)))
                self.voice_target = min(1., rms * 8.) ** .65
                self.band_targets = tuple(
                    max(0., min(1., float(report.get(band, 0.))))
                    for band in ("low", "mid", "high")
                )
                self.update_voice_status("ChatGPT audio detected.")
            elif state in ("quiet", "attached", "disconnected"):
                self.voice_target = 0.
                self.update_voice_status("Listening for ChatGPT audio." if state != "disconnected"
                                         else "ChatGPT closed. Reconnecting…")

    def stop_live_voice(self):
        self.voice_timer.stop()
        self.window_activity_timer.stop()
        for probe in self.window_audio_probes.values():
            if probe.state() != QProcess.ProcessState.NotRunning:
                probe.kill()
                probe.waitForFinished(150)
        if self.voice_watcher.state() != QProcess.ProcessState.NotRunning:
            self.voice_watcher.kill()
            self.voice_watcher.waitForFinished(500)

    def start_preview(self, mode, values):
        self.show_full_paths = False
        self.stop_preview()
        self.preview = (mode, values, time.monotonic())
        self.place()

    def set_full_paths(self, enabled):
        self.show_full_paths = enabled
        if enabled:
            self.stop_preview()
            self.place()
        self.update()

    def advance(self):
        if self.source is not None:
            for name in ("started", "preview", "show_full_paths", "live_work_since",
                         "live_work_sources", "voice_level", "voice_bands", "voice_started",
                         "music_active", "eye_play", "trip_started"):
                setattr(self, name, getattr(self.source, name))
            self.update()
            return
        now = time.monotonic()
        prior_voice = self.voice_level
        target = self.voice_target if self.values["live_voice"] and now - self.voice_last_report < .55 else 0.
        bands = self.band_targets
        music = False
        for probe in self.window_audio_probes.values():
            if now - probe.last_audio_report < .55 and probe.audio_sample[0] > target:
                target, bands = probe.audio_sample
                music = probe.effect_mode == "music"
        if target > 0.:
            self.music_active = music
        release = self.values["music_release"] if self.music_active else self.values["fade"]
        smoothing = .045 if target > prior_voice else release / 4.
        self.voice_level += (target - prior_voice) * (1. - math.exp(-(now - self.voice_tick) / smoothing))
        for band, level in enumerate(self.voice_bands):
            band_target = bands[band] if target else 0.
            response = .020 if band_target > level else (
                release / 4. if self.music_active else (.095, .075, .055)[band]
            )
            self.voice_bands[band] += (band_target - level) * (
                1. - math.exp(-(now - self.voice_tick) / response)
            )
        self.voice_tick = now
        if prior_voice <= .012 < self.voice_level:
            self.voice_started = now
        if self.preview and now - self.preview[2] >= 12:
            self.stop_preview()
            self.place()
        values = self.settings()
        self.advance_idle_trip(now, values)
        self.advance_idle_eyes(now, values)
        if not self.show_full_paths and (self.preview or max(self.voice_level, prior_voice) > .012 or self.live_work_since is not None or (not values["reduced"] and (values["idle"] != "Dark" or values["always_animate_tracers"]))):
            self.update()

    def advance_idle_trip(self, now, values):
        if (self.preview or self.show_full_paths or self.live_work_since is not None
                or self.voice_level > .012):
            self.idle_since = now
            self.trip_started = None
            self.trip_taken = False
        elif not values["trip_delay"] or values["reduced"] or values["idle"] == "Dark":
            self.idle_since = now
            self.trip_started = None
        elif self.trip_started is not None:
            if now - self.trip_started >= 4.8:
                self.trip_started = None
        elif not self.trip_taken and now - self.idle_since >= values["trip_delay"]:
            self.trip_started = now
            self.trip_taken = True

    def advance_idle_eyes(self, now, values):
        if (self.preview or self.show_full_paths or self.live_work_since is not None
                or self.voice_level > .012
                or self.trip_started is not None or values["reduced"] or values["idle"] == "Dark"
                or not values["idle_antics"]):
            self.eye_play = None
            self.next_eye_play = now + values["eye_delay"]
        elif self.eye_play:
            move, began = self.eye_play
            duration = values[EYE_DURATION_KEYS[move]]
            if now - began >= duration:
                self.eye_play = None
                minimum, maximum = sorted((values["eye_gap_min"], values["eye_gap_max"]))
                self.next_eye_play = now + random.uniform(minimum, maximum)
        elif now >= self.next_eye_play:
            choices = [move for move, key in EYE_DURATION_KEYS.items() if values[key] > 0.]
            if choices:
                alternatives = [move for move in choices if move != self.last_eye_play]
                move = random.choice(alternatives or choices)
                self.eye_play = (move, now)
                self.last_eye_play = move

    def character_shape(self, character, motion, voice, bands, work_phase=None):
        body, detail = QPainterPath(), QPainterPath()
        low, mid, high = bands
        busy = work_phase is not None
        beat = .5 + .5 * math.sin(work_phase * 7.) if busy else 0.
        sway = (2. + 3. * mid) * math.sin(motion * 2.4)
        if busy:
            sway += 2. * math.sin(work_phase * 9.)
        if character in ("Goo Axolotl", "Axolotl Head"):
            cheek = 18. + 3. * max(low, beat)
            body.moveTo(0., -15. - sway * .35)
            body.cubicTo(-14., -17., -cheek, -8., -cheek, 3.)
            body.cubicTo(-cheek, 15., cheek, 18., cheek, 3.)
            body.cubicTo(cheek, -8., 14., -17., 0., -15. - sway * .35)
            body.closeSubpath()
            if character == "Goo Axolotl":
                tail = QPainterPath(QPointF(-9., 7.))
                tail.cubicTo(17., 9., 12., 23., 25., 12. + sway - 4. * beat)
                tail.cubicTo(27., 30. - 4. * beat, -16., 31. + sway, -9., 7.)
                tail.closeSubpath()
                body = body.united(tail)
            for direction in (-1., 1.):
                for index in range(3):
                    y = -10. + 7. * index
                    flutter = (1.5 + 4. * high) * math.sin(motion * 4. + index)
                    if busy:
                        flutter = max(-6., min(6., flutter + 4. * math.sin(work_phase * 10. - index * 1.1)))
                    tip = cheek + 7. + 3. * mid
                    gill = QPainterPath(QPointF(direction * (cheek - 4.), y))
                    gill.quadTo(direction * (tip - 2.), y - 9.,
                                direction * tip, y - 5. + flutter)
                    gill.quadTo(direction * tip, y + 2., direction * (cheek - 4.), y + 4.)
                    gill.closeSubpath()
                    body = body.united(gill)
                    detail.moveTo(direction * (cheek - 1.), y + 1.)
                    detail.quadTo(direction * (tip - 5.), y - 4.,
                                  direction * (tip - 2.), y - 5. + flutter)
            detail.moveTo(-4., 7.)
            detail.quadTo(0., 10., 4., 7.)
        elif character == "Jellyfish":
            width = 22. + 4. * max(low, beat) - sway * .4
            body.moveTo(-width, 7.)
            bell_top = -23. + 5. * max(mid, beat)
            body.cubicTo(-width, bell_top, width, bell_top, width, 7.)
            body.quadTo(width * .5, 15., 0., 9.)
            body.quadTo(-width * .5, 15., -width, 7.)
            body.closeSubpath()
            for x in (-15., -7.5, 0., 7.5, 15.):
                detail.moveTo(x, 9.)
                drift = (4. + 5. * high) * math.sin(motion * 3. + x * .15)
                if busy:
                    drift += 6. * math.sin(work_phase * 8. - x * .22)
                detail.cubicTo(x + drift, 13., x - drift, 20., x + drift * .6,
                               24. + 4. * low - 5. * beat)
            detail.moveTo(-14., -5.)
            detail.quadTo(-9., -14. + 4. * mid, 3., -13. + 4. * mid)
        elif character == "Demon Blot":
            horn = -22. - 4. * max(high, beat)
            body.moveTo(-23. - sway, horn)
            body.quadTo(-17., -22., -13., -13.)
            body.quadTo(0., -19., 13., -13.)
            body.quadTo(17., -22., 23. - sway, horn)
            body.cubicTo(22., -7., 29. + 4. * low, 10., 14., 18.)
            body.quadTo(sway, 26. + 3. * max(low, beat), -14., 18.)
            body.cubicTo(-29. - 4. * low, 10., -22., -7., -23. - sway, horn)
            body.closeSubpath()
            detail.moveTo(-8., 9.)
            detail.quadTo(0., 17. + 4. * max(mid, beat), 8., 9.)
            detail.moveTo(-7., 9.)
            detail.lineTo(-4., 13. + 2. * mid)
            detail.moveTo(7., 9.)
            detail.lineTo(4., 13. + 2. * mid)
        elif character == "Sentinel":
            jaw = 19. + 4. * low
            body.moveTo(-18., -16.)
            for x, y in ((-10., -20.), (10., -20.), (18., -16.), (24. + 2. * mid, -7.),
                         (20., 11.), (10., jaw), (-10., jaw), (-20., 11.), (-24. - 2. * mid, -7.)):
                body.lineTo(x, y)
            body.closeSubpath()
            detail.moveTo(-18., 7.)
            detail.lineTo(-9., 13. + 3. * low)
            detail.lineTo(9., 13. + 3. * low)
            detail.lineTo(18., 7.)
            detail.moveTo(0., -15.)
            detail.lineTo(0., -8.)
        elif character == "Circuit Moth":
            span = 22. + 4. * low + sway - 7. * beat
            for direction in (-1., 1.):
                body.moveTo(0., -4.)
                body.cubicTo(direction * 9., -21., direction * span, -21. - 3. * mid,
                             direction * span, -4. + 7. * beat)
                body.quadTo(direction * (span - 6.), 1., direction * (span - 3.), 5.)
                body.cubicTo(direction * span, 18., direction * 11., 23., 0., 12.)
                body.closeSubpath()
                detail.moveTo(direction * 6., -8.)
                detail.quadTo(direction * 12., -20., direction * 17., -23. - 3. * high)
                detail.moveTo(direction * 13., 10.)
                detail.lineTo(direction * (19. - 6. * beat), 4. + 5. * beat)
        return body, detail

    def draw_circuit_brain(self, painter, palette, rgb, bands, working, voice, active_elapsed):
        activity = working or voice > 0.
        self.draw_character_circuits(painter, self.brain_traces, palette, rgb, bands, activity, voice, active_elapsed)
        self.draw_character_circuits(painter, self.brain_feeders, palette, rgb, bands, activity, voice,
                                     active_elapsed, feeder=True)

    def draw_character_circuits(self, painter, traces, palette, rgb, bands, activity, voice, active_elapsed, feeder=False):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, trace in enumerate(traces):
            color = QColor(palette[trace.band + 1])
            opacity = (.59 if activity else .42) if feeder else (.88 if activity else .72)
            color.setAlphaF(opacity)
            painter.setPen(QPen(rgb_character_brush(118, opacity) if rgb else color, .53 if feeder else 1.18))
            for _, _, x, y, dx, dy in trace.segments:
                painter.drawLine(QPointF(x, y), QPointF(x + dx, y + dy))
            _, _, x, y, dx, dy = trace.segments[-1]
            pad_radius = .85 if feeder else 1.15
            painter.drawEllipse(QPointF(x + dx, y + dy), pad_radius, pad_radius)
            if activity and active_elapsed is not None:
                energy = bands[trace.band]
                speed = 37. + 20. * trace.band + 48. * voice
                width = 6. + 6. * energy
                head = (active_elapsed * speed + index * 9.) % (trace.length + width)
                if rgb:
                    color = QColor(RGB_FRAME_COLORS[3 if trace.side == 0 else 1])
                trace.draw(painter, head, width, color.lighter(175), .68 + .32 * energy,
                           stroke_width=1.05 if feeder else 2.05)

    def draw_ai_character(self, painter, character, palette, rgb, motion, bands, working, voice, active_elapsed, eye_play):
        low, mid, high = bands
        if character == "Circuit Brain":
            self.draw_circuit_brain(painter, palette, rgb, bands, working, voice, active_elapsed)
            return
        if character == "Circuit Heart":
            active = working or voice > 0.
            period = .74 if active else 1.65
            cycle = (active_elapsed if active_elapsed is not None else motion) % period / period
            beat = math.exp(-((cycle - .16) / .06) ** 2) + .55 * math.exp(-((cycle - .34) / .08) ** 2)
            scale = 1.27 + beat * (.09 if active else .045) + .035 * low
            artery_routes = (
                ((-26, -35), (-40, -52), (-40, -64)),
                ((-26, -35), (-40, -52), (-50, -52), (-55, -57)),
                ((-37, -11), (-53, -18), (-64, -18)),
                ((-19, 18), (-37, 40), (-53, 40), (-64, 29)),
            )
            arteries = []
            for side, direction in enumerate((1, -1)):
                for index, (root, *route) in enumerate(artery_routes):
                    points = [(root[0] * scale, root[1] * scale), *route]
                    arteries.append(Trace(side, index % 3, [(direction * x, y) for x, y in points]))
            self.draw_character_circuits(painter, arteries, palette, rgb, bands, active, voice,
                                         active_elapsed, feeder=True)
            painter.scale(scale, scale)
            self.draw_character_circuits(painter, self.heart_traces, palette, rgb, bands, active, voice,
                                         active_elapsed)
            return
        if character == "Hologram AI":
            painter.setBrush(Qt.BrushStyle.NoBrush)
            activity_phase = active_elapsed or 0.
            sweep_clock = motion + 2.6 * activity_phase
            accent = QColor(palette[0]).lighter(175)
            for index, (radius, speed, segments) in enumerate(
                ((21., -22., 4), (27., 34., 7), (34., -15., 5), (40., 11., 3))
            ):
                energy = (low, mid, high, voice)[index]
                surge = (.5 + .5 * math.sin(activity_phase * 8. - index)) if working else 0.
                radius += 2.8 * energy + 1.2 * surge
                bounds = QRectF(-radius, -radius, 2. * radius, 2. * radius)
                color = QColor(palette[1 + index % 3])
                color.setAlphaF(.38)
                painter.setPen(QPen(rgb_character_brush(105, .38) if rgb else color, .8))
                painter.drawEllipse(bounds)
                color = color.lighter(170)
                opacity = .72 + .28 * max(energy, surge)
                color.setAlphaF(opacity)
                painter.setPen(QPen(rgb_character_brush(155, opacity) if rgb else color,
                                    1. + 1.6 * energy + .7 * surge))
                for segment in range(segments):
                    step = 360. / segments
                    angle = (sweep_clock * speed + segment * step) % 360.
                    span = step * (.22 + .18 * working + .22 * surge + .33 * energy)
                    painter.drawArc(bounds, round(angle * 16), round(span * 16))
            painter.setPen(QPen(rgb_character_brush(155) if rgb else accent, 1.))
            for index in range(36):
                angle = math.tau * index / 36 + sweep_clock * .24
                tick = max(0., math.cos(angle - activity_phase * 4.)) ** 8 if working else 0.
                inner = 31. - (2. + 4. * high + 3. * tick if index % 3 == 0 else .8)
                direction = QPointF(math.cos(angle), math.sin(angle))
                painter.drawLine(direction * inner, direction * 31.)
            if active_elapsed is not None:
                scanner = QRectF(-37., -37., 74., 74.)
                painter.setPen(QPen(rgb_character_brush(180) if rgb else accent, 2. + voice))
                painter.drawArc(scanner, round((activity_phase * 150. % 360.) * 16),
                                round((24. + 26. * voice) * 16))
            font = QFont(painter.font())
            font.setPixelSize(11)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QPen(rgb_character_brush(180) if rgb else accent, 1.))
            painter.drawText(QRectF(-16., -9., 32., 18.), Qt.AlignmentFlag.AlignCenter, "EVO")
            return

        self.draw_digital_eye(painter, palette, rgb, motion, bands, working, voice, active_elapsed, eye_play)

    def draw_digital_eye(self, painter, palette, rgb, motion, bands, working, voice, active_elapsed, eye_play):
        low, mid, high = bands
        phase = active_elapsed or 0.
        accent = QColor(palette[0]).lighter(160)
        sweep = motion * .8 + phase * (2.8 + 2. * voice)
        targets = ((0., 0.), (-4., -.6), (0., 0.), (4., -.8),
                   (0., 0.), (1.5, -2.5), (0., 0.), (-1., 1.8))
        glance, elapsed = divmod(motion, 2.8)
        index = int(glance) % len(targets)
        previous_x, previous_y = targets[index - 1] if glance else targets[0]
        target_x, target_y = targets[index]
        blend = min(1., elapsed / .42)
        blend = blend * blend * (3. - 2. * blend)
        gaze_x = previous_x + (target_x - previous_x) * blend
        gaze_y = previous_y + (target_y - previous_y) * blend
        aperture = 1.
        radius = 25. + 2.5 * low
        if eye_play:
            # The right-eye pose supplies the intentional wink for a one-eyed character.
            _, x, y, width, height, _ = tuple(self.eye_poses(5.5, eye_play))[1]
            gaze_x = max(-6.5, min(6.5, gaze_x * .35 + x - 9.))
            gaze_y = gaze_y * .35 + y
            aperture = max(.12, min(1.14, height / 5.5))
            radius += .5 * (width - 4.)
        gaze = QPointF(gaze_x, gaze_y)
        activity = working or voice > 0.
        plate = QPainterPath(QPointF(-51., -64.))
        for x, y in ((51., -64.), (66., -49.), (66., 44.), (52., 61.),
                     (-52., 61.), (-66., 44.), (-66., -49.)):
            plate.lineTo(x, y)
        plate.closeSubpath()
        metal = QLinearGradient(-35., -60., 38., 60.)
        for stop, color in ((0., "#56616d"), (.18, "#26313d"), (.36, "#0a111a"),
                            (.57, "#222e3a"), (.72, "#0b131c"), (1., "#344452")):
            metal.setColorAt(stop, QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(metal)
        painter.drawPath(plate)
        painter.save()
        painter.setClipPath(plate)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for direction in (-1, 1):
            ridge = QPainterPath(QPointF(-65., direction * 25.))
            for x, y in ((-46., 43.), (-30., 49.), (30., 49.), (46., 43.), (65., 25.)):
                ridge.lineTo(x, direction * y)
            painter.setPen(QPen(QColor("#060c14"), 4.8))
            painter.drawPath(ridge)
            tint = QColor(palette[2]).lighter(140)
            opacity = .45 + .3 * activity + .23 * voice
            tint.setAlphaF(opacity)
            painter.setPen(QPen(rgb_character_brush(132, opacity) if rgb else tint, 1.2 + .7 * voice))
            painter.drawPath(ridge)
        socket = QPainterPath(QPointF(-60., 0.))
        socket.cubicTo(-42., -33., 42., -33., 60., 0.)
        socket.cubicTo(42., 33., -42., 33., -60., 0.)
        socket.closeSubpath()
        painter.setPen(QPen(QColor("#050a12"), 5.))
        painter.setBrush(QColor("#040911"))
        painter.drawPath(socket)
        painter.setPen(QPen(rgb_character_brush(120, .68) if rgb else accent.darker(180), 1.))
        painter.drawPath(socket)
        painter.setClipPath(socket, Qt.ClipOperation.IntersectClip)

        painter.save()
        painter.translate(gaze)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for side in (-1, 1):
            for lane in (-2, -1, 0, 1, 2):
                y = lane * 7.
                rim_x = math.sqrt(radius * radius - y * y)
                # The bezel stays fixed while this painter follows the lens.
                # Extend a little past the socket so the eyelid clips the contact cleanly.
                t = abs(lane) * .071
                u = 1. - t
                anchor_x = 60. * (u ** 3 - t ** 3) + 126. * u * t * (u - t)
                anchor_y = math.copysign(99. * u * t, lane)
                anchor = QPointF(side * (anchor_x + 2.), anchor_y) - gaze
                junction = QPointF(side * (rim_x + 5.), y)
                merge = QPointF(anchor.x() - side * 6., anchor.y())
                root = QPainterPath(QPointF(side * (rim_x - .6), y))
                root.lineTo(junction)
                root.lineTo(merge)
                root.lineTo(anchor)
                branch = QPainterPath(junction)
                branch.lineTo((junction.x() + merge.x()) / 2., (y + anchor.y()) / 2. + (4. if lane >= 0 else -4.))
                branch.lineTo(merge)
                opacity = .38 if activity else .31
                tint = QColor(palette[1 + abs(lane) % 3]).lighter(150)
                tint.setAlphaF(opacity)
                ink = rgb_character_brush(135, opacity) if rgb else tint
                painter.setPen(QPen(ink, .8))
                painter.drawPath(root)
                painter.setPen(QPen(ink, .45))
                painter.drawPath(branch)
                if activity and active_elapsed is not None:
                    branch_route = QPainterPath(QPointF(side * (rim_x - .6), y))
                    branch_route.connectPath(branch)
                    branch_route.lineTo(anchor)
                    for route_index, route in enumerate((root, branch_route)):
                        circuit = ((side > 0) * 5 + lane + 2) * 2 + route_index
                        # Independent time slots keep pulse timing stable across repaints.
                        slot = (phase + circuit * .173) / 2.2
                        cycle = int(slot)
                        noise = random.Random(circuit * 65537 + cycle)
                        delay = noise.uniform(0., .65)
                        speed = noise.uniform(29., 53.) + 12. * voice
                        length = route.length()
                        head = ((slot - cycle) * 2.2 - delay) * speed
                        start = max(0., head - 4.5)
                        end = min(length, head)
                        if start < end:
                            pulse = QPainterPath(route.pointAtPercent(route.percentAtLength(start)))
                            for part in range(1, 7):
                                distance = start + (end - start) * part / 6.
                                pulse.lineTo(route.pointAtPercent(route.percentAtLength(distance)))
                            pulse_color = tint.lighter(185)
                            pulse_color.setAlphaF(1.)
                            painter.setPen(QPen(rgb_character_brush(180) if rgb else pulse_color,
                                                1.6 if route_index == 0 else 1.18,
                                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                            painter.drawPath(pulse)

        shell = QRectF(-radius, -radius, 2. * radius, 2. * radius)
        glass = QRadialGradient(QPointF(-7., -8.), radius * 1.55)
        glass.setColorAt(0., accent.darker(145))
        glass.setColorAt(.47, accent.darker(270))
        glass.setColorAt(1., QColor("#020710"))
        painter.setBrush(rgb_character_brush(30) if rgb else glass)
        painter.setPen(QPen(rgb_character_brush(145, .32) if rgb else QColor(accent.red(), accent.green(), accent.blue(), 83), 4.))
        painter.drawEllipse(shell)
        painter.setPen(QPen(rgb_character_brush(160) if rgb else accent, 1.6))
        painter.drawEllipse(shell)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, (fraction, count, speed) in enumerate(
            ((.84, 3, -11.), (.69, 4, 18.), (.48, 3, -25.), (.38, 3, -25.))
        ):
            ring = radius * fraction + mid * (1. if index < 2 else .55)
            bounds = QRectF(-ring, -ring, 2. * ring, 2. * ring)
            ring_color = QColor(palette[1 + index % 3]).lighter(165)
            painter.setPen(QPen(rgb_character_brush(32) if rgb else ring_color.darker(350), .95))
            painter.drawEllipse(bounds)
            ink = rgb_character_brush(155, .88) if rgb else ring_color
            painter.setPen(QPen(ink, 1.25 + .5 * (high if index < 2 else voice),
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            step = 360. / count
            for segment in range(count):
                angle = (sweep * speed + segment * step + 12. * index) % 360.
                painter.drawArc(bounds, round(angle * 16),
                                round(step * (.67 + .16 * voice) * 16))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rgb_character_brush(150, .8) if rgb else accent)
        for tick in range(16):
            angle = math.tau * tick / 16. + sweep * .12
            center = QPointF(math.cos(angle), math.sin(angle)) * (radius * .58)
            painter.drawEllipse(center, .65 + .28 * high, .65 + .28 * high)

        pupil = radius * .28 + 1.2 * mid
        painter.setPen(QPen(rgb_character_brush(145, .8) if rgb else accent, 1.))
        painter.setBrush(QColor("#030811"))
        painter.drawEllipse(QPointF(), pupil, pupil)
        painter.setPen(Qt.PenStyle.NoPen)
        core = QRadialGradient(QPointF(-.8, -1.1), pupil * .82)
        core.setColorAt(0., QColor("#e4faff"))
        core.setColorAt(.43, accent)
        core.setColorAt(1., accent.darker(270))
        painter.setBrush(rgb_character_brush(155) if rgb else core)
        painter.drawEllipse(QPointF(), pupil * .6, pupil * .6)
        painter.setBrush(QColor(225, 244, 255, 130))
        if rgb:
            painter.drawEllipse(QPointF(-.8, -1.1), .85, .85)
        painter.drawEllipse(QRectF(-14., -16., 7., 2.8))
        painter.restore()
        # Both shutters are anchored on the socket. Only the lens tracks the gaze.
        blink = max(0., 1. - abs(motion % 5.8 - 5.45) / .15)
        opening = min(1., aperture) * (1. - .98 * blink)
        for direction in (-1, 1):
            edge = direction * (1. + 28. * opening)
            lid = QPainterPath(QPointF(-61., direction * 35.))
            lid.lineTo(61., direction * 35.)
            lid.lineTo(61., direction * 2. * opening)
            lid.quadTo(0., edge * 2., -61., direction * 2. * opening)
            lid.closeSubpath()
            painter.setPen(QPen(QColor("#536575"), 1.25))
            painter.setBrush(metal)
            painter.drawPath(lid)
        painter.restore()


    def draw_mechanical_face(self, painter, palette, rgb, motion, bands, working, voice, eye_play, active_elapsed):
        low, mid, high = bands
        phase = active_elapsed or 0.
        steel = QLinearGradient(-40., -58., 36., 59.)
        for position, color in ((0., "#64727e"), (.12, "#242f3a"), (.27, "#090f16"),
                                (.48, "#202a34"), (.55, "#394753"), (.64, "#111923"),
                                (.84, "#080d14"), (1., "#334252")):
            steel.setColorAt(position, QColor(color))
        mask = QPainterPath(QPointF(-51., -64.))
        for x, y in ((51., -64.), (66., -49.), (66., 44.), (52., 61.),
                     (-52., 61.), (-66., 44.), (-66., -49.)):
            mask.lineTo(x, y)
        mask.closeSubpath()
        base = QRadialGradient(QPointF(0., -16.), 79.)
        base.setColorAt(0., QColor("#253340"))
        base.setColorAt(.53, QColor("#0c141d"))
        base.setColorAt(1., QColor(3, 7, 12, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        painter.drawPath(mask)
        painter.save()
        painter.setClipPath(mask)
        for side in (-1, 1):
            painter.save()
            painter.scale(side, 1.)
            edge = QColor(RGB_FRAME_COLORS[3 if side < 0 else 1] if rgb else palette[2])
            plate = QPainterPath(QPointF(5., -65.))
            plate.lineTo(49., -65.)
            plate.lineTo(67., -48.)
            plate.lineTo(67., -15.)
            plate.cubicTo(49., -33., 25., -36., 10., -21.)
            plate.lineTo(4., -28.)
            plate.closeSubpath()
            painter.setPen(QPen(QColor("#05080d"), 2.2))
            painter.setBrush(steel)
            painter.drawPath(plate)
            cheek = QPainterPath(QPointF(8., 8.))
            cheek.cubicTo(24., 22. + 3. * low, 46., 21., 67., 5.)
            cheek.lineTo(67., 45.)
            cheek.lineTo(50., 62.)
            cheek.lineTo(25., 63.)
            cheek.lineTo(12., 35.)
            cheek.closeSubpath()
            painter.drawPath(cheek)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            seam = QPainterPath(QPointF(65., -40.))
            seam.lineTo(55., -40.)
            seam.lineTo(44., -51.)
            seam.lineTo(23., -51.)
            seam.lineTo(15., -43.)
            seam.moveTo(65., 22.)
            seam.lineTo(56., 22.)
            seam.lineTo(39., 39.)
            seam.lineTo(26., 39.)
            seam.lineTo(19., 32.)
            seam.moveTo(64., 30.)
            seam.lineTo(58., 30.)
            seam.lineTo(43., 46.)
            seam.lineTo(35., 46.)
            edge.setAlphaF(.3 + .3 * working + .4 * voice)
            painter.setPen(QPen(edge, 2.6))
            painter.drawPath(seam)
            edge = edge.lighter(170)
            painter.setPen(QPen(edge, .65))
            painter.drawPath(seam)
            for index in range(3):
                y = 31. + index * 4.
                painter.setPen(QPen(QColor("#05090e"), 2.3))
                painter.drawLine(QPointF(48., y + 4.), QPointF(58., y - 3.))
                painter.setPen(QPen(edge, .55))
                painter.drawLine(QPointF(49., y + 4.), QPointF(56., y - 1.))
            painter.restore()
        bridge = QPainterPath(QPointF(-7., -6.))
        for x, y in ((7., -6.), (10., 21.), (5., 36.), (-5., 36.), (-10., 21.)):
            bridge.lineTo(x, y)
        bridge.closeSubpath()
        painter.setPen(QPen(QColor("#111a24"), 1.))
        painter.setBrush(steel)
        painter.drawPath(bridge)
        painter.setPen(QPen(QColor("#040810"), 4.))
        painter.drawLine(QPointF(-14., 49.), QPointF(14., 49.))
        for index in range(7):
            height = 1.3 + 4. * (low, mid, high)[index % 3]
            signal = QColor(palette[1 + index % 3]).lighter(160)
            signal.setAlphaF(.35 + .35 * working + .3 * voice)
            painter.setPen(QPen(signal, 1.2))
            x = (index - 3) * 3.5
            painter.drawLine(QPointF(x, 49. - height), QPointF(x, 49. + height))

        blink = max(0., 1. - abs(motion % 5.7 - 5.4) / .16)
        for side, x, y, width, height, happy in self.eye_poses(5.5, eye_play):
            painter.save()
            painter.translate(29. * side, -8.)
            socket = QPainterPath(QPointF(-24., 0.))
            socket.cubicTo(-14., -19., 14., -19., 24., 0.)
            socket.cubicTo(14., 17., -14., 17., -24., 0.)
            socket.closeSubpath()
            painter.setPen(QPen(QColor("#02060b"), 4.))
            painter.setBrush(QColor("#060b13"))
            painter.drawPath(socket)
            rim = QColor(RGB_FRAME_COLORS[3 if side < 0 else 0] if rgb else palette[0])
            rim.setAlphaF(.64 + .32 * voice)
            painter.setPen(QPen(rim, .9))
            painter.drawPath(socket)
            painter.setClipPath(socket, Qt.ClipOperation.IntersectClip)
            iris_x = (x - 9. * side) * 1.05 + 2.2 * math.sin(motion * .83 + phase * .9)
            iris_y = y * .78
            pupil = QPointF(iris_x, iris_y)
            color = QColor(RGB_FRAME_COLORS[3 if side < 0 else 0] if rgb else palette[0]).lighter(155)
            radius = 11.5 + 2. * low + .35 * (width - 4.)
            iris = QRectF(pupil.x() - radius, pupil.y() - radius, 2. * radius, 2. * radius)
            # Circuit pads are etched onto the moving carrier, under the lens rim.
            painter.save()
            painter.translate(pupil)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for direction in (-1, 1):
                for lane in (-1, 0, 1):
                    y = lane * radius * .45
                    rim_x = math.sqrt(radius * radius - y * y)
                    reach = rim_x + (8. if lane == 0 else 6.5)
                    pad = QPointF(direction * reach, lane * radius * .29)
                    trace = QPainterPath(QPointF(direction * (rim_x - .5), y))
                    trace.lineTo(direction * (rim_x + 2.), y)
                    trace.lineTo(direction * (rim_x + 4.), pad.y())
                    trace.lineTo(pad)
                    painter.setPen(QPen(QColor("#050911"), 1.8))
                    painter.drawPath(trace)
                    copper = QColor(color)
                    copper.setAlphaF(.56 + .32 * voice)
                    painter.setPen(QPen(copper, .68))
                    painter.drawPath(trace)
                    painter.setBrush(QColor("#0b1520"))
                    painter.drawEllipse(pad, 1.1, 1.1)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(copper.lighter(150))
                    painter.drawEllipse(pad, .45, .45)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.restore()
            glass = QRadialGradient(pupil + QPointF(-3., -4.), radius * 1.45)
            glass.setColorAt(0., color.lighter(180))
            glass.setColorAt(.42, color.darker(195))
            glass.setColorAt(.74, QColor("#132437"))
            glass.setColorAt(1., QColor("#03070e"))
            painter.setPen(QPen(QColor("#080e18"), 2.6))
            painter.setBrush(glass)
            painter.drawEllipse(iris)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.25 + .7 * voice))
            for index in range(8):
                angle = index * 45. + motion * 18. + phase * 43.
                span = 27. + 8. * high + 5. * working
                painter.drawArc(iris.adjusted(1., 1., -1., -1.), round(angle * 16), round(span * 16))
            painter.setPen(QPen(color.lighter(145), .7))
            painter.drawEllipse(iris.adjusted(3.4, 3.4, -3.4, -3.4))
            tick_color = QColor(color)
            tick_color.setAlphaF(.65)
            painter.setPen(QPen(tick_color, .55))
            for index in range(28):
                angle = math.tau * index / 28
                spoke = QPointF(math.cos(angle), math.sin(angle))
                painter.drawLine(pupil + spoke * (radius - 5.5), pupil + spoke * (radius - 4.))
            pupil_radius = 4. + 1.3 * mid
            pupil_glass = QRadialGradient(pupil + QPointF(-1.8, -2.), pupil_radius * 1.6)
            pupil_glass.setColorAt(0., QColor("#344e66"))
            pupil_glass.setColorAt(.42, QColor("#101b29"))
            pupil_glass.setColorAt(1., QColor("#010407"))
            painter.setPen(QPen(color.lighter(150), .65))
            painter.setBrush(pupil_glass)
            painter.drawEllipse(pupil, pupil_radius, pupil_radius)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(223, 248, 255, 205))
            painter.drawEllipse(QRectF(pupil.x() - 4.8, pupil.y() - 5.9, 4.1, 2.1))
            painter.setBrush(QColor(223, 248, 255, 110))
            painter.drawEllipse(pupil + QPointF(2.8, -2.6), .75, .75)

            opening = max(.04, min(1., height / 5.5)) * (1. - .98 * blink)
            gap = 17. * opening
            for direction in (-1, 1):
                edge = direction * (.7 + gap)
                lid = QPainterPath(QPointF(-25., direction * 23.))
                lid.lineTo(25., direction * 23.)
                lid.lineTo(25., direction * gap * .26)
                lid.quadTo(0., edge - 5. * happy, -25., direction * gap * .26)
                lid.closeSubpath()
                painter.setBrush(steel)
                painter.setPen(QPen(QColor("#526575"), .9))
                painter.drawPath(lid)
            painter.restore()
        painter.restore()

    def eye_poses(self, eye_height, eye_play):
        move, strength = "", 0.
        if eye_play:
            move, phase = eye_play
            strength = math.sin(math.pi * min(1., max(0., phase))) ** 2
        for x in (-9., 9.):
            side = -1 if x < 0 else 1
            y = 0.
            height = eye_height
            width = 4.
            if move == "peek":
                x += 8. * strength * math.sin(math.tau * phase)
                y -= 4. * strength
            elif move == "wink" and x > 0:
                height = max(1., height * (1. - strength))
            elif move == "sleepy":
                height = max(1., height * (1. - .85 * strength))
                y += 3. * strength
            elif move == "bounce":
                y = -7. * strength * abs(math.sin(3. * math.pi * phase))
            elif move == "double blink":
                blink_depth = max(0., 1. - min(abs(phase - .34), abs(phase - .56)) / .055)
                height -= 4. * blink_depth
            elif move == "curious":
                y = (-4. if x < 0 else 2.) * strength
                height += (2. if x < 0 else -.8) * strength
            elif move == "crossed":
                x *= 1. - .35 * strength
            elif move == "look up":
                y = -7. * strength
                height += 1.5 * strength
            elif move == "side-eye":
                x += 7. * strength
                height -= (2.8 if x > 0 else 1.6) * strength
                width += 1.2 * strength
            elif move == "surprised":
                x *= 1. + .18 * strength
                y -= 2. * strength
                height += 2.7 * strength
                width += 1.1 * strength
            elif move == "eye roll":
                x += 6. * strength * math.cos(math.tau * phase)
                y -= 7. * strength * math.sin(math.pi * phase)
            elif move == "happy" and strength > .25:
                height -= 3.3 * strength
                width += 1.4 * strength
                y += 2. * strength
            yield side, x, y, width, height, strength if move == "happy" and strength > .25 else 0.

    def draw_circuit_tree(self, painter, palette, rgb, motion, bands, working, voice, active_elapsed):
        active = active_elapsed is not None and (working or voice > 0.)
        self.draw_character_circuits(painter, TREE_ROUTES, palette, rgb, bands, active, voice, active_elapsed)
        trunk = TREE_ROUTES[0]
        color = QColor(RGB_FRAME_COLORS[0] if rgb else palette[0])
        clock = active_elapsed if active else motion
        width = 16. if active else 9.
        head = (clock * (75. if active else 17.)) % (trunk.length + width)
        trunk.draw(painter, head, width, color.lighter(175), .9 if active else .42,
                   stroke_width=2.6 if active else 1.8)

    def draw_character(self, painter, palette, level, motion, bands, working, voice=0., eye_play=None, idle=False, character_scale=1., rgb=False, character="Ink Blot", active_elapsed=None):
        center = self.cpu_center
        painter.save()
        painter.translate(center)
        painter.setOpacity(level)
        if character == "Circuit Nexus":
            painter.scale(character_scale, character_scale)
            self.draw_circuit_tree(painter, palette, rgb, motion, bands, working, voice, active_elapsed)
            painter.restore()
            return
        if character in ("Circuit Tree of Life", "Circuit Core"):
            painter.scale(character_scale, character_scale)
            routes = LIFE_TREE_ROUTES if character == "Circuit Tree of Life" else CORE_ROUTES
            active = active_elapsed is not None
            self.draw_character_circuits(painter, routes, palette, rgb, bands, active, voice, active_elapsed)
            if character != "Circuit Tree of Life":
                center = QPointF(0., 0.)
                radius = 9. + 1.5 * math.sin(motion * 2.) + 3. * bands[0]
                glow = QRadialGradient(center, 2.7 * radius)
                color = QColor(palette[0])
                glow.setColorAt(0., color.lighter(125))
                glow.setColorAt(.24, color)
                if rgb:
                    glow.setColorAt(.39, QColor(palette[1]))
                    glow.setColorAt(.52, QColor(palette[2]))
                    color = QColor(palette[3])
                    color.setAlphaF(.35)
                    glow.setColorAt(.68, color)
                color.setAlphaF(0.)
                glow.setColorAt(1., color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(center, 2.7 * radius, 2.7 * radius)
            painter.restore()
            return
        if character == "Transparent Android":
            painter.scale(character_scale, character_scale)
            painter.setOpacity(level * .68)
            self.draw_mechanical_face(painter, palette, rgb, motion, bands, working, voice, eye_play, active_elapsed)
            painter.setOpacity(level)
            self.draw_character_circuits(painter, ANDROID_ROUTES, palette, rgb, bands,
                                         active_elapsed is not None, voice, active_elapsed, feeder=True)
            painter.restore()
            return
        if character in ("Hologram AI", "Digital Eye", "Circuit Brain", "Circuit Heart"):
            scale = character_scale * {"Circuit Brain": 1.37}.get(character, 1.)
            painter.scale(scale, scale)
            self.draw_ai_character(painter, character, palette, rgb, motion, bands, working, voice,
                                   active_elapsed, eye_play)
            painter.restore()
            return
        if character not in ("Ink Blot", "Sentinel"):
            character_scale *= {"Jellyfish": .67, "Circuit Moth": .73}.get(character, .62)
        painter.save()
        painter.scale(character_scale, character_scale)
        painter.setPen(Qt.PenStyle.NoPen)
        work_phase = active_elapsed if working and character not in ("Ink Blot", "Sentinel") else None
        if character == "Ink Blot":
            body = QPainterPath()
            for point in range(72):
                angle = math.tau * point / 72
                radius = (23. + 2.6 * math.sin(3. * angle + motion * .85)
                          + 1.4 * math.cos(5. * angle - motion * .61)
                          + 2.2 * voice)
                position = QPointF(radius * math.cos(angle), radius * .91 * math.sin(angle))
                if point == 0:
                    body.moveTo(position)
                else:
                    body.lineTo(position)
            body.closeSubpath()
            detail = QPainterPath()
        else:
            body, detail = self.character_shape(character, motion, voice, bands, work_phase)
        rim = QColor(palette[0]).lighter(145)
        glow = QColor(rim)
        glow.setAlphaF(.16)
        painter.setPen(QPen(rgb_character_brush(145, .16) if rgb else glow, 9., Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(body)
        glow.setAlphaF(.36)
        painter.setPen(QPen(rgb_character_brush(145, .36) if rgb else glow, 4.))
        painter.drawPath(body)
        fill = QRadialGradient(-4., -6., 31.)
        fill.setColorAt(0., QColor("#171025"))
        fill.setColorAt(.48, QColor("#29163f"))
        fill.setColorAt(1., QColor(palette[0]).darker(140))
        rim.setAlphaF(.78)
        painter.setPen(QPen(rgb_character_brush(145, .85) if rgb else rim, 1.2))
        painter.setBrush(rgb_character_brush(26) if rgb else fill)
        painter.drawPath(body)
        if not detail.isEmpty():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            accent = QColor(palette[1 + max(range(3), key=bands.__getitem__)]).lighter(155)
            work_glow = .5 + .5 * math.sin(work_phase * 7.) if work_phase is not None else 0.
            detail_opacity = .62 + .35 * max(voice, work_glow)
            accent.setAlphaF(detail_opacity)
            painter.setPen(QPen(rgb_character_brush(145, detail_opacity) if rgb else accent,
                                1.4 + .8 * max(voice, work_glow)))
            painter.drawPath(detail)
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        particle_brush = rgb_character_brush(145) if rgb else None
        for index, (radius, lobes, speed, band) in enumerate(zip(
            (32., 38., 44.), (3, 6, 11), (.62, -.48, .34), bands
        )):
            rotation = motion * speed + index * 1.2
            if working or idle:
                particle_time = motion if working else motion * .28
                particle_rotation = particle_time * speed + index * 1.2
                color = QColor(palette[index + 1]).lighter(155)
                painter.setPen(Qt.PenStyle.NoPen)
                for point in range(24):
                    angle = math.tau * point / 24 + particle_rotation * 2
                    drift = math.sin(angle * lobes + particle_time * (1.6 + index * .5))
                    distance = radius + 3.5 * drift
                    position = QPointF(distance * math.cos(angle), distance * math.sin(angle))
                    pulse = .5 + .5 * math.cos(angle * 3 - particle_rotation * 4)
                    color.setAlphaF(.96 if idle else .46 + .54 * pulse)
                    painter.setBrush(particle_brush if rgb else color)
                    size = 1.55 if idle else .85 + 1.25 * pulse
                    painter.drawEllipse(position, size, size)
                if not voice:
                    continue
                painter.setBrush(Qt.BrushStyle.NoBrush)
            if voice:
                radius = radius * .84 + (1., 1.5, 2.)[index] * band + voice
            path = QPainterPath()
            for point in range(96):
                angle = math.tau * point / 96
                wave = math.sin(lobes * (angle - rotation))
                distance = radius + (1. + (4., 3., 2.)[index] * band) * wave
                position = QPointF(distance * math.cos(angle), distance * math.sin(angle))
                if point == 0:
                    path.moveTo(position)
                else:
                    path.lineTo(position)
            path.closeSubpath()
            color = QColor(palette[index + 1])
            glow = QColor(color)
            glow.setAlphaF(.24 + .3 * band)
            ring_glow = rgb_character_brush(120, .24 + .3 * band) if rgb else glow
            painter.setPen(QPen(ring_glow, 5. + 2. * band))
            painter.drawPath(path)
            painter.setPen(QPen(rgb_character_brush(150) if rgb else color.lighter(150), 1.4 + 1.25 * band))
            painter.drawPath(path)
            if voice and band > .02:
                # The signed ring ripple stays continuous. Radial bars accent outward peaks.
                bars = QPainterPath()
                for bar in range(24):
                    angle = math.tau * bar / 24
                    crest = (.5 + .5 * math.sin(lobes * (angle - rotation))) ** 2
                    length = (2., 2.5, 3.5)[index] * band * (.16 + .84 * crest)
                    distance = radius + (1. + (4., 3., 2.)[index] * band) * math.sin(
                        lobes * (angle - rotation)
                    )
                    direction = QPointF(math.cos(angle), math.sin(angle))
                    bars.moveTo(direction * distance)
                    bars.lineTo(direction * (distance + length))
                painter.setPen(QPen(glow, 4.))
                painter.drawPath(bars)
                painter.setPen(QPen(rgb_character_brush(180) if rgb else color.lighter(180), 1.1 + band, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap))
                painter.drawPath(bars)
        painter.scale(character_scale, character_scale)
        blink = motion % 5.7
        eye_height = 5.5 if idle else 1.5 + 4. * min(1., abs(blink - 5.4) / .10)
        painter.setPen(Qt.PenStyle.NoPen)
        for _, x, y, width, height, strength in self.eye_poses(eye_height, eye_play):
            if strength:
                smile = QPainterPath(QPointF(x - width, y))
                smile.quadTo(QPointF(x, y - 9. * strength), QPointF(x + width, y))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for color, thickness in ((palette[0], 4.8), ("#faf0ff", 2.4)):
                    painter.setPen(QPen(QColor(color), thickness, Qt.PenStyle.SolidLine,
                                        Qt.PenCapStyle.RoundCap))
                    painter.drawPath(smile)
                painter.setPen(Qt.PenStyle.NoPen)
                continue
            center = QPointF(x, y)
            eye_color = (RGB_FRAME_COLORS[3 if x < 0 else 0] if rgb else palette[0])
            painter.setBrush(QColor(eye_color))
            painter.drawEllipse(center, width + 2.8, height + 2.)
            painter.setBrush(QColor("#faf0ff"))
            painter.drawEllipse(center, width, height)
        painter.restore()

    def artwork_for_palette(self, palette):
        if palette not in self.light_art_cache:
            source = self.purple_art
            if palette == "RGB":
                rgb = QPixmap(str(ASSETS / "Multicolor RGB Motherboard Trace Glow.png"))
                if not rgb.isNull() and rgb.size() == self.plate.size():
                    source = rgb
            art = QPixmap(source.size())
            art.fill(Qt.GlobalColor.transparent)
            layer = QPainter(art)
            layer.drawPixmap(0, 0, source)
            layer.setRenderHint(QPainter.RenderHint.Antialiasing)
            width, height = self.manifest["canvas"]
            layer.scale(art.width() / width, art.height() / height)
            layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
            logo = QRectF(*self.manifest["logo"]["rect"])
            emitters = [(logo.center().x(), logo.center().y(), 40., 61.)]
            for (x1, y1), (x2, y2) in self.manifest["leds"]:
                emitters.append(((x1 + x2) / 2, (y1 + y2) / 2,
                                 9. + .6 * abs(x2 - x1), 9. + .6 * abs(y2 - y1)))
            for x, y, rx, ry in emitters:
                layer.save()
                layer.translate(x, y)
                layer.scale(rx, ry)
                gradient = QRadialGradient(0., 0., 1.)
                gradient.setColorAt(.76, QColor("black"))
                gradient.setColorAt(1., QColor(Qt.GlobalColor.transparent))
                layer.fillRect(QRectF(-1., -1., 2., 2.), gradient)
                layer.restore()
            layer.end()
            self.light_art_cache[palette] = art
        return self.light_art_cache[palette]

    def music_bar_colors(self, values):
        if values["music_colors"] == "Single color":
            return (values["music_low"],) * 3
        if values["music_colors"] == "Frequency colors":
            return tuple(values[key] for key in ("music_low", "music_mid", "music_high"))
        return None

    def draw_trace_lighting(self, painter, rect, values, palette, mode, phase, voice,
                            original=False, music_bands=None, work_overlay=False):
        cap = values["cap"]
        if not cap:
            return
        color = palette[2]
        if not original and color not in self.trace_tints:
            if len(self.trace_tints) >= 8:
                self.trace_tints.clear()
            tinted = self.trace_mask.copy()
            layer = QPainter(tinted)
            layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            layer.fillRect(tinted.rect(), QColor(color))
            layer.end()
            self.trace_tints[color] = tinted
        bed = None if original else self.trace_tints[color]
        bed_level = .35 + .35 * (
            values["breathing"] if mode in ("Idle", "Standby", "Work") else .55 + .45 * voice
        )
        if mode == "Idle" or values["reduced"]:
            if bed is not None:
                painter.save()
                painter.setOpacity(cap * bed_level)
                painter.drawPixmap(rect, bed, QRectF(bed.rect()))
                painter.restore()
            return
        flashes = QPixmap(self.trace_mask.size())
        flashes.fill(Qt.GlobalColor.transparent)
        layer = QPainter(flashes)
        layer.setRenderHint(QPainter.RenderHint.Antialiasing)
        layer.scale(flashes.width() / rect.width(), flashes.height() / rect.height())
        rgb = values["palette"] == "RGB"
        hot = ("#d281ff", "#f396ff", "#ff7ce7") if values["palette"] == "Purple" else palette[1:]
        intensity = .30 + .70 * voice
        if mode == "Work":
            intensity = values["breathing"] + (1. - values["breathing"]) * voice
        if rgb:
            intensity = math.sqrt(intensity)
        if mode == "Standby":
            intensity *= .5
        music_colors = self.music_bar_colors(values) if music_bands is not None else None
        for trace in self.routes:
            band = trace.band
            pulse_color = QColor(RGB_TRACE_COLORS[trace.side][band]).lighter(150) if rgb else hot[band]
            speed = (110., 185., 290.)[band] * values["speed"]
            width = (19., 15., 11.)[band] * values["width"]
            if music_bands is not None:
                energy = min(1., music_bands[band] ** .65 * (1.22, 1.4, 1.65)[band])
                reach = trace.length * values["music_range"] / 100. * energy
                if reach > 1.:
                    ink = QColor(music_colors[band] if music_colors else pulse_color)
                    ink.setAlphaF(values["music_brightness"] * (.57 + .43 * energy))
                    layer.setPen(QPen(ink, values["music_thickness"], Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                                      Qt.PenJoinStyle.RoundJoin))
                    bar = QPainterPath()
                    for start, length, x, y, dx, dy in trace.segments:
                        if start >= reach:
                            break
                        if not start:
                            bar.moveTo(x, y)
                        fraction = min(1., (reach - start) / length)
                        bar.lineTo(x + dx * fraction, y + dy * fraction)
                    layer.drawPath(bar)
                if not work_overlay:
                    continue
            period = (trace.length + width) / speed + .46 / values["chase"]
            offset = .09 * trace.side + .12 * band
            starts = (offset,)
            if mode != "Standby" and (trace.length >= 155. or values["always_animate_tracers"]):
                starts += (offset + period * .5,)
            for start in starts:
                if phase >= start:
                    distance = ((phase - start) % period) * speed
                    trace.draw(layer, distance, width, pulse_color, light_output(intensity, 1.))
        layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        layer.drawPixmap(rect, self.trace_mask, QRectF(self.trace_mask.rect()))
        if bed is not None:
            layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
            layer.setOpacity(bed_level)
            layer.drawPixmap(rect, bed, QRectF(bed.rect()))
        layer.end()
        painter.save()
        painter.setOpacity(cap)
        if rgb and original:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        painter.drawPixmap(rect, flashes, QRectF(flashes.rect()))
        painter.restore()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#08070b"))
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        width, height = self.manifest["canvas"]
        scale = min(self.width() / width, self.height() / height)
        painter.save()
        painter.translate((self.width() - width * scale) / 2, (self.height() - height * scale) / 2)
        painter.scale(scale, scale)
        board_rect = QRectF(0, 0, width, height)
        painter.drawPixmap(board_rect, self.plate, QRectF(self.plate.rect()))
        values = self.settings()
        palette = PALETTES.get(values["palette"]) or tuple(values[key] for key in ("logo", "low", "mid", "high"))
        now = time.monotonic()
        elapsed = now - self.started
        live_voice = self.voice_level > .012
        music_preview = bool(self.preview and self.preview[0] == "Music")
        music = (music_preview or (live_voice and self.music_active and not self.preview)) and not self.show_full_paths
        source_bands = self.voice_bands
        if music_preview:
            beat_time = now - self.preview[2]
            source_bands = tuple(.12 + .73 * max(0., math.sin(beat_time * rate + offset)) ** 3
                                 for rate, offset in ((6.4, 0.), (9.6, 1.), (13.9, 2.)))
        music_bands = (tuple(min(1., band * values["music_sensitivity"]) for band in source_bands)
                       if music else None)
        mode = self.preview[0] if self.preview else ("Voice" if live_voice else "Work" if self.live_work_since is not None else "Idle")
        if music_preview:
            mode = "Voice"
        character_music = music and values["character_music"]
        if self.show_full_paths:
            mode = "Paths"
        activity_start = self.preview[2] if self.preview else self.voice_started if live_voice else self.live_work_since
        reduced = values["reduced"]
        idle = values["idle_level"] if values["idle"] != "Dark" else 0.
        cap = values["cap"]
        work_active = (mode == "Work" if self.preview else
                       not self.show_full_paths and self.live_work_since is not None)
        work_active = work_active and (values["work_text"] or values["work_voice"] or
                                      (not self.preview and "saved_windows" in self.live_work_sources))
        continuous_tracers = values["always_animate_tracers"] and mode in ("Idle", "Work", "Voice")
        standby_tracers = continuous_tracers and mode != "Voice" and not work_active
        traces_active = continuous_tracers or mode in ("Paths", "Voice") or work_active
        steady_circuits = mode == "Idle" and values["always_show_circuits"]
        original = (traces_active or steady_circuits) and values["palette"] in ("Purple", "RGB")
        if original and cap:
            artwork = self.artwork_for_palette(values["palette"])
            painter.setOpacity(cap)
            painter.drawPixmap(board_rect, artwork, QRectF(artwork.rect()))
            painter.setOpacity(1.)
        dim = QColor("black")
        dim.setAlphaF(values["dim"])
        painter.fillRect(board_rect, dim)
        emblem = idle
        leds = [idle] * 4
        if mode == "Idle" and values["idle"] == "Slow breathe" and not reduced:
            leds = [idle * (.72 + .28 * math.cos(elapsed * math.tau / 15))] * 4
        voice = 0.
        if mode == "Voice" and not reduced:
            if music:
                voice = max(music_bands)
            else:
                sample = preview_voice_level(now - self.preview[2], values["fade"]) if self.preview else self.voice_level
                voice = min(1., sample * values["sensitivity"])
        if traces_active:
            trace_mode = "Standby" if standby_tracers else "Work" if work_active else mode
            trace_start = self.live_work_since if work_active and not self.preview else activity_start
            phase = elapsed if continuous_tracers else now - trace_start if trace_start is not None else 0.
            if mode == "Paths":
                painter.save()
                for trace in self.routes:
                    trace.draw_centerline(painter, ("#63ffd6", "#ffdc68", "#59baff")[trace.band])
                painter.restore()
            else:
                self.draw_trace_lighting(painter, board_rect, values, palette, trace_mode, phase, voice,
                                         original, music_bands, work_overlay=music and work_active)
        elif steady_circuits and not original:
            self.draw_trace_lighting(painter, board_rect, values, palette, "Idle", 0., 0.)
        if mode == "Lights":
            leds, emblem = [1.] * 4, 1.
        elif mode == "Voice" and not reduced:
            emblem = idle + (1. - idle) * voice ** .72
            leds = [emblem] * 4
        for i, (start, end) in enumerate(self.manifest["leds"]):
            color = RGB_FRAME_COLORS[i] if values["palette"] == "RGB" else palette[1 + i % 3]
            paint_line(painter, QPointF(*start), QPointF(*end), color,
                       light_output(leds[i], cap), 3.5)
        bands = (0., 0., 0.)
        if mode == "Voice" and not reduced and (not music or character_music):
            if character_music:
                bands = music_bands
            elif self.preview:
                phase = now - self.preview[2]
                bands = tuple(voice * (.6 + .4 * math.sin(phase * rate)) for rate in (8., 13., 19.))
            else:
                # Speech usually carries less measured energy in the high band.
                # Boost it independently and compress peaks after smoothing the raw levels.
                bands = tuple(
                    min(1., band * gain * values["sensitivity"]) ** .72
                    for band, gain in zip(self.voice_bands, (1.25, 1.7, 3.2))
                )
        eye_play = None
        if mode == "Idle" and not reduced and values["idle_antics"] and self.eye_play:
            move, began = self.eye_play
            duration = values[EYE_DURATION_KEYS[move]]
            if duration:
                eye_play = (move, (now - began) / duration)
        character_scale = 1.
        if character_music and not reduced and values["character"] in (
            "Ink Blot", "Goo Axolotl", "Axolotl Head", "Jellyfish", "Demon Blot", "Sentinel", "Circuit Moth"
        ):
            character_scale += .14 * music_bands[0]
        if (mode == "Idle" and self.trip_started is not None and not reduced
                and values["trip_delay"] and values["idle"] != "Dark"):
            phase = max(0., min(1., (now - self.trip_started) / 4.8))
            character_scale = max(0., 1. - phase / .13, (phase - .87) / .13)
            eye_play = None
            if .09 <= phase <= .91:
                returning = phase >= .5
                departure = self.trip_traces[values["trip_departure"]]
                arrival = self.trip_traces[values["trip_return"]]
                if departure is arrival:
                    arrival = next(candidate for candidate in self.trip_traces.values()
                                   if candidate.side != departure.side)
                trace = arrival if returning else departure
                progress = (phase - (.5 if returning else .09)) / .41
                tail = 22.
                if returning:
                    # Trace strokes take their distance from the CPU, so move the pulse inward.
                    progress = 1. - progress
                head = progress * (trace.length + tail)
                trace.draw(painter, head, tail * 1.45, palette[0], cap * .28)
                trace.draw(painter, head, tail, palette[0], cap)
                trace.draw(painter, head, 8., QColor(palette[0]).lighter(185).name(), cap)
        character_voice = 0. if music and not character_music else voice
        character_mode = ("Work" if work_active else "Idle") if music and not character_music else mode
        character_emblem = idle if music and not character_music else emblem
        character_level = min(1., 5. * character_emblem) if character_mode in ("Idle", "Work") else character_emblem
        character_start = (self.live_work_since if music and not character_music and work_active
                           else activity_start)
        active_elapsed = (max(0., now - character_start)
                          if not reduced and character_start is not None and (work_active or character_voice) else None)
        self.draw_character(painter, palette, light_output(character_level, cap),
                            0. if reduced else elapsed, bands, work_active, character_voice, eye_play,
                            idle=character_mode == "Idle", character_scale=character_scale,
                            rgb=values["palette"] == "RGB", character=values["character"],
                            active_elapsed=active_elapsed)
        painter.restore()
        if self.preview or self.fallback:
            painter.setPen(QColor("#e6d6fa"))
            status = f"PREVIEW · {self.preview[0]}" if self.preview else ""
            if self.fallback:
                status += "   Selected display unavailable · windowed recovery"
            painter.drawText(16, self.height() - 16, status.strip())
        painter.end()

    def open_settings(self, display=None):
        if self.source is not None:
            self.source.open_settings(self)
            return
        if self.dialog:
            self.dialog.raise_()
            self.dialog.activateWindow()
            return
        self.dialog = Settings(self)
        self.dialog.finished.connect(self.close_settings)
        self.dialog.show()
        center = (display or self).geometry().center()
        self.dialog.move(center - self.dialog.rect().center())

    def close_settings(self, _):
        self.stop_preview()
        self.place()
        self.dialog.deleteLater()
        self.dialog = None


class Settings(QDialog):
    def __init__(self, board):
        super().__init__(board)
        self.board = board
        self.fields = {}
        self.probes = {}
        self.finished.connect(self.stop_probes)
        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setObjectName("evoSettings")
        self.setMinimumSize(560, 450)
        self.resize(710, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        header = QLabel("Evo Settings")
        header.setObjectName("settingsHeader")
        layout.addWidget(header)
        rail_and_content = QHBoxLayout()
        rail = QWidget()
        rail.setObjectName("settingsRail")
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(5, 6, 5, 6)
        rail_layout.setSpacing(3)
        navigation = QButtonGroup(self)
        self.pages = QStackedWidget()
        rail_scroll = QScrollArea()
        rail_scroll.setWidgetResizable(True)
        rail_scroll.setWidget(rail)
        rail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rail_scroll.setFixedWidth(166)
        rail_and_content.addWidget(rail_scroll)
        rail_and_content.addWidget(self.pages, 1)
        layout.addLayout(rail_and_content, 1)
        for index, (section, (description, controls)) in enumerate(SECTIONS.items()):
            nav = QPushButton(section)
            nav.setObjectName("settingsNav")
            nav.setMinimumHeight(27)
            nav.setCheckable(True)
            nav.setChecked(index == 0)
            nav.setToolTip(f"{section}\n{description}")
            nav.setAccessibleName(section)
            navigation.addButton(nav, index)
            rail_layout.addWidget(nav)
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(20, 16, 20, 16)
            form.setVerticalSpacing(10)
            title = QLabel(section)
            title.setObjectName("settingsSection")
            form.addRow(title)
            label = QLabel(description)
            label.setObjectName("settingsHint")
            label.setWordWrap(True)
            form.addRow(label)
            for key, caption, default, allowed in controls:
                if type(default) is bool:
                    field = QCheckBox()
                elif isinstance(default, float):
                    field = QDoubleSpinBox()
                    field.setRange(*allowed)
                    field.setSingleStep(.05)
                    if key == "music_range":
                        field.setDecimals(0)
                        field.setSingleStep(1.)
                        field.setSuffix("%")
                elif allowed == "color":
                    field = QLineEdit()
                    field.setMaxLength(7)
                else:
                    field = QComboBox()
                    if allowed == "screens":
                        field.addItem("Primary display (Windows default)", "Primary")
                        field.addItem("All connected displays", "All")
                        for screen in QApplication.screens():
                            bounds = screen.geometry()
                            field.addItem(f"{screen.name()} ({bounds.width()} × {bounds.height()})", screen_id(screen))
                        current = board.values[key]
                        if current == "Monitor 2":
                            field.addItem("Monitor 2 (automatic, legacy setting)", current)
                        elif field.findData(current) == -1:
                            field.addItem(f"{current} (disconnected)", current)
                    else:
                        for choice in allowed:
                            field.addItem(choice, choice)
                self.fields[key] = field
                self.set_value(key, board.values[key])
                form.addRow(caption, field)
            if controls:
                reset = QPushButton("Reset this section")
                reset.clicked.connect(lambda checked=False, items=controls: self.reset(items))
                form.addRow(reset)
                modes = {"Display": "Idle", "Colors and brightness": "Lights", "Speaking": "Voice",
                         "Silent work": "Work", "Idle and motion": "Idle", "Music Visualizer": "Music"}
                if section == "Character":
                    for label, mode in (("Idle", "Idle"), ("Silent Work", "Work"), ("Speaking", "Voice")):
                        button = QPushButton(f"Preview {label}")
                        button.clicked.connect(lambda checked=False, mode=mode: self.preview(mode))
                        form.addRow(button)
                elif section in modes:
                    button = QPushButton("Preview for 12 seconds")
                    button.clicked.connect(lambda checked=False, mode=modes[section]: self.preview(mode))
                    form.addRow(button)
            elif section == "Desktop":
                self.add_desktop_controls(form)
            elif section == "Display":
                full_paths = QCheckBox("Show full trace paths")
                full_paths.setChecked(board.show_full_paths)
                full_paths.toggled.connect(board.set_full_paths)
                form.addRow(full_paths)
            elif section == "Window activity":
                self.add_window_activity_controls(form)
            elif section == "Providers":
                self.provider_picker = QComboBox()
                self.provider_picker.addItems(PROVIDERS)
                add_provider = QPushButton("Add Provider")
                add_provider.clicked.connect(self.add_provider)
                provider_actions = QHBoxLayout()
                provider_actions.addWidget(self.provider_picker, 1)
                provider_actions.addWidget(add_provider)
                form.addRow(provider_actions)
                self.saved_providers = QComboBox()
                self.saved_providers.addItems(board.values["providers"])
                form.addRow("Configured provider", self.saved_providers)
                self.provider_details = QStackedWidget()
                form.addRow(self.provider_details)
                chatgpt_page = QWidget()
                form = QFormLayout(chatgpt_page)
                form.setContentsMargins(0, 8, 0, 0)
                self.provider_details.addWidget(chatgpt_page)
                self.planned_provider = QLabel()
                self.planned_provider.setWordWrap(True)
                self.provider_details.addWidget(self.planned_provider)
                self.saved_providers.currentTextChanged.connect(self.show_provider)
                form.addRow(QLabel("ChatGPT Desktop · Silent Work and Speaking"))
                for key, label in (("work_text", "Text Silent Work"), ("work_voice", "Voice Silent Work"),
                                   ("live_voice", "Live ChatGPT audio")):
                    linked = QCheckBox()
                    linked.setChecked(self.fields[key].isChecked())
                    linked.toggled.connect(self.fields[key].setChecked)
                    self.fields[key].toggled.connect(linked.setChecked)
                    form.addRow(label, linked)
                live_status = QLabel(board.live_status)
                live_status.setWordWrap(True)
                board.live_status_changed.connect(live_status.setText)
                form.addRow("Automatic text detection", live_status)
                codex_status = QLabel(board.codex_status)
                codex_status.setWordWrap(True)
                board.codex_status_changed.connect(codex_status.setText)
                form.addRow("Codex task activity", codex_status)
                voice_status = QLabel(board.voice_status)
                voice_status.setWordWrap(True)
                board.voice_status_changed.connect(voice_status.setText)
                form.addRow("Automatic audio detection", voice_status)
                self.probe_pid = QLineEdit()
                self.probe_pid.setPlaceholderText("Automatic when left blank")
                form.addRow("Process ID", self.probe_pid)
                self.text_candidate_seen = False
                for kind in ("Voice", "Text"):
                    state = QLabel("Unavailable · no live report")
                    state.setWordWrap(True)
                    process = QProcess(self)
                    self.probes[kind] = (process, state, bytearray())
                    process.readyReadStandardOutput.connect(lambda kind=kind: self.read_probe(kind))
                    process.finished.connect(lambda code, status, kind=kind: self.probe_finished(kind, code))
                    process.errorOccurred.connect(lambda error, kind=kind: self.probe_error(kind))
                    seconds = 60 if kind == "Text" else 30
                    button = QPushButton(f"Test real {kind.lower()} for {seconds} seconds")
                    button.clicked.connect(lambda checked=False, kind=kind: self.start_probe(kind))
                    form.addRow(button, state)
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                guide = QPushButton("Open Windows diagnostic instructions")
                guide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT / "README.md"))))
                form.addRow(guide)
            if section == "Colors and brightness":
                self.add_nav_colors(form)
                self.add_panel_colors(form)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.pages.addWidget(scroll)
        rail_layout.addStretch()
        navigation.idClicked.connect(self.pages.setCurrentIndex)
        controls = QHBoxLayout()
        restart = QPushButton("Restart Evo")
        restart.setToolTip("Restart Evo using the settings already saved with Apply.")
        restart.clicked.connect(self.restart_evo)
        controls.addWidget(restart)
        about = QPushButton("About")
        about.clicked.connect(lambda: QMessageBox.information(
            self, APP_NAME, f"{APP_NAME} {APP_VERSION}\nCustom Windows 11 desktop with an interactive motherboard."
        ))
        controls.addWidget(about)
        exit_evo = QPushButton("Exit Evo")
        exit_evo.clicked.connect(QApplication.instance().quit)
        controls.addWidget(exit_evo)
        self.save_status = QLabel()
        self.save_status.setObjectName("settingsHint")
        controls.addWidget(self.save_status, 1)
        for title, callback in (("Apply", self.apply), ("Close", self.reject)):
            button = QPushButton(title)
            if title == "Apply":
                button.setObjectName("settingsApply")
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.fields["palette"].currentIndexChanged.connect(self.update_theme)
        for key in ("logo", "low", "mid", "high"):
            self.fields[key].textChanged.connect(self.update_theme)
        self.update_theme()

    def add_desktop_controls(self, form):
        desktop = self.board.desktop
        replace = QCheckBox("Replace Windows taskbar")
        replace.setChecked(desktop.replace_taskbar)
        replace.toggled.connect(desktop.set_taskbar_replacement)
        form.addRow(replace)

        form.addRow(QLabel("Nav Bar"))
        position = QComboBox()
        position.setAccessibleName("Nav Bar position")
        for value, label in LAUNCHER_POSITIONS.items():
            position.addItem(label, value)
        position.setCurrentIndex(position.findData(desktop.launcher_position))
        position.currentIndexChanged.connect(
            lambda: desktop.set_launcher_position(position.currentData())
        )
        form.addRow("Nav Bar position", position)
        nav_size = QSpinBox()
        nav_size.setRange(65, 140)
        nav_size.setSuffix("%")
        nav_size.setValue(desktop.nav_size)
        nav_size.valueChanged.connect(lambda value: desktop.set_nav_layout(size=value))
        form.addRow("Nav Bar size", nav_size)
        nav_top = QCheckBox("Keep Nav Bar on top")
        nav_top.setChecked(desktop.nav_on_top)
        nav_top.toggled.connect(lambda value: desktop.set_nav_layout(on_top=value))
        form.addRow(nav_top)
        tiles = QPushButton("Manage Nav Bar tiles")
        tiles.clicked.connect(lambda: desktop.edit_sections(tiles))
        form.addRow(tiles)

        for kind in ("switcher", "status"):
            label = desktop.panel_label(kind)
            form.addRow(QLabel(label))
            on_top = QCheckBox(f"Keep {label.lower()} on top")
            on_top.setChecked(getattr(desktop, kind + "_on_top"))
            on_top.toggled.connect(lambda value, panel=kind: desktop.set_panel_options(panel, on_top=value))
            form.addRow(on_top)
            locked = QCheckBox(f"Lock {label.lower()} position")
            locked.setChecked(getattr(desktop, kind + "_locked"))
            locked.toggled.connect(lambda value, panel=kind: desktop.set_panel_options(panel, locked=value))
            form.addRow(locked)
            flip = QCheckBox(f"Flip {label.lower()} horizontally")
            flip.setChecked(desktop.panel_appearance[kind]["flipped"])
            flip.toggled.connect(lambda value, panel=kind: desktop.set_panel_appearance(panel, flipped=value))
            form.addRow(flip)
            dock = QPushButton(f"Dock {label.lower()} on Evo")
            dock.clicked.connect(lambda checked=False, panel=kind, checkbox=on_top: (
                desktop.dock_panel(panel), checkbox.setChecked(False)))
            form.addRow(dock)

        form.addRow(QLabel("Quick launch"))
        for label, key, checked in (
            ("Lock quick-launch icons", "locked", desktop.quick_locked),
            ("Snap quick-launch icons to grid", "grid", desktop.quick_grid),
            ("Show shortcut names", "labels", desktop.quick_labels),
        ):
            checkbox = QCheckBox(label)
            checkbox.setChecked(checked)
            checkbox.toggled.connect(lambda value, option=key: desktop.set_quick_options(**{option: value}))
            form.addRow(checkbox)
        size = QSpinBox()
        size.setRange(16, 96)
        size.setSuffix(" px")
        size.setValue(desktop.quick_size)
        size.valueChanged.connect(lambda value: desktop.set_quick_options(size=value))
        form.addRow("Quick-launch icon size", size)

    def add_nav_colors(self, form):
        desktop = self.board.desktop
        form.addRow(QLabel("Nav Bar appearance"))
        for label, key, current in (
            ("Nav Bar background", "background", desktop.nav_background),
            ("Nav Bar icon color", "icon_color", desktop.nav_icon_color),
        ):
            button = QPushButton(current or "Use Evo theme")

            def choose(checked=False, option=key, control=button, caption=label):
                value = QColor(control.text()) if control.text().startswith("#") else desktop.accent
                color = QColorDialog.getColor(value, self, caption)
                if color.isValid():
                    desktop.set_nav_appearance(**{option: color.name()})
                    control.setText(color.name())

            button.clicked.connect(choose)
            form.addRow(label, button)
            if key == "icon_color":
                use_theme = QPushButton("Use Evo theme for icons")
                use_theme.clicked.connect(lambda checked=False, control=button: (
                    desktop.set_nav_appearance(icon_color=""), control.setText("Use Evo theme")
                ))
                form.addRow(use_theme)
        transparency = QSpinBox()
        transparency.setRange(0, 100)
        transparency.setSuffix("%")
        transparency.setValue(desktop.nav_transparency)
        transparency.valueChanged.connect(lambda value: desktop.set_nav_appearance(transparency=value))
        form.addRow("Nav Bar background transparency", transparency)

    def add_panel_colors(self, form):
        desktop = self.board.desktop

        def color_button(kind, key, label):
            value = desktop.panel_appearance[kind][key]
            button = QPushButton(value or "Use Evo theme")

            def choose():
                initial = QColor(button.text()) if button.text().startswith("#") else desktop.accent
                color = QColorDialog.getColor(initial, self, label)
                if color.isValid():
                    desktop.set_panel_appearance(kind, **{key: color.name()})
                    button.setText(color.name())

            button.clicked.connect(choose)
            form.addRow(label, button)
            if key == "border":
                reset = QPushButton("Use Evo theme for border")

                def use_theme():
                    desktop.set_panel_appearance(kind, border="")
                    button.setText("Use Evo theme")

                reset.clicked.connect(use_theme)
                form.addRow(reset)

        for kind in ("switcher", "status"):
            label = desktop.panel_label(kind)
            form.addRow(QLabel(f"{label} appearance"))
            color_button(kind, "background", "Background color")
            transparency = QSpinBox()
            transparency.setRange(0, 100)
            transparency.setSuffix("%")
            transparency.setValue(desktop.panel_appearance[kind]["transparency"])
            transparency.valueChanged.connect(
                lambda value, panel=kind: desktop.set_panel_appearance(panel, transparency=value))
            form.addRow("Background transparency", transparency)
            color_button(kind, "border", "Border color")
            width = QSpinBox()
            width.setRange(0, 8)
            width.setSuffix(" px")
            width.setSpecialValueText("No border")
            width.setValue(desktop.panel_appearance[kind]["border_width"])
            width.valueChanged.connect(
                lambda value, panel=kind: desktop.set_panel_appearance(panel, border_width=value))
            form.addRow("Border width", width)

    def update_theme(self, *_):
        name = self.fields["palette"].currentData()
        colors = PALETTES.get(name)
        if colors is None:
            colors = tuple(self.fields[key].text() for key in ("logo", "low", "mid", "high"))
            if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
                return
        accent = QColor(colors[0]).lighter(155).name()
        selection = QColor(colors[1]).darker(255).name()
        rail = (f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {colors[0]}, "
                f"stop:.35 {colors[1]}, stop:.65 {colors[2]}, stop:1 {colors[3]})"
                if name == "RGB" else accent)
        self.setStyleSheet(f"""
            QDialog#evoSettings {{ background: #0b1019; color: #e5edf8; }}
            QLabel {{ color: #e5edf8; }}
            QLabel#settingsHeader {{
                font-size: 23px; font-weight: bold; padding: 8px 10px; color: {accent};
                border-bottom: 2px solid {rail};
            }}
            QLabel#settingsSection {{ font-size: 20px; font-weight: bold; color: {accent}; }}
            QLabel#settingsHint {{ color: #a9bcd2; }}
            QWidget#settingsRail {{ background: #101826; border: 1px solid #2a394f;
                                    border-left: 2px solid {rail}; border-radius: 6px; }}
            QScrollArea {{ background: #101826; border: 1px solid #2a394f; border-radius: 6px; }}
            QScrollArea > QWidget > QWidget {{ background: #101826; }}
            QPushButton, QComboBox, QDoubleSpinBox, QLineEdit, QTreeWidget {{
                background: #152033; color: #e5edf8; border: 1px solid #34445c;
                border-radius: 4px; padding: 6px 8px; selection-background-color: {selection};
            }}
            QPushButton:hover, QPushButton:focus, QLineEdit:focus, QComboBox:focus,
            QDoubleSpinBox:focus {{ border-color: {accent}; }}
            QPushButton:disabled {{ color: #78899e; }}
            QPushButton#settingsNav {{ padding: 3px 7px; text-align: left; background: #111c2d; color: {accent}; }}
            QPushButton#settingsNav:checked, QPushButton#settingsApply {{
                background: {selection}; border-color: {accent}; color: #f3f8ff;
            }}
            QComboBox QAbstractItemView {{ background: #152033; color: #e5edf8;
                                          selection-background-color: {selection}; }}
            QCheckBox {{ color: #e5edf8; spacing: 8px; }}
            QCheckBox::indicator {{ width: 16px; height: 16px; background: #0d1421;
                                    border: 1px solid #526881; border-radius: 3px; }}
            QCheckBox::indicator:checked {{ background: {accent}; border: 3px solid {selection}; }}
            QToolTip {{ color: #ecf5ff; background: #142132; border: 1px solid {accent}; }}
        """)

    def add_provider(self):
        name = self.provider_picker.currentText()
        if self.saved_providers.findText(name) < 0:
            self.saved_providers.addItem(name)
            self.save_status.setText("Apply to save changes.")
        self.saved_providers.setCurrentText(name)

    def show_provider(self, name):
        self.provider_details.setCurrentIndex(0 if name == "ChatGPT" else 1)
        self.planned_provider.setText(
            f"{name} · Planned\nConnection settings and activity effects will appear here when its integration is available."
        )

    def add_window_activity_controls(self, form):
        self.window_tracking = QCheckBox("Enable saved window detection")
        self.window_tracking.setChecked(self.board.values["watch_windows_enabled"])
        form.addRow(self.window_tracking)
        audio_status = QLabel(self.board.window_audio_status)
        audio_status.setWordWrap(True)
        self.board.window_audio_status_changed.connect(audio_status.setText)
        form.addRow("Playback status", audio_status)
        self.open_windows = QComboBox()
        self.open_windows.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("Open window", self.open_windows)
        actions = QHBoxLayout()
        for title, callback in (("Refresh", self.refresh_windows),
                                ("Save program", lambda: self.save_window_rule(True)),
                                ("Save exact title", lambda: self.save_window_rule(False))):
            button = QPushButton(title)
            button.clicked.connect(callback)
            actions.addWidget(button)
        form.addRow(actions)
        hint = QLabel("Select a saved match to choose its effect. Audio only and Music Visualizer use "
                      "the Windows voice helper to react to sound played by that program.")
        hint.setWordWrap(True)
        hint.setObjectName("settingsHint")
        form.addRow(hint)
        if not (ROOT / "voice-probe.exe").is_file():
            notice = QLabel("Audio-only effects require voice-probe.exe. See the Windows setup instructions.")
            notice.setWordWrap(True)
            notice.setObjectName("settingsHint")
            form.addRow(notice)
        self.saved_windows = QTreeWidget()
        self.saved_windows.setHeaderHidden(True)
        self.saved_windows.currentItemChanged.connect(self.expand_window_rule)
        self.saved_windows.setMinimumHeight(145)
        form.addRow("Saved matches", self.saved_windows)
        for rule in self.board.values["watched_windows"]:
            effect = ("music" if rule in self.board.values["window_music_rules"]
                      else "voice" if rule in self.board.values["window_audio_rules"] else "open")
            self.add_saved_rule(rule, effect)
        remove = QPushButton("Remove selected match")
        remove.clicked.connect(self.remove_window_rule)
        form.addRow(remove)
        self.refresh_windows()

    def refresh_windows(self):
        current = self.open_windows.currentData()
        self.open_windows.clear()
        entries = {(title, path) for title, path, _ in open_window_programs()}
        for title, path in sorted(entries, key=lambda row: row[0].casefold()):
            label = f"{title}  ·  {Path(path).name}" if path else title
            self.open_windows.addItem(label, (title, path))
        if not self.open_windows.count():
            self.open_windows.addItem("No open windows found")
        for index in range(self.open_windows.count()):
            if self.open_windows.itemData(index) == current:
                self.open_windows.setCurrentIndex(index)
                break

    def add_saved_rule(self, rule, effect="open"):
        if any(self.saved_windows.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole).casefold() == rule.casefold()
               for i in range(self.saved_windows.topLevelItemCount())):
            return
        label = f"Program · {Path(rule[4:]).name}" if rule.startswith("app:") else f"Window · {rule[6:]}"
        row = QTreeWidgetItem(self.saved_windows, [label])
        row.setData(0, Qt.ItemDataRole.UserRole, rule)
        row.setToolTip(0, rule.partition(":")[2])
        child = QTreeWidgetItem(row)
        choice = QComboBox(self.saved_windows)
        choice.addItem("While open · Silent Work", "open")
        choice.addItem("Audio only · Speaking", "voice")
        choice.addItem("Music Visualizer", "music")
        choice.setCurrentIndex(choice.findData(effect))
        choice.setAccessibleName(f"Activity effect for {label}")
        self.saved_windows.setItemWidget(child, 0, choice)

    def expand_window_rule(self, current, previous):
        if current and current.parent() is None:
            if previous and previous.parent() is not current:
                (previous.parent() or previous).setExpanded(False)
            current.setExpanded(True)

    def save_window_rule(self, program):
        selected = self.open_windows.currentData()
        if selected is None:
            return
        title, path = selected
        if program and not path:
            self.save_status.setText("Program path unavailable. Save the exact title instead.")
            return
        self.add_saved_rule(f"app:{path}" if program else f"title:{title}")
        self.save_status.setText("Apply to save changes.")

    def remove_window_rule(self):
        row = self.saved_windows.currentItem()
        if row:
            index = self.saved_windows.indexOfTopLevelItem(row.parent() or row)
            self.saved_windows.takeTopLevelItem(index)
            self.save_status.setText("Apply to save changes.")

    def start_probe(self, kind):
        process, label, buffer = self.probes[kind]
        if process.state() != QProcess.ProcessState.NotRunning:
            return
        target = self.probe_pid.text().strip()
        if target and not re.fullmatch(r"[1-9][0-9]{0,9}", target):
            label.setText("Enter a numeric ChatGPT.exe process ID.")
            return
        if not target:
            try:
                target = find_chatgpt_pid()
            except ValueError as error:
                label.setText(str(error))
                return
            except (OSError, subprocess.TimeoutExpired):
                label.setText("Automatic detection unavailable. Enter the PID from Task Manager.")
                return
        if kind == "Voice":
            executable = ROOT / "voice-probe.exe"
            if not executable.is_file():
                label.setText(f"ChatGPT PID {target} selected. Build voice-probe.exe using the diagnostic instructions.")
                return
            program, args = str(executable), [target, "30"]
        else:
            program = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" /
                          "WindowsPowerShell" / "v1.0" / "powershell.exe")
            args = ["-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(ROOT / "text-probe.ps1"), "-ChatGptPid", target, "-Seconds", "60"]
            self.text_candidate_seen = False
        buffer.clear()
        label.setText("Waiting for a live diagnostic…")
        process.start(program, args)

    def read_probe(self, kind):
        process, label, buffer = self.probes[kind]
        buffer.extend(bytes(process.readAllStandardOutput()))
        while b"\n" in buffer:
            line, _, remaining = buffer.partition(b"\n")
            buffer[:] = remaining
            try:
                record = json.loads(line)
            except ValueError:
                continue
            report = record.get(kind.lower())
            if report == "finished":
                continue
            if report:
                detail = record.get("reason", "")
                if kind == "Text":
                    self.text_candidate_seen |= report == "candidate"
                    self.board.set_live_work(report == "candidate")
                    history = ("Stop control detected during this test." if self.text_candidate_seen
                               else "Stop control has not been seen in this test.")
                    detail += f"\n{history}"
                if kind == "Voice" and "rms" in record:
                    detail = "RMS {:.4f} · low {:.3f} · mid {:.3f} · high {:.3f}".format(
                        *(record[key] for key in ("rms", "low", "mid", "high")))
                label.setText(f"Live diagnostic · {report}\n{detail}\nLast report {time.strftime('%H:%M:%S')}")

    def probe_finished(self, kind, code):
        self.read_probe(kind)
        if kind == "Text":
            self.board.set_live_work(False)
        _, label, _ = self.probes[kind]
        message = label.text()
        if code and "Live diagnostic" not in message:
            message = "Unavailable · see README for the terminal diagnostic."
        label.setText(f"Probe ended ({code})\n{message}")

    def probe_error(self, kind):
        _, label, _ = self.probes[kind]
        if kind == "Text":
            self.board.set_live_work(False)
        label.setText("Unavailable · diagnostic process could not start.")

    def stop_probes(self, _):
        self.board.set_live_work(False)
        for process, _, _ in self.probes.values():
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(150)

    def set_value(self, key, value):
        field = self.fields[key]
        if isinstance(field, QCheckBox):
            field.setChecked(value)
        elif isinstance(field, QDoubleSpinBox):
            field.setValue(value)
        elif isinstance(field, QComboBox):
            field.setCurrentIndex(field.findData(value))
        else:
            field.setText(value)

    def reset(self, controls):
        for key, _, default, _ in controls:
            self.set_value(key, default)

    def draft(self):
        values = {}
        for key, field in self.fields.items():
            if isinstance(field, QCheckBox):
                values[key] = field.isChecked()
            elif isinstance(field, QDoubleSpinBox):
                values[key] = field.value()
            elif isinstance(field, QComboBox):
                values[key] = field.currentData()
            else:
                value = field.text()
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                    QMessageBox.warning(self, "Color format", "Enter each custom color in #RRGGBB format.")
                    return None
                values[key] = value
        values["watch_windows_enabled"] = self.window_tracking.isChecked()
        rows = [self.saved_windows.topLevelItem(i) for i in range(self.saved_windows.topLevelItemCount())]
        values["watched_windows"] = tuple(row.data(0, Qt.ItemDataRole.UserRole) for row in rows)
        for key, effect in (("window_audio_rules", "voice"), ("window_music_rules", "music")):
            values[key] = tuple(row.data(0, Qt.ItemDataRole.UserRole) for row in rows
                                if self.saved_windows.itemWidget(row.child(0), 0).currentData() == effect)
        values["providers"] = tuple(self.saved_providers.itemText(i) for i in range(self.saved_providers.count()))
        return values

    def preview(self, mode):
        values = self.draft()
        if values:
            self.board.start_preview(mode, values)

    def apply(self):
        values = self.draft()
        if not values:
            return
        try:
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            temporary = CONFIG.with_suffix(".tmp")
            temporary.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
            temporary.replace(CONFIG)
        except OSError as error:
            QMessageBox.warning(self, "Unable to save settings", str(error))
            return
        self.board.values = values
        self.board.stop_preview()
        self.board.check_window_activity()
        self.board.place()
        self.raise_()
        self.save_status.setText("Settings saved.")

    def restart_evo(self):
        self.board.restart_requested = True
        QApplication.instance().quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--preview", choices=["Idle", "Lights", "Work", "Voice", "Music"])
    parser.add_argument("--startup", action="store_true", help="Launch Evo at Windows sign-in")
    parser.add_argument("--self-check", action="store_true", help="Render an offscreen frame and exit")
    options = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Evo Visualizer")
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    if options.self_check:
        board = Board(DEFAULTS.copy())
        board.resize(836, 471)
        frame = board.grab()
        if frame.isNull():
            raise RuntimeError("Qt could not render a board frame")
        print(f"{APP_NAME} rendered an offscreen frame.")
        return 0
    lock_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(lock_dir / "evo-visualizer.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        print(f"{APP_NAME} is already running or its lock is unavailable.")
        return 0
    app.setQuitOnLastWindowClosed(not options.startup)
    values = load_settings()
    if options.windowed:
        values["fullscreen"] = False
    board = Board(values, startup=options.startup)
    app.aboutToQuit.connect(board.stop_live_work)
    app.aboutToQuit.connect(board.stop_live_voice)
    app.aboutToQuit.connect(board.desktop.stop_guard)
    app.aboutToQuit.connect(board.desktop.hide_window_preview)
    board.live_timer.start()
    board.check_live_work()
    board.codex_timer.start()
    board.check_codex_work()
    board.voice_timer.start()
    board.check_live_voice()
    board.place()
    if options.preview:
        board.start_preview(options.preview, values)
    result = app.exec()
    if board.restart_requested:
        lock.unlock()
        started, _ = QProcess.startDetached(
            sys.executable, [str(Path(__file__).resolve()), *sys.argv[1:]], str(ROOT)
        )
        if not started:
            QMessageBox.warning(None, "Unable to restart Evo", "Open Evo again using your usual shortcut.")
            return 1
    return result


if __name__ == "__main__":
    sys.exit(main())
