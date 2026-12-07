"""Entrada Win32 e leitura de controles Delphi com tempo limite."""
import ctypes
from ctypes import wintypes as wt
import win32api
import win32con as con
import win32gui as gui


class Keyboard(ctypes.Structure):
    _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class Mouse(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class Payload(ctypes.Union):
    _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]


class Input(ctypes.Structure):
    _fields_ = [("kind", wt.DWORD), ("payload", Payload)]


# Chamada antes de cada entrada (Desktop.wait_responsive): nada é enviado a um WinThor sem resposta.
guard = None


def hung(hwnd):
    """O Windows considera a janela sem resposta (sem processar mensagens há 5 s)."""
    return bool(hwnd) and bool(ctypes.windll.user32.IsHungAppWindow(wt.HWND(hwnd)))


def send(*events):
    if guard:
        guard()
    array = (Input * len(events))(*events)
    if ctypes.windll.user32.SendInput(len(array), array, ctypes.sizeof(Input)) != len(array):
        raise RuntimeError("O Windows recusou a entrada. Confira o foco e o nível de permissão do WinThor.")


def keystroke(vk=0, scan=0, flags=0):
    return Input(1, Payload(keyboard=Keyboard(vk, scan, flags, 0, 0)))


def key(name):
    names = {"ENTER": con.VK_RETURN, "TAB": con.VK_TAB, "HOME": con.VK_HOME, "END": con.VK_END,
             "SHIFT": con.VK_SHIFT}
    if name in {f"F{n}" for n in range(1, 13)}:
        # O AppController encaminha estas teclas físicas à janela remota em foco.
        vk = con.VK_F1 + int(name[1:]) - 1
        scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)
        if scan:
            send(keystroke(scan=scan, flags=con.KEYEVENTF_SCANCODE),
                 keystroke(scan=scan, flags=con.KEYEVENTF_SCANCODE | con.KEYEVENTF_KEYUP))
            return
    modifiers = name.split("+")
    codes = [con.VK_F1 + int(s[1:])-1 if s.startswith("F") else names[s] for s in modifiers]
    def event(vk, up):
        flags = con.KEYEVENTF_EXTENDEDKEY if vk in (con.VK_HOME, con.VK_END) else 0
        return keystroke(vk, flags=flags | (con.KEYEVENTF_KEYUP if up else 0))
    send(*(event(v, False) for v in codes), *(event(v, True) for v in reversed(codes)))


def character(char):
    data = char.encode("utf-16-le")
    events = []
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i+2], "little")
        events.extend([keystroke(scan=unit, flags=4), keystroke(scan=unit, flags=6)])
    send(*events)


def click(pos):
    win32api.SetCursorPos(pos)
    send(Input(0, Payload(mouse=Mouse(flags=con.MOUSEEVENTF_LEFTDOWN))),
         Input(0, Payload(mouse=Mouse(flags=con.MOUSEEVENTF_LEFTUP))))


def click_settled(pos, verify, pause):
    """Encaminha movimento, pressão e soltura em momentos distintos ao GraphOn."""
    win32api.SetCursorPos(pos)
    pause(0.15)
    verify()
    if win32api.GetCursorPos() != pos:
        raise RuntimeError("O cursor saiu do alvo antes do clique.")
    send(Input(0, Payload(mouse=Mouse(flags=con.MOUSEEVENTF_LEFTDOWN))))
    try:
        pause(0.10)
    finally:
        send(Input(0, Payload(mouse=Mouse(flags=con.MOUSEEVENTF_LEFTUP))))
    pause(0.15)


def text(hwnd):
    buffer = ctypes.create_unicode_buffer(4096)
    count = ctypes.c_size_t()
    ok = ctypes.windll.user32.SendMessageTimeoutW(wt.HWND(hwnd), con.WM_GETTEXT, len(buffer),
              ctypes.byref(buffer), con.SMTO_ABORTIFHUNG, 500, ctypes.byref(count))
    return buffer.value if ok else ""


def descendants(hwnd):
    children = []
    def collect(child, _):
        if gui.IsWindowVisible(child):
            children.append(child)
    gui.EnumChildWindows(hwnd, collect, None)
    return children


def remote_character(char):
    # O AppController encaminha eventos de teclas físicas para o servidor.
    mapping = ctypes.windll.user32.VkKeyScanW(ord(char)) & 0xffff
    if mapping == 0xffff:
        return character(char)
    mods, vk = mapping >> 8, mapping & 255
    if char.isalpha() and win32api.GetKeyState(con.VK_CAPITAL) & 1:
        mods ^= 1
    keys = [k for bit,k in ((1,con.VK_SHIFT),(2,con.VK_CONTROL),(4,con.VK_MENU)) if mods & bit] + [vk]
    send(*(keystroke(k) for k in keys), *(keystroke(k, flags=con.KEYEVENTF_KEYUP) for k in reversed(keys)))
