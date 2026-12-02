import unittest
from decimal import Decimal
from unittest.mock import Mock

from PIL import Image, ImageDraw
from detector import FocusLost
from grade_itens import contains_item
from input_reader import Item, settings
from runner import await_inclusion
from test_graphon import font
from test_robo import Simulated316


def grade():
    im = Image.new("RGB", (567,231), "white")
    d = ImageDraw.Draw(im)
    columns = (12,34,74,349,412,488,551)
    data = [(3,"100106","1,000000"),(1,"100107","1,000000"),(2,"100102","2,000000")]
    for i,(index,product,qty) in enumerate(data):
        y = 23+18*i
        color = "red" if i == 0 else "#000038"
        if i == 0:
            d.rectangle((0,y+1,566,y+17),fill="#e7e7e7")
        for x, val in [(32,str(index)),(36,product),(549,qty)]:
            d.text((x,y+9),val,font=font(10),anchor="lm" if x==36 else "rm",fill=color)
        d.line((0,y,566,y),fill="#999999")
        d.line((0,y+18,566,y+18),fill="#999999")
    for x in columns:
        d.line((x,23,x,77),fill="#999999")
    return im


class GradeItens(unittest.TestCase):
    def test_linha_ordenada_por_codigo(self):
        im = grade()
        for seq,prod,qty,expected in [(3,"100106",1,True),(2,"100102",2,True),
                                     (1,"100106",1,False),(3,"100106",2,False),(4,"100103",1,False)]:
            with self.subTest(seq=seq,prod=prod,qty=qty):
                self.assertEqual(contains_item(im,seq,prod,Decimal(qty),settings()),expected)

    def test_contador_atrasado_e_troca_de_foco(self):
        ui = Simulated316()
        order = "71000332"
        item = Item("100106", Decimal(1), "17")
        ui.foreground = Mock(side_effect=[0,ui.hwnd,ui.hwnd,ui.hwnd])
        ui.modal = Mock(side_effect=[FocusLost("janela externa"), None, None, None, None, None])
        ui.fields.update(pedido=order,contador="2")
        ui.grid_has_item = Mock(return_value=True)
        log = Mock()
        self.assertEqual(await_inclusion(ui,3,Mock(),item=item,order_number=order,log=log),"grade")
        self.assertEqual(ui.grid_has_item.call_count,2)
        self.assertFalse(ui.clicks or ui.keys or ui.buttons)

    def test_retorno_a_outro_pedido(self):
        ui = Simulated316()
        ui.foreground = lambda: ui.hwnd
        ui.fields.update(pedido="71000999",contador="3")
        ui.modal = Mock(side_effect=[FocusLost(), *([None]*12)])
        with self.assertRaisesRegex(TimeoutError, "71000332"):
            await_inclusion(ui,3,Mock(),item=Item("100106",Decimal(1),"17"),order_number="71000332")
        self.assertFalse(ui.clicks or ui.keys or ui.buttons)
