"""Colors and the application-wide style: deep water, with one coral accent."""
from pathlib import Path
import tempfile
from zipimport import zipimporter

from PySide6.QtGui import QColor, QFont, QIcon, QPalette

BG, PANEL, RAISED, HOVER, LINE = "#0E1719", "#152124", "#1E2E32", "#283C41", "#2D4146"
TEXT, MUTED, FAINT = "#ECF2EF", "#9AAFB0", "#5F7678"
ACCENT, ACCENT_HOVER, ON_ACCENT = "#FF7F5C", "#FF9677", "#2A0F07"
GOOD, WARN = "#7CCBA2", "#F2C14E"



# Qt's stylesheet image loader needs filesystem URLs. Only the small SVGs
# are materialized, in a private temporary directory for this process.
_assets = tempfile.TemporaryDirectory(prefix="hydra-icons-") if isinstance(__loader__, zipimporter) else None


def _asset(name):
    source = Path(__file__).with_name(name)
    if _assets is None:
        return source.as_posix()
    target = Path(_assets.name) / name
    if not target.exists():
        target.write_bytes(__loader__.get_data(str(source)))
    return target.as_posix()


ICON = _asset("hydra-control.svg")
GEAR = _asset("gear.svg")

QSS = f"""
* {{ font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, #page {{ background: {BG}; }}
#topbar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
#inspector {{ background: {PANEL}; border-left: 1px solid {LINE}; }}
#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 14px; }}
QLabel {{ background: transparent; }}
#brand {{ font-size: 17px; font-weight: 700; }}
#title {{ font-size: 24px; font-weight: 700; }}
#heading {{ font-size: 15px; font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#toast {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 10px; padding: 9px 16px; }}
#toast[error="true"] {{ border-color: {WARN}; color: {WARN}; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px;
    padding: 8px 14px; font-weight: 500; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:focus {{ border-color: {MUTED}; }}
QPushButton:checked {{ border-color: {ACCENT}; color: {ACCENT_HOVER}; }}
QPushButton:disabled {{ color: {FAINT}; background: {PANEL}; }}
#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT};
    font-weight: 700; padding: 10px 16px; }}
#primary:hover {{ background: {ACCENT_HOVER}; }}
#primary:focus {{ border-color: {TEXT}; }}
#primary:disabled {{ background: {RAISED}; border-color: {RAISED}; color: {FAINT}; }}
#updatebar {{ background: {RAISED}; border-bottom: 1px solid {LINE}; }}
#update {{ border-color: {ACCENT}; color: {ACCENT_HOVER}; padding: 5px 12px; }}
#quiet {{ background: transparent; border-color: transparent; color: {MUTED}; }}
#quiet:hover {{ color: {TEXT}; background: {RAISED}; }}
#quiet:focus {{ border-color: {FAINT}; }}
#nav {{ background: transparent; border: none; border-radius: 0; color: {MUTED};
    font-size: 14px; font-weight: 600; padding: 0 18px;
    border-bottom: 3px solid transparent; border-top: 3px solid transparent; }}
#nav:hover, #nav:focus {{ color: {TEXT}; }}
#nav:checked {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
#segments {{ background: {BG}; border: 1px solid {LINE}; border-radius: 9px; }}
#segment {{ background: transparent; border: 1px solid transparent; border-radius: 6px;
    color: {MUTED}; padding: 6px 10px; }}
#segment:hover {{ color: {TEXT}; }}
#segment:focus {{ border-color: {FAINT}; }}
#segment:checked {{ background: {HOVER}; color: {TEXT}; font-weight: 600; }}
#capture {{ background: {BG}; border: 1px dashed {FAINT}; border-radius: 10px;
    font-size: 17px; font-weight: 600; padding: 20px 8px; }}
#capture:hover {{ border-color: {MUTED}; background: {BG}; }}
#capture:checked {{ border: 1px solid {ACCENT}; color: {ACCENT_HOVER}; }}

QComboBox, QSpinBox, QLineEdit {{ background: {BG}; border: 1px solid {LINE}; border-radius: 8px;
    padding: 7px 10px; min-height: 18px; selection-background-color: {ACCENT};
    selection-color: {ON_ACCENT}; }}
QComboBox:hover, QSpinBox:hover {{ border-color: {FAINT}; }}
QComboBox:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{_asset('chevron.svg')}"); width: 12px; height: 12px; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {FAINT}; border-radius: 5px;
    background: {BG}; }}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ border-color: {TEXT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    image: url("{_asset('check.svg')}"); }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; outline: none;
    selection-background-color: {HOVER}; selection-color: {TEXT}; }}
QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {HOVER}; }}
QSlider::sub-page:horizontal {{ height: 6px; border-radius: 3px; background: {ACCENT}; }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -6px 0; border-radius: 9px;
    background: {TEXT}; }}
QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {{ background: {ACCENT_HOVER}; }}
QListWidget {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; padding: 5px;
    outline: none; }}
QListWidget::item {{ padding: 7px 9px; border-radius: 6px; border: 1px solid transparent; }}
QListWidget::item:hover {{ background: {RAISED}; }}
QListWidget::item:selected {{ background: {HOVER}; color: {TEXT}; border-color: {FAINT}; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 8px 26px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {HOVER}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 4px; }}
#profile::menu-indicator {{ image: url("{_asset('chevron.svg')}"); width: 11px;
    subcontrol-origin: padding; subcontrol-position: center right; right: 10px; }}
#profile {{ padding-right: 28px; }}
QScrollArea, #scrollbody {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {HOVER}; border-radius: 4px; min-height: 30px; margin: 1px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
"""


def apply(app):
    app.setStyle("Fusion")
    p = QPalette()
    for role, color in ((QPalette.Window, BG), (QPalette.Base, BG), (QPalette.Button, RAISED),
                        (QPalette.AlternateBase, PANEL), (QPalette.WindowText, TEXT),
                        (QPalette.Text, TEXT), (QPalette.ButtonText, TEXT),
                        (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, ON_ACCENT),
                        (QPalette.PlaceholderText, FAINT)):
        p.setColor(role, QColor(color))
    app.setPalette(p)
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(ICON))


def font(size, weight=QFont.Medium):
    f = QFont()
    f.setPixelSize(size)
    f.setWeight(weight)
    return f
