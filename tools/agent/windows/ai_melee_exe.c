/* SPDX-License-Identifier: GPL-3.0-or-later */
/* AI-Melee.exe: the thing to double-click in the Windows download. Opens the
 * AI-Melee launcher (ai-melee\launcher.py, a Tk window) with the download's own
 * windowless Python, python\pythonw.exe (tools/agent/bundle_python.sh): nothing
 * to install, and no console window.
 *
 * Built by tools/agent/package_windows_agent.sh with MinGW:
 *   x86_64-w64-mingw32-windres ai_melee_exe.rc -O coff -o icon.o
 *   x86_64-w64-mingw32-gcc -O2 -municode -mwindows ai_melee_exe.c icon.o -o AI-Melee.exe
 *
 * AI_MELEE_EXE_DRYRUN=1 (for tests) writes what it would run, or "no python",
 * to ai-melee-exe-dryrun.txt next to it instead of running or asking. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static void dryrun_note(const wchar_t* dir, const wchar_t* text) {
    wchar_t path[MAX_PATH * 2];
    swprintf(path, sizeof path / sizeof path[0], L"%ls\\ai-melee-exe-dryrun.txt", dir);
    FILE* f = _wfopen(path, L"w, ccs=UTF-8");
    if (f != NULL) {
        fputws(text, f);
        fclose(f);
    }
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    (void)inst;
    (void)prev;
    (void)args;
    (void)show;
    wchar_t dir[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        return 1;
    }
    wchar_t* slash = wcsrchr(dir, L'\\');
    if (slash != NULL) {
        *slash = L'\0';
    }
    const int dryrun = _wgetenv(L"AI_MELEE_EXE_DRYRUN") != NULL;

    wchar_t script[MAX_PATH * 2], workdir[MAX_PATH * 2];
    swprintf(script, sizeof script / sizeof script[0], L"%ls\\ai-melee\\launcher.py", dir);
    swprintf(workdir, sizeof workdir / sizeof workdir[0], L"%ls\\ai-melee", dir);
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) {
        if (dryrun) {
            dryrun_note(dir, L"no launcher");
        } else {
            MessageBoxW(NULL,
                L"Can't find ai-melee\\launcher.py.\n\nKeep AI-Melee.exe in the AI-Melee folder, next to "
                L"the ai-melee and game folders (extract the whole zip).",
                L"AI-Melee", MB_OK | MB_ICONERROR);
        }
        return 1;
    }

    wchar_t python[MAX_PATH * 2];
    swprintf(python, sizeof python / sizeof python[0], L"%ls\\python\\pythonw.exe", dir);
    if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES) {
        if (dryrun) {
            dryrun_note(dir, L"no python");
        } else {
            MessageBoxW(NULL,
                L"Can't find AI-Melee's own Python (the python folder next to AI-Melee.exe).\n\n"
                L"Extract the whole zip again, then open AI-Melee.exe from the extracted folder.",
                L"AI-Melee", MB_OK | MB_ICONERROR);
        }
        return 1;
    }

    wchar_t cmd[MAX_PATH * 5];
    swprintf(cmd, sizeof cmd / sizeof cmd[0], L"\"%ls\" \"%ls\"", python, script);
    if (dryrun) {
        dryrun_note(dir, cmd);
        return 0;
    }
    STARTUPINFOW si = {.cb = sizeof si};
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(python, cmd, NULL, NULL, FALSE, 0, NULL, workdir, &si, &pi)) {
        wchar_t msg[MAX_PATH * 2];
        swprintf(msg, sizeof msg / sizeof msg[0], L"Couldn't start %ls (error %lu).", python, GetLastError());
        MessageBoxW(NULL, msg, L"AI-Melee", MB_OK | MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
