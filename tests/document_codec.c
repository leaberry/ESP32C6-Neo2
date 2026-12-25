/* Exercise the production codec on a host with binary stdin and stdout. */
#include "document.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    assert(argc == 2);
    if (!strcmp(argv[1], "send")) {
        unsigned length = 0, escaped = 0;
        FILE *file = tmpfile();
        assert(file);
        int c;
        while ((c = getchar()) != EOF) {
            length++;
            escaped += strchr("{}\\", c) ? 2 : 1;
            assert(fputc(c, file) != EOF);
        }
        rewind(file);
        download_t d;
        if (!start_download(&d, file, length, escaped, 65535))
            return 1;
        uint8_t buffer[FILE_FRAGMENT + 8];
        int n;
        while ((n = next_fragment(&d, 91, buffer)) > 0) {
            putchar(n);
            assert(fwrite(buffer, 1, n, stdout) == (size_t)n);
        }
        fclose(file);
        return n != 0;
    }
    upload_t u = {.file = stdout, .expected = atoi(argv[1])};
    uint8_t buf[FILE_FRAGMENT];
    size_t n;
    fputs("{\"text\":\"", stdout);
    while ((n = fread(buf, 1, sizeof(buf), stdin)) != 0)
        if (accept_document(&u, buf, n))
            return 1;
    if (u.pos != u.expected || u.escape)
        return 1;
    fputs("\"}", stdout);
    return 0;
}
