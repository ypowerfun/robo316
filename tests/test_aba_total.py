"""Aba Total: reconhecimento do rótulo Obs. e conferência da segunda linha de observação."""
import shutil
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from detector import caption_has, free_text_ocr, text_key
from input_reader import ROOT, settings

FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()


@unittest.skipUnless(OCR, "OCR indisponível")
class AbaTotal(unittest.TestCase):
    def test_rotulo_obs_encostado_na_borda_da_janela(self):
        # Recorte da 316 real em que o OCR sem margem devolvia texto vazio
        # e o robô esperava a aba Total já aberta até perder o foco.
        found, _ = caption_has(Image.open(FIXTURES/"total_rotulo_obs.png"), "OBS", settings())
        self.assertTrue(found)

    def test_obs2_conferida_sem_a_moldura_do_campo(self):
        empty = Image.open(FIXTURES/"total_obs2_vazio.png").convert("RGB")
        for text in ("PEDIDO PARA ATENDER CLIENTE: 385003 ALFA", "PEDIDO PARA ATENDER CLIENTE: 600001 JOAO"):
            with self.subTest(text=text):
                field = empty.copy()
                ImageDraw.Draw(field).text((3, 1), text, fill=(0, 0, 0), font=ImageFont.load_default(size=11))
                self.assertEqual(text_key(free_text_ocr(field, settings())), text_key(text))
        self.assertNotEqual(text_key(free_text_ocr(empty, settings())), text_key("PEDIDO"))

    def test_chave_de_texto_exige_todos_os_digitos(self):
        self.assertEqual(text_key("|PEDIDO PARAATENDER CLIENTE: 385003 ALFA"),
                         text_key("PEDIDO PARA ATENDER CLIENTE: 385003 ALFA"))
        self.assertNotEqual(text_key("PEDIDO PARA ATENDER CLIENTE: 285003 ALFA"),
                            text_key("PEDIDO PARA ATENDER CLIENTE: 385003 ALFA"))
