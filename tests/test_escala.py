import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from detector import Desktop, workflow
from graphon import profile_scale, scale_box

ROOT = Path(__file__).resolve().parents[1]


class EscalaDoPerfil(unittest.TestCase):
    def test_mesmo_tamanho_dentro_da_tolerancia(self):
        self.assertEqual(profile_scale((0, 0, 770, 590), (764, 599), 12), (1.0, 1.0))

    def test_escala_do_windows_ajusta_proporcionalmente(self):
        for factor in (1.25, 1.5):
            size = (round(764*factor), round(599*factor))
            sx, sy = profile_scale((10, 20, 10+size[0], 20+size[1]), (764, 599), 12)
            self.assertAlmostEqual(sx, factor, places=2)
            self.assertAlmostEqual(sy, factor, places=2)
        self.assertEqual(scale_box([100, 40, 180, 60], (1.25, 1.25)), (125, 50, 225, 75))

    def test_proporcao_diferente_exige_calibracao(self):
        self.assertIsNone(profile_scale((0, 0, 1200, 600), (764, 599), 12))
        self.assertIsNone(profile_scale((0, 0, 300, 240), (764, 599), 12))

    def test_campo_mapeado_na_janela_maior(self):
        ui = object.__new__(Desktop)
        ui.flow = workflow()
        ui.gui = Mock()
        ui.waiting = Mock()
        w, h = ui.flow["telas"]["selecao"]["tamanho"]
        ui.gui.GetWindowRect.return_value = (100, 50, 100+round(w*1.25), 50+round(h*1.25))
        field = next(iter(ui.flow["telas"]["selecao"]["campos"]))
        x1, y1, x2, y2 = ui.flow["telas"]["selecao"]["campos"][field]
        box = ui.mapped_box(7, "selecao", field)
        sx, sy = round(w*1.25)/w, round(h*1.25)/h
        self.assertEqual(box, (100+round(x1*sx), 50+round(y1*sy), 100+round(x2*sx), 50+round(y2*sy)))
        ui.mapped_box(7, "selecao", field)
        ui.waiting.assert_called_once()
        self.assertIn("escala 1.25", ui.waiting.call_args[0][0])

    def test_mensagem_aponta_o_botao_de_calibracao(self):
        ui = object.__new__(Desktop)
        ui.flow = workflow()
        ui.gui = Mock()
        ui.waiting = Mock()
        ui.gui.GetWindowRect.return_value = (0, 0, 1200, 600)
        with self.assertRaisesRegex(RuntimeError, "Calibrar telas"):
            ui.mapped_box(7, "selecao", next(iter(ui.flow["telas"]["selecao"]["campos"])))


class CalibracaoGuiada(unittest.TestCase):
    def test_sem_argumentos_nao_exige_a_tela(self):
        result = subprocess.run([sys.executable, str(ROOT / "calibrar.py")], capture_output=True, text=True,
                                cwd=str(ROOT), timeout=60)
        self.assertNotIn("required", result.stderr)
        if sys.platform != "win32":
            self.assertIn("Windows", result.stderr)

    def test_atalho_usa_o_python_do_aplicativo(self):
        text = (ROOT / "Calibrar 316.cmd").read_bytes().decode()
        self.assertIn('runtime\\python.exe" -E -s "%~dp0calibrar.py"', text)
        self.assertNotIn("\n", text.replace("\r\n", ""))
        iss = (ROOT / "instalador/Pedido316.iss").read_text(encoding="utf-8")
        self.assertIn("Calibrar 316.cmd", iss)

    def test_scripts_reabrem_no_runtime(self):
        for name in ("calibrar.py", "conferir.py", "diagnostico_comandos.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertLess(text.index("usar_runtime.ensure()"), text.index("\nimport argparse")
                            if "\nimport argparse" in text else text.index("\nimport json"), name)


FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()


def enlarge(image, factor):
    # Simula o Windows ampliando o AppController (125%, 150%...).
    from PIL import Image
    return image.resize((round(image.width*factor), round(image.height*factor)), Image.Resampling.BILINEAR)


class CompatibilidadeDoAppController(unittest.TestCase):
    def test_valor_de_layers(self):
        from escala_windows import layer_value
        self.assertEqual(layer_value(""), "~ HIGHDPIAWARE")
        self.assertEqual(layer_value("~ DPIUNAWARE RUNASADMIN"), "~ HIGHDPIAWARE RUNASADMIN")
        self.assertEqual(layer_value("~ HIGHDPIAWARE"), "~ HIGHDPIAWARE")


@unittest.skipUnless(OCR, "OCR indisponível")
class LeituraNaJanelaAmpliada(unittest.TestCase):
    def setUp(self):
        from input_reader import settings
        self.cfg, self.flow = settings(), workflow()

    def test_codigos_confirmados_pelo_valor_digitado(self):
        from decimal import Decimal
        from PIL import Image
        from detector import short_code_ocr
        with Image.open(FIXTURES/"cabecalho_codigos_graphon.png") as image:
            header = image.convert("RGB")
        with Image.open(FIXTURES/"itens_qtde_50.png") as image:
            items = image.convert("RGB")
        fields = self.flow["telas"]
        cases = [(header, fields["cabecalho"]["campos"]["filial"], (200, 58), 0, "filial", "12"),
                 (items, fields["itens"]["campos"]["produto"], (0, 112), 8, "produto", "135975"),
                 (items, fields["itens"]["campos"]["quantidade"], (0, 112), 4, "quantidade",
                  lambda v: Decimal(v.replace(",", ".")) == 50)]
        for factor in (1.25, 1.5):
            for image, (l, t, r, b), (ox, oy), ext, name, expect in cases:
                with self.subTest(factor=factor, field=name):
                    big = enlarge(image, factor)
                    box = [round(v*factor) for v in (l-ox, t-oy, r-ox+ext, b-oy)]
                    value = short_code_ocr(big.crop(box), name, self.cfg, scale=factor, expect=expect)
                    self.assertTrue(value == expect or callable(expect) and expect(value), value)
                    other = "13" if name == "filial" else "135976" if name == "produto" else None
                    if other:
                        self.assertNotEqual(short_code_ocr(big.crop(box), name, self.cfg, scale=factor,
                                                           expect=other), other)

    def test_confirmacao_e_recibo_ampliados(self):
        from PIL import Image
        from cloud_desktop316 import painted_confirmation, painted_receipt
        rules = self.flow["dialogos"]
        choices = {k: rules[k] for k in ("frete", "gravar", "frete_gratuito")}
        with Image.open(FIXTURES/"recibo_bloqueado.png") as image:
            surface = Image.new("RGB", (900, 590), "white")
            surface.paste(image, (300, 125))
        for factor in (1.25, 1.5):
            for name, kind in (("confirmacao_gravar.png", "gravar"), ("frete_gratuito.png", "frete_gratuito")):
                with self.subTest(factor=factor, fixture=name), Image.open(FIXTURES/name) as image:
                    dialog = painted_confirmation(enlarge(image.convert("RGB"), factor), (0, 0), 1, choices,
                                                  self.cfg, factor)
                    self.assertEqual(dialog.kind, kind)
                    self.assertAlmostEqual(dialog.yes_point[1]/factor, 105, delta=2)
            with self.subTest(factor=factor, fixture="recibo"):
                dialog = painted_receipt(enlarge(surface, factor), (0, 0), 1, self.cfg, factor)
                self.assertEqual(dialog.kind, "recibo")
                self.assertAlmostEqual(dialog.ok_point[0]/factor, 449, delta=2)

    def test_grade_ampliada(self):
        from decimal import Decimal
        from grade_itens import contains_item
        from test_grade_itens import grade
        for factor in (1.25, 1.5):
            big = enlarge(grade(), factor)
            with self.subTest(factor=factor):
                self.assertTrue(contains_item(big, 3, "100106", Decimal(1), self.cfg, factor))
                self.assertTrue(contains_item(big, 2, "100102", Decimal(2), self.cfg, factor))
                self.assertFalse(contains_item(big, 3, "100106", Decimal(2), self.cfg, factor))


class JanelaFechadaDuranteALeitura(unittest.TestCase):
    def test_erro_1400_e_lido_novamente(self):
        # Recibo da outra máquina: (1400, 'GetWindowRect', 'O identificador da janela é inválido.')
        class error(Exception):
            def __init__(self, *args):
                super().__init__(*args)
                self.winerror = args[0]
        ui = object.__new__(Desktop)
        ui.cfg = {"tempo_carregamento": 5}
        ui.check = ui.pause = lambda: None
        ui.waiting = Mock()
        calls = iter([error(1400, "GetWindowRect", "O identificador da janela é inválido."), "recibo"])
        def probe():
            value = next(calls)
            if isinstance(value, Exception):
                raise value
            return value
        self.assertEqual(ui.until(probe, "recibo"), "recibo")
        def other():
            raise error(5, "OpenProcess", "Acesso negado.")
        with self.assertRaises(error):
            ui.until(other, "recibo")


class WinThorSemResposta(unittest.TestCase):
    def ui(self, states):
        import threading
        ui = object.__new__(Desktop)
        ui.cfg = {"tempo_carregamento": 5, "intervalo": 0}
        ui.stop = threading.Event()
        ui.gui = Mock()
        ui.native = Mock()
        ui.native.hung.side_effect = states
        ui.waiting = Mock()
        return ui

    def test_comandos_esperam_o_winthor_voltar(self):
        ui = self.ui([True, True, False])
        ui.wait_responsive()
        labels = [c.args[0] for c in ui.waiting.call_args_list]
        self.assertIn("sem resposta", labels[0])
        self.assertIn("voltou a responder", labels[1])

    def test_sem_travamento_nao_atrasa(self):
        ui = self.ui([False])
        ui.wait_responsive()
        ui.waiting.assert_not_called()

    def test_ocr_limitado_a_uma_thread(self):
        import ocr
        self.assertEqual(os.environ.get("OMP_THREAD_LIMIT"), "1")
        self.assertEqual(ocr.BELOW_NORMAL, 0x4000)


if __name__ == "__main__":
    unittest.main()
