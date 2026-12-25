# Bench log

All times are UTC on December 24, 2026. The test setup uses the former ECU
ESP32-C6 revision 0.2, 8 MB flash, native USB Serial/JTAG on COM3 and ESP-IDF
5.5.5. The NEO 2 runs system 3.10, small ROM 1.3 and wireless 1.3. Its owner
reported wireless security off. We left that setting alone. The C6 received
a full erase before the first flash. Later builds used normal partition writes.
There was no NEO USB connection, firmware change or applet installation.

| Build | Application binary SHA-256 |
| --- | --- |
| A | `33eb8ee85b92a2abd89aca8e3838ff644e336b48cf0a10855cc8003f887b9fc5` |
| B | `b4801a3076492934dd9028f20f86955ccff0a7d4b32dc3b714d9b839bf2a5b3d` |
| C | `d7b7f5e43ee4f2bbf2eeeea7ac039e5e812cb9a00b77827dd38b2ee8785c33cd` |
| D | `3271a8625cd31adac4d8aafafcad015b4b5d35a5588d5e030ca3d9b71fa7f1d1` |
| E | `a76296e721d164dd47c3db74f6230e656c4dce7ca358e16ab734d05b4b1a890d` |

Search means applets, Control Panel, Search for Networks, Enter. Select means
highlight NeoLab and press Enter. Active runs used channel 20, PAN 0x6e32.
Private run folders under `local/` contain the per-event times and ELF hashes.

| Run and time | Build | Action and result |
| --- | --- | --- |
| scan1 22:07:08 | A | Three searches on channel 15. No new callbacks. |
| scan2 22:08:42 | A | Search with 31 ms dwell across 11 to 25. Captured broadcast requests on 12, 16 and 20. No source addresses. |
| offer1 22:11:29 | B | Three searches, two requests per search separated by about 3.58 s. The short beacon gave no listing. |
| offer2 22:13:26 | C | Three searches. The -49 dBm filter admitted no requests. |
| offer3 22:15:34 | C | Search and select with -78 dBm threshold. NeoLab appeared. The device attempted association 84 times without an ACK and returned to search. Saved the sole requesting EUI locally. |
| join1 22:17:35 | D | Select. Hardware ACK, poll, successful association response, then two data frames and repeated short-address polls. Four device requests reassembled offline. No application response yet. The user reported a shutdown during this test. |
| join2 22:20:45 | E | Search and select. The stock NEO confirmed connection after the /asdev reply. AlphaWord Cmd+Send reached /setua twice and waited at Communicating. |
| file1 22:24:28 | E | Cmd+Send, confirm NeoLab. The applet accepted /setua, then sent an empty /sendfile on service 70. |
| file2 22:26:09 | E | Cmd+Send. Status 300 with one item produced Connecting to Inbox and another empty /sendfile with hs. |
| file3 22:27:15 | E | Cmd+Send. Answering the second empty request with 200 ended the interaction without transferring data. This was a failed experiment. |
| file4 22:28:29 | E | Cmd+Send three times. The second empty request now gets 307. The NEO sent SDML bodies of 36, 34 and 34 bytes at 22:28:32, 22:29:16 and 22:29:25. SQLite contains exactly three rows. The NEO reported Finished copying to Inbox. |

The first document contained "NEO TEST 1" plus two carriage returns. The owner
removed those returns for the next two sends. Both saved documents contain the
exact ten ASCII bytes and share SHA-256
`062cc628c7ae82030948e8fc5e083907106aac1ac24bd80560d45d3f8104a806`.
We reopened the database and checked the UTF-8 export. The filename File is a
receiver-supplied label. No original slot name was observed.

## Local RP and text retrieval

All runs below used build E. Login means opening MathFacts in a Flash RP,
confirming NeoLab and using a synthetic account. Practice means choosing
the current level and confirming the start. Open means Cmd+O from an empty
AlphaWord slot on NeoLab. Run times mark the first relevant request.

| Run and UTC | Action and result |
| --- | --- |
| rp1 22:31:55 | Login with test1. Student type S failed the student check. |
| rp2 22:34:25 | Student type 1 passed. The NEO requested classes but reported no enrollment. |
| rp3 22:35:38 | Adding a count inside CL made no difference. |
| rp4 22:36:26 | A direct class under RES with ca 1 worked. The applet then requested a lock twice and reported a connection failure. |
| rp5 22:37:46 | Login, lock, previous levels, current level and question request succeeded. The applet retried a 20-field submission at the start. Open at 22:39:21 restored the applet without loading text when given 200. |
| rp6 22:39:58 | Host preparation only. No exercise. |
| rp7 22:41 | Open with status 1200 loaded HELLO FROM C6. Login at 22:42:37 followed by Practice. The 20-field message at 22:42:54 marked the start. The owner saw four questions without valid choices. |
| rp8 22:43:48 | A 21-field final arrived twice after the receiver restarted. The host rejected both because the extra wh shifted the session ID. |
| rp9 22:44:33 | The owner retried. After correcting the offset, the database saved one submission. Marked invalid choices and excluded from scoring. The applet also requested st twice. |
| rp10 22:45 | A fresh practice included the sum among three choices but it 1 hid the first operand. The user stopped at that problem. |
| rp11 22:48 | Host restarted after login but before level selection. No questions sent. |
| rp12 22:48 | The applet retried pml without an active login. A new login is needed after this interruption. |
| rp12 22:49:02 | A fresh login with test1 reached Practice with it 3. At 22:49:19 the applet sent a 197-byte final. Four correct flags and four timing values totaling 13 seconds survived a separate database connection and CSV export. |
| rp12 22:50:18 | The owner saw 4/4 and Local1, then the Practice, Test and Exit menu. The NEO released the lock at 22:50:34. |
| rp12 22:50:49 | A test2 login with w T in ptd caused grtw. The server lacks that handler. Changed the profile to w P, which presents both options. |
| rp12 22:51:50 | Log back in as test2 and choose Test on the NEO. The request at 22:52:03 carried T. The final at 22:52:23 showed one wrong answer followed by three correct ones. The times sum to 9.25 seconds. The CSV contains one test for test2. There are no results for test3. |
| roundtrip 22:54:24 | The owner confirmed the revised 1:30 goal. A perfect test saved at 22:54:37 with 8.75 seconds elapsed. Six grtw requests followed. The NEO showed a connection error after the result committed. |
| roundtrip 22:56:05 | Open loaded a 152-byte ASCII file with four carriage returns, braces and a backslash. Cmd+Send returned 179 SDML bytes at 22:56:17. The 152 decoded bytes matched the original with SHA-256 `0d4f83a9b900474511894cd5d2958046b906e1bc70e181d4cea45fc9932cc061`. |
| rp13 22:57:27 | Test2 repeated the test and scored 4/4 in 7.25 seconds against a 90-second goal. The applet accepted the empty grtw level at 22:57:40, requested pml and returned to Type of work. Both previous test results remained in the report. |
| menu1 22:58:31 | Cmd+O offered Journal and Story. The NEO returned selection 2 and received two fragments. The owner confirmed that Story opened with the red door prompt. |

## Two NEOs on one C6

Firmware F uses IDF 5.5.5. The C6 reported ELF prefix e95fcf81. The application
SHA-256 is `7e5bf302c620c081f74883076fd0bfc6e6ab788e60ea8ee84424490adf40aad1`.

In enroll2, the second NEO requested association at 23:12:50 UTC. In multi1,
the host saw mode 3, then registration for slot 2 at 23:13:36 and slot 1 at
23:14:22. Both uploads used transfer number 5. The second device sent TWO
and the first sent ONE. Separate SQLite reads confirmed the three bytes
and roster match for both rows. These uploads were seconds apart. The
16-device replay interleaves the fragments of 16 longer documents.

## Classroom trials

| Run (UTC) | Observation |
| --- | --- |
| multi1 and multi2 | Responder showed Blue and Green on device 1 and sent B. Reader shut off after login twice on device 2. The owner verified a normal restart and intact files. The host had omitted the inactivity timeout and lost the RP login when Reader asked for its class. |
| multi3 | The ten-minute timeout and login handoff reached The Red Door. Returning another list for the selected book took the user back to the picker. KeyWords called service 67, /auth. |
| multi4 | KeyWords added Local 1. Reader accepted the confirmation but immediately tried to score an empty quiz. The host refused the incomplete result. |
| multi5 | The Q wrapper made questions visible. The first answer arrived, then device 2 reported a bus error. The reply lacked fq. |
| multi6 | With fq on every acknowledgment, device 2 completed the quiz. SQLite and the screen both showed 3/3 for test2. Uppercase Y produced an incorrect failure message. KeyWords sent 826 bytes on service 67. |
| multi7 | KeyWords reported completion. The host extracted lesson 17, 48 WPM and 13 errors for test1. These numbers have not been checked against the screen. Poll 42 recorded B on device 2 and A on device 1. The latter needed retries. Some polls reached the -78 dBm cutoff. |
| multi8 | With a roster, the host now defaults to -96 dBm. Device 1 completed all Reader requests in sequence and saved 3/3 for test1. Its polls were also stronger at -57 to -55 dBm, so this test does not isolate the effect of the lower cutoff. |
| multi8, second check | The owner confirmed a faster response and a passing score. Beamer sent ONE over infrared from device 1 to device 2. Cmd+Send on device 2 stored those same three bytes under the second roster entry. |
| full16 | A temporary roster with the two real addresses and 14 synthetic entries reached mode 17 on the C6. There were no serial errors. The regular roster still contains two entries. This run tested configuration only. |

## Standalone C6

ESP-IDF 5.5.5 built the 8 MB appliance. The initial release SHA-256 is
`49bde2b3c8a7d6d8d882b681d3265e72f6bcb9e365dda89c6a1fc9b9f42ebea1`.

With the PC host stopped, device 1 selected Story with Cmd+O and sent it
back. The first flash record contained all 78 bytes. Device 2 completed
a MathFacts Practice with 4/4 in 8.75 seconds against a 90-second goal.
The owner confirmed both operations. The C6 had started the Wi-Fi stack.
This trial did not verify reception of its beacons.

The USB export unpacked into text, original bytes, CSV and JSON. After an
application update and reset, both records still matched the export. The
roster still had two devices and the Wi-Fi password was unchanged. The
dashboard read over USB matched the source byte for byte. The onboard
HTTP check got a successful JSON response from /state.

A USB test changed Journal to an unpublished two-line text and assigned
addition level 2 with a 75-second goal to test3. The board rejected a
1,201-character text and a 301-second goal. Both original entries were
restored and compared with the earlier snapshot. Headless Chrome checked
the six tabs, forms and downloads with synthetic records.

The HTTP check used the C6's own network stack. The PC has Ethernet only.
The earlier classroom trials used the PC host.

## Wi-Fi and NEO radio sharing

The phone could not see the initial access point. After the C6 called
`esp_coex_wifi_i154_enable()` with both stacks running, the phone saw
the SSID but reported a connection failure. The C6 recorded zero joins.

Application SHA-256
`7df96e73871c4f8b56913f1f8c18f3618634de54555d2a35d901bcf790033591`
adds explicit Wi-Fi receive windows. At 48 seconds after restart, the C6
reported one connected station, one address lease and zero disconnects.
At 85 seconds the page counter showed one visit. The owner confirmed the
phone connection worked. The site still had both paired devices, the original
password and both records from the first export.

The phone published Hello, but device 2 struggled to join while the phone
was connected. The first attempt failed before a file request reached the
C6. The next build changed the listening schedule after the Wi-Fi join.

Application SHA-256
`85f69029fe47f5bf7e872a28522531e108746087d34e66d6ff0f726a3506c9d0`
preserved all three published files. The phone rejoined and loaded the
dashboard. Device 2 associated, requested the file list and sent Hello back.
Inbox entry 3 matched the published text byte for byte. The C6 counted two
searches, one association request, 11 polls, 14 fragments and 13 successful
transmissions. It recorded no queue drops, transmit failures or Wi-Fi
disconnects. These counters cannot measure packets missed while listening
on the other channel.

## Dashboard load time

With the 73/12 ms schedule, the phone sometimes spent over ten seconds
on the connection screen. The browser was waiting for three consecutive
requests before the first render. One onboard HTTP check timed out during
this trial even though the phone stayed connected.

Application SHA-256
`a0a0f116c351c27a6de4a3be013a30163b1d9b3bd36fef16ea66ff5cc7976e1e`
includes the file list in the first response, defers the clock update
and requests history on demand. A headless Chrome test left the clock
request unanswered and verified the shelf rendered with no history request.
The same test checked both Inbox download formats and the JSON export.
After the update, the phone rejoined and USB checks confirmed all three
published files and the returned copy of Hello.

## Realtek Wi-Fi and deletion tests

A Realtek 8821CU USB adapter joined the board through a temporary WPA2
profile. Ethernet stayed the PC's preferred route. With a fresh TCP
connection after 1.2 seconds of idle time, six of seven requests for the
dashboard took over a second. The range was 63 to 1,828 ms. With Wi-Fi
alone the four loads took 47 to 94 ms.

Switching to shorter 10/9 ms windows with both radios enabled gave 46 to
94 ms over seven loads. Three fresh Chrome sessions reported 87, 71 and
53 ms to the first render. The tests used the PC's adapter. These numbers
do not measure phone performance or simultaneous NEO transfers.

The Wi-Fi test created and removed a disposable shelf file and an inbox
copy from the USB sample command. Stale and duplicate deletions failed.
After a reset, Windows showed the adapter connected but the receiver had
only one lease. Disconnecting the adapter and joining again restored access.
The original Files, students and three records matched a pre-test export.
Ten more loads took 31 to 94 ms. Reading history took 125 to 157 ms with
one deletion because opening a missing SPIFFS record scanned the volume.

The final application SHA-256 is
`c52ce22fa5557edcf338ff58d44d7480eb80641af48a1e8ae8f8cc3bb1a8c9f7`.
The receiver builds a 4 KiB index at startup to open deletion markers
directly. Both deletion tests passed again and the earlier marker survived.
With two markers, eight page requests took 46 to 78 ms and eight history
requests took 15 to 141 ms. The index avoids deliberate failed opens, but
most history requests still took around 125 ms. These timings do not
establish the cause of that delay. No ten-second stall occurred in the
final run.

## Continuous reception versus scheduled reception

Build `4cd33938d49e412d6fd94bb38f9b8934651e1e3bbf423c98e63991e0edfc8b7a`
enabled coexistence before Wi-Fi startup and again after radio startup.
The C6 hosted the same WPA2 access point throughout. The Realtek adapter
opened a new connection for each request. No NEO sent a packet during
these trials.

| Receiver mode | Dashboard requests | Incoming HTTP attempts counted | Full response time |
| --- | --- | --- | --- |
| 10 ms NEO and 9 ms Wi-Fi windows | 6 of 6 succeeded | 6 | 31–62 ms |
| Continuous low-priority NEO reception | 0 of 6 succeeded | 0 | Each timed out at 2.5 s |
| NEO reception paused | 6 of 6 succeeded | 6 | 32–172 ms |

The onboard HTTP check passed in all three modes. These measurements isolate
the receive policy with the C6 acting as an access point. They do not measure
Wi-Fi station mode or establish the cause of a separate phone failure.

## Home network and fallback

Application SHA-256
`9f3175292a488fd1a5f476e2c3c1c62d8522b94d1fd262062d479cd9836ff754`
preserved the existing classroom and started its protected setup network
without a saved home profile. The Realtek adapter opened the dashboard and
retrieved the network list. The receiver rejected an invalid password length.
A request to join an intentionally unavailable network returned the receiver
to setup with no saved profile. The adapter rejoined and loaded Files and
history again.

The owner entered home Wi-Fi settings in the Windows USB dialog. The C6
received a DHCP address and switched to station mode. From the PC, requests
without authentication for the page, settings and history returned 401.
Authenticated GET and POST requests to /wifi returned 403 in home mode.
The authenticated dashboard, clock update, state and history returned 200.
The owner confirmed browser access. The browser reported 57 ms to the first
render. The C6 reported traffic from a third NEO and a successful /setua
reply after a missed acknowledgment.

After a hardware reset the C6 rejoined without user input. The site, files,
student settings and existing records matched the pre-upgrade export. The
unavailable-network trial tested fallback during setup. We did not take the
home router offline during operation.

## Dashboard password changes

Application SHA-256
`3d4a03d25d681b21018938c0ff935efc5985d55e4af9795cf61a02f77593cfef`
kept the previous login on upgrade. The board rejected the factory login,
a wrong current password, a mismatched confirmation, invalid characters
and lengths outside 4 to 63. It accepted a temporary 63-character password
and rejected the previous login. After restoring the original password,
the temporary login failed. The setup network key stayed the same.

After a reset the C6 rejoined home Wi-Fi and accepted the restored password.
The files, students and saved records matched the earlier export. USB ADMIN
reported custom and SETTINGS omitted the password. The offline browser test
covered the factory warning, mismatched confirmation, setup mode and the
sign-in link in home mode. We kept the existing site on the board, so the
factory scenario used simulated dashboard data.

## Two flash sizes and the first wireless upgrade

Firmware revision `d13d6df` built with ESP-IDF 5.5.5 for both profiles.

| ESP32-C6 profile | Application bytes | Application SHA-256 |
| --- | ---: | --- |
| 8 MB and larger | 983152 | `3ec43963fbf277592f75b14a10ea4319d7e7635a1f9d6a4790cc72283d601704` |
| 4 MB USB only | 970864 | `f49d972c53ee04e6966d3e60bc67358ea26449cd34c9b687731b1ee633961390` |

On the original 8 MB board, the last two pages of the default NVS
partition were blank. A USB flash installed the two-slot bootloader,
partition table, initial OTA data and staging application. The receiver
rejoined home Wi-Fi with three paired NEOs and its previous classroom.
A stock NEO completed a 20-card addition test with a 1:30 goal. The
receiver saved 20 correct in 40.75 seconds.

The staging build rejected a missing upload credential, invalid image
header and 4 MB image header. It accepted the 8 MB application over home
Wi-Fi. The C6 restarted into ota_1, confirmed startup and reported
`nl1-d13d6df`, build ID `3348c5d66`. All six records were present. The
installed build rejected its own header before writing. The live HTML
matched the embedded source after removing the site snapshot. A private
USB export omitted the network details.

All 33 tests passed with the board connected. The USB test checked three
20-card decks per assignment for distinct problems, ranges, arithmetic
and answer keys. The Chrome test created a ZIP with ten simultaneous
submissions. Python verified every name, CRC and text. The simulated
two-batch deletion kept a later arrival and a math result. No classroom
records were deleted for this test. The 4 MB build and layout were checked
without a physical 4 MB board. Rollback after a failed boot was not induced.

## LittleFS and USB migration

On the 8 MB board we verified a full flash backup, moved the existing SPIFFS
site to two 2 MiB application slots and installed an OTA update into the
relocated second slot. The subsequent LittleFS conversion installed
`nl2-71612f4` in both slots. All eight history entries matched byte for byte,
including the two deletion markers. A temporary file passed the write,
rename, read and delete check. After startup all 131,072 bytes of the settings
partition matched the backup. A second boot, the dashboard and the USB
console all returned the same classroom. The receiver rejected a previous
SPIFFS application, a 4 MB application and its own build as OTA candidates.

## Long AlphaWord documents

We used three separate NEO 2s with their existing settings. Each opened
a document in an empty slot with Cmd+O and sent it back with Cmd+Send.
We compared the returned bytes with the generated originals.

| NEO slot on the receiver | Characters | Escaped text bytes | Result |
| --- | ---: | ---: | --- |
| 3 | 4,800 | 4,800 | Exact after correcting the short-fragment check |
| 1 | 50,000 | 50,000 | Exact |
| 2 | 43,030 | 83,030 | Exact, including braces, backslashes and line breaks |

The first upload stalled near completion. The NEO had sent a 24-byte
fragment before the end of the message. The receiver now follows the
actual byte offsets and final flag. The third test crossed offset 65,535
in both directions. The download took about three minutes, followed by
roughly 30 seconds for AlphaWord to open the text.

The C6 stored 102,400 characters over HTTP. Both HTTP and USB returned
the original bytes. The production C encoder and decoder passed full-size
tests on a computer, including 204,800 escaped text bytes. We did not
change the NEOs' file limits or transfer 102,400 decoded characters on a
physical NEO.

One Windows USB read lost bytes from an intact inbox record. The export
tool now reads available blocks, checks the receiver's CRC32 for each
record on supported firmware and retries on mismatch. After the update
to `nl2-1c38358`, all eight baseline records and all three returned
documents matched. The receiver accepted 102,400 characters, rejected
102,401 and retained the existing shelf after test cleanup.
