#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    wchar_t directory[32768], python[32768];
    DWORD length = GetModuleFileNameW(NULL, directory, 32768);
    if (!length || length >= 32768) return 1;
    wchar_t *end = wcsrchr(directory, L'\\');
    if (!end) return 1;
    *end = 0;
    if (swprintf(python, 32768, L"%ls\\runtime\\pythonw.exe", directory) < 0) return 1;
    wchar_t command[] = L"pythonw.exe -E -s windows\\iniciar.pyw";
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION child = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0, NULL, directory, &startup, &child)) {
        MessageBoxW(NULL, L"Extraia todo o ZIP em uma pasta antes de abrir o aplicativo.",
                    L"Pedido Automático 316", MB_ICONERROR);
        return 1;
    }
    CloseHandle(child.hThread);
    CloseHandle(child.hProcess);
    return 0;
}
