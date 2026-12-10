"""Filial, Filial NF e Tipo de venda lidos por OCR na sessão GraphOn (recortes da 316 real)."""
import shutil
import unittest
from pathlib import Path

from PIL import Image

from detector import glyph_text, short_code_ocr, workflow
from input_reader import ROOT, settings

FIXTURES = Path(__file__).with_name("fixtures")
OCR = shutil.which("tesseract") or (ROOT / "runtime/tessdata/eng.traineddata").exists()
ORIGIN = (200, 58)  # Posição do recorte na janela do cabeçalho.


def field(image, name, dx=0, dy=0):
    l, t, r, b = workflow()["telas"]["cabecalho"]["campos"][name]
    ox, oy = ORIGIN
    return image.crop((l-ox+dx, t-oy+dy, r-ox+dx, b-oy+dy))


@unittest.skipUnless(OCR, "OCR indisponível")
class CodigosDoCabecalho(unittest.TestCase):
    def test_filial_12_nao_e_lida_como_fiz(self):
        # A leitura antiga devolvia "fiz": o robô digitava 12 e esperava a
        # atualização do campo até a rotina perder o foco.
        cfg = settings()
        with Image.open(FIXTURES/"cabecalho_codigos_graphon.png") as image:
            image = image.convert("RGB")
            expected = {"filial": "12", "filial_nf": "2U", "tipo_venda": "10"}
            for name, value in expected.items():
                for dx, dy in ((0, 0), (1, 1), (-2, -2), (2, -1)):
                    with self.subTest(field=name, offset=(dx, dy)):
                        self.assertEqual(short_code_ocr(field(image, name, dx, dy), name, cfg), value)

    def test_texto_cinza_de_campo_desabilitado(self):
        cfg = settings()
        with Image.open(FIXTURES/"cabecalho_codigos_cinza.png") as image:
            image = image.convert("RGB")
            for name, value in {"filial": "36", "filial_nf": "36", "tipo_venda": "10"}.items():
                with self.subTest(field=name):
                    self.assertEqual(short_code_ocr(field(image, name), name, cfg), value)

    def test_filial_de_um_digito_com_o_cursor_depois(self):
        # Filial "1": o cursor de edição logo após o dígito cai na metade esquerda do campo e
        # era tomado pela moldura esquerda. A leitura saía vazia e o robô esperava a Filial NF.
        from PIL import ImageDraw
        cfg = settings()
        with Image.open(FIXTURES/"cabecalho_codigos_graphon.png") as image:
            image = image.convert("RGB")
        l, t = (v-o for v, o in zip(workflow()["telas"]["cabecalho"]["campos"]["filial"][:2], ORIGIN))
        for caret in (None, 0, 1, 2):
            one = image.copy()
            draw = ImageDraw.Draw(one)
            draw.rectangle((l+10, t+8, l+17, t+15), fill="white")  # apaga o "2" de "12"
            if caret is not None:
                draw.line((l+9+caret, t+5, l+9+caret, t+17), fill="black")
            for name in ("filial", "filial_nf"):
                for dx, dy in ((0, 0), (1, 1), (-2, -2), (2, -1)):
                    with self.subTest(field=name, caret=caret, offset=(dx, dy)):
                        self.assertEqual(short_code_ocr(field(one, "filial", dx, dy), name, cfg), "1")

    def test_campo_vazio(self):
        blank = Image.new("RGB", (22, 19), "white")
        self.assertEqual(short_code_ocr(blank, "filial", settings()), "")


def item_field(image, name, dx=0, dy=0):
    # Recortes da aba Itens começam em (0, 112) na janela; read() amplia
    # Código e Qtde à direita até a moldura do edit.
    l, t, r, b = workflow()["telas"]["itens"]["campos"][name]
    ext = 8 if name == "produto" else 4
    return image.crop((l+dx, t-112+dy, r+ext+dx, b-112+dy))


@unittest.skipUnless(OCR, "OCR indisponível")
class CamposDaAbaItens(unittest.TestCase):
    def test_ultimo_digito_do_produto_alem_da_caixa(self):
        # A leitura antiga cortava o último 3 de 135943 e incluía a borda como
        # "|"; o robô esperava "atualização do campo produto" até perder o foco.
        cfg = settings()
        with Image.open(FIXTURES/"itens_campos_graphon.png") as image:
            image = image.convert("RGB")
            for dx, dy in ((0, 0), (1, 0), (-1, 1), (0, -1)):
                with self.subTest(offset=(dx, dy)):
                    self.assertEqual(short_code_ocr(item_field(image, "produto", dx, dy), "produto", cfg), "135943")
                    self.assertEqual(short_code_ocr(item_field(image, "quantidade", dx, dy), "quantidade", cfg),
                                     "0,000000")

    def test_quantidade_50_nao_vira_30_ou_90(self):
        cfg = settings()
        cases = {"itens_qtde_50.png": ("135975", "50,000000"), "itens_qtde_200.png": ("135943", "200,00000")}
        for name, (product, qty) in cases.items():
            with self.subTest(fixture=name), Image.open(FIXTURES/name) as image:
                image = image.convert("RGB")
                self.assertEqual(short_code_ocr(item_field(image, "produto"), "produto", cfg), product)
                self.assertEqual(short_code_ocr(item_field(image, "quantidade"), "quantidade", cfg), qty)


class FonteDosEdits(unittest.TestCase):
    def draw(self, text, selected=False):
        from detector import GLYPH_OFFSET, GLYPHS
        image = Image.new("L", (6*len(text)+8, 14), 0 if selected else 255)
        x = 3
        for char in text:
            rows = GLYPHS[char].split("|")
            for y, row in enumerate(rows):
                for dx, pixel in enumerate(row):
                    if pixel == "#":
                        image.putpixel((x+dx, 3+GLYPH_OFFSET.get(char, 0)+y), 255 if selected else 0)
            x += len(rows[0]) + 1
        return image

    def test_todos_os_digitos(self):
        for text in ("0123456789", "2U", "1,5", "86"):
            with self.subTest(text=text):
                self.assertEqual(glyph_text(self.draw(text)), text)

    def test_texto_selecionado(self):
        self.assertEqual(glyph_text(self.draw("200", selected=True)), "200")

    def test_cursor_de_edicao_ignorado(self):
        image = self.draw("135")
        for y in range(1, 13):
            image.putpixel((image.width-3, y), 0)
        self.assertEqual(glyph_text(image), "135")

    def test_cnpj_lido_exatamente_dentro_da_moldura(self):
        # O OCR leu 41032961012030 (9 → 3) e a seleção nunca confirmava o cliente.
        text = self.draw("41032961012090")
        field = Image.new("L", (text.width+6, 19), 255)
        field.paste(text, (4, 3))
        for x in range(field.width):
            field.putpixel((x, 0), 160)
        for y in range(field.height):
            field.putpixel((1, y), 160)
        self.assertEqual(short_code_ocr(field, "cliente", None, exact_only=True), "41032961012090")
        self.assertIsNone(short_code_ocr(Image.new("L", (4, 4), 255), "cliente", None, exact_only=True))

    def test_glifo_desconhecido_volta_ao_ocr(self):
        image = self.draw("1")
        for y in range(3, 11):
            for x in range(8, 14):
                image.putpixel((x, y), 0 if (x+y) % 2 else 255)
        self.assertIsNone(glyph_text(image))


if __name__ == "__main__":
    unittest.main()
