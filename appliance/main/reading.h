#pragma once

#include "site.h"

#define PRACTICES 8
#define QUESTIONS 5

typedef struct {
    char prompt[81], choices[4][37], key;
} question_t;

typedef struct {
    int revision;
    char title[33], author[25], file[17];
    uint8_t count, pass, published;
    question_t questions[QUESTIONS];
} practice_t;

void reading_init(void);
void reading_state(cJSON *out);
const char *reading_change(cJSON *cmd);
const practice_t *reading_lookup(int number);
bool reading_questions(char *body, const practice_t *p, int session);
void reading_title(char *out, size_t capacity, const practice_t *p, int number, bool confirm);
