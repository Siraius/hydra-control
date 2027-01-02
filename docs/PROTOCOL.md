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

## Naga V3 Pro battery

The [OpenRazer command definitions](https://github.com/openrazer/openrazer/blob/d2ef6275b0a4b8accc30df10993dd0c2ed7f26dd/driver/razerchromacommon.c#L1057-L1069)
use 07/80 for battery and 07/84 for charging. Both return their value in argument 1
(the second argument). The [V3 Pro driver branch](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/driver/razermouse_driver.c#L50-L136)
uses interface 0 over USB and 3 over the receiver. Hydra waits 31 ms and 100 ms,
respectively, before the first read of these two commands.

[machillef/naga-control](https://github.com/machillef/naga-control/blob/1b884db2de69c94d1b03a614bcb41f1bb6be6539/src/receiver.blood#L101-L106)
also reads argument 1 on the receiver. Both applications round the raw byte scaled
from 0–255 to 0–100%. [Rainexn0b/naga-control](https://github.com/Rainexn0b/naga-control/blob/8bbaa97ca2eaec15a579a12f3246873aef7c3421/src/naga_control/adapters/openrazer/capabilities.py#L119-L126)
uses the [OpenRazer Python client's integer value](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/pylib/openrazer/client/devices/__init__.py#L437-L446),
which discards the fractional part and can show one percentage point less.
