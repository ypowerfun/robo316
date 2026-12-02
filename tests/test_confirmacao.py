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

    def test_outros_rotulos_nao_sao_confundidos(self):
        dialog = Image.open(FIXTURES/"confirmacao_gravar.png").convert("RGB")
        for labels in (["OK", "Fechar"], ["Continuar"]):
            with self.subTest(labels=labels):
                self.assertEqual(painted_buttons(dialog, labels, settings()), [])
