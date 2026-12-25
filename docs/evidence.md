# Reverse engineering credits

NeoLab builds on the published work below. The [protocol notes](protocol.md)
describe the packets and applet responses we checked against the hardware.
The [bench log](lab-log.md) records which experiments worked.

## Radio and receiver

The [BetaWise project](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/README.md) provided the starting point for
understanding the NEO and the original receiver. Its
[reproducibility guide](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/REPRODUCIBILITY.md) explains how to work
from an owner's copy of NEO Manager.

- [Wireless server research](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/README.md),
  [NEO radio](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/neo-radio.md),
  [receiver firmware](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/receiver-firmware.md)
  and [USB tunnel](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/usb-tunnel.md) cover the parts on each side of the link.
- The [receiver decoder](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/decode-receiver.py) and
  [radio module decoder](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server/decode-neo-modules.py) run locally through
  `tools/inspect_manager.py`. The NEO Manager archive, firmware and disassembly stay private.
- The [system call index](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/syscalls/README.md),
  [wireless calls](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/syscalls/wireless/README.md),
  [markup calls](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/syscalls/markup/README.md) and
  [USB notes](https://github.com/betawise/betawise/blob/3386901b15dd8fb3a7c00914545682dd614b3508/research/usb/README.md) give context for the applet code.
  We used [Capstone](https://github.com/capstone-engine/capstone/tree/5.0.6)
  to read the ARM and 68k instructions.

## File formats and related work

The optional PC receiver uses the [NeoTools US character map](https://github.com/lykahb/neotools/blob/1f0c957cbac96664e55769ad6e2873038e3bc565/neotools/character_map/en-us.txt)
for text conversion. NeoTools credits [AlphaSync](https://github.com/tSoniq/alphasync)
for its device driver. [Neo2Buddy](https://github.com/Riktastic/Neo2Buddy) and
[the AlphaSmart community discussion of NEO 2 wireless](https://www.reddit.com/r/AlphaSmart/comments/yv4ynj/neo_2_wireless_does_anyone_want_to_use_it/)
were background references. These projects are separate from NeoLab.

Renaissance's [NEO 2 User Manual](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf)
describes [AlphaWord](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=30),
[wireless activities](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=93),
[KeyWords](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=109)
and [Beamer](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=172).

## Hardware references

Espressif publishes the [IEEE 802.15.4 radio API](https://github.com/espressif/esp-idf/blob/b774170ff46c393eeb5e495ea37936038d3f4f4f/components/ieee802154/include/esp_ieee802154.h),
[migration notes](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c6/migration-guides/release-5.x/5.1/ieee802154.html)
and [Wi-Fi coexistence guide](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c6/api-guides/coexist.html).
The TI [CC2420](https://www.ti.com/product/CC2420), [CC2430](https://www.ti.com/product/CC2430)
and [CC2530](https://www.ti.com/product/CC2530) pages are background on possible radio families.
We did not identify the exact chip in the test NEOs.

## Reference versions

| Input | Revision or SHA-256 |
| --- | --- |
| [ESP-IDF v5.5.5](https://github.com/espressif/esp-idf/tree/b774170ff46c393eeb5e495ea37936038d3f4f4f/components/ieee802154) | `b774170ff46c393eeb5e495ea37936038d3f4f4f` |
| [BetaWise wireless research](https://github.com/betawise/betawise/tree/3386901b15dd8fb3a7c00914545682dd614b3508/research/wireless-server) | `3386901b15dd8fb3a7c00914545682dd614b3508` |
| [NeoTools](https://github.com/lykahb/neotools/tree/1f0c957cbac96664e55769ad6e2873038e3bc565) | `1f0c957cbac96664e55769ad6e2873038e3bc565` |
| NEOManager3_9_3USPC.zip | `ca87e733af62a24e4713a1b04059fae0ea03f47754240b7da64cfec9e821d0f0` |
| Decoded receiver 01.20 | `a8a336bc5129687a8153017c80f191af2b4a7a28caff49d16a7df2bffeb9814d` |
| Radio resource 01.30 | `669fb7f797d8b9f97df3f6b6ee01bbe198dfc86bfe6eb25ba8b2c18e2b3f7753` |
| Radio resource 02.00 | `7c2795b1188e67b7f399c18fe082bad8e4da29f82d6b34b822afb6331302a725` |

For local analysis, keep the pinned checkouts under `references/betawise` and
`references/neotools`. Windows collapses two unrelated FileManager test files
whose names differ only in case. The wireless scripts are unaffected.

Run `python tools/inspect_manager.py PATH_TO_ZIP` with the owner's US archive.
It checks the archive hash, extracts selected cabinet members with Windows
expand.exe and calls the pinned BetaWise decoders. The receiver has 448 pages.
The radio resources contain 2,438 and 2,662 records respectively. The public
repository omits the private instruction listing. We inspected the decoded
images locally, with Capstone 5.0.6 for Thumb. Never run the vendor executables
as part of extraction. Keep all outputs under the ignored vendor-private folder.

The [NEO 2 manual](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=155)
describes network search. The installed versions can differ from the archive.
The reported wireless version 1.3 suggests resource 01.30. We have no dump of the
device's radio or proof of its chip revision.
