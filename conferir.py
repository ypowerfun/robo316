"""Concilia um único pedido após a conferência do número no WinThor."""
import argparse
import json
import sqlite3
from contextlib import closing

from runner import exclusive, execution_folder


def pending():
    """Gravações registradas antes do F2 e ainda sem confirmação: [(numero, origem)]."""
    db_path = execution_folder() / "historico.sqlite"
    if not db_path.is_file():
        return []
    with closing(sqlite3.connect(db_path)) as db:
        try:
            return db.execute("SELECT numero, origem FROM pedidos WHERE estado='a conferir' "
                              "ORDER BY numero").fetchall()
        except sqlite3.OperationalError:
            return []  # Histórico criado sem nenhum pedido.


def created_orders(clients=None):
    """Histórico confirmado, incluindo pedidos conciliados de instalações anteriores."""
    folder = execution_folder()
    path = folder / "historico.sqlite"
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path)) as db:
        columns = {r[1] for r in db.execute("PRAGMA table_info(pedidos)")}
        if not columns:
            return []
        fields = "filial, cliente" if {"filial", "cliente"} <= columns else "NULL, NULL"
        rows = db.execute(f"SELECT {fields}, numero, origem FROM pedidos "
                          "WHERE estado='criado' ORDER BY rowid DESC").fetchall()
    missing = {(number, source) for branch, client, number, source in rows if not branch or not client}
    legacy = {}
    if missing:
        clients = clients or {}
        for log in folder.glob("*.jsonl"):
            with log.open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict) or event.get("evento") != "iniciando gravação":
                        continue
                    key = event.get("numero_em_tela"), event.get("arquivo")
                    if key in missing:
                        client = event.get("cliente_316")
                        branch = event.get("filial_recebe") or event.get("filial_origem")
                        if clients.get(branch) != client:
                            matches = [b for b, c in clients.items() if c == client]
                            branch = matches[0] if len(matches) == 1 else None
                        legacy.setdefault(key, set()).add((branch, client))
    result = []
    for branch, client, number, source in rows:
        matches = legacy.get((number, source), set())
        if len(matches) == 1:
            branch, client = next(iter(matches))
        result.append((branch or "—", client or "—", number))
    return result


def reconcile(number, created):
    folder = execution_folder()
    db_path = folder / "historico.sqlite"
    if not db_path.is_file():
        raise ValueError("Nenhuma execução registrada.")
    with exclusive(folder / "lote.lock"), closing(sqlite3.connect(db_path)) as db, db:
        records = db.execute("SELECT chave FROM pedidos WHERE numero=? AND estado='a conferir'", (number,)).fetchall()
        if len(records) != 1:
            raise ValueError("O número não corresponde a uma única gravação pendente.")
        if created:
            db.execute("UPDATE pedidos SET estado='criado' WHERE chave=?", records[0])
            return f"Pedido {number} registrado no histórico como criado."
        db.execute("DELETE FROM pedidos WHERE chave=?", records[0])
        return f"Origem do pedido {number} liberada para nova execução."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numero")
    parser.add_argument("resultado", choices=["criado", "nao-gravado"])
    args = parser.parse_args()
    print(reconcile(args.numero, args.resultado == "criado"))
