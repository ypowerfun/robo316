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
        ui.receipt_messages = lambda h: Desktop.receipt_messages(ui, h)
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

    def test_troca_de_janela_entre_bloqueio_e_recibo(self):
        from test_robo import Simulated316
        ui = object.__new__(CloudDesktop)
        ui.flow = workflow()
        ui.until = Simulated316().until
        box = (0, 0, 299, 144)
        interim = Dialog(10, box, "desconhecido", "Informação")
        final = Dialog(22, box, "recibo", "Pedido gravado com o número: 81000243")
        ui.modal = Mock(side_effect=[interim, final])
        self.assertEqual(ui.receipt("81000243"), (final, "81000243"))
        self.assertEqual(ui.modal.call_count, 2)
        ui.modal = Mock(side_effect=[interim, final])
        with self.assertRaisesRegex(RuntimeError, "divergente"):
            ui.receipt("81000244")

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
        ui.published_receipt = Mock(return_value=None)
        ui.gui, ui.foreground = Mock(), Mock()
        ui.title_is = Mock(return_value=True)
        def until(probe, label, **options):
            self.assertFalse(probe())
            self.assertTrue(probe())
        ui.until = until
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

    def test_ok_manual_retorna_com_f9_no_mesmo_pedido(self):
        from runner import return_to_selection
        for screen, number, f9 in (("cabecalho","81000242",True),("selecao","",False),
                                   ("cabecalho","81000999",False)):
            with self.subTest(screen=screen,number=number):
                ui = object.__new__(CloudDesktop)
                ui.cfg, ui.flow = settings(), workflow()
                ui.gui, ui.foreground, ui.wait_main, ui.key, ui.click = (Mock() for _ in range(5))
                ui.hwnd = 30
                ui.title_is = lambda h, s: s == screen
                ui.read = Mock(return_value=number)
                ui.published_receipt = Mock(return_value=None)
                ui.modal = Mock(return_value=None)
                def until(probe, label, **options):
                    result = probe()
                    if not result:
                        raise TimeoutError(label)
                    return result
                ui.until = until
                receipt = Dialog(33,(0,0,299,144),"recibo","Pedido gravado com o número: 81000242")
                if screen == "cabecalho" and not f9:
                    with self.assertRaises(TimeoutError):
                        return_to_selection(ui,receipt,"81000242",Mock())
                else:
                    return_to_selection(ui,receipt,"81000242",Mock())
                ui.click.assert_not_called()
                self.assertEqual(ui.key.call_count,int(f9))
                if f9:
                    ui.key.assert_called_with("cabecalho","F9")

    def test_botao_unico_com_foco_e_sublinhado(self):
        from PIL import ImageDraw
        from cloud_desktop316 import receipt_footer
        with Image.open(Path(__file__).with_name("fixtures") / "recibo_bloqueado.png") as image:
            frame = image.copy()
        draw = ImageDraw.Draw(frame)
        for x in range(116,182,2):
            for y in (95,112):
                draw.point((x,y),fill="black")
        draw.line((147,110,153,110),fill="black")
        cfg = settings()
        self.assertEqual(receipt_footer(frame,"81000239",cfg),(149,104))
        self.assertIsNone(receipt_footer(frame,"81000249",cfg))
        draw.rectangle((15,91,89,116),outline="#555555")
        self.assertIsNone(receipt_footer(frame,"81000239",cfg))

    def test_janela_destruida_durante_leitura_apos_ok_manual(self):
        from detector import Loading
        ui = object.__new__(CloudDesktop)
        ui.flow = workflow()
        error = OSError("janela destruída")
        error.winerror = 1400
        ui.published_receipt = Mock(side_effect=[error,None])
        ui.modal = Mock(return_value=None)
        ui.gui, ui.foreground = Mock(), Mock()
        ui.title_is = Mock(return_value=True)
        def until(probe, label, **options):
            with self.assertRaises(Loading):
                probe()
            return probe()
        ui.until = until
        ui.click = Mock()
        ui.button(Dialog(22,(0,0,299,144),"recibo","Pedido gravado com o número: 81000242"),["OK"])
        ui.click.assert_not_called()
        self.assertFalse(ui.reading_receipt)
