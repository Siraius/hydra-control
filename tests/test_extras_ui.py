"""Macros, media keys, Hypershift and profiles through the interface."""
import copy

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from hydra_control import actions, backup, library, macros
from hydra_control.mouse import HYPERSHIFT, Light
from test_ui import click, settle


def menu(w):
    w._fill_profile_menu()
    return {a.text(): a for a in w.profile.menu().actions() if a.text()}


def make_macro(w, key="C"):
    w.macros.new()
    w.macros._insert(macros.tap(["Ctrl"], key))
    w.macros.apply.click()
    return w.macros.macro


def give_macro(w, bid, macro):
    page = w.buttons
    click(page.stage, bid)
    page.kind.buttons["macro"].click()
    page.macro.setCurrentIndex(page.macro.findData(macro.id))
    page._changed()
    page.save.click()


def test_media_and_off(window):
    w, page = window, window.buttons
    click(page.stage, 0x42)
    page.kind.buttons["media"].click()
    page.media["Volume up"].click()
    page.save.click()
    settle(w)
    assert w.transport.buttons[1, 0x42] == actions.media("Volume up")
    assert page.kind.value() == "media" and page.media["Volume up"].isChecked()
    page.kind.buttons["other"].click()
    page.others["off"].click()
    page.save.click()
    settle(w)
    assert w.transport.buttons[1, 0x42] == actions.OFF and page.kind.value() == "other"


def test_hypershift_view(window):
    w, t, page = window, window.transport, window.buttons
    page.layers.buttons[HYPERSHIFT].click()
    assert "ring finger button" in page.hint.text()
    click(page.stage, 0x40)
    page._set_key(["Ctrl"], "S")
    page.save.click()
    settle(w)
    assert actions.describe(t.buttons[1, 0x40 | HYPERSHIFT]) == "Ctrl+S"
    assert t.buttons[1, 0x40] == actions.factory(0x40)
    page.kind.buttons["other"].click()
    page.others["standard"].click()
    page.save.click()
    settle(w)
    assert t.buttons[1, 0x40 | HYPERSHIFT] == actions.factory(0x40)
    click(page.stage, 0x39)  # the Hypershift key itself has no second job
    assert not page.kind.isEnabled() and not page.save.isEnabled()


def test_moving_the_hypershift_key(window):
    w, t, page = window, window.transport, window.buttons
    click(page.stage, 0x39)
    page.kind.buttons["mouse"].click()
    page.mouse_buttons["Back"].click()
    page.save.click()
    settle(w)
    assert t.buttons[1, 0x39] == t.buttons[1, 0x39 | HYPERSHIFT] == actions.mouse_button("Back")
    page.layers.buttons[HYPERSHIFT].click()
    assert "No button" in page.hint.text()
    page.layers.buttons[0].click()
    click(page.stage, 0x4B)
    page.kind.buttons["other"].click()
    page.others["hypershift"].click()
    page.save.click()
    settle(w)
    assert t.buttons[1, 0x4B] == t.buttons[1, 0x4B | HYPERSHIFT] == actions.HYPERSHIFT_KEY


def test_macro_life(window, monkeypatch):
    w, t, page = window, window.transport, window.buttons
    assert page.macro_stack.currentIndex() == 0
    m = make_macro(w)
    assert not t.macros and m.stored is None  # reaches the mouse once a button uses it
    give_macro(w, 0x40, m)
    page.modes[actions.MACRO_HELD].click()
    page.save.click()  # a second change while the first is still on its way
    settle(w)
    assert t.macros == {m.id: macros.encode(m.steps)}
    assert t.buttons[1, 0x40] == actions.macro(m.id, actions.MACRO_HELD)
    assert "Macro 1" in page.now.text() and page.kind.value() == "macro"
    # Editing updates the mouse; the button keeps working.
    w.macros._insert([("wait", 500)])
    w.macros.apply.click()
    settle(w)
    assert t.macros[m.id] == macros.encode(m.steps) and m.steps[-1] == ("wait", 500)
    assert not w.macros.apply.isEnabled()
    # In use: can't be deleted.
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    w.macros.trash.click()
    assert "Side button 1" in said[0] and m.id in t.macros
    page.kind.buttons["other"].click()
    page.others["default"].click()
    page.save.click()
    settle(w)
    w.macros.trash.click()
    settle(w)
    assert not t.macros and not w.library.macros and page.macro_stack.currentIndex() == 0


def test_macro_id_taken_by_other_software(window):
    w, t = window, window.transport
    t.macros[library.FIRST_ID] = bytearray(b"\1\4\2\4")
    m = make_macro(w)
    give_macro(w, 0x41, m)
    settle(w)
    assert m.id == library.FIRST_ID + 1 and list(w.library.macros) == [m.id]
    assert actions.macro_id(t.buttons[1, 0x41]) == m.id
    assert t.macros[library.FIRST_ID] == b"\1\4\2\4"


def test_failed_macro_update_can_be_repeated(window):
    w, t = window, window.transport
    m = make_macro(w)
    give_macro(w, 0x41, m)
    settle(w)
    t.asleep = True
    w.macros._insert([("wait", 77)])
    w.macros.apply.click()
    settle(w)
    assert w.macros.apply.isEnabled() and m.stored == ""
    t.asleep = False
    w.macros.apply.click()
    settle(w)
    assert t.macros[m.id] == macros.encode(m.steps) and not w.macros.apply.isEnabled()


def test_recording(window):
    page = window.macros
    page.new()

    def press(kind, key, evdev, repeat=False):
        QApplication.sendEvent(page.record, QKeyEvent(
            kind, key, Qt.NoModifier, evdev + 8, 0, 0, "", repeat))
    page.record.setChecked(True)
    press(QEvent.KeyPress, Qt.Key_Control, 29)
    press(QEvent.KeyPress, Qt.Key_C, 46)
    press(QEvent.KeyPress, Qt.Key_C, 46, repeat=True)
    press(QEvent.KeyRelease, Qt.Key_C, 46)
    press(QEvent.KeyPress, Qt.Key_Space, 57)
    press(QEvent.KeyRelease, Qt.Key_Space, 57)
    assert page.record.isChecked()
    page.record.setChecked(False)  # Ctrl is still down and gets released
    keys = [s for s in page.draft() if s[0] == "key"]
    assert keys == [("key", 0xE0, True), ("key", 6, True), ("key", 6, False),
                    ("key", 0x2C, True), ("key", 0x2C, False), ("key", 0xE0, False)]


def test_editing_steps(window, monkeypatch):
    page = window.macros
    page.new()
    page._insert([("wait", 1), ("wait", 2), ("wait", 3)])
    page.steps.item(0).setSelected(True)
    page._insert([("wait", 9)])
    page._insert([("wait", 8)])
    assert [s[1] for s in page.draft()] == [1, 9, 8, 2, 3]
    page.remove.click()
    page.steps.model().moveRow(page.steps.rootIndex(), 0, page.steps.rootIndex(), 4)
    assert [s[1] for s in page.draft()] == [9, 2, 3, 1]
    monkeypatch.setattr(QInputDialog, "getInt", lambda *a: (50, True))
    page._edit_wait(page.steps.item(0))
    assert page.draft()[0] == ("wait", 50)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Cancel)
    page.new()  # refused: there are unsaved steps
    assert len(window.library.macros) == 1 and len(page.draft()) == 4


def test_profiles(window, monkeypatch):
    w, t = window, window.transport
    assert w.profile.text() == "Profiles"
    names = iter(["Work", "Gaming", "Gaming", "Play"])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (next(names), True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    menu(w)["Save as new profile…"].trigger()
    assert w.profile.text() == "Work"
    m = make_macro(w)
    give_macro(w, 0x40, m)
    w.pointer.poll.buttons[500].click()
    settle(w)
    assert w.profile.text() == "Work *"
    menu(w)["Save as new profile…"].trigger()
    assert w.profile.text() == "Gaming" and not menu(w)["Save changes to Gaming"].isEnabled()
    menu(w)["Save as new profile…"].trigger()  # the name is taken
    assert list(w.library.profiles) == ["Work", "Gaming"]
    menu(w)["Work"].trigger()
    settle(w)
    assert w.profile.text() == "Work" and t.values[0, 5] == [1]
    assert t.buttons[1, 0x40] == actions.factory(0x40)
    assert w.library.macro_users(m.id, w.state.buttons, str) == ["the profile Gaming"]
    t.macros.clear()  # say, a factory reset: switching puts the macro back
    menu(w)["Gaming"].trigger()
    settle(w)
    assert t.macros[m.id] == macros.encode(m.steps)
    assert actions.macro_id(t.buttons[1, 0x40]) == m.id and w.profile.text() == "Gaming"
    menu(w)["Rename Gaming…"].trigger()
    assert list(w.library.profiles) == ["Work", "Play"] and w.library.active == "Play"
    menu(w)["Delete Play…"].trigger()
    assert w.profile.text() == "Profiles" and list(w.library.profiles) == ["Work"]


def test_failed_switch_shows_the_truth(window, monkeypatch):
    w, t = window, window.transport
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Work", True))
    menu(w)["Save as new profile…"].trigger()
    w.library.active = None
    w.pointer.poll.buttons[500].click()
    settle(w)
    click(w.buttons.stage, 0x40)
    w.buttons._set_key([], "K")
    w.buttons.save.click()
    settle(w)
    real = t.send

    def send(report):
        if report[6:8] == b"\0\5":  # polling rate writes are refused
            t._answer(3, 0, 5, 1, [0])
        else:
            real(report)
    t.send = send
    menu(w)["Work"].trigger()
    settle(w)
    assert w.library.active is None and w.toast.property("error")
    assert w.pointer.poll.value() == 500 and w.buttons.current[0x40] == actions.factory(0x40)


def test_original_settings_are_copied_first_and_can_be_restored(window, monkeypatch):
    w, t = window, window.transport
    path = backup.settings_path(w.backup_path)
    assert path.exists() and not any(r[7] < 0x80 for r in t.sent)  # connecting only reads
    # Start over with a mouse set up by other software: its own macro and a custom wave.
    path.unlink()
    foreign = bytes([1, 4, 2, 4])
    t.macros[0x4800] = bytearray(foreign)
    t.buttons[1, 0x41] = actions.macro(0x4800, actions.MACRO_TIMES, 1)
    t.effects[5] = [4, 2, 99, 0, 0, 0, 0, 0, 0, 0]
    t.effects[4] = [2, 2, 0, 2, 9, 8, 7, 6, 5, 4]
    w.refresh()
    settle(w)
    first = path.read_text()

    def everything():
        return [{k: v for k, v in t.buttons.items() if k[0]}, copy.deepcopy(
            [{k: v for k, v in t.values.items() if k != (4, 5)}, t.effects, t.brightness])]
    before = everything()

    mine = make_macro(w)
    give_macro(w, 0x41, mine)
    assert mine.id != 0x4800 and t.macros[0x4800] == foreign  # not ours, so left alone
    w.pointer.poll.buttons[500].click()
    settle(w)
    w.worker.submit(lambda m: [m.set_light(z, Light(1, (1, 2, 3), 10)) for z in (4, 5)], str)
    w.refresh()
    settle(w)
    assert everything() != before and path.read_text() == first
    del t.macros[0x4800]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    menu(w)["Restore original settings…"].trigger()
    settle(w)
    assert everything() == before and t.macros[0x4800] == foreign
    assert mine.id in t.macros and w.library.macros  # the user's own work is kept


def test_no_changes_without_a_copy_of_the_original(window):
    w = window
    path = backup.settings_path(w.backup_path)
    path.write_text("damaged")
    w.connected = False
    w.refresh()
    settle(w)
    assert not w.connected and "Nothing was changed" in w.welcome_text.text()
    assert path.read_text() == "damaged"


def test_macro_collision_preserves_other_local_macro(window):
    w = window
    first = make_macro(w)
    other = make_macro(w, "V")
    w.transport.macros[first.id] = bytearray(b"external")
    give_macro(w, 0x41, first)
    settle(w)
    assert first.id != other.id
    assert w.library.macros == {first.id: first, other.id: other}
    assert w.transport.macros[library.FIRST_ID] == b"external"
    assert w.state.macro_memory[0] == w.transport.MEMORY - w.transport.used
