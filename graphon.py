"""Identificação das janelas publicadas no GraphOn e dos cabeçalhos desenhados pelo WinThor."""
import csv
import io
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PureWindowsPath

from PIL import Image, ImageGrab, ImageOps
from ocr import recognize


def client_processes(processes):
    """Clientes GraphOn e auxiliares do mesmo diretório ou da mesma árvore de processos."""
    data = {p["pid"]: p for p in processes}
    clients = set()
    for pid, p in data.items():
        path = PureWindowsPath(p.get("exe") or "")
        parts = {s.casefold() for s in path.parts}
        if ((p.get("name") or "").casefold() == "appcontroller.exe"
                or ("graphon" in parts and ("appcontroller" in parts or "go-global" in parts))):
            clients.add(pid)
    for pid in data:
        parent, visited = pid, set()
        while parent in data and parent not in visited:
            if parent in clients:
                clients.add(pid)
                break
            visited.add(parent)
            parent = data[parent].get("ppid")
    return clients


def screen_name(caption, flow):
    title = " ".join(caption.translate(str.maketrans("–—", "--")).split())
    title = re.sub(r"^(?:TOTVS Cloud - Linha WinThor|WinThor|AppController)\s*[-:|]\s*", "", title, flags=re.I)
    title = re.sub(r"\s+on\s+[\w.-]+\s*$", "", title, flags=re.I)
    title = re.split(r"\s+[-|]\s+(?:GraphOn|AppController|GO-Global|TOTVS Cloud|WinThor)\b", title, flags=re.I)[0]
    for screen, key in (("selecao", "titulo_selecao"), ("pedido", "titulo_pedido")):
        if re.fullmatch(flow[key], title.strip(), re.I):
            return screen
    return None


@dataclass(frozen=True)
class Form:
    hwnd: int
    pid: int
    screen: str
    rect: tuple
    cloud: bool = False
    embedded: bool = False


def words(image, cfg, layout=11):
    tsv = recognize(image, cfg, layout=layout, tsv=True)
    return [(r["text"].strip(), int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"]))
            for r in csv.DictReader(io.StringIO(tsv), delimiter="\t") if r.get("text", "").strip()]


def grab(rect):
    return ImageGrab.grab(bbox=rect, all_screens=True).convert("RGB")


def read_band(image):
    # Contraste para o título branco ou cinza sobre a barra cinza do WinThor.
    return ImageOps.autocontrast(image.convert("L")).resize((image.width * 2, image.height * 2))


@lru_cache(maxsize=32)
def _header(size, pixels, language, executable):
    cfg = {"idioma_ocr": language, "tesseract": executable}
    image = Image.frombytes("L", size, pixels)
    return recognize(read_band(image), cfg, layout=7)


def painted_header(image, cfg, flow):
    height = min(33, image.height)
    strip = image.crop((3, 2, min(620, image.width-3), height)).convert("L")
    text = _header(strip.size, strip.tobytes(), cfg["idioma_ocr"], cfg["tesseract"])
    match = re.search(r"\b316\s*[-–—]\s*Digitar\s+Pedido\s+de\s+Venda\b", text, re.I)
    if not match:
        return None
    suffix = re.sub(r"[^a-zA-Z]", "", text[match.end():]).upper()
    if "TELEMARKETING" in suffix:
        return "pedido"
    return "selecao" if not re.search(r"\bT\s*E\s*L|MARKETING", text[match.end():], re.I) else None


def dimensions(flow, screen):
    return flow["telas"]["selecao" if screen == "selecao" else "cabecalho"]["tamanho"]


def fits(rect, size, tolerance):
    l, t, r, b = rect
    return abs(r-l-size[0]) <= tolerance and abs(b-t-size[1]) <= tolerance


def profile_scale(rect, size, tolerance):
    """Escala (sx, sy) que leva o perfil calibrado à janela atual, ou None.

    Outra escala de tela do Windows (125%, 150%...) amplia a 316 por inteiro:
    largura e altura crescem na mesma proporção e os campos acompanham.
    """
    l, t, r, b = rect
    width, height = r-l, b-t
    if abs(width-size[0]) <= tolerance and abs(height-size[1]) <= tolerance:
        return 1.0, 1.0
    sx, sy = width/size[0], height/size[1]
    # A borda da janela não acompanha a escala: tolerar alguns pixels de diferença.
    if 0.7 <= sx <= 3.0 and abs(sx-sy) <= 0.03 + 2*tolerance/max(size):
        return sx, sy
    return None


def scale_box(box, scale):
    sx, sy = scale
    x1, y1, x2, y2 = box
    return round(x1*sx), round(y1*sy), round(x2*sx), round(y2*sy)


def border_runs(image, widths, tolerance):
    """Localiza bordas superiores horizontais com a largura física do formulário."""
    # Reduz o custo de busca. A posição é refinada pela linha e coluna no original.
    img = image.convert("L")
    step = 2
    small = img.resize(((img.width+1)//2, (img.height+1)//2), Image.Resampling.NEAREST)
    # RLE por regex sobre bytes (a varredura ocorre em C).
    pattern = re.compile(rb"(.)\1{" + str(max(20,(min(widths)-tolerance)//2-2)).encode() + rb",}", re.S)
    candidates = []
    data = small.tobytes()
    for y in range(small.height):
        for run in pattern.finditer(data, y*small.width, (y+1)*small.width):
            width = step*(run.end()-run.start())
            if not any(abs(width-w) <= tolerance+4 for w in widths):
                continue
            x = step*(run.start()-y*small.width)
            top = y*step
            if any(abs(x-a)<5 and 0 <= top-b < 48 for a,b,_ in candidates):
                continue
            candidates.append((x, top, width))
    return candidates


def embedded_form(image, flow, cfg, preferred=None):
    sizes = {s: dimensions(flow, s) for s in ("selecao", "pedido")}
    tol = flow["tolerancia_tamanho_px"]
    runs = border_runs(image, [s[0] for s in sizes.values()], tol)
    if preferred in sizes:
        runs.sort(key=lambda run: abs(run[2] - sizes[preferred][0]))
    for x, y, detected_width in runs:
        if y+min(s[1] for s in sizes.values()) > image.height+tol:
            continue
        crop = image.crop((x, y, min(image.width, x+max(s[0] for s in sizes.values())), y+36))
        screen = painted_header(crop, cfg, flow)
        if not screen:
            continue
        w, h = sizes[screen]
        if abs(detected_width-w) > tol+4 or x+w > image.width+tol or y+h > image.height+tol:
            continue
        # A lista de recentes do menu tem o mesmo texto: exigir marca do cabeçalho logo abaixo.
        band = image.crop((x+4, y+28, min(image.width, x+w-2), y+49))
        text = _header(band.size, band.convert("L").tobytes(), cfg["idioma_ocr"], cfg["tesseract"])
        if not re.search(r"WINTHOR|PCSIS\s*316|DISTRIBUI", text, re.I):
            continue
        return screen, (x, y, x+w, y+h)
    return None


def cloud_form(hwnd, pid, title, rect, flow, cfg, *, image_reader=grab, preferred=None):
    screen = screen_name(title, flow)
    tol = flow["tolerancia_tamanho_px"]
    # Janelas publicadas com título próprio podem estar redimensionadas; a execução
    # mantém a conferência de tamanho antes de usar os campos calibrados.
    if screen:
        return Form(hwnd, pid, screen, rect, True)
    l,t,r,b = rect
    if r-l < 360 or b-t < 280:
        return None
    for candidate in ("selecao", "pedido"):
        if fits(rect, dimensions(flow, candidate), tol):
            actual = painted_header(image_reader((l,t,r,t+35)), cfg, flow)
            if actual == candidate:
                return Form(hwnd, pid, actual, rect, True)
    if r-l < min(dimensions(flow, "selecao")[0], dimensions(flow, "pedido")[0])-tol:
        return None
    found = embedded_form(image_reader(rect), flow, cfg, preferred)
    if found:
        screen, (x,y,x2,y2) = found
        return Form(hwnd, pid, screen, (l+x,t+y,l+x2,t+y2), True, True)
    return None
