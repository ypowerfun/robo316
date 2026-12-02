"""Calibra as regiões de uma tela a partir de dois cantos apontados com F8."""
import argparse
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import json
import sys
import time

from detector import dpi_aware, workflow
from dock import survey
from input_reader import ROOT


@contextmanager
def capture_keys():
    u = ctypes.windll.user32
    registered = []
    try:
        for ident, vk in [(1, 0x77), (2, 0x1B)]:
            if not u.RegisterHotKey(None, ident, 0x4000, vk):
                raise RuntimeError("F8 ou ESC ocupado por outro aplicativo.")
            registered.append(ident)
        yield
    finally:
        for ident in registered:
            u.UnregisterHotKey(None, ident)


def calibrate(screen, fields):
    import win32api
    import win32gui
    flow = workflow()
    spec = flow["telas"][screen]
    fields = fields or list(spec["campos"])
    if set(fields) - spec["campos"].keys():
        raise ValueError("Campos válidos: " + ", ".join(spec["campos"]))
    print("Deixe a aba indicada em primeiro plano no WinThor. ESC descarta esta calibração.")
    def capture(prompt):
        print(prompt, flush=True)
        msg = wintypes.MSG()
        while not ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1):
            time.sleep(.025)
        if msg.wParam == 2:
            raise KeyboardInterrupt
        h = win32gui.GetForegroundWindow()
        forms = survey(flow=flow)[2]
        matching = [f for f in forms if win32gui.GetAncestor(f.hwnd, 2) == h and
                    f.screen == ("selecao" if screen == "selecao" else "pedido")]
        if len(matching) != 1:
            raise RuntimeError("Traga a tela correta da rotina 316 para a frente.")
        l, t, r, b = matching[0].rect
        x, y = win32gui.GetCursorPos()
        if not (l <= x < r and t <= y < b):
            raise ValueError("Ponto fora da janela.")
        return [x-l, y-t], [r-l, b-t]
    size = None
    for field in fields:
        first, current = capture(f"{screen} / {field}: aponte o canto superior esquerdo interno e tecle F8.")
        last, end = capture("Aponte o canto inferior direito interno e tecle F8.")
        if first[0] >= last[0] or first[1] >= last[1] or current != end or size not in (None, current):
            raise ValueError("Retângulo inválido ou janela redimensionada.")
        size = current
        spec["campos"][field] = first + last
    if size != spec["tamanho"] and set(fields) != set(spec["campos"]):
        raise ValueError("Para alterar o tamanho de referência, calibre a tela completa.")
    spec["tamanho"] = size
    target = ROOT / "workflow_316.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(flow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(target)
    print(f"Perfil salvo em {target}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tela", choices=list(workflow()["telas"]))
    parser.add_argument("campos", nargs="*")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("A calibração requer o WinThor no Windows.")
    dpi_aware()
    try:
        with capture_keys():
            calibrate(args.tela, args.campos)
    except KeyboardInterrupt:
        print("Calibração descartada.")
