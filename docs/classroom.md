# Classroom guide

## Dashboard

| Dashboard | What to do |
| --- | --- |
| Files | Write, import or edit up to eight documents. Use a title of up to 16 printable ASCII characters. Publish the ones students can open with Cmd+O. A single published text opens immediately. |
| Inbox | Press Cmd+Send in AlphaWord, then refresh. Save one text, its original bytes, or download all visible texts in one ZIP. |
| Students | Assign addition, subtraction, multiplication or division in either range, 0–7 or 6–12. On the NEO, sign in to MathFacts in a Flash RP, select the current level and choose Practice or Test. |
| Progress | Filter by student to see MathFacts scores and answer times, reading scores and KeyWords typing reports. Earlier four-card scores keep their original denominator. |
| Classroom | Create reading practices for Accelerated Reader or start an A/B poll for Responder. Each device gets one vote per poll. |
| Receiver | Name a NEO, inspect storage and radio activity, check firmware, and view Wi-Fi details including the active IP and MAC. Refresh for current signal strength and recent average, low and high readings in dBm. |

## Work with longer documents

Choose **Files → New file**. Paste your text or choose **Import .txt**. The
editor counts words and characters as you type. Line breaks count as one
character each. Use printable ASCII with straight quotes. If the editor finds
an unsupported character, it shows the first one and its position. **Download
.txt** saves a local copy of your current draft, including unsaved changes.

NeoLab accepts up to 102,400 characters per shelf document. The NEO's own
limit also applies. AlphaWord Plus defaults to 51,200 characters per file.
NEO Manager can raise that setting to 102,400 if the device has room. See
the [NEO 2 manual](https://uk.renaissance.com/wp-content/uploads/2013/08/NEO2-User-Manual.pdf#page=49).

Use an empty AlphaWord slot for **Cmd+O**. Allow a few minutes for a long
transfer and keep the NEO near the receiver. Wait for **Cmd+Send** to finish
before checking the inbox. Keep the original on your NEO until you've checked
the returned copy. Choose **Original bytes** if you need the raw NEO encoding.

**Save** writes a new copy before replacing the old one. Leave space for both
copies on the receiver. If saving fails, keep the editor open, download your
draft and retry. Site exports include complete documents. Use the matching
USB export tools with this firmware. Export before downgrading because older
firmware can't read long documents.

## MathFacts

Each new MathFacts session has 20 cards and a 90-second scoring limit.
The range applies to the addition pair or multiplication factors. Inverse
cards use the same facts, so a 6–12 division card might ask for 72 ÷ 9.
Division always has a whole-number answer and a nonzero divisor.
The NEO controls the exercise screen. The receiver uses the answer times
the applet reports and gives no credit for answers after 90 seconds.

## Inbox and file names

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
