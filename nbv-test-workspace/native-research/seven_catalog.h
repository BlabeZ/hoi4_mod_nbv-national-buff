/* Included by nbx_catalog.c only for the seven-tab build. All engine
   pointers are borrowed for one query. Never hold the token lock while
   calling the variable getter, localizer or modifier total function. */
enum { NEXT = 8, OTHER = 7, ROW = 11, INLINE_LIST = 0x8000 };
extern const uint16_t *nbx_base_keys(void);
extern const int64_t *nbx_value(const void *, int64_t *, unsigned);
extern uint32_t old_property(const uint8_t *);

uint32_t nbx_property(const uint8_t *key) {
    if (key[8] != 'R' && key[8] != 'X') return old_property(key);
    const uint8_t *tags = nbx_words();
    for (unsigned kind = NAME; kind <= NEXT; ++kind, tags += 4) {
        if (FOUR(key[4],key[5],key[6],key[7]) != FOUR(tags[0],tags[1],tags[2],tags[3])) continue;
        if (kind == BOOK || (kind == NEXT && key[8] != 'X')) break;
        return SOURCE | CATALOG | INLINE_LIST | (kind << 8) | (key[8] == 'X' ? SELECTED : ROW);
    }
    return old_property(key);
}

/* Exact keys, not hashes or ordinal ranges. Mods can change registration order. */
static int built_in(const char *key) {
    const uint16_t *table = nbx_base_keys();
    unsigned low = 1, high = table[0]+1;
    while (low < high) {
        unsigned mid = (low + high)/2;
        const unsigned char *s = (const unsigned char *)table + table[mid];
        const unsigned char *p = (const unsigned char *)key;
        while (*p && *p == *s) { ++p; ++s; }
        if (*p == *s) return 1;
        if (*p < *s) high = mid;
        else low = mid+1;
    }
    return 0;
}

static unsigned topic(const char *key, size_t len) {
    unsigned group = 0;
    for (size_t start = 0; start < len;) {
        size_t end = start;
        while (end < len && key[end] != '_') ++end;
        for (const uint8_t *p = nbx_words()+4*NEXT; *p; p += 1+(*p >> 3)) {
            if (end-start != (*p >> 3)) continue;
            size_t i = 0;
            while (i < end-start && (key[start+i] | 32) == p[i+1]) ++i;
            if (i != end-start) continue;
            if (group && group != (*p & 7)) return OTHER;
            group = *p & 7;
            break;
        }
        start = end+1;
    }
    return group ? group : OTHER;
}

static unsigned domain(const Modifier *m, const Tokens *tokens, unsigned id) {
    if (m->id != id || !tokens->strings || m->token >= tokens->count) return 0;
    const uint32_t flags = m->category;
    if (flags && !(flags & ~(0x10u | 4u | 0x20000u | 0x40000u | 0x80000u))) return 0;
    const Text *token = tokens->strings + m->token;
    const char *key = data(&m->label), *name = data(token);
    if (!key || !name || token->length != m->label.length) return 0;
    for (size_t i = 0; i < token->length; ++i)
        if (!key[i] || key[i] != name[i]) return 0;
    if (key[token->length] || built_in(key)) return 0;
    if (flags != 0xffffff && flags != UINT32_MAX) {
        unsigned group = 0;
        const unsigned masks[] = {0x80|0x4000|0x8000, 0x800, 0x20, 1, 2, 0x10000};
        for (unsigned i = 0; i < 6; ++i) {
            if (!(flags & masks[i])) continue;
            if (group) return OTHER;
            group = i+1;
        }
        if (group) return group;
    }
    return topic(key, token->length);
}

/* Only a generated signed decimal goes to meta_effect. 0 terminates,
   abs(value) = 10*registry_id + tab, negative means a zero net total. */
static uint32_t next_item(const void *country, Text *out, Context *ctx,
                          const Registry *registry, const Tokens *tokens) {
    int64_t cursor = variable(ctx, FOUR('s','e','e','k'));
    unsigned id = FIRST_EXTRA, group = 0, pos = 0;
    if (cursor >= FIRST_EXTRA && cursor < 1000000) id = (unsigned)cursor+1;
    nbx_lock();
    for (; id < registry->count; ++id) {
        group = domain(registry->data+id, tokens, id);
        if (group) break;
    }
    nbx_unlock();
    if (group) {
        int64_t total = 0;
        const int64_t *n = nbx_value((const char *)country+0x5b8, &total, id);
        if (!n || !*n) out->s.local[pos++] = '-';
    }
    pos += decimal(out->s.local+pos, group ? 10*id+group : 0);
    out->s.local[pos] = 0;
    out->length = pos;
    return 0;
}

static const Modifier *resolve_item(Context *ctx, const Registry *registry,
                                    const Tokens *tokens, unsigned slot) {
    int64_t id = variable(ctx, slot == ROW ? FOUR('i','t','e','m') : FOUR('p','i','c','k'));
    if (id < FIRST_EXTRA || id >= registry->count) return NULL;
    const Modifier *m = registry->data+id;
    nbx_lock();
    unsigned group = domain(m, tokens, (unsigned)id);
    nbx_unlock();
    return group ? m : NULL;
}
