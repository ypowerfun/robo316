#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

#define TITLE L"Pedido Autom\x00e1tico 316"

/* Executa instalador\verificar-instalacao.ps1, que baixa e instala o que faltar. */
static int run_checker(const wchar_t *directory) {
    wchar_t script[32768], parameters[33000];
    if (swprintf(script, 32768, L"%ls\\instalador\\verificar-instalacao.ps1", directory) < 0) return 0;
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) return 0;
    if (swprintf(parameters, 33000, L"-NoProfile -ExecutionPolicy Bypass -File \"%ls\"", script) < 0) return 0;
    SHELLEXECUTEINFOW info = {0};
    info.cbSize = sizeof(info);
    info.fMask = SEE_MASK_NOCLOSEPROCESS;
    info.lpFile = L"powershell.exe";
    info.lpParameters = parameters;
    info.lpDirectory = directory;
    info.nShow = SW_SHOWNORMAL;
    if (!ShellExecuteExW(&info) || !info.hProcess) return 0;
    WaitForSingleObject(info.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(info.hProcess, &code);
    CloseHandle(info.hProcess);
    return code == 0;
}

static int start_panel(const wchar_t *directory, const wchar_t *python) {
    wchar_t command[] = L"pythonw.exe -E -s windows\\iniciar.pyw";
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION child = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, directory, &startup, &child)) return 0;
    CloseHandle(child.hThread);
    CloseHandle(child.hProcess);
    return 1;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    wchar_t directory[32768], python[32768];
    DWORD length = GetModuleFileNameW(NULL, directory, 32768);
    if (!length || length >= 32768) return 1;
    wchar_t *end = wcsrchr(directory, L'\\');
    if (!end) return 1;
    *end = 0;
    if (swprintf(python, 32768, L"%ls\\runtime\\pythonw.exe", directory) < 0) return 1;
    if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES) {
        int answer = MessageBoxW(NULL,
            L"Os recursos do aplicativo (Python, bibliotecas e OCR) n\x00e3o foram encontrados nesta pasta.\n\n"
            L"Verificar e instalar agora? \x00c9 necess\x00e1rio acesso \x00e0 internet.",
            TITLE, MB_ICONQUESTION | MB_YESNO);
        if (answer != IDYES) return 1;
        if (!run_checker(directory)) {
            if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES)
                MessageBoxW(NULL, L"Extraia todo o ZIP ou use o instalador antes de abrir o aplicativo.",
                            TITLE, MB_ICONERROR);
            if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES) return 1;
        }
    }
    if (!start_panel(directory, python)) {
        MessageBoxW(NULL, L"N\x00e3o foi poss\x00edvel iniciar o painel. Use o atalho \"Verificar instala\x00e7\x00e3o\".",
                    TITLE, MB_ICONERROR);
        return 1;
    }
    return 0;
}
