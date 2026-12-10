import shutil
import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pdfplumber
from openpyxl import Workbook

from detector import ActiveLoading, Desktop, Stopped, workflow
from dock import classify
from input_reader import ROOT, load_clients, read_batch as load_batch, settings
from runner import History, await_inclusion, lookup, process_order, return_to_selection, select_customer

FIXTURES = Path(__file__).with_name("fixtures").resolve()
PDF = FIXTURES / "pedido.pdf"
CSV = FIXTURES / "itens.csv"
BASE = FIXTURES / "base.xlsx"


def read_batch(paths):
    return load_batch(paths, {**settings(), "base_clientes": str(BASE)})


class Inputs(unittest.TestCase):
    def test_documentos_fornecidos(self):
        clients = load_clients(BASE)
        self.assertEqual(len(clients), 2)
        self.assertEqual(clients["58"], "90001")
        pdf, csv = read_batch([PDF, CSV])
        self.assertEqual(pdf.reference, "700001")
        self.assertEqual(pdf.observation, "PEDIDO PARA ATENDER CLIENTE: 600001 ALFA")
        self.assertEqual([i.product for i in pdf.items], ["100101", "100102", "100103"])
        self.assertEqual([i.product for i in csv.items], ["200101", "200102", "200103", "200104"])
        self.assertTrue(all(i.qty == 1 for i in pdf.items + csv.items))
        self.assertEqual(csv.observation, "")
        self.assertEqual(pdf.recipient, csv.recipient)

    def test_xlsx_filiais_e_atalho(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"itens.xlsx"
            book = Workbook()
            ws = book.active
            # A posição manda: o texto do cabeçalho (aqui trocado) não muda a leitura.
            ws.append(["PRODUT", "FILIAL", "QTD", "ATALHO"])
            ws.append(["58", "000123", 1.5, "F4"])
            ws.append(["1A", "494", 2, "F2"])
            ws.append(["58", "000124", "2,000000", "F4"])
            book.save(path)
            a, b = read_batch([path])
            self.assertEqual((a.recipient, a.start, a.observation), ("90001", "F4", ""))
            self.assertEqual(a.items[0].product, "000123")
            self.assertEqual(sum(i.qty for i in a.items), 3.5)
            self.assertEqual(b.recipient, "90003")

    def test_csv_com_linha_invalida(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"itens.csv"
            path.write_text("FILIAL;PRODUT;QTD\n58;123;1\n58;987;0")
            with self.assertRaisesRegex(ValueError, "linha 3"):
                read_batch([path])

    def test_quantidades_equivalentes_e_fracoes_ate_a_grade(self):
        from input_reader import pdf_order, quantity
        for raw, typed in [("200", "200"), ("200,00", "200"), ("200.00", "200"),
                           ("200,000000", "200"), ("1.250,50", "1250,5"),
                           ("1,250.50", "1250,5"), ("2,750000", "2,75"), (1e-6, "0,000001")]:
            with self.subTest(raw=raw):
                amount = quantity(raw)
                self.assertEqual(amount, Decimal(typed.replace(",", ".")))

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "distribuicao.csv"
            file.write_text("FL SAIDA;COD;58\n12;101;200,00\n12;102;200.00\n12;103;2,7500")
            order, = read_batch([file])
            ui = Simulated316()
            amounts = []
            click = ui.click_field
            def collect(screen, field, **options):
                if field == "incluir":
                    amounts.append(ui.fields["quantidade"])
                click(screen, field, **options)
            ui.click_field = collect
            with sqlite3.connect(":memory:") as db:
                process_order(ui, order, "12", "12", settings(), History(db), {"criados": []}, Mock())
            self.assertEqual([Decimal(text.replace(",", ".")) for text in amounts],
                             [Decimal(200), Decimal(200), Decimal("2.75")])
            self.assertEqual(ui.keys[-1], "F9")
            file.write_text('FILIAL,PRODUT,QTD\n58,101,"2,75"')
            self.assertEqual(read_batch([file])[0].items[0].qty, Decimal("2.75"))
            file.write_text('FILIAL,PRODUT,QTD\n58,101,2,75')
            with self.assertRaisesRegex(ValueError, "linha 2"):
                read_batch([file])

        with pdfplumber.open(PDF) as pdf:
            original = pdf.pages[0].extract_text(x_tolerance=1)
        text = original.replace(" 1,00 10,00", " 200.00 10,00").replace("TOTAL: 3,00", "TOTAL: 600.00")
        parsed = pdf_order([(1, text, "PDF texto")], PDF, load_clients(BASE), settings())
        self.assertEqual([item.qty for item in parsed.items], [Decimal(200)] * 3)

    def test_quantidade_com_ponto_de_milhar_e_ambigua(self):
        from input_reader import quantity
        self.assertEqual(quantity("1.000,00"), 1000)
        self.assertEqual(quantity("1,5"), Decimal("1.5"))
        self.assertEqual(quantity("2.5"), Decimal("2.5"))
        self.assertEqual(quantity("0.500"), Decimal("0.5"))
        self.assertEqual(quantity(1.125), Decimal("1.125"))  # célula numérica do Excel
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"itens.csv"
            path.write_text("FILIAL;PRODUT;QTD\n58;123;1\n58;987;1.000")
            with self.assertRaisesRegex(ValueError, "linha 3.*ambígua"):
                read_batch([path])

    @unittest.skipUnless(shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists(), "OCR indisponível")
    def test_pdf_imagem(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"imagem.pdf"
            with pdfplumber.open(PDF) as pdf:
                pdf.pages[0].to_image(resolution=288).original.convert("RGB").save(path, resolution=288)
            scan, = read_batch([path])
            original, = read_batch([PDF])
            self.assertEqual(scan.method, "PDF OCR")
            self.assertEqual(scan.observation, original.observation)
            self.assertEqual(scan.identity(), original.identity())
            self.assertEqual([(i.product, i.qty) for i in scan.items], [(i.product, i.qty) for i in original.items])


class Simulated316:
    receipt_messages = Desktop.receipt_messages
    continue_blocks = Desktop.continue_blocks
    customer_tax_ids = {}
    waiting = staticmethod(lambda label: None)
    def header_recipient(self, expected):
        return self.fields["cliente"] == expected

    def customer_snapshot(self):
        return {f: self.fields.get(f, "") for f in ("cliente","nome","endereco","cnpj")}

    follow_window = Desktop.follow_window
    hwnd = 316
    def __init__(self, shortage_at=2):
        self.flow = workflow()
        self.gui = Mock()
        self.gui.GetWindowText.return_value = self.flow["dialogos"]["bloqueios"]
        self.fields = {"cliente": "", "endereco": "Endereço carregado", "pedido": "71000319",
                       "descricao": "Descrição do produto", "contador": "0"}
        self.dialog = None
        self.third = False
        self.shortage_at = shortage_at
        self.clicks, self.keys, self.buttons = [], [], []

    def wait_main(self, screen):
        if self.dialog:
            raise AssertionError(self.dialog)

    def until(self, probe, label, *, stable=False, timeout=None):
        previous = None
        for _ in range(12):
            try:
                result = probe()
            except ActiveLoading:
                result = None
            if result and (not stable or result == previous):
                return result
            previous = result
        raise TimeoutError(label)

    sample = Desktop.sample
    def check(self): pass
    def pause(self): pass
    def wait_input(self, screen, field=None): pass
    def grid_has_item(self, index, item): return False
    def tab_ready(self, screen): return True
    def foreground(self): return 1
    def title_is(self, h, screen): return screen != "selecao"
    def click_third(self, *, by_label=False):
        if self.third:
            return False
        self.click_field("cabecalho", "terceiro")
        return True
    def third_selected(self): return self.third
    def read(self, screen, field): return self.fields.get(field, "")
    def write(self, screen, field, value, **options): self.fields[field] = value
    def modal(self): return self.dialog

    def key(self, screen, key):
        self.keys.append(key)
        if key == "ENTER":
            if screen == "selecao":
                self.fields["endereco"] = "Endereço " + self.fields["cliente"]
            else:
                self.fields["descricao"] = "Produto " + self.fields["produto"]
        if key == "TAB" and self.fields.get("transportadora"):
            self.fields["nome_transportadora"] = "Transportadora cadastrada"
        if key == "F2": self.dialog = self.flow["dialogos"]["gravar"]

    def click_field(self, screen, field):
        self.clicks.append(field)
        if field == "terceiro":
            self.dialog = self.flow["dialogos"]["frete"]
        elif field == "incluir":
            if self.clicks.count(field) == self.shortage_at:
                self.dialog = "Estoque Insuficiente! Deseja Incluí-lo assim mesmo?"
            else:
                self.fields["contador"] = str(int(self.fields["contador"])+1)

    def match_modal(self, h, *phrases):
        if not all(p in h for p in phrases):
            raise RuntimeError("Diálogo inesperado")
        return h

    def button(self, h, labels):
        self.buttons.append(labels[0])
        if h.startswith("Estoque"):
            self.fields["contador"] = str(int(self.fields["contador"])+1)
        self.dialog = None

    def confirm(self, phrase, button):
        self.match_modal(self.dialog, phrase)
        self.button(self.dialog, [button])
        if phrase == self.flow["dialogos"]["frete"]:
            self.third = True
        else:
            self.dialog = "Bloqueios"

    def is_blocks(self, h): return h == "Bloqueios"
    def receipt(self, expected, *, allow_blocks=False):
        if allow_blocks and self.dialog == "Bloqueios":
            return self.dialog, None
        return "recibo", expected


class Execution(unittest.TestCase):
    def test_lotes_e_estoque(self):
        for order in read_batch([PDF, CSV]):
            with self.subTest(order=order.source), sqlite3.connect(":memory:") as db:
                h = History(db)
                ui = Simulated316()
                report = {"criados": []}
                log = Mock()
                process_order(ui, order, "36", "36", settings(), h, report, log)
                self.assertEqual(ui.clicks.count("incluir"), len(order.items))
                self.assertEqual(ui.fields.get("obs2", ""), order.observation)
                self.assertEqual("F7" in ui.keys, bool(order.observation))
                self.assertEqual(ui.keys[-1], "F9")
                self.assertEqual(ui.fields["tipo_venda"], "10")
                self.assertEqual(ui.fields["transportadora"], "5576")
                self.assertEqual(ui.fields["filial_nf"], ui.fields["filial"])
                self.assertEqual(ui.buttons, ["Sim", "Sim", "Sim", "Continuar", "OK"])
                self.assertEqual(h.state(order), ("criado", "71000319"))
                self.assertEqual(report["criados"], ["71000319"])

    def test_f5_aguarda_nome_da_transportadora(self):
        ui = Simulated316()
        original_read = ui.read
        names = iter(["", "", "", "EXEMPLO", "EXEMPLO"])
        observed = []
        def read(screen, field):
            if field == "nome_transportadora":
                value = next(names)
                observed.append(value)
                self.assertNotIn("F5", ui.keys)
                return value
            return original_read(screen, field)
        ui.read = read
        order, = read_batch([PDF])
        with sqlite3.connect(":memory:") as db:
            process_order(ui, order, "36", "36", settings(), History(db), {"criados":[]}, Mock())
        self.assertEqual(observed, ["", "", "", "EXEMPLO", "EXEMPLO"])
        self.assertIn("F5", ui.keys)

    def test_cabecalho_2s_e_confirmacao_ao_clicar_na_transportadora(self):
        class Freight316(Simulated316):
            def __init__(self):
                super().__init__()
                self.fields.update(filial="2S", filial_nf="2S", tipo_venda="10")
                self.actions = []
            def write(self, screen, field, value, **options):
                self.actions.append(("write",field,value))
                super().write(screen,field,value,**options)
            def click_field(self, screen, field):
                self.actions.append(("click",field))
                if field == "terceiro":
                    self.clicks.append(field)
                    self.third = True
                elif field == "transportadora" and self.third:
                    self.dialog = self.flow["dialogos"]["frete"]
                else:
                    super().click_field(screen,field)
            def button(self, h, labels):
                self.actions.append(("button",labels[0]))
                super().button(h,labels)
            def key(self, screen, key):
                self.actions.append(("key",key))
                super().key(screen,key)
        ui = Freight316()
        order, = read_batch([PDF])
        with sqlite3.connect(":memory:") as db:
            report = {"criados":[]}
            process_order(ui,order,"36","36",settings(),History(db),report,Mock())
            self.assertEqual(report["criados"],["71000319"])
        sequence = [("write","filial","36"),("write","filial_nf","36"),("click","terceiro"),
                    ("click","transportadora"),("button","Sim"),("write","transportadora","5576"),
                    ("key","F5"),("key","F7"),("write","obs2",order.observation),("key","F2"),("key","F9")]
        idx = [ui.actions.index(action) for action in sequence]
        self.assertEqual(idx, sorted(idx))
        self.assertNotIn(("write","tipo_venda","10"),ui.actions)
        self.assertEqual(ui.clicks.count("incluir"),len(order.items))

    def test_recibo_que_ja_voltou_a_selecao(self):
        ui = Simulated316()
        ui.title_is = lambda _,screen: screen == "selecao"
        return_to_selection(ui, "recibo", "71000319", Mock())
        self.assertEqual(ui.buttons, ["OK"])
        self.assertNotIn("F9", ui.keys)

    def test_f9_confere_venda_gravada(self):
        ui = Simulated316()
        with self.assertRaises(TimeoutError):
            return_to_selection(ui, "recibo", "71000999", Mock())
        self.assertNotIn("F9", ui.keys)

    def test_dialogo_desconhecido_nao_recebe_sim(self):
        ui = Simulated316()
        ui.dialog = "Deseja cancelar a venda?"
        with self.assertRaisesRegex(RuntimeError, "inesperado"):
            await_inclusion(ui, 1, Mock())
        self.assertFalse(ui.buttons)

    def test_gravacao_incerta(self):
        with sqlite3.connect(":memory:") as db:
            ui = Simulated316(shortage_at=None)
            ui.receipt = Mock(side_effect=RuntimeError("Recibo ilegível"))
            order, = read_batch([CSV])
            history = History(db)
            with self.assertRaisesRegex(RuntimeError, "ilegível"):
                process_order(ui, order, "36", "36", settings(), history, {"criados": []}, Mock())
            self.assertEqual(history.state(order), ("a conferir", "71000319"))
            self.assertNotIn("F9", ui.keys)

    def test_rotinas(self):
        f = workflow()
        self.assertEqual(classify("PCSIS238.EXE", "238 - Manutenção", f), (True, "238", False))
        self.assertEqual(classify("PCSIS316.EXE", "316 - Digitar Pedido de Venda - T E L E M A R K E T I N G", f),
                         (True, "316", True))
        self.assertEqual(classify("PCMENU.EXE", "Menu", f), (True, "", False))
        self.assertFalse(classify("NOTEPAD.EXE", "316 - Digitar Pedido de Venda", f)[0])

    def test_recibo_positivo(self):
        ui = Mock(flow=workflow())
        ui.is_blocks.return_value = False
        ui.receipt_messages = lambda h: Desktop.receipt_messages(ui, h)
        ui.until.side_effect = lambda probe, label: probe()
        ui.modal_text.return_value = "Pedido de Venda Nº 71000319 gravado com sucesso."
        self.assertEqual(Desktop.receipt(ui, "71000319")[1], "71000319")
        ui.modal_text.return_value = "Pedido 71000319 não gravado."
        with self.assertRaisesRegex(RuntimeError, "falha"):
            Desktop.receipt(ui, "71000319")




class Waiting(unittest.TestCase):
    def test_cadastro_antigo_e_carregamento(self):
        for screen, field, detail in [("selecao","cliente","endereco"), ("itens","produto","descricao")]:
            with self.subTest(screen=screen):
                ui = Simulated316()
                ids = iter(["100","200","200","200","200","200","200"])
                names = iter(["Cadastro anterior","Cadastro anterior","Cadastro anterior","Aguarde",
                              "", "Cadastro 200", "Cadastro 200"])
                ui.read = lambda _, f: next(ids) if f == field else next(names)
                ui.write, ui.key = Mock(), Mock()
                lookup(ui, screen, field, "200", detail)
                self.assertIsNone(next(names, None))
                ui.write.assert_called_once_with(screen, field, "200")
                ui.key.assert_called_once_with(screen, "ENTER")

    def test_cadastro_sem_atualizar(self):
        ui = Simulated316()
        ui.fields.update(cliente="100", endereco="Mesmo endereço")
        ui.key = Mock()
        with self.assertRaises(TimeoutError):
            lookup(ui,"selecao","cliente","200","endereco")
        ui.key.assert_called_once_with("selecao","ENTER")

    def test_selecao_usa_nome_cnpj_e_ignora_oscilacao_do_endereco(self):
        taxes = {}
        load_clients(BASE, tax_ids=taxes)
        self.assertEqual(taxes["90001"], "00000000000100")
        blank = dict(cliente="0", nome="", endereco="", cnpj="")
        customer = dict(cliente="90001", nome="EXEMPLO INDUSTRIA", endereco="", cnpj="")
        for rows in [
            [blank, blank, customer, customer],
            [blank, {**customer, "nome":"", "endereco":"AV. MAXIMINO, 1867"},
                    {**customer, "nome":"", "endereco":"AV MAXIMINO 1867,"}],
            [customer, {**customer, "cliente":"|", "cnpj":"00.000.000/0001-00"},
                       {**customer, "cliente":"|", "cnpj":"00.000.000/0001-00"}],
        ]:
            ui = Simulated316()
            ui.customer_tax_ids = taxes
            ui.customer_snapshot = Mock(side_effect=rows)
            ui.write, ui.key = Mock(), Mock()
            select_customer(ui, "90001")
            self.assertEqual(ui.customer_snapshot.call_count, len(rows))
            ui.key.assert_called_once_with("selecao", "ENTER")

    def test_selecao_bloqueia_cadastro_anterior_e_identidade_divergente(self):
        old = dict(cliente="200", nome="CLIENTE ANTERIOR", endereco="AV. ANTERIOR", cnpj="")
        for current in [
            {**old, "cliente":"90001"},
            {**old, "cliente":"90002", "cnpj":"00.000.000/0001-00", "nome":"EXEMPLO"},
            {**old, "cliente":"90001", "cnpj":"00.000.000/0002-00", "nome":"EXEMPLO"},
            dict(cliente="90001", nome="", endereco="", cnpj=""),
        ]:
            ui = Simulated316()
            ui.customer_tax_ids = {"90001": "00000000000100"}
            ui.customer_snapshot = Mock(side_effect=[old] + [current]*12)
            ui.write, ui.key = Mock(), Mock()
            with self.assertRaisesRegex(TimeoutError,"código lido"):
                select_customer(ui,"90001")
            ui.key.assert_called_once_with("selecao","ENTER")

    def test_selecao_registra_o_motivo_da_espera(self):
        old = dict(cliente="200", nome="CLIENTE ANTERIOR", endereco="AV. ANTERIOR", cnpj="")
        current = {**old, "cliente": "90001", "cnpj": "00.000.000/0002-00", "nome": "EXEMPLO"}
        ui = Simulated316()
        ui.customer_tax_ids = {"90001": "00000000000100"}
        ui.customer_snapshot = Mock(side_effect=[old] + [current]*12)
        ui.write, ui.key, ui.waiting = Mock(), Mock(), Mock()
        with self.assertRaises(TimeoutError):
            select_customer(ui, "90001")
        reasons = [c.args[0] for c in ui.waiting.call_args_list]
        self.assertEqual(len(reasons), 1, reasons)
        self.assertIn("CNPJ lido 00000000000200 diferente da base 00000000000100", reasons[0])

    def test_estoque_e_contador_atrasados(self):
        ui = Simulated316()
        question = "Estoque Insuficiente! Deseja Incluí-lo assim mesmo?"
        ui.modal = Mock(side_effect=[None,None,None,question,question,None,None,None,None])
        ui.read = Mock(side_effect=["0","0","0","0","0","1","1"])
        accepted = Mock()
        await_inclusion(ui, 1, accepted)
        self.assertEqual(ui.buttons, ["Sim"])
        accepted.assert_called_once()
        self.assertEqual(ui.read.call_count, 7)

    def test_recibo_carrega_apos_bloqueios(self):
        ui = Simulated316()
        ui.modal = Mock(side_effect=[None,"pintando","Bloqueios"])
        ui.modal_text = Mock(return_value="")
        self.assertEqual(Desktop.receipt(ui, "71000319", allow_blocks=True), ("Bloqueios", None))
        ui.modal = Mock(side_effect=["Bloqueios",None,"recibo","recibo"])
        ui.modal_text = Mock(side_effect=["","", "Pedido de Venda Nº 71000319 gravado com sucesso."])
        self.assertEqual(Desktop.receipt(ui, "71000319"), ("recibo","71000319"))
        self.assertFalse(ui.buttons)

    def test_confirmacao_parcial(self):
        ui = Simulated316()
        ui.modal = Mock(return_value=1)
        ui.modal_text = Mock(side_effect=["Confirmação","",ui.flow["dialogos"]["gravar"]])
        ui.match_modal = Desktop.match_modal.__get__(ui, Desktop)
        ui.button = Mock()
        Desktop.confirm(ui, ui.flow["dialogos"]["gravar"], "Sim")
        ui.button.assert_called_once_with(1, ["Sim"])

    def test_progresso_explicito_timeout_e_parada(self):
        from threading import Event
        from unittest.mock import patch
        ui = object.__new__(Desktop)
        ui.cfg = {"tempo_carregamento": 3, "estabilidade": 1}
        ui.stop = Event()
        ui.waiting = Mock()
        for mode in ("lento","sem resposta","parar"):
            clock = [0]
            ui.stop.clear()
            def tick():
                clock[0] += 1
                if mode == "parar" and clock[0] == 2:
                    ui.stop.set()
            def probe():
                if mode == "sem resposta":
                    return False
                if clock[0] < 10:
                    raise ActiveLoading()
                return "pronto"
            ui.pause = tick
            with self.subTest(mode=mode), patch("detector.time.monotonic", side_effect=lambda:clock[0]):
                if mode == "lento":
                    self.assertEqual(ui.until(probe, "cadastro", stable=True), "pronto")
                    self.assertEqual(clock[0], 11)
                    ui.waiting.assert_called_with("cadastro")
                else:
                    with self.assertRaises(Stopped if mode == "parar" else TimeoutError):
                        ui.until(probe, "cadastro", stable=True)


if __name__ == "__main__":
    unittest.main()
