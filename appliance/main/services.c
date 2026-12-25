#include "site.h"
#include "reading.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_crc.h"
#include <stdio.h>
#include <string.h>
#include <ctype.h>

#define EQ(a, b) (!strcmp((a), (b)))
#define CHUNK FILE_FRAGMENT
#define XML(x) "<SRP><ART><RES a=\"alw\" " x "/></ART></SRP>"
#define MF(x) "<SRP><MRT><RES a=\"alw\" " x "/></MRT></SRP>"

typedef struct {
    char *data;
    upload_t upload;
    bool streaming, gap_logged;
    int ri, error;
    uint32_t crc;
    char pending[32];
    unsigned length;
    int64_t updated;
    uint8_t transfer, service;
    int student, level, quiz, mode, activity;
    char token[17], work;
    int number, revision, questions, pass;
    char title[33], answers[QUESTIONS + 1], keys[QUESTIONS];
    bool started, offered, submitted;
    uint32_t last_file;
    int file_ri;
    char route[36];
} client_t;

static client_t clients[16];
static char body[MAX_REPLY + 1], wire[MAX_REPLY + 1];

static void drop_request(int slot);

void reset_client(int slot)
{
    drop_request(slot);
    memset(&clients[slot], 0, sizeof(client_t));
}

// The applets use a small fixed vocabulary and double-quoted attributes.
static bool attr(const char *xml, const char *key, char *out, size_t cap)
{
    out[0] = 0;
    char pattern[32];
    snprintf(pattern, sizeof(pattern), " %s=\"", key);
    const char *p = strstr(xml, pattern);
    if (!p)
        return false;
    p += strlen(pattern);
    const char *end = strchr(p, '"');
    if (!end || end - p >= cap)
        return false;
    memcpy(out, p, end - p);
    out[end - p] = 0;
    return true;
}

static int number(const char *s)
{
    if (!*s || strlen(s) > 9 || strspn(s, "0123456789") != strlen(s))
        return -1;
    return atoi(s);
}

static int value(const char *p, const char *key)
{
    char temp[16];
    return attr(p, key, temp, sizeof(temp)) ? number(temp) : -1;
}

static int find_login(const char *user)
{
    for (int i = 0; i < MAX_STUDENTS; i++)
        if (cfg.students[i].enabled && !strcasecmp(cfg.students[i].login, user))
            return i + 1;
    return 0;
}

static int login(client_t *c, const char *xml, bool kw)
{
    char user[17], pin[9];
    c->student = 0;
    c->mode = 0;
    c->started = false;
    c->quiz = c->number = c->revision = 0;
    c->token[0] = 0;
    if (attr(xml, "u", user, sizeof(user)) && attr(xml, "p1", pin, sizeof(pin))) {
        int id = find_login(user);
        if (id && verify_student(id - 1, pin))
            c->student = id;
    }
    int id = c->student;
    if (!id)
        strcpy(body, kw ? "<SRP><KWH><RES a=\"dsl\"/></KWH></SRP>"
                        : "<SRP><RP><RES a=\"dsl\"><MSG>Use a local account</MSG></RES></RP></SRP>");
    else if (kw)
        snprintf(body, sizeof(body),
                 "<SRP><KWH><RES a=\"alw\" uid=\"%d\" f=\"Local\" l=\"%d\" rpf=\"N\"/></KWH></SRP>", id,
                 id);
    else
        snprintf(body, sizeof(body),
                 "<SRP><RP><RES a=\"alw\" uid=\"%d\" did=\"1\" csy=\"1\" ut=\"1\" f=\"Local\" "
                 "l=\"%d\"><APP aid=\"%s\" v=\"%d\"/></RES></RP></SRP>",
                 id, id, strstr(xml, "<APP aid=\"AR\"") ? "AR" : "MF",
                 strstr(xml, "<APP aid=\"AR\"") ? 2 : 5);
    return 200;
}

#define CARDS 20
#define LIMIT_MS 90000

static const char *operation(int level)
{
    static const char *names[] = {"Addition", "Subtraction", "Multiplication", "Division"};
    return names[(level - 1) / 2];
}

// Each pair describes an addition or multiplication fact. Its inverse
// gives a nonnegative difference or an exact quotient.
static int deck(int level)
{
    int kind = (level - 1) / 2;
    int lo = level % 2 ? 0 : 6, hi = lo ? 12 : 7, count = 0;
    uint8_t pairs[64];
    for (int a = lo; a <= hi; ++a)
        for (int b = lo; b <= hi; ++b) {
            if ((kind == 0 || kind == 2) && a > b)
                continue;
            if (kind == 3 && !b)
                continue;
            pairs[count++] = a * 16 + b;
        }
    int used = snprintf(body, sizeof(body),
        "<SRP><MRT><RES a=\"alw\" lid=\"1\" ti=\"%d\"><ITEMS ti=\"%d\">", CARDS, CARDS);
    for (int i = 0; i < CARDS; ++i) {
        int j = esp_random() % count;
        int a = pairs[j] / 16, b = pairs[j] % 16;
        pairs[j] = pairs[--count];
        if ((kind == 0 || kind == 2) && (esp_random() & 1)) {
            int swap = a;
            a = b;
            b = swap;
        }
        int result = kind < 2 ? a + b : a * b;
        int left = kind % 2 ? result : a, answer = kind % 2 ? a : result;
        int first = answer > 1 ? answer - esp_random() % 3 : 0;
        int options[] = {first, first + 1, first + 2};
        int key = esp_random() % 3;
        options[answer - first] = options[key];
        options[key] = answer;
        int size = snprintf(body + used, sizeof(body) - used,
            "<Q i=\"%d\" op1=\"%d\" op=\"%c\" op2=\"%d\" ans=\"%d\" ck=\"%d\" d1=\"%d\" "
            "d2=\"%d\" d3=\"%d\" con=\"0\" if=\"1\" it=\"3\"/>",
            i + 1, left, "+-x/"[kind], b, answer, key + 1, options[0], options[1], options[2]);
        if (size < 0 || size >= sizeof(body) - used)
            return 503;
        used += size;
    }
    if (used + 80 >= sizeof(body))
        return 503;
    strcpy(body + used, "</ITEMS></RES></MRT></SRP>");
    return 200;
}

const char *preview_lesson(int level)
{
    return level >= 1 && level <= 8 && deck(level) == 200 ? body : "ERROR";
}

static int math_save(int slot, client_t *c, const char *xml)
{
    char payload[1200], *v[21];
    if (!attr(xml, "sd", payload, sizeof(payload)))
        return 400;
    char *p = payload;
    int n = 0;
    while (n < 21) {
        v[n++] = p;
        p = strchr(p, '$');
        if (!p)
            break;
        *p++ = 0;
    }
    bool start = n == 20 && EQ(v[0], "Y");
    if (p || (!start && (n != 21 || !EQ(v[0], "N"))))
        return 400;
    int off = !start;
    if (!*c->token || !EQ(v[2 + off], c->token) || number(v[3 + off]) != c->student ||
        !EQ(v[4 + off], "1") || number(v[5 + off]) != c->student || !EQ(v[6 + off], "1") ||
        !(EQ(v[n - 1], "P") || EQ(v[n - 1], "T")))
        return 401;
    if (start) {
        c->started = true;
        c->work = v[n - 1][0];
    } else if (!c->started || c->work != v[n - 1][0])
        return 400;
    else if (!c->submitted) {
        int correct = 0, elapsed = 0, on_time = 0;
        int attempted = number(v[11]);
        if (attempted < 1 || attempted > CARDS || number(v[16]) != CARDS ||
            strlen(v[9]) != attempted * 2 - 1)
            return 400;
        char *times = v[10];
        for (int i = 0; i < attempted; i++) {
            char flag = v[9][i * 2];
            if ((flag != '0' && flag != '1') || (i + 1 < attempted && v[9][i * 2 + 1] != '_'))
                return 400;
            char *sep = strchr(times, '_');
            if ((i + 1 < attempted) != !!sep)
                return 400;
            if (sep)
                *sep = 0;
            int ms = number(times);
            if (ms < 0 || ms > 9999999)
                return 400;
            elapsed += ms;
            if (elapsed <= LIMIT_MS) {
                ++on_time;
                correct += flag == '1';
            }
            if (sep) {
                *sep = '_';
                times = sep + 1;
            }
        }
        cJSON *r = cJSON_CreateObject();
        cJSON_AddStringToObject(r, "work", v[20]);
        cJSON_AddNumberToObject(r, "level", c->level);
        cJSON_AddNumberToObject(r, "goal", LIMIT_MS / 1000);
        cJSON_AddNumberToObject(r, "correct", correct);
        cJSON_AddNumberToObject(r, "total", CARDS);
        cJSON_AddNumberToObject(r, "on_time", on_time);
        cJSON_AddNumberToObject(r, "attempted", attempted);
        cJSON_AddNumberToObject(r, "ms", elapsed);
        cJSON_AddStringToObject(r, "flags", v[9]);
        cJSON_AddStringToObject(r, "times", v[10]);
        cJSON_AddStringToObject(r, "answers", v[15]);
        if (!record(r, slot, "math", c->student))
            return 503;
        c->submitted = true;
    }
    strcpy(body, MF("wh=\"Saved locally\""));
    return 200;
}

static int math_request(int slot, client_t *c, const char *xml, const char *op)
{
    int id = c->student;
    if (EQ(op, "lk") && strstr(xml, "cmd=\"u\"")) {
        c->student = 0;
        strcpy(body, MF(""));
        return 200;
    }
    if (!id || c->mode == 2 || !cfg.students[id - 1].enabled)
        return 401;
    c->mode = 1;
    if (EQ(op, "ssd"))
        return math_save(slot, c, xml);
    if (value(xml, "uid") != id)
        return 401;
    if (EQ(op, "lk"))
        strcpy(body, MF(""));
    else if (EQ(op, "scl"))
        snprintf(body, sizeof(body),
                 "<SRP><MRT><RES a=\"alw\" ca=\"1\"><C cid=\"1\" sid=\"%d\" d=\"Home\" "
                 "t=\"Home\"/></RES></MRT></SRP>",
                 id);
    else if (value(xml, "sid") != id || value(xml, "cid") != 1)
        return 401;
    else if (EQ(op, "pml") || EQ(op, "gpll") || EQ(op, "grtw"))
        strcpy(body, MF("lvl=\"\""));
    else if (EQ(op, "gdp"))
        strcpy(body, MF("dop=\"N\""));
    else if (EQ(op, "st"))
        strcpy(body, "<SRP><MRT op=\"st\"><RES a=\"alw\"/></MRT></SRP>");
    else if (EQ(op, "ptd")) {
        // The applet requests lid 1 for the single current lesson. Freeze
        // the chosen assignment for this session and use it for reporting.
        c->level = cfg.students[id - 1].level;
        c->started = false;
        c->submitted = false;
        snprintf(c->token, sizeof(c->token), "%08lx%08lx", (unsigned long)esp_random(),
                 (unsigned long)esp_random());
        snprintf(body, sizeof(body),
                 MF("sess=\"%s\" ftu=\"N\" sw=\"1\" dop=\"N\" try=\"1\" cg=\"%d\" lid=\"1\" lc=\"%d\" "
                    "ld=\"%s\" ls=\"1\" w=\"P\" nc=\"0\" ng=\"20\" sec=\"90\" sg=\"90\" mas=\"N\" "
                    "pp=\"N\" mpp=\"N\" pf=\"1\" ai=\"1\" "
                    "sto=\"90\" ito=\"60\" top=\"0\" k1=\"1\" k2=\"2\" k3=\"3\" tg=\"1\" tg1=\"90\" "
                    "tg2=\"80\" tg3=\"70\" tg4=\"60\" tg5=\"50\""),
                 c->token, LIMIT_MS / 1000, c->level, operation(c->level));
    } else if (EQ(op, "gsd") && *c->token && value(xml, "lid") == 1) {
        return deck(c->level);
    } else
        return 501;
    return 200;
}

static int reader(int slot, client_t *c, const char *xml, const char *op)
{
    int id = c->student;
    if (!id || !cfg.students[id - 1].enabled || c->mode == 1)
        return 401;
    c->mode = 2;
    if (EQ(op, "hs"))
        strcpy(body, XML("natl=\"10\""));
    else if (EQ(op, "scl") && value(xml, "uid") == id)
        snprintf(body, sizeof(body),
                 "<SRP><ART><RES a=\"alw\" ca=\"1\" sid=\"%d\" c=\"1\" qt=\"RP\" uq=\"N\" twi=\"I\"><C "
                 "cid=\"1\" sid=\"%d\" a=\"alw\" d=\"Home\" t=\"Local\"/></RES></ART></SRP>",
                 id, id);
    else if (EQ(op, "qt"))
        snprintf(body, sizeof(body), XML("c=\"1\" qt=\"RP\" sid=\"%d\" twi=\"I\""), id);
    else if (EQ(op, "iq")) {
        c->quiz = 0;
        c->number = value(xml, "qn");
        const practice_t *p = reading_lookup(c->number);
        c->revision = p ? p->revision : 0;
        if (!p)
            strcpy(body, "<SRP><ART><RES a=\"qnf\"/></ART></SRP>");
        else
            reading_title(body, sizeof(body), p, c->number,
                          strstr(xml, " ln=\"") && !strstr(xml, " ln=\"\""));
    } else if (EQ(op, "fq") && value(xml, "ssi") == 1) {
        const practice_t *p = reading_lookup(c->number);
        if (!p || p->revision != c->revision) {
            strcpy(body, "<SRP><ART><RES a=\"qnf\"/></ART></SRP>");
            return 200;
        }
        if (!c->quiz) {
            c->quiz = 10000000 + esp_random() % 90000000;
            memset(c->answers, 0, sizeof(c->answers));
            c->submitted = false;
            // Freeze the answer key before transmitting. A teacher may edit
            // or delete the practice while a student is still answering.
            c->questions = p->count;
            c->pass = p->pass;
            strcpy(c->title, p->title);
            for (int i = 0; i < p->count; ++i)
                c->keys[i] = p->questions[i].key;
        }
        if (!reading_questions(body, p, c->quiz))
            return 503;
    } else if (!c->quiz || value(xml, "spid") != c->quiz)
        return 401;
    else if (EQ(op, "sr")) {
        char a[QUESTIONS + 1];
        int i = value(xml, "fq");
        if (i < 1 || i > c->questions || !attr(xml, "ans", a, sizeof(a)) || !*a ||
            strlen(a) + i > c->questions + 1 || strspn(a, "ABCD") != strlen(a) || c->submitted)
            return 400;
        memcpy(c->answers + i - 1, a, strlen(a));
        snprintf(body, sizeof(body), XML("fq=\"%d\""), (int)strlen(c->answers) + 1);
    } else if (EQ(op, "sq")) {
        if (strlen(c->answers) != c->questions)
            return 400;
        int right = 0;
        for (int i = 0; i < c->questions; i++)
            right += c->answers[i] == c->keys[i];
        int percent = (right * 100 + c->questions / 2) / c->questions;
        bool passed = right * 100 >= c->questions * c->pass;
        if (!c->submitted) {
            cJSON *r = cJSON_CreateObject();
            cJSON_AddNumberToObject(r, "correct", right);
            cJSON_AddNumberToObject(r, "total", c->questions);
            cJSON_AddNumberToObject(r, "pass", c->pass);
            cJSON_AddBoolToObject(r, "passed", passed);
            cJSON_AddNumberToObject(r, "quiz_number", c->number);
            cJSON_AddNumberToObject(r, "revision", c->revision);
            cJSON_AddStringToObject(r, "answers", c->answers);
            cJSON_AddStringToObject(r, "quiz", c->title);
            if (!record(r, slot, "reading", id))
                return 503;
            c->submitted = true;
        }
        snprintf(body, sizeof(body),
                 XML("nc=\"%d\" pc=\"%d\" pcp=\"%d\" p=\"%c\" pe=\"%d\" tps=\"1\" tpe=\"%d\""), right,
                 percent, c->pass, passed ? 't' : 'f', passed, passed);
    } else if (EQ(op, "dq")) {
        c->quiz = 0;
        strcpy(body, XML(""));
    } else
        return 501;
    return 200;
}

static int typing(int slot, const uint8_t *p, size_t n)
{
    if (n != 826)
        return 400;
    char alias[52] = {0};
    memcpy(alias, p + 96, 51);
    size_t end = strlen(alias);
    while (end && alias[end - 1] == ' ')
        alias[--end] = 0;
    int id = find_login(alias + strspn(alias, " "));
    if (!id)
        return 401;
    int count = p[781] == 32 ? 0 : p[781];
    if (count > 22)
        return 400;
    cJSON *r = cJSON_CreateObject();
    cJSON *rows = cJSON_AddArrayToObject(r, "lessons");
    for (int i = 0; i < count; i++) {
        int idx = p[782 + i] == 32 ? 0 : p[782 + i];
        if (idx > 21) {
            cJSON_Delete(r);
            return 400;
        }
        if (idx == 21)
            continue;
        const uint8_t *v = p + 255 + 25 * idx;
        cJSON *row = cJSON_CreateObject();
        char flags[7] = {0};
        for (int j = 0; j < 6; j++)
            flags[j] = v[j + 2] == 1 ? '1' : '0';
        cJSON_AddStringToObject(row, "practice", flags);
        cJSON_AddNumberToObject(row, "lesson", idx + 1);
        cJSON_AddNumberToObject(row, "wpm", v[21]);
        cJSON_AddNumberToObject(row, "errors", v[22]);
        cJSON_AddNumberToObject(row, "target", v[23]);
        cJSON_AddNumberToObject(row, "limit", v[24]);
        cJSON_AddItemToArray(rows, row);
    }
    if (!record(r, slot, "typing", id))
        return 503;
    strcpy(body, "<SRP aid=\"kw\"><KWH v=\"2\" op=\"synch\"><RES a=\"alw\"/></KWH></SRP>");
    return 200;
}

static int poll(int slot, const char *input)
{
    if (*input) {
        int id = 0;
        char answer = 0;
        int end = 0;
        if (sscanf(input, "{act\\i %d{app\\i 42}{r\\i 1\\q 1\\ %c}}%n", &id, &answer, &end) != 2 ||
            !end || input[end] || id != cfg.poll || (answer != 'a' && answer != 'b'))
            return 400;
        if (!votes[slot]) {
            cJSON *r = cJSON_CreateObject();
            cJSON_AddNumberToObject(r, "poll", cfg.poll);
            cJSON_AddStringToObject(r, "prompt", cfg.prompt);
            cJSON_AddStringToObject(r, "answer", answer == 'a' ? "A" : "B");
            votes[slot] = answer == 'a' ? 1 : 2;
            if (!record(r, slot, "vote", 0)) {
                votes[slot] = 0;
                return 503;
            }
        }
    }
    snprintf(body, sizeof(body), "{act\\i %d{app\\i 42}{t\\ Poll}{r\\i 1{p\\ %s}{q\\i 1\\n 1\\t %s}}}",
             cfg.poll, votes[slot] ? "Vote saved" : cfg.prompt, votes[slot] ? "nr" : "b");
    return 200;
}

static int files(int slot, client_t *c, const char *route, int hs, int ri, size_t n)
{
    if (EQ(route, "/receivefile") && !n) {
        if (hs < 0) {
            strcpy(body, "{act\\i 42{app\\i 42}{t\\ Open From}{r\\i 42{q \\t ls");
            int total = 0;
            for (int i = 0; i < MAX_FILES; i++)
                if (cfg.files[i].published) {
                    char item[60];
                    snprintf(item, sizeof(item), "{it\\i %d{nm\\ %s}}", i + 1, cfg.files[i].title);
                    strcat(body, item);
                    total++;
                }
            if (!total) {
                body[0] = 0;
                return 404;
            }
            strcat(body, "}}}");
            return 300;
        }
        if (hs < 1 || hs > MAX_FILES || !cfg.files[hs - 1].published)
            return 404;
        if (document_info(&cfg.files[hs - 1]).revision)
            return reply_document(slot, hs, ri, c->transfer) ? 0 : 503;
        strcpy(body, "{nf{bd\\ ");
        char *p = body + strlen(body);
        for (const char *s = cfg.files[hs - 1].text; *s; s++) {
            if (strchr("{}\\", *s))
                *p++ = '\\';
            *p++ = *s;
        }
        strcpy(p, "}}");
        return 1200;
    }
    if (!EQ(route, "/sendfile"))
        return 501;
    if (!n && hs < 0) {
        strcpy(body, "{act\\i 42{app\\i 42}{t\\ Send To}{r\\i 42{q \\t ls{it\\i 1{nm\\ Inbox}}}}}");
        return 300;
    }
    if (!n && hs == 1) {
        c->offered = true;
        strcpy(body, "{nf\\i 1{nm\\ File}}");
        return 307;
    }
    return 400;
}

static int process(int slot, client_t *c, const char *route, int hs, int ri, char *p, int n)
{
    if (c->service == 67 && EQ(route, "/sendfile")) {
        strcpy(c->route, "KeyWords upload");
        return typing(slot, (uint8_t *)p, n);
    }
    if (memchr(p, 0, n))
        return 400;
    if (c->service == 1 && (EQ(route, "/asdev") || EQ(route, "/setua")))
        return 200;
    if (c->service == 70)
        return files(slot, c, route, hs, ri, n);
    if (c->service == 64 && EQ(route, "/act"))
        return poll(slot, p);
    if (c->service == 67 && EQ(route, "/auth") && strstr(p, "<KWH "))
        return login(c, p, true);
    if (c->service != 65 || !EQ(route, "/rpss"))
        return 501;
    char op[12];
    if (strncmp(p, "<SRQ ", 5) || !attr(p, "op", op, sizeof(op)) || strstr(p, "<!"))
        return 400;
    if (EQ(op, "lg") && strstr(p, "<OLM ")) {
        strcpy(c->route, "login");
        return login(c, p, false);
    }
    if (strstr(p, "<ART ")) {
        if (strspn(op, "abcdefghijklmnopqrstuvwxyz") == strlen(op))
            snprintf(c->route, sizeof(c->route), "AR %.11s", op);
        return reader(slot, c, p, op);
    }
    if (strstr(p, "<MRT ")) {
        // Keep operation names and numeric level IDs, never the XML or login.
        if (strspn(op, "abcdefghijklmnopqrstuvwxyz") == strlen(op))
            snprintf(c->route, sizeof(c->route), "MF %.11s", op);
        if (EQ(op, "gsd") || EQ(op, "gdp"))
            snprintf(c->route, sizeof(c->route), "MF %.3s lid=%d", op, value(p, "lid"));
        return math_request(slot, c, p, op);
    }
    return 501;
}

static int header(const char *msg, const char *prefix)
{
    const char *p = strstr(msg, prefix);
    if (!p)
        return -1;
    p += strlen(prefix);
    size_t len = strspn(p, "0123456789");
    if (!len || len > 6 || (p[len] && p[len] != '\r'))
        return -1;
    return atoi(p);
}

static void dispatch(int slot, client_t *c)
{
    char *msg = c->data;
    char *sep = strstr(msg, "\r\n\r\n");
    if (!sep || sep - msg > 1024 || strncmp(msg, "SDTP/1.0 /", 10))
        goto invalid;
    *sep = 0;
    char route[42] = {0};
    if (sscanf(msg + 9, "%41[/a-zA-Z0-9_-]", route) != 1)
        goto invalid;
    int ri = header(msg, "\r\nri:"), hs = header(msg, "\r\nhs:"), n = header(msg, "\r\ncl:");
    if (ri < 0 || ri > 65535 || n < 0 || n != c->length - (sep + 4 - msg))
        goto invalid;
    body[0] = 0;
    c->route[0] = 0;
    int code = process(slot, c, route, hs, ri, sep + 4, n);
    if (!code) {
        // reply_document has already queued the first packet.
        diag_request(slot, route, 1200);
        return;
    }
    diagnostics(slot, *c->route ? c->route : route, code);
    char *level = strstr(c->route, " lid=");
    if (level)
        *level = 0;
    diag_request(slot, *c->route ? c->route : route, code);
    if (code >= 400 && code != 1200)
        body[0] = 0;
    int len = snprintf(wire, sizeof(wire), "SDTP/1.0 %d\r\nri:%d\r\ncl:%u\r\n\r\n%s", code, ri,
                       (unsigned)strlen(body), body);
    if (len > 0 && len <= MAX_REPLY)
        reply_data(slot, c->service, c->transfer, wire, len);
    return;
invalid:
    diag_log(DIAG_BAD_REQUEST, slot + 1, c->service, 0);
}


static void drop_request(int slot)
{
    client_t *c = &clients[slot];
    if (c->upload.file) {
        fclose(c->upload.file);
        remove(c->pending);
    }
    c->upload = (upload_t){0};
    free(c->data);
    c->data = NULL;
    c->length = 0;
    c->error = 0;
    c->streaming = false;
    c->gap_logged = false;
}

void expire_uploads(int64_t now)
{
    for (int i = 0; i < 16; i++)
        if (clients[i].length && now - clients[i].updated > 15000000) {
            diag_log(DIAG_RX_TIMEOUT, i + 1, clients[i].service, clients[i].length);
            drop_request(i);
        }
}

static void upload_part(int slot, client_t *c, const uint8_t *bytes, size_t n, bool final)
{
    if (!c->error) {
        c->crc = esp_crc32_le(c->crc, bytes, n);
        c->error = accept_document(&c->upload, bytes, n);
    }
    if (!final) {
        if (c->upload.expected && c->upload.expected <= MAX_DOCUMENT_WIRE)
            file_progress(slot, true, c->upload.pos, c->upload.expected);
        return;
    }
    int code = c->error;
    if (!code && c->upload.pos != c->upload.expected)
        code = 400;
    if (!code && !c->offered)
        code = c->file_ri == c->ri && c->last_file == c->crc ? 200 : 400;
    if (!code) {
        bool saved = finish_inbox(c->upload.file, c->pending, slot);
        c->upload.file = NULL;
        if (!saved) {
            remove(c->pending);
            code = 503;
        } else {
            c->offered = false;
            c->file_ri = c->ri;
            c->last_file = c->crc;
            diag_log(DIAG_SAVED, slot + 1, c->upload.count, 0);
            code = 200;
        }
    }
    diagnostics(slot, "/sendfile", code);
    diag_request(slot, "/sendfile", code);
    int len = snprintf(wire, sizeof(wire), "SDTP/1.0 %d\r\nri:%d\r\ncl:0\r\n\r\n", code, c->ri);
    reply_data(slot, c->service, c->transfer, wire, len);
    drop_request(slot);
}

// Divert only AlphaWord data, after the entire SDTP header arrives. Empty
// handshakes and the other applets still use the bounded request parser.
static bool start_upload(int slot, client_t *c, bool final)
{
    char *msg = c->data;
    char *sep = strstr(msg, "\r\n\r\n");
    const char line[] = "SDTP/1.0 /sendfile\r\n";
    if (!sep || sep - msg > 1024 || strncmp(msg, line, sizeof(line) - 1))
        return false;
    *sep = 0;
    int ri = header(msg, "\r\nri:"), n = header(msg, "\r\ncl:");
    *sep = '\r';
    if (ri < 0 || ri > 65535 || n <= 0)
        return false;
    c->streaming = true;
    diag_log(DIAG_UPLOAD, slot + 1, n, 0);
    c->upload.expected = n;
    c->ri = ri;
    c->crc = 0;
    if (n > MAX_TEXT * 2 + 24)
        c->error = 413;
    else if (!c->offered) {
        if (c->file_ri != ri)
            c->error = 400;
    } else {
        snprintf(c->pending, sizeof(c->pending), "/data/upload%d", slot);
        if (!storage_room(n + 4096) || !(c->upload.file = fopen(c->pending, "w")) ||
            fputs("{\"text\":\"", c->upload.file) == EOF)
            c->error = 503;
    }
    size_t offset = sep + 4 - msg;
    c->data = NULL;
    upload_part(slot, c, (uint8_t *)msg + offset, c->length - offset, final);
    free(msg);
    return true;
}

void receive_data(int slot, const uint8_t *data, size_t n)
{
    if (n <= 8 || n > 102 || data[0] != 0x18 || data[2] > 3)
        return;
    uint8_t sum = 0;
    for (int i = 0; i < 8; i++)
        if (i != 3)
            sum += data[i];
    unsigned pos = data[5] | data[6] << 8 | data[7] << 16;
    size_t bytes = n - 8;
    client_t *c = &clients[slot];
    // AlphaWord sends short interior fragments at its buffer boundaries.
    // Check contiguity below instead of rounding offsets to a frame number.
    if (sum != data[3] ||
        (data[1] != 70 && (pos % CHUNK || (!(data[2] & 1) && bytes != CHUNK))) ||
        pos + bytes > (data[1] == 70 ? MAX_DOCUMENT_WIRE : 16384) ||
        ((pos == 0) != !!(data[2] & 2))) {
        diag_log(DIAG_BAD_FRAME, slot + 1, data[1], n);
        return;
    }
    int64_t now = esp_timer_get_time();
    if (!pos) {
        drop_request(slot);
        c->transfer = data[4];
        c->service = data[1];
    }
    if (c->transfer != data[4] || c->service != data[1])
        return;
    if (pos != c->length) {
        if (pos > c->length && !c->gap_logged) {
            diag_log(DIAG_GAP, slot + 1, c->length, pos);
            c->gap_logged = true;
        }
        return;
    }
    c->gap_logged = false;
    if (c->streaming) {
        c->length += bytes;
        c->updated = now;
        upload_part(slot, c, data + 8, bytes, data[2] & 1);
        return;
    }
    if (pos + bytes > 16384) {
        diag_log(DIAG_BAD_FRAME, slot + 1, data[1], n);
        return;
    }
    char *buf = esp_get_free_heap_size() < 32768 + bytes ? NULL : realloc(c->data, pos + bytes + 1);
    if (!buf) {
        diag_log(DIAG_LOW_MEMORY, slot + 1, pos + bytes + 1, 0);
        return;
    }
    c->data = buf;
    c->updated = now;
    memcpy(buf + pos, data + 8, bytes);
    c->length = pos + bytes;
    buf[c->length] = 0;
    if (c->service == 70 && c->length <= 1122 && start_upload(slot, c, data[2] & 1))
        return;
    if (data[2] & 1) {
        dispatch(slot, c);
        free(c->data);
        c->data = NULL;
        c->length = 0;
    }
}
