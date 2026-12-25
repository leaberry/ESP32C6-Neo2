#pragma once

#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>

#define MAX_TEXT 102400
#define FILE_FRAGMENT 94
#define MAX_DOCUMENT_WIRE (2 * MAX_TEXT + 1100)

typedef struct {
    FILE *file;
    unsigned length, escaped, sent, pos, total;
    char prefix[96];
    unsigned header;
    int pending;
} download_t;

typedef struct {
    FILE *file;
    unsigned expected, pos, count;
    bool escape;
} upload_t;

bool start_download(download_t *d, FILE *file, unsigned length, unsigned escaped, int ri);
int next_fragment(download_t *d, uint8_t transfer, uint8_t *out);
int accept_document(upload_t *u, const uint8_t *data, size_t n);
