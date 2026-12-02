"""Execução em lote, interrupção, diário e identificação de gravações já tentadas."""
import json
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Event, Thread

from detector import ActiveLoading, Desktop, FocusLost, Loading, ModalOpen, Stopped, loading_text, normalized
from input_reader import ROOT, cnpj_digits, code, load_clients, quantity, quantity_entry, quantity_matches


def code_version():
    """Identifica o código carregado na abertura do painel (o log mostra se a atualização entrou)."""
    import hashlib
    digest = hashlib.sha256()
    for name in ("runner.py", "detector.py", "cloud_desktop316.py", "input_reader.py",
                 "graphon.py", "dock.py", "wininput.py", "app.py"):
        path = ROOT / name
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b"")
    return digest.hexdigest()[:8]


VERSION = code_version()


class Emergency:
    """RegisterHotKey global com confirmação do registro antes da primeira entrada."""
    def __init__(self, stop):
        self.stop = stop
        self.done, self.ready = Event(), Event()
        self.error = ""

    def listen(self):
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        registered = []
        try:
            for ident, mods, key in [(1, 0, 0x1B), (2, 2 | 4, ord("Q"))]:
                if not u.RegisterHotKey(None, ident, mods | 0x4000, key):
                    raise RuntimeError("ESC ou Ctrl+Shift+Q já utilizado por outro aplicativo.")
                registered.append(ident)
            for vk in (0x1B, 0x51):
                u.GetAsyncKeyState(vk)
            self.ready.set()
            msg = wintypes.MSG()
            while not self.done.wait(0.015):
                hotkey = u.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1)
                escape = u.GetAsyncKeyState(0x1B) & 0x8001
                chord = (u.GetAsyncKeyState(0x11) & 0x8000 and u.GetAsyncKeyState(0x10) & 0x8000
                         and u.GetAsyncKeyState(0x51) & 0x8001)
                if hotkey or escape or chord:
                    self.stop.set()
        except Exception as exc:
            self.error = str(exc)
            self.stop.set()
        finally:
            for ident in registered:
                u.UnregisterHotKey(None, ident)
            self.ready.set()

    def __enter__(self):
        self.thread = Thread(target=self.listen, daemon=True)
        self.thread.start()
        self.ready.wait()
        if self.error:
            raise RuntimeError(self.error)
        return self

    def __exit__(self, *args):
        self.done.set()
        self.thread.join()


@contextmanager
def exclusive(path):
    import msvcrt
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Outro lote já está em execução.") from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


class History:
    def __init__(self, db):
        self.db = db
        db.execute("""CREATE TABLE IF NOT EXISTS pedidos
            (chave TEXT PRIMARY KEY, estado TEXT NOT NULL, numero TEXT, origem TEXT,
             filial TEXT, cliente TEXT)""")
        columns = {r[1] for r in db.execute("PRAGMA table_info(pedidos)")}
        with db:
            for name in ("filial", "cliente"):
                if name not in columns:
                    db.execute(f"ALTER TABLE pedidos ADD COLUMN {name} TEXT")

    def state(self, order):
        return self.db.execute("SELECT estado,numero FROM pedidos WHERE chave=?", (order.identity(),)).fetchone()

    def pending(self, order, expected):
        with self.db:
            self.db.execute("INSERT INTO pedidos (chave, estado, numero, origem, filial, cliente) "
                            "VALUES (?, 'a conferir', ?, ?, ?, ?)",
                            (order.identity(), expected, order.source, order.receiving_branch or order.branch,
                             order.recipient))

    def created(self, order, number):
        with self.db:
            self.db.execute("UPDATE pedidos SET estado='criado', numero=? WHERE chave=?",
                            (number, order.identity()))


def select_customer(ui, key):
    from difflib import SequenceMatcher

    old = ui.until(ui.customer_snapshot, "leitura da seleção de cliente")
    ui.write("selecao", "cliente", key)  # write confere todos os dígitos antes do Enter.
    expected_tax = ui.customer_tax_ids.get(key)
    def content(text):
        return "".join(c for c in normalized(text) if c.isalnum())
    def populated(field, value):
        if content(value) in {"CLIENTE", "ENDERECO", "NOME", "CODIGO"}:
            return False
        return sum(c.isalpha() for c in value) >= (3 if field == "nome" else 2)
    cleared = {f for f in ("nome", "endereco") if not populated(f, old[f])}
    reason = "aguardando a primeira leitura após Enter"
    def loaded():
        nonlocal reason
        try:
            values = ui.customer_snapshot()
        except Loading as exc:
            reason = str(exc)
            raise
        current = values["cliente"]
        tax = cnpj_digits(values["cnpj"])
        tax_matches = bool(expected_tax and tax == expected_tax)
        present = []
        fresh = []
        for field in ("nome", "endereco"):
            value = values[field]
            if loading_text(value):
                cleared.add(field)
                reason = "WinThor informa carregamento"
                raise ActiveLoading(reason)
            if not populated(field, value):
                cleared.add(field)
                continue
            present.append(field)
            if (old["cliente"] == key or field in cleared or
                    SequenceMatcher(None, content(old[field]), content(value)).ratio() < 0.90):
                fresh.append(field)
        reason = (f"código lido {current!r}, campos preenchidos {', '.join(present) or 'nenhum'}, "
                  f"campos atualizados {', '.join(fresh) or 'nenhum'}")
        if expected_tax and tax and not tax_matches:
            reason += ", CNPJ diferente da base"
            return False
        if current != key and (re.fullmatch(r"[0-9]+", current) or not tax_matches):
            return False
        # O CNPJ exclusivo da base identifica também um cadastro já exibido antes do Enter.
        # Estabilizar a identidade do cliente, não a transcrição inteira do endereço.
        if present and (tax_matches or (fresh and current == key)):
            return key
        return False

    with ui.follow_window("selecao"):
        ui.key("selecao", "ENTER")
        try:
            ui.until(loaded, f"cadastro do cliente {key}", stable=True)
        except TimeoutError as exc:
            raise TimeoutError(f"Cliente {key} após Enter. Última leitura: {reason}.") from exc


def lookup_product(ui, key, commit, log):
    def amount(text):
        try:
            return quantity(text, allow_zero=True)
        except ValueError:
            return None

    before = ui.until(ui.product_snapshot, "campos do item antes da consulta")
    empty_slot = before["produto"] == "0" and before["descricao"] == ""
    qty_idle = amount(before["quantidade"]) == 0 or (empty_slot and before["quantidade"] == "")
    price_idle = amount(before["valor"]) == 0 or (empty_slot and before["valor"] == "")
    old_detail = normalized(before["descricao"] or "")
    detail_cleared = before["descricao"] == ""
    last = None

    def loaded():
        nonlocal qty_idle, price_idle, detail_cleared, last
        row = ui.product_snapshot()
        code, detail = row["produto"], normalized(row["descricao"] or "")
        qty, price = amount(row["quantidade"]), amount(row["valor"])
        has_detail = sum(ch.isalnum() for ch in detail) >= 2
        busy = loading_text(detail)
        state = (code, has_detail, row["quantidade"], row["valor"], busy)
        if log and state != last:
            log("leitura do produto após Enter", solicitado=key, codigo_lido=code,
                descricao_presente=has_detail, qtde_lida=row["quantidade"], valor_lido=row["valor"], carregando=busy)
        last = state
        if busy:
            raise ActiveLoading("Cadastro em carregamento.")
        if code != key:
            return False
        qty_idle = qty_idle or qty == 0
        price_idle = price_idle or price == 0
        detail_cleared = detail_cleared or row["descricao"] == ""
        # A quantidade ou o valor que a 316 preenche após Enter também identifica
        # o fim da consulta. Dados positivos já presentes no item anterior não bastam.
        if qty is not None and qty > 0:
            if qty_idle:
                return ("Qtde preenchida pela 316", qty)
            if price_idle and price is not None and price > 0:
                return ("Valor carregado pela 316", price)
        if has_detail and (detail_cleared or (old_detail and detail != old_detail) or before["produto"] == key):
            return ("descrição carregada", key)
        return False

    ui.fill("itens", "produto", key, commit=commit)
    try:
        signal, _ = ui.until(loaded, f"liberação do produto {key} para preencher Qtde", stable=True)
    except TimeoutError as exc:
        if last:
            code, detail, qty, price, _ = last
            raise TimeoutError(f"{exc} Produto lido {code!r}, Qtde {qty!r}, Valor {price!r}, "
                               f"descrição presente {detail}.") from exc
        raise
    if log:
        log("item disponível para preencher Qtde", produto=key, confirmado_por=signal)


def lookup(ui, screen, key_field, key, detail_field, *, commit="ENTER", log=None):
    if screen == "itens" and key_field == "produto":
        return lookup_product(ui, key, commit, log)

    def fields():
        if ui.modal():
            raise ModalOpen("Mensagem inesperada durante o carregamento do cadastro.")
        return ui.read(screen, key_field), ui.read(screen, detail_field).strip()
    old_key, old_detail = ui.until(fields, f"campos de {key_field} disponíveis")
    cleared = not old_detail
    last = ""
    def loaded():
        nonlocal cleared, last
        current_key, detail = fields()
        last = f"código lido {current_key!r}, descrição {detail[:60]!r}"
        if loading_text(detail):
            cleared = True
            raise ActiveLoading("Cadastro em carregamento.")
        if sum(c.isalnum() for c in detail) < 2:
            cleared = True
            return False
        if current_key != key:
            return False
        if old_key != key and not cleared and normalized(detail) == normalized(old_detail):
            return False
        return detail
    ui.write(screen, key_field, key)
    ui.key(screen, commit)
    try:
        ui.until(loaded, f"{key_field} {key} com {detail_field} carregado", stable=True)
    except TimeoutError as exc:
        raise TimeoutError(f"{exc} Última leitura: {last}.") from exc


def await_inclusion(ui, index, on_shortage, *, item=None, order_number=None, log=None):
    # Depois da seta verde, toda repetição é apenas de leitura.
    order_window = ui.hwnd
    last_count = None

    def outcome():
        nonlocal last_count
        h = ui.modal()
        if h:
            return ("mensagem", h)
        try:
            count = ui.read("itens", "contador")
            if count == str(index):
                return ("contador", index)
            if count != last_count and log:
                log("conferindo a linha na grade", indice=index, contador_lido=count)
            last_count = count
            if item and (not count.isdecimal() or int(count) < index) and ui.grid_has_item(index, item):
                return ("grade", index)
        except ModalOpen:
            return False
        return False

    def same_order():
        try:
            return (ui.foreground() == order_window and not ui.modal()
                    and ui.read("cabecalho", "pedido") == order_number and ui.tab_ready("itens"))
        except (FocusLost, ModalOpen):
            return False

    def observe(probe, label):
        while True:
            try:
                return ui.until(probe, label, stable=True)
            except FocusLost:
                if not order_number:
                    raise
                if log:
                    log("aguardando retorno à aba Itens do mesmo pedido", numero=order_number, indice=index)
                ui.until(same_order, f"retorno à aba Itens do pedido {order_number}", stable=True)

    result, h = observe(outcome, f"resposta à inclusão do item {index}")
    if result == "mensagem":
        current = ui.match_modal(h, *ui.flow["dialogos"]["estoque"])
        ui.button(current, ["Sim"])
        on_shortage()
        def committed():
            state = outcome()
            return state and state[0] != "mensagem" and state
        result, _ = observe(committed, f"{index} itens confirmados na grade")
    return result


def select_freight(ui, phrase, log):
    def activate_carrier():
        if not ui.sample(ui.modal, "janela do frete"):
            ui.click_field("cabecalho", "transportadora")
            log("clique enviado ao campo de código da Transportadora")

    def state():
        if ui.modal():
            return "mensagem"
        try:
            return "marcado" if ui.third_selected() else "desmarcado"
        except ModalOpen:
            return False  # Uma caixa entrou durante a leitura; identificá-la na próxima sondagem.

    changed = False
    for attempt in (1, 2):
        try:
            sent = ui.click_third(by_label=attempt == 2)
            changed |= sent
            log("opção Terceiro localizada", tentativa=attempt,
                alvo="círculo" if attempt == 1 else "rótulo", clique_enviado=sent)
            activate_carrier()
        except ModalOpen:
            break

        # Primeiro dar à saída do campo a oportunidade de abrir o diálogo.
        # Uma leitura atrasada da marca não pode impedir o clique em Transportadora.
        try:
            ui.until(ui.modal, "aviso de alteração do frete", timeout=4)
            break
        except TimeoutError:
            pass
        observed = ui.until(state, "estado do frete após acionar Transportadora", stable=True)
        log("resposta do frete", tentativa=attempt, estado=observed)
        if observed == "mensagem":
            break
        if observed == "marcado":
            if not changed:
                return  # Frete anteriormente selecionado, sem alteração pendente.
            if attempt == 1:
                # O rádio já está marcado; só reativar o campo da transportadora.
                try:
                    activate_carrier()
                except ModalOpen:
                    pass
            break
        if attempt == 2:
            raise RuntimeError("Terceiro permaneceu desmarcado após clicar no círculo e no rótulo "
                               "e acionar Transportadora. Confira o frete na 316.")

    log("aguardando confirmação de alteração do tipo de entrega")
    ui.confirm(phrase, "Sim")
    log("alteração do tipo de entrega confirmada")
    ui.until(ui.third_selected, "frete Terceiro após a confirmação", stable=True)


def header_order_number(ui, log):
    last = None
    def probe():
        nonlocal last
        value = ui.read("cabecalho", "pedido")
        if value != last:
            log("leitura do número no cabeçalho", lido=value)
            last = value
        return value if re.fullmatch(r"[0-9]{3,}", value) else False
    try:
        return ui.until(probe, "número no cabeçalho", stable=True)
    except (TimeoutError, FocusLost) as exc:
        raise type(exc)(f"{exc} Última leitura do Nº Pedido: {last!r}.") from exc


def process_order(ui, order, branch, nf, cfg, history, report, log):
    flow = ui.flow
    tabs, dialogs = flow["abas"], flow["dialogos"]
    header = "cabecalho"
    ui.order_number = ui.order_tab = None
    log("selecionando cliente")
    ui.wait_main("selecao")
    select_customer(ui, order.recipient)
    log("cliente carregado", cliente=order.recipient)
    with ui.follow_window("pedido"):
        ui.key("selecao", order.start)
        log(f"{order.start} enviado. Aguardando a janela do pedido")
        ui.wait_main(header)
        ui.until(lambda: ui.header_recipient(order.recipient), "destinatário no cabeçalho", stable=True)
    log("janela do pedido confirmada", janela=ui.hwnd)
    log("preenchendo cabeçalho")
    for field, value in [("filial", branch), ("filial_nf", nf), ("tipo_venda", cfg["tipo_venda"])]:
        log(f"conferindo {field}", solicitado=value)
        ui.wait_input(header, field)
        if ui.sample(lambda: ui.read(header, field), f"leitura de {field}") != value:
            if field in ("filial", "filial_nf"):
                ui.write(header, field, value, commit_tab=True)
            else:
                ui.write(header, field, value, combo=True)
                ui.key(header, "TAB")
                ui.until(lambda: ui.read(header, field) == value, f"{field} atualizado", stable=True)
        log(f"{field} confirmado", valor=value)
    ui.freight_anchor = None
    with ui.follow_window("pedido"):
        select_freight(ui, dialogs["frete"], log)
    log("preenchendo transportadora", solicitado=cfg["transportadora"])
    lookup(ui, header, "transportadora", cfg["transportadora"], "nome_transportadora", commit="TAB")
    log("nome da transportadora carregado", codigo=cfg["transportadora"])
    ui.until(lambda: ui.header_recipient(order.recipient), "destinatário antes de abrir Itens")
    for field, expected in [("filial", branch), ("filial_nf", nf),
                            ("tipo_venda", cfg["tipo_venda"]), ("transportadora", cfg["transportadora"])]:
        ui.until(lambda: ui.read(header, field) == expected, f"{field} = {expected}")
    expected = header_order_number(ui, log)
    ui.order_number = expected
    log("abrindo Itens", atalho=tabs["itens"])
    ui.key(header, tabs["itens"])
    ui.until(lambda: ui.tab_ready("itens") and ui.read("itens", "contador") == "0",
             "aba Itens aberta com grade vazia", stable=True)
    ui.order_tab = "itens"
    for index, item in enumerate(order.items, 1):
        detail = {"indice": index, "produto": item.product, "quantidade": str(item.qty), "linha": item.line}
        try:
            log("incluindo item", **detail)
            lookup(ui, "itens", "produto", item.product, "descricao", log=log)
            log("produto carregado", **detail)
            # Conferir ainda no editor: após sair dele a máscara de seis casas
            # pode ocultar parte da quantidade em campos estreitos do GraphOn.
            ui.write("itens", "quantidade", quantity_entry(item.qty), numeric=True)
            log("quantidade conferida", **detail)
            def item_ready():
                return (ui.read("itens", "produto") == item.product
                        and quantity_matches(ui.read("itens", "quantidade"), item.qty))
            ui.click_field("itens", "incluir", verify=item_ready)
            with ui.follow_window("pedido"):
                ui.awaiting_stock = True
                try:
                    source = await_inclusion(ui, index, lambda: log("estoque insuficiente aceito", **detail),
                                             item=item, order_number=expected, log=log)
                finally:
                    ui.awaiting_stock = False
            log("item incluído", confirmado_por=source, **detail)
        except Exception as exc:
            log("item interrompido", **detail, erro=str(exc))
            raise
    if order.observation:
        log("abrindo Total", atalho=tabs["total"])
        ui.order_tab = None
        ui.key("itens", tabs["total"])
        ui.until(lambda: ui.tab_ready("total"), "aba Total aberta", stable=True)
        ui.order_tab = "total"
        ui.write("total", "obs2", order.observation)
        screen = "total"
    else:
        screen = "itens"
    # Gravar a intenção em disco ANTES de qualquer comando que possa efetivar o pedido.
    ui.wait_input(screen)
    ui.check()
    history.pending(order, expected)
    log("iniciando gravação", numero_em_tela=expected)
    ui.key(screen, tabs["gravar"])
    ui.order_number = None  # A partir do F2, a confirmação usa o número do recibo.
    ui.confirm(dialogs["gravar"], "Sim")
    log("confirmação da gravação atendida", numero_em_tela=expected)
    receipt, number = ui.receipt(expected, allow_blocks=True)
    if number is None:
        log("janela de bloqueios apresentada", numero_em_tela=expected)
        if ui.continue_blocks(receipt, expected):
            log("Continuar acionado. Aguardando o recibo", numero_em_tela=expected)
        receipt, number = ui.receipt(expected)
    history.created(order, number)
    report["criados"].append(number)
    log("pedido criado", numero=number)
    with ui.follow_window("selecao"):
        return_to_selection(ui, receipt, number, log)


def return_to_selection(ui, receipt, number, log):
    header = "cabecalho"
    ui.button(receipt, ui.flow["dialogos"]["fechar_recibo"])
    log("recibo fechado", numero=number)
    # Na tela inicial F9 localiza cliente. Só usar F9 se o pedido confirmado continuar aberto.
    def after_receipt():
        if ui.modal():
            return False
        h = ui.foreground()
        if ui.title_is(h, "selecao"):
            return "selecao"
        if ui.title_is(h, header) and ui.read(header, "pedido") == number:
            return header
        return False
    if ui.until(after_receipt, "retorno após o recibo", stable=True) == header:
        key = ui.flow["abas"]["fechar"]
        ui.key(header, key)
        log(f"{key} enviado. Aguardando a seleção de cliente")
    ui.wait_main("selecao")
    log("seleção de cliente disponível", janela=ui.hwnd)


def execution_folder():
    return Path(os.environ.get("WINTHOR316_EXECUCOES") or ROOT / "execucoes")


def run_batch(orders, branch, nf, cfg, stop, notify, *, bound=None):
    if sys.platform != "win32":
        raise RuntimeError("Execute o robô no Windows com o WinThor aberto.")
    routes = [(order, code(order.shipping_branch or branch, True), code(order.shipping_branch or nf, True))
              for order in orders]
    folder = execution_folder()
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report = {"criados": [], "ja_criados": [], "a_conferir": [], "erro": "", "log": str(folder / f"{stamp}.jsonl")}
    current = None
    ui = Desktop(cfg, stop)
    def log(event, **data):
        row = {"hora": datetime.now().astimezone().isoformat(), "evento": event,
               "arquivo": current.source if current else "",
               "filial_origem": (current.file_shipping_branch or current.branch) if current else "",
               "filial_recebe": (current.receiving_branch or current.branch) if current else "",
               "cliente_316": current.recipient if current else "", "filial_saida": branch,
               "filial_nf": nf, "pedido_origem": current.reference if current else "", **data}
        with Path(report["log"]).open("a", encoding="utf-8") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
        notify(row)

    with exclusive(folder / "lote.lock"):
        db = sqlite3.connect(folder / "historico.sqlite")
        try:
            history = History(db)
            with Emergency(stop):
                from dock import batch_form, survey
                from cloud_desktop316 import CloudDesktop
                _, _, forms, _ = survey(ui.flow, cfg)
                selected = batch_form(forms, bound)
                if selected.cloud:
                    ui = CloudDesktop(cfg, stop, selected)
                load_clients(ROOT / cfg["base_clientes"], tax_ids=ui.customer_tax_ids)
                ui.waiting = lambda label: log("aguardando", etapa=label)
                ui.other_selections = {f.hwnd for f in forms if f.screen == "selecao" and f.pid == selected.pid
                                       and f.hwnd != selected.hwnd and not ui.gui.IsChild(f.hwnd, selected.hwnd)
                                       and not ui.gui.IsChild(selected.hwnd, f.hwnd)}
                log("janela vinculada ao lote", versao=VERSION, processo_id=selected.pid, janela=selected.hwnd,
                    selecoes_detectadas=sum(f.screen == "selecao" for f in forms))
                if selected.cloud:
                    ui.attach()
                else:
                    ui.attach(selected)
                for index, (current, branch, nf) in enumerate(routes, 1):
                    ui.check()
                    log("pedido na fila", indice_pedido=index, total_pedidos=len(orders))
                    previous = history.state(current)
                    if previous:
                        status, number = previous
                        if status == "criado":
                            report["ja_criados"].append(number)
                            log("pedido já criado", numero=number)
                            continue
                        raise RuntimeError(f"Gravação anterior a conferir no WinThor: {number}. "
                                   "Consulte o número e use \"Conferir pedidos pendentes…\" no painel.")
                    process_order(ui, current, branch, nf, cfg, history, report, log)
        except Exception as exc:
            report["erro"] = str(exc)
            state = history.state(current) if current else None
            if state and state[0] == "a conferir":
                report["a_conferir"].append(state[1])
            try:
                shot = ui.screenshot(folder / f"{stamp}-tela.png") if ui.hwnd else None
            except Exception as screenshot_error:
                shot = f"Falha de captura: {screenshot_error}"
            log("parado" if isinstance(exc, Stopped) else "erro", erro=str(exc), captura=shot)
        finally:
            db.close()
        log("resumo", **report)
    return report
