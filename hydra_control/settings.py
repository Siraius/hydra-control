"""Mouse diagnostics and application updates."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QVBoxLayout

from . import __version__
from .transport import connection_name
from .widgets import button, label


def diagnostics(s):
    missing = "Not reported"
    if s is None:
        return {"Connection": "Disconnected"}
    charging = {True: "Charging", False: "Not charging", None: "Charging status unknown"}
    battery = missing if s.battery is None else f"{s.battery}% · {charging[s.charging]}"
    dpi = missing
    if s.dpi:
        x, y = s.dpi.stages[s.dpi.active]
        value = f"{x:,}" if x == y else f"{x:,} × {y:,}"
        dpi = f"{value}  ·  Stage {s.dpi.active + 1} of {len(s.dpi.stages)}"
    return {
        "Connection": connection_name(s.connection),
        "Firmware": s.firmware or missing,
        "Battery": battery,
        "Battery last read": s.battery_checked or missing,
        "Side plate": {None: missing, 0: "Detached"}.get(s.plate, f"{s.plate} buttons"),
        "Active DPI": dpi,
        "Polling rate": f"{s.poll_rate:,} Hz" if s.poll_rate else missing,
        "Sleep timer": missing if s.sleep_minutes is None else f"{s.sleep_minutes} min",
        "Macro memory": "{:,} of {:,} bytes free".format(*s.macro_memory) if s.macro_memory else missing,
    }


class Settings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Hydra Control · Settings")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)
        layout.addWidget(label("Settings", "title"))
        info = QFrame()
        info.setObjectName("card")
        self.grid = QGridLayout(info)
        self.grid.setContentsMargins(18, 14, 18, 16)
        self.grid.setVerticalSpacing(10)
        self.grid.addWidget(label("Mouse diagnostics", "heading"), 0, 0)
        self.grid.addWidget(button("Copy report", "quiet", self.copy_report), 0, 1, Qt.AlignRight)
        layout.addWidget(info)
        self.test_dpi = button("Test DPI popup")
        self.rows = {}
        self.restart_pending = False
        updates = QFrame()
        updates.setObjectName("card")
        box = QVBoxLayout(updates)
        box.setContentsMargins(18, 16, 18, 16)
        box.setSpacing(10)
        box.addWidget(label("Version and updates", "heading"))
        row = QHBoxLayout()
        row.addWidget(label(f"Hydra Control  {__version__}"))
        row.addStretch()
        self.check = button("Check for updates", "primary")
        self.check.setEnabled(False)
        row.addWidget(self.check)
        box.addLayout(row)
        self.notice = label("Verified releases are installed automatically.", "muted", True)
        self.notice.hide()
        box.addWidget(self.notice)
        self.status = label("Updates are available in the installed app outside demo mode.", "muted", True)
        self.status.setTextFormat(Qt.PlainText)
        box.addWidget(self.status)
        layout.addWidget(updates)
        footer = QHBoxLayout()
        footer.addWidget(self.test_dpi)
        footer.addStretch()
        footer.addWidget(button("Close", "", self.close))
        layout.addLayout(footer)

    def show_state(self, state):
        self.test_dpi.setEnabled(bool(state and state.dpi))
        values = diagnostics(state)
        if self.rows.keys() != values.keys():
            for pair in self.rows.values():
                for widget in pair:
                    self.grid.removeWidget(widget)
                    widget.deleteLater()
            self.rows.clear()
            for i, name in enumerate(values, 1):
                key, value = label(name, "muted"), label()
                self.rows[name] = key, value
                self.grid.addWidget(key, i, 0)
                self.grid.addWidget(value, i, 1, Qt.AlignRight)
        for name, text in values.items():
            self.rows[name][1].setText(text)

    def copy_report(self):
        lines = [f"Hydra Control {__version__}", "Razer Naga V3 Pro"]
        lines.extend(f"{name}: {value.text()}" for name, (_, value) in self.rows.items())
        QApplication.clipboard().setText("\n".join(lines))

    def use_updater(self, updater):
        self.check.clicked.connect(updater.check)
        self.check.setEnabled(True)
        self.notice.show()
        self.status.hide()
        updater.status.connect(self.show_status)
        updater.updated.connect(self.installed)

    def show_status(self, message, running):
        if self.restart_pending:
            return
        self.status.show()
        self.status.setText(message)
        self.check.setEnabled(not running)

    def installed(self):
        self.show_status("Update installed. Close Settings and choose Restart to update.", True)
        self.restart_pending = True
