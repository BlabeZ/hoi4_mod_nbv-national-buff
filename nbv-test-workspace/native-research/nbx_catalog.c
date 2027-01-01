/* Extra registry view for 1.20.2.1. Freestanding, no imports or saved state.
   The UI supplies only a category, a page and a row. Never cache an engine
   pointer or write to a country. The original four queries still render data. */
#include "nbx_catalog.h"

#define FOUR(a,b,c,d) ((uint32_t)(a) | ((uint32_t)(b)<<8) | ((uint32_t)(c)<<16) | ((uint32_t)(d)<<24))

#ifndef NBX_SEVEN
/* Entry has already checked length == 9 and the NBVX prefix. */
uint32_t nbx_property(const uint8_t *key) {
    const uint32_t mode = FOUR(key[4],key[5],key[6],key[7]);
    unsigned slot = key[8] == 'X' ? SELECTED : (unsigned)(key[8] - '0');
    if (slot >= PAGE_SIZE && key[8] != 'X') return UINT32_MAX;
    const uint8_t *names = nbx_words();
    for (unsigned kind = NAME; kind <= BOOK; ++kind) {
        const uint8_t *p = names + (kind - NAME) * 4;
        if (mode == FOUR(p[0],p[1],p[2],p[3]))
            return SOURCE | CATALOG | (kind << 8) | slot;
    }
    return UINT32_MAX;
}

#endif
/* Exactly eight ASCII characters per variable, inline in the game's Text. */
static int64_t variable(Context *ctx, uint32_t tail) {
    if (!ctx || !ctx->methods || !ctx->methods[4]) return 0;
    Text name;
    name.s.heap = (const char *)(uintptr_t)(((uint64_t)tail << 32) | FOUR('n','b','x','_'));
    name.s.local[8] = 0;
    name.length = 8;
    name.capacity = 15;
    int64_t scaled = 0;
    ctx->methods[4](ctx, &scaled, &name);
    return scaled / 100000;
}

static const char *data(const Text *t) {
    if (!t->length || t->length > 255 || t->length > t->capacity) return NULL;
    return t->capacity > 15 ? t->s.heap : t->s.local;
}

#ifndef NBX_SEVEN
static unsigned inferred(const char *key, size_t len) {
    const uint8_t *terms = nbx_words() + 4 * BOOK;
    unsigned result = 1;
    for (size_t start = 0; start < len;) {
        size_t end = start;
        while (end < len && key[end] != '_') ++end;
        unsigned initial = (key[start] | 32) - 'a';
        if (initial >= 26) { start = end + 1; continue; }
        unsigned offset = terms[initial*2] | ((unsigned)terms[initial*2+1] << 8);
        /* The index already matched the first letter. Its byte carries
           the full length and group. The remaining bytes are the suffix. */
        for (const uint8_t *t = terms+offset; *t; t += *t >> 3) {
            unsigned length = *t >> 3;
            if (end - start != length) continue;
            size_t n = 1;
            while (n < length && (key[start+n] | 32) == t[n]) ++n;
            if (n == length) {
                unsigned group = *t & 7;
                if (result != 1 && result != group) return 1; /* mixed subjects */
                result = group;
                break;
            }
        }
        start = end + 1;
    }
    return result;
}

/* Only consider definition-style names, where the localization key is
   the script key. Dynamically generated equipment/terrain variants often
   have another label. Exclude state/leader-only rows from country totals. */
static int eligible(const Modifier *m, const Tokens *tokens, unsigned id, unsigned category) {
    if (m->id != id || m->token >= tokens->count) return 0;
    uint32_t flags = m->category;
    if (flags && !(flags & ~(0x10u | 4u | 0x20000u | 0x40000u | 0x80000u))) return 0;
    const Text *token = tokens->strings + m->token;
    if (token->length != m->label.length) return 0;
    const char *a = data(token), *b = data(&m->label);
    if (!a || !b) return 0;
    for (size_t j = 0; j < token->length; ++j) {
        if (a[j] != b[j] || !a[j]) return 0;
    }
    if (b[token->length] != 0) return 0;
    /* Length-prefixed keys after the alphabet index already have fixed rows. */
    for (const uint8_t *s = nbx_words()+4*BOOK+52; *s; s += 1+*s) {
        if (*s != token->length) continue;
        size_t j = 0;
        while (j < *s && a[j] == s[j+1]) ++j;
        if (j == *s) return 0;
    }
    if (category) {
        unsigned group = 0;
        if (flags != 0xffffff && flags != UINT32_MAX) {
            if (flags & 0x10000) group = 6;
            else if (flags & 1) group = 4;
            else if (flags & 2) group = 5;
            else if (flags & 0x20) group = 3;
            else if (flags & 0x800) group = 2;
            else if (flags & (0x80 | 0x4000 | 0x8000)) group = 1;
        }
        if (!group) group = inferred(a, token->length);
        if (group != category) return 0;
    }
    return 1;
}

#endif
static unsigned decimal(char *out, unsigned n) {
    char digits[10];
    unsigned count = 0;
    do {
        digits[count++] = (char)('0' + n % 10);
        n /= 10;
    } while (n);
    for (unsigned j = 0; j < count; ++j) out[j] = digits[count-1-j];
    return count;
}

#ifdef NBX_SEVEN
#include "seven_catalog.h"
#else
/* Read the same saved integer used by the ordinary list. Pass a borrowed
   name to the variable getter, never a saved pointer or a new allocation. */
int64_t nbx_snapshot(Context *ctx, unsigned metric) {
    uint64_t words[3];
    words[0] = UINT64_C(0x70616e735f76626e); /* nbv_snap */
    words[1] = UINT64_C(0x746f745f746f6873); /* shot_tot */
    words[2] = 0x5f6c61;                   /* al_ */
    char *key = (char *)words;
    Text name;
    name.s.heap = key;
    name.length = 19 + decimal(key+19, metric);
    name.capacity = sizeof words - 1;
    int64_t scaled = 0;
    ctx->methods[4](ctx, &scaled, &name);
    return scaled;
}

static uint32_t book(Text *out, unsigned page, unsigned pages) {
    /* The registry is bounded to one million records. 6 + 3 + 6 fits. */
    char *s = out->s.local;
    unsigned i = decimal(s, pages ? page+1 : 0);
    s[i++] = ' ';
    s[i++] = '/';
    s[i++] = ' ';
    i += decimal(s+i, pages);
    s[i] = 0;
    out->length = i;
    return 0;
}

#endif
/* Return a resolved original query, or zero if the text was supplied here.
   Each visible slot is resolved from the live registry in its original order.
   A regular forward page stops as soon as that slot has been found. */
uint32_t nbx_select(const void *country, Text *out, uint32_t request, Context *ctx,
                    const Registry *registry, const Tokens *tokens) {
    unsigned mode = (request >> 8) & 255;
    unsigned slot = request & 255;
    if (!country || !registry || !tokens || !tokens->ready ||
        !registry->data || registry->count > 1000000 || out->capacity != 15 || out->length) return 0;
#ifdef NBX_SEVEN
    mode &= 127;
    if (mode == NEXT) return next_item(country, out, ctx, registry, tokens);
    const Modifier *found = resolve_item(ctx, registry, tokens, slot);
#else
    int64_t page = variable(ctx, FOUR('p','a','g','e'));
    int64_t group = variable(ctx, FOUR('k','i','n','d'));
    if (group < 0 || group > 6) group = 0;
    if (slot == SELECTED && mode != BOOK) {
        int64_t n = variable(ctx, FOUR('s','l','o','t'));
        if (n < 0 || n >= PAGE_SIZE) return 0;
        slot = (unsigned)n;
    }
    if (mode != BOOK && slot >= PAGE_SIZE) return 0;
    const Modifier *found = NULL;
    unsigned pages = 0;
    nbx_lock();
    if (tokens->strings && tokens->count) {
        for (unsigned pass = 0; pass < 2; ++pass) {
            unsigned count = 0;
            for (unsigned id = FIRST_EXTRA; id < registry->count; ++id) {
                const Modifier *m = registry->data + id;
                if (!eligible(m, tokens, id, (unsigned)group)) continue;
                if (mode != BOOK && count == page * PAGE_SIZE + slot) {
                    found = m;
                    break;
                }
                /* A single click on Previous from 0 is the final page.
                   Keep its candidate row locally for this call only. */
                if (mode != BOOK && page == -1) {
                    if (count % PAGE_SIZE == 0) found = NULL;
                    if (count % PAGE_SIZE == slot) found = m;
                }
                ++count;
            }
            if (found || (mode != BOOK && page == -1)) break;
            pages = (count + PAGE_SIZE - 1) / PAGE_SIZE;
            if (!pages || (page >= 0 && page < pages)) break;
            page %= pages;
            if (page < 0) page += pages;
            if (mode == BOOK) break;
        }
    }
    nbx_unlock();
    if (mode == BOOK) return book(out, (unsigned)page, pages);
#endif
    if (!found) return 0;
    if (mode == NAME) {
        const char *key = data(&found->label);
        /* nbf_ is a small allowlist of plain titles for labels that cannot
           render in a list (e.g. script expressions or missing icons).
           All other active translations outrank nbw_ fallback names.
           Translate only once. The source key and its registry stay intact. */
        unsigned n = (unsigned)found->label.length;
        char local[4 + NBX_ALIAS_LIMIT + 1];
        if (n <= NBX_ALIAS_LIMIT) {
            local[0] = 'n'; local[1] = 'b'; local[2] = 'f'; local[3] = '_';
            for (unsigned i = 0; i <= n; ++i) local[4+i] = key[i];
            if (nbx_lookup(local, n+4)) {
                key = local;
            } else if (!nbx_lookup(key, n)) {
                local[2] = 'w';
                if (nbx_lookup(local, n+4)) key = local;
            }
        }
        nbx_translate(out, key, NULL, 0);
        /* A tooltip label may start with a line break (e.g. the two CW
           restrictions). A list row only renders the first line. Flatten
           the returned copy, never the dictionary or the registry key. */
        char *title = out->capacity > 15 ? out->s.owned : out->s.local;
        for (size_t i = 0; i < out->length; ++i) {
            /* Translated text uses 0x11 + a color code. The list font only
               guarantees common colors. Reset other codes before they can
               flood the error log every frame. Leave inline icons intact. */
            if (title[i] == 0x11 && i + 1 < out->length) {
                char c = title[++i];
                if (c != 'G' && c != 'R' && c != 'Y' && c != 'W') title[i] = '!';
                continue;
            }
            if (title[i] == '\\' && i + 1 < out->length && title[i+1] == 'n') {
                title[i++] = ' ';
            } else if (title[i] != '\n' && title[i] != '\r') {
                continue;
            }
            title[i] = ' ';
        }
        return 0;
    }
    if (mode == CODE) {
        nbx_copy(out, &found->label);
        return 0;
    }
    /* CALC, LIVE, LINES and COUNTER select one of four three-bit flags.
       Keep their table in an immediate value, without a data relocation. */
    _Static_assert(LIVE == CALC + 1 && LINES == CALC + 2 && COUNTER == CALC + 3,
                   "Update the packed query flags if property order changes");
    _Static_assert(((TOTAL | PAGE | STAT) & ~(7u << 27)) == 0, "Unexpected query flags");
    if (mode < CALC || mode > COUNTER) return 0;
    const unsigned flags = (TOTAL >> 27) | ((PAGE >> 27) << 8) | ((STAT >> 27) << 12);
    unsigned selected = (flags >> (4 * (mode - CALC))) & 7;
    return SOURCE | found->id | (selected << 27);
}
