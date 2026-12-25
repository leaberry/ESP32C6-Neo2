#include "reading.h"
#include "esp_random.h"
#include "nvs.h"
#include <string.h>

static nvs_handle_t store;
static practice_t practices[PRACTICES] = {{
    .revision = 1, .title = "The Red Door", .author = "NeoLab", .file = "Story",
    .count = 3, .pass = 50, .published = 1,
    .questions = {
        {"What color was the door?", {"Red", "Blue", "Green", "White"}, 'A'},
        {"Where was the door?", {"In a shop", "In a garden", "In a school", "In a cave"}, 'B'},
        {"When did it appear?", {"At noon", "After lunch", "Overnight", "At sunrise"}, 'C'}
    }
}};

void reading_init(void)
{
    ESP_ERROR_CHECK(nvs_open_from_partition("settings", "reading", NVS_READWRITE, &store));
    for (int i = 0; i < PRACTICES; ++i) {
        char key[12];
        snprintf(key, sizeof(key), "quiz%d", i + 1);
        size_t n = sizeof(practice_t);
        esp_err_t status = nvs_get_blob(store, key, &practices[i], &n);
        if (status == ESP_ERR_NVS_NOT_FOUND)
            continue;
        ESP_ERROR_CHECK(status);
        if (n != sizeof(practice_t) || practices[i].count > QUESTIONS)
            abort();
    }
}

const practice_t *reading_lookup(int number)
{
    if (number < 1 || number > PRACTICES)
        return NULL;
    const practice_t *p = &practices[number - 1];
    return p->published && p->count ? p : NULL;
}

void reading_state(cJSON *out)
{
    cJSON *list = cJSON_AddArrayToObject(out, "practices");
    for (int i = 0; i < PRACTICES; i++) {
        const practice_t *p = &practices[i];
        if (!p->count)
            continue;
        cJSON *obj = cJSON_CreateObject();
        cJSON_AddItemToArray(list, obj);
        cJSON_AddNumberToObject(obj, "id", i + 1);
        cJSON_AddNumberToObject(obj, "revision", p->revision);
        cJSON_AddStringToObject(obj, "title", p->title);
        cJSON_AddStringToObject(obj, "author", p->author);
        cJSON_AddStringToObject(obj, "file", p->file);
        cJSON_AddNumberToObject(obj, "pass", p->pass);
        cJSON_AddBoolToObject(obj, "published", p->published);
        cJSON *items = cJSON_AddArrayToObject(obj, "questions");
        for (int j = 0; j < p->count; j++) {
            const question_t *q = &p->questions[j];
            cJSON *item = cJSON_CreateObject();
            cJSON_AddItemToArray(items, item);
            cJSON_AddStringToObject(item, "prompt", q->prompt);
            cJSON_AddNumberToObject(item, "correct", q->key - 'A');
            cJSON *choices = cJSON_AddArrayToObject(item, "choices");
            for (int k = 0; k < 4; k++)
                cJSON_AddItemToArray(choices, cJSON_CreateString(q->choices[k]));
        }
    }
}

// The longest XML escape is six bytes. Input lengths are bounded at save time.
static void escape(char *out, const char *text, bool attribute)
{
    while (*text) {
        const char *entity = NULL;
        if (*text == '&') entity = "&amp;";
        if (*text == '<') entity = "&lt;";
        if (*text == '>') entity = "&gt;";
        if (attribute && *text == '"') entity = "&quot;";
        if (entity) {
            size_t n = strlen(entity);
            memcpy(out, entity, n);
            out += n;
        } else {
            *out++ = *text;
        }
        ++text;
    }
    *out = 0;
}

void reading_title(char *out, size_t capacity, const practice_t *p, int number, bool confirm)
{
    char title[6 * sizeof(p->title)], author[6 * sizeof(p->author)], info[512];
    escape(title, p->title, true);
    escape(author, p->author[0] ? p->author : "NeoLab", true);
    snprintf(info, sizeof(info),
             "qn=\"%d\" ln=\"1\" ti=\"%s\" au=\"%s\" qt=\"RP\" il=\"LG\" bl=\"1\" "
             "abl=\"1\" abll=\"1\" pp=\"1\"", number, title, author);
    if (confirm)
        snprintf(out, capacity,
                 "<SRP><ART><RES a=\"cfm\" %s twi=\"I\" bv=\"1\" ssi=\"1\" mq=\"N\" "
                 "ma=\"N\" vrp=\"N\" st=\"N\" mp=\"%u\" al=\"N\"/></ART></SRP>", info, p->pass);
    else
        snprintf(out, capacity, "<SRP><ART><RES a=\"alw\" c=\"1\"><Q %s/></RES></ART></SRP>", info);
}

bool reading_questions(char *out, const practice_t *p, int session)
{
    // Reserve room for the SDTP envelope in the same 32-fragment transfer.
    int left = MAX_REPLY - 64;
    int used = snprintf(out, left,
        "<SRP><ART><RES a=\"alw\" spid=\"%d\" qt=\"RP\" sro=\"N\" mp=\"%u\" bv=\"1\" "
        "ssi=\"1\"><Q nq=\"%u\" fq=\"1\">", session, p->pass, p->count);
    for (int i = 0; i < p->count; ++i) {
        const question_t *q = &p->questions[i];
        char text[6 * sizeof(q->prompt)];
        escape(text, q->prompt, false);
        int n = snprintf(out + used, left - used, "<QA n=\"%d\"><q>%s</q>", i + 1, text);
        if (n < 0 || n >= left - used)
            return false;
        used += n;
        for (int j = 0; j < 4; ++j) {
            escape(text, q->choices[j], false);
            n = snprintf(out + used, left - used, "<a l=\"%c\">%s</a>%s", 'A' + j, text,
                         j == 3 ? "</QA>" : "");
            if (n < 0 || n >= left - used)
                return false;
            used += n;
        }
    }
    const char end[] = "</Q></RES></ART></SRP>";
    if (left - used < sizeof(end))
        return false;
    memcpy(out + used, end, sizeof(end));
    return true;
}

static int integer(const cJSON *obj, const char *field)
{
    const cJSON *x = cJSON_GetObjectItemCaseSensitive(obj, field);
    return cJSON_IsNumber(x) && x->valuedouble == x->valueint ? x->valueint : -1;
}

static bool copy_text(char *dst, size_t capacity, const cJSON *item, bool required)
{
    const char *text = cJSON_GetStringValue(item);
    if (!text)
        return !required && !item;
    while (*text == ' ')
        ++text;
    size_t n = strlen(text);
    while (n && text[n - 1] == ' ')
        --n;
    if (n >= capacity || (required && !n))
        return false;
    for (size_t i = 0; i < n; ++i)
        if (text[i] < 32 || text[i] > 126)
            return false;
    memcpy(dst, text, n);
    return true;
}

static const char *parse_practice(const cJSON *cmd, practice_t *p)
{
    int pass = integer(cmd, "pass");
    if (pass < 1 || pass > 100)
        return "Choose a passing score from 1 to 100 percent.";
    p->pass = pass;
    p->published = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(cmd, "published"));
    if (!copy_text(p->title, sizeof(p->title), cJSON_GetObjectItemCaseSensitive(cmd, "title"), true) ||
        !copy_text(p->author, sizeof(p->author), cJSON_GetObjectItemCaseSensitive(cmd, "author"), false) ||
        !copy_text(p->file, sizeof(p->file), cJSON_GetObjectItemCaseSensitive(cmd, "file"), false))
        return "Check the title, author and shelf file. Use printable ASCII.";
    const cJSON *questions = cJSON_GetObjectItemCaseSensitive(cmd, "questions");
    int count = cJSON_GetArraySize(questions);
    if (!cJSON_IsArray(questions) || count < 1 || count > QUESTIONS)
        return "Add one to five questions.";
    p->count = count;
    for (int i = 0; i < count; ++i) {
        const cJSON *question = cJSON_GetArrayItem(questions, i);
        const cJSON *choices = cJSON_GetObjectItemCaseSensitive(question, "choices");
        question_t *q = &p->questions[i];
        int correct = integer(question, "correct");
        if (!copy_text(q->prompt, sizeof(q->prompt), cJSON_GetObjectItemCaseSensitive(question, "prompt"), true) ||
            !cJSON_IsArray(choices) || cJSON_GetArraySize(choices) != 4 || correct < 0 || correct > 3)
            return "Each question needs a prompt, four choices and one correct answer.";
        q->key = 'A' + correct;
        for (int j = 0; j < 4; ++j) {
            if (!copy_text(q->choices[j], sizeof(q->choices[j]), cJSON_GetArrayItem(choices, j), true))
                return "Fill in each choice using up to 36 printable ASCII characters.";
            for (int k = 0; k < j; ++k)
                if (!strcasecmp(q->choices[k], q->choices[j]))
                    return "Give each choice a different answer.";
        }
    }
    char *preview = malloc(MAX_REPLY + 1);
    if (!preview)
        return "Receiver busy. Try again.";
    bool fits = reading_questions(preview, p, 99999999);
    free(preview);
    return fits ? NULL : "Shorten the questions or choices to fit one NEO transfer.";
}

const char *reading_change(cJSON *cmd)
{
    int id = integer(cmd, "id");
    if (id < 1 || id > PRACTICES)
        return "Unknown quiz number.";
    practice_t *old = &practices[id - 1];
    if (integer(cmd, "revision") != old->revision)
        return "This quiz changed. Refresh Classroom before saving.";
    practice_t next = {0};
    if (strcmp(cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(cmd, "op")), "delete-practice")) {
        const char *err = parse_practice(cmd, &next);
        if (err)
            return err;
        next.revision = old->revision;
        if (!memcmp(&next, old, sizeof(next)))
            return NULL;
        do {
            next.revision = esp_random() & 0x7fffffff;
        } while (!next.revision || next.revision == old->revision);
    } else if (!old->count)
        return "Practice already removed.";
    char key[16];
    snprintf(key, sizeof(key), "quiz%d", id);
    if (nvs_set_blob(store, key, &next, sizeof(next)) != ESP_OK || nvs_commit(store) != ESP_OK)
        return "Could not save this practice.";
    *old = next;
    return NULL;
}
