import ctypes
import os
from pathlib import Path
import runpy
import subprocess
import sys
import traceback

root = Path(__file__).resolve().parents[1]
TITLE = "Pedido Automático 316"
try:
    os.environ["TCL_LIBRARY"] = str(root / "runtime/tcl/tcl8.6")
    os.environ["TK_LIBRARY"] = str(root / "runtime/tcl/tk8.6")
    sys.path.insert(0, str(root))
    runpy.run_path(str(root / "app.py"), run_name="__main__")
except ImportError:
    error = traceback.format_exc()
    (root / "falha-abertura.log").write_text(error, encoding="utf-8")
    checker = root / "instalador/verificar-instalacao.ps1"
    if sys.getwindowsversion()[:2] == (6, 1):
        # Windows 7: tudo vem no instalador próprio; o verificador do PowerShell é do Windows 10/11.
        ctypes.windll.user32.MessageBoxW(
            None, f"Falta um componente do aplicativo:\n\n{error.strip().splitlines()[-1]}\n\n"
                  "Reinstale com o instalador para Windows 7.", TITLE, 16)
        checker = None
    message = (f"Falta um componente do aplicativo:\n\n{error.strip().splitlines()[-1]}\n\n"
               "Verificar e instalar as dependências agora? É necessário acesso à internet.")
    # 4 = Sim/Não, 32 = pergunta; 6 = Sim.
    if checker is None:
        pass
    elif checker.is_file() and ctypes.windll.user32.MessageBoxW(None, message, TITLE, 4 | 32) == 6:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(checker)],
                         cwd=str(root))
    elif checker is not None and not checker.is_file():
        ctypes.windll.user32.MessageBoxW(None, error, "Falha ao abrir o painel 316", 16)
except Exception:
    error = traceback.format_exc()
    try:
        (root / "falha-abertura.log").write_text(error, encoding="utf-8")
    finally:
        ctypes.windll.user32.MessageBoxW(None, error, "Falha ao abrir o painel 316", 16)
