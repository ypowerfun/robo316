import io
import shutil
import subprocess
from pathlib import Path
import os


ROOT = Path(__file__).resolve().parent
# O Tesseract usa por padrão todos os núcleos com espera ativa (OpenMP). Em máquinas
# virtuais com poucos núcleos, as leituras repetidas tiravam o processador do
# AppController e o WinThor parava de responder. Uma thread por leitura basta.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
BELOW_NORMAL = 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS


def tesserocr_api():
    """PyTessBaseAPI quando o pacote e o modelo do runtime estão presentes; senão None."""
    try:
        from tesserocr import PyTessBaseAPI
    except ImportError:
        return None
    return PyTessBaseAPI


def tesseract_executable(config):
    """Executável do Tesseract: config.json, PATH, pasta do aplicativo ou Arquivos de Programas."""
    executable = config.get("tesseract") or "tesseract"
    if executable != "tesseract" or shutil.which(executable):
        return executable
    candidates = [ROOT / "runtime/Tesseract-OCR/tesseract.exe"]
    for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            candidates += [Path(base) / "Tesseract-OCR/tesseract.exe", Path(base) / "Programs/Tesseract-OCR/tesseract.exe"]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return executable  # Sem Tesseract: o erro de execução orienta a instalação.


def recognize(image, config, layout=6, timeout=30, *, tsv=False, whitelist=None):
    model_dir = ROOT / "runtime/tessdata"
    PyTessBaseAPI = tesserocr_api() if (model_dir / (config["idioma_ocr"] + ".traineddata")).is_file() else None
    if PyTessBaseAPI:
        with PyTessBaseAPI(path=str(model_dir), lang=config["idioma_ocr"], psm=layout) as api:
            if whitelist:
                api.SetVariable("tessedit_char_whitelist", whitelist)
            api.SetImage(image)
            if not tsv:
                return api.GetUTF8Text().strip()
            result = api.GetTSVText(0)
            header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
            return result if result.startswith("level\t") else header + "\n" + result
    executable = tesseract_executable(config)
    data = io.BytesIO()
    image.save(data, format="PNG")
    try:
        result = subprocess.run(
            [executable, "stdin", "stdout", "-l", config["idioma_ocr"], "--psm", str(layout)]
            + (["-c", "tessedit_char_whitelist=" + whitelist] if whitelist else []) + (["tsv"] if tsv else []),
            input=data.getvalue(), capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | (BELOW_NORMAL if os.name == "nt" else 0),
            env=dict(os.environ, OMP_THREAD_LIMIT="1"),
        )
    except FileNotFoundError as exc:
        raise ValueError("Instale o Tesseract OCR ou informe o caminho do executável em config.json.") from exc
    if result.returncode:
        raise ValueError("Falha no OCR: " + result.stderr.decode(errors="replace")[-500:])
    return result.stdout.decode("utf-8").strip()
