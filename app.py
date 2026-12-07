"""Painel lateral da rotina 316."""
import os
import queue
import sqlite3
import sys
import threading
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from detector import dpi_aware
from dock import WIDTH, connection_details, survey, position
from input_reader import ROOT, load_clients, read_batch, settings
from runner import VERSION, run_batch



def created_table(parent, rows):
    """Tabela Data e Hora / Filial / Cliente / Pedido com os produtos sob o "+"."""
    table = ttk.Treeview(parent, columns=("Filial", "Cliente", "Pedido"), show="tree headings",
                         height=12, selectmode="extended")
    table.heading("#0", text="Data e Hora")
    table.column("#0", width=170, anchor="w")
    for name, width in (("Filial", 70), ("Cliente", 100), ("Pedido", 100)):
        table.heading(name, text=name)
        table.column(name, width=width, anchor="center")
    numbers = {}
    for row in rows:
        items = row["itens"]
        sign = "+ " if items else "   "
        node = table.insert("", "end", text=sign + row["data_hora"],
                            values=(row["filial"], row["cliente"], row["numero"]))
        numbers[node] = row["numero"]
        for product, qty in items:
            table.insert(node, "end", text=f"      Cód. {product}", values=("", f"Qtde {qty}", ""))

    def mark(node, opened):
        text = table.item(node, "text")
        if text[:2] in ("+ ", "− "):
            table.item(node, text=("− " if opened else "+ ") + text[2:])

    def toggle(node):
        if table.get_children(node):
            opened = not table.item(node, "open")
            table.item(node, open=opened)
            mark(node, opened)

    def click(event):
        node = table.identify_row(event.y)
        if node in numbers and table.identify_column(event.x) == "#0":
            toggle(node)
            return "break" if table.identify_element(event.x, event.y) in ("Treeitem.indicator", "indicator") else None
        return None

    table.bind("<Button-1>", click, add="+")
    table.bind("<<TreeviewOpen>>", lambda e: mark(table.focus(), True))
    table.bind("<<TreeviewClose>>", lambda e: mark(table.focus(), False))
    table.bind("<Return>", lambda e: toggle(table.focus()) if table.focus() in numbers else None)

    def selected_numbers():
        chosen = []
        for node in table.selection():
            number = numbers.get(node) or numbers.get(table.parent(node))
            if number and number not in chosen:
                chosen.append(number)
        return chosen

    def copy(event=None):
        chosen = selected_numbers()
        if chosen:
            table.clipboard_clear()
            table.clipboard_append("\n".join(chosen))
        return "break"

    menu = tk.Menu(table, tearoff=False)
    menu.add_command(label="Copiar nº do pedido", accelerator="Ctrl+C", command=copy)

    def context(event):
        node = table.identify_row(event.y)
        if node and node not in table.selection():
            table.selection_set(node)
            table.focus(node)
        if selected_numbers():
            menu.tk_popup(event.x_root, event.y_root)

    table.bind("<Button-3>", context)
    for sequence in ("<Control-c>", "<Control-C>"):
        table.bind(sequence, copy)
    table.selected_numbers = selected_numbers
    table.copy_numbers = copy
    table.toggle = toggle
    return table

class Panel:
    def __init__(self, root):
        self.root = root
        self.cfg = settings()
        self.clients = load_clients(ROOT / self.cfg["base_clientes"])
        self.paths, self.orders = [], []
        self.running = self.reading = False
        self.closing = False
        self.last_form = self.last_box = None
        self.queue_progress = ""
        self.events = queue.Queue()
        self.stop = threading.Event()
        root.title("Pedido automático · 316")
        root.geometry(f"{WIDTH}x640")
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        top = tk.Label(root, text=f"Pedido automático  ·  versão {VERSION}", bg="#183c68", fg="white", anchor="w",
                       font=("Segoe UI", 11, "bold"), padx=8, pady=4)
        top.grid(sticky="ew")
        self.scanner = ttk.Frame(root, padding=12)
        self.scan_state = tk.StringVar(value="Procurando o WinThor…")
        ttk.Label(self.scanner, textvariable=self.scan_state, wraplength=290).pack(anchor="w", pady=(0, 8))
        ttk.Label(self.scanner, text="Rotinas abertas").pack(anchor="w")
        self.routines = tk.Listbox(self.scanner, width=28, height=7, activestyle="none")
        self.routines.pack(fill="both", expand=True)
        ttk.Button(self.scanner, text="Detalhes da conexão", command=self.details).pack(anchor="w", pady=(5, 0))
        self.body = body = ttk.Frame(root, padding=(8, 5))
        self.scanner.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(9, weight=1)
        self.dock_status = tk.StringVar(value="Aguardando rotina 316")
        ttk.Label(body, textvariable=self.dock_status).grid(row=0, sticky="w")
        ttk.Label(body, text="Arquivos de produtos · PDF, CSV ou Excel").grid(row=1, sticky="w", pady=(5, 0))
        files = ttk.Frame(body)
        files.grid(row=2, sticky="ew")
        self.add = ttk.Button(files, text="Adicionar arquivos…", command=self.choose)
        self.add.pack(side="left")
        self.clear = ttk.Button(files, text="Limpar", command=self.reset)
        self.clear.pack(side="left", padx=4)
        self.routes_button = ttk.Button(body, text="Configurar filiais por pedido…", command=self.edit_routes)
        self.routes_button.grid(row=3, sticky="ew", pady=(5, 0))
        ttk.Label(body, text="Fila de pedidos · ordem de execução").grid(row=8, sticky="w", pady=(6, 0))
        box = ttk.Frame(body)
        box.grid(row=9, sticky="nsew")
        self.preview = tk.Text(box, width=25, height=5, wrap="word", font=("Segoe UI", 9), state="disabled")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.preview.yview)
        self.preview.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.preview.pack(fill="both", expand=True)
        self.status = tk.StringVar(value="Selecione os arquivos do lote.")
        ttk.Label(body, textvariable=self.status, wraplength=295).grid(row=10, sticky="ew", pady=4)
        self.start = ttk.Button(body, text="Iniciar pedido (usa mouse e teclado)", command=self.launch)
        self.start.grid(row=11, sticky="ew")
        self.halt = ttk.Button(body, text="Parar  (Esc / Ctrl+Shift+Q)", command=self.cancel)
        self.halt.grid(row=12, sticky="ew", pady=(3, 0))
        self.inspect_button = ttk.Button(root, text="Verificar controles em segundo plano", command=self.inspect_controls)
        self.inspect_button.grid(row=2, sticky="ew", padx=6, pady=3)
        self.pending_button = ttk.Button(root, text="Conferir pedidos pendentes…", command=self.review_pending)
        self.pending_button.grid(row=3, sticky="ew", padx=6, pady=(0, 3))
        self.created_button = ttk.Button(root, text="Pedidos criados…", command=self.show_created)
        self.created_button.grid(row=4, sticky="ew", padx=6, pady=(0, 3))
        self.calibrate_button = ttk.Button(root, text="Calibrar telas…", command=self.calibrate)
        self.calibrate_button.grid(row=5, sticky="ew", padx=6, pady=(0, 3))
        self.refresh()
        root.after(100, self.poll)
        root.after(200, self.dock)

    def inspect_controls(self):
        if self.running or self.reading:
            return
        self.reading = True
        self.refresh()
        def work():
            try:
                from diagnostico_comandos import save_report
                path, result = save_report()
                self.events.put(("diagnostico", f"{result}\n\nRelatório salvo em {path}"))
            except Exception as exc:
                self.events.put(("diagnostico", f"Falha ao verificar os controles: {exc}"))
        threading.Thread(target=work, daemon=True).start()

    def calibrate(self):
        """Abre a calibração guiada em um console, com o Python do aplicativo."""
        import subprocess
        if self.running or self.reading:
            return
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe" and python.with_name("python.exe").is_file():
            python = python.with_name("python.exe")
        try:
            subprocess.Popen([str(python), "-E", "-s", str(ROOT / "calibrar.py")], cwd=str(ROOT),
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        except OSError as exc:
            messagebox.showerror("Calibrar telas", f"Não foi possível abrir a calibração: {exc}", parent=self.root)

    def show_created(self):
        from conferir import created_orders
        try:
            rows = created_orders(self.clients)
        except (OSError, ValueError, sqlite3.DatabaseError) as exc:
            messagebox.showerror("Pedidos criados", str(exc), parent=self.root)
            return
        win = tk.Toplevel(self.root)
        win.title("Pedidos criados")
        win.transient(self.root)
        win.grab_set()
        frame = ttk.Frame(win, padding=8)
        frame.pack(fill="both", expand=True)
        table = created_table(frame, rows)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        if not rows:
            ttk.Label(win, text="Nenhum pedido confirmado no histórico.").pack(pady=4)
        else:
            ttk.Label(win, text="+ mostra os produtos · Ctrl+C ou botão direito copia o nº do pedido",
                      foreground="#555").pack(pady=(0, 2))
        ttk.Button(win, text="Fechar", command=win.destroy).pack(pady=4)
        table.focus_set()

    def review_pending(self):
        """Concilia as gravações "a conferir" depois de consultar o número no WinThor."""
        if self.running or self.reading:
            return
        from conferir import pending, reconcile
        win = tk.Toplevel(self.root)
        win.title("Pedidos a conferir")
        win.transient(self.root)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, wraplength=360, justify="left", text=(
            "O robô registra o número antes do F2. Quando a gravação não é confirmada, "
            "o arquivo fica bloqueado até você conferir o número no WinThor.")).pack(anchor="w")
        listing = tk.Listbox(frame, width=52, height=6, activestyle="none", exportselection=False)
        listing.pack(fill="both", expand=True, pady=6)
        status = tk.StringVar()
        ttk.Label(frame, textvariable=status, wraplength=360).pack(anchor="w")
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        rows = []

        def load(message=None):
            rows[:] = pending()
            listing.delete(0, "end")
            for number, origin in rows:
                listing.insert("end", f"{number}   ·   {Path(origin or '').name or 'origem não registrada'}")
            if rows:
                listing.selection_set(0)
            for button in (saved, discarded):
                button.configure(state="normal" if rows else "disabled")
            status.set(message or (f"{len(rows)} pedido(s) a conferir. Selecione um número."
                                   if rows else "Nenhum pedido a conferir."))

        def decide(created):
            chosen = listing.curselection()
            if not chosen:
                status.set("Selecione um número na lista.")
                return
            number, origin = rows[chosen[0]]
            name = Path(origin or "").name or "a origem"
            if created:
                question = (f"O pedido {number} aparece GRAVADO no WinThor?\n\n"
                            f"Ele será registrado como criado e {name} não será lançado de novo.")
            else:
                question = (f"O pedido {number} NÃO foi gravado no WinThor?\n\n"
                            "Confirme que ele não existe ou que foi cancelado (F9). "
                            f"{name} ficará liberado e a próxima execução criará um novo pedido.")
            if not messagebox.askyesno("Conferir pedido", question, icon="warning", parent=win):
                return
            try:
                message = reconcile(number, created)
            except Exception as exc:
                messagebox.showerror("Conferir pedido", str(exc), parent=win)
                message = None
            load(message)

        saved = ttk.Button(buttons, text="Foi gravado", command=lambda: decide(True))
        saved.pack(side="left")
        discarded = ttk.Button(buttons, text="Não foi gravado", command=lambda: decide(False))
        discarded.pack(side="left", padx=4)
        ttk.Button(buttons, text="Fechar", command=win.destroy).pack(side="right")
        load()
        win.grab_set()

    def details(self):
        try:
            messagebox.showinfo("Conexão WinThor", connection_details(), parent=self.root)
        except Exception as exc:
            messagebox.showerror("Conexão WinThor", str(exc), parent=self.root)

    def show(self, text):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def edit_routes(self):
        if not self.orders or self.running or self.reading:
            return
        win = tk.Toplevel(self.root)
        win.title("Configurar filiais por pedido")
        win.transient(self.root)
        win.grab_set()
        frame = ttk.Frame(win, padding=8)
        frame.pack(fill="both", expand=True)
        canvas = tk.Canvas(frame, highlightthickness=0)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(fill="both", expand=True)
        grid = ttk.Frame(canvas)
        canvas.create_window(0, 0, anchor="nw", window=grid)
        for col, name in enumerate(("Pedido / arquivo", "Filial que recebe", "Cliente 316", "Saída / NF")):
            ttk.Label(grid, text=name).grid(row=0, column=col, padx=5, sticky="w")
        fields = []
        for index, order in enumerate(self.orders, 1):
            label = f"{index}. {Path(order.source).name} · {order.reference or ('filial ' + order.branch)}"
            ttk.Label(grid, text=label, wraplength=250).grid(row=index, column=0, sticky="w", padx=5)
            receiving = tk.StringVar(win, order.receiving_branch or order.branch)
            shipping = tk.StringVar(win, order.shipping_branch)
            customer = tk.StringVar(win, order.recipient)
            receiving.trace_add("write", lambda *_, r=receiving, c=customer:
                                c.set(self.clients.get(r.get().strip().upper(), "Sem cadastro")))
            ttk.Entry(grid, textvariable=receiving, width=12).grid(row=index, column=1, padx=5, pady=2)
            ttk.Label(grid, textvariable=customer, width=13).grid(row=index, column=2, sticky="w", padx=5)
            ttk.Entry(grid, textvariable=shipping, width=12).grid(row=index, column=3, padx=5)
            fields.append((receiving, shipping, customer))
        grid.update_idletasks()
        canvas.configure(width=grid.winfo_reqwidth(), height=min(320, grid.winfo_reqheight()),
                         scrollregion=canvas.bbox("all"))

        def save():
            configured = []
            for index, (order, (receiving, shipping, _)) in enumerate(zip(self.orders, fields), 1):
                try:
                    configured.append(order.with_branches(receiving.get(), shipping.get(), self.clients))
                except ValueError as exc:
                    messagebox.showerror("Filiais do pedido", f"Pedido {index} · {Path(order.source).name}\n{exc}",
                                         parent=win)
                    return
            self.orders = configured
            self.status.set("Filiais salvas. Confira a fila antes de iniciar.")
            win.destroy()
            self.refresh()

        actions = ttk.Frame(win, padding=(8, 0, 8, 8))
        actions.pack(fill="x")
        ttk.Button(actions, text="Salvar", command=save).pack(side="right")
        ttk.Button(actions, text="Cancelar", command=win.destroy).pack(side="right", padx=5)

    def refresh(self):
        ready = bool(self.orders) and all(o.shipping_branch for o in self.orders)
        self.start.configure(state="normal" if ready and not self.running and not self.reading else "disabled")
        self.halt.configure(state="normal" if self.running else "disabled")
        state = "disabled" if self.running or self.reading else "normal"
        self.inspect_button.configure(state=state)
        self.pending_button.configure(state=state)
        self.created_button.configure(state=state)
        self.calibrate_button.configure(state=state)
        self.routes_button.configure(state=state if self.orders else "disabled")
        for w in (self.add, self.clear):
            w.configure(state=state)
        entries = []
        for index, o in enumerate(self.orders, 1):
            lines = [f"{index}/{len(self.orders)}  ·  {Path(o.source).name}  ·  {o.method}", f"Pedido de origem: {o.reference or 'planilha'}",
                     f"Filial do arquivo: {o.branch}  →  recebe: {o.receiving_branch or o.branch}",
                     f"Cliente 316: {o.recipient}  ·  Saída / NF: {o.shipping_branch or 'a configurar'}",
                     f"{len(o.items)} itens  ·  Início: {o.start}"]
            lines.extend(f"{i.product}   ×   {i.qty:f}" for i in o.items)
            if o.observation:
                lines.append(f"Obs. 2: {o.observation}")
            else:
                lines.append("Total / Obs.: sem preenchimento")
            lines.extend(f"{k} do PDF (para consulta): {v}" for k, v in o.source_notes.items())
            entries.append("\n".join(lines))
        self.show("\n\n".join(entries))

    def choose(self):
        result = filedialog.askopenfilenames(parent=self.root, title="Pedidos de venda",
                  initialdir=os.environ.get("WINTHOR316_ENTRADA"),
                  filetypes=[("Pedidos", "*.pdf *.xlsx *.csv"), ("Todos os arquivos", "*.*")])
        if not result:
            return
        paths = list(dict.fromkeys(self.paths + list(result)))
        if paths == self.paths:
            return
        self.reading = True
        self.status.set("Lendo documentos e conferindo produtos…")
        self.refresh()
        def work():
            try:
                self.events.put(("read", (paths, read_batch(paths, self.cfg))))
            except Exception as exc:
                self.events.put(("read_error", str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def reset(self):
        self.orders, self.paths = [], []
        self.status.set("Selecione os arquivos do lote.")
        self.refresh()

    def launch(self):
        bound = self.last_form
        if bound is None or bound.screen != "selecao":
            self.status.set("Aguarde o painel se fixar na tela Selecionar Cliente.")
            return
        orders = list(self.orders)
        if not orders or any(not o.shipping_branch for o in orders):
            self.status.set("Configure as filiais de cada pedido.")
            return
        self.running = True
        self.queue_progress = ""
        self.root.attributes("-topmost", False)
        self.stop.clear()
        self.status.set("Localizando a seleção de cliente da 316…")
        self.refresh()
        def work():
            try:
                report = run_batch(orders, "", "", self.cfg, self.stop,
                                   lambda r: self.events.put(("log", r)), bound=bound)
                self.events.put(("finished", report))
            except Exception as exc:
                self.events.put(("failure", str(exc)))
        threading.Thread(target=work, daemon=False).start()

    def cancel(self):
        self.stop.set()
        self.status.set("Parada solicitada…")

    def close(self):
        if self.running:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()

    def poll(self):
        while not self.events.empty():
            kind, data = self.events.get_nowait()
            if kind in ("scan", "scan_error"):
                if kind == "scan":
                    self.display_scan(data)
                else:
                    self.scan_state.set(f"Detecção: {data}")
                    self.dock_status.set(f"Detecção: {data}")
                # Durante o lote a detecção é espaçada: o executor já acompanha a janela.
                self.root.after(2000 if self.running else 650, self.dock)
                continue
            if kind == "log":
                if data["evento"] == "escala da janela" and data.get("aviso"):
                    self.status.set(data["aviso"])
                    continue
                if data["evento"] == "pedido na fila":
                    self.queue_progress = f"{data['indice_pedido']}/{data['total_pedidos']} · "
                stage = ("Aguardando " + data["etapa"] if data["evento"] == "aguardando"
                         else f"{data['evento']}  {data.get('produto', '')}  {data.get('numero', '')}")
                self.status.set(self.queue_progress + stage.strip())
            elif kind == "diagnostico":
                self.reading = False
                messagebox.showinfo("Verificação dos controles", data, parent=self.root)
            elif kind == "read":
                previous = {o.identity(): o for o in self.orders if o.shipping_branch}
                self.paths, orders = data
                self.orders = []
                for order in orders:
                    old = previous.get(order.identity())
                    if old:
                        order = replace(order, receiving_branch=old.receiving_branch, recipient=old.recipient,
                                        shipping_branch=old.shipping_branch)
                    self.orders.append(order)
                self.reading = False
                self.status.set(f"{len(self.orders)} pedido(s) na fila. Confira as filiais de cada pedido.")
            elif kind == "read_error":
                self.reading = False
                self.status.set(f"Falha ao adicionar. {len(self.orders)} pedido(s) na fila.")
                messagebox.showerror("Leitura do arquivo", data, parent=self.root)
            elif kind in ("finished", "failure"):
                self.running = False
                self.root.attributes("-topmost", True)
                if kind == "finished":
                    lines = [f"Pedidos criados: {', '.join(data['criados']) or 'nenhum'}"]
                    for key, label in [("ja_criados", "Já criados"), ("a_conferir", "Verificar gravação na 316")]:
                        if data[key]:
                            lines.append(f"{label}: {', '.join(data[key])}")
                    if data["a_conferir"]:
                        lines.append("Depois de consultar o número no WinThor, use "
                                     "\"Conferir pedidos pendentes…\" no painel.")
                    if data["erro"]:
                        lines.append(data["erro"])
                    if data.get("aviso"):
                        lines.append(data["aviso"])
                    lines.append(f"Log: {data['log']}")
                    info = "\n\n".join(lines)
                    self.status.set(lines[0])
                else:
                    info = data
                    self.status.set("Execução interrompida.")
                messagebox.showinfo("Resultado do lote", info, parent=self.root)
                if self.closing:
                    self.root.destroy()
                    return
            if kind != "log":
                self.refresh()
        self.root.after(90, self.poll)

    def dock(self):
        def scan():
            try:
                self.events.put(("scan", survey(cfg=self.cfg)))
            except Exception as exc:
                self.events.put(("scan_error", str(exc)))
        threading.Thread(target=scan, daemon=True).start()

    def display_scan(self, result):
        try:
            detected, routines, forms, clients = result
            form = forms[0] if forms else None
            h = form.hwnd if form else None
            labels = [f"{k} · {v}" if not v.lstrip().startswith(k) else v
                      for k, v in sorted(routines.items(), key=lambda row: int(row[0]))]
            if tuple(labels) != self.routines.get(0, "end"):
                self.routines.delete(0, "end")
                for label in labels:
                    self.routines.insert("end", label)
            if not h and not self.running:
                self.body.grid_remove()
                self.scanner.grid()
                self.scan_state.set("AppController detectado. Conecte-se ao WinThor e abra a rotina 316." if clients
                                    else "WinThor detectado. Abra a rotina 316 para iniciar."
                                    if detected else "Aguardando abertura do WinThor.")
                if self.last_form or self.last_box is None:
                    self.root.geometry(f"{WIDTH}x270")
                    self.last_box = ("espera",)
            else:
                self.scanner.grid_remove()
                self.body.grid(row=1, column=0, sticky="nsew")
            if h:
                import win32gui as g
                box = None if g.IsIconic(h) else position(
                    h, move_form=not self.running and (not self.last_form or h != self.last_form.hwnd),
                    rect=form.rect if form.embedded else None)
                if box:
                    x, y, height = box
                    # SetWindowPos com coordenadas absolutas também aceita monitores à esquerda.
                    import win32con as c
                    handle = g.GetAncestor(self.root.winfo_id(), 2)
                    if self.last_box != box or g.GetWindowRect(handle) != (x, y, x+WIDTH, y+height):
                        flags = c.SWP_NOACTIVATE | (c.SWP_NOZORDER if self.running else 0)
                        g.SetWindowPos(handle, c.HWND_TOPMOST, x, y, WIDTH, height, flags)
                    self.last_box = box
                if not box and (not self.last_form or h != self.last_form.hwnd):
                    self.root.geometry(f"{WIDTH}x640")
                self.dock_status.set((("GraphOn · " if form.cloud else "") + "Rotinas: " + ", ".join(sorted(routines, key=int)) + " · painel 316")
                                     if box else ("316 em primeiro plano durante o pedido." if self.running else
                                                  "Restaure a 316 e libere espaço ao lado."))
            else:
                self.dock_status.set("Aguardando rotina 316")
            self.last_form = form
        except Exception as exc:
            self.dock_status.set(f"Painel: {exc}")
            self.scan_state.set(f"Detecção: {exc}")


ICON = Path(__file__).resolve().parent / "windows" / "robo.ico"


def apply_icon(root):
    """Ícone do robô na janela, nas janelas filhas e na barra de tarefas."""
    if sys.platform != "win32" or not ICON.is_file():
        return
    try:
        # O .ico traz 16 a 256 px: o Windows escolhe o tamanho da barra de título e da barra de tarefas.
        root.iconbitmap(default=str(ICON))
    except tk.TclError:
        pass


if __name__ == "__main__":
    if sys.platform == "win32":
        dpi_aware()
        try:
            import ctypes
            # Antes da primeira janela: separa o painel do grupo do pythonw.exe na barra de tarefas.
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Robo316.PedidoAutomatico")
        except (AttributeError, OSError):
            pass
        try:
            import psutil
            # O WinThor e o AppController têm prioridade sobre as leituras do robô
            # (máquinas virtuais com poucos núcleos travavam a 316).
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        except Exception:
            pass
    root = tk.Tk()
    apply_icon(root)
    if sys.platform != "win32":
        root.withdraw()
        messagebox.showerror("WinThor 316", "Use o painel no Windows. A prévia por linha de comando é multiplataforma.")
    else:
        try:
            Panel(root)
        except Exception as exc:
            root.withdraw()
            messagebox.showerror("Abertura do painel", str(exc))
        else:
            root.mainloop()
