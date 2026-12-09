import sys, os, ctypes, json, threading, time, subprocess, tempfile, winreg, hashlib, re
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

import cliptool as core
import cliptool_record as rec
import hotkeys, sound_player, updater
from engine import Engine, Hotkey, PRESETS, REC_PRESETS, AUDIO_RESTART_KEYS, VIDEO_RESTART_KEYS, HOTKEY_TITLES
from audio_buffer import list_devices

UI_FONT = 'Segoe UI'


def load_ui_font(app):
    global UI_FONT
    fonts = core.BASE / 'fonts'
    for face in ('Regular', 'SemiBold', 'Bold'):
        font_path = fonts / f'Montserrat-{face}.ttf'
        if font_path.is_file():
            G.QFontDatabase.addApplicationFont(str(font_path))
    if 'Montserrat' in G.QFontDatabase.families():
        UI_FONT = 'Montserrat'
        app.setFont(G.QFont(UI_FONT, 10))


STYLE = """
QWidget {color:#ece8f5;font:600 13px '@UI_FONT@';}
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
QToolButton#fullscreenButton {background:#8255e7;color:white;border:1px solid #9168f2;border-radius:8px;padding:7px;}
QToolButton#fullscreenButton:hover {background:#9469f4;}
QToolButton#playbackButton {background:#8255e7;border:1px solid #9168f2;border-radius:10px;padding:5px;}
QToolButton#playbackButton:hover {background:#9469f4;border-color:#a88af5;}
QToolButton#playbackButton:pressed {background:#7044d0;}
QToolButton#fullscreenClose {background:#8255e7;color:white;border:1px solid #9168f2;border-radius:10px;font-size:19px;font-weight:600;padding:0;} QToolButton#fullscreenClose:hover {background:#9469f4;border-color:#a88af5;}
QWidget#videoHostCard {padding:8px;}
QPushButton#miniPrimary {border-radius:13px;font-size:15px;font-weight:650;padding:13px;}
QLabel#miniStatus {color:#b9aecb;font-size:12px;padding:2px 0;}
QWidget#quickPanel QPushButton {min-height:20px;padding:4px 7px;border-radius:8px;}
QWidget#quickPanel QPushButton[recordAction] {min-height:20px;padding:4px 7px;border-radius:8px;}
QWidget#quickPanel QComboBox {min-height:20px;padding:4px 30px 4px 8px;border-radius:8px;}
QWidget#quickPanel QPushButton#monitorPickerButton {min-height:0;max-height:28px;padding:0 30px 0 8px;}
QWidget#quickPanel QTabBar::tab {padding:5px 16px;border-radius:7px;}
QLabel#pageTitle {font-size:25px;font-weight:700;}
QLabel {background:transparent;}
QGroupBox {background:#211c2e;border:1px solid #30283e;border-radius:14px;margin-top:18px;padding:16px;}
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
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {background:#30283f;border:1px solid #3c324e;border-radius:10px;padding:8px 12px;min-height:20px;}
QPushButton:hover,QComboBox:hover {background:#403451;border-color:#9271e8;}
QPushButton:pressed {background:#50406a;}
QPushButton:disabled {color:#766e86;}
QPushButton[accent="true"] {background:#8255e7;border-color:#9168f2;color:white;font-weight:600;}
QPushButton[accent="true"]:hover {background:#9469f4;}

QPushButton[recordAction="start"],QPushButton[recordAction="pause"],QPushButton[recordAction="stop"] {padding:8px 10px;border-radius:10px;font-weight:600;}
QWidget#settingCheckRow {min-height:28px;}
QComboBox {padding-right:34px;combobox-popup:0;}
QComboBox:on {border-color:#9271e8;background:#352b48;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;border:0;width:30px;}
QComboBox::down-arrow {image:url(@DOWN@);width:12px;height:8px;}
QComboBox[animatedArrow="true"]::down-arrow {image:none;width:0;height:0;}
QSpinBox,QDoubleSpinBox {padding-right:28px;}
QSpinBox::up-button,QDoubleSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:25px;border:0;}
QSpinBox::down-button,QDoubleSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:25px;border:0;}
QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url(@UP@);width:10px;height:7px;}
QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url(@DOWN@);width:10px;height:7px;}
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
QGroupBox,QTabWidget::pane {border-color:#ded4ee;}
QLabel#miniStatus {color:#756b86;}
QPushButton#navButton {color:#514765;text-align:left;padding:12px 14px;background:transparent;border:1px solid transparent;border-radius:10px;}
QPushButton#navButton:hover {background:#eeeaf4;border-color:#ded8e9;}
QPushButton#navButton:checked,QPushButton#navButton[navActive="true"] {background:#e8e0f7;border:1px solid #c9b8ec;color:#302044;}
QPushButton[themeChoice="true"] {padding:9px 12px;min-height:24px;background:#f0edf6;color:#292337;border:1px solid #ded8e9;}
QPushButton[themeChoice="true"]:checked {background:#8255e7;border:1px solid #8c5bea;color:#ffffff;font-weight:600;}
QFrame#libraryHeader,QFrame#quickTopCard,QFrame#libraryInfoCard,QFrame#libraryListCard,QFrame#libraryEditorCard,QWidget#videoHostCard,QFrame#libraryControlCard {background:#ffffff;border:1px solid #ded8e9;border-radius:16px;}
QPushButton[libraryAction="true"]:enabled:!hover:!pressed {background:#ffffff;}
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
QToolButton#fullscreenButton {background:#8255e7;color:white;border:1px solid #8c5bea;border-radius:8px;padding:7px;}
QToolButton#fullscreenButton:hover {background:#9469f4;}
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
QWidget#quickPanel QLabel#miniStatus {{color:{muted_text};font-size:11px;font-weight:600;}}
QWidget#quickPanel QLabel#quickBrandLabel,QWidget#quickPanel QLabel#miniStatus {{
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
    return result.replace('@UI_FONT@', UI_FONT)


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

    def hide_row_of(self, field):
        """Скрыть строку целиком (подпись и поле), например выбор монитора, когда он один."""
        r = self.getItemPosition(self.indexOf(field))[0]
        for col in (0, 1):
            item = self.itemAtPosition(r, col)
            if item is not None and item.widget() is not None:
                item.widget().setVisible(False)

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
    """Shows contextual help when hovered."""
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setObjectName('infoButton')
        self.setFixedSize(20, 20)
        self.setAccessibleName(text)
        self._tip_text = str(text)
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
        self._hover_timer.stop()
        self._tip.hide()
        super().leaveEvent(event)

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
    def __init__(self, area, top):
        super().__init__(area.viewport())
        self._area = area
        self._top = top
        self._strength = self._target_strength = 0.0
        self._transition = C.QVariantAnimation(self)
        self._transition.setDuration(140)
        self._transition.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        self._transition.valueChanged.connect(self._apply_strength)
        self.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_strength(self, strength, *, immediate=False):
        if immediate or strength > self._strength:
            self._transition.stop()
            self._target_strength = strength
            self._apply_strength(strength)
            return
        if strength != self._target_strength:
            self._target_strength = strength
            with C.QSignalBlocker(self._transition):
                self._transition.stop()
                self._transition.setStartValue(self._strength)
                self._transition.setEndValue(strength)
                self._transition.setCurrentTime(0)
            self._transition.start()
        self.update()

    def _apply_strength(self, strength):
        self._strength = strength
        self.setVisible(strength > 0)
        if strength > 0:
            self.raise_()
            self.update()

    def _gradient(self, start, middle, end):
        edge, inside = (0, self.height()) if self._top else (self.height(), 0)
        gradient = G.QLinearGradient(0, edge, 0, inside)
        gradient.setColorAt(0, start)
        gradient.setColorAt(.63, middle)
        gradient.setColorAt(1, end)
        return gradient

    def paintEvent(self, event):
        page = self._area.widget()
        if page is None:
            return

        background = W.QApplication.palette().color(G.QPalette.ColorRole.Window)
        position = page.mapFrom(self.parentWidget(), self.pos())
        source = C.QRect(position, self.size())
        ratio = self.devicePixelRatioF()
        sample = G.QImage((C.QSizeF(self.size()) * ratio).toSize(),
                          G.QImage.Format.Format_ARGB32_Premultiplied)
        sample.setDevicePixelRatio(ratio)
        sample.fill(background)
        page.render(sample, C.QPoint(), G.QRegion(source))

        mode = C.Qt.TransformationMode.SmoothTransformation
        blurred = sample.scaled(max(1, self.width() // 4), max(1, self.height() // 4), mode=mode)
        blurred = blurred.scaled(sample.size(), mode=mode)
        blurred.setDevicePixelRatio(ratio)

        painter = G.QPainter(blurred)
        painter.setCompositionMode(G.QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.fillRect(self.rect(), self._gradient(
            G.QColor(0, 0, 0, 175), G.QColor(0, 0, 0, 60), G.QColor(0, 0, 0, 0),
        ))
        painter.end()

        middle = G.QColor(background)
        middle.setAlpha(155)
        clear = G.QColor(background)
        clear.setAlpha(0)
        painter = G.QPainter(self)
        painter.setOpacity(self._strength)
        painter.drawImage(C.QPoint(), blurred)
        painter.setOpacity(min(1.0, self._strength / 0.55))
        cover = self._gradient(background, middle, clear)
        cover.setColorAt(.06, background)
        painter.fillRect(self.rect(), cover)
        painter.end()


class SettingsScrollArea(W.QScrollArea):
    def __init__(self):
        super().__init__()
        self._top_fade = SettingsEdgeFade(self, True)
        self._bottom_fade = SettingsEdgeFade(self, False)
        self.setVerticalScrollBar(AccentScrollBar(self))
        self.viewport().installEventFilter(self)
        self.verticalScrollBar().valueChanged.connect(self._layout_fades)
        self.verticalScrollBar().rangeChanged.connect(self._layout_fades)

    def eventFilter(self, obj, event):
        if obj is self.viewport() and event.type() in (
                C.QEvent.Type.Resize, C.QEvent.Type.PaletteChange, C.QEvent.Type.StyleChange):
            self._layout_fades()
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._layout_fades(immediate=True)

    def _layout_fades(self, *_, immediate=False):
        viewport = self.viewport()
        height = min(72, viewport.height() // 3)
        bar = self.verticalScrollBar()
        edges = (
            (self._top_fade, 0, bar.value() - bar.minimum()),
            (self._bottom_fade, viewport.height() - height, bar.maximum() - bar.value()),
        )
        for fade, y, distance in edges:
            fade.setGeometry(0, y, viewport.width(), height)
            strength = min(1.0, max(0.55, distance / 80.0)) if height and distance else 0.0
            fade.set_strength(strength, immediate=immediate or not self.isVisible())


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
    painter.drawRoundedRect(C.QRectF(popup.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
    painter.end()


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


class DetailCombo(W.QComboBox):
    def __init__(self, parent=None, *, tooltips=True):
        super().__init__(parent)
        self._item_tooltips = tooltips
        self.setProperty('animatedArrow', True)
        self._arrow_angle = 0.0
        self._arrow_animation = C.QVariantAnimation(self)
        self._arrow_animation.setDuration(170)
        self._arrow_animation.setEasingCurve(C.QEasingCurve.Type.InOutCubic)
        self._arrow_animation.valueChanged.connect(self._set_arrow_angle)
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
        view.setVerticalScrollBar(AccentScrollBar(view))
        self.setView(view)
        popup = view.window()
        popup.setObjectName('detailComboPopup')
        configure_rounded_dropdown(popup)
        self._popup = popup
        popup.installEventFilter(self)
        # Keep the popup compact: no empty eighth row at the bottom.
        self.setMaxVisibleItems(7)
        self.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)
        if tooltips:
            self.currentTextChanged.connect(self.setToolTip)

    def eventFilter(self, obj, event):
        if obj is getattr(self, '_popup', None):
            if event.type() == C.QEvent.Type.Paint:
                paint_dropdown_background(obj)
                return True
            if event.type() in (C.QEvent.Type.Show, C.QEvent.Type.Hide):
                animation = self._arrow_animation
                animation.stop()
                animation.setStartValue(self._arrow_angle)
                animation.setEndValue(90.0 if event.type() == C.QEvent.Type.Show else 0.0)
                animation.start()
        return super().eventFilter(obj, event)

    def _set_arrow_angle(self, angle):
        self._arrow_angle = angle
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        option = W.QStyleOptionComboBox()
        self.initStyleOption(option)
        arrow = self.style().subControlRect(
            W.QStyle.ComplexControl.CC_ComboBox, option, W.QStyle.SubControl.SC_ComboBoxArrow, self
        )
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        painter.translate(C.QRectF(arrow).center())
        painter.rotate(self._arrow_angle)
        color = G.QColor(_PICKER_ARROW_COLOR)
        if not self.isEnabled():
            color.setAlphaF(.45)
        painter.setPen(G.QPen(color, 1.7, C.Qt.PenStyle.SolidLine,
                              C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline([C.QPointF(-2, -4), C.QPointF(2, 0), C.QPointF(-2, 4)])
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
        metrics = view.fontMetrics()
        desired = max([self.width()] + [metrics.horizontalAdvance(self.itemText(i)) + 48 for i in range(self.count())])
        view.setMinimumWidth(min(desired, available))
        if self._item_tooltips:
            for i in range(self.count()):
                self.setItemData(i, self.itemText(i), C.Qt.ItemDataRole.ToolTipRole)
        super().showPopup()
        place_popup_with_gap(self, view.window())



class NumberChoice(DetailCombo):
    """Готовые значения с ручным вводом только для длительности клипа."""
    committed = C.Signal(int)

    def __init__(self, key, value, lo, hi, *, options=None):
        base = key.removeprefix('rec_')
        super().__init__(tooltips=base == 'clip_seconds')
        self.lo, self.hi = lo, hi
        options = core.VIDEO_OPTIONS[base] if options is None else options
        self.options = tuple(n for n in options if lo <= n <= hi)
        if base == 'clip_seconds':
            self.setEditable(True)
            self.setInsertPolicy(W.QComboBox.InsertPolicy.NoInsert)
            edit = self.lineEdit()
            edit.setValidator(G.QIntValidator(0, 10 ** len(str(hi)) - 1, edit))
            edit.setMaxLength(len(str(hi)))
            edit.setStyleSheet('background:transparent;border:0;padding:0;margin:0;min-height:0;')
            edit.setPlaceholderText(f'{lo}–{hi}')
            edit.editingFinished.connect(self.commit_text)
        self.setValue(value)
        self.activated.connect(self.commit)

    def setValue(self, value):
        self._value = int(value) if self.isEditable() else core.closest_video_option(value, self.options)
        options = sorted(set(self.options) | {self._value}) if self.isEditable() else self.options
        with C.QSignalBlocker(self):
            self.clear()
            for n in options:
                self.addItem(str(n), n)
            self.setCurrentIndex(self.findData(self._value))
        if self.isEditable():
            self.setToolTip(f'{self._value}  (можно ввести своё: {self.lo}–{self.hi})')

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


def recent_mp4_files(folder):
    entries = []
    for path in folder.glob('*.mp4'):
        try:
            if path.is_file():
                entries.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    return sorted(entries, key=lambda x: (x[0], x[1].name.casefold()), reverse=True)


ROOT_FOLDER_ROLE = C.Qt.ItemDataRole.UserRole + 1


class LibraryItemDelegate(W.QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        view = self.parent()
        if index == view.drop_index:
            painter.save()
            painter.setBrush(C.Qt.BrushStyle.NoBrush)
            painter.setPen(G.QPen(G.QColor('#9e79ed'), 2))
            painter.drawRoundedRect(option.rect.adjusted(1, 1, -2, -2), 5, 5)
            painter.restore()
        if index.data(ROOT_FOLDER_ROLE):
            return
        if index == view.hover_index or option.state & W.QStyle.StateFlag.State_Selected:
            rect = view.delete_rect(option.rect)
            color = G.QColor(_PICKER_ARROW_COLOR)
            if rect.contains(view.viewport().mapFromGlobal(G.QCursor.pos())):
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


class DragList(W.QListWidget):
    deleteRequested = C.Signal(object)
    pathsDropped = C.Signal(list, object)
    focused = C.Signal()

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
        self.hover_index = C.QPersistentModelIndex()
        self.drop_index = C.QPersistentModelIndex()
        self._delete_press = C.QPersistentModelIndex()
        self._drag_scroll = C.QTimer(self)
        self._drag_scroll.setInterval(55)
        self._drag_scroll.timeout.connect(self._scroll_during_drag)
        self.setItemDelegate(LibraryItemDelegate(self))
        bar = self.verticalScrollBar()
        self._wheel_scroll = C.QPropertyAnimation(bar, b'value', self)
        self._wheel_scroll.setDuration(145)
        self._wheel_scroll.setEasingCurve(C.QEasingCurve.Type.OutCubic)
        bar.valueChanged.connect(self._update_hover)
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
        origin = animation.endValue() if running else bar.value()
        target = max(bar.minimum(), min(origin - round(delta * step / 120), bar.maximum()))
        if target != origin:
            animation.stop()
            animation.setStartValue(bar.value())
            animation.setEndValue(target)
            animation.start()
        event.accept()

    @staticmethod
    def delete_rect(row):
        return C.QRect(row.right() - 29, row.center().y() - 12, 24, 24)

    def _delete_at(self, pos):
        item = self.itemAt(pos)
        if item and not item.data(ROOT_FOLDER_ROLE) and self.delete_rect(self.visualItemRect(item)).contains(pos):
            return item
        return None

    def _update_hover(self, *_):
        viewport = self.viewport()
        index = self.indexAt(viewport.mapFromGlobal(G.QCursor.pos())) if viewport.underMouse() else C.QModelIndex()
        self.hover_index = C.QPersistentModelIndex(index)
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
            self.viewport().update()
        elif event.type() in (C.QEvent.Type.MouseMove, C.QEvent.Type.ToolTip):
            pos = event.position().toPoint() if event.type() == C.QEvent.Type.MouseMove else event.pos()
            self.hover_index = C.QPersistentModelIndex(self.indexAt(pos))
            self.viewport().update()
            if event.type() == C.QEvent.Type.ToolTip and self._delete_at(pos):
                W.QToolTip.showText(event.globalPos(), 'Удалить', self.viewport())
                return True
        return super().viewportEvent(event)

    def mousePressEvent(self, event):
        self._wheel_scroll.stop()
        pos = event.position().toPoint()
        if (event.button() == C.Qt.MouseButton.LeftButton
                and event.modifiers() == C.Qt.KeyboardModifier.NoModifier
                and self._delete_at(pos)):
            self._delete_press = C.QPersistentModelIndex(self.indexAt(pos))
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        self._wheel_scroll.stop()
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._delete_press.isValid() and event.button() == C.Qt.MouseButton.LeftButton:
            index = self._delete_press
            self._delete_press = C.QPersistentModelIndex()
            pos = event.position().toPoint()
            item = self._delete_at(pos)
            if index == self.indexAt(pos) and item:
                self.deleteRequested.emit(item)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == C.Qt.MouseButton.LeftButton and self._delete_at(event.position().toPoint()):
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
        target = self.indexAt(pos)
        self.drop_index = C.QPersistentModelIndex(target)
        self.viewport().update()
        if self._scroll_direction(pos):
            if not self._drag_scroll.isActive():
                self._drag_scroll.start()
        else:
            self._drag_scroll.stop()
        if target.isValid():
            self.dragEnterEvent(event)
        else:
            event.ignore()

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
        if item is None or not isinstance(event.source(), DragList) or not event.mimeData().hasUrls():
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
        self._value = max(self._min, min(self._value, self._max))
        self._low = max(self._min, min(self._low, self._max))
        self._high = max(self._low, min(self._high, self._max))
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
        # Бегунок всегда находится внутри выбранного диапазона обрезки.
        self.setValue(max(self._low, min(self._value, self._high)))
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
        # Треугольники находятся над дорожкой. Их верхняя зона захвата
        # отделена по высоте от круглого бегунка, даже когда тот у самой границы.
        near_y = abs(y - cy) <= self.HANDLE_H / 2 + 8
        marker_dx = self.HIT_W / 2 + 2
        if near_y and y < cy - 4:
            if abs(x - lx) <= marker_dx:
                return 'low'
            if abs(x - hx) <= marker_dx:
                return 'high'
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
        w = self.HANDLE_W

        # дорожка: вне обрезки приглушённая, внутри фиолетовая
        p.setPen(C.Qt.PenStyle.NoPen)
        p.setBrush(self.palette().color(G.QPalette.ColorRole.Mid))
        p.drawRoundedRect(g, 3, 3)
        if not self.isEnabled():
            return
        if hx > lx:
            p.setBrush(G.QColor('#8255e7'))
            p.drawRoundedRect(C.QRectF(lx, g.top(), hx - lx, g.height()), 3, 3)

        # Фиолетовые треугольные указатели границ обрезки.
        # Линия под маркерами контрастирует с текущей темой:
        # светлая на тёмном фоне и тёмная на светлом.
        window_color = self.palette().color(G.QPalette.ColorRole.Window)
        line_color = (G.QColor('#292337') if window_color.lightness() > 128
                      else G.QColor('#f2eef8'))
        p.setPen(G.QPen(line_color, 1.0))
        p.drawLine(C.QPointF(lx, cy - 7), C.QPointF(lx, cy + 8))
        p.drawLine(C.QPointF(hx, cy - 7), C.QPointF(hx, cy + 8))

        # Небольшое скругление всех трёх углов без изменения размеров
        # и координат маркера (зона перетаскивания остаётся прежней).
        p.setPen(C.Qt.PenStyle.NoPen)
        p.setBrush(G.QColor('#925ff0'))
        for mx in (lx, hx):
            left, right = mx - 7.0, mx + 7.0
            top, bottom = cy - 17.0, cy - 7.0
            radius = 1.35
            triangle = G.QPainterPath()
            triangle.moveTo(left + radius, top)
            triangle.lineTo(right - radius, top)
            triangle.quadTo(right, top, right - 0.35, top + radius)
            triangle.lineTo(mx + 0.9, bottom - radius)
            triangle.quadTo(mx, bottom + 0.2, mx - 0.9, bottom - radius)
            triangle.lineTo(left + 0.35, top + radius)
            triangle.quadTo(left, top, left + radius, top)
            triangle.closeSubpath()
            p.drawPath(triangle)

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
        self._image = image.copy() if image is not None and not image.isNull() else G.QImage()
        self.update()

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

    def zoom_step(self, direction):
        if not self.fullscreen:
            return
        self.zoom = max(1.0, min(4.0, self.zoom * (1.15 if direction > 0 else 1 / 1.15)))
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
        if step:
            self.zoom_step(1 if step > 0 else -1)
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
    ready = C.Signal(int, object, str)  # token, QImage | None, error text


class FirstFrameCache:
    """JPEG cache of first frames, keyed by path + size + mtime.

    A cache hit costs one small file read (~10-30 ms) instead of an FFmpeg
    process. Editing/trimming a clip changes size/mtime, so stale frames are
    never shown. Full resolution is kept on purpose: the crop overlay takes
    its native size from the image."""
    MAX_FILES = 300

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else Path(tempfile.gettempdir()) / 'cliptool_first_frames'

    def _file(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        raw = f'{os.path.normcase(str(path))}|{st.st_size}|{st.st_mtime_ns}'
        digest = hashlib.sha1(raw.encode('utf-8', 'surrogatepass')).hexdigest()[:24]
        return self.folder / f'{digest}.jpg'

    def has(self, path):
        f = self._file(path)
        return f is not None and f.is_file()

    def load(self, path):
        f = self._file(path)
        if f is None or not f.is_file():
            return None
        image = G.QImage(str(f))
        return None if image.isNull() else image

    def store(self, path, image):
        f = self._file(path)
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
            files = sorted(self.folder.glob('*.jpg'), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in files[self.MAX_FILES:]:
                old.unlink(missing_ok=True)
            for tmp in self.folder.glob('*.tmp'):
                if time.time() - tmp.stat().st_mtime > 60:
                    tmp.unlink(missing_ok=True)
        except OSError:
            pass


def grab_first_frame(ffmpeg, path, process, flags):
    """First video frame as QImage via one FFmpeg process, through a pipe.

    Returns (image | None, error text). PPM is uncompressed, so there is no PNG
    encode/decode, no temp folder and no file round-trip."""
    cmd = [
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-threads', '1', '-i', str(path),
        '-map', '0:v:0', '-frames:v', '1', '-an', '-sn',
        '-f', 'image2pipe', '-vcodec', 'ppm', '-'
    ]
    result = process.run(cmd, flags)
    if result is None:
        return None, ''
    returncode, stdout, stderr = result
    if returncode == 0 and stdout:
        image = G.QImage.fromData(stdout)
        if not image.isNull():
            return image, ''
    detail = stderr.decode('utf-8', errors='replace').strip()
    return None, (detail.splitlines()[-1] if detail else f'FFmpeg завершился с кодом {returncode}')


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

    def run(self, cmd, flags):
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
                stdout, stderr = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                self._kill(process)
                process.communicate()
                raise
            finally:
                with self._lock:
                    self._process = None
        return process.returncode, stdout, stderr


class TrimJobBus(C.QObject):
    finished = C.Signal(bool, str, str, str)  # success, output path, error text, pending replacement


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


def set_warning_icon(dialog):
    if hasattr(dialog, 'setOption'):
        dialog.setOption(W.QMessageBox.Option.DontUseNativeDialog)
    dialog.setIconPixmap(warning_pixmap(device_pixel_ratio=dialog.devicePixelRatioF()))


def show_warning(parent, title, text, *, icon=W.QMessageBox.Icon.Warning):
    dialog = W.QMessageBox(icon, title, text, W.QMessageBox.StandardButton.Ok, parent)
    set_warning_icon(dialog)
    return dialog.exec()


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
        from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

        super().__init__()
        self.setObjectName('library')
        self.owner = owner
        self._closed = False
        self._preview_process = None
        self._preview_process_token = None
        self._preview_jobs = 0  # running first-frame threads (cancelled ones included)
        self._preview_pending = None
        self._frame_cache = FirstFrameCache()
        self._prefetch_process = None
        threading.Thread(target=self._frame_cache.prune, name='ClipTool-frame-cache', daemon=True).start()
        self._preview_timer = C.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._preview_timeout)
        self._prefetch_timer = C.QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.setInterval(400)
        self._prefetch_timer.timeout.connect(self._run_prefetch)
        self._selection_token = 0
        self._trim_in_progress = False
        self._trim_job_bus = TrimJobBus(self)
        self._trim_job_bus.finished.connect(self._trim_job_finished)
        self._still_frame_bus = StillFrameBus(self)
        self._still_frame_bus.ready.connect(self._still_frame_ready)
        self.setWindowTitle('ClipTool — Библиотека')
        self.resize(1180, 760)
        geometry, mode, volume = owner.library_state
        if geometry:
            self.restoreGeometry(geometry)
        self.path = None
        self._active_list = None
        self._open_folder = None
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
        self.folders.setAcceptDrops(True)
        self.folders.viewport().setAcceptDrops(True)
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

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(volume / 100)
        # The video item owns the actual playback surface; the still PNG is shown
        # only when the preview page is selected, never as an overlay.
        self.player.setVideoOutput(self.video_widget)
        self.video_widget.videoSink().videoFrameChanged.connect(self._receive_preview_frame)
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
        self.seek = TrimSeekBar()
        self.seek.rangeChanged.connect(self._trim_from_slider)
        self.seek.handlePressed.connect(self._begin_trim_preview)
        self.seek.handleMoved.connect(self._trim_preview)
        self.seek.handleReleased.connect(self._end_trim_preview)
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
        self._reserve_time_label(0)
        ctrl.addWidget(self.time_label)
        self.trim_info = W.QLabel('')
        self.trim_info.setProperty('themeRole', 'muted')
        self.trim_info.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Preferred)
        ctrl.addWidget(self.trim_info, 1)
        vol = W.QSlider(C.Qt.Orientation.Horizontal)
        vol.setRange(0, 100)
        vol.setValue(volume)
        vol.valueChanged.connect(lambda n: self.audio.setVolume(n / 100))
        ctrl.addWidget(W.QLabel('Громкость'))
        vol.setFixedWidth(110)
        ctrl.addWidget(vol)
        volume_label = W.QLabel(f'{volume}%')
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
        form = W.QGridLayout()
        self.name = W.QLineEdit()
        form.addWidget(W.QLabel('Имя'), 0, 0)
        form.addWidget(self.name, 0, 1, 1, 3)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        trim_layout.addLayout(form)

        row = W.QHBoxLayout()
        row.setSpacing(6)
        trim_layout.addLayout(row)
        self.save_button = W.QPushButton('Сохранить')
        self.save_button.setToolTip('Применить обрезку к текущему файлу, сохранив его имя')
        self.save_button.clicked.connect(lambda: self.trim_clip(replace_original=True))
        row.addWidget(self.save_button)
        self.copy_button = W.QPushButton('Сохранить как новое')
        self.copy_button.setToolTip('Создать копию с выбранной длиной, областью кадра и именем')
        self.copy_button.clicked.connect(self.trim_clip)
        row.addWidget(self.copy_button)
        self.rename_button = W.QPushButton('Переименовать')
        self.rename_button.clicked.connect(self.rename)
        row.addWidget(self.rename_button)
        self.delete_button = W.QPushButton('Удалить')
        self.delete_button.clicked.connect(self._delete_current)
        row.addWidget(self.delete_button)
        for button in (self.save_button, self.copy_button, self.rename_button, self.delete_button):
            button.setProperty('libraryAction', True)

        rl.addWidget(trim_box)
        split.addWidget(right)
        split.setSizes([220, 270, 690])
        for index in range(1, split.count()):
            handle = split.handle(index)
            handle.setEnabled(False)
            handle.setCursor(C.Qt.CursorShape.ArrowCursor)

        self.mode.setCurrentIndex(mode)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.folders.currentItemChanged.connect(self._sync_folder)
        self.folders.itemSelectionChanged.connect(self._sync_folder)
        self.files.currentItemChanged.connect(self._sync_clip)
        self.files.itemSelectionChanged.connect(self._sync_clip)
        self.folders.pathsDropped.connect(self._move_paths)
        for view in (self.folders, self.files):
            view.deleteRequested.connect(self._delete_item)
            view.focused.connect(lambda view=view: self._activate_list(view))
            view.itemPressed.connect(lambda _, view=view: self._activate_list(view))
        self.folders.itemDoubleClicked.connect(self.reveal_folder)
        self.files.itemDoubleClicked.connect(self.reveal_file)
        self._folder_watcher = C.QFileSystemWatcher(self)
        self._folder_refresh_timer = C.QTimer(self)
        self._folder_refresh_timer.setSingleShot(True)
        self._folder_refresh_timer.setInterval(150)
        self._folder_refresh_timer.timeout.connect(self._refresh_from_disk)
        self._folder_watcher.directoryChanged.connect(lambda _: self._folder_refresh_timer.start())
        self._library_dirs = set()
        W.QApplication.instance().installEventFilter(self)
        self.refresh()
        self._open_anim = fade_in_widget(self, 220)

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def eventFilter(self, obj, event):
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

    def _play_state_changed(self, state):
        if self._priming_first_frame:
            return
        playing = state == self.player.PlaybackState.PlayingState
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
            self.player.play()
        else:
            self._show_frame_preview()
        self._resume_after_seek = False

    def _begin_trim_preview(self, ms):
        # Крутим палочку обрезки: пауза и показ кадра под ней. Шарик перемотки не двигается.
        if self._priming_first_frame:
            self._stop_preview_priming()
        self._resume_after_seek = self.player.playbackState() == self.player.PlaybackState.PlayingState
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
        # Отпустили палочку: видео возвращается туда, где стоит шарик.
        self._seek_timer.stop()
        self._pending_seek_position = self.seek.value()
        self._last_applied_seek_position = -1
        self._apply_pending_seek()
        if self._resume_after_seek:
            self.player.play()
        else:
            self._show_frame_preview()
        self._resume_after_seek = False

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
        if not self._priming_first_frame:
            if self._last_applied_seek_position >= 0:
                self._show_frame_preview()
            return
        image = frame.toImage()
        if not image.isNull():
            self._stop_preview_priming()
            self._set_preview_image(image)
            if self._preview_pending is not None:
                self._preview_timer.stop()
                self._start_pending_preview(image)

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
        self.full_button.show()
        self.full_close.hide()
        self.video_viewport.set_fullscreen(False)
        if self._saved_split_sizes:
            self.split.setSizes(self._saved_split_sizes)
        C.QTimer.singleShot(0, self._update_crop_rect)

    def _refresh_from_disk(self):
        if not self._closed:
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

    def refresh(self, *_, folder=None, preserve_selection=False):
        recordings = rec.recordings_dir(self.owner.cfg).resolve()
        showing_recordings = bool(self.mode.currentIndex())
        base = recordings if showing_recordings else Path(self.owner.cfg['save_dir']).resolve()
        selected = {self._item_path(item) for item in self.folders.selectedItems()} if preserve_selection else set()
        watched = set()
        # If the configured folder does not yet exist, notice when it is created.
        parent = base
        while not parent.is_dir() and parent != parent.parent:
            parent = parent.parent
        if parent.is_dir():
            watched.add(str(parent))
        if not preserve_selection:
            self.select(None)
        with C.QSignalBlocker(self.folders):
            self.folders.clear()
            preferred = None
            for directory, subdirs, _ in os.walk(base):
                watched.add(directory)
                parent = Path(directory)
                descendants = []
                for name in sorted(subdirs, key=str.casefold):
                    path = parent / name
                    try:
                        attributes = getattr(path.lstat(), 'st_file_attributes', 0)
                        link = path.is_symlink() or bool(attributes & FILE_ATTRIBUTE_REPARSE_POINT)
                        if not showing_recordings and (path.resolve() if link else path) == recordings:
                            continue
                        # Legacy replay exports stage a single clip here before publishing it.
                        if (not showing_recordings and not link
                                and re.fullmatch(r'cliptool_[a-z0-9_]{8}', name)
                                and all(entry.name == 'clip.mp4' for entry in path.iterdir())):
                            continue
                    except (OSError, RuntimeError):
                        continue
                    item = W.QListWidgetItem(str(path.relative_to(base)))
                    item.setData(C.Qt.ItemDataRole.UserRole, str(path))
                    self.folders.addItem(item)
                    if path == folder:
                        preferred = item
                    # Keep aliases available without recursing through them.
                    if not link:
                        descendants.append(name)
                subdirs[:] = descendants
            try:
                has_root_videos = any(path.is_file() for path in base.glob('*.mp4'))
            except OSError:
                has_root_videos = False
            if has_root_videos:
                item = W.QListWidgetItem('Основная папка')
                item.setData(C.Qt.ItemDataRole.UserRole, str(base))
                item.setData(ROOT_FOLDER_ROLE, True)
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
        self.load_files(self.folders.currentItem(), preserve_selection=preserve_selection)

    def load_files(self, item, *_, preserve_selection=False):
        folder = self._item_path(item)
        preserve_selection = preserve_selection and folder == self._open_folder
        selected = {self._item_path(clip) for clip in self.files.selectedItems()} if preserve_selection else set()
        current = self._item_path(self.files.currentItem()) if preserve_selection else None
        self._open_folder = folder
        changed = recent_mp4_files(folder) if folder is not None else []
        with C.QSignalBlocker(self.files):
            self.files.clear()
            preferred = None
            for _, path in changed:
                clip = W.QListWidgetItem(path.stem)
                clip.setData(C.Qt.ItemDataRole.UserRole, str(path))
                self.files.addItem(clip)
                if path == current:
                    preferred = clip
                if path in selected:
                    clip.setSelected(True)
            if preferred is not None:
                self.files.setCurrentItem(preferred, C.QItemSelectionModel.SelectionFlag.NoUpdate)
            elif not self.files.selectedItems():
                self.files.setCurrentRow(0)
        if preserve_selection:
            self._sync_clip()
        else:
            self.select(self.files.currentItem())
            self._update_actions()
        self._watch_library_dirs()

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
        item = self._delete_target()
        self.delete_button.setEnabled(item is not None and not self._trim_in_progress)
        self.delete_button.setAccessibleDescription(
            f'Удалить «{item.text()}»' if item else 'Выберите один клип или папку')

    def _delete_target(self):
        selected = self._active_list.selectedItems()
        return selected[0] if len(selected) == 1 and not selected[0].data(ROOT_FOLDER_ROLE) else None

    def _delete_current(self):
        self._delete_item(self._delete_target())

    def _delete_item(self, item):
        if item is None or item.data(ROOT_FOLDER_ROLE) or self._trim_in_progress:
            return
        path = self._item_path(item)
        is_folder = item.listWidget() is self.folders
        if is_folder:
            yes = W.QMessageBox.StandardButton.Yes
            no = W.QMessageBox.StandardButton.No
            dialog = W.QMessageBox(W.QMessageBox.Icon.Question, 'Удаление папки',
                                   'Вы точно хотите удалить целую папку?', yes | no, self)
            set_warning_icon(dialog)
            dialog.setInformativeText(path.name)
            dialog.button(yes).setText('Да')
            dialog.button(no).setText('Нет')
            dialog.setDefaultButton(no)
            dialog.setEscapeButton(no)
            if dialog.exec() != yes or self._trim_in_progress:
                return

        if self.path and (self.path == path or (is_folder and path in self.path.parents)):
            self.select(None)
        entry = C.QFile(str(path))
        if not entry.moveToTrash():
            self._sync_clip()
            show_warning(self, 'ClipTool', f'Не удалось переместить «{path.name}» в корзину: {entry.errorString()}')
            return
        if is_folder:
            folder = self._open_folder
            if folder and (folder == path or path in folder.parents):
                folder = path.parent
            self.refresh(folder=folder)
        else:
            self.load_files(self.folders.currentItem())

    def _move_paths(self, paths, folder):
        if self._trim_in_progress:
            show_warning(self, 'ClipTool', 'Дождитесь сохранения клипа перед переносом.')
            return
        selected = set(paths)
        # Moving a parent directory carries along any of its selected subfolders.
        sources = [path for path in dict.fromkeys(paths)
                   if selected.isdisjoint(path.parents) and path.parent != folder]
        errors = []
        destinations = set()
        resolved_folder = folder.resolve()
        for path in sources:
            destination = folder / path.name
            if path == resolved_folder or path in resolved_folder.parents:
                errors.append(f'{path.name} — папку нельзя перенести в неё же или в её подпапку.')
            elif destination in destinations or os.path.lexists(destination):
                errors.append(f'{path.name} — в папке назначения уже есть такой объект.')
            destinations.add(destination)
        if not folder.is_dir():
            errors.append('Папка назначения больше не существует.')
        if errors:
            show_warning(self, 'Перенос', '\n'.join(errors))
            return
        if not sources:
            return
        if self.path and any(self.path == path or path in self.path.parents for path in sources):
            self.select(None)
        moved = False
        for path in sources:
            try:
                destination = folder / path.name
                if os.path.lexists(destination):
                    raise FileExistsError('В папке назначения уже есть такой объект.')
                path.rename(destination)
                moved = True
            except OSError as exc:
                errors.append(f'{path.name} — {exc.strerror or exc}')
        if moved:
            self.refresh(folder=folder)
        else:
            self._sync_clip()
        if errors:
            show_warning(self, 'Не удалось перенести', '\n'.join(errors))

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

    def select(self, item, *_):
        # Selection displays a single still frame. A cold selection lets the
        # already loaded player deliver one muted frame before using FFmpeg.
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
        self.player.setSource(C.QUrl())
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
            return

        self.path = Path(item.data(C.Qt.ItemDataRole.UserRole))
        selected_path = self.path
        self.title.setText(selected_path.name)
        self.title.setToolTip(selected_path.name)
        self.name.setText(selected_path.stem)
        self._position_changed(0)
        self.player.setSource(C.QUrl.fromLocalFile(str(selected_path)))

        self._preview_pending = (self._selection_token, selected_path)
        if self._frame_cache.has(selected_path):
            self._start_pending_preview()
        else:
            self._preview_timer.start(30)  # debounce for held arrow keys

    def _preview_timeout(self):
        if self._preview_pending is None or self._closed:
            return
        if self._priming_first_frame:
            self._stop_preview_priming()
        elif (self._preview_timer.interval() == 30 and not self._has_started_playback
              and self._last_applied_seek_position < 0
              and self.player.mediaStatus() != self.player.MediaStatus.InvalidMedia):
            self._preview_timer.start(180)
            self._priming_first_frame = True
            self.player.play()
            return
        self._start_pending_preview()

    def _start_pending_preview(self, first_frame=None):
        # No waiting for the previous job: it was already cancelled in select(),
        # and its late result is dropped by the token check.
        if self._closed or self._preview_pending is None:
            return
        token, selected_path = self._preview_pending
        self._preview_pending = None
        process = StillFrameProcess()
        self._preview_process = process
        self._preview_process_token = token
        self._preview_jobs += 1
        ffmpeg = self.owner.ffmpeg
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)  # the user is waiting: normal priority
        result_signal = self._still_frame_bus.ready
        cache = self._frame_cache

        def decode_first_frame():
            image, error = None, ''
            try:
                if first_frame is not None:
                    image = first_frame
                    if not process.cancelled:
                        cache.store(selected_path, image)
                else:
                    image = cache.load(selected_path)
                    if image is None:
                        image, error = grab_first_frame(ffmpeg, selected_path, process, flags)
                        if image is not None and not process.cancelled:
                            cache.store(selected_path, image)
            except Exception as exc:
                image, error = None, str(exc)
            result_signal.emit(token, image, error)

        threading.Thread(target=decode_first_frame, name='ClipTool-first-frame', daemon=True).start()

    def _still_frame_ready(self, token, image, error=''):
        self._preview_jobs = max(0, self._preview_jobs - 1)
        if token == self._preview_process_token:
            self._preview_process = None
        if self._closed:
            self._release_if_closed()
            return
        if token != self._selection_token or self.path is None:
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
            self._set_preview_image(image)
        self._prefetch_timer.start()

    def _stop_prefetch(self):
        self._prefetch_timer.stop()
        if self._prefetch_process is not None:
            self._prefetch_process.cancel()
            self._prefetch_process = None

    def _run_prefetch(self):
        """Warm the cache for the clips next to the selected one (low priority, one at a time)."""
        if self._closed or self.path is None or self._trim_in_progress:
            return
        if self.player.playbackState() == self.player.PlaybackState.PlayingState:
            return
        row = self.files.currentRow()
        if row < 0:
            return
        paths = []
        for offset in (1, -1, 2, -2, 3):
            item = self.files.item(row + offset) if 0 <= row + offset < self.files.count() else None
            if item is not None:
                path = Path(item.data(C.Qt.ItemDataRole.UserRole))
                if not self._frame_cache.has(path):
                    paths.append(path)
        if not paths:
            return
        self._stop_prefetch()
        process = StillFrameProcess()
        self._prefetch_process = process
        ffmpeg = self.owner.ffmpeg
        flags = (getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                 | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        cache = self._frame_cache

        def work():
            for path in paths:
                if process.cancelled:
                    return
                try:
                    image, _ = grab_first_frame(ffmpeg, path, process, flags)
                    if image is not None and not process.cancelled:
                        cache.store(path, image)
                except Exception:
                    return

        threading.Thread(target=work, name='ClipTool-prefetch', daemon=True).start()

    def _set_preview_image(self, image):
        self.preview_layer.set_image(image)
        self._preview_has_frame = True
        self.crop_overlay.set_native_size(image.width(), image.height())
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
        if self.path is None or self._priming_first_frame or self.seek.isSliderDown():
            return
        with C.QSignalBlocker(self.seek):
            self.seek.setValue(pos)
        dur = max(0, self.player.duration())
        self.time_label.setText(f'{pos/1000:.1f} / {dur/1000:.1f} сек')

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
            self.trim_info.setText(f'Обрезка: {low_ms/1000:.2f} – {high_ms/1000:.2f} сек')

    def _trim_from_slider(self, low_ms, high_ms):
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
        # Replay from the selected trim start, not the original file start.
        if (self.player.mediaStatus() == self.player.MediaStatus.EndOfMedia
                or (duration > 0 and self.player.position() >= duration - 80)):
            pos = self.seek.values()[0]
            self._pending_seek_position = pos
            self._last_applied_seek_position = -1
            with C.QSignalBlocker(self.seek):
                self.seek.setValue(pos)
            self.time_label.setText(f'{pos/1000:.1f} / {duration/1000:.1f} сек')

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
            return show_warning(self, 'ClipTool', 'Файл уже существует')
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
            show_warning(self, 'ClipTool', str(e))

    def _trim_job_finished(self, success, output_path, error_text, pending_replacement):
        """Release the Windows media handle before replacing the original."""
        if pending_replacement:
            tmp = Path(pending_replacement)
            out = Path(output_path)
            selected = self.path == out
            if selected:
                self.player.stop()
                self.player.setSource(C.QUrl())
            try:
                os.replace(tmp, out)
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
        if success:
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
        # Qt can report duration a few milliseconds differently from FFmpeg.
        time_changed = low_ms > 50 or high_ms < duration_ms - 50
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
        if typed.lower().endswith('.mp4'):
            typed = typed[:-4].strip()
        safe_typed = core.safe_name(typed) if typed else ''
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

        if replace_original:
            out = src
        elif name_changed:
            out = src.with_name(safe_typed + '.mp4')
            if out.resolve() == src.resolve():
                show_warning(self, 'Обрезка клипа', 'Укажите другое имя для копии.')
                return
            if out.exists():
                show_warning(
                    self, 'Обрезка клипа',
                    'Файл с таким именем уже существует. Введите другое имя.'
                )
                return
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
            fd, tmp_name = tempfile.mkstemp(prefix=f'.{out.stem}_cliptool_', suffix='.tmp', dir=str(out.parent))
            os.close(fd)
            tmp = Path(tmp_name)
        except OSError as exc:
            show_warning(self, 'Обрезка клипа', f'Не удалось подготовить временный файл: {exc}')
            return

        ffmpeg = self.owner.ffmpeg
        cfg = dict(self.owner.cfg)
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
                    # Re-encode edited clips for frame-accurate cuts and reliable A/V sync.
                    # The optional audio map also supports clips without an audio stream.
                    cmd += ['-map', '0:v:0', '-map', '0:a?', '-sn', '-dn']
                    if crop_values:
                        x, y, w, h = crop_values
                        cmd += ['-vf', f'crop={w}:{h}:{x}:{y}']
                    cmd += [
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
                        '-map_metadata', '0', '-movflags', '+faststart'
                    ]
                else:
                    # Name-only copy: do not recompress the video or audio.
                    cmd += ['-map', '0', '-c', 'copy', '-map_metadata', '0', '-movflags', '+faststart']

                cmd += ['-f', 'mp4', str(tmp)]
                result = subprocess.run(
                    cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                    creationflags=core.capture_flags(cfg)
                )
                if result.returncode != 0 or not tmp.is_file() or tmp.stat().st_size <= 0:
                    details = (result.stderr or result.stdout or '').strip()
                    error = details.splitlines()[-1] if details else f'FFmpeg завершился с кодом {result.returncode}.'
                    raise RuntimeError(error)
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
                    success, str(out) if success else '', error, pending_replacement
                )

        threading.Thread(target=work, name='ClipTool-trim', daemon=True).start()

    def _release_if_closed(self):
        if (self._closed and self.owner.library is self
                and not (self._trim_in_progress or self._preview_jobs > 0)):
            W.QApplication.instance().removeEventFilter(self)
            self.player.setVideoOutput(None)
            self.player.setAudioOutput(None)
            self.owner.library = None
            self.deleteLater()

    def closeEvent(self, e):
        self._closed = True
        self._folder_refresh_timer.stop()
        watching = self._folder_watcher.directories()
        if watching:
            self._folder_watcher.removePaths(watching)
        self._seek_timer.stop()
        self._prime_timeout.stop()
        self._preview_timer.stop()
        self._stop_prefetch()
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
        self.player.setSource(C.QUrl())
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
            self._menu.popup(self.mapToGlobal(C.QPoint(0, self.height())))
            place_popup_with_gap(self, self._menu)

    def paintEvent(self, event):
        # Фон, рамка и текст рисуются обычным стилем (как у остальных списков),
        # поверх добавляется только стрелка ровно там же, где у QComboBox.
        super().paintEvent(event)
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing, True)
        # Центр стрелки в 30-пиксельной области внутри правой рамки.
        painter.translate(self.width() - 16.0, self.height() / 2)
        painter.rotate(self._arrow_angle)
        color = G.QColor(_PICKER_ARROW_COLOR)
        if not self.isEnabled():
            color.setAlpha(110)
        pen = G.QPen(color, 1.7, C.Qt.PenStyle.SolidLine, C.Qt.PenCapStyle.RoundCap, C.Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline([C.QPointF(-2, -4), C.QPointF(2, 0), C.QPointF(-2, 4)])
        painter.end()


class MonitorPickerMenu(W.QMenu):
    def __init__(self, button):
        super().__init__(button)
        self.setObjectName('monitorPickerMenu')
        configure_rounded_dropdown(self)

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

    def __init__(self, value="0", parent=None, *, height=38):
        super().__init__(parent)
        self._value = str(value or "0")
        self.button = MonitorPickerButton(self)
        self.setFixedHeight(height)
        self.button.setFixedHeight(height)
        self.menu = MonitorPickerMenu(self.button)
        self.menu.setMinimumWidth(270)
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
        for name, idx in available:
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
            col.addWidget(row)
            self._boxes[idx] = box
        host = container
        if len(available) > self.MAX_VISIBLE_ROWS:
            # мониторов много: список с прокруткой, чтобы меню не вылезало за экран
            host = W.QScrollArea()
            host.setWidgetResizable(True)
            host.setFrameShape(W.QFrame.Shape.NoFrame)
            host.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            host.setFixedHeight(40 * self.MAX_VISIBLE_ROWS + 4)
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
        if count == 1:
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
    """Draggable topmost replay indicator with configurable corner, monitor, size and color."""
    positionChanged = C.Signal(int, int, str)
    MAX_TRANSPARENCY = 90

    def __init__(self, parent=None):
        super().__init__(parent, C.Qt.WindowType.Tool | C.Qt.WindowType.FramelessWindowHint |
                         C.Qt.WindowType.WindowStaysOnTopHint | C.Qt.WindowType.NoDropShadowWindowHint)
        self._enabled = True
        self._active = True
        self._size = 34
        self._color = 'white'
        self._transparency = 0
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

    def set_transparency(self, percent):
        percent = max(0, min(self.MAX_TRANSPARENCY, int(percent)))
        if percent != self._transparency:
            self._transparency = percent
            self.setWindowOpacity(1.0 - percent / 100)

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
        color = str(cfg.get('indicator_color', 'white'))
        color_changed = color != self._color
        self._color = color
        self.set_transparency(cfg.get('indicator_transparency', 0))
        self.set_locked(bool(cfg.get('indicator_locked', False)))
        self.set_size(cfg.get('indicator_size', 34), animate=True)
        if not visible or not enabled:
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
        elif color_changed:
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
        p.setPen(G.QPen(inner_edge, max(1.4, s * .045)))
        p.setBrush(base)
        p.drawEllipse(inner)



class HotkeyField(W.QGroupBox):
    def __init__(self, owner, key, title):
        super().__init__(title)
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
        self.bar.setVisible(not error)
        if error:
            self.alert_icon.setPixmap(warning_pixmap(device_pixel_ratio=screen.devicePixelRatio()))
        self.alert_icon.setVisible(error)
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
            if ms is None:
                self.setWindowOpacity(1.0)
            else:
                C.QTimer.singleShot(40, lambda: self.setWindowOpacity(1.0))
        if ms is not None:
            self.timer.start(ms)


class RoundedPopup(W.QWidget):
    """Всплывающая панель трея с настоящими скруглёнными углами."""
    def __init__(self, theme='dark'):
        super().__init__(None, C.Qt.WindowType.Popup | C.Qt.WindowType.FramelessWindowHint
                         | C.Qt.WindowType.NoDropShadowWindowHint)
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
        fill = G.QLinearGradient(0, 0, self.width(), self.height())
        fill.setColorAt(0, G.QColor('#413157' if self._bg == '#15121e' else '#faf7ff'))
        fill.setColorAt(.4, G.QColor(self._bg))
        fill.setColorAt(1, G.QColor(self._bg))
        painter.setBrush(G.QBrush(fill))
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


SETTINGS_CONTROL_HEIGHT = 38
QUICK_CONTROL_HEIGHT = 30


class ReplayToggle(W.QCheckBox):
    def __init__(self, text=''):
        super().__init__(text)
        self.setObjectName('replayToggle')
        self.setCursor(C.Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        option = W.QStyleOptionButton()
        self.initStyleOption(option)
        indicator = self.style().subElementRect(W.QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        track = C.QRectF(indicator).adjusted(.5, .5, -.5, -.5)
        light = W.QApplication.palette().color(G.QPalette.ColorRole.Window).lightness() > 127
        painter = G.QPainter(self)
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            fill = G.QLinearGradient(track.topLeft(), track.bottomRight())
            fill.setColorAt(0, G.QColor('#a774fc'))
            fill.setColorAt(1, G.QColor('#7144d2'))
            painter.setBrush(G.QBrush(fill))
            outline = '#b283ff'
        else:
            painter.setBrush(G.QColor('#ded5ea' if light else '#382e4c'))
            outline = '#cabadd' if light else '#665280'
        painter.setPen(G.QPen(G.QColor(outline), 1))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob = track.adjusted(3, 3, -3, -3)
        if self.isChecked():
            knob.setLeft(knob.right() - knob.height())
        else:
            knob.setWidth(knob.height())
        painter.setBrush(G.QColor('#ffffff' if self.isChecked() or light else '#cdbde2'))
        painter.setPen(C.Qt.PenStyle.NoPen)
        painter.drawEllipse(knob)
        painter.end()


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
        self.quick_record_settings = ()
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
        brand = W.QLabel(f'ClipTool {updater.APP_VERSION}')
        brand.setProperty('themeRole', 'brand')
        side.addWidget(brand)
        side.addSpacing(18)
        self.nav_buttons = []
        self.nav_stack = W.QStackedWidget()
        root.addWidget(sidebar)

        content = W.QWidget()
        content.setObjectName('mainContent')
        content_layout = W.QVBoxLayout(content)
        scrollbar_lane = 16
        content_layout.setContentsMargins(22, 16, 16 - scrollbar_lane, 0)
        content_layout.setSpacing(12)
        root.addWidget(content, 1)

        header = W.QHBoxLayout()
        header_col = W.QVBoxLayout()
        page_title = W.QLabel('Настройки')
        page_title.setObjectName('pageTitle')
        page_title.setStyleSheet('font-size:24px;font-weight:700;')
        header_col.addWidget(page_title)
        header.addLayout(header_col)
        header.addStretch()
        lib_btn = W.QPushButton('Библиотека')
        lib_btn.setObjectName('openLibraryButton')
        lib_btn.setFixedHeight(SETTINGS_CONTROL_HEIGHT)
        lib_btn.clicked.connect(self.open_library)
        header.addWidget(lib_btn, 0, C.Qt.AlignmentFlag.AlignVCenter)
        header.setContentsMargins(0, 0, scrollbar_lane, 0)
        content_layout.addLayout(header)

        replay_card = W.QFrame()
        replay_card.setObjectName('replayCard')
        replay_row = W.QHBoxLayout(replay_card)
        replay_row.setContentsMargins(14, 8, 14, 8)
        self.replay = ReplayToggle('Мгновенный повтор')
        self.replay.setChecked(cfg.get('replay_enabled', True))
        self.replay.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        replay_row.addWidget(self.replay)
        replay_row.addStretch()

        names = ['Повтор', 'Запись', 'Звук', 'Уведомления', 'Хоткеи', 'Общее']
        self.nav_stack = W.QStackedWidget()
        for index, name in enumerate(names):
            nav = W.QPushButton(name)
            nav.setObjectName('navButton')
            nav.setCheckable(True)
            nav.setAutoExclusive(True)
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
            inner_layout.setAlignment(C.Qt.AlignmentFlag.AlignTop)
            if index == 0:
                inner_layout.addWidget(replay_card)
            if index in (0, 1):
                self.video_form(inner_layout, index == 1)
            elif index == 2:
                self.audio_form(inner_layout)
            elif index == 3:
                self.notifications_form(inner_layout)
            elif index == 4:
                hint = W.QLabel('Нажмите на поле, зажмите от 1 до 3 клавиш и отпустите. Esc — отмена, × — очистить.')
                hint.setWordWrap(True)
                hint.setProperty('themeRole', 'muted')
                inner_layout.addWidget(hint)
                for key, label in HOTKEY_TITLES.items():
                    field = HotkeyField(self, key, label)
                    self.hotkey_fields[key] = field
                    inner_layout.addWidget(field)
            else:
                self.general_form(inner_layout)
            for button in inner.findChildren(W.QPushButton):
                button.setFixedHeight(SETTINGS_CONTROL_HEIGHT)
            scroll = SettingsScrollArea()
            scroll.setFrameShape(W.QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidgetResizable(True)
            scroll.viewport().setAutoFillBackground(False)
            scroll.setViewportMargins(0, 0, scrollbar_lane, 0)
            scroll.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setWidget(inner)
            page_layout.addWidget(scroll)
            self.nav_stack.addWidget(page)

        side.addStretch()
        content_layout.addWidget(self.nav_stack, 1)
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
        effective = resolve_theme(self.cfg.get('ui_theme', 'dark'), W.QApplication.instance())
        C.QTimer.singleShot(0, lambda theme=effective: apply_windows_titlebar_theme(self, theme))
        C.QTimer.singleShot(180, lambda theme=effective: apply_windows_titlebar_theme(self, theme))

    def select_page(self, index):
        if not hasattr(self, 'nav_stack'):
            return
        if self.nav_stack.currentIndex() == index and self.nav_buttons[index].isChecked():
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
        c = DetailCombo(tooltips=key not in ('save_notify', 'popup_monitor'))
        c.setFixedHeight(SETTINGS_CONTROL_HEIGHT)
        c.setMinimumWidth(0)
        c.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Fixed)
        for text, val in items:
            c.addItem(str(text), val)
        ix = c.findData(self.cfg.get(key))
        c.setCurrentIndex(max(0, ix))
        c.currentIndexChanged.connect(lambda _: self.change({key: c.currentData()}))
        label_widget = self._form_label(label)
        label_widget.setWordWrap(key == 'popup_monitor')
        form.addRow(label_widget, c)
        self.fields[key] = c
        return c

    def number(self, form, label, key, lo, hi, step=1):
        if key.removeprefix('rec_') in core.VIDEO_OPTIONS:
            options = None
            if key in ('height', 'rec_height'):
                mode = self.cfg.get(key.replace('height', 'monitor_mode')) or self.cfg['monitor_mode']
                options = core.capture_height_options(mode)
            c = NumberChoice(key, self.cfg.get(key, lo), lo, hi, options=options)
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
        c.setFixedHeight(SETTINGS_CONTROL_HEIGHT)
        if isinstance(label, W.QLayout):
            form.addRow(label, c)
        else:
            self._add_form_row(form, label, c, 148)
        self.fields[key] = c
        return c

    def _check_row(self, form, title, key, tooltip=None):
        row_widget = W.QWidget()
        row_widget.setObjectName('settingCheckRow')
        row = W.QHBoxLayout(row_widget)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(8)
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

    def slider_row(self, layout, label, key, lo, hi, *, compact_label_width=None):
        box = W.QWidget()
        lab = W.QLabel(label)
        val = W.QLabel(f'{self.cfg.get(key, lo)}%')
        val.setProperty('themeRole', 'value')
        slider = W.QSlider(C.Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(int(self.cfg.get(key, lo)))
        slider.valueChanged.connect(lambda n, v=val: v.setText(f'{n}%'))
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
            val.setMinimumWidth(val.fontMetrics().horizontalAdvance('200%') + 4)
            val.setAlignment(C.Qt.AlignmentFlag.AlignRight | C.Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(lab)
            row.addWidget(slider, 1)
            row.addWidget(val)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        layout.addWidget(box)
        self.fields[key] = slider
        return slider

    def video_form(self, layout, record):
        p = 'rec_' if record else ''
        if not record:
            self.clip_form(layout)
        form = self.group(layout, 'Качество видео')
        self.number(form, 'Разрешение (p)', p + 'height', 240, 2160, 2)
        self.number(form, 'Кадров в секунду', p + 'fps', 1, 500)
        self.number(form, 'Битрейт (кбит/с)', p + 'bitrate_kbps', 500, 80000 if record else 50000, 500)

        capture = self.group(layout, 'Захват')
        monitor_picker = MonitorPicker(self.cfg.get(p + 'monitor_mode') or self.cfg.get('monitor_mode', '0'))
        monitor_picker.selectionChanged.connect(lambda value, k=p + 'monitor_mode': self.change({k: value}))
        self._add_form_row(capture, 'Мониторы', monitor_picker, 148)
        single_monitor = len(core.get_monitors()) <= 1
        if single_monitor:
            capture.hide_row_of(monitor_picker)  # монитор один - выбирать нечего
        self.fields[p + 'monitor_mode'] = monitor_picker
        if record and single_monitor:
            capture.parentWidget().hide()  # на «Записи» в блоке больше ничего нет - прячем целиком
        if record:
            self.record_setting_boxes = (form.parentWidget(), capture.parentWidget())
            for box in self.record_setting_boxes:
                box.setObjectName('recordSettingsBox')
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

    def clip_form(self, layout):
        form = self.group(layout, 'Сохранение клипа')
        self.number(form, 'Длина клипа (сек)', 'clip_seconds', 5, 1800, 5)
        label = W.QHBoxLayout()
        label.setSpacing(6)
        label.addWidget(W.QLabel('После хоткея, мс'))
        label.addWidget(InfoButton(
            'Сколько видео и звука захватить после нажатия хоткея сохранения. '
            '0 мс — конец клипа в момент нажатия. При 100 мс клип закончится примерно '
            'через 0,1 секунды после нажатия.'))
        label.addStretch()
        self.number(form, label, 'clip_post_roll_ms', 0, core.MAX_CLIP_POST_ROLL_MS, 10)
        self.check_with_info(form, 'Клипы встык', 'continue_from_last_clip',
                             'Следующий клип берёт видео после предыдущего, чтобы не сохранять один и тот же момент дважды.')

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
        layout.addWidget(vol_box)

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
        self._add_form_row(appearance, 'Тема оформления', theme_row, 148)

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
        indicator = self.group(layout, 'Индикатор мгновенного повтора')
        self.check(indicator, 'Показывать индикатор', 'show_replay_indicator')
        indicator_lock = self.check(indicator, 'Закрепить индикатор', 'indicator_locked')
        indicator_lock.setToolTip('Закреплённый индикатор нельзя перетаскивать. Настройки его положения и внешнего вида временно блокируются.')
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
        if len(monitors) <= 1:
            indicator_form.hide_row_of(monitor_choice)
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
        transparency_row = W.QWidget()
        transparency_layout = W.QHBoxLayout(transparency_row)
        transparency_layout.setContentsMargins(0, 0, 0, 0)
        transparency_layout.setSpacing(10)
        transparency = W.QSlider(C.Qt.Orientation.Horizontal)
        transparency.setRange(0, ReplayIndicator.MAX_TRANSPARENCY)
        transparency.setValue(int(self.cfg.get('indicator_transparency', 0)))
        transparency.setToolTip('0% — индикатор полностью виден. Чем больше значение, тем прозрачнее индикатор.')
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
        self._add_form_row(indicator_form, 'Прозрачность', transparency_row, 148)
        self.fields['indicator_transparency'] = transparency
        self.indicator_setting_widgets = [corner_choice, monitor_choice, color_choice, size_row, transparency_row]
        layout.addWidget(indicator_box)
        self._set_indicator_settings_enabled(as_bool(self.cfg.get('indicator_locked', False)))

        startup = self.group(layout, 'Запуск')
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
        self.update_result.setStyleSheet('color:#9bdfb0; font-size:12px; padding:4px 8px;')
        update_row.addWidget(self.update_result, 1)
        updates.addRow(update_row)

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
            self.panel.set_theme(effective)
            self.panel.setStyleSheet(app.styleSheet())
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
        core.write_config(self.cfg)

    def change(self, values):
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
            return show_warning(self, 'ClipTool', f'Не удалось создать папку: {e}')

        self.cfg.update(values)
        if 'save_dir' in values:
            default_rec = rec.recordings_dir({**self.cfg, 'rec_dir': ''})
            self.fields['rec_dir'].setPlaceholderText(str(default_rec))
        self.persist()

        for k, x in values.items():
            w = self.fields.get(k)
            if w is not None:
                guard = C.QSignalBlocker(w)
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
                elif isinstance(w, W.QSlider):
                    w.setValue(int(x))
                del guard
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
        self.persist()
        field.load(text)
        field.set_status('Клавиша сохранена' if text else 'Не назначена')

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
        if self._clip_busy:
            return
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
        if not recorder.save_lock.acquire(blocking=False):
            self.clip_toast.display('Предыдущий клип ещё сохраняется', ms=2500)
            return
        cfg = dict(self.cfg)
        popup = cfg.get('save_notify', 'both') in ('popup', 'both')
        sound = cfg.get('save_notify', 'both') in ('sound', 'both')
        try:
            self.bus.event.emit('clip_started', popup)
            end_at = core.clip_end_at(cfg, pressed_at)
            game = core.foreground_game(cfg)

            def notify_export():
                if sound:
                    self.play_save_sound(cfg, True)

            def export():
                try:
                    output = recorder.save_clip(game, locked=True, return_path=True,
                                                end_at=end_at, on_export=notify_export)
                    ok = bool(output)
                    self.bus.event.emit('clip_result', ('Клип сохранён' if ok else 'Клип не сохранён. Проверьте буфер и консоль.', ok, popup, output))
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
        idle = state == rec.IDLE and not finalizing
        for key in ('rec_height', 'rec_fps', 'rec_bitrate_kbps', 'rec_monitor_mode'):
            self._set_record_control_enabled(self.fields[key], not active)
        for control in self.quick_record_settings:
            self._set_record_control_enabled(control, not active)
        for box in self.record_setting_boxes:
            self._set_record_group_locked(box, active)
        if self.quick_record_box is not None:
            self._set_record_group_locked(self.quick_record_box, active)

        buttons = self.record_buttons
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
        window_visible = self.isVisible() and not self.isMinimized()
        recording = self.recorder.state == rec.RECORDING
        interval = 500 if window_visible else (1000 if recording else 1500)
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        self.refresh_tray()
        # Overlay visibility follows the instant replay toggle, not capture health.
        self.replay_indicator.set_state(
            bool(self.cfg.get('replay_enabled', True)),
            bool(self.cfg.get('show_replay_indicator', True)),
            self.cfg)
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
            st = {'recording': 'работает', 'starting': 'подготовка', 'stopped': 'выключен', 'restarting': 'восстановление', 'error': 'ошибка'}.get(capture, capture)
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
            if info.get('path') and not str(self.cfg.get('rec_dir') or '').strip():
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
            self._clip_flash_until = 0.0
            if v:
                self.clip_toast.display('Сохраняю клип…', ms=None)
            self.refresh_tray()
        elif k == 'clip_result':
            text, ok, popup, *outputs = v
            if ok and outputs and self.cfg.get('save_dir_pending'):
                folder = Path(self.cfg['save_dir'])
                if Path(outputs[0]).parent.parent == folder:
                    self.change({'save_dir': str(folder)})
            self._clip_busy = False
            self._clip_flash_until = time.monotonic() + 2.0 if ok else 0.0
            self.refresh_tray()
            self.status.setText(text)
            if popup or not ok:
                self.clip_toast.display(text, error=not ok, ms=3000 if ok else 5000)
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
            if self.library and self.library.isVisible():
                self.library.load_files(self.library.folders.currentItem())
        elif k == 'update':
            silent = getattr(self, '_update_silent', False)
            if not v:
                if hasattr(self, 'update_result') and not silent:
                    # обычный цвет текста темы (без зелёного), через 5 секунд надпись исчезает
                    msg = 'Установлена последняя версия'
                    self.update_result.setStyleSheet('font-size:12px; padding:4px 8px;')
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
                mb = getattr(self, '_update_size', 0) / 1048576
                got = ' (%d из %d МБ)' % (v * mb, mb) if mb else ''
                self.update_result.setText('Шаг 1 из 2. Скачиваю… %d%%%s' % (int(v * 100), got))
        elif k == 'update_downloaded':
            text = 'Шаг 2 из 2. Устанавливаю… ClipTool закроется и откроется новым.'
            if updater.needs_admin():
                text += ' Windows спросит разрешение: нажмите «Да». Не видно окна — ищите щит на панели задач.'
            if hasattr(self, 'update_result'):
                self.update_result.setStyleSheet('color:#9bdfb0; font-size:12px; padding:4px 8px;')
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

    def run_installer(self, path):
        if self.recorder.state != rec.IDLE or self.recorder.finalizing or self._clip_busy:
            self.bus.event.emit('update_failed', 'идёт запись или сохранение, обновите после них')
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
        self._update_size = info.get('size', 0)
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

    def _quick_profile_block(self, layout, prefix, is_record):
        presets = REC_PRESETS if is_record else PRESETS
        box = W.QGroupBox()
        box.setStyleSheet(
            'QGroupBox {margin-top:0;padding:0;border-width:1px;border-style:solid;}'
            'QGroupBox[locked="false"] {background:transparent;border-color:transparent;}')
        box.setProperty('locked', 'false')
        form = AlignedFormLayout(box, label_width=92)
        form.setContentsMargins(9, 8, 9, 8)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(4)

        mon = MonitorPicker(self.cfg.get(prefix + 'monitor_mode') or self.cfg.get('monitor_mode', '0'),
                            height=QUICK_CONTROL_HEIGHT)
        mon.selectionChanged.connect(lambda value, k=prefix + 'monitor_mode': self.change({k: value}))
        self._add_form_row(form, 'Мониторы', mon, 92)
        if len(core.get_monitors()) <= 1:
            form.hide_row_of(mon)

        profile = DetailCombo(tooltips=False)
        profile.setFixedHeight(QUICK_CONTROL_HEIGHT)
        self._add_form_row(form, 'Качество', profile, 92)

        h = NumberChoice(prefix + 'height', self.cfg[prefix + 'height'], 240, 2160,
                         options=self.fields[prefix + 'height'].options)
        fps = NumberChoice(prefix + 'fps', self.cfg.get(prefix + 'fps', 30), 1, 500)
        br = NumberChoice(prefix + 'bitrate_kbps', self.cfg.get(prefix + 'bitrate_kbps', 8000), 500, 80000 if is_record else 50000)
        for w, key in [(h, prefix + 'height'), (fps, prefix + 'fps'), (br, prefix + 'bitrate_kbps')]:
            w.setFixedHeight(QUICK_CONTROL_HEIGHT)
            w.committed.connect(lambda n, k=key: self.change({k: n}))
        self._add_form_row(form, 'Разрешение', h, 92)
        self._add_form_row(form, 'FPS', fps, 92)
        self._add_form_row(form, 'Битрейт', br, 92)

        def on_profile(name):
            if name in presets and presets[name][0] in h.options:
                h0, f0, b0 = presets[name]
                self.change({prefix + 'height': h0, prefix + 'fps': f0, prefix + 'bitrate_kbps': b0})

        def refresh_profile():
            mode = self.cfg.get(prefix + 'monitor_mode') or self.cfg['monitor_mode']
            if is_record and self.recorder.capture_monitor_mode is not None:
                mode = self.recorder.capture_monitor_mode
            mon.setValue(mode)
            h.options = self.fields[prefix + 'height'].options
            current = tuple(self.cfg[prefix + key] for key in ('height', 'fps', 'bitrate_kbps'))
            for field, value in zip((h, fps, br), current):
                if field._value != value or field is h:
                    field.setValue(value)
            supported = {title: values for title, values in presets.items() if values[0] in h.options}
            name = next((title for title, values in supported.items() if values == current), 'Свои настройки')
            with C.QSignalBlocker(profile):
                profile.clear()
                profile.addItem('Свои настройки')
                profile.addItems(list(supported))
                profile.setCurrentText(name)

        profile.currentTextChanged.connect(on_profile)
        self.quick_capture_refresh[prefix] = refresh_profile
        refresh_profile()

        last_row_height = QUICK_CONTROL_HEIGHT
        if not is_record:
            dur = NumberChoice('clip_seconds', self.cfg.get('clip_seconds', 15), 5, 1800)
            dur.setFixedHeight(last_row_height)
            dur.committed.connect(lambda n: self.change({'clip_seconds': n}))
            self._add_form_row(form, 'Длина, сек', dur, 92)
        else:
            self.quick_record_settings = (mon, profile, h, fps, br)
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
                row.addWidget(b, 1, C.Qt.AlignmentFlag.AlignVCenter)
            form.addRow(actions)

        layout.addWidget(box)

    def quick_panel(self):
        if self.panel:
            self.panel.close()
        p = RoundedPopup(self._effective_theme or 'dark')
        p.setObjectName('quickPanel')
        self.panel = p
        p.setWindowTitle('ClipTool')
        l = W.QVBoxLayout(p)
        l.setContentsMargins(13, 10, 13, 10)
        l.setSpacing(8)

        top_card = W.QFrame()
        top_card.setObjectName('quickTopCard')
        top_layout = W.QHBoxLayout(top_card)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(10)
        mark = W.QLabel()
        mark.setPixmap(make_playback_icon(color='#a673f1', size=28).pixmap(28, 28))
        top_layout.addWidget(mark)
        header_text = W.QVBoxLayout()
        header_text.setContentsMargins(0, 0, 0, 0)
        header_text.setSpacing(1)
        heading = W.QLabel('ClipTool')
        heading.setObjectName('quickBrandLabel')
        heading.setIndent(0)
        heading.setProperty('themeRole', 'quickBrand')
        header_text.addWidget(heading)
        mini_status = W.QLabel()
        mini_status.setObjectName('miniStatus')
        mini_status.setIndent(0)
        header_text.addWidget(mini_status)
        top_layout.addLayout(header_text, 1)

        c = ReplayToggle()
        c.setAccessibleName('Мгновенный повтор')
        c.setChecked(self.cfg.get('replay_enabled'))
        c.toggled.connect(lambda x: self.change({'replay_enabled': x}))
        replay_label = lambda active: 'Повтор включён' if active else 'Повтор выключен'
        mini_status.setText(replay_label(c.isChecked()))
        c.toggled.connect(lambda active: mini_status.setText(replay_label(active)))
        top_layout.addWidget(c, 0, C.Qt.AlignmentFlag.AlignVCenter)
        l.addWidget(top_card)

        tabs = W.QTabWidget()
        tabs.setSizePolicy(W.QSizePolicy.Policy.Preferred, W.QSizePolicy.Policy.Maximum)
        l.addWidget(tabs)

        page1 = W.QWidget(); v1 = W.QVBoxLayout(page1); v1.setContentsMargins(5, 5, 5, 5)
        self._quick_profile_block(v1, '', False)
        tabs.addTab(page1, 'Повтор')

        page2 = W.QWidget(); v2 = W.QVBoxLayout(page2); v2.setContentsMargins(5, 5, 5, 5)
        self._quick_profile_block(v2, 'rec_', True)
        tabs.addTab(page2, 'Запись')
        tabs.currentChanged.connect(lambda index: c.setVisible(index == 0))

        volumes = [('mic_volume', 'Микрофон', 200), ('system_volume', 'Игра и система', 200),
                   ('save_sound_volume', 'Громкость уведомления', 100)]
        audio_card = W.QFrame()
        audio_card.setObjectName('quickAudioCard')
        audio_layout = W.QVBoxLayout(audio_card)
        audio_layout.setContentsMargins(11, 6, 11, 6)
        audio_layout.setSpacing(4)
        p.ensurePolished()
        label_width = max(p.fontMetrics().horizontalAdvance(label) for _, label, _ in volumes) + 2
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
            ('Выход', self.quit, 1, 4, 2),
        ]
        for text, fn, row, column, span in buttons:
            b = W.QPushButton(text)
            b.clicked.connect(lambda _, f=fn: (p.close(), f()))
            b.setFixedHeight(QUICK_CONTROL_HEIGHT)
            actions.addWidget(b, row, column, 1, span)
            if fn == self.quit:
                b.setStyleSheet('color:#f18a98')

        self.update_record_buttons()
        p.resize(368, p.sizeHint().height())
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
            return show_warning(self, 'ClipTool', 'Сначала завершите запись и дождитесь сохранения')
        self.quitting = True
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


class SettingsWheelFilter(C.QObject):
    def eventFilter(self, obj, event):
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


def main():
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, 'ClipTool_single_instance')
    if ctypes.windll.kernel32.GetLastError() == 183:
        raise SystemExit('Закройте другую копию ClipTool через трей')
    app = W.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion')
    for effect in (C.Qt.UIEffect.UI_AnimateCombo, C.Qt.UIEffect.UI_AnimateMenu, C.Qt.UIEffect.UI_FadeMenu):
        app.setEffectEnabled(effect, False)
    load_ui_font(app)
    wheel_filter = SettingsWheelFilter(app)
    app.installEventFilter(wheel_filter)
    cfg = core.load_config()
    app.setStyleSheet(style_sheet(resolve_theme(cfg.get('ui_theme', 'dark'), app)))
    if cfg['save_dir'] == core.DEFAULTS['save_dir']:
        try:
            Path(cfg['save_dir']).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            show_warning(
                None, 'ClipTool',
                f'Не удалось создать папку клипов по умолчанию. Выберите папку в настройках.\n{exc}'
            )
    app.setWindowIcon(G.QIcon(str(core.BASE / 'cliptool.ico')))
    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        show_warning(None, 'ClipTool', 'FFmpeg не найден', icon=W.QMessageBox.Icon.Critical)
        return
    if not str(cfg.get('rec_dir') or '').strip():
        try:
            rec.recordings_dir(cfg).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            show_warning(
                None, 'ClipTool',
                f'Не удалось создать папку записей. Выберите папку в настройках.\n{exc}'
            )
    w = Main(cfg, ffmpeg)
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
    if cfg.get('auto_update_check', True):
        C.QTimer.singleShot(8000, lambda: w.update_check(silent=True))
    app.exec()


if __name__ == '__main__':
    main()
