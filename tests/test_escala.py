import os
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


if __name__ == "__main__":
    unittest.main()
