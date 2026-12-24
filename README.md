# NeoLab

NeoLab receives AlphaWord documents from a stock NEO 2 over its built-in radio.
An ESP32-C6 handles the radio and a Windows process answers requests and saves
documents locally. Leave the C6 plugged into the PC while using the receiver.
The NEO needs no cable.

## Use the receiver on this PC

Open PowerShell in this repository. The C6 already has the receiver firmware.
Start the host in one window and keep it open during transfers.

```powershell
.\tools\neo.ps1 devices
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt
```

The default network is NeoLab on channel 20. The host stops after one hour
or when you press Ctrl+C. The C6 stops advertising within 15 seconds of losing
contact. The enrolled address in `local/peer.txt` belongs to the tested NEO.
Keep this file private. Enrollment filters association requests. Short addresses
can be imitated and the radio traffic is unencrypted. Use disposable text and
test accounts only.

On the NEO, open applets, Control Panel, Search for Networks. Choose NeoLab.
If already connected, go straight to AlphaWord. Open a numbered file and
press **Cmd+Send**. Confirm NeoLab. Wait for **Finished copying to Inbox**.
Press Enter. You can read the inbox from a second PowerShell window.

```powershell
.\tools\neo.ps1 inbox list
.\tools\neo.ps1 inbox export 3
```

Replace 3 with the document ID. The SQLite database in `local/inbox.sqlite`
holds the original message, file bytes, name, source hash, UTC time and SHA-256.
Exports in `local/exports` use the ID and hash as filenames. The .bin file holds
the exact text bytes. The .txt file uses the NeoTools US map and UTF-8 with LF
line breaks. Export refuses to overwrite a changed file. Keep backups of
`local` with the host stopped. Git ignores this directory.

To offer a single disposable text, restart the host with an explicit path.

```powershell
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt --offer-file local/hello.txt
```

Use an empty AlphaWord slot and Cmd+O. Cancel if asked to overwrite anything.
Only printable ASCII and line breaks up to 1,200 characters are supported.

## Local MathFacts

Use **MathFacts in a Flash RP** with NeoLab. The three local usernames are
`test1`, `test2` and `test3`. Each uses the dummy password `1234`. Never
enter a school login. This host has no connection to Renaissance Place.
Keep the PC account and local database private. Anyone with access to
this Windows profile can read the results.

Choose the current level and start practice or a test. Finish the four
problems and wait for scoring. If a radio timeout offers Retry, use it
before leaving the exercise. Start a new login after a host restart if
the NEO cannot resume. A saved start alone does not count as a score.

Use the parent commands in a second window. Assignments apply on the next
current-level request. Level 1 covers sums up to 8 and level 2 has sums
over 10. Work is a preference. The report shows what the NEO actually sent,
with P for practice and T for test. Elapsed time is in seconds.

```powershell
.\tools\neo.ps1 math assign --student test1 --level 1 --work practice
.\tools\neo.ps1 math assign --student test2 --level 1 --work test
.\tools\neo.ps1 math results --student test1
.\tools\neo.ps1 math results --student test2 --format csv
```

The reports read `local/math.sqlite`. Use PowerShell's `Out-File` with
`-Encoding utf8 -NoClobber` to save JSON or CSV under `local`. Incomplete
or invalid rows have no score. Only completed rows count.

## Rebuild and test

The wrappers use the installed ESP-IDF 5.5.5 at `C:\Espressif` and its Python
3.11 environment with pyserial. Check the paths in both scripts for another
installation. For UTF-8 export, place the [pinned NeoTools checkout](docs/evidence.md)
in `references/neotools`. The host and firmware need no vendor binaries,
network service or additional Python packages. The analysis tools are optional.

```powershell
& C:\Espressif\python_env\idf5.5_py3.11_env\Scripts\python.exe -m unittest discover -s tests
.\tools\idf.ps1 build
```

Only if replacing the C6 firmware, stop the host and verify the port belongs
to the intended C6 before running `.\tools\idf.ps1 -p COM3 flash`. Flashing
replaces the application. Leave the NEO firmware alone.

For a fresh enrollment, run `.\tools\neo.ps1 serve --port COM3 --out local/enroll`
without a peer. Search for and select NeoLab on the intended NEO. The connection
will time out. Stop the host and inspect `local/enroll/events.jsonl` for
`association_request`. Only if the source is unambiguous, save the 16 hex
digits from `src` in a plain ASCII peer file and start the host with that file.
Choose a fresh output directory for each enrollment run.

For passive capture, use `.\tools\neo.ps1 sniff --port COM3 --channel 20 --seconds 60`.
Add `--dwell 31` to cycle channels 11 through 25. Replay the saved MAC commands
with `.\tools\neo.ps1 replay local/enroll/frames.pcap`. Application data stays
out of the PCAP. Run logs can still identify devices. Keep them private.

See the [status](PLAN.md), [bench log](docs/lab-log.md) and
[protocol notes](docs/protocol.md) for hardware evidence and test limits.
