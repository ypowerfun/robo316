import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

from cloud_desktop316 import CloudDesktop, Dialog, dialog_kind, painted_receipt
from detector import Desktop, workflow
from input_reader import settings


class Recibo(unittest.TestCase):
    def test_confirmacao_bloqueada_confere_numero_inteiro(self):
        ui = Mock(flow=workflow())
        ui.is_blocks.return_value = False
        ui.until.side_effect = lambda probe, label: probe()
        receipt = "Informação\nPedido gravado com o número: 81000239\nPosição: B - Bloqueado\nOK"
        ui.modal_text.return_value = receipt
        self.assertEqual(dialog_kind(receipt,ui.flow["dialogos"]), "recibo")
        self.assertEqual(Desktop.receipt(ui, "81000239")[1], "81000239")
        with self.assertRaisesRegex(RuntimeError, "divergente"):
            Desktop.receipt(ui, "8100239")
        ui.modal_text.return_value = receipt.replace("Pedido gravado", "Pedido não gravado")
        with self.assertRaisesRegex(RuntimeError, "falha"):
            Desktop.receipt(ui, "81000239")

    def test_ok_vinculado_ao_numero_mesmo_apos_redesenho(self):
        surface = Image.new("RGB",(900,590),"white")
        with Image.open(Path(__file__).with_name("fixtures") / "recibo_bloqueado.png") as image:
            surface.paste(image,(300,125))
        current = painted_receipt(surface, (5,52), 22, settings())
        self.assertEqual(current.kind, "recibo")
        old = Dialog(10,(0,0,250,160),"recibo","Pedido gravado com o número: 81000239")
        ui = object.__new__(CloudDesktop)
        ui.cfg, ui.flow = settings(), workflow()
        ui.modal = Mock(side_effect=[current,current,None])
        ui.until = lambda probe,label: probe()
        ui.click = Mock()
        ui.button(old,["OK","Fechar"])
        (x,y),hwnd = ui.click.call_args.args
        self.assertTrue(417 < x < 491 and 268 < y < 293)
        self.assertEqual(hwnd,22)
        ui.click.assert_called_once()
