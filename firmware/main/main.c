#include <stdint.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "esp_app_desc.h"
#include "esp_crc.h"
#include "esp_ieee802154.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nvs_flash.h"

enum { CONFIGURE = 1, STATUS = 2, RX = 3, OFFER = 4, TX = 5, MAX_BODY = 125 };
typedef struct __attribute__((packed)) {
    uint8_t magic[2], version, type;
    uint32_t id;
    uint16_t length;
    uint8_t channel;
    int8_t rssi;
    uint8_t lqi;
    uint64_t us;
} header_t;

typedef struct {
    uint64_t us;
    uint8_t channel, lqi, size;
    int8_t rssi;
    uint8_t bytes[MAX_BODY];
} packet_t;

static QueueHandle_t packets;
static volatile uint32_t received, dropped;
static volatile int8_t threshold = -60;
static uint32_t serial_id;
static uint16_t dwell;
static uint8_t channel;
static int64_t next_hop;
static uint16_t pan;
static char name[9];
static int64_t deadline;
static uint8_t tx[128], bsn;
static volatile bool busy;
static volatile uint8_t result;
static int64_t sent_at;

void esp_ieee802154_transmit_done(const uint8_t *frame, const uint8_t *ack,
                                  esp_ieee802154_frame_info_t *info)
{
    if (ack) {
        esp_ieee802154_receive_handle_done(ack);
    }
    result = 1;
    busy = false;
}

void esp_ieee802154_transmit_failed(const uint8_t *frame, esp_ieee802154_tx_error_t error)
{
    result = 2 + error;
    busy = false;
}

static void beacon(const packet_t *p)
{
    if (!deadline || p->channel != channel || p->size != 8 ||
            p->bytes[0] != 3 || p->bytes[1] != 8 ||
            memcmp(p->bytes + 3, "\xff\xff\xff\xff\x07", 5) ||
            busy || result || esp_timer_get_time() - sent_at < 12000) {
        return;
    }
    // 01.20 writes the high byte of the superframe first at 0x107236.
    uint8_t prefix[] = {0, 0x80, ++bsn, pan & 255, pan >> 8, 0, 0,
                        0xcf, 0xff, 0, 0, 'S','A','T','U','R','N', 1, 0, 0, 0};
    // Radio 01.30 reads the name at offset 10 and a receiver ID at 34.
    size_t length = sizeof(prefix) + 24 + 2 + 1;
    tx[0] = length + 2;
    memset(tx + 1, 0, length);
    memcpy(tx + 1, prefix, sizeof(prefix));
    memcpy(tx + 1 + sizeof(prefix), name, strlen(name) + 1);
    tx[length - 2] = pan & 255;
    tx[length - 1] = pan >> 8;
    for (size_t i = 12; i < length; i++) {
        tx[length] += tx[i];
    }
    sent_at = esp_timer_get_time();
    busy = true;
    if (esp_ieee802154_transmit(tx, true) != ESP_OK) {
        busy = false;
        result = 255;
    }
}

void esp_ieee802154_receive_done(uint8_t *frame, esp_ieee802154_frame_info_t *info)
{
    BaseType_t wake = pdFALSE;
    received++;
    // The PHY length includes the two octets IDF replaces with RSSI and LQI.
    if (frame[0] >= 6 && frame[0] <= 127 && info->rssi >= threshold &&
            (frame[1] & 7) == 3 && !(frame[1] & 8)) {
        packet_t p = {.us = info->timestamp, .rssi = info->rssi,
                      .lqi = info->lqi, .channel = info->channel, .size = frame[0] - 2};
        memcpy(p.bytes, frame + 1, p.size);
        if (xQueueSendFromISR(packets, &p, &wake) != pdTRUE) {
            dropped++;
        }
    }
    esp_ieee802154_receive_handle_done(frame);
    if (wake) {
        portYIELD_FROM_ISR();
    }
}

static void emit(header_t h, const void *body)
{
    uint8_t wire[sizeof(h) + MAX_BODY + 4];
    h.magic[0] = 'N';
    h.magic[1] = '2';
    h.version = 1;
    memcpy(wire, &h, sizeof(h));
    memcpy(wire + sizeof(h), body, h.length);
    size_t n = sizeof(h) + h.length;
    uint32_t crc = esp_crc32_le(0, wire, n);
    memcpy(wire + n, &crc, 4);
    if (usb_serial_jtag_write_bytes(wire, n + 4, pdMS_TO_TICKS(10)) != n + 4) {
        dropped++;
    }
}

static void tune(uint8_t ch)
{
    ESP_ERROR_CHECK(esp_ieee802154_sleep());
    ESP_ERROR_CHECK(esp_ieee802154_set_channel(ch));
    ESP_ERROR_CHECK(esp_ieee802154_receive());
    channel = ch;
    next_hop = esp_timer_get_time() + dwell * 1000LL;
}

static void status(uint32_t id)
{
    struct __attribute__((packed)) {
        uint32_t total, lost;
        uint16_t dwell_ms;
        uint8_t elf[32];
        char idf[32];
    } s = {.total = received, .lost = dropped, .dwell_ms = dwell};
    const esp_app_desc_t *app = esp_app_get_description();
    memcpy(s.elf, app->app_elf_sha256, 32);
    memcpy(s.idf, app->idf_ver, 32);
    emit((header_t){.type = STATUS, .id = id, .channel = channel, .rssi = threshold, .lqi = !!deadline,
                    .length = sizeof(s), .us = esp_timer_get_time()}, &s);
}

// Only fixed-size configuration records are accepted from USB.
static void ingest(uint8_t byte)
{
    static uint8_t buf[sizeof(header_t) + 2 + 4];
    static size_t used;
    buf[used++] = byte;
    if (used < sizeof(buf)) {
        return;
    }
    header_t h;
    uint16_t ms;
    uint32_t crc;
    memcpy(&h, buf, sizeof(h));
    memcpy(&ms, buf + sizeof(h), 2);
    memcpy(&crc, buf + sizeof(h) + 2, 4);
    bool offer = h.type == OFFER;
    if (memcmp(buf, "N2", 2) || h.version != 1 || (!offer && h.type != CONFIGURE) || h.length != 2 ||
            h.channel < 11 || h.channel > 25 || h.rssi > 0 || h.rssi < -100 ||
            (offer ? (!ms || ms == 65535 || !h.us) : (ms && (ms < 10 || ms > 5000))) ||
            esp_crc32_le(0, buf, sizeof(buf) - 4) != crc) {
        memmove(buf, buf + 1, --used);
        return;
    }
    used = 0;
    threshold = h.rssi;
    dwell = offer ? 0 : ms;
    deadline = offer ? esp_timer_get_time() + 15000000 : 0;
    if (offer) {
        pan = ms;
        memcpy(name, &h.us, 8);
    }
    tune(h.channel);
    xQueueReset(packets);
    status(h.id);
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    usb_serial_jtag_driver_config_t usb = {.rx_buffer_size = 512, .tx_buffer_size = 4096};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
    packets = xQueueCreate(32, sizeof(packet_t));
    configASSERT(packets);
    ESP_ERROR_CHECK(esp_ieee802154_enable());
    // In IDF 5.5.5 this setter also disables both auto-ACK paths and enhanced ACKs.
    ESP_ERROR_CHECK(esp_ieee802154_set_promiscuous(true));
    ESP_ERROR_CHECK(esp_ieee802154_set_txpower(0));
    ESP_ERROR_CHECK(esp_ieee802154_set_rx_when_idle(true));
    tune(15);
    int64_t next_status = 0;
    for (;;) {
        uint8_t input[64];
        int n = usb_serial_jtag_read_bytes(input, sizeof(input), pdMS_TO_TICKS(2));
        for (int i = 0; i < n; i++) {
            ingest(input[i]);
        }
        int64_t now = esp_timer_get_time();
        if (deadline && now >= deadline) {
            deadline = 0;
        }
        if (result && !busy) {
            emit((header_t){.type = TX, .id = ++serial_id, .channel = channel,
                            .length = tx[0] - 2, .us = sent_at, .lqi = result}, tx + 1);
            result = 0;
        }
        if (dwell && now >= next_hop) {
            tune(channel == 25 ? 11 : channel + 1);
        }
        if (now >= next_status) {
            status(0);
            next_status = now + 1000000;
        }
        packet_t p;
        for (int i = 0; i < 8 && xQueueReceive(packets, &p, 0) == pdTRUE; i++) {
            beacon(&p);
            emit((header_t){.type = RX, .id = ++serial_id, .channel = p.channel,
                            .length = p.size, .us = p.us, .rssi = p.rssi, .lqi = p.lqi}, p.bytes);
        }
    }
}
