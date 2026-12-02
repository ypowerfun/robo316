import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from detector import Desktop, Loading, workflow
from diagnostico_comandos import PATTERNS, label, read_tree, check_freight_capture


class Controles(unittest.TestCase):
    def test_rotulos_somente_da_rotina(self):
        self.assertEqual(label("Itens(F5)"), "ITENS")
        self.assertEqual(label("F2-Gravar"), "GRAVAR")
        self.assertEqual(label("90001 CLIENTE EXEMPLO"), "")

    def test_inspecao_le_metadados_sem_invocar_controle(self):
        root = SimpleNamespace(CurrentControlType=50013, CurrentIsPassword=False, CurrentClassName="TRadioButton",
                               CurrentAutomationId="rbTerceiro", CurrentIsEnabled=True, CurrentName="Terceiro",
                               CurrentBoundingRectangle=SimpleNamespace(left=110,top=215,right=125,bottom=240),
                               GetCurrentPropertyValue=lambda key: key == "SelectionItem")
        module = SimpleNamespace(**{"UIA_Is"+p+"PatternAvailablePropertyId":p for p in PATTERNS})
        api = SimpleNamespace(ElementFromHandle=lambda h:root,
                              RawViewWalker=SimpleNamespace(GetFirstChildElement=lambda e:None))
        rows, partial = read_tree(316,(100,200,800,900),module,api)
        self.assertFalse(partial)
        self.assertEqual(rows[0]["padroes"], ["SelectionItem"])
        self.assertEqual(rows[0]["rotulo"], "TERCEIRO")
        self.assertEqual(rows[0]["retangulo"], [10,15,25,40])

    def test_marca_pequena_com_rotulo_ilegivel_apos_selecao(self):
        ui = object.__new__(Desktop)
        ui.box = Mock(return_value=(100,100,113,113))
        ui.control_at = Mock(return_value=17)
        ui.hwnd, ui.freight_anchor, ui.cfg = 316, None, {}
        ui.gui = Mock()
        ui.gui.GetClassName.return_value = "PublishedWindow"
        frame = Image.new("L",(82,29),238)
        draw = ImageDraw.Draw(frame)
        draw.ellipse((11,10,21,20),fill=255,outline=75)
        ui.grab = lambda rect:frame
        with patch("graphon.words",side_effect=[[("Terceiro",1,2,42,15)], []]) as ocr:
            self.assertFalse(ui.third_selected())
            draw.rectangle((15,13,16,14),fill=0)
            self.assertTrue(ui.third_selected())
            self.assertEqual(ocr.call_count, 1)
            ui.hwnd = 317
            with self.assertRaises(Loading):
                ui.third_selected()


    def test_leitura_da_captura_do_lote_sem_abrir_o_pedido(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            flow = workflow()
            header = flow["telas"]["cabecalho"]
            l,t,r,b = header["campos"]["terceiro"]
            x,y = (l+r)//2,(t+b)//2
            image = Image.new("L", tuple(header["tamanho"]), 238)
            draw = ImageDraw.Draw(image)
            draw.ellipse((x-5,y-5,x+5,y+5),fill=255,outline=75)
            draw.rectangle((x-1,y-1,x,y),fill=0)
            image.save(folder/"20261202-tela.png")
            (folder/"20261202.jsonl").write_text('{"etapa":"resposta à seleção de Terceiro"}',encoding="utf-8")
            result = check_freight_capture(folder, flow)
            self.assertEqual(result, {"arquivo":"20261202-tela.png","leitura":"marcado"})
