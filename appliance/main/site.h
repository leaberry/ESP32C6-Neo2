#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include "cJSON.h"
#include "document.h"
#include "diagnostics.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define MAX_STUDENTS 16
#define MAX_FILES 8
#define INLINE_TEXT 1200
#define MAX_REPLY 3008

typedef struct {
    char login[17];
    uint8_t salt[16], digest[32], level, enabled;
    uint16_t goal;
} student_t;

typedef struct {
    // Maintain the v1 NVS layout. Long documents use a tagged reference.
    char title[17], text[INLINE_TEXT + 1];
    uint8_t published;
} file_t;

typedef struct {
    uint32_t revision, length, escaped;
    char preview[181];
} document_t;

document_t document_info(const file_t *file);
FILE *open_document(int id, uint32_t revision);
bool storage_room(size_t bytes);
bool finish_inbox(FILE *f, const char *path, int slot);
bool reply_document(int slot, int id, int ri, uint8_t transfer);
bool sending_document(int id);
void expire_uploads(int64_t now);
void expire_stage(int64_t now);
void file_progress(int slot, bool upload, unsigned pos, unsigned total);

typedef struct {
    uint32_t version;
    char site[33], network[9], password[33], prompt[61];
    int poll, count;
    uint8_t peers[16][8];
    student_t students[MAX_STUDENTS];
    file_t files[MAX_FILES];
} settings_t;

extern settings_t cfg;
extern SemaphoreHandle_t site_mutex;
extern uint32_t last_record;
extern int64_t enroll_until;
extern uint8_t votes[16];
extern long long last_seen[16];

void site_init(void);
FILE *open_row(unsigned id);
void portal_start(void);
bool wifi_window(void);
bool web_active(void);
bool phone_connected(void);
void radio_report(char *buf, size_t size);
void storage_report(char *buf, size_t size);
void radio_test(bool exclusive);
void native_test(void);
void set_slots(unsigned neo, unsigned wifi);
void usb_poll(void);
bool save_config(void);
bool enroll(const uint8_t *address);
bool record(cJSON *row, int slot, const char *type, int student);
bool check_storage(void);
bool verify_student(int idx, const char *pin);
void site_lock(void);
void site_unlock(void);
cJSON *state(void);
const char *change(cJSON *cmd);
void reset_client(int slot);
const char *preview_lesson(int level);
void receive_data(int slot, const uint8_t *data, size_t n);
void reply_data(int slot, uint8_t service, uint8_t transfer, const char *response, size_t length);
void diagnostics(int slot, const char *route, int status);
