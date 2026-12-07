"""Operação dentro da janela publicada pelo AppController na sessão do usuário."""
from __future__ import annotations  # Anotações como list[...] também no Python 3.8 (Windows 7).
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

from detector import ActiveLoading, Covered, Desktop, Loading, ModalOpen, calibration_message, free_freight_prompt, loading_text, normalized, painted_buttons, receipt_numbers, SAVED_NUMBER
from graphon import cloud_form, grab, profile_scale, scale_box, screen_name, words
from ocr import recognize


@dataclass(frozen=True)
class Dialog:
    hwnd: int
    rect: tuple
    kind: str
    message: str
    yes_point: tuple | None = None
    ok_point: tuple | None = None
    no_point: tuple | None = None


def dialog_kind(message, rules):
    text = normalized(message)
    if free_freight_prompt(text, rules):
        return "frete_gratuito"
    for key in ("estoque", "frete", "gravar", "bloqueios"):
        phrases = rules[key] if key == "estoque" else [rules[key]]
        if all(normalized(p) in text for p in phrases):
            return key
    # O título branco pode sumir no redesenho. As duas abas e a grade
    # de motivos também identificam exclusivamente esta janela da 316.
    if (re.search(r"\bBLOQUEADOS\b", text) and re.search(r"\bLIBERADOS\b", text)
            and re.search(r"\b(?:BLOQUEIO COMERCIAL|MOTIVO BLOQ)\b", text)):
        return "bloqueios"
    if receipt_numbers(message, rules) and re.search(rules["recibo_final"], text):
        return "recibo"
    if re.search(r"\b(?:CONFIRMACAO|ADVERTENCIA|ATENCAO|ERRO|AVISO|INFORMACAO)\b", text) and re.search(
            r"\b(?:OK|SIM|FECHAR|CONTINUAR|NAO)\b", text):
        return "desconhecido"
    return "carregando" if loading_text(message) else ""


def painted_confirmation(image, origin, hwnd, phrases, cfg, scale=1.0):
    """Confere a pergunta e o rótulo dentro dos botões desenhados pelo WinThor.

    scale: ampliação da janela pelo Windows; as medidas dos botões acompanham.
    """
    from PIL import Image
    gray = image.convert("L")
    width, height = gray.size
    S = lambda v: round(v*scale)
    edges = gray.point(lambda v: 1 if v <= 145 else 0).tobytes()
    # As bordas inferiores dos botões Sim e Não formam dois segmentos vizinhos.
    # Usar as bordas permite que o aviso abra em qualquer posição no monitor.
    button_edge = re.compile(rb"(?<!\x01)\x01{%d,%d}(?!\x01)" % (S(59), S(85)))
    def line(box):
        crop = gray.crop(box)
        zoom = crop.resize((round(crop.width*4/scale), round(crop.height*4/scale)), Image.Resampling.LANCZOS)
        return normalized(recognize(zoom, cfg, layout=7))
    expected = {normalized(phrase).replace(" ", ""): (kind, phrase) for kind, phrase in phrases.items()}
    for y in range(S(79), height):
        row = edges[y * width:(y + 1) * width]
        runs = [m.span() for m in button_edge.finditer(row)]
        for (left, end), (start, right) in zip(runs, runs[1:]):
            if not (2 <= start - end <= S(15) and abs((end - left) - (right - start)) <= S(7)):
                continue
            mid = (left + end) // 2
            if line((mid-S(18), y-S(18), mid+S(18), y-S(4))) != "SIM":
                continue
            x0, y0 = origin
            rect = (x0+left, y0+y-S(79), x0+right+S(36), y0+y+1)
            yes, no = (x0+mid, y0+y-S(12)), (x0+(start+right)//2, y0+y-S(12))
            prompt = line((left+S(3), y-S(79), right+S(39), y-S(52)))
            prompt = prompt.replace(" ", "").rstrip("?").replace("ALTERAR0TIPO", "ALTERAROTIPO")
            prompt = prompt.replace("GRAVAR0PEDIDO", "GRAVAROPEDIDO")
            if prompt in expected:
                kind, phrase = expected[prompt]
                return Dialog(hwnd, rect, kind, phrase, yes, no_point=no)
            # Mensagem em duas linhas: a pergunta fica na segunda, logo acima dos botões.
            for kind, phrase in phrases.items():
                if kind != "frete_gratuito":
                    continue
                for top in (y-S(60), y-S(62), y-S(58)):
                    band = line((max(0, left-S(57)), top, min(width, right+S(39)), top+S(14)))
                    if free_freight_prompt(band, {kind: phrase}):
                        return Dialog(hwnd, rect, kind, phrase, yes, no_point=no)
    return None


def painted_stock(image, origin, hwnd, phrases, cfg):
    """Localiza o par Sim/Não mesmo com o ponteiro sobre a borda do Sim."""
    gray = image.convert("L")
    edges = gray.point(lambda v: int(v <= 145)).tobytes()
    width, height = gray.size
    edge = re.compile(rb"(?<!\x01)\x01{50,151}(?!\x01)")
    for y in range(90, height):
        row = edges[y*width:(y+1)*width]
        for match in edge.finditer(row):
            start, end = match.span()
            scale = (end-start)/75
            # O botão Não conserva a borda inteira quando o mouse entra no Sim.
            x0, y0 = end-round(200*scale), y-round(160*scale)
            if x0 < -2 or y0 < -2:
                continue
            left = x0+round(44*scale)
            if sum(row[left:left+round(75*scale)]) < 52*scale:
                continue
            side = round(15*scale)
            if sum(edges[(y-i)*width+end-1] for i in range(side)) < side-2:
                continue
            box = (x0, y0, x0+round(245*scale), y0+round(187*scale))
            if stock_confirmation(gray.crop(box), phrases, cfg):
                rect = tuple(v+origin[i%2] for i,v in enumerate(box))
                return Dialog(hwnd, rect, "estoque", " ".join(phrases),
                              (rect[0]+round(81*scale), rect[1]+round(148*scale)))
    return None


def stock_confirmation(image, phrases, cfg):
    from PIL import Image, ImageOps
    gray = image.convert("L").resize((245, 187), Image.Resampling.BILINEAR)
    def read(box, *, button=False, layout=7):
        crop = gray.crop(box)
        if button:
            # A margem uniforme conserva o sublinhado de atalho sem levar o
            # pontilhado de foco ao OCR como se fosse parte da palavra.
            crop = ImageOps.expand(crop, border=6, fill=crop.getpixel((0, 0)))
        text = recognize(crop.resize((crop.width*4, crop.height*4), Image.Resampling.LANCZOS), cfg, layout=layout)
        return re.sub(r"[^A-Z0-9]", "", normalized(text))
    for box, phrase in zip(((57, 37, 242, 58), (57, 98, 243, 120)), phrases):
        if read(box) != re.sub(r"[^A-Z0-9]", "", normalized(phrase)):
            return False
    yes = read((63, 140, 98, 153), button=True)
    if yes != "SIM" and read((61, 137, 100, 156)) != "SIM":
        return False
    negative = (141, 137, 181, 156)
    return (read(negative) in {"NAO", "NEO"} or
            read(negative, button=True, layout=8) in {"NAO", "NEO"})


def painted_receipt(image, origin, hwnd, cfg, scale=1.0):
    """Lê a frase e o OK no mesmo quadro de Informação da 316."""
    from PIL import Image
    gray = image.convert("L")
    width, height = gray.size
    S = lambda v: round(v*scale)
    # Ampliada pelo Windows, a borda de 1 px fica cinza e um pouco mais larga.
    limit = 145 if abs(scale-1) <= 0.02 else 170
    dark = gray.point(lambda v: int(v <= limit)).tobytes()
    edge = re.compile(rb"(?<!\x01)\x01{%d,%d}(?!\x01)" % (S(58), S(95)))
    for y in range(S(78), height):
        row = dark[y*width:(y+1)*width]
        for run in edge.finditer(row):
            left, right = run.span()
            columns = (right-1,) if limit == 145 else (right-1, right-2)
            if max(sum(dark[(y-i)*width+x] for i in range(1, S(17))) for x in columns) < S(14):
                continue
            middle = (left + right) // 2
            label = gray.crop((middle-S(14), y-S(21), middle+S(14), y-S(4))).resize((112,68), Image.Resampling.LANCZOS)
            if normalized(recognize(label, cfg, layout=7)).strip("._ ") != "OK":
                continue
            # Na janela publicada, a primeira linha começa à direita do ícone
            # de informação e acima da segunda linha (a posição comercial).
            box = (max(0, middle-S(91)), y-S(79), min(width, middle+S(146)), y-S(59))
            line = gray.crop(box)
            zoom = (round(line.width*4/scale), round(line.height*4/scale))
            text = recognize(line.resize(zoom, Image.Resampling.LANCZOS), cfg, layout=7)
            if SAVED_NUMBER.fullmatch(normalized(text).strip(" .")):
                x0, y0 = origin
                return Dialog(hwnd, (x0+box[0], y0+box[1], x0+box[2], y0+y+1),
                              "recibo", text, ok_point=(x0+middle, y0+y-S(12)))
    return None


def receipt_footer(image, expected, cfg):
    """Reconhece o recibo compacto pelo número e pelo botão único no rodapé."""
    from PIL import Image
    width, height = image.size
    gray = image.convert("L").resize((299, 144), Image.Resampling.BILINEAR)
    line = gray.crop((56, 37, 297, 58)).resize((964, 84), Image.Resampling.LANCZOS)
    match = SAVED_NUMBER.search(normalized(recognize(line, cfg, layout=7)))
    if not match:
        block = gray.crop((55, 34, 298, 81)).resize((972, 188), Image.Resampling.LANCZOS)
        match = SAVED_NUMBER.search(normalized(recognize(block, cfg, layout=6)))
    if not match or match[1] != expected:
        return None
    # O foco pontilhado e o sublinhado podem tornar o texto OK ilegível. Na
    # janela de Informação identificada, exigir uma única moldura de botão.
    mask = gray.point(lambda v: int(v <= 160)).tobytes()
    centers = set()
    for y in range(109, 123):
        row = mask[y*299:(y+1)*299]
        for edge in re.finditer(rb"(?<!\x01)\x01{58,94}(?!\x01)", row):
            right = edge.end()-1
            if sum(mask[(y-i)*299+right] for i in range(1,17)) >= 13:
                centers.add((edge.start()+right)//2)
    if not centers or min(centers) < 141 or max(centers) > 157:
        return None
    return round(sum(centers)/len(centers)*width/299), round(104*height/144)


def painted_continue(image, cfg):
    """Localiza o par Continuar/Cancelar, inclusive quando as duas bordas se tocam."""
    from PIL import Image
    gray = image.convert("L")
    width, height = gray.size
    dark = gray.point(lambda v: int(v <= 150)).tobytes()
    edge = re.compile(rb"\x01{50,225}")
    seen = set()

    def label(right, y, button_width):
        # O recorte interno elimina a moldura mas conserva todas as letras.
        cell = gray.crop((right-button_width+4, y-button_width//4-1, right-3, y-3))
        zoom = cell.resize((cell.width*4, cell.height*4), Image.Resampling.LANCZOS)
        return normalized(recognize(zoom, cfg, layout=7)).strip(" |[]_.:").replace(" ", "")

    for y in range(height-1, 23, -1):
        row = dark[y*width:(y+1)*width]
        for run in edge.finditer(row):
            end = run.end()-1
            for middle in range(max(62, end-110), end-54):
                w = end-middle
                if middle-w < -2 or row[middle] == 0:
                    continue
                # São dois botões de mesma altura e largura lado a lado.
                if sum(row[max(0,middle-w+4):middle]) < w-10 or sum(row[middle+4:end]) < w-10:
                    continue
                if any(sum(dark[(y-i)*width+x] for i in range(1,16)) < 13 for x in (middle,end)):
                    continue
                key = (middle//4, end//4, y//4)
                if key in seen:
                    continue
                seen.add(key)
                if label(end, y, w) == "CANCELAR" and label(middle, y, w) == "CONTINUAR":
                    return middle-w//2, y-w//6
    return None


class CloudDesktop(Desktop):
    def __init__(self, cfg, stop, initial):
        super().__init__(cfg, stop)
        self.form = initial
        self.hwnd, self.pid = initial.hwnd, initial.pid
        self.dialog_cache = None
        self.selection = initial
        self.connection = self.controller(initial.pid)
        self.excluded = set()
        self.switch_sent = False
        self.next_scan = 0

    def attach(self):
        initial = self.form
        self.check()
        if not self.gui.IsWindow(initial.hwnd) or not self.matches_process(initial.hwnd):
            raise RuntimeError("A janela vinculada do AppController foi fechada.")
        root = self.gui.GetAncestor(self.hwnd, 2)
        if not self.gui.IsWindowEnabled(root):
            raise RuntimeError("A sessão GraphOn está aguardando uma caixa de diálogo.")
        if self.gui.IsIconic(root):
            self.gui.ShowWindow(root, 9)
        self.gui.SetForegroundWindow(root)
        self.until(lambda: self.gui.GetForegroundWindow() == root, "foco do AppController", timeout=self.cfg["tempo_limite"])
        self.wait_main("selecao")
        if self.hwnd != initial.hwnd:
            raise RuntimeError("A seleção em foco mudou. Confira a janela ao lado do painel.")

    def controller(self, pid):
        # Vincular auxiliares ao mesmo AppController, inclusive se houver duas conexões.
        try:
            proc = self.psutil.Process(pid)
            for ancestor in [proc, *proc.parents()]:
                if ancestor.name().casefold() == "appcontroller.exe":
                    return ancestor.pid, ancestor.create_time()
        except (self.psutil.NoSuchProcess, self.psutil.AccessDenied):
            pass
        return None

    def same_connection(self, pid):
        return pid == self.pid or bool(self.connection and self.controller(pid) == self.connection)

    @contextmanager
    def follow_window(self, screen):
        from dock import survey
        self.switch_sent = False
        self.next_scan = 0
        # Uma venda que já existia antes do F10 não pode receber os itens deste lote.
        if screen != self.form.screen:
            forms = survey(self.flow, self.cfg)[2]
            self.excluded = {(f.pid, f.hwnd) for f in forms if f.cloud and f.screen == screen
                             and (screen != "selecao" or (f.pid, f.hwnd) !=
                                  (self.selection.pid, self.selection.hwnd))}
        else:
            self.excluded = set()
        try:
            with super().follow_window(screen):
                yield
        finally:
            self.excluded.clear()
            self.switch_sent = False

    def key(self, screen, key):
        super().key(screen, key)
        if ((screen == "selecao" and self.expected_screen == "pedido")
                or (screen == "cabecalho" and self.expected_screen == "selecao" and key == self.flow["abas"]["fechar"])):
            self.switch_sent = True

    def target_allowed(self, form):
        if (form.pid, form.hwnd) in self.excluded or form.hwnd in self.other_selections:
            return False
        if (form.pid, form.hwnd, form.screen) == (self.form.pid, self.form.hwnd, self.form.screen):
            return True
        if self.expected_screen != form.screen:
            return False
        if form.screen == "pedido":
            return self.switch_sent
        # Na consulta do cliente a seleção continua sendo a que iniciou o lote.
        return self.form.screen == "pedido" or form.hwnd == self.selection.hwnd

    def bind_form(self, form):
        self.form, self.hwnd, self.pid = form, form.hwnd, form.pid
        if form.screen == "selecao":
            self.selection = form

    def hit_belongs(self, hit, parent, pos):
        if super().hit_belongs(hit, parent, pos):
            return True
        if not hit or parent != self.form.hwnd:
            return False
        gui = self.gui
        root = gui.GetAncestor(parent, 2)
        if root != gui.GetForegroundWindow() or gui.GetAncestor(hit, 2) != root:
            return False
        if self.process.GetWindowThreadProcessId(hit)[1] != self.form.pid:
            return False
        l,t,r,b = self.form.rect
        if not (l <= pos[0] < r and t <= pos[1] < b):
            return False
        # Alguns proxies expõem o título no filho e a superfície de entrada no contêiner.
        if gui.IsChild(hit, parent):
            return True
        # Aceitar apenas uma superfície irmã sem título, com o mesmo retângulo publicado.
        # Um diálogo, outra venda ou o painel sobreposto continua bloqueando o ponto.
        if gui.GetParent(hit) != gui.GetParent(parent) or gui.GetWindowText(hit):
            return False
        if gui.GetClassName(hit) != gui.GetClassName(parent):
            return False
        rect = gui.GetWindowRect(hit)
        return max(abs(a-b) for a,b in zip(rect,self.form.rect)) <= 2

    def foreground(self):
        self.check()
        root = self.gui.GetForegroundWindow()
        if not root:
            raise Loading("Aguardando a próxima janela da 316.")
        pid = self.process.GetWindowThreadProcessId(root)[1]
        if self.expected_screen and self.panel_in_front(root):
            # O painel pode voltar à frente quando a janela publicada é substituída.
            self.restore_from_panel()
            raise Loading("Aguardando a ativação da rotina 316.")
        if pid != self.pid and self.expected_screen and self.same_connection(pid):
            form = self.current_form(root)
            if form and self.target_allowed(form):
                self.bind_form(form)
        if self.gui.IsWindow(self.hwnd) and self.gui.IsWindowVisible(self.hwnd) and self.gui.IsChild(root, self.hwnd):
            if self.switch_sent and self.expected_screen != self.form.screen:
                form = self.current_form(root)
                if form and form.screen == self.expected_screen and self.target_allowed(form):
                    self.bind_form(form)
            l,t,r,b = self.gui.GetWindowRect(self.hwnd)
            visible = self.gui.WindowFromPoint((l+18,t+15))
            if self.hit_belongs(visible, self.hwnd, (l+18,t+15)):
                return self.checked_foreground(self.hwnd)
        return self.checked_foreground(root)

    def panel_in_front(self, hwnd):
        return (hwnd and self.process.GetWindowThreadProcessId(hwnd)[1] == os.getpid()
                and self.gui.GetWindowText(hwnd) == "Pedido automático · 316")

    def restore_from_panel(self):
        from dock import survey
        if time.monotonic() < self.next_scan:
            return
        self.next_scan = time.monotonic() + 0.65
        forms = survey(self.flow, self.cfg)[2]
        screen = self.expected_screen if self.switch_sent else self.form.screen
        candidates = [f for f in forms if f.cloud and f.screen == screen and self.same_connection(f.pid)
                      and self.target_allowed(f) and self.gui.IsWindowEnabled(f.hwnd)]
        if not candidates and self.form.screen == "pedido" and self.expected_screen == "selecao":
            # O recibo também pode fechar a venda diretamente, antes de precisar do F9.
            candidates = [f for f in forms if f.cloud and (f.pid, f.hwnd, f.screen) ==
                          (self.selection.pid, self.selection.hwnd, "selecao")
                          and self.target_allowed(f) and self.gui.IsWindowEnabled(f.hwnd)]
        if len(candidates) != 1:
            return
        root = self.gui.GetAncestor(candidates[0].hwnd, 2)
        if self.gui.IsWindowEnabled(root) and not self.gui.IsIconic(root):
            # Confirmar que ninguém mudou para outro aplicativo durante a sondagem.
            active = self.gui.GetForegroundWindow()
            if self.panel_in_front(active):
                try:
                    self.gui.SetForegroundWindow(root)
                except self.gui.error:
                    pass  # O Windows pode negar ativação. A próxima leitura verificará o foco.

    def current_form(self, h):
        # O GraphOn pode publicar a venda como outro filho do contêiner.
        rect = self.gui.GetWindowRect(h)
        title = self.gui.GetWindowText(h)
        pid = self.process.GetWindowThreadProcessId(h)[1]
        preferred = self.expected_screen if self.switch_sent else None
        if self.form.embedded and h == self.form.hwnd and preferred in (None, self.form.screen):
            l,t,r,b = self.form.rect
            if self.gui.IsWindowVisible(h) and rect[0]<=l and rect[1]<=t and rect[2]>=r and rect[3]>=b:
                from graphon import painted_header
                state = painted_header(grab((l,t,r,t+35)), self.cfg, self.flow)
                if state == self.form.screen:
                    return self.form
        # Uma mudança de aba publicada pode substituir o HWND filho dentro do mesmo cliente.
        if self.gui.GetAncestor(h, 2) == h:
            candidates = []
            for child in self.native.descendants(h):
                if child in self.other_selections:
                    continue
                caption = self.gui.GetWindowText(child)
                if screen_name(caption, self.flow):
                    box = self.gui.GetWindowRect(child)
                    point_hwnd = self.gui.WindowFromPoint((box[0]+18,box[1]+15))
                    visible = point_hwnd == child or (point_hwnd and self.gui.IsChild(child, point_hwnd))
                    if visible and box[2]-box[0] >= 350 and box[3]-box[1] >= 250:
                        child_pid = self.process.GetWindowThreadProcessId(child)[1]
                        if self.same_connection(child_pid):
                            candidate = cloud_form(child, child_pid, caption, box, self.flow, self.cfg)
                            if self.target_allowed(candidate):
                                candidates.append(candidate)
            preferred_forms = [f for f in candidates if f.screen == self.expected_screen]
            choices = preferred_forms or candidates
            if len(choices) == 1:
                return choices[0]
            if choices:
                raise Loading("Mais de um formulário da 316 visível na conexão.")
        return cloud_form(h, pid, title, rect, self.flow, self.cfg, preferred=preferred)

    def title_is(self, hwnd, screen):
        if not hwnd:
            return False
        form = self.current_form(hwnd)
        if form and form.screen == ("selecao" if screen == "selecao" else "pedido"):
            if not self.target_allowed(form):
                raise Loading("Aguardando a janela do pedido vinculado.")
            self.bind_form(form)
            return True
        return False

    def main(self, screen):
        h = self.foreground()
        if not self.gui.IsWindowEnabled(h):
            raise Loading("Formulário temporariamente desabilitado.")
        if not self.title_is(h, screen):
            if self.modal() is None:
                raise Loading("A sessão ainda está mudando de tela.")
            raise ModalOpen(f"Mensagem sobre a tela {screen} no AppController.")
        if not self.gui.IsWindowEnabled(self.hwnd):
            raise Loading("A venda aguarda o fechamento de uma mensagem.")
        return self.hwnd

    def wait_main(self, screen):
        from dock import position
        self.until(lambda: self.ready_form(screen), screen, stable=True)
        box = self.form.rect if self.form.embedded else None
        position(self.hwnd, move_form=False, rect=box)
        return self.hwnd

    def mapped_box(self, h, screen, field):
        if not self.form.embedded:
            return super().mapped_box(h, screen, field)
        rect = self.form.rect
        spec = self.flow["telas"][screen]
        scale = profile_scale(rect, spec["tamanho"], self.flow["tolerancia_tamanho_px"])
        if scale is None:
            raise RuntimeError(calibration_message(screen, (rect[2]-rect[0], rect[3]-rect[1]), spec["tamanho"]))
        self.note_scale(screen, scale, (rect[2]-rect[0], rect[3]-rect[1]))
        a,b,c,d = scale_box(spec["campos"][field], scale)
        return rect[0]+a, rect[1]+b, rect[0]+c, rect[1]+d

    def confirm(self, phrase, label):
        self.awaiting_save = phrase == self.flow["dialogos"]["gravar"]
        try:
            super().confirm(phrase, label)
        finally:
            self.awaiting_save = False

    def receipt_messages(self, dialog):
        # modal() já capturou título e texto deste quadro. Outra captura pode
        # pertencer ao recibo seguinte enquanto o GraphOn redesenha a janela.
        yield dialog.message

    def receipt(self, expected, *, allow_blocks=False):
        self.reading_receipt = True
        return super().receipt(expected, allow_blocks=allow_blocks)

    def matches_process(self, hwnd):
        if super().matches_process(hwnd):
            return True
        if not (getattr(self, "reading_receipt", False) or getattr(self, "awaiting_stock", False)):
            return False
        pid = self.process.GetWindowThreadProcessId(hwnd)[1]
        if not self.same_connection(pid):
            return False
        owner = self.gui.GetWindow(hwnd, 4)
        while owner:
            if owner == self.hwnd:
                return True
            owner = self.gui.GetWindow(owner, 4)
        return False

    def stock_popup(self):
        """Reconhece o aviso compacto mesmo quando a venda continua com o foco."""
        gui = self.gui
        sale = gui.GetAncestor(self.hwnd, 2)
        active = gui.GetForegroundWindow()
        matches = []
        for hwnd in self.published_windows():
            if hwnd == self.hwnd:
                continue
            left, top, right, bottom = box = gui.GetWindowRect(hwnd)
            width, height = right-left, bottom-top
            if not (173 <= width <= 500 and 1.23 <= width/max(1,height) <= 1.40):
                continue
            if active not in (sale, gui.GetAncestor(hwnd, 2)):
                continue
            owner = gui.GetWindow(hwnd, 4)
            if owner and owner != self.hwnd and gui.GetAncestor(owner, 2) != sale:
                continue
            l,t,r,b = self.form.rect
            if not owner and not gui.IsChild(self.hwnd, hwnd) and not (
                    self.process.GetWindowThreadProcessId(hwnd)[1] == self.pid
                    and l <= (left+right)//2 < r and t <= (top+bottom)//2 < b):
                continue
            point = (left+round(width*81/245), top+round(height*148/187))
            def visible_at(x, y):
                hit = gui.WindowFromPoint((x, y))
                return hit == hwnd or bool(hit and gui.IsChild(hwnd, hit))
            if not (visible_at(*point) and visible_at(left+width//2, top+height//3)):
                continue
            image = grab(box)
            signature = (hwnd, box, hash(image.tobytes()))
            cache = getattr(self, "stock_cache", None)
            if not cache or cache[0] != signature:
                rules = self.flow["dialogos"]["estoque"]
                matched = stock_confirmation(image, rules, self.cfg)
                dialog = Dialog(hwnd, box, "estoque", " ".join(rules), point) if matched else None
                self.stock_cache = signature, dialog
            if self.stock_cache[1]:
                matches.append(self.stock_cache[1])
        if len(matches) > 1:
            raise Loading("Aguardando uma única confirmação de estoque da venda.")
        return matches[0] if matches else None

    def modal(self):
        if getattr(self, "awaiting_stock", False):
            stock = self.stock_popup()
            if stock:
                return stock
        h = self.foreground()
        separate = h != self.hwnd
        if separate:
            # Um novo formulário 316 também pode ser apresentado com outro HWND.
            if self.current_form(h):
                return None
            bounds = self.gui.GetWindowRect(h)
        else:
            l,t,r,b = self.form.rect
            # Exclui cabeçalho, atalhos e rodapé: o número de pedido nessas áreas
            # não representa uma confirmação de gravação.
            bounds = l+5, t+52, r-5, b-52
        if bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:
            return None
        image = grab(bounds).convert("L")
        awaiting_save = getattr(self, "awaiting_save", False)
        caption = self.gui.GetWindowText(h) if separate else ""
        reading_receipt = getattr(self, "reading_receipt", False)
        awaiting_stock = getattr(self, "awaiting_stock", False)
        stamp = (h, bounds, hash(image.tobytes()), awaiting_save, caption, reading_receipt, awaiting_stock)
        if self.dialog_cache and self.dialog_cache[0] == stamp:
            dialog = self.dialog_cache[1]
            if dialog and dialog.kind == "carregando":
                raise ActiveLoading("O AppController está carregando.")
            return dialog
        rules = self.flow["dialogos"]
        native_text = ""
        if separate:
            native_text = "\n".join([caption, *(self.native.text(c) for c in self.native.descendants(h))])
        kind = dialog_kind(native_text, rules)
        text = native_text
        if not kind or kind == "desconhecido":
            text = caption + "\n" + recognize(image, self.cfg, layout=11)
            kind = dialog_kind(text, rules)
            # O OCR de página pode fundir palavras, trocar o artigo por zero e
            # omitir o Sim dentro do retângulo pontilhado de foco do GraphOn.
            hint = normalized(text)
            if awaiting_stock and any(token in hint for token in ("ESTOQUE", "INSUFICIENT", "ASSIM MESMO", "QTDE PEDIDA")):
                located = painted_stock(image, bounds[:2], h, rules["estoque"], self.cfg)
                if located:
                    self.dialog_cache = (stamp, located)
                    return located
            if reading_receipt and kind not in ("bloqueios", "carregando"):
                located = painted_receipt(image, bounds[:2], h, self.cfg, self.scale_of())
                if located:
                    self.dialog_cache = (stamp, located)
                    return located
            if (awaiting_save or separate and image.width <= 360 or "GRATUITO" in hint or
                    "ENTREGA" in hint and ("DESEJ" in hint or "ALTERAR" in hint)):
                choices = {key: rules[key] for key in ("frete", "gravar", "frete_gratuito")}
                located = painted_confirmation(image, bounds[:2], h, choices, self.cfg, self.scale_of())
                if located:
                    self.dialog_cache = (stamp, located)
                    return located
            if (separate and not kind or kind == "desconhecido"):
                enlarged = image.resize((image.width*2, image.height*2))
                alternative = caption + "\n" + recognize(enlarged, self.cfg, layout=11)
                specific = dialog_kind(alternative, rules)
                if specific and specific != "desconhecido":
                    text, kind = alternative, specific
        if separate and not text.strip():
            raise Loading("Aguardando o conteúdo do diálogo.")
        dialog = Dialog(h, bounds, kind or "desconhecido", text) if kind or separate else None
        self.dialog_cache = (stamp, dialog)
        if kind == "carregando":
            raise ActiveLoading("O AppController está carregando.")
        return dialog

    def modal_text(self, dialog, use_ocr=False):
        current = self.modal()
        if not current or (current.hwnd,current.kind,current.rect) != (dialog.hwnd,dialog.kind,dialog.rect):
            if dialog.kind in ("recibo", "estoque"):
                raise Loading("Aguardando a atualização do diálogo.")
            if current is None or (current.hwnd == dialog.hwnd and current.kind == "desconhecido"):
                # O GraphOn redesenha a caixa (foco, ativação) e a releitura pode não
                # reconhecer a pergunta. Repetir a leitura sem clicar; só uma janela
                # diferente ou outra mensagem reconhecida encerra o lote.
                raise Loading(f"Releitura inconclusiva da mensagem {dialog.kind}; lendo novamente.")
            raise RuntimeError(f"O diálogo remoto mudou: {dialog.kind} {dialog.rect} → "
                               f"{current.kind} {current.rect}.")
        return current.message

    def is_blocks(self, dialog):
        return dialog.kind == "bloqueios"

    def continue_blocks(self, dialog, expected):
        def locate():
            current = self.modal()
            if current and current.kind == "recibo":
                return ("recibo",)
            if not current or current.kind != "bloqueios":
                raise Loading("Aguardando o redesenho da janela de bloqueios.")
            numbers = set(re.findall(self.flow["dialogos"]["numero"], current.message, re.I))
            if current.hwnd != dialog.hwnd and not numbers:
                text = recognize(grab(current.rect), self.cfg, layout=11)
                numbers = set(re.findall(self.flow["dialogos"]["numero"], text, re.I))
            if numbers and numbers != {expected}:
                raise RuntimeError(f"O número na janela de bloqueios diverge do pedido {expected}.")
            if current.hwnd != dialog.hwnd and not numbers:
                raise Loading("Aguardando o número do pedido na nova janela de bloqueios.")
            if current.hwnd != self.hwnd:
                buttons = [c for c in self.native.descendants(current.hwnd)
                           if self.gui.IsWindowVisible(c) and "button" in self.gui.GetClassName(c).lower()
                           and normalized(self.native.text(c)) == "CONTINUAR"]
                if buttons:
                    if len(buttons) == 1 and self.gui.IsWindowEnabled(buttons[0]):
                        return current.hwnd, self.center(self.gui.GetWindowRect(buttons[0]))
                    return False
            left, top, _, _ = current.rect
            image = grab(current.rect)
            point = painted_continue(image, self.cfg)
            if point is None:
                # Alguns temas desenham botões de larguras diferentes ou sem
                # relevo. Localizar o texto na imagem atual como no fluxo anterior.
                zoom = image.resize((image.width*2, image.height*2))
                points = [(x//2+w//4, y//2+h//4) for word,x,y,w,h in words(zoom, self.cfg)
                          if normalized(word).strip("[]|().:_") == "CONTINUAR"]
                if len(points) != 1:
                    return False
                point = points[0]
            x, y = point
            # O OCR pode demorar. Se o rodapé se moveu durante a leitura,
            # recalcular o alvo, sem clicar nas coordenadas antigas.
            crop = (x-28, y-8, x+29, y+9)
            screen = (left+crop[0], top+crop[1], left+crop[2], top+crop[3])
            if image.crop(crop).convert("L").tobytes() != grab(screen).convert("L").tobytes():
                return False
            return current.hwnd, (left+x, top+y)

        target = self.until(locate, "Continuar na janela de bloqueios do pedido " + expected)
        if target == ("recibo",):
            return False
        hwnd, point = target
        self.click(point, hwnd)
        return True

    def published_windows(self):
        gui = self.gui
        handles = []
        def collect(hwnd, _):
            handles.append(hwnd)
            return True
        gui.EnumWindows(collect, None)
        if gui.IsWindow(self.hwnd):
            gui.EnumChildWindows(gui.GetAncestor(self.hwnd, 2), collect, None)
        return [hwnd for hwnd in dict.fromkeys(handles)
                if gui.IsWindowVisible(hwnd) and gui.IsWindowEnabled(hwnd)
                and gui.GetClassName(hwnd) == "DisplayClientWindowClass"
                and self.same_connection(self.process.GetWindowThreadProcessId(hwnd)[1])]

    def published_receipt(self, number):
        """Procura a janela publicada mesmo quando a venda continua em foco."""
        gui = self.gui
        matches = []
        for hwnd in self.published_windows():
            left, top, right, bottom = box = gui.GetWindowRect(hwnd)
            if not (230 <= right-left <= 510 and 108 <= bottom-top <= 250):
                continue
            image = grab(box)
            local = receipt_footer(image, number, self.cfg)
            if local:
                point = left+local[0], top+local[1]
                if gui.WindowFromPoint(point) == hwnd:
                    matches.append((hwnd, box, point))
        if len(matches) > 1:
            raise Loading("Há mais de um recibo visível com o mesmo número.")
        return matches[0] if matches else None

    def acknowledge_published(self, target, number, method):
        hwnd, box, point = target
        gui = self.gui
        def verify():
            self.check()
            left, top, right, bottom = box
            number_point = left+round((right-left)*0.86), top+round((bottom-top)*0.34)
            if (not gui.IsWindow(hwnd) or gui.GetForegroundWindow() not in
                    (gui.GetAncestor(hwnd, 2), gui.GetAncestor(self.hwnd, 2))
                    or not self.same_connection(self.process.GetWindowThreadProcessId(hwnd)[1])
                    or gui.GetWindowRect(hwnd) != box or not gui.IsWindowEnabled(hwnd)
                    or gui.WindowFromPoint(point) != hwnd or gui.WindowFromPoint(number_point) != hwnd):
                raise Loading("A janela do recibo mudou durante a confirmação.")
            local = receipt_footer(grab(box), number, self.cfg)
            if not local or (box[0]+local[0], box[1]+local[1]) != point:
                raise Loading("Aguardando o mesmo número e botão no recibo.")
        verify()
        if method == "clique":
            self.native.click_settled(point, verify, self.pause)
            return
        if gui.GetAncestor(hwnd, 2) != hwnd:
            raise Loading("Aguardando o OK na janela publicada.")
        if gui.GetForegroundWindow() != hwnd:
            try:
                gui.SetForegroundWindow(hwnd)
            except gui.error as exc:
                raise Loading("Aguardando o foco do próprio recibo.") from exc
            verify()
        if gui.GetForegroundWindow() != hwnd:
            raise Loading("O recibo ainda não está em primeiro plano.")
        self.native.key("ENTER")

    def click_receipt_proxy(self, point, anchor, expected):
        """O GraphOn pode manter a venda ativa e publicar o OK em outro HWND."""
        gui = self.gui
        proxy = gui.WindowFromPoint(point)
        if (not proxy or gui.GetClassName(proxy) != "DisplayClientWindowClass"
                or not self.matches_process(proxy)):
            raise Covered("Outra janela cobre o OK do recibo.")
        x, y = point
        left, top, right, bottom = gui.GetWindowRect(proxy)
        # Ler apenas a região do aviso que pertence à superfície sob o cursor.
        box = (max(left, x-190), max(top, y-128), min(right, x+190), min(bottom, y+52))
        if box[2] <= box[0] or box[3] <= box[1]:
            raise Loading("Aguardando a posição da janela do recibo.")
        image = grab(box)
        rules = self.flow["dialogos"]
        located = painted_receipt(image, box[:2], proxy, self.cfg, self.scale_of())
        if located:
            message, ok = located.message, located.ok_point
            number_point = (located.rect[2]-24, located.rect[1]+10)
        else:
            # Alguns temas não conservam a borda clássica. A leitura ampliada
            # precisa mostrar tanto a confirmação numerada como um único OK.
            zoom = image.resize((image.width*3, image.height*3))
            tokens = words(zoom, self.cfg)
            message = " ".join(word for word, *_ in tokens)
            buttons = [(box[0]+(a+w//2)//3, box[1]+(b+h//2)//3) for word,a,b,w,h in tokens
                       if normalized(word).strip("[]|().:_") == "OK"]
            if len(buttons) != 1:
                raise Loading("Aguardando o OK dentro da janela de Informação.")
            ok = buttons[0]
            number_tokens = [(box[0]+(a+w//2)//3, box[1]+(b+h//2)//3) for word,a,b,w,h in tokens
                             if any(number in word for number in expected)]
            if len(number_tokens) != 1:
                raise Loading("Aguardando o número legível no recibo.")
            number_point = number_tokens[0]
        if (dialog_kind(message, rules) != "recibo" or receipt_numbers(message, rules) != expected
                or re.search(rules["falha_recibo"], normalized(message))):
            raise Covered("A superfície sobre o botão não confirma o mesmo pedido.")
        if max(abs(a-b) for a,b in zip(ok, point)) > 8:
            raise Loading("O botão OK mudou de posição.")

        # Conferir também a superfície e os pixels acima do OK (mensagem e
        # número). O mouse pode mudar a aparência do próprio botão ao passar.
        prompt_box = (box[0], box[1], box[2], ok[1]-18)
        prompt = image.crop((0, 0, image.width, prompt_box[3]-box[1])).convert("L").tobytes()
        def verify():
            self.check()
            text_window = gui.WindowFromPoint(number_point)
            if (not text_window or not (text_window == proxy or gui.IsChild(proxy, text_window))
                    or self.foreground() not in (anchor, proxy) or gui.WindowFromPoint(ok) != proxy
                    or not gui.IsWindowEnabled(proxy) or not gui.IsWindowVisible(proxy)
                    or gui.GetWindowRect(proxy) != (left, top, right, bottom)
                    or grab(prompt_box).convert("L").tobytes() != prompt):
                raise Loading("Aguardando o mesmo recibo sob o botão OK.")
        verify()
        self.native.click_settled(ok, verify, self.pause)

    def button(self, dialog, labels):
        accepted = {normalized(v) for v in labels}
        # Sim/Não localizados pela pergunta conferida dentro da mesma caixa.
        targeted_yes = (accepted in ({"SIM"}, {"NAO"})
                        and dialog.kind in ("gravar", "frete", "frete_gratuito"))
        target_hwnd = dialog.hwnd
        def locate(current):
            nonlocal target_hwnd
            # O GraphOn pode redesenhar a caixa entre a leitura da pergunta e
            # a procura do botão. Sempre obter a posição da leitura atual.
            if dialog.kind == "recibo":
                if not current or current.kind != "recibo":
                    raise Loading("Aguardando o recibo para fechar.")
                rules = self.flow["dialogos"]
                if receipt_numbers(current.message, rules) != receipt_numbers(dialog.message, rules):
                    raise RuntimeError("O número do recibo mudou antes do OK.")
                target_hwnd = current.hwnd
                if current.ok_point and "OK" in accepted:
                    if self.modal() != current:
                        return False
                    return current.ok_point
            if targeted_yes and (current is None or current.kind == "desconhecido"):
                return False
            if not current or (current.hwnd, current.kind) != (target_hwnd, dialog.kind):
                raise RuntimeError("O diálogo remoto mudou.")
            if not targeted_yes and dialog.kind not in ("recibo", "estoque") and current.rect != dialog.rect:
                raise RuntimeError("O diálogo remoto mudou.")
            if current.yes_point and accepted == {"SIM"}:
                return current.yes_point
            if current.no_point and accepted == {"NAO"}:
                return current.no_point
            if current.hwnd != self.hwnd:
                buttons = [c for c in self.native.descendants(current.hwnd)
                           if self.gui.IsWindowVisible(c) and "button" in self.gui.GetClassName(c).lower()
                           and normalized(self.native.text(c)) in accepted]
                if buttons:
                    if len(buttons) == 1 and self.gui.IsWindowEnabled(buttons[0]):
                        return self.center(self.gui.GetWindowRect(buttons[0]))
                    return False
            l,t,r,b = current.rect
            image = grab(current.rect)
            if targeted_yes:
                phrase = self.flow["dialogos"][current.kind]
                located = painted_confirmation(image, (l,t), current.hwnd, {current.kind: phrase}, self.cfg, self.scale_of())
                if located:
                    self.modal_text(current)
                    return located.no_point if accepted == {"NAO"} else located.yes_point
                # Na superfície compartilhada o texto Sim pode ser de outro
                # controle. Só aceitar um alvo vinculado à pergunta.
                if current.hwnd == self.hwnd:
                    return False
            zoom = 2
            tokens = words(image.resize((image.width*zoom, image.height*zoom)), self.cfg)
            points = [(l+(x+w//2)//zoom,t+(y+h//2)//zoom) for word,x,y,w,h in tokens
                      if normalized(word).strip("[]|().:_") in accepted]
            if not points:
                points = painted_buttons(image, labels, self.cfg, (l, t))
            if len(points) == 1:
                self.modal_text(current)
                return points[0]
            raise Loading(f"Mensagem {current.kind} em {current.rect}: {len(points)} botão(ões) com o rótulo; "
                          f"OCR: {' '.join(w for w, *_ in tokens)[:120]!r}.")
        label = "botão " + "/".join(labels)
        if dialog.kind == "recibo" and "OK" in accepted:
            numbers = receipt_numbers(dialog.message, self.flow["dialogos"])
            if len(numbers) != 1:
                raise RuntimeError("Número ambíguo no recibo.")
            number, = numbers
            sent = []
            last_sent = 0.0
            def acknowledged():
                nonlocal last_sent
                target = self.published_receipt(number)
                if target:
                    # A tecla padrão só se aplica ao próprio diálogo em foco.
                    # Se continuar presente, tentar o clique após o redesenho.
                    if len(sent) >= 2 or sent and time.monotonic()-last_sent < 1.2:
                        return False
                    if not sent:
                        method = "Enter" if self.gui.GetForegroundWindow() == target[0] else "clique"
                    else:
                        method = "clique" if sent[0] == "Enter" else "Enter"
                    self.acknowledge_published(target, number, method)
                    sent.append(method)
                    last_sent = time.monotonic()
                    self.waiting(f"fechamento do recibo {number} após {method} no OK")
                    return False
                current = self.modal()
                if not current:
                    # O operador também pode ter fechado o OK. O retorno da
                    # venda será conferido novamente antes de enviar F9.
                    h = self.foreground()
                    return (self.gui.IsWindowEnabled(h) and
                            (self.title_is(h, "selecao") or
                             self.title_is(h, "cabecalho") and self.read("cabecalho", "pedido") == number))
                if sent:
                    return False
                point = locate(current)
                if not point:
                    return False
                try:
                    self.click(point, target_hwnd)
                except Covered:
                    self.click_receipt_proxy(point, target_hwnd, numbers)
                sent.append("clique")
                last_sent = time.monotonic()
                return False
            def observe():
                try:
                    return acknowledged()
                except Exception as exc:
                    # ERROR_INVALID_WINDOW_HANDLE: o operador pode fechar a
                    # caixa entre EnumWindows e a leitura de seus controles.
                    if getattr(exc, "winerror", None) == 1400:
                        raise Loading("Conferindo a tela após o fechamento do recibo.") from exc
                    raise
            self.until(observe, label, stable=True)
            self.reading_receipt = False
            return
        if dialog.kind == "estoque" and accepted == {"SIM"}:
            def confirm_stock():
                nonlocal target_hwnd
                current = self.modal()
                if not current or current.kind != "estoque":
                    return False
                target_hwnd = current.hwnd
                point = current.yes_point
                if not point:
                    if current.hwnd == self.hwnd:
                        return False
                    point = locate(current)
                if not point:
                    return False
                def verify():
                    self.check()
                    if self.modal() != current:
                        raise Loading("Aguardando o mesmo aviso de estoque e o botão Sim.")
                    self.control_at(point, current.hwnd)
                verify()
                self.waiting(f"acionamento do Sim de estoque em {point}")
                self.native.click_settled(point, verify, self.pause)
                return True
            self.until(confirm_stock, label)
            return
        point = self.until(lambda: locate(self.modal()), label)
        self.click(point, target_hwnd)
        def closed():
            next_dialog = self.modal()
            return not next_dialog or (next_dialog.hwnd,next_dialog.kind) != (target_hwnd,dialog.kind)
        self.until(closed, "fechamento da mensagem no AppController")

    def type_character(self, char):
        self.native.remote_character(char)
