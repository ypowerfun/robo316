"""Reabre o script com o Python do aplicativo (runtime\\python.exe).

Ao abrir um .py pelo Explorer ou digitando o nome no prompt, o Windows usa o Python
associado ao computador, que pode não ter as bibliotecas do robô. Os scripts do
aplicativo chamam ensure() antes dos demais imports para continuar no runtime.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def ensure():
    runtime = ROOT / "runtime" / "python.exe"
    if sys.platform != "win32" or not runtime.is_file() or os.environ.get("ROBO316_RUNTIME"):
        return
    try:
        if Path(sys.executable).resolve().parent == runtime.parent.resolve():
            return
    except OSError:
        return
    env = dict(os.environ, ROBO316_RUNTIME="1",
               TCL_LIBRARY=str(ROOT / "runtime/tcl/tcl8.6"), TK_LIBRARY=str(ROOT / "runtime/tcl/tk8.6"))
    script = str(Path(sys.argv[0]).resolve())
    sys.exit(subprocess.call([str(runtime), "-E", "-s", script, *sys.argv[1:]], env=env))
