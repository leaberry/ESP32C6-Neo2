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
