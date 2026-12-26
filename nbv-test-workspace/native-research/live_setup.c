/* NBV 0.7.0. Offline installer for exactly one local Windows game build.
 * No discovery of installations, launcher settings, mods or user profiles.
 * The generated header contains only our own data and two whole-file hashes.
 */
#define _WIN32_WINNT 0x0A00
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commdlg.h>
#include <shellapi.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#include "nbv_setup.h"

#define CAP MAX_PATH
#define TITLE L"国家修正统计 0.7.0  ·  NBV Live"
#define BACKUP L".nbv-0.7.0.original"
#define STAGE L".nbv-0.7.0.tmp"
enum state { MISSING, ORIGINAL, INSTALLED, UNKNOWN, IO_ERROR };
enum action { PICK, STATUS, INSTALL, RESTORE };
static BOOL dialog;
static BCRYPT_ALG_HANDLE hash_alg;

static int report(int code, const char *tag, const wchar_t *message) {
    if (dialog) {
        MessageBoxW(NULL, message, TITLE, MB_OK | (code ? MB_ICONWARNING : MB_ICONINFORMATION));
    } else {
        DWORD count;
        HANDLE out = GetStdHandle(code ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE);
        WriteFile(out, tag, (DWORD)strlen(tag), &count, NULL);
        WriteFile(out, "\r\n", 2, &count, NULL);
    }
    return code;
}

static BOOL trusted(BYTE *data, DWORD length, const BYTE *expected) {
    BYTE actual[32];
    return BCryptHash(hash_alg, NULL, 0, data, length, actual, sizeof(actual)) == 0 &&
           memcmp(actual, expected, sizeof(actual)) == 0;
}

/* Require an explicit local path. No linked or network directories or file aliases. */
static BOOL check_path(const wchar_t *input, wchar_t *file) {
    wchar_t parent[CAP];
    wchar_t *name;
    DWORD n = GetFullPathNameW(input, CAP, file, &name);
    if (!n || n + wcslen(BACKUP) >= CAP || !name || _wcsicmp(name, L"hoi4.exe") ||
        file[1] != L':' || file[2] != L'\\' || wcschr(file + 2, L':')) return FALSE;
    wcscpy(parent, file);
    parent[3] = 0;
    if (GetDriveTypeW(parent) != DRIVE_FIXED) return FALSE;
    wcscpy(parent, file);
    for (wchar_t *part = parent + 3; *part; ++part) {
        if (*part != L'\\') continue;
        *part = 0;
        DWORD attributes = GetFileAttributesW(parent);
        if (attributes == INVALID_FILE_ATTRIBUTES || !(attributes & FILE_ATTRIBUTE_DIRECTORY) ||
            (attributes & FILE_ATTRIBUTE_REPARSE_POINT)) return FALSE;
        *part = L'\\';
    }
    return TRUE;
}

/* Confirm both identity and contents before we use a source or backup. */
static enum state inspect(const wchar_t *path, BYTE *buffer) {
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                              FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return GetLastError() == ERROR_FILE_NOT_FOUND ? MISSING : IO_ERROR;
    BY_HANDLE_FILE_INFORMATION info;
    DWORD count;
    enum state result = IO_ERROR;
    if (GetFileInformationByHandle(file, &info) && info.nNumberOfLinks == 1 &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
        DWORD n = info.nFileSizeLow;
        if (info.nFileSizeHigh || (n != NBV_SOURCE_SIZE && n != NBV_TARGET_SIZE)) {
            result = UNKNOWN;
        } else if (ReadFile(file, buffer, n, &count, NULL) && count == n) {
            if (n == NBV_SOURCE_SIZE && trusted(buffer, n, nbv_source)) result = ORIGINAL;
            else if (n == NBV_TARGET_SIZE && trusted(buffer, n, nbv_target)) result = INSTALLED;
            else result = UNKNOWN;
        }
    }
    CloseHandle(file);
    return result;
}

static BOOL write_stage(const wchar_t *path, const BYTE *data) {
    HANDLE stage = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                               FILE_ATTRIBUTE_NORMAL, NULL);
    if (stage == INVALID_HANDLE_VALUE) return FALSE;
    DWORD written;
    BOOL ok = WriteFile(stage, data, NBV_TARGET_SIZE, &written, NULL) &&
              written == NBV_TARGET_SIZE && FlushFileBuffers(stage);
    CloseHandle(stage);
    if (!ok) DeleteFileW(path);
    return ok;
}

static int transact(wchar_t *exe, enum action mode, BYTE *buffer) {
    wchar_t backup[CAP], stage[CAP];
    wcscpy(backup, exe);
    wcscat(backup, BACKUP);
    wcscpy(stage, exe);
    wcscat(stage, STAGE);

    enum state current = inspect(exe, buffer);
    if (current != ORIGINAL && current != INSTALLED)
        return report(3, "UNSUPPORTED_OR_BUSY",
            L"无法读取，或文件与已核对的版本不一致。请关闭游戏，只选择兼容副本中的 hoi4.exe。\n"
            L"Unsupported or busy file. The full SHA-256 must match. No changes made.");
    enum state saved = inspect(backup, buffer);
    if ((current == INSTALLED && saved != ORIGINAL) ||
        (current == ORIGINAL && saved != MISSING))
        return report(4, "BACKUP_CONFLICT",
            L"可执行文件与备份状态不匹配。为保留现有文件，已停止。\n"
            L"Backup missing, in use or unexpected. No files replaced.");
    if (mode == STATUS || (current == INSTALLED && mode == INSTALL) ||
        (current == ORIGINAL && mode == RESTORE))
        return report(0, current == ORIGINAL ? "ORIGINAL" : "INSTALLED", L"");

    if (mode == PICK) {
        wchar_t text[1100];
        mode = current == ORIGINAL ? INSTALL : RESTORE;
        const wchar_t *explanation = mode == INSTALL ?
            L"将备份并替换所选副本中的 hoi4.exe。仅用于本地单人测试。\n"
            L"此输入文件的签名校验此前即不匹配。新程序未签名。\n"
            L"不修改播放集或存档。请先退出游戏并确认选的是独立副本。\n"
            L"Install the unsigned extension on this isolated copy?" :
            L"将用已核对的备份还原所选程序。模组文件与播放集保持不变。\n"
            L"Restore the original executable from the verified backup?";
        swprintf(text, 1100, L"%ls\n\n%ls\n\n%ls", explanation, exe, backup);
        if (MessageBoxW(NULL, text, TITLE, MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2) != IDYES)
            return 0;
    }
    if (mode == RESTORE) {
        if (inspect(backup, buffer) != ORIGINAL || inspect(exe, buffer) != INSTALLED ||
            !MoveFileExW(backup, exe, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
            return report(5, "RESTORE_FAILED",
                L"还原未完成。请保留备份，关闭游戏并检查目录写权限或文件是否有变动。");
        if (inspect(exe, buffer) != ORIGINAL)
            return report(6, "RESTORE_CHECK_FAILED", L"无法核实还原结果，请检查目录中的文件。");
        return report(0, "RESTORED",
            L"已核对还原后的程序。请停用配套模组。\nOriginal verified. Disable the NBV Live mod.");
    }

    if (inspect(exe, buffer) != ORIGINAL)
        return report(5, "SOURCE_CHANGED", L"原文件有变动，安装已停止。");
    for (size_t i = 0; i < sizeof(nbv_blocks) / sizeof(nbv_blocks[0]); ++i) {
        const struct nbv_block *block = &nbv_blocks[i];
        if (block->offset > NBV_TARGET_SIZE || block->length > NBV_TARGET_SIZE - block->offset)
            return report(6, "INVALID_COMPONENT", L"组件数据不完整。");
        memcpy(buffer + block->offset, block->data, block->length);
    }
    if (!trusted(buffer, NBV_TARGET_SIZE, nbv_target))
        return report(6, "INVALID_OUTPUT", L"生成结果不匹配，未写入。");
    if (!write_stage(stage, buffer))
        return report(5, "STAGE_FAILED",
            L"无法新建临时文件。请检查目录写权限、磁盘空间和是否已有同名临时文件。");
    /* CreateNew semantics for both files. Never reuse a preexisting backup.
       After staging, check both the original and its independent backup again. */
    BOOL copied = FALSE;
    BOOL ok = inspect(stage, buffer) == INSTALLED &&
              (copied = CopyFileW(exe, backup, TRUE)) &&
              inspect(backup, buffer) == ORIGINAL &&
              inspect(exe, buffer) == ORIGINAL &&
              inspect(stage, buffer) == INSTALLED &&
              MoveFileExW(stage, exe, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (!ok) {
        if (inspect(stage, buffer) == INSTALLED) DeleteFileW(stage);
        if (copied && inspect(exe, buffer) == ORIGINAL && inspect(backup, buffer) == ORIGINAL)
            DeleteFileW(backup);
        return report(5, "INSTALL_FAILED",
            L"安装未完成。请检查游戏是否已关闭、目录写权限和文件是否有变动。保留任何剩余备份。");
    }
    if (inspect(exe, buffer) != INSTALLED || inspect(backup, buffer) != ORIGINAL)
        return report(6, "INSTALL_CHECK_FAILED",
            L"无法核实安装结果。请勿运行游戏，保留备份并检查目录。");
    return report(0, "INSTALLED",
        L"已核对新程序和原文件备份。启用配套模组后，直接启动这份游戏即可。\n"
        L"再次选择同一程序可还原。\nInstalled. Run again to restore.");
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    (void)instance; (void)previous; (void)command; (void)show;
    int argc;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) return 2;
    dialog = argc == 1;
    wchar_t chosen[CAP] = {0}, exe[CAP];
    enum action action = PICK;
    if (dialog) {
        OPENFILENAMEW pick = {0};
        pick.lStructSize = sizeof(pick);
        pick.lpstrFile = chosen;
        pick.nMaxFile = CAP;
        pick.lpstrTitle = L"国家修正统计 · 请选择独立游戏副本的 hoi4.exe  /  Choose a game copy";
        pick.lpstrFilter = L"Hearts of Iron IV\0hoi4.exe\0\0";
        pick.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR |
                     OFN_DONTADDTORECENT | OFN_NODEREFERENCELINKS | OFN_HIDEREADONLY;
        if (!GetOpenFileNameW(&pick)) {
            LocalFree(argv);
            return CommDlgExtendedError() ? 2 : 0;
        }
    } else if (argc == 3) {
        if (!wcscmp(argv[1], L"--status")) action = STATUS;
        if (!wcscmp(argv[1], L"--install")) action = INSTALL;
        if (!wcscmp(argv[1], L"--restore")) action = RESTORE;
    }
    BOOL valid = (dialog || action != PICK) && check_path(dialog ? chosen : argv[2], exe);
    LocalFree(argv);
    if (!valid) return report(2, "USAGE: NBV-Setup.exe --status|--install|--restore path\\hoi4.exe",
        L"请选择本地硬盘上独立副本的 hoi4.exe。路径过长、目录链接和网络路径不受支持。");
    if (BCryptOpenAlgorithmProvider(&hash_alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) != 0)
        return report(6, "CANNOT_VERIFY", L"系统无法校验文件。");
    BYTE *buffer = malloc(NBV_SOURCE_SIZE);
    int code = buffer ? transact(exe, action, buffer) : report(5, "NO_MEMORY", L"内存不足。");
    free(buffer);
    BCryptCloseAlgorithmProvider(hash_alg, 0);
    return code;
}
