from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from cloud_desktop316 import CloudDesktop
from graphon import Form
from detector import Desktop, ModalOpen, FieldInterrupted, FocusLost, Stopped, customer_field_ocr, product_edit_image, read_ocr_field
from input_reader import quantity_matches, settings
from test_graphon import font
from runner import lookup
from test_robo import Simulated316


class ConsultaDeProduto(unittest.TestCase):
    def test_envia_enter_antes_de_exigir_leitura_do_produto(self):
        ui = Simulated316()
        ui.fill = Desktop.fill.__get__(ui)
        ui.wait_input = ui.foreground = Mock(return_value=ui.hwnd)
        ui.type_character = Mock()
        keys = []
        ui.press = lambda hwnd, key: keys.append(key)
        # O código só está legível após Enter. A descrição antiga fica durante a consulta.
        descriptions = iter(["Anterior", "Anterior", "", "Travesseiro", "Travesseiro"])
        def read(screen, field):
            if field == "descricao":
                return next(descriptions)
            if field == "produto":
                return "845613" if "ENTER" in keys else "0"
            return ""

        ui.read = read
        lookup(ui, "itens", "produto", "845613", "descricao")
        self.assertEqual(keys, ["HOME", "SHIFT+END", "ENTER"])
        self.assertEqual("".join(c.args[0] for c in ui.type_character.call_args_list), "845613")
        self.assertEqual(list(descriptions), [])

    def test_descricao_com_espacamento_variavel_apos_enter(self):
        ui = Simulated316()
        descriptions = iter(["", "TRAVESSEIRO 50X70 CM", "TRAVESSEIRO 50 X 70 CM"])
        ui.read = lambda screen, field: (next(descriptions) if field == "descricao"
                                         else ui.fields.get("produto", "0"))
        lookup(ui, "itens", "produto", "845613", "descricao")
        self.assertEqual(ui.keys, ["ENTER"])
        self.assertEqual(list(descriptions), [])

    def test_qtde_ou_valor_carregado_com_descricao_ilegivel(self):
        for previous_qty, signal in (("0,000000", "Qtde preenchida pela 316"),
                                     ("1,000000", "Valor carregado pela 316")):
            with self.subTest(signal=signal):
                before = dict(produto="0", descricao="", quantidade=previous_qty, valor="0,00")
                pending = dict(before, produto="845613")
                ready = dict(pending, quantidade="1,000000", valor="39,06", descricao=None)
                ui = Simulated316()
                ui.product_snapshot = Mock(side_effect=[
                    before, pending, dict(ready, descricao="Aguarde"), ready, ready])
                log = Mock()
                lookup(ui, "itens", "produto", "845613", "descricao", log=log)
                self.assertEqual(ui.product_snapshot.call_count, 5)
                self.assertEqual(ui.keys, ["ENTER"])
                log.assert_called_with("item disponível para preencher Qtde", produto="845613",
                                       confirmado_por=signal)

    def test_codigo_divergente_ou_campos_anteriores_nao_liberam_qtde(self):
        initial = dict(produto="845612", descricao="ANTERIOR", quantidade="1", valor="39,06")
        for current in (dict(initial, produto="845613"), dict(initial, produto="845611", quantidade="0"),
                        dict(initial, produto="845613", descricao="", quantidade="0", valor="0")):
            ui = Simulated316()
            ui.product_snapshot = Mock(side_effect=[initial] + [current]*12)
            with self.assertRaisesRegex(TimeoutError, "845613"):
                lookup(ui, "itens", "produto", "845613", "descricao")
            self.assertEqual(ui.keys, ["ENTER"])
            self.assertNotIn("quantidade", ui.fields)

    def test_aviso_durante_consulta_nao_libera_quantidade(self):
        ui = Simulated316()
        ui.product_snapshot = Mock(side_effect=[dict(produto="0", descricao="", quantidade="0", valor="0"),
                                                ModalOpen("Produto indisponível")])
        with self.assertRaisesRegex(ModalOpen, "indisponível"):
            lookup(ui, "itens", "produto", "845613", "descricao")
        self.assertFalse(ui.buttons or ui.clicks)

    def test_codigo_alinhado_a_direita_nao_perde_ultimo_digito(self):
        image = Image.new("L", (78, 20), 255)
        draw = ImageDraw.Draw(image)
        draw.text((75, 10), "845613", anchor="rm", font=font(12), fill=0)
        draw.line((76, 0, 76, 19), fill=160)
        crop = product_edit_image(image, 72)
        self.assertEqual(crop.width, 76)
        self.assertEqual(customer_field_ocr(crop, "produto", settings()), "845613")

    def test_quantidade_desenhada_com_borda(self):
        ui = object.__new__(Desktop)
        ui.gui, ui.hwnd, ui.cfg = Mock(), 316, settings()
        ui.gui.GetClassName.return_value = "DisplayClientWindowClass"
        with Image.open(Path(__file__).with_name("fixtures") / "qtde_graphon.png") as image:
            ui.box = Mock(return_value=(0, 0, *image.size))
            ui.control_at = Mock(return_value=316)
            ui.grab = Mock(return_value=image)
            amount = ui.read("itens", "quantidade")
        self.assertTrue(quantity_matches(amount, 1), amount)
        self.assertFalse(quantity_matches(amount, 200))

    def test_codigo_de_outro_produto_impede_continuacao(self):
        ui = Simulated316()
        ui.read = lambda screen, field: "845614" if field == "produto" else "Travesseiro"
        with self.assertRaisesRegex(TimeoutError, "845614"):
            lookup(ui, "itens", "produto", "845613", "descricao")
        self.assertEqual(ui.keys, ["ENTER"])
        self.assertNotIn("incluir", ui.clicks)

    def test_moldura_nao_muda_digitos(self):
        self.assertEqual(read_ocr_field("produto", "845603]"), "845603")
        for value in ("8456033", "845]603", "84560B]"):
            self.assertEqual(read_ocr_field("produto", value), value)

    def test_codigo_com_cursor_piscando_preserva_um_final(self):
        for cursor in (False, True):
            image = Image.new("L", (76, 20), 255)
            draw = ImageDraw.Draw(image)
            draw.text((5, 2), "845601", font=font(12), fill=0)
            if cursor:
                draw.line((54, 1, 54, 18), fill=0)
            self.assertEqual(customer_field_ocr(image, "produto", settings()), "845601")

    def test_recomeca_somente_campo_interrompido(self):
        ui = Simulated316()
        ui.wait_input = Mock(return_value=ui.hwnd)
        ui.foreground = Mock(side_effect=[ui.hwnd, FieldInterrupted(), ui.hwnd, ui.hwnd, ui.hwnd])
        ui.press, ui.type_character, ui.waiting = Mock(), Mock(), Mock()
        Desktop.fill(ui, "itens", "quantidade", "200")
        self.assertEqual(ui.clicks, ["quantidade", "quantidade"])
        self.assertEqual([c.args[1] for c in ui.press.call_args_list], ["HOME", "SHIFT+END"] * 2)
        self.assertEqual([c.args[0] for c in ui.type_character.call_args_list], list("2200"))
        self.assertFalse(ui.editing_field)


class RetornoDoFoco(unittest.TestCase):
    def test_so_retoma_na_mesma_janela_numero_e_aba(self):
        ui = object.__new__(Desktop)
        ui.hwnd, ui.order_number, ui.order_tab = 316, "71000412", "itens"
        ui.recovering_focus = ui.editing_field = False
        ui.focus_wait_seconds = 0
        ui.gui, ui.waiting = Mock(), Mock()
        ui.until = Simulated316().until
        ui.active_window = Mock(side_effect=[FocusLost(), FocusLost(), 329, 316, 316, 316, 316])
        ui.read = Mock(side_effect=["9999999", "71000412", "71000412", "71000412"])
        ui.tab_ready = Mock(side_effect=[False, True, True])
        ui.modal = Mock(return_value=None)
        self.assertEqual(ui.foreground(), 316)
        self.assertEqual(ui.active_window.call_count, 7)
        ui.gui.SetForegroundWindow.assert_not_called()

    def test_painel_reativa_o_pedido_vinculado_sem_escolher_outra_316(self):
        ui = object.__new__(CloudDesktop)
        ui.form = Form(317, 42, "pedido", (0, 0, 935, 697), True)
        ui.expected_screen, ui.next_scan = None, 0
        ui.gui, ui.process = Mock(), Mock()
        ui.process.GetWindowThreadProcessId.return_value = (8, 42)
        ui.gui.GetAncestor.return_value = 316
        ui.gui.IsIconic.return_value = False
        ui.gui.GetForegroundWindow.return_value = 999
        ui.panel_in_front = lambda hwnd: hwnd == 999
        with patch("dock.survey", side_effect=AssertionError("sondagem fora da transição")):
            ui.restore_from_panel()
            ui.gui.SetForegroundWindow.assert_called_once_with(316)
            ui.next_scan = 0
            ui.gui.GetForegroundWindow.return_value = 1000
            ui.restore_from_panel()
            ui.gui.SetForegroundWindow.assert_called_once()

    def test_parar_durante_a_espera(self):
        ui = object.__new__(Desktop)
        ui.hwnd, ui.order_number = 316, "71000412"
        ui.recovering_focus = False
        ui.focus_wait_seconds = 0
        ui.active_window = Mock(side_effect=FocusLost())
        ui.waiting, ui.until = Mock(), Mock(side_effect=Stopped("Parada solicitada"))
        with self.assertRaises(Stopped):
            ui.foreground()
        self.assertFalse(ui.recovering_focus)
