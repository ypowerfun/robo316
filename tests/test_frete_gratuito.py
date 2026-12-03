"""Pergunta "Deseja alterar o frete para gratuito?" após o F2: o robô responde Não."""
import shutil
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

from cloud_desktop316 import CloudDesktop, Dialog, dialog_kind, painted_confirmation
from detector import Desktop, workflow
from input_reader import ROOT, settings

FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()


class FreteGratuito(unittest.TestCase):
    def test_classificada_mesmo_com_palavras_fundidas(self):
        rules = workflow()["dialogos"]
        text = "Confirmação\nNão foi informado valor de frete do pedido!\nDeseja alterar ofrete para gratuito?\nSim Não"
        self.assertEqual(dialog_kind(text, rules), "frete_gratuito")

    @unittest.skipUnless(OCR, "OCR indisponível")
    def test_nao_localizado_pela_pergunta_em_duas_linhas(self):
        rules = workflow()["dialogos"]
        choices = {k: rules[k] for k in ("frete", "gravar", "frete_gratuito")}
        with Image.open(FIXTURES/"frete_gratuito.png") as image:
            dialog = painted_confirmation(image, (100, 200), 9, choices, settings())
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.kind, "frete_gratuito")
        x, y = dialog.no_point  # Botão Não: (158..233, 97..117) no recorte.
        self.assertTrue(258 < x < 333 and 297 < y < 317, dialog)
        x, y = dialog.yes_point
        self.assertTrue(177 < x < 252, dialog)

    def test_recibo_responde_nao_e_continua_ate_o_numero(self):
        from test_robo import Simulated316
        ui = object.__new__(CloudDesktop)
        ui.flow = workflow()
        ui.until = Simulated316().until
        ui.waiting = Mock()
        box = (0, 0, 299, 144)
        question = Dialog(10, box, "frete_gratuito", "frete para gratuito", (30, 100), no_point=(90, 100))
        final = Dialog(22, box, "recibo", "Pedido gravado com o número: 81000250")
        ui.modal = Mock(side_effect=[question, final])
        ui.button = Mock()
        self.assertEqual(ui.receipt("81000250"), (final, "81000250"))
        ui.button.assert_called_once_with(question, ["Não"])

    def test_botao_nao_usa_o_ponto_da_pergunta(self):
        ui = object.__new__(CloudDesktop)
        ui.flow = workflow()
        ui.hwnd = 5
        question = Dialog(10, (0, 0, 299, 144), "frete_gratuito", "frete para gratuito", (30, 100), no_point=(90, 100))
        ui.modal = Mock(side_effect=[question, None])
        ui.until = lambda probe, label, **kw: probe()
        ui.click = Mock()
        CloudDesktop.button(ui, question, ["Não"])
        ui.click.assert_called_once_with((90, 100), 10)


if __name__ == "__main__":
    unittest.main()
