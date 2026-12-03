"""Conferência de uma linha visível da grade de produtos da rotina 316."""
import re
from decimal import Decimal

from PIL import Image, ImageOps
from ocr import recognize


def contains_item(image, index, product, quantity, cfg, scale=1.0):
    # A captura começa na coluna indicadora, à esquerda de Seq. As bordas
    # reais, inclusive as da linha selecionada, delimitam cada célula.
    # scale: janela ampliada pelo Windows; as bordas ficam suavizadas.
    S = lambda v: round(v*scale)
    smooth = abs(scale-1) > 0.02
    same, contrast = (14, 12) if smooth else (0, 20)
    gray = image.convert("L")
    w, h = gray.size
    pixels = gray.load()
    separators = []
    for y in range(h):
        row = gray.crop((0, y, w, y+1)).histogram()
        if max(row[75:208]) >= w * 0.85:
            if separators and separators[-1] == y-1:
                separators[-1] = y
            else:
                separators.append(y)

    def cell(left, right, top, bottom):
        # Ampliada, a borda suavizada ocupa um pixel a mais de cada lado.
        part = gray.crop((left+2, top+2, right-1, bottom-1)) if smooth else gray.crop((left+1, top+1, right, bottom))
        background = part.getpixel((0, 0))
        mask = part.point(lambda v: 255 if abs(v-background) > 50 else 0)
        bounds = mask.getbbox()
        if not bounds:
            return ""
        ink = ImageOps.autocontrast(part)
        if background < 128:
            ink = ImageOps.invert(ink)
        line = ImageOps.expand(ink.crop(bounds), border=4, fill=255)
        enlarged = line.resize((round(line.width*4/scale), round(line.height*4/scale)), Image.Resampling.LANCZOS)
        return recognize(enlarged, cfg, layout=7).strip()

    for top, bottom in zip(separators, separators[1:]):
        if not S(14) <= bottom-top <= S(24):
            continue
        # O perfil cobre Seq, Cód e Qtde nas posições do layout da 316.
        # Cada borda deve ser contínua na mesma faixa vertical.
        borders = []
        for near in (S(12), S(34), S(74), S(488), S(551)):
            candidates = [x for x in range(max(0,near-S(6)), min(w,near+S(7)))
                          if 75 <= pixels[x,top+2] <= 225 and
                          all(abs(pixels[x,y]-pixels[x,top+2]) <= same for y in range(top+3,bottom-(1 if smooth else 0)))
                          and abs(pixels[x,top+2]-pixels[min(x+1,w-1),top+2]) > contrast]
            if not candidates:
                break
            borders.append(min(candidates, key=lambda x: abs(x-near)))
        if len(borders) != 5:
            continue
        seq, code, desc, qty, price = borders
        if cell(seq, code, top, bottom) != str(index):
            continue
        if cell(code, desc, top, bottom) != product:
            continue
        value = cell(qty, price, top, bottom)
        # Ampliada, a vírgula das seis casas decimais pode ser lida como ponto.
        if re.fullmatch(r"[0-9]+(?:,[0-9]+)?", value) and Decimal(value.replace(",", ".")) == quantity:
            return True
        if smooth and re.fullmatch(r"[0-9]+\.[0-9]{6}", value) and Decimal(value) == quantity:
            return True
    return False
