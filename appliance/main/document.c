#include "document.h"
#include <string.h>

// Lengths on the wire include SDML escapes, while AlphaWord counts the
// decoded bytes. Each direction can stop in the middle of an escape.
bool start_download(download_t *d, FILE *file, unsigned length, unsigned escaped, int ri)
{
    if (!file || !length || length > MAX_TEXT || escaped < length || escaped > 2 * length)
        return false;
    *d = (download_t){.file = file, .length = length, .escaped = escaped};
    const char open[] = "{nf{bd\\ ";
    d->header = snprintf(d->prefix, sizeof(d->prefix),
                         "SDTP/1.0 1200\r\nri:%d\r\ncl:%u\r\n\r\n%s", ri,
                         (unsigned)(sizeof(open) - 1 + escaped + 2), open);
    d->total = d->header + escaped + 2;
    return d->header < sizeof(d->prefix);
}

static int next_byte(download_t *d)
{
    if (d->pos < d->header)
        return d->prefix[d->pos];
    if (d->pos >= d->total - 2) {
        if (d->sent != d->length || d->pending || fgetc(d->file) != EOF || ferror(d->file))
            return EOF;
        return '}';
    }
    if (d->pending) {
        int ch = d->pending;
        d->pending = 0;
        return ch;
    }
    int ch = fgetc(d->file);
    if (ch <= 0 || ++d->sent > d->length)
        return EOF;
    if (strchr("{}\\", ch)) {
        d->pending = ch;
        return '\\';
    }
    return ch;
}

int next_fragment(download_t *d, uint8_t transfer, uint8_t *out)
{
    unsigned pos = d->pos;
    if (pos >= d->total)
        return 0;
    unsigned n = d->total - pos;
    if (n > FILE_FRAGMENT)
        n = FILE_FRAGMENT;
    uint8_t header[8] = {0x18, 70, (!pos ? 2 : 0) | (pos + n == d->total),
                         0, transfer, pos, pos >> 8, pos >> 16};
    uint8_t sum = 0;
    for (unsigned i = 0; i < 8; ++i)
        sum += header[i];
    header[3] = sum;
    memcpy(out, header, 8);
    for (unsigned i = 0; i < n; ++i) {
        int ch = next_byte(d);
        if (ch == EOF)
            return -1;
        out[8 + i] = ch;
        d->pos++;
    }
    return n + 8;
}

// Preserve each original NEO byte as its corresponding JSON code point.
// A null stream validates a retry without writing a second inbox copy.
int accept_document(upload_t *u, const uint8_t *data, size_t n)
{
    static const char open[] = "{nf\\i 1{nm\\ File}{bd\\ ";
    if (u->expected < sizeof(open) + 1 || u->expected > 2 * MAX_TEXT + sizeof(open) + 1 ||
        u->pos + n > u->expected)
        return 400;
    for (size_t i = 0; i < n; i++, u->pos++) {
        uint8_t ch = data[i];
        if (!ch)
            return 400;
        if (u->pos < sizeof(open) - 1) {
            if (ch != open[u->pos])
                return 400;
            continue;
        }
        if (u->pos >= u->expected - 2) {
            if (ch != '}' || u->escape)
                return 400;
            continue;
        }
        if (u->escape) {
            if (!strchr("{}\\", ch))
                return 400;
            u->escape = false;
        } else if (ch == '\\') {
            u->escape = true;
            continue;
        } else if (ch == '{' || ch == '}')
            return 400;
        if (++u->count > MAX_TEXT)
            return 413;
        if (!u->file)
            continue;
        if (ch == '\\' || ch == '"')
            fputc('\\', u->file);
        if (ch == '\r')
            fputs("\\r", u->file);
        else if (ch < 32)
            fprintf(u->file, "\\u%04x", ch);
        else if (ch < 128)
            fputc(ch, u->file);
        else {
            fputc(0xc0 | (ch >> 6), u->file);
            fputc(0x80 | (ch & 63), u->file);
        }
        if (ferror(u->file))
            return 503;
    }
    return 0;
}
