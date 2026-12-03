"""Conciliação dos pedidos "a conferir" usada pelo botão do painel e pelo conferir.py."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch

import conferir
from runner import History


class Order:
    branch, receiving_branch, recipient = "58", "", "20676"

    def __init__(self, key, source):
        self.key, self.source = key, source

    def identity(self):
        return self.key


class Conferir(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        env = patch.dict(os.environ, {"WINTHOR316_EXECUCOES": self.folder.name})
        env.start()
        self.addCleanup(env.stop)
        lock = patch.object(conferir, "exclusive", lambda path: nullcontext())
        lock.start()
        self.addCleanup(lock.stop)

    def history(self):
        db = sqlite3.connect(Path(self.folder.name) / "historico.sqlite")
        return closing(db), History(db)

    def test_sem_historico(self):
        self.assertEqual(conferir.pending(), [])
        with self.assertRaisesRegex(ValueError, "Nenhuma execução"):
            conferir.reconcile("81000236", False)

    def test_lista_e_concilia_cada_pendente(self):
        db, history = self.history()
        with db:
            history.pending(Order("a", r"C:\\Pedidos\\Pedido 1.pdf"), "81000235")
            history.pending(Order("b", r"C:\\Pedidos\\Pedido 2.pdf"), "81000236")
            history.pending(Order("c", r"C:\\Pedidos\\Pedido 3.pdf"), "81000237")
            history.created(Order("c", ""), "81000237")
        self.assertEqual([n for n, _ in conferir.pending()], ["81000235", "81000236"])

        self.assertIn("liberada", conferir.reconcile("81000235", False))
        self.assertIn("criado", conferir.reconcile("81000236", True))
        self.assertEqual(conferir.pending(), [])
        db, history = self.history()
        with db:
            self.assertIsNone(history.state(Order("a", "")))
            self.assertEqual(history.state(Order("b", "")), ("criado", "81000236"))

    def test_numero_que_nao_esta_pendente(self):
        db, history = self.history()
        with db:
            history.pending(Order("a", "x.pdf"), "81000235")
        with self.assertRaisesRegex(ValueError, "única gravação pendente"):
            conferir.reconcile("99999999", True)
        self.assertEqual(len(conferir.pending()), 1)

    def test_filial_e_cliente_efetivos_apos_confirmacao(self):
        with self.history()[0] as db:
            history = History(db)
            order = Order("a", "um.pdf")
            order.receiving_branch, order.recipient = "1A", "12345"
            history.pending(order, "81000239")
            self.assertEqual(conferir.created_orders(), [])
            history.created(order, "81000239")
        [row] = conferir.created_orders()
        self.assertEqual((row["filial"], row["cliente"], row["numero"]), ("1A", "12345", "81000239"))
        self.assertRegex(row["data_hora"], r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")

    def test_recupera_pendente_de_versao_anterior(self):
        import json
        folder = Path(self.folder.name)
        with closing(sqlite3.connect(folder / "historico.sqlite")) as db, db:
            db.execute("CREATE TABLE pedidos (chave TEXT PRIMARY KEY, estado TEXT, numero TEXT, origem TEXT)")
            db.execute("INSERT INTO pedidos VALUES ('a','a conferir','81000239','um.pdf')")
        record = dict(evento="iniciando gravação", numero_em_tela="81000239", arquivo="um.pdf",
                      filial_origem="58", cliente_316="20676")
        (folder / "anterior.jsonl").write_text(json.dumps(record), encoding="utf-8")
        conferir.reconcile("81000239", True)
        with self.history()[0] as db:
            self.assertEqual(History(db).state(Order("a","um.pdf")), ("criado","81000239"))
        [row] = conferir.created_orders({"58":"20676"})
        self.assertEqual((row["filial"], row["cliente"], row["numero"]), ("58","20676","81000239"))
        self.assertRegex(row["data_hora"], r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")

    def test_itens_e_data_gravados_no_historico(self):
        from decimal import Decimal
        from input_reader import Item
        with self.history()[0] as db:
            history = History(db)
            order = Order("a", "um.csv")
            order.items = [Item("135943", Decimal("200"), "CSV!C2"), Item("135933", Decimal("50.0"), "CSV!C3")]
            history.pending(order, "1232740")
            history.created(order, "1232740")
        [row] = conferir.created_orders()
        self.assertEqual(row["itens"], [("135943", "200"), ("135933", "50")])

    def test_pedidos_anteriores_recuperados_dos_logs(self):
        import json
        folder = Path(self.folder.name)
        with closing(sqlite3.connect(folder / "historico.sqlite")) as db, db:
            db.execute("CREATE TABLE pedidos (chave TEXT PRIMARY KEY, estado TEXT, numero TEXT, origem TEXT, "
                       "filial TEXT, cliente TEXT)")
            db.execute("INSERT INTO pedidos VALUES ('a','criado','1232740','d.csv','4E','363507')")
            db.execute("INSERT INTO pedidos VALUES ('b','criado','1232742','d.csv','2N','287693')")
        base = dict(arquivo="d.csv")
        events = [
            dict(base, evento="pedido na fila"),
            dict(base, evento="item incluído", produto="135943", quantidade="200"),
            dict(base, evento="item incluído", produto="135933", quantidade="50"),
            dict(base, evento="iniciando gravação", numero_em_tela="1232740", hora="2026-12-03T09:21:10-04:00"),
            dict(base, evento="pedido criado", numero="1232740", hora="2026-12-03T09:21:20-04:00"),
            dict(base, evento="pedido na fila"),
            dict(base, evento="item incluído", produto="135975", quantidade="300"),
            dict(base, evento="iniciando gravação", numero_em_tela="1232742", hora="2026-12-03T09:24:02-04:00"),
        ]
        (folder / "lote.jsonl").write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
        rows = conferir.created_orders()
        self.assertEqual([r["numero"] for r in rows], ["1232742", "1232740"])
        self.assertEqual(rows[0]["data_hora"], "03/12/2026 09:24")
        self.assertEqual(rows[0]["itens"], [("135975", "300")])
        self.assertEqual(rows[1]["data_hora"], "03/12/2026 09:21")
        self.assertEqual(rows[1]["itens"], [("135943", "200"), ("135933", "50")])

