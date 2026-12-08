import sys, os, ctypes, json, threading, time, subprocess, tempfile, winreg
from pathlib import Path
from datetime import datetime
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget

import cliptool as core
import cliptool_record as rec
import hotkeys, sound_player, updater
from engine import Engine, Hotkey, PRESETS, REC_PRESETS, AUDIO_RESTART_KEYS, VIDEO_RESTART_KEYS, HOTKEY_TITLES
from audio_buffer import list_devices

STYLE = """
QWidget {color:#ece8f5;font:13px 'Segoe UI';}
QWidget#main,QWidget#library,QWidget#quick,QScrollArea,QScrollArea>QWidget>QWidget {background:#15121e;}
QWidget#main {background:#15121e;}
QWidget#quick {border:1px solid #514465;border-radius:16px;}
QFrame#libraryHeader,QFrame#quickTopCard,QFrame#libraryInfoCard,QFrame#libraryListCard,QFrame#libraryEditorCard,QWidget#videoHostCard,QFrame#libraryControlCard {background:#211c2e;border:1px solid #30283e;border-radius:16px;}
QFrame#quickTopCard {padding:4px 0;}
QFrame#libraryHeader {padding:4px 2px;}
QLabel#libraryPageTitle {font-size:24px;font-weight:700;}
QLabel#librarySubtitle {font-size:13px;}
QPushButton#ghostButton {background:transparent;border:1px solid #3c324e;}
QPushButton#ghostButton:hover {background:#2a2338;border-color:#55446e;}
QPushButton#ghostButton[accent="true"] {background:#8255e7;border:1px solid #9168f2;color:#ffffff;font-weight:600;}
QPushButton#ghostButton[accent="true"]:hover {background:#9469f4;}
QToolButton#fullscreenButton {background:#8255e7;color:white;border:1px solid #9168f2;border-radius:8px;padding:7px;}
QToolButton#fullscreenButton:hover {background:#9469f4;}
QToolButton#playbackButton {background:#8255e7;border:1px solid #9168f2;border-radius:10px;padding:5px;}
QToolButton#playbackButton:hover {background:#9469f4;border-color:#a88af5;}
QToolButton#playbackButton:pressed {background:#7044d0;}
QToolButton#fullscreenClose {background:#8255e7;color:white;border:1px solid #9168f2;border-radius:10px;font-size:19px;font-weight:600;padding:0;} QToolButton#fullscreenClose:hover {background:#9469f4;border-color:#a88af5;}
QWidget#videoHostCard {padding:8px;}
QPushButton#miniPrimary {border-radius:13px;font-size:15px;font-weight:650;padding:13px;}
QLabel#miniStatus {color:#b9aecb;font-size:12px;padding:2px 0;}
QLabel#pageTitle {font-size:25px;font-weight:700;}
QLabel {background:transparent;}
QGroupBox {background:#211c2e;border:1px solid #30283e;border-radius:14px;margin-top:18px;padding:16px;}
QGroupBox#indicatorSettingsBox {background:#faf8fd;border:1px solid #e7e0f0;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#efedf2;border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox,QGroupBox#indicatorSettingsBox[locked="true"] QSlider,QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#d9d5df;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#b9b4c1;}
QGroupBox::title {subcontrol-origin:margin;left:16px;padding:0 6px;color:#b9aecb;}
QFormLayout {spacing:10px;}
QLabel {qproperty-alignment: AlignVCenter;}
QToolButton {background:#30283f;border:1px solid #3c324e;border-radius:10px;padding:8px 12px;min-height:20px;text-align:left;}
QToolButton:hover {background:#403451;border-color:#55446e;}
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {background:#30283f;border:1px solid #3c324e;border-radius:10px;padding:8px 12px;min-height:20px;}
QPushButton:hover,QComboBox:hover {background:#403451;border-color:#55446e;}
QPushButton:pressed {background:#50406a;}
QPushButton:disabled {color:#766e86;}
QPushButton[accent="true"] {background:#8255e7;border-color:#9168f2;color:white;font-weight:600;}
QPushButton[accent="true"]:hover {background:#9469f4;}

QPushButton[recordAction="start"],QPushButton[recordAction="pause"],QPushButton[recordAction="stop"] {min-height:40px;padding:8px 10px;border-radius:10px;font-weight:600;}
QWidget#settingCheckRow {min-height:28px;}
QComboBox {padding-right:34px;combobox-popup:0;}
QComboBox:on {border-color:#9271e8;background:#352b48;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;border:0;width:30px;}
QComboBox::down-arrow {image:url(@DOWN@);width:12px;height:8px;}
QSpinBox,QDoubleSpinBox {padding-right:28px;}
QSpinBox::up-button,QDoubleSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:25px;border:0;}
QSpinBox::down-button,QDoubleSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:25px;border:0;}
QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url(@UP@);width:10px;height:7px;}
QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url(@DOWN@);width:10px;height:7px;}
QComboBox QAbstractItemView {background:#252032;color:#ece8f5;selection-background-color:#594188;selection-color:#ffffff;border:1px solid #514465;border-radius:9px;padding:5px;outline:0;}
QComboBox QAbstractItemView::item {min-height:32px;padding:4px 10px;border-radius:5px;}
QComboBox QAbstractItemView::item:hover {background:#403451;}
QComboBox QAbstractItemView::item:selected {background:#594188;color:#ffffff;}
QListWidget {background:#211c2e;selection-background-color:#403451;selection-color:#ffffff;border:1px solid #30283e;border-radius:8px;outline:0;}
QListWidget::item {padding:8px;border-radius:5px;color:#ece8f5;}
QListWidget::item:hover {background:#403451;color:#ffffff;}
QListWidget::item:selected,QListWidget::item:selected:active,QListWidget::item:selected:!active {background:#403451;color:#ffffff;border:1px solid #403451;}
QTabWidget::pane {border:1px solid #30283e;border-radius:14px;background:#1c1828;top:-1px;}
QTabWidget::tab-bar {alignment:center;} QTabBar::tab {padding:10px 20px;background:#2c253a;border-radius:9px;margin:2px;}
QTabBar::tab:selected {background:#8255e7;color:white;} QTabBar::tab:hover:!selected {background:#403451;}
QScrollArea {border:0;}
QScrollBar:vertical {background:transparent;width:9px;margin:3px;}
QScrollBar::handle:vertical {background:#514765;border-radius:4px;min-height:28px;} QScrollBar::handle:vertical:hover {background:#79649f;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none;}
QScrollBar:horizontal {background:transparent;height:9px;margin:3px;}
QScrollBar::handle:horizontal {background:#514765;border-radius:4px;min-width:28px;}
QScrollBar::handle:horizontal:hover {background:#79649f;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal {background:none;}
QToolTip {background:#e8e6eb;color:#514b59;border:0;padding:5px 7px;font:11px 'Segoe UI';}
QPushButton#monitorPickerButton {background:#30283f;color:#ece8f5;border:1px solid #3c324e;border-radius:10px;padding:0 34px 0 12px;text-align:left;min-height:36px;max-height:36px;}
QPushButton#monitorPickerButton:hover {background:#403451;border-color:#55446e;}
QMenu#monitorPickerMenu {background:#252032;color:#ece8f5;border:1px solid #514465;border-radius:9px;padding:6px;}
QWidget#monitorPickerRow {background:transparent;}
QWidget#monitorPickerRow QCheckBox {spacing:9px;padding:4px 2px;color:#ece8f5;background:transparent;min-height:30px;}
QCheckBox#monitorCheck {spacing:10px;padding:4px 2px;color:#ece8f5;background:transparent;min-height:32px;}
QCheckBox#monitorCheck::indicator {width:16px;height:16px;image:url(@MONITOR_OFF@);}
QCheckBox#monitorCheck::indicator:checked {width:16px;height:16px;image:url(@MONITOR_ON@);}
QCheckBox#monitorCheck::indicator {width:16px;height:16px;image:url(@MONITOR_OFF@);}
QCheckBox#monitorCheck::indicator:checked {width:16px;height:16px;image:url(@MONITOR_ON@);}
QSlider::groove:horizontal {height:5px;background:#3c324e;border-radius:2px;} QSlider::sub-page:horizontal {background:#8255e7;border-radius:2px;}
QSlider::handle:horizontal {background:#a78bfa;width:15px;margin:-5px 0;border-radius:7px;}
QCheckBox {spacing:10px;} QCheckBox::indicator {width:36px;height:20px;image:url(@OFF@);} QCheckBox::indicator:checked {image:url(@ON@);} 
QSplitter::handle {background:#15121e;width:8px;}
QFrame#sidebar {background:#191523;border:1px solid #30283e;border-radius:16px;}
QWidget#mainContent {background:transparent;}
QFrame#replayCard {background:#211c2e;border:1px solid #30283e;border-radius:12px;}
QPushButton#navButton {text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;min-height:28px;}
QPushButton#navButton:hover {background:#2b2439;border-color:#39304a;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#35294d;border:1px solid #5b4388;color:#ffffff;}
QPushButton[themeChoice="true"] {padding:9px 12px;min-height:24px;}
QPushButton[themeChoice="true"]:checked {background:#8255e7;border:1px solid #a184f4;color:#ffffff;font-weight:600;}
"""


def style_sheet(theme="dark"):
    import tempfile
    folder = Path(tempfile.gettempdir()) / 'ClipTool-qt-theme'
    folder.mkdir(exist_ok=True)
    assets = {
        'DOWN': '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="8"><path d="M2 2L6 6L10 2" fill="none" stroke="#b9aecb" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        'UP': '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="8"><path d="M2 6L6 2L10 6" fill="none" stroke="#b9aecb" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        'MONITOR_OFF': '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect x=".7" y=".7" width="14.6" height="14.6" rx="3" fill="#ffffff" stroke="#b8aec8" stroke-width="1.4"/></svg>',
        'MONITOR_ON': '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect x=".7" y=".7" width="14.6" height="14.6" rx="3" fill="#8255e7" stroke="#8255e7" stroke-width="1.4"/><path d="M3.5 8.2L6.6 11.1L12.5 4.9" fill="none" stroke="#ffffff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    }
    if theme == 'light':
        assets['DOWN'] = assets['DOWN'].replace('#b9aecb', '#756b86')
        assets['UP'] = assets['UP'].replace('#b9aecb', '#756b86')
    for key, color, cx in [('ON', '#8255e7', 26), ('OFF', '#d8d1e4' if theme == 'light' else '#463b58', 10)]:
        knob = '#ffffff' if theme == 'light' else '#ece8f5'
        assets[key] = f'<svg xmlns="http://www.w3.org/2000/svg" width="36" height="20"><rect width="36" height="20" rx="10" fill="{color}"/><circle cx="{cx}" cy="10" r="7" fill="{knob}"/></svg>'
    globals()['_PICKER_ARROW_COLOR'] = '#756b86' if theme == 'light' else '#b9aecb'
    result = STYLE
    if theme == 'light':
        replacements = {
            '#ece8f5':'#292337', '#15121e':'#f5f2fa', '#211c2e':'#ffffff',
            '#30283f':'#f0edf6', '#3c324e':'#ded8e9', '#403451':'#e7e0f1',
            '#50406a':'#d9d0e7', '#766e86':'#92899f', '#b9aecb':'#756b86',
            '#252032':'#ffffff', '#594188':'#ded3f4', '#514465':'#d8d0e4',
            '#1c1828':'#f7f5fb', '#2c253a':'#eeeaf4', '#79649f':'#9c8bb7',
            '#9271e8':'#8c5bea', '#352b48':'#f1edf7', '#73648d':'#b8aec8',
            '#c4b5fd':'#8255e7', '#b99aff':'#8255e7'
        }
        for old_color, new_color in replacements.items():
            result = result.replace(old_color, new_color)
        result = result.replace('selection-color:#ffffff', 'selection-color:#30283f')
        result = result.replace('QComboBox QAbstractItemView::item:selected {background:#ded3f4;color:#ffffff;}', 'QComboBox QAbstractItemView::item:selected {background:#ded3f4;color:#30283f;}')
        result = result.replace('QListWidget::item:hover {background:#e7e0f1;color:#ffffff;}', 'QListWidget::item:hover {background:#e7e0f1;color:#30283f;}')
        result = result.replace('QListWidget::item:selected,QListWidget::item:selected:active,QListWidget::item:selected:!active {background:#e7e0f1;color:#ffffff;', 'QListWidget::item:selected,QListWidget::item:selected:active,QListWidget::item:selected:!active {background:#e7e0f1;color:#30283f;')
        result = result.replace('stroke="#b9aecb"', 'stroke="#756b86"')
        result = result.replace("('OFF', '#463b58', 10)", "('OFF', '#d8d1e4', 10)")
    role_text = '#292337' if theme == 'light' else '#ece8f5'
    muted_text = '#756b86' if theme == 'light' else '#b9aecb'
    brand_text = '#8255e7' if theme == 'light' else '#c4b5fd'
    result += f'\nQLabel[themeRole="libraryTitle"] {{font-size:18px;font-weight:700;color:{role_text};}}'
    result += f'\nQLabel[themeRole="brand"] {{font-size:24px;font-weight:700;color:{brand_text};}}'
    result += f'\nQLabel[themeRole="quickBrand"] {{font-size:18px;font-weight:700;color:{brand_text};}}'
    result += f'\nQLabel[themeRole="muted"] {{color:{muted_text};}}'
    if theme == 'light':
        result += """
QFrame#sidebar {background:#ffffff;border:1px solid #ded8e9;border-radius:16px;}
QFrame#replayCard {background:#ffffff;border:1px solid #ded8e9;border-radius:12px;}
QWidget#quick {background:#f5f2fa;border:1px solid #ded8e9;border-radius:16px;}
QLabel#miniStatus {color:#756b86;}
QPushButton#navButton {color:#514765;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;}
QPushButton#navButton:hover {background:#eeeaf4;border-color:#ded8e9;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#e8e0f7;border:1px solid #c9b8ec;color:#302044;}
QPushButton[themeChoice="true"] {padding:9px 12px;min-height:24px;background:#f0edf6;color:#292337;border:1px solid #ded8e9;}
QPushButton[themeChoice="true"]:checked {background:#8255e7;border:1px solid #8c5bea;color:#ffffff;font-weight:600;}
QFrame#libraryHeader,QFrame#quickTopCard,QFrame#libraryInfoCard,QFrame#libraryListCard,QFrame#libraryEditorCard,QWidget#videoHostCard,QFrame#libraryControlCard {background:#ffffff;border:1px solid #ded8e9;border-radius:16px;}
QGroupBox#indicatorSettingsBox {background:#faf8fd;border:1px solid #e7e0f0;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#efedf2;border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#d9d5df;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#b9b4c1;}
QPushButton#monitorPickerButton {background:#f0edf6;color:#292337;border:1px solid #ded8e9;border-radius:10px;padding:0 34px 0 12px;text-align:left;min-height:36px;max-height:36px;}
QPushButton#monitorPickerButton:hover {background:#e7e0f1;border-color:#cfc3e1;}
QMenu#monitorPickerMenu {background:#ffffff;color:#292337;border:1px solid #ded8e9;border-radius:9px;padding:6px;}
QCheckBox#monitorCheck {color:#292337;background:transparent;}
QPushButton#ghostButton {background:transparent;border:1px solid #ded8e9;color:#514765;}
QPushButton#ghostButton:hover {background:#eeeaf4;border-color:#cfc3e1;}
QPushButton#ghostButton[accent="true"] {background:#8255e7;border:1px solid #8c5bea;color:#ffffff;font-weight:600;}
QPushButton#ghostButton[accent="true"]:hover {background:#9469f4;}
QToolButton#fullscreenButton {background:#8255e7;color:white;border:1px solid #8c5bea;border-radius:8px;padding:7px;}
QToolButton#fullscreenButton:hover {background:#9469f4;}
"""
    else:
        result += """
QFrame#sidebar {background:#191523;border:1px solid #30283e;border-radius:16px;}
QFrame#replayCard {background:#211c2e;border:1px solid #30283e;border-radius:12px;}
QGroupBox#indicatorSettingsBox {background:#211c2e;border:1px solid #3a304a;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#292533;border-color:#40394b;color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#332f3b;border-color:#484252;color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#484252;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#777181;}
QPushButton#navButton {color:#c9c1d8;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;}
QPushButton#navButton:hover {background:#2b2439;border-color:#39304a;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#35294d;border:1px solid #5b4388;color:#ffffff;}
"""
    for key, data in assets.items():
        file = folder / (key + '.svg')
        file.write_text(data, encoding='utf-8')
        result = result.replace('@' + key + '@', file.as_posix())
    return result


class Bus(C.QObject):
    event = C.Signal(str, object)


def as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on', 'y')
    return bool(value)


class AlignedFormLayout(W.QGridLayout):
    """Two-column form with a fixed label column; unlike QFormLayout it never re-sizes per card."""
    def __init__(self, parent=None, label_width=148):
        super().__init__(parent)
        self.label_width = int(label_width)
        self._row = 0
        self.setColumnMinimumWidth(0, self.label_width)
        self.setColumnStretch(0, 0)
        self.setColumnStretch(1, 1)
        self.setHorizontalSpacing(14)
        self.setVerticalSpacing(12)

    def addRow(self, *args):
        row = self._row
        self._row += 1
        if len(args) == 1:
            item = args[0]
            if isinstance(item, W.QWidget):
                self.addWidget(item, row, 0, 1, 2)
            elif isinstance(item, W.QLayout):
                self.addLayout(item, row, 0, 1, 2)
            else:
                raise TypeError(f"Unsupported form row: {type(item).__name__}")
            return
        if len(args) != 2:
            raise TypeError("addRow expects one or two arguments")
        label, field = args
        if isinstance(label, str):
            label = W.QLabel(label)
        if isinstance(label, W.QWidget):
            label.setFixedWidth(self.label_width)
            label.setSizePolicy(W.QSizePolicy.Policy.Fixed, W.QSizePolicy.Policy.Preferred)
            if isinstance(label, W.QLabel):
                label.setAlignment(C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter)
                self.addWidget(label, row, 0, C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter)
            else:
                # Composite label rows (e.g. text + hover-info icon) are containers,
                # not QLabel instances; align the container in the fixed label column.
                self.addWidget(label, row, 0, C.Qt.AlignmentFlag.AlignVCenter)
        elif isinstance(label, W.QLayout):
            self.addLayout(label, row, 0)
        else:
            raise TypeError(f"Unsupported form label: {type(label).__name__}")
        if isinstance(field, W.QWidget):
            field.setSizePolicy(field.sizePolicy().horizontalPolicy(), W.QSizePolicy.Policy.Fixed)
            self.addWidget(field, row, 1)
        elif isinstance(field, W.QLayout):
            self.addLayout(field, row, 1)
        else:
            raise TypeError(f"Unsupported form field: {type(field).__name__}")


class InfoButton(W.QToolButton):
    """Tiny info marker with a compact gray hover card (no native question cursor)."""
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText('')
        self.setFixedSize(18, 18)
        self.setMinimumSize(18, 18)
        self.setMaximumSize(18, 18)
        self.setSizePolicy(W.QSizePolicy.Policy.Fixed, W.QSizePolicy.Policy.Fixed)
        self.setContentsMargins(0, 0, 0, 0)
        self._tip_text = str(text)
        self.setAttribute(C.Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setCursor(C.Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        self.setToolTip('')
        self.setStyleSheet(
            'QToolButton{min-width:18px;max-width:18px;min-height:18px;max-height:18px;'
            'border:0;border-radius:9px;background:transparent;padding:0;margin:0;}'
            'QToolButton:hover{background:#eeecf1;}'
        )
        self._hover_timer = C.QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(280)
        self._hover_timer.timeout.connect(self._show_hover_tip)
        self._tip = W.QFrame(None, C.Qt.WindowType.ToolTip | C.Qt.WindowType.FramelessWindowHint)
        self._tip.setAttribute(C.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._tip.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._tip.setStyleSheet("QFrame{background:#e8e6eb;border:0;border-radius:5px;} QLabel{color:#514b59;background:transparent;font:11px 'Segoe UI';padding:7px 9px;}")
        tip_layout = W.QVBoxLayout(self._tip)
        tip_layout.setContentsMargins(0, 0, 0, 0)
        self._tip_label = W.QLabel(self._tip_text)
        self._tip_label.setWordWrap(True)
        self._tip_label.setMaximumWidth(260)
        tip_layout.addWidget(self._tip_label)
        self._tip.adjustSize()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        hovered = self.underMouse()
        border = G.QColor('#a6a0af' if hovered else '#b8b2c2')
        ink = G.QColor('#625b6b' if hovered else '#8b8494')
        if hovered:
            painter.setBrush(G.QColor('#eeecf1'))
            painter.setPen(G.Qt.PenStyle.NoPen)
            painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        painter.setBrush(G.Qt.BrushStyle.NoBrush)
        painter.setPen(G.QPen(border, 1.15))
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        font = painter.font()
        font.setFamily('Segoe UI')
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(self.rect().adjusted(0, -1, 0, 0), C.Qt.AlignmentFlag.AlignCenter, 'i')
        painter.end()

    def enterEvent(self, event):
        self._hover_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_timer.stop()
        self._tip.hide()
        super().leaveEvent(event)

    def _show_hover_tip(self):
        if not self.underMouse():
            return
        self._tip_label.setText(self._tip_text)
        self._tip.adjustSize()
        pos = self.mapToGlobal(C.QPoint(0, self.height() + 5))
        screen = G.QGuiApplication.screenAt(pos) or G.QGuiApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            x = max(area.left() + 6, min(pos.x(), area.right() - self._tip.width() - 6))
            y = pos.y()
            if y + self._tip.height() > area.bottom():
                y = self.mapToGlobal(C.QPoint(0, -self._tip.height() - 5)).y()
            self._tip.move(x, y)
        self._tip.show()
        self._tip.raise_()


class DetailCombo(W.QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        view = W.QListView(self)
        view.setUniformItemSizes(True)
        # Do not let the popup auto-scroll when the pointer rests near its edge.
        view.setMouseTracking(False)
        view.setAutoScroll(False)
        view.setAutoScrollMargin(0)
        view.viewport().setMouseTracking(False)
        view.setSpacing(0)
        view.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setTextElideMode(C.Qt.TextElideMode.ElideRight)
        self.setView(view)
        # Keep the popup compact: no empty eighth row at the bottom.
        self.setMaxVisibleItems(7)
        self.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        self.currentTextChanged.connect(self.setToolTip)

    def wheelEvent(self, event):
        # A combo under the pointer must not silently change its value while
        # the user is scrolling the surrounding settings page.
        if not self.view().isVisible():
            event.ignore()
            return
        super().wheelEvent(event)

    def showPopup(self):
        view = self.view()
        screen = self.screen() or G.QGuiApplication.primaryScreen()
        available = screen.availableGeometry().width() - 24
        metrics = view.fontMetrics()
        desired = max([self.width()] + [metrics.horizontalAdvance(self.itemText(i)) + 48 for i in range(self.count())])
        view.setMinimumWidth(min(desired, available))
        for i in range(self.count()):
            self.setItemData(i, self.itemText(i), C.Qt.ItemDataRole.ToolTipRole)
        super().showPopup()



VIDEO_OPTIONS = {
    'height': [240, 360, 480, 720, 1080, 1440, 2160],
    'fps': [10, 15, 24, 25, 30, 48, 50, 60, 90, 120, 144, 165, 180],
    'bitrate_kbps': [500, 1000, 2000, 3000, 5000, 6000, 8000, 10000, 12000, 15000, 16000, 20000, 25000, 30000, 40000, 50000, 60000, 80000],
    'clip_seconds': [5, 10, 15, 20, 30, 45, 60, 90, 120, 150, 180, 240, 300, 420, 600, 900, 1200, 1800],
}

class NumberChoice(DetailCombo):
    committed = C.Signal(int)

    def __init__(self, key, value, lo, hi):
        super().__init__()
        base = key.removeprefix('rec_')
        self.lo, self.hi = lo, hi
        self.even = base == 'height'
        self.options = tuple(n for n in VIDEO_OPTIONS[base] if lo <= n <= hi)
        self.custom_label = {
            'height': 'Разрешение, px (высота)',
            'fps': 'Кадров в секунду',
            'bitrate_kbps': 'Битрейт, кбит/с',
            'clip_seconds': 'Длина клипа, сек',
        }[base]
        self.setValue(value)
        self.activated.connect(self.commit)

    def setValue(self, value):
        self._value = int(value)
        with C.QSignalBlocker(self):
            self.clear()
            for n in sorted(set(self.options) | {self._value}):
                self.addItem(str(n), n)
            self.addItem('Своё значение…', None)
            self.setCurrentIndex(self.findData(self._value))
        self.setToolTip(str(self._value))

    def commit(self, index):
        n = self.itemData(index)
        previous = self._value
        if n is None:
            self.setValue(previous)
            n, accepted = W.QInputDialog.getInt(
                self.window(), 'Своё значение', self.custom_label,
                previous, self.lo, self.hi, 2 if self.even else 1)
            if not accepted:
                return
            if self.even and n % 2:
                W.QMessageBox.warning(self.window(), 'Разрешение',
                                      'Высота видео должна быть чётным числом.')
                return
        self.setValue(n)
        if n != previous:
            self.committed.emit(n)


def recent_mp4_files(folder):
    entries = []
    for path in folder.glob('*.mp4'):
        try:
            if path.is_file():
                entries.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    return sorted(entries, key=lambda x: (x[0], x[1].name.casefold()), reverse=True)


class DragList(W.QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(C.Qt.TextElideMode.ElideRight)
        self.setUniformItemSizes(True)
        self.setSpacing(2)

    def startDrag(self, actions):
        item = self.currentItem()
        if item is None:
            return
        p = item.data(C.Qt.ItemDataRole.UserRole)
        if not p:
            return
        mime = C.QMimeData()
        mime.setUrls([C.QUrl.fromLocalFile(str(p))])
        d = G.QDrag(self)
        d.setMimeData(mime)
        d.exec(C.Qt.DropAction.CopyAction)


class RangeSlider(W.QWidget):
    rangeChanged = C.Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._min = 0
        self._max = 100
        self._low = 0
        self._high = 100
        self._drag = None
        self.setMinimumHeight(28)

    def setRange(self, mn, mx):
        self._min = int(mn)
        self._max = max(int(mx), int(mn))
        self._low = max(self._min, min(self._low, self._max))
        self._high = max(self._low, min(self._high, self._max))
        self.update()

    def setValues(self, low, high):
        low = max(self._min, min(int(low), self._max))
        high = max(low, min(int(high), self._max))
        changed = (low != self._low or high != self._high)
        self._low, self._high = low, high
        self.update()
        if changed:
            self.rangeChanged.emit(self._low, self._high)

    def values(self):
        return self._low, self._high

    def _groove_rect(self):
        return C.QRectF(12, self.height() / 2 - 3, max(10, self.width() - 24), 6)

    def _handle_x(self, value):
        groove = self._groove_rect()
        if self._max <= self._min:
            return groove.left()
        ratio = (value - self._min) / (self._max - self._min)
        return groove.left() + ratio * groove.width()

    def _value_from_x(self, x):
        groove = self._groove_rect()
        if groove.width() <= 1 or self._max <= self._min:
            return self._min
        ratio = (x - groove.left()) / groove.width()
        ratio = max(0.0, min(1.0, ratio))
        return int(round(self._min + ratio * (self._max - self._min)))

    def mousePressEvent(self, e):
        x = e.position().x()
        lx = self._handle_x(self._low)
        hx = self._handle_x(self._high)
        if abs(x - lx) <= abs(x - hx):
            self._drag = 'low'
        else:
            self._drag = 'high'
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        value = self._value_from_x(e.position().x())
        if self._drag == 'low':
            self.setValues(value, self._high)
        else:
            self.setValues(self._low, value)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        groove = self._groove_rect()
        p.setPen(C.Qt.PenStyle.NoPen)
        p.setBrush(self.palette().color(G.QPalette.ColorRole.Mid))
        p.drawRoundedRect(groove, 3, 3)
        lx = self._handle_x(self._low)
        hx = self._handle_x(self._high)
        sel = C.QRectF(lx, groove.top(), max(4.0, hx - lx), groove.height())
        p.setBrush(G.QColor('#8255e7'))
        p.drawRoundedRect(sel, 3, 3)
        for x in (lx, hx):
            p.setBrush(G.QColor('#b99aff'))
            p.drawEllipse(C.QPointF(x, groove.center().y()), 8, 8)
            p.setBrush(self.palette().color(G.QPalette.ColorRole.Base))
            p.drawEllipse(C.QPointF(x, groove.center().y()), 3, 3)


class SeekSlider(W.QSlider):
    def __init__(self, orientation=C.Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        # The seek slider is always interactive. _locked is reserved for the
        # separate range/trim control; leaving it undefined caused every click
        # on the playback timeline to raise AttributeError and stop seeking.
        self._locked = False
        self.setTracking(True)
        self.setMouseTracking(True)

    def _jump(self, event):
        option = W.QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        groove = style.subControlRect(W.QStyle.ComplexControl.CC_Slider, option, W.QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(W.QStyle.ComplexControl.CC_Slider, option, W.QStyle.SubControl.SC_SliderHandle, self)
        span = max(1, groove.width() - handle.width())
        x = round(event.position().x() - groove.x() - handle.width()/2)
        self.setValue(W.QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), max(0, min(span, x)), span, option.upsideDown))

    def mousePressEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.setFocus()
            self.setSliderDown(True)
            self._jump(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._jump(event)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton and self.isSliderDown():
            self._jump(event)
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class FramePreview(W.QWidget):
    """Единая поверхность для первого кадра, перемотки и обычного видео."""
    clicked = C.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = G.QImage()
        self.setMinimumSize(120, 80)
        self.setAttribute(C.Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet('background:#08070c;')

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def set_image(self, image):
        self._image = image.copy() if image is not None and not image.isNull() else G.QImage()
        self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.fillRect(self.rect(), G.QColor('#08070c'))
        if self._image.isNull() or self.width() < 2 or self.height() < 2:
            return
        source = self._image
        target_size = source.size().scaled(
            self.size(), C.Qt.AspectRatioMode.KeepAspectRatio
        )
        x = (self.width() - target_size.width()) // 2
        y = (self.height() - target_size.height()) // 2
        target = C.QRect(x, y, target_size.width(), target_size.height())
        painter.setRenderHint(G.QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, source)


class ClickableVideoWidget(QVideoWidget):
    """Native video surface; distinguishes a click from a fullscreen drag."""
    clicked = C.Signal()
    wheelZoom = C.Signal(int)
    dragDelta = C.Signal(int, int)
    _press_pos = None
    _dragged = False

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._dragged = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press_pos is not None and event.buttons() & C.Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            delta = pos - self._press_pos
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._dragged = True
                self.dragDelta.emit(delta.x(), delta.y())
                self._press_pos = pos
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            if self._press_pos is not None and not self._dragged:
                self.clicked.emit()
            self._press_pos = None
            self._dragged = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        self.wheelZoom.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()


class VideoViewport(W.QWidget):
    """Clips the native video surface while allowing zoom and pan in fullscreen."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.video = ClickableVideoWidget(self)
        self.zoom = 1.0
        self.offset = C.QPoint(0, 0)
        self.fullscreen = False
        self.video.wheelZoom.connect(self.zoom_step)
        self.video.dragDelta.connect(self.pan)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_video()

    def _layout_video(self):
        w, h = self.width(), self.height()
        sw, sh = int(w * self.zoom), int(h * self.zoom)
        if self.zoom <= 1.001:
            self.offset = C.QPoint(0, 0)
        self.video.setGeometry((w - sw) // 2 + self.offset.x(),
                               (h - sh) // 2 + self.offset.y(), sw, sh)

    def set_fullscreen(self, enabled):
        self.fullscreen = bool(enabled)
        if not enabled:
            self.zoom = 1.0
            self.offset = C.QPoint(0, 0)
        self._layout_video()

    def zoom_step(self, direction):
        if not self.fullscreen:
            return
        self.zoom = max(1.0, min(4.0, self.zoom * (1.15 if direction > 0 else 1 / 1.15)))
        if self.zoom <= 1.001:
            self.offset = C.QPoint(0, 0)
        self._layout_video()

    def pan(self, dx, dy):
        if not self.fullscreen or self.zoom <= 1.001:
            return
        max_x = int(self.width() * (self.zoom - 1) / 2)
        max_y = int(self.height() * (self.zoom - 1) / 2)
        self.offset.setX(max(-max_x, min(max_x, self.offset.x() + dx)))
        self.offset.setY(max(-max_y, min(max_y, self.offset.y() + dy)))
        self._layout_video()


class StillFrameBus(C.QObject):
    ready = C.Signal(int, bytes, str)


def make_close_icon(color="#ffffff", size=18):
    """Draw a perfectly centered close glyph instead of relying on font glyph metrics."""
    pixmap = G.QPixmap(size, size)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
    pen = G.QPen(G.QColor(color), 1.8, C.Qt.PenStyle.SolidLine,
                 C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    margin = size * 0.29
    painter.drawLine(C.QPointF(margin, margin), C.QPointF(size-margin, size-margin))
    painter.drawLine(C.QPointF(size-margin, margin), C.QPointF(margin, size-margin))
    painter.end()
    return G.QIcon(pixmap)


def make_fullscreen_icon(color="#ffffff", size=20):
    """Four crisp corner brackets, matching the purple fullscreen button reference."""
    pixmap = G.QPixmap(size, size)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
    pen = G.QPen(G.QColor(color), max(1.8, size * 0.105), C.Qt.PenStyle.SolidLine,
                 C.Qt.PenCapStyle.SquareCap, C.Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    m = size * 0.16
    arm = size * 0.25
    # Top-left, top-right, bottom-left, bottom-right corner brackets.
    painter.drawLine(C.QPointF(m, m + arm), C.QPointF(m, m))
    painter.drawLine(C.QPointF(m, m), C.QPointF(m + arm, m))
    painter.drawLine(C.QPointF(size - m - arm, m), C.QPointF(size - m, m))
    painter.drawLine(C.QPointF(size - m, m), C.QPointF(size - m, m + arm))
    painter.drawLine(C.QPointF(m, size - m - arm), C.QPointF(m, size - m))
    painter.drawLine(C.QPointF(m, size - m), C.QPointF(m + arm, size - m))
    painter.drawLine(C.QPointF(size - m - arm, size - m), C.QPointF(size - m, size - m))
    painter.drawLine(C.QPointF(size - m, size - m), C.QPointF(size - m, size - m - arm))
    painter.end()
    return G.QIcon(pixmap)


def make_playback_icon(paused=False, color="#ffffff", size=22):
    """Outlined square with a play triangle / pause bars, matching the reference icon."""
    pixmap = G.QPixmap(size, size)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
    inset = size * 0.08
    frame = C.QRectF(inset, inset, size - inset * 2, size - inset * 2)
    pen = G.QPen(G.QColor(color), max(1.5, size * 0.095), C.Qt.PenStyle.SolidLine,
                 C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(C.Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(frame, size * 0.13, size * 0.13)
    painter.setPen(C.Qt.PenStyle.NoPen)
    painter.setBrush(G.QColor(color))
    if paused:
        bar_w = size * 0.12
        top = size * 0.30
        height = size * 0.40
        gap = size * 0.12
        x1 = (size - (bar_w * 2 + gap)) / 2
        painter.drawRoundedRect(C.QRectF(x1, top, bar_w, height), 1.0, 1.0)
        painter.drawRoundedRect(C.QRectF(x1 + bar_w + gap, top, bar_w, height), 1.0, 1.0)
    else:
        points = [C.QPointF(size * 0.40, size * 0.29),
                  C.QPointF(size * 0.68, size * 0.50),
                  C.QPointF(size * 0.40, size * 0.71)]
        painter.drawPolygon(G.QPolygonF(points))
    painter.end()
    return G.QIcon(pixmap)


class Library(W.QWidget):
    def __init__(self, owner):
        super().__init__()
        self.setObjectName('library')
        self.owner = owner
        self._selection_token = 0
        self._still_frame_bus = StillFrameBus(self)
        self._still_frame_bus.ready.connect(self._still_frame_ready)
        self.setWindowTitle('ClipTool — Библиотека')
        self.resize(1180, 760)
        self.path = None
        self._resume_after_seek = False
        self._large_editor = False
        self._saved_split_sizes = None
        self._saved_window_state = None

        root = W.QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        header_card = W.QFrame()
        header_card.setObjectName('libraryHeader')
        header_row = W.QHBoxLayout(header_card)
        header_row.setContentsMargins(16, 14, 16, 14)
        title_col = W.QVBoxLayout()
        title = W.QLabel('Библиотека')
        title.setObjectName('libraryPageTitle')
        subtitle = W.QLabel('Просмотр, обрезка и переименование клипов')
        subtitle.setObjectName('librarySubtitle')
        subtitle.setProperty('themeRole', 'muted')
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_row.addLayout(title_col)
        header_row.addStretch()
        back = W.QPushButton('Главное меню')
        back.setObjectName('ghostButton')
        back.setProperty('accent', True)
        back.clicked.connect(self.close)
        header_row.addWidget(back)
        self.back_button = back
        self.full_close = W.QToolButton(header_card)
        self.full_close.setText('')
        self.full_close.setIcon(make_close_icon())
        self.full_close.setIconSize(C.QSize(16, 16))
        self.full_close.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.full_close.setToolTip('Выйти из полноэкранного режима (Esc)')
        self.full_close.setObjectName('fullscreenClose')
        self.full_close.setFixedSize(34, 34)
        self.full_close.setCursor(C.Qt.CursorShape.ArrowCursor)
        self.full_close.clicked.connect(self.exit_large_editor)
        self.full_close.hide()
        header_row.addWidget(self.full_close)
        root.addWidget(header_card)
        self.header_card = header_card

        split = W.QSplitter()
        self.split = split
        root.addWidget(split, 1)

        left = W.QFrame()
        left.setObjectName('libraryInfoCard')
        ll = W.QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(10)
        folder_label = W.QLabel('Раздел')
        folder_label.setProperty('themeRole', 'muted')
        ll.addWidget(folder_label)
        self.mode = DetailCombo()
        self.mode.addItems(['Клипы', 'Записи'])
        ll.addWidget(self.mode)
        folders_title = W.QLabel('Папки')
        folders_title.setProperty('themeRole', 'muted')
        ll.addWidget(folders_title)
        self.folders = DragList()
        self.folders.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.folders.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectItems)
        self.folders.setDragEnabled(True)
        ll.addWidget(self.folders, 1)
        split.addWidget(left)
        self.left_panel = left

        mid = W.QFrame()
        mid.setObjectName('libraryListCard')
        ml = W.QVBoxLayout(mid)
        ml.setContentsMargins(12, 12, 12, 12)
        ml.setSpacing(10)
        files_title = W.QLabel('Файлы')
        files_title.setProperty('themeRole', 'muted')
        ml.addWidget(files_title)
        self.files = DragList()
        self.files.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.files.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectItems)
        self.files.setDragEnabled(True)
        ml.addWidget(self.files, 1)
        split.addWidget(mid)
        self.middle_panel = mid

        right = W.QFrame()
        right.setObjectName('libraryEditorCard')
        rl = W.QVBoxLayout(right)
        rl.setContentsMargins(14, 14, 14, 14)
        rl.setSpacing(10)
        self.title = W.QLabel('Выберите видео')
        self.title.setProperty('themeRole', 'libraryTitle')
        self.title.setWordWrap(True)
        self.title.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        rl.addWidget(self.title)

        self.video_host = W.QWidget()
        self.video_host.setObjectName('videoHostCard')
        self.video_host.setMinimumSize(420, 240)
        video_layout = W.QVBoxLayout(self.video_host)
        video_layout.setContentsMargins(0, 0, 0, 0)
        # Still preview and moving video are separate pages. This avoids drawing
        # a QLabel over the native Windows video surface (which can freeze video).
        self.video_stack = W.QStackedWidget(self.video_host)
        self.preview_layer = FramePreview(self.video_stack)
        self.preview_layer.clicked.connect(self.play)
        self.video_viewport = VideoViewport(self.video_stack)
        self.video_widget = self.video_viewport.video
        self.video_widget.clicked.connect(self.play)
        self.video_stack.addWidget(self.preview_layer)
        self.video_stack.addWidget(self.video_viewport)
        self.video_stack.setCurrentWidget(self.preview_layer)
        video_layout.addWidget(self.video_stack)
        rl.addWidget(self.video_host, 1)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(.7)
        self.player.setAudioOutput(self.audio)
        # QVideoWidget owns the actual playback surface; the still PNG is shown
        # only when the preview page is selected, never as an overlay.
        self.player.setVideoOutput(self.video_widget)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self.duration)
        self.player.mediaStatusChanged.connect(self._media_status)

        self._resume_after_seek = False
        self._pending_seek_position = 0
        self._last_applied_seek_position = -1
        self._priming_first_frame = False
        self._preview_has_frame = False
        self._has_started_playback = False
        self._last_preview_capture = 0.0
        self._seek_timer = C.QTimer(self)
        self._seek_timer.setInterval(35)  # up to ~28 seek updates/sec while dragging
        self._seek_timer.timeout.connect(self._apply_pending_seek)
        self._prime_timeout = C.QTimer(self)
        self._prime_timeout.setSingleShot(True)
        self._prime_timeout.setInterval(2500)
        self._prime_timeout.timeout.connect(self._prime_frame_timeout)
        self.seek = SeekSlider(C.Qt.Orientation.Horizontal)
        self.seek.setTracking(True)
        self.seek.valueChanged.connect(self._seek_to)
        self.seek.sliderPressed.connect(self._begin_seek)
        self.seek.sliderReleased.connect(self._end_seek)
        rl.addWidget(self.seek)

        ctrl = W.QHBoxLayout()
        ctrl.setSpacing(10)
        rl.addLayout(ctrl)
        play = W.QToolButton()
        play.setObjectName('playbackButton')
        play.setIcon(make_playback_icon(False))
        play.setIconSize(C.QSize(20, 20))
        play.setFixedSize(42, 38)
        play.setToolTip('Воспроизвести')
        play.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.play_button = play
        self.player.playbackStateChanged.connect(self._play_state_changed)
        play.clicked.connect(self.play)
        ctrl.addWidget(play)
        self.time_label = W.QLabel('0.0 / 0.0 сек')
        ctrl.addWidget(self.time_label)
        ctrl.addStretch()
        vol = W.QSlider(C.Qt.Orientation.Horizontal)
        vol.setRange(0, 100)
        vol.setValue(70)
        vol.valueChanged.connect(lambda n: self.audio.setVolume(n / 100))
        ctrl.addWidget(W.QLabel('Громкость'))
        vol.setFixedWidth(110)
        ctrl.addWidget(vol)
        volume_label = W.QLabel('70%')
        volume_label.setFixedWidth(42)
        vol.valueChanged.connect(lambda n: volume_label.setText(f'{n}%'))
        ctrl.addWidget(volume_label)
        full = W.QToolButton()
        full.setIcon(make_fullscreen_icon())
        full.setIconSize(C.QSize(20, 20))
        full.setFixedSize(38, 38)
        full.setToolTip('Полный экран')
        full.setObjectName('fullscreenButton')
        self.full_button = full
        full.setToolTip('Полный экран')
        full.clicked.connect(self.toggle_large_editor)
        self.escape_shortcut = G.QShortcut(G.QKeySequence("Escape"), self)
        self.escape_shortcut.setContext(C.Qt.ShortcutContext.WindowShortcut)
        self.escape_shortcut.activated.connect(self.exit_large_editor)
        ctrl.addWidget(full)

        trim_box = W.QGroupBox('Обрезка')
        trim_layout = W.QVBoxLayout(trim_box)
        self.trim_range = RangeSlider()
        trim_layout.addWidget(self.trim_range)
        self.trim_range.rangeChanged.connect(self._trim_from_slider)

        trim_head = W.QHBoxLayout()
        self.left_time = W.QLabel('Начало: 0.0 сек')
        self.right_time = W.QLabel('Конец: 0.0 сек')
        trim_head.addWidget(self.left_time)
        trim_head.addStretch()
        trim_head.addWidget(self.right_time)
        trim_layout.addLayout(trim_head)

        form = W.QGridLayout()
        self.start = W.QDoubleSpinBox()
        self.start.setDecimals(2)
        self.start.setSingleStep(0.05)
        self.end = W.QDoubleSpinBox()
        self.end.setDecimals(2)
        self.end.setSingleStep(0.05)
        self.name = W.QLineEdit()
        self.start.valueChanged.connect(self._trim_from_spin)
        self.end.valueChanged.connect(self._trim_from_spin)
        # Numeric trim controls remain internal for precise FFmpeg bounds; the UI is slider-only.
        self.start.setParent(trim_box); self.end.setParent(trim_box)
        self.start.hide(); self.end.hide()
        form.addWidget(W.QLabel('Имя'), 0, 0)
        form.addWidget(self.name, 0, 1, 1, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        trim_layout.addLayout(form)

        row = W.QHBoxLayout()
        trim_layout.addLayout(row)
        cut = W.QPushButton('Обрезать копию')
        cut.setProperty('accent', True)
        cut.clicked.connect(self.trim_clip)
        row.addWidget(cut)
        ren = W.QPushButton('Переименовать')
        ren.clicked.connect(self.rename)
        row.addWidget(ren)

        rl.addWidget(trim_box)
        split.addWidget(right)
        split.setSizes([220, 270, 690])

        self.mode.currentIndexChanged.connect(self.refresh)
        self.folders.currentItemChanged.connect(self.load_files)
        self.files.currentItemChanged.connect(self.select)
        self.folders.itemDoubleClicked.connect(self.reveal_folder)
        self.files.itemDoubleClicked.connect(self.reveal_file)
        W.QApplication.instance().installEventFilter(self)
        self.refresh()
        self._open_anim = fade_in_widget(self, 220)

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def eventFilter(self, obj, event):
        if (event.type() in (C.QEvent.Type.KeyPress, C.QEvent.Type.ShortcutOverride)
                and isinstance(obj, W.QWidget) and obj.window() == self
                and event.key() == C.Qt.Key.Key_Space
                and event.modifiers() == C.Qt.KeyboardModifier.NoModifier):
            focus = W.QApplication.focusWidget()
            while focus is not None and focus != self:
                if isinstance(focus, (W.QLineEdit, W.QAbstractSpinBox, W.QComboBox, W.QTextEdit, W.QPlainTextEdit)):
                    return False
                focus = focus.parentWidget()
            if event.type() == C.QEvent.Type.KeyPress and not event.isAutoRepeat():
                self.play()
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def _play_state_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(make_playback_icon(playing))
        self.play_button.setToolTip('Пауза' if playing else 'Воспроизвести')
        if playing:
            self._has_started_playback = True
            self.video_stack.setCurrentWidget(self.video_viewport)
        elif self._has_started_playback and self.path:
            # Keep QVideoWidget visible while paused or at end: it retains the
            # last decoded frame, rather than switching back to the initial PNG.
            self.video_stack.setCurrentWidget(self.video_viewport)

    def _show_frame_preview(self):
        # Used for pause and scrubbing: show the player-rendered frame.
        if self.path:
            self.video_stack.setCurrentWidget(self.video_viewport)
        else:
            self.video_stack.setCurrentWidget(self.preview_layer)

    def _apply_pending_seek(self):
        if not self.path or not self.player.isSeekable():
            return
        pos = int(self._pending_seek_position)
        if pos != self._last_applied_seek_position:
            self.player.setPosition(pos)
            self._last_applied_seek_position = pos

    def _begin_seek(self):
        self._resume_after_seek = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.player.pause()
        self._show_frame_preview()
        self._pending_seek_position = self.seek.value()
        self._last_applied_seek_position = -1
        self._apply_pending_seek()
        self._seek_timer.start()

    def _seek_to(self, pos):
        if not self.path:
            return
        self._pending_seek_position = int(pos)
        duration = max(0, self.player.duration())
        self.time_label.setText(f'{pos/1000:.1f} / {duration/1000:.1f} сек')
        if self.seek.isSliderDown():
            self._show_frame_preview()
            if not self._seek_timer.isActive():
                self._seek_timer.start()
        else:
            self._apply_pending_seek()

    def _end_seek(self):
        self._seek_timer.stop()
        self._pending_seek_position = self.seek.value()
        self._last_applied_seek_position = -1
        self._apply_pending_seek()
        if self._resume_after_seek:
            self.player.play()
        else:
            self._show_frame_preview()
        self._resume_after_seek = False

    def _prime_frame_timeout(self):
        if self._priming_first_frame:
            self._priming_first_frame = False
            self.audio.setMuted(False)
            self.player.pause()
            self.owner.bus.event.emit('status', 'Не удалось получить первый кадр видео. Попробуйте воспроизвести клип.')

    def toggle_large_editor(self):
        if self._large_editor:
            self.exit_large_editor()
            return
        self._saved_split_sizes = self.split.sizes()
        self._saved_window_state = self.windowState()
        self._large_editor = True
        self.left_panel.hide()
        self.middle_panel.hide()
        self.back_button.hide()
        self.full_button.hide()
        self.full_close.show()
        self.full_close.raise_()
        self.video_viewport.set_fullscreen(True)
        self.showFullScreen()

    def exit_large_editor(self):
        if not self._large_editor:
            return
        self._large_editor = False
        self.showNormal()
        if self._saved_window_state & C.Qt.WindowState.WindowMaximized:
            self.showMaximized()
        self.left_panel.show()
        self.middle_panel.show()
        self.back_button.show()
        self.full_button.show()
        self.full_close.hide()
        self.video_viewport.set_fullscreen(False)
        if self._saved_split_sizes:
            self.split.setSizes(self._saved_split_sizes)

    def refresh(self, *_):
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._priming_first_frame = False
        self._preview_has_frame = False
        self._has_started_playback = False
        self.preview_layer.set_image(G.QImage())
        self.video_stack.setCurrentWidget(self.preview_layer)
        self.audio.setMuted(False)
        self.player.stop()
        self.player.setSource(C.QUrl())
        self.path = None
        self.files.clear()
        self.folders.clear()
        base = rec.recordings_dir(self.owner.cfg) if self.mode.currentIndex() else Path(self.owner.cfg['save_dir'])
        try:
            for p in sorted(base.iterdir()):
                if p.is_dir() and (self.mode.currentIndex() or p.resolve() != rec.recordings_dir(self.owner.cfg).resolve()):
                    i = W.QListWidgetItem(p.name)
                    i.setData(C.Qt.ItemDataRole.UserRole, str(p))
                    self.folders.addItem(i)
            if any(base.glob('*.mp4')):
                i = W.QListWidgetItem('Основная папка')
                i.setData(C.Qt.ItemDataRole.UserRole, str(base))
                self.folders.addItem(i)
        except OSError:
            pass
        if self.folders.count():
            self.folders.setCurrentRow(0)

    def load_files(self, item, *_):
        self.files.clear()
        if item:
            folder = Path(item.data(C.Qt.ItemDataRole.UserRole))
            for modified, p in recent_mp4_files(folder):
                i = W.QListWidgetItem(p.stem)
                i.setData(C.Qt.ItemDataRole.UserRole, str(p))
                stamp = datetime.fromtimestamp(modified / 1e9).strftime('%d.%m.%Y %H:%M:%S')
                i.setToolTip(f'{p.name}\nИзменён: {stamp}')
                self.files.addItem(i)
        if self.files.count():
            self.files.setCurrentRow(0)

    def reveal_folder(self, item, *_):
        path = item.data(C.Qt.ItemDataRole.UserRole)
        if not path:
            return
        try:
            folder = Path(path)
            if not folder.is_dir():
                raise FileNotFoundError('Этой папки уже нет на месте.')
            os.startfile(str(folder.resolve()))
        except OSError as e:
            W.QMessageBox.warning(self, 'ClipTool', f'Не удалось открыть проводник: {e}')

    def reveal_file(self, item, *_):
        path = item.data(C.Qt.ItemDataRole.UserRole)
        if not path:
            return
        try:
            file = Path(path)
            if not file.is_file():
                raise FileNotFoundError('Этого файла уже нет на месте.')
            core.subprocess.Popen(f'explorer.exe /select,"{file.resolve()}"')
        except OSError as e:
            W.QMessageBox.warning(self, 'ClipTool', f'Не удалось открыть проводник: {e}')

    def select(self, item, *_):
        # Selecting a file must never start playback. Get a single still frame
        # independently with FFmpeg, while keeping QMediaPlayer paused for scrubbing.
        self._selection_token += 1
        token = self._selection_token
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._priming_first_frame = False
        self._resume_after_seek = False
        self._preview_has_frame = False
        self._has_started_playback = False
        self.preview_layer.set_image(G.QImage())
        self.video_stack.setCurrentWidget(self.preview_layer)
        self.audio.setMuted(False)
        self.player.stop()
        self.player.setSource(C.QUrl())
        self.path = None
        if not item:
            self.title.setText('Выберите видео')
            self.title.setToolTip('')
            self.time_label.setText('0.0 / 0.0 сек')
            self.preview_layer.show()
            return

        self.path = Path(item.data(C.Qt.ItemDataRole.UserRole))
        selected_path = self.path
        self.title.setText(selected_path.name)
        self.title.setToolTip(selected_path.name)
        self.name.setText(selected_path.stem)
        self._pending_seek_position = 0
        self._last_applied_seek_position = -1
        self._position_changed(0)
        self.player.setSource(C.QUrl.fromLocalFile(str(selected_path)))

        def decode_first_frame():
            # Write a still frame to a real file instead of piping PNG data through
            # stdout. This is more reliable with Windows FFmpeg builds and Unicode paths.
            tmp_path = Path(tempfile.gettempdir()) / f'cliptool_preview_{os.getpid()}_{token}.png'
            payload = b''
            error = ''
            try:
                cmd = [
                    self.owner.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                    '-i', str(selected_path), '-map', '0:v:0', '-frames:v', '1',
                    '-an', '-sn', '-f', 'image2', '-vcodec', 'png', str(tmp_path)
                ]
                result = subprocess.run(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                )
                if result.returncode == 0 and tmp_path.is_file() and tmp_path.stat().st_size > 0:
                    payload = tmp_path.read_bytes()
                else:
                    raw_error = result.stderr.decode('utf-8', errors='replace') if isinstance(result.stderr, bytes) else str(result.stderr or '')
                    error = raw_error.strip().splitlines()[-1] if raw_error.strip() else f'FFmpeg завершился с кодом {result.returncode}'
            except Exception as exc:
                error = str(exc)
            finally:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            self._still_frame_bus.ready.emit(token, payload, error)

        threading.Thread(target=decode_first_frame, name='ClipTool-first-frame', daemon=True).start()

    def _still_frame_ready(self, token, payload, error=''):
        if token != self._selection_token or self.path is None:
            return
        image = G.QImage.fromData(payload) if payload else G.QImage()
        if image.isNull():
            message = 'Не удалось получить первый кадр выбранного видео.'
            if error:
                message += ' ' + error
            self.owner.bus.event.emit('status', message)
            return
        self.preview_layer.set_image(image)
        self._preview_has_frame = True
        if not self._has_started_playback:
            self.video_stack.setCurrentWidget(self.preview_layer)

    def _media_status(self, status):
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.owner.bus.event.emit('error', 'Не удалось открыть этот видеофайл. Возможно, MP4 ещё не завершён или повреждён.')
        elif status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            # A seek requested during media loading is applied as soon as Qt reports
            # the file ready/seekable. Do not start playback as a side effect.
            if self._pending_seek_position and self.player.isSeekable():
                C.QTimer.singleShot(0, self._apply_pending_seek)
        # Deliberately do not call play() here. Loading a selected item is preview-only.

    def _position_changed(self, pos):
        if self.seek.isSliderDown():
            return
        with C.QSignalBlocker(self.seek):
            self.seek.setValue(pos)
        dur = max(0, self.player.duration())
        self.time_label.setText(f'{pos/1000:.1f} / {dur/1000:.1f} сек')

    def duration(self, n):
        with C.QSignalBlocker(self.seek):
            self.seek.setRange(0, n)
        self.start.setRange(0, n / 1000)
        self.end.setRange(0, n / 1000)
        self.start.blockSignals(True)
        self.end.blockSignals(True)
        self.start.setValue(0)
        self.end.setValue(n / 1000)
        self.start.blockSignals(False)
        self.end.blockSignals(False)
        self.trim_range.setRange(0, n)
        self.trim_range.setValues(0, n)
        self._update_trim_labels(0, n)

    def _update_trim_labels(self, low_ms, high_ms):
        self.left_time.setText(f'Начало: {low_ms/1000:.2f} сек')
        self.right_time.setText(f'Конец: {high_ms/1000:.2f} сек')

    def _trim_from_slider(self, low_ms, high_ms):
        self._update_trim_labels(low_ms, high_ms)
        self.start.blockSignals(True)
        self.end.blockSignals(True)
        self.start.setValue(low_ms / 1000)
        self.end.setValue(high_ms / 1000)
        self.start.blockSignals(False)
        self.end.blockSignals(False)

    def _trim_from_spin(self):
        low_ms = int(round(self.start.value() * 1000))
        high_ms = int(round(self.end.value() * 1000))
        self.trim_range.setValues(low_ms, high_ms)

    def play(self):
        if not self.path or self._priming_first_frame:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self._show_frame_preview()
            return

        self.audio.setMuted(False)
        duration = max(0, self.player.duration())
        pos = self.seek.value()
        # Pressing Play at the end of a clip must replay it from the beginning.
        if (self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia
                or (duration > 0 and pos >= duration - 80)):
            pos = 0
            self._pending_seek_position = 0
            self._last_applied_seek_position = -1
            with C.QSignalBlocker(self.seek):
                self.seek.setValue(0)
            self.time_label.setText(f'0.0 / {duration/1000:.1f} сек')

        if self.player.isSeekable():
            self.player.setPosition(pos)
        self._has_started_playback = True
        self.video_stack.setCurrentWidget(self.video_viewport)
        self.player.play()

    def rename(self):
        if not self.path:
            return
        out = self.path.with_name(core.safe_name(self.name.text()) + '.mp4')
        if out == self.path:
            return
        if out.exists():
            return W.QMessageBox.warning(self, 'ClipTool', 'Файл уже существует')
        self.player.stop()
        self.player.setSource(C.QUrl())
        try:
            self.path.rename(out)
            # Rename is an edit in the library, even when Windows preserves mtime.
            try:
                os.utime(out, None)
            except OSError:
                pass
            self.load_files(self.folders.currentItem())
        except OSError as e:
            W.QMessageBox.warning(self, 'ClipTool', str(e))

    def trim_clip(self):
        if not self.path:
            return
        duration_ms = self.player.duration()
        if duration_ms <= 0:
            W.QMessageBox.warning(self, 'Обрезка клипа', 'Дождитесь загрузки клипа.')
            return
        # Compare with the original endpoints at the precision of the edit fields.
        if self.start.value() <= 0 and self.end.value() >= round(duration_ms / 1000, self.end.decimals()) - 1e-9:
            W.QMessageBox.warning(self, 'Обрезка клипа',
                                  'Вы ничего не изменили. Передвиньте левую или правую границу обрезки.')
            return
        if self.end.value() - self.start.value() < .3:
            return
        src = self.path
        out = src.with_name(src.stem + '_обрезан.mp4')
        i = 2
        while out.exists():
            out = src.with_name(src.stem + f'_обрезан{i}.mp4')
            i += 1
        a, b = self.start.value(), self.end.value()
        tmp = out.with_suffix('.mp4.part')
        self.owner.bus.event.emit('status', 'Обрезка…')

        def work():
            cmd = [
                self.owner.ffmpeg, '-y', '-hide_banner', '-loglevel', 'error', '-ss', f'{a:.3f}', '-to', f'{b:.3f}',
                '-i', str(src), '-c', 'copy', '-map', '0', '-f', 'mp4', str(tmp)
            ]
            try:
                r = core.subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=core.capture_flags(self.owner.cfg))
                if r.returncode != 0 or not tmp.exists():
                    raise RuntimeError((r.stderr or 'ffmpeg error').strip().splitlines()[-1])
                os.replace(tmp, out)
                self.owner.bus.event.emit('trim_done', str(out))
            except Exception as e:
                tmp.unlink(missing_ok=True)
                self.owner.bus.event.emit('error', str(e))

        threading.Thread(target=work, daemon=True).start()

    def closeEvent(self, e):
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._priming_first_frame = False
        self.audio.setMuted(False)
        self.exit_large_editor()
        self.player.stop()
        self.player.setSource(C.QUrl())
        self.hide()
        self.owner.show()
        e.accept()


_PICKER_ARROW_COLOR = '#b9aecb'


class MonitorPickerButton(W.QPushButton):
    """Combo-like button with a hand-drawn arrow matching DetailCombo exactly."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('monitorPickerButton')
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(C.Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        self.setFixedHeight(38)
        # Do not use QPushButton.setMenu(): its native menu-indicator is the source
        # of the mismatched arrow and text inset on Windows styles.
        self._menu = None

    def setPopupMenu(self, menu):
        self._menu = menu
        self.clicked.connect(self._show_menu)

    def _show_menu(self):
        if self._menu is not None:
            self._menu.popup(self.mapToGlobal(C.QPoint(0, self.height())))

    def paintEvent(self, event):
        # Фон, рамка и текст рисуются обычным стилем (как у остальных списков),
        # поверх добавляется только стрелка ровно там же, где у QComboBox.
        super().paintEvent(event)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        # QComboBox::drop-down: 30px справа внутри рамки 1px, стрелка 12x8 по центру.
        arrow_rect = C.QRectF(self.width() - 1 - 30 + (30 - 12) / 2, (self.height() - 8) / 2, 12, 8)
        path = G.QPainterPath()
        path.moveTo(arrow_rect.x() + 2, arrow_rect.y() + 2)
        path.lineTo(arrow_rect.x() + 6, arrow_rect.y() + 6)
        path.lineTo(arrow_rect.x() + 10, arrow_rect.y() + 2)
        color = G.QColor(_PICKER_ARROW_COLOR)
        if not self.isEnabled():
            color.setAlpha(110)
        pen = G.QPen(color, 1.7, C.Qt.PenStyle.SolidLine, C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(C.Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class MonitorPicker(W.QWidget):
    """Persistent multi-select monitor menu with aligned square checkboxes."""
    selectionChanged = C.Signal(str)

    def __init__(self, value="0", parent=None):
        super().__init__(parent)
        self._value = str(value or "0")
        self.button = MonitorPickerButton(self)
        self.setFixedHeight(38)
        self.menu = W.QMenu(self.button)
        self.menu.setObjectName('monitorPickerMenu')
        self.menu.setMinimumWidth(270)
        self.button.setPopupMenu(self.menu)
        row_layout = W.QHBoxLayout(self)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(0)
        row_layout.addWidget(self.button)
        self._actions = []
        self._boxes = {}
        self.rebuild()

    def rebuild(self):
        self.menu.clear()
        self._actions.clear()
        self._boxes.clear()
        available = core.get_monitors()
        selected = set(core.parse_monitor_selection(self._value))
        for name, idx in available:
            action = W.QWidgetAction(self.menu)
            row = W.QWidget()
            row.setObjectName('monitorPickerRow')
            row.setMinimumWidth(250)
            row.setMinimumHeight(40)
            row_layout = W.QHBoxLayout(row)
            row_layout.setContentsMargins(10, 3, 10, 3)
            row_layout.setSpacing(10)
            box = W.QCheckBox(f'{name}  ·  Экран {idx + 1}')
            box.setObjectName('monitorCheck')
            box.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
            box.setMinimumWidth(0)
            box.setChecked(idx in selected)
            box.setMinimumHeight(32)
            # Scoped object-name styling overrides the global pill switch only in this menu.
            box.toggled.connect(lambda checked, i=idx: self._toggle(i, checked))
            row_layout.addWidget(box, 1)
            action.setDefaultWidget(row)
            self.menu.addAction(action)
            self._actions.append(action)
            self._boxes[idx] = box
        self._update_text()

    def _toggle(self, idx, checked):
        selected = set(core.parse_monitor_selection(self._value))
        if checked:
            selected.add(idx)
        else:
            selected.discard(idx)
        if not selected:
            selected.add(idx)
            box = self._boxes.get(idx)
            if box is not None:
                with C.QSignalBlocker(box):
                    box.setChecked(True)
        self._value = ",".join(str(i) for i in sorted(selected))
        self._update_text()
        self.selectionChanged.emit(self._value)

    def _update_text(self):
        monitors = core.get_monitors()
        selected = set(core.parse_monitor_selection(self._value))
        names = [name for name, idx in monitors if idx in selected]
        count = len(names)
        if count == 1:
            caption = names[0]
        else:
            caption = f'{count} монитора выбрано'
        self.button.setText(caption)
        self.button.setMinimumWidth(0)
        self.button.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        self.button.setToolTip('Выбрано: ' + (', '.join(names) if names else 'нет'))
        self.button.setFixedHeight(38)

    def setValue(self, value):
        value = str(value or "0")
        if value == self._value:
            return
        self._value = value
        self.rebuild()

    def value(self):
        return self._value


class ReplayIndicator(W.QWidget):
    """Draggable topmost replay indicator with configurable corner, monitor, size and color."""
    positionChanged = C.Signal(int, int, str)

    def __init__(self, parent=None):
        super().__init__(parent, C.Qt.WindowType.Tool | C.Qt.WindowType.FramelessWindowHint |
                         C.Qt.WindowType.WindowStaysOnTopHint)
        self._enabled = True
        self._active = True
        self._size = 34
        self._color = 'white'
        self._corner = 'bottom_right'
        self._monitor = '0'
        self._custom_x = 900
        self._custom_y = 900
        self._drag_offset = None
        self._drag_screen = None
        self._locked = False
        self._last_target = None
        # Keep animation objects alive for the lifetime of the indicator.
        # DeleteWhenStopped left stale Python wrappers behind and caused
        # "Internal C++ object already deleted" on the next timer tick.
        self._size_anim = C.QVariantAnimation(self)
        self._size_anim.setDuration(180)
        self._size_anim.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        self._size_anim.valueChanged.connect(lambda value: self._apply_size(int(value)))
        self.setFixedSize(self._size, self._size)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(C.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle('ClipTool replay status')
        self.setCursor(C.Qt.CursorShape.OpenHandCursor)
        self._apply_window_flags()

    def _apply_window_flags(self):
        if os.name != 'nt':
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex = user32.GetWindowLongW(hwnd, -20)
            # Locked overlay becomes click-through; unlocked overlay can be dragged.
            if self._locked:
                ex |= 0x20  # WS_EX_TRANSPARENT
            else:
                ex &= ~0x20
            ex |= 0x80000 | 0x80 | 0x08000000  # LAYERED | TOOLWINDOW | NOACTIVATE
            user32.SetWindowLongW(hwnd, -20, ex)
        except Exception:
            pass

    def set_locked(self, locked):
        locked = bool(locked)
        if locked == self._locked:
            return
        self._locked = locked
        self._drag_offset = None
        self._drag_screen = None
        self.setCursor(C.Qt.CursorShape.ArrowCursor if locked else C.Qt.CursorShape.OpenHandCursor)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, locked)
        self._apply_window_flags()

    def set_size(self, size, animate=True):
        size = max(20, min(64, int(size)))
        if size == self._size and self.width() == size:
            return
        self._size = size
        try:
            if self._size_anim.state() == C.QAbstractAnimation.State.Running:
                self._size_anim.stop()
        except RuntimeError:
            # Defensive recovery for a wrapper invalidated by an older build.
            self._size_anim = C.QVariantAnimation(self)
            self._size_anim.setDuration(180)
            self._size_anim.setEasingCurve(C.QEasingCurve.Type.OutCubic)
            self._size_anim.valueChanged.connect(lambda value: self._apply_size(int(value)))
        if animate:
            self._size_anim.setStartValue(self.width())
            self._size_anim.setEndValue(size)
            self._size_anim.start()
        else:
            self._apply_size(size)
        self._last_target = None

    def _apply_size(self, size):
        center = self.geometry().center()
        self.setFixedSize(size, size)
        self.move(center.x() - size // 2, center.y() - size // 2)
        self.update()

    def _target_screen(self):
        screens = G.QGuiApplication.screens()
        try:
            idx = int(self._monitor)
        except (TypeError, ValueError):
            idx = 0
        if 0 <= idx < len(screens):
            return screens[idx]
        return G.QGuiApplication.primaryScreen()

    def _target_position(self, screen):
        area = screen.availableGeometry()
        margin = 20
        if self._corner == 'custom':
            x = area.left() + int(max(0, min(1000, self._custom_x)) / 1000 * max(0, area.width() - self.width()))
            y = area.top() + int(max(0, min(1000, self._custom_y)) / 1000 * max(0, area.height() - self.height()))
            return C.QPoint(x, y)
        positions = {
            'top_left': C.QPoint(area.left() + margin, area.top() + margin),
            'top_right': C.QPoint(area.right() - self.width() - margin, area.top() + margin),
            'bottom_left': C.QPoint(area.left() + margin, area.bottom() - self.height() - margin),
            'bottom_right': C.QPoint(area.right() - self.width() - margin, area.bottom() - self.height() - margin),
        }
        return positions.get(self._corner, positions['bottom_right'])

    def set_state(self, enabled, visible=True, cfg=None):
        enabled, visible = bool(enabled), bool(visible)
        cfg = cfg or {}
        self._active, self._enabled = enabled, visible
        self._corner = str(cfg.get('indicator_corner', 'bottom_right'))
        self._monitor = str(cfg.get('indicator_monitor', '0'))
        self._custom_x = int(cfg.get('indicator_custom_x', 900))
        self._custom_y = int(cfg.get('indicator_custom_y', 900))
        self._color = str(cfg.get('indicator_color', 'white'))
        self.set_locked(bool(cfg.get('indicator_locked', False)))
        self.set_size(cfg.get('indicator_size', 34), animate=True)
        if not visible:
            if self.isVisible():
                self.hide()
            return
        screen = self._target_screen()
        if screen:
            target = self._target_position(screen)
            if self._drag_offset is None and self.pos() != target:
                # Corner/monitor/custom-position changes are intentional teleports,
                # not animated travel across the desktop.
                # Position changes are instant teleports; never animate travel.
                self.move(target)
                self._last_target = target
        if not self.isVisible():
            self.show()
            self.raise_()
            self._apply_window_flags()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_screen = self._target_screen()
            self.setCursor(C.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if self._drag_offset is not None and event.buttons() & C.Qt.MouseButton.LeftButton:
            screen = G.QGuiApplication.screenAt(event.globalPosition().toPoint()) or self._drag_screen or self._target_screen()
            area = screen.availableGeometry()
            pos = event.globalPosition().toPoint() - self._drag_offset
            x = max(area.left(), min(pos.x(), area.right() - self.width() + 1))
            y = max(area.top(), min(pos.y(), area.bottom() - self.height() + 1))
            self.move(x, y)
            self._drag_screen = screen
            self._last_target = C.QPoint(x, y)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if event.button() == C.Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(C.Qt.CursorShape.OpenHandCursor)
            screen = self._drag_screen or self._target_screen()
            area = screen.availableGeometry()
            max_x = max(1, area.width() - self.width())
            max_y = max(1, area.height() - self.height())
            nx = int(round((self.x() - area.left()) * 1000 / max_x))
            ny = int(round((self.y() - area.top()) * 1000 / max_y))
            screens = G.QGuiApplication.screens()
            if screen in screens:
                self._monitor = str(screens.index(screen))
            self._corner = 'custom'
            self.positionChanged.emit(max(0, min(1000, nx)), max(0, min(1000, ny)), self._monitor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        s = self.width()
        margin = max(2, int(s * .08))
        outer = C.QRectF(margin, margin, s - 2 * margin, s - 2 * margin)
        # Contrast treatment is inverted as a complete pair:
        # white mark = white fill + dark outline; black mark = black fill + white outline.
        is_white = self._color != 'black'
        outer_edge = G.QColor('#17131f' if is_white else '#ffffff')
        inner_edge = G.QColor('#17131f' if is_white else '#ffffff')
        halo = G.QColor('#ffffff' if is_white else '#17131f')
        p.setPen(G.QPen(halo, max(2.2, s * .075)))
        p.setBrush(G.QColor('#17131f' if is_white else '#ffffff'))
        p.drawEllipse(outer)
        inset = max(5, int(s * .25))
        inner = C.QRectF(inset, inset, s - 2 * inset, s - 2 * inset)
        base = G.QColor('#ffffff' if is_white else '#000000')
        if self._active:
            p.setPen(G.QPen(inner_edge, max(1.4, s * .045)))
            p.setBrush(base)
            p.drawEllipse(inner)
        else:
            p.setPen(G.QPen(base, max(2, s * .08)))
            p.setBrush(C.Qt.BrushStyle.NoBrush)
            p.drawEllipse(inner.adjusted(1, 1, -1, -1))
            p.drawLine(int(s*.28), int(s*.72), int(s*.72), int(s*.28))



class HotkeyField(W.QGroupBox):
    def __init__(self, owner, key, title):
        super().__init__(title)
        self.owner, self.key, self.vk = owner, key, None
        layout = W.QVBoxLayout(self)
        row = W.QHBoxLayout()
        self.mods = {}
        for mod in ('ctrl', 'alt', 'shift'):
            check = W.QCheckBox(mod.capitalize())
            check.setProperty('compactIndicator', True)
            self.mods[mod] = check
            row.addWidget(check)
            check.toggled.connect(lambda _: self.owner.commit_hotkey(self))
        self.button = W.QPushButton()
        self.button.clicked.connect(lambda: owner.begin_capture(self))
        row.addWidget(self.button, 1)
        clear = W.QPushButton('×')
        clear.setFixedWidth(36)
        clear.setEnabled(key != 'hotkey')
        clear.clicked.connect(self.clear)
        row.addWidget(clear)
        layout.addLayout(row)
        self.indicator = W.QLabel('')
        self.indicator.setProperty('themeRole', 'muted')
        layout.addWidget(self.indicator)
        self.load(owner.cfg.get(key, ''))

    def load(self, text):
        try:
            mods, self.vk = hotkeys.split_hotkey(text)
        except ValueError:
            mods, self.vk = [], None
        for mod, check in self.mods.items():
            with C.QSignalBlocker(check):
                check.setChecked(mod in mods)
        self.button.setText(hotkeys.vk_name(self.vk) if self.vk else 'Нажми, чтобы выбрать')

    def value(self):
        if self.vk is None:
            return ''
        return hotkeys.make_hotkey([k for k, w in self.mods.items() if w.isChecked()], self.vk)

    def clear(self):
        if self.owner.capturing is not None:
            self.owner.finish_capture(None)
        self.load('')
        self.owner.commit_hotkey(self)


def make_icon_image(state="on", vibe="dark"):
    """Create a tray status icon with a palette matching the active UI theme."""
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    light = vibe == "light"
    outer = (250, 248, 255, 255) if light else (30, 26, 43, 255)
    outline = (219, 212, 236, 255) if light else (69, 58, 91, 255)
    muted = (177, 166, 198, 255) if light else (96, 90, 116, 255)
    slash_edge = (255, 255, 255, 255) if light else (30, 26, 43, 255)
    slash = (109, 94, 145, 255) if light else (240, 236, 250, 255)
    violet = (130, 85, 231, 255)
    warning = (214, 151, 24, 255) if light else (240, 180, 41, 255)
    red = (220, 55, 65, 255) if light else (239, 68, 68, 255)

    draw.ellipse((2, 2, 62, 62), fill=outer, outline=outline, width=2)
    if state == "saved":
        draw.ellipse((12, 12, 52, 52), fill=violet)
    elif state == "on":
        draw.ellipse((16, 16, 48, 48), fill=violet)
    elif state == "off":
        draw.ellipse((16, 16, 48, 48), fill=muted)
        draw.line((9, 55, 55, 9), fill=slash_edge, width=12)
        draw.line((9, 55, 55, 9), fill=slash, width=6)
    elif state == "rec":
        draw.ellipse((14, 14, 50, 50), fill=red)
    elif state == "paused":
        draw.rectangle((18, 16, 28, 48), fill=warning)
        draw.rectangle((36, 16, 46, 48), fill=warning)
    elif state == "saving":
        draw.ellipse((16, 16, 48, 48), fill=warning)
    return image


def tray_icons(vibe="dark"):
    import io
    result = {}
    for state in ('on', 'off', 'saved', 'rec', 'paused', 'saving'):
        data = io.BytesIO()
        make_icon_image(state, vibe=vibe).save(data, format='PNG')
        pixmap = G.QPixmap()
        pixmap.loadFromData(data.getvalue(), 'PNG')
        result[state] = G.QIcon(pixmap)
    return result


def popup_screens(cfg):
    """Экраны Qt, на которых показывать окошки: по настройке popup_monitor.

    Значения те же, что у core.monitor_options(): индекс монитора ("0", "1"...) или "both".
    Реальные мониторы Windows сопоставляются с экранами Qt по размеру и положению."""
    screens = G.QGuiApplication.screens()
    fallback = G.QGuiApplication.screenAt(G.QCursor.pos()) or G.QGuiApplication.primaryScreen()
    if not screens:
        return [fallback]
    mode = str(cfg.get('popup_monitor', 'both'))
    try:
        rects = core.monitor_rects()
    except Exception:
        rects = {}
    mapping, free = {}, list(screens)
    for idx, (x, y, w, h) in sorted(rects.items()):
        if not free:
            break
        def miss(s):
            g, d = s.geometry(), s.devicePixelRatio()
            size = abs(g.width() * d - w) + abs(g.height() * d - h)
            pos = abs(g.x() * d - x) + abs(g.y() * d - y)
            return (size > 3, pos)
        best = min(free, key=miss)
        mapping[idx] = best
        free.remove(best)
    if mode == 'both':
        return list(mapping.values()) + free if mapping else list(screens)
    try:
        return [mapping.get(int(mode)) or fallback]
    except ValueError:
        return [fallback]


class ClipToast(W.QWidget):
    def __init__(self, mirror=False):
        super().__init__(None, C.Qt.WindowType.Tool | C.Qt.WindowType.FramelessWindowHint | C.Qt.WindowType.WindowStaysOnTopHint | C.Qt.WindowType.WindowDoesNotAcceptFocus | C.Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(C.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # Прозрачный фон окна + рисование фона стилем = скруглённые углы
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._bg, self._border = '#211c2e', '#514765'
        self._mirrors = []       # копии окошка для остальных мониторов
        self.cfg_source = None   # функция, возвращающая текущие настройки
        self.setObjectName('clipToast')
        layout = W.QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 18, 12)
        layout.setSpacing(10)
        self.bar = W.QFrame(); self.bar.setFixedWidth(4)
        layout.addWidget(self.bar)
        self.message = W.QLabel(); self.message.setWordWrap(True)
        self.message.setFixedWidth(300)
        self.message.setStyleSheet('background:transparent;border:0;padding:4px 2px;font-size:14px;font-weight:600;')
        layout.addWidget(self.message)
        self.timer = C.QTimer(self); self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def set_colors(self, bg, border):
        self._bg, self._border = bg, border
        for m in self._mirrors:
            m.set_colors(bg, border)
        self.update()

    def hide(self):
        for m in self._mirrors:
            m.hide()
        super().hide()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(G.QPen(G.QColor(self._border), 1))
        painter.setBrush(G.QColor(self._bg))
        painter.drawRoundedRect(C.QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 14, 14)

    def display(self, text, error=False, ms=2500):
        cfg = self.cfg_source() if self.cfg_source else {}
        screens = popup_screens(cfg)
        self._present(text, error, ms, screens[0])
        extra = screens[1:]
        while len(self._mirrors) < len(extra):
            m = ClipToast(mirror=True)
            m.set_colors(self._bg, self._border)
            self._mirrors.append(m)
        for i, m in enumerate(self._mirrors):
            if i < len(extra):
                m._present(text, error, ms, extra[i])
            else:
                m.hide()

    def _present(self, text, error, ms, screen):
        self.timer.stop()
        self.bar.setStyleSheet('background:' + ('#f87171' if error else '#8b5cf6') + ';border:0;border-radius:2px;')
        self.message.setText(text)
        self.adjustSize()
        area = screen.availableGeometry()
        self.move(area.right() - self.width() - 19, area.top() + 20)
        if self.isVisible():
            self.update()
            self.raise_()
        else:
            # Окно сначала невидимо и успевает перерисоваться: иначе на мгновение
            # мелькает старый текст прошлого уведомления.
            self.setWindowOpacity(0.0)
            self.show(); self.raise_()
            self.repaint()
            C.QTimer.singleShot(40, lambda: self.setWindowOpacity(1.0))
        self.timer.start(ms)


class RoundedPopup(W.QWidget):
    """Всплывающая панель трея с настоящими скруглёнными углами."""
    def __init__(self, theme='dark'):
        super().__init__(None, C.Qt.WindowType.Popup | C.Qt.WindowType.FramelessWindowHint)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(C.Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(C.Qt.WidgetAttribute.WA_StyledBackground, False)
        self.set_theme(theme)

    def set_theme(self, theme):
        if theme == 'light':
            self._bg, self._border = '#f5f2fa', '#ded8e9'
        else:
            self._bg, self._border = '#15121e', '#514465'
        self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(G.QPen(G.QColor(self._border), 1))
        painter.setBrush(G.QColor(self._bg))
        painter.drawRoundedRect(C.QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)


def fade_in_widget(widget, duration=180):
    effect = W.QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    anim = C.QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
    def cleanup():
        widget.setGraphicsEffect(None)
    anim.finished.connect(cleanup)
    anim.start(C.QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def apply_windows_titlebar_theme(widget, theme):
    """Set native Windows caption colors explicitly (Windows 11) and DWM dark mode."""
    if os.name != 'nt':
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32

        def set_attr(attr, value):
            value = ctypes.c_uint(value)
            return dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0

        light = theme == 'light'
        # DWMWA_USE_IMMERSIVE_DARK_MODE. Use BOOL-sized value, not COLORREF.
        dark_value = ctypes.c_int(0 if light else 1)
        for attribute in (20, 19):
            result = dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(dark_value), ctypes.sizeof(dark_value))
            if result == 0:
                break

        # Windows 11 DWM caption attributes: COLORREF is 0x00BBGGRR.
        def colorref(hex_color):
            value = hex_color.lstrip('#')
            r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
            return r | (g << 8) | (b << 16)

        if light:
            caption = colorref('#f5f2fa')
            caption_text = colorref('#292337')
            border = colorref('#ded8e9')
        else:
            caption = colorref('#15121e')
            caption_text = colorref('#ece8f5')
            border = colorref('#514465')
        # DWMWA_CAPTION_COLOR=35, TEXT_COLOR=36, BORDER_COLOR=34.
        set_attr(35, caption)
        set_attr(36, caption_text)
        set_attr(34, border)
        # Force non-client frame recalculation after changing caption colors.
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                            0x0001 | 0x0002 | 0x0004 | 0x0020)
        # WM_THEMECHANGED nudges Windows builds that cache caption theme at creation.
        user32.SendMessageW(hwnd, 0x031A, 0, 0)
    except Exception:
        pass


class Main(W.QWidget):
    def __init__(self, cfg, ffmpeg):
        super().__init__()
        self.setObjectName('main')
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.bus = Bus()
        self.bus.event.connect(self.handle_event)
        self.engine = Engine(cfg, ffmpeg)
        self.recorder = rec.FullRecorder(cfg, ffmpeg, None, on_state=lambda s, i=None: self.bus.event.emit('record', (s, i or {})))
        self.player = sound_player.SoundPlayer(ffmpeg, core.DATA, Path(getattr(sys, '_MEIPASS', core.BASE)) / 'applepay.mp3', log=self.sound_log)
        self.clip_toast = ClipToast()
        self.record_toast = ClipToast()
        self.clip_toast.cfg_source = self.record_toast.cfg_source = lambda: self.cfg
        self._tray_icons_dark = tray_icons('dark')
        self._tray_icons_light = tray_icons('light')
        self._tray_icons = self._tray_icons_dark
        self._tray_key = None
        self._tray_title = None
        self.replay_indicator = ReplayIndicator()
        self.replay_indicator.positionChanged.connect(self._save_indicator_position)
        self._clip_busy = False
        self._clip_flash_until = 0.0
        self._last_record_state = rec.IDLE
        self.hk = {}
        self.hotkey_fields = {}
        self.capturing = None
        self.hotkey_timer = C.QTimer(self)
        self.hotkey_timer.setInterval(30)
        self.hotkey_timer.timeout.connect(self.poll_capture)
        self.fields = {}
        self.record_buttons = {}
        self.pending = False
        self.library = None
        self.quitting = False
        self.quick_widgets = {}
        self._effective_theme = None
        self._pending_restart_keys = set()
        self._restart_running = False
        self._restart_timer = C.QTimer(self)
        self._restart_timer.setSingleShot(True)
        self._restart_timer.timeout.connect(self._begin_engine_restart)
        self.setWindowTitle(f'ClipTool {updater.APP_VERSION}')
        self.resize(900, 780)
        self.setMinimumSize(760, 520)

        root = W.QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(0)

        # Left navigation rail
        sidebar = W.QFrame()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(196)
        side = W.QVBoxLayout(sidebar)
        side.setContentsMargins(12, 14, 12, 14)
        side.setSpacing(8)
        brand = W.QLabel('ClipTool')
        brand.setProperty('themeRole', 'brand')
        side.addWidget(brand)
        version_tag = W.QLabel(updater.APP_VERSION)
        version_tag.setProperty('themeRole', 'muted')
        side.addWidget(version_tag)
        side.addSpacing(18)
        self.nav_buttons = []
        self.nav_stack = W.QStackedWidget()
        root.addWidget(sidebar)

        content = W.QWidget()
        content.setObjectName('mainContent')
        content_layout = W.QVBoxLayout(content)
        content_layout.setContentsMargins(22, 16, 16, 14)
        content_layout.setSpacing(12)
        root.addWidget(content, 1)

        header = W.QHBoxLayout()
        header_col = W.QVBoxLayout()
        page_title = W.QLabel('Настройки')
        page_title.setObjectName('pageTitle')
        page_title.setStyleSheet('font-size:24px;font-weight:700;')
        subtitle = W.QLabel('Настройте запись, звук и поведение ClipTool')
        subtitle.setProperty('themeRole', 'muted')
        header_col.addWidget(page_title)
        header_col.addWidget(subtitle)
        header.addLayout(header_col)
        header.addStretch()
        lib_btn = W.QPushButton('Библиотека')
        lib_btn.setProperty('accent', True)
        lib_btn.clicked.connect(self.open_library)
        header.addWidget(lib_btn, 0, C.Qt.AlignmentFlag.AlignVCenter)
        content_layout.addLayout(header)

        replay_card = W.QFrame()
        replay_card.setObjectName('replayCard')
        replay_row = W.QHBoxLayout(replay_card)
        replay_row.setContentsMargins(14, 8, 14, 8)
        self.replay = W.QCheckBox('Мгновенный повтор')
        self.replay.setChecked(cfg.get('replay_enabled', True))
        self.replay.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        replay_row.addWidget(self.replay)
        replay_row.addStretch()
        content_layout.addWidget(replay_card)

        names = ['Повтор', 'Запись', 'Звук', 'Хоткеи', 'Общее']
        self.nav_stack = W.QStackedWidget()
        for index, name in enumerate(names):
            nav = W.QPushButton(name)
            nav.setObjectName('navButton')
            nav.setCheckable(True)
            nav.setProperty('navActive', index == 0)
            nav.clicked.connect(lambda checked=False, i=index: self.select_page(i))
            side.addWidget(nav)
            self.nav_buttons.append(nav)

            page = W.QWidget()
            page_layout = W.QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            page_layout.setSpacing(12)
            inner = W.QWidget()
            inner_layout = W.QVBoxLayout(inner)
            inner_layout.setContentsMargins(0, 0, 0, 0)
            inner_layout.setSpacing(12)
            if index in (0, 1):
                self.video_form(inner_layout, index == 1)
            elif index == 2:
                self.audio_form(inner_layout)
            elif index == 3:
                hint = W.QLabel('Выберите сочетание Ctrl / Alt / Shift и нажмите кнопку клавиши. Esc — отмена.')
                hint.setWordWrap(True)
                hint.setProperty('themeRole', 'muted')
                inner_layout.addWidget(hint)
                for key, label in HOTKEY_TITLES.items():
                    field = HotkeyField(self, key, label)
                    self.hotkey_fields[key] = field
                    inner_layout.addWidget(field)
            else:
                self.general_form(inner_layout)
            inner_layout.addStretch()
            scroll = W.QScrollArea()
            scroll.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidgetResizable(True)
            scroll.viewport().setAutoFillBackground(False)
            scroll.setViewportMargins(0, 0, 0, 0)
            scroll.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setWidget(inner)
            page_layout.addWidget(scroll)
            self.nav_stack.addWidget(page)

        side.addStretch()
        side_footer = W.QLabel('ClipTool  •  ' + updater.APP_VERSION)
        side_footer.setProperty('themeRole', 'muted')
        side.addWidget(side_footer)
        content_layout.addWidget(self.nav_stack, 1)
        self.select_page(0)

        self.status = W.QLabel('Запуск…', self)
        self.status.setWordWrap(True)
        # Status remains internal for diagnostics/toasts; the old bottom status line is intentionally not shown.
        self.status.hide()

        self.tray = W.QSystemTrayIcon(self._tray_icons['off'], self)
        self.tray.activated.connect(self.tray_action)
        self.tray.show()
        self.panel = None

        self._update_preset_combo('')
        self._update_preset_combo('rec_')
        self.engine.start(video=cfg.get('replay_enabled', True), audio=cfg.get('replay_enabled', True))
        failed = self.register()
        if failed:
            self.tray.showMessage('ClipTool', 'Не удалось назначить: ' + ', '.join(HOTKEY_TITLES[k] for k in failed))
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.theme_timer = C.QTimer(self)
        self.theme_timer.timeout.connect(self.poll_system_theme)
        self.theme_timer.start(2000)
        self._page_anim = None
        self._panel_anim = None
        self.tick()

    def showEvent(self, event):
        super().showEvent(event)
        effective = resolve_theme(self.cfg.get('ui_theme', 'dark'), W.QApplication.instance())
        C.QTimer.singleShot(0, lambda theme=effective: apply_windows_titlebar_theme(self, theme))
        C.QTimer.singleShot(180, lambda theme=effective: apply_windows_titlebar_theme(self, theme))

    def select_page(self, index):
        if not hasattr(self, 'nav_stack'):
            return
        self.nav_stack.setCurrentIndex(index)
        current = self.nav_stack.currentWidget()
        if current is not None:
            self._page_anim = fade_in_widget(current, 170)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
            button.setProperty('navActive', i == index)
            button.style().unpolish(button)
            button.style().polish(button)
    def _form_label(self, text, width=148):
        label = W.QLabel(str(text))
        label.setFixedWidth(width)
        label.setMinimumWidth(width)
        label.setMaximumWidth(width)
        label.setSizePolicy(W.QSizePolicy.Policy.Fixed, W.QSizePolicy.Policy.Preferred)
        label.setAlignment(C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter)
        return label

    def _add_form_row(self, form, text, field, width=148):
        form.addRow(self._form_label(text, width), field)

    def group(self, layout, title):
        box = W.QGroupBox(title)
        f = AlignedFormLayout(box, label_width=148)
        f.setHorizontalSpacing(14)
        f.setVerticalSpacing(14)
        f.setContentsMargins(16, 18, 16, 16)
        layout.addWidget(box)
        return f

    def choice(self, form, label, key, items):
        c = DetailCombo()
        c.setMinimumWidth(0)
        c.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        for text, val in items:
            c.addItem(str(text), val)
        ix = c.findData(self.cfg.get(key))
        c.setCurrentIndex(max(0, ix))
        c.currentIndexChanged.connect(lambda _: self.change({key: c.currentData()}))
        self._add_form_row(form, label, c, 148)
        self.fields[key] = c
        return c

    def popup_choice(self, form):
        """Выбор монитора для окошек. Одна настройка на двух вкладках (Повтор и Запись):
        пока меняешь одну, вторая подстраивается."""
        c = self.choice(form, 'Где показывать окошки', 'popup_monitor', core.monitor_options())
        combos = self.__dict__.setdefault('_popup_combos', [])
        combos.append(c)

        def changed(_):
            for other in combos:
                if other is not c:
                    guard = C.QSignalBlocker(other)
                    ix = other.findData(c.currentData())
                    if ix >= 0:
                        other.setCurrentIndex(ix)
            self.clip_toast.display('Окошки будут появляться здесь', ms=2000)
        c.currentIndexChanged.connect(changed)
        return c

    def number(self, form, label, key, lo, hi, step=1):
        if key.removeprefix('rec_') in VIDEO_OPTIONS:
            c = NumberChoice(key, self.cfg.get(key, lo), lo, hi)
            c.setMinimumWidth(0)
            c.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
            c.committed.connect(lambda x: self.change({key: x}))
        else:
            c = W.QSpinBox()
            c.setRange(lo, hi)
            c.setSingleStep(step)
            c.setValue(int(self.cfg.get(key, lo)))
            c.setKeyboardTracking(False)
            c.valueChanged.connect(lambda x: self.change({key: x}))
        self._add_form_row(form, label, c, 148)
        self.fields[key] = c
        return c

    def _check_row(self, form, title, key, tooltip=None):
        row_widget = W.QWidget()
        row_widget.setObjectName('settingCheckRow')
        row = W.QHBoxLayout(row_widget)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(7)
        text = W.QLabel(title)
        row.addWidget(text)
        if tooltip:
            row.addWidget(InfoButton(tooltip, row_widget))
        row.addStretch(1)
        check = W.QCheckBox()
        check.setObjectName('settingSwitch')
        check.setChecked(bool(self.cfg.get(key)))
        check.setSizePolicy(W.QSizePolicy.Policy.Fixed, W.QSizePolicy.Policy.Fixed)
        check.toggled.connect(lambda value: self.change({key: value}))
        row.addWidget(check, 0, C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
        form.addRow(row_widget)
        self.fields[key] = check
        return check

    def check(self, form, label, key):
        return self._check_row(form, label, key)

    def check_with_info(self, form, title, key, tooltip):
        return self._check_row(form, title, key, tooltip)

    def slider_row(self, layout, label, key, lo, hi):
        box = W.QWidget()
        row = W.QVBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        top = W.QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        lab = W.QLabel(label)
        val = W.QLabel(f'{self.cfg.get(key, lo)}%')
        val.setProperty('themeRole', 'value')
        top.addWidget(lab)
        top.addStretch()
        top.addWidget(val)
        row.addLayout(top)
        slider = W.QSlider(C.Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(int(self.cfg.get(key, lo)))
        slider.valueChanged.connect(lambda n, v=val: v.setText(f'{n}%'))
        slider.sliderReleased.connect(lambda s=slider, k=key: self.change({k: s.value()}))
        row.addWidget(slider)
        layout.addWidget(box)
        self.fields[key] = slider
        return slider

    def video_form(self, layout, record):
        p = 'rec_' if record else ''
        presets = REC_PRESETS if record else PRESETS
        form = self.group(layout, 'Качество видео')
        profile = DetailCombo()
        profile.addItem('Свои настройки')
        profile.addItems(list(presets))
        self._add_form_row(form, 'Профиль', profile, 148)
        self.fields[p + 'preset_combo'] = profile

        def apply_preset(name):
            if name in presets:
                h, fps, kb = presets[name]
                self.change({p + 'height': h, p + 'fps': fps, p + 'bitrate_kbps': kb})

        profile.currentTextChanged.connect(apply_preset)
        self.number(form, 'Разрешение (p)', p + 'height', 240, 2160, 2)
        self.number(form, 'Кадров в секунду', p + 'fps', 10, 120 if record else 180)
        self.number(form, 'Битрейт (кбит/с)', p + 'bitrate_kbps', 500, 80000 if record else 50000, 500)

        capture = self.group(layout, 'Захват')
        monitor_picker = MonitorPicker(self.cfg.get(p + 'monitor_mode') or self.cfg.get('monitor_mode', '0'))
        monitor_picker.selectionChanged.connect(lambda value, k=p + 'monitor_mode': self.change({k: value}))
        self._add_form_row(capture, 'Мониторы', monitor_picker, 148)
        self.fields[p + 'monitor_mode'] = monitor_picker
        self.popup_choice(capture)
        if not record:
            self.number(capture, 'Длина клипа (сек)', 'clip_seconds', 5, 1800, 5)
        else:
            row = W.QHBoxLayout()
            row.setContentsMargins(0, 4, 0, 0)
            row.setSpacing(10)
            layout.addLayout(row)
            self.record_buttons = {
                'start': W.QPushButton('Начать'),
                'pause': W.QPushButton('Пауза'),
                'stop': W.QPushButton('Стоп'),
            }
            for key, button in self.record_buttons.items():
                button.setMinimumWidth(0)
                button.setMinimumHeight(40)
                button.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
                button.setProperty('recordAction', key)
                row.addWidget(button, 1)
            self.record_buttons['start'].setToolTip('Начать запись экрана')
            self.record_buttons['pause'].setToolTip('Приостановить или продолжить запись')
            self.record_buttons['stop'].setToolTip('Остановить и сохранить запись')
            self.record_buttons['start'].clicked.connect(self.record_start)
            self.record_buttons['pause'].clicked.connect(self.record_pause)
            self.record_buttons['stop'].clicked.connect(self.record_stop)
            self.update_record_buttons()

    def audio_form(self, layout):
        dev = self.group(layout, 'Устройства')
        try:
            mics, speakers = list_devices()
        except Exception:
            mics, speakers = [], []
        for key, label, items in [('mic_device', 'Микрофон', mics), ('speaker_device', 'Динамики', speakers)]:
            current = self.cfg.get(key, '')
            items = list(dict.fromkeys(items + ([current] if current else [])))
            self.choice(dev, label, key, [('Системное по умолчанию', '')] + [(x, x) for x in items])

        vol_box = W.QGroupBox('Громкость')
        vol_layout = W.QVBoxLayout(vol_box)
        vol_layout.setSpacing(10)
        self.slider_row(vol_layout, 'Громкость микрофона', 'mic_volume', 0, 200)
        self.slider_row(vol_layout, 'Громкость игры и системы', 'system_volume', 0, 200)
        self.slider_row(vol_layout, 'Громкость сигнала', 'save_sound_volume', 0, 100)
        layout.addWidget(vol_box)

        sync = self.group(layout, 'Синхронизация')
        offset = W.QSpinBox()
        offset.setRange(-2000, 2000)
        offset.setSingleStep(10)
        offset.setValue(int(self.cfg.get('audio_offset_ms', 0)))
        offset.setKeyboardTracking(False)
        offset.valueChanged.connect(lambda n: self.change({'audio_offset_ms': n}))
        self.fields['audio_offset_ms'] = offset
        offset_label_widget = W.QWidget()
        offset_label = W.QHBoxLayout(offset_label_widget)
        offset_label.setContentsMargins(0, 0, 0, 0)
        offset_label.setSpacing(7)
        offset_label.addWidget(W.QLabel('Сдвиг звука, мс'))
        info = InfoButton(
            '0 — без сдвига. Положительное значение — звук раньше, отрицательное — позже. '
            'Меняйте только при рассинхронизации видео и звука.', offset_label_widget)
        offset_label.addWidget(info)
        offset_label.addStretch()
        sync.addRow(offset_label_widget, offset)
        extra = self.group(layout, 'Уведомления')
        self.choice(extra, 'При сохранении', 'save_notify', [('Окошко и звук', 'both'), ('Окошко', 'popup'), ('Звук', 'sound'), ('Ничего', 'none')])
        self.check(extra, 'Не записывать сигнал в клипы', 'save_sound_mute_in_clips')
        row = W.QHBoxLayout()
        row.setSpacing(8)
        extra.addRow(row)
        for text, fn, accent in [('Выбрать звук', self.choose_sound, False), ('Стандартный', self.reset_sound, False), ('Проверить', self.test_sound, True)]:
            b = W.QPushButton(text)
            if accent:
                b.setProperty('accent', True)
            b.clicked.connect(fn)
            row.addWidget(b)

    def general_form(self, layout):
        appearance = self.group(layout, 'Интерфейс')
        theme_row = W.QHBoxLayout()
        theme_row.setSpacing(8)
        self.theme_buttons = {}
        for key, label in [('light', 'Светлая'), ('dark', 'Тёмная'), ('system', 'Системная')]:
            button = W.QPushButton(label)
            button.setCheckable(True)
            button.setProperty('themeChoice', True)
            button.clicked.connect(lambda checked=False, value=key: self.set_theme(value))
            theme_row.addWidget(button, 1)
            self.theme_buttons[key] = button
        self._add_form_row(appearance, 'Тема оформления', theme_row, 148)

        f = self.group(layout, 'Папки')
        for key, label in [('save_dir', 'Клипы'), ('rec_dir', 'Записи')]:
            row = W.QHBoxLayout()
            row.setSpacing(8)
            row.setContentsMargins(0, 0, 0, 0)
            e = W.QLineEdit(self.cfg.get(key, ''))
            e.editingFinished.connect(lambda k=key, w=e: self.change({k: w.text().strip()}))
            self.fields[key] = e
            row.addWidget(e, 1)
            b = W.QPushButton('Выбрать')
            b.clicked.connect(lambda _, k=key, w=e: self.folder(k, w))
            row.addWidget(b)
            b = W.QPushButton('Открыть')
            b.clicked.connect(lambda _, k=key: self.open_folder(k))
            row.addWidget(b)
            self._add_form_row(f, label, row, 148)
        f = self.group(layout, 'Поведение')
        self.check_with_info(f, 'Клипы встык', 'continue_from_last_clip',
                             'Следующий сохранённый клип начинается с конца предыдущего. Повторяющийся участок между клипами не дублируется.')
        self.check(f, 'Показывать курсор', 'draw_mouse')
        self.check_with_info(f, 'Низкий приоритет FFmpeg', 'ffmpeg_low_priority',
                             'Снижает приоритет FFmpeg, чтобы он меньше мешал игре. Обработка и сохранение видео могут занимать больше времени.')
        self.check(f, 'Автопроверка обновлений', 'auto_update_check')
        self.check(f, 'Показывать индикатор мгновенного повтора', 'show_replay_indicator')
        indicator_lock = self.check(f, 'Закрепить индикатор', 'indicator_locked')
        indicator_lock.setToolTip('Закреплённый индикатор нельзя перетаскивать. Настройки его положения, монитора, цвета и размера временно блокируются.')
        indicator_lock.toggled.connect(self._set_indicator_settings_enabled)

        indicator_box = W.QGroupBox('Индикатор на экране')
        indicator_box.setObjectName('indicatorSettingsBox')
        self.indicator_settings_box = indicator_box
        indicator_form = AlignedFormLayout(indicator_box, label_width=148)
        corners = [('Слева сверху', 'top_left'), ('Справа сверху', 'top_right'),
                   ('Слева снизу', 'bottom_left'), ('Справа снизу', 'bottom_right')]
        corner_choice = self.choice(indicator_form, 'Положение', 'indicator_corner', corners + [('Пользовательское', 'custom')])
        monitors = [(f'{name} · Экран {idx + 1}', str(idx)) for name, idx in core.get_monitors()]
        monitor_choice = self.choice(indicator_form, 'Монитор', 'indicator_monitor', monitors)
        color_choice = self.choice(indicator_form, 'Цвет', 'indicator_color', [('Белый', 'white'), ('Чёрный', 'black')])
        size_row = W.QWidget()
        size_layout = W.QHBoxLayout(size_row)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.setSpacing(10)
        size_slider = W.QSlider(C.Qt.Orientation.Horizontal)
        size_slider.setRange(20, 64)
        size_slider.setValue(int(self.cfg.get('indicator_size', 34)))
        size_value = W.QLabel(f'{size_slider.value()} px')
        size_value.setMinimumWidth(42)
        size_slider.valueChanged.connect(lambda n: self._preview_indicator_size(n, size_value))
        size_slider.sliderReleased.connect(self.persist)
        size_layout.addWidget(size_slider, 1)
        size_layout.addWidget(size_value)
        self._add_form_row(indicator_form, 'Размер', size_row, 148)
        self.fields['indicator_size'] = size_slider
        self.indicator_setting_widgets = [corner_choice, monitor_choice, color_choice, size_row]
        layout.addWidget(indicator_box)
        self._set_indicator_settings_enabled(as_bool(self.cfg.get('indicator_locked', False)))

        auto_row_widget = W.QWidget()
        auto_row = W.QHBoxLayout(auto_row_widget)
        auto_row.setContentsMargins(0, 2, 0, 2)
        auto_row.addWidget(W.QLabel('Запускать вместе с Windows'))
        auto_row.addStretch(1)
        auto = W.QCheckBox()
        auto.setObjectName('settingSwitch')
        auto.setChecked(autostart_enabled())
        auto.toggled.connect(self.toggle_autostart)
        auto_row.addWidget(auto, 0, C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
        f.addRow(auto_row_widget)
        self.fields['autostart'] = auto
        version = W.QLabel(f'Версия программы: {updater.APP_VERSION}')
        version.setProperty('themeRole', 'muted')
        f.addRow(version)
        update_row = W.QHBoxLayout()
        b = W.QPushButton('Проверить обновления')
        self.update_button = b
        b.clicked.connect(lambda: self.update_check())
        update_row.addWidget(b)
        self.update_result = W.QLabel('')
        self.update_result.setMinimumWidth(190)
        self.update_result.setWordWrap(True)
        self.update_result.setStyleSheet('color:#9bdfb0; font-size:12px; padding:4px 8px;')
        update_row.addWidget(self.update_result, 1)
        f.addRow(update_row)

    def toggle_autostart(self, enabled):
        try:
            set_autostart(enabled)
        except OSError as e:
            self.status.setText(f'Автозапуск: {e}')
            box = self.fields['autostart']
            guard = C.QSignalBlocker(box)
            box.setChecked(autostart_enabled())
            del guard
            return
        self.cfg['autostart'] = bool(enabled)
        self.persist()

    def set_theme(self, theme):
        if theme not in ('light', 'dark', 'system'):
            theme = 'dark'
        self.cfg['ui_theme'] = theme
        self.persist()
        self.apply_theme()

    def apply_theme(self):
        app = W.QApplication.instance()
        effective = resolve_theme(self.cfg.get('ui_theme', 'dark'), app)
        if effective != self._effective_theme:
            app.setStyleSheet(style_sheet(effective))
            self._effective_theme = effective
        palette = app.palette()
        if effective == 'light':
            palette.setColor(G.QPalette.ColorRole.Window, G.QColor('#f5f2fa'))
            palette.setColor(G.QPalette.ColorRole.Base, G.QColor('#ffffff'))
            palette.setColor(G.QPalette.ColorRole.AlternateBase, G.QColor('#f0edf6'))
            palette.setColor(G.QPalette.ColorRole.WindowText, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Text, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Button, G.QColor('#f0edf6'))
            palette.setColor(G.QPalette.ColorRole.ButtonText, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Mid, G.QColor('#ded8e9'))
            palette.setColor(G.QPalette.ColorRole.Highlight, G.QColor('#8255e7'))
        else:
            palette.setColor(G.QPalette.ColorRole.Window, G.QColor('#15121e'))
            palette.setColor(G.QPalette.ColorRole.Base, G.QColor('#211c2e'))
            palette.setColor(G.QPalette.ColorRole.AlternateBase, G.QColor('#30283f'))
            palette.setColor(G.QPalette.ColorRole.WindowText, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Text, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Button, G.QColor('#30283f'))
            palette.setColor(G.QPalette.ColorRole.ButtonText, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Mid, G.QColor('#3c324e'))
            palette.setColor(G.QPalette.ColorRole.Highlight, G.QColor('#8255e7'))
        app.setPalette(palette)
        if hasattr(self, 'indicator_settings_box'):
            self._set_indicator_settings_enabled(as_bool(self.cfg.get('indicator_locked', False)))
        # Qt widgets and the native Windows caption are separate surfaces.
        # Apply the DWM theme now and once more after the window is shown,
        # otherwise Windows may keep the previous caption color on first launch.
        apply_windows_titlebar_theme(self, effective)
        C.QTimer.singleShot(120, lambda theme=effective: apply_windows_titlebar_theme(self, theme))
        selected_theme = self.cfg.get('ui_theme', 'dark')
        for key, button in getattr(self, 'theme_buttons', {}).items():
            blocker = C.QSignalBlocker(button)
            button.setChecked(key == selected_theme)
            del blocker
        for label in self.findChildren(W.QLabel):
            if label.property('themeRole') == 'brand':
                label.setStyleSheet('font-size:24px;font-weight:700;color:#8255e7' if effective == 'light' else 'font-size:24px;font-weight:700;color:#c4b5fd')
            elif label.property('themeRole') == 'muted':
                label.setStyleSheet('color:#756b86;font-size:12px;padding:4px 0;' if effective == 'light' else 'color:#b9aecb;font-size:12px;padding:4px 0;')
            elif label.property('themeRole') == 'libraryTitle':
                label.setStyleSheet('font-size:18px;font-weight:700;color:#292337' if effective == 'light' else 'font-size:18px;font-weight:700;color:#f0ecfa')
            elif label.property('themeRole') == 'value':
                label.setStyleSheet('color:#8255e7;font-weight:600;')
        toast_bg = '#ffffff' if effective == 'light' else '#211c2e'
        toast_border = '#d8d0e4' if effective == 'light' else '#514765'
        for toast in (self.clip_toast, self.record_toast):
            toast.set_colors(toast_bg, toast_border)
        if self.library is not None:
            self.library.setStyleSheet(app.styleSheet())
            for label in self.library.findChildren(W.QLabel):
                if label.property('themeRole') == 'libraryTitle':
                    label.setStyleSheet('font-size:18px;font-weight:700;color:#292337' if effective == 'light' else 'font-size:18px;font-weight:700;color:#f0ecfa')
        icons = self._tray_icons_light if effective == 'light' else self._tray_icons_dark
        if icons is not self._tray_icons:
            self._tray_icons = icons
            self._tray_key = None
        if self.panel is not None:
            self.panel.setStyleSheet(app.styleSheet())
            for label in self.panel.findChildren(W.QLabel):
                if label.property('themeRole') == 'quickBrand':
                    label.setStyleSheet('font-size:18px;font-weight:700;color:#8255e7' if effective == 'light' else 'font-size:18px;font-weight:700;color:#c4b5fd')
                elif label.objectName() == 'miniStatus':
                    label.setStyleSheet('color:#756b86;font-size:12px;padding:2px 0;' if effective == 'light' else 'color:#b9aecb;font-size:12px;padding:2px 0;')
        self.refresh_tray()

    def on_system_theme_changed(self, *_):
        if self.cfg.get('ui_theme', 'dark') == 'system':
            self.apply_theme()

    def poll_system_theme(self):
        if self.cfg.get('ui_theme', 'dark') == 'system':
            app = W.QApplication.instance()
            if resolve_theme('system', app) != self._effective_theme:
                self.apply_theme()

    def folder(self, k, e):
        p = W.QFileDialog.getExistingDirectory(self, 'Выберите папку', e.text())
        if p:
            e.setText(p)
            self.change({k: p})

    def open_folder(self, k):
        p = rec.recordings_dir(self.cfg) if k == 'rec_dir' else Path(self.cfg['save_dir'])
        p.mkdir(parents=True, exist_ok=True)
        os.startfile(p)

    def choose_sound(self):
        p, _ = W.QFileDialog.getOpenFileName(self, 'Выберите звук')
        if p:
            try:
                self.player.set_custom(p)
                self.change({'save_sound_custom': Path(p).name})
            except Exception as e:
                W.QMessageBox.warning(self, 'ClipTool', str(e))

    def reset_sound(self):
        self.player.clear_custom()
        self.change({'save_sound_custom': ''})

    def persist(self):
        core.CONFIG_PATH.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding='utf-8')

    def _update_preset_combo(self, prefix=''):
        combo = self.fields.get(prefix + 'preset_combo')
        if not isinstance(combo, W.QComboBox):
            return
        presets = REC_PRESETS if prefix else PRESETS
        current = (self.cfg.get(prefix + 'height'), self.cfg.get(prefix + 'fps'), self.cfg.get(prefix + 'bitrate_kbps'))
        name = 'Свои настройки'
        for title, vals in presets.items():
            if tuple(vals) == current:
                name = title
                break
        idx = combo.findText(name)
        if idx >= 0:
            blocker = C.QSignalBlocker(combo)
            combo.setCurrentIndex(idx)
            del blocker

    def change(self, values):
        values = {k: v for k, v in values.items() if self.cfg.get(k) != v}
        if not values:
            return
        if any(k in values and isinstance(values[k], int) and values[k] % 2 for k in ('height', 'rec_height')):
            return self.status.setText('Разрешение должно быть чётным')
        if 'save_dir' in values and not values['save_dir']:
            return self.status.setText('Выберите папку клипов')
        try:
            for k in ('save_dir', 'rec_dir'):
                if values.get(k):
                    Path(values[k]).mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return self.status.setText(str(e))

        self.cfg.update(values)
        self.persist()

        for k, x in values.items():
            w = self.fields.get(k)
            if w is not None:
                guard = C.QSignalBlocker(w)
                if isinstance(w, (W.QSpinBox, NumberChoice)):
                    w.setValue(int(x))
                elif isinstance(w, MonitorPicker):
                    w.setValue(x)
                elif isinstance(w, W.QComboBox):
                    idx = w.findData(x)
                    if idx >= 0:
                        w.setCurrentIndex(idx)
                elif isinstance(w, W.QCheckBox):
                    w.setChecked(bool(x))
                elif isinstance(w, W.QLineEdit):
                    w.setText(str(x))
                elif isinstance(w, W.QSlider):
                    w.setValue(int(x))
                del guard
        self._update_preset_combo('')
        self._update_preset_combo('rec_')
        if 'replay_enabled' in values:
            with C.QSignalBlocker(self.replay):
                self.replay.setChecked(values['replay_enabled'])

        restart_keys = set(values) & set(AUDIO_RESTART_KEYS + VIDEO_RESTART_KEYS)
        if 'replay_enabled' in values:
            restart_keys.add('replay_enabled')
        if restart_keys:
            self._schedule_engine_restart(restart_keys)

    def _schedule_engine_restart(self, keys):
        """Сохраняет настройки сразу, а тяжёлый перезапуск FFmpeg/аудио делает отдельно."""
        self._pending_restart_keys.update(keys)
        busy = (self.recorder.state != rec.IDLE or self.recorder.finalizing or self._clip_busy)
        if busy:
            self.pending = True
            return
        self.status.setText('Настройки сохранены · применяю…')
        # Объединяем несколько быстрых изменений в один перезапуск.
        self._restart_timer.start(180)

    def _begin_engine_restart(self):
        if self._restart_running or not self._pending_restart_keys:
            return
        if self.recorder.state != rec.IDLE or self.recorder.finalizing or self._clip_busy:
            self.pending = True
            self._restart_timer.start(300)
            return

        keys = set(self._pending_restart_keys)
        self._pending_restart_keys.clear()
        self._restart_running = True
        audio_changed = bool(keys & set(AUDIO_RESTART_KEYS))
        video_changed = bool(keys & set(VIDEO_RESTART_KEYS))
        replay_changed = 'replay_enabled' in keys
        replay_on = bool(self.cfg.get('replay_enabled', True))

        def work():
            error = None
            try:
                if audio_changed:
                    # Смена устройств/длины буфера требует перезапуска AudioBuffer.
                    self.engine.stop()
                    if replay_on:
                        self.engine.start(video=True, audio=True)
                elif video_changed or replay_changed:
                    if replay_on:
                        self.engine.stop_video()
                        self.engine.start_video()
                    else:
                        self.engine.stop_video()
                        self.engine.stop_audio()
            except Exception as exc:
                error = str(exc)
            self.bus.event.emit('engine_restart_done', error)

        threading.Thread(target=work, name='ClipTool-settings-restart', daemon=True).start()

    def sync(self):
        if self.cfg.get('replay_enabled') and self.recorder.state == rec.IDLE:
            self.engine.start_video()
        else:
            self.engine.stop_video()
            if self.recorder.state == rec.IDLE and not self.recorder.finalizing:
                self.engine.stop_audio()

    def stop_hotkeys(self):
        for h in self.hk.values():
            h.stop()
        self.hk.clear()

    def register(self, values=None):
        self.stop_hotkeys()
        values = self.cfg if values is None else values
        failed = []
        callbacks = {'hotkey': self.save,
                     'toggle_replay_hotkey': lambda: self.bus.event.emit('toggle_replay', None),
                     'rec_hotkey_start': lambda: self.bus.event.emit('start', None),
                     'rec_hotkey_stop': lambda: self.bus.event.emit('stop', None),
                     'rec_hotkey_pause': lambda: self.bus.event.emit('pause', None)}
        for k, fn in callbacks.items():
            if not values.get(k):
                continue
            try:
                h = Hotkey(values[k], fn)
                if h.ok:
                    self.hk[k] = h
                else:
                    h.stop()
                    failed.append(k)
            except Exception:
                failed.append(k)
        for k, field in self.hotkey_fields.items():
            field.setToolTip('Не удалось зарегистрировать клавишу' if k in failed else '')
            field.indicator.setText('Не удалось занять клавишу' if k in failed else '')
        return failed

    def begin_capture(self, field):
        if self.capturing is not None:
            self.finish_capture(None)
        self.capturing = field
        self.cap_started = time.monotonic()
        self.cap_ready = False
        self.stop_hotkeys()
        field.button.setText('Нажми клавишу…')
        self.hotkey_timer.start()

    def poll_capture(self):
        if self.capturing is None:
            self.hotkey_timer.stop()
            return
        try:
            vk = hotkeys.poll_pressed_key()
            if not self.cap_ready:
                self.cap_ready = vk is None
            elif vk == hotkeys.CAPTURE_CANCEL:
                return self.finish_capture(None)
            elif vk is not None:
                return self.finish_capture((vk, hotkeys.pressed_modifiers()))
        except Exception:
            return self.finish_capture(None)
        if time.monotonic() - self.cap_started > 12:
            self.finish_capture(None)

    def finish_capture(self, result):
        self.hotkey_timer.stop()
        field, self.capturing = self.capturing, None
        if field is None:
            return
        if result is None:
            field.load(self.cfg.get(field.key, ''))
            self.register()
            return
        vk, held = result
        field.vk = vk
        if held:
            for k, check in field.mods.items():
                with C.QSignalBlocker(check):
                    check.setChecked(k in held)
        self.commit_hotkey(field)

    def commit_hotkey(self, field):
        if self.capturing is not None:
            return
        key = field.key
        old = self.cfg.get(key, '')
        text = field.value()
        error = ''
        if not text and key == 'hotkey':
            error = 'Для сохранения клипа нужна клавиша.'
        elif text and text != old:
            try:
                mods, vk = hotkeys.parse_hotkey(text)
                for other in self.hotkey_fields:
                    if other != key and self.cfg.get(other):
                        try:
                            duplicate = hotkeys.parse_hotkey(self.cfg[other]) == (mods, vk)
                        except ValueError:
                            duplicate = False
                        if duplicate:
                            error = 'Уже назначено: ' + HOTKEY_TITLES[other]
                            break
                if not error and not mods and hotkeys.needs_modifier(vk):
                    answer = W.QMessageBox.question(self, 'ClipTool',
                        f'Клавиша {hotkeys.vk_name(vk)} без модификаторов перестанет печататься в других программах. Назначить всё равно?')
                    if answer != W.QMessageBox.StandardButton.Yes:
                        error = 'Назначение отменено.'
            except ValueError:
                error = 'Эта клавиша не подходит.'
        if not error:
            proposed = dict(self.cfg)
            proposed[key] = text
            if key in self.register(proposed):
                error = 'Клавиша занята другой программой или Windows.'
        if error:
            field.load(old)
            self.register()
            W.QMessageBox.warning(self, 'ClipTool', error)
            return
        self.cfg[key] = text
        self.persist()
        field.load(text)
        field.indicator.setText('Клавиша сохранена' if text else 'Не назначена')

    def sound_log(self, text):
        print('[sound]', text, flush=True)
        if 'не воспроизвёлся' in text:
            self.bus.event.emit('sound_error', text)

    def test_sound(self):
        self.play_save_sound(dict(self.cfg), False)

    def play_save_sound(self, cfg, mute):
        try:
            window = self.player.play(cfg)
            if window is None:
                self.bus.event.emit('sound_error', self.player.last_error or 'Не удалось воспроизвести сигнал')
            elif mute and cfg.get('save_sound_mute_in_clips', True) and self.engine.audio:
                self.engine.audio.mute_system(*window)
        except Exception as exc:
            self.bus.event.emit('sound_error', str(exc))

    def save(self):
        if self._restart_running or self._restart_timer.isActive():
            self.bus.event.emit('clip_result', ('Подождите, настройки применяются', False, True))
            return
        if not self.cfg.get('replay_enabled', True):
            self.bus.event.emit('clip_result', ('Мгновенный повтор выключен', False, True))
            return
        if self.recorder.state != rec.IDLE:
            self.bus.event.emit('clip_result', ('Сначала остановите запись экрана', False, True))
            return
        recorder = self.engine.rec
        if recorder is None or recorder.stop_flag:
            self.bus.event.emit('clip_result', ('Захват не запущен', False, True))
            return
        if not recorder.save_lock.acquire(blocking=False):
            return
        cfg = dict(self.cfg)
        popup = cfg.get('save_notify', 'both') in ('popup', 'both')
        sound = cfg.get('save_notify', 'both') in ('sound', 'both')
        try:
            game = core.foreground_game(cfg)
            self.bus.event.emit('clip_started', None)
            if popup:
                self.bus.event.emit('toast', 'Сохраняю клип…')
            def export():
                try:
                    ok = recorder.save_clip(game, locked=True)
                    self.bus.event.emit('clip_result', ('Клип сохранён' if ok else 'Клип не сохранён. Проверьте буфер и консоль.', bool(ok), popup))
                except Exception as exc:
                    self.bus.event.emit('clip_result', ('Ошибка сохранения: ' + str(exc), False, True))
            # Keep sound failures separate from the clip export.
            if sound:
                self.play_save_sound(cfg, True)
            threading.Thread(target=export, daemon=True).start()
        except Exception as exc:
            recorder.save_lock.release()
            self.bus.event.emit('clip_result', ('Ошибка сохранения: ' + str(exc), False, True))

    @staticmethod
    def _set_button_accent(button, accent):
        if button is None:
            return
        if button.property('accent') != bool(accent):
            button.setProperty('accent', bool(accent))
            style = button.style()
            style.unpolish(button)
            style.polish(button)
            button.update()

    def update_record_buttons(self):
        buttons = getattr(self, 'record_buttons', {})
        if not buttons:
            return
        state = self.recorder.state
        finalizing = bool(self.recorder.finalizing)
        active = state in (rec.RECORDING, rec.PAUSED)
        idle = state == rec.IDLE and not finalizing

        start = buttons.get('start')
        pause = buttons.get('pause')
        stop = buttons.get('stop')

        if start:
            start.setText('Начать')
            start.setEnabled(idle and not self._restart_running and not self._restart_timer.isActive())
            self._set_button_accent(start, idle)
        if pause:
            pause.setText('Продолжить' if state == rec.PAUSED else 'Пауза')
            pause.setEnabled(active and not finalizing)
            self._set_button_accent(pause, active and not finalizing)
        if stop:
            stop.setEnabled(active and not finalizing)
            self._set_button_accent(stop, active and not finalizing)

    def record_start(self):
        if self._restart_running or self._restart_timer.isActive():
            self.record_toast.display('Подождите, настройки применяются', error=True, ms=2500)
            return
        if self.recorder.state != rec.IDLE:
            return
        game = core.foreground_game(self.cfg)
        self.engine.stop_video()
        self.engine.start_audio()
        self.recorder.audio = self.engine.audio
        if not self.recorder.start(game):
            self.sync()
            self.status.setText('Запись не запустилась')
            self.record_toast.display('Запись не запустилась', error=True, ms=5000)
            self.refresh_tray()
        self.update_record_buttons()

    def record_stop(self):
        self.recorder.stop()
        self.update_record_buttons()

    def record_pause(self):
        if self.recorder.state != rec.IDLE:
            self.recorder.toggle_pause()
        self.update_record_buttons()

    def _set_indicator_settings_enabled(self, locked):
        locked = as_bool(locked)
        box = getattr(self, 'indicator_settings_box', None)
        if box is not None:
            # Keep the container enabled. Disable only the actual controls when locked.
            # Re-polish every child as well as the group box: Qt can otherwise retain
            # a descendant QSS state from the previous locked value.
            box.setEnabled(True)
            box.setProperty('locked', 'true' if locked else None)
            controls = list(getattr(self, 'indicator_setting_widgets', []))
            for widget in controls:
                widget.setEnabled(not locked)
            for widget in [box] + box.findChildren(W.QWidget):
                widget.style().unpolish(widget)
                widget.style().polish(widget)
                widget.update()
            box.update()
        if hasattr(self, 'replay_indicator'):
            self.replay_indicator.set_locked(locked)

    def _preview_indicator_size(self, size, label):
        size = int(size)
        label.setText(f'{size} px')
        self.cfg['indicator_size'] = size
        self.replay_indicator.set_size(size, animate=True)

    def _save_indicator_position(self, x, y, monitor):
        self.change({'indicator_corner': 'custom', 'indicator_custom_x': int(x),
                     'indicator_custom_y': int(y), 'indicator_monitor': str(monitor)})

    def refresh_tray(self):
        state = self.recorder.state
        secs = int(self.recorder.elapsed())
        clock = f'{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}'
        if state == rec.RECORDING:
            key, title = 'rec', f'ClipTool: идёт запись экрана {clock}'
        elif state == rec.PAUSED:
            key, title = 'paused', f'ClipTool: запись на паузе ({clock})'
        elif self._clip_busy:
            key, title = 'saved', 'ClipTool: сохраняю клип…'
        elif time.monotonic() < self._clip_flash_until:
            key, title = 'saved', 'ClipTool: клип сохранён'
        elif self.recorder.finalizing:
            key, title = 'saving', 'ClipTool: сохраняю запись экрана…'
        elif not self.cfg.get('replay_enabled', True):
            key, title = 'off', 'ClipTool: мгновенный повтор выключен'
        else:
            capture = self.engine.capture_state()
            key = 'off' if capture in ('error', 'stopped') else 'on'
            caption = {'starting': 'готовлю буфер', 'restarting': 'восстанавливаю захват', 'error': 'ошибка захвата', 'stopped': 'захват остановлен'}.get(capture, f"повтор включён (последние {self.cfg.get('clip_seconds', 30)} с)")
            title = 'ClipTool: ' + caption
        if key != self._tray_key:
            self.tray.setIcon(self._tray_icons[key])
            self._tray_key = key
        if title != self._tray_title:
            self.tray.setToolTip(title)
            self._tray_title = title

    def tick(self):
        self.refresh_tray()
        capture_state = self.engine.capture_state()
        replay_active = bool(self.cfg.get('replay_enabled', True)) and capture_state not in ('error', 'stopped')
        # Overlay is intentionally independent from clip saves and full-screen recording.
        # It reports only whether instant replay capture is enabled and healthy.
        self.replay_indicator.set_state(
            replay_active,
            bool(self.cfg.get('show_replay_indicator', True)),
            self.cfg)
        self.update_record_buttons()
        if self._restart_running or self._restart_timer.isActive():
            self.status.setText('Настройки сохранены · применяю…')
            return
        state = self.recorder.state
        if state != rec.IDLE:
            self.status.setText(f'Запись: {self.recorder.elapsed():.0f} с' + (' · пауза' if state == rec.PAUSED else ''))
        else:
            st = {'recording': 'работает', 'starting': 'подготовка', 'stopped': 'выключен', 'restarting': 'восстановление', 'error': 'ошибка'}.get(self.engine.capture_state(), self.engine.capture_state())
            self.status.setText('Мгновенный повтор: ' + st + ' · ' + self.engine.audio_status)

    def handle_event(self, k, v):
        if k == 'toggle_replay':
            self.change({'replay_enabled': not bool(self.cfg.get('replay_enabled', True))})
        elif k == 'start':
            self.record_start()
        elif k == 'stop':
            self.record_stop()
        elif k == 'pause':
            self.record_pause()
        elif k == 'record':
            state, info = v
            previous = self._last_record_state
            # A previous recording can finish while another one is active.
            if not (info.get('path') or info.get('error')):
                self._last_record_state = state
            popup = self.cfg.get('save_notify', 'both') in ('popup', 'both')
            text = None
            if state == rec.RECORDING:
                text = 'Запись продолжена' if previous == rec.PAUSED else 'Запись началась'
            elif state == rec.PAUSED:
                # На паузе окошко не показываем; убираем то, что могло ещё висеть
                self.record_toast.timer.stop()
                self.record_toast.hide()
            elif info.get('saving'):
                text = 'Запись остановлена, сохраняю…'
            elif info.get('path'):
                text = 'Запись сохранена'
            elif info.get('error'):
                text = 'Запись не сохранилась: ' + str(info['error'])
            if text:
                self.status.setText(text)
                if popup or info.get('error'):
                    self.record_toast.display(text, error=bool(info.get('error')), ms=6000 if info.get('error') else 3000)
            self.refresh_tray()
            self.update_record_buttons()
            if state == rec.IDLE and self.recorder.state == rec.IDLE:
                if self.pending and not self.recorder.finalizing:
                    self.pending = False
                    if self._pending_restart_keys:
                        self._schedule_engine_restart(self._pending_restart_keys)
                    else:
                        self.sync()
                else:
                    self.sync()
            self.refresh_tray()
        elif k == 'clip_started':
            self._clip_busy = True
            self._clip_flash_until = 0.0
            self.refresh_tray()
        elif k == 'clip_result':
            text, ok, popup = v
            self._clip_busy = False
            self._clip_flash_until = time.monotonic() + 2.0 if ok else 0.0
            self.refresh_tray()
            self.status.setText(text)
            if popup or not ok:
                self.clip_toast.display(text, error=not ok, ms=3000 if ok else 5000)
            if self.pending and self._pending_restart_keys and self.recorder.state == rec.IDLE and not self.recorder.finalizing:
                self.pending = False
                self._schedule_engine_restart(self._pending_restart_keys)
        elif k == 'toast':
            self.clip_toast.display(v, ms=30000)
        elif k == 'sound_error':
            print('[sound error]', v, flush=True)
            self.status.setText('Сигнал: ' + str(v))
            # Do not replace the clip progress toast with a sound error.
            self.tray.showMessage('ClipTool — звук', str(v))
        elif k == 'error':
            self.tray.showMessage('ClipTool', v)
        elif k == 'trim_done':
            self.tray.showMessage('ClipTool', 'Обрезка готова')
            if self.library and self.library.isVisible():
                self.library.load_files(self.library.folders.currentItem())
        elif k == 'update':
            silent = getattr(self, '_update_silent', False)
            if not v:
                if hasattr(self, 'update_result') and not silent:
                    self.update_result.setStyleSheet('color:#9bdfb0; font-size:12px; padding:4px 8px;')
                    self.update_result.setText('✓ Установлена последняя версия')
                elif hasattr(self, 'update_result'):
                    self.update_result.setText('')
            else:
                if hasattr(self, 'update_result'):
                    self.update_result.setStyleSheet('color:#c4b5fd; font-size:12px; padding:4px 8px;')
                    self.update_result.setText('Доступно обновление: ' + str(v.get('version', '')))
                if W.QMessageBox.question(self, 'ClipTool', 'Доступна версия ' + v['version'] + '. Скачать и установить сейчас?\nПрограмма закроется и откроется уже новой.') == W.QMessageBox.StandardButton.Yes:
                    self.start_update(v)
        elif k == 'update_failed':
            self._update_busy = False
            if hasattr(self, 'update_button'):
                self.update_button.setEnabled(True)
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#ff8a8a; font-size:12px; padding:4px 8px;')
                if not getattr(self, '_update_silent', False) or getattr(self, '_update_downloading', False):
                    self.update_result.setText('Ошибка: ' + str(v))
                else:
                    self.update_result.setText('')
            self._update_downloading = False
        elif k == 'update_progress':
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#b9aecb; font-size:12px; padding:4px 8px;')
                self.update_result.setText('Скачиваю… %d%%' % int(v * 100))
        elif k == 'update_downloaded':
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#9bdfb0; font-size:12px; padding:4px 8px;')
                self.update_result.setText('Устанавливаю… ClipTool сейчас закроется и откроется новым.')
            try:
                updater.install(v)
            except Exception as e:
                self.bus.event.emit('update_failed', 'не удалось запустить установку: ' + str(e))
                return
            t = threading.Timer(6, lambda: os._exit(0))
            t.daemon = True
            t.start()
            self.quit()
        elif k == 'engine_restart_done':
            self._restart_running = False
            if v:
                self.status.setText('Не удалось применить настройки: ' + str(v))
                self.record_toast.display('Не удалось применить настройки', error=True, ms=4500)
            else:
                self.status.setText('Настройки применены')
            self.refresh_tray()
            if self._pending_restart_keys:
                self._restart_timer.start(120)
        elif k == 'status':
            self.status.setText(v)

    def update_check(self, silent=False):
        if getattr(self, '_update_busy', False):
            return
        self._update_busy = True
        self._update_silent = silent
        self._update_downloading = False
        if not silent:
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#b9aecb; font-size:12px; padding:4px 8px;')
                self.update_result.setText('Проверяю обновления…')
        def work():
            try:
                info = updater.check()
            except Exception as e:
                self.bus.event.emit('update_failed', str(e))
                return
            self._update_busy = False
            self.bus.event.emit('update', info)
        threading.Thread(target=work, daemon=True).start()

    def start_update(self, info):
        if self.recorder.state != rec.IDLE or self.recorder.finalizing or self._clip_busy:
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#f5c16c; font-size:12px; padding:4px 8px;')
                self.update_result.setText('Сначала завершите запись и сохранение клипа, потом обновляйте')
            return
        self._update_busy = True
        self._update_downloading = True
        if hasattr(self, 'update_button'):
            self.update_button.setEnabled(False)
        if hasattr(self, 'update_result'):
            self.update_result.setStyleSheet('color:#b9aecb; font-size:12px; padding:4px 8px;')
            self.update_result.setText('Скачиваю… 0%')
        def work():
            try:
                path = updater.download(info, lambda frac: self.bus.event.emit('update_progress', frac))
            except Exception as e:
                self.bus.event.emit('update_failed', str(e))
                return
            self.bus.event.emit('update_downloaded', str(path))
        threading.Thread(target=work, daemon=True).start()

    def open_library(self):
        if self.library is None:
            self.library = Library(self)
        else:
            self.library.refresh()
        self.library.show()
        self.library.raise_()
        self.hide()

    def tray_action(self, reason):
        if reason == W.QSystemTrayIcon.ActivationReason.Trigger:
            self.show(); self.raise_(); self.activateWindow()
        elif reason == W.QSystemTrayIcon.ActivationReason.Context:
            self.quick_panel()

    def _quick_profile_block(self, layout, prefix, is_record):
        presets = REC_PRESETS if is_record else PRESETS
        box = W.QGroupBox()
        box.setStyleSheet('QGroupBox {margin-top:0px;}')
        form = AlignedFormLayout(box, label_width=104)
        form.setContentsMargins(16, 16, 16, 14)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        mon = MonitorPicker(self.cfg.get(prefix + 'monitor_mode', '0'))
        mon.selectionChanged.connect(lambda value, k=prefix + 'monitor_mode': self.change({k: value}))
        self._add_form_row(form, 'Мониторы', mon, 92)

        profile = DetailCombo()
        profile.addItem('Свои настройки')
        profile.addItems(list(presets))
        self._add_form_row(form, 'Качество', profile, 92)

        h = NumberChoice(prefix + 'height', self.cfg.get(prefix + 'height', 720), 240, 2160)
        fps = NumberChoice(prefix + 'fps', self.cfg.get(prefix + 'fps', 30), 10, 120 if is_record else 180)
        br = NumberChoice(prefix + 'bitrate_kbps', self.cfg.get(prefix + 'bitrate_kbps', 8000), 500, 80000 if is_record else 50000)
        for w, key in [(h, prefix + 'height'), (fps, prefix + 'fps'), (br, prefix + 'bitrate_kbps')]:
            w.committed.connect(lambda n, k=key: self.change({k: n}))
        self._add_form_row(form, 'Разрешение', h, 92)
        self._add_form_row(form, 'FPS', fps, 92)
        self._add_form_row(form, 'Битрейт', br, 92)

        def on_profile(name):
            if name in presets:
                h0, f0, b0 = presets[name]
                h.setValue(h0); fps.setValue(f0); br.setValue(b0)
                self.change({prefix + 'height': h0, prefix + 'fps': f0, prefix + 'bitrate_kbps': b0})

        profile.currentTextChanged.connect(on_profile)
        def refresh_profile(_=None):
            current = tuple(self.cfg.get(prefix + k) for k in ('height', 'fps', 'bitrate_kbps'))
            name = next((name for name, vals in presets.items() if tuple(vals) == current), 'Свои настройки')
            with C.QSignalBlocker(profile):
                profile.setCurrentText(name)
        for w in (h, fps, br):
            w.committed.connect(refresh_profile)

        if not is_record:
            dur = NumberChoice('clip_seconds', self.cfg.get('clip_seconds', 15), 5, 1800)
            dur.committed.connect(lambda n: self.change({'clip_seconds': n}))
            self._add_form_row(form, 'Длина, сек', dur, 92)
        else:
            row = W.QHBoxLayout()
            row.setContentsMargins(0, 4, 0, 0)
            row.setSpacing(8)
            for key, (text, fn, accent) in {
                'start': ('Начать', self.record_start, True),
                'pause': ('Пауза', self.record_pause, False),
                'stop': ('Стоп', self.record_stop, False),
            }.items():
                b = W.QPushButton(text)
                b.setProperty('recordAction', key)
                b.setMinimumHeight(38)
                b.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
                if accent:
                    b.setProperty('accent', True)
                b.clicked.connect(fn)
                row.addWidget(b, 1)
            form.addRow(row)

        current = (self.cfg.get(prefix + 'height'), self.cfg.get(prefix + 'fps'), self.cfg.get(prefix + 'bitrate_kbps'))
        name = 'Свои настройки'
        for title, vals in presets.items():
            if tuple(vals) == current:
                name = title
                break
        idx = profile.findText(name)
        if idx >= 0:
            profile.setCurrentIndex(idx)
        layout.addWidget(box)

    def quick_panel(self):
        if self.panel:
            self.panel.close()
        p = RoundedPopup(self._effective_theme or 'dark')
        p.setObjectName('quickPanel')
        self.panel = p
        p.setWindowTitle('ClipTool')
        l = W.QVBoxLayout(p)
        l.setContentsMargins(16, 16, 16, 16)
        l.setSpacing(12)

        top_card = W.QFrame()
        top_card.setObjectName('quickTopCard')
        top_layout = W.QVBoxLayout(top_card)
        top_layout.setContentsMargins(14, 12, 14, 12)
        top_layout.setSpacing(0)
        heading = W.QLabel('ClipTool')
        heading.setProperty('themeRole', 'quickBrand')
        heading.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        top_layout.addWidget(heading)
        l.addWidget(top_card)

        mini_status = W.QLabel('Готов к сохранению клипа' if self.cfg.get('replay_enabled') else 'Мгновенный повтор выключен')
        mini_status.setObjectName('miniStatus')
        mini_status.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        l.addWidget(mini_status)

        c = W.QCheckBox('Мгновенный повтор')
        c.setChecked(self.cfg.get('replay_enabled'))
        c.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        l.addWidget(c)

        tabs = W.QTabWidget()
        tabs.setSizePolicy(W.QSizePolicy.Policy.Preferred, W.QSizePolicy.Policy.Maximum)
        l.addWidget(tabs)

        page1 = W.QWidget(); v1 = W.QVBoxLayout(page1); v1.setContentsMargins(8, 8, 8, 8); v1.setSpacing(8)
        self._quick_profile_block(v1, '', False)
        tabs.addTab(page1, 'Повтор')

        page2 = W.QWidget(); v2 = W.QVBoxLayout(page2); v2.setContentsMargins(8, 8, 8, 8); v2.setSpacing(8)
        self._quick_profile_block(v2, 'rec_', True)
        tabs.addTab(page2, 'Запись')

        for key, label, hi in [('mic_volume', 'Микрофон', 200), ('system_volume', 'Игра и система', 200), ('save_sound_volume', 'Сигнал', 100)]:
            self.slider_row(l, label, key, 0, hi)

        actions = W.QGridLayout()
        actions.setSpacing(6)
        l.addLayout(actions)
        buttons = [
            ('Папка клипов', lambda: self.open_folder('save_dir')),
            ('Папка записей', lambda: self.open_folder('rec_dir')),
            ('Библиотека', self.open_library),
            ('Меню', self.show),
            ('Выход', self.quit),
        ]
        for idx, (text, fn) in enumerate(buttons):
            b = W.QPushButton(text)
            b.clicked.connect(lambda _, f=fn: (p.close(), f()))
            span = 2 if idx == 4 else 1
            actions.addWidget(b, idx // 2, idx % 2, 1, span)
            if idx == 4:
                b.setStyleSheet('color:#f18a98')

        p.resize(400, p.sizeHint().height())
        pos = G.QCursor.pos()
        area = G.QGuiApplication.screenAt(pos).availableGeometry()
        p.move(max(area.left(), min(pos.x() - p.width(), area.right() - p.width())), max(area.top(), min(pos.y() - p.height(), area.bottom() - p.height())))
        p.setWindowOpacity(0.0)
        p.show()
        self._panel_anim = C.QPropertyAnimation(p, b'windowOpacity', p)
        self._panel_anim.setDuration(180)
        self._panel_anim.setStartValue(0.0)
        self._panel_anim.setEndValue(1.0)
        self._panel_anim.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
        self._panel_anim.start()

    def closeEvent(self, e):
        if self.quitting:
            e.accept()
        else:
            self.hide()
            e.ignore()

    def quit(self):
        if self.recorder.state != rec.IDLE or self.recorder.finalizing:
            return W.QMessageBox.warning(self, 'ClipTool', 'Сначала завершите запись и дождитесь сохранения')
        self.quitting = True
        self.hotkey_timer.stop()
        self.theme_timer.stop()
        self.stop_hotkeys()
        self.engine.stop()
        if self.library is not None:
            self.library._seek_timer.stop()
            self.library._prime_timeout.stop()
        self.clip_toast.hide()
        self.record_toast.hide()
        self.tray.hide()
        self.replay_indicator.hide()
        self.replay_indicator.close()
        W.QApplication.quit()


AUTOSTART_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
AUTOSTART_NAME = 'ClipTool'


def autostart_command():
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}" --tray'
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{Path(__file__).resolve()}" --tray'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
            winreg.QueryValueEx(key, AUTOSTART_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, AUTOSTART_NAME)
            except FileNotFoundError:
                pass


def resolve_theme(preference, app):
    if preference == 'light':
        return 'light'
    if preference == 'dark':
        return 'dark'
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == C.Qt.ColorScheme.Light:
            return 'light'
        if scheme == C.Qt.ColorScheme.Dark:
            return 'dark'
    except Exception:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            value, _ = winreg.QueryValueEx(key, 'AppsUseLightTheme')
            return 'light' if int(value) else 'dark'
    except Exception:
        return 'dark'


def main():
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'ClipTool_single_instance')
    if ctypes.windll.kernel32.GetLastError() == 183:
        raise SystemExit('Закройте другую копию ClipTool через трей')
    app = W.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion')
    cfg = core.load_config()
    app.setStyleSheet(style_sheet(resolve_theme(cfg.get('ui_theme', 'dark'), app)))
    app.setWindowIcon(G.QIcon(str(core.BASE / 'cliptool.ico')))
    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        W.QMessageBox.critical(None, 'ClipTool', 'FFmpeg не найден')
        return
    w = Main(cfg, ffmpeg)
    w.apply_theme()
    try:
        app.styleHints().colorSchemeChanged.connect(w.on_system_theme_changed)
    except Exception:
        pass
    if '--tray' not in sys.argv:
        w.show()
    if cfg.get('auto_update_check', True):
        C.QTimer.singleShot(8000, lambda: w.update_check(silent=True))
    app.exec()


if __name__ == '__main__':
    main()
