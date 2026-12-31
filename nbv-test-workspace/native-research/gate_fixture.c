/* Offline replay of the production rule selector. No game or Steam calls. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "achievement_select.c"

_Static_assert(sizeof(Replacement) == 64 && offsetof(Replacement, path) == 32, "replace_path record");
_Static_assert(offsetof(Mounts, capacity) == 8 && offsetof(Mounts, count) == 12, "mount table");

#define STOCK "common/achievements.txt"
#define PRIVATE "common/nbv_achieves.txt"
#define CUSTOM "common/achievements"
#define REQUIRE(expr) do { if (!(expr)) { \
    fprintf(stderr, "%s: failed %s on line %d\n", scenario, #expr, __LINE__); exit(1); \
} } while (0)

static const char *scenario;
static const char *game_root = "game", *nbv_root = "workshop/nbv", *other_root = "workshop/other";
static char *names[5];
static int listed, files[2];

static int is(const char *name) { return !strcmp(scenario, name); }

const char *PHYSFS_getRealDir(const char *path) {
    if (!strcmp(path, "hoi4_rev.txt")) return is("root-missing") ? NULL : game_root;
    if (!strcmp(path, STOCK)) {
        if (is("stock-missing")) return NULL;
        if (is("stock-override") || is("common-override")) return other_root;
        return game_root;
    }
    if (!strcmp(path, "common/msgrdk_achievements.json") && is("common-override")) return other_root;
    if (!strcmp(path, "common/msgrdk_achievements.json"))
        return is("stock-anchor-missing") ? NULL : game_root;
    if (!strcmp(path, PRIVATE)) {
        if (is("mod-off")) return NULL;
        if (is("private-override")) return other_root;
        return nbv_root;
    }
    if (!strcmp(path, "common/scripted_triggers/nbv_achievements.txt"))
        return is("marker-missing") ? NULL : nbv_root;
    if (!strcmp(path, CUSTOM)) return names[0] || is("empty-dir") ? other_root : NULL;
    fprintf(stderr, "%s: unexpected mount query: %s\n", scenario, path);
    exit(1);
}

char **PHYSFS_enumerateFiles(const char *path) {
    REQUIRE(!strcmp(path, CUSTOM) && !listed);
    if (is("listing-error")) return NULL;
    listed = 1;
    return names;
}

void PHYSFS_freeList(void *list) {
    REQUIRE(listed && list == names);
    listed = 0;
}

int PHYSFS_isDirectory(const char *path) {
    if (!strcmp(path, CUSTOM)) return names[0] || is("empty-dir");
    REQUIRE(!strncmp(path, CUSTOM "/", sizeof(CUSTOM)));
    return !strcmp(path, CUSTOM "/folder.txt");
}

void *PHYSFS_openRead(const char *path) {
    int id = !strcmp(path, PRIVATE);
    REQUIRE(id || !strcmp(path, STOCK));
    if (is(id ? "private-open-error" : "stock-open-error")) return NULL;
    REQUIRE(!files[id]);
    files[id] = 1;
    return &files[id];
}

int64_t PHYSFS_fileLength(void *file) {
    int id = file == &files[1];
    REQUIRE(file == &files[id] && files[id]);
    if (is(id ? "private-size-error" : "stock-size-error")) return -1;
    if (is("stock-empty") && !id) return 0;
    return (id ? NBV_RULE_BYTES : 159742) + is(id ? "private-resized" : "stock-resized");
}

int PHYSFS_close(void *file) {
    int id = file == &files[1];
    REQUIRE(file == &files[id] && files[id]);
    files[id] = 0;
    return !is(id ? "private-close-error" : "stock-close-error");
}

static Text text(const char *path) {
    Text value = {.length = strlen(path), .capacity = 15};
    if (value.length <= 15) memcpy(value.s.local, path, value.length + 1);
    else {
        value.s.heap = path;
        value.capacity = value.length | 15;
    }
    return value;
}

/* All scenarios run in one process, including switching back to vanilla. */
static void replay(void) {
    Replacement rows[2] = {
        { text(other_root), text("history/states") },
        { text(other_root), text("common/technologies") }
    };
    Mounts mounts = {rows, 2, 2};
    if (is("no-replacements")) mounts = (Mounts){0};
    if (is("replace-parent")) rows[0].path = text("common");
    if (is("replace-directory")) rows[1].path = text(CUSTOM);
    if (is("replace-file")) rows[1].path = text(STOCK);
    if (is("replace-normalized")) rows[1].path = text(".\\Common//./ACHIEVEMENTS.TxT/");
    if (is("replace-neighbor")) rows[1].path = text(CUSTOM "_icons");
    if (is("replace-backup")) rows[1].path = text(STOCK ".bak");
    if (is("missing-table")) mounts.entries = NULL;
    if (is("negative-count")) mounts.count = -1;
    if (is("oversized-count")) mounts.capacity = 1;
    if (is("count-limit")) mounts.capacity = mounts.count = 65537;
    if (is("missing-string")) rows[1].path.s.heap = NULL;
    if (is("bad-length")) rows[0].path.length = 16;
    memset(names, 0, sizeof names);
    if (is("notes-only")) names[0] = "notes.md";
    if (is("directory-only")) names[0] = "folder.txt";
    if (is("backup-only")) names[0] = "achievements.txt.bak";
    if (is("custom")) names[0] = "trophies.txt";
    char long_name[520] = {0};
    if (is("name-limit")) {
        memset(long_name, 'a', sizeof long_name - 1);
        names[0] = long_name;
    }
    if (is("mixed")) {
        names[0] = "notes.md";
        names[1] = "folder.txt";
        names[2] = "WORLD.TxT";
    }
    struct { char name[24]; char guard[4]; } result = { STOCK, "end" };
    unsigned mode = nbv_select_rules(result.name, &mounts);
    REQUIRE(!listed && !files[0] && !files[1]);
    REQUIRE(!memcmp(result.guard, "end", 4) && result.name[23] == 0);
    REQUIRE(mode <= 2);
    printf("%s %u %s\n", scenario, mode, result.name);
}

int main(int argc, char **argv) {
    for (int i = 1; i < argc; i++) {
        scenario = argv[i];
        replay();
    }
    return 0;
}
