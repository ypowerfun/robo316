"""Configuração de um lote misto e conservação dos destinos ao acrescentar arquivos."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from input_reader import settings

FIXTURES = Path(__file__).with_name("fixtures").resolve()


class FiliaisDoPainel(unittest.TestCase):
    def test_configura_por_pedido_e_preserva_ao_acrescentar_excel(self):
        import tkinter as tk
        from tkinter import ttk
        from app import Panel
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        cfg = {**settings(), "base_clientes": str(FIXTURES / "base.xlsx")}
        with patch('app.settings', return_value=cfg), patch.object(Panel, 'dock'):
            panel = Panel(root)
            def add(*paths):
                with patch("app.filedialog.askopenfilenames", return_value=list(map(str, paths))):
                    panel.choose()
                deadline = time.monotonic()+8
                while panel.reading and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                self.assertFalse(panel.reading)

            def children(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from children(child)

            def edit(values, action="Salvar"):
                panel.routes_button.invoke()
                win = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                controls = list(children(win))
                fields = [w for w in controls if isinstance(w, ttk.Entry)]
                self.assertEqual(len(fields), len(values))
                for field, value in zip(fields, values):
                    field.delete(0, "end")
                    field.insert(0, value)
                next(w for w in controls if isinstance(w, ttk.Button) and w['text']==action).invoke()
                return win

            add(FIXTURES/"pedido.pdf", FIXTURES/"itens.csv")
            keys = [order.identity() for order in panel.orders]
            with patch("app.messagebox.showerror") as error:
                win = edit(["58","36","999","37"])
                error.assert_called_once()
                self.assertTrue(win.winfo_exists())
                self.assertTrue(panel.start.instate(["disabled"]))
                win.destroy()
            edit(["58","36","1a","37"])
            edit(["1A","99","58","88"], "Cancelar")
            self.assertEqual(keys, [order.identity() for order in panel.orders])
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/"dois.xlsx"
                book = Workbook()
                for row in [("FILIAL","PRODUTO","QTD","PEDIDO"),("58","123",1,"101"),("58","456",2,"102")]:
                    book.active.append(row)
                book.save(path)
                book.close()
                add(path)
                self.assertEqual([(o.recipient,o.shipping_branch) for o in panel.orders],
                                 [("90001","36"),("90003","37"),("90001",""),("90001","")])
                self.assertTrue(panel.start.instate(["disabled"]))
                edit(["58","36","1A","37","1A","38","58","39"])
                self.assertFalse(panel.start.instate(["disabled"]))
                self.assertEqual([o.shipping_branch for o in panel.orders], ["36","37","38","39"])
                self.assertEqual([o.reference for o in panel.orders[2:]], ["101","102"])
