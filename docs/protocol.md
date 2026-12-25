# Radio protocol notes

## C6 USB serial v1

Records start with ASCII N2, one byte each for version (1) and kind, a
32-bit message ID, 16-bit body size, 8-bit channel, signed 8-bit RSSI,
8-bit LQI, 64-bit microseconds since boot, body (up to 125 bytes) and a
32-bit CRC-32 over header and body. Integers use little endian. RX time
comes from the SFD interrupt. The host estimates UTC from the first matched
configuration reply. Use device times to compare packets within a run.

| Kind | Meaning |
| --- | --- |
| 1 | Passive configuration. The two-byte body is dwell in ms, or zero to hold a channel. RSSI sets the minimum. |
| 2 | Status. ID echoes a command, or zero for heartbeat. Body is received and dropped counters (32 bits each), dwell (16 bits), ELF SHA-256 (32 bytes) and IDF string (32 bytes). LQI reports active mode. |
| 3 | Received MAC frame without length or FCS. |
| 4 | Discovery offer. The timestamp slot holds up to eight ASCII name bytes, padded with zeros. Body holds the PAN ID. Renew within 15 seconds. |
| 5 | Transmitted MAC frame. Timestamp records submission. LQI 1 means TX completion, 2 plus driver error means failure, 255 means immediate rejection. |
| 6 | Register one EUI in the timestamp field. LQI is the roster line number. Send in ascending order after kind 4 with the same ID and PAN. |
| 7 | Queue one fragment for the short address in LQI. The ID must match the current offer. |

IDF 5.5.5 replaces the last two PHY bytes with receive metadata. Omit both
from the capture. PCAP uses link type 230. JSONL preserves channel, timing
and signal information. A TX event alone cannot prove that the NEO received it.

## Discovery

The NEO search coincides with MAC commands `03 08 SS ff ff ff ff 07`.
These are broadcast beacon requests. SS is a sequence byte. They carry no
source address. Addressing in a beacon uses the coordinator's PAN and short
address. The receiver's Thumb routine at 0x1071a4 calls 0x10987c and stores
the superframe high byte first at 0x107236, then the low byte and two zeros.
It copies the configured application payload at 0x107254. The configuration
path at 0x104c4e caps it at 44 bytes. This build tries 37.

| Payload offset | Interpretation and evidence |
| --- | --- |
| 0 to 5 | SATURN. The older 8051 startup copies CODE 0x487b to XDATA 0xf752. The signature at CODE 0x4988 maps to 0xf85f. |
| 6 to 9 | Trial bytes 01 00 00 00 from the receiver's initialized data. Module 0x1111 reads bit 1 of byte 7. |
| 10 to 33 | Display name. The loop at 0x1127 copies until zero and limits display to 24 bytes. |
| 34 to 35 | Two bytes compared by 0xbfb1 and stored at 0x1178. We use the PAN as a stable identifier. |
| Last | Sum of all preceding payload bytes modulo 256. The call at 0x2512 reaches bank 1 address 0xad11 via 0x0086. It checks this sum and compares six bytes at 0xad6e. |

The older 8051 SPI dispatcher at 0xc581 sends 0200 to 0x8d27, 0201 to
0x916a and 0202 to 0x8968 via the same bank helper. The MAC beacon request
builder calls 0x3c45 at 0x33f4 and emits command 7. Neither USB HID framing
nor the A5 SPI command prefix belongs in this MAC frame.

## Association

After selecting NeoLab, the NEO sends a 23 c8 association request to PAN 6e32,
short address 0000. Its source PAN is ffff and capability byte is 80.
Only an enrolled EUI can receive a response. The host sends kind 6 with the
offer ID and PAN, using the timestamp slot for that EUI (little endian).
Status mode 0 means passive listening. Mode 1 advertises without automatic
ACK. Modes 2 through 17 indicate one through 16 configured addresses with
filtering, the pending table and automatic ACK enabled. The host waits for
the exact count. For kinds 6 and 7, slot zero aliases the first device for
older hosts. Each slot has a separate 32-fragment queue, pending timer,
retry count, assembler and application session.

In join2, the NEO polled after 987 ms. The response used 63 cc, compressed
PAN and two extended addresses. Payload 02 01 00 00 assigns short address
0001 and status 0. The first associated data followed 10.6 ms later.
Short polls use 63 88. The host queues individual Saturn fragments with
serial kind 7 and the current offer ID. The C6 signals pending data and
delivers a 61 88 data frame on the next poll, then removes it after ACK.

## Saturn data

The first two received fragments started with 18 01 02 1c 01 00 00 00 and
18 01 01 79 01 5e 00 00. The older radio constructs this header at 0xa22f
and validates it at 0xa40a.

| Byte | Meaning |
| --- | --- |
| 0 | 18 hex on the observed unencrypted link |
| 1 | Service number. Device registration and applet identification use 1. |
| 2 | Bit 1 marks the start and bit 0 marks the end. |
| 3 | Sum modulo 256 of the other seven header bytes |
| 4 | Transfer number |
| 5 to 7 | Little-endian byte offset. Most fragments carry 94 bytes. A short packet alone does not end the message. |

The checksum covers the header only. Use the radio FCS for frame integrity
and check SDTP cl against the assembled body. A valid message can fit in
one fragment. The /asdev request with ri 515 had a 68-byte device description.
The radio dispatch table at XDATA 0xf948 maps service 1 operation 3 to the
handler at 0xb504. This handler accepts status 200. A matching ri, zero
content length and an empty response body worked on hardware. The next
stock Cmd+Send issued /setua with 84 body bytes. The file-transfer applet
route table at 0xbdb2 maps /setua to 0x625c, /auth to 0x62fe and the two
file operations to 0x627a. These handlers all accept 200.

The RP applet in Manager contains /rpss at 0x13d50 and an RP login template
at 0x1402e. MathFacts templates include ptd (0x13dea), gsd (0x1423e) and
two ssd layouts (0x142b4, 0x14323). Those layouts contain dollar-separated
values. Do not interpret the numbers as grades without a known session.

## AlphaWord upload on system 3.10

1. Cmd+Send triggers /setua on service 1. The applet identifies Wireless File Transfer. Reply 200.
2. An empty /sendfile on service 70 asks for a destination. Return 300 with the list generated by choices(). The server strings near 0x5497d0 describe the list controls.
3. A second empty /sendfile carries hs equal to 1. Respond 307 with an nf element containing the transfer ID and name. In the applet, 0x6292 maps 307 to result 14. The jump table at 0x9ffe routes that result to 0xa0ba, which reads the name and ID before calling the upload size routine at 0xa188. A 200 at this stage ends the operation without sending anything.
4. The third /sendfile carries the document in a bd child. Routine 0x4e30 identifies backslash and both braces for escaping. Preserve the whole SDML body, unescape the text and commit before sending 200. Status 200 reaches 0xa022 and shows completion if the applet is in state 8.
5. After Enter, the client restores its previous user agent with another /setua.

The captured names and bytes describe this NEO and local server. They do not
establish compatibility with all applet versions. For privacy the normal
capture path omits application payloads. Inspect document data via the inbox.

On a 4,800-character upload we saw 24 bytes at offset 1,034 followed by
94 bytes at 1,058. The next short fragment carried 84 bytes at 1,998.
Accept contiguous offsets and use the final flag to detect the end. Check
the declared body length and the closing braces before committing the file.
A partially received upload never becomes an inbox entry.

## Cmd+O

In run rp5 the NEO requested /receivefile on service 70. The empty request
received a 300 list offering Home. The next empty request had an hs header.
The host sent 200 and a single nf element with one bd child. The prefix
matches the applet literal at 0xc400 used at 0x5d4c. The applet then
restored the user agent. No file is available unless the operator explicitly
supplies one at startup. The reply uses CR for line breaks. A 200 reply did
not load any text. The check at 0x5d72 requires internal result 13, which
0x62b0 maps from SDTP 1200. Run rp7 confirmed this on a real NEO.

The NEO skips the list when there is only one item. In menu1 the host
offered Journal and Story as items 1 and 2. Selecting Story produced hs
equal to 2 in the second /receivefile. The host looks up that ID in
the menu it built at startup and never reads a path from the radio.

Large documents use a stream on the C6. The shelf keeps the plain text
length and the escaped SDML length. The C6 sends one fragment at a time and
advances only after an ACK. Offsets include the SDTP header and escapes,
so even a 51,200-character file can need all three offset bytes.

## MathFacts in a Flash RP

The stock applet sends XML on /rpss, service 65. Every row below represents a
request seen on the radio. Offsets refer to the Manager applet, which may
differ from the installed build. The host implements a private class called
Home with synthetic students test1 through test3. There is no upstream server.

| Request | Fields and evidence |
| --- | --- |
| RP OLM lg v2 | u and p1. Never log their values. The RES element needs a equal to alw and ut equal to 1. Code at 0x37ba stores ut at offset 0x27. Code at 0x964e compares it to the string 1. APP v is 5. |
| MF MRT scl v1 | uid and csy. Code at 0x3b98 passes the RES element to 0x503a. Set ca on RES and put the C element directly inside it. cid, sid, d and t select a class. A nested CL with ca fails. |
| lk v3 | uid with cmd l or u. The applet builds these at 0x11e6e and 0x11ec0. The single local client requests a lock before asking for levels and releases it on exit. |
| pml v4 | uid, csy, cid and sid. The empty lvl branch at 0x457a means no previously mastered level. |
| ptd v1 | Same four IDs. The installed applet requests v1 even though the archive contains v2. Code from 0x3d52 through 0x4352 reads session, level and preference attributes. Values other than the observed work and level selection remain experimental. |
| gsd v3 | uid, cid, sid, lid, w and lv. The applet asks for work P during practice. Code at 0x47f6 reads ti and 0x4846 selects Q children of ITEMS. Code at 0x5530 checks the one-based index. NeoLab generates the arithmetic. |
| ssd v3 | sd and lv. At 0xbc6e the applet chooses between the 20-field Y form and the 21-field N form. The parser at 0x49ea reads wh. |

The installed applet requested lid 1 on the current-level path even when
the parent selected assignment 8. Use lid 1 throughout the exchange. The
receiver snapshots the assignment at ptd and uses it for the question
generator and score record. The numeric assignment selects the operation
and range independently of the current lesson ID.

The applet sends Y at the start. The first field is index zero. Fields
2 through 6 hold session, student, class, user and level. Field 7 is the
constant 4 from 0x47b4. The N form inserts the wh string at index 1,
moving the session to index 3. This matters for retries after a host
restart. The host verifies both the original device and the student IDs.
It saves the two messages separately and refuses conflicting finals.

For a missing sum use it 3. With it 1 the first operand is blank instead.
The display routine at 0x10646 maps item types to the hidden term.
For multiple choice, ck is the one-based index of the right answer in
d1 through d3. The applet subtracts one at 0x9ff6 and indexes a table of
15-byte strings. Setting ans alone leaves no valid choice on screen.
At 0xb352 and 0xb3a4 the applet appends a zero for an error or a one
for a correct answer. At 0xb408 it scales quarter-second ticks by 250.
The N message carries these vectors at indices 9 and 10 with underscore
separators. Index 11 counts attempted problems and 16 gives the question
count. The last field indicates P or T. The report sums item times in
seconds. Raw submissions remain available in the private database.

The ptd attribute w and the gsd attribute w have different roles. Setting
ptd w to T caused the NEO to send grtw before displaying the menu.
Use P in the ptd reply to get the Practice, Test and
Exit menu. The NEO then sends the user's actual selection in gsd and ssd.
In the upper right the applet shows the student's name. Setting the first
name to Test made the practice screen confusing. The host now uses Local.

At 0xd370 the applet copies the current goal from session offset 0x55
(cg in the ptd reply) to work offset 0xec. The one-second goal seen during
the first test came from cg equal to 1. Index 17 of the final submission
reports the goal in seconds. Index 15 contains the selected answers for
these addition exercises. Only expose them when their count matches the
number of problems.

A perfect test within the goal also triggered grtw v1 after the final
submission. Both 0xdb9c and 0xfcd0 call the level reader at 0x447c.
The latter checks for alw at 0xfce4. A nonempty lvl is split into four
dollar-separated values at 0x4594. The local host has one parent-assigned
level at a time, so it returns an empty lvl using the branch at 0x457a.

## Classroom services

Responder registers with /setua and uses service 64, /act. A 200 response
carries an act with an app, title and response. In the Responder image,
0x7bf2 defines the question fields, 0x7e32 defines the activity fields
and 0x2798 selects enabled keys. Type b enables A and B. The device sends
a lower-case letter in the r element. The host keys the first vote by poll
number and device. It returns a no-response question after recording it.

Reader uses service 65, /rpss. The installed applet logged in with an RP
request that lacked PRM/APP. The following ART hs request identifies Reader.
The handler at 0xc60c reads natl and the code at 0xc684 multiplies it by 240.
The host supplies ten minutes. Following scl and qt, the first iq gets the
matching title under RES/Q. The second iq selects the language and needs a
confirmation on RES. For fq, 0xbed0 calls 0xd23c. That function reads spid
from RES and nq, fq and the QA list from Q. At 0xd78e, the applet finds a
question by its one-based n and reads q text and a elements with l labels.

Each sr reply must include the next question number in fq. The applet at
0x99b8 looks for the literal allowed status and then searches for the fq
attribute without checking for a missing match. A missing number coincided
with a bus error in multi5. Keep the regression test for each acknowledgment.
The final sq request receives nc, pc, pcp and p. The comparison at 0x792e
uses lower-case t for a pass. The host records a single score per session.

The standalone firmware selects a published practice by qn during iq and
keeps the selection per device. The ssi value stays at 1. On fq the
receiver snapshots the question count, title, answer key, revision and
passing threshold for that session. Editing a practice cannot change the
score for a deck already delivered. Passing requires the exact fraction
correct to meet the configured percentage. The displayed percentage is
rounded to the nearest integer.

The dashboard sends practice and delete-practice through /change. New
practices use revision 0. Updates must match the saved revision. The
reading namespace holds one NVS entry per quiz number. The receiver
checks the escaped XML size before saving a practice. Drafts and missing
numbers return qnf. The shelf title is a reference for the teacher.
Students open the text separately in AlphaWord.

KeyWords uses service 67. The applet's table at 0x1d598 includes /auth and
/sendfile. The login body contains SRQ/KWH with op lg. The transfer routine at
0xd8ee sets the record length to 0x33a. The Manager archive's KWGateway
ILessonTransfer.QueryOneDeviceForKWData method locates 21 lesson records
of 25 bytes each at offset 255, the active count at 781 and zero-based
indices at 782. KeyWordsLesson maps bytes 21 to 24 of a row to actual WPM,
errors, target WPM and allowed errors. Retain only recognized test IDs and
lesson fields. Never log the tk header value or save a raw student record.

## Standalone build

The C6 shares the radio driver with the USB host build. Each roster entry
has its own reassembly buffer and pending reply queue. The standalone code
takes consecutive 94-byte chunks up to 16 KiB per request. A new first
fragment starts a fresh message. Unfinished messages expire after 15 seconds.
The receiver checks the SDTP length before dispatch and echoes ri in the reply.

The dashboard uses GET /state for settings and roster status, GET /history
for a streamed array of records and POST /change for edits. All three require
the X-NeoLab header set to 1. The root page and API accept the board's own
IPv4 address as Host. Home mode also accepts its DHCP hostname and requires
HTTP Basic authentication as admin. A fresh site uses `0000`. The
`default_admin` flag in the snapshot tells the page when to warn the user.
POST /change with `op` set to `admin` requires `current`, `password` and
`confirm` in both modes. After a successful change, the next home request
must use the new password. The USB HTTP check expects a 401 challenge in
home mode and a state response on the setup access point.

GET / includes a snapshot of /state encoded as base64 inside a plain text
script element. This keeps the browser from interpreting a file's text as
markup. The browser draws Files immediately and sends its clock update
in the background. The update includes load_ms, elapsed browser time from
navigation until the first render call finishes. It excludes the later
history request. Inbox, Students and Progress fetch history when the count
changes or a tab first needs the data.

The settings partition at 0x210000 holds the original versioned NVS blob
and the current votes. Boot loads that baseline and applies smaller NVS
entries for students, shelf files, device names, pairing, names and polls.
Edits update just the affected entry. Unchanged edits, Wi-Fi samples,
clock sync and lesson previews require no settings writes. Earlier firmware
that only reads the baseline cannot see newer edits.

The records partition stores numbered JSON files. It starts at 0x430000
on the 8 MB layout and 0x230000 on the 4 MB layout.
The receiver writes each new entry to a temporary file and renames it before
acknowledging success. An unreadable nonblank partition stops startup.

The delete-file operation checks the slot, title, published flag and original
text before clearing a shelf entry. The next new file uses the lowest empty
slot. Delete-inbox accepts only inbox records. It writes a small dN marker
before removing rN. The original takes precedence until removal succeeds.
The last field stays monotonic. The removed field tells clients to refresh
their cached history even if the last record number stayed the same.
The browser sends delete-batch with up to eight specific IDs per request.
The receiver checks each record type and stops on the first error. A batch
can partially complete. The browser creates the inbox ZIP in memory.

## Firmware layout

The 8 MB layout keeps the OTA selection pages at 0xd000 and 0xe000.
The two 2 MiB applications start at 0x10000 and 0x230000. The 128 KiB
settings partition sits between them at 0x210000. Records occupy
0x430000 through 0x7fffff. The 4 MB layout retains a 2 MiB factory
application, no OTA selection pages and records ending at 0x400000.

Builds starting with nl2- use LittleFS (data subtype 0x83). The nl1-
SPIFFS and nl2- LittleFS releases each accept OTA images only from their
own series. Settings and Wi-Fi stay in NVS. The firmware formats a new
records volume only after confirming every byte is erased. It refuses
a nonblank volume that fails to mount.

The USB conversion in host.littlefs validates the original and destination
tables. It copies each ROW response byte for byte to rN or dN, packs a
LittleFS image with 4096-byte blocks and 256-byte pages and verifies the
unpacked contents. It writes the volume, all application slots and finally
the table. A full flash comparison precedes restart. The USB FSCHECK command
writes, renames, reads and removes one temporary file without consuming an
ID. Conversion finishes by comparing the live rows with their source bytes.

STATE reports filesystem, used, reserve and capacity. Capacity excludes
the 32 KiB write reserve. The receiver caches the allocated block count
between writes to avoid walking the filesystem on each dashboard refresh.
Record timestamps live in the JSON. LittleFS modification times are disabled.

Only the 8 MB build registers POST /update. It requires X-NeoLab and an
explicit X-NeoLab-Admin Basic credential on both networks. The default
login cannot authorize it. Upload a raw 8 MB profile application with
a known length. The receiver verifies it before selecting the next slot.
Startup confirms the pending build once the site, HTTP service and radio
have started, Wi-Fi has settled into setup or home mode, and five seconds
of uptime have elapsed. Image integrity checks do not authenticate a publisher.

The standalone USB console accepts one ASCII command per line. DECK n
generates a preview XML response for level 1 through 8. STATE and
ROW n return JSON. CHECK requests /state on the C6 itself. PAGE returns
the HTML template without site data. POST followed by a JSON object uses the same settings
handler as the dashboard. PAIR followed by a 16-digit hexadecimal address
adds a roster entry. ACCESS returns private Wi-Fi credentials. Keep console
output out of captures and Git.

The C6 has one shared RF path. See Espressif's
[coexistence guide](https://docs.espressif.com/projects/esp-idf/en/v5.5.5/esp32c6/api-guides/coexist.html).
Before a phone joins, the main loop alternates roughly 27 ms of NEO
reception with 29 ms for Wi-Fi. New clients get 1.2 seconds to obtain an
address. With a phone connected, the receiver switches to medium priority
for 10 ms of NEO reception followed by 9 ms for Wi-Fi. A recognized NEO
packet extends listening by 220 ms for the next fragment. A new HTTP
connection or request gives Wi-Fi up to 550 ms once the NEO burst ends.

This timing applies to the private setup AP. In home mode the C6 is a
Wi-Fi station. The NEO radio listens continuously at low priority with
ESP-IDF arbitration. NEO reception pauses during network transitions.

The settings partition holds the home profile and dashboard credentials in
the Wi-Fi namespace. On first change the receiver replaces any older
generated password with a salted PBKDF2-HMAC-SHA256 verifier in `login_v1`.
It caches a digest in RAM after successful authentication. The Wi-Fi
driver uses RAM for its working configuration.
Boot and reconnection use a 20-second deadline that includes DHCP. The
receiver replaces the saved profile only after a successful join. Failure
starts a scan, stops station mode and brings up the private access point.
The access point and home station never run simultaneously.

Only the private access point offers GET and POST /wifi, both with the
X-NeoLab header. GET supplies the scanned network list, default login flag,
hostname, failure message and presence of a saved profile. POST accepts
a candidate or a request to retry the saved profile. The home passphrase
is never returned. Keep setup traffic private.

USB ADDRESS returns the current mode and IPv4 address. ADMIN returns
`default` or `custom`. SETTINGS reports the same fields as GET /wifi.
JOIN takes a JSON object containing ssid and
password, or a retry or setup flag. Do not log these commands. The Wi-Fi
scan and credentials are absent from STATE, history and site exports.

USB command RADIO reports counters since boot. Searches count beacon replies
attempted, associations count requests, polls count data requests and
fragments count incoming NEO data frames. A failed transmit reports the
driver error plus two, or 255 if the driver refused to start. WIFI pauses
NEO reception for 90 seconds. BOOST raises the NEO priority on the next
receive window. NEO requests continuous listening. Both overrides expire
after 90 seconds and may interrupt phone access. CHECK reports Wi-Fi totals
without logging station addresses.

NATIVE runs the receiver continuously at the driver's low priority for
90 seconds, leaving arbitration to ESP-IDF. The access point stays enabled.
This diagnostic can make the dashboard unreachable during the trial.
WIFI overrides it to pause NEO reception.

WEB shows aggregate counters since boot. An lwIP callback counts incoming
TCP SYNs on ports 80 and 443 addressed to the access point, excluding the
board's own HTTP check. It does not log addresses or inspect request bodies.
Opens include connections accepted by the HTTP server, requests count calls
to its registered handlers, and pages count accepted root requests.

For bench tests, SLOTS followed by two integers temporarily sets the NEO and
Wi-Fi windows in milliseconds when a client is connected. Both values must
be 4 to 100. Reboot to restore the defaults. SAMPLE writes a disposable USB
test entry to the inbox with device number zero.
