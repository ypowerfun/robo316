"""Concilia um único pedido após a conferência do número no WinThor."""
import argparse
import sqlite3
from contextlib import closing

from runner import exclusive, execution_folder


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
            print(f"Pedido {number} registrado no histórico como criado.")
        else:
            db.execute("DELETE FROM pedidos WHERE chave=?", records[0])
            print(f"Origem do pedido {number} liberada para nova execução.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numero")
    parser.add_argument("resultado", choices=["criado", "nao-gravado"])
    args = parser.parse_args()
    reconcile(args.numero, args.resultado == "criado")
