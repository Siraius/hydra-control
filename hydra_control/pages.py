"""The four pages: buttons, pointer, scroll wheel and lighting."""
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy,
    QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import actions, theme
from .mouse import HYPERSHIFT, DPI_MAX, DPI_MIN, EFFECTS, MAX_STAGES, POLL_RATES, ZONES, Dpi
from .stage import Stage, button_name
from .widgets import DpiTrack, KeyCapture, Segmented, Switch, WheelFeel, button, label, spin

SHORTCUTS = {"Copy": ("C", ["Ctrl"]), "Paste": ("V", ["Ctrl"]), "Cut": ("X", ["Ctrl"]),
             "Undo": ("Z", ["Ctrl"]), "Redo": ("Z", ["Ctrl", "Shift"]), "Save": ("S", ["Ctrl"]),
             "New tab": ("T", ["Ctrl"]), "Close tab": ("W", ["Ctrl"]),
             "Switch app": ("Tab", ["Alt"])}


def split(left, inspector):
    """A page with the mouse on the left and a fixed-width inspector on the right."""
    page = QHBoxLayout()
    page.setContentsMargins(0, 0, 0, 0)
    page.setSpacing(0)
    page.addLayout(left, 1)
    side = QFrame()
    side.setObjectName("inspector")
    side.setFixedWidth(330)
    side.setLayout(inspector)
    inspector.setContentsMargins(24, 24, 24, 20)
    inspector.setSpacing(12)
    page.addWidget(side)
    return page


class ButtonsPage(QWidget):
    assign = Signal(int, bytes)
    restore = Signal()
    make_macro = Signal()

    def __init__(self, library):
        super().__init__()
        self.setObjectName("page")
        self.library = library
        self.current = {}  # mapping key -> action
        self.layer = 0     # 0, or HYPERSHIFT to edit what buttons do while it's held
        self.stage = Stage()
        self.plate = Segmented({"12 buttons": 12, "6 buttons": 6, "2 buttons": 2})
        self.plate.set_value(12)
        self.plate.chosen.connect(self._view)
        bar = QHBoxLayout()
        bar.addWidget(label("Side plate", "muted"))
        bar.addSpacing(12)
        bar.addWidget(self.plate)
        bar.addSpacing(12)
        self.attached = None
        self.plate_note = label("", "muted")
        self.show_attached = button("", "quiet", lambda: self._view(self.attached))
        bar.addWidget(self.plate_note)
        bar.addWidget(self.show_attached)
        bar.addStretch()
        self.layers = Segmented({"Standard": 0, "Hypershift": HYPERSHIFT})
        self.layers.set_value(0)
        self.layers.chosen.connect(self._set_layer)
        bar.addWidget(self.layers)
        self.hint = label("", "muted", wrap=True)
        left = QVBoxLayout()
        left.setContentsMargins(24, 20, 24, 16)
        left.setSpacing(10)
        left.addLayout(bar)
        left.addWidget(self.hint)
        left.addWidget(self.stage, 1)

        self.title = label("", "title")
        self.now = label("", "muted", wrap=True)
        self.kind = Segmented({"Keys": "key", "Mouse": "mouse", "Media": "media",
                               "Macro": "macro", "Other": "other"})
        for b in self.kind.buttons.values():
            b.setStyleSheet("padding: 6px 2px")
        self.kind.chosen.connect(self._set_kind)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._key_panel())
        self.stack.addWidget(self._mouse_panel())
        self.stack.addWidget(self._media_panel())
        self.stack.addWidget(self._macro_panel())
        self.stack.addWidget(self._other_panel())
        self.save = button("Save to mouse", "primary", self._save)
        restore = button("Restore original mappings", "quiet", self.restore.emit)
        inspector = QVBoxLayout()
        self.setLayout(split(left, inspector))
        for w in (self.title, self.now, self.kind):
            inspector.addWidget(w)
        inspector.addWidget(self.stack, 1)
        inspector.addWidget(self.save)
        inspector.addWidget(restore)
        self.stage.selected.connect(self._load)
        self._load(self.stage.current)
        self.show_plate(None)

    def _key_panel(self):
        panel = QWidget()
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(10)
        self.capture = KeyCapture()
        self.capture.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.capture.captured.connect(self._set_key)
        box.addWidget(self.capture)
        box.addWidget(label("Click the box and press your keys, or choose them:", "muted", True))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.mods = {}
        for m in actions.MODIFIERS:
            b = button(m, "", self._changed)
            b.setCheckable(True)
            b.setStyleSheet("padding: 7px 4px")
            self.mods[m] = b
            row.addWidget(b, 1)
        box.addLayout(row)
        self.key = QComboBox()
        self.key.setAccessibleName("Key")
        self.key.setMaxVisibleItems(14)
        self.key.addItems(actions.KEY_USAGE)
        self.key.activated.connect(self._changed)
        box.addWidget(self.key)
        box.addSpacing(6)
        box.addWidget(label("Common shortcuts", "heading"))
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, (key, mods)) in enumerate(SHORTCUTS.items()):
            b = button(name, "", lambda k=key, m=mods: self._set_key(m, k))
            b.setToolTip("+".join([*mods, key]))
            b.setStyleSheet("padding: 7px 4px")
            grid.addWidget(b, i // 3, i % 3)
        box.addLayout(grid)
        box.addStretch()
        return panel

    def _mouse_panel(self):
        panel = QWidget()
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(6)
        self.mouse_buttons = {}
        for name in actions.MOUSE_BUTTONS:
            b = button(name, "", lambda n=name: self._set_mouse(n))
            b.setCheckable(True)
            self.mouse_buttons[name] = b
            box.addWidget(b)
        box.addStretch()
        return panel

    def _media_panel(self):
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setSpacing(6)
        self.media = {}
        for i, name in enumerate(actions.MEDIA_KEYS):
            b = button(name, "", lambda n=name: self._pick(self.media, n))
            b.setCheckable(True)
            b.setStyleSheet("padding: 7px 2px")
            self.media[name] = b
            grid.addWidget(b, i // 2, i % 2)
        grid.setRowStretch(grid.rowCount(), 1)
        return panel

    def _macro_panel(self):
        self.macro_stack = QStackedWidget()
        none = QWidget()
        box = QVBoxLayout(none)
        box.setContentsMargins(0, 8, 0, 0)
        box.setSpacing(12)
        box.addWidget(label("There are no saved macros yet.", "muted", True))
        box.addWidget(button("Make a macro", "", self.make_macro.emit))
        box.addStretch()
        panel = QWidget()
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 8, 0, 0)
        box.setSpacing(8)
        self.macro = QComboBox()
        self.macro.setAccessibleName("Macro")
        self.macro.activated.connect(self._changed)
        box.addWidget(self.macro)
        box.addSpacing(8)
        box.addWidget(label("How it plays", "heading"))
        self.modes = {}
        for mode, name in ((actions.MACRO_TIMES, "Play when pressed"),
                           (actions.MACRO_HELD, "Repeat while held"),
                           (actions.MACRO_TOGGLE, "Press to start, press to stop")):
            b = button(name, "", lambda m=mode: self._pick(self.modes, m))
            b.setCheckable(True)
            self.modes[mode] = b
            box.addWidget(b)
        self.times = spin(1, 255, 1)
        self.times.setAccessibleName("Times to play")
        self.times.valueChanged.connect(self._changed)
        row = QHBoxLayout()
        self.times_label = label("Times to play", "muted")
        row.addWidget(self.times_label, 1)
        row.addWidget(self.times)
        box.addLayout(row)
        box.addStretch()
        self.macro_stack.addWidget(none)
        self.macro_stack.addWidget(panel)
        return self.macro_stack

    def _other_panel(self):
        panel = QWidget()
        box = QVBoxLayout(panel)
        box.setContentsMargins(0, 8, 0, 0)
        box.setSpacing(6)
        self.others = {}
        for value, name in (("default", ""), ("standard", "Same as Standard"),
                            ("off", "Turn this button off"),
                            ("hypershift", "Use as the Hypershift key")):
            b = button(name, "", lambda v=value: self._pick(self.others, v))
            b.setCheckable(True)
            self.others[value] = b
            box.addWidget(b)
        box.addSpacing(6)
        box.addWidget(label("While you hold the Hypershift key, every button does its "
                            "second job from the Hypershift view.", "muted", True))
        box.addStretch()
        return panel

    @property
    def key_id(self):
        return self.stage.current | self.layer

    def _set_layer(self, layer):
        self.layers.set_value(layer)
        self.layer = layer
        self._show_layer()
        self._load(self.stage.current)

    def _show_layer(self):
        self.stage.buttons = {k & 0xFF: a for k, a in self.current.items()
                              if k & HYPERSHIFT == self.layer}
        self.stage.update()
        holders = [button_name(k).lower() for k, a in self.current.items()
                   if k < HYPERSHIFT and actions.is_hypershift(a)]
        self.hint.setText(  # empty, not hidden, so the picture doesn't move
            "" if not self.layer else
            f"These work while you hold the {' or '.join(holders)}." if holders else
            "No button is the Hypershift key yet. Choose one in the Standard view, under Other.")

    def show_library(self):
        """The macros or their names changed."""
        chosen = self.macro.currentData()
        self.macro.clear()
        for m in self.library.macros.values():
            if m.steps:
                self.macro.addItem(m.name, m.id)
        self.macro.setCurrentIndex(self.macro.findData(chosen))
        self.macro_stack.setCurrentIndex(1 if self.macro.count() else 0)
        self.stage.update()
        if self.save.isEnabled():
            self._changed()
        else:
            self._load(self.stage.current)

    def _view(self, plate):
        self.plate.set_value(plate)
        self.stage.set_plate(plate)
        self._note_plate()

    def _note_plate(self):
        elsewhere = bool(self.attached) and self.attached != self.stage.plate
        self.show_attached.setVisible(elsewhere)
        self.show_attached.setText(f"Show attached ({self.attached})")
        self.plate_note.setVisible(self.attached is not None and not elsewhere)
        self.plate_note.setText("Attached now" if self.attached else "No plate attached")
        self.plate_note.setStyleSheet(f"color: {theme.GOOD}" if self.attached else "")

    def show_plate(self, plate):
        """Follow the plate on the mouse, unless that would drop an unsaved change."""
        changed = plate != self.attached
        self.attached = plate
        editing_side = self.stage.current in self.stage.keys and self.save.isEnabled()
        if changed and plate and not editing_side:
            self._view(plate)
        self._note_plate()

    def _set_key(self, modifiers, key):
        for m, b in self.mods.items():
            b.setChecked(m in modifiers)
        self.key.setCurrentText(key)
        self._changed()

    def _set_mouse(self, name):
        self._pick(self.mouse_buttons, name)

    def _pick(self, choices, value):
        self._check(choices, value)
        self._changed()

    @staticmethod
    def _check(choices, value):
        for v, b in choices.items():
            b.setChecked(v == value)

    @staticmethod
    def _checked(choices):
        return next((v for v, b in choices.items() if b.isChecked()), None)

    def _set_kind(self, kind):
        self.kind.set_value(kind)
        if kind is not None:
            self.stack.setCurrentIndex(list(self.kind.buttons).index(kind))
        self._changed()

    def _load(self, bid):
        """Show a button's saved action in the inspector."""
        action = self.current.get(self.key_id)
        factory = actions.factory(bid)
        # Holding this button is what shows the layer, so it can't do anything else there.
        fixed = bool(self.layer) and actions.is_hypershift(self.current.get(bid))
        self.title.setText(button_name(bid))
        self.now.setText("This is the Hypershift key itself." if fixed else
                         f"Now: {actions.describe(action)}" if action
                         else "The mouse doesn't report this button.")
        self.kind.setEnabled(not fixed)
        self.stack.setEnabled(not fixed)
        self.others["default"].setVisible(factory is not None)
        self.others["default"].setText(f"Factory default: {actions.describe(factory)}")
        self.others["standard"].setVisible(bool(self.layer))
        self.others["hypershift"].setVisible(not self.layer)
        self._check(self.others, {"Off": "off", "Hypershift": "hypershift"}.get(
            actions.describe(action)))
        parsed = action and actions.parse_keyboard(action)
        mouse = action and actions.describe(action) in actions.MOUSE_BUTTONS
        for m, b in self.mods.items():
            b.setChecked(bool(parsed) and m in parsed[0])
        self.key.setCurrentIndex(self.key.findText(parsed[1]) if parsed else -1)
        self._check(self.mouse_buttons, mouse and actions.describe(action))
        media = action and action[0] == actions.MEDIA
        self._check(self.media, media and actions.describe(action))
        mid = actions.macro_id(action)
        self.macro.setCurrentIndex(self.macro.findData(mid))
        self._check(self.modes, action[0] if mid is not None else actions.MACRO_TIMES)
        self.times.setValue(max(1, action[4]) if mid is not None
                            and action[0] == actions.MACRO_TIMES else 1)
        self._set_kind("mouse" if mouse else "media" if media else "macro" if mid is not None
                       else "other" if self._checked(self.others) else "key")

    def draft(self):
        kind = self.kind.value()
        if kind == "other":
            return {"default": actions.factory(self.stage.current), "off": actions.OFF,
                    "standard": self.current.get(self.stage.current),
                    "hypershift": actions.HYPERSHIFT_KEY}.get(self._checked(self.others))
        if kind == "mouse":
            name = self._checked(self.mouse_buttons)
            return actions.mouse_button(name) if name else None
        if kind == "media":
            name = self._checked(self.media)
            return actions.media(name) if name else None
        if kind == "macro":
            if self.macro.currentIndex() < 0:
                return None
            return actions.macro(self.macro.currentData(), self._checked(self.modes),
                                 self.times.value())
        if self.key.currentIndex() < 0:
            return None
        return actions.keyboard(self.key.currentText(),
                                [m for m, b in self.mods.items() if b.isChecked()])

    def _changed(self, *_):
        draft = self.draft()
        self.capture.show_keys(actions.describe(draft) if draft and self.kind.value() == "key"
                               else "Click to record keys")
        for w in (self.times, self.times_label):
            w.setEnabled(self._checked(self.modes) == actions.MACRO_TIMES)
        saved = self.current.get(self.key_id)
        self.save.setEnabled(bool(draft and saved) and not actions.same(draft, saved))

    def _save(self):
        self.assign.emit(self.key_id, self.draft())

    def show_state(self, buttons):
        self.current.update(buttons)
        self._show_layer()
        if self.key_id in buttons:
            self._load(self.stage.current)


def _centered():
    """A scrollable page with one centered column. Returns (scroll area, column layout)."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    body = QWidget()
    body.setObjectName("scrollbody")
    outer = QHBoxLayout(body)
    outer.setContentsMargins(32, 28, 32, 28)
    column = QWidget()
    column.setMaximumWidth(940)
    box = QVBoxLayout(column)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(16)
    outer.addStretch(1)
    outer.addWidget(column, 100)
    outer.addStretch(1)
    area.setWidget(body)
    return area, box


def _row(title, text, control):
    row = QHBoxLayout()
    words = QVBoxLayout()
    words.setSpacing(3)
    words.addWidget(label(title, "heading"))
    words.addWidget(label(text, "muted", wrap=True))
    row.addLayout(words, 1)
    row.addSpacing(24)
    row.addWidget(control)
    return row


def _card(*items):
    card = QFrame()
    card.setObjectName("card")
    box = QVBoxLayout(card)
    box.setContentsMargins(24, 20, 24, 20)
    box.setSpacing(18)
    for i in items:
        box.addLayout(i) if hasattr(i, "addLayout") else box.addWidget(i)
    return card


class PointerPage(QWidget):
    apply_dpi = Signal(object)
    apply_poll = Signal(int)
    apply_sleep = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.saved = None
        self.stages, self.active = [], 0
        area, column = _centered()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)

        self.track = DpiTrack()
        self.track.moved.connect(self._set_value)
        self.cells = []
        row = QHBoxLayout()
        row.setSpacing(10)
        for i in range(MAX_STAGES):
            cell = QWidget()
            box = QVBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(6)
            use = button(f"Stage {i + 1}", "", lambda n=i: self._use(n))
            use.setCheckable(True)
            spin = QSpinBox(minimum=DPI_MIN, maximum=DPI_MAX, singleStep=50)
            spin.setButtonSymbols(QSpinBox.NoButtons)
            spin.setAlignment(Qt.AlignCenter)
            spin.setGroupSeparatorShown(True)
            spin.setAccessibleName(f"Stage {i + 1} DPI")
            spin.valueChanged.connect(lambda v, n=i: self._set_value(n, v))
            box.addWidget(use)
            box.addWidget(spin)
            row.addWidget(cell, 1)
            self.cells.append((cell, use, spin))
        self.add = button("Add stage", "quiet", self._add)
        self.remove = button("Remove last", "quiet", self._remove)
        self.discard = button("Discard", "", self._discard)
        self.apply = button("Save DPI", "primary",
                            lambda: self.apply_dpi.emit(Dpi(list(self.stages), self.active)))
        foot = QHBoxLayout()
        for w in (self.add, self.remove):
            foot.addWidget(w)
        foot.addStretch()
        for w in (self.discard, self.apply):
            foot.addWidget(w)
        intro = QVBoxLayout()
        intro.setSpacing(3)
        intro.addWidget(label("DPI stages", "heading"))
        intro.addWidget(label("Drag the markers or type a value. Pick the stage to use now; "
                              "your DPI buttons step through the rest.", "muted", True))
        self.dpi_card = _card(intro, self.track, row, foot)
        column.addWidget(self.dpi_card)

        self.poll = Segmented({f"{hz:,} Hz": hz for hz in sorted(POLL_RATES)})
        self.poll.setFixedWidth(280)
        self.poll.chosen.connect(lambda hz: self.apply_poll.emit(hz))
        self.sleep = QComboBox()
        self.sleep.setAccessibleName("Sleep after")
        self.sleep.setFixedWidth(280)
        for m in range(1, 16):
            self.sleep.addItem(f"{m} minute{'s' if m > 1 else ''}", m)
        self.sleep.activated.connect(lambda _: self.apply_sleep.emit(self.sleep.currentData()))
        column.addWidget(_card(
            _row("Polling rate", "How often the mouse reports its position. Higher feels "
                 "smoother; lower saves battery.", self.poll),
            _row("Sleep when idle", "How long the mouse waits before it turns itself off.",
                 self.sleep)))
        column.addStretch()

    def _set_value(self, i, value):
        if i < len(self.stages) and self.stages[i][0] != value:
            self.stages[i] = (value, value)
            self._sync()

    def _use(self, i):
        self.active = i
        self._sync()

    def _add(self):
        x = min(DPI_MAX, self.stages[-1][0] * 2)
        self.stages.append((x, x))
        self._sync()

    def _remove(self):
        self.stages.pop()
        self.active = min(self.active, len(self.stages) - 1)
        self._sync()

    def _discard(self):
        self.show_dpi(self.saved)

    def _sync(self):
        for i, (cell, use, dpi) in enumerate(self.cells):
            cell.setVisible(i < len(self.stages))
            if i < len(self.stages):
                use.setChecked(i == self.active)
                use.setText(f"Stage {i + 1} · in use" if i == self.active else f"Stage {i + 1}")
                dpi.blockSignals(True)
                dpi.setValue(self.stages[i][0])
                dpi.blockSignals(False)
        self.track.show_values([x for x, _ in self.stages], self.active)
        self.add.setEnabled(0 < len(self.stages) < MAX_STAGES)
        self.remove.setEnabled(len(self.stages) > 1)
        dirty = self.saved is not None and Dpi(self.stages, self.active) != self.saved
        self.apply.setEnabled(dirty)
        self.discard.setEnabled(dirty)

    def show_dpi(self, dpi):
        self.dpi_card.setEnabled(dpi is not None)
        self.saved = dpi
        self.stages = list(dpi.stages) if dpi else []
        self.active = dpi.active if dpi else 0
        self._sync()

    def follow_dpi(self, dpi):
        """Take in what the mouse reports now, without losing edits that aren't saved."""
        if not self.apply.isEnabled():
            self.show_dpi(dpi)
            return
        picked = self.active != self.saved.active  # a stage chosen here but not saved
        self.saved = dpi
        if not picked:
            self.active = min(dpi.active, len(self.stages) - 1)
        self._sync()

    def show_poll(self, hz):
        self.poll.set_value(hz)

    def show_sleep(self, minutes):
        self.sleep.setEnabled(minutes is not None)
        self.sleep.setCurrentIndex(self.sleep.findData(minutes))


class ScrollPage(QWidget):
    apply = Signal(int, bool, bool)

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        area, column = _centered()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)
        column.addWidget(label("Wheel feel", "title"))
        row = QHBoxLayout()
        row.setSpacing(14)
        self.modes = []
        for kind, (title, text) in enumerate((
                ("Tactile", "Distinct, firm steps. Good for switching weapons."),
                ("Free spin", "No steps at all. Fly through long pages."),
                ("Precision tactile", "Smaller, lighter steps for finer control."))):
            card = WheelFeel(title, text, kind)
            card.clicked.connect(lambda _=False, k=kind: self._pick(k))
            self.modes.append(card)
            row.addWidget(card, 1)
        column.addLayout(row)
        self.accel = Switch("Scroll acceleration")
        self.reel = Switch("Smart Reel")
        for s in (self.accel, self.reel):
            s.clicked.connect(self._emit)
        column.addWidget(_card(
            _row("Smart Reel", "Starts in tactile steps and releases into free spin when you "
                 "flick the wheel quickly.", self.reel),
            _row("Scroll acceleration", "Covers more distance the faster you spin.", self.accel)))
        column.addStretch()

    def _pick(self, kind):
        for i, card in enumerate(self.modes):
            card.setChecked(i == kind)
        self._emit()

    def _emit(self, *_):
        mode = next((i for i, c in enumerate(self.modes) if c.isChecked()), 0)
        self.apply.emit(mode, self.accel.isChecked(), self.reel.isChecked())

    def show_state(self, scroll):
        self.shown = scroll
        self.setEnabled(scroll is not None)
        if scroll:
            for i, card in enumerate(self.modes):
                card.setChecked(i == scroll["mode"])
            self.accel.setChecked(scroll["acceleration"])
            self.reel.setChecked(scroll["smart_reel"])


class LightingPage(QWidget):
    apply = Signal(object)  # {zone: Light}; Signal(dict) can't carry integer keys
    SWATCHES = ("#FF3B30", "#FF7F2A", "#FFD60A", "#34D158", "#20D5C4",
                "#2F8CFF", "#8A5CFF", "#FF4FA3", "#FFFFFF")

    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.saved, self.draft = {}, {}
        self.stage = Stage(lighting=True)
        self.stage.selected.connect(self._load)
        left = QVBoxLayout()
        left.setContentsMargins(24, 20, 24, 16)
        left.addWidget(label("Click a part of the mouse to light it. "
                             "The picture previews your changes.", "muted"))
        left.addWidget(self.stage, 1)

        self.title = label("", "title")
        self.link = QCheckBox("Change all zones together")
        self.effects = {}
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, value) in enumerate(EFFECTS.items()):
            b = button(name, "", lambda v=value: self._change(effect=v))
            b.setCheckable(True)
            self.effects[value] = b
            grid.addWidget(b, i // 2, i % 2)
        self.color_area = QWidget()
        colors = QVBoxLayout(self.color_area)
        colors.setContentsMargins(0, 6, 0, 0)
        colors.setSpacing(10)
        colors.addWidget(label("Color", "heading"))
        swatches = QGridLayout()
        swatches.setSpacing(8)
        self.swatches = {}
        for i, code in enumerate(self.SWATCHES):
            c = QColor(code)
            rgb = (c.red(), c.green(), c.blue())
            b = button("", "", lambda v=rgb: self._change(color=v))
            b.setCheckable(True)
            b.setFixedHeight(34)
            b.setAccessibleName(code)
            b.setStyleSheet(f"QPushButton {{ background: {code}; color: {theme.BG}; padding: 0;"
                            f"font-size: 17px; font-weight: 800; border: 2px solid {code}; }}"
                            f"QPushButton:focus {{ border-color: {theme.TEXT}; }}")
            self.swatches[rgb] = b
            swatches.addWidget(b, i // 5, i % 5)
        self.custom = button("+", "", self._pick)
        self.custom.setFixedHeight(34)
        self.custom.setToolTip("Choose any color")
        self.custom.setAccessibleName("Choose any color")
        swatches.addWidget(self.custom, 1, 4)
        colors.addLayout(swatches)
        self.level = QSlider(Qt.Horizontal, minimum=0, maximum=100)
        self.level.setMinimumHeight(26)
        self.level.setAccessibleName("Brightness")
        self.level.valueChanged.connect(
            lambda v: self._change(brightness=round(v * 255 / 100)))
        self.percent = label("", "muted")
        bright = QHBoxLayout()
        bright.addWidget(label("Brightness", "heading"))
        bright.addStretch()
        bright.addWidget(self.percent)
        self.save = button("Save lighting", "primary", self._save)
        self.discard = button("Discard changes", "quiet", self._discard)
        inspector = QVBoxLayout()
        self.setLayout(split(left, inspector))
        inspector.addWidget(self.title)
        inspector.addWidget(self.link)
        inspector.addSpacing(6)
        inspector.addWidget(label("Effect", "heading"))
        inspector.addLayout(grid)
        inspector.addWidget(self.color_area)
        inspector.addSpacing(6)
        inspector.addLayout(bright)
        inspector.addWidget(self.level)
        inspector.addStretch()
        inspector.addWidget(self.save)
        inspector.addWidget(self.discard)

    def _change(self, **values):
        if not self.draft:
            return
        zone = self.stage.current
        self.draft[zone] = replace(self.draft[zone], **values)
        if self.link.isChecked():
            for z in self.draft:
                self.draft[z] = self.draft[zone]
        self._load(zone)

    def _pick(self):
        light = self.draft[self.stage.current]
        c = QColorDialog.getColor(QColor(*light.color), self, "Choose a color",
                                  QColorDialog.DontUseNativeDialog)
        if c.isValid():
            self._change(color=(c.red(), c.green(), c.blue()))

    def _load(self, zone):
        light = self.draft.get(zone)
        if not light:
            return
        self.title.setText(next(n for n, z in ZONES.items() if z == zone))
        for value, b in self.effects.items():
            b.setChecked(value == light.effect)
        self.color_area.setVisible(light.effect in (1, 2))
        for rgb, b in self.swatches.items():
            b.setChecked(rgb == light.color)
            b.setText("✓" if rgb == light.color else "")
        known = light.color in self.swatches
        self.custom.setText("+" if known else "")
        self.custom.setStyleSheet("" if known else f"background: {QColor(*light.color).name()};"
                                                   f"border: 2px solid {theme.TEXT}")
        percent = round(light.brightness * 100 / 255)
        self.level.blockSignals(True)
        self.level.setValue(percent)
        self.level.blockSignals(False)
        self.percent.setText(f"{percent}%")
        self.stage.lights = self.draft
        self.stage.update()
        dirty = self.draft != self.saved
        self.save.setEnabled(dirty)
        self.discard.setEnabled(dirty)

    def _save(self):
        self.apply.emit({z: l for z, l in self.draft.items() if l != self.saved[z]})

    def _discard(self):
        self.show_state(self.saved)

    def show_state(self, lights):
        self.setEnabled(lights is not None)
        if lights:
            self.saved, self.draft = dict(lights), dict(lights)
            self._load(self.stage.current)
