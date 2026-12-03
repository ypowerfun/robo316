"""Filial, Filial NF e Tipo de venda lidos por OCR na sessão GraphOn (recortes da 316 real)."""
import shutil
import unittest
from pathlib import Path

from PIL import Image

from detector import short_code_ocr, workflow
from input_reader import ROOT, settings

FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()
ORIGIN = (200, 58)  # Posição do recorte na janela do cabeçalho.


def field(image, name, dx=0, dy=0):
    l, t, r, b = workflow()["telas"]["cabecalho"]["campos"][name]
    ox, oy = ORIGIN
    return image.crop((l-ox+dx, t-oy+dy, r-ox+dx, b-oy+dy))


@unittest.skipUnless(OCR, "OCR indisponível")
class CodigosDoCabecalho(unittest.TestCase):
    def test_filial_12_nao_e_lida_como_fiz(self):
        # A leitura antiga devolvia "fiz": o robô digitava 12 e esperava a
        # atualização do campo até a rotina perder o foco.
        cfg = settings()
        with Image.open(FIXTURES/"cabecalho_codigos_graphon.png") as image:
            image = image.convert("RGB")
            expected = {"filial": "12", "filial_nf": "2U", "tipo_venda": "10"}
            for name, value in expected.items():
                for dx, dy in ((0, 0), (1, 1), (-2, -2), (2, -1)):
                    with self.subTest(field=name, offset=(dx, dy)):
                        self.assertEqual(short_code_ocr(field(image, name, dx, dy), name, cfg), value)

    def test_texto_cinza_de_campo_desabilitado(self):
        cfg = settings()
        with Image.open(FIXTURES/"cabecalho_codigos_cinza.png") as image:
            image = image.convert("RGB")
            for name, value in {"filial": "36", "filial_nf": "36", "tipo_venda": "10"}.items():
                with self.subTest(field=name):
                    self.assertEqual(short_code_ocr(field(image, name), name, cfg), value)

    def test_campo_vazio(self):
        blank = Image.new("RGB", (22, 19), "white")
        self.assertEqual(short_code_ocr(blank, "filial", settings()), "")


if __name__ == "__main__":
    unittest.main()
