# Receiver status

Use the [runbook](README.md) to start the host. The [bench log](docs/lab-log.md)
records the hardware tests. The [protocol map](docs/protocol.md) distinguishes
wire observations from static analysis. See [reference versions](docs/evidence.md)
for reproducible inputs.

| Milestone | Evidence | Remaining checks |
| --- | --- | --- |
| M0 Lab | Local Git history, pinned IDF and reference revisions, private data excluded. | Record each new firmware hash and any change of NEO version. |
| M1 Discovery | Stock searches on 12, 16 and 20. Sanitized discovery and NeoLab beacon fixtures. | No claim for every radio revision. |
| M2 Association | Two NEOs joined the same C6 on channel 20 and sent distinct files with identical transfer numbers. The host simulation interleaves 16 uploads. | Measure radio contention with more than two physical NEOs. |
| M3 SDTP | Live registration, applet selection, fragments, polls and replies. Replay tests exercise duplicates and gaps. | Measure losses during larger transfers. |
| M4 AlphaWord | Three wireless uploads, a Cmd+O download and a byte-identical 152-byte multiline round trip on hardware. SQLite and UTF-8 exports checked. A simulated 4,800-byte transfer survives a duplicate. | Check accents, maximum useful size and the original slot against an authorized USB copy. Test loss during the final acknowledgment. |
| M5 MathFacts RP | Stock applet practice with test1 (4/4) and a test with test2 (3/4). The host stores starts separately, preserves device submissions and exports results by student. | Test more levels, repeated sessions, cancellation and loss of radio mid-exercise. |

## Scope

Keep testing with disposable files and synthetic students. The host has no
school account integration. It does not implement printing, a mastered-level
catalog, password changes or the full range of classroom preferences. The
radio uses the existing unencrypted setting. There is no background service
or network listener on this PC.
