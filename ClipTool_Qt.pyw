import sys, os, ctypes, json, threading, time, subprocess, tempfile, winreg, hashlib, re, shutil
from pathlib import Path
from queue import Empty, SimpleQueue
from ctypes import wintypes
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG

if __name__ == '__main__':
    import cliptool_startup

    if sys.argv[1:] == ['--startup-splash']:
        raise SystemExit(cliptool_startup.show_splash())
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'ClipTool_single_instance')
    if ctypes.windll.kernel32.GetLastError() == 183:
        raise SystemExit('Закройте другую копию ClipTool через трей')
    startup_splash = None if '--tray' in sys.argv else cliptool_startup.launch(__file__)

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

import cliptool as core
import cliptool_glass as glass
import cliptool_record as rec
import hotkeys, sound_player, updater
from engine import Engine, Hotkey, AUDIO_RESTART_KEYS, VIDEO_RESTART_KEYS, HOTKEY_TITLES
from audio_buffer import list_devices

UI_FONT = 'Segoe UI'
UI_SCALE = 0.80


def create_application(argv):
    # Apply once before Qt builds its screen map. Do not pass our scale to child processes.
    original = os.environ.get('QT_SCALE_FACTOR')
    try:
        factor = float(original or '1')
    except ValueError:
        factor = 1.0
    os.environ['QT_SCALE_FACTOR'] = str(UI_SCALE * (factor if factor > 0 else 1.0))
    try:
        return W.QApplication(argv)
    finally:
        if original is None:
            os.environ.pop('QT_SCALE_FACTOR', None)
        else:
            os.environ['QT_SCALE_FACTOR'] = original



def ui_font(size, weight=G.QFont.Weight.Normal):
    font = G.QFont(UI_FONT)
    font.setPixelSize(size)
    font.setWeight(weight)
    font.setHintingPreference(G.QFont.HintingPreference.PreferNoHinting)
    font.setStyleStrategy(G.QFont.StyleStrategy.PreferAntialias | G.QFont.StyleStrategy.NoSubpixelAntialias)
    return font


def load_ui_font(app):
    app.setFont(ui_font(16))


STYLE = """
QWidget {color:#ece8f5;font-family:'@UI_FONT@';font-size:16px;font-weight:400;}
QPushButton, QToolButton, QTabBar, QGroupBox {font-weight:600;}
QLineEdit, QComboBox, QSpinBox, QMenu, QAbstractItemView {font-size:16px;font-weight:400;}
QWidget#main,QWidget#library,QWidget#quick,QScrollArea,QScrollArea>QWidget>QWidget {background:#15121e;}
QWidget#main {background:#15121e;}
QWidget#quick {border:1px solid #514465;border-radius:16px;}
QFrame#libraryHeader,QFrame#quickTopCard,QFrame#libraryInfoCard,QFrame#libraryListCard,QFrame#libraryEditorCard,QWidget#videoHostCard,QFrame#libraryControlCard {background:#211c2e;border:1px solid #30283e;border-radius:16px;}
QFrame#quickTopCard {border-radius:11px;}
QFrame#libraryHeader {padding:4px 2px;}
QLabel#libraryPageTitle {font-size:24px;font-weight:700;}
QLabel#librarySubtitle {font-size:13px;}
QPushButton#ghostButton {background:transparent;border:1px solid #3c324e;}
QPushButton#ghostButton:hover {background:#2a2338;border-color:#55446e;}
QPushButton#ghostButton[accent="true"] {background:#8255e7;border:1px solid #9168f2;color:#ffffff;font-weight:600;}
QPushButton#ghostButton[accent="true"]:hover {background:#9469f4;}
QToolButton#fullscreenButton,QToolButton#playbackButton {background:transparent;border:1px solid transparent;border-radius:7px;margin:1px;padding:0;min-height:34px;}
QToolButton#fullscreenButton:focus {border-color:#a88af5;}
QToolButton#playbackButton:focus {border-color:transparent;outline:none;}
QToolButton#fullscreenClose {background:#8255e7;color:white;border:1px solid #9168f2;border-radius:10px;font-size:19px;font-weight:600;padding:0;} QToolButton#fullscreenClose:hover {background:#9469f4;border-color:#a88af5;}
QWidget#videoHostCard {padding:8px;}
QPushButton#miniPrimary {border-radius:13px;font-size:15px;font-weight:600;padding:13px;}
QWidget#quickPanel QPushButton {min-height:20px;padding:4px 7px;border-radius:8px;}
QWidget#quickPanel QPushButton[recordAction] {min-height:20px;padding:3px 6px;border-radius:8px;}
QWidget#quickPanel QComboBox {min-height:20px;padding:4px 30px 4px 8px;border-radius:8px;}
QWidget#quickPanel QPushButton#monitorPickerButton {min-height:0;max-height:28px;padding:0 30px 0 8px;}
QWidget#quickPanel QTabBar::tab {padding:5px 16px;border-radius:7px;}
QLabel#pageTitle {font-size:25px;font-weight:700;}
QLabel {background:transparent;}
QGroupBox {background:#211c2e;border:1px solid #30283e;border-radius:14px;margin:22px 1px 1px;padding:16px;}
QGroupBox#indicatorSettingsBox {background:#faf8fd;border:1px solid #e7e0f0;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#efedf2;border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] {background:rgba(239,237,242,205);border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox,QGroupBox#indicatorSettingsBox[locked="true"] QSlider,QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] QComboBox,QGroupBox#recordSettingsBox[locked="true"] QSlider,QGroupBox#recordSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] QComboBox:disabled, QGroupBox#recordSettingsBox[locked="true"] QPushButton#monitorPickerButton:disabled {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#d9d5df;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#b9b4c1;}
QGroupBox::title {subcontrol-origin:margin;left:16px;padding:0 6px;color:#b9aecb;}
QFormLayout {spacing:10px;}
QLabel {qproperty-alignment: AlignVCenter;}
QLabel#quickTitle {qproperty-alignment: AlignCenter;}
QToolButton {background:#30283f;border:1px solid #3c324e;border-radius:10px;padding:8px 12px;min-height:20px;text-align:left;}
QToolButton:hover {background:#403451;border-color:#55446e;}
/* Keep fractional-DPI antialiasing inside the widget's paint region. */
QFrame#clipDialog,QFrame#infoCard,QFrame#quickAudioCard,QFrame#libraryUndo,QToolButton#fullscreenClose {margin:1px;}
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {margin:1px;background:#30283f;border:1px solid #3c324e;border-radius:10px;padding:7px 11px;min-height:20px;}
QPushButton:hover,QComboBox:hover {background:#403451;border-color:#9271e8;}
QPushButton:pressed {background:#50406a;}
QPushButton:disabled {color:#766e86;}
QPushButton[accent="true"] {background:#8255e7;border-color:#9168f2;color:white;font-weight:600;}
QPushButton[accent="true"]:hover {background:#9469f4;}

QPushButton[recordAction="start"],QPushButton[recordAction="pause"],QPushButton[recordAction="stop"] {padding:7px 9px;border-radius:10px;font-weight:600;}
QWidget#settingCheckRow {min-height:28px;}
QComboBox {padding-right:34px;combobox-popup:0;}
QComboBox:on {border-color:#9271e8;background:#352b48;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;border:0;width:30px;}
QComboBox::down-arrow {image:url(@DOWN@);width:12px;height:8px;}
QComboBox[animatedArrow="true"]::down-arrow {image:none;width:0;height:0;}
QSpinBox,QDoubleSpinBox {padding-right:28px;}
QSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:32px;border:0;}
QSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:32px;border:0;}
QSpinBox::up-arrow,QSpinBox::down-arrow {image:none;width:0;height:0;}
QWidget#detailComboPopup {background:transparent;border:0;}
QWidget#detailComboPopup QAbstractItemView {background:transparent;}
QComboBox QAbstractItemView {background:#252032;color:#ece8f5;selection-background-color:#594188;selection-color:#ffffff;border:1px solid transparent;border-radius:0;padding:5px;outline:0;}
QComboBox QAbstractItemView::item {min-height:32px;padding:4px 10px;border-radius:5px;}
QComboBox QAbstractItemView::item:hover {background:#403451;}
QComboBox QAbstractItemView::item:selected {background:#594188;color:#ffffff;}
QListWidget {background:#211c2e;selection-background-color:#403451;selection-color:#ffffff;border:1px solid #30283e;border-radius:8px;outline:0;}
QListWidget::item {padding:8px;border-radius:5px;color:#ece8f5;}
QListWidget[libraryList="true"]::item {padding-right:34px;}
QListWidget::item:hover {background:#403451;color:#ffffff;}
QListWidget::item:selected,QListWidget::item:selected:active,QListWidget::item:selected:!active {background:#403451;color:#ffffff;border:1px solid #403451;}
QPushButton[libraryAction="true"] {padding:5px 7px;min-height:18px;border-radius:7px;font-size:12px;background:transparent;border-color:#9271e8;color:#c4b5fd;font-weight:600;}
QPushButton[libraryAction="true"]:hover {background:#403451;}
QPushButton[libraryAction="true"]:pressed {background:#50406a;}
QPushButton[libraryAction="true"]:disabled {background:transparent;color:#766e86;border-color:#3c324e;}
QTabWidget::pane {border:1px solid #30283e;border-radius:14px;background:#1c1828;top:-1px;}
QTabWidget::tab-bar {alignment:center;} QTabBar::tab {padding:10px 20px;background:#2c253a;border-radius:9px;margin:2px;}
QTabBar::tab:selected {background:#8255e7;color:white;} QTabBar::tab:hover:!selected {background:#403451;}
QScrollArea {border:0;}
QScrollBar:vertical {background:transparent;width:9px;margin:3px;}
QScrollBar[accentScroll="true"]:vertical {width:23px;margin:4px 0;background:transparent;}
QScrollBar[accentScroll="true"]::handle:vertical {background:#9e79ed;border-radius:4px;margin:0 8px;min-height:32px;}
QScrollBar[accentScroll="true"]::handle:vertical:hover {background:#8255e7;}
QScrollBar[accentScroll="true"]::handle:vertical:pressed {background:#7044d0;}
QScrollBar::handle:vertical {background:#514765;border-radius:4px;min-height:28px;} QScrollBar::handle:vertical:hover {background:#79649f;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:none;}
QScrollBar:horizontal {background:transparent;height:9px;margin:3px;}
QScrollBar::handle:horizontal {background:#514765;border-radius:4px;min-width:28px;}
QScrollBar::handle:horizontal:hover {background:#79649f;}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
QScrollBar::add-page:horizontal,QScrollBar::sub-page:horizontal {background:none;}
QToolTip {background:#211c2e;color:#ece8f5;border:1px solid #3c324e;padding:7px 10px;font:600 12px '@UI_FONT@';}
QWidget#quickPanel {background:transparent;border:0;}
QFrame#infoCard {background:#211c2e;border:1px solid #74629a;border-radius:12px;}
QLabel#infoCardText {background:transparent;font-size:13px;color:#ece8f5;}
QToolButton#infoButton {background:transparent;border:0;padding:0;}
QPushButton#clearHotkey {background:transparent;border:1px solid #3c324e;border-radius:8px;padding:0;}
QPushButton#clearHotkey:hover {background:#403451;border-color:#9469f4;}
QPushButton#clearHotkey:pressed {background:#50406a;}
QPushButton#assignHotkey {text-align:left;padding-left:14px;}
QPushButton#monitorPickerButton {background:#30283f;color:#ece8f5;border:1px solid #3c324e;border-radius:10px;padding:0 34px 0 12px;text-align:left;min-height:36px;max-height:36px;}
QPushButton#monitorPickerButton:hover {background:#403451;border-color:#55446e;}
QMenu#monitorPickerMenu {background:transparent;color:#ece8f5;border:1px solid transparent;padding:6px;}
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
QCheckBox#replayToggle::indicator,QCheckBox#replayToggle::indicator:checked {width:44px;height:24px;image:none;background:transparent;border:0;}
QSplitter::handle {background:#15121e;width:8px;}
QFrame#sidebar {background:#191523;border:1px solid #30283e;border-radius:16px;}
QWidget#mainContent {background:transparent;}
QFrame#replayCard {background:#211c2e;border:1px solid #30283e;border-radius:12px;}
QPushButton#navButton {font-size:14px;font-weight:600;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;min-height:28px;}
QPushButton#navButton:hover {background:#2b2439;border-color:#39304a;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#35294d;border:1px solid #5b4388;color:#ffffff;}
QPushButton[themeChoice="true"] {padding:8px 11px;min-height:24px;}
QPushButton[themeChoice="true"]:checked {background:#8255e7;border:1px solid #a184f4;color:#ffffff;font-weight:600;}
"""


def style_sheet(theme="dark"):
    import tempfile
    folder = Path(tempfile.gettempdir()) / 'ClipTool-qt-theme'
    folder.mkdir(exist_ok=True)
    assets = {
        'DOWN': '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="8"><path d="M2 2L6 6L10 2" fill="none" stroke="#b9aecb" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        'MONITOR_OFF': '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect x=".7" y=".7" width="14.6" height="14.6" rx="3" fill="#ffffff" stroke="#b8aec8" stroke-width="1.4"/></svg>',
        'MONITOR_ON': '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect x=".7" y=".7" width="14.6" height="14.6" rx="3" fill="#8255e7" stroke="#8255e7" stroke-width="1.4"/><path d="M3.5 8.2L6.6 11.1L12.5 4.9" fill="none" stroke="#ffffff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    }
    if theme == 'light':
        assets['DOWN'] = assets['DOWN'].replace('#b9aecb', '#756b86')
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
QGroupBox,QTabWidget::pane {border-color:#ded4ee;}
QPushButton#navButton {color:#514765;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;}
QPushButton#navButton:hover {background:#eeeaf4;border-color:#ded8e9;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#e8e0f7;border:1px solid #c9b8ec;color:#302044;}
QPushButton[themeChoice="true"] {padding:8px 11px;min-height:24px;background:#f0edf6;color:#292337;border:1px solid #ded8e9;}
QPushButton[themeChoice="true"]:checked {background:#8255e7;border:1px solid #8c5bea;color:#ffffff;font-weight:600;}
QFrame#libraryHeader,QFrame#quickTopCard,QFrame#libraryInfoCard,QFrame#libraryListCard,QFrame#libraryEditorCard,QWidget#videoHostCard,QFrame#libraryControlCard {background:#ffffff;border:1px solid #ded8e9;border-radius:16px;}
QGroupBox#indicatorSettingsBox {background:#faf8fd;border:1px solid #e7e0f0;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#efedf2;border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] {background:rgba(239,237,242,205);border-color:#d7d3dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] QComboBox:disabled, QGroupBox#recordSettingsBox[locked="true"] QPushButton#monitorPickerButton:disabled {background:#e6e3e9;border-color:#d8d4dd;color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#recordSettingsBox[locked="true"] QLabel {color:#a6a1ad;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#d9d5df;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#b9b4c1;}
QPushButton#monitorPickerButton {background:#f0edf6;color:#292337;border:1px solid #ded8e9;border-radius:10px;padding:0 34px 0 12px;text-align:left;min-height:36px;max-height:36px;}
QPushButton#monitorPickerButton:hover {background:#e7e0f1;border-color:#cfc3e1;}
QCheckBox#monitorCheck {color:#292337;background:transparent;}
QPushButton#ghostButton {background:transparent;border:1px solid #ded8e9;color:#514765;}
QPushButton#ghostButton:hover {background:#eeeaf4;border-color:#cfc3e1;}
QPushButton#ghostButton[accent="true"] {background:#8255e7;border:1px solid #8c5bea;color:#ffffff;font-weight:600;}
QPushButton#ghostButton[accent="true"]:hover {background:#9469f4;}

"""
    else:
        result += """
QFrame#sidebar {background:#191523;border:1px solid #30283e;border-radius:16px;}
QFrame#replayCard {background:#211c2e;border:1px solid #30283e;border-radius:12px;}
QGroupBox#indicatorSettingsBox {background:#211c2e;border:1px solid #3a304a;}
QGroupBox#indicatorSettingsBox[locked="true"] {background:#292533;border-color:#40394b;color:#8f899b;}
QGroupBox#recordSettingsBox[locked="true"] {background:rgba(41,37,51,205);border-color:#40394b;color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QComboBox {background:#332f3b;border-color:#484252;color:#8f899b;}
QGroupBox#recordSettingsBox[locked="true"] QComboBox:disabled, QGroupBox#recordSettingsBox[locked="true"] QPushButton#monitorPickerButton:disabled {background:#332f3b;border-color:#484252;color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QLabel {color:#8f899b;}
QGroupBox#recordSettingsBox[locked="true"] QLabel {color:#8f899b;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::groove:horizontal {background:#484252;}
QGroupBox#indicatorSettingsBox[locked="true"] QSlider::handle:horizontal {background:#777181;}
QPushButton#navButton {color:#c9c1d8;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;}
QPushButton#navButton:hover {background:#2b2439;border-color:#39304a;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#35294d;border:1px solid #5b4388;color:#ffffff;}
"""
    header_top, header_bottom, surface, edge, track = (
        ('#f9f4ff', '#e9dcff', '#ffffff', '#d6c6ef', '#ece4f7') if theme == 'light'
        else ('#3c2b59', '#2b2140', '#211b32', '#504065', '#191424')
    )
    library_text, library_hover, library_pressed = (
        ('#302044', '#eee5fc', '#ded3f4') if theme == 'light'
        else ('#ece8f5', '#403451', '#50406a')
    )
    result += f"""
QWidget#quickPanel QFrame#quickTopCard {{
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {header_top},stop:1 {header_bottom});
    border:1px solid {edge};border-radius:14px;
}}
QWidget#quickPanel QFrame#quickAudioCard {{
    background:{surface};border:1px solid {edge};border-radius:12px;
}}
QWidget#quickPanel QLabel#quickBrandLabel {{
    qproperty-alignment:AlignLeft; margin:0; padding:0;
}}
QWidget#quickPanel QTabWidget::pane {{background:{surface};border:1px solid {edge};border-radius:12px;}}
QWidget#quickPanel QTabBar::tab {{background:{track};min-width:102px;padding:5px 9px;margin:0 2px 3px;}}
QWidget#quickPanel QTabBar::tab:hover:!selected {{border:1px solid {edge};padding:4px 8px;}}
QWidget#quickPanel QTabBar::tab:selected {{
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #9669f0,stop:1 #7745d0);
    color:white;
}}
QPushButton#openLibraryButton {{
    background:{surface};color:{library_text};border:1px solid {edge};font-weight:700;
}}
QPushButton#openLibraryButton:hover {{background:{library_hover};}}
QPushButton#openLibraryButton:pressed {{background:{library_pressed};}}
"""
    for key, data in assets.items():
        file = folder / (key + '.svg')
        file.write_text(data, encoding='utf-8')
        result = result.replace('@' + key + '@', file.as_posix())
    return (result + glass.style(theme)).replace('@UI_FONT@', UI_FONT)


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


class SettingDivider(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)

    def paintEvent(self, event):
        painter = G.QPainter(self)
        pen = G.QPen(G.QColor('#e0e0e8' if glass.is_light() else '#53366b'))
        pen.setCosmetic(True)
        pen.setWidth(max(1, round(2 * self.devicePixelRatioF())))
        painter.setPen(pen)
        y = self.height() / 2
        painter.drawLine(C.QPointF(0, y), C.QPointF(self.width(), y))
        painter.end()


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

    def hide_row_of(self, field):
        """Скрыть строку целиком (подпись и поле), например выбор монитора, когда он один."""
        r = self.getItemPosition(self.indexOf(field))[0]
        for col in (0, 1):
            item = self.itemAtPosition(r, col)
            if item is not None and item.widget() is not None:
                item.widget().setVisible(False)

    def add_divider(self):
        divider = SettingDivider()
        self.addRow(divider)
        return divider

    def addRow(self, *args, trailing_width=None):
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
            if trailing_width is None:
                self.addWidget(field, row, 1)
            else:
                field.setMaximumWidth(trailing_width)
                trailing = W.QHBoxLayout()
                trailing.setContentsMargins(0, 0, 0, 0)
                trailing.setSpacing(0)
                trailing.addStretch()
                trailing.addWidget(field, 1)
                self.addLayout(trailing, row, 1)
        elif isinstance(field, W.QLayout):
            self.addLayout(field, row, 1)
        else:
            raise TypeError(f"Unsupported form field: {type(field).__name__}")


class InfoButton(W.QToolButton):
    """Shows contextual help when hovered."""
    def __init__(self, text, parent=None, *, lower=False):
        super().__init__(parent)
        self.setObjectName('infoButton')
        self.setFixedSize(20, 20)
        self.setAccessibleName(text)
        self._tip_text = str(text)
        self._lower = lower
        self.setAttribute(C.Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        self._hover_timer = C.QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(280)
        self._hover_timer.timeout.connect(self._show_hover_tip)
        self._tip = W.QFrame(self, C.Qt.WindowType.ToolTip | C.Qt.WindowType.FramelessWindowHint | C.Qt.WindowType.NoDropShadowWindowHint)
        self._tip.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tip.setAttribute(C.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._tip.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        outer_layout = W.QVBoxLayout(self._tip)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSizeConstraint(W.QLayout.SizeConstraint.SetFixedSize)
        card = W.QFrame(self._tip)
        card.setObjectName('infoCard')
        outer_layout.addWidget(card)
        tip_layout = W.QVBoxLayout(card)
        tip_layout.setContentsMargins(14, 11, 14, 11)
        self._tip_label = W.QLabel(self._tip_text)
        self._tip_label.setObjectName('infoCardText')
        self._tip_label.setWordWrap(True)
        self._tip_label.setFixedWidth(244)
        tip_layout.addWidget(self._tip_label)
        tip_layout.setSizeConstraint(W.QLayout.SizeConstraint.SetFixedSize)

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        if self._lower:
            painter.translate(0, 1.5)
        light = self.palette().color(G.QPalette.ColorRole.Window).lightness() > 127
        ink, fill = ('#6941bb', '#eee7fb') if light else ('#d6c3ff', '#3b2d57')
        if self.underMouse():
            fill = '#dfd0fa' if light else '#503973'
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.setBrush(G.QColor(fill))
        painter.drawEllipse(C.QRectF(1, 1, 18, 18))
        painter.setBrush(G.QColor(ink))
        painter.drawEllipse(C.QRectF(9, 5, 2, 2))
        painter.drawRoundedRect(C.QRectF(9, 8.5, 2, 6), 1, 1)
        painter.end()

    def enterEvent(self, event):
        self._hover_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hide_tip()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self._hide_tip()
        super().hideEvent(event)

    def _hide_tip(self):
        self._hover_timer.stop()
        self._tip.hide()

    def _show_hover_tip(self):
        if not self.underMouse():
            return
        self._tip_label.setText(self._tip_text)
        self._tip.adjustSize()
        pos = self.mapToGlobal(C.QPoint(0, self.height() + 8))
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


class AccentScrollBar(W.QScrollBar):
    def __init__(self, parent):
        super().__init__(C.Qt.Orientation.Vertical, parent)
        self.setProperty('accentScroll', True)

    def paintEvent(self, event):
        if self.maximum() <= self.minimum():
            return
        option = W.QStyleOptionSlider()
        self.initStyleOption(option)
        thumb = self.style().subControlRect(
            W.QStyle.ComplexControl.CC_ScrollBar, option,
            W.QStyle.SubControl.SC_ScrollBarSlider, self,
        )
        if thumb.isEmpty():
            return
        pill = C.QRectF((self.width() - 7) / 2, thumb.y(), 7, thumb.height())
        color = '#7044d0' if self.isSliderDown() else '#8255e7' if self.underMouse() else '#9e79ed'
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.setBrush(G.QColor(color))
        painter.drawRoundedRect(pill, 3.5, 3.5)
        painter.end()


class SettingsEdgeFade(W.QWidget):
    def __init__(self, area, top, *, blur=True):
        super().__init__(area.viewport())
        self._area = area
        self._top = top
        self._blur = blur
        self._strength = 0.0
        self.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_strength(self, strength):
        self._strength = strength
        if strength <= 0:
            self.hide()
        else:
            if self.isHidden():
                self.show()
                self.raise_()
            self.update()

    def _gradient(self, stops):
        edge, inside = (0, self.height()) if self._top else (self.height(), 0)
        gradient = G.QLinearGradient(0, edge, 0, inside)
        for offset, alpha in stops:
            gradient.setColorAt(offset, G.QColor(0, 0, 0, alpha))
        return gradient

    def paintEvent(self, event):
        page = self._area.widget()
        if page is None or self._strength <= 0 or self.size().isEmpty():
            return

        # Sample only the edge strip. Match the glass underneath, including
        # the highlight in the corner, instead of painting a flat rectangle.
        window = self.window()
        layer = getattr(getattr(window, 'artwork', None), 'layer', None)
        ratio = self.devicePixelRatioF()
        size = (C.QSizeF(self.size()) * ratio).toSize()
        fmt = G.QImage.Format.Format_ARGB32_Premultiplied
        backdrop = G.QImage(size, fmt)
        backdrop.setDevicePixelRatio(ratio)
        backdrop.fill(W.QApplication.palette().color(G.QPalette.ColorRole.Window))
        if layer is not None:
            painter = G.QPainter(backdrop)
            painter.drawPixmap(-self.mapTo(window, C.QPoint()), layer)
            painter.end()

        if self._blur:
            sample = backdrop.copy()
            source = C.QRect(page.mapFrom(self.parentWidget(), self.pos()), self.size())
            page.render(sample, C.QPoint(), G.QRegion(source), W.QWidget.RenderFlag.DrawChildren)
            small = sample.scaled(max(1, self.width() // 5), max(1, self.height() // 5),
                                  mode=C.Qt.TransformationMode.SmoothTransformation)
            # Let the outermost pixels match the background exactly.
            mask = G.QPainter(small)
            mask.scale(small.width() / (ratio * self.width()), small.height() / (ratio * self.height()))
            mask.setCompositionMode(G.QPainter.CompositionMode.CompositionMode_DestinationIn)
            mask.fillRect(self.rect(), self._gradient(((0, 0), (.1, 0), (.38, 155), (.7, 255), (1, 255))))
            mask.end()
            painter = G.QPainter(backdrop)
            painter.setRenderHint(G.QPainter.RenderHint.SmoothPixmapTransform)
            painter.setOpacity(.72)
            painter.drawImage(self.rect(), small)
            painter.end()

        falloff = (((0, 255), (.22, 243), (.55, 121), (.82, 23), (1, 0)) if self._blur
                   else ((0, 255), (.63, 92), (1, 0)))
        painter = G.QPainter(backdrop)
        painter.setCompositionMode(G.QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.fillRect(self.rect(), self._gradient(falloff))
        painter.end()

        painter = G.QPainter(self)
        painter.setOpacity(self._strength)
        painter.drawImage(self.rect(), backdrop)
        painter.end()


class SettingsScrollArea(W.QScrollArea):
    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        # Horizontal scrolling is disabled. Reserve room for the widest form.
        if self.widget() is not None:
            width = self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
            hint.setWidth(max(hint.width(), width))
        return hint

    def __init__(self, *, blur=True):
        super().__init__()
        self._top_fade = SettingsEdgeFade(self, True, blur=blur)
        self._bottom_fade = SettingsEdgeFade(self, False, blur=blur)
        self.setVerticalScrollBar(AccentScrollBar(self))
        bar = self.verticalScrollBar()
        self._wheel_scroll = C.QPropertyAnimation(bar, b'value', self)
        self._wheel_scroll.setDuration(145)
        self._wheel_scroll.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        bar.sliderPressed.connect(self._wheel_scroll.stop)
        bar.actionTriggered.connect(self._wheel_scroll.stop)
        bar.rangeChanged.connect(self._wheel_scroll.stop)
        bar.valueChanged.connect(self._layout_fades)
        bar.rangeChanged.connect(self._layout_fades)
        self.viewport().installEventFilter(self)

    def wheelEvent(self, event):
        bar = self.verticalScrollBar()
        motion = self._wheel_scroll
        delta = event.angleDelta().y()
        if (event.pixelDelta().y() or event.phase() != C.Qt.ScrollPhase.NoScrollPhase
                or not delta or bar.isSliderDown() or bar.maximum() <= bar.minimum()):
            motion.stop()
            return super().wheelEvent(event)

        lines = W.QApplication.wheelScrollLines()
        step = bar.pageStep() if lines < 0 else min(bar.pageStep(), lines * SETTINGS_CONTROL_HEIGHT)
        current = bar.value()
        running = motion.state() == C.QAbstractAnimation.State.Running
        # Accumulate fast notches, but reverse immediately at the visible position.
        origin = motion.endValue() if running and (motion.endValue() - current) * delta < 0 else current
        target = max(bar.minimum(), min(origin - round(delta * step / 120), bar.maximum()))
        if not running or target != motion.endValue():
            motion.stop()
            if target != current:
                motion.setStartValue(current)
                motion.setEndValue(target)
                motion.start()
        event.accept()

    def hideEvent(self, event):
        self._wheel_scroll.stop()
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.viewport() and event.type() in (
                C.QEvent.Type.Resize, C.QEvent.Type.PaletteChange, C.QEvent.Type.StyleChange):
            self._layout_fades()
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._layout_fades()

    def _layout_fades(self, *_):
        viewport = self.viewport()
        height = min(48, viewport.height() // 5)
        bar = self.verticalScrollBar()
        edges = (
            (self._top_fade, 0, bar.value() - bar.minimum()),
            (self._bottom_fade, viewport.height() - height, bar.maximum() - bar.value()),
        )
        for fade, y, distance in edges:
            fade.setGeometry(0, y, viewport.width(), height)
            # Tie the transition to the actual scroll position, also during a drag.
            reveal = min(1.0, max(0, distance) / max(1, height * .6))
            fade.set_strength(reveal * reveal * (3 - 2 * reveal))


def configure_rounded_dropdown(popup):
    popup.setWindowFlag(C.Qt.WindowType.FramelessWindowHint, True)
    popup.setWindowFlag(C.Qt.WindowType.NoDropShadowWindowHint, True)
    popup.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)


def paint_dropdown_background(popup):
    light = W.QApplication.palette().color(G.QPalette.ColorRole.Window).lightness() > 127
    painter = G.QPainter(popup)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    painter.setBrush(G.QColor('#ffffff' if light else '#252032'))
    painter.setPen(G.QPen(G.QColor('#d8d0e4' if light else '#514465'), 1))
    painter.drawRoundedRect(C.QRectF(popup.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 9, 9)
    painter.end()


def align_popup_right(anchor, popup):
    area = anchor.screen().availableGeometry()
    right = anchor.mapToGlobal(C.QPoint(anchor.width(), 0)).x()
    x = max(area.left(), min(right, area.right() + 1) - popup.width())
    popup.move(x, popup.y())


def place_popup_with_gap(anchor, popup):
    area = anchor.screen().availableGeometry()
    top = anchor.mapToGlobal(C.QPoint()).y()
    below = top + anchor.height() + 5
    above = top - popup.height() - 5
    candidates = (above, below) if popup.y() < top else (below, above)
    for y in candidates:
        if area.top() <= y and y + popup.height() <= area.bottom() + 1:
            popup.move(popup.x(), y)
            break


class ChoiceList(W.QListView):
    def __init__(self, parent):
        super().__init__(parent)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBar(AccentScrollBar(self))
        self.motion = C.QPropertyAnimation(self.verticalScrollBar(), b'value', self)
        self.motion.setDuration(125)
        self.motion.setEasingCurve(C.QEasingCurve.Type.OutCubic)

    def wheelEvent(self, event):
        bar = self.verticalScrollBar()
        delta = event.angleDelta().y()
        if event.pixelDelta().y() or not delta:
            self.motion.stop()
            return super().wheelEvent(event)
        step = max(1, self.sizeHintForRow(0)) * 2
        origin = bar.value()
        if self.motion.state() == C.QAbstractAnimation.State.Running:
            pending = self.motion.endValue()
            if (pending - origin) * delta < 0:
                origin = pending
        target = max(bar.minimum(), min(bar.maximum(), origin - round(delta * step / 120)))
        self.motion.stop()
        self.motion.setStartValue(bar.value())
        self.motion.setEndValue(target)
        self.motion.start()
        event.accept()

    def hideEvent(self, event):
        self.motion.stop()
        super().hideEvent(event)


class DetailCombo(W.QComboBox):
    def __init__(self, parent=None, *, tooltips=True):
        super().__init__(parent)
        self.setProperty('animatedArrow', True)
        self._keyboard_focus_ring = False
        self._arrow_angle = 0.0
        self._arrow_animation = C.QVariantAnimation(self)
        self._arrow_animation.setDuration(170)
        self._arrow_animation.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
        self._arrow_animation.valueChanged.connect(self._set_arrow_angle)
        view = ChoiceList(self)
        view.setUniformItemSizes(True)
        # Do not let the popup auto-scroll when the pointer rests near its edge.
        view.setMouseTracking(False)
        view.setAutoScroll(False)
        view.setAutoScrollMargin(0)
        view.viewport().setMouseTracking(False)
        view.setSpacing(0)
        view.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setTextElideMode(C.Qt.TextElideMode.ElideRight)
        view.verticalScrollBar().sliderPressed.connect(view.motion.stop)
        self.setView(view)
        popup = view.window()
        popup.setObjectName('detailComboPopup')
        configure_rounded_dropdown(popup)
        self._popup = popup
        self._pressed_choice = None
        popup.installEventFilter(self)
        view.installEventFilter(self)
        view.viewport().installEventFilter(self)
        self.setMaxVisibleItems(7)
        self.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        self.currentTextChanged.connect(self.setToolTip)

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is getattr(self, '_popup', None):
            if kind == C.QEvent.Type.Paint:
                paint_dropdown_background(obj)
                return True
            if kind in (C.QEvent.Type.Show, C.QEvent.Type.Hide):
                self._pressed_choice = None
                animation = self._arrow_animation
                animation.stop()
                animation.setStartValue(self._arrow_angle)
                animation.setEndValue(90.0 if kind == C.QEvent.Type.Show else 0.0)
                animation.start()
        if kind in (C.QEvent.Type.MouseButtonPress, C.QEvent.Type.MouseButtonRelease):
            if getattr(self, '_popup', None) is not None and self._popup.isVisible():
                view = self.view()
                viewport = view.viewport()
                if event.button() == C.Qt.MouseButton.LeftButton:
                    if kind == C.QEvent.Type.MouseButtonPress and obj is viewport:
                        self._keyboard_focus_ring = False
                        index = view.indexAt(event.position().toPoint())
                        self._pressed_choice = C.QPersistentModelIndex(index) if index.isValid() else None
                    elif kind == C.QEvent.Type.MouseButtonRelease and self._pressed_choice is not None:
                        pressed, self._pressed_choice = self._pressed_choice, None
                        pos = viewport.mapFromGlobal(event.globalPosition().toPoint())
                        if not viewport.rect().contains(pos) or view.indexAt(pos) != pressed:
                            self.hidePopup()
                            event.accept()
                            return True
        return super().eventFilter(obj, event)

    def _set_arrow_angle(self, angle):
        self._arrow_angle = angle
        self.update()

    def focusInEvent(self, event):
        if event.reason() != C.Qt.FocusReason.PopupFocusReason:
            self._keyboard_focus_ring = event.reason() in (
                C.Qt.FocusReason.TabFocusReason, C.Qt.FocusReason.BacktabFocusReason,
                C.Qt.FocusReason.ShortcutFocusReason,
            )
        super().focusInEvent(event)

    def mousePressEvent(self, event):
        self._keyboard_focus_ring = False
        self.update()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        self._keyboard_focus_ring = True
        self.update()
        super().keyPressEvent(event)

    def paintEvent(self, event):
        option = W.QStyleOptionComboBox()
        self.initStyleOption(option)
        if not self._keyboard_focus_ring:
            option.state &= ~W.QStyle.StateFlag.State_HasFocus
        if self.isEditable() or not option.currentIcon.isNull():
            super().paintEvent(event)
        else:
            field = self.style().subControlRect(W.QStyle.ComplexControl.CC_ComboBox, option,
                                                W.QStyle.SubControl.SC_ComboBoxEditField, self)
            option.currentText = self.fontMetrics().elidedText(
                option.currentText, C.Qt.TextElideMode.ElideRight, max(0, field.width() - 6))
            brush = W.QStylePainter(self)
            brush.drawComplexControl(W.QStyle.ComplexControl.CC_ComboBox, option)
            brush.drawControl(W.QStyle.ControlElement.CE_ComboBoxLabel, option)
            brush.end()
        arrow = self.style().subControlRect(
            W.QStyle.ComplexControl.CC_ComboBox, option, W.QStyle.SubControl.SC_ComboBoxArrow, self
        )
        painter = G.QPainter(self)
        glass.draw_chevron(painter, C.QRectF(arrow).center(), self._arrow_angle, self.isEnabled())
        if self.property('inlineVideo') and self._keyboard_focus_ring and self.hasFocus() and not self._popup.isVisible():
            painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
            painter.setPen(G.QPen(G.QColor('#9b74e8' if glass.is_light() else '#ad76f1'), 1))
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(C.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 9, 9)
        painter.end()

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
        compact = self.window().objectName() == 'quickPanel'
        self.setMaxVisibleItems(5 if compact else 7)
        if compact and view.objectName() != 'compactChoiceList':
            view.setObjectName('compactChoiceList')
            view.setStyleSheet(
                'QListView {font-size:16px;padding:3px;} '
                'QListView::item {min-height:24px;padding:2px 6px;border-radius:5px;}')
        metrics = view.fontMetrics()
        text_width = max((metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        if compact:
            width = min(max(112, text_width + 36), available)
        else:
            width = min(max(self.width(), text_width + 48), available)
            view.setMinimumWidth(width)
        super().showPopup()
        popup = view.window()
        if compact:
            popup.resize(width, popup.height())
            align_popup_right(self, popup)
        place_popup_with_gap(self, popup)



class ChevronSpinBox(W.QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = W.QStyleOptionSpinBox()
        self.initStyleOption(option)
        controls = W.QStyle.SubControl
        flags = W.QAbstractSpinBox.StepEnabledFlag
        painter = G.QPainter(self)
        for subcontrol, step, angle in (
                (controls.SC_SpinBoxUp, flags.StepUpEnabled, -90),
                (controls.SC_SpinBoxDown, flags.StepDownEnabled, 90)):
            rect = self.style().subControlRect(
                W.QStyle.ComplexControl.CC_SpinBox, option, subcontrol, self)
            glass.draw_chevron(painter, C.QRectF(rect).center(), angle,
                               self.isEnabled() and bool(option.stepEnabled & step))
        painter.end()


class NumberChoice(DetailCombo):
    """Готовые значения с ручным вводом только для длительности клипа."""
    committed = C.Signal(int)

    def __init__(self, key, value, lo, hi, *, options=None, show_units=False):
        base = key.removeprefix('rec_')
        super().__init__(tooltips=base == 'clip_seconds')
        self.setting = base
        self.show_units = show_units
        self.lo, self.hi = lo, hi
        options = core.VIDEO_OPTIONS[base] if options is None else options
        self.options = tuple(n for n in options if lo <= n <= hi)
        if base == 'clip_seconds':
            self.setEditable(True)
            self.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert)
            edit = self.lineEdit()
            edit.setValidator(G.QIntValidator(0, 10 ** len(str(hi)) - 1, edit))
            edit.setMaxLength(len(str(hi)))
            edit.setCursor(C.Qt.CursorShape.ArrowCursor)
            edit.setStyleSheet('background:transparent;border:0;padding:0;margin:0;min-height:0;')
            edit.setPlaceholderText(f'{lo}–{hi}')
            edit.editingFinished.connect(self.commit_text)
            if self.show_units:
                edit.textChanged.connect(self.update)
                edit.installEventFilter(self)
        self.setValue(value)
        self.activated.connect(self.commit)

    def setValue(self, value):
        self._value = int(value) if self.isEditable() else core.closest_video_option(value, self.options)
        options = sorted(set(self.options) | {self._value}) if self.isEditable() else self.options
        with C.QSignalBlocker(self):
            self.clear()
            for n in options:
                if self.setting == 'height':
                    text = f'{n}p'
                elif self.setting == 'bitrate_kbps':
                    text = f'{n:,}'.replace(',', '\N{NARROW NO-BREAK SPACE}')
                    if self.show_units:
                        text += ' кбит/с'
                else:
                    text = str(n)
                self.addItem(text, n)
            self.setCurrentIndex(self.findData(self._value))
        if self.isEditable():
            self.setToolTip(f'{self._value}  (можно ввести своё: {self.lo}–{self.hi})')

    def eventFilter(self, obj, event):
        if getattr(self, 'show_units', False) and obj is self.lineEdit() and event.type() in (
                C.QEvent.Type.FocusIn, C.QEvent.Type.FocusOut):
            self.update()
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        super().paintEvent(event)
        edit = self.lineEdit()
        if self.show_units and edit is not None and not edit.hasFocus() and edit.text():
            painter = G.QPainter(self)
            painter.setFont(edit.font())
            painter.setPen(G.QColor('#171925' if glass.is_light() else '#faf0ff'))
            slot = edit.geometry()
            slot.setLeft(slot.left() + edit.fontMetrics().horizontalAdvance(edit.text()) + 6)
            painter.drawText(slot, C.Qt.AlignmentFlag.AlignVCenter, 'сек')
            painter.end()

    def apply(self, n):
        previous = self._value
        n = max(self.lo, min(int(n), self.hi))
        self.setValue(n)
        if n != previous:
            self.committed.emit(n)

    def commit(self, index):
        """Выбрали пункт в выпадающем списке."""
        n = self.itemData(index)
        # Enter в поле тоже шлёт activated со старым пунктом: тогда текст в поле другой,
        # и работает commit_text
        if n is None or (self.isEditable() and self.lineEdit().text().strip() != self.itemText(index)):
            return
        self.apply(n)

    def commit_text(self):
        """Напечатали число и нажали Enter (или ушли из поля)."""
        try:
            n = int(self.lineEdit().text().strip())
        except ValueError:
            self.setValue(self._value)  # пусто или мусор: возвращаем прежнее
            return
        self.apply(n)


def recent_mp4_files(folder, cancel=None):
    entries = []
    try:
        with os.scandir(folder) as files:
            for entry in files:
                if cancel is not None and cancel.is_set():
                    return []
                if not entry.name.casefold().endswith('.mp4'):
                    continue
                try:
                    info = entry.stat()
                    if S_ISREG(info.st_mode):
                        entries.append((info.st_mtime_ns, folder / entry.name))
                except OSError:
                    continue
    except OSError:
        pass
    return sorted(entries, key=lambda x: (x[0], x[1].name.casefold()), reverse=True)


ROOT_FOLDER_ROLE = C.Qt.ItemDataRole.UserRole + 1
DELETABLE_ROOT_ROLE = C.Qt.ItemDataRole.UserRole + 5
CLIP_THUMBNAIL_ROLE = C.Qt.ItemDataRole.UserRole + 2
CLIP_MODIFIED_ROLE = C.Qt.ItemDataRole.UserRole + 3
CLIP_STAMP_ROLE = C.Qt.ItemDataRole.UserRole + 4
CLIP_FAVORITE_ROLE = C.Qt.ItemDataRole.UserRole + 6
LIBRARY_FAVORITES = 2
UNDO_FOLDER_PATTERN = re.compile(r'^\.cliptool-undo-[a-z0-9_]{8}$')
EXPORT_FOLDER_PATTERN = re.compile(r'^\.cliptool-export-[a-z0-9_]{8}$')
CLIPBOARD_MOVE_FORMAT = 'application/x-qt-windows-mime;value="Preferred DropEffect"'
CLIP_ROW_HEIGHT = 57
THUMBNAIL_WIDTH = 144
THUMBNAIL_HEIGHT = 84
PREVIEW_WIDTH = 1920
PREVIEW_HEIGHT = 1080


def preview_size(native_size):
    if native_size.width() <= PREVIEW_WIDTH and native_size.height() <= PREVIEW_HEIGHT:
        return native_size
    return native_size.scaled(PREVIEW_WIDTH, PREVIEW_HEIGHT, C.Qt.AspectRatioMode.KeepAspectRatio)


def compact_preview(image):
    size = preview_size(image.size())
    return image if size == image.size() else image.scaled(
        size, C.Qt.AspectRatioMode.IgnoreAspectRatio, C.Qt.TransformationMode.SmoothTransformation)


class LibraryItemDelegate(W.QStyledItemDelegate):
    def paint(self, painter, option, index):
        view = self.parent()
        painter.save()
        if index.data(C.Qt.ItemDataRole.UserRole) in view.cut_paths:
            painter.setOpacity(.52)
        modified = index.data(CLIP_MODIFIED_ROLE)
        if modified is None:
            self._paint_folder(painter, option, index, view)
        else:
            self._paint_clip(painter, option, index, modified, view)
        if index == view.drop_index:
            painter.save()
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            painter.setPen(G.QPen(G.QColor('#9e79ed'), 2))
            painter.drawRoundedRect(option.rect.adjusted(1, 1, -2, -2), 5, 5)
            painter.restore()

        painter.restore()
        if index.data(ROOT_FOLDER_ROLE) and not index.data(DELETABLE_ROOT_ROLE):
            return
        if index == view.hover_index or option.state & W.QStyle.StateFlag.State_Selected:
            cursor = view.viewport().mapFromGlobal(G.QCursor.pos())
            if modified is not None:
                star_rect = view.favorite_rect(option.rect)
                self._paint_star(painter, star_rect, index.data(CLIP_FAVORITE_ROLE),
                                 hovered=star_rect.contains(cursor))
            rect = view.delete_rect(option.rect)
            color = G.QColor(_PICKER_ARROW_COLOR)
            if rect.contains(cursor):
                color = G.QColor('#d65372')
            painter.save()
            painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
            painter.translate(C.QRectF(rect).center())
            painter.setPen(G.QPen(color, 1.4, C.Qt.PenStyle.SolidLine, C.Qt.PenCapStyle.RoundCap))
            painter.drawLine(C.QPointF(-6, -4), C.QPointF(6, -4))
            painter.drawLine(C.QPointF(-2, -6), C.QPointF(2, -6))
            painter.drawPolyline([C.QPointF(-4, -4), C.QPointF(-3.5, 6),
                                  C.QPointF(3.5, 6), C.QPointF(4, -4)])
            painter.restore()

    @staticmethod
    def _paint_star(painter, rect, favorite, *, hovered):
        points = ((0, -7), (2, -2.2), (7, -2.2), (3.2, 1),
                  (4.4, 6), (0, 3.2), (-4.4, 6), (-3.2, 1), (-7, -2.2), (-2, -2.2))
        painter.save()
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.translate(C.QRectF(rect).center())
        color = G.QColor('#f2b832' if favorite or hovered else _PICKER_ARROW_COLOR)
        pen = G.QPen(color, 1.2)
        pen.setJoinStyle(C.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(color if favorite else C.Qt.BrushStyle.NoBrush)
        painter.drawPolygon(G.QPolygonF([C.QPointF(x, y) for x, y in points]))
        painter.restore()

    def _paint_folder(self, painter, option, index, view):
        item = W.QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        name = item.text
        item.text = ''
        view.style().drawControl(W.QStyle.ControlElement.CE_ItemViewItem, item, painter, view)
        text_rect = option.rect.adjusted(10, 0, -8, 0)
        if not index.data(ROOT_FOLDER_ROLE) or index.data(DELETABLE_ROOT_ROLE):
            text_rect.setRight(view.delete_rect(option.rect).left() - 6)
        painter.save()
        painter.setFont(ui_font(16))
        painter.setPen(G.QColor('#171925' if glass.is_light() else '#faf0ff'))
        visible_name = painter.fontMetrics().elidedText(name, C.Qt.TextElideMode.ElideRight, text_rect.width())
        painter.drawText(text_rect, C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter, visible_name)
        painter.restore()

    def _paint_clip(self, painter, option, index, modified, view):
        item = W.QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        title, thumbnail = item.text, G.QIcon(item.icon)
        item.text = ''
        item.icon = G.QIcon()
        view.style().drawControl(W.QStyle.ControlElement.CE_ItemViewItem, item, painter, view)
        row = option.rect
        thumb = C.QRect(row.left() + 8, row.center().y() - 21, 72, 42)
        text_end = view.favorite_rect(row).left() - 5
        x = thumb.right() + 9
        if text_end - x < 42:
            # Keep both actions clear of the preview in a narrow split pane.
            x = thumb.left()
        elif index.data(CLIP_THUMBNAIL_ROLE):
            thumbnail.paint(painter, thumb)
        else:
            painter.save()
            painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
            painter.setPen(C.Qt.PenStyle.NoPen)
            painter.setBrush(G.QColor('#eeebf7' if glass.is_light() else '#352348'))
            painter.drawRoundedRect(thumb, 6, 6)
            thumbnail.paint(painter, C.QRect(thumb.center() - C.QPoint(11, 11), C.QSize(22, 22)))
            painter.restore()
        width = max(0, text_end - x)
        painter.save()
        painter.setClipRect(row)
        font = ui_font(16, G.QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(G.QColor('#171925' if glass.is_light() else '#faf0ff'))
        painter.drawText(C.QRect(x, row.center().y() - 17, width, 20), C.Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(title, C.Qt.TextElideMode.ElideRight, width))
        font.setPixelSize(14)
        font.setWeight(G.QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(G.QColor('#726583' if glass.is_light() else '#cbb4db'))
        painter.drawText(C.QRect(x, row.center().y() + 3, width, 19), C.Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(modified, C.Qt.TextElideMode.ElideRight, width))
        painter.restore()



class DragList(W.QListWidget):
    deleteRequested = C.Signal(object)
    favoriteRequested = C.Signal(object)
    pathsDropped = C.Signal(list, object)
    focused = C.Signal()
    commandRequested = C.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty('libraryList', True)
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBar(AccentScrollBar(self))
        self.setTextElideMode(C.Qt.TextElideMode.ElideRight)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setUniformItemSizes(True)
        self.setSpacing(2)
        self.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setMouseTracking(True)
        self.cut_paths = set()
        self.hover_index = C.QPersistentModelIndex()
        self.drop_index = C.QPersistentModelIndex()
        self._delete_press = None
        self._favorite_press = None
        self._drag_scroll = C.QTimer(self)
        self._drag_scroll.setInterval(55)
        self._drag_scroll.timeout.connect(self._scroll_during_drag)
        self.setItemDelegate(LibraryItemDelegate(self))
        bar = self.verticalScrollBar()
        self._wheel_scroll = C.QPropertyAnimation(bar, b'value', self)
        self._wheel_scroll.setDuration(145)
        self._wheel_scroll.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        self._folder_trash = None
        bar.valueChanged.connect(self._update_hover)
        bar.sliderPressed.connect(self._wheel_scroll.stop)
        bar.actionTriggered.connect(self._wheel_scroll.stop)
        bar.rangeChanged.connect(self._wheel_scroll.stop)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if (event.pixelDelta().y() or event.phase() != C.Qt.ScrollPhase.NoScrollPhase
                or not delta or not self.count()):
            self._wheel_scroll.stop()
            return super().wheelEvent(event)
        bar = self.verticalScrollBar()
        lines = W.QApplication.wheelScrollLines()
        step = (self.sizeHintForRow(0) + 2 * self.spacing()) * lines
        if lines < 0:
            step = bar.pageStep()
        animation = self._wheel_scroll
        running = animation.state() == C.QAbstractAnimation.State.Running
        origin = bar.value()
        if running:
            if (animation.endValue() - origin) * delta < 0:
                origin = animation.endValue()
            else:
                animation.stop()
        target = max(bar.minimum(), min(origin - round(delta * step / 120), bar.maximum()))
        if target != origin:
            animation.stop()
            animation.setStartValue(bar.value())
            animation.setEndValue(target)
            animation.start()
        event.accept()

    def delete_rect(self, row):
        if self.objectName() == 'libraryFolders':
            # A long folder name can make the item rect wider than the viewport.
            right = min(row.right(), self.viewport().rect().right())
            return C.QRect(right - 29, row.center().y() - 10, 24, 24)
        return C.QRect(row.right() - 29, row.center().y() - 12, 24, 24)

    def favorite_rect(self, row):
        return self.delete_rect(row).translated(-24, 0)

    def _favorite_at(self, pos):
        item = self.itemAt(pos)
        if (item and item.data(CLIP_MODIFIED_ROLE) is not None
                and self.favorite_rect(self.visualItemRect(item)).contains(pos)):
            return item
        return None

    def enable_folder_trash(self):
        button = W.QToolButton(self.viewport())
        button.setObjectName('folderTrashOverlay')
        button.setAccessibleName('Удалить папку')
        button.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        button.setStyleSheet('QToolButton#folderTrashOverlay {background:transparent; border:0; padding:0; min-height:0;}')
        button.clicked.connect(self._click_folder_trash)
        button.hide()
        self._folder_trash = button
        self.currentItemChanged.connect(self._position_folder_trash)

    def _position_folder_trash(self, *_):
        button = self._folder_trash
        if button is None or button.isDown():
            return
        index = C.QModelIndex(self.hover_index) if self.hover_index.isValid() else self.currentIndex()
        rect = self.visualRect(index)
        deletable = index.isValid() and (not index.data(ROOT_FOLDER_ROLE) or index.data(DELETABLE_ROOT_ROLE))
        if deletable and rect.intersects(self.viewport().rect()):
            button.setGeometry(self.delete_rect(rect).intersected(rect))
            button.show()
            button.raise_()
        else:
            button.hide()

    def _click_folder_trash(self):
        item = self._delete_at(self._folder_trash.geometry().center())
        if item is not None:
            self.deleteRequested.emit(item)

    def _delete_at(self, pos):
        item = self.itemAt(pos)
        if (item and (not item.data(ROOT_FOLDER_ROLE) or item.data(DELETABLE_ROOT_ROLE))
                and self.delete_rect(self.visualItemRect(item)).contains(pos)):
            return item
        return None

    def _update_hover(self, *_):
        viewport = self.viewport()
        index = self.indexAt(viewport.mapFromGlobal(G.QCursor.pos())) if viewport.underMouse() else C.QModelIndex()
        self.hover_index = C.QPersistentModelIndex(index)
        self._position_folder_trash()
        viewport.update()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focused.emit()

    def selectionCommand(self, index, event=None):
        if not index.isValid() and isinstance(event, G.QMouseEvent):
            return C.QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    def viewportEvent(self, event):
        if event.type() == C.QEvent.Type.Leave:
            self.hover_index = C.QPersistentModelIndex()
            self._position_folder_trash()
            self.viewport().update()
        elif event.type() in (C.QEvent.Type.MouseMove, C.QEvent.Type.ToolTip):
            pos = event.position().toPoint() if event.type() == C.QEvent.Type.MouseMove else event.pos()
            self.hover_index = C.QPersistentModelIndex(self.indexAt(pos))
            self._position_folder_trash()
            self.viewport().update()
            if event.type() == C.QEvent.Type.ToolTip and self._delete_at(pos):
                W.QToolTip.showText(event.globalPos(), 'Удалить', self.viewport())
                return True
            if event.type() == C.QEvent.Type.ToolTip and (item := self._favorite_at(pos)):
                text = 'Убрать из избранного' if item.data(CLIP_FAVORITE_ROLE) else 'В избранное'
                W.QToolTip.showText(event.globalPos(), text, self.viewport())
                return True
        return super().viewportEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_folder_trash()

    def mousePressEvent(self, event):
        self._wheel_scroll.stop()
        pos = event.position().toPoint()
        self._delete_press = None
        self._favorite_press = None
        if event.button() == C.Qt.MouseButton.LeftButton:
            favorite = self._favorite_at(pos)
            if favorite is not None:
                self._favorite_press = favorite.data(C.Qt.ItemDataRole.UserRole)
                event.accept()
                return
        item = self._delete_at(pos)
        if (event.button() == C.Qt.MouseButton.LeftButton
                and event.modifiers() == C.Qt.KeyboardModifier.NoModifier
                and item):
            event.accept()
            if self.objectName() == 'libraryFolders':
                # The folder list can refresh before release. Defer the dialog with the captured path.
                self.deleteRequested.emit(item)
            else:
                self._delete_press = item.data(C.Qt.ItemDataRole.UserRole)
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        self._wheel_scroll.stop()
        shortcuts = G.QKeySequence.StandardKey
        for key, command in ((shortcuts.Copy, 'copy'), (shortcuts.Cut, 'cut'),
                             (shortcuts.Paste, 'paste'), (shortcuts.SelectAll, 'all')):
            if event.matches(key):
                self.commandRequested.emit(command)
                return
        if event.modifiers() == C.Qt.KeyboardModifier.NoModifier:
            if event.key() in (C.Qt.Key.Key_Delete, C.Qt.Key.Key_F2):
                self.commandRequested.emit('delete' if event.key() == C.Qt.Key.Key_Delete else 'rename')
                return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._favorite_press is not None and event.button() == C.Qt.MouseButton.LeftButton:
            path, self._favorite_press = self._favorite_press, None
            item = self._favorite_at(event.position().toPoint())
            event.accept()
            if item and item.data(C.Qt.ItemDataRole.UserRole) == path:
                self.favoriteRequested.emit(item)
            return
        if self._delete_press is not None and event.button() == C.Qt.MouseButton.LeftButton:
            path = self._delete_press
            self._delete_press = None
            pos = event.position().toPoint()
            item = self._delete_at(pos)
            event.accept()
            if item and item.data(C.Qt.ItemDataRole.UserRole) == path:
                self.deleteRequested.emit(item)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if event.button() == C.Qt.MouseButton.LeftButton and (self._delete_at(pos) or self._favorite_at(pos)):
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def startDrag(self, actions):
        self._wheel_scroll.stop()
        urls = [
            C.QUrl.fromLocalFile(item.data(C.Qt.ItemDataRole.UserRole))
            for item in self.selectedItems() if not item.data(ROOT_FOLDER_ROLE)
        ]
        if not urls:
            return
        mime = C.QMimeData()
        mime.setUrls(urls)
        drag = G.QDrag(self)
        drag.setMimeData(mime)
        drag.exec(C.Qt.DropAction.CopyAction | C.Qt.DropAction.MoveAction, C.Qt.DropAction.CopyAction)

    def dragEnterEvent(self, event):
        if isinstance(event.source(), DragList) and event.mimeData().hasUrls():
            event.setDropAction(C.Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        can_drop = self._can_drop_on(event, item)
        self.drop_index = C.QPersistentModelIndex(self.indexAt(pos)) if can_drop else C.QPersistentModelIndex()
        self.viewport().update()
        if self._scroll_direction(pos):
            if not self._drag_scroll.isActive():
                self._drag_scroll.start()
        else:
            self._drag_scroll.stop()
        if can_drop:
            self.dragEnterEvent(event)
        else:
            event.ignore()

    def _can_drop_on(self, event, item):
        source = event.source()
        return (item is not None and isinstance(source, DragList) and event.mimeData().hasUrls()
                and (source is not self or item.data(ROOT_FOLDER_ROLE)))

    def dragLeaveEvent(self, event):
        self._drag_scroll.stop()
        self.drop_index = C.QPersistentModelIndex()
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._drag_scroll.stop()
        self.drop_index = C.QPersistentModelIndex()
        self.viewport().update()
        item = self.itemAt(event.position().toPoint())
        if not self._can_drop_on(event, item):
            event.ignore()
            return
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        folder = Path(item.data(C.Qt.ItemDataRole.UserRole))
        event.setDropAction(C.Qt.DropAction.MoveAction)
        event.accept()
        # Let the source view finish Qt's drag handling before repopulating either list.
        C.QTimer.singleShot(0, self, lambda: self.pathsDropped.emit(paths, folder))

    def _scroll_direction(self, pos):
        if not self.viewport().rect().contains(pos):
            return 0
        if pos.y() < self.autoScrollMargin():
            return -1
        return int(pos.y() >= self.viewport().height() - self.autoScrollMargin())

    def _scroll_during_drag(self):
        pos = self.viewport().mapFromGlobal(G.QCursor.pos())
        direction = self._scroll_direction(pos)
        if not direction:
            self._drag_scroll.stop()
            return
        bar = self.verticalScrollBar()
        row_step = max(1, self.sizeHintForRow(0) + 2 * self.spacing())
        bar.setValue(bar.value() + direction * row_step)
        self.drop_index = C.QPersistentModelIndex(self.indexAt(pos))
        self.viewport().update()


class TrimSeekBar(W.QWidget):
    """Один ползунок с тремя элементами: шарик (перемотка) и две палочки (края обрезки).

    Шарик перематывает видео и ограничен границами обрезки.
    При перемещении палочек шарик автоматически сдвигается внутрь нового диапазона.
    Пока тянешь палочку, плеер показывает кадр под ней
    (сигналы handlePressed/handleMoved/handleReleased).
    Палочки могут сойтись вплотную. Интерфейс совместим с QSlider
    (value/setValue/setRange/isSliderDown и сигналы), чтобы остальной код плеера не менялся.
    """
    valueChanged = C.Signal(int)
    rangeChanged = C.Signal(int, int)
    sliderPressed = C.Signal()
    sliderReleased = C.Signal()
    handlePressed = C.Signal(int)
    handleMoved = C.Signal(int)
    handleReleased = C.Signal()

    HANDLE_W = 12
    HANDLE_H = 18
    HIT_W = 16
    BALL_R = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self._min = 0
        self._max = 100
        self._value = 0
        self._low = 0
        self._high = 100
        self._drag = None      # 'ball' | 'low' | 'high'
        self._down = False
        self.setFixedHeight(46)
        self.setMouseTracking(True)
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)

    # --- совместимость с QSlider -------------------------------------------------
    def setTracking(self, _enabled):
        pass

    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def value(self):
        return self._value

    def isSliderDown(self):
        """True, пока тянут шарик или любую из палочек."""
        return self._down

    def setRange(self, mn, mx):
        self._min = int(mn)
        self._max = max(int(mx), int(mn))
        if self._max == self._min:
            self._drag = None
            self._down = False
        self._low = max(self._min, min(self._low, self._max))
        self._high = max(self._low, min(self._high, self._max))
        self._value = max(self._low, min(self._value, self._high))
        self.update()

    def setValue(self, v):
        v = max(self._low, min(int(v), self._high))
        if v == self._value:
            return
        self._value = v
        self.update()
        self.valueChanged.emit(v)

    # --- обрезка ----------------------------------------------------------------
    def values(self):
        return self._low, self._high

    def setValues(self, low, high):
        low = max(self._min, min(int(low), self._max))
        high = max(low, min(int(high), self._max))
        changed = (low != self._low or high != self._high)
        self._low, self._high = low, high
        # A boundary can push the playhead, but the marker preview owns seeking.
        self._value = max(low, min(self._value, high))
        self.update()
        if changed:
            self.rangeChanged.emit(self._low, self._high)

    # --- геометрия --------------------------------------------------------------
    def _groove(self):
        pad = self.HANDLE_W + 6
        # Дорожка немного шире, чтобы круглый бегунок целиком помещался внутри.
        return C.QRectF(pad, self.height() / 2 - 5, max(10, self.width() - 2 * pad), 10)

    def _x_for(self, value):
        g = self._groove()
        if self._max <= self._min:
            return g.left()
        return g.left() + (value - self._min) / (self._max - self._min) * g.width()

    def _value_for(self, x):
        g = self._groove()
        if g.width() <= 1 or self._max <= self._min:
            return self._min
        ratio = max(0.0, min(1.0, (x - g.left()) / g.width()))
        return int(round(self._min + ratio * (self._max - self._min)))

    def _hit(self, x, y):
        """Что под курсором: шарик, левая палочка, правая палочка или просто дорожка."""
        cy = self.height() / 2
        px = self._x_for(self._value)
        lx, hx = self._x_for(self._low), self._x_for(self._high)
        # Маркеры находятся над дорожкой. Их верхняя зона захвата
        # отделена по высоте от круглого бегунка, даже когда тот у самой границы.
        marker_dx = self.HIT_W / 2 + 2
        if cy - 21 <= y <= cy - 4 and min(abs(x - lx), abs(x - hx)) <= marker_dx:
            # At equal positions the two halves still allow either end to move.
            return 'low' if x < (lx + hx) / 2 else 'high'
        if (x - px) ** 2 + (y - cy) ** 2 <= (self.BALL_R + 4) ** 2:
            return 'ball'
        return 'track'

    # --- мышь -------------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() != C.Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        x, y = e.position().x(), e.position().y()
        mode = self._hit(x, y)
        self._drag = 'ball' if mode == 'track' else mode
        self._down = True
        if self._drag == 'ball':
            self.sliderPressed.emit()
        else:
            self.handlePressed.emit(self._low if self._drag == 'low' else self._high)
        self._apply(x)
        e.accept()

    def _apply(self, x):
        v = self._value_for(x)
        if self._drag == 'ball':
            # Перемотка ограничена текущими границами обрезки.
            self.setValue(max(self._low, min(v, self._high)))
        elif self._drag == 'low':
            v = min(v, self._high)
            self.setValues(v, self._high)
            self.handleMoved.emit(v)
        elif self._drag == 'high':
            v = max(v, self._low)
            self.setValues(self._low, v)
            self.handleMoved.emit(v)
        self.update()

    def mouseMoveEvent(self, e):
        x, y = e.position().x(), e.position().y()
        if self._drag is not None and (e.buttons() & C.Qt.MouseButton.LeftButton):
            self._apply(x)
            e.accept()
            return
        mode = self._hit(x, y)
        self.setCursor(C.Qt.CursorShape.SizeHorCursor if mode in ('low', 'high')
                       else C.Qt.CursorShape.PointingHandCursor)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() != C.Qt.MouseButton.LeftButton or self._drag is None:
            return super().mouseReleaseEvent(e)
        self._apply(e.position().x())
        mode = self._drag
        self._drag = None
        self._down = False
        if mode == 'ball':
            self.sliderReleased.emit()
        else:
            self.handleReleased.emit()
        self.update()
        e.accept()

    # --- рисование --------------------------------------------------------------
    def paintEvent(self, e):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        g = self._groove()
        cy = g.center().y()
        lx, hx = self._x_for(self._low), self._x_for(self._high)
        # дорожка: вне обрезки приглушённая, внутри фиолетовая
        p.setPen(C.Qt.PenStyle.NoPen)
        p.setBrush(self.palette().color(G.QPalette.ColorRole.Mid))
        p.drawRoundedRect(g, 3, 3)
        if not self.isEnabled():
            return
        if hx > lx:
            p.setBrush(G.QColor('#8255e7'))
            p.drawRoundedRect(C.QRectF(lx, g.top(), hx - lx, g.height()), 3, 3)

        for mx in (lx, hx):
            handle = C.QRectF(mx - 5, cy - 19, 10, 15)
            fill = G.QLinearGradient(handle.topLeft(), handle.bottomRight())
            fill.setColorAt(0, G.QColor('#c2a0ff'))
            fill.setColorAt(1, G.QColor('#8255e7'))
            p.setPen(G.QPen(G.QColor('#a674f4'), 1))
            p.setBrush(fill)
            p.drawRoundedRect(handle, 4, 4)
            p.setPen(G.QPen(G.QColor('#f4eaff'), 1.15))
            p.drawLine(C.QPointF(mx, handle.top() + 4), C.QPointF(mx, handle.bottom() - 3))
            p.setPen(G.QPen(G.QColor('#aa81ef'), 1))
            p.drawLine(C.QPointF(mx, cy - 4), C.QPointF(mx, cy + 7))

        # Бегунок полностью помещается в дорожку: белый центр и чёткая
        # фиолетовая обводка сохраняют контраст на любом участке полосы.
        px = self._x_for(self._value)
        r = self.BALL_R
        ball_y = cy
        p.setPen(G.QPen(G.QColor('#7040d5'), 1.8))
        p.setBrush(G.QColor('#ffffff'))
        p.drawEllipse(C.QPointF(px, ball_y), r - 0.9, r - 0.9)


class FramePreview(W.QWidget):
    """Единая поверхность для первого кадра, перемотки и обычного видео."""
    clicked = C.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = G.QImage()
        self._video_rect = C.QRectF()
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

    def set_video_rect(self, rect):
        self._video_rect = C.QRectF(rect)
        self.update()

    def set_image(self, image):
        self._image = G.QImage(image) if image is not None and not image.isNull() else G.QImage()
        self.update()

    def still(self):
        return G.QImage(self._image)

    def paintEvent(self, event):
        painter = G.QPainter(self)
        painter.fillRect(self.rect(), G.QColor('#08070c'))
        if self._image.isNull() or self.width() < 2 or self.height() < 2:
            return
        target = self._video_rect
        if target.isEmpty():
            target = _fit_rect(C.QRectF(self.rect()), self._image.size())
        painter.setRenderHint(G.QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, self._image, C.QRectF(self._image.rect()))


class VideoViewport(W.QGraphicsView):
    """Видео с зумом и перетаскиванием в большом режиме.

    Кадр рисуется внутри этого виджета, а не в отдельном окне Windows, поэтому при
    приближении он обрезается по рамке и не перекрывает кнопки."""
    clicked = C.Signal()
    layoutChanged = C.Signal()

    def __init__(self, parent=None):
        from PySide6.QtMultimediaWidgets import QGraphicsVideoItem

        super().__init__(parent)
        self.video = QGraphicsVideoItem()
        self.video.setAspectRatioMode(C.Qt.AspectRatioMode.KeepAspectRatio)
        scene = W.QGraphicsScene(self)
        scene.addItem(self.video)
        self.setScene(scene)
        self.setFrameShape(W.QFrame.Shape.NoFrame)
        self.setStyleSheet('border:none; background:#08070c;')
        self.setBackgroundBrush(G.QColor('#08070c'))
        self.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setRenderHint(G.QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        self.zoom = 1.0
        self.offset = C.QPoint(0, 0)
        self.fullscreen = False
        self._press_pos = None
        self._dragged = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_video()

    def video_canvas(self, size):
        w, h = size.width(), size.height()
        sw, sh = int(w * self.zoom), int(h * self.zoom)
        x = (w - sw) // 2 + self.offset.x()
        y = (h - sh) // 2 + self.offset.y()
        return C.QRectF(x, y, sw, sh)

    def _layout_video(self):
        size = self.viewport().size()
        if self.zoom <= 1.001:
            self.offset = C.QPoint(0, 0)
        canvas = self.video_canvas(size)
        self.scene().setSceneRect(0, 0, size.width(), size.height())
        self.video.setSize(canvas.size())
        self.video.setPos(canvas.topLeft())
        self.layoutChanged.emit()

    def set_fullscreen(self, enabled):
        self.fullscreen = bool(enabled)
        if not enabled:
            self.zoom = 1.0
            self.offset = C.QPoint(0, 0)
        self._layout_video()

    def zoom_step(self, direction, anchor):
        if not self.fullscreen:
            return
        size = self.viewport().size()
        before = self.video_canvas(size)
        zoom = max(1.0, min(4.0, self.zoom * (1.15 if direction > 0 else 1 / 1.15)))
        if zoom == self.zoom or before.isEmpty():
            return
        self.zoom = zoom
        after = self.video_canvas(size)
        x = after.x() + (anchor.x() - before.x()) * after.width() / before.width()
        y = after.y() + (anchor.y() - before.y()) * after.height() / before.height()
        self.offset += C.QPoint(round(anchor.x() - x), round(anchor.y() - y))
        self._clamp()
        self._layout_video()

    def pan(self, dx, dy):
        if not self.fullscreen or self.zoom <= 1.001:
            return
        self.offset += C.QPoint(round(dx), round(dy))
        self._clamp()
        self._layout_video()

    def _clamp(self):
        size = self.viewport().size()
        max_x = max(0, int(size.width() * (self.zoom - 1) / 2))
        max_y = max(0, int(size.height() * (self.zoom - 1) / 2))
        self.offset = C.QPoint(max(-max_x, min(max_x, self.offset.x())),
                               max(-max_y, min(max_y, self.offset.y())))

    def wheelEvent(self, event):
        step = event.angleDelta().y() or event.pixelDelta().y()
        if step and self.fullscreen:
            # The wheel may come from the crop overlay above the video.
            anchor = self.viewport().mapFromGlobal(event.globalPosition())
            self.zoom_step(1 if step > 0 else -1, anchor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._dragged = False
        event.accept()

    def mouseMoveEvent(self, event):
        if self._press_pos is not None and event.buttons() & C.Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            delta = pos - self._press_pos
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._dragged = True
                self.pan(delta.x(), delta.y())
                self._press_pos = pos
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton:
            if self._press_pos is not None and not self._dragged:
                self.clicked.emit()
            self._press_pos = None
            self._dragged = False
        event.accept()


def _fit_rect(container, native):
    """Прямоугольник в координатах container, куда реально вписывается видео
    размером native с сохранением пропорций (letterbox), по центру."""
    if native.width() <= 0 or native.height() <= 0 or container.width() <= 0 or container.height() <= 0:
        return C.QRectF(container)
    scaled = C.QSizeF(native).scaled(container.size(), C.Qt.AspectRatioMode.KeepAspectRatio)
    x = container.x() + (container.width() - scaled.width()) / 2
    y = container.y() + (container.height() - scaled.height()) / 2
    return C.QRectF(x, y, scaled.width(), scaled.height())


class CropOverlay(W.QWidget):
    """Рамка выделения кадра поверх видео, в стиле Lightshot: тянешь за угол/край,
    выбранная область обычная, снаружи — затемнение."""
    changed = C.Signal()
    clicked = C.Signal()
    panRequested = C.Signal(float, float)
    HANDLE = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setMouseTracking(True)
        self.active = False
        self.native_size = C.QSizeF(0, 0)
        self.video_rect = C.QRectF()
        self.sel = C.QRectF()
        self.pan_check = None  # callable() -> bool: True when dragging the body should pan, not move the crop
        self.wheel_forward = None  # callable(event): forwards wheel scroll to the video viewport (zoom)
        self._drag_mode = None
        self._drag_start = None
        self._sel_start = None
        self._dragged = False
        self._last_pan_pos = None

    def set_native_size(self, w, h):
        new_size = C.QSizeF(max(1, w), max(1, h))
        if (self.native_size.width(), self.native_size.height()) != (new_size.width(), new_size.height()):
            self.native_size = new_size
            self.reset_selection()
        elif self.sel.isEmpty():
            self.reset_selection()

    def reset_selection(self):
        self.sel = C.QRectF(0, 0, self.native_size.width(), self.native_size.height())
        self.changed.emit()
        self.update()

    def set_video_rect(self, rect):
        self.video_rect = C.QRectF(rect)
        self.update()

    def set_active(self, on):
        self.active = bool(on)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, not self.active)
        self.setVisible(self.active)
        self.update()

    def _scale(self):
        if self.video_rect.width() <= 0 or self.native_size.width() <= 0:
            return 0.0
        return self.video_rect.width() / self.native_size.width()

    def _to_widget(self, rect):
        s = self._scale()
        return C.QRectF(self.video_rect.x() + rect.x() * s, self.video_rect.y() + rect.y() * s,
                        rect.width() * s, rect.height() * s)

    def crop_pixels(self):
        """Возвращает безопасную чётную область исходного кадра для FFmpeg."""
        max_w = max(2, int(self.native_size.width()) & ~1)
        max_h = max(2, int(self.native_size.height()) & ~1)
        bounds = C.QRectF(0, 0, self.native_size.width(), self.native_size.height())
        r = self.sel.normalized().intersected(bounds)
        if r.isEmpty():
            return 0, 0, max_w, max_h
        x = max(0, min(max_w - 2, int(r.left()) & ~1))
        y = max(0, min(max_h - 2, int(r.top()) & ~1))
        right = max(x + 2, min(max_w, int(r.right()) & ~1))
        bottom = max(y + 2, min(max_h, int(r.bottom()) & ~1))
        return x, y, right - x, bottom - y

    def is_full_frame(self):
        if self.native_size.width() <= 0 or self.native_size.height() <= 0:
            return True
        x, y, w, h = self.crop_pixels()
        full_w = int(self.native_size.width()) & ~1
        full_h = int(self.native_size.height()) & ~1
        return x == 0 and y == 0 and w >= full_w and h >= full_h

    def _handle_rects(self):
        r = self._to_widget(self.sel.normalized())
        h = self.HANDLE
        pts = {
            'tl': r.topLeft(), 'tr': r.topRight(), 'bl': r.bottomLeft(), 'br': r.bottomRight(),
            't': C.QPointF(r.center().x(), r.top()), 'b': C.QPointF(r.center().x(), r.bottom()),
            'l': C.QPointF(r.left(), r.center().y()), 'r': C.QPointF(r.right(), r.center().y()),
        }
        result = {}
        bounds = C.QRectF(self.rect())
        for name, point in pts.items():
            if not bounds.contains(point):
                continue
            hr = C.QRectF(point.x() - h / 2, point.y() - h / 2, h, h)
            # Не даём маркерам выступать за границы overlay: Qt обрезает
            # всё, что рисуется за пределами родительского виджета.
            if hr.left() < bounds.left():
                hr.moveLeft(bounds.left())
            if hr.right() > bounds.right():
                hr.moveRight(bounds.right())
            if hr.top() < bounds.top():
                hr.moveTop(bounds.top())
            if hr.bottom() > bounds.bottom():
                hr.moveBottom(bounds.bottom())
            result[name] = hr
        return result

    def _hit(self, pos):
        for name, hr in self._handle_rects().items():
            if hr.adjusted(-4, -4, 4, 4).contains(pos):
                return name
        if self._to_widget(self.sel.normalized()).contains(pos):
            return 'move'
        return None

    def mousePressEvent(self, event):
        if not self.active or event.button() != C.Qt.MouseButton.LeftButton:
            return
        self._drag_mode = self._hit(event.position())
        self._drag_start = event.position()
        self._last_pan_pos = event.position()
        self._sel_start = C.QRectF(self.sel)
        self._dragged = False

    def mouseMoveEvent(self, event):
        if not self.active:
            return
        if self._drag_mode is None:
            name = self._hit(event.position())
            cursors = {'tl': C.Qt.CursorShape.SizeFDiagCursor, 'br': C.Qt.CursorShape.SizeFDiagCursor,
                      'tr': C.Qt.CursorShape.SizeBDiagCursor, 'bl': C.Qt.CursorShape.SizeBDiagCursor,
                      't': C.Qt.CursorShape.SizeVerCursor, 'b': C.Qt.CursorShape.SizeVerCursor,
                      'l': C.Qt.CursorShape.SizeHorCursor, 'r': C.Qt.CursorShape.SizeHorCursor,
                      'move': C.Qt.CursorShape.SizeAllCursor}
            self.setCursor(cursors.get(name, C.Qt.CursorShape.ArrowCursor))
            return
        if self._drag_mode == 'move' and self.pan_check and self.pan_check():
            # Zoomed in fullscreen: dragging the video pans the view, same as before
            # this overlay existed, instead of nudging the (already full-frame) crop.
            incr = event.position() - self._last_pan_pos
            if abs(incr.x()) + abs(incr.y()) > 0:
                self._dragged = True
                self.panRequested.emit(incr.x(), incr.y())
                self._last_pan_pos = event.position()
            return
        s = self._scale()
        if s <= 0:
            return
        raw_delta = event.position() - self._drag_start
        if abs(raw_delta.x()) + abs(raw_delta.y()) > 3:
            self._dragged = True
        delta = raw_delta / s
        sel = C.QRectF(self._sel_start)
        bounds = C.QRectF(0, 0, self.native_size.width(), self.native_size.height())
        if self._drag_mode == 'move':
            sel.translate(delta.x(), delta.y())
            if sel.left() < 0: sel.translate(-sel.left(), 0)
            if sel.top() < 0: sel.translate(0, -sel.top())
            if sel.right() > bounds.width(): sel.translate(bounds.width() - sel.right(), 0)
            if sel.bottom() > bounds.height(): sel.translate(0, bounds.height() - sel.bottom())
        else:
            if 'l' in self._drag_mode: sel.setLeft(sel.left() + delta.x())
            if 'r' in self._drag_mode: sel.setRight(sel.right() + delta.x())
            if 't' in self._drag_mode: sel.setTop(sel.top() + delta.y())
            if 'b' in self._drag_mode: sel.setBottom(sel.bottom() + delta.y())
            sel = sel.normalized().intersected(bounds)
        if sel.width() >= 20 and sel.height() >= 20:
            self.sel = sel
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, event):
        if (self.active and event.button() == C.Qt.MouseButton.LeftButton
                and not self._dragged and self._drag_mode in (None, 'move')):
            self.clicked.emit()
        self._drag_mode = None
        self._dragged = False

    def wheelEvent(self, event):
        if self.active and self.wheel_forward:
            self.wheel_forward(event)
            if self._drag_mode is not None:
                self._drag_start = event.position()
                self._last_pan_pos = event.position()
                self._sel_start = C.QRectF(self.sel)
                self._dragged = True
            return
        super().wheelEvent(event)

    def paintEvent(self, event):
        if not self.active or self.video_rect.isEmpty():
            return
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        video_bounds = self.video_rect.intersected(C.QRectF(self.rect()))
        if video_bounds.isEmpty():
            return
        sel_rect = self._to_widget(self.sel.normalized())
        visible_selection = sel_rect.intersected(video_bounds)
        outer = G.QPainterPath()
        outer.addRect(video_bounds)
        inner = G.QPainterPath()
        if not visible_selection.isEmpty():
            inner.addRect(visible_selection)
        painter.fillPath(outer.subtracted(inner), G.QColor(0, 0, 0, 145))
        painter.setPen(G.QPen(G.QColor('#8b5cf6'), 2))
        painter.setBrush(C.Qt.BrushStyle.NoBrush)
        painter.drawRect(sel_rect)
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.setBrush(G.QColor('#ffffff'))
        for hr in self._handle_rects().values():
            painter.drawRect(hr)


class StillFrameBus(C.QObject):
    ready = C.Signal(int, object, object, str)  # token, image, native size, error
    thumbnail_ready = C.Signal(object, object)  # (row, path, mtime_ns), QImage or None on failed decode
    thumbnails_finished = C.Signal(object)


class FirstFrameCache:
    """Keep small list images separately from the editor's exact first frames."""
    MAX_FILES = 300
    MAX_THUMBNAILS = 4096

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else Path(tempfile.gettempdir()) / 'cliptool_first_frames'

    def _file(self, path, *, thumbnail=False, modified=None, writing=False):
        try:
            st = os.stat(path)
        except OSError:
            return None
        if modified is not None and st.st_mtime_ns != modified:
            return None
        def location(identity):
            raw = f'{identity}|{st.st_size}|{st.st_mtime_ns}'
            digest = hashlib.sha1(raw.encode('utf-8', 'surrogatepass')).hexdigest()[:24]
            return self.folder / (f'{digest}.thumb.jpg' if thumbnail else f'{digest}.jpg')

        # A file ID survives folder renames and moves on the same volume.
        birth = getattr(st, 'st_birthtime_ns', 0)
        if not (st.st_ino and birth):
            return location(os.path.normcase(str(path)))
        cached = location(f'id:{st.st_dev}:{st.st_ino}:{birth}')
        if not writing and not cached.is_file():
            old = location(os.path.normcase(str(path)))
            if old.is_file():
                try:
                    old.rename(cached)
                except OSError:
                    return old
        return cached

    def rename_keys(self, path):
        return [self._file(path, thumbnail=thumb) for thumb in (False, True)]

    def rekey(self, previous, path):
        # The editor bumps mtime on rename to keep the edited clip at the top.
        for old, new in zip(previous, self.rename_keys(path)):
            if old is None or not old.is_file():
                continue
            if new is not None and old != new:
                try:
                    os.replace(old, new)
                except OSError:
                    pass

    def has(self, path):
        f = self._file(path)
        return f is not None and f.is_file()

    def load(self, path):
        f = self._file(path)
        if f is None:
            return None, None
        reader = G.QImageReader(str(f))
        native_size = reader.size()
        if not native_size.isValid():
            return None, None
        reader.setScaledSize(preview_size(native_size))
        image = reader.read()
        return (None, None) if image.isNull() else (image, native_size)

    def thumbnail(self, path, modified):
        cached = self._file(path, thumbnail=True, modified=modified)
        if cached is None:
            return G.QImage()
        full = cached.with_name(cached.name.removesuffix('.thumb.jpg') + '.jpg')
        for candidate in (cached, full):
            reader = G.QImageReader(str(candidate))
            source_size = reader.size()
            if source_size.isValid():
                reader.setScaledSize(source_size.scaled(C.QSize(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT),
                                                        C.Qt.AspectRatioMode.KeepAspectRatio))
                image = reader.read()
                if not image.isNull():
                    return image
        return G.QImage()

    def store(self, path, image, *, thumbnail=False, modified=None):
        f = self._file(path, thumbnail=thumbnail, modified=modified, writing=True)
        if f is None or image is None or image.isNull():
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.stem + f'.{threading.get_ident()}.tmp')
            if image.save(str(tmp), 'JPG', 90):
                os.replace(tmp, f)
            else:
                tmp.unlink(missing_ok=True)
        except OSError:
            pass

    def prune(self):
        try:
            # Tiny list thumbnails must not evict the cache used by the video player.
            groups = {False: [], True: []}
            with os.scandir(self.folder) as entries:
                for entry in entries:
                    if entry.name.endswith('.jpg'):
                        groups[entry.name.endswith('.thumb.jpg')].append((entry.stat().st_mtime_ns, entry.name))
            for thumbnail, group in groups.items():
                limit = self.MAX_THUMBNAILS if thumbnail else self.MAX_FILES
                for _, name in sorted(group, reverse=True)[limit:]:
                    (self.folder / name).unlink(missing_ok=True)
            for tmp in self.folder.glob('*.tmp'):
                if time.time() - tmp.stat().st_mtime > 60:
                    tmp.unlink(missing_ok=True)
        except OSError:
            pass


def grab_first_frame(ffmpeg, path, process, flags, *, thumbnail=False):
    """First video frame as QImage via one FFmpeg process, through a pipe.

    Returns (image | None, error text). PPM is uncompressed, so there is no PNG
    encode/decode, no temp folder and no file round-trip."""
    # Replay clips may contain a GOP of preroll before the visible start.
    # For the list only, skip straight to a visible keyframe.
    decode = (['-threads', '1', '-skip_frame', 'nokey', '-probesize', '256k',
               '-analyzeduration', '100000'] if thumbnail else ['-threads', '2'])
    cmd = [
        ffmpeg, '-hide_banner', '-loglevel', 'error', *decode, '-i', str(path),
        '-map', '0:v:0', '-frames:v', '1', '-an', '-sn'
    ]
    if thumbnail:
        cmd += ['-filter_threads', '1', '-vf',
                f'scale={THUMBNAIL_WIDTH}:{THUMBNAIL_HEIGHT}:force_original_aspect_ratio=decrease', '-threads', '1']
    cmd += ['-f', 'image2pipe', '-vcodec', 'ppm', '-']
    result = process.run(cmd, flags, timeout=4 if thumbnail else 30)
    if result is None:
        return None, ''
    returncode, stdout, stderr = result
    if returncode == 0 and stdout:
        image = G.QImage.fromData(stdout)
        if not image.isNull():
            return image, ''
    detail = stderr.decode('utf-8', errors='replace').strip()
    return None, (detail.splitlines()[-1] if detail else f'FFmpeg завершился с кодом {returncode}')


def thumbnail_strip(ffmpeg, requests, process, flags):
    """Decode a few independent first frames in one process, in input order."""
    width, height = THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT
    args = [ffmpeg, '-nostdin', '-loglevel', 'error', '-filter_complex_threads', '1']
    filters = []
    for i, (_, path, _) in enumerate(requests):
        args.extend(['-threads', '1', '-skip_frame', 'nokey', '-probesize', '256k',
                     '-analyzeduration', '100000', '-i', str(path)])
        filters.append(f'[{i}:v:0]trim=end_frame=1,setpts=PTS-STARTPTS,'
                       f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
                       f'format=rgb24,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x201331,'
                       f'setsar=1[v{i}]')
    count = len(requests)
    filters.append(''.join(f'[v{i}]' for i in range(count)) + f'vstack=inputs={count}:shortest=1[out]')
    args.extend(['-filter_complex', ';'.join(filters), '-map', '[out]', '-frames:v', '1',
                 '-threads', '1', '-f', 'image2pipe', '-vcodec', 'ppm', '-'])
    try:
        result = process.run(args, flags, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not result or result[0] or not result[1]:
        return None
    strip = G.QImage.fromData(result[1])
    if strip.size() != C.QSize(width, height * count):
        return None
    return [strip.copy(0, i * height, width, height) for i in range(count)]


class StillFrameProcess:
    """One cancellable FFmpeg job owned by the active preview."""
    def __init__(self):
        self._lock = threading.Lock()
        self._cancelled = False
        self._process = None

    @property
    def cancelled(self):
        return self._cancelled

    def cancel(self):
        with self._lock:
            self._cancelled = True
            if self._process is not None:
                self._kill(self._process)

    @staticmethod
    def _kill(process):
        try:
            process.kill()
        except OSError:
            pass  # The process may already have exited.

    def run(self, cmd, flags, *, timeout=30):
        with self._lock:
            if self._cancelled:
                return None
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, creationflags=flags) as process:
            with self._lock:
                self._process = process
                if self._cancelled:
                    self._kill(process)
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                self._kill(process)
                process.communicate()
                raise
            finally:
                with self._lock:
                    self._process = None
        return process.returncode, stdout, stderr


class MediaFileSource:
    def __init__(self, player):
        self.player = player
        self.file = C.QFile(player)

    def open(self, path):
        self.close()
        self.file.setFileName(str(path))
        if not self.file.open(C.QIODevice.OpenModeFlag.ReadOnly):
            return False
        self.player.setSourceDevice(self.file, C.QUrl.fromLocalFile(str(path)))
        return True

    def close(self):
        self.player.setSource(C.QUrl())
        self.file.close()


class ThumbnailDecoder(C.QObject):
    """Reuse a muted asynchronous Qt player for one list thumbnail at a time."""
    requested = C.Signal(object, object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.player = None
        self.source = None
        self.requested.connect(self._start, C.Qt.ConnectionType.QueuedConnection)
        self.deadline = C.QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self.cancel)
        self._request = None
        self._sink = None

    def read(self, path, process):
        ready = threading.Event()
        result = None

        def deliver(image):
            nonlocal result
            result = image
            ready.set()

        self.requested.emit(path, process, deliver)
        while not ready.wait(.04):
            if process.cancelled:
                return None
        return result

    def _start(self, path, process, deliver):
        from PySide6.QtMultimedia import QVideoSink
        self.cancel()
        if process.cancelled:
            deliver(None)
            return
        # Most thumbnails come from disk or FFmpeg. Only allocate a fallback
        # player on its first actual request, here on the GUI thread.
        if self.player is None:
            from PySide6.QtMultimedia import QMediaPlayer
            self.player = QMediaPlayer(self)
            self.source = MediaFileSource(self.player)
            self.player.mediaStatusChanged.connect(self._status_changed)
        request = (process, deliver)
        self._request = request
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(self._receive)
        self.player.setVideoSink(self._sink)
        # A cold Qt decoder can take longer than 450 ms with several requests
        # in flight. Navigation and closing still cancel it immediately.
        self.deadline.start(1200)
        if self.source.open(path):
            self.player.play()
        else:
            self._finish(request, None)

    def _receive(self, frame):
        request = self._request
        if request is None or request[0].cancelled or not frame.isValid() or not self.deadline.isActive():
            return
        self.deadline.stop()
        image = frame.toImage().scaled(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT, C.Qt.AspectRatioMode.KeepAspectRatio)
        result = None if image.isNull() else image
        C.QTimer.singleShot(0, self, lambda: self._finish(request, result))

    def _status_changed(self, status):
        request = self._request
        if request is not None and status == self.player.MediaStatus.InvalidMedia:
            C.QTimer.singleShot(0, self, lambda: self._finish(request, None))

    def _finish(self, request, image):
        if request is None or request is not self._request:
            return
        self._request = None
        self.deadline.stop()
        self.player.stop()
        self.source.close()
        self.player.setVideoSink(None)
        self._sink.deleteLater()
        self._sink = None
        request[1](image)

    def cancel(self):
        self._finish(self._request, None)


class TrimJobBus(C.QObject):
    finished = C.Signal(bool, str, str, str, str)  # success, output, error, temporary file, original


def warning_pixmap(size=24, device_pixel_ratio=1.0):
    pixels = round(size * device_pixel_ratio)
    pixmap = G.QPixmap(pixels, pixels)
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    painter.setPen(C.Qt.PenStyle.NoPen)
    painter.setBrush(G.QColor('#dc3e59'))
    painter.drawEllipse(C.QRectF(1, 1, 22, 22))
    painter.setBrush(G.QColor('#ffffff'))
    painter.drawRoundedRect(C.QRectF(10.75, 5.75, 2.5, 8), 1.25, 1.25)
    painter.drawEllipse(C.QRectF(10.5, 15.75, 3, 3))
    painter.end()
    return pixmap


class DialogButton(W.QPushButton):
    def __init__(self, text='', *, role='secondary'):
        super().__init__(text)
        self._role = role
        self.setAutoDefault(False)
        if role == 'close':
            self.setFixedSize(36, 36)
            self.setAccessibleName('Закрыть')
        else:
            self.setFont(ui_font(17, G.QFont.Weight.DemiBold))
            self.setFixedSize(max(100, self.fontMetrics().horizontalAdvance(text) + 35), 42)

    def paintEvent(self, event):
        light = glass.is_light()
        hover = self.underMouse()
        ink = '#231732' if light else '#f7ecff'
        if self._role == 'danger':
            fill, border, ink = ('#bc4368' if hover else '#a53658'), '#a53658', '#ffffff'
        elif self._role == 'primary':
            fill, border, ink = ('#925dec' if hover else '#7745d0'), '#7745d0', '#ffffff'
        elif self._role == 'close':
            fill = ('#eee3fc' if light else '#45305d') if hover else 'transparent'
            border = 'transparent'
        else:
            fill = ('#eee3fc' if hover else '#fcfaff') if light else ('#45305d' if hover else '#2c1a40')
            border = '#d9c9ee' if light else '#664783'
        if self.hasFocus():
            border = '#9469dd' if light else '#c7a2ff'

        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(G.QPen(G.QColor(border), 1.4))
        fill_color = G.QColor(fill)
        if self.isDown():
            fill_color = fill_color.darker(110)
        painter.setBrush(fill_color)
        rect = C.QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.drawRoundedRect(rect, 10, 10)
        if self._role == 'close':
            center = rect.center()
            painter.setPen(G.QPen(G.QColor(ink), 2.2, C.Qt.PenStyle.SolidLine, C.Qt.PenCapStyle.RoundCap))
            diagonal = C.QPointF(7, 7)
            cross = C.QPointF(7, -7)
            painter.drawLine(center - diagonal, center + diagonal)
            painter.drawLine(center - cross, center + cross)
        else:
            painter.setFont(ui_font(17, G.QFont.Weight.DemiBold))
            painter.setPen(G.QColor(ink))
            painter.drawText(rect, C.Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


class ClipDialog(W.QDialog):
    def __init__(self, parent, title, text, *, detail='', confirm='', danger=False, input_text=None,
                 cancel_text='Отмена', discard=False):
        super().__init__(parent, C.Qt.WindowType.Dialog | C.Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = W.QFrame()
        card.setObjectName('clipDialog')
        outer.addWidget(card)
        layout = W.QVBoxLayout(card)
        layout.setContentsMargins(24, 21, 24, 25)
        layout.setSpacing(14)

        header = W.QHBoxLayout()
        header.setSpacing(12)
        badge = W.QLabel('!' if danger or not confirm else '↑')
        badge.setObjectName('dialogBadge')
        badge.setProperty('warning', danger or not confirm)
        badge.setFixedSize(32, 32)
        badge.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        header.addWidget(badge)
        heading = W.QLabel(title)
        heading.setTextFormat(C.Qt.TextFormat.PlainText)
        heading.setObjectName('dialogTitle')
        heading.setWordWrap(True)
        header.addWidget(heading, 1)
        close = DialogButton(role='close')
        close.clicked.connect(self.reject)
        header.addWidget(close, 0, C.Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        body = W.QLabel(text)
        body.setObjectName('dialogMessage')
        body.setTextFormat(C.Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        body.setAlignment(C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignTop)
        body.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        scroll = W.QScrollArea()
        scroll.setObjectName('dialogScroll')
        scroll.setFrameShape(W.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        layout.addWidget(scroll)
        screen = parent.screen() if parent is not None else G.QGuiApplication.primaryScreen()
        width = min(524 if discard else 480, screen.availableGeometry().width() - 24)
        self.setFixedWidth(width)
        body.ensurePolished()
        max_body_height = min(210, screen.availableGeometry().height() // 3)
        body_height = body.heightForWidth(width - 48)
        if body_height > max_body_height:
            body_height = body.heightForWidth(width - 66)
            body.setMinimumHeight(body_height)
        scroll.setFixedHeight(min(max_body_height, max(body_height + 2, 24)))

        self.input = None
        if input_text is not None:
            self.input = W.QLineEdit(input_text)
            self.input.setAccessibleName('Имя')
            self.input.setMinimumHeight(40)
            layout.addWidget(self.input)

        if detail:
            name = W.QLabel(detail)
            name.setObjectName('dialogDetail')
            name.setTextFormat(C.Qt.TextFormat.PlainText)
            name.setTextInteractionFlags(C.Qt.TextInteractionFlag.TextSelectableByMouse)
            name.setWordWrap(True)
            layout.addWidget(name)
        buttons = W.QHBoxLayout()
        buttons.setSpacing(9)
        if discard:
            remove = DialogButton('Удалить')
            remove.clicked.connect(lambda: self.done(2))
            buttons.addWidget(remove)
        buttons.addStretch(1)
        primary = DialogButton(confirm or 'Понятно', role='danger' if danger else 'primary')
        primary.clicked.connect(self.accept)
        default = primary
        if confirm:
            cancel = DialogButton(cancel_text)
            cancel.clicked.connect(self.reject)
            buttons.addWidget(cancel)
            default = cancel
        buttons.addWidget(primary)
        layout.addLayout(buttons)
        default.setDefault(True)
        default.setFocus()
        if self.input is not None:
            self.input.returnPressed.connect(self.accept)
            self.input.setFocus()
            self.input.selectAll()

def show_warning(parent, title, text):
    return ClipDialog(parent, title, text).exec()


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


PLAYBACK_ICON_SIZE = 30
FULLSCREEN_ICON_SIZE = 30


def make_fullscreen_icon(color, size=FULLSCREEN_ICON_SIZE):
    """Draw the fullscreen brackets with rounded bends and tips."""
    pixmap = G.QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
    pen = G.QPen(G.QColor(color), size * 0.095, C.Qt.PenStyle.SolidLine,
                 C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    margin = size * 0.16
    arm = size * 0.24
    bend = size * 0.09
    corners = ((margin, margin, 1, 1), (size - margin, margin, -1, 1),
               (margin, size - margin, 1, -1), (size - margin, size - margin, -1, -1))
    for x, y, dx, dy in corners:
        path = G.QPainterPath(C.QPointF(x, y + dy * arm))
        path.lineTo(x, y + dy * bend)
        path.quadTo(x, y, x + dx * bend, y)
        path.lineTo(x + dx * arm, y)
        painter.drawPath(path)
    painter.end()
    return G.QIcon(pixmap)


def make_playback_icon(playing, color, size=PLAYBACK_ICON_SIZE):
    pixmap = G.QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    painter = G.QPainter(pixmap)
    painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
    painter.scale(size, size)
    painter.setPen(C.Qt.PenStyle.NoPen)
    painter.setBrush(G.QColor(color))
    if playing:
        pen = G.QPen(G.QColor(color), 0.19)
        pen.setCapStyle(C.Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for x in (0.345, 0.655):
            painter.drawLine(C.QPointF(x, 0.23), C.QPointF(x, 0.77))
    else:
        path = G.QPainterPath(C.QPointF(0.20, 0.19))
        path.quadTo(0.20, 0.07, 0.31, 0.13)
        path.lineTo(0.86, 0.44)
        path.quadTo(0.96, 0.50, 0.86, 0.56)
        path.lineTo(0.31, 0.87)
        path.quadTo(0.20, 0.93, 0.20, 0.81)
        path.closeSubpath()
        painter.drawPath(path)
    painter.end()
    return G.QIcon(pixmap)


class LibraryUndoNotice(W.QFrame):
    undo = C.Signal()
    expired = C.Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('libraryUndo')
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(12, 7, 10, 7)
        layout.setSpacing(4)
        row = W.QHBoxLayout()
        row.setSpacing(10)
        self.title = W.QLabel()
        self.title.setObjectName('libraryUndoTitle')
        row.addWidget(self.title)
        restore = W.QPushButton('Вернуть')
        restore.setObjectName('libraryUndoAction')
        restore.clicked.connect(self.undo)
        row.addWidget(restore)
        layout.addLayout(row)
        self.progress = W.QProgressBar()
        self.progress.setObjectName('libraryUndoProgress')
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        layout.addWidget(self.progress)
        self.animation = C.QVariantAnimation(self)
        self.animation.setDuration(5000)
        self.animation.setStartValue(1000.0)
        self.animation.setEndValue(0.0)
        self.animation.valueChanged.connect(lambda value: self.progress.setValue(round(value)))
        self.animation.finished.connect(self.expired)
        self.hide()

    def begin(self, count, folder_count=0):
        if folder_count == count:
            title = 'Папка удалена' if count == 1 else f'Удалено папок: {count}'
        elif folder_count:
            title = f'Удалено элементов: {count}'
        else:
            title = 'Клип удалён' if count == 1 else f'Удалено клипов: {count}'
        self.show_title(title)

    def show_title(self, title):
        self.title.setText(title)
        self.animation.stop()
        self.progress.setValue(1000)
        self.ensurePolished()
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self.animation.start()

    def reposition(self):
        self.move(23, max(0, self.parentWidget().height() - self.height() - 23))

    def dismiss(self):
        self.animation.stop()
        self.hide()


class Library(glass.GlassWindow):
    scan_ready = C.Signal(object, object)
    transfer_ready = C.Signal(object)
    MAX_THUMBNAIL_ICONS = 48
    THUMBNAIL_WORKERS = 3

    def __init__(self, owner):
        from PySide6.QtMultimedia import QAudioOutput, QVideoSink

        super().__init__(0)
        self.setObjectName('library')
        self._scans = {}
        self._transferring = False
        self.scan_ready.connect(self._receive_scan, C.Qt.ConnectionType.QueuedConnection)
        self.transfer_ready.connect(self._finish_transfer, C.Qt.ConnectionType.QueuedConnection)
        self.owner = owner
        self._closed = False
        favorites = owner.cfg.get('library_favorites', [])
        self._favorites = set()
        if isinstance(favorites, list):
            self._favorites = {Path(path) for path in favorites
                               if isinstance(path, str) and Path(path).is_absolute()}
        self._preview_process = None
        self._preview_jobs = 0  # at most one first-frame worker
        self._preview_pending = None
        self._frame_cache = FirstFrameCache()
        self._thumbnail_jobs = {}
        self._prefetch_decoding = False
        self._thumbnail_decoders = []
        self._thumbnail_request = None
        self._thumbnail_items = {}
        self._thumbnail_failures = set()
        self._thumbnail_retried = set()
        self._thumbnail_placeholder = glass.icon('record', '#ae8ce8', 22)
        threading.Thread(target=self._frame_cache.prune, name='ClipTool-frame-cache', daemon=True).start()
        self._preview_timer = C.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._preview_timeout)
        self._prefetch_timer = C.QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.setInterval(55)
        self._prefetch_timer.timeout.connect(self._run_prefetch)
        self._selection_token = 0
        self._trim_in_progress = False
        self._trim_job_bus = TrimJobBus(self)
        self._trim_job_bus.finished.connect(self._trim_job_finished)
        self._still_frame_bus = StillFrameBus(self)
        self._still_frame_bus.ready.connect(self._still_frame_ready)
        self._still_frame_bus.thumbnail_ready.connect(self._receive_thumbnail)
        self._still_frame_bus.thumbnails_finished.connect(self._thumbnail_batch_finished)
        self.setWindowTitle('ClipTool — Библиотека')
        self.resize(1180, 760)
        geometry, mode, volume = owner.library_state
        if geometry:
            self.restoreGeometry(geometry)
        self.path = None
        self._active_list = None
        self._open_folder = None
        self._listed_clips = []
        self._pending_deletions = []
        self._deleting_folders = False
        self._resume_after_seek = False
        self._large_editor = False
        self._saved_split_sizes = None
        self._saved_window_state = None

        root = W.QVBoxLayout(self)
        root.setContentsMargins(15, 6, 15, 15)
        root.setSpacing(12)
        self.caption = glass.WindowCaption(self, outer_margins=root.contentsMargins())
        root.addWidget(self.caption)

        header_card = glass.GlassFrame('libraryHeader')
        header_card.setObjectName('libraryHeader')
        header_row = W.QHBoxLayout(header_card)
        header_row.setContentsMargins(16, 11, 16, 11)
        header_row.setSpacing(12)
        self.brand_mark = glass.BrandMark(34)
        header_row.addWidget(self.brand_mark)
        brand = W.QLabel('ClipTool')
        brand.setProperty('themeRole', 'quickBrand')
        header_row.addWidget(brand)
        divider = W.QFrame()
        divider.setObjectName('libraryHeaderDivider')
        divider.setFixedSize(1, 25)
        header_row.addWidget(divider)
        title = W.QLabel('Библиотека')
        title.setObjectName('libraryPageTitle')
        header_row.addWidget(title)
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
        folder_label.setProperty('themeRole', 'sectionLabel')
        ll.addWidget(folder_label)
        self.mode = DetailCombo()
        self.mode.setMinimumContentsLength(6)
        self.mode.addItems(['Клипы', 'Записи', 'Избранное'])
        ll.addWidget(self.mode)
        folders_title = W.QLabel('Папки')
        self.folders_title = folders_title
        folders_title.setProperty('themeRole', 'sectionLabel')
        ll.addWidget(folders_title)
        self.folders = DragList()
        self.folders.setObjectName('libraryFolders')
        self.folders.enable_folder_trash()
        self.folders.setAcceptDrops(True)
        self.folders.viewport().setAcceptDrops(True)
        ll.addWidget(self.folders, 1)
        self._favorites_spacer = W.QWidget(left)
        self._favorites_spacer.hide()
        ll.addWidget(self._favorites_spacer, 1)
        split.addWidget(left)
        self.left_panel = left

        mid = W.QFrame()
        mid.setObjectName('libraryListCard')
        ml = W.QVBoxLayout(mid)
        ml.setContentsMargins(12, 12, 12, 12)
        ml.setSpacing(10)
        files_title = W.QLabel('Файлы')
        files_title.setProperty('themeRole', 'sectionLabel')
        ml.addWidget(files_title)
        self.files = DragList()
        # Allow a title plus both actions even with a visible scrollbar.
        self.files.setMinimumWidth(188)
        # Batched resets the scroll range to the first batch on every icon change.
        self.files.setLayoutMode(W.QListView.LayoutMode.SinglePass)
        self.files.setIconSize(C.QSize(72, 42))
        self.files.setSpacing(4)
        self._thumbnail_timer = C.QTimer(self)
        self._thumbnail_timer.setSingleShot(True)
        self._thumbnail_timer.setInterval(16)
        self._thumbnail_timer.timeout.connect(lambda: self._run_prefetch(decode=False))
        self.files.verticalScrollBar().valueChanged.connect(self._schedule_thumbnails)
        self.files.verticalScrollBar().sliderPressed.connect(self._stop_prefetch)
        self.files.verticalScrollBar().sliderReleased.connect(self._schedule_thumbnails)
        self.files._wheel_scroll.finished.connect(self._schedule_thumbnails)
        self._active_list = self.files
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
        # Leave room for crop handles even when the image fills one axis.
        inset = CropOverlay.HANDLE // 2 + 2
        video_layout.setContentsMargins(inset, inset, inset, inset)
        # Still preview and moving video are separate pages. This avoids drawing
        # a QLabel over the native Windows video surface (which can freeze video).
        self.video_stack = W.QStackedWidget(self.video_host)
        self.preview_layer = FramePreview(self.video_stack)
        self.preview_layer.clicked.connect(self.play)
        self.video_viewport = VideoViewport(self.video_stack)
        self.video_widget = self.video_viewport.video
        self.video_viewport.clicked.connect(self.play)
        self.video_stack.addWidget(self.preview_layer)
        self.video_stack.addWidget(self.video_viewport)
        self.video_stack.setCurrentWidget(self.preview_layer)
        video_layout.addWidget(self.video_stack)
        rl.addWidget(self.video_host, 1)

        self.crop_overlay = CropOverlay(self.video_host)
        self.crop_overlay.setGeometry(self.video_host.rect())
        self.crop_overlay.raise_()
        self.crop_overlay.clicked.connect(self.play)
        self.crop_overlay.pan_check = lambda: self._large_editor and self.video_viewport.zoom > 1.001
        self.crop_overlay.panRequested.connect(self.video_viewport.pan)
        self.crop_overlay.wheel_forward = self.video_viewport.wheelEvent
        self.video_host.installEventFilter(self)
        self.preview_layer.installEventFilter(self)
        self.video_viewport.layoutChanged.connect(self._update_crop_rect)
        self.video_stack.currentChanged.connect(self._update_crop_rect)

        self.audio = QAudioOutput(self)
        self.audio.setVolume(volume / 100)
        # The video item owns the actual playback surface; the still PNG is shown
        # only when the preview page is selected, never as an overlay.
        self._playback_sink = QVideoSink(self)
        self._playback_sink.videoFrameChanged.connect(self._receive_preview_frame)
        self.player = self._create_player()
        self._media_source = MediaFileSource(self.player)

        self._resume_after_seek = False
        self._restart_at_trim_start = False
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
        self.seek = TrimSeekBar()
        self.seek.rangeChanged.connect(self._trim_from_slider)
        self.seek.handlePressed.connect(self._begin_trim_preview)
        self.seek.handleMoved.connect(self._trim_preview)
        self.seek.handleReleased.connect(self._end_trim_preview)
        self.seek.valueChanged.connect(self._seek_to)
        self.seek.sliderPressed.connect(self._begin_seek)
        self.seek.sliderReleased.connect(self._end_seek)
        transport = glass.GlassFrame('feature')
        transport.setObjectName('libraryTransport')
        transport_layout = W.QVBoxLayout(transport)
        transport_layout.setContentsMargins(9, 0, 9, 9)
        transport_layout.setSpacing(0)
        transport_layout.addWidget(self.seek)
        rl.addWidget(transport)
        ctrl = W.QHBoxLayout()
        ctrl.setSpacing(8)
        transport_layout.addLayout(ctrl)
        play = W.QToolButton()
        play.setObjectName('playbackButton')
        play.setIconSize(C.QSize(PLAYBACK_ICON_SIZE, PLAYBACK_ICON_SIZE))
        play.setFixedSize(42, 38)
        play.setToolTip('Воспроизвести')
        play.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.play_button = play
        play.clicked.connect(self.play)
        ctrl.addWidget(play)
        self.time_label = W.QLabel('0.0 / 0.0 сек')
        self.time_label.setProperty('themeRole', 'readingValue')
        self._reserve_time_label(0)
        ctrl.addWidget(self.time_label)
        self.trim_info = W.QLabel('')
        self.trim_info.setProperty('themeRole', 'muted')
        self.trim_info.setSizePolicy(W.QSizePolicy.Policy.Minimum, W.QSizePolicy.Policy.Preferred)
        ctrl.addWidget(self.trim_info, 1)
        vol = AnimatedSlider()
        vol.setRange(0, 100)
        vol.setValue(volume)
        vol.valueChanged.connect(lambda n: self.audio.setVolume(n / 100))
        volume_title = W.QLabel('Громкость')
        volume_title.setProperty('themeRole', 'sectionLabel')
        ctrl.addWidget(volume_title)
        vol.setMinimumWidth(68)
        vol.setMaximumWidth(110)
        ctrl.addWidget(vol)
        volume_label = W.QLabel(f'{volume}%')
        volume_label.setProperty('themeRole', 'readingValue')
        volume_label.setFixedWidth(42)
        vol.valueChanged.connect(lambda n: volume_label.setText(f'{n}%'))
        ctrl.addWidget(volume_label)
        full = W.QToolButton()
        full.setIconSize(C.QSize(FULLSCREEN_ICON_SIZE, FULLSCREEN_ICON_SIZE))
        full.setFixedSize(38, 38)
        full.setToolTip('Полный экран')
        full.setObjectName('fullscreenButton')
        self.full_button = full
        self.refresh_transport_icons()
        full.clicked.connect(self.toggle_large_editor)
        self.escape_shortcut = G.QShortcut(G.QKeySequence("Escape"), self)
        self.escape_shortcut.setContext(C.Qt.ShortcutContext.WindowShortcut)
        self.escape_shortcut.activated.connect(self.exit_large_editor)
        ctrl.addWidget(full)

        trim_box = W.QGroupBox('Обрезка')
        trim_layout = W.QVBoxLayout(trim_box)
        trim_layout.setContentsMargins(9, 9, 9, 9)
        trim_layout.setSpacing(15)
        form = W.QGridLayout()
        self.name = W.QLineEdit()
        name_label = W.QLabel('Имя')
        name_label.setProperty('themeRole', 'sectionLabel')
        form.addWidget(name_label, 0, 0)
        form.addWidget(self.name, 0, 1, 1, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        trim_layout.addLayout(form)

        row = W.QHBoxLayout()
        row.setSpacing(6)
        trim_layout.addLayout(row)
        self.save_button = W.QPushButton('Сохранить')
        self.save_button.setProperty('accent', True)
        self.save_button.setToolTip('Сохранить обрезку текущего файла и применить имя из поля «Имя»')
        self.save_button.clicked.connect(lambda: self.trim_clip(replace_original=True))
        row.addWidget(self.save_button, 1)
        self.copy_button = W.QPushButton('Сохранить как новое')
        self.copy_button.setToolTip('Создать копию с выбранной длиной, областью кадра и именем')
        self.copy_button.clicked.connect(self.trim_clip)
        row.addWidget(self.copy_button, 1)
        self.rename_button = W.QPushButton('Переименовать')
        self.rename_button.clicked.connect(self.rename)
        row.addWidget(self.rename_button, 1)
        self.delete_button = W.QPushButton('Удалить')
        self.delete_button.clicked.connect(self._delete_current)
        row.addWidget(self.delete_button, 1)
        for button in (self.save_button, self.copy_button, self.rename_button, self.delete_button):
            button.setProperty('libraryAction', True)

        rl.addWidget(trim_box)
        split.addWidget(right)
        split.setSizes([159, 274, 706])
        for index in range(1, split.count()):
            handle = split.handle(index)
            handle.setEnabled(False)
            handle.setCursor(C.Qt.CursorShape.ArrowCursor)

        self._unstarred = set()
        self._favorite_notice = LibraryUndoNotice(self)
        self._favorite_notice.undo.connect(self._restore_stars)
        self._favorite_notice.expired.connect(self._forget_stars)
        self.mode.currentIndexChanged.connect(self._forget_stars)
        self._undo_notice = LibraryUndoNotice(self)
        self._undo_notice.undo.connect(self._undo_deletions)
        self._undo_notice.expired.connect(self._commit_deletions)
        self._undo_shortcut = G.QShortcut(G.QKeySequence.StandardKey.Undo, self)
        self._undo_shortcut.setEnabled(False)
        self._undo_shortcut.activated.connect(self._undo_deletions)
        self._clipboard = W.QApplication.clipboard()
        self._clipboard.dataChanged.connect(self._refresh_cut_marks)

        self.mode.setCurrentIndex(mode)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.folders.currentItemChanged.connect(self._sync_folder)
        self.folders.itemSelectionChanged.connect(self._sync_folder)
        self.files.currentItemChanged.connect(self._sync_clip)
        self.files.itemSelectionChanged.connect(self._sync_clip)
        self.folders.pathsDropped.connect(self._move_paths)
        self.files.favoriteRequested.connect(self._toggle_favorite)
        for view in (self.folders, self.files):
            view.deleteRequested.connect(self._delete_item)
            view.commandRequested.connect(lambda command, view=view: self._list_command(view, command))
            view.focused.connect(lambda view=view: self._activate_list(view))
            view.itemPressed.connect(lambda _, view=view: self._activate_list(view))
        self.folders.itemDoubleClicked.connect(self.reveal_folder)
        self.files.itemDoubleClicked.connect(self.reveal_file)
        self._folder_watcher = C.QFileSystemWatcher(self)
        self._folder_refresh_timer = C.QTimer(self)
        self._folder_refresh_timer.setSingleShot(True)
        self._folder_refresh_timer.setInterval(150)
        self._folder_refresh_timer.timeout.connect(self._refresh_from_disk)
        self._folder_watcher.directoryChanged.connect(self._library_dir_changed)
        self._dirty_library_dirs = set()
        self._library_children = {}
        self._library_root = None
        self._library_root_has_videos = False
        self._library_dirs = set()
        W.QApplication.instance().installEventFilter(self)
        self.refresh()
        self._refresh_cut_marks()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_undo_notice') and self._undo_notice.isVisible():
            self._undo_notice.reposition()
        if hasattr(self, '_favorite_notice') and self._favorite_notice.isVisible():
            self._position_star_notice()

    def eventFilter(self, obj, event):
        if event.type() in (C.QEvent.Type.Show, C.QEvent.Type.Resize) and obj is self.files.viewport():
            self._schedule_thumbnails()
        if obj is self.video_host and event.type() == C.QEvent.Type.Resize:
            self.crop_overlay.setGeometry(self.video_host.rect())
            self._update_crop_rect()
            return False
        if obj is self.preview_layer and event.type() == C.QEvent.Type.Resize:
            self._update_crop_rect()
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

    @staticmethod
    def _transport_color():
        return '#7040ca' if glass.is_light() else '#bb96ff'

    def refresh_transport_icons(self):
        color = self._transport_color()
        playing = self.player.playbackState() == self.player.PlaybackState.PlayingState
        self.play_button.setIcon(make_playback_icon(playing, color))
        self.full_button.setIcon(make_fullscreen_icon(color))

    def _play_state_changed(self, state):
        if self._priming_first_frame:
            return
        playing = state == self.player.PlaybackState.PlayingState
        self.play_button.setIcon(make_playback_icon(playing, self._transport_color()))
        self.play_button.setToolTip('Пауза' if playing else 'Воспроизвести')
        if playing:
            self._stop_prefetch()
            self._has_started_playback = True
            self.video_stack.setCurrentWidget(self.video_viewport)
        elif self._has_started_playback and self.path:
            self.video_stack.setCurrentWidget(self.video_viewport)
        self._schedule_thumbnails()

    def _show_frame_preview(self):
        # Used for pause and scrubbing: show the player-rendered frame.
        if self.path and self.video_widget.videoSink().videoFrame().isValid():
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
        if self._priming_first_frame:
            self._stop_preview_priming()
        self._resume_after_seek = self.player.playbackState() == self.player.PlaybackState.PlayingState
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
            self.play()
        else:
            self._show_frame_preview()
        self._resume_after_seek = False

    def _begin_trim_preview(self, ms):
        # Крутим палочку обрезки: пауза и показ кадра под ней. Шарик перемотки не двигается.
        self._restart_at_trim_start = True
        if self._priming_first_frame:
            self._stop_preview_priming()
        self.player.pause()
        self._show_frame_preview()
        self._pending_seek_position = int(ms)
        self._last_applied_seek_position = -1
        self._apply_pending_seek()
        self._seek_timer.start()

    def _trim_preview(self, ms):
        self._pending_seek_position = int(ms)
        if not self._seek_timer.isActive():
            self._seek_timer.start()

    def _end_trim_preview(self):
        self._seek_timer.stop()
        self._apply_pending_seek()
        self._show_frame_preview()

    def _stop_preview_priming(self):
        self._prime_timeout.stop()
        self.player.pause()
        self._priming_first_frame = False

    def _prime_frame_timeout(self):
        if self._priming_first_frame:
            self._stop_preview_priming()
            self.owner.bus.event.emit('status', 'Не удалось получить первый кадр видео. Попробуйте воспроизвести клип.')

    def _receive_preview_frame(self, frame):
        if self._closed or self.path is None or not frame.isValid():
            return
        # Qt can send an empty frame at EOF. Forward only decoded frames so
        # the same graphics item keeps the last frame and its zoom.
        self.video_widget.videoSink().setVideoFrame(frame)
        if not self._priming_first_frame:
            if self._last_applied_seek_position >= 0:
                self._show_frame_preview()
            return
        image = frame.toImage()
        if not image.isNull():
            self._stop_preview_priming()
            self._set_preview_image(image)

    def _update_crop_rect(self):
        showing_preview = self.video_stack.currentWidget() is self.preview_layer
        surface = self.preview_layer if showing_preview else self.video_viewport.viewport()
        canvas = self.video_viewport.video_canvas(surface.size())
        rect = _fit_rect(canvas, self.crop_overlay.native_size)
        if showing_preview:
            self.preview_layer.set_video_rect(rect)
        origin = surface.mapTo(self.video_host, C.QPoint())
        rect.translate(origin.x(), origin.y())
        self.crop_overlay.set_video_rect(rect)

    def reset_crop(self):
        self.crop_overlay.reset_selection()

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
        self.caption.hide()
        self.full_button.hide()
        self.full_close.show()
        self.full_close.raise_()
        self.video_viewport.set_fullscreen(True)
        self.showFullScreen()
        C.QTimer.singleShot(0, self._update_crop_rect)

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
        self.caption.show()
        self.full_button.show()
        self.full_close.hide()
        self.video_viewport.set_fullscreen(False)
        if self._saved_split_sizes:
            self.split.setSizes(self._saved_split_sizes)
        C.QTimer.singleShot(0, self._update_crop_rect)

    def _library_dir_changed(self, path):
        self._dirty_library_dirs.add(Path(path))
        self._folder_refresh_timer.start()

    def _refresh_from_disk(self):
        dirty = self._dirty_library_dirs
        self._dirty_library_dirs = set()
        if self._closed or self._deleting_folders or self._transferring:
            return
        if self.mode.currentIndex() == LIBRARY_FAVORITES:
            self.load_files(None, preserve_selection=True)
            return
        # A new clip in a known directory does not require walking the library.
        # Any change to its subdirectories still goes through refresh(), which
        # handles nested folders, aliases and pending undo recovery.
        clips = None
        for folder in dirty:
            expected = self._library_children.get(folder)
            if expected is None:
                break
            try:
                with os.scandir(folder) as entries:
                    children = {entry.name for entry in entries if entry.is_dir()
                                and not EXPORT_FOLDER_PATTERN.fullmatch(entry.name)}
            except OSError:
                break
            if children != expected:
                break
            if folder == self._library_root:
                clips = recent_mp4_files(folder)
                if bool(clips) != self._library_root_has_videos:
                    break
        else:
            if self._open_folder in dirty:
                self.load_files(self.folders.currentItem(), preserve_selection=True,
                                entries=clips if self._open_folder == self._library_root else None)
            return
        self.refresh(folder=self._open_folder, preserve_selection=True)

    def _watch_library_dirs(self):
        directories = self._library_dirs.copy()
        if self._open_folder is not None and self._open_folder.is_dir():
            directories.add(str(self._open_folder))
        watching = set(self._folder_watcher.directories())
        if watching - directories:
            self._folder_watcher.removePaths(sorted(watching - directories))
        if directories - watching:
            self._folder_watcher.addPaths(sorted(directories - watching))

    def _cancel_scan(self, kind):
        previous = self._scans.pop(kind, None)
        if previous:
            previous[0].set()

    def _scan(self, kind, query, apply):
        self._cancel_scan(kind)
        token = threading.Event()
        self._scans[kind] = token, apply
        def run():
            try:
                result = query(token)
            except Exception as exc:
                result = exc
            if not token.is_set():
                try:
                    self.scan_ready.emit((kind, token), result)
                except RuntimeError:
                    pass  # The window closed while the signal was being queued.
        threading.Thread(target=run, name='ClipTool-scan-' + kind, daemon=True).start()

    def _receive_scan(self, request, result):
        kind, token = request
        if token.is_set() or self._closed:
            return
        _, apply = self._scans.pop(kind)
        if isinstance(result, Exception):
            show_warning(self, 'Библиотека', str(result))
        elif not self._deleting_folders and not self._transferring:
            apply(result)

    def refresh(self, *_, folder=None, preserve_selection=False):
        if self._deleting_folders:
            return
        self._cancel_scan('folders')
        self._cancel_scan('files')
        self._dirty_library_dirs.clear()
        favorites = self.mode.currentIndex() == LIBRARY_FAVORITES
        self.folders_title.setVisible(not favorites)
        self.folders.setVisible(not favorites)
        self._favorites_spacer.setVisible(favorites)
        if favorites:
            self._active_list = self.files
            with C.QSignalBlocker(self.folders):
                self.folders.clear()
            self.load_files(None, preserve_selection=preserve_selection)
            return
        recordings = rec.recordings_dir(self.owner.cfg).resolve()
        showing_recordings = self.mode.currentIndex() == 1
        base = recordings if showing_recordings else Path(self.owner.cfg['save_dir']).resolve()
        if not showing_recordings:
            for stage in base.parent.glob('.cliptool-undo-*'):
                if UNDO_FOLDER_PATTERN.fullmatch(stage.name):
                    self._recover_staged_item(stage, expected=base.name)
        def scan(cancel):
            paths, stages = [], []
            watched = set()
            library_children = {}
            # If the configured folder does not yet exist, notice when it is created.
            parent = base
            while not parent.is_dir() and parent != parent.parent:
                parent = parent.parent
            if parent.is_dir():
                watched.add(str(parent))
            for directory, subdirs, _ in os.walk(base):
                if cancel.is_set():
                    return None
                watched.add(directory)
                parent = Path(directory)
                library_children[parent] = {name for name in subdirs
                                            if not EXPORT_FOLDER_PATTERN.fullmatch(name)}
                descendants = []
                for name in sorted(subdirs, key=str.casefold):
                    path = parent / name
                    try:
                        attributes = getattr(path.lstat(), 'st_file_attributes', 0)
                        link = path.is_symlink() or bool(attributes & FILE_ATTRIBUTE_REPARSE_POINT)
                        if not showing_recordings and (path.resolve() if link else path) == recordings:
                            continue
                        if not link and UNDO_FOLDER_PATTERN.fullmatch(name):
                            stages.append(path)
                            continue
                        if not link and EXPORT_FOLDER_PATTERN.fullmatch(name):
                            continue
                    except (OSError, RuntimeError):
                        continue
                    paths.append(path)
                    if not link:
                        descendants.append(name)
                subdirs[:] = descendants
            try:
                root_videos = any(path.is_file() for path in base.glob('*.mp4'))
            except OSError:
                root_videos = False
            return paths, stages, watched, library_children, root_videos

        if not preserve_selection:
            self.select(None)
            with C.QSignalBlocker(self.folders):
                self.folders.clear()
            self._thumbnail_items.clear()
            self._listed_clips = []
            self._open_folder = None
            self.files.clear()
        self._scan('folders', scan, lambda data: self._apply_folders(
            base, showing_recordings, folder, preserve_selection, data))

    def _apply_folders(self, base, showing_recordings, folder, preserve_selection, data):
        paths, stages, watched, library_children, has_root_videos = data
        for stage in stages:
            self._recover_staged_item(stage)
        if preserve_selection:
            folder = self._open_folder or folder
        selected = {self._item_path(item) for item in self.folders.selectedItems()} if preserve_selection else set()
        with C.QSignalBlocker(self.folders):
            self.folders.clear()
            preferred = None
            for path in paths:
                item = W.QListWidgetItem(str(path.relative_to(base)))
                item.setData(C.Qt.ItemDataRole.UserRole, str(path))
                self.folders.addItem(item)
                if path == folder:
                    preferred = item
            if has_root_videos:
                item = W.QListWidgetItem(base.name or str(base))
                item.setData(C.Qt.ItemDataRole.UserRole, str(base))
                item.setData(ROOT_FOLDER_ROLE, True)
                item.setData(DELETABLE_ROOT_ROLE, not showing_recordings and self._root_can_be_deleted(base))
                self.folders.addItem(item)
                if base == folder:
                    preferred = item
            if preferred is not None and preserve_selection:
                self.folders.setCurrentItem(preferred, C.QItemSelectionModel.SelectionFlag.NoUpdate)
                for i in range(self.folders.count()):
                    item = self.folders.item(i)
                    item.setSelected(self._item_path(item) in selected)
            else:
                self.folders.setCurrentItem(preferred or self.folders.item(0))
        self._library_dirs = watched
        self._library_children = library_children
        self._library_root = base
        self._library_root_has_videos = has_root_videos
        self.folders._position_folder_trash()
        self.load_files(self.folders.currentItem(), preserve_selection=preserve_selection)

    @staticmethod
    def _favorite_entries(paths, cancel):
        entries, watched = [], set()
        for path in paths:
            if cancel.is_set():
                return None
            folder = path.parent
            while not folder.is_dir() and folder != folder.parent:
                folder = folder.parent
            if folder.is_dir():
                watched.add(str(folder))
                if folder.parent.is_dir():
                    watched.add(str(folder.parent))
            try:
                info = path.stat()
            except OSError:
                continue
            if S_ISREG(info.st_mode):
                entries.append((info.st_mtime_ns, path))
        entries.sort(key=lambda entry: (entry[0], str(entry[1]).casefold()), reverse=True)
        return entries, watched

    def _set_favorites(self, paths):
        if paths != self._favorites:
            self._favorites = paths
            self.owner.cfg['library_favorites'] = sorted(map(str, paths), key=str.casefold)
            self.owner.persist()

    def _position_star_notice(self):
        notice = self._favorite_notice
        notice.reposition()
        if self._undo_notice.isVisible():
            notice.move(notice.x(), max(0, self._undo_notice.y() - notice.height() - 8))

    def _forget_stars(self, *_):
        self._unstarred.clear()
        self._favorite_notice.dismiss()
        self._undo_shortcut.setEnabled(bool(self._pending_deletions))

    def _restore_stars(self):
        paths = {path for path in self._unstarred if path.is_file()}
        self._forget_stars()
        if paths:
            self._set_favorites(self._favorites | paths)
            self.load_files(None, preserve_selection=True)

    def _toggle_favorite(self, item):
        path = self._item_path(item)
        if not path:
            return
        if self.mode.currentIndex() == LIBRARY_FAVORITES:
            if path not in self._favorites:
                return
            self._set_favorites(self._favorites - {path})
            self._unstarred.add(path)
            count = len(self._unstarred)
            title = 'Убрано из избранного' if count == 1 else f'Убрано из избранного: {count}'
            self._favorite_notice.show_title(title)
            self._position_star_notice()
            self._undo_shortcut.setEnabled(True)
            self.load_files(None, preserve_selection=True)
        else:
            self._set_favorites(self._favorites ^ {path})
            item.setData(CLIP_FAVORITE_ROLE, path in self._favorites)

    def _update_favorite_paths(self, changes):
        if not self._favorites or not changes:
            return
        updated = set()
        changes = sorted(changes, key=lambda pair: len(pair[0].parts), reverse=True)
        for path in self._favorites:
            for source, target in changes:
                if path.is_relative_to(source):
                    if target is not None:
                        updated.add(target / path.relative_to(source))
                    break
            else:
                updated.add(path)
        self._set_favorites(updated)

    def _clip_item(self, modified, path):
        item = W.QListWidgetItem(path.stem)
        item.setToolTip(str(path) if self.mode.currentIndex() == LIBRARY_FAVORITES else path.name)
        item.setData(C.Qt.ItemDataRole.UserRole, str(path))
        stamp = C.QDateTime.fromMSecsSinceEpoch(modified // 1_000_000)
        item.setData(CLIP_MODIFIED_ROLE, stamp.toString('dd.MM · HH:mm'))
        item.setData(CLIP_STAMP_ROLE, modified)
        item.setData(CLIP_FAVORITE_ROLE, path in self._favorites)
        item.setSizeHint(C.QSize(0, CLIP_ROW_HEIGHT))
        item.setIcon(self._thumbnail_placeholder)
        return item

    def load_files(self, item, *_, preserve_selection=False, entries=None):
        folder = self._item_path(item)
        preserve_selection = preserve_selection and folder == self._open_folder
        self._cancel_scan('files')
        if self.mode.currentIndex() == LIBRARY_FAVORITES:
            paths = tuple(self._favorites)
            def loaded(data):
                changed, self._library_dirs = data
                self._apply_files(folder, changed, preserve_selection)
            self._scan('files', lambda cancel: Library._favorite_entries(paths, cancel), loaded)
            return
        elif entries is None and folder is not None:
            if folder != self._open_folder:
                self._open_folder = folder
                self.select(None)
                self._thumbnail_items.clear()
                self._listed_clips = []
                self.files.clear()
            self._watch_library_dirs()
            self._scan('files', lambda cancel: recent_mp4_files(folder, cancel),
                       lambda rows: self._apply_files(folder, rows, preserve_selection))
            return
        else:
            changed = entries or []
        self._apply_files(folder, changed, preserve_selection)

    def _apply_files(self, folder, changed, preserve_selection):
        if preserve_selection and changed == self._listed_clips:
            self._sync_clip()
            self._watch_library_dirs()
            return
        # Most directory notifications just prepend one newly saved clip.
        previous = self._listed_clips
        self._listed_clips = changed
        added = len(changed) - len(previous)
        if (preserve_selection and previous and 0 < added <= 32
                and self.files.count() == len(previous) and changed[added:] == previous):
            with C.QSignalBlocker(self.files):
                for modified, path in reversed(changed[:added]):
                    self.files.insertItem(0, self._clip_item(modified, path))
            self._sync_clip()
            self._watch_library_dirs()
            self._schedule_thumbnails()
            return
        selected = {self._item_path(clip) for clip in self.files.selectedItems()} if preserve_selection else set()
        current = self._item_path(self.files.currentItem()) if preserve_selection else None
        bar = self.files.verticalScrollBar()
        scroll_offset = bar.value() if preserve_selection else 0
        icon_cache = {(path, clip.data(CLIP_STAMP_ROLE)): clip.icon()
                      for path, clip in self._thumbnail_items.items()} if preserve_selection else {}
        self._thumbnail_items.clear()
        self._thumbnail_failures.clear()
        self._thumbnail_retried.clear()
        self._open_folder = folder
        with C.QSignalBlocker(self.files):
            self.files.clear()
            preferred = None
            for modified, path in changed:
                clip = self._clip_item(modified, path)
                self.files.addItem(clip)
                icon = icon_cache.get((path, modified))
                if icon is not None:
                    self._set_thumbnail_icon(clip, path, icon)
                if path == current:
                    preferred = clip
                if path in selected:
                    clip.setSelected(True)
            if preferred is not None:
                self.files.setCurrentItem(preferred, C.QItemSelectionModel.SelectionFlag.NoUpdate)
            elif not self.files.selectedItems():
                self.files.setCurrentRow(0)
        if scroll_offset:
            self.files.doItemsLayout()
            bar.setValue(scroll_offset)
        if preserve_selection:
            self._sync_clip()
        else:
            self.select(self.files.currentItem())
            self._update_actions()
        self._watch_library_dirs()
        self._schedule_thumbnails()

    def _show_edited_clip(self, out, *, replaced=None, renamed=False, preview=None):
        """Update only the edited row. The directory watcher reconciles external changes."""
        if replaced is not None and replaced != out:
            self._update_favorite_paths([(replaced, out)])
        if self._closed:
            return
        if self.mode.currentIndex() == LIBRARY_FAVORITES:
            self.load_files(None, preserve_selection=True)
            return
        if self._open_folder != out.parent:
            return
        try:
            modified = out.stat().st_mtime_ns
        except OSError:
            self.load_files(self.folders.currentItem(), preserve_selection=True)
            return
        self._cancel_scan('files')
        self._stop_prefetch()
        icon = None
        with C.QSignalBlocker(self.files):
            for row in range(len(self._listed_clips) - 1, -1, -1):
                _, path = self._listed_clips[row]
                if path == replaced or path == out:
                    old = self._thumbnail_items.pop(path, None)
                    if renamed and old is not None:
                        icon = old.icon()
                    self._listed_clips.pop(row)
                    self.files.takeItem(row)
            sort_key = (modified, out.name.casefold())
            row = next((i for i, (stamp, path) in enumerate(self._listed_clips)
                        if (stamp, path.name.casefold()) < sort_key), len(self._listed_clips))
            self._listed_clips.insert(row, (modified, out))
            item = self._clip_item(modified, out)
            self.files.insertItem(row, item)
            if icon is not None:
                self._set_thumbnail_icon(item, out, icon)
            self.files.setCurrentItem(item, C.QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.files.scrollToItem(item)
        self.select(item, preview=preview)
        self._update_actions()
        self._schedule_thumbnails()

    def _schedule_thumbnails(self, *_):
        if self._closed or self._deleting_folders:
            return
        if not self._thumbnail_timer.isActive():
            self._thumbnail_timer.start()
        self._prefetch_timer.start()

    @staticmethod
    def _thumbnail_icon(image):
        size = C.QSize(THUMBNAIL_WIDTH, THUMBNAIL_HEIGHT)
        tile = G.QPixmap(size)
        tile.fill(C.Qt.GlobalColor.transparent)
        fitted = image.scaled(size, C.Qt.AspectRatioMode.KeepAspectRatio, C.Qt.TransformationMode.SmoothTransformation)
        painter = G.QPainter(tile)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        mask = G.QPainterPath()
        mask.addRoundedRect(C.QRectF(0, 0, size.width(), size.height()), 13, 13)
        painter.setClipPath(mask)
        painter.fillPath(mask, G.QColor('#201331'))
        painter.drawImage(C.QPoint((size.width() - fitted.width()) // 2, (size.height() - fitted.height()) // 2),
                          fitted)
        painter.end()
        tile.setDevicePixelRatio(2)
        return G.QIcon(tile)

    def _set_thumbnail_icon(self, item, path, icon):
        self._paint_thumbnail(item, icon, True)
        self._thumbnail_items.pop(path, None)
        self._thumbnail_items[path] = item
        if len(self._thumbnail_items) > self.MAX_THUMBNAIL_ICONS:
            oldest = next(iter(self._thumbnail_items))
            old_item = self._thumbnail_items.pop(oldest)
            self._paint_thumbnail(old_item, self._thumbnail_placeholder, False)

    def _paint_thumbnail(self, item, icon, ready):
        # Rows have fixed dimensions. Only their pixels change.
        with C.QSignalBlocker(self.files.model()):
            item.setIcon(icon)
            item.setData(CLIP_THUMBNAIL_ROLE, ready)
        self.files.viewport().update(self.files.visualItemRect(item))

    def _receive_thumbnail(self, request, image):
        if self._closed or not self.files.isVisible():
            return
        row, path, modified = request
        item = self.files.item(row)
        if item is None or self._item_path(item) != path or item.data(CLIP_STAMP_ROLE) != modified:
            return
        if image is None:
            key = path, modified
            if key in self._thumbnail_retried:
                self._thumbnail_failures.add(key)
            else:
                self._thumbnail_retried.add(key)
                self._prefetch_timer.start()
        elif not item.data(CLIP_THUMBNAIL_ROLE):
            self._set_thumbnail_icon(item, path, self._thumbnail_icon(image))

    @staticmethod
    def _item_path(item):
        return Path(item.data(C.Qt.ItemDataRole.UserRole)) if item is not None else None

    @staticmethod
    def _selected_item(view):
        current = view.currentItem()
        if current and current.isSelected():
            return current
        return next(iter(view.selectedItems()), None)

    def _sync_folder(self, *_):
        item = self._selected_item(self.folders)
        if self._item_path(item) != self._open_folder:
            self.load_files(item)
        else:
            self._update_actions()

    def _sync_clip(self, *_):
        item = self._selected_item(self.files) if len(self.files.selectedItems()) == 1 else None
        if self._item_path(item) != self.path:
            self.select(item)
        self._update_actions()

    def _activate_list(self, view):
        self._active_list = view
        self._update_actions()

    def _update_actions(self):
        for button in (self.save_button, self.copy_button, self.rename_button):
            button.setEnabled(self.path is not None and not self._trim_in_progress)
        items = self._selected_paths(self._active_list, for_delete=True)
        self.delete_button.setEnabled(bool(items) and not self._trim_in_progress)
        self.delete_button.setAccessibleDescription('Удалить выделенные элементы')

    def _selected_paths(self, view, *, for_delete=False):
        if view is None:
            return []
        return [self._item_path(item) for item in view.selectedItems()
                if not item.data(ROOT_FOLDER_ROLE) or (for_delete and item.data(DELETABLE_ROOT_ROLE))]

    @staticmethod
    def _top_level_paths(paths):
        unique = dict.fromkeys(paths)
        return [path for path in unique if all(parent not in unique for parent in path.parents)]

    def _configured_library_root(self):
        if self.mode.currentIndex() == 1:
            return rec.recordings_dir(self.owner.cfg).resolve()
        return Path(self.owner.cfg['save_dir']).resolve()

    def _destination(self, view=None):
        if view is self.folders:
            item = self._selected_item(self.folders)
            return self._item_path(item) or self._configured_library_root()
        return self._open_folder or self._configured_library_root()

    def _list_command(self, view, command):
        self._activate_list(view)
        paths = self._selected_paths(view)
        if command == 'all':
            with C.QSignalBlocker(view):
                view.selectAll()
                for item in view.selectedItems():
                    if item.data(ROOT_FOLDER_ROLE):
                        item.setSelected(False)
            (self._sync_folder if view is self.folders else self._sync_clip)()
        elif command in ('cut', 'copy'):
            self._set_file_clipboard(self._top_level_paths(paths), cut=command == 'cut')
        elif command == 'paste':
            if self.mode.currentIndex() != LIBRARY_FAVORITES:
                self._paste_files(self._destination(view))
        elif command == 'delete':
            self._delete_paths(self._selected_paths(view, for_delete=True), folders=view is self.folders)
        elif command == 'rename' and len(paths) == 1:
            self._rename_library_item(paths[0], folder=view is self.folders)

    def _set_file_clipboard(self, paths, *, cut):
        if not paths:
            return
        data = C.QMimeData()
        data.setUrls([C.QUrl.fromLocalFile(str(path)) for path in paths])
        data.setData(CLIPBOARD_MOVE_FORMAT, (2 if cut else 1).to_bytes(4, 'little'))
        self._clipboard.setMimeData(data)

    def _file_clipboard(self):
        data = self._clipboard.mimeData()
        if data is None or not data.hasUrls():
            return [], False
        paths = [Path(url.toLocalFile()) for url in data.urls() if url.isLocalFile()]
        effect = int.from_bytes(bytes(data.data(CLIPBOARD_MOVE_FORMAT)), 'little')
        return paths, bool(effect & 2)

    def _refresh_cut_marks(self):
        paths, cut = self._file_clipboard()
        for view in (self.files, self.folders):
            view.cut_paths = {str(path) for path in paths} if cut else set()
            view.viewport().update()

    def _paste_files(self, folder):
        paths, cut = self._file_clipboard()
        self._transfer_paths(paths, folder, move=cut, clipboard=paths if cut else None)

    def _finish_transfer(self, result):
        folder, move, paths, done, action, errors = result
        self._transferring = False
        self.setEnabled(True)
        if done and paths and self._file_clipboard() == (paths, True):
            remaining = [path for path in paths
                         if path not in done and all(parent not in done for parent in path.parents)]
            if remaining:
                self._set_file_clipboard(remaining, cut=True)
            else:
                self._clipboard.clear()
        if move and done:
            self._update_favorite_paths([(path, folder / path.name) for path in done])
        if not self._closed:
            self.refresh(folder=folder)
        if errors:
            show_warning(self.owner if self._closed else self, action, '\n'.join(errors))
        self._release_if_closed()

    @staticmethod
    def _video_stem(text):
        name = text.strip()
        if name.lower().endswith('.mp4'):
            name = name[:-4].strip()
        if not name or name.endswith('.') or os.path.isreserved(name) or any(
                char in name for char in '<>:"/\\|?*'):
            return None
        return name

    def _name_prompt(self, title, prompt, default, action, *, folder):
        dialog = ClipDialog(self, title, prompt, confirm=action, input_text=default)
        while dialog.exec() == W.QDialog.DialogCode.Accepted:
            name = dialog.input.text().strip()
            if not folder:
                name = self._video_stem(name)
            if name and name not in ('.', '..') and not os.path.isreserved(name) and not any(
                    char in name for char in '<>:"/\\|?*'):
                return name
            show_warning(self, title, 'Введите имя без запрещённых символов Windows.')
        return None

    def _rename_library_item(self, path, *, folder):
        if self._trim_in_progress:
            return
        name = self._name_prompt('Переименование', 'Введите новое имя.',
                                 path.name if folder else path.stem, 'Переименовать', folder=folder)
        if name is None:
            return
        target = path.with_name(name if folder else name + path.suffix)
        if target.name == path.name:
            return
        if not folder:
            return self._rename_clip(path, target, bump_time=False)
        self._commit_deletions()
        if self.path and (self.path == path or path in self.path.parents):
            self.select(None)
        try:
            path.rename(target)
        except OSError as exc:
            self._sync_clip()
            return show_warning(self, 'Не удалось переименовать', str(exc))
        self._update_favorite_paths([(path, target)])
        base = self._configured_library_root()
        if path.parent == base and self.mode.currentIndex() == 1:
            game = core._ClipFolderName(path.name, "recording:" + path.name)
            _, key, routes = core._clip_folder_route(base, game)
            core._remember_clip_folder(target, key, routes)
        if self._library_root != base or self._scans.get('folders'):
            self.refresh(folder=target)
            return
        with C.QSignalBlocker(self.folders):
            for row in range(self.folders.count()):
                item = self.folders.item(row)
                old = self._item_path(item)
                if old and old.is_relative_to(path):
                    new = target / old.relative_to(path)
                    item.setData(C.Qt.ItemDataRole.UserRole, str(new))
                    item.setText(str(new.relative_to(base)))
                    if new == target:
                        self.folders.setCurrentItem(item)
        def moved(old):
            return target / old.relative_to(path) if old.is_relative_to(path) else old
        self._library_dirs = {str(moved(Path(d))) for d in self._library_dirs}
        self._library_children = {moved(d): names for d, names in self._library_children.items()}
        siblings = self._library_children.get(path.parent)
        if siblings is not None:
            siblings.discard(path.name)
            siblings.add(target.name)
        self.load_files(self.folders.currentItem())

    def _delete_current(self):
        self._delete_paths(self._selected_paths(self._active_list, for_delete=True),
                           folders=self._active_list is self.folders)

    def _delete_item(self, item):
        if item is not None and (not item.data(ROOT_FOLDER_ROLE) or item.data(DELETABLE_ROOT_ROLE)):
            path = self._item_path(item)
            folder = item.listWidget() is self.folders
            C.QTimer.singleShot(0, self, lambda: self._delete_paths([path], folders=folder))

    @staticmethod
    def _root_can_be_deleted(path):
        if path == path.parent:
            return False
        protected = [Path.home(), core.BASE, core.DATA]
        for key in ('SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData', 'OneDrive'):
            if os.environ.get(key):
                protected.append(Path(os.environ[key]))
        for kind in (C.QStandardPaths.StandardLocation.DesktopLocation,
                     C.QStandardPaths.StandardLocation.DocumentsLocation,
                     C.QStandardPaths.StandardLocation.DownloadLocation,
                     C.QStandardPaths.StandardLocation.MoviesLocation,
                     C.QStandardPaths.StandardLocation.PicturesLocation,
                     C.QStandardPaths.StandardLocation.MusicLocation):
            protected.extend(map(Path, filter(None, C.QStandardPaths.standardLocations(kind))))
        return not any(protected_path.resolve().is_relative_to(path) for protected_path in protected)

    def _delete_paths(self, paths, *, folders):
        if not paths or self._trim_in_progress or self._closed or self._deleting_folders:
            return
        paths = self._top_level_paths(paths)
        if folders:
            detail = '\n'.join(map(str, paths[:4]))
            if len(paths) > 4:
                detail += f'\nЕщё папок: {len(paths) - 4}'
            dialog = ClipDialog(self, 'Удаление папок' if len(paths) > 1 else 'Удаление папки',
                                'Переместить выбранные папки со всем содержимым в корзину?',
                                detail=detail, confirm='Удалить', danger=True)
            if dialog.exec() != W.QDialog.DialogCode.Accepted or self._trim_in_progress:
                return
            clips = Path(self.owner.cfg['save_dir']).resolve()
            recordings = rec.recordings_dir(self.owner.cfg).resolve()
            targets = [path.resolve() for path in paths]
            saving_clip = self.owner._clip_busy and any(
                path.is_relative_to(clips) or clips.is_relative_to(path) for path in targets)
            saving_recording = (self.owner.recorder.state != rec.IDLE or self.owner.recorder.finalizing) and any(
                path.is_relative_to(recordings) or recordings.is_relative_to(path) for path in targets)
            if saving_clip or saving_recording:
                return show_warning(self, 'Удаление папки', 'Дождитесь окончания записи или сохранения клипа.')
            self._begin_folder_deletion(paths)
            return
        if self.path and any(self.path == path or path in self.path.parents for path in paths):
            self.select(None)

        errors = []
        for path in paths:
            try:
                self._stage_deletion(path, folder=False)
            except OSError as exc:
                errors.append(f'{path}\n{exc}')
        self.load_files(self.folders.currentItem(), preserve_selection=True)
        self._show_deletion_result(errors)

    def _begin_folder_deletion(self, paths):
        self._deleting_folders = True
        self._undo_shortcut.setEnabled(False)
        if self._undo_notice.animation.state() == C.QAbstractAnimation.State.Running:
            self._undo_notice.animation.pause()
        self.split.setEnabled(False)
        self._folder_refresh_timer.stop()
        self._stop_prefetch()
        for decoder in self._thumbnail_decoders:
            decoder.deleteLater()
        self._thumbnail_decoders.clear()
        for process in self._thumbnail_jobs:
            self._thumbnail_jobs[process] = None
        if self.path and any(self.path.is_relative_to(path) for path in paths):
            self.select(None)
            self.player.setVideoOutput(None)
            self.player.deleteLater()
            self.player = self._create_player()
            self._media_source = MediaFileSource(self.player)
        watching = [directory for directory in self._folder_watcher.directories()
                    if any(Path(directory).is_relative_to(path) for path in paths)]
        if watching:
            self._folder_watcher.removePaths(watching)

        errors = []
        current_folder = self._open_folder
        deadline = time.monotonic() + 2.0

        def move_folders(remaining):
            nonlocal current_folder
            if self._closed:
                return
            retry = []
            for path in remaining:
                try:
                    self._stage_deletion(path, folder=True)
                    if current_folder and current_folder.is_relative_to(path):
                        current_folder = path.parent
                except OSError as exc:
                    if getattr(exc, 'winerror', None) in (5, 32, 33) and time.monotonic() < deadline:
                        retry.append(path)
                    else:
                        errors.append(f'{path}\n{exc}')
            if retry:
                C.QTimer.singleShot(100, self, lambda: move_folders(retry))
                return
            self._deleting_folders = False
            self.split.setEnabled(True)
            self.refresh(folder=current_folder)
            self._show_deletion_result(errors)

        # Return to Qt so it can destroy the stopped decoders and close their files.
        C.QTimer.singleShot(0, self, lambda: move_folders(paths))

    def _stage_deletion(self, path, *, folder):
        stage = Path(tempfile.mkdtemp(prefix='.cliptool-undo-', dir=path.parent))
        staged = stage / path.name
        try:
            path.rename(staged)
        except OSError:
            stage.rmdir()
            raise
        if folder:
            self._pending_deletions = [
                (original, staged / previous.relative_to(path) if path in previous.parents else previous, is_folder)
                for original, previous, is_folder in self._pending_deletions
            ]
        self._pending_deletions.append((path, staged, folder))

    def _show_deletion_result(self, errors):
        if errors:
            show_warning(self, 'Не удалось удалить', '\n'.join(errors))
        if self._pending_deletions:
            self._undo_shortcut.setEnabled(True)
            self._undo_notice.begin(len(self._pending_deletions),
                                    sum(folder for _, _, folder in self._pending_deletions))
            if self._unstarred:
                self._position_star_notice()

    @staticmethod
    def _trash_path(path):
        entry = C.QFile(str(path))
        if not entry.moveToTrash():
            raise OSError(entry.errorString())

    @staticmethod
    def _restore_staged_item(original, staged, *, folder):
        target = original
        suffix = 2
        while os.path.lexists(target):
            name = original.name if folder else original.stem
            extension = '' if folder else original.suffix
            target = original.with_name(f'{name} ({suffix}){extension}')
            suffix += 1
        staged.rename(target)
        try:
            staged.parent.rmdir()
        except OSError:
            pass
        return target

    def _recover_staged_item(self, stage, *, expected=None):
        if any(staged.parent == stage for _, staged, _ in self._pending_deletions):
            return
        try:
            if getattr(stage.lstat(), 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                return
            files = list(stage.iterdir())
            if not files and expected is None:
                stage.rmdir()
            elif len(files) == 1:
                item = files[0]
                folder = item.is_dir()
                if expected is not None:
                    if folder and item.name.casefold() == expected.casefold():
                        self._restore_staged_item(stage.parent / item.name, item, folder=True)
                elif folder or (item.suffix.lower() == '.mp4' and item.is_file()):
                    self._restore_staged_item(stage.parent / item.name, item, folder=folder)
        except OSError:
            pass

    def _finish_pending_deletions(self, *, restore):
        pending, self._pending_deletions = self._pending_deletions, []
        self._undo_shortcut.setEnabled(bool(self._unstarred))
        self._undo_notice.dismiss()
        if not pending:
            return
        errors = []
        failed = []
        restored = []
        restored_folder = None
        # A staged child moves along with the parent. Restore parents first so
        # every child can return to its original place inside the restored tree.
        for original, staged, folder in sorted(pending, key=lambda item: len(item[1].parts)):
            destination = original
            source = staged
            for previous_original, previous_stage, previous_target in reversed(restored):
                if previous_stage in staged.parents:
                    source = previous_target / staged.relative_to(previous_stage)
                    if previous_original in original.parents:
                        destination = previous_target / original.relative_to(previous_original)
                    break
            try:
                target = self._restore_staged_item(destination, source, folder=folder)
                restored.append((original, staged, target))
                if restore and folder and restored_folder is None:
                    restored_folder = target
            except OSError as exc:
                failed.append(source)
                errors.append(f'{original.name} — {exc}')
        trashed = set()
        if not restore:
            targets = self._top_level_paths(target for _, _, target in restored)
            for target in targets:
                if any(target in source.parents for source in failed):
                    continue
                try:
                    self._trash_path(target)
                    trashed.add(target)
                except OSError as exc:
                    errors.append(f'{target.name} — {exc}')
        self._update_favorite_paths([
            (original, None if any(target.is_relative_to(path) for path in trashed) else target)
            for original, _, target in restored])
        if not self._closed:
            self.refresh(folder=restored_folder or self._open_folder, preserve_selection=restored_folder is None)
        if errors:
            show_warning(self, 'Не удалось восстановить' if restore else 'Не удалось переместить в корзину',
                         '\n'.join(errors))

    def _undo_deletions(self):
        if self._pending_deletions:
            self._finish_pending_deletions(restore=True)
        elif self._unstarred:
            self._restore_stars()

    def _commit_deletions(self):
        self._finish_pending_deletions(restore=False)

    def _move_paths(self, paths, folder):
        self._transfer_paths(paths, folder, move=True)

    def _transfer_paths(self, paths, folder, *, move, clipboard=None):
        if not paths or self._transferring:
            return set()
        if self._trim_in_progress:
            show_warning(self, 'ClipTool', 'Дождитесь сохранения клипа.')
            return set()
        sources = self._top_level_paths(paths)
        if move:
            sources = [path for path in sources if path.parent != folder]
        if not sources:
            return set()
        errors = []
        destinations = set()
        resolved_folder = folder.resolve()
        library_root = self._configured_library_root()
        directory_sources = {path for path in sources if path.is_dir()}
        for path in sources:
            destination = folder / path.name
            if path in directory_sources and resolved_folder != library_root:
                errors.append(f'{path.name} — папки можно переносить и копировать только в корень библиотеки.')
            elif path in directory_sources and resolved_folder.is_relative_to(path.resolve()):
                errors.append(f'{path.name} — папку нельзя поместить в неё же.')
            elif not path.exists():
                errors.append(f'{path.name} — исходный файл или папка больше не существует.')
            elif destination.name.casefold() in destinations or os.path.lexists(destination):
                errors.append(f'{path.name} — в папке назначения уже есть такой объект.')
            destinations.add(destination.name.casefold())
        if not folder.is_dir():
            errors.append('Папка назначения не существует.')
        action = 'Перенос' if move else 'Копирование'
        if errors:
            show_warning(self, action, '\n'.join(errors))
            return set()
        if directory_sources:
            self._commit_deletions()
        if move and self.path and any(self.path == path or path in self.path.parents for path in sources):
            self.select(None)
        self._transferring = True
        self.setEnabled(False)
        self._stop_prefetch()
        def work():
            done = set()
            for path in sources:
                destination = folder / path.name
                try:
                    if os.path.lexists(destination):
                        raise FileExistsError('В папке назначения уже есть такой объект.')
                    if move and path.is_dir():
                        shutil.move(str(path), str(destination))
                    elif move and path.drive.casefold() == destination.drive.casefold():
                        path.rename(destination)
                    else:
                        with tempfile.TemporaryDirectory(prefix='.cliptool-copy-', dir=folder) as temp:
                            staged = Path(temp) / path.name
                            if path.is_dir():
                                shutil.copytree(path, staged, symlinks=True)
                            else:
                                shutil.copy2(path, staged)
                            staged.rename(destination)
                        if move:
                            path.unlink()
                    done.add(path)
                except Exception as exc:
                    errors.append(f'{path.name} — {exc}')
            self.transfer_ready.emit((folder, move, clipboard, done, action, errors))
        threading.Thread(target=work, name='ClipTool-transfer', daemon=True).start()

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
            show_warning(self, 'ClipTool', f'Не удалось открыть проводник: {e}')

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
            show_warning(self, 'ClipTool', f'Не удалось открыть проводник: {e}')

    def _create_player(self):
        from PySide6.QtMultimedia import QMediaPlayer

        player = QMediaPlayer(self)
        player.setVideoSink(self._playback_sink)
        player.positionChanged.connect(self._position_changed)
        player.durationChanged.connect(self.duration)
        player.mediaStatusChanged.connect(self._media_status)
        player.playbackStateChanged.connect(self._play_state_changed)
        return player

    def select(self, item, *_, preview=None):
        from PySide6.QtMultimedia import QVideoFrame

        # A selection only needs a still. Starting playback here leaves the
        # entire decoder and its frame queue allocated while the user browses.
        self._selection_token += 1
        self._preview_pending = None
        self._preview_timer.stop()
        self._stop_prefetch()
        if self._preview_process is not None:
            self._preview_process.cancel()
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._priming_first_frame = False
        self._resume_after_seek = False
        self._restart_at_trim_start = False
        self._preview_has_frame = False
        self._has_started_playback = False
        self.path = None
        self._pending_seek_position = 0
        self._last_applied_seek_position = -1
        self.duration(0)
        self.preview_layer.set_image(G.QImage())
        self.video_stack.setCurrentWidget(self.preview_layer)
        self.player.setAudioOutput(None)
        self.player.stop()
        self._media_source.close()
        self.video_widget.videoSink().setVideoFrame(QVideoFrame())
        self.crop_overlay.native_size = C.QSizeF(0, 0)
        self.crop_overlay.sel = C.QRectF()
        self.crop_overlay.set_active(False)
        has_clip = item is not None
        self.play_button.setEnabled(has_clip)
        self.full_button.setEnabled(has_clip)
        self.name.setEnabled(has_clip)
        if not item:
            self.title.setText('Выберите видео')
            self.title.setToolTip('')
            self.name.clear()
            self.preview_layer.show()
            self._schedule_thumbnails()
            return

        self.path = Path(item.data(C.Qt.ItemDataRole.UserRole))
        selected_path = self.path
        self.title.setText(selected_path.name)
        self.title.setToolTip(selected_path.name)
        self.name.setText(selected_path.stem)
        self._position_changed(0)
        self._media_source.open(selected_path)

        if preview is not None:
            self._set_preview_image(*preview)
            return
        self._preview_pending = (self._selection_token, selected_path)
        if self._frame_cache.has(selected_path):
            self._start_pending_preview()
        else:
            self._preview_timer.start(30)  # debounce for held arrow keys

    def _preview_timeout(self):
        if self._preview_pending is None or self._closed:
            return
        self._start_pending_preview()

    def _start_pending_preview(self):
        # Keep only the newest selection while a cancelled decode is unwinding.
        if self._closed or self._preview_pending is None or self._preview_jobs:
            return
        token, selected_path = self._preview_pending
        self._preview_pending = None
        process = StillFrameProcess()
        self._preview_process = process
        self._preview_jobs += 1
        ffmpeg = self.owner.ffmpeg
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)  # the user is waiting: normal priority
        result_signal = self._still_frame_bus.ready
        cache = self._frame_cache

        def decode_first_frame():
            image, error = None, ''
            native_size = None
            try:
                if not process.cancelled:
                    image, native_size = cache.load(selected_path)
                    if image is None and not process.cancelled:
                        image, error = grab_first_frame(ffmpeg, selected_path, process, flags)
                        if image is not None and not process.cancelled:
                            native_size = image.size()
                            cache.store(selected_path, image)
                            image = compact_preview(image)
            except Exception as exc:
                image, error = None, str(exc)
            result_signal.emit(token, None if process.cancelled else image, native_size, error)

        threading.Thread(target=decode_first_frame, name='ClipTool-first-frame', daemon=True).start()

    def _still_frame_ready(self, token, image, native_size, error):
        self._preview_jobs = max(0, self._preview_jobs - 1)
        self._preview_process = None
        if self._closed:
            self._release_if_closed()
            return
        self._schedule_thumbnails()
        if token != self._selection_token or self.path is None:
            if not self._preview_timer.isActive():
                self._start_pending_preview()
            return
        if image is None or image.isNull():
            message = 'Не удалось получить первый кадр выбранного видео.'
            if error:
                message += ' ' + error
            self.owner.bus.event.emit('status', message)
            if (not self._has_started_playback and not self._pending_seek_position
                    and self.player.mediaStatus() != self.player.MediaStatus.InvalidMedia):
                # If external decoding failed, let the existing player decode
                # just one muted frame without starting normal playback.
                self._priming_first_frame = True
                self._prime_timeout.start()
                self.player.play()
            return
        if not self._preview_has_frame:
            self._set_preview_image(image, native_size)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == C.QEvent.Type.WindowStateChange and hasattr(self, '_thumbnail_timer'):
            if self.isMinimized():
                self._stop_prefetch()
            else:
                self._schedule_thumbnails()

    def _stop_prefetch(self):
        self._thumbnail_timer.stop()
        self._prefetch_timer.stop()
        self._thumbnail_request = None
        self._cancel_thumbnail_jobs()

    def _cancel_thumbnail_jobs(self):
        for process, decoder in self._thumbnail_jobs.items():
            process.cancel()
            if decoder is not None:
                decoder.cancel()

    def _run_prefetch(self, *, decode=True):
        """Read visible thumbnails off the GUI thread. Decode misses after scrolling stops."""
        if self._closed or self._deleting_folders or self._transferring or not self.files.isVisible() or not self.files.count():
            return
        if self.isMinimized() or not self.isVisible():
            return
        decode = (decode and not self._trim_in_progress and not self.files.verticalScrollBar().isSliderDown()
                  and self.files._wheel_scroll.state() != C.QAbstractAnimation.State.Running)
        playing = self.player.playbackState() == self.player.PlaybackState.PlayingState
        if self._thumbnail_jobs:
            if not decode and self._prefetch_decoding:
                self._cancel_thumbnail_jobs()
            self._thumbnail_request = bool(decode or self._thumbnail_request)
            return

        viewport = self.files.viewport()
        pitch = CLIP_ROW_HEIGHT + 2 * self.files.spacing()
        if viewport.height() <= 0:
            return
        x = viewport.width() // 2
        first_row = 0
        # A partially visible row can begin in the inter-row gap.
        for y in range(min(viewport.height(), 2 * self.files.spacing() + 2)):
            index = self.files.indexAt(C.QPoint(x, y))
            if index.isValid():
                first_row = index.row()
                break
        end = min(self.files.count(), first_row + viewport.height() // pitch + 2)
        rows = [*range(first_row, end), *range(end, min(end + (2 if playing else 6), self.files.count())),
                *range(first_row - 1, max(-1, first_row - 3), -1)]
        requests = []
        for row in rows:
            item = self.files.item(row)
            path, stamp = self._item_path(item), item.data(CLIP_STAMP_ROLE)
            if item.data(CLIP_THUMBNAIL_ROLE):
                self._thumbnail_items.pop(path, None)
                self._thumbnail_items[path] = item
            elif (path, stamp) not in self._thumbnail_failures:
                requests.append((row, path, stamp))
        if not requests:
            return

        queue = SimpleQueue()
        batch_size = 3 if decode and not playing and len(requests) >= 5 else 1
        for offset in range(0, len(requests), batch_size):
            queue.put(requests[offset:offset + batch_size])
        worker_count = min(len(requests), self.THUMBNAIL_WORKERS) if decode and not playing else 1
        if batch_size > 1:
            worker_count = min(worker_count, 2)
        while decode and len(self._thumbnail_decoders) < worker_count:
            self._thumbnail_decoders.append(ThumbnailDecoder(self))
        self._prefetch_decoding = decode
        ffmpeg = self.owner.ffmpeg
        flags = (getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                 | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        cache = self._frame_cache
        bus = self._still_frame_bus

        def work(process, decoder):
            try:
                while not process.cancelled:
                    try:
                        group = queue.get_nowait()
                    except Empty:
                        break
                    missing = []
                    for request in group:
                        if process.cancelled:
                            return
                        _, path, stamp = request
                        image = cache.thumbnail(path, stamp)
                        if not image.isNull():
                            bus.thumbnail_ready.emit(request, image)
                        elif decode:
                            missing.append(request)
                    if not missing or process.cancelled:
                        continue
                    images = thumbnail_strip(ffmpeg, missing, process, flags) if len(missing) > 1 else None
                    for i, request in enumerate(missing):
                        if process.cancelled:
                            return
                        _, path, stamp = request
                        if images:
                            image = images[i]
                        else:
                            try:
                                image, _ = grab_first_frame(ffmpeg, path, process, flags, thumbnail=True)
                            except (OSError, subprocess.TimeoutExpired):
                                image = None
                            if image is None and not process.cancelled:
                                image = decoder.read(path, process)
                        if not process.cancelled:
                            bus.thumbnail_ready.emit(request, image)
                            if image is not None:
                                cache.store(path, image, thumbnail=True, modified=stamp)
            except RuntimeError:
                pass  # The library can close while the worker is finishing.
            finally:
                try:
                    bus.thumbnails_finished.emit(process)
                except RuntimeError:
                    pass

        for index in range(worker_count):
            process = StillFrameProcess()
            decoder = self._thumbnail_decoders[index] if decode else None
            self._thumbnail_jobs[process] = decoder
            worker = threading.Thread(target=work, args=(process, decoder),
                                      name='ClipTool-thumbnails', daemon=True)
            try:
                worker.start()
            except RuntimeError:
                self._thumbnail_jobs.pop(process)
        if not self._thumbnail_jobs:
            self._prefetch_decoding = False

    def _thumbnail_batch_finished(self, process):
        self._thumbnail_jobs.pop(process, None)
        if self._thumbnail_jobs:
            return
        self._prefetch_decoding = False
        if self._closed:
            self._release_if_closed()
            return
        pending = self._thumbnail_request
        self._thumbnail_request = None
        if pending is not None:
            self._run_prefetch(decode=pending and not self._prefetch_timer.isActive())

    def _set_preview_image(self, image, native_size=None):
        native_size = image.size() if native_size is None else native_size
        image = compact_preview(image)
        self.preview_layer.set_image(image)
        selected = self.files.currentItem()
        if selected is not None and self._item_path(selected) == self.path:
            self._set_thumbnail_icon(selected, self.path, self._thumbnail_icon(image))
        self._preview_has_frame = True
        self.crop_overlay.set_native_size(native_size.width(), native_size.height())
        self.crop_overlay.set_active(True)
        self._update_crop_rect()
        if not self._has_started_playback and self._last_applied_seek_position < 0:
            self.video_stack.setCurrentWidget(self.preview_layer)

    def _media_status(self, status):
        if status == self.player.MediaStatus.InvalidMedia:
            self.owner.bus.event.emit('error', 'Не удалось открыть этот видеофайл. Возможно, MP4 ещё не завершён или повреждён.')
        elif status in (self.player.MediaStatus.LoadedMedia, self.player.MediaStatus.BufferedMedia):
            # A seek requested during media loading is applied as soon as Qt reports
            # the file ready/seekable. Do not start playback as a side effect.
            if self._pending_seek_position and self.player.isSeekable():
                C.QTimer.singleShot(0, self._apply_pending_seek)
        # Deliberately do not call play() here. Loading a selected item is preview-only.

    def _position_changed(self, pos):
        # A marker seek may report its position after the mouse is released.
        # Keep the white playhead independent until the user starts playback.
        if (self.path is None or self._priming_first_frame or self.seek.isSliderDown()
                or self._restart_at_trim_start):
            return
        dur = max(0, self.player.duration())
        _, end = self.seek.values()
        if 0 < end < dur and pos >= end and self.player.playbackState() == self.player.PlaybackState.PlayingState:
            self.player.pause()
            pos = end
        with C.QSignalBlocker(self.seek):
            self.seek.setValue(pos)
        self.time_label.setText(f'{self.seek.value()/1000:.1f} / {dur/1000:.1f} сек')

    def _reserve_time_label(self, duration_ms):
        self.time_label.ensurePolished()
        metrics = self.time_label.fontMetrics()
        digit = max('0123456789', key=metrics.horizontalAdvance)
        seconds = f'{max(0, duration_ms) / 1000:.1f}'
        sample = ''.join(digit if char.isdigit() else char for char in seconds)
        width = metrics.horizontalAdvance(f'{sample} / {sample} \u0441\u0435\u043a') + 4
        self.time_label.setFixedWidth(width)

    def duration(self, n):
        n = max(0, n) if self.path is not None else 0
        self._reserve_time_label(n)
        with C.QSignalBlocker(self.seek):
            self.seek.setRange(0, n)
            self.seek.setValues(0, n)
        self.seek.setEnabled(n > 0)
        self.time_label.setText(f'{self.seek.value()/1000:.1f} / {n/1000:.1f} сек')
        self._update_trim_labels(0, n)

    def _update_trim_labels(self, low_ms, high_ms):
        total = max(0, self.player.duration())
        if self.path is None or (low_ms <= 0 and high_ms >= total):
            self.trim_info.setText('')
        else:
            seconds = f'{(high_ms - low_ms)/1000:.2f}'.replace('.', ',')
            self.trim_info.setText(f'Итог {seconds} сек')

    def _trim_from_slider(self, low_ms, high_ms):
        self._restart_at_trim_start = True
        self.time_label.setText(f'{self.seek.value()/1000:.1f} / {self.player.duration()/1000:.1f} сек')
        self._update_trim_labels(low_ms, high_ms)

    def play(self):
        if not self.path:
            return
        if self._priming_first_frame:
            self._stop_preview_priming()
        if self.player.playbackState() == self.player.PlaybackState.PlayingState:
            self.player.pause()
            self._show_frame_preview()
            return

        self.player.setAudioOutput(self.audio)
        duration = max(0, self.player.duration())
        pos = self.seek.value()
        start, end = self.seek.values()
        # Replay from the selected trim start, not the original file start.
        if (self._restart_at_trim_start or self.player.mediaStatus() == self.player.MediaStatus.EndOfMedia
                or (end > 0 and pos >= end)):
            pos = start
            with C.QSignalBlocker(self.seek):
                self.seek.setValue(pos)
            self.time_label.setText(f'{pos/1000:.1f} / {duration/1000:.1f} сек')

        self._restart_at_trim_start = False
        self._pending_seek_position = pos
        self._last_applied_seek_position = -1
        self._apply_pending_seek()
        self._has_started_playback = True
        self.video_stack.setCurrentWidget(self.video_viewport)
        self.player.play()

    def rename(self):
        if not self.path or self._trim_in_progress:
            return
        stem = self._video_stem(self.name.text())
        if not stem:
            return show_warning(self, 'Переименование', 'Введите допустимое имя файла Windows.')
        out = self.path.with_name(stem + self.path.suffix)
        if out.name == self.path.name:
            return
        if out != self.path and out.exists():
            return show_warning(self, 'ClipTool', 'Файл уже существует')
        self._rename_clip(self.path, out, bump_time=True)

    def _rename_clip(self, src, out, *, bump_time):
        cached = self._frame_cache.rename_keys(src)
        preview = None
        if self.path == src and self._preview_has_frame:
            preview = (self.preview_layer.still(), self.crop_overlay.native_size.toSize())
        self.select(None)
        try:
            src.rename(out)
        except OSError as exc:
            self.select(self.files.currentItem())
            return show_warning(self, 'Переименование', str(exc))
        if bump_time:
            try:
                os.utime(out, None)
            except OSError:
                pass
        self._frame_cache.rekey(cached, out)
        self._show_edited_clip(out, replaced=src, renamed=True, preview=preview)

    def _trim_job_finished(self, success, output_path, error_text, pending_replacement, original_path):
        """Release the Windows media handle before replacing the original."""
        if pending_replacement:
            tmp = Path(pending_replacement)
            out = Path(output_path)
            src = Path(original_path)
            selected = self.path == src
            self._stop_prefetch()
            if selected:
                self.player.stop()
                self._media_source.close()
            try:
                if src == out:
                    os.replace(tmp, out)
                else:
                    # Windows rename leaves an existing destination intact.
                    tmp.rename(out)
                    try:
                        src.unlink()
                    except OSError:
                        out.unlink()
                        raise
            except OSError as exc:
                success = False
                error_text = f'Не удалось заменить исходный файл: {exc}'
                if selected:
                    self.select(self.files.currentItem())
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

        self._trim_in_progress = False
        self._update_actions()
        self._schedule_thumbnails()
        if success:
            self._show_edited_clip(Path(output_path), replaced=Path(original_path) if pending_replacement else None)
            self.owner.bus.event.emit('trim_done', output_path)
        elif pending_replacement:
            show_warning(self, 'Обрезка клипа', error_text)
        else:
            self.owner.bus.event.emit('error', error_text or 'Не удалось обработать видео.')
        self._release_if_closed()

    def trim_clip(self, *, replace_original=False):
        if not self.path:
            return
        if self._trim_in_progress:
            return

        src = Path(self.path)
        if not src.is_file():
            show_warning(self, 'Обрезка клипа', 'Исходный файл больше не существует.')
            return

        duration_ms = max(0, int(self.player.duration()))
        if duration_ms <= 0:
            show_warning(self, 'Обрезка клипа', 'Дождитесь загрузки длительности видео.')
            return

        low_ms, high_ms = self.seek.values()
        low_ms = max(0, min(int(low_ms), duration_ms))
        high_ms = max(low_ms, min(int(high_ms), duration_ms))
        # Compare with the slider's original range, including single-frame edits.
        time_changed = low_ms > 0 or high_ms < self.seek.maximum()
        if time_changed and high_ms - low_ms < 300:
            show_warning(
                self, 'Обрезка клипа',
                'Выбранный отрезок короче 0,3 секунды. Раздвиньте временные маркеры.'
            )
            return

        native = self.crop_overlay.native_size
        crop_available = native.width() >= 2 and native.height() >= 2
        crop_active = crop_available and not self.crop_overlay.is_full_frame()
        if not crop_available and not time_changed:
            show_warning(
                self, 'Обрезка клипа',
                'Дождитесь загрузки кадра или измените временные границы.'
            )
            return

        crop_values = self.crop_overlay.crop_pixels() if crop_active else None
        typed = self.name.text().strip()
        safe_typed = self._video_stem(typed) if typed else ''
        if safe_typed is None:
            return show_warning(self, 'Обрезка клипа', 'Введите допустимое имя файла Windows.')
        name_changed = bool(safe_typed and safe_typed != src.stem)
        has_edit = time_changed or crop_active
        if replace_original and not has_edit:
            show_warning(
                self, 'Обрезка клипа', 'Передвиньте временные маркеры или рамку кадра.'
            )
            return
        if not has_edit and not name_changed:
            show_warning(
                self, 'Обрезка клипа',
                'Ничего не изменено. Передвиньте временные маркеры или рамку кадра, '
                'либо задайте новое имя копии.'
            )
            return

        if name_changed:
            out = src.with_name(safe_typed + '.mp4')
            if not replace_original and out.resolve() == src.resolve():
                show_warning(self, 'Обрезка клипа', 'Укажите другое имя для копии.')
                return
            if out != src and out.exists():
                show_warning(
                    self, 'Обрезка клипа',
                    'Файл с таким именем уже существует. Введите другое имя.'
                )
                return
        elif replace_original:
            out = src
        else:
            out = src.with_name(src.stem + '_обрезан.mp4')
            index = 2
            while out.exists():
                out = src.with_name(f'{src.stem}_обрезан{index}.mp4')
                index += 1

        start_seconds = low_ms / 1000.0 if time_changed else 0.0
        duration_seconds = (high_ms - low_ms) / 1000.0 if time_changed else duration_ms / 1000.0
        if duration_seconds <= 0:
            show_warning(self, 'Обрезка клипа', 'Не удалось определить длительность выбранного фрагмента.')
            return

        # Create a unique temporary MP4 beside the destination. This keeps the final
        # rename atomic and prevents two rapid clicks from writing to the same temp file.
        try:
            core.require_space(out.parent)
            fd, tmp_name = tempfile.mkstemp(prefix=f'.{out.stem}_cliptool_', suffix='.tmp', dir=str(out.parent))
            os.close(fd)
            tmp = Path(tmp_name)
        except OSError as exc:
            show_warning(self, 'Обрезка клипа', f'Не удалось подготовить временный файл: {exc}')
            return

        ffmpeg = self.owner.ffmpeg
        cfg = dict(self.owner.cfg)
        hardware = cfg.get('video_encoder') if cfg.get('trim_hardware_encode') else ''
        if self.owner.recorder.state != rec.IDLE or self.owner.recorder.finalizing:
            hardware = ''
        self._stop_prefetch()
        self._trim_in_progress = True
        self._update_actions()
        status = 'Сохраняю обрезку…' if replace_original else 'Создаю копию клипа…'
        self.owner.bus.event.emit('status', status)

        def work():
            error = ''
            success = False
            try:
                cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y']
                if start_seconds > 0:
                    cmd += ['-ss', f'{start_seconds:.3f}']
                cmd += ['-i', str(src)]
                if time_changed:
                    cmd += ['-t', f'{duration_seconds:.3f}']

                if has_edit:
                    # Reuse video packets only on verified keyframe boundaries.
                    # The optional audio map also supports clips without an audio stream.
                    cmd += ['-map', '0:v:0', '-map', '0:a?', '-sn', '-dn']
                    if crop_values:
                        x, y, w, h = crop_values
                        cmd += ['-vf', f'crop={w}:{h}:{x}:{y}']
                    # A spatial crop leaves the timestamps of every audio track intact.
                    audio = ['-c:a', 'aac', '-b:a', '192k'] if time_changed else ['-c:a', 'copy']
                    result = core.encode_trim(
                        cmd, tmp, core.capture_flags(cfg), hardware=hardware,
                        copy_start_ms=low_ms if time_changed and not crop_values else None,
                        audio_args=[*audio, '-map_metadata', '0', '-movflags', '+faststart'])
                    if result.returncode != 0:
                        details = (result.stderr or result.stdout or '').strip()
                        raise RuntimeError(details.splitlines()[-1] if details else
                                           f'FFmpeg завершился с кодом {result.returncode}.')
                else:
                    shutil.copyfile(src, tmp)
                if not tmp.is_file() or tmp.stat().st_size <= 0:
                    raise RuntimeError('Не удалось записать видеофайл.')
                if not replace_original:
                    if out.exists():
                        raise FileExistsError(f'Файл уже существует: {out.name}')
                    # On Windows os.rename refuses to overwrite an existing destination.
                    os.rename(tmp, out)
                success = True
            except Exception as exc:
                error = str(exc)
            finally:
                pending_replacement = str(tmp) if success and replace_original else ''
                if not pending_replacement:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
                self._trim_job_bus.finished.emit(
                    success, str(out) if success else '', error, pending_replacement, str(src)
                )

        threading.Thread(target=work, name='ClipTool-trim', daemon=True).start()

    def _release_if_closed(self):
        if (self._closed and self.owner.library is self
                and not (self._transferring or self._trim_in_progress or self._preview_jobs or self._thumbnail_jobs)):
            W.QApplication.instance().removeEventFilter(self)
            self.player.setVideoOutput(None)
            self.player.setAudioOutput(None)
            self.owner.library = None
            self.deleteLater()

    def closeEvent(self, e):
        self._closed = True
        self._forget_stars()
        self._cancel_scan('folders')
        self._cancel_scan('files')
        self._stop_prefetch()
        self._commit_deletions()
        self._folder_refresh_timer.stop()
        watching = self._folder_watcher.directories()
        if watching:
            self._folder_watcher.removePaths(watching)
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._preview_timer.stop()
        self._preview_pending = None
        if self._preview_process is not None:
            self._preview_process.cancel()
        self._selection_token += 1
        self._priming_first_frame = False
        self.player.setAudioOutput(None)
        self.exit_large_editor()
        self.owner.library_state = (
            self.saveGeometry(), self.mode.currentIndex(), round(self.audio.volume() * 100))
        self.player.stop()
        self._media_source.close()
        self.preview_layer.set_image(G.QImage())
        self.hide()
        self.owner.show()
        e.accept()
        self._release_if_closed()


_PICKER_ARROW_COLOR = '#b9aecb'


class MonitorPickerButton(W.QPushButton):
    """Combo-like button with a hand-drawn arrow matching DetailCombo exactly."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('monitorPickerButton')
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(C.Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        self.screen_count = 0
        self._screen_icon = None
        # Do not use QPushButton.setMenu(): its native menu-indicator is the source
        # of the mismatched arrow and text inset on Windows styles.
        self._menu = None
        self._arrow_angle = 0.0
        self._arrow_animation = C.QVariantAnimation(self)
        self._arrow_animation.setDuration(170)
        self._arrow_animation.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
        self._arrow_animation.valueChanged.connect(self._set_arrow_angle)

    def setPopupMenu(self, menu):
        self._menu = menu
        menu.aboutToShow.connect(lambda: self._animate_arrow(90.0))
        menu.aboutToHide.connect(lambda: self._animate_arrow(0.0))
        self.clicked.connect(self._toggle_menu)

    def _animate_arrow(self, angle):
        self._arrow_animation.stop()
        self._arrow_animation.setStartValue(self._arrow_angle)
        self._arrow_animation.setEndValue(angle)
        self._arrow_animation.start()

    def _set_arrow_angle(self, angle):
        self._arrow_angle = angle
        self.update()

    def _toggle_menu(self):
        if self._menu is None:
            return
        if self._menu.isVisible():
            self._menu.hide()
        else:
            self._menu.fit_width()
            self._menu.popup(self.mapToGlobal(C.QPoint(0, self.height())))
            if self._menu.compact:
                align_popup_right(self, self._menu)
            place_popup_with_gap(self, self._menu)

    def paintEvent(self, event):
        # Фон, рамка и текст рисуются обычным стилем (как у остальных списков),
        # поверх добавляется только стрелка ровно там же, где у QComboBox.
        super().paintEvent(event)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        # Центр стрелки в 30-пиксельной области внутри правой рамки.
        light = glass.is_light()
        if self.screen_count:
            ink = '#171925' if light else '#eed8ff'
            if not self.isEnabled():
                ink = '#9291a1' if light else '#9d8eac'
            if self._screen_icon is None or self._screen_icon[0] != ink:
                self._screen_icon = (ink, glass.icon('monitor', ink, 30))
            for index in range(min(2, self.screen_count)):
                self._screen_icon[1].paint(painter, C.QRect(8 + index * 36, (self.height() - 30) // 2, 30, 30))
        glass.draw_chevron(painter, C.QPointF(self.width() - 16, self.height() / 2),
                           self._arrow_angle, self.isEnabled())
        painter.end()


class MonitorPickerMenu(W.QMenu):
    def __init__(self, button, *, compact):
        super().__init__(button)
        self.compact = compact
        self.setProperty('compact', compact)
        self.setObjectName('monitorPickerMenu')
        configure_rounded_dropdown(self)

    def fit_width(self):
        boxes = self.findChildren(W.QCheckBox, 'monitorCheck')
        for box in boxes:
            box.ensurePolished()
        content = max((box.sizeHint().width() for box in boxes), default=0)
        scrollbar = 16 if len(boxes) > MonitorPicker.MAX_VISIBLE_ROWS else 0
        available = self.parentWidget().screen().availableGeometry().width() - 24
        minimum = 152 if self.compact else 270
        padding = 28 if self.compact else 36
        self.setFixedWidth(min(max(minimum, content + padding + scrollbar), available))

    def paintEvent(self, event):
        paint_dropdown_background(self)

    def mousePressEvent(self, event):
        button = self.parentWidget()
        pos = event.globalPosition().toPoint()
        if not self.rect().contains(self.mapFromGlobal(pos)) and button.rect().contains(button.mapFromGlobal(pos)):
            # The popup grabs the press. Replaying it to the button would reopen it.
            self.setAttribute(C.Qt.WidgetAttribute.WA_NoMouseReplay, True)
            self.hide()
            event.accept()
            return
        super().mousePressEvent(event)


class MonitorPicker(W.QWidget):
    """Persistent multi-select monitor menu with aligned square checkboxes."""
    selectionChanged = C.Signal(str)

    def __init__(self, value="0", parent=None, *, height=38, inline=False):
        super().__init__(parent)
        self._value = str(value or "0")
        self._inline = inline
        self.button = MonitorPickerButton(self)
        self.setFixedHeight(height)
        self.button.setFixedHeight(height)
        self.menu = MonitorPickerMenu(self.button, compact=not inline and height == QUICK_CONTROL_HEIGHT)
        self.button.setPopupMenu(self.menu)
        row_layout = W.QHBoxLayout(self)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(0)
        row_layout.addWidget(self.button)
        self._actions = []
        self._boxes = {}
        self.rebuild()

    MAX_VISIBLE_ROWS = 6

    def showEvent(self, event):
        # мониторы могли подключить или отключить, пока окно было закрыто
        self.rebuild()
        super().showEvent(event)

    def rebuild(self):
        self.menu.clear()
        self._actions.clear()
        self._boxes.clear()
        available = core.get_monitors()
        selected = set(core.parse_monitor_selection(self._value))
        container = W.QWidget()
        container.setObjectName('monitorPickerRow')
        col = W.QVBoxLayout(container)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        compact = self.menu.compact
        row_height = 29 if compact else 40
        for name, idx in available:
            row = W.QWidget()
            row.setObjectName('monitorPickerRow')
            row.setFixedHeight(row_height)
            row_layout = W.QHBoxLayout(row)
            row_layout.setContentsMargins(*((5, 1, 5, 1) if compact else (10, 3, 10, 3)))
            row_layout.setSpacing(10)
            box = W.QCheckBox(f'{name}  ·  Экран {idx + 1}')
            box.setObjectName('monitorCheck')
            if compact:
                box.setStyleSheet('font-size:16px;spacing:7px;min-height:24px;padding:0 1px;')
            box.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
            box.setMinimumWidth(0)
            box.setChecked(idx in selected)
            box.setFixedHeight(26 if compact else 32)
            # Scoped object-name styling overrides the global pill switch only in this menu.
            box.toggled.connect(lambda checked, i=idx: self._toggle(i, checked))
            row_layout.addWidget(box, 1)
            col.addWidget(row)
            self._boxes[idx] = box
        host = container
        if len(available) > self.MAX_VISIBLE_ROWS:
            # мониторов много: список с прокруткой, чтобы меню не вылезало за экран
            host = W.QScrollArea()
            host.setWidgetResizable(True)
            host.setFrameShape(W.QFrame.Shape.NoFrame)
            host.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            host.setFixedHeight(row_height * self.MAX_VISIBLE_ROWS + 4)
            host.setStyleSheet('QScrollArea {background:transparent;border:0;} '
                               'QScrollArea > QWidget > QWidget {background:transparent;}')
            host.setWidget(container)
        action = W.QWidgetAction(self.menu)
        action.setDefaultWidget(host)
        self.menu.addAction(action)
        self._actions.append(action)
        # Один монитор: выбирать нечего, список не открывается
        self.button.setEnabled(len(available) > 1)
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

    @staticmethod
    def _plural(n, one, few, many):
        n10, n100 = n % 10, n % 100
        if n10 == 1 and n100 != 11:
            return one
        if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
            return few
        return many

    def _update_text(self):
        monitors = core.get_monitors()
        selected = set(core.parse_monitor_selection(self._value))
        names = [name for name, idx in monitors if idx in selected]
        count = len(names)
        if self._inline:
            self.button.screen_count = count
            caption = f'{count} {self._plural(count, "монитор", "монитора", "мониторов")}'
        elif count == 1:
            caption = names[0]
        elif len(monitors) > 2 and count == len(monitors):
            caption = f'Все мониторы ({count})'
        else:
            caption = f'{count} {self._plural(count, "монитор", "монитора", "мониторов")} выбрано'
        self.button.setText(caption)
        self.button.setMinimumWidth(0)
        self.button.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        if len(monitors) <= 1:
            self.button.setToolTip('Подключён один монитор')
        else:
            self.button.setToolTip('Выбрано: ' + (', '.join(names) if names else 'нет'))

    def setValue(self, value):
        value = str(value or "0")
        if value == self._value:
            return
        self._value = value
        self.rebuild()

    def value(self):
        return self._value


class ReplayIndicator(W.QWidget):
    """Draggable on-screen capture status shared by replay and recording."""
    positionChanged = C.Signal(int, int, str)
    MAX_TRANSPARENCY = 90

    def __init__(self, parent=None):
        super().__init__(parent, C.Qt.WindowType.Tool | C.Qt.WindowType.FramelessWindowHint |
                         C.Qt.WindowType.WindowStaysOnTopHint | C.Qt.WindowType.NoDropShadowWindowHint)
        self._enabled = True
        self._active = True
        self._status = 'off'
        self._excluded_hwnd = None
        self._pulse = C.QTimer(self)
        self._pulse.setInterval(125)
        self._pulse.timeout.connect(self.update)
        self._size = 34
        self._color = 'white'
        self._transparency = 0
        self._corner = 'bottom_right'
        self._monitor = '0'
        self._monitor_id = ''
        self._custom_x = 900
        self._custom_y = 900
        self._drag_start = self._drag_anchor = self._drag_result = None
        self._display_key = None
        self._displays = {}
        self._monitor_ids = {}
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
        self.setWindowTitle('ClipTool capture status')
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
        self._drag_start = self._drag_anchor = self._drag_result = None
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

    def set_transparency(self, percent):
        percent = max(0, min(self.MAX_TRANSPARENCY, int(percent)))
        if percent != self._transparency:
            self._transparency = percent
            self.setWindowOpacity(1.0 - percent / 100)

    def _apply_size(self, size):
        self.setFixedSize(size, size)
        if self.isVisible() and self._drag_start is None:
            self._move_to_target()
        self.update()

    def _display_targets(self):
        screens = G.QGuiApplication.screens()
        key = [(screen, screen.geometry(), screen.devicePixelRatio()) for screen in screens]
        if key != self._display_key:
            self._display_key = key
            monitors = core._enumerate_monitors(include_identity=True)
            mapping, _ = match_monitor_screens(screens, {index: rect for _, index, rect, _ in monitors if rect})
            self._displays = {str(index): target for index, target in mapping.items()}
            self._monitor_ids = {str(index): identity for _, index, _, identity in monitors if index in mapping}
        return self._displays

    def monitor_identity(self, index):
        self._display_targets()
        return self._monitor_ids.get(str(index), '')

    def monitor_index(self, identity):
        self._display_targets()
        return next((index for index, saved in self._monitor_ids.items() if identity and saved == identity), None)

    def _target_display(self):
        displays = self._display_targets()
        index = (next((i for i, identity in self._monitor_ids.items() if identity == self._monitor_id), None)
                 if self._monitor_id else self._monitor)
        if index in displays:
            return index, *displays[index]
        primary = G.QGuiApplication.primaryScreen()
        for index, (screen, rect) in displays.items():
            if screen is primary:
                return index, screen, rect
        return self._monitor, primary, None

    @staticmethod
    def _display_area(screen, rect):
        area = screen.availableGeometry()
        if rect is None:
            return area, 1.0
        x, y, width, height = rect
        geometry = screen.geometry()
        scale = screen.devicePixelRatio()
        left = round((area.left() - geometry.left()) * scale)
        top = round((area.top() - geometry.top()) * scale)
        right = round((geometry.right() - area.right()) * scale)
        bottom = round((geometry.bottom() - area.bottom()) * scale)
        return C.QRect(x + left, y + top, width - left - right, height - top - bottom), scale

    def _target_position(self, area, size, margin):
        max_x = max(0, area.width() - size.width())
        max_y = max(0, area.height() - size.height())
        if self._corner == 'custom':
            x = round(max(0, min(1000, self._custom_x)) * max_x / 1000)
            y = round(max(0, min(1000, self._custom_y)) * max_y / 1000)
        else:
            inset_x = min(margin, max_x // 2)
            inset_y = min(margin, max_y // 2)
            x = inset_x if self._corner in ('top_left', 'bottom_left') else max_x - inset_x
            y = inset_y if self._corner in ('top_left', 'top_right') else max_y - inset_y
        return area.topLeft() + C.QPoint(x, y)

    def _move_to_target(self):
        _, screen, rect = self._target_display()
        if screen is None:
            return
        area, scale = self._display_area(screen, rect)
        size = C.QSize(round(self.width() * scale), round(self.height() * scale))
        pos = self._target_position(area, size, round(20 * scale))
        target = (screen, rect, pos, size)
        if target != self._last_target:
            self._place_indicator(pos, size, screen, rect)
            self._last_target = target

    def _place_indicator(self, pos, size, screen, rect):
        if rect is not None:
            place = ctypes.windll.user32.SetWindowPos
            place.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT]
            place.restype = wintypes.BOOL
            if place(int(self.winId()), None, pos.x(), pos.y(), size.width(), size.height(),
                     0x0010 | 0x0004):  # SWP_NOACTIVATE | SWP_NOZORDER
                return
            scale = screen.devicePixelRatio()
            origin = screen.geometry().topLeft()
            pos = origin + C.QPoint(round((pos.x() - rect[0]) / scale), round((pos.y() - rect[1]) / scale))
        if self._drag_start is None and self.screen() is not screen:
            self.setScreen(screen)
        self.move(pos)

    def _cursor_display(self, event):
        displays = self._display_targets()
        if displays:
            point = wintypes.POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                pos = C.QPoint(point.x, point.y)
                for index, (screen, rect) in displays.items():
                    if C.QRect(*rect).contains(pos):
                        return pos, (index, screen, rect)
                return pos, self._target_display()
        return event.globalPosition().toPoint(), self._target_display()

    def _exclude_from_capture(self):
        if os.name != 'nt' or sys.getwindowsversion().build < 19041:
            return False
        hwnd = int(self.winId())
        if hwnd != self._excluded_hwnd:
            exclude = ctypes.windll.user32.SetWindowDisplayAffinity
            exclude.argtypes = [wintypes.HWND, wintypes.DWORD]
            exclude.restype = wintypes.BOOL
            if not exclude(hwnd, 0x11):  # WDA_EXCLUDEFROMCAPTURE
                return False
            self._excluded_hwnd = hwnd
        return True

    def set_state(self, status, visible=True, cfg=None):
        status_changed = status != self._status
        self._status = status
        enabled, visible = status != 'off', bool(visible)
        cfg = cfg or {}
        self._active, self._enabled = enabled, visible
        self._corner = str(cfg.get('indicator_corner', 'bottom_right'))
        self._monitor = str(cfg.get('indicator_monitor', '0'))
        self._monitor_id = str(cfg.get('indicator_monitor_id') or '')
        self._custom_x = int(cfg.get('indicator_custom_x', 900))
        self._custom_y = int(cfg.get('indicator_custom_y', 900))
        color = str(cfg.get('indicator_color', 'white'))
        color_changed = color != self._color
        self._color = color
        self.set_transparency(cfg.get('indicator_transparency', 0))
        self.set_locked(bool(cfg.get('indicator_locked', False)))
        self.set_size(cfg.get('indicator_size', 34), animate=True)
        if not visible or not enabled:
            self._pulse.stop()
            if self.isVisible():
                self.hide()
            self._drag_start = self._drag_anchor = self._drag_result = None
            self._last_target = None
            return
        if self._drag_start is None:
            self._move_to_target()
        if not self._exclude_from_capture():
            self._pulse.stop()
            self.hide()
            return
        if not self.isVisible():
            self.show()
            self.raise_()
            self._apply_window_flags()
            self._last_target = None
        elif color_changed or status_changed:
            self.update()
        if status != 'recording':
            self._pulse.stop()
        elif not self._pulse.isActive():
            self._pulse.start()

    def mousePressEvent(self, event):
        if not self._locked and event.button() == C.Qt.MouseButton.LeftButton:
            self._drag_start, _ = self._cursor_display(event)
            self._drag_anchor = (event.position().x() / self.width(), event.position().y() / self.height())
            self._drag_result = None
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if self._drag_start is not None and event.buttons() & C.Qt.MouseButton.LeftButton:
            cursor, (index, screen, rect) = self._cursor_display(event)
            if screen is None:
                return
            area, scale = self._display_area(screen, rect)
            if self._drag_result is None:
                distance = G.QGuiApplication.styleHints().startDragDistance() * scale
                if (cursor - self._drag_start).manhattanLength() < distance:
                    event.accept()
                    return
                self.setCursor(C.Qt.CursorShape.ClosedHandCursor)
            size = C.QSize(round(self.width() * scale), round(self.height() * scale))
            max_x = max(0, area.width() - size.width())
            max_y = max(0, area.height() - size.height())
            anchor_x, anchor_y = self._drag_anchor
            x = max(0, min(cursor.x() - area.x() - round(anchor_x * size.width()), max_x))
            y = max(0, min(cursor.y() - area.y() - round(anchor_y * size.height()), max_y))
            self._place_indicator(area.topLeft() + C.QPoint(x, y), size, screen, rect)
            self._last_target = None
            self._drag_result = (round(1000 * x / max(1, max_x)), round(1000 * y / max(1, max_y)), index)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._locked:
            event.ignore()
            return
        if event.button() == C.Qt.MouseButton.LeftButton and self._drag_start is not None:
            result = self._drag_result
            self._drag_start = self._drag_anchor = self._drag_result = None
            self.setCursor(C.Qt.CursorShape.OpenHandCursor)
            if result is not None:
                self.positionChanged.emit(*result)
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
        if self._status == 'recording':
            base = G.QColor('#ff4d61' if int(time.monotonic() * 4) % 4 < 2 else '#ef3349')
        elif self._status in ('paused', 'saved'):
            pen = G.QPen(G.QColor('#ffc65c' if self._status == 'paused' else '#52df95'),
                         max(2, s * .09), C.Qt.PenStyle.SolidLine,
                         C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            if self._status == 'paused':
                for x in (.41, .59):
                    p.drawLine(C.QPointF(s * x, s * .34), C.QPointF(s * x, s * .66))
            else:
                p.drawPolyline(G.QPolygonF([C.QPointF(s * .32, s * .51),
                                            C.QPointF(s * .45, s * .64),
                                            C.QPointF(s * .69, s * .36)]))
            return
        p.setPen(G.QPen(inner_edge, max(1.4, s * .045)))
        p.setBrush(base)
        p.drawEllipse(inner)



class HotkeyField(W.QGroupBox):
    def __init__(self, owner, key, title):
        super().__init__(title)
        self.setProperty('settingsRows', False)
        self.owner, self.key = owner, key
        layout = W.QVBoxLayout(self)
        row = W.QHBoxLayout()
        self.button = W.QPushButton()
        # без фокуса: иначе нажатые Пробел/Enter «кликали» бы по самому полю
        self.button.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        self.button.clicked.connect(lambda: owner.begin_capture(self))
        row.addWidget(self.button, 1)
        self.button.setObjectName('assignHotkey')
        row.setSpacing(8)
        clear = W.QPushButton()
        clear.setObjectName('clearHotkey')
        clear.setIcon(make_close_icon('#9368ec'))
        clear.setIconSize(C.QSize(18, 18))
        clear.setFixedSize(38, 38)
        clear.setToolTip('Сбросить сочетание клавиш')
        clear.setAccessibleName(clear.toolTip())
        clear.setFocusPolicy(C.Qt.FocusPolicy.NoFocus)
        clear.clicked.connect(self.clear)
        row.addWidget(clear)
        layout.addLayout(row)
        self.indicator = W.QLabel('')
        self.indicator.setProperty('themeRole', 'muted')
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        self.indicator.hide()
        layout.addWidget(self.indicator)
        self.load(owner.cfg.get(key, ''))

    def load(self, text):
        try:
            keys = hotkeys.parse_keys(text)
        except ValueError:
            keys = []
        self.show_keys(keys, 'Не назначено — нажми, чтобы выбрать')

    def set_status(self, text):
        self.indicator.setText(text)
        self.indicator.setVisible(bool(text))

    def show_keys(self, keys, empty):
        text = ' + '.join(hotkeys.vk_name(vk) for vk in keys)
        self.button.setText(text.replace('&', '&&') or empty)

    def clear(self):
        if self.owner.capturing is not None:
            self.owner.finish_capture(None)
        self.owner.commit_hotkey(self, '')


def tray_icons(vibe="dark"):
    light = vibe == 'light'
    outer = '#faf8ff' if light else '#1e1a2b'
    outline = '#dbd4ec' if light else '#453a5b'
    warning = '#d69718' if light else '#f0b429'
    colors = dict(on='#8255e7', saved='#8255e7', off='#b1a6c6' if light else '#605a74',
                  rec='#dc3741' if light else '#ef4444', paused=warning, saving=warning,
                  recovering=warning)
    result = {}
    for state, color in colors.items():
        pixmap = G.QPixmap(64, 64)
        pixmap.fill(C.Qt.GlobalColor.transparent)
        painter = G.QPainter(pixmap)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(G.QPen(G.QColor(outline), 2))
        painter.setBrush(G.QColor(outer))
        painter.drawEllipse(3, 3, 58, 58)
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.setBrush(G.QColor(color))
        if state == 'paused':
            for x in (18, 36):
                painter.drawRoundedRect(x, 16, 10, 32, 2, 2)
        else:
            radius = {'saved': 20, 'rec': 18}.get(state, 16)
            painter.drawEllipse(C.QPoint(32, 32), radius, radius)
        if state == 'off':
            for ink, width in ((outer, 12), ('#6d5e91' if light else '#f0ecfa', 6)):
                painter.setPen(G.QPen(G.QColor(ink), width))
                painter.drawLine(10, 54, 54, 10)
        painter.end()
        result[state] = G.QIcon(pixmap)
    return result


def match_monitor_screens(screens, rects):
    mapping, free = {}, list(screens)
    for idx, (x, y, w, h) in sorted(rects.items()):
        if not free:
            break
        def miss(s):
            g, d = s.geometry(), s.devicePixelRatio()
            size = abs(g.width() * d - w) + abs(g.height() * d - h)
            # Windows keeps screen origins in desktop coordinates even at fractional DPI.
            pos = abs(g.x() - x) + abs(g.y() - y)
            return (size > 3, pos)
        best = min(free, key=miss)
        mapping[idx] = (best, (x, y, w, h))
        free.remove(best)
    return mapping, free


def popup_screens(cfg):
    """Экраны Qt, на которых показывать окошки: по настройке popup_monitor.

    Значения те же, что у core.monitor_options(): индекс монитора ("0", "1"...) или "both".
    Реальные мониторы Windows сопоставляются с экранами Qt по размеру и положению."""
    screens = G.QGuiApplication.screens()
    fallback = G.QGuiApplication.screenAt(G.QCursor.pos()) or G.QGuiApplication.primaryScreen()
    if not screens:
        return [(fallback, None)]
    mode = str(cfg.get('popup_monitor', 'both'))
    try:
        rects = core.monitor_rects()
    except Exception:
        rects = {}
    mapping, free = match_monitor_screens(screens, rects)
    if mode == 'both':
        return list(mapping.values()) + [(screen, None) for screen in free]
    fallback_target = next((target for target in mapping.values() if target[0] is fallback), (fallback, None))
    try:
        return [mapping.get(int(mode), fallback_target)]
    except ValueError:
        return [fallback_target]


class ClipToast(W.QWidget):
    def __init__(self, mirror=False):
        super().__init__(None, C.Qt.WindowType.Tool | C.Qt.WindowType.FramelessWindowHint | C.Qt.WindowType.WindowStaysOnTopHint | C.Qt.WindowType.WindowDoesNotAcceptFocus | C.Qt.WindowType.WindowTransparentForInput | C.Qt.WindowType.NoDropShadowWindowHint)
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
        self.bar.setStyleSheet('background:#8b5cf6;border:0;border-radius:2px;')
        layout.addWidget(self.bar)
        self.alert_icon = W.QLabel()
        self.alert_icon.setFixedSize(24, 24)
        self.alert_icon.hide()
        layout.addWidget(self.alert_icon, 0, C.Qt.AlignmentFlag.AlignVCenter)
        self.message = W.QLabel(); self.message.setWordWrap(True)
        self.message.setFixedWidth(300)
        self.message.setStyleSheet('background:transparent;border:0;padding:4px 2px;font-size:17px;font-weight:600;')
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
        if ms is not None:
            ms = min(ms, 3600 if error else 2200)
        cfg = self.cfg_source() if self.cfg_source else {}
        screens = popup_screens(cfg)
        self._present(text, error, ms, *screens[0])
        extra = screens[1:]
        while len(self._mirrors) < len(extra):
            m = ClipToast(mirror=True)
            m.set_colors(self._bg, self._border)
            self._mirrors.append(m)
        for i, m in enumerate(self._mirrors):
            if i < len(extra):
                m._present(text, error, ms, *extra[i])
            else:
                m.hide()

    def _present(self, text, error, ms, screen, native_rect=None):
        self.timer.stop()
        # With Qt scaling below 100%, logical monitor rectangles can overlap.
        # Bind the window to its target before converting the corner to native pixels.
        if self.screen() is not screen:
            self.setScreen(screen)
        self.bar.setVisible(not error)
        if error:
            self.alert_icon.setPixmap(warning_pixmap(device_pixel_ratio=screen.devicePixelRatio()))
        self.alert_icon.setVisible(error)
        self.message.setText(text)
        self.adjustSize()
        area = screen.availableGeometry()
        self.move(area.right() - self.width() - 19, area.top() + 20)
        if self.isVisible():
            self._place_in_native_pixels(screen, native_rect)
            self.update()
            self.raise_()
        else:
            # Окно сначала невидимо и успевает перерисоваться: иначе на мгновение
            # мелькает старый текст прошлого уведомления.
            self.setWindowOpacity(0.0)
            self.show()
            self._place_in_native_pixels(screen, native_rect)
            self.raise_()
            self.repaint()
            if ms is None:
                self.setWindowOpacity(1.0)
            else:
                C.QTimer.singleShot(40, lambda: self.setWindowOpacity(1.0))
        if ms is not None:
            self.timer.start(ms)

    def _place_in_native_pixels(self, screen, native_rect):
        if native_rect is None:
            return
        from ctypes import wintypes

        x, y, width, _ = native_rect
        geometry = screen.geometry()
        area = screen.availableGeometry()
        scale = screen.devicePixelRatio()
        right = x + width - round((geometry.right() - area.right() + 19) * scale)
        top = y + round((area.top() - geometry.top() + 20) * scale)
        pixel_width = round(self.width() * scale)
        pixel_height = round(self.height() * scale)
        place = ctypes.windll.user32.SetWindowPos
        place.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, wintypes.UINT]
        place.restype = wintypes.BOOL
        place(int(self.winId()), None, right - pixel_width, top, pixel_width, pixel_height,
              0x0010 | 0x0004)  # SWP_NOACTIVATE | SWP_NOZORDER


class RoundedPopup(W.QWidget):
    """Всплывающая панель трея с настоящими скруглёнными углами."""
    dismissed = C.Signal()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.dismissed.emit()

    def __init__(self, theme='dark'):
        super().__init__(None, C.Qt.WindowType.Popup | C.Qt.WindowType.FramelessWindowHint
                         | C.Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(C.Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(C.Qt.WidgetAttribute.WA_StyledBackground, False)
        self.artwork = glass.GlassArtwork('popup')
        self.set_theme(theme)

    def set_theme(self, theme):
        self._light = theme == 'light'
        self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self)
        self.artwork.draw(self, painter, self._light)
        painter.end()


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


SETTINGS_CONTROL_HEIGHT = 38
QUICK_CONTROL_HEIGHT = 30


class AnimatedSlider(W.QSlider):
    def __init__(self):
        super().__init__(C.Qt.Orientation.Horizontal)
        self.setMinimumHeight(20)
        self._position = float(self.value())
        self._motion = C.QVariantAnimation(self)
        self._motion.setDuration(150)
        self._motion.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(self._display_position)
        self.valueChanged.connect(self._move_handle)
        self.sliderPressed.connect(lambda: self._move_handle(self.sliderPosition()))

    def _display_position(self, position):
        self._position = position
        self.update()

    def _move_handle(self, value):
        self._motion.stop()
        if self.isSliderDown() or not self.isVisible():
            self._display_position(float(value))
        else:
            self._motion.setStartValue(self._position)
            self._motion.setEndValue(float(value))
            self._motion.start()

    def paintEvent(self, event):
        option = W.QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        control = W.QStyle.ComplexControl.CC_Slider
        handle_control = W.QStyle.SubControl.SC_SliderHandle
        if self._motion.state() == C.QAbstractAnimation.State.Running:
            option.sliderPosition = option.sliderValue = round(self._position)
        handle = style.subControlRect(control, option, handle_control, self)
        radius = max(1., min(7.5, (min(self.width(), self.height()) - 2) / 2))
        left, right = radius + 1, self.width() - radius - 1
        center_x = max(left, min(right, C.QRectF(handle).center().x()))
        center_y = self.height() / 2
        if self.isEnabled():
            track_color, fill_color, knob_color = '#3c324e', '#8255e7', '#a78bfa'
            if glass.is_light():
                track_color = '#ded8e9'
        elif glass.is_light():
            track_color, fill_color, knob_color = '#d9d5df', '#b9b4c1', '#b9b4c1'
        else:
            track_color, fill_color, knob_color = '#484252', '#777181', '#777181'

        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        for start, end, color in ((left, right, track_color),
                                  (right if option.upsideDown else left, center_x, fill_color)):
            if start != end:
                painter.setPen(G.QPen(G.QColor(color), 5, C.Qt.PenStyle.SolidLine,
                                      C.Qt.PenCapStyle.RoundCap))
                painter.drawLine(C.QPointF(start, center_y), C.QPointF(end, center_y))
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.setBrush(G.QColor(knob_color))
        painter.drawEllipse(C.QPointF(center_x, center_y), radius, radius)
        painter.end()


class AnimatedToggle(W.QCheckBox):
    def __init__(self, *, replay=False, hero=False):
        super().__init__()
        self.setObjectName('replayToggle' if replay else 'settingSwitch')
        self.setProperty('hero', hero)
        self.setFocusPolicy(C.Qt.FocusPolicy.TabFocus)
        self.setCursor(C.Qt.CursorShape.ArrowCursor)
        if hero:
            self._track_size = C.QSizeF(76, 40)
            self.setFixedSize(100, 64)
        else:
            self._track_size = C.QSizeF(44, 24) if replay else C.QSizeF(36, 20)
            # Leave room for the antialiased edge and the focus outline.
            self.setFixedSize(self._track_size.toSize() + C.QSize(6, 6))
        self._progress = self._target = 0.0
        self._motion = C.QVariantAnimation(self)
        self._motion.setDuration(240)
        self._motion.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
        self._motion.valueChanged.connect(self._set_progress)
        self.toggled.connect(self._sync_state)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def checkStateSet(self):
        super().checkStateSet()
        # The main settings and tray synchronize under QSignalBlocker.
        self._sync_state(self.isChecked())

    def _sync_state(self, checked):
        target = float(checked)
        if target == self._target:
            return
        self._target = target
        self._motion.stop()
        if not self.isVisible():
            self._set_progress(target)
            return
        self._motion.setStartValue(self._progress)
        self._motion.setEndValue(target)
        self._motion.start()

    def _set_progress(self, progress):
        self._progress = progress
        self.update()

    def hideEvent(self, event):
        self._motion.stop()
        self._set_progress(self._target)
        super().hideEvent(event)

    def _blend(self, start, end):
        a, b = G.QColor(start), G.QColor(end)
        p = self._progress
        return G.QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * p,
                                 a.greenF() + (b.greenF() - a.greenF()) * p,
                                 a.blueF() + (b.blueF() - a.blueF()) * p)

    def paintEvent(self, event):
        hero = self.property('hero')
        track = C.QRectF(C.QPointF(), self._track_size)
        track.moveCenter(C.QRectF(self.rect()).center())
        light = glass.is_light()
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(.55)
        if hero and self._progress > 0:
            painter.setPen(C.Qt.PenStyle.NoPen)
            for outset in range(11, 0, -1):
                aura = track.adjusted(-outset, -outset, outset, outset)
                painter.setBrush(G.QColor(144, 68, 238, round((13 - outset) * self._progress)))
                painter.drawRoundedRect(aura, aura.height() / 2, aura.height() / 2)
        off = '#ded5ea' if light else '#382e4c'
        fill = G.QLinearGradient(track.topLeft(), track.bottomRight())
        fill.setColorAt(0, self._blend(off, '#a260ff' if hero else '#a774fc'))
        fill.setColorAt(1, self._blend(off, '#7733d4' if hero else '#7144d2'))
        painter.setBrush(G.QBrush(fill))
        outline = self._blend('#cabadd' if light else '#665280', '#b283ff')
        if self.hasFocus():
            outline = G.QColor('#826da9' if light else '#c6a9ec')
        painter.setPen(G.QPen(outline, 1.5 if self.hasFocus() else 1))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        inset = 3.2 if hero else (3 if self.objectName() == 'replayToggle' else 2.5)
        knob = track.adjusted(inset, inset, -inset, -inset)
        knob.translate((knob.width() - knob.height()) * self._progress, 0)
        knob.setWidth(knob.height())
        if hero:
            pearl = G.QLinearGradient(knob.topLeft(), knob.bottomRight())
            pearl.setColorAt(0, G.QColor('#ffffff'))
            pearl.setColorAt(1, G.QColor('#eae4fa'))
            painter.setBrush(G.QBrush(pearl))
        else:
            painter.setBrush(self._blend('#ffffff' if light else '#cdbde2', '#ffffff'))
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.drawEllipse(knob)
        painter.end()


def draw_icon_label(painter, rect, icon, icon_size, text, font, color, *, left=None, baseline_offset=None):
    metrics = G.QFontMetricsF(font)
    text_width = metrics.horizontalAdvance(text)
    gap = 6 if text else 0
    if left is None:
        left = rect.center().x() - (icon_size + gap + text_width) / 2
    icon_rect = C.QRectF(left, rect.center().y() - icon_size / 2, icon_size, icon_size)
    icon.paint(painter, icon_rect.toRect())
    if text:
        painter.setFont(font)
        painter.setPen(G.QColor(color))
        text_x = left + icon_size + gap
        if baseline_offset is not None:
            baseline = rect.center().y() + baseline_offset
            painter.drawText(C.QPointF(text_x, baseline), text)
        else:
            label = C.QRectF(text_x, rect.top(), text_width + 2, rect.height())
            painter.drawText(label, C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignVCenter, text)


class NavigationButton(W.QPushButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(C.Qt.FocusPolicy.TabFocus)

    def paintEvent(self, event):
        option = W.QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        option.icon = G.QIcon()
        painter = W.QStylePainter(self)
        painter.drawControl(W.QStyle.ControlElement.CE_PushButton, option)
        font = ui_font(19, G.QFont.Weight.DemiBold if self.isChecked() else G.QFont.Weight.Normal)
        draw_icon_label(painter, C.QRectF(self.rect()), self.icon(), self.iconSize().width(),
                        self.text(), font, '#171925' if glass.is_light() else '#faf0ff', left=19)
        painter.end()


class QuickTabBar(W.QTabBar):
    def paintEvent(self, event):
        painter = W.QStylePainter(self)
        font = ui_font(16, G.QFont.Weight.DemiBold)
        # Keep both labels on the Recording tab's existing baseline. The
        # descender in «Повтор» must not pull the rest of the text upward.
        baseline_offset = -G.QFontMetricsF(font).tightBoundingRect(self.tabText(1)).center().y()
        light = glass.is_light()
        for index in range(self.count()):
            option = W.QStyleOptionTab()
            self.initStyleOption(option, index)
            painter.drawControl(W.QStyle.ControlElement.CE_TabBarTabShape, option)
            color = '#241934' if light else '#faf0ff'
            draw_icon_label(painter, C.QRectF(self.tabRect(index)), self.tabIcon(index),
                            self.iconSize().width(), self.tabText(index), font, color,
                            baseline_offset=baseline_offset)
        painter.end()


class LibraryButton(W.QPushButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(C.Qt.FocusPolicy.TabFocus)

    def paintEvent(self, event):
        light = glass.is_light()
        active = self.underMouse() or self.hasFocus() or self.isDown()
        if light:
            ink, fill, border = '#171925', '#ffffff', '#b7b7c8'
            if active:
                fill, border = '#f2eafa', '#9b74e8'
        else:
            ink, fill, border = '#faf0ff', '#412559', '#9c64cc'
            if active:
                fill, border = '#4d2c68', '#ad76f1'
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        painter.setPen(G.QPen(G.QColor(border), 1.25))
        painter.setBrush(G.QColor(fill).darker(108) if self.isDown() else G.QColor(fill))
        rect = C.QRectF(self.rect()).adjusted(1.25, 1.25, -1.25, -1.25)
        painter.drawRoundedRect(rect, 10, 10)

        draw_icon_label(painter, rect, self.icon(), self.iconSize().width(), self.text(),
                        ui_font(18, G.QFont.Weight.DemiBold), ink)
        painter.end()


def diagnostic_rows(owner, geometry=None):
    recorder = owner.recorder
    full = recorder.state != rec.IDLE
    source = recorder if full else owner.engine.rec
    if full:
        state = 'Запись на паузе' if recorder.state == rec.PAUSED else 'Запись экрана'
    else:
        state = {'off': 'Захват выключен', 'starting': 'Подготовка повтора',
                 'recording': 'Мгновенный повтор', 'restarting': 'Перезапуск повтора',
                 'waiting': 'Ожидание рабочего стола',
                 'error': 'Ошибка захвата'}.get(owner.engine.capture_state(), 'Ожидание')
    proc = getattr(source, 'proc', None)
    live = proc is not None and proc.poll() is None
    cmd = proc.args if live else []
    cfg = rec.capture_settings(owner.cfg) if full else owner.cfg
    encoder = cmd[cmd.index('-c:v') + 1] if '-c:v' in cmd else '—'
    fps = cmd[cmd.index('-r') + 1] if '-r' in cmd else str(cfg['fps'])
    br = cmd[cmd.index('-b:v') + 1].rstrip('k') if '-b:v' in cmd else str(cfg['bitrate_kbps'])
    stamp, report = getattr(proc, 'capture_report', (0, {})) if live else (0, {})
    current = drops = duplicates = '—'
    if live:
        current = 'Замер…' if not stamp else 'Нет данных'
    if stamp and time.monotonic() - stamp < 3.5:
        try:
            speed = float(report['fps'])
            sent = int(report['frame'])
            skipped = int(report['drop_frames'])
            if speed > 0:
                current = f'{speed:.1f}'.replace('.', ',')
            duplicates = str(int(report['dup_frames']))
            total = sent + skipped - int(duplicates)
            if total > 0:
                drops = f'{skipped} ({100 * skipped / total:.2f} %)'.replace('.', ',')
        except (ValueError, KeyError):
            pass
    audio = owner.engine.audio
    def device(key):
        if not owner.cfg.get(key + '_volume', 100):
            return 'Громкость 0 %'
        if audio is None:
            return 'Захват выключен'
        if not getattr(audio, 'has_' + key, False):
            return 'Недоступен'
        stream = getattr(audio, key).stream
        try:
            if stream is None or not stream.is_active():
                return 'Нет сигнала'
        except (OSError, ValueError, RuntimeError):
            return 'Недоступен'
        return 'По умолчанию' if key in audio.fallback else 'Работает'

    # The configured height applies to each screen layout, not the combined width.
    # Cache only while this panel is open and the same capture process is alive.
    key = (getattr(proc, 'pid', None), cfg['monitor_mode'], cfg['height'])
    if geometry is None:
        geometry = {}
    if key not in geometry:
        geometry.clear()
        selected = core.parse_monitor_selection(cfg['monitor_mode'])
        wgc_size = next((re.match(r'cliptool_wgc=w=(\d+):h=(\d+):', arg)
                         for arg in cmd if arg.startswith('cliptool_wgc=')), None)
        rects = core.monitor_rects()
        if wgc_size:
            geometry[key] = f'{wgc_size[1]} × {wgc_size[2]}'
        elif not all(rects.get(i) and min(rects[i][2:]) >= 2 for i in selected):
            geometry[key] = f"{cfg['height']}p"
        elif len(selected) == 1:
            width, height = core.single_capture_size(*rects[selected[0]][2:], int(cfg['height']))
            geometry[key] = f'{width} × {height}'
        else:
            sizes, positions = core._multi_layout(selected, rects, cfg['height'])
            width = max(x + w for (x, _), (w, _) in zip(positions, sizes))
            height = max(y + h for (_, y), (_, h) in zip(positions, sizes))
            geometry[key] = f'{width} × {height}'
    route = ('WGC / D3D11' if any(a.startswith('cliptool_wgc=') for a in cmd)
             else 'Стандартный' if live else '—')
    return [('Режим', state), ('Захват', route), ('Кодировщик', encoder),
            ('Целевое разрешение', geometry[key]),
            ('Битрейт в настройках', br + ' кбит/с'),
            ('Заданный FPS', fps), ('Средний FPS кодирования', current),
            ('Отброшено FFmpeg', drops), ('Повторено кадров', duplicates),
            ('Микрофон', device('mic')), ('Игра и система', device('system'))]


class DiagnosticsDialog(W.QDialog):
    def __init__(self, owner):
        super().__init__(owner, C.Qt.WindowType.Dialog | C.Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle('Диагностика ClipTool')
        self.setAttribute(C.Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(C.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.owner = owner
        self.setFixedWidth(min(540, owner.screen().availableGeometry().width() - 24))
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = W.QFrame()
        card.setObjectName('clipDialog')
        outer.addWidget(card)
        layout = W.QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        top = W.QHBoxLayout()
        title = W.QLabel('Диагностика')
        title.setObjectName('dialogTitle')
        top.addWidget(title, 1)
        close = DialogButton(role='close')
        close.clicked.connect(self.reject)
        top.addWidget(close)
        layout.addLayout(top)
        grid = W.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        self.values = []
        self.geometry_cache = {}
        for i, (name, value) in enumerate(diagnostic_rows(owner, self.geometry_cache)):
            label = W.QLabel(name)
            label.setProperty('themeRole', 'muted')
            grid.addWidget(label, i, 0)
            field = W.QLabel(value)
            field.setProperty('rowLabel', True)
            field.setAlignment(C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(field, i, 1)
            self.values.append((name, field))
        layout.addLayout(grid)
        note = W.QLabel('FFmpeg считает кадры с начала текущего фрагмента записи или запуска повтора. FPS игры может отличаться.')
        note.setWordWrap(True)
        note.setProperty('themeRole', 'muted')
        layout.addWidget(note)
        footer = W.QHBoxLayout()
        self.copied = W.QLabel()
        footer.addWidget(self.copied, 1)
        copy = DialogButton('Скопировать отчёт', role='primary')
        copy.clicked.connect(self.copy_report)
        footer.addWidget(copy)
        layout.addLayout(footer)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.finished.connect(self.timer.stop)

    def refresh(self):
        for (_, field), (_, value) in zip(self.values, diagnostic_rows(self.owner, self.geometry_cache)):
            if field.text() != value:
                field.setText(value)

    def copy_report(self):
        lines = [f'ClipTool {updater.APP_VERSION}'] + [
            f'{key}: {field.text()}' for key, field in self.values]
        W.QApplication.clipboard().setText('\n'.join(lines))
        self.copied.setText('Скопировано')
        C.QTimer.singleShot(2000, self, self.copied.clear)


class Main(glass.GlassWindow):
    def __init__(self, cfg, ffmpeg):
        rail_width = 236
        super().__init__(rail_width)
        self.setObjectName('main')
        self.cfg = cfg
        self.ffmpeg = ffmpeg
        self.bus = Bus()
        self.bus.event.connect(self.handle_event)
        self.engine = Engine(cfg, ffmpeg)
        self.recorder = rec.FullRecorder(cfg, ffmpeg, None, on_state=lambda s, i=None: self.bus.event.emit('record', (s, i or {})))
        self.player = sound_player.SoundPlayer(ffmpeg, core.DATA, Path(getattr(sys, '_MEIPASS', core.BASE)) / 'applepay.mp3', log=self.sound_log)
        if cfg.get('save_notify', 'both') in ('sound', 'both'):
            threading.Thread(target=self.player.warm_up, args=(dict(cfg),), daemon=True).start()
        self.clip_toast = ClipToast()
        self.record_toast = ClipToast()
        self.clip_toast.cfg_source = self.record_toast.cfg_source = lambda: self.cfg
        self._tray_icons_dark = tray_icons('dark')
        self._tray_icons_light = tray_icons('light')
        self._tray_icons = self._tray_icons_dark
        self._tray_key = None
        self._tray_title = None
        self.replay_indicator = ReplayIndicator()
        self._indicator_saved = C.QTimer(self)
        self._indicator_saved.setSingleShot(True)
        self._indicator_saved.setInterval(2000)
        self._indicator_saved.timeout.connect(self._refresh_capture_indicator)
        self.replay_indicator.positionChanged.connect(self._save_indicator_position)
        indicator_id = cfg.get('indicator_monitor_id')
        if indicator_id:
            index = self.replay_indicator.monitor_index(indicator_id)
            if index is not None:
                cfg['indicator_monitor'] = index
        else:
            indicator_id = self.replay_indicator.monitor_identity(cfg.get('indicator_monitor', '0'))
            if indicator_id:
                cfg['indicator_monitor_id'] = indicator_id
                self.persist()
        self._record_command = None
        self._audio_scan = False
        self._next_audio_check = 0.0
        self._clip_busy = False
        self._reported_capture_error = None
        self._update_busy = self._update_silent = self._update_downloading = False
        self._update_attempts = 0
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
        self.quick_record_settings = ()
        self.quick_record_buttons = {}
        self.quick_capture_refresh = {}
        self.quick_record_box = None
        self.panel = None
        self.pending = False
        self.library = None
        self.library_state = (None, 0, 70)
        self.quitting = False
        self.quick_widgets = {}
        self._effective_theme = None
        self._pending_restart_keys = set()
        self._restart_running = False
        self._restart_timer = C.QTimer(self)
        self._restart_timer.setSingleShot(True)
        self._restart_timer.timeout.connect(self._begin_engine_restart)
        self.setWindowTitle(f'ClipTool {updater.APP_VERSION}')
        self.setMinimumHeight(500)
        available = self.screen().availableGeometry()
        self.resize(min(1088, available.width() - 24), min(700, available.height() - 28))

        root = W.QHBoxLayout(self)
        root.setContentsMargins(7, 6, 8, 7)
        root.setSpacing(0)

        sidebar = W.QWidget()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(rail_width - 7)
        side = W.QVBoxLayout(sidebar)
        side.setContentsMargins(4, 31, 8, 10)
        side.setSpacing(4)
        brand_row = W.QHBoxLayout()
        brand_row.setContentsMargins(19, 0, 0, 0)
        brand_row.setSpacing(10)
        self.brand_mark = glass.BrandMark(41)
        brand_row.addWidget(self.brand_mark)
        brand = W.QLabel('ClipTool')
        brand.setProperty('themeRole', 'brand')
        brand_row.addWidget(brand, 1)
        side.addLayout(brand_row)
        side.addSpacing(29)
        self.nav_buttons = []
        root.addWidget(sidebar)

        content = W.QWidget()
        content.setObjectName('mainContent')
        content_layout = W.QVBoxLayout(content)
        scrollbar_lane = 14
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        root.addWidget(content, 1)
        self.caption = glass.WindowCaption(self, outer_margins=root.contentsMargins())
        content_layout.addWidget(self.caption)
        content_layout.addSpacing(26)

        pages = W.QWidget()
        pages.setObjectName('settingsPage')
        page_column = W.QVBoxLayout(pages)
        page_column.setContentsMargins(35, 0, 6, 12)
        page_column.setSpacing(0)
        content_layout.addWidget(pages, 1)

        header = W.QHBoxLayout()
        header.setSpacing(14)
        self.page_title = W.QLabel('Мгновенный повтор')
        self.page_title.setObjectName('pageTitle')
        header.addWidget(self.page_title)
        header.addStretch()
        lib_btn = LibraryButton('Библиотека')
        lib_btn.setObjectName('openLibraryButton')
        lib_btn.setIconSize(C.QSize(28, 28))
        lib_btn.setAccessibleName('Библиотека')
        lib_btn.setToolTip('Открыть библиотеку клипов и записей')
        self.library_button = lib_btn
        lib_btn.setFixedSize(206, 47)
        lib_btn.clicked.connect(self.open_library)
        header.addWidget(lib_btn, 0, C.Qt.AlignmentFlag.AlignVCenter)
        header.setContentsMargins(0, 0, scrollbar_lane, 0)
        page_column.addLayout(header)
        page_column.addSpacing(28)

        replay_card = glass.GlassFrame('feature')
        replay_card.setObjectName('replayCard')
        replay_card.setMinimumHeight(82)
        replay_row = W.QHBoxLayout(replay_card)
        replay_row.setContentsMargins(26, 10, 22, 10)
        replay_row.setSpacing(0)
        replay_label = W.QLabel('Записывать в буфер')
        replay_label.setObjectName('replayState')
        replay_row.addWidget(replay_label)
        replay_row.addStretch()
        self.replay = AnimatedToggle(replay=True, hero=True)
        self.replay.setAccessibleName('Мгновенный повтор')
        self.replay.setChecked(cfg.get('replay_enabled', True))
        self.replay.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        replay_row.addWidget(self.replay, 0, C.Qt.AlignmentFlag.AlignVCenter)
        self._refresh_replay_card()

        tabs = [
            ('Повтор', 'Мгновенный повтор', 'replay'),
            ('Запись', 'Запись экрана', 'record'),
            ('Звук', 'Звук', 'sound'),
            ('Уведомления', 'Уведомления', 'bell'),
            ('Хоткеи', 'Горячие клавиши', 'keys'),
            ('Общее', 'Общие настройки', 'settings'),
        ]
        self.page_titles = [title for _, title, _ in tabs]
        self.nav_stack = W.QStackedWidget()
        for index, (name, _, icon_kind) in enumerate(tabs):
            nav = NavigationButton(name)
            nav.setObjectName('navButton')
            nav.setProperty('navIcon', icon_kind)
            nav.setIconSize(C.QSize(26, 26))
            nav.setFixedHeight(57)
            nav.setCheckable(True)
            nav.setAutoExclusive(True)
            nav.setProperty('navActive', index == 0)
            nav.clicked.connect(lambda checked=False, i=index: self.select_page(i))
            side.addWidget(nav)
            self.nav_buttons.append(nav)

            page = W.QWidget()
            page_layout = W.QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            page_layout.setSpacing(24 if index == 0 else 0)
            if index == 0:
                replay_header = W.QHBoxLayout()
                replay_header.setContentsMargins(0, 0, scrollbar_lane, 0)
                replay_header.addWidget(replay_card)
                page_layout.addLayout(replay_header)
            inner = W.QWidget()
            inner.setObjectName('settingsPage')
            inner_layout = W.QVBoxLayout(inner)
            inner_layout.setContentsMargins(0, 0, 0, 0)
            inner_layout.setSpacing(0 if index in (0, 1) else 12)
            inner_layout.setAlignment(C.Qt.AlignmentFlag.AlignTop)
            if index in (0, 1):
                self.video_form(inner_layout, index == 1)
            elif index == 2:
                self.audio_form(inner_layout)
            elif index == 3:
                self.notifications_form(inner_layout)
            elif index == 4:
                for key, label in HOTKEY_TITLES.items():
                    field = HotkeyField(self, key, label)
                    self.hotkey_fields[key] = field
                    inner_layout.addWidget(field)
            else:
                self.general_form(inner_layout)
            for button in inner.findChildren(W.QPushButton):
                if button.maximumHeight() == 16777215:
                    button.setFixedHeight(SETTINGS_CONTROL_HEIGHT)
            scroll = SettingsScrollArea(blur=index != 0)
            scroll.setObjectName('settingsScroll')
            scroll.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            scroll.setWidgetResizable(True)
            scroll.viewport().setAutoFillBackground(False)
            scroll.setWidget(inner)
            page_layout.addWidget(scroll)
            self.nav_stack.addWidget(page)

        side.addStretch()
        page_column.addWidget(self.nav_stack, 1)
        self.select_page(0)

        self.status = W.QLabel('Запуск…', self)
        self.status.setWordWrap(True)
        # Status remains internal for diagnostics/toasts; the old bottom status line is intentionally not shown.
        self.status.hide()

        self.tray = W.QSystemTrayIcon(self._tray_icons['off'], self)
        self.tray.activated.connect(self.tray_action)
        self.tray.show()

        self.engine.start(video=cfg.get('replay_enabled', True), audio=cfg.get('replay_enabled', True))
        failed = self.register()
        if failed:
            self.show_tray_warning('ClipTool', 'Не удалось назначить: ' + ', '.join(HOTKEY_TITLES[k] for k in failed))
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.theme_timer = C.QTimer(self)
        self.theme_timer.timeout.connect(self.poll_system_theme)
        self.theme_timer.setInterval(2000)
        if self.cfg.get('ui_theme', 'dark') == 'system':
            self.theme_timer.start()
        self._page_anim = None
        self._panel_anim = None
        self.tick()

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, 'timer'):
            self.tick()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'library_button'):
            compact = event.size().width() < 950
            width = 54 if compact else 206
            if self.library_button.width() != width:
                self.library_button.setFixedWidth(width)
                self.library_button.setText('' if compact else 'Библиотека')

    def select_page(self, index):
        if not hasattr(self, 'nav_stack'):
            return
        if self.nav_stack.currentIndex() == index and self.nav_buttons[index].isChecked():
            return
        if index == 2:
            self._scan_audio_devices()
        self.nav_stack.setCurrentIndex(index)
        self.page_title.setText(self.page_titles[index])
        current = self.nav_stack.currentWidget()
        if current is not None:
            self._page_anim = fade_in_widget(current, 170)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
            button.setProperty('navActive', i == index)
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_navigation_icons()

    def _refresh_navigation_icons(self):
        light = self._effective_theme == 'light'
        normal = '#171925' if light else '#dec2f3'
        active = '#8840e8' if light else '#fcf2ff'
        for button in self.nav_buttons:
            button.setIcon(glass.icon(button.property('navIcon'), active if button.isChecked() else normal, 26, fitted=True))
        self.library_button.setIcon(glass.icon('library', normal, 28))

    def _refresh_replay_card(self):
        active = bool(self.cfg.get('replay_enabled', True))
        with C.QSignalBlocker(self.replay):
            self.replay.setChecked(active)
        if self.panel is not None:
            with C.QSignalBlocker(self.quick_replay_toggle):
                self.quick_replay_toggle.setChecked(active)

    def _form_label(self, text, width=148):
        label = W.QLabel(str(text))
        label.setProperty('rowLabel', True)
        label.setWordWrap(True)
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
        box.setProperty('settingsRows', False)
        f = AlignedFormLayout(box, label_width=182)
        f.setHorizontalSpacing(14)
        f.setVerticalSpacing(14)
        f.setContentsMargins(16, 18, 16, 16)
        layout.addWidget(box)
        return f

    def choice(self, form, label, key, items):
        c = DetailCombo(tooltips=key not in ('save_notify', 'popup_monitor'))
        c.setFixedHeight(max(SETTINGS_CONTROL_HEIGHT, c.fontMetrics().height() + 10))
        c.setMinimumWidth(0)
        c.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        for text, val in items:
            c.addItem(str(text), val)
        ix = c.findData(self.cfg.get(key))
        c.setCurrentIndex(max(0, ix))
        c.currentIndexChanged.connect(lambda _: self.change({key: c.currentData()}))
        label_widget = self._form_label(label)
        form.addRow(label_widget, c)
        self.fields[key] = c
        return c

    def number(self, form, label, key, lo, hi, step=1, *, inline=False):
        if key.removeprefix('rec_') in core.VIDEO_OPTIONS:
            options = None
            if key in ('height', 'rec_height'):
                mode = self.cfg.get(key.replace('height', 'monitor_mode')) or self.cfg['monitor_mode']
                options = core.capture_height_options(mode)
            c = NumberChoice(key, self.cfg.get(key, lo), lo, hi, options=options, show_units=inline)
            if inline:
                c.setProperty('inlineVideo', True)
            c.setMinimumWidth(0)
            c.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
            c.committed.connect(lambda x: self.change({key: x}))
        else:
            c = ChevronSpinBox()
            c.setRange(lo, hi)
            c.setSingleStep(step)
            c.setValue(int(self.cfg.get(key, lo)))
            c.setKeyboardTracking(False)
            c.valueChanged.connect(lambda x: self.change({key: x}))
        c.setFixedHeight(49 if inline else SETTINGS_CONTROL_HEIGHT)
        if isinstance(label, W.QLayout):
            form.addRow(label, c, trailing_width=240 if inline else None)
        else:
            label_widget = self._form_label(label)
            c.setAccessibleName(label)
            form.addRow(label_widget, c, trailing_width=240 if inline else None)
        self.fields[key] = c
        return c

    def _check_row(self, form, title, key, tooltip=None, *, inline=False):
        row_widget = W.QWidget()
        row_widget.setObjectName('settingCheckRow')
        row = W.QHBoxLayout(row_widget)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(8)
        text = W.QLabel(title)
        text.setProperty('rowLabel', True)
        text.setWordWrap(key != 'separate_audio_tracks')
        row.addWidget(text)
        if tooltip:
            row.addWidget(InfoButton(tooltip, row_widget, lower=key == 'continue_from_last_clip'))
        row.addStretch(1)
        check = AnimatedToggle()
        check.setAccessibleName(title)
        check.setChecked(bool(self.cfg.get(key)))
        check.setSizePolicy(W.QSizePolicy.Policy.Fixed, W.QSizePolicy.Policy.Fixed)
        check.toggled.connect(lambda value: self.change({key: value}))
        if inline:
            row.setContentsMargins(0, 0, 10, 0)
            row_widget.setMinimumHeight(49)
        row.addWidget(check, 0, C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
        form.addRow(row_widget)
        self.fields[key] = check
        return check

    def check(self, form, label, key):
        return self._check_row(form, label, key)

    def check_with_info(self, form, title, key, tooltip):
        return self._check_row(form, title, key, tooltip)

    def slider_row(self, layout, label, key, lo, hi, *, compact_label_width=None):
        box = W.QWidget()
        lab = W.QLabel(label)
        lab.setProperty('rowLabel', True)
        val = W.QLabel(f'{self.cfg.get(key, lo)}%')
        val.setProperty('themeRole', 'value')
        slider = AnimatedSlider()
        slider.setRange(lo, hi)
        slider.setValue(int(self.cfg.get(key, lo)))
        slider.valueChanged.connect(lambda n, v=val: v.setText(f'{n}%'))
        slider.valueChanged.connect(lambda n: self.change({key: n})
                                    if not slider.isSliderDown() and self.cfg.get(key) != n else None)
        slider.sliderReleased.connect(lambda s=slider, k=key: self.change({k: s.value()}))
        if compact_label_width is None:
            row = W.QVBoxLayout(box)
            top = W.QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 0)
            top.addWidget(lab)
            top.addStretch()
            top.addWidget(val)
            row.addLayout(top)
            row.addWidget(slider)
        else:
            row = W.QHBoxLayout(box)
            lab.setFixedWidth(compact_label_width)
            val.setMinimumWidth(G.QFontMetrics(ui_font(16)).horizontalAdvance('200%') + 4)
            val.setAlignment(C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(lab)
            row.addWidget(slider, 1)
            row.addWidget(val)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        layout.addWidget(box)
        fields = self.fields if compact_label_width is None else self.quick_widgets
        fields[key] = slider
        return slider

    def video_rows(self, layout):
        box = W.QGroupBox()
        box.setProperty('settingsRows', True)
        form = AlignedFormLayout(box, label_width=148)
        form.setContentsMargins(8, 1, 8, 1)
        form.setVerticalSpacing(2)
        layout.addWidget(box)
        return form

    def video_form(self, layout, record):
        p = 'rec_' if record else ''
        form = self.video_rows(layout)
        specs = [
            ('Разрешение', p + 'height', 240, 2160, 2),
            ('FPS', p + 'fps', 1, 500, 1),
            ('Битрейт', p + 'bitrate_kbps', 500, 80000 if record else 50000, 500),
        ]
        if not record:
            specs.append(('Длина клипа', 'clip_seconds', 5, 1800, 5))
        for label, key, minimum, maximum, step in specs:
            self.number(form, label, key, minimum, maximum, step, inline=True)
            video_end = form.add_divider()

        monitor_key = p + 'monitor_mode'
        monitor_picker = MonitorPicker(self.cfg.get(monitor_key) or self.cfg.get('monitor_mode', '0'), height=49, inline=True)
        monitor_picker.button.setAccessibleName('Мониторы')
        monitor_picker.selectionChanged.connect(lambda value: self.change({monitor_key: value}))
        monitor_label = self._form_label('Мониторы')
        monitor_label.setProperty('rowLabel', True)
        form.addRow(monitor_label, monitor_picker, trailing_width=319)
        monitor_end = form.add_divider() if not record else None
        self.fields[monitor_key] = monitor_picker
        if len(core.get_monitors()) <= 1:
            monitor_label.hide()
            monitor_picker.hide()
            if monitor_end is not None:
                monitor_end.hide()
            else:
                video_end.hide()
        if not record:
            self.clip_form(form)
        if record:
            box = form.parentWidget()
            box.setObjectName('recordSettingsBox')
            self.record_setting_boxes = (box,)
            row = W.QHBoxLayout()
            row.setContentsMargins(0, 22, 0, 0)
            row.setSpacing(10)
            layout.addLayout(row)
            self.record_buttons = {
                'start': W.QPushButton('Начать'),
                'pause': W.QPushButton('Пауза'),
                'stop': W.QPushButton('Стоп'),
            }
            for key, button in self.record_buttons.items():
                button.setMinimumWidth(0)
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

    def clip_form(self, form):
        form.parentWidget().setObjectName('clipOptionsPanel')
        label = W.QHBoxLayout()
        label.setSpacing(6)
        title = W.QLabel('После хоткея')
        title.setProperty('rowLabel', True)
        label.addWidget(title)
        label.addWidget(InfoButton(
            'Сколько видео и звука захватить после нажатия хоткея. '
            'При 0 мс клип заканчивается в момент нажатия. При 100 мс добавляется ещё 0,1 секунды.', lower=True))
        label.addStretch()
        field = self.number(form, label, 'clip_post_roll_ms', 0,
                            core.MAX_CLIP_POST_ROLL_MS, 10, inline=True)
        field.setAccessibleName('После хоткея')
        field.setSuffix(' мс')
        field.lineEdit().setCursor(C.Qt.CursorShape.ArrowCursor)
        form.add_divider()
        self._check_row(form, 'Клипы встык', 'continue_from_last_clip',
                        'Следующий клип начинается после предыдущего, чтобы один и тот же момент не сохранился дважды.',
                        inline=True)

    def _scan_audio_devices(self):
        if self._audio_scan:
            return
        self._audio_scan = True
        def scan():
            try:
                devices = list_devices()
            except Exception:
                devices = None
            self.bus.event.emit('audio_choices', devices)
        threading.Thread(target=scan, name='ClipTool-devices', daemon=True).start()

    def audio_form(self, layout):
        dev = self.group(layout, 'Устройства')
        mics, speakers = [], []
        for key, label, items in [('mic_device', 'Микрофон', mics), ('speaker_device', 'Динамики', speakers)]:
            current = self.cfg.get(key, '')
            items = list(dict.fromkeys(items + ([current] if current else [])))
            self.choice(dev, label, key, [('Системное по умолчанию', '')] + [(x, x) for x in items])

        vol_box = W.QGroupBox('Громкость')
        vol_box.setProperty('settingsRows', False)
        vol_layout = W.QVBoxLayout(vol_box)
        vol_layout.setSpacing(10)
        self.slider_row(vol_layout, 'Громкость микрофона', 'mic_volume', 0, 200)
        self.slider_row(vol_layout, 'Громкость игры и системы', 'system_volume', 0, 200)
        layout.addWidget(vol_box)

        tracks = self.group(layout, 'Аудиодорожки')
        self.check_with_info(tracks, 'Раздельные аудиодорожки', 'separate_audio_tracks',
                             'В клипах и записях с двумя источниками первая дорожка — общий звук, '
                             'вторая — микрофон, третья — игра и система. '
                             'Если доступен один источник, сохранится одна дорожка.')

    def notifications_form(self, layout):
        form = self.group(layout, 'При сохранении клипа')
        self.choice(form, 'Уведомление', 'save_notify', [('Окошко и звук', 'both'), ('Окошко', 'popup'), ('Звук', 'sound'), ('Ничего', 'none')])
        popup = self.choice(form, 'Где показывать окошки', 'popup_monitor', core.monitor_options())
        if len(core.get_monitors()) <= 1:
            form.hide_row_of(popup)
        popup.currentIndexChanged.connect(lambda _: self.clip_toast.display('Окошки будут появляться здесь', ms=2000))

        sound = self.group(layout, 'Звук уведомления')
        volume = W.QVBoxLayout()
        self.slider_row(volume, 'Громкость уведомления', 'save_sound_volume', 0, 100)
        sound.addRow(volume)
        self.check(sound, 'Не записывать звук уведомления в клипы', 'save_sound_mute_in_clips')
        row = W.QHBoxLayout()
        row.setSpacing(8)
        sound.addRow(row)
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
        self._add_form_row(appearance, 'Тема', theme_row, 148)

        f = self.group(layout, 'Папки')
        for key, label in [('save_dir', 'Клипы'), ('rec_dir', 'Записи')]:
            row = W.QHBoxLayout()
            row.setSpacing(8)
            row.setContentsMargins(0, 0, 0, 0)
            e = W.QLineEdit(self.cfg.get(key, '') or '')
            if key == 'save_dir':
                e.setPlaceholderText(core.DEFAULTS['save_dir'])
                if self.cfg.get('save_dir_pending'):
                    e.clear()
            if key == 'rec_dir':
                e.setPlaceholderText(str(rec.recordings_dir({**self.cfg, 'rec_dir': ''})))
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
        capture = self.group(layout, 'Захват и производительность')
        self.check(capture, 'Показывать курсор', 'draw_mouse')
        self.check_with_info(capture, 'Низкий приоритет FFmpeg', 'ffmpeg_low_priority',
                             'Снижает приоритет FFmpeg, чтобы он меньше мешал игре. Обработка и сохранение видео могут занимать больше времени.')
        self.check_with_info(capture, 'Кодировать обрезку на GPU', 'trim_hardware_encode',
                             'Использует аппаратный кодировщик захвата, если он доступен. '
                             'При ошибке или во время записи экрана обрезка выполняется на процессоре.')
        diagnostics = W.QHBoxLayout()
        button = W.QPushButton('Диагностика')
        button.clicked.connect(self.show_diagnostics)
        diagnostics.addWidget(button)
        diagnostics.addStretch(1)
        capture.addRow(diagnostics)
        indicator = self.group(layout, 'Индикатор состояния')
        self.check(indicator, 'Показывать индикатор', 'show_replay_indicator')
        indicator_lock = self.check(indicator, 'Закрепить индикатор', 'indicator_locked')
        indicator_lock.toggled.connect(self._set_indicator_settings_enabled)

        indicator_box = W.QGroupBox('Индикатор на экране')
        indicator_box.setObjectName('indicatorSettingsBox')
        indicator_box.setProperty('settingsRows', False)
        self.indicator_settings_box = indicator_box
        indicator_form = AlignedFormLayout(indicator_box, label_width=182)
        corners = [('Слева сверху', 'top_left'), ('Справа сверху', 'top_right'),
                   ('Слева снизу', 'bottom_left'), ('Справа снизу', 'bottom_right')]
        corner_choice = self.choice(indicator_form, 'Положение', 'indicator_corner', corners + [('Пользовательское', 'custom')])
        monitors = [(f'{name} · Экран {idx + 1}', str(idx)) for name, idx in core.get_monitors()]
        monitor_choice = self.choice(indicator_form, 'Монитор', 'indicator_monitor', monitors)
        if len(monitors) <= 1:
            indicator_form.hide_row_of(monitor_choice)
        color_choice = self.choice(indicator_form, 'Цвет', 'indicator_color', [('Белый', 'white'), ('Чёрный', 'black')])
        size_row = W.QWidget()
        size_layout = W.QHBoxLayout(size_row)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.setSpacing(10)
        size_slider = AnimatedSlider()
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
        transparency_row = W.QWidget()
        transparency_layout = W.QHBoxLayout(transparency_row)
        transparency_layout.setContentsMargins(0, 0, 0, 0)
        transparency_layout.setSpacing(10)
        transparency = AnimatedSlider()
        transparency.setRange(0, ReplayIndicator.MAX_TRANSPARENCY)
        transparency.setValue(int(self.cfg.get('indicator_transparency', 0)))
        transparency_value = W.QLabel(f'{transparency.value()}%')
        transparency_value.setMinimumWidth(42)

        def preview_transparency(value):
            transparency_value.setText(f'{value}%')
            self.cfg['indicator_transparency'] = value
            self.replay_indicator.set_transparency(value)
            if not transparency.isSliderDown():
                self.persist()

        transparency.valueChanged.connect(preview_transparency)
        transparency.sliderReleased.connect(self.persist)
        transparency_layout.addWidget(transparency, 1)
        transparency_layout.addWidget(transparency_value)
        self._add_form_row(indicator_form, 'Прозрачность', transparency_row, 182)
        self.fields['indicator_transparency'] = transparency
        self.indicator_setting_widgets = [corner_choice, monitor_choice, color_choice, size_row, transparency_row]
        layout.addWidget(indicator_box)
        self._set_indicator_settings_enabled(as_bool(self.cfg.get('indicator_locked', False)))

        startup = self.group(layout, 'Запуск')
        auto_row_widget = W.QWidget()
        auto_row = W.QHBoxLayout(auto_row_widget)
        auto_row.setContentsMargins(0, 2, 0, 2)
        auto_label = W.QLabel('Запускать вместе с Windows')
        auto_label.setProperty('rowLabel', True)
        auto_row.addWidget(auto_label)
        auto_row.addStretch(1)
        auto = AnimatedToggle()
        auto.setAccessibleName(auto_label.text())
        auto.setChecked(autostart_enabled())
        auto.toggled.connect(self.toggle_autostart)
        auto_row.addWidget(auto, 0, C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
        startup.addRow(auto_row_widget)
        self.fields['autostart'] = auto
        updates = self.group(layout, 'Обновления')
        self.check(updates, 'Автопроверка обновлений', 'auto_update_check')
        version = W.QLabel(f'Версия программы: {updater.APP_VERSION}')
        version.setProperty('themeRole', 'muted')
        updates.addRow(version)
        update_row = W.QHBoxLayout()
        b = W.QPushButton('Проверить обновления')
        self.update_button = b
        b.clicked.connect(lambda: self.update_check())
        update_row.addWidget(b)
        self.update_result = W.QLabel('')
        self.update_result.setMinimumWidth(190)
        self.update_result.setWordWrap(True)
        self.update_result.setStyleSheet('color:#9bdfb0; font-size:15px; padding:4px 8px;')
        update_row.addWidget(self.update_result, 1)
        updates.addRow(update_row)

    def show_diagnostics(self):
        dialog = getattr(self, '_diagnostics', None)
        if dialog is None:
            dialog = self._diagnostics = DiagnosticsDialog(self)
            dialog.finished.connect(lambda: setattr(self, '_diagnostics', None))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def offer_recovery(self):
        # The list is captured once before the UI starts accepting new recordings.
        if self.quitting:
            return
        if not self._unfinished:
            C.QTimer.singleShot(800, self, self._startup_check)
            return
        if self._exit_blocker() or W.QApplication.activeModalWidget() or self._update_busy:
            C.QTimer.singleShot(1200, self, self.offer_recovery)
            return
        item = self._unfinished.pop(0)
        owner = self.library if self.library and self.library.isVisible() else None
        if owner is None and self.isVisible():
            owner = self
        text = 'Собрать уцелевшие фрагменты в новый MP4? Если выбрать «Позже», напомним при следующем запуске.'
        if not item.has_index:
            text += ' Для этой записи часть звука может быть недоступна.'
        detail = f'{item.game} · {item.began:%d.%m.%Y %H:%M} · {max(1, round(item.size / 1048576))} МБ'
        dialog = ClipDialog(owner, 'Незавершённая запись', text, detail=detail,
                            confirm='Восстановить', cancel_text='Позже', discard=True)
        if owner is None:
            dialog.setWindowFlag(C.Qt.WindowType.WindowStaysOnTopHint)
            dialog.setWindowIcon(W.QApplication.windowIcon())
        choice = dialog.exec()
        try:
            if choice == W.QDialog.DialogCode.Accepted:
                if self.recorder.restore(item):
                    self.update_record_buttons()
                    self.record_toast.display('Восстанавливаю запись…', ms=None)
                    return
                self.show_tray_warning('Восстановление отложено', 'Напомним при следующем запуске ClipTool.')
            elif choice == 2:
                confirm = ClipDialog(owner, 'Удалить фрагменты?', 'Переместить незавершённую запись в корзину?',
                                     detail=detail, confirm='Удалить', danger=True)
                if confirm.exec() == W.QDialog.DialogCode.Accepted:
                    item.validate(rec.REC_TMP)
                    Library._trash_path(item.folder)
        except (OSError, ValueError, RuntimeError) as exc:
            show_warning(owner, 'Незавершённая запись', str(exc))
        C.QTimer.singleShot(200, self, self.offer_recovery)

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
        if hasattr(self, 'theme_timer'):
            system_theme = self.cfg.get('ui_theme', 'dark') == 'system'
            if system_theme and not self.theme_timer.isActive():
                self.theme_timer.start()
            elif not system_theme:
                self.theme_timer.stop()
        app = W.QApplication.instance()
        effective = resolve_theme(self.cfg.get('ui_theme', 'dark'), app)
        if effective != self._effective_theme:
            app.setStyleSheet(style_sheet(effective))
            self._effective_theme = effective
        palette = app.palette()
        if effective == 'light':
            palette.setColor(G.QPalette.ColorRole.Window, G.QColor('#fcfcfe'))
            palette.setColor(G.QPalette.ColorRole.Base, G.QColor('#ffffff'))
            palette.setColor(G.QPalette.ColorRole.AlternateBase, G.QColor('#f0edf6'))
            palette.setColor(G.QPalette.ColorRole.WindowText, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Text, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Button, G.QColor('#f0edf6'))
            palette.setColor(G.QPalette.ColorRole.ButtonText, G.QColor('#292337'))
            palette.setColor(G.QPalette.ColorRole.Mid, G.QColor('#ded8e9'))
            palette.setColor(G.QPalette.ColorRole.Highlight, G.QColor('#8255e7'))
        else:
            palette.setColor(G.QPalette.ColorRole.Window, G.QColor('#211131'))
            palette.setColor(G.QPalette.ColorRole.Base, G.QColor('#211c2e'))
            palette.setColor(G.QPalette.ColorRole.AlternateBase, G.QColor('#30283f'))
            palette.setColor(G.QPalette.ColorRole.WindowText, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Text, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Button, G.QColor('#30283f'))
            palette.setColor(G.QPalette.ColorRole.ButtonText, G.QColor('#ece8f5'))
            palette.setColor(G.QPalette.ColorRole.Mid, G.QColor('#3c324e'))
            palette.setColor(G.QPalette.ColorRole.Highlight, G.QColor('#8255e7'))
        app.setPalette(palette)
        self.brand_mark.refresh()
        if hasattr(self, 'indicator_settings_box'):
            self._set_indicator_settings_enabled(as_bool(self.cfg.get('indicator_locked', False)))
        self.caption.refresh()
        self.update()
        selected_theme = self.cfg.get('ui_theme', 'dark')
        for key, button in getattr(self, 'theme_buttons', {}).items():
            blocker = C.QSignalBlocker(button)
            button.setChecked(key == selected_theme)
            del blocker
        self._refresh_navigation_icons()
        toast_bg = '#ffffff' if effective == 'light' else '#211c2e'
        toast_border = '#d8d0e4' if effective == 'light' else '#514765'
        for toast in (self.clip_toast, self.record_toast):
            toast.set_colors(toast_bg, toast_border)
        if self.library is not None:
            self.library.brand_mark.refresh()
            self.library.caption.refresh()
            self.library.refresh_transport_icons()
            self.library.update()
        icons = self._tray_icons_light if effective == 'light' else self._tray_icons_dark
        if icons is not self._tray_icons:
            self._tray_icons = icons
            self._tray_key = None
        if self.panel is not None:
            self.panel.set_theme(effective)
            self.panel.brand_mark.refresh()
            self._refresh_quick_tab_icons()
            exit_button = self.panel.findChild(W.QPushButton, 'quitClipTool')
            exit_button.setIcon(glass.icon('exit', '#a53658' if effective == 'light' else '#ffb2c7', 15))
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
                show_warning(self, 'ClipTool', str(e))

    def reset_sound(self):
        self.player.clear_custom()
        self.change({'save_sound_custom': ''})

    def persist(self):
        try:
            core.write_config(self.cfg)
        except OSError as exc:
            if not getattr(self, '_config_write_failed', False):
                self._config_write_failed = True
                C.QTimer.singleShot(0, self, lambda text=str(exc):
                                    self.show_tray_warning('Настройки не сохранены', text))
            return False
        self._config_write_failed = False
        return True

    def change(self, values):
        if 'indicator_monitor' in values:
            identity = self.replay_indicator.monitor_identity(values['indicator_monitor'])
            values = {**values, 'indicator_monitor_id': identity}
        if self.recorder.state != rec.IDLE:
            locked = ('rec_height', 'rec_fps', 'rec_bitrate_kbps', 'rec_monitor_mode')
            values = {key: value for key, value in values.items() if key not in locked}
        capture_changes = {'height', 'monitor_mode', 'rec_height', 'rec_monitor_mode'}
        refresh_capture = bool(capture_changes.intersection(values))
        if refresh_capture:
            values = dict(values)
            updated = {**self.cfg, **values}
            for prefix in ('', 'rec_'):
                if prefix and self.recorder.state != rec.IDLE:
                    continue
                key = prefix + 'height'
                mode = updated.get(prefix + 'monitor_mode') or updated['monitor_mode']
                options = core.capture_height_options(mode)
                self.fields[key].options = options
                values[key] = core.closest_video_option(updated[key], options)
            inherited = updated.get('rec_monitor_mode') or updated['monitor_mode']
            if self.recorder.state == rec.IDLE:
                self.fields['rec_monitor_mode'].setValue(inherited)
        if 'save_dir' in values:
            pending = not values['save_dir']
            values = {**values, 'save_dir_pending': pending}
            if pending:
                values['save_dir'] = core.DEFAULTS['save_dir']
        values = {k: v for k, v in values.items() if self.cfg.get(k) != v}
        if not values:
            if refresh_capture:
                self._refresh_capture_choices()
            return
        if any(k in values and isinstance(values[k], int) and values[k] % 2 for k in ('height', 'rec_height')):
            return self.status.setText('Разрешение должно быть чётным')
        try:
            for k in ('save_dir', 'rec_dir'):
                if values.get(k):
                    Path(values[k]).mkdir(parents=True, exist_ok=True)
            if 'save_dir' in values or 'rec_dir' in values:
                folders = {**self.cfg, **values}
                if not str(folders.get('rec_dir') or '').strip():
                    rec.recordings_dir(folders).mkdir(parents=True, exist_ok=True)
        except OSError as e:
            for key in ('save_dir', 'rec_dir'):
                if key in values:
                    old = '' if key == 'save_dir' and self.cfg.get('save_dir_pending') else self.cfg[key]
                    with C.QSignalBlocker(self.fields[key]):
                        self.fields[key].setText(str(old))
            return show_warning(self, 'ClipTool', f'Не удалось создать папку: {e}')

        self.cfg.update(values)
        if {'mic_volume', 'system_volume', 'separate_audio_tracks'}.intersection(values):
            self.recorder.checkpoint_audio()
        if 'save_dir' in values:
            default_rec = rec.recordings_dir({**self.cfg, 'rec_dir': ''})
            self.fields['rec_dir'].setPlaceholderText(str(default_rec))
        self.persist()

        for k, x in values.items():
            for w in (self.fields.get(k), self.quick_widgets.get(k)):
                if w is None:
                    continue
                if isinstance(w, W.QSlider):
                    w.setValue(int(x))
                    continue
                with C.QSignalBlocker(w):
                    if isinstance(w, (W.QSpinBox, NumberChoice)):
                        w.setValue(int(x))
                    elif isinstance(w, MonitorPicker):
                        w.setValue(x or self.cfg['monitor_mode'])
                    elif isinstance(w, W.QComboBox):
                        idx = w.findData(x)
                        if idx >= 0:
                            w.setCurrentIndex(idx)
                    elif isinstance(w, W.QCheckBox):
                        w.setChecked(bool(x))
                    elif isinstance(w, W.QLineEdit):
                        w.setText(str(x))
        if refresh_capture:
            self._refresh_capture_choices()
        elif set(values).intersection({'fps', 'bitrate_kbps', 'rec_fps', 'rec_bitrate_kbps'}):
            for refresh in self.quick_capture_refresh.values():
                refresh()
        if 'save_dir_pending' in values:
            field = self.fields['save_dir']
            with C.QSignalBlocker(field):
                field.setText('' if self.cfg['save_dir_pending'] else self.cfg['save_dir'])
        if 'replay_enabled' in values:
            with C.QSignalBlocker(self.replay):
                self.replay.setChecked(values['replay_enabled'])

        if 'replay_enabled' in values:
            self._refresh_replay_card()

        restart_keys = set(values) & set(AUDIO_RESTART_KEYS + VIDEO_RESTART_KEYS)
        if 'replay_enabled' in values:
            restart_keys.add('replay_enabled')
        if restart_keys:
            self._schedule_engine_restart(restart_keys)

    def _refresh_capture_choices(self):
        for key in ('height', 'rec_height'):
            self.fields[key].setValue(self.cfg[key])
        for refresh in self.quick_capture_refresh.values():
            refresh()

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
                elif 'recover_audio' in keys and not (video_changed or replay_changed):
                    audio = self.engine.audio
                    if replay_on and audio:
                        audio.recover_streams()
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
        callbacks = {'hotkey': lambda: self.bus.event.emit('save_clip', time.time()),
                     'toggle_replay_hotkey': lambda: self.bus.event.emit('toggle_replay', None),
                     'rec_hotkey_start': lambda: self.bus.event.emit('start', None),
                     'rec_hotkey_stop': lambda: self.bus.event.emit('stop', None),
                     'rec_hotkey_pause': lambda: self.bus.event.emit('pause', None)}
        for k, fn in callbacks.items():
            if not values.get(k):
                continue
            try:
                if any(hotkeys.conflicts(values[k], values[other]) for other in self.hk):
                    failed.append(k)
                    continue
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
            field.set_status('Не удалось занять клавишу' if k in failed else '')
        return failed

    def begin_capture(self, field):
        if self.capturing is not None:
            self.finish_capture(None)
        self.capturing = field
        self.cap_started = time.monotonic()
        self.cap_ready = False
        self.cap_keys = []
        self.stop_hotkeys()
        field.button.setText('Нажми клавиши…')
        self.hotkey_timer.start()

    def poll_capture(self):
        if self.capturing is None:
            self.hotkey_timer.stop()
            return
        try:
            held = hotkeys.pressed_keys()
            if not self.cap_ready:
                self.cap_ready = not held
            else:
                new = [vk for vk in held if vk not in self.cap_keys]
                if new:
                    self.cap_keys += new
                    self.capturing.show_keys(self.cap_keys, '')
                # отпустили хотя бы одну - сочетание готово
                if any(vk not in held for vk in self.cap_keys):
                    cancel = self.cap_keys == [hotkeys.CAPTURE_CANCEL]
                    return self.finish_capture(None if cancel else list(self.cap_keys))
        except Exception:
            return self.finish_capture(None)
        if time.monotonic() - self.cap_started > 12:
            self.finish_capture(None)

    def finish_capture(self, keys):
        self.hotkey_timer.stop()
        field, self.capturing = self.capturing, None
        if field is None:
            return
        if keys is None:
            field.load(self.cfg.get(field.key, ''))
            self.register()
            return
        error = hotkeys.check_keys(keys)
        if error:
            return self.reject_hotkey(field, error)
        try:
            text = hotkeys.make_keys(keys)
        except ValueError:
            return self.reject_hotkey(field, 'Эта клавиша не подходит.')
        self.commit_hotkey(field, text)

    def reject_hotkey(self, field, error):
        field.load(self.cfg.get(field.key, ''))
        self.register()
        show_warning(self, 'ClipTool', error)

    def commit_hotkey(self, field, text):
        key = field.key
        if text:
            for other in self.hotkey_fields:
                if other == key:
                    continue
                try:
                    clash = hotkeys.conflicts(text, self.cfg.get(other, ''))
                except ValueError:
                    clash = False
                if clash:
                    return self.reject_hotkey(field, 'Пересекается с действием: ' + HOTKEY_TITLES[other])
        proposed = dict(self.cfg)
        proposed[key] = text
        if key in self.register(proposed):
            return self.reject_hotkey(field, 'Клавиша занята другой программой или Windows.')
        self.cfg[key] = text
        saved = self.persist()
        if key == 'hotkey':
            self._refresh_replay_card()
        field.load(text)
        field.set_status(('Клавиша сохранена' if text else 'Не назначена') if saved else 'Не сохранено')

    def sound_log(self, text):
        print('[sound]', text, flush=True)
        if 'не воспроизвёлся' in text:
            self.bus.event.emit('sound_error', text)

    def test_sound(self):
        self.play_save_sound(dict(self.cfg), False)

    def play_save_sound(self, cfg, mute):
        try:
            if float(cfg.get('save_sound_volume', 70)) <= 0:
                return
            window = self.player.play(cfg)
            if window is None:
                self.bus.event.emit('sound_error', self.player.last_error or 'Не удалось воспроизвести сигнал')
            elif mute and cfg.get('save_sound_mute_in_clips', True) and self.engine.audio:
                self.engine.audio.mute_system(*window)
        except Exception as exc:
            self.bus.event.emit('sound_error', str(exc))

    def save(self, pressed_at=None):
        if self._clip_busy:
            return
        if pressed_at is None:
            pressed_at = time.time()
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
        if recorder.capture_state == 'waiting':
            self.bus.event.emit('clip_result', ('Ожидаю доступа к рабочему столу', False, True))
            return
        if not recorder.save_lock.acquire(blocking=False):
            if self.cfg.get('save_notify', 'both') in ('popup', 'both'):
                self.clip_toast.display('Предыдущий клип ещё сохраняется', ms=2500)
            return
        cfg = dict(self.cfg)
        popup = cfg.get('save_notify', 'both') in ('popup', 'both')
        sound = cfg.get('save_notify', 'both') in ('sound', 'both')
        try:
            self.bus.event.emit('clip_started', popup)
            end_at = core.clip_end_at(cfg, pressed_at)
            game = core.foreground_game(cfg, for_clip=True)

            def export():
                try:
                    if sound:
                        self.play_save_sound(cfg, True)
                    output = recorder.save_clip(game, locked=True, return_path=True,
                                                end_at=end_at, settings=cfg)
                    ok = bool(output)
                    text = 'Клип сохранён' if ok else 'Клип не сохранён. ' + (
                        recorder.last_save_error or 'В буфере пока нет новых кадров.')
                    warning = recorder.last_save_warning if ok else ''
                    if warning:
                        text = 'Клип сохранён. ' + warning
                    self.bus.event.emit('clip_result', (text, ok, popup, output, warning))
                except Exception as exc:
                    self.bus.event.emit('clip_result', ('Ошибка сохранения: ' + str(exc), False, True))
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

    @staticmethod
    def _set_record_control_enabled(widget, enabled):
        if widget.isEnabled() == enabled:
            return
        if not enabled:
            if isinstance(widget, MonitorPicker):
                widget.menu.hide()
            else:
                widget.hidePopup()
        widget.setEnabled(enabled)

    @staticmethod
    def _set_record_group_locked(box, locked):
        value = 'true' if locked else 'false'
        if box.property('locked') == value:
            return
        box.setProperty('locked', value)
        for widget in [box] + box.findChildren(W.QWidget):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def update_record_buttons(self):
        state = self.recorder.state
        finalizing = bool(self.recorder.finalizing)
        active = state in (rec.RECORDING, rec.PAUSED)
        finalizing = finalizing or bool(self._record_command)
        idle = state == rec.IDLE and not finalizing
        for key in ('rec_height', 'rec_fps', 'rec_bitrate_kbps', 'rec_monitor_mode'):
            self._set_record_control_enabled(self.fields[key], not active)
        for control in self.quick_record_settings:
            self._set_record_control_enabled(control, not active)
        for box in self.record_setting_boxes:
            self._set_record_group_locked(box, active)
        if self.quick_record_box is not None:
            self._set_record_group_locked(self.quick_record_box, active)

        for buttons in (self.record_buttons, self.quick_record_buttons):
            if not buttons:
                continue
            start, pause, stop = (buttons[key] for key in ('start', 'pause', 'stop'))
            start.setEnabled(idle and not self._clip_busy and not self._restart_running
                             and not self._restart_timer.isActive())
            self._set_button_accent(start, idle)
            pause.setText('Продолжить' if state == rec.PAUSED else 'Пауза')
            pause.setEnabled(active and not finalizing)
            self._set_button_accent(pause, active and not finalizing)
            stop.setEnabled(active and not finalizing)
            self._set_button_accent(stop, active and not finalizing)

    def record_start(self):
        if self._record_command:
            return
        if self._clip_busy or self.recorder.finalizing:
            self.show_tray_warning('ClipTool', 'Дождитесь окончания сохранения.')
            return
        if self._restart_running or self._restart_timer.isActive():
            self.record_toast.display('Подождите, настройки применяются', error=True, ms=2500)
            return
        if self.recorder.state != rec.IDLE:
            return
        error = 'Запись не запустилась'
        try:
            game = core.foreground_game(self.cfg)
            self.engine.stop_video()
            self.engine.start_audio()
            self.recorder.audio = self.engine.audio
            started = self.recorder.start(game)
            if not started and self.recorder.start_error:
                error += ': ' + self.recorder.start_error
        except Exception as exc:
            started = False
            error += f': {exc}'
        if not started:
            self.sync()
            self.status.setText(error)
            self.record_toast.display(error, error=True, ms=5000)
            self.refresh_tray()
        self.update_record_buttons()

    def record_stop(self):
        self._run_record_command('stop')

    def record_pause(self):
        self._run_record_command('pause')

    def _run_record_command(self, command):
        if self.recorder.state == rec.IDLE or self._record_command:
            return
        self._record_command = command
        self.update_record_buttons()
        def work():
            error = ''
            try:
                if command == 'stop':
                    self.recorder.stop()
                elif not self.recorder.toggle_pause():
                    error = self.recorder.start_error or 'Не удалось изменить состояние записи.'
            except Exception as exc:
                error = str(exc)
            self.bus.event.emit('record_command_done', error)
        threading.Thread(target=work, name='ClipTool-record-control', daemon=True).start()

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
        if not self.fields['indicator_size'].isSliderDown():
            self.persist()

    def _save_indicator_position(self, x, y, monitor):
        self.change({'indicator_corner': 'custom', 'indicator_custom_x': int(x),
                     'indicator_custom_y': int(y), 'indicator_monitor': str(monitor)})

    def refresh_tray(self):
        state = self.recorder.state
        if state in (rec.RECORDING, rec.PAUSED):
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
            key = 'on' if capture == 'recording' else 'off'
            if capture in ('starting', 'restarting', 'waiting'):
                key = 'recovering'
            caption = {'starting': 'готовлю буфер', 'restarting': 'восстанавливаю захват',
                       'waiting': 'ожидаю доступа к рабочему столу', 'error': 'ошибка захвата',
                       'stopped': 'захват остановлен', 'off': 'захват выключен'}.get(
                           capture, f"повтор включён (последние {self.cfg.get('clip_seconds', 30)} с)")
            title = 'ClipTool: ' + caption
        if key != self._tray_key:
            self.tray.setIcon(self._tray_icons[key])
            self._tray_key = key
        if title != self._tray_title:
            self.tray.setToolTip(title)
            self._tray_title = title

    def _refresh_capture_indicator(self, capture=None):
        state = self.recorder.state
        if state == rec.RECORDING:
            status = 'recording'
        elif state == rec.PAUSED:
            status = 'paused'
        elif self._indicator_saved.isActive():
            status = 'saved'
        else:
            if capture is None:
                capture = self.engine.capture_state()
            replay = self.cfg.get('replay_enabled', True) and capture == 'recording'
            status = 'replay' if replay and not self._restart_running else 'off'
        self.replay_indicator.set_state(status, self.cfg.get('show_replay_indicator', True), self.cfg)

    def _check_audio_streams(self):
        now = time.monotonic()
        if (now < self._next_audio_check or self._restart_running or self._clip_busy
                or self.recorder.finalizing or self.recorder.state != rec.IDLE):
            return
        self._next_audio_check = now + 5
        audio = self.engine.audio
        if not audio or not self.cfg.get('replay_enabled'):
            return
        if audio.needs_recovery():
            self._next_audio_check = now + 30
            self._schedule_engine_restart({'recover_audio'})

    def tick(self):
        window_visible = self.isVisible() and not self.isMinimized()
        recording = self.recorder.state == rec.RECORDING
        interval = 500 if window_visible else (1000 if recording else 1500)
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        self.refresh_tray()
        capture = self.engine.capture_state()
        if capture == 'error' and self.engine.rec is not None:
            message = self.engine.rec.capture_error or 'Не удалось запустить захват видео.'
            if message != self._reported_capture_error:
                self.show_tray_warning('Мгновенный повтор остановлен', message)
                self._reported_capture_error = message
        else:
            self._reported_capture_error = None
        self._refresh_capture_indicator(capture)
        if self._record_command:
            return
        self._check_audio_streams()
        if not window_visible:
            return
        self.update_record_buttons()
        if self._restart_running or self._restart_timer.isActive():
            self.status.setText('Настройки сохранены · применяю…')
            return
        state = self.recorder.state
        if state != rec.IDLE:
            self.status.setText(f'Запись: {self.recorder.elapsed():.0f} с' + (' · пауза' if state == rec.PAUSED else ''))
        else:
            capture = self.engine.capture_state()
            st = {'recording': 'работает', 'starting': 'подготовка', 'stopped': 'выключен',
                  'waiting': 'ожидание рабочего стола', 'restarting': 'восстановление',
                  'error': 'ошибка'}.get(capture, capture)
            self.status.setText('Мгновенный повтор: ' + st + ' · ' + self.engine.audio_status)

    def handle_event(self, k, v):
        if self.quitting:
            return
        if k == 'save_clip':
            self.save(v)
        elif k == 'toggle_replay':
            self.change({'replay_enabled': not bool(self.cfg.get('replay_enabled', True))})
        elif k == 'start':
            self.record_start()
        elif k == 'stop':
            self.record_stop()
        elif k == 'pause':
            self.record_pause()
        elif k == 'audio_choices':
            self._audio_scan = False
            if v is not None:
                for key, names in zip(('mic_device', 'speaker_device'), v):
                    combo = self.fields[key]
                    selected = self.cfg.get(key) or ''
                    with C.QSignalBlocker(combo):
                        combo.clear()
                        combo.addItem('Системное по умолчанию', '')
                        for device in dict.fromkeys([*names, selected]):
                            if device:
                                combo.addItem(device, device)
                        combo.setCurrentIndex(max(0, combo.findData(selected)))
                        combo.setToolTip(combo.currentText())
        elif k == 'record_command_done':
            self._record_command = None
            self.update_record_buttons()
            if v:
                self.record_toast.display(v, error=True, ms=5000)
        elif k == 'record':
            state, info = v
            if info.get('path') and not info.get('restored') and not str(self.cfg.get('rec_dir') or '').strip():
                folder = rec.recordings_dir(self.cfg)
                if Path(info['path']).parent.parent == folder:
                    self.change({'rec_dir': str(folder)})
            previous = self._last_record_state
            # A previous recording can finish while another one is active.
            if not (info.get('path') or info.get('error')):
                self._last_record_state = state
            popup = self.cfg.get('save_notify', 'both') in ('popup', 'both')
            text = None
            if state == rec.RECORDING:
                self._indicator_saved.stop()
                text = 'Запись продолжена' if previous == rec.PAUSED else 'Запись началась'
            elif state == rec.PAUSED:
                # На паузе окошко не показываем; убираем то, что могло ещё висеть
                self.record_toast.timer.stop()
                self.record_toast.hide()
            elif info.get('saving'):
                text = 'Запись остановлена, сохраняю…'
            elif info.get('path'):
                text = 'Запись восстановлена' if info.get('restored') else 'Запись сохранена'
                if not info.get('restored') and self.recorder.state == rec.IDLE:
                    self._indicator_saved.start()
            elif info.get('error'):
                text = ('Не удалось восстановить запись: ' if info.get('restored') else 'Запись не сохранилась: ') + str(info['error'])
            if info.get('restored'):
                popup = True
                C.QTimer.singleShot(500, self, self.offer_recovery)
            if info.get('recovery'):
                self.show_tray_warning('Исходные файлы записи сохранены', info['recovery'])
            if text and info.get('warning'):
                text += ' ' + info['warning']
            if text:
                self.status.setText(text)
                alert = bool(info.get('error') or info.get('warning'))
                if popup or alert:
                    self.record_toast.display(text, error=alert, ms=6000 if alert else 3000)
                else:
                    self.record_toast.hide()
            self._refresh_capture_indicator()
            self.refresh_tray()
            self.update_record_buttons()
            if state == rec.IDLE and self.recorder.state == rec.IDLE:
                self.change({'rec_height': self.cfg['rec_height']})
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
            self.update_record_buttons()
            self._clip_flash_until = 0.0
            if v:
                self.clip_toast.display('Сохраняю клип…', ms=None)
            self.refresh_tray()
        elif k == 'clip_result':
            text, ok, popup, *outputs = v
            self._clip_busy = False
            self.update_record_buttons()
            self._clip_flash_until = time.monotonic() + 2.0 if ok else 0.0
            if ok:
                self._indicator_saved.start()
                self._refresh_capture_indicator()
            self.refresh_tray()
            self.status.setText(text)
            alert = not ok or bool(len(outputs) > 1 and outputs[1])
            if popup or alert:
                self.clip_toast.display(text, error=alert, ms=5000 if alert else 3000)
            else:
                self.clip_toast.hide()
            if ok and outputs and self.cfg.get('save_dir_pending'):
                folder = Path(self.cfg['save_dir'])
                if Path(outputs[0]).parent.parent == folder:
                    self.change({'save_dir': str(folder)})
            if self.pending and self._pending_restart_keys and self.recorder.state == rec.IDLE and not self.recorder.finalizing:
                self.pending = False
                self._schedule_engine_restart(self._pending_restart_keys)
        elif k == 'sound_error':
            print('[sound error]', v, flush=True)
            self.status.setText('Сигнал: ' + str(v))
            # Do not replace the clip progress toast with a sound error.
            self.show_tray_warning('ClipTool — звук', str(v))
        elif k == 'error':
            self.show_tray_warning('ClipTool', v)
        elif k == 'trim_done':
            self.tray.showMessage('ClipTool', 'Обрезка готова')
        elif k == 'update':
            silent = getattr(self, '_update_silent', False)
            if silent and not self.cfg.get('auto_update_check', True):
                self._update_busy = False
                return
            if not v:
                self._update_busy = False
                if hasattr(self, 'update_result') and not silent:
                    # обычный цвет текста темы (без зелёного), через 5 секунд надпись исчезает
                    msg = 'Установлена последняя версия'
                    self.update_result.setStyleSheet('font-size:15px; padding:4px 8px;')
                    self.update_result.setText(msg)
                    self._uptodate_token = getattr(self, '_uptodate_token', 0) + 1
                    token = self._uptodate_token

                    def hide_uptodate(token=token, msg=msg):
                        if getattr(self, '_uptodate_token', 0) == token and self.update_result.text() == msg:
                            self.update_result.setText('')
                    C.QTimer.singleShot(5000, hide_uptodate)
                elif hasattr(self, 'update_result'):
                    self.update_result.setText('')
            else:
                if hasattr(self, 'update_result'):
                    self.update_result.setStyleSheet('color:#c4b5fd; font-size:15px; padding:4px 8px;')
                    self.update_result.setText('Доступно обновление: ' + str(v.get('version', '')))
                owner = self.library if self.library and self.library.isVisible() else None
                if owner is None and self.isVisible():
                    owner = self
                dialog = ClipDialog(owner, 'Доступно обновление',
                                    f'Установить ClipTool {v["version"]}? После установки программа откроется снова.',
                                    confirm='Установить')
                if owner is None:
                    dialog.setWindowFlag(C.Qt.WindowType.WindowStaysOnTopHint)
                    dialog.setWindowIcon(W.QApplication.windowIcon())
                accepted = dialog.exec() == W.QDialog.DialogCode.Accepted
                self._update_busy = False
                if accepted:
                    self.start_update(v)
        elif k == 'update_failed':
            self._update_busy = False
            if (self._update_silent and not self._update_downloading and
                    self._update_attempts == 1 and self.cfg.get('auto_update_check', True)):
                # Windows can start ClipTool before a network connection is ready.
                C.QTimer.singleShot(30000, self, lambda: self._startup_check(1))
            if hasattr(self, 'update_button'):
                self.update_button.setEnabled(True)
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#ff8a8a; font-size:15px; padding:4px 8px;')
                if not getattr(self, '_update_silent', False) or getattr(self, '_update_downloading', False):
                    self.update_result.setText('Ошибка: ' + str(v))
                else:
                    self.update_result.setText('')
            self._update_downloading = False
        elif k == 'update_progress':
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#b9aecb; font-size:15px; padding:4px 8px;')
                mb = getattr(self, '_update_size', 0) / 1048576
                got = ' (%d из %d МБ)' % (v * mb, mb) if mb else ''
                self.update_result.setText('Шаг 1 из 2. Скачиваю… %d%%%s' % (int(v * 100), got))
        elif k == 'update_downloaded':
            text = 'Шаг 2 из 2. Устанавливаю… ClipTool закроется и откроется новым.'
            if updater.needs_admin():
                text += ' Windows спросит разрешение: нажмите «Да». Не видно окна — ищите щит на панели задач.'
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#9bdfb0; font-size:15px; padding:4px 8px;')
                self.update_result.setText(text)
            # пауза, чтобы надпись успели прочитать до закрытия окна
            C.QTimer.singleShot(4000, lambda path=v: self.run_installer(path))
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

    def show_tray_warning(self, title, text):
        self.tray.showMessage(title, text, G.QIcon(warning_pixmap(size=48)))

    def _exit_blocker(self):
        if self._record_command:
            return 'Дождитесь завершения операции записи.'
        if self.library is not None and self.library._transferring:
            return 'Дождитесь окончания переноса файлов.'
        if self.library is not None and self.library._trim_in_progress:
            return 'Дождитесь окончания обрезки видео.'
        if self.recorder.state != rec.IDLE or self.recorder.finalizing:
            return 'Сначала завершите запись и дождитесь сохранения.'
        if self._clip_busy:
            return 'Дождитесь сохранения клипа.'
        if self._restart_running:
            return 'Дождитесь применения настроек.'
        return ''

    def run_installer(self, path):
        blocked = self._exit_blocker()
        if blocked:
            self.bus.event.emit('update_failed', blocked)
            self.show_tray_warning('Установка отложена', blocked + ' Затем повторите проверку.')
            return
        try:
            updater.install(path)
        except Exception as e:
            self.bus.event.emit('update_failed', 'не удалось запустить установку: ' + str(e))
            return
        t = threading.Timer(6, lambda: os._exit(0))
        t.daemon = True
        t.start()
        self.quit()

    def _startup_check(self, expected_attempts=0):
        if self._update_attempts == expected_attempts:
            self.update_check(silent=True)

    def update_check(self, silent=False):
        if self.quitting or (silent and not self.cfg.get('auto_update_check', True)):
            return
        if getattr(self, '_update_busy', False):
            if not silent and not self._update_downloading:
                self._update_silent = False
            return
        self._update_attempts += 1
        self._update_busy = True
        self._update_silent = silent
        self._update_downloading = False
        if not silent:
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#b9aecb; font-size:15px; padding:4px 8px;')
                self.update_result.setText('Проверяю обновления…')
        def work():
            try:
                info = updater.check()
            except Exception as e:
                self.bus.event.emit('update_failed', str(e))
                return
            self.bus.event.emit('update', info)
        threading.Thread(target=work, daemon=True).start()

    def start_update(self, info):
        blocked = self._exit_blocker()
        if blocked:
            self.show_tray_warning('Установка отложена', blocked + ' Затем повторите проверку.')
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#f5c16c; font-size:15px; padding:4px 8px;')
                self.update_result.setText(blocked)
            return
        self._update_busy = True
        self._update_downloading = True
        self._update_size = info.get('size', 0)
        if hasattr(self, 'update_button'):
            self.update_button.setEnabled(False)
        if hasattr(self, 'update_result'):
            self.update_result.setStyleSheet('color:#b9aecb; font-size:15px; padding:4px 8px;')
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
            self.library._closed = False
            self.library.refresh()
        self.library.show()
        self.library.raise_()
        self.hide()

    def tray_action(self, reason):
        if reason == W.QSystemTrayIcon.ActivationReason.Trigger:
            self.show(); self.raise_(); self.activateWindow()
        elif reason == W.QSystemTrayIcon.ActivationReason.Context:
            self.quick_panel()

    def _quick_video_block(self, layout, prefix, is_record):
        box = W.QGroupBox()
        box.setProperty('quickSettings', True)
        box.setProperty('locked', 'false')
        label_width = 114
        form = AlignedFormLayout(box, label_width=label_width)
        form.setContentsMargins(9, 5, 9, 5)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(3)

        mon = MonitorPicker(self.cfg.get(prefix + 'monitor_mode') or self.cfg.get('monitor_mode', '0'),
                            height=QUICK_CONTROL_HEIGHT)
        mon.selectionChanged.connect(lambda value, k=prefix + 'monitor_mode': self.change({k: value}))
        self._add_form_row(form, 'Мониторы', mon, label_width)
        divider = form.add_divider()
        if len(core.get_monitors()) <= 1:
            form.hide_row_of(mon)
            divider.hide()

        h = NumberChoice(prefix + 'height', self.cfg[prefix + 'height'], 240, 2160,
                         options=self.fields[prefix + 'height'].options)
        fps = NumberChoice(prefix + 'fps', self.cfg.get(prefix + 'fps', 30), 1, 500)
        br = NumberChoice(prefix + 'bitrate_kbps', self.cfg.get(prefix + 'bitrate_kbps', 8000),
                          500, 80000 if is_record else 50000, show_units=True)
        for w, key in [(h, prefix + 'height'), (fps, prefix + 'fps'), (br, prefix + 'bitrate_kbps')]:
            w.setFixedHeight(QUICK_CONTROL_HEIGHT)
            w.committed.connect(lambda n, k=key: self.change({k: n}))
        for label, field in (('Разрешение', h), ('FPS', fps), ('Битрейт', br)):
            self._add_form_row(form, label, field, label_width)
            form.add_divider()

        def refresh_video_fields():
            mode = self.cfg.get(prefix + 'monitor_mode') or self.cfg['monitor_mode']
            if is_record and self.recorder.capture_monitor_mode is not None:
                mode = self.recorder.capture_monitor_mode
            mon.setValue(mode)
            h.options = self.fields[prefix + 'height'].options
            current = tuple(self.cfg[prefix + key] for key in ('height', 'fps', 'bitrate_kbps'))
            for field, value in zip((h, fps, br), current):
                if field._value != value or field is h:
                    field.setValue(value)

        self.quick_capture_refresh[prefix] = refresh_video_fields
        refresh_video_fields()

        last_row_height = QUICK_CONTROL_HEIGHT
        if not is_record:
            dur = NumberChoice('clip_seconds', self.cfg.get('clip_seconds', 15), 5, 1800, show_units=True)
            dur.setFixedHeight(last_row_height)
            dur.committed.connect(lambda n: self.change({'clip_seconds': n}))
            self._add_form_row(form, 'Длина клипа', dur, label_width)
            self.quick_widgets['clip_seconds'] = dur
        else:
            self.quick_record_settings = (mon, h, fps, br)
            self.quick_record_box = box
            box.setObjectName('recordSettingsBox')
            actions = W.QWidget()
            actions.setFixedHeight(last_row_height)
            row = W.QHBoxLayout(actions)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(5)
            for key, (text, fn, accent) in {
                'start': ('Начать', self.record_start, True),
                'pause': ('Пауза', self.record_pause, False),
                'stop': ('Стоп', self.record_stop, False),
            }.items():
                b = W.QPushButton(text)
                b.setProperty('recordAction', key)
                b.setMinimumWidth(0)
                b.setFixedHeight(last_row_height)
                b.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
                if accent:
                    b.setProperty('accent', True)
                b.clicked.connect(fn)
                self.quick_record_buttons[key] = b
                row.addWidget(b, 1, C.Qt.AlignmentFlag.AlignVCenter)
            form.addRow(actions)

        layout.addWidget(box, 0, C.Qt.AlignmentFlag.AlignTop)

    def _refresh_quick_tab_icons(self):
        tabs = self.panel.findChild(W.QTabWidget, 'quickTabs')
        if tabs is not None:
            ink = '#686577' if self._effective_theme == 'light' else '#ead5ff'
            for index, name in enumerate(('replay', 'record')):
                tabs.setTabIcon(index, glass.icon(name, ink, 18, fitted=True))

    def _release_quick_panel(self, panel):
        if self.panel is not panel or panel.isVisible():
            return
        self._panel_anim = None
        self.panel = self.quick_record_box = self.quick_replay_toggle = None
        self.quick_record_settings = ()
        self.quick_capture_refresh.clear()
        self.quick_widgets.clear()
        self.quick_record_buttons.clear()
        panel.deleteLater()

    def quick_panel(self):
        if self.panel:
            self.panel.close()
            self.panel.deleteLater()
        self.quick_widgets.clear()
        self.quick_record_buttons.clear()
        p = RoundedPopup(self._effective_theme or 'dark')
        p.setObjectName('quickPanel')
        self.panel = p
        p.dismissed.connect(lambda: C.QTimer.singleShot(0, p, lambda: self._release_quick_panel(p)))
        p.setWindowTitle('ClipTool')
        l = W.QVBoxLayout(p)
        l.setContentsMargins(13, 10, 13, 10)
        l.setSpacing(8)

        top_card = glass.GlassFrame('feature')
        top_card.setObjectName('quickTopCard')
        top_layout = W.QHBoxLayout(top_card)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(10)
        p.brand_mark = glass.BrandMark(30)
        top_layout.addWidget(p.brand_mark)
        heading = W.QLabel('ClipTool')
        heading.setObjectName('quickBrandLabel')
        heading.setIndent(0)
        heading.setProperty('themeRole', 'quickBrand')
        top_layout.addWidget(heading, 1)

        c = AnimatedToggle(replay=True)
        toggle_policy = c.sizePolicy()
        toggle_policy.setRetainSizeWhenHidden(True)
        c.setSizePolicy(toggle_policy)
        c.setAccessibleName('Мгновенный повтор')
        c.setChecked(self.cfg.get('replay_enabled'))
        self.quick_replay_toggle = c
        c.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        top_layout.addWidget(c, 0, C.Qt.AlignmentFlag.AlignVCenter)
        l.addWidget(top_card)

        tabs = W.QTabWidget()
        tabs.setObjectName('quickTabs')
        tabs.setTabBar(QuickTabBar(tabs))
        tabs.setIconSize(C.QSize(18, 18))
        tabs.setSizePolicy(W.QSizePolicy.Policy.Preferred, W.QSizePolicy.Policy.Maximum)
        l.addWidget(tabs)

        page1 = W.QWidget(); v1 = W.QVBoxLayout(page1); v1.setContentsMargins(5, 5, 5, 5)
        self._quick_video_block(v1, '', False)
        tabs.addTab(page1, 'Повтор')

        page2 = W.QWidget(); v2 = W.QVBoxLayout(page2); v2.setContentsMargins(5, 5, 5, 5)
        self._quick_video_block(v2, 'rec_', True)
        tabs.addTab(page2, 'Запись')
        self._refresh_quick_tab_icons()
        tabs.currentChanged.connect(lambda index: c.setVisible(index == 0))

        volumes = [('mic_volume', 'Микрофон', 200), ('system_volume', 'Игра и система', 200),
                   ('save_sound_volume', 'Громкость уведомления', 100)]
        audio_card = W.QFrame()
        audio_card.setObjectName('quickAudioCard')
        audio_layout = W.QVBoxLayout(audio_card)
        audio_layout.setContentsMargins(11, 6, 11, 6)
        audio_layout.setSpacing(4)
        label_font = ui_font(16, G.QFont.Weight.DemiBold)
        metrics = G.QFontMetrics(label_font)
        label_width = max(metrics.horizontalAdvance(label) for _, label, _ in volumes) + 4
        for key, label, hi in volumes:
            self.slider_row(audio_layout, label, key, 0, hi, compact_label_width=label_width)
        l.addWidget(audio_card)

        actions = W.QGridLayout()
        actions.setSpacing(5)
        for column in range(6):
            actions.setColumnStretch(column, 1)
        l.addLayout(actions)
        buttons = [
            ('Папка клипов', lambda: self.open_folder('save_dir'), 0, 0, 3),
            ('Папка записей', lambda: self.open_folder('rec_dir'), 0, 3, 3),
            ('Библиотека', self.open_library, 1, 0, 2),
            ('Меню', self.show, 1, 2, 2),
            ('Выйти', self.quit, 1, 4, 2),
        ]
        for text, fn, row, column, span in buttons:
            b = W.QPushButton(text)
            b.setProperty('quickAction', True)
            b.clicked.connect(lambda _, f=fn: (p.close(), f()))
            b.setFixedHeight(QUICK_CONTROL_HEIGHT)
            actions.addWidget(b, row, column, 1, span)
            if fn == self.quit:
                b.setObjectName('quitClipTool')
                b.setAccessibleName('Выйти из ClipTool')
                b.setIcon(glass.icon('exit', '#a53658' if self._effective_theme == 'light' else '#ffb2c7', 15))

        self.update_record_buttons()
        p.resize(382, p.sizeHint().height())
        pos = G.QCursor.pos()
        screen = G.QGuiApplication.screenAt(pos) or p.screen()
        area = screen.availableGeometry()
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
        blocked = self._exit_blocker()
        if blocked:
            owner = self.library if self.library is not None and self.library.isVisible() else self
            return show_warning(owner, 'ClipTool', blocked)
        self.quitting = True
        self._restart_timer.stop()
        self.hotkey_timer.stop()
        self.theme_timer.stop()
        self.stop_hotkeys()
        self.engine.stop()
        if self.library is not None:
            self.library._seek_timer.stop()
            self.library._prime_timeout.stop()
            self.library._preview_timer.stop()
            self.library._stop_prefetch()
            if self.library._preview_process is not None:
                self.library._preview_process.cancel()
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


class ControlEventFilter(C.QObject):
    def eventFilter(self, obj, event):
        if event.type() == C.QEvent.Type.ToolTip:
            event.accept()
            return True
        if event.type() == C.QEvent.Type.Polish and isinstance(
                obj, (W.QAbstractButton, W.QComboBox, W.QLineEdit, W.QAbstractSpinBox)):
            obj.setCursor(C.Qt.CursorShape.ArrowCursor)
        if event.type() != C.QEvent.Type.Wheel:
            return False
        control = obj.parentWidget() if isinstance(obj, W.QLineEdit) else obj
        if not isinstance(control, (W.QComboBox, W.QAbstractSpinBox, W.QSlider)):
            return False

        parent = control.parentWidget()
        while parent is not None and not isinstance(parent, W.QScrollArea):
            parent = parent.parentWidget()
        if parent is not None:
            viewport = parent.viewport()
            position = viewport.mapFromGlobal(event.globalPosition().toPoint())
            forwarded = G.QWheelEvent(
                C.QPointF(position), event.globalPosition(), event.pixelDelta(),
                event.angleDelta(), event.buttons(), event.modifiers(),
                event.phase(), event.inverted(),
            )
            C.QCoreApplication.sendEvent(viewport, forwarded)
        event.accept()
        return True


def main(startup_splash=None):
    def finish_splash():
        if startup_splash is not None:
            startup_splash.stdin.close()

    app = create_application(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion')
    for effect in (C.Qt.UIEffect.UI_AnimateCombo, C.Qt.UIEffect.UI_AnimateMenu, C.Qt.UIEffect.UI_FadeMenu):
        app.setEffectEnabled(effect, False)
    load_ui_font(app)
    control_filter = ControlEventFilter(app)
    app.installEventFilter(control_filter)
    cfg = core.load_config()
    app.setStyleSheet(style_sheet(resolve_theme(cfg.get('ui_theme', 'dark'), app)))
    if cfg['save_dir'] == core.DEFAULTS['save_dir']:
        try:
            Path(cfg['save_dir']).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            finish_splash()
            show_warning(
                None, 'ClipTool',
                f'Не удалось создать папку клипов по умолчанию. Выберите папку в настройках.\n{exc}'
            )
    icon_dir = Path(getattr(sys, '_MEIPASS', core.BASE))
    app.setWindowIcon(G.QIcon(str(icon_dir / 'cliptool.ico')))
    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        finish_splash()
        show_warning(None, 'ClipTool', 'FFmpeg не найден')
        return
    if not str(cfg.get('rec_dir') or '').strip():
        try:
            rec.recordings_dir(cfg).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            finish_splash()
            show_warning(
                None, 'ClipTool',
                f'Не удалось создать папку записей. Выберите папку в настройках.\n{exc}'
            )
    unfinished = rec.recovery.pending(rec.REC_TMP)
    w = Main(cfg, ffmpeg)
    w._unfinished = unfinished
    w.apply_theme()
    try:
        app.styleHints().colorSchemeChanged.connect(w.on_system_theme_changed)
    except Exception:
        pass
    # программу могли переустановить в другую папку: обновляем путь автозапуска
    if getattr(sys, 'frozen', False) and autostart_enabled():
        try:
            set_autostart(True)
        except OSError:
            pass
    if '--tray' not in sys.argv:
        w.show()
        C.QTimer.singleShot(0, finish_splash)
    if unfinished:
        C.QTimer.singleShot(400, w, w.offer_recovery)
    elif cfg.get('auto_update_check', True):
        C.QTimer.singleShot(1200, w, w._startup_check)
    app.exec()


if __name__ == '__main__':
    try:
        main(startup_splash)
    finally:
        if startup_splash is not None:
            startup_splash.stdin.close()
