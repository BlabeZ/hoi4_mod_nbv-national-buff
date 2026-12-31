/* HOI4 1.20.2.1, read-only selection at the engine's achievement-file load.
   No access to launcher state, local paths, inactive subscriptions or saves. */
#include "nbx_catalog.h"

typedef struct { Text source, path; } Replacement;
typedef struct { const Replacement *entries; int capacity, count; } Mounts;
_Static_assert(sizeof(Replacement) == 64 && offsetof(Mounts, count) == 12, "mount table");

extern const char *PHYSFS_getRealDir(const char *);
extern char **PHYSFS_enumerateFiles(const char *);
extern void PHYSFS_freeList(void *);
extern int PHYSFS_isDirectory(const char *);
extern void *PHYSFS_openRead(const char *);
extern int64_t PHYSFS_fileLength(void *);
extern int PHYSFS_close(void *);

static const char stock[] = "common/achievements.txt";
static const char private_rules[] = "common/nbv_achieves.txt";
static const char custom[] = "common/achievements";
_Static_assert(sizeof stock == 24 && sizeof private_rules == sizeof stock, "engine string size");

static unsigned lower(unsigned c) {
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int replaced(const Mounts *m) {
    if (!m || m->count < 0 || m->count > 65536 || m->count > m->capacity ||
        (m->count && !m->entries)) return 1;
    for (int i = 0; i < m->count; ++i) {
        const Text *t = &m->entries[i].path;
        size_t n = t->length;
        const char *p = t->capacity > 15 ? t->s.heap : t->s.local;
        if (!p || !n || n > t->capacity || n > 4096) return 1;
        /* The mount table normally contains normalized relative paths. */
        size_t j = 0;
        for (size_t k = 0; k < n;) {
            while (k < n && (p[k] == '/' || p[k] == '\\')) ++k;
            if (k == n) break;
            if (p[k] == '.' && (k + 1 == n || p[k+1] == '/' || p[k+1] == '\\')) {
                ++k;
                continue;
            }
            if (j && (j >= sizeof stock - 1 || stock[j++] != '/')) { j = 0; break; }
            while (k < n && p[k] != '/' && p[k] != '\\') {
                if (j >= sizeof stock - 1 || lower((unsigned char)p[k]) != (unsigned)stock[j]) {
                    j = 0; k = n; break;
                }
                ++j; ++k;
            }
        }
        if (j == 6 || j == sizeof custom - 1 || j == sizeof stock - 1) return 1;
    }
    return 0;
}

static int custom_rules(void) {
    char **names = PHYSFS_enumerateFiles(custom);
    if (!names) return 1;
    int found = 0;
    for (size_t i = 0; names[i]; ++i) {
        const char *s = names[i];
        char path[512];
        size_t n = 0;
        while (n < sizeof path - sizeof custom && s[n]) ++n;
        if (n == sizeof path - sizeof custom) { found = 1; break; }
        if (n < 4 || s[n-4] != '.' || lower(s[n-3]) != 't' ||
            lower(s[n-2]) != 'x' || lower(s[n-1]) != 't') continue;
        for (size_t j = 0; j < sizeof custom - 1; ++j) path[j] = custom[j];
        path[sizeof custom - 1] = '/';
        for (size_t j = 0; j <= n; ++j) path[sizeof custom + j] = s[j];
        if (!PHYSFS_isDirectory(path)) { found = 1; break; }
    }
    PHYSFS_freeList(names);
    return found;
}

static int sized(const char *path, int64_t bytes) {
    void *stream = PHYSFS_openRead(path);
    if (!stream) return 0;
    int64_t actual = PHYSFS_fileLength(stream);
    return PHYSFS_close(stream) && bytes == actual;
}

/* Same non-null mount identity, not a textual prefix or a guessed mod name.
   Keep the engine's original path for all ambiguous results. */
static unsigned decide(const Mounts *mounts) {
    const char *owner = PHYSFS_getRealDir(private_rules);
    if (!owner || owner != PHYSFS_getRealDir("common/scripted_triggers/nbv_achievements.txt")) return 0;
    const char *base = PHYSFS_getRealDir(stock);
    if (!base || base != PHYSFS_getRealDir("common/msgrdk_achievements.json") ||
        base != PHYSFS_getRealDir("hoi4_rev.txt") || replaced(mounts) || custom_rules()) return 1;
    if (!sized(stock, 159742) || !sized(private_rules, NBV_RULE_BYTES)) return 0;
    return 2;
}

unsigned nbv_select_rules(char *dest, const Mounts *mounts) {
    unsigned mode = decide(mounts);
    const char *path = mode == 2 ? private_rules : stock;
    for (unsigned i = 0; i < sizeof stock; ++i) dest[i] = path[i];
    return mode;
}
