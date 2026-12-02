from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw

from detector import Loading, painted_radio
from runner import select_freight
from test_robo import Simulated316
from windows import sessao316


class FreightTests(TestCase):
    def test_radio_desenhado_deslocado(self):
        for offset in (-4, 0, 4):
            for marked in (False, True):
                image = Image.new("L", (27, 29), 238)
                x, y = 15 + offset, 12
                draw = ImageDraw.Draw(image)
                rect = (x-5, y-5, x+5, y+5)
                draw.ellipse(rect, fill=255, outline=170)
                draw.arc(rect, 135, 315, fill=78, width=2)
                if marked:
                    draw.ellipse((x-2,y-2,x+2,y+2), fill=15)
                state, cx, cy = painted_radio(image, 15, 14)
                self.assertEqual(state, marked)
                self.assertLessEqual(abs(cx-x) + abs(cy-y), 2)
        with self.assertRaises(Loading):
            painted_radio(Image.new("L", (27, 29), 225), 15, 14)

    def test_transportadora_dispara_confirmacao_antes_da_leitura_da_marca(self):
        ui = Simulated316()
        ui.click_third = Mock(return_value=True)
        ui.third_selected = Mock(side_effect=lambda: ui.third or self.fail("Leitura anterior ao Sim"))
        phrase = ui.flow["dialogos"]["frete"]
        def carrier(screen, field):
            self.assertEqual((screen, field), ("cabecalho", "transportadora"))
            self.assertIsNone(ui.dialog)
            ui.dialog = phrase
        ui.click_field = Mock(side_effect=carrier)
        select_freight(ui, phrase, Mock())
        ui.click_third.assert_called_once_with(by_label=False)
        ui.click_field.assert_called_once()
        self.assertEqual(ui.buttons, ["Sim"])

    def test_mensagem_diferente_na_transportadora_nao_recebe_sim(self):
        ui = Simulated316()
        ui.click_third = Mock(return_value=True)
        ui.click_field = Mock(side_effect=lambda *_: setattr(ui, "dialog", "Mensagem diferente"))
        with self.assertRaisesRegex(RuntimeError, "inesperado"):
            select_freight(ui, ui.flow["dialogos"]["frete"], Mock())
        self.assertEqual(ui.buttons, [])

    def test_repete_pelo_rotulo_apos_circulo_ignorado(self):
        ui = Simulated316()
        phrase = ui.flow["dialogos"]["frete"]
        events = []
        def click_third(*, by_label):
            events.append("rótulo" if by_label else "círculo")
            return True
        def carrier(screen, field):
            events.append(field)
            if "rótulo" in events:
                ui.dialog = phrase
        ui.click_third, ui.click_field = click_third, carrier
        select_freight(ui, phrase, Mock())
        self.assertEqual(events, ["círculo", "transportadora", "rótulo", "transportadora"])
        self.assertEqual(ui.buttons, ["Sim"])

    def test_frete_desmarcado_encerra_sem_confirmar(self):
        ui = Simulated316()
        ui.click_third = Mock(return_value=True)
        with self.assertRaisesRegex(RuntimeError, "permaneceu desmarcado"):
            select_freight(ui, ui.flow["dialogos"]["frete"], Mock())
        self.assertEqual(ui.click_third.call_count, 2)
        self.assertEqual(ui.clicks, ["transportadora"]*2)
        self.assertEqual(ui.buttons, [])

    def test_ja_marcado_com_alteracao_pendente_confirma_no_campo(self):
        ui = Simulated316()
        ui.third = True
        phrase = ui.flow["dialogos"]["frete"]
        ui.click_field = Mock(side_effect=lambda *_: setattr(ui, "dialog", phrase))
        select_freight(ui, phrase, Mock())
        ui.click_field.assert_called_once_with("cabecalho", "transportadora")
        self.assertEqual(ui.buttons, ["Sim"])

    def test_ja_marcado_dispensa_dialogo(self):
        ui = Simulated316()
        ui.third = True
        ui.confirm = Mock()
        select_freight(ui, "Deseja alterar o tipo de entrega", Mock())
        self.assertEqual(ui.clicks, ["transportadora"])
        ui.confirm.assert_not_called()


class SessionTests(TestCase):
    def test_sandbox_permissoes_e_inicializacao(self):
        base = Path("Pacotes & Pedidos")
        xml = sessao316.sandbox_xml(base, base/"entrada316", base/"execucoes", base/"setup")
        config = ET.fromstring(xml)
        mapped = {node.findtext("SandboxFolder"): node for node in config.findall(".//MappedFolder")}
        self.assertEqual(len(mapped), 4)
        self.assertEqual(mapped[sessao316.GUEST_BASE].findtext("HostFolder"), str(base))
        self.assertEqual([key for key, value in mapped.items() if value.findtext("ReadOnly") == "false"],
                         [sessao316.GUEST_LOG])
        self.assertEqual(mapped[sessao316.GUEST_INPUT].findtext("ReadOnly"), "true")
        self.assertIn("sessao316.py guest", config.findtext("LogonCommand/Command"))

    @patch.object(sessao316.subprocess, "Popen")
    @patch.object(sessao316, "inside_virtualbox", return_value=False)
    def test_atalho_da_vm_recusa_desktop_fisico(self, _, launch):
        with self.assertRaisesRegex(ValueError, "dentro da máquina"):
            sessao316.guest(sandbox=False)
        launch.assert_not_called()
