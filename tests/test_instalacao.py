"""Verificador de dependências usado pelo instalador e pelo lançador."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Verificador(unittest.TestCase):
    def test_relatorio_em_json(self):
        result = subprocess.run([sys.executable, str(ROOT / "instalador/verificar.py")],
                                capture_output=True, text=True, timeout=120)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        for key in ("python", "pacotes_faltando", "tkinter", "ocr", "avisos", "completo"):
            self.assertIn(key, report)
        self.assertEqual(result.returncode, 0 if report["completo"] else 1)

    def test_pacotes_do_verificador_estao_no_requirements(self):
        sys.path.insert(0, str(ROOT / "instalador"))
        from verificar import MODULES
        required = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        for package in set(MODULES.values()):
            self.assertIn(package.split(">=")[0].split("<")[0], required)

    def test_icone_com_todos_os_tamanhos(self):
        from PIL import Image
        with Image.open(ROOT / "windows/robo.ico") as icon:
            sizes = set(icon.info["sizes"])
        self.assertTrue({(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes, sizes)

    def test_ocr_sem_tesserocr_usa_o_executavel(self):
        import ocr
        self.assertEqual(ocr.tesseract_executable({"tesseract": r"C:\\OCR\\tesseract.exe"}), r"C:\\OCR\\tesseract.exe")
        self.assertTrue(ocr.tesseract_executable({"tesseract": "tesseract"}))


if __name__ == "__main__":
    unittest.main()
