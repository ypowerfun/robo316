"""Escala de exibição do Windows aplicada à janela da 316.

Quando o AppController não declara suporte a DPI, o Windows amplia a janela inteira
(125%, 150%...) como uma imagem. A 316 fica maior e levemente borrada, e as medidas
calibradas deixam de coincidir. A opção de compatibilidade "Substituir o comportamento
de escala de DPI alta: Aplicativo" (HKCU, só deste usuário) faz o AppController
mostrar a 316 em 100%, igual ao computador calibrado, a partir da próxima abertura.
"""
import ctypes
import sys

LAYERS = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
APPLICATION = "HIGHDPIAWARE"
# Outras escolhas da mesma opção (Sistema / Sistema avançado) que substituímos.
OTHER_MODES = {"DPIUNAWARE", "GDIDPISCALING"}


def window_scaling(hwnd):
    """Fator de ampliação do Windows sobre a janela (1.0 quando exibida em 100%)."""
    if sys.platform != "win32":
        return 1.0
    user32 = ctypes.windll.user32
    try:
        user32.MonitorFromWindow.restype = ctypes.c_void_p  # HMONITOR de 64 bits.
        window_dpi = user32.GetDpiForWindow(ctypes.c_void_p(hwnd))
        monitor = user32.MonitorFromWindow(ctypes.c_void_p(hwnd), 2)
        dx, dy = ctypes.c_uint(), ctypes.c_uint()
        if ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(monitor), 0, ctypes.byref(dx), ctypes.byref(dy)):
            return 1.0
    except (AttributeError, OSError):
        return 1.0
    if not window_dpi or not dx.value:
        return 1.0
    return round(dx.value / window_dpi, 3)


def layer_value(current):
    """Valor de Layers com a escala feita pelo aplicativo, preservando outras opções."""
    tokens = [t for t in (current or "").split() if t != "~" and t not in OTHER_MODES and t != APPLICATION]
    return " ".join(["~", APPLICATION, *tokens])


def application_scaling(exe):
    """Configura o executável para não ser ampliado pelo Windows. True se mudou algo."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, LAYERS, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
        try:
            current = winreg.QueryValueEx(key, exe)[0]
        except FileNotFoundError:
            current = ""
        value = layer_value(current)
        if current.split() == value.split():
            return False
        winreg.SetValueEx(key, exe, 0, winreg.REG_SZ, value)
        return True


def process_exe(pid):
    import psutil
    try:
        return psutil.Process(pid).exe()
    except (psutil.Error, OSError):
        return ""


def adjust(hwnd, pid):
    """Confere a janela da 316 e ajusta o AppController quando o Windows a amplia.

    Devolve (fator, mensagem): mensagem vazia quando a janela já está em 100%.
    """
    factor = window_scaling(hwnd)
    if abs(factor - 1) < 0.02:
        return factor, ""
    exe = process_exe(pid)
    percent = round(factor * 100)
    if not exe:
        return factor, (f"O Windows amplia a janela da 316 em {percent}%. O robô ajusta as medidas "
                        "automaticamente neste lote.")
    try:
        changed = application_scaling(exe)
    except OSError as exc:
        return factor, (f"O Windows amplia a janela da 316 em {percent}% e não foi possível ajustar "
                        f"o AppController ({exc}). O robô ajusta as medidas automaticamente.")
    if changed:
        return factor, (f"O Windows amplia a janela da 316 em {percent}%. O AppController foi configurado "
                        "para mostrar a 316 em 100%, igual ao computador calibrado: feche e abra o "
                        "AppController uma vez quando terminar este lote. Até lá, o robô ajusta as medidas "
                        "automaticamente.")
    return factor, (f"A janela da 316 ainda está ampliada em {percent}%: feche e abra o AppController para "
                    "aplicar a exibição em 100%. Até lá, o robô ajusta as medidas automaticamente.")


def monitor_scales():
    """Escala efetiva (1.0 = 100%) de cada monitor conectado."""
    user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
    scales = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def collect(monitor, _dc, _rect, _data):
        dx, dy = ctypes.c_uint(), ctypes.c_uint()
        if not shcore.GetDpiForMonitor(ctypes.c_void_p(monitor), 0, ctypes.byref(dx), ctypes.byref(dy)):
            scales.append(round(dx.value / 96, 3))
        return 1

    user32.EnumDisplayMonitors(None, None, callback_type(collect), None)
    return scales


def appcontroller_executables():
    """AppController instalado (pastas usuais do GraphOn) ou em execução."""
    import os
    from pathlib import Path
    found = set()
    bases = [os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
    bases += [str(Path(os.environ["LOCALAPPDATA"]) / "Programs")] if os.environ.get("LOCALAPPDATA") else []
    for base in filter(None, bases):
        for pattern in ("GraphOn*/**/AppController.exe", "*GO-Global*/**/AppController.exe",
                        "TOTVS*/**/AppController.exe"):
            try:
                found.update(str(p) for p in Path(base).glob(pattern))
            except OSError:
                continue
    try:
        import psutil
        for process in psutil.process_iter(["name", "exe"]):
            if (process.info.get("name") or "").lower() == "appcontroller.exe" and process.info.get("exe"):
                found.add(process.info["exe"])
    except Exception:
        pass
    return sorted(found)


def main():
    """Usado pelo instalador: prepara o AppController quando o Windows não está em 100%."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    scales = monitor_scales()
    executables = appcontroller_executables()
    print(f"Escala dos monitores: {', '.join(f'{round(s*100)}%' for s in scales) or 'desconhecida'}")
    if not executables:
        print("AppController não encontrado. O robô configura a escala ao iniciar o primeiro pedido.")
        return 0
    if all(abs(s - 1) < 0.02 for s in scales):
        print("Monitores em 100%: o AppController não precisa de ajuste.")
        return 0
    for exe in executables:
        try:
            changed = application_scaling(exe)
            print(f"AppController {'configurado' if changed else 'já configurado'} para exibir em 100%: {exe}")
        except OSError as exc:
            print(f"Não foi possível configurar {exe}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
