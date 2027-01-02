"""Link saved profiles to applications and coordinate automatic changes."""
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QListWidget,
    QInputDialog, QLineEdit, QListWidgetItem, QMenu, QScrollArea, QVBoxLayout)

from . import library
from .app_names import AppNames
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


class AppPicker(QDialog):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.setWindowTitle("Add app")
        self.resize(410, 420)
        self.watch = dialog.watch
        self.names = dialog.names
        self.linked = {k.casefold() for k in dialog.links}
        self.key = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.addWidget(label("Add an app or game", "title"))
        self.search = QLineEdit(placeholderText="Search open apps…")
        layout.addWidget(self.search)
        self.list = QListWidget()
        layout.addWidget(self.list)
        self.status = label("Looking for open apps…", "muted", True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        footer.addWidget(button("Enter ID manually", "quiet", self.manual))
        footer.addStretch()
        footer.addWidget(button("Cancel", "", self.reject))
        self.add = button("Add", "primary", self.choose)
        self.add.setEnabled(False)
        footer.addWidget(self.add)
        layout.addLayout(footer)
        self.add.setDefault(True)
        self.search.textChanged.connect(self.filter)
        self.list.itemActivated.connect(self.choose)
        self.list.currentRowChanged.connect(lambda row: self.add.setEnabled(row >= 0))
        self.watch.changed.connect(self.populate)
        self.watch.error.connect(self.status.setText)
        if self.watch.ready:
            self.populate()
        else:
            self.watch.stop()
            self.watch.start()

    def populate(self):
        current = self.list.currentItem()
        selected = current.data(Qt.UserRole) if current else None
        self.list.clear()
        for key in self.names.choices(self.watch):
            if key.casefold() in self.linked:
                continue
            item = QListWidgetItem(self.names.title(key))
            item.setData(Qt.UserRole, key)
            item.setToolTip(key)
            self.list.addItem(item)
            if key == selected:
                self.list.setCurrentItem(item)
        self.filter()

    def filter(self):
        query = self.search.text().strip().casefold()
        visible = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(query not in item.text().casefold())
            if not item.isHidden():
                visible.append(i)
        if self.list.currentRow() not in visible:
            self.list.setCurrentRow(visible[0] if visible else -1)
        self.status.setText("Open the app to see it here." if not visible else "Select an app to link it.")

    def manual(self):
        value, ok = QInputDialog.getText(self, "Add app", "Window class or app ID")
        key = value.strip().removesuffix(".desktop")
        if ok and key:
            if key.casefold() in self.linked:
                self.status.setText("This app is already linked.")
                return
            self.key = key
            self.accept()

    def choose(self):
        if item := self.list.currentItem():
            self.key = item.data(Qt.UserRole)
            self.accept()


class LinkDialog(QDialog):
    def __init__(self, window, watch):
        super().__init__(window)
        self.lib = window.library
        self.links = {key: rule.copy() for key, rule in self.lib.links.items()}
        self.aliases = self.lib.aliases.copy()
        self.names = AppNames()
        self.watch = watch
        self.setWindowTitle("Hydra Control · Automatic profiles")
        self.resize(716, 404)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(16)
        header = QHBoxLayout()
        header.addWidget(label("Automatic profiles", "title"))
        header.addStretch()
        self.enabled = QCheckBox("Enabled")
        self.enabled.setChecked(self.lib.automatic or not self.links)
        header.addWidget(self.enabled)
        layout.addLayout(header)
        layout.addWidget(label("Choose a mouse profile for each app or game.", "muted"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(200)
        layout.addWidget(self.scroll, 1)
        self.redraw()
        hint = label("Focused apps take priority. When no apps match, your previous settings return.",
                     "muted", True)
        hint.setToolTip("If several apps are running, the first matching rule wins.")
        layout.addWidget(hint)
        footer = QHBoxLayout()
        footer.addWidget(button("＋  Add app", "", self.pick))
        footer.addStretch()
        footer.addWidget(button("Cancel", "quiet", self.reject))
        footer.addWidget(button("Save changes", "primary", self.accept))
        layout.addLayout(footer)

    def pick(self):
        picker = AppPicker(self)
        if picker.exec() and picker.key:
            self.links[picker.key] = [self.lib.active or next(iter(self.lib.profiles)), "focus"]
            self.redraw()
            self.scroll.ensureWidgetVisible(self.controls[picker.key][0])
        picker.deleteLater()

    def rename(self, key):
        name, ok = QInputDialog.getText(self, "Display name", "App name (leave blank for automatic)",
                                        text=self.aliases.get(key, self.names.title(key)))
        if ok:
            if name.strip():
                self.aliases[key] = name.strip()
            else:
                self.aliases.pop(key, None)
            self.redraw()

    def unlink(self, key):
        del self.links[key]
        self.aliases.pop(key, None)
        self.redraw()

    def redraw(self):
        card = QFrame()
        card.setObjectName("card")
        grid = QGridLayout(card)
        grid.setContentsMargins(16, 16, 16, 16)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(16)
        self.controls = {}
        if not self.links:
            empty = label("Add an app or game to get started.", "muted")
            empty.setAlignment(Qt.AlignCenter)
            grid.addWidget(empty)
        else:
            grid.addWidget(label("App or game", "muted"), 0, 0, 1, 2)
            grid.addWidget(label("Profile", "muted"), 0, 2)
            grid.addWidget(label("Switch", "muted"), 0, 3)
            grid.setColumnStretch(1, 4)
            grid.setColumnStretch(2, 4)
            grid.setColumnStretch(3, 4)
            for index, key in enumerate(self.links, 1):
                self.row(grid, index, key)
            grid.setRowStretch(len(self.links) + 1, 1)
        if old := self.scroll.takeWidget():
            old.deleteLater()
        self.scroll.setWidget(card)
        card.setAutoFillBackground(False)

    def row(self, grid, index, key):
        rule = self.links[key]
        name = self.aliases.get(key) or self.names.title(key)
        badge = label(name[:1].upper())
        badge.setFixedSize(34, 34)
        badge.setAlignment(Qt.AlignCenter)
        colors = [("#422e29", "#ff997c"), ("#213c3b", "#84d7c1"),
                  ("#2c3045", "#b5bfff"), ("#413921", "#f5cf82")]
        bg, fg = colors[(index - 1) % len(colors)]
        badge.setStyleSheet(f"background:{bg};color:{fg};border-radius:9px;font-size:16px;font-weight:700")
        title = label("", "heading")
        title.setTextFormat(Qt.PlainText)
        title.setText(title.fontMetrics().elidedText(name, Qt.ElideRight, 145))
        title.setToolTip(f"{name}\n{key}")
        profile = QComboBox()
        profile.addItems(list(self.lib.profiles))
        profile.setCurrentText(rule[0])
        profile.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        profile.setAccessibleName(f"Profile for {name}")
        mode = QComboBox()
        for value, text in MODES.items():
            mode.addItem(text, value)
        mode.setCurrentIndex(mode.findData(rule[1]))
        mode.setAccessibleName(f"Switch mode for {name}")
        mode.setToolTip("While focused follows the active window. While running stays on after Alt+Tab.")
        self.controls[key] = profile, mode

        def update():
            self.links[key] = [profile.currentText(), mode.currentData()]

        profile.currentTextChanged.connect(update)
        mode.currentIndexChanged.connect(update)
        more = button("•••", "quiet")
        more.setAccessibleName(f"Options for {name}")
        more.setStyleSheet("QPushButton::menu-indicator {width:0;} QPushButton {padding: 7px;}")
        menu = QMenu(more)
        menu.addAction("Rename…", lambda: self.rename(key))
        menu.addAction("Remove", lambda: self.unlink(key))
        more.setMenu(menu)
        for col, widget in enumerate((badge, title, profile, mode, more)):
            grid.addWidget(widget, index, col)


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
            old = self.lib.links, self.lib.automatic, self.lib.aliases
            self.lib.aliases = dialog.aliases
            self.lib.links = dialog.links
            self.lib.automatic = bool(dialog.links and dialog.enabled.isChecked())
            if not self.window._save_library():
                self.lib.links, self.lib.automatic, self.lib.aliases = old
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
        if (QApplication.activeModalWidget() or w.has_drafts()
                or (w.profile is not None and w.profile.menu().isVisible())):
            self.timer.start(3000)
            return
        if w.settings_stale:
            # Snapshot the reconnected mouse before saving the return profile.
            # A successful refresh schedules another evaluation.
            w.refresh()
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
                    w.follow_dpi(dpi)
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
        w.set_switching(True)
        if target:
            w._use_profile(target, automatic=True)
        else:
            w._use_profile(self.lib.return_to.get("name"), automatic=True, restore=True)

    def finish(self, problem=""):
        self.switching = False
        self.problem = problem
        self.window.set_switching(False)
        if not problem:
            self.schedule()

    def stop(self):
        self.stopped = True
        self.timer.stop()
        self.watch.stop()
