"""Confere se esta instalação tem tudo para abrir o painel e executar o lote.

Imprime um JSON com o que falta e termina com código 0 (completo) ou 1 (falta algo).
Usado por verificar-instalacao.ps1 e pelo lançador quando o painel não abre.
"""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Módulo importado → pacote pip que o fornece.
MODULES = {
    "openpyxl": "openpyxl>=3.1,<4",
    "pdfplumber": "pdfplumber>=0.11,<0.12",
    "pypdfium2": "pypdfium2>=4.30,<6",
    "PIL": "Pillow>=10.4,<14",
    "win32gui": "pywin32>=306",
    "win32process": "pywin32>=306",
    "psutil": "psutil>=5.9,<8",
    "comtypes": "comtypes>=1.4,<2",
}


def windows7():
    return sys.platform == "win32" and sys.getwindowsversion()[:2] == (6, 1)


def check():
    result = {"python": sys.version.split()[0], "executavel": sys.executable,
              "pacotes_faltando": [], "tkinter": "", "ocr": "", "avisos": []}
    # Windows 7 usa o Python 3.8 do instalador próprio (instalador\win7).
    expected = (3, 8) if windows7() else (3, 12)
    if sys.version_info[:2] != expected or sys.maxsize <= 2**32:
        result["avisos"].append(f"Python {result['python']}: o aplicativo usa Python "
                                f"{expected[0]}.{expected[1]} de 64 bits neste Windows.")
    for module, package in MODULES.items():
        if sys.platform != "win32" and module in ("win32gui", "win32process", "comtypes", "psutil"):
            continue
        try:
            importlib.import_module(module)
        except Exception:
            if package not in result["pacotes_faltando"]:
                result["pacotes_faltando"].append(package)
    try:
        import tkinter
        tkinter.Tcl().eval("info patchlevel")
        result["tkinter"] = "ok"
    except Exception as exc:
        result["tkinter"] = f"faltando: {exc}"
    try:
        from input_reader import settings
        cfg = settings()
    except Exception as exc:
        cfg = {"idioma_ocr": "eng", "tesseract": "tesseract"}
        result["avisos"].append(f"config.json: {exc}")
    result["ocr"] = ocr_status(cfg)
    base = cfg.get("base_clientes")
    if base and not (ROOT / base).is_file() and not Path(base).is_file():
        result["avisos"].append(f"Base de clientes não encontrada: {base}. Copie o arquivo para essa pasta.")
    result["completo"] = (not result["pacotes_faltando"] and result["tkinter"] == "ok"
                          and result["ocr"].startswith("ok"))
    return result


def ocr_status(cfg):
    import subprocess
    from ocr import ROOT as APP, tesseract_executable, tesserocr_api
    language = cfg.get("idioma_ocr", "eng")
    if (APP / "runtime/tessdata" / f"{language}.traineddata").is_file() and tesserocr_api():
        return "ok: tesserocr com runtime/tessdata"
    executable = tesseract_executable(cfg)
    try:
        listed = subprocess.run([executable, "--list-langs"], capture_output=True, timeout=30,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return "faltando: Tesseract OCR não encontrado"
    languages = (listed.stdout + listed.stderr).decode(errors="replace").split()
    if language not in languages:
        return f"faltando: idioma {language} no Tesseract ({executable})"
    return f"ok: {executable}"


if __name__ == "__main__":
    report = check()
    print(json.dumps(report, ensure_ascii=False))
    sys.exit(0 if report["completo"] else 1)
