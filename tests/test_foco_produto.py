import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from detector import Desktop, FieldInterrupted, FocusLost, Stopped, customer_field_ocr, read_ocr_field
from input_reader import settings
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
            return "845613" if "ENTER" in keys else "0"

        ui.read = read
        lookup(ui, "itens", "produto", "845613", "descricao")
        self.assertEqual(keys, ["HOME", "SHIFT+END", "ENTER"])
        self.assertEqual("".join(c.args[0] for c in ui.type_character.call_args_list), "845613")
        self.assertEqual(list(descriptions), [])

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
