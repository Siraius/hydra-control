# Hydra Control

[![CI](https://github.com/Siraius/hydra-control/actions/workflows/ci.yml/badge.svg)](https://github.com/Siraius/hydra-control/actions/workflows/ci.yml)

A settings app for the **Razer Naga V3 Pro** on CachyOS and other Arch-based Linux systems.
It talks to the mouse directly, so it needs no OpenRazer driver and no background service.

![The Buttons page, with a drawing of the mouse and its mappings](docs/buttons.png)

> **Status:** the app has only been tested against a simulated mouse. The macro, media
> key and Hypershift commands were documented on the Naga V2 Pro and still need confirming on
> a V3 Pro. Start with the [read-only check](#check-the-connection).

## Features

- **Buttons:** click a button on the drawing and give it a key, shortcut, mouse action, media
  key or macro, or turn it off. Covers the side plates, wheel, top and ring-finger buttons.
- **Side plates:** detects the attached 12-, 6- or 2-button plate and follows it when you swap.
- **Hypershift:** a second set of mappings while you hold the ring-finger button, or another
  button you choose.
- **Macros:** record keys or build them step by step. They play from the mouse itself, so the
  app doesn't need to be open.
- **Profiles:** save all settings under a name and switch between them from the top bar.
- **Pointer:** up to five DPI stages (100 to 50,000), polling rate and sleep timer.
- **Scroll wheel:** tactile, free spin or precision mode, Smart Reel and acceleration.
- **Lighting:** effect, color and brightness for the side buttons, logo and wheel.

![The Macros page, with the steps of a macro](docs/macros.png)

## Settings

Click the **Settings** gear at the top right to see the running version and the latest mouse readings.
**Copy report** copies diagnostics to the clipboard without including profiles or macro contents.
On installations linked to a Git checkout, **Check for updates** runs the same test and install
process as automatic updates. Close Settings and choose **Restart to update** when prompted.

## Tray

Closing the window leaves Hydra Control in the system tray. Click the icon to open it again,
or right-click it and choose **Quit** to exit. It has no separate background service.

A brief popup shows the active DPI when you change it in the app or with the mouse buttons.
In the tray, Hydra Control checks live DPI once a second and pauses routine battery and plate
checks. Rapid presses between checks can appear as one change. If the mouse stops answering,
checks slow to once every ten seconds. Uncheck **Monitor DPI in background** in the tray menu
to pause DPI checks too while hidden or minimized for this session.

## Install

On CachyOS or another Arch-based system, paste this into a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Siraius/hydra-control/main/get.sh | bash
```

It asks for your password for two things: installing `pyside6`, `qt6-svg` and `python-pytest` if
they're missing, and adding a udev rule that lets you use the mouse without root. Everything else
goes into your home folder. If the app can't open the mouse, unplug its cable or receiver and
plug it back in.

Then open **Hydra Control** from your app menu, or run `~/.local/bin/hydra-control`.

To remove the app, but keep your profiles, macros and mapping backup:

```bash
bash ~/.local/share/hydra-control-source/uninstall.sh
```

To work on the code, clone the repository wherever you like and run `bash install.sh` inside it.
The app then updates from that folder instead.

## Updates

The app updates itself. When it opens, and every six hours after that, it checks GitHub for a
new version. It tests that version on the simulated mouse, installs it only if the tests pass,
and then shows a **Restart to update** button. Your profiles, macros and mapping backup are not touched.

Automatic updates wait while the source folder has uncommitted or unpushed changes, so your own
edits are safe. Push them and the app installs them by itself, or test and install them right away:

```bash
bash update.sh --local
```

If an update causes trouble, switch back to the version you had before. The app then skips that
update and waits for a newer one:

```bash
bash update.sh --undo
```

To update by hand, run `bash update.sh`. These commands go in the source folder, which is
`~/.local/share/hydra-control-source` unless you cloned it elsewhere. The result of the last
automatic check is in `~/.config/hydra-control/update.log`.

## Check the connection

This only reads from the mouse and changes nothing:

```bash
~/.local/bin/hydra-control --status
```

To look around without a mouse:

```bash
~/.local/bin/hydra-control --demo
```

## Your settings

Settings are saved on the mouse, so they work without the app open. These files are kept in
`~/.config/hydra-control/`:

| File | Contents |
|---|---|
| `original-buttons.json` | Your mappings from before the app first changed any. **Restore original mappings** puts them back. |
| `original-settings.json` | Everything the mouse reported when the app first connected: buttons, macros on them, pointer, scroll wheel and lighting. Made before anything can be changed, and never overwritten. **Restore original settings** in the profile menu puts it back. |
| `library.json` | Your profiles and macros. |

## Limits

- Works over the USB cable (`1532:00e7`) and the 2.4 GHz receiver (`1532:00e8`), not Bluetooth.
- Polling rates are 125, 500 and 1,000 Hz.
- Profiles are kept on the computer, so you can't switch them from the mouse.
- Left and right click can't be remapped, so you can't lock yourself out.
- Edited and deleted macros keep taking up space on the mouse until Razer's own software cleans
  it up. The app never erases macro memory or macros made by other software. The Macros page
  shows how much space is left.

## Development

The app is Python and PySide6, with no other dependencies. Run it from the project folder:

```bash
python3 -m hydra_control --demo
```

Run the tests, which need `pytest` and use the simulated mouse:

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest
```

GitHub runs the same tests on a fresh Arch system for every push and once a week, including the
one-line installer. The weekly run is there to notice when a system update breaks the app.

| Path | Purpose |
|---|---|
| `hydra_control/transport.py` | Finds the mouse and exchanges raw reports |
| `hydra_control/mouse.py` | The mouse's commands |
| `hydra_control/actions.py`, `macros.py` | Button action and macro formats |
| `hydra_control/library.py` | Profiles and saved macros |
| `hydra_control/window.py`, `pages.py`, `macro_page.py`, `stage.py` | The interface |
| `hydra_control/demo.py` | The simulated mouse |

[docs/PROTOCOL.md](docs/PROTOCOL.md) lists where each command format comes from.

Not affiliated with or endorsed by Razer.
