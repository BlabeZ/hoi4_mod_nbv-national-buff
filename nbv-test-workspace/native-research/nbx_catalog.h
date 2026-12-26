#pragma once
#include <stdint.h>
#include <stddef.h>

/* Longest playset key observed so far is a 93-byte airframe design cost. */
#define NBX_ALIAS_LIMIT 96

typedef struct {
    union { char local[16]; const char *heap; char *owned; } s;
    uint64_t length, capacity;
} Text;

typedef struct {
    Text label, postfix, suffix;
    uint32_t style, category, extra, id, token, precision;
} Modifier;

typedef struct {
    const Modifier *data;
    uint32_t reserved, count;
} Registry;

typedef struct {
    uint8_t ready;
    uint8_t padding[3];
    uint32_t count;
    uint8_t reserved[40];
    const Text *strings;
} Tokens;

typedef void (*ReadVar)(void *, int64_t *, const Text *);
typedef struct { ReadVar *methods; } Context;

_Static_assert(sizeof(Text) == 32 && sizeof(Modifier) == 120, "MSVC layout");
_Static_assert(offsetof(Modifier, id) == 0x6c && offsetof(Modifier, token) == 0x70, "modifier");
_Static_assert(offsetof(Tokens, strings) == 0x30 && offsetof(Registry, count) == 12, "registry");

extern void nbx_lock(void);
extern void nbx_unlock(void);
extern const char *nbx_lookup(const char *, unsigned);
extern Text *nbx_translate(Text *, const char *, void *, int);
extern Text *nbx_copy(Text *, const Text *);
extern const uint8_t *nbx_words(void);

enum {
    SOURCE = 0x40000000, PAGE = 0x20000000, STAT = 0x10000000,
    TOTAL = 0x08000000, CATALOG = 0x04000000,
    FIRST_EXTRA = 666, PAGE_SIZE = 10, SELECTED = 10,
    NAME = 1, CODE, CALC, LIVE, LINES, COUNTER, BOOK
};
