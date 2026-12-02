import unittest
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw
from detector import order_number_ocr
from input_reader import settings
from runner import header_order_number
from test_graphon import font
from test_robo import Simulated316


class NumeroPedido(unittest.TestCase):
    def test_campo_com_moldura(self):
        field = Image.new("RGB", (86,20), "#efefef")
        draw = ImageDraw.Draw(field)
        draw.line((0,0,85,0), fill="#777777")
        draw.line((0,0,0,19), fill="#777777")
        draw.text((85,10), "71000333", anchor="rm", font=font(12), fill="#000020", stroke_width=0)
        self.assertEqual(order_number_ocr(field, settings()), "71000333")

    def test_numeros_divergentes_ou_letras(self):
        field = Image.new("L", (86,20), 240)
        with patch("detector.recognize", side_effect=["S1000333", "71000333", "71000338"]):
            self.assertTrue(order_number_ocr(field, settings()).startswith("OCR ["))

    def test_f5_exige_duas_leituras_iguais(self):
        ui = Simulated316()
        ui.read = Mock(side_effect=["", "123", "124", "124"])
        self.assertEqual(header_order_number(ui, Mock()), "124")
        self.assertEqual(ui.read.call_count, 4)
