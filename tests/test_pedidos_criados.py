"""Janela "Pedidos criados": Data e Hora / Filial / Cliente / Pedido, produtos sob o + e cópia do número."""
import os
import unittest

ROWS = [
    {"data_hora": "03/12/2026 10:05", "criado_em": "2026-12-03T10:05:00", "filial": "3S", "cliente": "107714",
     "numero": "1232758", "itens": [("135943", "200"), ("135933", "50")]},
    {"data_hora": "03/12/2026 09:21", "criado_em": "2026-12-03T09:21:00", "filial": "4E", "cliente": "363507",
     "numero": "1232740", "itens": []},
]


@unittest.skipUnless(os.environ.get("DISPLAY") or os.name == "nt", "sem interface gráfica")
class PedidosCriados(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)

    def test_colunas_produtos_e_copia(self):
        from app import created_table
        table = created_table(self.root, ROWS)
        table.pack()
        self.root.update()
        self.assertEqual(table.heading("#0")["text"], "Data e Hora")
        self.assertEqual([table.heading(c)["text"] for c in table["columns"]], ["Filial", "Cliente", "Pedido"])
        first, second = table.get_children()
        self.assertEqual(table.item(first, "text"), "+ 03/12/2026 10:05")
        self.assertEqual(list(map(str, table.item(first, "values"))), ["3S", "107714", "1232758"])
        products = table.get_children(first)
        self.assertEqual([table.item(p, "text").strip() for p in products], ["Cód. 135943", "Cód. 135933"])
        self.assertEqual(table.item(products[0], "values")[1], "Qtde 200")
        self.assertFalse(table.item(first, "open"))
        table.toggle(first)
        self.assertTrue(table.item(first, "open"))
        self.assertEqual(table.item(first, "text"), "− 03/12/2026 10:05")
        # Copia só o número do pedido, também a partir da linha de um produto.
        table.selection_set(products[1])
        table.copy_numbers()
        self.assertEqual(self.root.clipboard_get(), "1232758")
        table.selection_set((first, second))
        table.focus_force()
        self.root.update()
        table.event_generate("<Control-c>")
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), "1232758\n1232740")


if __name__ == "__main__":
    unittest.main()
