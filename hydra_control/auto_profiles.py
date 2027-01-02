"""Link saved profiles to applications and coordinate automatic changes."""
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QListWidget,
    QListWidgetItem, QVBoxLayout)

from . import library
from .app_watch import WindowWatch
from .mouse import MouseAsleep
from .widgets import button, label

MODES = {"focus": "While focused", "running": "While running"}


def match(links, focused, running):
    """Focused apps take precedence. The first background match wins ties."""
    active = {n.casefold() for n in focused}
    opened = {n.casefold() for n in running}
    for app, (name, _) in links.items():
        if app.casefold() in active:
            return name
    for app, (name, mode) in links.items():
        if mode == "running" and app.casefold() in opened:
            return name
    return None


class LinkDialog(QDialog):
    def __init__(self, window, watch):
        super().__init__(window)
        self.links = dict(window.library.links)
        self.watch = watch
        self.setWindowTitle("Hydra Control · Automatic profiles")
        self.resize(690, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Automatic profiles", "title"))
        self.enabled = QCheckBox("Switch profiles automatically")
        self.enabled.setChecked(window.library.automatic or not self.links)
        layout.addWidget(self.enabled)
        layout.addWidget(label("Choose an open app or enter its exact window class or app ID. "
                               "For Steam, look for steam_app_ followed by the game ID.", "muted", True))
        card = QFrame()
        card.setObjectName("card")
        form = QGridLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        self.app = QComboBox()
        self.app.setEditable(True)
        self.app.setInsertPolicy(QComboBox.NoInsert)
        self.app.lineEdit().setPlaceholderText("Select an app or game…")
        self.app.lineEdit().setMaxLength(256)
        self.app.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.profile = QComboBox()
        self.profile.addItems(list(window.library.profiles))
        self.profile.setCurrentText(window.library.active or "")
        self.mode = QComboBox()
        for key, text in MODES.items():
            self.mode.addItem(text, key)
        self.add = button("Add link", "primary", self.link)
        self.detect = button("Detect apps", "", self.discover)
        self.status = label("Detection uses KDE Plasma 6. Window titles stay private.", "muted", True)
        form.addWidget(label("App or game", "muted"), 0, 0, 1, 2)
        form.addWidget(self.app, 1, 0, 1, 2)
        form.addWidget(self.detect, 1, 2)
        for i, (name, combo) in enumerate((("Profile", self.profile), ("Switch", self.mode))):
            form.addWidget(label(name, "muted"), 2, i)
            form.addWidget(combo, 3, i)
            form.setColumnStretch(i, 1)
        form.addWidget(self.add, 3, 2)
        form.addWidget(self.status, 4, 0, 1, 3)
        layout.addWidget(card)
        self.rows = QListWidget()
        self.rows.setMinimumHeight(112)
        self.rows.itemClicked.connect(self.edit)
        layout.addWidget(self.rows, 1)
        layout.addWidget(label("Focused links win. Otherwise the first running match wins. "
                               "When none match, the previous mouse settings return.", "muted", True))
        footer = QHBoxLayout()
        self.remove = button("Remove link", "", self.unlink)
        footer.addWidget(self.remove)
        footer.addStretch()
        footer.addWidget(button("Cancel", "", self.reject))
        self.save = button("Save rules", "primary", self.commit)
        footer.addWidget(self.save)
        layout.addLayout(footer)
        self.app.currentTextChanged.connect(self.changed)
        self.rows.currentRowChanged.connect(self.selection)
        self.watch.changed.connect(self.populate)
        self.watch.error.connect(self.status.setText)
        self.redraw()
        if watch.ready:
            self.populate()
        elif watch.bus is not None:
            self.status.setText("Waiting for KDE Plasma 6. Click Detect apps to retry.")
        for b in (self.detect, self.save, self.remove):
            b.setAutoDefault(False)

    def discover(self):
        if self.watch.ready:
            self.populate()
        else:
            self.watch.stop()
            self.watch.start()

    def populate(self):
        names = sorted(self.watch.opened, key=str.casefold)
        self.status.setText(f"Detected {len(names)} identifiers. Use the most specific one for each game.")
        if names == [self.app.itemText(i) for i in range(self.app.count())]:
            return
        value = self.app.currentText()
        self.app.blockSignals(True)
        self.app.clear()
        self.app.addItems(names)
        self.app.setCurrentIndex(-1)
        self.app.setEditText(value)
        self.app.blockSignals(False)
        self.changed()

    def selection(self):
        self.remove.setEnabled(self.rows.currentRow() >= 0 and bool(self.links))

    def redraw(self):
        self.rows.clear()
        for app, (profile, mode) in self.links.items():
            self.rows.addItem(f"{app}     →     {profile}     ·     {MODES[mode]}")
        if not self.links:
            item = QListWidgetItem("No linked apps yet. Choose an app and click Add link.")
            item.setFlags(Qt.NoItemFlags)
            self.rows.addItem(item)
        self.selection()
        self.changed()

    def key(self):
        value = self.app.currentText().strip().removesuffix(".desktop")
        return next((k for k in self.links if k.casefold() == value.casefold()), value)

    def changed(self):
        self.add.setEnabled(bool(self.key() and self.profile.count()))
        self.add.setText("Update link" if self.key() in self.links else "Add link")

    def edit(self, item):
        app = list(self.links)[self.rows.row(item)]
        profile, mode = self.links[app]
        self.app.setEditText(app)
        self.profile.setCurrentText(profile)
        self.mode.setCurrentIndex(self.mode.findData(mode))

    def link(self):
        self.links[self.key()] = [self.profile.currentText(), self.mode.currentData()]
        self.app.setCurrentIndex(-1)
        self.app.clearEditText()
        self.redraw()

    def unlink(self):
        del self.links[list(self.links)[self.rows.currentRow()]]
        self.app.setCurrentIndex(-1)
        self.app.clearEditText()
        self.redraw()

    def commit(self):
        if self.key():
            self.link()
        self.accept()


class AutomaticProfiles(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.lib = window.library
        self.watch = WindowWatch(self)
        self.watch.changed.connect(self.schedule)
        self.watch.error.connect(self.unavailable)
        self.timer = QTimer(self, singleShot=True, interval=700)
        self.timer.timeout.connect(self.evaluate)
        self.editing = self.switching = self.stopped = False
        self.last = object()
        self.problem = ""

    def configure(self):
        if not self.lib.profiles:
            self.window._new_profile()
            if not self.lib.profiles:
                return
        self.editing = True
        dialog = LinkDialog(self.window, self.watch)
        if dialog.exec():
            old = self.lib.links, self.lib.automatic
            self.lib.links = dialog.links
            self.lib.automatic = bool(dialog.links and dialog.enabled.isChecked())
            if not self.window._save_library():
                self.lib.links, self.lib.automatic = old
            else:
                self.last = object()
                self.problem = ""
        dialog.deleteLater()
        self.editing = False
        self.sync()

    def sync(self):
        if self.stopped:
            return
        self.watch.set_running_rules({app.casefold() for app, (_, mode) in self.lib.links.items()
                                      if mode == "running"})
        if self.lib.automatic:
            self.watch.start()
        else:
            self.watch.stop()
        self.schedule()

    def unavailable(self, message):
        if self.lib.automatic and not self.editing:
            self.window._notify(message, error=True)

    def schedule(self):
        if not self.stopped and not self.editing and (self.lib.automatic or self.lib.return_to):
            self.timer.start(700)

    def target(self):
        if self.lib.automatic:
            return match(self.lib.links, self.watch.focused, self.watch.running())
        return None

    def retry(self):
        self.problem = ""
        self.last = object()
        self.sync()

    def manual(self):
        # An explicit selection takes precedence until a different rule matches.
        self.last = self.target()
        self.lib.return_to = None
        self.problem = ""

    def evaluate(self, checked=False):
        w = self.window
        self.timer.stop()
        if self.stopped or self.editing or self.problem or not w.connected:
            return
        if self.lib.automatic and not self.watch.ready:
            return
        target = self.target()
        if self.last == target:
            return
        if not target and not self.lib.return_to:
            self.last = None
            return
        if w.mouse_asleep:
            return  # Wake-up readings schedule another evaluation.
        if w.busy or self.switching or w.reading_dpi or w.checking_battery:
            self.schedule()
            return
        if (QApplication.activeModalWidget() or w.profile.menu().isVisible()
                or w.buttons.save.isEnabled() or w.pointer.apply.isEnabled()
                or w.lighting.save.isEnabled() or w.macros.apply.isEnabled()):
            self.timer.start(3000)
            return
        if not checked and w.state.dpi:
            # The physical button works even with tray DPI monitoring disabled.
            # Sample once before saving or comparing the active stage.
            cached = w.state.dpi
            w.reading_dpi = True

            def read(mouse):
                try:
                    return mouse.optional(lambda: mouse.poll_dpi(cached))
                except MouseAsleep:
                    return MouseAsleep

            def sampled(dpi):
                w.reading_dpi = False
                if dpi is MouseAsleep:
                    w.mouse_asleep = True
                    return
                if self.stopped or self.timer.isActive() or self.target() != target:
                    return
                if dpi and dpi != w.state.dpi and not w.busy:
                    w.state.dpi = dpi
                    w.pointer.follow_dpi(dpi)
                self.evaluate(checked=True)

            w.worker.submit(read, sampled)
            return
        if target and not self.lib.return_to:
            self.lib.return_to = {"name": self.lib.active, "settings": library.snapshot(w.state)}
            if not w._save_library():
                self.lib.return_to = None
                return
        self.last = target
        self.switching = True
        w.pages.setEnabled(False)
        w.profile.setEnabled(False)
        if target:
            w._use_profile(target, automatic=True)
        else:
            w._use_profile(self.lib.return_to.get("name"), automatic=True, restore=True)

    def finish(self, problem=""):
        self.switching = False
        self.problem = problem
        self.window.pages.setEnabled(True)
        self.window.profile.setEnabled(True)
        if not problem:
            self.schedule()

    def stop(self):
        self.stopped = True
        self.timer.stop()
        self.watch.stop()
