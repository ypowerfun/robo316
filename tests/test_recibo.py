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

    def test_ok_em_superficie_graphon_sobre_a_venda(self):
        from unittest.mock import patch
        from detector import Covered, Loading
        ui = object.__new__(CloudDesktop)
        ui.cfg, ui.flow = settings(), workflow()
        ui.gui, ui.native, ui.check = Mock(), Mock(), Mock()
        ui.foreground = Mock(return_value=20)
        ui.gui.GetClassName.return_value = "DisplayClientWindowClass"
        ui.matches_process = Mock(return_value=True)
        ui.gui.WindowFromPoint.return_value = 30
        ui.gui.IsWindowEnabled.return_value = True
        ui.gui.IsWindowVisible.return_value = True
        bounds = (533,287,832,431)
        ui.gui.GetWindowRect.return_value = bounds
        # Mesma disposição do log: o OK está em outro HWND, com a venda ativa.
        desktop = Image.new("RGB",(1000,700),"white")
        with Image.open(Path(__file__).with_name("fixtures") / "recibo_bloqueado.png") as image:
            desktop.paste(image,bounds[:2])
        def settled(pos, verify, pause):
            verify()
        ui.native.click_settled.side_effect = settled
        with patch("cloud_desktop316.grab", side_effect=desktop.crop):
            ui.click_receipt_proxy((682,391),20,{"81000239"})
            ui.native.click_settled.assert_called_once()
            self.assertEqual(ui.native.click_settled.call_args.args[0], (682,391))
            with self.assertRaisesRegex(Covered, "mesmo pedido"):
                ui.click_receipt_proxy((682,391),20,{"81000000"})
            ui.matches_process.return_value = False
            with self.assertRaisesRegex(Covered, "Outra janela"):
                ui.click_receipt_proxy((682,391),20,{"81000239"})
            ui.matches_process.return_value = True
            ui.gui.GetClassName.return_value = "OtherApp"
            with self.assertRaisesRegex(Covered, "Outra janela"):
                ui.click_receipt_proxy((682,391),20,{"81000239"})
            ui.gui.GetClassName.return_value = "DisplayClientWindowClass"
            ui.gui.IsChild.return_value = False
            ui.gui.WindowFromPoint.side_effect = [30, 99]
            with self.assertRaisesRegex(Loading, "mesmo recibo"):
                ui.click_receipt_proxy((682,391),20,{"81000239"})
            self.assertEqual(ui.native.click_settled.call_count,1)
