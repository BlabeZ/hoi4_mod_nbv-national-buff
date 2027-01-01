/* Offline domain and filter test. No client, game data or engine calls. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define NBX_SEVEN
#include "nbx_catalog.c"

static unsigned locked;
static int64_t seek, item, amount;
static Modifier table[12000];
static Text names[12000];
static char keys[12000][256];
static unsigned char mock_country[0x5b8+8];

static void read_var(void *self, int64_t *out, const Text *key) {
    assert(!locked && self && key->length == 8);
    const char *s = key->s.local;
    assert(!strcmp(s,"nbx_seek") || !strcmp(s,"nbx_item") || !strcmp(s,"nbx_pick"));
    *out = (!strcmp(s,"nbx_seek") ? seek : item)*100000;
}
void nbx_lock(void) { assert(!locked); locked = 1; }
void nbx_unlock(void) { assert(locked); locked = 0; }
const int64_t *nbx_value(const void *p, int64_t *out, unsigned id) {
    assert(!locked && p == mock_country + 0x5b8);
    amount = id % 2 ? -1 : 0;
    *out = amount;
    return out;
}
uint32_t old_property(const uint8_t *key) { (void)key; return UINT32_MAX; }
Text *nbx_copy(Text *out, const Text *src) { *out = *src; return out; }
const char *nbx_lookup(const char *s, unsigned n) { (void)n; return s; }
Text *nbx_translate(Text *t, const char *s, void *q, int n) {
    (void)s; (void)q; (void)n; return t;
}

int main(void) {
    unsigned count = FIRST_EXTRA, mask;
    while (scanf("%u", &mask) == 1) {
        assert(count < 12000 && scanf("%255s", keys[count]) == 1);
        size_t len = strlen(keys[count]);
        Text key = {.length=len, .capacity=15};
        if (len > 15) { key.s.heap = keys[count]; key.capacity = len; }
        else memcpy(key.s.local, keys[count], len+1);
        names[count] = key;
        table[count] = (Modifier){.id=count,.token=count,.label=key,.category=mask};
        ++count;
    }
    Registry registry = {table, 0, count};
    Tokens tokens = {.ready=1, .count=count, .strings=names};
    ReadVar methods[5] = {[4]=read_var};
    Context ctx = {methods};
    const char *queries[] = {"NBVXNextX","NBVXCodeR","NBVXCodeX","NBVXCalcR","NBVXLiveX"};
    for (;;) {
        for (unsigned i=0; i<5; ++i) {
            Text out = {.capacity=15};
            uint32_t request = nbx_property((const uint8_t *)queries[i]);
            assert(request != UINT32_MAX && (request & INLINE_LIST));
            uint32_t result = nbx_select(mock_country,&out,request,&ctx,&registry,&tokens);
            assert(!locked);
            if (i == 0) {
                assert(!result && out.length > 0 && out.length < 16);
                int packed = atoi(out.s.local);
                if (!packed) return 0;
                assert((packed < 0) == (amount == 0));
                item = abs(packed)/10;
                assert(item > seek && item < count);
                seek = item;
                printf("%d %s\n",abs(packed)%10,keys[item]);
            } else if (i <= 2) {
                assert(!result && !strcmp(data(&out),keys[item]));
            } else {
                assert(result == (SOURCE | (unsigned)item | (i == 3 ? TOTAL : 0)));
            }
        }
    }
}
