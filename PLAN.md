# Receiver status

Use the [runbook](README.md) to start the host. The [bench log](docs/lab-log.md)
records the hardware tests. The [protocol map](docs/protocol.md) distinguishes
wire observations from static analysis. See [reference versions](docs/evidence.md)
for reproducible inputs.

| Milestone | Evidence | Remaining checks |
| --- | --- | --- |
| M0 Lab | Local Git history, pinned IDF and reference revisions, private data excluded. | Record each new firmware hash and any change of NEO version. |
| M1 Discovery | Stock searches on 12, 16 and 20. Sanitized discovery and NeoLab beacon fixtures. | No claim for every radio revision. |
| M2 Association | The NEO lists and joins NeoLab on channel 20, short address 1. | One enrolled device at a time. Test another NEO before adding concurrent clients. |
| M3 SDTP | Live registration, applet selection, fragments, polls and replies. Replay tests exercise duplicates and gaps. | Measure losses during larger transfers. |
| M4 AlphaWord | Three wireless uploads and one Cmd+O download on hardware. SQLite and UTF-8 exports checked. A simulated 4,800-byte transfer survives a duplicate. | Check an accented multiline document, maximum useful size and original slot against an authorized USB copy. Test loss during the final acknowledgment. |
| M5 MathFacts RP | Login, local class, lock, level, question set and submission on the stock applet. Local reports separate the three synthetic users. | Check results against the display, repeated sessions and progress after a restart. |

## Scope

Keep testing with disposable files and synthetic students. The host has no
school account integration. It does not implement printing, a mastered-level
catalog, password changes or the full range of classroom preferences. The
radio uses the existing unencrypted setting. There is no background service
or network listener on this PC.
