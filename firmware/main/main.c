#include <stdint.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "esp_app_desc.h"
#include "esp_crc.h"
#include "esp_ieee802154.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#ifdef NEOLAB_STANDALONE
#include "site.h"
#include "esp_system.h"
#include "network.h"
#include "update.h"
#include "esp_coexist.h"
#include <stdio.h>
static unsigned searches, associations, polls, fragments, sent, failed, last_error;
#endif

enum { CONFIGURE = 1, STATUS = 2, RX = 3, OFFER = 4, TX = 5, PEER = 6, REPLY = 7, MAX_BODY = 125 };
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
#ifndef NEOLAB_STANDALONE
static uint32_t serial_id;
#endif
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
#define MAX_PEERS 16
_Static_assert(CONFIG_IEEE802154_PENDING_TABLE_SIZE >= MAX_PEERS, "Increase pending table");
typedef struct {
    uint8_t addr[8], short_id[2];
    int64_t pending_until, expires;
    QueueHandle_t downlink;
    unsigned retries;
#ifdef NEOLAB_STANDALONE
    download_t *download;
    uint8_t document, transfer;
#endif
} link_t;

static uint8_t eui[8], dsn, count;
static link_t links[MAX_PEERS];
static volatile bool paired_mode;
#ifndef NEOLAB_STANDALONE
static uint32_t offer_id;
#endif

static void cancel_reply(link_t *link)
{
#ifdef NEOLAB_STANDALONE
    if (link->download) {
        fclose(link->download->file);
        free(link->download);
        link->download = NULL;
        link->document = 0;
    }
#endif
    xQueueReset(link->downlink);
    esp_ieee802154_clear_pending_addr(link->short_id, true);
    link->expires = 0;
    link->retries = 0;
}

static void radio_mode(bool enable)
{
    ESP_ERROR_CHECK(esp_ieee802154_sleep());
    ESP_ERROR_CHECK(esp_ieee802154_set_promiscuous(!enable));
    ESP_ERROR_CHECK(esp_ieee802154_set_coordinator(enable));
    ESP_ERROR_CHECK(esp_ieee802154_reset_pending_table(false));
    ESP_ERROR_CHECK(esp_ieee802154_reset_pending_table(true));
    if (!enable) {
        for (int i = 0; i < count; ++i) {
            cancel_reply(&links[i]);
            links[i].pending_until = 0;
        }
        count = 0;
    }
    ESP_ERROR_CHECK(esp_ieee802154_set_pending_mode(ESP_IEEE802154_AUTO_PENDING_ENABLE));
    ESP_ERROR_CHECK(esp_ieee802154_set_panid(enable ? pan : 0xffff));
    ESP_ERROR_CHECK(esp_ieee802154_set_short_address(enable ? 0 : 0xffff));
    ESP_ERROR_CHECK(esp_ieee802154_set_extended_address(eui));
    paired_mode = enable;
    ESP_ERROR_CHECK(esp_ieee802154_receive());
}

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

static void send_frame(void)
{
    sent_at = esp_timer_get_time();
    busy = true;
    if (esp_ieee802154_transmit(tx, true) != ESP_OK) {
        busy = false;
        result = 255;
    }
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
#ifdef NEOLAB_STANDALONE
    ++searches;
#endif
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
    send_frame();
}

static link_t * from_peer(const packet_t *p, size_t *body)
{
    const uint8_t *f = p->bytes;
    if (!paired_mode || p->size < 10 || f[1] & 0x33 || (f[0] & 0x88) ||
            f[3] != (uint8_t)pan || f[4] != (pan >> 8)) {
        return NULL;
    }
    size_t pos = 7;
    if ((f[1] & 12) == 12) {
        if (p->size < 14 || memcmp(f + 5, eui, 8)) {
            return NULL;
        }
        pos = 13;
    } else if ((f[1] & 12) != 8 || f[5] || f[6]) {
        return NULL;
    }
    if (!(f[0] & 64)) {
        pos += 2;
    }
    if ((f[1] & 0xc0) == 0xc0 && p->size > pos + 8) {
        *body = pos + 8;
        for (int i = 0; i < count; ++i) {
            if (!memcmp(f + pos, links[i].addr, 8)) {
                return &links[i];
            }
        }
    } else if ((f[1] & 0xc0) == 0x80 && p->size > pos + 2 &&
               f[pos] && f[pos] <= count && !f[pos + 1]) {
        *body = pos + 2;
        return &links[f[pos] - 1];
    }
    return NULL;
}

#ifdef NEOLAB_STANDALONE
// Leave room for Wi-Fi to receive phone requests between NEO exchanges.
// Once a NEO starts talking, keep listening through its burst of fragments.
static int64_t listen_until, boost_until, exclusive_until, native_until;
static bool reset_policy;
static unsigned neo_ms = 10, wifi_ms = 9;

void set_slots(unsigned neo, unsigned wifi)
{
    neo_ms = neo;
    wifi_ms = wifi;
}

void radio_test(bool exclusive)
{
    native_until = 0;
    reset_policy = true;
    boost_until = esp_timer_get_time() + 90000000;
    exclusive_until = exclusive ? boost_until : 0;
}

void native_test(void)
{
    native_until = esp_timer_get_time() + 90000000;
    boost_until = exclusive_until = 0;
    reset_policy = true;
}

void radio_report(char *buf, size_t size)
{
    int64_t now = esp_timer_get_time();
    snprintf(buf, size, "rx %u, drops %u, searches %u, associations %u, polls %u, fragments %u, "
             "sent %u, failed %u, last error %u, priority %u, %s",
             (unsigned)received, (unsigned)dropped, searches, associations, polls, fragments,
             sent, failed, last_error, (unsigned)esp_ieee802154_get_coex_config().txrx,
             now < native_until ? "native" : now < exclusive_until ? "continuous" :
             now < boost_until ? "boost" : "auto");
}

static void share_radio(int64_t now)
{
    static bool asleep;
    static int64_t next_switch;
    if (busy || result || uxQueueMessagesWaiting(packets)) return;
    if (reset_policy) {
        ESP_ERROR_CHECK(esp_ieee802154_sleep());
        asleep = true;
        next_switch = 0;
        reset_policy = false;
    }
    bool connected = phone_connected();
    bool pause;
    if (wifi_window() || network_mode() == NET_JOINING) pause = true;
    else if (network_mode() == NET_HOME) pause = false;
    else if (now < native_until || now < listen_until || now < exclusive_until) pause = false;
    else if (web_active()) pause = true;
    else if (now < next_switch) return;
    else pause = !asleep;
    if (pause == asleep) return;
    if (pause) {
        ESP_ERROR_CHECK(esp_ieee802154_sleep());
        next_switch = now + (connected ? wifi_ms : 29) * 1000;
    } else {
        esp_ieee802154_coex_config_t config = esp_ieee802154_get_coex_config();
        config.txrx = network_mode() == NET_HOME || now < native_until ? IEEE802154_LOW :
                      now < boost_until ? IEEE802154_HIGH :
                      connected ? IEEE802154_MIDDLE : IEEE802154_LOW;
        esp_ieee802154_set_coex_config(config);
        ESP_ERROR_CHECK(esp_ieee802154_receive());
        next_switch = now + (connected ? neo_ms : 27) * 1000;
    }
    asleep = pause;
}

static void sync_site(void)
{
    while (count < cfg.count) {
        memcpy(links[count].addr, cfg.peers[count], 8);
        count++;
    }
    strcpy(name, cfg.network);
}

bool sending_document(int id)
{
    for (int i = 0; i < count; ++i)
        if (links[i].document == id)
            return true;
    return false;
}

// Keep the current fragment until the radio ACK. Retries peek at the same
// queue entry and never advance the document stream a second time.
static bool queue_document(link_t *link)
{
    packet_t packet = {0};
    int n = next_fragment(link->download, link->transfer, packet.bytes);
    if (n <= 0)
        return false;
    file_progress(link - links, false, link->download->pos, link->download->total);
    packet.size = n;
    return xQueueSend(link->downlink, &packet, 0) == pdTRUE;
}

bool reply_document(int slot, int id, int ri, uint8_t transfer)
{
    document_t doc = document_info(&cfg.files[id - 1]);
    link_t *link = &links[slot];
    cancel_reply(link);
    download_t *d = calloc(1, sizeof(*d));
    if (!d)
        return false;
    FILE *file = open_document(id, doc.revision);
    if (!start_download(d, file, doc.length, doc.escaped, ri)) {
        if (file) fclose(file);
        free(d);
        return false;
    }
    link->download = d;
    link->document = id;
    link->transfer = transfer;
    if (!queue_document(link) ||
        esp_ieee802154_add_pending_addr(link->short_id, true) != ESP_OK) {
        cancel_reply(link);
        return false;
    }
    link->expires = esp_timer_get_time() + 15000000;
    diag_log(DIAG_DOWNLOAD, slot + 1, doc.length, d->total);
    return true;
}

void reply_data(int slot, uint8_t service, uint8_t transfer, const char *data, size_t len)
{
    if (!len || len > MAX_REPLY) return;
    link_t *link = &links[slot];
    cancel_reply(link);
    for (size_t at = 0; at < len; at += 94) {
        size_t size = len - at > 94 ? 94 : len - at;
        packet_t f = {.size = size + 8, .bytes = {0x18, service,
            (at ? 0 : 2) | (at + size == len), 0, transfer, at, at >> 8, 0}};
        uint8_t sum = 0;
        for (int i = 0; i < 8; ++i) sum += f.bytes[i];
        f.bytes[3] = sum;
        memcpy(f.bytes + 8, data + at, size);
        if (!xQueueSend(link->downlink, &f, 0)) {
            cancel_reply(link);
            return;
        }
    }
    if (esp_ieee802154_add_pending_addr(link->short_id, true) != ESP_OK) {
        cancel_reply(link);
        return;
    }
    link->expires = esp_timer_get_time() + 15000000;
}
#endif

static bool handle_packet(const packet_t *p)
{
    if (!paired_mode || (p->size == 8 && p->bytes[7] == 7)) {
        beacon(p);
        return true;
    }
    size_t pos;
    link_t *link = from_peer(p, &pos);
#ifdef NEOLAB_STANDALONE
    if (!link && p->size == 19 && p->bytes[0] == 0x23 && p->bytes[1] == 0xc8 &&
            p->bytes[3] == (uint8_t)pan && p->bytes[4] == pan >> 8 &&
            !p->bytes[5] && !p->bytes[6] && p->bytes[17] == 1 && enroll(p->bytes + 9)) {
        sync_site();
        link = from_peer(p, &pos);
    }
    if (link && (p->bytes[0] & 7) == 1 && p->bytes[1] == 0x88 && pos == 9) {
        ++fragments;
        receive_data(link - links, p->bytes + pos, p->size - pos);
        return true;
    }
    if (link && (p->bytes[0] & 7) == 3 && p->bytes[pos] == 4) ++polls;
#endif
    if (!link) {
        return false;
    }
    if (p->bytes[0] == 0x63 && p->bytes[1] == 0x88 && p->bytes[pos] == 4 &&
            link->expires && !busy && !result) {
        packet_t fragment;
        if (xQueuePeek(link->downlink, &fragment, 0)) {
            uint8_t prefix[] = {fragment.size + 11, 0x61, 0x88, ++dsn, pan & 255,
                                pan >> 8, link->short_id[0], 0, 0, 0};
            memcpy(tx, prefix, sizeof(prefix));
            memcpy(tx + sizeof(prefix), fragment.bytes, fragment.size);
            send_frame();
        }
    }
    if ((p->bytes[0] & 7) != 3 || (p->bytes[1] & 0xc0) != 0xc0) {
        return true;
    }
    uint8_t cmd = p->bytes[pos];
    if (cmd == 1 && p->size == pos + 2) {
        cancel_reply(link);
#ifdef NEOLAB_STANDALONE
        ++associations;
        diag_log(DIAG_ASSOCIATE, link - links + 1, p->rssi, 0);
        reset_client(link - links);
#endif
        ESP_ERROR_CHECK(esp_ieee802154_add_pending_addr(link->addr, false));
        link->pending_until = esp_timer_get_time() + 3000000;
    } else if (cmd == 4 && link->pending_until && !busy && !result) {
        // Compressed PAN, extended addresses, association response, assigned short address.
        uint8_t response[] = {27, 0x63, 0xcc, ++dsn, pan & 255, pan >> 8};
        memcpy(tx, response, sizeof(response));
        memcpy(tx + 6, link->addr, 8);
        memcpy(tx + 14, eui, 8);
        memcpy(tx + 22, "\x02\x01\x00\x00", 4);
        tx[23] = link->short_id[0];
        send_frame();
    } else if (cmd == 3) {
        link->pending_until = 0;
        esp_ieee802154_clear_pending_addr(link->addr, false);
    }
    return true;
}

void esp_ieee802154_receive_done(uint8_t *frame, esp_ieee802154_frame_info_t *info)
{
    BaseType_t wake = pdFALSE;
    received++;
    // The PHY length includes the two octets IDF replaces with RSSI and LQI.
    if (frame[0] >= 6 && frame[0] <= 127 && info->rssi >= threshold &&
            ((frame[1] & 7) == 3 || (paired_mode && (frame[1] & 7) == 1)) && !(frame[1] & 8)) {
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

#ifndef NEOLAB_STANDALONE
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

#else
#define emit(...) ((void)0)
#endif

static void tune(uint8_t ch)
{
    ESP_ERROR_CHECK(esp_ieee802154_sleep());
    ESP_ERROR_CHECK(esp_ieee802154_set_channel(ch));
    ESP_ERROR_CHECK(esp_ieee802154_receive());
    channel = ch;
    next_hop = esp_timer_get_time() + dwell * 1000LL;
}

#ifndef NEOLAB_STANDALONE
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
    emit((header_t){.type = STATUS, .id = id, .channel = channel, .rssi = threshold, .lqi = paired_mode ? 1 + count : !!deadline,
                    .length = sizeof(s), .us = esp_timer_get_time()}, &s);
}

// Wait for the complete record before changing the radio or accepting a reply.
static void ingest(uint8_t byte)
{
    static uint8_t buf[sizeof(header_t) + 102 + 4];
    static size_t used;
    buf[used++] = byte;
    header_t h;
    uint16_t ms;
    uint32_t crc;
    while (true) {
        if (used < sizeof(h)) {
            return;
        }
        memcpy(&h, buf, sizeof(h));
        size_t size = sizeof(h) + h.length;
        bool valid_size = h.type == REPLY ? (h.length >= 9 && h.length <= 102) : h.length == 2;
        if (!memcmp(buf, "N2", 2) && h.version == 1 && valid_size) {
            if (used < size + 4) {
                return;
            }
            memcpy(&crc, buf + size, 4);
            if (esp_crc32_le(0, buf, size) == crc) {
                break;
            }
        }
        memmove(buf, buf + 1, --used);
    }
    if (h.type == REPLY) {
        uint8_t slot = h.lqi ? h.lqi : 1;
        if (slot <= count && paired_mode && deadline && channel == h.channel && h.id == offer_id &&
                buf[sizeof(h)] == 0x18) {
            link_t *link = &links[slot - 1];
            packet_t fragment = {.size = h.length};
            memcpy(fragment.bytes, buf + sizeof(h), h.length);
            if (xQueueSend(link->downlink, &fragment, 0) == pdTRUE) {
                ESP_ERROR_CHECK(esp_ieee802154_add_pending_addr(link->short_id, true));
                link->expires = esp_timer_get_time() + 15000000;
            } else {
                dropped++;
                cancel_reply(link);
            }
        }
        used = 0;
        return;
    }
    memcpy(&ms, buf + sizeof(h), 2);
    used = 0;
    bool offer = h.type == OFFER || h.type == PEER;
    if ((!offer && h.type != CONFIGURE) ||
            h.channel < 11 || h.channel > 25 || h.rssi > 0 || h.rssi < -100 ||
            (offer ? (!ms || ms == 65535 || !h.us) : (ms && (ms < 10 || ms > 5000)))) {
        return;
    }
    if (h.type == PEER) {
        unsigned slot = h.lqi ? h.lqi : 1;
        if (deadline && h.id == offer_id && ms == pan && channel == h.channel &&
                slot <= MAX_PEERS && slot == count + 1 && h.us != UINT64_MAX) {
            for (int i = 0; i < count; ++i) {
                if (!memcmp(links[i].addr, &h.us, 8)) {
                    return;
                }
            }
            memcpy(links[count].addr, &h.us, 8);
            ++count;
            if (!paired_mode) {
                radio_mode(true);
            }
            status(h.id);
        }
        return;
    }
    if (offer && deadline && h.id == offer_id && ms == pan && channel == h.channel) {
        deadline = esp_timer_get_time() + 15000000;
        status(h.id);
        return;
    }
    if (paired_mode) {
        radio_mode(false);
    }
    threshold = h.rssi;
    dwell = offer ? 0 : ms;
    deadline = offer ? esp_timer_get_time() + 15000000 : 0;
    if (offer) {
        offer_id = h.id;
        pan = ms;
        memcpy(name, &h.us, 8);
    }
    tune(h.channel);
    xQueueReset(packets);
    status(h.id);
}

#endif

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    usb_serial_jtag_driver_config_t usb = {.rx_buffer_size = 4096, .tx_buffer_size = 4096};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb));
    packets = xQueueCreate(32, sizeof(packet_t));
    configASSERT(packets);
    for (int i = 0; i < MAX_PEERS; ++i) {
        links[i].short_id[0] = i + 1;
        links[i].downlink = xQueueCreate(32, sizeof(packet_t));
        configASSERT(links[i].downlink);
    }
#ifdef NEOLAB_STANDALONE
    site_init();
    diag_log(DIAG_BOOT, esp_reset_reason(), cfg.count, 0);
    ESP_ERROR_CHECK(esp_coex_wifi_i154_enable());
    portal_start();
#endif
    ESP_ERROR_CHECK(esp_ieee802154_enable());
    uint8_t mac[8];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_IEEE802154));
    for (size_t i = 0; i < 8; i++) {
        eui[i] = mac[7 - i];
    }
    // In IDF 5.5.5 this setter also disables both auto-ACK paths and enhanced ACKs.
    ESP_ERROR_CHECK(esp_ieee802154_set_promiscuous(true));
    ESP_ERROR_CHECK(esp_ieee802154_set_txpower(0));
    ESP_ERROR_CHECK(esp_ieee802154_set_rx_when_idle(true));
#ifdef NEOLAB_STANDALONE
    // Both radio stacks must be running before we enable time sharing.
    ESP_ERROR_CHECK(esp_coex_wifi_i154_enable());
    threshold = -96;
    pan = 0x6e32;
    deadline = INT64_MAX;
    sync_site();
    tune(20);
    radio_mode(true);
    bool confirmed = false;
#else
    tune(15);
    int64_t next_status = 0;
#endif
    for (;;) {
#ifdef NEOLAB_STANDALONE
        usb_poll();
        if (!confirmed && network_mode() != NET_JOINING && esp_timer_get_time() > 5000000) {
            confirm_update();
            confirmed = true;
        }
        site_lock();
        sync_site();
#else
        uint8_t input[64];
        int n = usb_serial_jtag_read_bytes(input, sizeof(input), pdMS_TO_TICKS(2));
        for (int i = 0; i < n; i++) {
            ingest(input[i]);
        }
#endif
        int64_t now = esp_timer_get_time();
#ifdef NEOLAB_STANDALONE
        expire_uploads(now);
        expire_stage(now);
#endif
        if (deadline && now >= deadline) {
            deadline = 0;
            if (paired_mode) {
                radio_mode(false);
            }
        }
        for (int i = 0; i < count; ++i) {
            link_t *link = &links[i];
            if (link->pending_until && (now >= link->pending_until ||
                    (result == 1 && tx[1] == 0x63 && !memcmp(tx + 6, link->addr, 8)))) {
                esp_ieee802154_clear_pending_addr(link->addr, false);
                link->pending_until = 0;
            }
            if (link->expires && now >= link->expires) {
#ifdef NEOLAB_STANDALONE
                diag_log(DIAG_TX_TIMEOUT, i + 1, uxQueueMessagesWaiting(link->downlink), link->retries);
#endif
                cancel_reply(link);
            }
        }
        if (result && !busy) {
#ifdef NEOLAB_STANDALONE
            if (result == 1) ++sent;
            else {
                ++failed;
                last_error = result;
            }
#endif
            if (tx[1] == 0x61 && tx[6] && tx[6] <= count) {
                link_t *link = &links[tx[6] - 1];
                if (result == 1) {
                    packet_t sent;
                    xQueueReceive(link->downlink, &sent, 0);
                    link->retries = 0;
#ifdef NEOLAB_STANDALONE
                    if (link->download && !queue_document(link)) {
                        if (link->download->pos < link->download->total) {
                            diag_log(DIAG_READ_FAILED, link - links + 1, link->download->pos, 0);
                            diagnostics(link - links, "document read", 503);
                        } else
                            diag_log(DIAG_DELIVERED, link - links + 1, link->download->total, 0);
                    }
#endif
                    if (!uxQueueMessagesWaiting(link->downlink)) {
                        cancel_reply(link);
                    } else {
                        link->expires = now + 15000000;
                    }
                } else if (++link->retries >= 4) {
#ifdef NEOLAB_STANDALONE
                    diag_log(DIAG_TX_FAILED, tx[6], link->retries, result);
#endif
                    cancel_reply(link);
                }
            }
            emit((header_t){.type = TX, .id = ++serial_id, .channel = channel,
                            .length = tx[0] - 2, .us = sent_at, .lqi = result}, tx + 1);
            result = 0;
        }
        if (dwell && now >= next_hop) {
            tune(channel == 25 ? 11 : channel + 1);
        }
#ifndef NEOLAB_STANDALONE
        if (now >= next_status) {
            status(0);
            next_status = now + 1000000;
        }
#endif
        packet_t p;
        for (int i = 0; i < 8 && xQueueReceive(packets, &p, 0) == pdTRUE; i++) {
            if (!handle_packet(&p)) {
                continue;
            }
#ifdef NEOLAB_STANDALONE
            listen_until = esp_timer_get_time() + 220000;
#endif
            emit((header_t){.type = RX, .id = ++serial_id, .channel = p.channel,
                            .length = p.size, .us = p.us, .rssi = p.rssi, .lqi = p.lqi}, p.bytes);
        }
#ifdef NEOLAB_STANDALONE
        share_radio(esp_timer_get_time());
        site_unlock();
#endif
    }
}
