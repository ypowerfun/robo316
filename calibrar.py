"""Calibra as regiões de uma tela a partir de dois cantos apontados com F8.

Sem argumentos, guia a calibração de todas as telas (seleção, cabeçalho, itens, total).
"""
import usar_runtime

usar_runtime.ensure()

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


GUIDE = {
    "selecao": "Abra a 316 na tela Selecionar Cliente.",
    "cabecalho": "Inicie um pedido de teste (F10) e deixe a aba Cabeçalho (F4) visível.",
    "itens": "No mesmo pedido, abra a aba Itens (F5).",
    "total": "No mesmo pedido, abra a aba Total (F7). Ao final, cancele o pedido de teste (F9).",
}


def open_sizes(flow):
    """Tamanho das janelas da 316 abertas e se o robô já ajusta o perfil sozinho."""
    from graphon import profile_scale
    lines = []
    for form in survey(flow=flow)[2]:
        l, t, r, b = form.rect
        screens = ["selecao"] if form.screen == "selecao" else ["cabecalho", "itens", "total"]
        for screen in screens:
            scale = profile_scale(form.rect, flow["telas"][screen]["tamanho"], flow["tolerancia_tamanho_px"])
            state = ("igual ao perfil" if scale == (1.0, 1.0) else
                     f"ajuste automático (escala {scale[0]:.2f})" if scale else "precisa calibrar")
            lines.append(f"  {screen}: janela {r-l}x{b-t}, perfil {flow['telas'][screen]['tamanho']} → {state}")
    return lines


def guided():
    flow = workflow()
    print("Calibração guiada da rotina 316. Para cada tela, aponte os cantos internos de cada campo")
    print("com o mouse e tecle F8. ESC descarta a tela em andamento.\n")
    try:
        sizes = open_sizes(flow)
    except Exception as exc:
        sizes = [f"  (não foi possível listar as janelas da 316: {exc})"]
    if sizes:
        print("Janelas da 316 abertas agora:")
        print("\n".join(sizes))
        print("Telas com 'igual ao perfil' ou 'ajuste automático' não precisam de calibração.\n")
    for screen, hint in GUIDE.items():
        fields = ", ".join(flow["telas"][screen]["campos"])
        answer = input(f"[{screen}] {hint}\nCampos: {fields}\n"
                       "Enter para calibrar esta tela, P para pular, S para sair: ").strip().upper()
        if answer == "S":
            break
        if answer == "P":
            continue
        try:
            with capture_keys():
                calibrate(screen, [])
        except KeyboardInterrupt:
            print("Calibração desta tela descartada.")
        except (RuntimeError, ValueError) as exc:
            print(f"Não calibrada: {exc}")
        flow = workflow()
        print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tela", nargs="?", choices=list(workflow()["telas"]))
    parser.add_argument("campos", nargs="*")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("A calibração requer o WinThor no Windows.")
    dpi_aware()
    try:
        if args.tela:
            with capture_keys():
                calibrate(args.tela, args.campos)
        else:
            guided()
    except KeyboardInterrupt:
        print("Calibração descartada.")
    if not args.tela:
        input("\nCalibração encerrada. Enter para fechar.")
