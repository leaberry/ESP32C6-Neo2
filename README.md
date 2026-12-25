# NeoLab

Run a small classroom on an 8 MB ESP32-C6. A stock AlphaSmart NEO 2 joins
the receiver over its built-in radio. A parent or teacher opens the dashboard
on the home network or on the C6's private access point. Once configured, the
board needs only USB power. The page uses no internet services.

## Start a site

1. Use an ESP32-C6 with 8 MB of flash, native USB Serial/JTAG and ESP-IDF
   5.5.5. Flashing replaces the program and partition layout. Check the board
   and port and back up anything you need first. Begin with a blank board.
2. In an activated ESP-IDF terminal, run the commands below from the project
   root. Substitute the board's serial port. The project uses components
   included with ESP-IDF. The USB setup tool needs Python 3.11 with pyserial.
3. Save the setup network and dashboard passwords printed by the last
   command. Join the setup network, choose to stay connected without internet
   and open [the setup page](http://192.168.4.1/). Choose **Set up Wi-Fi**.
   Use a 2.4 GHz WPA2 or WPA3 Personal network. After the C6 joins, return
   to your home Wi-Fi. Open its new address and sign in as `admin` with
   the separate dashboard password. See [Wi-Fi setup](#wi-fi-setup) below.
4. In **Receiver**, set the classroom name and the NEO network name.
   Select **Pair a NEO**. During the next 45 seconds, use applets → Control
   Panel → Search for Networks on one NEO and choose the network. Refresh
   the dashboard to check the device number. Repeat for each NEO. Pair one
   at a time and keep other NEOs idle.
5. Open **Students**. Give each student a short alias, a disposable PIN,
   an addition level and a time goal. The initial accounts are `test1`,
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

## Wi-Fi setup

On Windows you can skip joining the setup network. Run
`pwsh -NoProfile -STA -File .\tools\wifi.ps1 -Port COM3` with PowerShell 7.
The dialog sends the network name and password over USB. It shows the
dashboard address and password after the router assigns an address.

In the setup page or the Windows dialog, select a scanned network or type
its name. The receiver supports network names up to 32 bytes and passwords
of 8 to 63 bytes. The list is from the last setup scan. Save the dashboard
password before switching networks. The C6 saves a new Wi-Fi profile only
after it receives an address. A failed attempt preserves the old profile.

Each time it powers on, the C6 tries the saved network. If the connection
fails or drops during use, it allows about 20 seconds to connect before
opening its private access point. It stays available there until you choose
**Set up Wi-Fi → Retry saved**, enter another network or restart the board.
You can also leave it in this mode for portable use.

| Task | USB command |
| --- | --- |
| Find the current mode and IP address | `python -m host.board address --port COM3` |
| Recover setup and dashboard passwords | `python -m host.board access --port COM3` |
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
| Inbox | Press Cmd+Send in AlphaWord. Wait for completion, then refresh the page to read the copy or save it as text or original bytes. |
| Students | Set MathFacts in a Flash RP to addition level 1 (sums up to 8) or 2 (up to 16) and 5 to 300 seconds. Assignments apply to the next session. Sign in and choose the current level, then Practice or Test. |
| Progress | Filter by student to see completed four-question MathFacts sessions, individual answer times, reading scores and KeyWords typing reports. |
| Classroom | Start an A/B poll and open Responder on each device. Each device gets one vote. For Accelerated Reader, read Story first, then select Reading Practice quiz 1, The Red Door. This original quiz has three questions and a 50% pass mark. |
| Receiver | View roster entries, recent radio activity and available record space. Use Refresh after a transfer. |

Use **Delete** on a Files card or Inbox row and confirm the item shown.
Deleting a shelf file frees its slot. Deleting an inbox copy removes only
that submission. Neither action changes the original on a NEO or previous
exports. Download any copy you want to keep first. There is no undo.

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
  access point can manage the site and see the dashboard password. Home
  mode uses HTTP Basic authentication. HTTP traffic is unencrypted. Use
  trusted networks only and keep port 80 off the internet. The board
  stores the Wi-Fi profile in unencrypted flash. Anyone with USB access
  can retrieve the dashboard password and export the records. The NEO radio uses its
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
profile and synthetic records.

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
