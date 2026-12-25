#pragma once

#include <stdint.h>
#include <stddef.h>

// Log only fixed events and numbers. Never retain caller-provided strings.
typedef enum {
    DIAG_BOOT, DIAG_JOIN, DIAG_HOME, DIAG_SETUP, DIAG_DISCONNECT, DIAG_LOST_IP,
    DIAG_AP_JOIN, DIAG_AP_LEAVE, DIAG_DASHBOARD, DIAG_CHANGE, DIAG_UPDATE,
    DIAG_PAIR, DIAG_ASSOCIATE, DIAG_REQUEST, DIAG_BAD_REQUEST, DIAG_BAD_FRAME,
    DIAG_GAP, DIAG_RX_TIMEOUT, DIAG_TX_TIMEOUT, DIAG_TX_FAILED, DIAG_LOW_MEMORY,
    DIAG_UPLOAD, DIAG_SAVED, DIAG_DOWNLOAD, DIAG_DELIVERED, DIAG_READ_FAILED,
    DIAG_STORAGE, DIAG_UPDATE_INTERRUPTED, DIAG_COUNT
} diag_event_t;

#define DIAG_LINES 128
#define DIAG_LINE_SIZE 112

typedef struct {
    int64_t ms;
    diag_event_t event;
    int a, b, c;
} diag_entry_t;

typedef struct {
    uint64_t total;
    diag_entry_t entries[DIAG_LINES];
} diag_history_t;

void diag_log(diag_event_t event, int a, int b, int c);
void diag_request(int slot, const char *operation, int status);
void diag_change(const char *operation, int failed);
void diag_snapshot(diag_history_t *copy);
size_t diag_format(const diag_history_t *copy, char *out, size_t capacity);
