import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from detector import Desktop, ModalOpen, branch_code_ocr
from input_reader import settings
from test_graphon import font
from test_robo import Simulated316


class FilialDoCabecalho(unittest.TestCase):
    def test_le_codigo_no_campo_estreito_sem_trocar_digitos(self):
        for value in ("12", "21", "36", "2S"):
            with self.subTest(value=value):
                image = Image.new("RGB", (22, 19), "white")
                draw = ImageDraw.Draw(image)
                draw.line((0, 0, 21, 0), fill="gray")
                draw.line((0, 0, 0, 18), fill="gray")
                draw.text((2, 1), value, font=font(11), fill="black")
                self.assertEqual(branch_code_ocr(image, settings()), value)

    def test_confere_cada_filial_depois_do_tab(self):
        ui = Simulated316()
        ui.fill = Desktop.fill.__get__(ui)
        ui.wait_input = Mock(return_value=ui.hwnd)
        ui.foreground = Mock(return_value=ui.hwnd)
        ui.type_character = Mock()
        ui.press = Mock()
        for field in ("filial", "filial_nf"):
            def read(screen, target):
                self.assertEqual(target, field)
                self.assertEqual(ui.press.call_args.args, (ui.hwnd, "TAB"))
                return "12"
            ui.read = Mock(side_effect=read)
            Desktop.write(ui, "cabecalho", field, "12", commit_tab=True)
            self.assertEqual(ui.read.call_count, 2)
        self.assertEqual([call.args[0] for call in ui.type_character.call_args_list], ["1","2","1","2"])

    def test_filial_rejeitada_ou_aviso_na_316_interrompe_sem_redigitar(self):
        for after_tab in ("2S", ModalOpen("Aviso da 316")):
            with self.subTest(after_tab=after_tab):
                ui = Simulated316()
                ui.fill = Desktop.fill.__get__(ui)
                ui.wait_input = ui.foreground = Mock(return_value=ui.hwnd)
                ui.press, ui.type_character, ui.waiting = Mock(), Mock(), Mock()
                ui.read = Mock(return_value=after_tab) if isinstance(after_tab, str) else Mock(side_effect=after_tab)
                with self.assertRaisesRegex(RuntimeError, "filial_nf.*12"):
                    Desktop.write(ui, "cabecalho", "filial_nf", "12", commit_tab=True)
                self.assertEqual(ui.type_character.call_count, 2)
                self.assertEqual([c.args[1] for c in ui.press.call_args_list], ["HOME","SHIFT+END","TAB"])
