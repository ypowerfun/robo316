import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from input_reader import read_batch, settings


class Distribuicao(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cfg = {**settings(), "base_clientes": str(Path(__file__).with_name("fixtures")/"base.xlsx")}

    def test_csv_com_destinos_esparsos_em_ordem_de_coluna(self):
        file = self.root/"divisao.csv"
        file.write_text("FL SAÍDA;CÓD;1A;58;88\n12;101;;4;0\n12;102;1,5;;\n12;103;2;0,00;\n"
                        "12;104;;;\n12;;2;;\n", encoding="utf-8-sig")
        orders = read_batch([file], self.cfg)
        self.assertEqual([(o.receiving_branch, o.recipient, o.shipping_branch) for o in orders],
                         [("1A","90003","12"), ("58","90001","12")])
        self.assertEqual([[(i.product, str(i.qty)) for i in o.items] for o in orders],
                         [[("102","1.5"),("103","2")], [("101","4")]])
        self.assertTrue(all(not o.observation for o in orders))

    def test_separa_saidas_com_itens_iguais_e_agrupa_as_abas(self):
        file = self.root/"divisao.xlsx"
        book = Workbook()
        for sheet in (book.active, book.create_sheet()):
            sheet.append(("FL SAIDA","COD","1A",58))
            sheet.append((12,101,2,None))
            sheet.append((36,101,2,None))
        sheet = book.create_sheet()
        sheet.append(("FILIAL","PRODUT","QTD"))
        sheet.append(("1A",101,2))
        book.save(file)
        book.close()
        orders = read_batch([file], self.cfg)
        self.assertEqual([(o.shipping_branch, len(o.items)) for o in orders], [("12",2),("36",2),("",1)])
        self.assertEqual(len({o.identity() for o in orders}), 3)
        self.assertEqual(orders[0].with_branches("58","36",{"58":"90001"}).identity(),orders[0].identity())

    def test_dados_invalidos_impedem_lote_parcial(self):
        file = self.root/"divisao.csv"
        for header, row, error in [
                ("1A;1A","12;101;2;1","repetida"),
                ("1A;","12;101;2;1","D2"),
                ("1A;88","12;101;2;1","ausente"),
                ("1A",";101;2","C2"),
                ("1A","12;101;-1","C2"),
                ("1A","12;101;texto","C2")]:
            with self.subTest(header=header, row=row):
                file.write_text(f"FL SAIDA;COD;{header}\n{row}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, error):
                    read_batch([file], self.cfg)

    def test_matriz_e_listagem_executam_a_mesma_sequencia(self):
        import sqlite3
        from unittest.mock import Mock
        from runner import History, process_order
        from test_robo import Simulated316

        class Routine(Simulated316):
            def __init__(self):
                super().__init__()
                self.rows = []

            def click_field(self, screen, field):
                if field == "incluir":
                    self.rows.append((self.fields["produto"], self.fields["quantidade"]))
                super().click_field(screen, field)

        def execute(order):
            ui = Routine()
            with sqlite3.connect(":memory:") as db:
                report = {"criados": []}
                process_order(ui, order, order.shipping_branch, order.shipping_branch,
                              self.cfg, History(db), report, Mock())
            self.assertEqual(report["criados"], ["71000319"])
            self.assertEqual(ui.fields["filial"], "12")
            self.assertEqual(ui.fields["filial_nf"], "12")
            self.assertEqual(ui.rows, [("101", "200"), ("102", "2,75")])
            self.assertEqual(ui.keys[-1], "F9")
            return ui.keys, ui.clicks, ui.buttons

        classic = self.root / "itens.csv"
        classic.write_text("FILIAL;PRODUT;QTD\n58;101;200\n58;102;2,75", encoding="utf-8")
        order, = read_batch([classic], self.cfg)
        expected = execute(order.with_branches("58", "12", {"58": "90001"}))

        csv_path = self.root / "divisao.csv"
        csv_path.write_text("FL SAIDA;COD;58;1A\n12;101;200;\n12;102;2,75;10", encoding="utf-8")
        excel = self.root / "divisao.xlsx"
        book = Workbook()
        for row in [("FL SAIDA", "COD", 58, "1A"), (12, 101, 200, None), (12, 102, 2.75, 10)]:
            book.active.append(row)
        book.save(excel)
        book.close()
        for source in (csv_path, excel):
            with self.subTest(source=source.suffix):
                first, second = read_batch([source], self.cfg)
                self.assertEqual((first.recipient, second.recipient), ("90001", "90003"))
                self.assertEqual([(i.product, i.qty) for i in second.items], [("102", 10)])
                self.assertEqual(execute(first), expected)
