"""Conferência de uma linha visível da grade de produtos da rotina 316."""
import re
from decimal import Decimal

from PIL import Image, ImageOps
from ocr import recognize


def contains_item(image, index, product, quantity, cfg):
    # A captura começa na coluna indicadora, à esquerda de Seq. As bordas
    # reais, inclusive as da linha selecionada, delimitam cada célula.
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
        part = gray.crop((left+1, top+1, right, bottom))
        background = part.getpixel((0, 0))
        mask = part.point(lambda v: 255 if abs(v-background) > 50 else 0)
        bounds = mask.getbbox()
        if not bounds:
            return ""
        ink = ImageOps.autocontrast(part)
        if background < 128:
            ink = ImageOps.invert(ink)
        line = ImageOps.expand(ink.crop(bounds), border=4, fill=255)
        enlarged = line.resize((line.width*4, line.height*4), Image.Resampling.LANCZOS)
        return recognize(enlarged, cfg, layout=7).strip()

    for top, bottom in zip(separators, separators[1:]):
        if not 14 <= bottom-top <= 24:
            continue
        # O perfil cobre Seq, Cód e Qtde nas posições do layout da 316.
        # Cada borda deve ser contínua na mesma faixa vertical.
        borders = []
        for near in (12, 34, 74, 488, 551):
            candidates = [x for x in range(max(0,near-6), min(w,near+7))
                          if 75 <= pixels[x,top+2] <= 225 and
                          all(pixels[x,y] == pixels[x,top+2] for y in range(top+3,bottom))
                          and abs(pixels[x,top+2]-pixels[min(x+1,w-1),top+2]) > 20]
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
        if re.fullmatch(r"[0-9]+(?:,[0-9]+)?", value) and Decimal(value.replace(",", ".")) == quantity:
            return True
    return False
