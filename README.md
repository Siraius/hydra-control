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

## Automatic profiles

On KDE Plasma 6, including Wayland, open **Profiles → Automatic profiles…**.
The top bar shows the current profile name in place of **Profiles** when one is selected.
If you have no profiles yet, Hydra asks you to save the current settings first.

1. Launch the app or game. Click **Add app**, search for its name and click **Add**.
   Hydra uses the original identifier to match the app. Hover over a name to see it.
2. Choose a profile in the app's row. Pick **While focused** to switch back when you
   Alt+Tab, or **While running** to keep the profile when you switch windows.
3. Use **••• → Rename** to customize a name or **Remove** to unlink an app. Click
   **Save changes** when done. Uncheck **Enabled** and save to pause all switching.

The editor looks up names locally when you open it. It checks desktop shortcuts,
Steam manifests and these launcher records, including standard Heroic and Lutris
Flatpak locations.

- **Heroic** uses Epic, GOG, Amazon and sideloaded game metadata where an executable
  is available. GOG and Amazon games may need their local game metadata files.
- **Lutris** uses the installed games in its read-only database plus executable
  paths and Wine prefixes from game configuration files.
- **Battle.net** uses known Blizzard product codes from the Agent's local
  `product.db`. Hydra checks the default Wine prefix, `WINEPREFIX`, common
  Battle.net folders under `~/Games` and prefixes found in Lutris and Heroic
  settings. Custom locations and some games may need a manual name.

Hydra only lists open windows. It skips ambiguous executable names when assigning
game titles. You can still use **Rename** if a launcher reports an unexpected name.

If detection misses a game, choose **Add app → Enter ID manually** and enter its
exact app ID, window class or executable name. Prefer a game-specific ID over
a shared launcher. For example, `steam_app_1422450` appears as **Deadlock**.

A focused match takes priority. Otherwise the first matching **While running** link
in the list wins. Hydra waits about 700 ms for window changes to settle and defers
switching while you have pending edits. When no rule applies, it restores the settings
from before the first switch, including the selected DPI stage. Selecting a profile
manually overrides the current match until the target profile changes.

Switching works in the tray. Hydra listens to KWin events and starts tracking a running
app when it sees a normal window. If Linux allows process tracking, the rule lasts
until that window's process exits, even after the window closes. Otherwise it lasts
until the last matching window closes. Apps already hidden in their own tray at
Hydra startup need to show a window once. Quitting Hydra leaves the current settings
on the mouse. Hydra checks the rules and saved restore point again at next launch.

## Settings

Click the **Settings** gear at the top right to see the running version and the latest mouse readings.
**Copy report** copies diagnostics to the clipboard without including profiles or macro contents.
In the installed app, **Check for updates** looks for a newer stable release and installs
it automatically. Close Settings and choose **Restart to update** when prompted.

## Tray

Closing the window leaves Hydra Control in the system tray. Click the icon to open it again,
or right-click it and choose **Quit** to exit. One process handles the tray and editor.
After pending mouse commands finish, closing releases the editor and its illustrations.
If you have unsaved edits, the editor stays in memory so you can resume. Minimizing
also keeps the editor loaded.

To start directly in the tray without creating the editor, run

```bash
~/.local/bin/hydra-control --tray
```

If the desktop has no tray, Hydra opens its window so you can still reach the controls.
Launching Hydra again opens the existing instance.

Automatic DPI and side plate popups appear only while Hydra is minimized or closed
to the tray. The open editor updates silently. DPI popups show the current DPI
and the active profile, if selected.
Attaching or removing a side plate uses the same popup, for example
**6-button plate attached · Gaming**. Selecting a layout in the editor stays silent.
On KDE Plasma Wayland, Hydra Control asks Plasma to display a mouse icon and the message
through its native on-screen display. Plasma controls the position, theme and duration.
If the service is unavailable, Hydra Control falls back to its own popup on KDE.
Use **Settings → Test DPI popup** to preview the current reading without changing the mouse.

In the tray, Hydra Control checks live DPI once a second and pauses routine plate checks.
Mouse-reported plate changes still trigger the popup without extra polling.
Rapid presses between checks can appear as one change. If the mouse stops answering,
checks slow to once every ten seconds. Uncheck **Monitor DPI in background** in the tray menu
to pause DPI checks too while hidden or minimized for this session.

### Battery and connection

**Wired (USB)** means the mouse answered through the data cable. **Wireless (2.4 GHz)**
means it answered through the receiver. Hydra Control tries the cable first when both are
present. Charging is reported independently, so a full wired mouse can show “Not charging”.

Hydra Control watches for USB changes while open or in the tray. The battery schedule
works independently of **Monitor DPI in background**.

| State | Battery check |
|---|---|
| Window open or mouse charging | Every minute |
| In the tray or minimized, on battery | Every five minutes |
| Mouse asleep | Pause battery reads until the mouse responds |
| USB connection changes or window reopens | Immediately |
| Fully quit | No checks until next launch |

When background DPI monitoring is off, the app checks a sleeping mouse for a response
at the next scheduled interval. It reads the battery only after the mouse responds.

The tray icon shows the last battery percentage and a charge bar. Green means charging,
coral means 20% or less while not charging, and white is the normal state. The Hydra
logo returns when the battery reading is unavailable or the mouse disconnects.
Hover the battery or tray icon, or open **Settings**, for the time of the last successful
reading. A dash means a battery check failed. After **Quit**, the next launch detects
the current connection and reads the battery afresh.

## Install

On CachyOS or another Arch-based system, paste this into a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Siraius/hydra-control/main/get.sh | bash
```

The installer uses Python 3.11+, PySide6, Qt SVG and diffutils. It asks for your password
to install missing packages and the mouse access rule. If the mouse is unavailable, unplug
the cable or receiver and plug it back in. Open **Hydra Control** from the app menu or run
`~/.local/bin/hydra-control`.

To uninstall while keeping profiles, macros and mapping backups, quit the app and run

```bash
bash ~/.local/share/hydra-control/uninstall.sh
```

## Updates

At startup and every six hours, the installed app checks GitHub Releases. Only newer stable
versions are downloaded. The updater checks the archive against the SHA-256 digest supplied
by the project's GitHub API over HTTPS and checks the packaged version against the tag.
This trusts GitHub and the repository's release permissions. There is no separate signing key.

GitHub Actions runs the test suite before publishing. Your computer checks dependencies and
opens an offscreen window with a simulated mouse before switching versions. If the app needs
a new package or device rule, use the manual command below so you can approve it.
The latest automatic check is logged in `~/.local/share/hydra-control/logs/update.log` by default.

```bash
bash ~/.local/share/hydra-control/update.sh
```

One previous installation stays in `~/.local/share/hydra-control/previous`. To roll back,
quit the app, run the following command and reopen it. The updater skips the reverted version.
Run the same command again to switch forward.

```bash
bash ~/.local/share/hydra-control/update.sh --undo
```

**Migrating from Git installs.** Run the one-line installer above to migrate directly.
The old updater can also make the transition and may run its local tests one final time.
After a successful upgrade, the installer tries to move the old default
`~/.local/share/hydra-control-source` checkout to Trash if it can verify that it is clean.
Custom locations, local edits, extra branches, stashes and untracked or ignored files are
preserved. If Git or the desktop trash service is unavailable, the folder stays in place.
The installed app no longer needs Git or pytest. Existing system packages are left alone.
If you roll back to a Git-era version without its checkout, use the manual update command.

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

Settings saved on the mouse work without the app open. Hydra Control keeps its own files
in `~/.local/share/hydra-control/`.

```text
app/hydra-control   Executable Python ZipApp with embedded updater
previous/       One rollback copy, when available
config/         Profiles, macros and update preferences
backups/        Original mouse settings and button mappings
logs/           Update log
update.sh       Manual updates and rollback
uninstall.sh    Remove the app while preserving config and backups
```

The executable bundles Hydra's modules and icons and uses the system Python and Qt.
Qt reads four SVG images from a private temporary directory during the session.
The launcher, desktop entry, icon and udev rule stay in their standard Linux locations.
When upgrading a script-based installation, a temporary package lets the running
updater verify and restart the new version. The first normal launch removes that
package. The previous version keeps its original layout for rollback until the
next upgrade replaces it.
Upgrading from 0.7 moves known files from `$XDG_CONFIG_HOME/hydra-control` (normally
`~/.config/hydra-control`) and retires the older sibling rollback directory. Restart to
finish migration after an automatic update. Unknown files stay in place. If two files
conflict, the existing destination wins and the older copy is saved under `backups/legacy-*`.
Rollback switches the app code only.

| File | Contents |
|---|---|
| `backups/original-buttons.json` | Your mappings from before the app first changed any. **Restore original mappings** puts them back. |
| `backups/original-settings.json` | Everything the mouse reported when the app first connected: buttons, macros on them, pointer, scroll wheel and lighting. Made before anything can be changed, and never overwritten. **Restore original settings** in the profile menu puts it back. |
| `config/library.json` | Profiles, macros, app links and the settings to restore after automatic switching. |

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

Build a standalone application file for local testing with
`python3 release.py --pack /tmp/hydra-control` using an unused target path.
Run `/tmp/hydra-control --demo` to exercise the packaged interface. The GitHub
release ZIP keeps the existing installer format so older updaters can verify it.

Run the tests, which need `pytest` and use the simulated mouse:

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest
```

To install a development checkout locally, run `bash install.sh --local`. Installed copies
follow stable releases. A development session run directly from source never auto-updates.

## Versioning

Hydra Control uses `MAJOR.MINOR.PATCH`. Choose the increment based on the impact
of the change for users. Compatibility covers saved profiles and backups, the command
line, and the supported installation and update paths.

| Change | Next version | Example |
|---|---|---|
| Fixes, performance improvements, UI refinements or small additions such as showing the profile in the DPI popup | Increment PATCH | `0.12.1` → `0.12.2` |
| Substantial features such as automatic profile switching, major redesigns or significant data migrations | Increment MINOR and reset PATCH | `0.12.2` → `0.13.0` |
| Breaking change after 1.0 | Increment MAJOR and reset MINOR and PATCH | `1.3.2` → `2.0.0` |

During initial development, breaking changes increment MINOR and require migration notes.
Reserve `1.0.0` for the first stable compatibility commitment. Use the highest applicable
increment once per release. Documentation-only edits need no release. Compare numbers
numerically, so `0.10.0` follows `0.9.0`. Never reuse a published version or move its tag.

### Publishing

Set `__version__` in `hydra_control/__init__.py`. Only plain three-part numbers without
leading zeros qualify for automatic updates. Write a concise subject and a descriptive
body for each commit. Explain the user impact, relevant tradeoffs and how to verify changes.

Add `docs/releases/<version>.md` to the release commit with the highlights, behavior changes,
upgrade steps and known limitations. Use the [0.9.0 notes](docs/releases/0.9.0.md) as an
example. Preview the committed changes with
`python3 release_notes.py v0.8.0 v0.9.0 --preview`, substituting the previous and next tags.
Push a matching annotated tag such as `v0.9.0`. The workflow appends every commit since
the previous release with a link, its subject and any description, followed by the full
comparison link. If the version file is absent, the tag annotation supplies the summary.

CI checks that the tag matches the app, installs the runtime archive on Arch, runs the full
suite and checks removal. After the checks and lint pass, the publish job verifies the
version is newer than the latest stable release and uploads that same ZIP to GitHub Releases.
Pushes to main, pull requests and the weekly job test without publishing.

### Project files

| Path | Purpose |
|---|---|
| `hydra_control/transport.py` | Finds the mouse and exchanges raw reports |
| `hydra_control/mouse.py` | The mouse's commands |
| `hydra_control/actions.py`, `macros.py` | Button action and macro formats |
| `hydra_control/library.py` | Profiles and saved macros |
| `hydra_control/auto_profiles.py`, `app_watch.py` | Automatic switching rules and KDE window events |
| `hydra_control/window.py`, `pages.py`, `macro_page.py`, `stage.py` | The interface |
| `hydra_control/demo.py` | The simulated mouse |

[docs/PROTOCOL.md](docs/PROTOCOL.md) lists where each command format comes from.

Not affiliated with or endorsed by Razer.
