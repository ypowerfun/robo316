"""Botões da confirmação de gravação desenhados na sessão (recorte da 316 real)."""
import shutil
import unittest
from pathlib import Path

from PIL import Image

from detector import painted_buttons
from input_reader import ROOT, settings

FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()


@unittest.skipUnless(OCR, "OCR indisponível")
class ConfirmacaoGravar(unittest.TestCase):
    def test_sim_em_foco_localizado_pela_moldura(self):
        # O OCR da caixa inteira lia a pergunta e nenhum botão; o robô
        # esperava "botão Sim" até perder o foco, sem gravar o pedido.
        dialog = Image.open(FIXTURES/"confirmacao_gravar.png").convert("RGB")
        points = painted_buttons(dialog, ["Sim"], settings(), origin=(471, 285))
        self.assertEqual(len(points), 1)
        x, y = points[0]
        self.assertTrue(525 < x < 599 and 377 < y < 402, points)

    def test_graphon_confere_pergunta_e_botao_no_recorte_real(self):
        from cloud_desktop316 import painted_confirmation
        from detector import workflow
        with Image.open(FIXTURES/"confirmacao_gravar.png") as image:
            rules = workflow()["dialogos"]
            dialog = painted_confirmation(image, (471,285), 77, {"gravar": rules["gravar"]}, settings())
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.kind, "gravar")
        x, y = dialog.yes_point
        self.assertTrue(525 < x < 599 and 377 < y < 402)

    def test_outros_rotulos_nao_sao_confundidos(self):
        dialog = Image.open(FIXTURES/"confirmacao_gravar.png").convert("RGB")
        for labels in (["OK", "Fechar"], ["Continuar"]):
            with self.subTest(labels=labels):
                self.assertEqual(painted_buttons(dialog, labels, settings()), [])


@unittest.skipUnless(OCR, "OCR indisponível")
class BotaoNoFluxo(unittest.TestCase):
    """Desktop.button com a confirmação real: sem controles nativos, apenas a imagem."""
    def test_clica_no_sim_da_imagem(self):
        from threading import Event
        from unittest.mock import Mock
        from detector import Desktop, workflow
        dialog = Image.open(FIXTURES/"confirmacao_gravar.png").convert("RGB")
        box = (471, 285, 471+dialog.width, 285+dialog.height)
        ui = object.__new__(Desktop)
        ui.cfg, ui.flow, ui.stop = {**settings(), "tempo_carregamento": 5}, workflow(), Event()
        ui.waiting = lambda label: None
        ui.gui = Mock()
        ui.gui.GetWindowRect.return_value = box
        ui.gui.GetForegroundWindow.side_effect = [77, 0]  # o diálogo fecha após o clique
        ui.native = Mock()
        ui.native.descendants.return_value = []
        ui.foreground = lambda: 77
        ui.grab = lambda rect: dialog
        clicks = []
        ui.click = lambda pos, h: clicks.append((pos, h))
        ui.button(77, ["Sim"])
        (x, y), h = clicks[0]
        self.assertEqual(h, 77)
        self.assertTrue(525 < x < 599 and 377 < y < 402, clicks)
