#include "diagnostics.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int64_t clock_us = 1234567;

int64_t esp_timer_get_time(void)
{
    return clock_us;
}

int main(void)
{
    diag_history_t copy;
    char out[128 + DIAG_LINES * DIAG_LINE_SIZE];
    diag_snapshot(&copy);
    assert(copy.total == 0);
    assert(diag_format(&copy, out, sizeof(out)) && strstr(out, "retained=0 overwritten=0"));

    diag_request(0, "MF gsd", 200);
    diag_request(15, "/sendfile private-password", 400);
    diag_change("private-student-name", 1);
    diag_change("file-part", 0);
    diag_change("clock", 0);
    diag_change("file-part", 1);
    diag_log(DIAG_COUNT, 0, 0, 0);
    diag_snapshot(&copy);
    assert(copy.total == 4);
    size_t n = diag_format(&copy, out, sizeof(out));
    assert(n && n == strlen(out));
    assert(strstr(out, "1.234  NEO 1 MF gsd SDTP 200\n"));
    assert(strstr(out, "NEO 16 unknown SDTP 400\n"));
    assert(strstr(out, "settings unknown failed\n"));
    assert(strstr(out, "settings file-part failed\n"));
    assert(!strstr(out, "private"));
    assert(!diag_format(&copy, out, 1));
    out[n] = '!';
    assert(!diag_format(&copy, out, n) && out[n] == '!');
    assert(diag_format(&copy, out, n + 1) == n);

    for (int i = 0; i < DIAG_COUNT; ++i)
        diag_log(i, 1, 2, 3);
    diag_snapshot(&copy);
    assert(diag_format(&copy, out, sizeof(out)));
    for (int i = 0; i < 3 * DIAG_LINES; ++i) {
        clock_us += 1000;
        diag_log(DIAG_SAVED, 2, i, 0);
    }
    // A slow download sees one consistent snapshot even after all slots wrap.
    assert(diag_format(&copy, out, sizeof(out)) && strstr(out, "MF gsd"));
    diag_snapshot(&copy);
    assert(diag_format(&copy, out, sizeof(out)));
    char expected[112];
    snprintf(expected, sizeof(expected), "retained=%d overwritten=%d\n", DIAG_LINES,
             4 + DIAG_COUNT + 2 * DIAG_LINES);
    assert(strstr(out, expected));
    const char *p = strchr(out, '\n') + 1;
    for (int i = 2 * DIAG_LINES; i < 3 * DIAG_LINES; ++i) {
        snprintf(expected, sizeof(expected), "1.%03d  NEO 2 inbox upload complete characters=%d\n",
                 235 + i, i);
        assert(!strncmp(p, expected, strlen(expected)));
        p += strlen(expected);
    }
    assert(!*p);
}
