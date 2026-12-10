"""Adaptador Windows. As coordenadas são relativas ao retângulo de cada janela."""
from contextlib import contextmanager
import ctypes
import csv
import io
import json
import re
import time

from input_reader import ROOT, cnpj_digits, plain
from ocr import recognize


# Somente estes campos exibem identificadores inteiros ou códigos de filial.
OCR_CODE_FIELDS = {"cliente", "produto", "transportadora", "tipo_venda", "filial", "filial_nf", "pedido", "contador"}


def read_ocr_field(field, text):
    if field not in OCR_CODE_FIELDS:
        return text
    identifier = r"[0-9]+[A-Z]?" if field in ("filial", "filial_nf") else r"[0-9]+"
    # No GraphOn, o OCR às vezes lê um sinal depois do último caractere do código.
    match = re.fullmatch(rf"({identifier})[ \t]*[,.'’`]", text)
    return match[1] if match else text


def customer_field_ocr(image, field, cfg):
    from PIL import ImageOps, ImageStat
    gray = image.convert("L")
    w,h = gray.size
    # Elimina linhas de moldura inteiras, sem cortar dígitos alinhados à direita.
    x1,y1,x2,y2 = 0,0,w,h
    background = ImageStat.Stat(gray).median[0]
    for y in range(min(3,h)):
        if gray.crop((0,y,w,y+1)).getextrema()[1] < background - 30:
            y1 = y+1
        if gray.crop((0,h-1-y,w,h-y)).getextrema()[1] < background - 30:
            y2 = h-y-1
    if y1 >= y2:
        return ""
    for x in range(min(3,w)):
        if gray.crop((x,y1,x+1,y2)).getextrema()[1] < background - 30:
            x1 = x+1
        if gray.crop((w-1-x,y1,w-x,y2)).getextrema()[1] < background - 30:
            x2 = w-1-x
    if x1 >= x2:
        return ""
    gray = gray.crop((x1,y1,x2,y2))
    # Usar somente os pixels de texto separa o código da borda clara do controle.
    ink = gray.point(lambda v: 255 if v < background - 45 else 0)
    bounds = ink.getbbox()
    if not bounds:
        return ""
    line = ImageOps.expand(ImageOps.invert(ink.crop(bounds)), border=5, fill=255)
    text = recognize(line.resize((line.width*3, line.height*3)), cfg, layout=7)
    return read_ocr_field(field, text.strip())


def free_text_ocr(image, cfg):
    """Lê um campo de texto livre (ex.: Obs. 2) sem a moldura esquerda do controle."""
    from PIL import Image, ImageOps
    gray = image.convert("L")
    if gray.width < 8 or gray.height < 6:
        return ""
    inner = ImageOps.expand(gray.crop((3, 2, gray.width-1, gray.height-1)), border=6, fill=255)
    zoom = inner.resize((inner.width*4, inner.height*4), Image.Resampling.LANCZOS)
    return recognize(zoom, cfg, layout=7).strip()


def text_key(value):
    """Letras e dígitos na ordem digitada. O OCR pode fundir espaços ou ler a borda como '|'."""
    return re.sub(r"[^A-Z0-9]", "", normalized(value))


# Glifos da fonte de 8 px dos edits da 316 publicada no GraphOn, binarizados
# em tons de cinza < 160 (capturas da rotina real). O desenho é fixo: comparar
# pixel a pixel é exato onde o OCR troca 5 por 3/9 e lê "12" como "fiz".
GLYPHS = {
    "0": ".###.|#...#|#...#|#...#|#...#|#...#|#...#|.###.",
    "1": ".#.|##.|.#.|.#.|.#.|.#.|.#.|###",
    "2": "####.|...#.|...#.|...#.|..#..|.#...|#....|#####",
    "3": "####|...#|...#|.##.|...#|...#|...#|###.",
    "4": "...##.|..###.|..#.#.|.#..#.|######|....#.|....#.|....#.",
    "5": "####|#...|#...|####|...#|...#|...#|###.",
    "6": "..###|.#...|#....|####.|#...#|#...#|##..#|.###.",
    "7": "#####|...##|...#.|..##.|..#..|.##..|.#...|##...",
    "8": ".###.|#...#|#...#|.###.|#...#|#...#|#...#|.###.",
    "9": ".###.|#...#|#...#|#...#|.####|....#|...##|.###.",
    "U": "#....#|#....#|#....#|#....#|#....#|#....#|#....#|.####.",
    ",": "##|#.|#.",
}
GLYPH_OFFSET = {",": 6}  # A vírgula começa na sétima linha dos dígitos.


def glyph_text(gray):
    """Decodifica a linha de um edit pela fonte fixa; None se houver glifo desconhecido."""
    w, h = gray.size
    lo, hi = gray.getextrema()
    if hi - lo < 40:
        return ""
    if lo > 60:  # Texto cinza de campo desabilitado.
        from PIL import ImageOps
        gray = ImageOps.autocontrast(gray)
    px = gray.load()
    ink = [[px[x, y] < 160 for x in range(w)] for y in range(h)]
    if sum(map(sum, ink)) > w*h/2:
        # Texto selecionado: letras claras sobre a faixa azul.
        ink = [[not v for v in row] for row in ink]
    # O cursor de edição é um traço de 1 px mais alto que os dígitos.
    for x in range(w):
        rows = [y for y in range(h) if ink[y][x]]
        left = x > 0 and any(ink[y][x-1] for y in range(h))
        right = x < w-1 and any(ink[y][x+1] for y in range(h))
        if rows and not left and not right and rows[-1]-rows[0] >= 9:
            for y in rows:
                ink[y][x] = False
    used = [x for x in range(w) if any(ink[y][x] for y in range(h))]
    if not used:
        return ""
    top = min(y for y in range(h) if any(ink[y]))
    templates = {c: [row for row in g.split("|")] for c, g in GLYPHS.items()}

    def mismatch(char, x0):
        rows = templates[char]
        tw, off = len(rows[0]), GLYPH_OFFSET.get(char, 0)
        if x0 + tw > w:
            return None
        errors = 0
        for y in range(top-1, top+10):
            for dx in range(tw):
                inside = 0 <= y-top-off < len(rows)
                want = inside and rows[y-top-off][dx] == "#"
                have = 0 <= y < h and ink[y][x0+dx]
                errors += want != have
        return errors

    text, x = "", used[0]
    while x <= used[-1]:
        if not any(ink[y][x] for y in range(h)):
            x += 1
            continue
        scored = [(e, -len(templates[c][0]), c) for c in templates
                  if (e := mismatch(c, x)) is not None]
        if not scored:
            return None
        errors, width, char = min(scored)
        if errors > 1:
            return None
        text += char
        x -= width  # O glifo seguinte pode vir encostado (ex.: 200, 2U).
    return text


CODE_DIGITS = str.maketrans({"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "T": "1",
                             "Z": "2", "S": "5", "B": "8", "G": "6"})


def confirms(expect, value):
    """O valor lido confirma o esperado (texto exato ou critério, ex.: quantidade decimal)."""
    if expect is None or not value:
        return False
    try:
        return bool(expect(value)) if callable(expect) else value == expect
    except (ValueError, ArithmeticError):
        return False


def normalized_glyphs(gray, scale):
    """Reduz um recorte ampliado pelo Windows para a fonte de 8 px (alternativa à leitura exata)."""
    from PIL import Image
    w, h = round(gray.width/scale), round(gray.height/scale)
    if w < 6 or h < 6:
        return []
    return [gray.resize((w, h), resample) for resample in (Image.Resampling.BOX, Image.Resampling.BILINEAR)]


def short_code_ocr(image, field, cfg, *, exact_only=False, scale=1.0, expect=None):
    """Lê códigos curtos (filial, filial NF, tipo de venda, produto, Qtde).

    No GraphOn os dígitos têm 8 px de altura e traço de 1 px: ampliados em
    bloco, o OCR lê "12" como "fiz". Os glifos são isolados da moldura,
    ampliados com suavização, binarizados e engrossados antes da leitura.

    Com a janela ampliada pelo Windows (scale > 1), a fonte deixa de ser exata: a
    leitura usa as variantes do OCR em tamanho proporcional e, quando o valor
    esperado é informado (ex.: o código digitado), aceita a variante que o confirma.
    """
    from PIL import Image, ImageFilter, ImageOps
    from collections import Counter
    gray = image.convert("L")
    w, h = gray.size
    scaled = abs(scale - 1) > 0.02
    if w < 6 or h < 6:
        return None if exact_only else ""
    dark = lambda v: v < 200
    px = gray.load()
    # Linhas e colunas da moldura (relevo cinza) delimitam a área do texto,
    # mesmo quando a janela remota desloca o campo em alguns pixels.
    rows = [y for y in range(h) if sum(dark(px[x, y]) for x in range(w)) > w*0.75]
    y1 = max([y+1 for y in rows if y < h//2], default=0)
    y2 = min([y for y in rows if y >= h//2], default=h)
    # As colunas são medidas só entre as linhas da moldura: o rótulo acima
    # do campo não pode fazer um dígito "1" parecer borda.
    def longest_run(x):
        best = run = 0
        for y in range(y1, y2):
            run = run + 1 if dark(px[x, y]) else 0
            best = max(best, run)
        return best
    # Moldura ou cursor: coluna quase toda escura ou com um traço contínuo mais alto que os
    # dígitos (8 px na fonte da 316; o cursor tem a altura da linha, cerca de 13 px).
    tall = max(11, round(11*scale))
    cols = [x for x in range(w) if sum(dark(px[x, y]) for y in range(y1, y2)) > (y2-y1)*0.85
            or longest_run(x) >= tall]
    # Moldura esquerda: colunas desse tipo antes de qualquer dígito. Depois do texto, a primeira
    # é o cursor de edição (ou a moldura direita) e o texto termina antes dela. Com um código de
    # um dígito ("1"), o cursor cai na metade esquerda e antes era tomado pela moldura esquerda,
    # apagando o dígito da leitura (o robô via o campo vazio e esperava a Filial NF).
    flagged = set(cols)
    # O relevo cinza ao lado da moldura não conta como texto.
    text = [x for x in range(w) if not flagged & {x-1, x, x+1}
            and sum(dark(px[x, y]) for y in range(y1, y2)) >= 2]
    lefts = [x for x in cols if x < w//2 and not any(t < x for t in text)]
    x1 = max(lefts, default=-1) + 1
    after = [x for x in cols if x >= x1]
    x2 = w
    if after:
        # Ampliado pelo Windows, o cursor borra a coluna vizinha ao último dígito:
        # cortar na coluna mais escura do traço preserva o fim do dígito.
        group = [after[0]]
        for x in after[1:]:
            if x != group[-1] + 1:
                break
            group.append(x)
        x2 = max(group, key=lambda x: (sum(255-px[x, y] for y in range(y1, y2)), -x))
    if x2 - x1 < 3 or y2 - y1 < 3:
        return ""
    area = gray.crop((x1, y1, x2, y2))
    bounds = area.point(lambda v: 255 if dark(v) else 0).getbbox()
    if not bounds:
        return ""
    exact_pattern = r"[0-9]+(?:,[0-9]+)?" if field == "quantidade" else (
        r"[0-9]+[A-Z]?" if field in ("filial", "filial_nf") else r"[0-9]+")
    exact = glyph_text(area)
    if exact is not None and (exact == "" or re.fullmatch(exact_pattern, exact)):
        if not scaled or confirms(expect, exact):
            return exact
    if scaled:
        for small in normalized_glyphs(area, scale):
            decoded = glyph_text(small)
            if confirms(expect, decoded):
                return decoded
    if exact_only and not scaled:
        return None
    l, t, r, b = bounds
    glyphs = area.crop((max(l-1, 0), max(t-1, 0), min(r+1, area.width), min(b+1, area.height)))
    # Campo desabilitado ou captura comprimida deixa o texto cinza.
    glyphs = ImageOps.autocontrast(glyphs)
    letter = field in ("filial", "filial_nf")
    alphabet = "0123456789" + ("ABCDEFGHIJKLMNOPQRSTUVWXYZ" if letter else "")
    pattern = r"[0-9]+[A-Z]?" if letter else r"[0-9]+"
    if field == "quantidade":
        alphabet, pattern = "0123456789,", r"[0-9]+(?:,[0-9]+)?"
    votes = Counter()
    observations = []
    variants = ((6, Image.Resampling.BICUBIC, 150), (8, Image.Resampling.BICUBIC, 150),
                (6, Image.Resampling.LANCZOS, 150), (8, Image.Resampling.LANCZOS, 150),
                (10, Image.Resampling.BICUBIC, 190))
    source = glyphs
    if scaled:
        # Na janela ampliada pelo Windows os glifos já chegam suavizados: o recorte
        # inteiro do campo, ampliado menos e sem engrossar, preserva o 5 e o 2.
        source = ImageOps.autocontrast(area)
        variants = ((3, Image.Resampling.LANCZOS, None), (4, Image.Resampling.LANCZOS, 150),
                    (3, Image.Resampling.LANCZOS, 150), (5, Image.Resampling.LANCZOS, None),
                    (6, Image.Resampling.BICUBIC, 150))
    for zoom_factor, resample, threshold in variants:
        factor = zoom_factor / scale if scaled else zoom_factor
        zoom = source.resize((max(1, round(source.width*factor)), max(1, round(source.height*factor))), resample)
        if threshold:
            zoom = zoom.point(lambda v: 0 if v < threshold else 255)
            if not scaled:
                zoom = zoom.filter(ImageFilter.MinFilter(3))
        raw = recognize(ImageOps.expand(zoom, border=20, fill=255), cfg, layout=7,
                        whitelist=alphabet)
        text = re.sub(r"\s", "", raw).upper()
        observations.append(text[:12])
        if not text:
            continue
        # Só o último caractere de filial pode ser letra (ex.: 2U, 4E).
        head, tail = (text[:-1], text[-1]) if letter else (text, "")
        value = head.translate(CODE_DIGITS) + tail
        if letter and len(text) == 1:
            value = text.translate(CODE_DIGITS)
        if re.fullmatch(pattern, value):
            if confirms(expect, value):
                return value
            votes[value] += 1
            if votes[value] == 2 and expect is None:
                return value
    if votes and expect is not None:
        value, count = votes.most_common(1)[0]
        if count >= 2:
            return value
    if exact_only:
        return None
    return "OCR [" + " / ".join(observations) + "]"


def order_number_ocr(image, cfg):
    """Lê o Nº Pedido alinhado à direita, preservando os dígitos em negrito."""
    from PIL import Image, ImageOps
    from collections import Counter
    gray = image.convert("L")
    if gray.width < 8 or gray.height < 8:
        return ""
    # O campo clássico tem relevo em cima e à esquerda. A última coluna
    # pode conter o último dígito nos perfis calibrados pelo operador.
    inner = gray.crop((2, 3, gray.width, gray.height-1))
    ink = ImageOps.autocontrast(inner)
    canvases = (inner, ink, gray)
    votes = Counter()
    observations = []
    for block, scale in zip(canvases, (4, 5, 3)):
        padded = ImageOps.expand(block, border=5, fill=255)
        zoom = padded.resize((padded.width*scale, padded.height*scale), Image.Resampling.LANCZOS)
        raw = recognize(zoom, cfg, layout=7)
        observations.append(raw.strip()[:32])
        value = read_ocr_field("pedido", raw.strip())
        if re.fullmatch(r"[0-9]{3,}", value):
            votes[value] += 1
            if votes[value] == 2:
                return value
    # Manter as tentativas para o diagnóstico, sem escolher um valor incerto.
    return "OCR [" + " / ".join(observations) + "]"


def caption_has(image, label, cfg):
    """Procura o rótulo de uma aba. Retorna (encontrado, leituras para o diagnóstico)."""
    from PIL import Image, ImageOps
    # A borda da janela encostada no texto (ex.: "Obs.:" na aba Total) faz o OCR
    # devolver vazio. Uma margem branca isola o rótulo sem mudar a região calibrada.
    gray = image.convert("L")
    padded = ImageOps.expand(gray, border=8, fill=255)
    variants = ((image.resize((image.width*3, image.height*3)), 11),
                (padded.resize((padded.width*3, padded.height*3), Image.Resampling.LANCZOS), 11),
                (padded.resize((padded.width*4, padded.height*4), Image.Resampling.LANCZOS), 7))
    captions = []
    for variant, layout in variants:
        caption = recognize(variant, cfg, layout=layout)
        if label in normalized(caption):
            return True, captions
        captions.append(caption.strip()[:40])
    return False, captions


def painted_buttons(image, labels, cfg, origin=(0, 0)):
    """Centros dos botões desenhados cujo rótulo está em labels.

    O OCR da caixa inteira não lê o botão em foco: a moldura escura e a letra
    sublinhada (&Sim) somem na leitura. Cada botão é localizado pela borda
    inferior e pela borda direita escuras e lido separadamente.
    """
    from PIL import Image, ImageOps
    accepted = {re.sub(r"[^A-Z]", "", normalized(x)) for x in labels}
    gray = image.convert("L")
    width, height = gray.size
    dark = gray.point(lambda v: 1 if v <= 145 else 0).tobytes()
    edge = re.compile(rb"(?<!\x01)\x01{45,140}(?!\x01)")
    seen, found = [], []
    for y in range(20, height):
        for run in edge.finditer(dark, y*width, (y+1)*width):
            left, right = run.start() - y*width, run.end() - y*width
            if any(abs(left-a) <= 4 and abs(right-b) <= 4 and 0 <= y-c <= 4 for a, b, c in seen):
                continue
            seen.append((left, right, y))
            # A borda direita do botão desce até a borda inferior.
            column = [dark[yy*width + right-1] for yy in range(y-16, y)]
            if sum(column) < 13:
                continue
            cell = ImageOps.expand(gray.crop((left+3, y-22, right-3, y-2)), border=6, fill=255)
            for scale, layout in ((4, 7), (3, 8), (4, 8)):
                zoom = cell.resize((cell.width*scale, cell.height*scale), Image.Resampling.LANCZOS)
                text = re.sub(r"[^A-Z]", "", normalized(recognize(zoom, cfg, layout=layout)))
                if text in accepted:
                    found.append((origin[0] + (left+right)//2, origin[1] + y-12))
                    break
    return found


def painted_radio(image, expected_x, expected_y):
    from frete_visual import RadioIlegivel, radio_position
    try:
        return radio_position(image, expected_x, expected_y)
    except RadioIlegivel as exc:
        raise Loading(str(exc)) from exc


# Formato de recibo emitido inclusive para pedidos gravados com posição B.
SAVED_NUMBER = re.compile(r"\bPEDIDO\s+GRAVADO\s+COM\s+[O0]\s+NUMERO\s*[:.]?\s*(\d{3,})\b")


def receipt_numbers(message, rules):
    return set(re.findall(rules["numero"], message, re.I)) | set(SAVED_NUMBER.findall(normalized(message)))


def workflow():
    flow = json.loads((ROOT / "workflow_316.json").read_text(encoding="utf-8"))
    # Perfis já calibrados conservam as posições. Os dois campos ficam na linha do código.
    fields = flow["telas"]["selecao"]["campos"]
    l,t,r,b = fields["cliente"]
    fields.setdefault("nome", [r+9, t, r+276, b])
    fields.setdefault("cnpj", [l+598, t, l+705, b])
    header = flow["telas"]["cabecalho"]["campos"]
    l,t,r,b = header["cliente"]
    header.setdefault("cnpj", [l+351,t,l+471,b])
    l,t,r,b = header["transportadora"]
    header.setdefault("nome_transportadora", [r+30, t+2, r+274, b-2])
    flow["telas"]["itens"]["campos"].setdefault("grade", [8, 204, 575, 435])
    # Após o F2, sem valor de frete: "Deseja alterar o frete para gratuito?" (resposta: Não).
    flow["dialogos"].setdefault("frete_gratuito", "frete para gratuito")
    return flow


def dpi_aware():
    # Chamar antes de criar qualquer janela Tk.
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    ctypes.windll.user32.SetProcessDPIAware()


def calibration_message(screen, size, profile):
    return (f"A janela {screen} tem {size[0]}x{size[1]} px e o perfil calibrado {profile[0]}x{profile[1]} px, "
            "sem proporção que permita o ajuste automático. Clique em \"Calibrar telas…\" no painel "
            "(ou abra \"Calibrar 316.cmd\") com essa tela da 316 aberta.")


def closed_window(exc):
    """Erro do Windows para identificador de janela que deixou de existir (1400)."""
    code = getattr(exc, "winerror", None)
    if code is None and type(exc).__name__ == "error" and exc.args and isinstance(exc.args[0], int):
        code = exc.args[0]
    return code == 1400


class Loading(RuntimeError):
    """Estado transitório observado durante a leitura da tela."""


class Covered(Loading):
    """O ponto do campo ainda não está livre para o robô."""


class ActiveLoading(Loading):
    """Mensagem explícita de progresso do WinThor."""


def loading_text(value):
    # Restringir aos avisos de progresso; mensagens de falha não autorizam avanço.
    for line in value.splitlines():
        if re.match(r"^(?:POR FAVOR[, ]+)?(?:AGUARDE|CARREGANDO|PROCESSANDO|BUSCANDO DADOS|CONSULTANDO DADOS)\b",
                    normalized(line)):
            return True
    return False


class FocusLost(RuntimeError):
    pass


class ModalOpen(RuntimeError):
    pass


class Stopped(Exception):
    pass


def normalized(value):
    return " ".join(plain(value).replace("&", "").split())


def free_freight_prompt(message, rules):
    """Pergunta da 316 após o F2 quando o pedido não tem valor de frete."""
    compact = normalized(message).replace(" ", "")
    return normalized(rules.get("frete_gratuito", "frete para gratuito")).replace(" ", "") in compact


class Desktop:
    def __init__(self, cfg, stop):
        import psutil
        import win32gui
        import win32process
        import wininput

        self.cfg, self.flow, self.stop = cfg, workflow(), stop
        self.gui, self.process, self.psutil = win32gui, win32process, psutil
        self.native = wininput
        wininput.guard = self.wait_responsive
        self.hwnd = self.pid = None
        self.other_selections = set()
        self.expected_screen = None
        self.freight_anchor = None
        self.customer_tax_ids = {}
        self.waiting = lambda label: None

    def check(self):
        if self.stop.is_set():
            raise Stopped("Parada solicitada.")

    def wait_responsive(self):
        """Segura teclas e cliques enquanto o WinThor/AppController não responde.

        Entradas enviadas a uma janela travada ficam na fila e seriam executadas
        depois, fora do contexto conferido pelo robô.
        """
        if not self.native.hung(self.gui.GetForegroundWindow()):
            return
        start = time.monotonic()
        limit = float(self.cfg.get("tempo_carregamento", 120))
        self.waiting("WinThor sem resposta: nenhum comando é enviado até ele voltar")
        while self.native.hung(self.gui.GetForegroundWindow()):
            self.check()
            if time.monotonic() - start > limit:
                raise RuntimeError(f"O WinThor ficou sem resposta por mais de {limit:.0f} s. "
                                   "Nenhum comando foi enviado durante o travamento.")
            self.stop.wait(0.25)
        self.waiting(f"WinThor voltou a responder após {time.monotonic()-start:.0f} s")
        self.pause(0.5)

    def pause(self, seconds=None):
        if self.stop.wait(self.cfg["intervalo"] if seconds is None else seconds):
            self.check()

    def until(self, probe, label, *, stable=False, timeout=None):
        limit = float(self.cfg.get("tempo_carregamento", 120) if timeout is None else timeout)
        start = time.monotonic()
        last, since, announced = None, start, False
        progress_at = start
        last_issue = ""
        while True:
            self.check()
            try:
                value = probe()
                last_issue = ""
            except ActiveLoading:
                progress_at = time.monotonic()
                value = None
            except Loading as exc:
                last_issue = str(exc)
                value = None
            except Exception as exc:
                # Uma janela temporária do WinThor/AppController (ex.: "Gravando...")
                # pode fechar entre a listagem e a medição: ler de novo.
                if not closed_window(exc):
                    raise
                last_issue = "Uma janela fechou durante a leitura."
                value = None
            now = time.monotonic()
            self.check()
            if value and (not stable or (value == last and now-since >= self.cfg.get("estabilidade", 0.45))):
                return value
            if not value or value != last:
                last, since = value, now
            if limit > 0 and now-progress_at >= limit:
                raise TimeoutError(f"Tempo esgotado aguardando {label}. {last_issue}".strip())
            if not announced and now-start >= 1:
                self.waiting(label)
                announced = True
            self.pause()

    def sample(self, probe, label):
        # Zero, texto vazio e False também podem ser leituras válidas.
        return self.until(lambda: (probe(),), label)[0]

    def title_is(self, hwnd, screen):
        title = self.gui.GetWindowText(hwnd)
        pattern = self.flow["titulo_selecao" if screen == "selecao" else "titulo_pedido"]
        return bool(re.fullmatch(pattern, title, re.I))

    def matches_process(self, hwnd):
        proc_id = self.process.GetWindowThreadProcessId(hwnd)[1]
        if self.pid is not None:
            return proc_id == self.pid
        try:
            return self.psutil.Process(proc_id).name().upper() == self.flow["processo"].upper()
        except (self.psutil.NoSuchProcess, self.psutil.AccessDenied):
            return False

    def attach(self, selected=None):
        if selected is None:
            from dock import batch_form, survey
            native_forms = [f for f in survey(self.flow, self.cfg)[2] if not f.cloud]
            selected = batch_form(native_forms)
        h = selected.hwnd
        if (not self.gui.IsWindow(h) or not self.gui.IsWindowVisible(h)
                or self.process.GetWindowThreadProcessId(h)[1] != selected.pid
                or not self.matches_process(h) or not self.title_is(h, "selecao")):
            raise RuntimeError("A janela 316 vinculada mudou antes do início do lote.")
        self.hwnd, self.pid = h, selected.pid
        if not self.gui.IsWindowEnabled(self.hwnd):
            raise RuntimeError("A seleção de cliente está bloqueada por uma janela.")
        self.check()
        if self.gui.IsIconic(self.hwnd):
            self.gui.ShowWindow(self.hwnd, 9)
        self.gui.SetForegroundWindow(self.hwnd)
        self.until(lambda: self.gui.GetForegroundWindow() == self.hwnd, "foco da rotina 316", timeout=self.cfg["tempo_limite"])

    @contextmanager
    def follow_window(self, screen):
        self.expected_screen = screen
        try:
            yield
        finally:
            self.expected_screen = None

    def foreground(self):
        self.check()
        return self.checked_foreground(self.gui.GetForegroundWindow())

    def checked_foreground(self, h):
        if not h:
            raise Loading("Transição entre janelas.")
        if not self.matches_process(h) or h in self.other_selections:
            if self.expected_screen:
                raise Loading("Aguardando a janela vinculada da 316 voltar ao primeiro plano.")
            raise FocusLost("A rotina perdeu o foco. Execução interrompida.")
        if loading_text(self.gui.GetWindowText(h)):
            raise ActiveLoading("O WinThor informa carregamento.")
        if ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(h)):
            raise Loading("Aguardando resposta do WinThor.")
        return h

    def main(self, screen):
        h = self.foreground()
        if not self.gui.IsWindowEnabled(h):
            raise Loading("Formulário temporariamente desabilitado.")
        if not self.title_is(h, screen):
            if self.modal() is None:
                raise Loading("A aba solicitada ainda não abriu.")
            raise ModalOpen(f"Tela inesperada ao acessar {screen}: {self.gui.GetWindowText(h)}")
        self.hwnd = h
        return h

    def ready_form(self, screen):
        if self.title_is(self.foreground(), screen):
            h = self.main(screen)
            return h if not self.modal() else False
        self.modal()  # Reconhecer avisos de carregamento também entre os formulários.
        return False

    def wait_main(self, screen):
        h = self.until(lambda: self.ready_form(screen), screen, stable=True)
        from dock import position
        if position(h, move_form=True) is None:
            raise RuntimeError("Sem espaço para fixar o painel. Restaure ou reduza a janela da 316.")
        return h

    def box(self, screen, field):
        h = self.main(screen)
        if self.modal():
            raise ModalOpen("Uma mensagem está sobre o formulário.")
        return self.mapped_box(h, screen, field)

    def mapped_box(self, h, screen, field):
        from graphon import profile_scale, scale_box
        rect = l, t, r, b = self.gui.GetWindowRect(h)
        spec = self.flow["telas"][screen]
        scale = profile_scale(rect, spec["tamanho"], self.flow["tolerancia_tamanho_px"])
        if scale is None:
            raise RuntimeError(calibration_message(screen, (r-l, b-t), spec["tamanho"]))
        self.note_scale(screen, scale, (r-l, b-t))
        x1, y1, x2, y2 = scale_box(spec["campos"][field], scale)
        return (l+x1, t+y1, l+x2, t+y2)

    def note_scale(self, screen, scale, size):
        # Registrar uma vez por tela o ajuste automático do perfil (escala do Windows).
        noted = self.__dict__.setdefault("noted_scales", {})
        self.current_scale = scale
        if noted.get(screen) != scale:
            noted[screen] = scale
            if scale != (1.0, 1.0):
                self.waiting(f"perfil de {screen} ajustado à janela {size[0]}x{size[1]} "
                             f"(escala {scale[0]:.2f} x {scale[1]:.2f})")

    def scale_of(self, screen=None):
        """Escala horizontal da tela (1.0 no tamanho calibrado)."""
        noted = self.__dict__.get("noted_scales", {})
        scale = noted.get(screen) if screen else self.__dict__.get("current_scale")
        return (scale or (1.0, 1.0))[0]

    def expected_value(self, field):
        # Valor digitado ou da base: confirma a leitura quando a fonte não é exata.
        return self.__dict__.get("expected", {}).get(field)

    @staticmethod
    def grab(box):
        from PIL import ImageGrab
        return ImageGrab.grab(bbox=box, all_screens=True)

    @staticmethod
    def center(box):
        return ((box[0]+box[2])//2, (box[1]+box[3])//2)

    def control_at(self, pos, parent):
        child = self.gui.WindowFromPoint(pos)
        if not self.hit_belongs(child, parent, pos):
            cls = self.gui.GetClassName(child) if child and self.gui.IsWindow(child) else "sem janela"
            raise Covered(f"Ponto {pos} coberto. Classe {cls}, janela {child}, alvo {parent}.")
        return child

    def hit_belongs(self, child, parent, pos):
        return bool(child and (child == parent or self.gui.IsChild(parent, child)))

    def read(self, screen, field):
        box = self.box(screen, field)
        child = self.control_at(self.center(box), self.hwnd)
        cls = self.gui.GetClassName(child).lower()
        if any(s in cls for s in ("edit", "combo", "memo", "mask")):
            # WM_GETTEXT também lê controles nativos de outro processo.
            return self.native.text(child).strip()
        scale, expect = self.scale_of(screen), self.expected_value(field)
        if screen == "itens" and field in ("produto", "quantidade"):
            # O código do produto é alinhado à direita e, no GraphOn, o último
            # dígito passa da caixa calibrada; a moldura do edit limita a leitura.
            l, t, r, b = box
            image = self.grab((l, t, r+round((8 if field == "produto" else 4)*scale), b))
            value = short_code_ocr(image, field, self.cfg, scale=scale, expect=expect)
            if not value.startswith("OCR ["):
                return value
            image = self.grab(box)
        else:
            image = self.grab(box)
        if field in ("cliente", "transportadora") and abs(scale-1) > 0.02:
            # Janela ampliada pelo Windows: a moldura entra no recorte do OCR comum.
            value = short_code_ocr(image, field, self.cfg, scale=scale, expect=expect)
            if value and not value.startswith("OCR ["):
                return value
        if field == "pedido":
            return order_number_ocr(image, self.cfg)
        if field == "contador":
            # O número é alinhado à direita. Isolar o conteúdo evita ler a
            # borda esquerda como 1 junto de um dígito legítimo (ex.: 13).
            inner = image.crop((3, 4, image.width, image.height-1))
            digits = customer_field_ocr(inner, field, self.cfg)
            if re.fullmatch(r"[0-9]+", digits):
                return digits
        if field == "nome_transportadora":
            return customer_field_ocr(image, field, self.cfg)
        if field == "obs2":
            return free_text_ocr(image, self.cfg)
        if field in ("filial", "filial_nf", "tipo_venda"):
            value = short_code_ocr(image, field, self.cfg, scale=scale, expect=expect)
            if not value.startswith("OCR ["):
                return value
        text = recognize(image.resize((image.width*3, image.height*3)), self.cfg, layout=7)
        result = read_ocr_field(field, text)
        if field in {"transportadora", "contador"} and not re.fullmatch(r"[0-9]+", result):
            # A linha da moldura é confundida com um colchete no GraphOn.
            # Preservar a extremidade onde o valor é alinhado (esquerda no
            # código da transportadora, direita no contador de itens).
            from PIL import ImageOps
            left, top = (1, 2) if field == "transportadora" else (3, 4)
            inner = image.crop((left, top, image.width, image.height-1))
            padded = ImageOps.expand(inner, border=4, fill="white")
            zoom = padded.resize((padded.width*4, padded.height*4))
            return read_ocr_field(field, recognize(zoom, self.cfg, layout=7))
        return result

    def grid_has_item(self, index, item):
        from grade_itens import contains_item
        box = self.box("itens", "grade")
        h = self.hwnd
        l,t,r,b = box
        for point in ((l+2,t+2), (r-2,t+2), (l+2,b-2), (r-2,b-2), self.center(box)):
            self.control_at(point, h)
        frame = self.grab(box)
        if self.foreground() != h or self.box("itens", "grade") != box:
            raise Loading("A grade mudou durante a leitura.")
        return contains_item(frame, index, item.product, item.qty, self.cfg, self.scale_of("itens"))

    def customer_snapshot(self):
        return self.form_snapshot("selecao", ("cliente", "nome", "endereco", "cnpj"))

    def header_recipient(self, expected):
        expected_tax = self.customer_tax_ids.get(expected)
        values = self.form_snapshot("cabecalho", ("cliente", "cnpj"))
        code, tax = values["cliente"], cnpj_digits(values["cnpj"])
        if expected_tax and tax and tax != expected_tax:
            raise Loading("CNPJ no cabeçalho diverge do destinatário.")
        if code == expected or (not re.fullmatch(r"[0-9]+", code) and tax and tax == expected_tax):
            return expected
        raise Loading(f"Destinatário esperado {expected}, código lido {code!r}. {self.coverage_note}".strip())

    def form_snapshot(self, screen, fields):
        h = self.main(screen)
        if self.modal():
            raise ModalOpen("Mensagem sobre o cadastro. Confira a janela da 316.")
        self.coverage_note = ""
        boxes = {f: self.mapped_box(h, screen, f) for f in fields}
        left = min(b[0] for b in boxes.values())
        top = min(b[1] for b in boxes.values())
        frame = self.grab((left, top, max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values())))
        values = {}
        for field, (l,t,r,b) in boxes.items():
            # Uma janela sobre o CNPJ, por exemplo, não impede a leitura dos campos à esquerda.
            points = ((l+1,t+1), self.center((l,t,r,b)), (r-2,b-2))
            try:
                handles = [self.control_at(point, h) for point in points]
            except Covered as exc:
                self.coverage_note = f"{field}: {exc}"
                values[field] = ""
                continue
            child = handles[1]
            native = ""
            if any(tag in self.gui.GetClassName(child).lower() for tag in ("edit","combo","memo","mask")):
                native = self.native.text(child).strip()
            if native:
                values[field] = native
            else:
                crop = frame.crop((l-left,t-top,r-left,b-top))
                # Código e CNPJ na fonte fixa dos edits: leitura exata antes do OCR
                # (o OCR trocou 9 por 3 no CNPJ e o cadastro nunca era confirmado).
                exact = (short_code_ocr(crop, "cliente", self.cfg, exact_only=True, scale=self.scale_of(screen),
                                        expect=self.expected_value(field))
                         if field in ("cliente", "cnpj") else None)
                values[field] = exact or customer_field_ocr(crop, field, self.cfg)
        if self.foreground() != h or self.mapped_box(h, screen, fields[0]) != boxes[fields[0]]:
            raise Loading("O formulário mudou durante a leitura.")
        return values

    def wait_input(self, screen, field=None):
        def available():
            if self.modal():
                raise ModalOpen("Há uma mensagem do WinThor aguardando atendimento.")
            h = self.main(screen)
            if field:
                box = self.mapped_box(h, screen, field)
                control = self.control_at(self.center(box), h)
                if not self.gui.IsWindowEnabled(control):
                    return False
            return h
        return self.until(available, f"{field or screen} disponível para entrada")

    def tab_ready(self, screen):
        # Itens e Total compartilham título e contador com o cabeçalho.
        field = "descricao" if screen == "itens" else "obs2"
        l,t,r,b = self.box(screen, field)
        if screen == "itens":
            box, label = (l, t-22, min(r,l+90), t-1), "DESCRI"
        else:
            left = self.mapped_box(self.hwnd, screen, field)[0] - self.flow["telas"][screen]["campos"][field][0]
            box, label = (left+2, t-28, l-2, t+2), "OBS"
        found, captions = caption_has(self.grab(box), label, self.cfg)
        if not found:
            raise Loading(f"Rótulo {label} da aba {screen} ainda não reconhecido. OCR: {captions}")
        return True

    def click_field(self, screen, field):
        # Recalcular a posição a cada sondagem: a rotina pode mover-se ao abrir o cabeçalho.
        def target():
            pos = self.center(self.box(screen, field))
            h = self.hwnd
            if self.foreground() != h:
                raise Loading("Aguardando foco antes do clique.")
            control = self.control_at(pos, h)
            return pos if self.gui.IsWindowEnabled(h) and self.gui.IsWindowEnabled(control) else False
        pos = self.until(target, f"{screen} / {field} disponível para clique")
        self.check()
        if screen == "cabecalho" and field == "transportadora":
            self.click_freight_point(pos, self.hwnd)
        else:
            self.native.click(pos)

    def click_freight_point(self, pos, hwnd):
        def verify():
            if self.modal():
                raise ModalOpen("Mensagem aberta antes do clique no frete.")
            if self.foreground() != hwnd:
                raise Loading("O foco mudou antes do clique no frete.")
            control = self.control_at(pos, hwnd)
            if not self.gui.IsWindowEnabled(control):
                raise Loading("O campo de frete está desabilitado.")
            self.check()
        verify()
        self.native.click_settled(pos, verify, self.pause)

    def click(self, pos, hwnd):
        if self.until(self.foreground, "janela em foco") != hwnd:
            raise RuntimeError("O foco mudou antes do clique.")
        self.control_at(pos, hwnd)
        self.native.click(pos)

    def press(self, hwnd, key):
        if self.until(self.foreground, "janela em foco") != hwnd:
            raise RuntimeError("O foco mudou antes do atalho.")
        self.native.key(key)

    def key(self, screen, key):
        self.press(self.wait_input(screen), key)
        self.pause()

    def type_character(self, char):
        self.native.character(char)

    def write(self, screen, field, value, *, combo=False, numeric=False):
        from decimal import Decimal, InvalidOperation
        self.click_field(screen, field)
        h = self.wait_input(screen, field)
        self.press(h, "HOME")
        if not combo:
            self.press(h, "SHIFT+END")
        for char in value:
            if self.until(self.foreground, "janela durante o preenchimento") != h:
                raise RuntimeError("O foco mudou durante o preenchimento.")
            self.type_character(char)
        self.pause()
        actual = ""
        expected = self.__dict__.setdefault("expected", {})
        previous = expected.get(field)
        if numeric:
            target = Decimal(value.replace(",", "."))
            expected[field] = lambda read: Decimal(read.replace(",", ".")) == target
        elif field in OCR_CODE_FIELDS:
            expected[field] = value
        def matches():
            nonlocal actual
            actual = self.read(screen, field)
            if numeric:
                try:
                    return Decimal(actual.replace(",", ".")) == Decimal(value.replace(",", "."))
                except InvalidOperation:
                    return False
            if field not in OCR_CODE_FIELDS:
                # Texto livre: conferir todas as letras e dígitos, sem depender dos espaços lidos.
                return text_key(actual) == text_key(value)
            return actual == value
        try:
            self.until(matches, f"atualização do campo {field}")
        except TimeoutError as exc:
            raise RuntimeError(f"{field}: solicitado {value!r}, última leitura {actual!r}.") from exc
        finally:
            if previous is None:
                expected.pop(field, None)
            else:
                expected[field] = previous

    def freight_radio(self):
        """Identifica o botão nativo ou localiza o círculo ao lado do texto no GraphOn."""
        box = self.box("cabecalho", "terceiro")
        x, y = self.center(box)
        child = self.control_at((x, y), self.hwnd)
        cls = self.gui.GetClassName(child).lower()
        if ("radiobutton" in cls or
                (cls == "button" and self.gui.GetWindowLong(child, -16) & 15 in (4, 9))):
            if normalized(self.native.text(child)) != "TERCEIRO":
                raise Loading("A opção de frete sob o ponto calibrado não é Terceiro.")
            result = ctypes.c_size_t()
            if not ctypes.windll.user32.SendMessageTimeoutW(
                    ctypes.c_void_p(child), 0xF0, 0, 0, 2, 1000, ctypes.byref(result)):
                raise Loading("Frete Despacho ainda não respondeu.")
            return result.value == 1, (x, y), self.center(self.gui.GetWindowRect(child))

        # A sessão publicada desenha os controles. Ler somente o rótulo vizinho
        # evita confundir o círculo de Gratuito ou Próprio CIF com o de Terceiro.
        from graphon import words
        # Ampliada pelo Windows, a área volta ao tamanho calibrado (82x29) antes da leitura.
        scale = self.scale_of("cabecalho")
        S = lambda v: round(v*scale)
        left, top = x-S(15), y-S(14)
        image = self.grab((left, top, x+S(67), y+S(15)))
        if abs(scale-1) > 0.02:
            from PIL import Image
            image = image.resize((82, 29), Image.Resampling.LANCZOS)
        selected, cx, cy = painted_radio(image.crop((0,0,27,image.height)), 15, 14)
        dot = (left+S(cx), top+S(cy))
        # O contorno de foco pode atravessar as letras após selecionar o rádio.
        # Reutilizar o rótulo reconhecido apenas nesta janela, controle e posição.
        if self.freight_anchor:
            hwnd, control, mapped, previous, label_point = self.freight_anchor
            if ((hwnd, control, mapped) == (self.hwnd, child, box)
                    and max(abs(a-b) for a,b in zip(dot, previous)) <= 2):
                return selected, dot, label_point
        label_x = cx+8
        label = image.crop((label_x, 0, image.width, image.height))
        tokens = words(label.resize((label.width*3, label.height*3)), self.cfg, layout=7)
        matches = [(left + S(label_x + (a+w//2)//3), top + S((b+h//2)//3))
                   for text,a,b,w,h in tokens if normalized(text).strip("|.,:()[]") == "TERCEIRO"]
        if len(matches) != 1:
            raise Loading("Aguardando o rótulo Terceiro. Confira a calibração de Frete Despacho.")
        self.freight_anchor = self.hwnd, child, box, dot, matches[0]
        return selected, dot, matches[0]

    def third_selected(self):
        return self.freight_radio()[0]

    def click_third(self, *, by_label=False):
        def target():
            selected, dot, label = self.freight_radio()
            return selected, label if by_label else dot, self.hwnd
        selected, point, hwnd = self.until(target, "localização da opção Terceiro")
        if not selected:
            self.click_freight_point(point, hwnd)
        return not selected

    def modal(self):
        h = self.foreground()
        if self.title_is(h, "cabecalho") or self.title_is(h, "selecao"):
            return None
        # Mesmo PID e relação de proprietário ou formulário principal desabilitado.
        owner = self.gui.GetWindow(h, 4)
        while owner:
            if owner == self.hwnd:
                break
            owner = self.gui.GetWindow(owner, 4)
        if owner == self.hwnd or (self.hwnd and not self.gui.IsWindowEnabled(self.hwnd)):
            message = self.modal_text(h)
            if loading_text(message):
                raise ActiveLoading("O WinThor está carregando.")
            return h
        raise RuntimeError("Janela inesperada do WinThor fora do pedido ativo.")

    def modal_text(self, h, use_ocr=False):
        if self.foreground() != h:
            raise Loading("Aguardando a nova janela do WinThor.")
        if use_ocr:
            return recognize(self.grab(self.gui.GetWindowRect(h)), self.cfg)
        return "\n".join(self.native.text(c) for c in [h, *self.native.descendants(h)])

    def match_modal(self, h, *phrases):
        def matches():
            current = self.modal()
            if not current:
                return False
            for ocr in (False, True):
                message = normalized(self.modal_text(current, ocr))
                if all(normalized(phrase) in message for phrase in phrases):
                    return current
            return False
        return self.until(matches, "mensagem " + " / ".join(phrases))

    def button(self, h, labels):
        accepted = {normalized(x) for x in labels}
        def locate():
            if self.foreground() != h:
                raise RuntimeError("O diálogo mudou antes do clique.")
            found = [c for c in self.native.descendants(h) if self.gui.IsWindowVisible(c)
                     and normalized(self.native.text(c)) in accepted]
            if found:
                if len(found) == 1 and self.gui.IsWindowEnabled(found[0]):
                    return self.center(self.gui.GetWindowRect(found[0]))
                raise Loading(f"{len(found)} controle(s) nativo(s) com o rótulo, aguardando um habilitado.")
            box = self.gui.GetWindowRect(h)
            image = self.grab(box)
            scale = 2
            tsv = recognize(image.resize((image.width*scale, image.height*scale)), self.cfg, layout=11, tsv=True)
            words = [r for r in csv.DictReader(io.StringIO(tsv), delimiter="\t")
                     if normalized(r["text"]) in accepted and float(r["conf"]) >= 65]
            if not words:
                points = painted_buttons(image, labels, self.cfg, box[:2])
                if len(points) == 1:
                    return points[0]
                read = [r["text"] for r in csv.DictReader(io.StringIO(tsv), delimiter="\t") if r["text"].strip()]
                raise Loading(f"Janela {box}: {len(points)} botão(ões) desenhado(s) com o rótulo; "
                              f"OCR da caixa: {' '.join(read)[:120]!r}.")
            if len(words) != 1:
                raise Loading(f"Rótulo lido {len(words)} vezes na janela {box}.")
            word = words[0]
            return (box[0] + (int(word["left"]) + int(word["width"])//2)//scale,
                    box[1] + (int(word["top"]) + int(word["height"])//2)//scale)
        pos = self.until(locate, "botão " + "/".join(labels))
        self.click(pos, h)
        self.until(lambda: self.gui.GetForegroundWindow() != h or not self.gui.IsWindowVisible(h),
                   "fechamento do diálogo")

    def confirm(self, phrase, label):
        h = self.until(self.modal, phrase)
        current = self.match_modal(h, phrase)
        self.button(current, [label])

    def is_blocks(self, h):
        return normalized(self.flow["dialogos"]["bloqueios"]) in normalized(self.gui.GetWindowText(h))

    def continue_blocks(self, dialog, expected):
        self.button(dialog, ["Continuar"])
        return True

    def receipt_messages(self, dialog):
        yield self.modal_text(dialog)
        yield self.modal_text(dialog, use_ocr=True)

    def receipt(self, expected, *, allow_blocks=False):
        def confirmed():
            try:
                h = self.modal()
            except FocusLost as exc:
                # A troca entre o bloqueio e Informação pode deixar outro
                # aplicativo à frente. Nesta espera há apenas leitura.
                raise Loading("Aguardando o recibo da 316 voltar ao primeiro plano.") from exc
            if not h:
                return False
            if self.is_blocks(h):
                return (h, None) if allow_blocks else False
            for message in self.receipt_messages(h):
                numbers = receipt_numbers(message, self.flow["dialogos"])
                text = normalized(message)
                if normalized(self.flow["dialogos"]["gravar"]) in text:
                    return False
                if free_freight_prompt(text, self.flow["dialogos"]):
                    # Manter o frete informado no pedido e seguir com a gravação.
                    self.waiting("frete gratuito: respondendo Não")
                    self.button(h, ["Não"])
                    return False
                if re.search(self.flow["dialogos"]["falha_recibo"], text):
                    raise RuntimeError("O WinThor informou falha ou pendência na gravação. Confira o pedido.")
                if numbers and re.search(self.flow["dialogos"]["recibo_final"], text):
                    if numbers != {expected}:
                        raise RuntimeError(f"Número do recibo divergente do pedido em tela {expected}.")
                    return h, expected
            return False
        return self.until(confirmed, f"recibo confirmado do pedido {expected}")

    def screenshot(self, path):
        # Mesmo após ESC, a captura pode documentar o último estado sem enviar entradas.
        h = self.gui.GetForegroundWindow()
        if not h or not self.matches_process(h):
            h = self.hwnd
        if h and self.gui.IsWindow(h):
            self.grab(self.gui.GetWindowRect(h)).save(path)
            return str(path)
        return None
