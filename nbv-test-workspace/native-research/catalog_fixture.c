/* Standalone offline contract test. No game, Steam client or Workshop code is run. */
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "nbx_catalog.h"

#define MAX_ROWS 12000
#define BASE 528
#define FIXED 100000
#define PRECISION 0x4e425605
static Modifier table[MAX_ROWS];
static Text keys[MAX_ROWS];
static char names[MAX_ROWS][256], rendered[8192];
static int bucket[MAX_ROWS], held, calls, read_saved;
static unsigned stable_id[BASE+1];
static uint32_t last;
static int64_t kind, page, slot, cursor, saved;
static unsigned metric;
static const char *lines = "first +1\nsecond -1\n";
static struct { unsigned char pad[0x5b8]; int64_t amount; } country;
Registry modifiers = {table, 0, FIRST_EXTRA};
Tokens test_tokens = {.ready=1, .count=FIRST_EXTRA, .strings=keys};

extern uint32_t resolve(const Text *);
extern Text *render(void *, Text *, uint32_t, Context *);

static const char *chars(const Text *s) { return s->capacity > 15 ? s->s.heap : s->s.local; }

static Text make(const char *s) {
    Text t = { .length = strlen(s), .capacity = 15 };
    if (t.length <= 15) memcpy(t.s.local, s, t.length + 1);
    else {
        t.s.heap = s;
        t.capacity = t.length;
    }
    return t;
}

static Text *put(Text *out, const char *s) {
    assert(!held && out->capacity == 15 && out->length == 0);
    assert(strlen(s) < sizeof rendered);
    strcpy(rendered, s);
    *out = make(rendered);
    return out;
}

static void read_var(void *self, int64_t *out, const Text *key) {
    assert(self && !held && strlen(chars(key)) == key->length);
    const char *name = chars(key);
    if (key->length != 8) {
        char expected[32];
        snprintf(expected,sizeof expected,"nbv_snapshot_total_%u",metric);
        assert(!strcmp(name,expected) && key->length <= key->capacity);
        *out = saved;
        read_saved = 1;
        return;
    }
    if (!strcmp(name, "nbx_kind")) *out = kind;
    else if (!strcmp(name, "nbx_page")) *out = page;
    else if (!strcmp(name, "nbx_slot")) *out = slot;
    else { assert(!strcmp(name, "nbl_page")); *out = cursor; }
}
static ReadVar methods[5] = { [4] = read_var };
static Context ctx = { methods };
void nbx_lock(void) { assert(!held); held = 1; }
void nbx_unlock(void) { assert(held); held = 0; }
void read_begin(void *lock) { assert(lock == (char *)&test_tokens+40); nbx_lock(); }
void read_end(void *lock) { assert(lock == (char *)&test_tokens+40); nbx_unlock(); }
Text *nbx_copy(Text *out, const Text *in) { return put(out, chars(in)); }
const char *nbx_lookup(const char *s, unsigned length) {
    assert(!held && strlen(s) == length);
    if (!strcmp(s, "short_name")) return "\nShort";
    if (!strcmp(s, "long_name")) return "\r\nCannot call\nor join allies";
    if (!strcmp(s, "escaped")) return "\\nNo\\nvolunteers\\";
    if (!strcmp(s, "color")) return "\021wGain\021!\021eX\021S";
    if (!strcmp(s, "icons")) return "\023GFX_test \021GYes\021RNo\021Ywhy\021W\021!";
    if (!strcmp(s, "nbf_MEX_ds_intern_radicalism_monthly")) return "Plain label";
    if (!strcmp(s, "nbf_slot_1_drift") || !strcmp(s, "nbf_slot_4_drift") ||
        !strcmp(s, "nbw_slot_5_drift") || !strcmp(s, "nbw_plain_1_other")) return "Slot";
    if (!strcmp(s, "nbw_no_label_cost_factor") || !strcmp(s, "nbw_has_label") ||
        (length >= 4+93 && !strncmp(s, "nbw_no_label", 12)))
        return "Private fallback";
    if (!strncmp(s, "nbf_", 4) || !strncmp(s, "nbw_", 4) || !strncmp(s, "no_label", 8)) return NULL;
    return "Local name";
}
Text *nbx_translate(Text *out, const char *s, void *a, int b) {
    assert(!held && !a && !b);
    const char *name = nbx_lookup(s, (unsigned)strlen(s));
    return put(out, name ? name : s);
}
Text *properties(void *c, Text *out, uint32_t id) {
    assert(c == &country && id == 7);
    return put(out, "ordinary");
}
Text *describe(void *group, Text *out, uint32_t id, int scale, int precision, int depth,
               uintptr_t a, uintptr_t b, uintptr_t c, uintptr_t d) {
    assert(group == &country.amount && id < modifiers.count && scale == FIXED);
    assert(precision == PRECISION && depth == -1 && !(a|b|c|d));
    last = id;
    return put(out, lines);
}
int64_t *value(void *group, int64_t *out, uint32_t id) {
    assert(group == &country.amount && id < modifiers.count && !held);
    *out = country.amount;
    last = id;
    return out;
}
Text *format_value(void *group, Text *out, uint32_t id, int64_t amount,
                   int precision, uintptr_t sign, uintptr_t extra) {
    assert(group == &country.amount && precision == PRECISION && sign == 1 && !extra);
    if (read_saved) {
        assert(last == 0 && amount == saved);
        last = id;
        read_saved = 0;
    } else assert(last == id);
    char temp[48];
    snprintf(temp, sizeof temp, "%+" PRId64, amount);
    return put(out, temp);
}
static const char *query(const char *prop) {
    static Text result;
    Text t = make(prop);
    uint32_t code = resolve(&t);
    assert(code != UINT32_MAX && !held);
    result = make("");
    last = 0;
    ++calls;
    assert(render(&country, &result, code, &ctx) == &result);
    assert(result.length == strlen(chars(&result)) && !held && !read_saved);
    return chars(&result);
}
static void entry(unsigned id, unsigned flags, int group, const char *key) {
    assert(id < MAX_ROWS && strlen(key) <= 255);
    strcpy(names[id],key);
    keys[id] = make(names[id]);
    table[id] = (Modifier){.id=id,.category=flags,.token=id,.label=keys[id]};
    bucket[id] = group;
    if (id >= modifiers.count) test_tokens.count = modifiers.count = id + 1;
}
static void base_test(void) {
    Text t = make("ordinary");
    assert(resolve(&t)==UINT32_MAX);
    t = make("");
    assert(render(&country,&t,7,&ctx)==&t && !strcmp(chars(&t),"ordinary"));
    char prop[300];
    for (unsigned id=1; id<=BASE; ++id) {
        snprintf(prop,sizeof prop,"NBVLive_%s",names[id]);
        assert(!strcmp(query(prop),"first +1\nsecond -1") && last==id);
        snprintf(prop,sizeof prop,"NBVCalc_%s",names[id]);
        assert(!strcmp(query(prop),"+0") && last==id);
        snprintf(prop,sizeof prop,"NBVPage_%s",names[id]);
        assert(!strcmp(query(prop),"first +1\nsecond -1") && last==id);
        snprintf(prop,sizeof prop,"NBVStat_%s",names[id]);
        assert(!strcmp(query(prop),"1 / 1") && last==id);
        metric=stable_id[id];
        saved=-345678;
        snprintf(prop,sizeof prop,"NBVH%03u_%s",metric,names[id]);
        assert(!strcmp(query(prop),"-345678") && last==id && !country.amount);
    }
    assert(!strcmp(query("NBVLive_unused"),"?"));
    assert(!strcmp(query("NBVH047_missing"),"?") && !last);
    assert(!strcmp(query("NBVXBookX"),"0 / 0"));
    assert(!*query("NBVXName0"));
    const char *bad[]={"NBVXStat:", "NBVXElse0", "NBVXNameA", "NBVXNam", "NBVXCalcXX",
                       "NBVH000_x", "NBVH5b0_x", "NBVH111Yx", "NBVH003_"};
    for (size_t n=0; n<sizeof bad/sizeof *bad; ++n) {
        Text q=make(bad[n]);
        assert(resolve(&q)==UINT32_MAX);
    }
}

static void list_test(void) {
    unsigned ids[MAX_ROWS];
    char expected[48], prop[32];
    for (int k=0;k<=6;++k) {
        kind = k*FIXED;
        unsigned count=0;
        for (unsigned id=FIRST_EXTRA;id<modifiers.count;++id)
            if (bucket[id] && (!k || bucket[id]==k)) ids[count++]=id;
        int pages=(int)((count+9)/10);
        for (int p=-10;p<=pages+10;++p) {
            int n=pages ? ((p%pages)+pages)%pages : 0;
            page=p*FIXED;
            snprintf(expected,sizeof expected,"%d / %d", pages?n+1:0,pages);
            assert(!strcmp(query("NBVXBookX"),expected));
            for (int row=0;row<10;++row) {
                slot=row*FIXED;
                unsigned index=n*10+row;
                snprintf(prop,sizeof prop,"NBVXCode%d",row);
                if (index>=count) {
                    assert(!*query(prop) && !*query("NBVXCalcX") && !last);
                    continue;
                }
                unsigned id=ids[index];
                assert(!strcmp(query(prop),names[id]));
                assert(!strcmp(query("NBVXCodeX"),names[id]));
                const char *title = strncmp(names[id],"no_label",8) ? "Local name" : names[id];
                if (!strcmp(names[id],"MEX_ds_intern_radicalism_monthly")) title = "Plain label";
                assert(!strcmp(query("NBVXNameX"),title));
                assert(!strcmp(query("NBVXLiveX"),"first +1\nsecond -1") && last==id);
                assert(!strcmp(query("NBVXCalcX"),"+0") && last==id);
                assert(!strcmp(query("NBVXPageX"),"first +1\nsecond -1") && last==id);
                assert(!strcmp(query("NBVXStatX"),"1 / 1") && last==id);
            }
        }
    }
}
static void edge_test(void) {
    modifiers.count=test_tokens.count=FIRST_EXTRA;
    kind=page=slot=0;
    entry(FIRST_EXTRA,8,1,"no_label");
    char longest[256];
    memset(longest,'z',255); longest[255]=0;
    entry(FIRST_EXTRA+1,8,1,longest);
    entry(FIRST_EXTRA+2,8,0,"not_definition");
    table[FIRST_EXTRA+2].label=make("different");
    entry(FIRST_EXTRA+3,8,0,"wrong_id");
    table[FIRST_EXTRA+3].id=1;
    entry(FIRST_EXTRA+4,8,0,"bad_token");
    table[FIRST_EXTRA+4].token=UINT32_MAX;
    assert(!strcmp(query("NBVXName0"),"no_label"));
    entry(FIRST_EXTRA,8,1,"no_label_cost_factor");
    assert(!strcmp(query("NBVXName0"),"Private fallback"));
    assert(!strcmp(query("NBVXCode0"),"no_label_cost_factor"));
    entry(FIRST_EXTRA,8,1,"has_label");
    assert(!strcmp(query("NBVXName0"),"Local name"));
    entry(FIRST_EXTRA,8,1,"MEX_ds_intern_radicalism_monthly");
    assert(!strcmp(query("NBVXName0"),"Plain label"));
    assert(!strcmp(query("NBVXCode0"),"MEX_ds_intern_radicalism_monthly"));
    entry(FIRST_EXTRA,8,1,"MEX_unrelated");
    assert(!strcmp(query("NBVXName0"),"Local name"));
    entry(FIRST_EXTRA,8,1,"slot_1_drift");
    assert(!strcmp(query("NBVXName0"),"Slot") && !strcmp(query("NBVXCode0"),"slot_1_drift"));
    entry(FIRST_EXTRA,8,1,"slot_4_drift");
    assert(!strcmp(query("NBVXName0"),"Slot"));
    entry(FIRST_EXTRA,8,1,"unknown_2_drift");
    assert(!strcmp(query("NBVXName0"),"Local name"));
    entry(FIRST_EXTRA,8,1,"slot_5_drift");
    assert(!strcmp(query("NBVXName0"),"Local name"));
    entry(FIRST_EXTRA,8,1,"plain_1_other");
    assert(!strcmp(query("NBVXName0"),"Local name"));
    for (unsigned n = 93; n <= NBX_ALIAS_LIMIT+1; ++n) {
        char key[NBX_ALIAS_LIMIT+2];
        memset(key, 'q', n);
        memcpy(key, "no_label", 8);
        key[n] = 0;
        entry(FIRST_EXTRA,8,1,key);
        assert(!strcmp(query("NBVXName0"), n <= NBX_ALIAS_LIMIT ? "Private fallback" : key));
        assert(!strcmp(query("NBVXCode0"), key));
    }
    entry(FIRST_EXTRA,8,1,"short_name");
    assert(!strcmp(query("NBVXName0")," Short"));
    entry(FIRST_EXTRA,8,1,"long_name");
    assert(!strcmp(query("NBVXName0"),"  Cannot call or join allies"));
    assert(!strcmp(query("NBVXNameX"),"  Cannot call or join allies"));
    assert(!strcmp(query("NBVXCode0"),"long_name"));
    entry(FIRST_EXTRA,8,1,"escaped");
    assert(!strcmp(query("NBVXName0"),"  No  volunteers\\"));
    entry(FIRST_EXTRA,8,1,"color");
    assert(!strcmp(query("NBVXName0"),"\021!Gain\021!\021!X\021!"));
    assert(!strcmp(query("NBVXCode0"),"color"));
    entry(FIRST_EXTRA,8,1,"icons");
    assert(!strcmp(query("NBVXNameX"),"\023GFX_test \021GYes\021RNo\021Ywhy\021W\021!"));
    entry(FIRST_EXTRA,8,1,"no_label");
    assert(!strcmp(query("NBVXCode1"),longest));
    assert(!*query("NBVXCode2"));
    country.amount=-712345;
    assert(!strcmp(query("NBVXCalc0"),"-712345"));
    saved=0;
    metric=999;
    assert(!strcmp(query("NBVH999_no_label"),"+0") && last==FIRST_EXTRA);
    saved=1222000;
    assert(!strcmp(query("NBVH999_no_label"),"+1222000") && last==FIRST_EXTRA);
    Context empty = {NULL};
    Text q=make("NBVH999_no_label");
    Text out=make("");
    assert(render(&country,&out,resolve(&q),&empty)==&out && !strcmp(chars(&out),"?"));
    lines="one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\nnine\nten\n十一\n十二\n";
    cursor=-FIXED;
    assert(!strcmp(query("NBVXPageX"),"十一\n十二"));
    assert(!strcmp(query("NBVXStatX"),"3 / 3"));
    cursor=4*FIXED;
    assert(!strcmp(query("NBVXPageX"),"six\nseven\neight\nnine\nten"));
    lines="";
    assert(!strcmp(query("NBVXPageX"),"—"));
    assert(!strcmp(query("NBVXStatX"),"1 / 1"));
    page=INT64_MIN;
    assert(!strcmp(query("NBVXBookX"),"1 / 1"));
    slot=10*FIXED;
    assert(!*query("NBVXCodeX"));
    test_tokens.ready=0;
    assert(!*query("NBVXCode0"));
    assert(!strcmp(query("NBVLive_none"),"?"));
}

/* Wall time inside this mock only. Previous from the first page forces a
   complete scan even for slot zero. Keep empty groups out of the timings. */
static void benchmark(unsigned group, unsigned repeats, double ns_per_tick) {
    unsigned count=0, selected=0;
    for (unsigned i=FIRST_EXTRA;i<modifiers.count;++i) {
        if (!bucket[i] || (group && bucket[i] != (int)group)) continue;
        if (count % PAGE_SIZE == 0) selected=i;
        ++count;
    }
    kind=group*FIXED;
    page=-FIXED;
    slot=cursor=0;
    printf("g%u_rows=%u ",group,count);
    if (!count) {
        assert(!*query("NBVXCodeX"));
        return;
    }
    assert(!strcmp(query("NBVXCodeX"),names[selected]));
    assert(!strcmp(query("NBVXPageX"),"first +1\nsecond -1") && last==selected);
    char key[10]="NBVXName0";
    LARGE_INTEGER start,mid,end;
    assert(QueryPerformanceCounter(&start));
    for (unsigned repeat=0; repeat<repeats; ++repeat) {
        query("NBVXBookX");
        for (int row=0;row<10;++row) {
            key[8]='0'+row;
            memcpy(key+4,"Name",4);
            query(key);
            memcpy(key+4,"Calc",4);
            query(key);
        }
    }
    assert(QueryPerformanceCounter(&mid));
    for (unsigned repeat=0; repeat<repeats; ++repeat) {
        query("NBVXNameX");
        query("NBVXCodeX");
        query("NBVXCalcX");
        query("NBVXPageX");
        query("NBVXStatX");
    }
    assert(QueryPerformanceCounter(&end));
    assert(last==selected && start.QuadPart<mid.QuadPart && mid.QuadPart<end.QuadPart);
    int64_t list_ns=(int64_t)((mid.QuadPart-start.QuadPart)*ns_per_tick/repeats+0.5);
    int64_t detail_ns=(int64_t)((end.QuadPart-mid.QuadPart)*ns_per_tick/repeats+0.5);
    printf("g%u_list_ns=%" PRId64 " g%u_detail_ns=%" PRId64 " ",group,list_ns,group,detail_ns);
    if (group==2) /* Original economy output, only when a real row was selected. */
        printf("list_us=%" PRId64 " detail_us=%" PRId64 " ",list_ns/1000,detail_ns/1000);
}

/* One synthetic sweep of all 528 total queries. Their names and identifiers
   are ready before the clock starts. Measure both paths, without assuming how
   often the game resolves a property. This fixture has the fixed entries at
   the head of the table. Its mock formatter and numeric values are constant. */
static void benchmark_fixed(unsigned repeats, double ns_per_tick) {
    static char props[BASE+1][8+sizeof names[0]];
    uint32_t codes[BASE+1];
    for (unsigned id=1; id<=BASE; ++id) {
        memcpy(props[id], "NBVCalc_", 8);
        strcpy(props[id]+8, names[id]);
        Text key = make(props[id]);
        codes[id] = resolve(&key);
        assert(codes[id] != UINT32_MAX && !held);
        assert(!strcmp(query(props[id]), "+0") && last==id);
    }
    LARGE_INTEGER start,mid,end;
    assert(QueryPerformanceCounter(&start));
    for (unsigned i=0; i<repeats; ++i)
        for (unsigned id=1; id<=BASE; ++id)
            assert(!strcmp(query(props[id]), "+0") && last==id);
    assert(QueryPerformanceCounter(&mid));
    for (unsigned i=0; i<repeats; ++i) {
        for (unsigned id=1; id<=BASE; ++id) {
            Text out = make("");
            last = 0;
            ++calls;
            assert(render(&country, &out, codes[id], &ctx)==&out);
            assert(last==id && out.length==2 && !strcmp(chars(&out), "+0") && !held && !read_saved);
        }
    }
    assert(QueryPerformanceCounter(&end));
    assert(start.QuadPart<mid.QuadPart && mid.QuadPart<end.QuadPart);
    printf("fixed_ns=%" PRId64 " fixed_render_ns=%" PRId64 " ",
           (int64_t)((mid.QuadPart-start.QuadPart)*ns_per_tick/repeats+0.5),
           (int64_t)((end.QuadPart-mid.QuadPart)*ns_per_tick/repeats+0.5));
}

int main(int argc, char **argv) {
    char key[256];
    int group;
    unsigned flags, id=0;
    while (scanf("%d %u %255s",&group,&flags,key)==3) {
        if (group==-1) {
            assert(id < BASE && flags && flags <= 999);
            stable_id[++id] = flags;
            entry(id,8,1,key);
        }
        else {
            if (id==BASE) {
                base_test();
                id=FIRST_EXTRA-1;
            }
            entry(++id,flags,group,key);
        }
    }
    assert(feof(stdin) && id>=FIRST_EXTRA);
    list_test();
    if (argc == 2 && !strcmp(argv[1], "--bench")) {
        const unsigned repeats=200;
        LARGE_INTEGER frequency;
        assert(QueryPerformanceFrequency(&frequency) && frequency.QuadPart>0);
        printf("iterations=%u ",repeats);
        for (unsigned group=0;group<=6;++group)
            benchmark(group,repeats,1e9/frequency.QuadPart);
        benchmark_fixed(repeats,1e9/frequency.QuadPart);
    }
    edge_test();
    printf("base=%u custom=%u queries=%d\n",BASE,id-FIRST_EXTRA+1,calls);
    return 0;
}
