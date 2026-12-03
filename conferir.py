"""Concilia um único pedido após a conferência do número no WinThor."""
import usar_runtime

usar_runtime.ensure()

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime

from runner import History, exclusive, execution_folder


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


def log_records(folder):
    """Dados dos logs para pedidos gravados antes de o histórico guardar data e itens.

    Retorna {(numero, arquivo): {"cliente", "filial", "hora", "itens"}}.
    """
    records = {}
    for log in sorted(folder.glob("*.jsonl")):
        items = []
        with log.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("evento")
                if kind in ("pedido na fila", "selecionando cliente"):
                    items = []
                elif kind == "item incluído":
                    items.append([str(event.get("produto", "")), str(event.get("quantidade", ""))])
                elif kind == "iniciando gravação":
                    key = event.get("numero_em_tela"), event.get("arquivo")
                    records[key] = {"cliente": event.get("cliente_316"),
                                    "filial": event.get("filial_recebe") or event.get("filial_origem"),
                                    "hora": event.get("hora"), "itens": list(items)}
                elif kind == "pedido criado":
                    for (number, _), record in records.items():
                        if number == event.get("numero"):
                            record["hora"] = event.get("hora") or record["hora"]
    return records


def display_time(value):
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return "—"


def created_orders(clients=None):
    """Histórico confirmado, incluindo pedidos conciliados de instalações anteriores.

    Lista de dicionários com data_hora, filial, cliente, numero e itens [(produto, qtde)],
    do mais recente para o mais antigo.
    """
    folder = execution_folder()
    path = folder / "historico.sqlite"
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path)) as db:
        columns = {r[1] for r in db.execute("PRAGMA table_info(pedidos)")}
        if not columns:
            return []
        fields = ", ".join(name if name in columns else "NULL"
                           for name in ("filial", "cliente", "itens", "criado_em"))
        rows = db.execute(f"SELECT {fields}, numero, origem FROM pedidos "
                          "WHERE estado='criado' ORDER BY rowid DESC").fetchall()
    logs = log_records(folder) if any(not all(r[:4]) for r in rows) else {}
    clients = clients or {}
    result = []
    for branch, client, items, created_at, number, source in rows:
        record = logs.get((number, source), {})
        if not branch or not client:
            branch, client = record.get("filial"), record.get("cliente")
            if clients.get(branch) != client:
                matches = [b for b, c in clients.items() if c == client]
                branch = matches[0] if len(matches) == 1 else None
        try:
            items = json.loads(items) if items else record.get("itens", [])
        except ValueError:
            items = record.get("itens", [])
        created_at = created_at or record.get("hora")
        result.append({"data_hora": display_time(created_at), "criado_em": created_at or "",
                       "filial": branch or "—", "cliente": client or "—", "numero": number,
                       "itens": [tuple(i) for i in items]})
    result.sort(key=lambda r: r["criado_em"], reverse=True)
    return result


def reconcile(number, created):
    folder = execution_folder()
    db_path = folder / "historico.sqlite"
    if not db_path.is_file():
        raise ValueError("Nenhuma execução registrada.")
    with exclusive(folder / "lote.lock"), closing(sqlite3.connect(db_path)) as db, db:
        History(db)  # Acrescenta as colunas de data e itens em históricos antigos.
        records = db.execute("SELECT chave FROM pedidos WHERE numero=? AND estado='a conferir'", (number,)).fetchall()
        if len(records) != 1:
            raise ValueError("O número não corresponde a uma única gravação pendente.")
        if created:
            db.execute("UPDATE pedidos SET estado='criado', criado_em=COALESCE(criado_em, ?) WHERE chave=?",
                       (datetime.now().astimezone().isoformat(timespec="seconds"), records[0][0]))
            return f"Pedido {number} registrado no histórico como criado."
        db.execute("DELETE FROM pedidos WHERE chave=?", records[0])
        return f"Origem do pedido {number} liberada para nova execução."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numero")
    parser.add_argument("resultado", choices=["criado", "nao-gravado"])
    args = parser.parse_args()
    print(reconcile(args.numero, args.resultado == "criado"))
