#include "site.h"
#include "reading.h"
#include "esp_timer.h"
#include "esp_littlefs.h"
#include "esp_partition.h"
#include "esp_random.h"
#include "bootloader_random.h"
#include "nvs_flash.h"
#include "mbedtls/sha256.h"
#include <ctype.h>
#include <errno.h>
#include <dirent.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <sys/time.h>

settings_t cfg;
SemaphoreHandle_t site_mutex;
uint32_t last_record;
static uint32_t live_records;
// Leave eight erase blocks for pending writes, directory splits and deletion.
#define RECORD_RESERVE (32 * 1024)
static size_t volume_bytes, used_bytes;
static bool usage_valid;

// Counting allocated LittleFS blocks walks the tree. Only writes invalidate it.
static bool measure_records(void)
{
    if (!usage_valid)
        usage_valid = esp_littlefs_info("records", &volume_bytes, &used_bytes) == ESP_OK &&
                      volume_bytes > RECORD_RESERVE && used_bytes <= volume_bytes;
    return usage_valid;
}

void storage_report(char *buf, size_t size)
{
    bool valid = measure_records();
    snprintf(buf, size, "Paired NEOs=%u\nLittleFS measured=%d used=%u volume=%u reserve=%u bytes",
             (unsigned)cfg.count, valid, (unsigned)used_bytes, (unsigned)volume_bytes, RECORD_RESERVE);
}

// The tag can't occur in a v1 printable document. A new generation becomes
// visible only after its bytes are closed and its NVS reference is committed.
_Static_assert(sizeof(document_t) < INLINE_TEXT, "Document reference too large");

document_t document_info(const file_t *file)
{
    document_t info = {0};
    if (file->text[0] == 1)
        memcpy(&info, file->text + 1, sizeof(info));
    return info;
}

static void document_path(char path[32], int id, uint32_t revision)
{
    snprintf(path, 32, "/data/book%d-%08lx", id, (unsigned long)revision);
}

FILE *open_document(int id, uint32_t revision)
{
    if (id < 1 || id > MAX_FILES || !revision ||
        document_info(&cfg.files[id - 1]).revision != revision)
        return NULL;
    char path[32];
    document_path(path, id, revision);
    return fopen(path, "r");
}

static void discard_version(int id, uint32_t revision)
{
    char path[32];
    document_path(path, id, revision);
    usage_valid = false;
    remove(path);
}

// Only receiver-owned staging files and superseded generations are disposable.
static void recover_documents(void)
{
    DIR *dir = opendir("/data");
    if (!dir)
        return;
    struct dirent *entry;
    while ((entry = readdir(dir))) {
        int id, consumed = 0;
        unsigned long rev;
        const char *name = entry->d_name;
        if (sscanf(name, "book%d-%8lx%n", &id, &rev, &consumed) == 2 && !name[consumed] &&
            id >= 1 && id <= MAX_FILES && document_info(&cfg.files[id - 1]).revision != rev)
            discard_version(id, rev);
        if (sscanf(name, "upload%d%n", &id, &consumed) == 1 && !name[consumed] &&
            id >= 0 && id < 16) {
            char path[32];
            snprintf(path, sizeof(path), "/data/upload%d", id);
            remove(path);
        }
    }
    closedir(dir);
}

bool storage_room(size_t bytes)
{
    bool ok = measure_records() && used_bytes + bytes < volume_bytes - RECORD_RESERVE;
    usage_valid = false;
    return ok;
}

// Missing-file lookups walk the flash volume. Track the rN names we saw
// at boot so history can open deletion markers directly.
static uint8_t present[4096];

static void mark_present(uint32_t id, bool value)
{
    if (id / 8 >= sizeof(present))
        return;
    uint8_t mask = 1U << (id % 8);
    if (value)
        present[id / 8] |= mask;
    else
        present[id / 8] &= ~mask;
}

FILE *open_row(unsigned id)
{
    char path[32];
    site_lock();
    bool indexed = id / 8 < sizeof(present);
    bool live = !indexed || (present[id / 8] & (1U << (id % 8)));
    site_unlock();
    snprintf(path, sizeof(path), "/data/%c%u", live ? 'r' : 'd', id);
    FILE *f = fopen(path, "r");
    if (!indexed && !f && errno == ENOENT) {
        snprintf(path, sizeof(path), "/data/d%u", id);
        f = fopen(path, "r");
    }
    return f;
}
int64_t enroll_until;
uint8_t votes[16];
long long last_seen[16];
static nvs_handle_t store;
static char trace[80], aliases[16][25];
static uint32_t boot_id;

// Keep the original site blob as a baseline for installed boards. Each edit
// replaces one small NVS key, so a PIN change never rewrites shelf text.
static bool put(const char *key, const void *value, size_t bytes)
{
    return nvs_set_blob(store, key, value, bytes) == ESP_OK && nvs_commit(store) == ESP_OK;
}

static void overlay(const char *key, void *value, size_t bytes)
{
    size_t n = bytes;
    esp_err_t status = nvs_get_blob(store, key, value, &n);
    if (status == ESP_ERR_NVS_NOT_FOUND)
        return;
    ESP_ERROR_CHECK(status);
    if (n != bytes)
        abort();
}

typedef struct { int count; uint8_t peers[16][8]; } roster_t;
typedef struct { int poll; char prompt[61]; } poll_t;
typedef struct { char site[33], network[9]; } names_t;

static void read_edits(void)
{
    roster_t roster = {.count = cfg.count};
    memcpy(roster.peers, cfg.peers, sizeof(cfg.peers));
    overlay("peers", &roster, sizeof(roster));
    if (roster.count < 0 || roster.count > 16)
        abort();
    cfg.count = roster.count;
    memcpy(cfg.peers, roster.peers, sizeof(cfg.peers));
    names_t names;
    memcpy(names.site, cfg.site, sizeof(cfg.site));
    memcpy(names.network, cfg.network, sizeof(cfg.network));
    overlay("names", &names, sizeof(names));
    memcpy(cfg.site, names.site, sizeof(cfg.site));
    memcpy(cfg.network, names.network, sizeof(cfg.network));
    poll_t poll = {.poll = cfg.poll};
    memcpy(poll.prompt, cfg.prompt, sizeof(cfg.prompt));
    overlay("poll", &poll, sizeof(poll));
    cfg.poll = poll.poll;
    memcpy(cfg.prompt, poll.prompt, sizeof(cfg.prompt));
    for (int i = 0; i < 16; ++i) {
        char key[12];
        snprintf(key, sizeof(key), "alias%d", i);
        overlay(key, aliases[i], sizeof(aliases[i]));
        snprintf(key, sizeof(key), "s%d", i);
        overlay(key, &cfg.students[i], sizeof(student_t));
        cfg.students[i].goal = 90;
        if (i < MAX_FILES) {
            snprintf(key, sizeof(key), "f%d", i);
            overlay(key, &cfg.files[i], sizeof(file_t));
        }
    }
}

static bool save_edit(const settings_t *before)
{
    char key[12];
    if (strcmp(cfg.site, before->site) || strcmp(cfg.network, before->network)) {
        names_t names = {0};
        strcpy(names.site, cfg.site);
        strcpy(names.network, cfg.network);
        return put("names", &names, sizeof(names));
    }
    if (cfg.poll != before->poll) {
        poll_t poll = {.poll = cfg.poll};
        strcpy(poll.prompt, cfg.prompt);
        return put("poll", &poll, sizeof(poll));
    }
    for (int i = 0; i < MAX_STUDENTS; ++i)
        if (memcmp(&cfg.students[i], &before->students[i], sizeof(student_t))) {
            snprintf(key, sizeof(key), "s%d", i);
            return put(key, &cfg.students[i], sizeof(student_t));
        }
    return true;
}

void site_lock(void) { xSemaphoreTake(site_mutex, portMAX_DELAY); }
void site_unlock(void) { xSemaphoreGive(site_mutex); }

bool save_config(void)
{
    return nvs_set_blob(store, "site", &cfg, sizeof(cfg)) == ESP_OK && nvs_commit(store) == ESP_OK;
}

static void pin_digest(const student_t *s, const char *pin, uint8_t *out)
{
    uint8_t b[24] = {0};
    memcpy(b, s->salt, 16);
    memcpy(b + 16, pin, strlen(pin));
    ESP_ERROR_CHECK(mbedtls_sha256(b, sizeof(b), out, 0));
}

bool verify_student(int idx, const char *pin)
{
    uint8_t digest[32];
    if (idx < 0 || idx >= MAX_STUDENTS || !cfg.students[idx].enabled || strlen(pin) > 8)
        return false;
    pin_digest(&cfg.students[idx], pin, digest);
    return !memcmp(digest, cfg.students[idx].digest, 32);
}

static void set_pin(student_t *s, const char *pin)
{
    esp_fill_random(s->salt, sizeof(s->salt));
    pin_digest(s, pin, s->digest);
}

bool enroll(const uint8_t *address)
{
    if (esp_timer_get_time() >= enroll_until || cfg.count >= 16)
        return false;
    for (int i = 0; i < cfg.count; ++i)
        if (!memcmp(cfg.peers[i], address, 8))
            return false;
    memcpy(cfg.peers[cfg.count++], address, 8);
    enroll_until = 0;
    roster_t roster = {.count = cfg.count};
    memcpy(roster.peers, cfg.peers, sizeof(cfg.peers));
    bool saved = put("peers", &roster, sizeof(roster));
    diag_log(DIAG_PAIR, cfg.count, saved, 0);
    if (saved)
        return true;
    cfg.count--;
    return false;
}

static void defaults(void)
{
    cfg.version = 1;
    strcpy(cfg.site, "Home classroom");
    strcpy(cfg.network, "NeoLab");
    cfg.poll = 42;
    strcpy(cfg.prompt, "A Blue, B Green");
    for (int i = 0; i < 3; i++) {
        student_t *s = &cfg.students[i];
        snprintf(s->login, sizeof(s->login), "test%d", i + 1);
        set_pin(s, "1234");
        s->level = 1;
        s->goal = 90;
        s->enabled = 1;
    }
    cfg.files[0] = (file_t){
        "Journal", "Journal\r\rWhat is one thing you noticed today that most people missed?\r", 1};
    cfg.files[1] = (file_t){
        "Story", "Story\r\rA small red door appeared in the garden overnight. What was behind it?\r", 1};
}

void site_init(void)
{
    site_mutex = xSemaphoreCreateMutex();
    configASSERT(site_mutex);
    ESP_ERROR_CHECK(nvs_flash_init_partition("settings"));
    ESP_ERROR_CHECK(nvs_open_from_partition("settings", "neolab", NVS_READWRITE, &store));
    size_t n = sizeof(cfg);
    esp_err_t status = nvs_get_blob(store, "site", &cfg, &n);
    if (status == ESP_ERR_NVS_NOT_FOUND) {
        bootloader_random_enable();
        defaults();
        for (int i = 0; i < 20; i++)
            cfg.password[i] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[esp_random() % 32];
        bootloader_random_disable();
        if (!save_config())
            abort();
    } else {
        ESP_ERROR_CHECK(status);
        if (n != sizeof(cfg) || cfg.version != 1 || cfg.count < 0 || cfg.count > 16)
            abort();
    }
    read_edits();
    reading_init();
    boot_id = esp_random();
    const esp_partition_t *p = esp_partition_find_first(
        ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_LITTLEFS, "records");
    if (!p)
        abort();
    esp_vfs_littlefs_conf_t fs = {.base_path = "/data", .partition_label = "records"};
    if (esp_vfs_littlefs_register(&fs) != ESP_OK) {
        // A failed mount must never erase an existing site.
        static uint8_t block[1024];
        for (size_t at = 0; at < p->size; at += sizeof(block)) {
            ESP_ERROR_CHECK(esp_partition_read(p, at, block, sizeof(block)));
            for (int i = 0; i < sizeof(block); i++)
                if (block[i] != 255)
                    abort();
        }
        fs.format_if_mount_failed = true;
        ESP_ERROR_CHECK(esp_vfs_littlefs_register(&fs));
    }
    recover_documents();
    if (!measure_records() || volume_bytes != p->size)
        abort();
    DIR *d = opendir("/data");
    if (!d)
        abort();
    struct dirent *e;
    while ((e = readdir(d))) {
        unsigned id;
        if (sscanf(e->d_name, "r%u", &id) == 1) {
            live_records++;
            mark_present(id, true);
        } else if (sscanf(e->d_name, "d%u", &id) != 1)
            continue;
        if (id > last_record)
            last_record = id;
    }
    closedir(d);
    for (int i = 0; i < 16; i++) {
        char k[12];
        uint32_t v = 0;
        snprintf(k, sizeof(k), "v%d", i);
        if (nvs_get_u32(store, k, &v) == ESP_OK && v / 256 == cfg.poll)
            votes[i] = v % 256;
    }
}

static bool save_row(const char *path, const char *json)
{
    size_t n = strlen(json);
    if (!measure_records() || used_bytes + n >= volume_bytes - RECORD_RESERVE)
        return false;
    usage_valid = false;
    FILE *f = fopen("/data/pending", "w");
    if (!f)
        return false;
    bool written = fwrite(json, 1, n, f) == n;
    return fclose(f) == 0 && written && rename("/data/pending", path) == 0;
}

// Exercise the same write path as an inbox upload without using a record ID.
bool check_storage(void)
{
    const char path[] = "/data/probe";
    char sample[768], result[sizeof(sample)];
    memset(sample, 'x', sizeof(sample)-1);
    sample[sizeof(sample)-1] = 0;
    if (!save_row(path, sample))
        return false;
    FILE *f = fopen(path, "r");
    bool ok = f && fread(result, 1, sizeof(result), f) == sizeof(sample)-1 &&
              !memcmp(result, sample, sizeof(sample)-1);
    if (f)
        fclose(f);
    return remove(path) == 0 && ok;
}

static bool store_record(cJSON *row, int slot, const char *type, int student,
                         FILE *stream, const char *pending)
{
    if (!row) {
        if (stream) fclose(stream);
        return false;
    }
    uint32_t id = last_record + 1;
    time_t now = time(NULL);
    cJSON_AddNumberToObject(row, "id", id);
    cJSON_AddNumberToObject(row, "slot", slot + 1);
    cJSON_AddNumberToObject(row, "time", now > 1700000000 ? now : 0);
    if (!strcmp(type, "inbox")) {
        if (slot >= 0 && aliases[slot][0])
            cJSON_AddStringToObject(row, "device", aliases[slot]);
        if (now <= 1700000000) {
            cJSON_AddNumberToObject(row, "boot", boot_id);
            cJSON_AddNumberToObject(row, "seconds", esp_timer_get_time() / 1000000);
        }
    }
    cJSON_AddStringToObject(row, "type", type);
    if (student > 0) {
        cJSON_AddNumberToObject(row, "student", student);
        cJSON_AddStringToObject(row, "login", cfg.students[student - 1].login);
    }
    char *json = cJSON_PrintUnformatted(row);
    cJSON_Delete(row);
    if (!json) {
        if (stream) fclose(stream);
        return false;
    }
    char path[28];
    snprintf(path, sizeof(path), "/data/r%lu", (unsigned long)id);
    bool ok;
    if (stream) {
        // The upload already wrote the JSON text field. Append metadata
        // under the site lock so concurrent uploads get distinct record IDs.
        usage_valid = false;
        ok = strstr(json, "\"type\":\"inbox\"") && strstr(json, "\"slot\":") &&
             strstr(json, "\"id\":") && fprintf(stream, "\",%s", json + 1) > 0 && !ferror(stream);
        ok = fclose(stream) == 0 && ok && rename(pending, path) == 0;
    } else
        ok = save_row(path, json);
    if (!ok)
        diag_log(DIAG_STORAGE, slot + 1, 0, 0);
    free(json);
    if (ok) {
        last_record = id;
        mark_present(id, true);
        live_records++;
        if (!strcmp(type, "vote")) {
            char key[12];
            snprintf(key, sizeof(key), "v%d", slot);
            if (nvs_set_u32(store, key, cfg.poll * 256 + votes[slot]) != ESP_OK ||
                nvs_commit(store) != ESP_OK)
                return false;
        }
    }
    return ok;
}

bool record(cJSON *row, int slot, const char *type, int student)
{
    return store_record(row, slot, type, student, NULL, NULL);
}

bool finish_inbox(FILE *stream, const char *path, int slot)
{
    return store_record(cJSON_CreateObject(), slot, "inbox", 0, stream, path);
}

void diagnostics(int slot, const char *route, int status)
{
    snprintf(trace, sizeof(trace), "NEO %d %.36s %d", slot + 1, route, status);
    last_seen[slot] = esp_timer_get_time() / 1000000;
}

void file_progress(int slot, bool upload, unsigned pos, unsigned total)
{
    snprintf(trace, sizeof(trace), "NEO %d %s %u%%", slot + 1,
             upload ? "sending to inbox" : "opening file", pos * 100 / total);
    last_seen[slot] = esp_timer_get_time() / 1000000;
}

cJSON *state(void)
{
    cJSON *out = cJSON_CreateObject();
    if (!out)
        return NULL;
    cJSON_AddStringToObject(out, "site", cfg.site);
    cJSON_AddNumberToObject(out, "boot", boot_id);
    cJSON_AddBoolToObject(out, "clock_set", time(NULL) > 1700000000);
    cJSON_AddStringToObject(out, "network", cfg.network);
    cJSON_AddStringToObject(out, "prompt", cfg.prompt);
    cJSON_AddNumberToObject(out, "poll", cfg.poll);
    cJSON_AddNumberToObject(out, "last", last_record);
    cJSON_AddNumberToObject(out, "removed", last_record - live_records);
    cJSON_AddNumberToObject(out, "heap", esp_get_free_heap_size());
    cJSON_AddStringToObject(out, "status", trace);
    bool measured = measure_records();
    cJSON_AddStringToObject(out, "filesystem", "LittleFS");
    cJSON_AddNumberToObject(out, "reserve", RECORD_RESERVE);
    cJSON_AddNumberToObject(out, "used", measured ? used_bytes : 0);
    cJSON_AddNumberToObject(out, "capacity", measured ? volume_bytes - RECORD_RESERVE : 0);
    int64_t t = esp_timer_get_time();
    cJSON_AddNumberToObject(out, "pairing", enroll_until > t ? (enroll_until - t) / 1000000 : 0);
    cJSON *peers = cJSON_AddArrayToObject(out, "devices");
    for (int i = 0; i < cfg.count; i++) {
        cJSON *p = cJSON_CreateObject();
        cJSON_AddNumberToObject(p, "slot", i + 1);
        cJSON_AddStringToObject(p, "name", aliases[i]);
        cJSON_AddNumberToObject(p, "age", last_seen[i] ? t / 1000000 - last_seen[i] : -1);
        cJSON_AddNumberToObject(p, "vote", votes[i]);
        cJSON_AddItemToArray(peers, p);
    }
    cJSON *students = cJSON_AddArrayToObject(out, "students");
    for (int i = 0; i < MAX_STUDENTS; i++) {
        student_t *s = &cfg.students[i];
        if (!s->login[0])
            continue;
        cJSON *p = cJSON_CreateObject();
        cJSON_AddNumberToObject(p, "id", i + 1);
        cJSON_AddStringToObject(p, "login", s->login);
        cJSON_AddNumberToObject(p, "level", s->level);
        cJSON_AddNumberToObject(p, "goal", s->goal);
        cJSON_AddBoolToObject(p, "enabled", s->enabled);
        cJSON_AddItemToArray(students, p);
    }
    cJSON *files = cJSON_AddArrayToObject(out, "files");
    for (int i = 0; i < MAX_FILES; i++) {
        file_t *f = &cfg.files[i];
        if (!f->title[0])
            continue;
        cJSON *p = cJSON_CreateObject();
        cJSON_AddNumberToObject(p, "id", i + 1);
        cJSON_AddStringToObject(p, "title", f->title);
        document_t info = document_info(f);
        if (info.revision) {
            cJSON_AddNumberToObject(p, "revision", info.revision);
            cJSON_AddNumberToObject(p, "length", info.length);
            cJSON_AddStringToObject(p, "preview", info.preview);
        } else
            cJSON_AddStringToObject(p, "text", f->text);
        cJSON_AddBoolToObject(p, "published", f->published);
        cJSON_AddItemToArray(files, p);
    }
    reading_state(out);
    return out;
}

static const char *str(cJSON *o, const char *k)
{
    const char *s = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(o, k));
    return s ? s : "";
}

static int number(cJSON *o, const char *k)
{
    cJSON *v = cJSON_GetObjectItemCaseSensitive(o, k);
    return cJSON_IsNumber(v) ? v->valueint : 0;
}

static bool plain(const char *s, size_t max, bool lines)
{
    if (!s[0] || strlen(s) > max)
        return false;
    for (; *s; s++) {
        if (lines && (*s == '\n' || *s == '\r'))
            continue;
        if (*s < 32 || *s > 126 || (!lines && strchr("{}\\", *s)))
            return false;
    }
    return true;
}


// Dashboard and USB both submit ordered pieces. Keep the file open between
// requests so LittleFS doesn't copy the last block on every append.
static struct {
    FILE *out;
    int id, token, total;
    document_t info;
    int64_t deadline;
} stage;

static void clear_stage(void)
{
    if (stage.out) {
        fclose(stage.out);
        discard_version(stage.id, stage.info.revision);
    }
    memset(&stage, 0, sizeof(stage));
}

void expire_stage(int64_t now)
{
    if (stage.out && now >= stage.deadline)
        clear_stage();
}

static const char *file_part(cJSON *cmd)
{
    int id = number(cmd, "id"), token = number(cmd, "token");
    int offset = number(cmd, "offset"), total = number(cmd, "total");
    const char *part = str(cmd, "text");
    size_t len = strlen(part);
    if (id < 1 || id > MAX_FILES || token <= 0 || offset < 0 ||
        total <= INLINE_TEXT || total > MAX_TEXT || offset + len > total ||
        !plain(part, 1800, true))
        return "Check the document length and use printable ASCII text.";
    if (!offset) {
        if (stage.out && stage.token != token)
            return "Another file is saving. Wait 30 seconds and try again.";
        clear_stage();
        if (!storage_room(total + 8192))
            return "Not enough room to save a new copy.";
        stage.id = id;
        stage.token = token;
        stage.total = total;
        uint32_t old = document_info(&cfg.files[id - 1]).revision;
        do {
            stage.info.revision = esp_random() & INT32_MAX;
        } while (!stage.info.revision || stage.info.revision == old);
        char path[32];
        document_path(path, id, stage.info.revision);
        stage.out = fopen(path, "w");
        if (!stage.out)
            return "Could not start saving.";
    }
    if (!stage.out || stage.id != id || stage.token != token || stage.total != total ||
        stage.info.length != offset)
        return "Transfer interrupted. Save the document again.";
    stage.deadline = esp_timer_get_time() + 30000000;
    for (; *part; part++) {
        char ch = *part == '\n' ? '\r' : *part;
        if (stage.info.length < sizeof(stage.info.preview) - 1)
            stage.info.preview[stage.info.length] = ch;
        stage.info.length++;
        stage.info.escaped += strchr("{}\\", ch) ? 2 : 1;
        if (fputc(ch, stage.out) == EOF) {
            clear_stage();
            return "Storage full. The original is unchanged.";
        }
    }
    usage_valid = false;
    return NULL;
}

static const char *edit_file(cJSON *cmd, bool deleting)
{
    int id = number(cmd, "id");
    if (id < 1 || id > MAX_FILES)
        return "Unknown file";
    file_t *f = &cfg.files[id - 1];
    document_t old = document_info(f);
    bool enabled = cJSON_IsTrue(cJSON_GetObjectItem(cmd, "enabled"));
    const char *title = str(cmd, "title"), *text = str(cmd, "text");
    int token = number(cmd, "token");
    bool staged = !deleting && token > 0;
    bool reuse = !deleting && !staged && old.revision &&
                 cJSON_IsTrue(cJSON_GetObjectItem(cmd, "reuse"));
    const char *err = NULL;
    file_t next = {0};
    if (sending_document(id))
        err = "A NEO is opening this file. Try again after the transfer.";
    else if (number(cmd, "revision") != old.revision ||
             (f->title[0] && cJSON_IsTrue(cJSON_GetObjectItem(cmd, "create"))))
        err = "File changed. Refresh before editing.";
    else if (deleting) {
        if (!f->title[0] || strcmp(f->title, title) || f->published != enabled ||
            (!old.revision && strcmp(f->text, text)))
            err = "File changed. Refresh before deleting.";
    } else if (!plain(title, 16, false) || (!staged && !reuse && !plain(text, INLINE_TEXT, true))) {
        err = "Check the title and use printable ASCII characters.";
    } else {
        for (int i = 0; i < MAX_FILES; i++)
            if (i != id - 1 && !strcasecmp(cfg.files[i].title, title))
                err = "Title in use";
        strcpy(next.title, title);
        next.published = enabled;
        if (reuse) {
            memcpy(next.text, f->text, sizeof(next.text));
        } else if (staged) {
            if (!stage.out || token != stage.token || id != stage.id ||
                stage.info.length != stage.total)
                return "Incomplete file. Save the document again.";
            next.text[0] = 1;
            memcpy(next.text + 1, &stage.info, sizeof(stage.info));
        } else {
            strcpy(next.text, text);
            for (char *p = next.text; *p; p++)
                if (*p == '\n')
                    *p = '\r';
        }
    }
    if (err) {
        if (staged && token == stage.token)
            clear_stage();
        return err;
    }
    if (staged) {
        bool ok = !ferror(stage.out);
        int closed = fclose(stage.out);
        stage.out = NULL;
        usage_valid = false;
        if (!ok || closed) {
            discard_version(id, stage.info.revision);
            return "Could not finish saving the document.";
        }
    }
    char key[12];
    snprintf(key, sizeof(key), "f%d", id - 1);
    if (memcmp(f, &next, sizeof(next)) && !put(key, &next, sizeof(next))) {
        if (staged)
            discard_version(id, stage.info.revision);
        return "Could not save the document settings.";
    }
    *f = next;
    if (old.revision && !reuse)
        discard_version(id, old.revision);
    return NULL;
}

static const char *update(cJSON *cmd)
{
    const char *op = str(cmd, "op");
    int id = number(cmd, "id");
    bool active = cJSON_IsTrue(cJSON_GetObjectItem(cmd, "enabled"));
    if (!strcmp(op, "site")) {
        const char *site = str(cmd, "site"), *name = str(cmd, "network");
        if (!plain(site, 32, false) || !plain(name, 8, false))
            return "Check site and network names";
        for (const char *p = name; *p; p++)
            if (!isalnum((unsigned char)*p))
                return "Use letters and numbers";
        strcpy(cfg.site, site);
        strcpy(cfg.network, name);
    } else if (!strcmp(op, "student")) {
        if (id < 1 || id > MAX_STUDENTS)
            return "Unknown student";
        student_t *s = &cfg.students[id - 1];
        if (s->login[0] && cJSON_IsTrue(cJSON_GetObjectItem(cmd, "create")))
            return "Slot taken. Refresh before adding a student.";
        const char *login = str(cmd, "login"), *pin = str(cmd, "pin");
        int level = number(cmd, "level");
        if (!plain(login, 16, false) ||
            strspn(login, "abcdefghijklmnopqrstuvwxyz0123456789") != strlen(login))
            return "Use a lowercase alias with letters and digits";
        if (level < 1 || level > 8)
            return "Choose one of the eight MathFacts assignments";
        if (!s->login[0] || *pin) {
            if (strlen(pin) < 4 || strlen(pin) > 8 || strspn(pin, "0123456789") != strlen(pin))
                return "Use a disposable PIN of 4 to 8 digits";
            if (!s->login[0] || !verify_student(id - 1, pin))
                set_pin(s, pin);
        }
        for (int i = 0; i < MAX_STUDENTS; i++)
            if (i != id - 1 && !strcmp(cfg.students[i].login, login))
                return "Alias in use";
        strcpy(s->login, login);
        s->level = level;
        s->goal = 90;
        s->enabled = active;
    } else if (!strcmp(op, "poll")) {
        const char *prompt = str(cmd, "prompt");
        if (!plain(prompt, 60, false) || cfg.poll >= 9999)
            return "Use a short A/B prompt";
        strcpy(cfg.prompt, prompt);
        cfg.poll++;
    } else
        return "Unknown operation";
    return NULL;
}

static const char *delete_inbox(int id)
{
    if (id < 1 || id > last_record)
        return "Unknown record";
    char path[32], marker[32];
    snprintf(path, sizeof(path), "/data/r%d", id);
    snprintf(marker, sizeof(marker), "/data/d%d", id);
    FILE *f = fopen(path, "r");
    if (!f)
        return "Record unavailable. Refresh the inbox.";
    // The type and slot are at the end of a record. A quoted word in user
    // text cannot match this literal sequence because JSON escapes quotes.
    char tail[128] = {0};
    long length = fseek(f, 0, SEEK_END) == 0 ? ftell(f) : -1;
    long start = length > (long)sizeof(tail) - 1 ? length - (long)sizeof(tail) + 1 : 0;
    bool ok = length > 0 && fseek(f, start, SEEK_SET) == 0 &&
              fread(tail, 1, length - start, f) == length - start;
    fclose(f);
    const char suffix[] = ",\"type\":\"inbox\"}";
    if (!ok || length - start < (long)sizeof(suffix) - 1 ||
        strcmp(tail + (length - start) - (sizeof(suffix) - 1), suffix))
        return "Only inbox copies can be deleted";

    // Keep IDs stable for old exports. Readers prefer the original until
    // removal succeeds, even if power fails after writing the marker.
    usage_valid = false;
    f = fopen(marker, "w");
    if (!f)
        return "Cannot save deletion";
    ok = fprintf(f, "{\"id\":%d,\"type\":\"deleted\"}", id) > 0;
    if (fclose(f) || !ok || remove(path))
        return "Could not delete the inbox copy";
    mark_present(id, false);
    live_records--;
    return NULL;
}

static const char *apply_change(cJSON *cmd)
{
    if (!cJSON_IsObject(cmd))
        return "Expected JSON";
    const char *op = str(cmd, "op");
    if (!strcmp(op, "file-part"))
        return file_part(cmd);
    if (!strcmp(op, "file") || !strcmp(op, "delete-file"))
        return edit_file(cmd, !strcmp(op, "delete-file"));
    if (!strcmp(op, "practice") || !strcmp(op, "delete-practice"))
        return reading_change(cmd);
    if (!strcmp(op, "device")) {
        int id = number(cmd, "id");
        if (id < 1 || id > cfg.count)
            return "Unknown device";
        int slot = id - 1;
        const char *name = str(cmd, "name");
        if (*name && !plain(name, 24, false))
            return "Check the NEO number and name";
        if (strcmp(aliases[slot], name)) {
            char key[16], alias[25] = {0};
            snprintf(key, sizeof(key), "alias%d", slot);
            strcpy(alias, name);
            if (!put(key, alias, sizeof(alias)))
                return "Cannot save device name";
            strcpy(aliases[slot], alias);
        }
        return NULL;
    }
    if (!strcmp(op, "delete-batch")) {
        cJSON *ids = cJSON_GetObjectItemCaseSensitive(cmd, "ids"), *item;
        if (!cJSON_IsArray(ids) || !cJSON_GetArraySize(ids) || cJSON_GetArraySize(ids) > 8)
            return "Choose up to eight inbox copies";
        cJSON_ArrayForEach(item, ids) {
            if (!cJSON_IsNumber(item) || item->valuedouble != item->valueint)
                return "Invalid record number";
            const char *err = delete_inbox(item->valueint);
            if (err)
                return err;
        }
        return NULL;
    }
    if (!strcmp(op, "delete-inbox"))
        return delete_inbox(number(cmd, "id"));
    if (!strcmp(op, "clock")) {
        struct timeval tv = {.tv_sec = number(cmd, "time")};
        if (tv.tv_sec > 1700000000)
            settimeofday(&tv, NULL);
        return NULL;
    }
    if (!strcmp(op, "pair")) {
        if (cfg.count == 16)
            return "Roster full";
        enroll_until = esp_timer_get_time() + 45000000;
        return NULL;
    }
    settings_t *prev = malloc(sizeof(cfg));
    if (!prev)
        return "Busy";
    *prev = cfg;
    const char *err = update(cmd);
    if (!err && !save_edit(prev))
        err = "Could not save changes";
    if (err)
        cfg = *prev;
    else if (cfg.poll != prev->poll)
        memset(votes, 0, sizeof(votes));
    free(prev);
    return err;
}

const char *change(cJSON *cmd)
{
    const char *err = apply_change(cmd);
    diag_change(str(cmd, "op"), err != NULL);
    return err;
}
