# Protocol sources

No code was copied from these projects; the command formats were cross-checked against:

- Serpentis (MIT), `docs/PROTOCOL.md`: report layout, DPI, polling, battery, lighting, sleep
  timer and button mappings. Its author verified them on a V3 Pro with firmware 1.01.
- machillef/naga-control (MIT): receiver uses USB interface 3; 6- and 2-button plate ids;
  live (0) and stored (1) button layers; wave effect.
- OpenRazer pull request 2904 (unmerged): scroll mode (02/30), acceleration (02/16) and
  Smart Reel (02/17, which needs an 80-byte size on this model); 50,000 DPI limit.

Reads use the write command plus 0x80. All commands use transaction id 0x1F.

Not implemented because no verified format was found: Hypershift, onboard profile slots,
macros, media keys, Bluetooth, and polling above 1000 Hz.
