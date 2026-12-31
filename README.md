# Hydra Control

Settings app for the Razer Naga V3 Pro on CachyOS and other Arch-based systems. It talks
to the mouse directly, so it needs no OpenRazer driver and no background service.

- Click any button on a picture of your mouse to change it
- Remap the side, wheel and top buttons to keys, key combinations or mouse buttons
- Shows which side plate is attached and follows it when you swap
- DPI stages, polling rate and sleep timer
- Wheel feel, scroll acceleration and Smart Reel
- Lighting per zone, and battery level

Works over the USB cable (1532:00e7) and the 2.4 GHz receiver (1532:00e8), not Bluetooth.

## Install

    bash install.sh

## Check the connection (changes nothing)

    ~/.local/bin/hydra-control --status

Try the interface without a mouse with `--demo`. Remove the app with `bash uninstall.sh`.

Before its first button change, the app saves your mappings to
`~/.config/hydra-control/original-buttons.json`; "Restore original mappings" puts them back.

Tests: `QT_QPA_PLATFORM=offscreen python3 -m pytest`

Not affiliated with Razer. Protocol sources: [docs/PROTOCOL.md](docs/PROTOCOL.md).
