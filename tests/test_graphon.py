import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw, ImageFont
from graphon import Form, client_processes, cloud_form, screen_name
from cloud_desktop316 import CloudDesktop, dialog_kind, painted_confirmation
from detector import Desktop, read_ocr_field, workflow
from input_reader import settings


def font(size):
    name = "C:/windows/Fonts/arial.ttf" if os.name == "nt" else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size=size)


class GraphOn(unittest.TestCase):
    def setUp(self):
        self.flow, self.cfg = workflow(), settings()

    def test_client_and_helper(self):
        processes = [{"pid": 2, "ppid": 1, "name": "AppController.exe", "exe": None},
                     {"pid": 3, "ppid": 2, "name": "renderer.exe"}, {"pid": 4, "ppid": 1, "name": "editor.exe"},
                     {"pid": 5, "ppid": 1, "exe": r"C:\Program Files (x86)\GraphOn\AppController\proxy.exe"}]
        self.assertEqual(client_processes(processes), {2, 3, 5})

    def test_published_window(self):
        caption = "316 – Digitar Pedido de Venda - AppController"
        self.assertEqual(screen_name(caption, self.flow), "selecao")
        mock = Mock(side_effect=AssertionError("Não precisa capturar a tela"))
        self.assertEqual(cloud_form(123, 9, caption, (246,53,1010,652), self.flow, self.cfg, image_reader=mock).hwnd, 123)
        self.assertEqual(screen_name("316 - Digitar Pedido de Venda - T E L E M A R K E T I N G", self.flow), "pedido")
        self.assertIsNone(screen_name("TOTVS Cloud - Linha Winthor", self.flow))

    def test_opaque_session_and_menu(self):
        img = Image.new("RGB", (1356,719), "#eeeeee")
        d = ImageDraw.Draw(img)
        d.text((30,232), "316 - Digitar Pedido de Venda", fill="black", font=font(12))
        capture = lambda box: img.crop(box)
        self.assertIsNone(cloud_form(123,9,"TOTVS Cloud - Linha Winthor",(0,0,1356,719),self.flow,self.cfg,image_reader=capture))
        l,t,w,h = 246,52,764,599
        d.rectangle((l,t,l+w-1,t+h-1), fill="white", outline="#00909f")
        d.rectangle((l+1,t+1,l+w-2,t+45), fill="#bcbcbc")
        d.text((l+8,t+4), "316 - Digitar Pedido de Venda", font=font(20), fill="white")
        d.text((l+8,t+28), "Distribuicao e Varejo (Linha WinThor)                         PCSIS316", font=font(13), fill="black")
        form = cloud_form(123,9,"AppController",(0,0,1356,719),self.flow,self.cfg,image_reader=capture)
        self.assertIsNotNone(form)
        self.assertTrue(form.embedded)
        self.assertEqual(form.screen, "selecao")
        self.assertLessEqual(max(abs(a-b) for a,b in zip(form.rect,(l,t,l+w,t+h))),2)

    def test_only_known_stock_question(self):
        rules = self.flow["dialogos"]
        self.assertEqual(dialog_kind("Confirmação Estoque Insuficiente! Deseja Incluí-lo assim mesmo? Sim Não", rules), "estoque")
        self.assertNotEqual(dialog_kind("Confirmação Deseja excluir o item? Sim Não", rules), "estoque")

    def test_aviso_de_frete_gravado_com_sim_em_foco(self):
        path = Path(__file__).with_name("aviso_frete.png")
        with Image.open(path) as sample:
            crop = sample.copy()
        for size in [crop.size, (253,126)]:
            image = crop.resize(size, Image.Resampling.LANCZOS)
            with self.subTest(size=size):
                dialog = painted_confirmation(image, (70,90), 31, {"frete": self.flow["dialogos"]["frete"]}, self.cfg)
                self.assertIsNotNone(dialog)
                x,y = dialog.yes_point
                self.assertTrue(0.22 < (x-70)/size[0] < 0.46 and 0.74 < (y-90)/size[1] < 0.92)
        # A moldura e o botão continuam iguais, mas a pergunta desapareceu.
        ImageDraw.Draw(crop).rectangle((50,30,237,62), fill="white")
        self.assertIsNone(painted_confirmation(crop, (70,90), 31, {"frete": self.flow["dialogos"]["frete"]}, self.cfg))

    def test_gravacao_graphon_com_botao_em_foco(self):
        from cloud_desktop316 import Dialog
        prompt = self.flow["dialogos"]["gravar"]
        box = Image.new("RGB", (264,144), "#efefef")
        draw = ImageDraw.Draw(box)
        draw.text((61,42), prompt+"?", font=font(11), fill="black")
        for x, label in [(54,"Sim"), (135,"Não")]:
            draw.rectangle((x,92,x+74,117), outline="#555555")
            draw.text((x+37,105), label, anchor="mm", font=font(12), fill="black")
        for x in range(58,125,2):
            for y in (96,113):
                draw.point((x,y), fill="black")
        for y in range(96,114,2):
            for x in (58,124):
                draw.point((x,y), fill="black")
        ui = object.__new__(CloudDesktop)
        ui.cfg, ui.flow, ui.hwnd = self.cfg, self.flow, 31
        ui.form = Form(31, 10, "pedido", (0,0,935,697), True, True)
        ui.foreground = lambda: 31
        ui.awaiting_save = True
        ui.dialog_cache = None
        surface = Image.new("RGB",(925,593),"white")
        surface.paste(box,(170,120))
        def ocr(image, cfg, layout):
            # O OCR da página inteira perdeu os botões; os recortes passam pelo OCR real.
            from ocr import recognize
            return "" if layout == 11 else recognize(image, cfg, layout=layout)
        with patch("cloud_desktop316.grab",return_value=surface), patch("cloud_desktop316.recognize",side_effect=ocr):
            current = ui.modal()
            self.assertIsNotNone(current)
            self.assertEqual(current.kind,"gravar")
            self.assertTrue(229 < current.yes_point[0] < 305 and 264 < current.yes_point[1] < 290)
        old = Dialog(31, (0,0,925,593), "gravar", prompt)
        from test_robo import Simulated316
        ui.until = Simulated316().until
        ui.modal = Mock(side_effect=[None, current, None])
        ui.click = Mock()
        ui.button(old, ["Sim"])
        ui.click.assert_called_once_with(current.yes_point,31)
        ui.modal = Mock(return_value=Dialog(31,current.rect,"frete","Alterar entrega",current.yes_point))
        with self.assertRaisesRegex(RuntimeError, "mudou"):
            ui.button(old, ["Sim"])
        self.assertEqual(ui.click.call_count,1)

    def test_confirmacao_sem_nova_janela(self):
        ui = object.__new__(CloudDesktop)
        ui.hwnd = 31
        ui.form = Form(31, 10, "pedido", (100, 100, 1035, 797), True, True)
        ui.foreground = lambda: 31
        ui.flow, ui.cfg, ui.dialog_cache = self.flow, self.cfg, None
        with patch("cloud_desktop316.grab", return_value=Image.new("RGB", (930, 590))), patch(
                "cloud_desktop316.recognize", return_value="Estoque Insuficiente! Deseja Incluí-lo assim mesmo? Sim Não"):
            dialog = ui.modal()
            self.assertEqual(dialog.kind, "estoque")
            self.assertEqual(ui.modal_text(dialog), dialog.message)
            self.assertEqual(ui.mapped_box(31, "itens", "incluir"), (869, 228, 890, 247))

    def test_painel_define_o_alvo_com_duas_selecoes(self):
        from dock import batch_form
        a = Form(11, 5, "selecao", (0,0,764,599), True)
        b = Form(12, 5, "selecao", a.rect, True)
        self.assertEqual(batch_form([b,a], a), a)
        self.assertEqual(batch_form([a,b], b), b)
        with self.assertRaises(RuntimeError):
            batch_form([b], a)
        with self.assertRaises(RuntimeError):
            batch_form([Form(a.hwnd, 6, a.screen, a.rect, True)], a)
        with self.assertRaises(RuntimeError):
            batch_form([a,b])

    def test_proxies_do_mesmo_formulario(self):
        from dock import ordered_forms
        rect = (100,50,864,649)
        outer, child, other = [Form(h, 10, "selecao", rect, True) for h in (18,32,41)]
        gui = Mock()
        gui.GetAncestor.side_effect = lambda h, k: 18 if h == 32 else h
        gui.IsIconic.return_value = False
        gui.IsWindowEnabled.return_value = True
        gui.IsChild.side_effect = lambda a,b: (a,b) == (18,32)
        for windows, hit in [([child,other,outer],32), ([other,outer,child],41)]:
            gui.WindowFromPoint.return_value = hit
            self.assertEqual(set(ordered_forms(windows, gui, hit, self.flow)), {outer,other})

    def test_ocr_codigos_preserva_digitos_e_separadores_internos(self):
        cases = [
            ("cliente", "90001,", "90001"), ("produto", "00104.", "00104"),
            ("filial", "1A,", "1A"), ("filial_nf", "36,", "36"),
            ("cliente", "90002,", "90002"), ("cliente", "20,676", "20,676"),
            ("cliente", "9000O,", "9000O,"), ("cliente", "90001,0", "90001,0"),
            ("cliente", "-90001,", "-90001,"), ("cliente", "", ""),
            ("quantidade", "1,50", "1,50"), ("obs2", "ALFA,", "ALFA,"),
        ]
        for field, raw, expected in cases:
            with self.subTest(field=field, raw=raw):
                self.assertEqual(read_ocr_field(field, raw), expected)

    def test_conferencia_antes_do_enter_no_graphon(self):
        from runner import process_order
        from test_robo import Simulated316
        from test_robo import read_batch, CSV
        order, = read_batch([CSV])
        # Exercita a escrita real e a leitura do campo por OCR com entradas de janela simuladas.
        for readings, valid in [(["90001,"], True), (["9000", "90001,"], True), (["90002,"]*3, False)]:
            with self.subTest(readings=readings):
                ui = object.__new__(CloudDesktop)
                ui.flow, ui.cfg, ui.hwnd = self.flow, self.cfg, 31
                ui.until = Simulated316().until
                ui.follow_window = Desktop.follow_window.__get__(ui)
                ui.wait_input = Mock(return_value=31)
                ui.customer_snapshot = Mock(return_value=dict(cliente="0", nome="", endereco="", cnpj=""))
                ui.customer_tax_ids = {}
                ui.wait_main = Mock()
                ui.modal = Mock(return_value=None)
                ui.main = ui.foreground = Mock(return_value=31)
                ui.box = Mock(return_value=(0,0,66,20))
                ui.click_field = ui.press = ui.pause = Mock()
                ui.type_character = Mock()
                ui.control_at = Mock(return_value=31)
                ui.gui = Mock()
                ui.gui.GetClassName.return_value = "GraphOn"
                ui.grab = Mock(return_value=Image.new("RGB",(66,20)))
                ui.key = Mock(side_effect=StopIteration("Enter enviado"))
                with patch("detector.recognize", side_effect=[*readings, *([readings[-1]]*12)]):
                    with self.assertRaises(StopIteration if valid else RuntimeError):
                        process_order(ui, order, "36", "36", self.cfg, None, {}, Mock())
                self.assertEqual(ui.type_character.call_count, 5)
                if valid:
                    ui.key.assert_called_once_with("selecao","ENTER")
                else:
                    ui.key.assert_not_called()

    def test_valor_nativo_preservado(self):
        ui = Mock()
        ui.box.return_value = (0,0,66,20)
        ui.center = Desktop.center
        ui.gui.GetClassName.return_value = "TEdit"
        ui.native.text.return_value = "90001,"
        self.assertEqual(Desktop.read(ui, "selecao", "cliente"), "90001,")
        ui.grab.assert_not_called()

    def test_transicao_vinculada_e_venda_ja_aberta(self):
        s = Form(11, 5, "selecao", (0,0,764,599), True)
        other = Form(21, 6, "pedido", (0,0,935,697), True)
        sale = Form(31, 7, "pedido", other.rect, True)
        ui = object.__new__(CloudDesktop)
        ui.selection = ui.form = s
        ui.other_selections = set()
        ui.cfg, ui.flow = self.cfg, self.flow
        with patch("dock.survey", return_value=(True, {}, [s, other], set())):
            with ui.follow_window("pedido"):
                self.assertFalse(ui.target_allowed(sale))
                ui.switch_sent = True
                self.assertFalse(ui.target_allowed(other))
                self.assertTrue(ui.target_allowed(sale))
                ui.bind_form(sale)
                self.assertEqual((ui.hwnd, ui.pid), (31,7))
            self.assertFalse(ui.target_allowed(s))
            with ui.follow_window("selecao"):
                self.assertTrue(ui.target_allowed(s))
                ui.bind_form(s)
                self.assertEqual((ui.hwnd, ui.pid), (11,5))

    def test_outro_aplicativo_nao_recebe_atalho(self):
        from detector import Loading
        ui = object.__new__(CloudDesktop)
        ui.expected_screen, ui.pid, ui.hwnd = "pedido", 5, 11
        ui.check = Mock()
        ui.gui, ui.process, ui.native = Mock(), Mock(), Mock()
        ui.gui.GetForegroundWindow.return_value = 99
        ui.gui.IsChild.return_value = False
        ui.process.GetWindowThreadProcessId.return_value = (123,8)
        ui.same_connection = Mock(return_value=False)
        ui.other_selections = set()
        with self.assertRaises(Loading):
            ui.foreground()
        ui.gui.SetForegroundWindow.assert_not_called()
        ui.native.key.assert_not_called()

    def test_painel_retomada_de_foco_apos_enter(self):
        ui = object.__new__(CloudDesktop)
        ui.form = ui.selection = Form(11, 5, "selecao", (0,0,764,599), True)
        ui.pid, ui.hwnd = 5, 11
        ui.expected_screen, ui.switch_sent = "selecao", False
        ui.flow, ui.cfg, ui.next_scan = self.flow, self.cfg, 0
        ui.excluded = ui.other_selections = set()
        ui.gui, ui.process = Mock(), Mock()
        ui.gui.IsIconic.return_value = False
        ui.gui.GetAncestor.return_value = 11
        ui.gui.GetForegroundWindow.return_value = 77
        ui.process.GetWindowThreadProcessId.return_value = (20,os.getpid())
        ui.gui.GetWindowText.return_value = "Pedido automático · 316"
        with patch("dock.survey", return_value=(True, {}, [ui.form], {5})):
            ui.restore_from_panel()
        ui.gui.SetForegroundWindow.assert_called_once_with(11)

    def test_ponto_do_cabecalho_no_proxy_e_no_painel(self):
        from detector import Covered
        ui = object.__new__(CloudDesktop)
        ui.form = Form(12, 7, "pedido", (20,30,955,727), True)
        gui = ui.gui = Mock()
        ui.process = Mock()
        ui.process.GetWindowThreadProcessId.side_effect = lambda h:(1, 7 if h != 88 else 2)
        gui.IsChild.side_effect = lambda a,b: a == 10 and b in (12,13,14)
        gui.GetForegroundWindow.return_value = 10
        gui.GetAncestor.side_effect = lambda h,_: 10 if h in (10,12,13,14) else h
        gui.GetParent.side_effect = lambda h: 10
        gui.GetWindowText.return_value = ""
        gui.GetClassName.return_value = "GraphOnSurface"
        gui.GetWindowRect.side_effect = lambda h: ui.form.rect if h==13 else (100,140,170,200)
        for h in (10,12,13):
            gui.WindowFromPoint.return_value = h
            self.assertEqual(ui.control_at((236,102),12),h)
        for h in (14,88,89):
            gui.WindowFromPoint.return_value = h
            with self.assertRaises(Covered):
                ui.control_at((236,102),12)
        gui.WindowFromPoint.return_value = 10
        with self.assertRaises(Covered):
            ui.control_at((1000,102),12)

    def test_destinatario_no_cabecalho_do_log(self):
        from detector import Loading
        ui = object.__new__(CloudDesktop)
        ui.customer_tax_ids = {"90001":"00000000000100"}
        ui.coverage_note = "cliente coberto"
        for code, tax, ok in [("90001","",True), ("","00.000.000/0001-00",True),
                              ("90002","00.000.000/0001-00",False), ("","",False),
                              ("90001","00.000.000/0002-00",False)]:
            ui.form_snapshot = Mock(return_value={"cliente":code,"cnpj":tax})
            if ok:
                self.assertEqual(ui.header_recipient("90001"),"90001")
            else:
                with self.assertRaises(Loading):
                    ui.header_recipient("90001")
