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
