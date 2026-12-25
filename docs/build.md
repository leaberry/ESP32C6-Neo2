# Build, test and release NeoLab

For a blank 8 MB board, the [installation guide](../README.md) uses a prebuilt ZIP.
Use this guide to build from a Git checkout, work on the firmware or make a release.
Run commands from the repository root in an activated ESP-IDF terminal.

## Dependencies

| Task | What you need |
| --- | --- |
| Install a ZIP or use USB commands | Python 3.11, esptool 4.x and pyserial 3.5. The ESP-IDF 5.5.5 Python environment includes them. |
| Compile | Git, [ESP-IDF 5.5.5](https://github.com/espressif/esp-idf/releases/tag/v5.5.5) with the ESP32-C6 tools, CMake, Ninja and the IDF Python environment. Use the IDF installer or its install and export scripts. |
| Store records | ESP-IDF Component Manager fetches [joltwallet/littlefs 1.20.4](https://components.espressif.com/components/joltwallet/littlefs/versions/1.20.4) on the first build. Keep it enabled. The version and digest are in `appliance/dependencies.lock`. |
| Run offline tests | Python 3.11 or newer with the standard library. The dashboard test needs Chrome or Chromium. The firmware document tests use a native C11 compiler named `cc` (available on the Linux CI runner). |
| Optional | PowerShell 7 for the Windows setup dialog and wrappers. The [SPIFFS conversion](receiver.md#littlefs-migration) also uses mklittlefs 4.0.2. |
| Research only | See [reference versions](evidence.md) for the original research tools and the optional PC host character map. None of the proprietary software is needed to run NeoLab. |

## Build the firmware

```sh
git clone https://github.com/leaberry/ESP32C6-Neo2.git
cd ESP32C6-Neo2
python tools/build.py --size 8 --out dist/8mb
python tools/build.py --size 4 --out dist/4mb
```

Pick the command for your board. The script runs the same build and verification
steps as GitHub Actions. It never opens a serial port. Use a clean checkout and
a new destination for each run. A dirty build or a revision mismatch stops
release packaging. Run `python tools/build.py --help` for all options.

The script selects the correct CMake profile, reconfigures it to pick up the
Git revision and checks the flash offsets, partition table digest, image header,
size and application hash. It compares the merged image with each input at its
flash offset. Check the finished files with `sha256sum -c SHA256SUMS.txt` in
the output directory. On Windows, compare `Get-FileHash .\neolab.bin` with
the corresponding entry.

| Output | Use |
| --- | --- |
| `neolab-esp32c6-8mb.zip` or `neolab-esp32c6-4mb.zip` | Extract the USB installer and follow FLASH.txt. The 4 MB build uses USB for all updates. |
| `neolab.bin` | Upload this application alone to an 8 MB LittleFS receiver. |
| `*.merged.bin` | Flash at 0x0 on a blank board of the matching size. The ZIP still supplies the USB setup utilities. |
| Bootloader, partition table and OTA selection binaries | Individual components for developers. The 4 MB profile has no OTA selection data. |
| `BUILD-INFO.txt`, `SHA256SUMS.txt` | Identify the source commit and verify the files. |
| [LICENSE](../LICENSE) and [THIRD_PARTY_NOTICES.txt](../THIRD_PARTY_NOTICES.txt) | Keep both files with the firmware. Each USB ZIP also contains a copy. |
| `*.elf` | Debugging symbols. Add `--symbols` to include this file. |

For local edits you can compile without packaging. The target defaults to
esp32c6. Keep the two build directories separate.

```sh
idf.py -C appliance reconfigure build
idf.py -C appliance -B build-usb -DNEOLAB_USB_ONLY=ON reconfigure build
```

On Windows, `./tools/idf.ps1 appliance reconfigure build` activates the
default installation at C:\Espressif. The wrapper respects IDF_PATH and
IDF_TOOLS_PATH. The USB wrapper `./tools/neo.ps1 board status --port COM3`
respects NEOLAB_PYTHON. Run `python tools/package.py local/exports/release`
to package both existing clean builds together without recompiling.

## Tests

```sh
python -m unittest discover -s tests -v
python tests/dashboard.py google-chrome
```

Substitute your Chrome executable path if needed. The browser test uses
a temporary profile and synthetic records. It covers file transfers, student
assignments, passwords, Wi-Fi setup, reading practice editing, ZIP contents,
bulk deletion and exports. Unit tests cover radio frames, duplicate transfers,
16 simulated devices, lessons and grading, archive integrity and migrations.

The C tests run the actual file encoder and decoder against 102,400-character
inputs, including a document that doubles in size on the radio. They skip
when `cc` is absent. The [NeoTools map test](evidence.md) skips when the reference checkout is
absent. Two hardware tests skip unless NEOLAB_TEST_PORT names an attached
receiver. In PowerShell, set `$env:NEOLAB_TEST_PORT = 'COM3'` and rerun
the unit tests to read storage details and preview all eight decks. These
checks leave student results untouched. Close serial monitors first.

## Publish a release

[GitHub Actions](../.github/workflows/build.yml) tests pushes, pull requests
and manual runs. It builds both profiles in Espressif's `espressif/idf:v5.5.5`
container and retains both sets of artifacts for 30 days. Only a pushed
`v*` tag publishes a GitHub Release. The release job downloads the 8 MB
artifact, verifies its checksums and commit, then publishes those same files.

When you change ESP-IDF, the toolchain or a library, check the application
and bootloader linker maps against the upstream license files and source
headers. Update `THIRD_PARTY_NOTICES.txt` before tagging. The workflow compares
the two license files in each installer and the release downloads with the
tracked copies. It can't tell when a dependency needs a new notice.

Wait for main to pass. If you want custom notes, commit
`docs/releases/vX.Y.Z.md` first. Otherwise GitHub generates notes.
Replace the example tag with a new version. Pushing it publishes publicly.

```sh
git tag -a vX.Y.Z -m "NeoLab vX.Y.Z"
git push origin vX.Y.Z
```

Check the release assets and download links after publication. Keep backups,
captured radio traffic, credentials and vendor files outside version control.
