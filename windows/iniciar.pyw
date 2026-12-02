import ctypes
import os
from pathlib import Path
import runpy
import sys
import traceback

root = Path(__file__).resolve().parents[1]
try:
    os.environ["TCL_LIBRARY"] = str(root / "runtime/tcl/tcl8.6")
    os.environ["TK_LIBRARY"] = str(root / "runtime/tcl/tk8.6")
    sys.path.insert(0, str(root))
    runpy.run_path(str(root / "app.py"), run_name="__main__")
except Exception:
    error = traceback.format_exc()
    try:
        (root / "falha-abertura.log").write_text(error, encoding="utf-8")
    finally:
        ctypes.windll.user32.MessageBoxW(None, error, "Falha ao abrir o painel 316", 16)
