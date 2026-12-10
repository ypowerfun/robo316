"""Leitura de lotes de transferência para o WinThor 316."""
from __future__ import annotations  # Anotações como list[...] também no Python 3.8 (Windows 7).
import argparse
import csv
import itertools
import hashlib
import io
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path

import pdfplumber
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from ocr import recognize

ROOT = Path(__file__).resolve().parent


def settings():
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def plain(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value)) if not unicodedata.combining(c)).upper()


def string(value):
    return "" if value is None else str(value).strip()


def code(value, branch=False):
    value = string(value).upper()
    if not re.fullmatch(r"[0-9]+[A-Z]?" if branch else r"[0-9]+", value):
        raise ValueError(f"Código inválido: {value!r}")
    return value


def quantity(value, *, allow_zero=False):
    typed = isinstance(value, str)
    if isinstance(value, (float, Decimal)):
        value = format(Decimal(str(value)), "f")
    value = string(value)
    if "," in value and re.fullmatch(r"(?:\d+|\d{1,3}(?:\.\d{3})+),\d+", value):
        value = value.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+", value):
        value = value.replace(",", "")
    elif typed and re.fullmatch(r"[1-9][0-9]{0,2}(?:\.[0-9]{3})+", value):
        # Em texto, "1.000" pode ser mil (padrão brasileiro) ou um com três decimais.
        # Recusar na prévia evita lançar uma quantidade mil vezes menor.
        raise ValueError(f"Quantidade ambígua: {value!r}. Use 1000 ou 1.000,00 para mil e 1,5 para decimais.")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,6})?", value) or (not allow_zero and Decimal(value) == 0):
        raise ValueError(f"Quantidade inválida: {value!r}")
    return Decimal(value)


def shortcut(value):
    key = string(value).upper()
    if not re.fullmatch(r"F(?:[1-9]|1[0-2])|ENTER", key):
        raise ValueError(f"Atalho de início inválido: {key!r}")
    return key


def cnpj_digits(value):
    text = string(value)
    if re.fullmatch(r"(?:[0-9]{14}|[0-9]{2}\.[0-9]{3}\.[0-9]{3}/[0-9]{4}-[0-9]{2})", text):
        return re.sub(r"\D", "", text)
    return ""


def load_clients(path, *, tax_ids=None):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = iter(workbook.active.values)
        columns = [plain(x).strip() for x in next(rows, ())]
        if columns[:2] != ["CLIENTE", "CODIGO"]:
            raise ValueError("Base de clientes: esperado Cliente na coluna A e Código na B.")
        clients = {}
        tax_column = next((i for i,c in enumerate(columns) if c in ("CGC","CNPJ","CNPJ/CPF")), None)
        by_client, by_tax = {}, {}

        for n, row in enumerate(rows, 2):
            if not any(string(x) for x in row):
                continue
            dest, branch = code(row[0]), code(row[1], branch=True)
            if branch in clients and clients[branch] != dest:
                raise ValueError(f"Filial {branch} ambígua na base, linha {n}.")
            clients[branch] = dest
            if tax_ids is not None and tax_column is not None:
                tax = cnpj_digits(row[tax_column])
                if tax:
                    by_client.setdefault(dest, set()).add(tax)
                    by_tax.setdefault(tax, set()).add(dest)
        if tax_ids is not None:
            for dest, taxes in by_client.items():
                if len(taxes) == 1:
                    tax = next(iter(taxes))
                    if len(by_tax[tax]) == 1:
                        tax_ids[dest] = tax
        return clients
    finally:
        workbook.close()


@dataclass
class Item:
    product: str
    qty: Decimal
    line: str


@dataclass
class Order:
    source: str
    branch: str
    recipient: str
    start: str
    reference: str = ""
    observation: str = ""
    method: str = "planilha"
    items: list[Item] = field(default_factory=list)
    source_notes: dict = field(default_factory=dict)

    receiving_branch: str = ""
    shipping_branch: str = ""
    # A origem do documento permanece a mesma quando a rota é editada no painel.
    file_shipping_branch: str = ""

    def with_branches(self, receiving, shipping, clients):
        receiving = code(receiving, branch=True)
        return replace(self, receiving_branch=receiving, recipient=recipient(receiving, clients),
                       shipping_branch=code(shipping, branch=True))

    def identity(self):
        # Sem número comercial, pedidos de arquivos diferentes continuam independentes.
        source = Path(self.source).resolve()
        guest_input = os.environ.get("WINTHOR316_ENTRADA")
        host_input = os.environ.get("WINTHOR316_ENTRADA_HOST")
        # Path.is_relative_to não existe no Python 3.8 (Windows 7).
        if guest_input and host_input and (source == Path(guest_input) or Path(guest_input) in source.parents):
            source = Path(host_input) / source.relative_to(guest_input)
        fields = [self.branch, self.reference] if self.reference else [
            str(source), self.branch, [(i.product, format(i.qty.normalize(), "f")) for i in self.items]
        ]
        if self.file_shipping_branch:
            fields.append(self.file_shipping_branch)
        return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()

    def preview(self):
        return {"arquivo": self.source, "pedido_origem": self.reference, "leitura": self.method,
                "filial_origem": self.file_shipping_branch or self.branch,
                "filial_recebe": self.receiving_branch or self.branch,
                "filial_saida": self.shipping_branch, "cliente_316": self.recipient, "iniciar": self.start,
                "obs_linha_2": self.observation, "textos_do_documento": self.source_notes,
                "numero_de_itens": len(self.items),
                "itens": [{"produto": i.product, "quantidade": format(i.qty, "f"), "origem": i.line}
                          for i in self.items]}


def recipient(branch, clients):
    if branch not in clients:
        raise ValueError(f"Filial {branch!r} ausente na coluna B da base de clientes.")
    return clients[branch]


def distribution_orders(rows, headers, source, clients, cfg, sheet):
    # Uma coluna por destino. Uma saída diferente precisa de outro cabeçalho na 316.
    by_destination = {}
    columns = {}
    for col, value in enumerate(headers[2:], 2):
        if not value:
            continue
        destination = code(value, branch=True)
        if destination in by_destination:
            raise ValueError(f"{sheet}: filial {destination} repetida no cabeçalho.")
        columns[col] = destination
        by_destination[destination] = {}
    if not columns:
        raise ValueError(f"{sheet}: informe as filiais que recebem a partir da coluna C.")
    start = shortcut(cfg["atalho_inicio"])
    for row, values in rows:
        if len(values) < 2 or not string(values[1]):
            continue
        for col, value in enumerate(values[2:], 2):
            if not string(value):
                continue
            where = f"{sheet}!{get_column_letter(col+1)}{row}"
            try:
                qty = quantity(value, allow_zero=True)
                if not qty:
                    continue
                if col not in columns:
                    raise ValueError("Quantidade sem filial no cabeçalho.")
                destination = columns[col]
                shipping = code(values[0], branch=True)
                product = code(values[1])
                orders = by_destination[destination]
                if shipping not in orders:
                    orders[shipping] = Order(str(source), destination, recipient(destination, clients), start,
                                             method="distribuição por filial", receiving_branch=destination,
                                             shipping_branch=shipping, file_shipping_branch=shipping)
                orders[shipping].items.append(Item(product, qty, where))
            except ValueError as exc:
                raise ValueError(f"{where}: {exc}") from exc
    return [order for orders in by_destination.values() for order in orders.values()]


def item_row(values):
    # A primeira linha só é item quando A, B e C já têm o formato de filial, produto e quantidade.
    # Qualquer outro texto nela é cabeçalho, seja qual for.
    values = list(values) + [None] * 3
    try:
        code(values[0], True), code(values[1]), quantity(values[2])
    except ValueError:
        return False
    return True


def sheet_orders(rows, source, clients, cfg, sheet):
    rows = iter(enumerate(rows, 1))
    for first, values in rows:
        if any(string(v) for v in values):
            break
    else:
        return []
    names = [plain(string(v)) for v in values]
    # Distribuição (FL SAIDA, COD e as filiais de destino a partir de C) mantém a leitura própria.
    # Pontos e espaços extras não mudam o reconhecimento: "FL. SAÍDA" e "CÓD." também servem.
    marks = [" ".join(re.sub(r"[^0-9A-Z]+", " ", n).split()) for n in names[:2]]
    if len(marks) == 2 and marks[0] in {"FL SAIDA", "FILIAL SAIDA", "FILIAL DE SAIDA"} and marks[1] in {"COD", "CODIGO"}:
        return distribution_orders(rows, names, source, clients, cfg, sheet)
    # Planilha comum: a posição manda, não o texto do cabeçalho. A é a filial, B o produto e C a
    # quantidade. PEDIDO e ATALHO continuam opcionais, pelo nome, a partir da coluna D.
    width = len(values)
    if item_row(values):
        header, pending = (), [(first, values)]
    else:
        header, pending = names, []
    optional = {}
    for col, name in enumerate(header[3:], 3):
        if name in {"PEDIDO", "ATALHO"}:
            if name in optional:
                raise ValueError(f"{sheet}: coluna {name} repetida no cabeçalho.")
            optional[name] = col
    orders = {}
    for n, values in itertools.chain(pending, rows):
        values = list(values)
        if not any(string(v) for v in values):
            continue
        try:
            if sheet == "CSV" and any(string(cell) for cell in values[width:]):
                raise ValueError("Colunas além do cabeçalho. Confira o separador do CSV e as aspas nos decimais.")
            cell = lambda col: values[col] if col is not None and col < len(values) else None
            branch = code(cell(0), True)
            ref = string(cell(optional.get("PEDIDO")))
            key = shortcut(cell(optional.get("ATALHO")) or cfg["atalho_inicio"])
            order_key = (branch, ref)
            if order_key not in orders:
                orders[order_key] = Order(str(source), branch, recipient(branch, clients), key, ref)
            order = orders[order_key]
            if order.start != key:
                raise ValueError("Atalhos divergentes no mesmo pedido.")
            order.items.append(Item(code(cell(1)), quantity(cell(2)), f"{sheet}, linha {n}"))
        except ValueError as exc:
            raise ValueError(f"{sheet}, linha {n}: {exc}") from exc
    return list(orders.values())


# A posição dos sete valores ao final da linha corresponde ao relatório real:
# QT.(UN.), PRC.UNIT, PRC.TAB, %DESC, VL.DESC, TOT.DESC, TOTAL.
NUM = r"(?:[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?|[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+|[0-9]+(?:[,.][0-9]+)?)"
ITEM = re.compile(rf"^(\d+)\s+.+?\s+({NUM})\s+{NUM}\s+{NUM}\s+{NUM}\s*%\s+{NUM}\s+{NUM}\s+{NUM}$")


def pdf_order(pages, path, clients, cfg):
    # Uma sequência Page 1 of N ... N of N é um documento.
    joined = "\n".join(t for _, t, _ in pages)
    def unique(pattern, label):
        values = set(re.findall(pattern, joined, re.M | re.I))
        if len(values) != 1:
            raise ValueError(f"Campo {label} ausente ou ambíguo no PDF.")
        return values.pop()

    branch = code(unique(r"^FILIAL\s*:\s*([0-9]+[A-Z]?)\b", "FILIAL"), True)
    # O hífen gráfico sobrepõe os dígitos no PDF fornecido.
    cust, name = unique(r"^CLIENTE\s*:\s*([0-9]+(?:-[0-9]+)?)\s*[-–]?\s*([^\W\d_]+(?:[-’'][^\W\d_]+)*)", "CLIENTE")
    ref = unique(r"^PEDIDO\s*:\s*(\d+)\b", "PEDIDO")
    obs = cfg["observacao_pdf"].format(cliente=code(cust.replace("-", "")), primeiro_nome=name.upper())
    methods = sorted({m for _, _, m in pages})
    order = Order(str(path), branch, recipient(branch, clients), shortcut(cfg["atalho_inicio"]),
                  ref, obs, " + ".join(methods))
    total = None
    for p, text, _ in pages:
        in_table = False
        for n, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            if re.match(r"^CODIGO\s+DESCRI", plain(line)) and "QT" in plain(line):
                in_table = True
                continue
            if not in_table:
                continue
            if m := re.match(rf"^TOTAL\s*:\s*({NUM})(?:\s|$)", line, re.I):
                if total is not None:
                    raise ValueError("Mais de um total no mesmo pedido.")
                total = quantity(m[1])
                in_table = False
                continue
            if not line or re.match(r"^REF\.?\s*COR\s*:", line, re.I):
                continue
            m = ITEM.fullmatch(line)
            if not m:
                raise ValueError(f"Página {p}, linha {n}: não reconheci a linha de produto {line!r}.")
            order.items.append(Item(code(m[1]), quantity(m[2]), f"página {p}, linha {n}"))
    if not order.items or total != sum(i.qty for i in order.items):
        raise ValueError("Itens incompletos ou soma de QT.(UN.) divergente do TOTAL do PDF.")
    for m in re.finditer(r"^(OBS[12]?)\s*:\s*(.*?)\s*(?:VOLUME TOTAL|VL\.\s*(?:DESCONTO|OUTRAS DESP))\s*:", joined, re.M | re.I):
        if m[2].strip():
            order.source_notes[m[1]] = m[2].strip()
    return order


def read_pdf(path, clients, cfg):
    groups, pages = [], []
    with pdfplumber.open(path) as doc:
        for number, page in enumerate(doc.pages, 1):
            text = page.extract_text(x_tolerance=1) or ""
            method = "PDF texto"
            if not re.search(r"^CODIGO\s+DESCRI", plain(text), re.M):
                text = recognize(page.to_image(resolution=288).original, cfg)
                method = "PDF OCR"
            page_index = re.search(r"\bPage\s+(\d+)\s+of\s+(\d+)\b", text, re.I)
            if page_index:
                index, count = map(int, page_index.groups())
                if index != len(pages) + 1 or count < index:
                    raise ValueError(f"Sequência de páginas inválida na página {number}.")
            elif len(doc.pages) == 1:
                index = count = 1
            else:
                raise ValueError(f"Paginação ilegível na página {number}.")
            pages.append((number, text, method))
            if index == count:
                groups.append(pdf_order(pages, path, clients, cfg))
                pages = []
        if pages:
            raise ValueError("Faltam páginas no final do PDF.")
    return groups


def read_batch(paths, cfg=None):
    cfg = settings() if cfg is None else cfg
    clients = load_clients(ROOT / cfg["base_clientes"])
    orders = []
    seen = set()
    for path in map(Path, paths):
        try:
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                batch = read_pdf(path, clients, cfg)
            elif suffix == ".csv":
                data = path.read_bytes()
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = data.decode("cp1252")
                header = next((s for s in text.splitlines() if s.strip()), "")
                delimiter = max((";", ",", "\t"), key=header.count)
                batch = sheet_orders(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True),
                                     path, clients, cfg, "CSV")
            elif suffix == ".xlsx":
                batch = []
                book = load_workbook(path, read_only=True, data_only=True)
                try:
                    for sheet in book.worksheets:
                        if sheet.sheet_state == "visible":
                            for order in sheet_orders(sheet.values, path, clients, cfg, sheet.title):
                                existing = next((o for o in batch if (o.branch, o.reference, o.file_shipping_branch) ==
                                                 (order.branch, order.reference, order.file_shipping_branch)), None)
                                if existing is None:
                                    batch.append(order)
                                elif existing.start == order.start:
                                    existing.items.extend(order.items)
                                else:
                                    raise ValueError("Atalhos divergentes entre abas do pedido.")
                finally:
                    book.close()
            else:
                raise ValueError("Extensão esperada: .csv, .xlsx ou .pdf.")
            if not batch:
                raise ValueError("Arquivo sem pedidos.")
            for order in batch:
                if order.identity() in seen:
                    raise ValueError("Pedido repetido no lote. Para pedidos iguais distintos, use números em PEDIDO.")
                seen.add(order.identity())
            orders.extend(batch)
        except Exception as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
    if not orders:
        raise ValueError("Selecione ao menos um arquivo.")
    return orders


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Conferir lote sem abrir o WinThor")
    parser.add_argument("arquivos", nargs="+")
    print(json.dumps([o.preview() for o in read_batch(parser.parse_args().arquivos)], ensure_ascii=False, indent=2))
