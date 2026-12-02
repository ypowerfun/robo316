"""Posicionamento do painel sem tomar o foco do WinThor."""
from detector import workflow
from graphon import Form, client_processes, cloud_form, screen_name
from input_reader import settings


def classify(executable, title, flow):
    """Identifica a família e o número da rotina pelos nomes reais do WinThor."""
    import re
    name = executable.upper()
    routine = re.fullmatch(r"PCSIS(\d+)(?:[A-Z]*)\.EXE", name)
    manager = name in {n.upper() for n in flow["executaveis_menu"]}
    labelled = bool(re.search(r"\bWinThor\b", title, re.I)) and name.startswith(("PC", "WINTHOR", "TOTVS"))
    target = name == flow["processo"].upper() and any(
        re.fullmatch(flow[k], title, re.I) for k in ("titulo_selecao", "titulo_pedido"))
    title_number = re.match(r"^\s*(\d+)\s*[-–]", title)
    number = routine[1] if routine else (title_number[1] if labelled and title_number else "")
    return bool(routine or manager or labelled), number, target


def ordered_forms(forms, gui, foreground, flow):
    """Prioriza a tela visível. Um proxy e seu filho podem descrever a mesma seleção."""
    def geometry_error(f):
        l, t, r, b = f.rect
        size = flow["telas"]["selecao" if f.screen == "selecao" else "cabecalho"]["tamanho"]
        return abs(r-l-size[0]) + abs(b-t-size[1])

    def priority(f):
        root = gui.GetAncestor(f.hwnd, 2)
        l, t, r, b = f.rect
        hit = gui.WindowFromPoint((l+18, t+15))
        exposed = hit == f.hwnd or bool(hit and gui.IsChild(f.hwnd, hit))
        return (gui.IsIconic(root), not gui.IsWindowEnabled(f.hwnd), not exposed,
                root != foreground, geometry_error(f), f.embedded)
    result = []
    # Escolher o representante do mesmo formulário independentemente de quem tem foco.
    for form in sorted(forms, key=lambda f: (geometry_error(f), f.embedded, f.hwnd)):
        for other in result:
            if (form.pid, form.cloud, form.screen) != (other.pid, other.cloud, other.screen):
                continue
            same_area = max(abs(a-b) for a,b in zip(form.rect, other.rect)) <= 4
            if same_area and (form.hwnd == other.hwnd or gui.IsChild(form.hwnd, other.hwnd)
                              or gui.IsChild(other.hwnd, form.hwnd)):
                break
        else:
            result.append(form)
    # A ordem Z do Windows desempata janelas independentes.
    chosen = set(result)
    return sorted(dict.fromkeys(f for f in forms if f in chosen), key=priority)


def batch_form(forms, bound=None):
    selections = [f for f in forms if f.screen == "selecao"]
    if bound is not None:
        if bound.screen != "selecao":
            raise RuntimeError("Volte à tela Selecionar Cliente da janela vinculada ao painel.")
        for f in selections:
            if (f.pid, f.hwnd, f.cloud) == (bound.pid, bound.hwnd, bound.cloud):
                if bound.embedded and max(abs(a-b) for a,b in zip(f.rect, bound.rect)) > 4:
                    continue
                return f
        raise RuntimeError("A seleção vinculada ao painel mudou ou foi fechada. Aguarde o painel se fixar na 316 desejada.")
    if len(selections) == 1:
        return selections[0]
    raise RuntimeError("Traga a 316 desejada para a frente em Selecionar Cliente e aguarde o painel se fixar.")


def survey(flow=None, cfg=None):
    import psutil
    import win32gui as g
    import win32process as wp
    import pywintypes
    import re
    flow, cfg = flow or workflow(), cfg or settings()
    rows = [p.info for p in psutil.process_iter(["pid", "name", "exe", "ppid"], ad_value=None)]
    names = {p["pid"]: p.get("name") or "" for p in rows}
    remote = client_processes(rows)
    detected = bool(remote) or any(classify(name, "", flow)[0] for name in set(names.values()))
    forms, routines = [], {}
    active = g.GetForegroundWindow()
    def inspect(root):
        nonlocal detected
        if not g.IsWindowVisible(root):
            return
        pid = wp.GetWindowThreadProcessId(root)[1]
        name = names.get(pid, "")
        title = g.GetWindowText(root)
        known, number, target = classify(name, title, flow)
        detected |= known
        if number and title and (number not in routines or title.lstrip().startswith(number)):
            routines[number] = title
        if target:
            forms.append(Form(root, pid, screen_name(title, flow), g.GetWindowRect(root)))
        if target or pid not in remote:
            return
        # Controles locais com o título da rotina também ocorrem em sessões publicadas.
        handles = []
        def child(h, _):
            if g.IsWindowVisible(h):
                l,t,r,b = g.GetWindowRect(h)
                if r-l >= 350 and b-t >= 250 and screen_name(g.GetWindowText(h), flow):
                    handles.append(h)
        g.EnumChildWindows(root, child, None)
        for h in handles or [root]:
            caption = g.GetWindowText(h)
            match = re.match(r"^\s*(\d+)\s*[-–]\s*\S", caption)
            if match:
                routines[match[1]] = caption
            rect = g.GetWindowRect(h)
            if screen_name(caption, flow):
                form = cloud_form(h, pid, caption, rect, flow, cfg)
            elif (not g.IsIconic(root) and not match
                  and g.GetAncestor(g.WindowFromPoint(((rect[0]+rect[2])//2, rect[1]+12)) or root, 2) == root):
                form = cloud_form(h, pid, caption, rect, flow, cfg)
            else:
                form = None
            if form and form.embedded:
                l,t,r,b = form.rect
                owner = g.WindowFromPoint((l+18,t+15))
                if not owner or g.GetAncestor(owner, 2) != root:
                    continue
            if form:
                forms.append(form)
                routines["316"] = "316 - Digitar Pedido de Venda"
    def collect(h, _):
        try:
            inspect(h)
        except pywintypes.error:
            pass  # A janela pode fechar enquanto EnumWindows está em andamento.
    g.EnumWindows(collect, None)
    return detected, routines, ordered_forms(forms, g, active, flow), remote


def connection_details():
    """Metadados das janelas publicadas; não consulta os campos das telas."""
    import psutil
    import win32gui as g
    import win32process as wp
    rows = [p.info for p in psutil.process_iter(["pid", "name", "exe", "ppid"], ad_value=None)]
    clients = client_processes(rows)
    names = {p["pid"]: p.get("name") or "GraphOn" for p in rows}
    lines = []
    def collect(h, _):
        pid = wp.GetWindowThreadProcessId(h)[1]
        if pid in clients and g.IsWindowVisible(h):
            l,t,r,b = g.GetWindowRect(h)
            lines.append(f"{names[pid]} · {g.GetClassName(h)} · {r-l}×{b-t}\n{g.GetWindowText(h)[:160]}")
    g.EnumWindows(collect, None)
    if lines:
        return "Janelas do AppController nesta sessão Windows\n\n" + "\n\n".join(lines[:12])
    if clients:
        return "O AppController está em execução. Ainda não há uma janela visível dele nesta sessão Windows."
    return "O Windows ainda não informou um processo do GraphOn AppController nesta sessão."


def inventory():
    detected, routines, forms, _ = survey()
    return detected, routines, forms[0].hwnd if forms else None


def find_form():
    return inventory()[2]


WIDTH = 320


def position(h, move_form=False, rect=None):
    import win32api as a
    import win32gui as g
    import win32con as c
    monitor = a.MonitorFromWindow(h, 2)
    ml, mt, mr, mb = a.GetMonitorInfo(monitor)["Work"]
    l, t, r, b = rect or g.GetWindowRect(h)
    move_form = move_form and rect is None and g.GetAncestor(h, 2) == h
    if move_form and g.GetWindowPlacement(h)[1] == c.SW_SHOWMAXIMIZED and mr-r < WIDTH and l-ml < WIDTH:
        g.ShowWindow(h, c.SW_RESTORE)
        l, t, r, b = g.GetWindowRect(h)
    gap = 2
    if mr-r >= WIDTH+gap:
        x = r+gap
    elif l-ml >= WIDTH+gap:
        x = l-WIDTH-gap
    elif move_form and mr-ml >= r-l+WIDTH+gap:
        left = mr-WIDTH-gap-(r-l)
        g.SetWindowPos(h, 0, left, t, 0, 0, c.SWP_NOACTIVATE | c.SWP_NOZORDER | c.SWP_NOSIZE)
        x = mr-WIDTH
    else:
        # Se outro monitor for contíguo, use a faixa ao lado da janela.
        for mon, _, _ in a.EnumDisplayMonitors():
            al, at, ar, ab = a.GetMonitorInfo(mon)["Work"]
            for side in (r+gap, l-WIDTH-gap):
                if al <= side and side+WIDTH <= ar and at <= t < ab-350:
                    return side, t, min(max(b-t, 480), ab-t)
        return None
    height = min(max(b-t, 480), mb-mt)
    return x, min(max(t, mt), mb-height), height
