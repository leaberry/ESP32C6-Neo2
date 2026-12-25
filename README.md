# NeoLab for AlphaSmart NEO 2

NeoLab turns an ESP32-C6 into a wireless receiver for AlphaSmart NEO 2s. Send writing to the NEOs, collect files, assign math practice and review scores in a browser. The receiver stores everything locally and runs on USB power. You can leave the computer off.

![NeoLab's writing shelf showing Journal, Story and Hello with their character counts and published status](docs/screenshots/writing-shelf.png)

## Install on an 8 MB ESP32-C6

You need a board with **native USB Serial/JTAG**, a USB data cable, a stock NEO 2 and an [ESP-IDF 5.5.5 terminal](https://github.com/espressif/esp-idf/releases/tag/v5.5.5). The terminal includes Python, esptool and pyserial. You don't need to compile anything.

**Start with a blank board.** Flashing replaces its firmware and partition table. If it already runs NeoLab, use [the update or migration instructions](docs/receiver.md#firmware-updates). For a 4 MB board, use the [USB-only build](docs/build.md#build-the-firmware).

1. Download [neolab-esp32c6-8mb.zip](https://github.com/leaberry/ESP32C6-Neo2/releases/latest/download/neolab-esp32c6-8mb.zip) from [Releases](https://github.com/leaberry/ESP32C6-Neo2/releases). Extract it and open the ESP-IDF terminal in the folder containing `flash_args`.
2. Plug the board into its native USB port. Replace `COM3` below with your port. Run the first command and confirm **Detected flash size** is at least 8 MB before continuing.

   ```sh
   python -m esptool --chip esp32c6 --port COM3 flash_id
   python -m esptool --chip esp32c6 --port COM3 -b 460800 write_flash "@flash_args"
   python -m host.board access --port COM3
   ```

3. Join the **NeoLab-XXXX** Wi-Fi network using the setup password printed by the last command. Stay connected without internet and open [http://192.168.4.1/](http://192.168.4.1/).
4. Under **Receiver → Change password**, change the default dashboard password `0000`. You can keep using the private network or choose **Set up Wi-Fi** to join your 2.4 GHz home network.
5. If you joined home Wi-Fi, reconnect your phone or computer to it. Run `python -m host.board address --port COM3` and open the reported IP address with `http://`. Sign in as `admin` with your new password.

## Pair a NEO and send your first file

1. On the dashboard, choose **Receiver → Pair a NEO → Start pairing**.
2. Within 45 seconds, open **applets → Control Panel → Search for Networks** on one NEO and select **NeoLab**. This is the NEO radio network. Only phones and computers join **NeoLab-XXXX**.
3. Open an empty AlphaWord slot, press **Cmd+O** and select **Story**. Press **Cmd+Send** to return a copy. Choose **Inbox** if prompted.
4. Open **Inbox** on the dashboard and tap **Refresh**. You should see the returned text. Repeat pairing one NEO at a time.

The roster holds 16 devices. We tested two physical NEOs together and simulated 16. Use a trusted network, aliases and disposable PINs. The dashboard uses HTTP and the NEO radio link is unencrypted.

## Tested applets

| Applet | What we tested |
| --- | --- |
| AlphaWord Plus | Open a published document and send a copy to the inbox. A 50,000-character file made the round trip byte for byte. |
| MathFacts in a Flash RP | Sign in, practice and test with 20 cards and a 90-second goal. |
| Accelerated Reader 1.2 | Take and score locally written Reading Practice quizzes. |
| KeyWords Wireless 4.0 | Add a student, complete a pre-test and send typing results. |
| Responder 1.2 | Vote in an A/B poll from two NEOs. |
| Beamer 1.01 | Beam text directly between NEOs over infrared, then send the copy to NeoLab from AlphaWord. |
| Control Panel | Find the network and connect to the receiver. |

The [file editor](docs/classroom.md#work-with-longer-documents) imports plain text and handles up to 102,400 characters. AlphaWord Plus defaults to 51,200 per file.

Try `test1` with PIN `1234` for a practice session. Change or pause the three demo accounts under **Students** before regular use. NeoLab uses local accounts and original quizzes. It doesn't connect to Renaissance Place.

![Progress showing MathFacts scores, a reading quiz and a KeyWords report](docs/screenshots/progress.png)

Both screenshots show the dashboard served by the C6 with sample classroom data.

## Guides and credits

- [Wi-Fi, updates, migration and troubleshooting](docs/receiver.md)
- [Download diagnostics before restarting the receiver](docs/receiver.md#download-diagnostics)
- [Classroom activities, reading quizzes and exports](docs/classroom.md)
- [Dependencies, builds, tests and releases](docs/build.md)
- [Reverse engineering credits and source links](docs/evidence.md) · [Protocol notes](docs/protocol.md)
- [Hardware tests](docs/lab-log.md) · [Test coverage and limits](docs/status.md) · [Optional PC receiver](docs/usb-host.md)

Thanks to the [BetaWise researchers](https://github.com/betawise/betawise/tree/master/research) for documenting the NEO radio and receiver, and to [NeoTools](https://github.com/lykahb/neotools) for the AlphaSmart text tools.

## License and independence

NeoLab's original code and documentation use the [MIT License](LICENSE). The firmware includes libraries with their own licenses. Keep the [third-party notices](THIRD_PARTY_NOTICES.txt) and MIT license with any firmware you distribute.

NeoLab is an independent project. Renaissance Learning and AlphaSmart have no affiliation with NeoLab and do not sponsor or endorse it. Product names and trademarks belong to their respective owners.
