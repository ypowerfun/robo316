"""Inventário somente leitura de controles da 316 na sessão Windows atual."""
import usar_runtime

usar_runtime.ensure()

import json
import os
import re
from datetime import datetime
from pathlib import Path

from detector import workflow
from dock import survey
from input_reader import ROOT, plain

LABELS = {"TERCEIRO", "FRETE DESPACHO", "TRANSPORTADORA", "FILIAL", "FILIAL NF", "TIPO VENDA",
          "CODIGO", "CLIENTE", "ITENS", "TOTAL", "GRAVAR", "CONTINUAR", "SIM", "QTDE",
          "INCLUIR", "INICIAR PEDIDO DE VENDA", "OBS", "FECHAR", "SELECIONAR CLIENTE",
          "DESEJA ALTERAR O TIPO DE ENTREGA", "DESCRICAO", "QUANTIDADE", "PRODUTO"}
PATTERNS = ("Value", "Invoke", "SelectionItem", "Toggle", "ExpandCollapse", "Grid", "Text",
            "LegacyIAccessible")


def label(name):
    text = plain(name or "").replace("&", "")
    text = re.sub(r"\(?\bF\d{1,2}\b\)?", "", text)
    text = text.strip(" -.:?\t")
    return text if text in LABELS else ""


def native_controls(hwnd, origin):
    import win32gui as gui
    result = []
    def inspect(child, _):
        if gui.IsWindowVisible(child):
            l,t,r,b = gui.GetWindowRect(child)
            result.append({"classe": gui.GetClassName(child), "id": gui.GetDlgCtrlID(child),
                           "retangulo": [l-origin[0],t-origin[1],r-origin[0],b-origin[1]]})
    gui.EnumChildWindows(hwnd, inspect, None)
    return result


def automation():
    import comtypes.client
    module = comtypes.client.GetModule(str(Path(os.environ["SystemRoot"]) / "System32/UIAutomationCore.dll"))
    return module, comtypes.client.CreateObject(module.CUIAutomation, interface=module.IUIAutomation)


def read_tree(hwnd, origin, module, api):
    from collections import deque
    root = api.ElementFromHandle(hwnd)
    walker = api.RawViewWalker
    queue = deque([(root, 0)])
    nodes = []
    limit = 800
    truncated = False
    while queue:
        element, depth = queue.popleft()
        rect = element.CurrentBoundingRectangle
        x, y = origin[:2]
        patterns = [p for p in PATTERNS
                    if element.GetCurrentPropertyValue(getattr(module, "UIA_Is"+p+"PatternAvailablePropertyId")) is True]
        node = {"nivel": depth, "tipo": element.CurrentControlType, "classe": element.CurrentClassName,
                "id": element.CurrentAutomationId, "padroes": patterns, "habilitado": bool(element.CurrentIsEnabled),
                "retangulo": [rect.left-x, rect.top-y, rect.right-x, rect.bottom-y]}
        if not element.CurrentIsPassword:
            name = label(element.CurrentName)
            if name:
                node["rotulo"] = name
        if "Value" in patterns and not element.CurrentIsPassword:
            pattern = element.GetCurrentPattern(module.UIA_ValuePatternId)
            if pattern:
                node["editavel"] = not pattern.QueryInterface(module.IUIAutomationValuePattern).CurrentIsReadOnly
        nodes.append(node)
        child = walker.GetFirstChildElement(element)
        while child:
            if len(nodes) + len(queue) >= limit:
                truncated = True
                break
            queue.append((child, depth+1))
            child = walker.GetNextSiblingElement(child)
    return nodes, truncated


def check_freight_capture(folder, flow):
    """Confere a leitura no último print de uma execução que parou esperando o rádio."""
    from PIL import Image
    from frete_visual import RadioIlegivel, radio_position
    header = flow["telas"]["cabecalho"]
    left, top, right, bottom = header["campos"]["terceiro"]
    x, y = (left+right)//2, (top+bottom)//2
    for log in sorted(folder.glob("*.jsonl"), reverse=True):
        path = log.with_name(log.stem + "-tela.png")
        if not path.is_file():
            continue
        try:
            events = [json.loads(line) for line in log.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        except (OSError, ValueError):
            continue
        if not any(e.get("etapa") == "resposta à seleção de Terceiro" for e in events):
            continue
        result = {"arquivo": path.name}
        try:
            with Image.open(path) as image:
                if any(abs(a-b) > flow["tolerancia_tamanho_px"] for a,b in zip(image.size, header["tamanho"])):
                    return {**result, "leitura": "dimensões diferentes do cabeçalho calibrado"}
                crop = image.crop((x-15, y-14, x+12, y+15))
                selected, _, _ = radio_position(crop, 15, 14)
                result["leitura"] = "marcado" if selected else "desmarcado"
        except (OSError, RadioIlegivel) as exc:
            result["leitura"] = str(exc)
        return result
    return {"leitura": "sem captura correspondente na pasta execucoes"}


def inspect():
    import win32gui as gui
    flow = workflow()
    _, _, forms, clients = survey(flow)
    report = {"modo": "somente leitura", "graphon_detectado": bool(clients), "telas": []}
    report["captura_do_frete"] = check_freight_capture(ROOT / "execucoes", flow)
    if not forms:
        report["resultado"] = "316 não identificada. Abra a rotina e execute a verificação novamente."
        return report
    try:
        module, api = automation()
    except Exception as exc:
        report["erro_ui_automation"] = str(exc)
        api = None
    for form in forms:
        row = {"tela": form.screen, "graphon": form.cloud, "embutida": form.embedded,
               "classe_janela": gui.GetClassName(form.hwnd)}
        report["telas"].append(row)
        try:
            row["win32"] = native_controls(form.hwnd, form.rect)
            if api is not None:
                row["ui_automation"], row["leitura_parcial"] = read_tree(form.hwnd, form.rect, module, api)
        except Exception as exc:
            row["erro_leitura"] = str(exc)
    if not any(f.screen == "pedido" for f in forms):
        report["resultado"] = "Apenas a seleção de cliente foi encontrada. Verifique com o cabeçalho do pedido aberto."
    elif "erro_ui_automation" in report or any("erro_leitura" in row for row in report["telas"]):
        report["resultado"] = "Leitura parcial. Consulte o erro registrado no relatório."
    else:
        report["resultado"] = "Inspeção concluída. As ações do pedido precisam de mapeamento por tela."
    return report


def save_report():
    import pythoncom
    pythoncom.CoInitialize()
    try:
        result = inspect()
    except Exception as exc:
        result = {"modo": "somente leitura", "erro_leitura": str(exc)}
    finally:
        pythoncom.CoUninitialize()
    folder = ROOT / "execucoes"
    folder.mkdir(exist_ok=True)
    path = folder / ("Controles-316-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, result.get("resultado") or result.get("erro_leitura")


if __name__ == "__main__":
    from detector import dpi_aware
    dpi_aware()
    path, summary = save_report()
    print(summary)
    print("Relatorio salvo em", path)
