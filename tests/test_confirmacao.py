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


@unittest.skipUnless(OCR, "OCR indisponível")
class EstoqueCompacto(unittest.TestCase):
    def test_popup_compacto_e_caixa_desenhada_na_venda(self):
        from cloud_desktop316 import painted_stock, stock_confirmation
        from detector import workflow
        rules = workflow()["dialogos"]["estoque"]
        with Image.open(FIXTURES/"estoque_compacto.png") as box:
            self.assertTrue(stock_confirmation(box, rules, settings()))
            screen = Image.new("RGB", (600, 400), "white")
            screen.paste(box, (219, 101))
            found = painted_stock(screen, (10, 20), 99, rules, settings())
            self.assertEqual(found.kind, "estoque")
            self.assertTrue(272 < found.yes_point[0] < 347 and 256 < found.yes_point[1] < 281)
            for area in ((57, 37, 242, 58), (57, 98, 243, 120), (61, 137, 100, 156)):
                altered = box.copy()
                altered.paste("white", area)
                self.assertFalse(stock_confirmation(altered, rules, settings()))

    def test_sim_do_video_da_316_antes_e_depois_de_mover_o_mouse(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from cloud_desktop316 import CloudDesktop, painted_stock, stock_confirmation
        from detector import workflow
        rules = workflow()["dialogos"]["estoque"]
        frames = []
        for filename in ("estoque_foco.png", "estoque_cursor.png"):
            with Image.open(FIXTURES/filename) as popup:
                self.assertTrue(stock_confirmation(popup, rules, settings()), filename)
                screen = Image.new("RGB", (510, 290), "white")
                screen.paste(popup, (164, 43))
                frames.append(painted_stock(screen, (0, 0), 316, rules, settings()))
        for frame in frames:
            self.assertIsNotNone(frame)
            x, y = frame.yes_point
            self.assertTrue(208 < x < 283 and 178 < y < 204)
        ui = object.__new__(CloudDesktop)
        ui.hwnd = 316
        ui.modal = Mock(side_effect=[frames[0], frames[0], frames[1]])
        ui.check, ui.control_at, ui.waiting = Mock(), Mock(), Mock()
        ui.until = lambda action, label: self.assertTrue(action(), label)
        click = Mock(side_effect=lambda point, verify, pause: verify())
        ui.native = SimpleNamespace(click_settled=click)
        ui.button(frames[0], ["Sim"])
        self.assertEqual(click.call_count, 1)
        self.assertEqual(click.call_args.args[0], frames[0].yes_point)


@unittest.skipUnless(OCR, "OCR indisponível")
class ConfirmacaoGravarComFoco(unittest.TestCase):
    def test_sim_com_pontilhado_de_foco(self):
        # Execução de 02/12 13:39: o Sim recebeu o contorno pontilhado depois
        # da primeira leitura e a busca pelo botão ficou sem resultado.
        from cloud_desktop316 import painted_confirmation
        from detector import workflow
        rules = workflow()["dialogos"]
        with Image.open(FIXTURES/"confirmacao_gravar_foco.png") as image:
            found = painted_confirmation(image.convert("RGB"), (443, 277), 9, {"gravar": rules["gravar"]}, settings())
        self.assertIsNotNone(found)
        self.assertEqual(found.kind, "gravar")
        x, y = found.yes_point
        self.assertTrue(497 < x < 572 and 369 < y < 395, found.yes_point)


class ReleituraDaMensagem(unittest.TestCase):
    """Antes do clique a mensagem é relida; o redesenho não pode encerrar o lote."""
    def desktop(self, *readings):
        from cloud_desktop316 import CloudDesktop
        ui = object.__new__(CloudDesktop)
        sequence = iter(readings)
        ui.modal = lambda: next(sequence)
        return ui

    def test_releitura_inconclusiva_repete_sem_clicar(self):
        from cloud_desktop316 import Dialog
        from detector import Loading
        asked = Dialog(9, (1, 2, 3, 4), "gravar", "Deseja realmente gravar o pedido?", (2, 3))
        for current in (Dialog(9, (1, 2, 3, 4), "desconhecido", "Confirmagao"), None):
            with self.subTest(current=current):
                with self.assertRaises(Loading):
                    self.desktop(current).modal_text(asked)
        self.assertEqual(self.desktop(asked).modal_text(asked), asked.message)

    def test_outra_janela_ou_outra_mensagem_encerra(self):
        from cloud_desktop316 import Dialog
        from detector import Loading
        asked = Dialog(9, (1, 2, 3, 4), "gravar", "Deseja realmente gravar o pedido?")
        for current in (Dialog(10, (1, 2, 3, 4), "desconhecido", "?"),
                        Dialog(9, (1, 2, 3, 4), "frete", "Deseja alterar o tipo de entrega")):
            with self.subTest(current=current):
                with self.assertRaises(RuntimeError) as caught:
                    self.desktop(current).modal_text(asked)
                self.assertNotIsInstance(caught.exception, Loading)
                self.assertIn("mudou", str(caught.exception))
