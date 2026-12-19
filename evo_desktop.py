"""Evo's launcher and Windows desktop controls."""
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import UUID
import winreg

from PySide6.QtCore import QEvent, QFileInfo, QObject, QPoint, QPointF, QProcess, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFileIconProvider, QFrame, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QToolTip,
    QStyle, QToolButton, QVBoxLayout, QWidget,
)

user32 = ctypes.windll.user32
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
for function in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
    getattr(user32, function).argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = wintypes.LPARAM
user32.GetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetClassLongPtrW.restype = ctypes.c_size_t
user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]

LAUNCHER_POSITIONS = {
    "above_cpu": "Above CPU",
    "below_cpu": "Below CPU",
    "top": "Top edge",
    "bottom": "Bottom edge",
    "left": "Left edge",
    "right": "Right edge",
}


SECTIONS = {
    "Work": [], "AI Assistant": [], "Settings & Tools": ["ms-settings:"],
    "Music": ["shell:My Music"], "Games": [], "Control Panel": ["shell:ControlPanelFolder"],
    "This PC": ["shell:MyComputerFolder"], "Photos": ["shell:My Pictures"],
    "Downloads": ["shell:Downloads"],
}
SPECIAL_NAMES = {targets[0]: name for name, targets in SECTIONS.items() if targets}
DIRECT_SHORTCUTS = {
    name: SECTIONS[name][0] for name in ("Downloads", "This PC", "Control Panel", "Photos")
}
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]


class ShellFileInfo(ctypes.Structure):
    _fields_ = [
        ("icon", wintypes.HICON), ("index", ctypes.c_int), ("attributes", wintypes.DWORD),
        ("display_name", wintypes.WCHAR * 260), ("type_name", wintypes.WCHAR * 80),
    ]


def shell_app_icon(target):
    shell = ctypes.windll.shell32
    parse = shell.SHParseDisplayName
    parse.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                      wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    parse.restype = ctypes.c_long
    get_info = shell.SHGetFileInfoW
    get_info.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ShellFileInfo),
                         wintypes.UINT, wintypes.UINT]
    get_info.restype = ctypes.c_size_t
    free = ctypes.windll.ole32.CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    pidl = ctypes.c_void_p()
    path = target if target.startswith("shell:") else "shell:AppsFolder\\" + target
    if parse(path, None, ctypes.byref(pidl), 0, None) < 0 or not pidl:
        return QIcon()
    info = ShellFileInfo()
    try:
        if get_info(pidl, 0, ctypes.byref(info), ctypes.sizeof(info), 0x108) and info.icon:
            return QIcon(QPixmap.fromImage(QImage.fromHICON(info.icon)))
        return QIcon()
    finally:
        if info.icon:
            user32.DestroyIcon(info.icon)
        free(pidl)


def desktop_windows(shell=False):
    windows = []

    @ENUM
    def collect(handle, _):
        class_buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(handle, class_buffer, len(class_buffer))
        if shell:
            if class_buffer.value in SHELL_CLASSES:
                windows.append(handle)
            return True
        if (not user32.IsWindowVisible(handle) or user32.GetWindow(handle, 4)
                or class_buffer.value in SHELL_CLASSES | {"Progman", "WorkerW"}):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        length = user32.GetWindowTextLengthW(handle)
        if length and pid.value != os.getpid():
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(handle, title, len(title))
            if title.value.strip():
                windows.append((handle, title.value))
        return True

    user32.EnumWindows(collect, 0)
    return windows


def registered_uninstaller(name):
    commands = set()
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | view) as key:
                    for index in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, index)) as app:
                                display_name = winreg.QueryValueEx(app, "DisplayName")[0]
                                if display_name.casefold() != name.casefold():
                                    continue
                                command = winreg.QueryValueEx(app, "UninstallString")[0]
                                if command.strip():
                                    commands.add(command)
                        except OSError:
                            continue
            except OSError:
                continue
    return next(iter(commands)) if len(commands) == 1 else None


def media_key(key):
    user32.keybd_event(key, 0, 0, 0)
    user32.keybd_event(key, 0, 2, 0)


def audio_status():
    """Read the default Windows multimedia endpoint's master volume and mute."""
    def guid(value):
        return (ctypes.c_byte * 16).from_buffer_copy(UUID(value).bytes_le)

    def call(obj, index, result, args, *values):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[index])(obj, *values)

    com = ctypes.windll.ole32
    pointer = ctypes.c_void_p
    enumerator, device, endpoint = pointer(), pointer(), pointer()
    initialized = com.CoInitializeEx(None, 2) >= 0
    try:
        clsid = guid("bcde0395-e52f-467c-8e3d-c4579291692e")
        iid = guid("a95664d2-9614-4f35-a746-de8db63617e6")
        if com.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(enumerator)) < 0:
            return None
        if call(enumerator, 4, ctypes.c_long, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(pointer)),
                0, 1, ctypes.byref(device)) < 0:
            return None
        iid = guid("5cdf2c82-841e-4546-9722-0cf74078229a")
        if call(device, 3, ctypes.c_long, (pointer, ctypes.c_ulong, pointer, ctypes.POINTER(pointer)),
                ctypes.byref(iid), 23, None, ctypes.byref(endpoint)) < 0:
            return None
        volume, mute = ctypes.c_float(), wintypes.BOOL()
        if (call(endpoint, 9, ctypes.c_long, (pointer,), ctypes.byref(volume)) < 0
                or call(endpoint, 15, ctypes.c_long, (pointer,), ctypes.byref(mute)) < 0):
            return None
        return round(volume.value * 100), bool(mute.value)
    finally:
        for obj in (endpoint, device, enumerator):
            if obj:
                call(obj, 2, ctypes.c_ulong, ())
        if initialized:
            com.CoUninitialize()


class BoardDisplay(QFrame):
    def __init__(self, desktop):
        super().__init__(desktop.board)
        self.desktop = desktop

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width() - 1, self.height() - 1
        bezel = QPainterPath()
        bezel.moveTo(0, 17)
        bezel.lineTo(17, 0)
        bezel.lineTo(width, 0)
        bezel.lineTo(width, height - 13)
        bezel.lineTo(width - 13, height)
        bezel.lineTo(0, height)
        bezel.closeSubpath()
        metal = QLinearGradient(0, 0, 0, height)
        for position, color in ((0., "#34393f"), (.06, "#101419"), (.92, "#080a0c"), (1., "#292d32")):
            metal.setColorAt(position, QColor(color))
        painter.setBrush(metal)
        painter.setPen(QPen(QColor("#444950"), 1))
        painter.drawPath(bezel)

        screen = QRectF(9, 8, width - 18, height - 16)
        glass = QLinearGradient(screen.topLeft(), screen.bottomRight())
        tint = QColor(self.desktop.accent).darker(550)
        glass.setColorAt(0., tint)
        glass.setColorAt(.48, QColor("#080b0e"))
        glass.setColorAt(1., QColor("#11151a"))
        painter.setBrush(glass)
        painter.setPen(QPen(QColor("#030405"), 2))
        painter.drawRect(screen)
        accent = QColor(self.desktop.accent)
        accent.setAlpha(165)
        painter.setPen(QPen(accent, 1.5))
        painter.drawLine(QPointF(20, 3), QPointF(min(83, width - 12), 3))
        painter.drawLine(QPointF(width - 46, height - 4), QPointF(width - 16, height - 4))


class CpuDrawer(QFrame):
    def __init__(self, desktop):
        super().__init__(desktop.popup)
        self.desktop = desktop

    def outline(self, margin):
        rect = QRectF(self.rect()).adjusted(margin, margin, -margin, -margin)
        x, y, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
        cut = min(rect.width(), rect.height()) * .09
        return QPolygonF([QPointF(px, py) for px, py in (
            (x + cut, y), (right - cut, y), (right, y + cut), (right, bottom - cut),
            (right - cut, bottom), (x + cut, bottom), (x, bottom - cut), (x, y + cut),
        )])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMask(QRegion(self.outline(0).toPolygon()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = QColor(self.desktop.accent)
        edge.setAlpha(165)
        painter.setBrush(QColor(10, 14, 19, 175))
        painter.setPen(QPen(edge, 1.3))
        painter.drawPolygon(self.outline(1))
        edge.setAlpha(60)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(edge, 1))
        painter.drawPolygon(self.outline(5))


class QuickLaunchButton(QToolButton):
    def __init__(self, desktop, target):
        super().__init__(desktop.board)
        self.desktop = desktop
        self.target = target
        self.drag_origin = None
        self.dragging = False
        self.setFixedSize(72, 60)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.clicked.connect(lambda: desktop.launch(target))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_origin = event.globalPosition().toPoint()
            self.start_position = self.pos()
            self.dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_origin is not None and not self.desktop.quick_locked:
            delta = event.globalPosition().toPoint() - self.drag_origin
            if self.dragging or delta.manhattanLength() >= QApplication.startDragDistance():
                self.dragging = True
                self.setDown(False)
                self.move(self.desktop.bound_quick(self, self.start_position + delta))
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_origin = None
            if self.dragging:
                self.dragging = False
                self.desktop.store_quick(self)
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("Change icon (.ico)…", lambda: self.desktop.change_quick_icon(self.target))
        menu.addAction("Remove quick-launch icon", lambda: self.desktop.remove_quick(self.target))
        menu.exec(event.globalPos())


class DesktopPanel(QFrame):
    def __init__(self, desktop, kind):
        super().__init__(desktop.board)
        self.desktop = desktop
        self.kind = kind

    def paintEvent(self, event):
        if not self.isWindow():
            return
        appearance = self.desktop.panel_appearance[self.kind]
        background = QColor(appearance["background"])
        background.setAlpha(round(255 * (1 - appearance["transparency"] / 100)))
        border = QColor(appearance["border"] or self.desktop.accent)
        width = appearance["border_width"]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(background)
        painter.setPen(QPen(border, width) if width else Qt.PenStyle.NoPen)
        inset = width / 2
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), 6, 6)


class PanelGrip(QLabel):
    def __init__(self, desktop, kind):
        super().__init__("⠿")
        self.desktop = desktop
        self.kind = kind
        self.offset = None
        self.dragging = False
        self.update_lock()

    def update_lock(self):
        locked = getattr(self.desktop, self.kind + "_locked")
        self.setCursor(Qt.CursorShape.ArrowCursor if locked else Qt.CursorShape.SizeAllCursor)
        label = self.desktop.panel_label(self.kind)
        self.setToolTip(f"{label} is locked" if locked else f"Drag {label.lower()}")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not getattr(self.desktop, self.kind + "_locked"):
            self.origin = event.globalPosition().toPoint()
            self.offset = self.origin - self.desktop.panel_for(self.kind).mapToGlobal(QPoint())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.offset is None or getattr(self.desktop, self.kind + "_locked"):
            return
        point = event.globalPosition().toPoint()
        if not self.dragging and (point - self.origin).manhattanLength() < QApplication.startDragDistance():
            return
        owner = self.desktop.panel_owner()
        if not self.dragging:
            self.dragging = True
            owner.float_panel(self.kind, point - self.offset)
            self.grabMouse()
        owner.panel_for(self.kind).move(point - self.offset)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.offset = None
        if self.dragging:
            self.dragging = False
            self.releaseMouse()
            self.desktop.panel_owner().save_panel_position(self.kind)


class ThumbnailProperties(ctypes.Structure):
    _fields_ = [
        ("flags", wintypes.DWORD), ("destination", wintypes.RECT),
        ("source", wintypes.RECT), ("opacity", ctypes.c_ubyte),
        ("visible", wintypes.BOOL), ("client_only", wintypes.BOOL),
    ]


class WindowPreview(QFrame):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.thumbnail = ctypes.c_void_p()
        self.setFixedWidth(308)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.surface = QWidget()
        self.surface.setFixedHeight(164)
        layout.addWidget(self.surface)

    def close_preview(self):
        if self.thumbnail:
            ctypes.windll.dwmapi.DwmUnregisterThumbnail(self.thumbnail)
            self.thumbnail = ctypes.c_void_p()
        self.hide()

    def show_window(self, button, handle, title, accent):
        self.close_preview()
        self.setStyleSheet(
            f"WindowPreview {{ background: #10151e; border: 1px solid {accent.name()}; }}"
            "QLabel { color: #f4f6fc; }"
        )
        self.title.setText(title)
        dwm = ctypes.windll.dwmapi
        dwm.DwmRegisterThumbnail.argtypes = [wintypes.HWND, wintypes.HWND,
                                             ctypes.POINTER(ctypes.c_void_p)]
        dwm.DwmQueryThumbnailSourceSize.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.SIZE)]
        dwm.DwmUpdateThumbnailProperties.argtypes = [ctypes.c_void_p, ctypes.POINTER(ThumbnailProperties)]
        dwm.DwmUnregisterThumbnail.argtypes = [ctypes.c_void_p]
        source = wintypes.SIZE()
        available = (dwm.DwmRegisterThumbnail(int(self.winId()), handle,
                                               ctypes.byref(self.thumbnail)) == 0
                     and dwm.DwmQueryThumbnailSourceSize(self.thumbnail, ctypes.byref(source)) == 0
                     and source.cx > 0 and source.cy > 0)
        self.surface.setVisible(available)
        self.adjustSize()
        self.layout().activate()
        anchor = button.mapToGlobal(QPoint())
        screen = QApplication.screenAt(anchor) or button.screen()
        self.windowHandle().setScreen(screen)
        area = screen.availableGeometry()
        x = min(max(anchor.x() + (button.width() - self.width()) // 2, area.left()),
                max(area.left(), area.right() - self.width() + 1))
        y = anchor.y() - self.height() - 6
        if y < area.top():
            y = min(anchor.y() + button.height() + 6, area.bottom() - self.height() + 1)
        self.move(x, max(area.top(), y))
        if available:
            ratio = self.devicePixelRatioF()
            rect = self.surface.geometry()
            scale = min(rect.width() / source.cx, rect.height() / source.cy)
            width, height = source.cx * scale, source.cy * scale
            left = rect.x() + (rect.width() - width) / 2
            top = rect.y() + (rect.height() - height) / 2
            dest = wintypes.RECT(round(left * ratio), round(top * ratio),
                                  round((left + width) * ratio), round((top + height) * ratio))
            props = ThumbnailProperties(0xD, dest, wintypes.RECT(), 255, True, False)
            if dwm.DwmUpdateThumbnailProperties(self.thumbnail, ctypes.byref(props)) != 0:
                dwm.DwmUnregisterThumbnail(self.thumbnail)
                self.thumbnail = ctypes.c_void_p()
                self.surface.hide()
                self.adjustSize()
        self.show()


class TileLauncher(QWidget):
    def __init__(self, desktop):
        super().__init__(desktop.board)
        self.desktop = desktop
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hover = None
        self.drag_tile = None
        self.dragging = False
        self.hover_label = QLabel(desktop.board)
        self.hover_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hover_label.hide()

    def geometry_for_board(self):
        board = self.desktop.board
        width, height = board.manifest["canvas"]
        scale = min(board.width() / width, board.height() / height)
        center = QPointF((board.width() - width * scale) / 2,
                         (board.height() - height * scale) / 2) + board.cpu_center * scale
        inner = min(118 * scale, center.y() * .65)
        outer = min(180 * scale, center.y() - 8)
        return center, inner, outer

    def tiles(self):
        center, inside, _ = self.geometry_for_board()
        names = self.desktop.tile_names
        position = self.desktop.launcher_position
        base_size = max(27, min(58, round(inside * .26)))
        size = max(20, round(base_size * self.desktop.nav_size / 100))
        gap = max(3, round(size * .09))
        pitch = size + gap
        vertical = position in ("left", "right")
        available = self.height() if vertical else self.width()
        span = available - 24 if vertical else min(available - 24, round(inside * 3.7))
        per_row = max(1, (span + gap) // pitch)
        for start in range(0, len(names), per_row):
            row = names[start:start + per_row]
            offset = (start // per_row) * pitch
            length = len(row) * pitch - gap
            for index, name in enumerate(row):
                along = index * pitch
                if vertical:
                    x = 12 + offset if position == "left" else self.width() - 12 - size - offset
                    y = (self.height() - length) / 2 + along
                else:
                    x = center.x() - length / 2 + along
                    if position == "above_cpu":
                        y = center.y() - inside * .86 - size - offset
                    elif position == "below_cpu":
                        y = center.y() + inside * .86 + offset
                    elif position == "top":
                        y = 12 + offset
                    else:
                        y = self.height() - 12 - size - offset
                yield name, QRectF(x, y, size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tiles = list(self.tiles())
        if tiles:
            rail = QRectF(tiles[0][1])
            for _, tile in tiles[1:]:
                rail = rail.united(tile)
            rail.adjust(-5, -3, 5, 3)
            edge = QColor(self.desktop.accent)
            edge.setAlpha(80)
            painter.setPen(QPen(edge, 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rail, 5, 5)
        for name, tile in tiles:
            active = name in (self.hover, self.desktop.section)
            painter.save()
            painter.translate(tile.topLeft())
            painter.scale(tile.width() / 100, tile.height() / 100)
            self.paint_tile(painter, active)
            painter.restore()

            size = max(13, round(tile.width() * .43))
            icon = self.desktop.tile_icon(name, size)
            painter.drawPixmap(round(tile.center().x() - size / 2),
                               round(tile.center().y() - size / 2), icon)

    def paint_tile(self, painter, active):
        fill = QColor(self.desktop.nav_background)
        fill.setAlpha(round(255 * (1 - self.desktop.nav_transparency / 100)))
        edge = QColor(self.desktop.nav_icon_color or self.desktop.accent)
        edge.setAlpha(210 if active else 55)
        painter.setBrush(fill)
        painter.setPen(QPen(edge, 1.8 if active else 1))
        painter.drawRoundedRect(QRectF(5, 5, 90, 90), 10, 10)

    def show_hover_label(self):
        if not self.hover or self.dragging:
            self.hover_label.hide()
            return
        tile = next((rect for name, rect in self.tiles() if name == self.hover), None)
        if tile is None:
            self.hover_label.hide()
            return
        accent = self.desktop.accent
        self.hover_label.setStyleSheet(
            f"background: #10151e; color: #f4f6fc; border: 1px solid {accent.name()};"
            " border-radius: 3px; padding: 4px 8px;"
        )
        self.hover_label.setText(self.hover)
        self.hover_label.adjustSize()
        bounds = self.desktop.board.rect()
        x = max(0, min(round(tile.center().x() - self.hover_label.width() / 2),
                       bounds.width() - self.hover_label.width()))
        y = round(tile.top()) - self.hover_label.height() - 6
        if y < 0:
            y = round(tile.bottom()) + 6
        self.hover_label.move(self.desktop.board.mapToGlobal(QPoint(x, y)) if self.isWindow() else QPoint(x, y))
        self.hover_label.show()
        self.hover_label.raise_()

    def tile_at(self, point):
        return next((name for name, tile in self.tiles() if tile.contains(point)), None)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_tile = self.tile_at(event.position())
            self.drag_origin = event.position()
            self.dragging = False
            event.accept()

    def mouseMoveEvent(self, event):
        self.hover = self.tile_at(event.position())
        if self.drag_tile and (event.position() - self.drag_origin).manhattanLength() >= QApplication.startDragDistance():
            self.dragging = True
        cursor = Qt.CursorShape.ClosedHandCursor if self.dragging else Qt.CursorShape.PointingHandCursor
        self.setCursor(cursor if self.hover or self.dragging else Qt.CursorShape.ArrowCursor)
        self.show_hover_label()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.show_hover_label()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        target = self.tile_at(event.position())
        source, dragging = self.drag_tile, self.dragging
        self.drag_tile = None
        self.dragging = False
        self.setCursor(Qt.CursorShape.PointingHandCursor if target else Qt.CursorShape.ArrowCursor)
        if target and source and dragging and source != target:
            names = self.desktop.tile_names
            self.desktop.move_tile(source, names.index(target) - names.index(source))
        elif source and source == target and not dragging:
            self.desktop.show_section(target)
        self.show_hover_label()
        self.update()

    def contextMenuEvent(self, event):
        for name, tile in self.tiles():
            if tile.contains(event.pos()):
                self.desktop.tile_menu(name, event.globalPos())
                return

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.desktop.close_overlays()
            return
        super().keyPressEvent(event)


class DesktopUI(QObject):
    def __init__(self, board, config, palette):
        super().__init__(board)
        self.board = board
        self.native_icons = {}
        self.start_shortcuts = None
        self.config = config
        self.palette = palette
        try:
            saved = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.sections = saved.get("sections", SECTIONS.copy())
        self.direct_shortcuts = saved.get("direct_shortcuts", DIRECT_SHORTCUTS.copy())
        default_tiles = [*self.sections, "All Programs"]
        self.tile_names = [name for name in saved.get("tile_names", default_tiles)
                           if name in default_tiles]
        self.favorites = saved.get("favorites", [])
        self.quick_launch = saved.get("quick_launch", {})
        self.quick_locked = saved.get("quick_locked", False)
        self.quick_grid = saved.get("quick_grid", True)
        self.quick_buttons = {}
        self.quick_labels = saved.get("quick_labels", True)
        self.quick_size = max(16, min(96, int(saved.get("quick_size", 24))))
        self.nav_background = saved.get("nav_background", "#080a10")
        self.nav_icon_color = saved.get("nav_icon_color", "")
        self.nav_transparency = max(0, min(100, int(saved.get("nav_transparency", 12))))
        self.launcher_position = saved.get("launcher_position", "above_cpu")
        if self.launcher_position not in LAUNCHER_POSITIONS:
            self.launcher_position = "above_cpu"
        self.nav_size = max(65, min(140, int(saved.get("nav_size", 100))))
        self.nav_on_top = saved.get("nav_on_top", False)
        self.switcher_position = saved.get("switcher_position")
        self.switcher_locked = saved.get("switcher_locked", False)
        self.switcher_on_top = saved.get("switcher_on_top", False)
        self.status_position = saved.get("status_position")
        self.status_locked = saved.get("status_locked", False)
        self.status_on_top = saved.get("status_on_top", False)
        saved_appearance = saved.get("panel_appearance", {})
        self.panel_appearance = {
            kind: {"background": "#0c1018", "transparency": 0, "border": "", "border_width": 0, "flipped": False,
                   **saved_appearance.get(kind, {})}
            for kind in ("switcher", "status")
        }
        self.replace_taskbar = saved.get("replace_taskbar", False)
        self.apps = {}
        self.app_names = saved.get("app_names", {})
        self.tray_pause_until = 0.
        self.windows = []
        self.offset = 0
        self.guard = None
        self.popup = self.launcher = TileLauncher(self)
        self.controls = QWidget(self.popup)
        controls = QHBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        self.power = QPushButton("⏻  Power")
        self.power.clicked.connect(lambda: self.power_menu(self.power))
        controls.addWidget(self.power)
        settings = QPushButton("⚙  Settings")
        settings.clicked.connect(self.open_board_settings)
        controls.addWidget(settings)
        self.controls.hide()
        self.drawer = CpuDrawer(self)
        self.drawer.hide()
        self.drawer.setObjectName("appDrawer")
        layout = QVBoxLayout(self.drawer)
        layout.setContentsMargins(15, 14, 15, 14)
        self.search = QLineEdit(placeholderText="Find an app")
        self.search.textChanged.connect(self.populate)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMaximumHeight(210)
        self.list.itemClicked.connect(lambda item: self.launch(item.data(Qt.ItemDataRole.UserRole)))
        self.list.installEventFilter(board)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.app_menu)
        layout.addWidget(self.list)
        self.search.hide()
        self.list.hide()
        self.section = None

        self.panel = self.make_panel("switcher")
        self.status_panel = self.make_panel("status")
        self.switcher_grip = PanelGrip(self, "switcher")
        self.status_grip = PanelGrip(self, "status")
        switcher_row = self.switcher_row = QHBoxLayout(self.panel)
        switcher_row.setContentsMargins(8, 4, 8, 4)
        switcher_row.setSpacing(4)
        switcher_row.addWidget(self.switcher_grip)
        self.tabs = QHBoxLayout()
        self.tabs.setSpacing(2)
        self.tabs.setDirection(QHBoxLayout.Direction.RightToLeft)
        switcher_row.addLayout(self.tabs, 1)
        footer = self.status_row = QHBoxLayout(self.status_panel)
        footer.setContentsMargins(8, 4, 8, 4)
        self.clock = QLabel()
        footer.setSpacing(3)
        footer.addWidget(self.status_grip)
        footer.addStretch()
        self.audio = QToolButton()
        self.audio.clicked.connect(lambda: os.startfile("ms-settings:sound"))
        footer.addWidget(self.audio)
        self.network = QToolButton()
        self.network.clicked.connect(lambda: os.startfile("ms-settings:network-status"))
        footer.addWidget(self.network)
        self.tray = QToolButton()
        for button in (self.audio, self.network, self.tray):
            button.setObjectName("boardStatus")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tray.setToolTip("Show Windows notification icons")
        self.tray.clicked.connect(self.open_tray)
        footer.addWidget(self.tray)
        footer.addWidget(self.clock)
        self.clock.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.panel.installEventFilter(board)
        self.window_preview = WindowPreview(board)
        self.preview_button = None
        self.preview_timer = QTimer(self, interval=350, singleShot=True)
        self.preview_timer.timeout.connect(self.show_window_preview)
        self.tray_process = QProcess(board)
        self.tray_process.finished.connect(self.tray_finished)
        self.process = QProcess(board)
        self.process.finished.connect(self.apps_loaded)
        self.timer = QTimer(board, interval=900)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.theme()
        self.popup.show()
        QApplication.instance().installEventFilter(self)

    def save(self):
        self.config.parent.mkdir(parents=True, exist_ok=True)
        temp = self.config.with_suffix(".tmp")
        owner = self.board.source.desktop if self.board.source is not None else self
        temp.write_text(json.dumps({
            "sections": self.sections, "favorites": self.favorites,
            "tile_names": self.tile_names, "direct_shortcuts": self.direct_shortcuts,
            "app_names": self.app_names, "launcher_position": self.launcher_position,
            "quick_launch": self.quick_launch, "quick_locked": self.quick_locked, "quick_grid": self.quick_grid,
            "quick_labels": self.quick_labels, "quick_size": self.quick_size,
            "nav_background": self.nav_background, "nav_icon_color": self.nav_icon_color,
            "nav_transparency": self.nav_transparency,
            "replace_taskbar": owner.replace_taskbar,
            "nav_size": self.nav_size, "nav_on_top": self.nav_on_top,
            "switcher_position": self.switcher_position, "switcher_locked": self.switcher_locked,
            "switcher_on_top": self.switcher_on_top,
            "status_position": self.status_position, "status_locked": self.status_locked,
            "status_on_top": self.status_on_top, "panel_appearance": self.panel_appearance,
        }, indent=2), encoding="utf-8")
        temp.replace(self.config)
        source = self.board.source or self.board
        for display in (source, *source.display_boards.values()):
            desktop = display.desktop
            if desktop is not self:
                for name in ("sections", "favorites", "tile_names", "direct_shortcuts", "app_names", "quick_launch"):
                    setattr(desktop, name, getattr(self, name).copy())
                desktop.launcher_position = self.launcher_position
                for name in ("quick_locked", "quick_grid", "quick_labels", "quick_size",
                             "nav_background", "nav_icon_color", "nav_transparency", "nav_size", "nav_on_top",
                             "switcher_position", "switcher_locked", "switcher_on_top",
                             "status_position", "status_locked", "status_on_top"):
                    setattr(desktop, name, getattr(self, name))
                desktop.panel_appearance = {kind: colors.copy()
                                            for kind, colors in self.panel_appearance.items()}
                desktop.apply_panel_order()
                desktop.panel.update()
                desktop.status_panel.update()
                desktop.switcher_grip.update_lock()
                desktop.status_grip.update_lock()
                desktop.place()
                desktop.sync_quick()
                if desktop.section not in desktop.tile_names:
                    desktop.close_overlays()
                else:
                    desktop.populate()
                    desktop.update_launcher()

    def theme(self):
        colors = [QColor(color) for color in self.palette()]
        self.accent = colors[0]
        if self.accent.hsvSaturation() < 55:
            self.accent = max(colors, key=lambda color: color.hsvSaturation())
        if self.board.settings()["palette"] == "RGB":
            self.accent = QColor("#23e7ff")
        color = self.accent.name()
        style = f"""
            QListWidget, QLineEdit {{ background: transparent; color: #f1f4ff; border: 0; }}
            #desktopPanel QLabel {{ font-family: "Cascadia Mono", Consolas; color: {color}; }}
            QLabel {{ color: #e6ebfa; }}
            QPushButton, QToolButton {{ background: rgba(13, 17, 22, 225); color: #eff3ff;
                border: 1px solid #414754; border-radius: 2px; padding: 4px 8px; }}
            QPushButton:hover, QToolButton:hover {{ border-color: {color}; }}
            QToolButton#boardStatus, QToolButton#boardStatus:hover, QToolButton#boardStatus:pressed {{
                background: transparent; border: none; padding: 3px; }}
            QListWidget::item:selected {{ background: {color}; color: #080c12; }}
        """
        self.apply_panel_order()
        self.panel.setStyleSheet(style)
        self.status_panel.setStyleSheet(style)
        self.panel.update()
        self.status_panel.update()
        self.popup.setStyleSheet(style)
        self.tray.setIcon(self.status_icon("tray"))
        self.sync_quick()
        self.update_launcher()

    def apply_panel_order(self):
        left = QHBoxLayout.Direction.LeftToRight
        right = QHBoxLayout.Direction.RightToLeft
        switcher_flipped = self.panel_appearance["switcher"]["flipped"]
        self.switcher_row.setDirection(right if switcher_flipped else left)
        self.tabs.setDirection(left if switcher_flipped else right)
        self.status_row.setDirection(right if self.panel_appearance["status"]["flipped"] else left)

    def set_panel_appearance(self, kind, **changes):
        owner = self.panel_owner()
        owner.panel_appearance[kind].update(changes)
        owner.apply_panel_order()
        owner.panel_for(kind).update()
        owner.save()

    def make_panel(self, kind):
        panel = DesktopPanel(self, kind)
        panel.setObjectName("desktopPanel")
        panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        panel.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        panel.customContextMenuRequested.connect(lambda point: self.panel_menu(kind, point))
        return panel

    def panel_for(self, kind):
        return self.panel if kind == "switcher" else self.status_panel

    def panel_label(self, kind):
        return "Window switcher" if kind == "switcher" else "Status panel"

    def panel_owner(self):
        return self.board.source.desktop if self.board.source is not None else self

    def place(self):
        width, height = self.board.manifest["canvas"]
        scale = min(self.board.width() / width, self.board.height() / height)
        panel_width = min(self.board.width() - 10, max(235, round(width * .177 * scale)))
        status_height = max(38, self.status_panel.sizeHint().height())
        switcher_height = max(36, self.panel.sizeHint().height())
        self.position_popup()
        if self.popup.isVisible():
            self.popup.raise_()
        self.place_panel("status", panel_width, status_height, 5, self.status_grip)
        self.place_panel("switcher", panel_width, switcher_height, status_height + 7, self.switcher_grip)
        self.render_tabs()
        self.position_quick()

    def place_panel(self, kind, width, height, bottom, grip):
        panel = self.panel_for(kind)
        panel.resize(width, height)
        if self.board.source is None and (getattr(self, kind + "_position") or getattr(self, kind + "_on_top")):
            if not grip.dragging:
                self.restore_panel(kind)
        else:
            if panel.isWindow():
                panel.setParent(self.board, Qt.WindowType.Widget)
                panel.show()
            panel.move(self.board.width() - width - 5, self.board.height() - height - bottom)
        panel.raise_()

    def float_panel(self, kind, point):
        panel = self.panel_for(kind)
        on_top = getattr(self, kind + "_on_top")
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        already_on_top = bool(panel.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if not panel.isWindow() or already_on_top != on_top:
            panel.setWindowFlags(flags)
            panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        panel.move(point)
        panel.show()

    def restore_panel(self, kind):
        panel = self.panel_for(kind)
        screen = self.board.screen() or QApplication.primaryScreen()
        position = getattr(self, kind + "_position")
        if position:
            name, x, y = position
            screen = next((item for item in QApplication.screens() if item.name() == name), screen)
        else:
            x, y = 1., 1.
        area = screen.availableGeometry()
        width = max(0, area.width() - panel.width())
        height = max(0, area.height() - panel.height())
        bottom_gap = self.status_panel.height() + 7 if kind == "switcher" and not position else 0
        self.float_panel(kind, area.topLeft() + QPoint(round(x * width), max(0, round(y * height) - bottom_gap)))

    def save_panel_position(self, kind):
        panel = self.panel_for(kind)
        screen = QApplication.screenAt(panel.frameGeometry().center()) or self.board.screen()
        area = screen.availableGeometry()
        width = max(0, area.width() - panel.width())
        height = max(0, area.height() - panel.height())
        x = min(width, max(0, panel.x() - area.x()))
        y = min(height, max(0, panel.y() - area.y()))
        setattr(self, kind + "_position", [screen.name(), x / max(1, width), y / max(1, height)])
        self.restore_panel(kind)
        self.save()

    def set_panel_options(self, kind, *, locked=None, on_top=None):
        owner = self.panel_owner()
        if locked is not None:
            setattr(owner, kind + "_locked", locked)
        if on_top is not None:
            setattr(owner, kind + "_on_top", on_top)
        (owner.switcher_grip if kind == "switcher" else owner.status_grip).update_lock()
        owner.place()
        owner.save()

    def dock_panel(self, kind):
        setattr(self.panel_owner(), kind + "_position", None)
        self.set_panel_options(kind, on_top=False)

    def panel_menu(self, kind, point):
        panel = self.panel_for(kind)
        label = self.panel_label(kind).lower()
        menu = QMenu(panel)
        locked = menu.addAction(f"Lock {label}")
        locked.setCheckable(True)
        locked.setChecked(getattr(self, kind + "_locked"))
        locked.toggled.connect(lambda value: self.set_panel_options(kind, locked=value))
        on_top = menu.addAction(f"Keep {label} on top")
        on_top.setCheckable(True)
        on_top.setChecked(getattr(self, kind + "_on_top"))
        on_top.toggled.connect(lambda value: self.set_panel_options(kind, on_top=value))
        menu.addAction(f"Dock {label} on Evo", lambda: self.dock_panel(kind))
        menu.exec(panel.mapToGlobal(point))

    def set_nav_layout(self, *, size=None, on_top=None):
        if size is not None:
            self.nav_size = size
        if on_top is not None:
            self.nav_on_top = on_top
        self.position_popup()
        self.save()

    def refresh(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%I:%M %p").lstrip("0") + "\n" + now.strftime("%b %d, %Y"))
        self.update_status()
        windows = desktop_windows()
        if windows != self.windows:
            self.windows = windows
            self.render_tabs()
        if (self.board.source is None and self.replace_taskbar and self.board.isVisible()
                and time.monotonic() >= self.tray_pause_until):
            self.start_guard()
        elif self.guard:
            self.stop_guard()
        if self.popup.isVisible():
            self.update_launcher()

    def render_tabs(self):
        self.hide_window_preview()
        while self.tabs.count():
            widget = self.tabs.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        capacity = max(1, (self.panel.width() - 38) // 42)
        overflow = len(self.windows) > capacity
        if overflow:
            capacity = max(1, capacity - 1)
        self.offset = max(0, min(self.offset, len(self.windows) - capacity))
        if overflow:
            self.tab_button("‹", "Scroll left", lambda: self.scroll(-1))
        for handle, title in self.windows[self.offset:self.offset + capacity]:
            self.tab_button("", title, lambda checked=False, hwnd=handle: self.activate(hwnd),
                            self.window_icon(handle), handle=handle)
        if overflow:
            self.tab_button("›", "Scroll right", lambda: self.scroll(1))
        self.tabs.addStretch(1)

    def tab_button(self, text, tooltip, action, icon=None, *, handle=None):
        button = QToolButton(text=text)
        if handle is None:
            button.setToolTip(tooltip)
        else:
            button.setAccessibleName(tooltip)
            button.setProperty("preview_handle", handle)
        if icon:
            button.setText("")
            button.setIcon(icon)
        button.clicked.connect(action)
        button.installEventFilter(self.board)
        self.tabs.addWidget(button)

    def hide_window_preview(self):
        self.preview_timer.stop()
        self.preview_button = None
        self.window_preview.close_preview()

    def show_window_preview(self):
        button = self.preview_button
        if button is not None and button.isVisible():
            self.window_preview.show_window(button, button.property("preview_handle"),
                                            button.accessibleName(), self.accent)

    def scroll(self, direction):
        self.offset += direction
        self.render_tabs()

    def activate(self, handle):
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)
        if not user32.SetForegroundWindow(handle):
            user32.ShowWindow(handle, 5)
            user32.SetForegroundWindow(handle)

    def tile_icon(self, name, size):
        symbols = {
            "Work": ("3,8 21,8 21,20 3,20 3,8", "8,8 8,4 16,4 16,8", "3,12 21,12"),
            "AI Assistant": ("12,2 14,9 22,12 14,14 12,22 10,14 2,12 10,9 12,2",),
            "Settings & Tools": ("3,6 21,6", "3,12 21,12", "3,18 21,18", "8,3 8,9", "16,9 16,15", "10,15 10,21"),
            "Music": ("8,17 8,5 20,2 20,14", "8,17 5,15 2,17 3,20 7,20 8,17",
                      "20,14 17,12 14,14 15,17 19,17 20,14"),
            "Games": ("6,7 18,7 21,10 22,17 19,19 15,15 9,15 5,19 2,17 3,10 6,7",
                      "5,11 10,11", "7,9 7,13", "15,11 17,11", "18,13 20,13"),
            "Control Panel": ("3,4 21,4 21,20 3,20 3,4", "7,8 17,8", "7,12 17,12", "7,16 13,16"),
            "This PC": ("2,4 22,4 22,17 2,17 2,4", "12,17 12,21", "7,21 17,21"),
            "Photos": ("2,4 22,4 22,20 2,20 2,4", "3,17 8,11 12,15 16,10 21,16", "16,7 17,7"),
            "Downloads": ("12,3 12,15 7,10", "12,15 17,10", "3,16 3,21 21,21 21,16"),
            "Favorites": ("12,2 15,9 22,9 17,14 19,21 12,17 5,21 7,14 2,9 9,9 12,2",),
            "All Programs": ("3,3 10,3 10,10 3,10 3,3", "14,3 21,3 21,10 14,10 14,3",
                             "3,14 10,14 10,21 3,21 3,14", "14,14 21,14 21,21 14,21 14,14"),
        }
        target = self.direct_shortcuts.get(name)
        if target:
            name = SPECIAL_NAMES.get(target, name)
        folder = ("2,6 9,6 12,9 22,9 22,20 2,20 2,6",)
        direct = ("4,4 20,4 20,20 4,20 4,4", "8,16 16,8 11,8", "16,8 16,13")
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size / 24, size / 24)
        painter.setPen(QPen(QColor(self.nav_icon_color) if self.nav_icon_color else self.accent.lighter(112), 1.65, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for stroke in symbols.get(name, direct if target else folder):
            points = [QPointF(*map(int, pair.split(","))) for pair in stroke.split()]
            painter.drawPolyline(QPolygonF(points))
        painter.end()
        return pixmap

    def window_icon(self, handle):
        result = ctypes.c_size_t()
        for size in (2, 0, 1):
            if user32.SendMessageTimeoutW(handle, 0x007F, size, 0, 2, 30, ctypes.byref(result)) and result.value:
                image = QImage.fromHICON(result.value)
                if not image.isNull():
                    return QIcon(QPixmap.fromImage(image))
        for index in (-34, -14):
            icon = user32.GetClassLongPtrW(handle, index)
            if icon:
                image = QImage.fromHICON(icon)
                if not image.isNull():
                    return QIcon(QPixmap.fromImage(image))
        return self.board.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)

    def status_icon(self, symbol, muted=False):
        image = QPixmap(20, 20)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.accent.lighter(145), 1.7))
        p.setBrush(self.accent.lighter(145))
        if symbol == "tray":
            p.drawLine(4, 12, 10, 6)
            p.drawLine(10, 6, 16, 12)
        elif symbol == "audio":
            path = QPainterPath()
            path.moveTo(2, 8)
            path.lineTo(6, 8)
            path.lineTo(10, 4)
            path.lineTo(10, 16)
            path.lineTo(6, 12)
            path.lineTo(2, 12)
            path.closeSubpath()
            p.drawPath(path)
            if muted:
                p.drawLine(13, 8, 18, 13)
                p.drawLine(13, 13, 18, 8)
            else:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(5, 5, 12, 10, -55 * 16, 110 * 16)
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(1, 5, 18, 15, 43 * 16, 94 * 16)
            p.drawArc(5, 9, 10, 8, 43 * 16, 94 * 16)
            p.drawPoint(10, 15)
            if muted:
                p.drawLine(3, 3, 17, 17)
        p.end()
        return QIcon(image)

    def update_status(self):
        status = audio_status()
        self.audio.setIcon(self.status_icon("audio", status is None or status[1]))
        self.audio.setToolTip("No audio output" if status is None else
                              f"Sound: {'muted' if status[1] else str(status[0]) + '%'}")
        connected = bool(ctypes.windll.wininet.InternetGetConnectedState(None, 0))
        self.network.setIcon(self.status_icon("network", not connected))
        self.network.setToolTip("Network connected" if connected else "Network disconnected")

    def open_tray(self):
        if self.tray_process.state() != QProcess.ProcessState.NotRunning:
            return
        self.close_overlays()
        main_desktop = self.board.source.desktop if self.board.source is not None else self
        if main_desktop.replace_taskbar:
            main_desktop.tray_pause_until = time.monotonic() + 15
            main_desktop.stop_guard()
        handles = ",".join(str(handle) for handle in desktop_windows(shell=True))
        script = """
            $ErrorActionPreference = 'Stop'
            Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
            $scope = [Windows.Automation.TreeScope]::Descendants
            $type = [Windows.Automation.AutomationElement]
            $condition = [Windows.Automation.PropertyCondition]::new(
                $type::NameProperty, 'Show hidden icons',
                [Windows.Automation.PropertyConditionFlags]::IgnoreCase)
            $pattern = [Windows.Automation.InvokePattern]::Pattern
            foreach ($handle in @(__HANDLES__)) {
                try {
                    $bar = $type::FromHandle([IntPtr]$handle)
                    if (!$bar) { continue }
                    $button = $bar.FindFirst($scope, $condition)
                    if (!$button) {
                        $button = $bar.FindAll($scope, [Windows.Automation.Condition]::TrueCondition) |
                            Where-Object {
                                $_.Current.Name -match 'hidden.*(icons|notification)|notification.*overflow' -or
                                $_.Current.AutomationId -match 'Overflow.*(Button|Chevron)|SystemTrayIconOverflow'
                            } | Select-Object -First 1
                    }
                    if (!$button -or $button.Current.IsOffscreen) { continue }
                    try {
                        $button.GetCurrentPattern($pattern).Invoke()
                    } catch {
                        $button.SetFocus()
                        (New-Object -ComObject WScript.Shell).SendKeys('{SPACE}')
                    }
                    exit 0
                } catch { continue }
            }
            exit 1
        """.replace("__HANDLES__", handles)
        self.tray_process.start("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", script])

    def tray_finished(self, exit_code, _status):
        if not exit_code:
            return
        # Focus Windows' own notification area when direct invocation is unavailable.
        user32.keybd_event(0x5B, 0, 0, 0)
        media_key(0x42)
        user32.keybd_event(0x5B, 0, 2, 0)
        QToolTip.showText(self.tray.mapToGlobal(self.tray.rect().topLeft()),
                          "Windows notification area focused. Press Enter on the hidden-icons arrow.",
                          self.tray, self.tray.rect(), 5000)

    def eventFilter(self, watched, event):
        if isinstance(watched, QToolButton) and self.panel.isAncestorOf(watched):
            if event.type() == QEvent.Type.Enter and watched.property("preview_handle") is not None:
                self.hide_window_preview()
                self.preview_button = watched
                self.preview_timer.start()
            elif watched is self.preview_button and event.type() in (
                    QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.MouseButtonPress):
                self.hide_window_preview()
        if (event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
                and self.drawer.isVisible() and isinstance(watched, QWidget)
                and (watched is self.board or self.board.isAncestorOf(watched))):
            inside_drawer = watched is self.drawer or self.drawer.isAncestorOf(watched)
            on_tile = (watched is self.launcher
                       and self.launcher.tile_at(event.position()) is not None)
            if not inside_drawer and not on_tile:
                self.close_drawer()
        return super().eventFilter(watched, event)

    def close_drawer(self):
        self.section = None
        self.drawer.hide()
        self.update_launcher()

    def close_overlays(self):
        self.controls.hide()
        self.close_drawer()

    def open(self):
        if self.controls.isVisible() or self.drawer.isVisible():
            self.close_overlays()
        else:
            self.controls.show()
            self.update_launcher()

    def update_launcher(self):
        region = QRegion()
        bounds = QRectF()
        for _, tile in self.launcher.tiles():
            bounds = bounds.united(tile)
        if not bounds.isEmpty():
            region = QRegion(bounds.adjusted(-6, -4, 6, 4).toAlignedRect())
        if not self.drawer.isHidden():
            region |= self.drawer.mask().translated(self.drawer.pos())
        if not self.controls.isHidden():
            region |= QRegion(self.controls.geometry())
        if region.isEmpty():
            region = QRegion(-2, -2, 1, 1)
        self.launcher.setMask(region)
        self.launcher.update()

    def refresh_apps(self):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.process.start("powershell.exe", [
                "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                "@(Get-StartApps | Sort-Object Name) | ConvertTo-Json -Compress",
            ])

    def position_popup(self):
        floating = self.nav_on_top
        if self.launcher.isWindow() != floating:
            self.launcher.hover_label.hide()
            self.launcher.hover_label.setWindowFlags(
                Qt.WindowType.ToolTip if floating else Qt.WindowType.Widget)
            flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                     Qt.WindowType.WindowStaysOnTopHint) if floating else Qt.WindowType.Widget
            self.launcher.setWindowFlags(flags)
            self.launcher.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, floating)
            self.launcher.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, floating)
        self.popup.setGeometry(self.board.geometry() if floating else self.board.rect())
        self.popup.show()
        center, inside, _ = self.launcher.geometry_for_board()
        self.controls.adjustSize()
        control_y = round(center.y() + inside * .85)
        if self.launcher_position == "below_cpu":
            control_y = max((round(tile.bottom()) + 8 for _, tile in self.launcher.tiles()),
                            default=control_y)
            if control_y + self.controls.height() > self.board.height() - 8:
                control_y = round(center.y() - inside * .86) - self.controls.height() - 8
        self.controls.move(round(center.x() - self.controls.width() / 2), control_y)
        drawer_width = max(105, round(inside * 1.28))
        drawer_height = max(80, round(inside * 1.26))
        self.drawer.setGeometry(round(center.x() - drawer_width / 2),
                                round(center.y() - drawer_height / 2),
                                drawer_width, drawer_height)
        self.update_launcher()

    def apps_loaded(self, exit_code, _status):
        if exit_code:
            return
        try:
            apps = json.loads(bytes(self.process.readAllStandardOutput()).decode("utf-8-sig"))
        except ValueError:
            return
        if isinstance(apps, list):
            self.apps = {app["AppID"]: app["Name"] for app in apps}
            if any(self.app_names.get(key) != value for key, value in self.apps.items()):
                self.app_names.update(self.apps)
                try:
                    self.save()
                except OSError:
                    pass  # The in-memory names are still available.
        self.populate()
        self.sync_quick()

    def show_section(self, name):
        if name in self.direct_shortcuts:
            self.launch(self.direct_shortcuts[name])
            return
        if self.section == name and self.drawer.isVisible():
            self.close_drawer()
            return
        self.section = name
        self.drawer.show()
        self.search.setVisible(name == "All Programs")
        self.search.clear()
        self.list.show()
        self.populate()
        self.refresh_apps()
        self.update_launcher()

    def name(self, target):
        name = self.apps.get(target) or self.app_names.get(target) or SPECIAL_NAMES.get(target)
        if name and name != target:
            return name
        folded = target.casefold()
        if folded == "com.google.gemini.windows":
            return "Gemini"
        if folded.startswith("openai.codex_"):
            return "Codex" if folded.endswith("!skydive") else "ChatGPT"
        return target.rsplit("!", 1)[-1].rsplit(chr(92), 1)[-1]

    def icon_path(self, name):
        from hashlib import sha256

        return self.config.parent / "icons" / (sha256(name.encode("utf-8")).hexdigest() + ".png")

    def set_icon(self, name):
        file, _ = QFileDialog.getOpenFileName(self.popup, "Choose an Evo icon", "",
                                               "Images (*.png *.webp *.bmp *.jpg *.ico)")
        if not file:
            return
        pixmap = QPixmap(file)
        if pixmap.isNull():
            QMessageBox.warning(self.popup, "Evo icons", "Windows could not read that image.")
            return
        path = self.icon_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not pixmap.save(str(path), "PNG"):
            QMessageBox.warning(self.popup, "Evo icons", "Evo could not save that icon.")
            return
        self.populate()
        self.render_tabs()

    def app_icon(self, target, *, custom_first=False):
        name = self.name(target)
        if custom_first and self.icon_path(name).is_file():
            return self.icon(name)
        if target not in self.native_icons:
            if self.start_shortcuts is None:
                self.start_shortcuts = {}
                for variable in ("APPDATA", "ProgramData"):
                    root = os.environ.get(variable)
                    if root:
                        programs = Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
                        for shortcut in programs.rglob("*.lnk"):
                            self.start_shortcuts.setdefault(shortcut.stem.casefold(), shortcut)
            shortcut = self.start_shortcuts.get(name.casefold())
            icon = QIcon()
            if shortcut:
                info = QFileInfo(str(shortcut))
                destination = info.symLinkTarget()
                if destination:
                    extract = ctypes.windll.shell32.ExtractIconExW
                    extract.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.HICON),
                                        ctypes.POINTER(wintypes.HICON), wintypes.UINT]
                    handle = wintypes.HICON()
                    if extract(destination, 0, ctypes.byref(handle), None, 1) == 1 and handle:
                        try:
                            icon = QIcon(QPixmap.fromImage(QImage.fromHICON(handle.value)))
                        finally:
                            user32.DestroyIcon(handle)
            if icon.isNull():
                icon = shell_app_icon(target)
            if icon.isNull() and shortcut:
                icon = QFileIconProvider().icon(QFileInfo(str(shortcut)))
            self.native_icons[target] = icon
        icon = self.native_icons[target]
        return self.icon(name) if icon.isNull() else icon

    def icon(self, name):
        path = self.icon_path(name)
        source = QPixmap(str(path))
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if source.isNull():
            painter.setBrush(QColor("#192434"))
            painter.setPen(QPen(self.accent, 1.3))
            painter.drawRoundedRect(QRectF(1, 1, 30, 30), 6, 6)
            painter.setPen(self.accent.lighter(112))
            painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, name[:2].upper())
        else:
            painter.drawPixmap(pixmap.rect(), source)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), self.accent)
        painter.end()
        return QIcon(pixmap)

    def populate(self):
        if not self.section:
            return
        self.list.clear()
        if self.section == "All Programs":
            favorites = [app for app in self.favorites if app in self.apps]
            targets = favorites + [app for app in self.apps if app not in favorites]
        else:
            targets = self.sections.get(self.section, [])
        for target in targets:
            name = self.name(target)
            if self.search.isVisible() and self.search.text().casefold() not in name.casefold():
                continue
            item = QListWidgetItem(self.app_icon(target, custom_first=True), ("★  " if target in self.favorites else "") + name)
            item.setData(Qt.ItemDataRole.UserRole, target)
            self.list.addItem(item)
        if not self.list.count():
            item = QListWidgetItem("No apps to display")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)

    def launch(self, target):
        if not target:
            return
        self.close_overlays()
        try:
            os.startfile(target if target.startswith(("shell:", "ms-settings:"))
                         else "shell:AppsFolder\\" + target)
        except OSError as error:
            QMessageBox.warning(self.board, "Evo launcher", str(error))

    def app_menu(self, point):
        item = self.list.itemAt(point)
        target = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not target:
            return
        menu = QMenu(self.popup)
        quick = menu.addAction("Create quick launch", lambda: self.add_quick(target))
        quick.setEnabled(target not in self.quick_launch)
        if target in self.apps:
            favorite = target in self.favorites
            menu.addAction("Remove from favorites" if favorite else "Add to favorites",
                           lambda: self.toggle_favorite(target))
            sections = menu.addMenu("Add to section")
            for section, targets in self.sections.items():
                if section in self.direct_shortcuts:
                    continue
                action = sections.addAction(section, lambda name=section: self.add_to_section(name, target))
                action.setEnabled(target not in targets)
            name = self.name(target)
            menu.addAction("Pin as a direct tile", lambda: self.pin_app(name, target))
            menu.addAction("Choose custom Evo icon", lambda: self.set_icon(name))
            command = registered_uninstaller(name)
            if command:
                menu.addAction("Uninstall", lambda: self.uninstall(name, command))
            menu.addAction("Manage installed apps", lambda: self.launch("ms-settings:appsfeatures"))
        if self.section in self.sections:
            menu.addAction("Remove shortcut", lambda: self.remove_shortcut(target))
        menu.exec(self.list.viewport().mapToGlobal(point))

    def uninstall(self, name, command):
        answer = QMessageBox.question(self.popup, "Uninstall app", f"Open the uninstaller for {name}?")
        if answer == QMessageBox.StandardButton.Yes:
            try:
                subprocess.Popen(os.path.expandvars(command), shell=False)
            except OSError as error:
                QMessageBox.warning(self.popup, "Evo launcher", str(error))

    def toggle_favorite(self, target):
        if target in self.favorites:
            self.favorites.remove(target)
        else:
            self.favorites.append(target)
        self.save()
        self.populate()

    def add_to_section(self, name, target):
        if target not in self.sections[name]:
            self.sections[name].append(target)
            self.save()

    def remove_shortcut(self, target):
        self.sections[self.section].remove(target)
        self.save()
        self.populate()

    def tile_menu(self, name, point):
        menu = QMenu(self.popup)
        if name != "All Programs":
            menu.addAction("Rename tile", lambda: self.change_section(name))
        index = self.tile_names.index(name)
        earlier = menu.addAction("Move earlier", lambda: self.move_tile(name, -1))
        earlier.setEnabled(index > 0)
        later = menu.addAction("Move later", lambda: self.move_tile(name, 1))
        later.setEnabled(index + 1 < len(self.tile_names))
        menu.addAction("Remove tile", lambda: self.remove_section(name))
        menu.exec(point)

    def set_launcher_position(self, position):
        if position in LAUNCHER_POSITIONS and position != self.launcher_position:
            self.launcher_position = position
            self.launcher.hover = None
            self.launcher.show_hover_label()
            self.position_popup()
            self.save()

    def set_quick_options(self, *, locked=None, grid=None, labels=None, size=None):
        if locked is not None:
            self.quick_locked = locked
        if grid is not None:
            self.quick_grid = grid
        if labels is not None:
            self.quick_labels = labels
        if size is not None:
            self.quick_size = size
        self.sync_quick()
        self.save()

    def set_nav_appearance(self, *, background=None, icon_color=None, transparency=None):
        if background is not None:
            self.nav_background = background
        if icon_color is not None:
            self.nav_icon_color = icon_color
        if transparency is not None:
            self.nav_transparency = transparency
        self.launcher.update()
        self.save()

    def quick_icon_path(self, target):
        return self.icon_path("quick-launch:" + target).with_suffix(".ico")

    def change_quick_icon(self, target):
        file, _ = QFileDialog.getOpenFileName(self.board, "Choose quick-launch icon", "",
                                               "Windows icons (*.ico)")
        if not file:
            return
        try:
            source = Path(file)
            if source.suffix.casefold() != ".ico" or QIcon(file).pixmap(32, 32).isNull():
                raise ValueError("Choose a valid Windows .ico file.")
            icon = self.quick_icon_path(target)
            icon.parent.mkdir(parents=True, exist_ok=True)
            icon.write_bytes(source.read_bytes())
            self.sync_quick()
            self.save()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self.board, "Quick-launch icon", str(error))

    def quick_bounds(self, button):
        return QPoint(max(0, self.board.width() - button.width()),
                      max(0, self.board.height() - button.height()))

    def bound_quick(self, button, point):
        bounds = self.quick_bounds(button)
        return QPoint(min(bounds.x(), max(0, point.x())), min(bounds.y(), max(0, point.y())))

    def position_quick(self):
        for target, button in self.quick_buttons.items():
            x, y = self.quick_launch[target]
            bounds = self.quick_bounds(button)
            button.move(self.bound_quick(button, QPoint(round(x * bounds.x()), round(y * bounds.y()))))
            button.raise_()

    def sync_quick(self):
        for target in self.quick_buttons.keys() - self.quick_launch.keys():
            button = self.quick_buttons.pop(target)
            button.hide()
            button.deleteLater()
        for target in self.quick_launch:
            if target not in self.quick_buttons:
                self.quick_buttons[target] = QuickLaunchButton(self, target)
            button = self.quick_buttons[target]
            name = self.name(target)
            width = max(72, self.quick_size + 16) if self.quick_labels else self.quick_size + 12
            button.setFixedSize(width, self.quick_size + (34 if self.quick_labels else 12))
            button.setIconSize(QSize(self.quick_size, self.quick_size))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if self.quick_labels
                                      else Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setText(button.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, width - 6)
                           if self.quick_labels else "")
            button.setToolTip(name)
            path = self.quick_icon_path(target)
            icon = QIcon(str(path)) if path.is_file() else QIcon()
            button.setIcon(self.app_icon(target) if icon.isNull() else icon)
            button.setStyleSheet(f"""
                QToolButton {{ background: transparent; border: 1px solid transparent; color: #f2f4ff; }}
                QToolButton:hover {{ background: rgba(10, 14, 19, 150); border-color: {self.accent.name()}; }}
            """)
            button.show()
        self.position_quick()

    def store_quick(self, button):
        point = button.pos()
        bounds = self.quick_bounds(button)
        if self.quick_grid:
            step_x, step_y = button.width() + 8, button.height() + 8
            column = min(max(0, (bounds.x() - 10) // step_x), max(0, round((point.x() - 10) / step_x)))
            row = min(max(0, (bounds.y() - 10) // step_y), max(0, round((point.y() - 10) / step_y)))
            point = QPoint(10 + column * step_x, 10 + row * step_y)
        point = self.bound_quick(button, point)
        self.quick_launch[button.target] = [point.x() / max(1, bounds.x()), point.y() / max(1, bounds.y())]
        button.move(point)
        self.save()

    def add_quick(self, target):
        if target in self.quick_launch:
            return
        self.quick_launch[target] = [0, 0]
        self.sync_quick()
        button = self.quick_buttons[target]
        occupied = [other.geometry() for other in self.quick_buttons.values() if other is not button]
        bounds = self.quick_bounds(button)
        for y in range(10, max(11, bounds.y() + 1), button.height() + 8):
            for x in range(10, max(11, bounds.x() + 1), button.width() + 8):
                point = self.bound_quick(button, QPoint(x, y))
                if not any(rect.intersects(button.rect().translated(point)) for rect in occupied):
                    button.move(point)
                    self.store_quick(button)
                    return
        self.store_quick(button)

    def remove_quick(self, target):
        self.quick_launch.pop(target, None)
        self.sync_quick()
        self.save()

    def move_tile(self, name, direction):
        index = self.tile_names.index(name)
        self.tile_names.pop(index)
        self.tile_names.insert(index + direction, name)
        self.save()
        self.update_launcher()

    def edit_sections(self, button):
        menu = QMenu(button)
        menu.addAction("Add section", lambda: self.change_section())
        restore = menu.addMenu("Restore a built-in tile")
        for name in (*SECTIONS, "All Programs"):
            if name not in self.tile_names:
                restore.addAction(name, lambda tile=name: self.restore_tile(tile))
        restore.setEnabled(not restore.isEmpty())
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def restore_tile(self, name):
        if name in SECTIONS and name not in self.sections:
            self.sections[name] = list(SECTIONS[name])
            if name in DIRECT_SHORTCUTS:
                self.direct_shortcuts[name] = DIRECT_SHORTCUTS[name]
        self.tile_names.append(name)
        self.save()
        self.update_launcher()

    def pin_app(self, name, target):
        default_name = name if name not in self.sections else f"{name} shortcut"
        label, accepted = QInputDialog.getText(self.popup, "Pin app", "Tile name", text=default_name)
        label = label.strip()
        if accepted and label and label not in self.sections and label != "All Programs":
            self.sections[label] = []
            self.direct_shortcuts[label] = target
            self.tile_names.append(label)
            self.save()
            self.update_launcher()

    def open_board_settings(self):
        self.close_overlays()
        self.board.open_settings()

    def change_section(self, previous=None):
        name, accepted = QInputDialog.getText(self.popup, "Evo sections", "Section name",
                                              text=previous or "")
        name = name.strip()
        if not accepted or not name or name in self.sections or name == "All Programs":
            return
        if previous:
            self.sections[name] = self.sections.pop(previous)
            self.tile_names[self.tile_names.index(previous)] = name
            if previous in self.direct_shortcuts:
                self.direct_shortcuts[name] = self.direct_shortcuts.pop(previous)
            if self.section == previous:
                self.show_section(name)
        else:
            self.sections[name] = []
            self.tile_names.append(name)
        self.save()
        self.update_launcher()

    def remove_section(self, name):
        self.tile_names.remove(name)
        self.sections.pop(name, None)
        self.direct_shortcuts.pop(name, None)
        if self.section == name:
            self.section = None
            self.drawer.hide()
        self.save()
        self.update_launcher()

    def power_menu(self, button):
        menu = QMenu(button)
        menu.addAction("Lock", ctypes.windll.user32.LockWorkStation)
        menu.addAction("Sleep", lambda: self.power_action("Sleep"))
        for label, args in (("Shut down", ("/s",)), ("Restart", ("/r",)), ("Sign out", ("/l",))):
            menu.addAction(label, lambda name=label, flags=args: self.power_action(name, flags))
        menu.addAction("Windows Update", lambda: self.launch("ms-settings:windowsupdate"))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def power_action(self, label, flags=()):
        if QMessageBox.question(self.popup, "Evo power", f"{label} now?") != QMessageBox.StandardButton.Yes:
            return
        if flags:
            subprocess.Popen(["shutdown.exe", *flags], creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            ctypes.windll.powrprof.SetSuspendState(False, False, False)

    def set_taskbar_replacement(self, enabled):
        self.replace_taskbar = enabled
        self.save()
        self.refresh()

    def start_guard(self):
        if self.guard and self.guard.poll() is None:
            return
        self.guard = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--taskbar-guard"],
            stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def stop_guard(self):
        if self.guard and self.guard.stdin:
            self.guard.stdin.close()
            try:
                self.guard.wait(timeout=.75)
            except subprocess.TimeoutExpired:
                pass
        self.guard = None


def taskbar_guard():
    """Restore Explorer's taskbars when Evo closes or its pipe breaks."""
    import threading

    stopped = threading.Event()

    def wait_for_parent():
        try:
            sys.stdin.buffer.read(1)
        finally:
            stopped.set()

    threading.Thread(target=wait_for_parent, daemon=True).start()
    hidden = set()
    try:
        while not stopped.is_set():
            for handle in desktop_windows(shell=True):
                if user32.IsWindowVisible(handle):
                    hidden.add(handle)
                    user32.ShowWindow(handle, 0)
            stopped.wait(.5)
    finally:
        for handle in set(desktop_windows(shell=True)) & hidden:
            user32.ShowWindow(handle, 8)


if __name__ == "__main__" and sys.argv[1:2] == ["--taskbar-guard"]:
    taskbar_guard()

