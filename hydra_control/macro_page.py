"""The Macros page: make, record and edit macros."""
import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QInputDialog, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from . import macros
from .pages import split
from .widgets import KeyCapture, Recorder, button, label, spin


class MacroPage(QWidget):
    save = Signal(object, str, list)  # macro, new name, new steps
    delete = Signal(object)

    def __init__(self, library):
        super().__init__()
        self.setObjectName("page")
        self.library = library
        self.macro = None

        self.names = QListWidget()
        self.names.setAccessibleName("Macros")
        self.names.currentRowChanged.connect(self._picked)
        side = QVBoxLayout()
        side.setSpacing(12)
        side.addWidget(button("New macro", "", self.new))
        side.addWidget(self.names, 1)
        self.memory = label("", "muted", wrap=True)
        self.memory.setToolTip("Deleted and edited macros keep their space on the mouse until "
                               "Razer's own software cleans it up.")
        side.addWidget(self.memory)

        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.name.setAccessibleName("Macro name")
        self.name.textEdited.connect(self._changed)
        self.steps = QListWidget()
        self.steps.setAccessibleName("Steps")
        self.steps.setDragDropMode(QAbstractItemView.InternalMove)
        self.steps.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.steps.model().rowsMoved.connect(self._changed)
        self.steps.itemDoubleClicked.connect(self._edit_wait)
        QShortcut(QKeySequence.Delete, self.steps, self._remove, context=Qt.WidgetShortcut)
        self.length = label("", "muted")
        self.remove = button("Remove step", "quiet", self._remove)
        self.clear = button("Clear all", "quiet", self._clear)
        self.steps.itemSelectionChanged.connect(
            lambda: self.remove.setEnabled(bool(self.steps.selectedItems())))
        under = QHBoxLayout()
        under.addWidget(self.length)
        under.addStretch()
        under.addWidget(self.remove)
        under.addWidget(self.clear)
        editor = QWidget()
        box = QVBoxLayout(editor)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        box.addWidget(self.name)
        box.addWidget(self.steps, 1)
        box.addLayout(under)
        box.addWidget(label("Drag steps to reorder them. Double-click a wait to change it.",
                            "muted", True))
        empty = QWidget()
        box = QVBoxLayout(empty)
        box.setSpacing(12)
        box.addStretch()
        for w in (label("Make your first macro", "title"),
                  label("Record keys and clicks, then give the macro to a button "
                        "on the Buttons page.", "muted"),
                  button("New macro", "primary", self.new)):
            box.addWidget(w, 0, Qt.AlignHCenter)
        box.addStretch()
        self.middle = QStackedWidget()
        self.middle.addWidget(empty)
        self.middle.addWidget(editor)

        left = QHBoxLayout()
        left.setContentsMargins(24, 20, 24, 20)
        left.setSpacing(24)
        self.side = QWidget()
        side.setContentsMargins(0, 0, 0, 0)
        self.side.setLayout(side)
        self.side.setFixedWidth(200)
        left.addWidget(self.side)
        left.addWidget(self.middle, 1)

        self.record = Recorder()
        self.record.step.connect(lambda s: self._insert([s]))
        self.timing = QCheckBox("Keep my timing")
        self.timing.setToolTip("Off: a short, even wait between steps")
        self.timing.toggled.connect(lambda on: setattr(self.record, "timing", on))
        self.shortcut = KeyCapture()
        self.shortcut.setObjectName("")
        self.shortcut.show_keys("Key or shortcut")
        self.shortcut.captured.connect(lambda m, k: self._insert(macros.tap(m, k)))
        clicks = QHBoxLayout()
        clicks.setSpacing(6)
        for name in macros.CLICKS:
            b = button(name.split()[0], "", lambda n=name: self._insert(macros.click(n)))
            b.setAccessibleName(f"Add {name.lower()}")
            clicks.addWidget(b, 1)
        self.wait = spin(1, macros.MAX_WAIT, 100, " ms")
        self.wait.setAccessibleName("Wait")
        wait = QHBoxLayout()
        wait.setSpacing(6)
        wait.addWidget(self.wait, 1)
        wait.addWidget(button("Add wait", "", lambda: self._insert([("wait", self.wait.value())])))
        self.apply = button("Save macro", "primary", self._save)
        self.trash = button("Delete macro", "quiet", lambda: self.delete.emit(self.macro))
        inspector = QVBoxLayout()
        self.setLayout(split(left, inspector))
        self.inspector = inspector.parentWidget()
        for w in (label("Record", "heading"), self.record, self.timing):
            inspector.addWidget(w)
        inspector.addSpacing(10)
        for w in (label("Add a step", "heading"), self.shortcut):
            inspector.addWidget(w)
        inspector.addWidget(label("Mouse click", "muted"))
        inspector.addLayout(clicks)
        inspector.addLayout(wait)
        inspector.addStretch()
        inspector.addWidget(self.apply)
        inspector.addWidget(self.trash)
        self.show_library()

    # The list of macros
    def show_library(self, select=None):
        """Redraw from the library, keeping the selection and any unsaved edits."""
        items = list(self.library.macros.values())
        keep = select or self.macro
        self.names.blockSignals(True)
        self.names.clear()
        for m in items:
            self.names.addItem(m.name)
        row = next((i for i, m in enumerate(items) if m is keep), 0 if items else -1)
        self.names.setCurrentRow(row)
        self.names.blockSignals(False)
        chosen = items[row] if items else None
        if chosen is not self.macro:
            self._show(chosen)
        self.side.setVisible(bool(items))
        self.inspector.setVisible(bool(items))
        self.middle.setCurrentIndex(1 if items else 0)
        self._changed()

    def show_memory(self, memory):
        self.memory.setText(f"{memory[0] // 1024} of {memory[1] // 1024} KB free on the mouse"
                            if memory else "The mouse doesn't report macro memory.")

    def _show(self, macro):
        self.macro = macro
        self.steps.clear()
        self.name.setText(macro.name if macro else "")
        for s in macro.steps if macro else ():
            self.steps.addItem(self._item(s))
        self._changed()

    def _picked(self, row):
        chosen = list(self.library.macros.values())[row] if row >= 0 else None
        if chosen is self.macro:
            return
        if self._may_leave():
            self._show(chosen)
        else:
            self.show_library()

    def _may_leave(self):
        return not self.apply.isEnabled() or QMessageBox.question(
            self, "Unsaved macro", f"Discard your changes to {self.macro.name}?",
            QMessageBox.Discard | QMessageBox.Cancel) == QMessageBox.Discard

    def new(self):
        if self._may_leave():
            self.show_library(self.library.new_macro())
            self.name.setFocus()
            self.name.selectAll()

    # Steps
    @staticmethod
    def _item(step):
        item = QListWidgetItem(macros.describe(step))
        item.setData(Qt.UserRole, json.dumps(step))
        item.setFlags(item.flags() & ~Qt.ItemIsDropEnabled)
        return item

    def draft(self):
        return [tuple(json.loads(self.steps.item(i).data(Qt.UserRole)))
                for i in range(self.steps.count())]

    def _insert(self, steps):
        rows = [self.steps.row(i) for i in self.steps.selectedItems()]
        at = max(rows) + 1 if rows else self.steps.count()
        for i, s in enumerate(steps):
            self.steps.insertItem(at + i, self._item(s))
        self.steps.clearSelection()
        last = self.steps.item(at + len(steps) - 1)
        if rows:
            last.setSelected(True)  # the next step goes after this one
        self.steps.scrollToItem(last)
        self._changed()

    def _remove(self):
        for item in self.steps.selectedItems():
            self.steps.takeItem(self.steps.row(item))
        self._changed()

    def _clear(self):
        self.steps.clear()
        self._changed()

    def _edit_wait(self, item):
        step = json.loads(item.data(Qt.UserRole))
        if step[0] != "wait":
            return
        ms, ok = QInputDialog.getInt(self, "Wait", "Milliseconds:", step[1], 1, macros.MAX_WAIT)
        if ok:
            item.setText(macros.describe(("wait", ms)))
            item.setData(Qt.UserRole, json.dumps(["wait", ms]))
            self._changed()

    def _changed(self, *_):
        steps = self.draft()
        problem = ""
        try:
            macros.encode(steps)
        except ValueError as e:
            problem = str(e)
        ms = sum(s[1] for s in steps if s[0] == "wait")
        self.length.setText(problem if steps and problem else
                            f"{len(steps)} steps, {ms / 1000:.2f} s" if steps else "No steps yet")
        self.clear.setEnabled(bool(steps))
        self.remove.setEnabled(bool(self.steps.selectedItems()))
        name = self.name.text().strip()
        m = self.macro
        # An interrupted write (stored == "") can be repeated by saving again.
        self.apply.setEnabled(bool(m and name and not problem) and
                              (steps != m.steps or name != m.name or m.stored == ""))

    def _save(self):
        self.record.setChecked(False)
        self.save.emit(self.macro, self.name.text().strip(), self.draft())
