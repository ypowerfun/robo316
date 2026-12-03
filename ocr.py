import io
import shutil
import subprocess
from pathlib import Path
import os


def recognize(image, config, layout=6, timeout=30, *, tsv=False, whitelist=None):
    model_dir = Path(__file__).resolve().parent / "runtime/tessdata"
    if (model_dir / (config["idioma_ocr"] + ".traineddata")).is_file():
        from tesserocr import PyTessBaseAPI
        with PyTessBaseAPI(path=str(model_dir), lang=config["idioma_ocr"], psm=layout) as api:
            if whitelist:
                api.SetVariable("tessedit_char_whitelist", whitelist)
            api.SetImage(image)
            if not tsv:
                return api.GetUTF8Text().strip()
            result = api.GetTSVText(0)
            header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
            return result if result.startswith("level\t") else header + "\n" + result
    executable = config["tesseract"]
    if executable == "tesseract" and not shutil.which(executable):
        executable = str(Path(os.environ.get("ProgramFiles", "")) / "Tesseract-OCR/tesseract.exe")
    data = io.BytesIO()
    image.save(data, format="PNG")
    try:
        result = subprocess.run(
            [executable, "stdin", "stdout", "-l", config["idioma_ocr"], "--psm", str(layout)]
            + (["-c", "tessedit_char_whitelist=" + whitelist] if whitelist else []) + (["tsv"] if tsv else []),
            input=data.getvalue(), capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError as exc:
        raise ValueError("Instale o Tesseract OCR ou informe o caminho do executável em config.json.") from exc
    if result.returncode:
        raise ValueError("Falha no OCR: " + result.stderr.decode(errors="replace")[-500:])
    return result.stdout.decode("utf-8").strip()
