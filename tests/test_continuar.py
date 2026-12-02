"""Rodapé contíguo e transições da janela de bloqueio publicada pelo GraphOn."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from cloud_desktop316 import CloudDesktop, Dialog, dialog_kind, painted_continue
from detector import workflow
from input_reader import settings


class Continuar(unittest.TestCase):
    def setUp(self):
        self.ui = object.__new__(CloudDesktop)
        self.ui.hwnd = 10
        self.ui.flow, self.ui.cfg = workflow(), settings()
        self.ui.check = Mock()
        self.ui.pause = Mock()
        self.ui.waiting = Mock()
        self.ui.click = Mock()
        self.old = Dialog(10, (0, 0, 935, 697), "bloqueios", "Bloqueios do Pedido de venda")
        self.desktop = Image.new("RGB", (1000, 720), "white")
        # Rodapé sintético com os dois botões encostados como na janela publicada.
        with Image.open(Path(__file__).with_name("fixtures") / "rodape_bloqueios.png") as footer:
            self.desktop.paste(footer, (645, 524))

    def test_continuar_apos_redesenho(self):
        current = Dialog(33, (120,130,816,564), "bloqueios", "Pedido : 81000222")
        self.ui.modal = Mock(side_effect=[None, current])
        self.ui.native = Mock()
        self.ui.native.descendants.return_value = []
        with patch("cloud_desktop316.grab", side_effect=self.desktop.crop):
            self.assertTrue(self.ui.continue_blocks(self.old, "81000222"))
        (x,y), hwnd = self.ui.click.call_args.args
        self.assertEqual(hwnd,33)
        self.assertTrue(659 < x < 733 and 532 < y < 556)
        self.ui.click.assert_called_once()

    def test_rodape_incorporado_e_rotulo_ausente(self):
        point = painted_continue(self.desktop, self.ui.cfg)
        self.assertTrue(659 < point[0] < 733 and 532 < point[1] < 556)
        self.desktop.paste("white", (666,534,725,550))
        self.assertIsNone(painted_continue(self.desktop, self.ui.cfg))

    def test_alvo_move_durante_ocr(self):
        self.ui.modal = Mock(side_effect=[self.old, Dialog(11,self.old.rect,"recibo","Pedido 81000222 gravado")])
        def grab(rect):
            if rect == self.old.rect:
                return self.desktop.crop(rect)
            return Image.new("RGB", (rect[2]-rect[0], rect[3]-rect[1]), "black")
        with patch("cloud_desktop316.grab", side_effect=grab):
            self.assertFalse(self.ui.continue_blocks(self.old, "81000222"))
        self.ui.click.assert_not_called()

    def test_nao_clica_em_outro_pedido(self):
        self.ui.modal = Mock(return_value=Dialog(33,self.old.rect,"bloqueios","Pedido : 81000223"))
        with self.assertRaisesRegex(RuntimeError, "diverge"):
            self.ui.continue_blocks(self.old, "81000222")
        self.ui.click.assert_not_called()

    def test_recibo_ja_visivel(self):
        self.ui.modal = Mock(return_value=Dialog(44,self.old.rect,"recibo","Pedido 81000222 gravado"))
        self.assertFalse(self.ui.continue_blocks(self.old, "81000222"))
        self.ui.click.assert_not_called()

    def test_titulo_ilegivel(self):
        rules = self.ui.flow["dialogos"]
        self.assertEqual(dialog_kind("Bloqueados Liberados Pedido: 81000222 Bloqueio Comercial",rules),"bloqueios")
        self.assertFalse(dialog_kind("Bloqueio Comercial pedido: 81000222",rules))
