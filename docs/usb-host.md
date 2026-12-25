# Optional PC receiver

NeoLab receives AlphaWord documents from a stock NEO 2 over its built-in radio.
An ESP32-C6 handles the radio and a Windows process answers requests and saves
documents locally. Leave the C6 plugged into the PC while using the receiver.
The NEO needs no cable.

## Use the receiver on this PC

Open PowerShell in this repository. Use the USB firmware in `firmware/` for this mode. The standalone firmware handles the radio itself.
Start the host in one window and keep it open during transfers.

```powershell
.\tools\neo.ps1 devices
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt
```

The default network is NeoLab on channel 20. The host stops after one hour
or when you press Ctrl+C. The C6 stops advertising within 15 seconds of losing
contact. The roster in `local/peer.txt` holds up to 16 NEO addresses.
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

Replace 3 with the document ID. The `slot` field identifies the sending NEO
by roster line. It is null when the device is missing from the roster.
The SQLite database in `local/inbox.sqlite`
holds the original message, file bytes, name, source hash, UTC time and SHA-256.
Exports in `local/exports` use the ID and hash as filenames. The .bin file holds
the exact text bytes. The .txt file uses the NeoTools US map and UTF-8 with LF
line breaks. Export refuses to overwrite a changed file. Keep backups of
`local` with the host stopped. Git ignores this directory.

## Choose a file to open

Restart the host with one `--offer-file` per document. For example, the
repository includes two short writing prompts.

```powershell
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt --offer-file examples/Journal.txt --offer-file examples/Story.txt
```

Choose an empty AlphaWord slot first, then press **Cmd+O**. Pick the document
by name. With one file the NEO opens it automatically. Cancel if asked to
overwrite anything. With no files offered, the host declines open requests.

Offer up to eight plain text files. Use unique names within the first 16
characters before the extension. Each file can have up to 102,400 printable
ASCII characters including line breaks. Check the NEO's own limit first.
AlphaWord Plus defaults to 51,200. The host reads the files at startup.
Restart it to pick up edits. Paths are relative to the repository unless
you give a full path.

## Local MathFacts

Use **MathFacts in a Flash RP** with NeoLab. The three local usernames are
`test1`, `test2` and `test3`. Each uses the dummy password `1234`. Never
enter a school login. This host has no connection to Renaissance Place.
Keep the PC account and local database private. Anyone with access to
this Windows profile can read the results.

Choose the current level and start practice or a test. Finish the 20
problems and wait for scoring. If a radio timeout offers Retry, use it
before leaving the exercise. Start a new login after a host restart if
the NEO cannot resume. A saved start alone does not count as a score.

Use the parent commands in a second window. Assignments apply on the next
current-level request. Levels 1–2 cover addition, 3–4 subtraction, 5–6
multiplication and 7–8 division. Odd levels use 0–7 and even levels use
6–12. Both Practice and Test have a 90-second scoring limit.
The report shows P for practice and T for test. Elapsed time and goal
are in seconds. Use `--details` to see answers and item times in milliseconds.

```powershell
.\tools\neo.ps1 math assign --student test1 --level 1
.\tools\neo.ps1 math assign --student test2 --level 1 --goal 90
.\tools\neo.ps1 math results --student test1 --details
.\tools\neo.ps1 math results --student test2 --format csv
```

The reports read `local/math.sqlite`. Use PowerShell's `Out-File` with
`-Encoding utf8 -NoClobber` to save JSON or CSV under `local`. Incomplete
or invalid rows have no score. Only completed rows count.

## Classroom applets

Keep using the local test accounts above. The host stores polls and reading
results in `local/classroom.sqlite`. The radio remains unencrypted. Use only
disposable student records.

### Responder 1.2

Use Responder to ask everyone a question at the same time. Start a host with
a new poll number and a prompt that includes both choices.

```powershell
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt --poll-id 43 --prompt "Where did the door appear? A Garden, B Shop"
```

Open Responder, choose NeoLab, then press A or B and Enter. In a second
window run `.\tools\neo.ps1 classroom votes`. The first answer counts once
per device and poll. Reusing a number resumes that poll. Choose a fresh
number between 1 and 9999 for a new question. Use up to 60 printable ASCII
characters without braces or backslashes. The default poll is 42, Blue or
Green. This host supports a single A/B question per run.

### Accelerated Reader 1.2

Read the short prompt in [Story](../examples/Story.txt). Sign in with a local
test account. Choose Reading Practice and look up quiz 1, **The Red Door**.
The host offers three original questions about the story. The answer key
is red, garden, overnight. The quiz is local and uses no commercial quiz bank.
Run `.\tools\neo.ps1 classroom reading` to list completed quizzes. Leaving
mid-quiz or restarting the host discards unfinished answers.

### KeyWords Wireless 4.0

KeyWords teaches typing. On a NEO with no existing student work, choose
**Add a student**, select NeoLab and use `test1` with `1234`. Select Local 1
to start a lesson. The student stays on the NEO. After a test, let the
NEO finish sending before leaving the applet. The report command is
`.\tools\neo.ps1 classroom typing`. It lists the latest speed, errors,
targets and six practice flags per device, student and lesson. The tested
pre-test appeared as lesson 17. The receiver reads the 826-byte record in
memory and stores only the local student ID and lesson data.

The teacher command for sending data sends **all** students. Use it only
on a NEO that contains disposable students. Never use school credentials.
See [adding students](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=109)
and [sending results](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=121).

### Beamer 1.01

Beamer transfers text directly between the two NEOs over infrared. The
stock C6 board has no IrDA transceiver. The receiver can still collect a
copy using Cmd+Send after the beam.

1. Aim the rear infrared ports at each other within three feet.
2. In AlphaWord, open disposable text on the sender and an empty file on
   the other NEO. Save any clipboard contents you need before receiving.
3. Press **Ctrl+Send** on the sender and **Ctrl+B** on the other NEO.
   Press Esc if prompted to overwrite work or clipboard data.

See the manufacturer's [AlphaWord commands](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=61)
and [Beamer notes](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=172).

## Rebuild and test

The wrappers use the installed ESP-IDF 5.5.5 at `C:\Espressif` and its Python
3.11 environment with pyserial. Check the paths in both scripts for another
installation. For UTF-8 export, place the [pinned NeoTools checkout](evidence.md)
in `references/neotools`. The host and firmware need no vendor binaries,
network service or additional Python packages. The analysis tools are optional.

```powershell
& C:\Espressif\python_env\idf5.5_py3.11_env\Scripts\python.exe -m unittest discover -s tests
.\tools\idf.ps1 build
```

Only if replacing the C6 firmware, stop the host and verify the port belongs
to the intended C6 before running `.\tools\idf.ps1 -p COM3 flash`. Flashing
replaces the application. Leave the NEO firmware alone.

## Add another NEO

Keep the roster in order. Each line assigns a radio address from 1 to 16.
The address identifies a device. A child can use the same account on either
NEO. The host keeps separate sessions and reply queues for each device.

Stop the running host. Leave all but the new NEO idle and start a short
discovery window. Use a fresh directory for each attempt.

```powershell
.\tools\neo.ps1 serve --port COM3 --out local/enroll3 --seconds 45
```

On the new NEO, choose Control Panel, Search for Networks, then NeoLab.
The connection times out because the C6 only advertises during this step.
Once the window closes, run the following commands.

```powershell
.\tools\neo.ps1 enroll local/enroll3/events.jsonl
.\tools\neo.ps1 serve --port COM3 --peer local/peer.txt
```

The first command adds one new device and refuses ambiguous captures.
Check the reported device number, then select NeoLab again on the new NEO.
Repeat with another directory for the next device. To offer files at the
same time, add the `--offer-file` options shown above.

## Inspect a capture

For passive capture, use `.\tools\neo.ps1 sniff --port COM3 --channel 20 --seconds 60`.
Add `--dwell 31` to cycle channels 11 through 25. Replay the saved MAC commands
with `.\tools\neo.ps1 replay local/enroll/frames.pcap`. Application data stays
out of the PCAP. Run logs can still identify devices. Keep them private.

See the [status](status.md), [bench log](lab-log.md) and
[protocol notes](protocol.md) for hardware evidence and test limits.
