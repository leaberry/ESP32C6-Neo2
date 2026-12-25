#include "diagnostics.h"
#include <stdio.h>
#include <string.h>

#ifdef ESP_PLATFORM
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
#define ENTER() portENTER_CRITICAL(&lock)
#define EXIT() portEXIT_CRITICAL(&lock)
#else
// Native tests supply a deterministic clock.
extern int64_t esp_timer_get_time(void);
#define ENTER() ((void)0)
#define EXIT() ((void)0)
#endif

// Store the fields of each line in RAM. Format after releasing the lock so
// downloading a report never holds up a writer for network or USB I/O.
static diag_history_t history;

void diag_log(diag_event_t event, int a, int b, int c)
{
    if ((unsigned)event >= DIAG_COUNT)
        return;
    ENTER();
    diag_entry_t *entry = &history.entries[history.total++ % DIAG_LINES];
    *entry = (diag_entry_t){esp_timer_get_time() / 1000, event, a, b, c};
    EXIT();
}

void diag_snapshot(diag_history_t *copy)
{
    ENTER();
    *copy = history;
    EXIT();
}

static const char *const requests[] = {
    "unknown", "/asdev", "/setua", "/receivefile", "/sendfile", "/act", "/auth",
    "/rpss", "login", "KeyWords upload", "MF lk", "MF scl", "MF pml", "MF gpll",
    "MF grtw", "MF gdp", "MF st", "MF ptd", "MF gsd", "MF ssd", "AR hs",
    "AR scl", "AR qt", "AR iq", "AR fq", "AR sr", "AR sq", "AR dq", NULL
};
static const char *const changes[] = {
    "unknown", "file", "file-part", "delete-file", "student", "device", "site",
    "practice", "delete-practice", "poll", "pair", "delete-inbox", "delete-batch",
    "wifi", "admin", NULL
};

static int lookup(const char *const names[], const char *input)
{
    for (int i = 1; input && names[i]; i++)
        if (!strcmp(input, names[i]))
            return i;
    return 0;
}

void diag_request(int slot, const char *operation, int status)
{
    diag_log(DIAG_REQUEST, slot + 1, lookup(requests, operation), status);
}

void diag_change(const char *operation, int failed)
{
    if (!failed && operation && (!strcmp(operation, "clock") || !strcmp(operation, "file-part")))
        return;
    diag_log(DIAG_CHANGE, lookup(changes, operation), failed, 0);
}

static const char *const formats[DIAG_COUNT] = {
    [DIAG_BOOT] = "boot reset=%d paired=%d",
    [DIAG_JOIN] = "Wi-Fi joining home network",
    [DIAG_HOME] = "Wi-Fi home address acquired",
    [DIAG_SETUP] = "Wi-Fi setup AP started fallback=%d",
    [DIAG_DISCONNECT] = "Wi-Fi station disconnected reason=%d",
    [DIAG_LOST_IP] = "Wi-Fi station lost address",
    [DIAG_AP_JOIN] = "setup AP client joined",
    [DIAG_AP_LEAVE] = "setup AP client left reason=%d",
    [DIAG_DASHBOARD] = "dashboard HTTP %d",
    [DIAG_UPDATE] = "firmware upload HTTP %d",
    [DIAG_UPDATE_INTERRUPTED] = "firmware upload interrupted remaining=%d read_result=%d",
    [DIAG_PAIR] = "NEO %d enrollment saved=%d",
    [DIAG_ASSOCIATE] = "NEO %d association RSSI=%d dBm",
    [DIAG_BAD_REQUEST] = "NEO %d invalid SDTP header or length service=%d",
    [DIAG_BAD_FRAME] = "NEO %d invalid fragment service=%d bytes=%d",
    [DIAG_GAP] = "NEO %d missing fragment expected=%d received=%d",
    [DIAG_RX_TIMEOUT] = "NEO %d receive timeout service=%d bytes=%d",
    [DIAG_TX_TIMEOUT] = "NEO %d reply timeout queued=%d retries=%d",
    [DIAG_TX_FAILED] = "NEO %d reply abandoned attempts=%d radio_result=%d",
    [DIAG_LOW_MEMORY] = "NEO %d request buffer allocation failed bytes=%d",
    [DIAG_UPLOAD] = "NEO %d inbox upload started body_bytes=%d",
    [DIAG_SAVED] = "NEO %d inbox upload complete characters=%d",
    [DIAG_DOWNLOAD] = "NEO %d shelf download started characters=%d wire_bytes=%d",
    [DIAG_DELIVERED] = "NEO %d shelf download acknowledged wire_bytes=%d",
    [DIAG_READ_FAILED] = "NEO %d shelf read failed offset=%d",
    [DIAG_STORAGE] = "NEO %d record write failed",
};

size_t diag_format(const diag_history_t *copy, char *out, size_t capacity)
{
    uint64_t first = copy->total > DIAG_LINES ? copy->total - DIAG_LINES : 0;
    int n = snprintf(out, capacity, "Events since boot (seconds.milliseconds), retained=%u overwritten=%llu\n",
                     (unsigned)(copy->total - first), (unsigned long long)first);
    if (n < 0 || (size_t)n >= capacity)
        return 0;
    size_t used = n;
    for (uint64_t i = first; i < copy->total; ++i) {
        const diag_entry_t *e = &copy->entries[i % DIAG_LINES];
        char line[DIAG_LINE_SIZE];
        if (e->event == DIAG_REQUEST) {
            const char *label = (unsigned)e->b < sizeof(requests)/sizeof(*requests)-1 ? requests[e->b] : requests[0];
            n = snprintf(line, sizeof(line), "NEO %d %s SDTP %d", e->a, label, e->c);
        } else if (e->event == DIAG_CHANGE) {
            const char *label = (unsigned)e->a < sizeof(changes)/sizeof(*changes)-1 ? changes[e->a] : changes[0];
            n = snprintf(line, sizeof(line), "settings %s %s", label, e->b ? "failed" : "saved");
        } else {
            if ((unsigned)e->event >= DIAG_COUNT || !formats[e->event])
                return 0;
            n = snprintf(line, sizeof(line), formats[e->event], e->a, e->b, e->c);
        }
        if (n < 0 || (size_t)n >= sizeof(line))
            return 0;
        n = snprintf(out + used, capacity - used, "%lld.%03d  %s\n",
                     (long long)(e->ms / 1000), (int)(e->ms % 1000), line);
        if (n < 0 || (size_t)n >= capacity - used)
            return 0;
        used += n;
    }
    return used;
}
