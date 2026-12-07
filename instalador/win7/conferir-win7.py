"""Confere a instalação no Windows 7 e mostra o resultado em uma janela.

Executado pelo instalador para Windows 7 e pelo atalho "Verificar instalação".
"""
import ctypes
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "instalador"))
sys.path.insert(0, str(ROOT))
TITLE = "Pedido Automático 316 (Windows 7)"


def main():
    try:
        from verificar import check
        report = check()
    except Exception as exc:  # Mostrar a falha em vez de fechar sem aviso.
        report = {"completo": False, "avisos": [], "pacotes_faltando": [], "tkinter": "", "ocr": "",
                  "python": sys.version.split()[0], "erro": str(exc)}
    (ROOT / "instalacao.log").open("a", encoding="utf-8").write(json.dumps(report, ensure_ascii=False) + "\n")
    lines = []
    if report.get("erro"):
        lines.append(f"Falha na verificação: {report['erro']}")
    if report["pacotes_faltando"]:
        lines.append("Bibliotecas faltando: " + ", ".join(report["pacotes_faltando"]))
    if report.get("tkinter") not in ("ok", ""):
        lines.append(f"tkinter: {report['tkinter']}")
    if not str(report.get("ocr", "")).startswith("ok"):
        lines.append(f"OCR: {report.get('ocr')}")
    lines += [f"Atenção: {warning}" for warning in report.get("avisos", [])]
    if report["completo"]:
        text = f"Instalação verificada: Python {report['python']}, bibliotecas e OCR prontos."
        if lines:
            text += "\n\n" + "\n".join(lines)
        icon = 48 if lines else 64
    else:
        text = ("Ainda falta um componente:\n\n" + "\n".join(lines) +
                "\n\nReinstale com o instalador para Windows 7. O detalhe fica em instalacao.log.")
        icon = 16
    if "--silencioso" not in sys.argv or not report["completo"] or report.get("avisos"):
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, icon)
    return 0 if report["completo"] else 1


if __name__ == "__main__":
    sys.exit(main())
