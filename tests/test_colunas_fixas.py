"""Planilha comum (CSV ou XLSX): A é a filial, B o produto e C a quantidade, seja qual for o cabeçalho."""
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from tests.test_robo import read_batch


class ColunasFixas(unittest.TestCase):
    def ler_csv(self, texto, encoding="utf-8"):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta)/"pedido.csv"
            caminho.write_text(texto, encoding=encoding)
            return read_batch([caminho])

    def ler_xlsx(self, *abas):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta)/"pedido.xlsx"
            livro = Workbook()
            livro.remove(livro.active)
            for nome, linhas in abas:
                aba = livro.create_sheet(nome)
                for linha in linhas:
                    aba.append(linha)
            livro.save(caminho)
            return read_batch([caminho])

    def itens(self, pedido):
        return [(i.product, i.qty) for i in pedido.items]

    def test_csv_com_cabecalho_qualquer(self):
        for cabecalho in ("Loja;Código do produto;Qtde", "FL;COD PROD;QUANT. PEDIDA", "x;y;z", "FILIAL;PRODUT;QTD"):
            with self.subTest(cabecalho=cabecalho):
                pedido, = self.ler_csv(f"{cabecalho}\n58;123;1\n58;987;2,5")
                self.assertEqual(pedido.branch, "58")
                self.assertEqual(self.itens(pedido), [("123", 1), ("987", 2.5)])

    def test_csv_em_cp1252_com_acentos_no_cabecalho(self):
        pedido, = self.ler_csv("Filial Destino;Código;Quantidade Ã¡\n1A;494;3\n", encoding="cp1252")
        self.assertEqual((pedido.branch, self.itens(pedido)), ("1A", [("494", 3)]))

    def test_csv_sem_cabecalho(self):
        pedido, = self.ler_csv("58;123;1\n58;987;2\n")
        self.assertEqual(self.itens(pedido), [("123", 1), ("987", 2)])

    def test_cabecalho_com_nomes_trocados_nao_reordena(self):
        # Antes "PRODUT;FILIAL;QTD" trocava as colunas; agora A continua sendo a filial.
        pedido, = self.ler_csv("PRODUT;FILIAL;QTD\n58;123;4\n")
        self.assertEqual((pedido.branch, self.itens(pedido)), ("58", [("123", 4)]))

    def test_xlsx_com_cabecalho_qualquer_em_varias_abas(self):
        a, b = self.ler_xlsx(("Plan1", [("Unidade", "Item", "Qtd pedida"), (58, 123, 1), ("1A", "494", 2)]),
                             ("Plan2", [("qualquer", "coisa", "aqui"), (58, "124", 3)]))
        self.assertEqual((a.branch, self.itens(a)), ("58", [("123", 1), ("124", 3)]))
        self.assertEqual((b.branch, self.itens(b)), ("1A", [("494", 2)]))

    def test_xlsx_sem_cabecalho(self):
        pedido, = self.ler_xlsx(("Plan1", [(58, 123, 1), (58, 987, 2)]))
        self.assertEqual(self.itens(pedido), [("123", 1), ("987", 2)])

    def test_pedido_e_atalho_opcionais_a_partir_da_coluna_d(self):
        a, b = self.ler_xlsx(("Plan1", [("L", "P", "Q", "PEDIDO", "ATALHO"),
                                        (58, 123, 1, "101", "F4"), (58, 456, 2, "102", "F4")]))
        self.assertEqual((a.reference, a.start, b.reference), ("101", "F4", "102"))

    def test_colunas_extras_sem_nome_conhecido_sao_ignoradas(self):
        pedido, = self.ler_xlsx(("Plan1", [("Filial", "Produto", "Qtd", "Descrição", "Preço"),
                                           (58, 123, 1, "COLCHÃO", 199.9)]))
        self.assertEqual(self.itens(pedido), [("123", 1)])

    def test_linha_invalida_continua_recusada(self):
        with self.assertRaisesRegex(ValueError, "linha 3: Quantidade inválida"):
            self.ler_csv("a;b;c\n58;123;1\n58;987;0")
        with self.assertRaisesRegex(ValueError, "linha 2: Código inválido"):
            self.ler_csv("a;b;c\n58;ABC;1")

    def test_filial_da_primeira_linha_sem_cabecalho_e_conferida(self):
        # Uma primeira linha com formato de item nunca é descartada como cabeçalho.
        with self.assertRaisesRegex(ValueError, "linha 1: Filial '777' ausente"):
            self.ler_csv("777;123;1\n58;987;2")

    def test_csv_com_virgula_sem_aspas_continua_recusado(self):
        with self.assertRaisesRegex(ValueError, "Colunas além do cabeçalho"):
            self.ler_csv("FILIAL,PRODUT,QTD\n58,101,2,75")

    def test_distribuicao_continua_identificada_pelo_cabecalho(self):
        pedidos = self.ler_csv("FL SAIDA;COD;58;1A\n2;123;5;0\n2;456;0;7")
        self.assertEqual(sorted((p.branch, p.shipping_branch, self.itens(p)) for p in pedidos),
                         [("1A", "2", [("456", 7)]), ("58", "2", [("123", 5)])])

    def test_distribuicao_com_pontuacao_no_cabecalho(self):
        pedidos = self.ler_xlsx(("Plan1", [("FL. SAÍDA", "CÓD.", "58"), (2, 123, 5)]))
        self.assertEqual([(p.branch, p.shipping_branch, self.itens(p)) for p in pedidos], [("58", "2", [("123", 5)])])


if __name__ == "__main__":
    unittest.main()
