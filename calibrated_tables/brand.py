"""Calibrated Poker brand for the Qt UI.

Dark Ink/Slate surfaces, Paper text and Paper as the accent. Royal is for the
logo's needle and chip centre only, so it never appears as a UI colour here.
"""
from __future__ import annotations

import sys
from pathlib import Path

# --- brand colours (Colours.txt) -------------------------------------------------
INK = "#14181F"
SLATE = "#262D3A"
PAPER = "#F6F5F2"
GREY = "#4A5160"
ROYAL = "#1B47B8"        # logo marks only

# --- UI colours -------------------------------------------------------------------
PANEL = "#1B212B"
PANEL3 = "#343D4D"
INSET = "#11151C"
CONTROL = "#1E2430"
CONTROL_H = "#2A3140"
TEXT2 = "#DEDFE3"
MUTED = "#A5ADBA"
MUTED2 = "#8993A4"
LINE = "rgba(246,245,242,0.08)"
LINE2 = "rgba(246,245,242,0.17)"
GOOD = "#10b981"
GOOD_TEXT = "#34d399"
BAD = "#ef4444"
AMBER = "#f59e0b"

FONT = "Geist"
LOGO_FONT = "Instrument Sans"

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets"


def load_fonts() -> None:
    from PySide6.QtGui import QFontDatabase
    for f in ("geist-latin.ttf", "instrument-sans-latin.ttf"):
        QFontDatabase.addApplicationFont(str(ASSETS / "fonts" / f))


_UI = (ASSETS / "ui").as_posix()

QSS = f"""
* {{ font-family: "{FONT}", "Segoe UI"; font-size: 13px; color: {PAPER}; }}
QMainWindow, QWidget#root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {INK}; }}
QWidget#header {{ background: {INK}; border-bottom: 1px solid {LINE}; }}
QWidget#nav {{ background: {INK}; border-right: 1px solid {LINE}; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 11px; }}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton {{ background: transparent; }}
QLabel#h1 {{ font-size: 20px; font-weight: 700; }}
QLabel#eyebrow {{ color: {MUTED}; font-size: 11px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#hint {{ color: {MUTED2}; font-size: 12px; }}
QLabel#pill {{ background: {SLATE}; border-radius: 12px; padding: 0 12px; color: {TEXT2}; font-size: 12px; min-height: 24px; max-height: 24px; }}

QPushButton {{ background: {CONTROL}; border: 1px solid {LINE2}; border-radius: 5px; padding: 0 14px; min-height: 30px; }}
QPushButton:hover {{ background: {CONTROL_H}; }}
QPushButton:pressed {{ background: {SLATE}; }}
QPushButton:disabled {{ color: {MUTED2}; border-color: {LINE}; }}
QPushButton#primary {{ background: {PAPER}; color: {INK}; border: none; font-weight: 600; min-height: 38px; padding: 0 20px; }}
QPushButton#primary:hover {{ background: {TEXT2}; }}
QPushButton#seg {{ border-radius: 5px; min-height: 30px; min-width: 52px; padding: 0 16px; }}
QPushButton#seg:checked {{ background: {PAPER}; color: {INK}; border-color: {PAPER}; font-weight: 600; }}
QPushButton#grid {{ border-radius: 8px; min-height: 60px; max-height: 60px; padding: 0; }}
QPushButton#grid:checked {{ background: {PAPER}; border-color: {PAPER}; }}
QPushButton#nav {{ background: transparent; border: none; border-radius: 8px; text-align: left; padding: 0 14px; min-height: 38px; color: {TEXT2}; font-size: 14px; }}
QPushButton#nav:hover {{ background: {PANEL}; }}
QPushButton#nav:checked {{ background: {SLATE}; color: {PAPER}; font-weight: 600; }}

QSpinBox, QComboBox, QKeySequenceEdit, QLineEdit {{ background: {CONTROL}; border: 1px solid {LINE2}; border-radius: 5px; padding: 0 8px; min-height: 30px; }}
QSpinBox:hover, QComboBox:hover {{ background: {CONTROL_H}; }}
QSpinBox {{ padding-left: 8px; padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 18px; border: none; background: transparent; }}
QSpinBox::up-button {{ subcontrol-position: top right; margin: 4px 4px 0 0; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 4px 4px 0; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {SLATE}; border-radius: 3px; }}
QSpinBox::up-arrow {{ image: url("{_UI}/chevron-up.svg"); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url("{_UI}/chevron-down.svg"); width: 10px; height: 10px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{_UI}/chevron-down.svg"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE2}; selection-background-color: {SLATE}; outline: none; }}

QRadioButton {{ spacing: 10px; min-height: 26px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {MUTED2}; background: {CONTROL}; }}
QRadioButton::indicator:checked {{ border: 4px solid {PAPER}; background: {INK}; width: 8px; height: 8px; }}

QSlider::groove:horizontal {{ height: 4px; background: {SLATE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {PAPER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {PAPER}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::groove:horizontal:disabled, QSlider::sub-page:horizontal:disabled {{ background: {SLATE}; }}
QSlider::handle:horizontal:disabled {{ background: {MUTED2}; }}

QTreeWidget {{ background: {INSET}; border: 1px solid {LINE}; border-radius: 8px; padding: 4px; outline: none; }}
QTreeWidget::item {{ min-height: 28px; }}
QTreeWidget::item:selected {{ background: {SLATE}; color: {PAPER}; }}
QTreeWidget::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 1px solid {MUTED2}; background: {CONTROL}; }}
QTreeWidget::indicator:checked {{ background: {PAPER}; border-color: {PAPER}; image: url("{_UI}/check.svg"); }}
QHeaderView::section {{ background: {INSET}; color: {MUTED}; border: none; padding: 4px 6px; font-size: 11px; font-weight: 600; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {SLATE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE2}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SLATE}; }}
QToolTip {{ background: {PANEL}; color: {PAPER}; border: 1px solid {LINE2}; padding: 4px 8px; }}
"""
