# Protocol sources

No code was copied from these projects; the command formats were cross-checked against:

- Serpentis (MIT), `docs/PROTOCOL.md`: report layout, DPI, polling, battery, lighting, sleep
  timer and button mappings. Its author verified them on a V3 Pro with firmware 1.01.
- machillef/naga-control (MIT): receiver uses USB interface 3; 6- and 2-button plate ids;
  live (0) and stored (1) button layers; wave effect.
- OpenRazer pull request 2904 (unmerged): scroll mode (02/30), acceleration (02/16) and
  Smart Reel (02/17, which needs an 80-byte size on this model); 50,000 DPI limit.

- MyNaga (GPL-2.0) and naga-synapse pull request 1: attached side plate, read with 00/B9
  (0 none, 1 = 2 buttons, 3 = 12, 4 = 6) and announced on USB interface 1 as input report
  `05 0E <plate>`. MyNaga uses both on the V3 Pro. Button replies echo the last layer written.

Reads use the write command plus 0x80. All commands use transaction id 0x1F.

- naga-synapse `PROTOCOL.md` (verified on a V2 Pro) and OpenRazer pull request 2962:
  Hypershift is layer 1 of the button command; actions `0C 01 01` hold for Hypershift,
  `0A 02 <usage u16>` media key, `03 03 <id u16> <times>` / `04 02 <id>` / `05 02 <id>` macro
  played N times / while held / toggled, `00` off. Macro memory: 06/8E usage, 06/88 length,
  06/08 create, 06/09 write, 06/89 read, 06/03 delete. Steps: `01`/`02 <usage>` key down/up,
  `08 <mask>` mouse buttons, `11 <ms>` and `12 <ms u16>` waits.

Top button ids: 0B and 0C are the DPI buttons left of the left click, and 80 is the second
button below the wheel (aplikali/neuron pull requests 17 and 20). 6A is the scroll mode button
(OpenSnek pull request 135, which also lists 80).

The macro, media and Hypershift formats have not been confirmed on a V3 Pro yet. Macros and
mappings are read back after writing, and a button is only changed once its macro reads back
correctly. Button 39 ships as `0C 01 01`, hold for
Hypershift. On the V3 Pro that button sits under the ring finger
(Serpentis calls 39 the button behind the wheel).

Deliberately not used: formatting macro memory (06/0A). Not implemented: onboard profile
slots (profiles are kept on the computer), Bluetooth, and polling above 1000 Hz.
