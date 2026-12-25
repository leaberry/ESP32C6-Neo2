# NeoLab

Run a small classroom on an ESP32-C6 with at least 4 MB of flash. A stock AlphaSmart NEO 2 joins
the receiver over its built-in radio. A parent or teacher opens the dashboard
on the home network or on the C6's private access point. Once configured, the
board needs only USB power. The page uses no internet services.

## Start a site

1. Use an ESP32-C6 with native USB Serial/JTAG and ESP-IDF
   5.5.5. Flashing replaces the program and partition layout. Check the board
   and port and back up anything you need first. Begin with a blank board.
   The standard commands below are for 8 MB and larger boards. For 4 MB
   use the [USB-only build](#firmware-updates) in step 2.
2. In an activated ESP-IDF terminal, run the commands below from the project
   root. Substitute the board's serial port. On its first build ESP-IDF downloads
   the pinned `joltwallet/littlefs` 1.20.4 component. The USB setup tool needs Python 3.11 with pyserial.
3. Save the setup network name and password printed by the last command.
   Join that network, choose to stay connected without internet and open
   [the setup page](http://192.168.4.1/). A fresh board uses **admin** and
   **`0000`** for the dashboard. Choose **Receiver → Change password** and
   set a unique password before you select **Set up Wi-Fi**.
   Use a 2.4 GHz WPA2 or WPA3 Personal network. After the C6 joins, return
   to your home Wi-Fi. Open its new address and sign in as `admin` with
   your new dashboard password. See [Wi-Fi setup](#wi-fi-setup) below.
4. In **Receiver**, set the classroom name and the NEO network name.
   Select **Pair a NEO**. During the next 45 seconds, use applets → Control
   Panel → Search for Networks on one NEO and choose the network. Refresh
   the dashboard to check the device number. Repeat for each NEO. Pair one
   at a time and keep other NEOs idle.
5. Open **Students**. Give each student a short alias, a disposable PIN,
   and a MathFacts assignment. The initial accounts are `test1`,
   `test2` and `test3`, all with PIN `1234`. Change or pause them when
   finished testing.

```sh
idf.py -C appliance set-target esp32c6
idf.py -C appliance -p COM3 build flash
python -m host.board access --port COM3
```

On Windows with the default Espressif installation, these wrappers run the
same build and setup. To change installations, set `IDF_PATH`,
`IDF_TOOLS_PATH` and `NEOLAB_PYTHON` as needed.

```powershell
.\tools\idf.ps1 appliance -p COM3 build flash
.\tools\neo.ps1 board access --port COM3
```

## Firmware updates

| Physical flash | USB installation | Later updates |
| --- | --- | --- |
| 4 MB | Use the 4 MB package or build with `NEOLAB_USB_ONLY=ON` | USB only |
| 8 MB or larger | Use the 8 MB package, which uses the first 8 MB | Receiver → Update firmware, or USB |

For a 4 MB board, use this command from the repository root in an ESP-IDF
terminal. Keep its build directory separate from the 8 MB build.

```sh
idf.py -C appliance -B build-usb -DNEOLAB_USB_ONLY=ON -p COM3 build flash
python -m host.board access --port COM3
```

On Windows, the equivalent build and flash command is
`.\tools\idf.ps1 appliance -B build-usb -DNEOLAB_USB_ONLY=ON -p COM3 build flash`.
To build without flashing, omit `-p COM3` and `flash`.

The 8 MB build reserves **two 2 MiB slots**. The receiver runs one
image while the other slot holds an update or the previous build.
**Receiver → Firmware** shows how much larger the next image can be.
**Classroom records** shows the separate history budget. Settings have
their own 128 KiB partition.

**Moving from an `nl1-` build?** Follow the [LittleFS migration](#littlefs-migration)
before flashing. The `nl2-` releases use LittleFS for records. The dashboard
rejects wireless updates across that boundary. Flashing a new partition
table directly over a SPIFFS site leaves the old records unreadable.

For a wireless update, finish active sessions and export the site. Open
**Receiver**, change the default password if needed and choose **Update
firmware**. Select the 8 MB **neolab.bin** application from a trusted build.
Enter the dashboard password and keep power connected through the restart.
Check the build ID and active slot under **Receiver** when the page returns.
If the address changed, check it with the USB `address` command below.

The receiver checks the chip, flash profile, project, image format and
integrity. It writes to the inactive slot and keeps the previous one for
rollback if the board restarts before confirming startup. Images are
unsigned. Use a trusted local network and firmware you built or verified.
The dashboard uses HTTP. Keep it off the public internet.

## Change the dashboard password

In **Receiver → Change password**, enter the current dashboard password
and type the new one twice. Use 4 to 63 printable ASCII characters. Pick a
long, unique password and save it privately. On home Wi-Fi, select **Sign in
again** and enter `admin` and the new password when the browser asks.

The factory password is `0000`. Updating the firmware keeps your existing
login, including passwords generated by older versions. Save an older
generated password with `python -m host.board access --port COM3` **before**
upgrading. The new USB tool and setup page show whether the default is in
use. Neither can retrieve a custom password. Changing it leaves the setup
network password, home Wi-Fi settings and student PINs alone.

## LittleFS migration

Use these steps once for a 4 or 8 MB C6 running an `nl1-` SPIFFS build.
The tool recognizes the original 4 MB USB profile and both 8 MB dual-slot
layouts. It leaves the bootloader, boot selection and settings in place.
On 8 MB boards it installs the same LittleFS build in both 2 MiB slots.
Future wireless updates alternate between slots as usual.

Keep the NEOs idle, close serial monitors and leave USB power connected.
Use a private folder outside shared drives. The flash backup contains
student work, passwords and PINs. Keep it out of Git and release packages.

Extract the matching USB package. In an ESP-IDF 5.5.5 terminal in that
folder, substitute the native USB port and a new backup folder. For
`plan` and `apply`, put `mklittlefs` on your PATH or pass
`--mk "path/to/mklittlefs"`. We tested version 4.0.2 from the Arduino
ESP32 tools. From a source checkout, build without flashing and add
`--build appliance/build` (or `--build appliance/build-usb` for 4 MB).

```sh
python -m host.littlefs backup --port COM3 --folder local/backup
python -m host.littlefs plan --port COM3 --folder local/backup
python -m host.littlefs apply --port COM3 --folder local/backup
python -m host.littlefs check --port COM3 --folder local/backup
```

Run one command at a time. Stop on any error. Backup reads the whole chip,
verifies it and saves each record. Plan builds and unpacks the LittleFS
volume locally and compares every file. Apply repeats the checks, verifies
the board still matches the backup, then writes the records, applications
and partition table. It verifies the whole chip before restart and tests
a temporary write afterward. Check compares the classroom and every
record with the backup. Run it before resuming class.

If a write is interrupted, keep the backup. Reconnect the same board
in USB download mode and run
`python -m host.littlefs recover --port COM3 --folder local/backup`.
Recovery restores the affected regions from the verified original. Use it
only during an interrupted conversion, before any new classroom activity.

The 8 MB layout gives LittleFS 3.8125 MiB. The receiver leaves 32 KiB
for pending writes and directory changes, so the dashboard shows a
3.78 MiB budget. Usage includes allocated filesystem blocks. Small files
share directory space and larger files can occupy whole blocks. The budget
limits allocated space. The amount of text that fits varies by file size.

## Wi-Fi setup

On Windows you can skip joining the setup network. Run
`pwsh -NoProfile -STA -File .\tools\wifi.ps1 -Port COM3` with PowerShell 7.
The dialog sends the network name and password over USB. It shows the
dashboard address after the router assigns one. On a fresh installation,
sign in as `admin` with `0000` and change the password right away.

In the setup page or the Windows dialog, select a scanned network or type
its name. The receiver supports network names up to 32 bytes and passwords
of 8 to 63 bytes. The list is from the last setup scan.
The C6 saves a new Wi-Fi profile only
after it receives an address. A failed attempt preserves the old profile.

Each time it powers on, the C6 tries the saved network. If the connection
fails or drops during use, it allows about 20 seconds to connect before
opening its private access point. It stays available there until you choose
**Set up Wi-Fi → Retry saved**, enter another network or restart the board.
You can also leave it in this mode for portable use.

| Task | USB command |
| --- | --- |
| Find the current mode and IP address | `python -m host.board address --port COM3` |
| Read the setup password and check for the default dashboard login | `python -m host.board access --port COM3` |
| Open the setup access point without erasing the saved network | `python -m host.board setup-ap --port COM3` |

On home Wi-Fi, find the receiver under its `NeoLab-XXXX` name in the router's
client list, or read its address over USB. Enter `http://` followed by the
IP address. DHCP may assign a different address after a restart. You can
reserve one on your router. The private access point closes in home mode.

## Troubleshooting

Existing USB-host users can copy their enrolled roster over USB with
`python -m host.board pair --port COM3 --peer local/peer.txt`. This appends
new addresses in order and skips known devices. The PC's earlier databases
remain on the PC. They are separate from the board's records.

Look for `NeoLab-XXXX` in the phone's 2.4 GHz Wi-Fi list. The four characters
after the dash depend on the board. The NEOs use a separate name, initially
`NeoLab`. If the page stops loading after a receiver restart, disconnect
from the access point and rejoin it. A device can still show the old
connection even after the receiver has restarted.

With the board connected by USB, run `python -m host.board check --port COM3`.
In setup mode the output includes the access point's startup status, channel, SSID visibility
setting, current client count and totals for scan requests, joins, address
leases and disconnects since boot. Nearby devices can also send scan requests.
The HTTP check runs on the C6 itself. Only a connection from another device
confirms over-the-air access.

If one device cannot open the setup dashboard, compare the output of
`python -m host.board web --port COM3` before and after one browser attempt.
Keep other browsers idle during the test. HTTP and HTTPS attempts count
incoming connection requests, including retries. NeoLab serves HTTP only.
Opens count established HTTP connections. Pages count requests for the
dashboard itself. An existing connection can serve several requests.
The separate check command adds one local open and request.

To isolate a connection problem, wait for any NEO transfers to finish, then
run `python -m host.board wifi-only --port COM3`. This pauses NEO reception
for 90 seconds. Try joining from the phone during that window and run the
check again. The receiver resumes automatically.

For a slow NEO connection, run `python -m host.board radio --port COM3`
before and after one attempt. Rising search and association counts show that
the board heard the NEO. Polls and fragments indicate further progress.

## Use the classroom

| Dashboard | What to do |
| --- | --- |
| Files | Write or edit up to eight short texts. Publish the ones students can open. Each title allows 16 printable ASCII characters and each text allows 1,200. Use an empty AlphaWord slot and press Cmd+O. A single published text opens immediately. |
| Inbox | Press Cmd+Send in AlphaWord, then refresh. Save one text, its original bytes, or download all visible texts in one ZIP. |
| Students | Assign addition, subtraction, multiplication or division in either range, 0–7 or 6–12. On the NEO, sign in to MathFacts in a Flash RP, select the current level and choose Practice or Test. |
| Progress | Filter by student to see MathFacts scores and answer times, reading scores and KeyWords typing reports. Earlier four-card scores keep their original denominator. |
| Classroom | Create reading practices for Accelerated Reader or start an A/B poll for Responder. Each device gets one vote per poll. |
| Receiver | Name a NEO, inspect storage and radio activity, check firmware, and view Wi-Fi details including the active IP and MAC. Refresh for current signal strength and recent average, low and high readings in dBm. |

Each new MathFacts session has 20 cards and a 90-second scoring limit.
The range applies to the addition pair or multiplication factors. Inverse
cards use the same facts, so a 6–12 division card might ask for 72 ÷ 9.
Division always has a whole-number answer and a nonzero divisor.
The NEO controls the exercise screen. The receiver uses the answer times
the applet reports and gives no credit for answers after 90 seconds.

Use **Receiver → Rename** to assign a nickname to each NEO. Filenames
include the device name, UTC time and record number, for example
`Blue-NEO_2026-12-24T17-25-08Z_42.txt`. The record number keeps names
unique when several submissions arrive in one second. Open the dashboard
after power-up to set the clock. A file sent earlier in the same boot can
use the elapsed time since startup. Files with no recoverable timestamp
use `undated`.

Use **Delete** on a Files card or Inbox row and confirm the item shown.
Deleting a shelf file frees its slot. Deleting an inbox copy removes only
that submission. Neither action changes the original on a NEO or previous
exports. **Delete all** confirms the number of inbox copies before removing
them in small batches. New arrivals stay in the inbox. Download any copy
you want to keep first. There is no undo. If interrupted, refresh to see
which copies remain.

### Create a reading practice

1. Open **Classroom → New reading practice**. Enter a title and choose a
   passing score. If the passage is on the writing shelf, select its title
   under **Reading material**. For a book, keep **Book or other text**.
2. Write one to five questions. Give each one four different choices and
   mark the correct answer. Use printable ASCII with straight quotes.
3. Select **Save practice**. Leave **Publish on NEOs** checked to make the
   quiz available immediately. Clear it to keep a draft.
4. Give the student the quiz number shown on the Classroom card. Students
   read the book or use AlphaWord Cmd+O to open a published passage first.
   In Accelerated Reader, sign in, choose Reading Practice and enter the
   quiz number. The dashboard shows the result under **Progress**.

The receiver holds eight practices including drafts. Quiz 1 starts with
*The Red Door*, based on the file *Story*. Use **Edit practice** to change
a quiz or unpublish it. Deleting a practice frees its number. The shelf
file and earlier scores stay intact. A student who already received the
questions finishes with the original answer key. Site exports include
the questions and answers, so keep them private.

### Other applets

In KeyWords Wireless choose **Add a student** and enter a local alias and
PIN. Use a test student for the pre-test. The teacher upload sends every
student on that NEO. Leave it alone if the NEO contains other people's data.

Beamer uses infrared directly between two NEOs. Point the back ports at each
other within three feet. In AlphaWord press Ctrl+Send on the sender and
Ctrl+B in an empty slot on the receiver. Cancel any overwrite prompt. Use
Cmd+Send on the receiving NEO to put a copy in NeoLab's inbox. See the
[manufacturer's guide](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=61).

## Take the records to a computer

Use **Export site** in the browser or connect the C6 by USB and run the
first command. The JSON includes classroom settings, aliases, assignments,
published and draft texts, inbox documents, votes and recorded results.
It excludes Wi-Fi credentials, PINs and radio addresses. The second command
extracts files and a CSV into a new directory with standard Python.

```sh
python -m host.board export --port COM3 --out local/exports/classroom.json
python -m host.archive local/exports/classroom.json local/exports/classroom
```

Deleted inbox entries keep just their entry number and a deletion marker.
The extraction tool skips them. The export is a portable data copy. It does
not reflash or restore a board.
Use a fresh destination for each export. Keep the original bytes for special
AlphaWord characters. The dashboard text view is intended for basic ASCII.
The receiver numbers records in order. Opening the dashboard sets its clock.
Before that first visit after a power loss, records show their entry numbers.
USB users can run `python -m host.board clock --port COM3` to set the clock.

## Operating limits

- Keep the setup and dashboard passwords private. Anyone on the setup
  access point can manage the site. Changing the dashboard password
  requires the current password in both modes. Home
  mode uses HTTP Basic authentication. HTTP traffic is unencrypted. Use
  trusted networks only and keep port 80 off the internet. The board
  stores the Wi-Fi profile in unencrypted flash. Anyone with USB access
  can retrieve the setup network password and export the records. The NEO radio uses its
  unencrypted mode. Use aliases, disposable PINs and non-sensitive texts.
  Never enter school credentials. There is no connection to Renaissance Place.
- The roster supports 16 devices. Two physical NEOs have been tested. Radio
  traffic shares the chip with Wi-Fi. If a request times out, move the NEO
  closer and retry. Avoid exporting large histories during an exercise.
- Settings and records have separate flash partitions. Routine application
  updates preserve both with this layout. Never run erase-flash on a site
  you need. At the storage limit the receiver rejects new records. Export
  regularly. The board does not silently delete old work.
- The receiver implements the classroom workflows above. It does not include
  commercial quiz libraries, printing, an infrared transceiver or every
  teacher option. NEO firmware stays unchanged.

## Development

Run `python -m unittest discover -s tests`. To check the dashboard without a
board, run `python tests/dashboard.py chrome` with Chrome on your PATH or
replace `chrome` with the path to its executable. This test uses a temporary
profile and synthetic records. With a standalone receiver connected,
set `NEOLAB_TEST_PORT` to its serial port before running the unit tests
to check all eight decks generated by the C6 without saving any results.

To prepare release files, commit the firmware, then reconfigure and build
both profiles from the same clean revision. In an ESP-IDF terminal at
the repository root, use a new output directory for each release.

```sh
idf.py -C appliance reconfigure build
idf.py -C appliance -B build-usb -DNEOLAB_USB_ONLY=ON reconfigure build
python tools/package.py local/exports/release
```

The output contains the two USB packages, a standalone `neolab.bin` for
wireless updates, and SHA-256 checksums. The build ID in **Receiver** is
the short ELF identifier. Use SHA256SUMS to verify the downloaded files.

The [bench log](docs/lab-log.md)
records physical tests. See [protocol notes](docs/protocol.md),
[reference versions](docs/evidence.md) and [project status](PLAN.md).
The [optional PC receiver](docs/usb-host.md) uses a separate firmware image
and SQLite databases for debugging. Never run the PC receiver against the
standalone firmware.

Keep personal data under the ignored `local/` directory. Never commit exports,
access notes, roster files, firmware extracts, generated configurations or
capture logs. No vendor executables or applet images are needed to build
or run the standalone firmware.
