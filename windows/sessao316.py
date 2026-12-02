"""Inicia um segundo desktop no mesmo PC para os cliques do GraphOn."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
GUEST_BASE = r"C:\Robo316Base"
GUEST_LOG = r"C:\Historico316"
GUEST_INPUT = r"C:\Entrada316"
GUEST_SETUP = r"C:\InstaladorGraphOn"


def sandbox_xml(base, entrada, historico, instalador):
    cfg = ET.Element("Configuration")
    ET.SubElement(cfg, "Networking").text = "Enable"
    folders = ET.SubElement(cfg, "MappedFolders")
    for host, destino, ro in ((base, GUEST_BASE, True), (entrada, GUEST_INPUT, True),
                              (historico, GUEST_LOG, False), (instalador, GUEST_SETUP, True)):
        node = ET.SubElement(folders, "MappedFolder")
        ET.SubElement(node, "HostFolder").text = str(host)
        ET.SubElement(node, "SandboxFolder").text = destino
        ET.SubElement(node, "ReadOnly").text = str(ro).lower()
    logon = ET.SubElement(cfg, "LogonCommand")
    ET.SubElement(logon, "Command").text = (
        GUEST_BASE + r"\runtime\pythonw.exe -E -s " + GUEST_BASE + r"\windows\sessao316.py guest")
    return ET.tostring(cfg, encoding="utf-8", xml_declaration=True)


def open_sandbox():
    from tkinter import filedialog, messagebox
    sandbox = Path(os.environ["WINDIR"]) / "System32/WindowsSandbox.exe"
    if not sandbox.is_file():
        raise ValueError("No Pro ou Enterprise, habilite Área Restrita do Windows em Recursos do Windows "
                         "e reinicie o PC. No Home Single Language, use a opção Máquina virtual.")
    if not (BASE / "runtime/pythonw.exe").is_file():
        raise ValueError("Extraia o pacote Windows completo antes de abrir a sessão.")
    if BASE in (Path.home(), Path.home() / "Downloads", Path(BASE.anchor)):
        raise ValueError("Mova o aplicativo para uma pasta própria antes de compartilhá-la com a sessão.")
    data = BASE / "execucoes"
    entrada = BASE / "entrada316"
    setup = BASE / "instalador-graphon"
    for folder in (data, entrada, setup):
        folder.mkdir(exist_ok=True)
    if not any(f.suffix.lower() in (".exe", ".msi") for f in setup.iterdir()):
        selected = filedialog.askopenfilename(title="Selecione o instalador oficial do GraphOn AppController",
                                               filetypes=[("Instalador do GraphOn", "*.exe *.msi")])
        if not selected:
            return
        shutil.copy2(selected, setup)
    (data / "entrada-sandbox.txt").write_text(str(entrada), encoding="utf-8")
    xml = sandbox_xml(BASE, entrada, data, setup)
    with tempfile.NamedTemporaryFile(suffix=".wsb", delete=False) as config:
        config.write(xml)
    os.startfile(entrada)
    messagebox.showinfo("Área Restrita", f"Coloque os pedidos novos nesta pasta:\n{entrada}\n\n"
                        "Na Área Restrita, instale o GraphOn quando solicitado, conecte-se e abra a 316. "
                        "Os registros do lote ficam na pasta execucoes do robô.")
    subprocess.Popen([str(sandbox), config.name])


def inside_virtualbox():
    import winreg
    bios = r"HARDWARE\DESCRIPTION\System\BIOS"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, bios) as key:
        model = winreg.QueryValueEx(key, "SystemProductName")[0]
    return "virtualbox" in str(model).casefold()


def guest(*, sandbox):
    from tkinter import filedialog, messagebox
    if not sandbox and not inside_virtualbox():
        raise ValueError("Abra este atalho dentro da máquina VirtualBox preparada para o robô. "
                         "No Windows principal, use Abrir sessao separada.cmd.")
    if sandbox and not (Path(GUEST_LOG) / "entrada-sandbox.txt").is_file():
        raise ValueError("A pasta de histórico compartilhada da Área Restrita está indisponível.")
    def find_client():
        candidates = [Path(os.environ[key]) / "GraphOn/AppController/AppController.exe"
                      for key in ("ProgramFiles(x86)", "ProgramFiles") if key in os.environ]
        return next((p for p in candidates if p.is_file()), None)
    client = find_client()
    if not client:
        if not sandbox:
            raise ValueError("Instale o GraphOn AppController dentro da máquina virtual e abra novamente este atalho.")
        installer = filedialog.askopenfilename(initialdir=GUEST_SETUP, title="Instalar o GraphOn nesta sessão",
                                              filetypes=[("Instalador do GraphOn", "*.exe *.msi")])
        if not installer:
            return
        # Alguns instaladores abrem outro processo e retornam antes de terminar.
        os.startfile(installer)
        if not messagebox.askokcancel("GraphOn", "Conclua a instalação do GraphOn nesta sessão e clique em OK."):
            return
        client = find_client()
        if not client:
            client = filedialog.askopenfilename(title="Localize o AppController instalado nesta sessão",
                                                filetypes=[("Cliente GraphOn", "AppController.exe")])
            if not client:
                return
    if sandbox:
        os.environ["WINTHOR316_EXECUCOES"] = GUEST_LOG
        os.environ["WINTHOR316_ENTRADA"] = GUEST_INPUT
    config_path = Path(GUEST_LOG) / "entrada-sandbox.txt"
    if sandbox and config_path.is_file():
        os.environ["WINTHOR316_ENTRADA_HOST"] = config_path.read_text(encoding="utf-8")
    os.environ["WINTHOR316_SESSAO"] = "sandbox" if sandbox else "vm"
    with (BASE / "config.json").open(encoding="utf-8") as stream:
        server = json.load(stream).get("servidor_graphon")
    if not server:
        raise ValueError("Informe servidor_graphon em config.json para usar este atalho.")
    subprocess.Popen([str(client), "-h", server, "-c"], cwd=Path(client).parent)
    subprocess.Popen([str(BASE / "Pedido Automatico 316.exe")], cwd=BASE)


def open_vm():
    from tkinter import messagebox, ttk
    pf = Path(os.environ["ProgramFiles"])
    vbox = shutil.which("VBoxManage.exe") or pf / "Oracle/VirtualBox/VBoxManage.exe"
    if not Path(vbox).is_file():
        raise ValueError("Para usar o mesmo PC com Windows Home, instale o VirtualBox e prepare uma VM "
                         "Windows com GraphOn e o robô. Consulte SESSAO-WINDOWS.txt na pasta do aplicativo.")
    def machines(*args):
        proc = subprocess.run([vbox, "list", *args], capture_output=True, encoding="utf-8",
                              errors="replace", check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return {name: uuid for name, uuid in re.findall(r'^"(.*)"\s+\{([\w-]+)\}$', proc.stdout, re.M)}
    vms = machines("vms")
    if not vms:
        raise ValueError("Crie uma máquina Windows no VirtualBox, instale o GraphOn e copie o pacote do robô "
                         "para dentro dela. Consulte SESSAO-WINDOWS.txt.")
    choice = tk.Toplevel(root)
    choice.title("Abrir máquina virtual do robô")
    ttk.Label(choice, text="Máquina Windows com o GraphOn e o robô").pack(padx=18, pady=8)
    names = ttk.Combobox(choice, values=list(vms), state="readonly", width=40)
    names.current(0)
    names.pack(padx=18)
    def start():
        try:
            if vms[names.get()] in machines("runningvms").values():
                messagebox.showinfo("Máquina já ligada", "Abra a janela desta máquina pelo VirtualBox.")
            else:
                subprocess.run([vbox, "startvm", vms[names.get()], "--type", "gui"], check=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            choice.destroy()
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror("VirtualBox", str(exc))
    ttk.Button(choice, text="Abrir máquina", command=start).pack(pady=12)
    root.wait_window(choice)


def main():
    from tkinter import messagebox, ttk
    def run(action):
        try:
            action()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            messagebox.showerror("Sessão do robô", str(exc))
    if sys.argv[1:] in (["guest"], ["vm"]):
        root.withdraw()
        run(lambda: guest(sandbox=sys.argv[1] == "guest"))
        return
    root.title("Pedido 316 em outro desktop")
    box = ttk.Frame(root, padding=16)
    box.pack()
    ttk.Label(box, text="Onde abrir o WinThor e o robô?").pack(pady=5)
    for label, action in (("Máquina virtual · Windows Home, Pro ou Enterprise", open_vm),
                          ("Área Restrita · Windows Pro ou Enterprise", open_sandbox)):
        ttk.Button(box, text=label, command=lambda f=action: run(f)).pack(fill="x", pady=5)
    root.mainloop()


if __name__ == "__main__":
    os.environ["TCL_LIBRARY"] = str(BASE / "runtime/tcl/tcl8.6")
    os.environ["TK_LIBRARY"] = str(BASE / "runtime/tcl/tk8.6")
    import tkinter as tk
    root = tk.Tk()
    main()
