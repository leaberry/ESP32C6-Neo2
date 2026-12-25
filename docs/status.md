# Receiver status

Use the [setup guide](../README.md) to start a site. The [bench log](lab-log.md)
records the hardware tests. The [protocol map](protocol.md) distinguishes
wire observations from static analysis. See [reference versions](evidence.md)
for reproducible inputs.

| Milestone | Evidence | Remaining checks |
| --- | --- | --- |
| M0 Lab | Local Git history, pinned IDF and reference revisions, private data excluded. | Record each new firmware hash and any change of NEO version. |
| M1 Discovery | Stock searches on 12, 16 and 20. Sanitized discovery and NeoLab beacon fixtures. | No claim for every radio revision. |
| M2 Association | Two NEOs joined the same C6 on channel 20 and sent distinct files with identical transfer numbers. The C6 accepted 16 addresses and the host simulation interleaves 16 uploads. | Measure radio contention with more than two physical NEOs. |
| M3 SDTP | Live registration, applet selection, fragments, polls and replies. Replay tests exercise duplicates and gaps. | Measure losses during larger transfers. |
| M4 AlphaWord | Three stock NEOs returned 4,800, 50,000 and 43,030 characters byte for byte. The third transfer carried 83,030 escaped text bytes. The C codec passed 102,400 characters both ways. The C6 stored and exported a full 102,400-character document. | Verify 102,400 characters over the air on a NEO with its maximum raised. Check accents and loss during the final acknowledgment. |
| M5 MathFacts RP | The standalone receiver recorded 20/20 in 40.75 seconds on a stock NEO with a 90-second goal. | Check the stock applet at timeout, cancellation and loss of radio mid-exercise. |
| Responder | Two devices answered an A/B question. The report matched A to device 1 and B to device 2. | More question types and live sequencing. |
| Accelerated Reader | An original three-question Reading Practice quiz on device 2 scored 3/3. | A four-question custom practice also passed. Vocabulary and interrupted quizzes remain untested. |
| KeyWords Wireless | Local 1 enrolled from device 1. A pre-test upload completed and the host extracted speed and errors. | Check ordinary lessons and the other typing levels. |
| Beamer | Device 1 beamed text to device 2 through the rear optical ports. Device 2 sent the copy to the C6. | A direct PC endpoint would need separate IrDA hardware. |

## Standalone receiver

The `appliance` project runs the radio, applet services and local dashboard on
the C6. It stores the site on flash. With the PC host stopped, one NEO opened
and returned Story and the other completed MathFacts Practice. The exports cover
the classroom configuration and records. Credentials and device addresses
stay off the export. Check the [bench log](lab-log.md) for which flows
were tested in each build.

## Scope

Keep testing with disposable files and synthetic students. NeoLab has no
school account integration. It does not implement printing, a mastered-level
catalog, school password changes or the full range of classroom preferences. The
radio uses the existing unencrypted setting. The standalone receiver needs no background service on a computer.
