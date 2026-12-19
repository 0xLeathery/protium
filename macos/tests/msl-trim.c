// SPDX-License-Identifier: GPL-3.0-or-later
#include "util/string_buffer.h"
#include <assert.h>
#include <stdlib.h>

static const char *mode;
static unsigned requested;

static void *
resize_text(const void *parent, void *ptr, size_t size, unsigned count)
{
    assert(ralloc_parent(ptr) == parent && size == 1 && !requested);
    requested = count;
    if (!strcmp(mode, "fail"))
        return NULL;
    if (!strcmp(mode, "move")) {
        char *copy = ralloc_size(parent, count);
        assert(copy);
        memcpy(copy, ptr, count);
        ralloc_free(ptr);
        return copy;
    }
    return reralloc_array_size(parent, ptr, size, count);
}

#define reralloc_array_size resize_text
#include "kk_trim_msl.h"
#undef reralloc_array_size

int main(int argc, char **argv)
{
    assert(argc == 2);
    mode = argv[1];
    const bool off = !strcmp(mode, "off");
    const bool keep = off || !strcmp(mode, "fail");
    const unsigned lengths[] = {0, 1, 1022, 1023, 1024, 1025, 65536, 1048577};
    size_t before = 0, after = 0;
    for (unsigned i = 0; i < sizeof(lengths) / sizeof(*lengths); i++) {
        unsigned len = lengths[i];
        char *expected = malloc(len + 1);
        assert(expected);
        for (unsigned j = 0; j < len; j++)
            expected[j] = 'a' + j % 26;
        expected[len] = 0;
        struct _mesa_string_buffer *text = _mesa_string_buffer_create(NULL, 1024);
        assert(text && _mesa_string_buffer_append_len(text, expected, len));
        char *original = text->buf;
        unsigned capacity = text->capacity;
        before += capacity;
        requested = 0;
        kk_trim_msl(text);
        assert(requested == (off || capacity == len + 1 ? 0 : len + 1));
        assert(text->length == len);
        assert(text->capacity == (keep ? capacity : len + 1));
        if (keep || !requested)
            assert(text->buf == original);
        after += text->capacity;
        assert(ralloc_parent(text->buf) == text);
        char *result = text->buf;
        ralloc_steal(NULL, result);
        ralloc_free(text);
        assert(!ralloc_parent(result) && !memcmp(result, expected, len + 1));
        ralloc_free(result);
        free(expected);
    }
    assert(keep ? before == after : before > after);
    printf("PASS %s: synthetic capacity %zu -> %zu bytes\n", mode, before, after);
}
