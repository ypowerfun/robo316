"""Leitura do indicador de Frete Despacho em uma imagem da rotina 316."""


class RadioIlegivel(ValueError):
    pass


def radio_position(image, expected_x, expected_y):
    """Localiza a borda circular, inclusive quando deslocada do centro calibrado."""
    from math import cos, pi, sin
    pixels = image.convert("L")
    w, h = pixels.size
    best = None
    for cy in range(expected_y-4, expected_y+5):
        for cx in range(expected_x-4, expected_x+5):
            for radius in (5,6,7):
                if min(cx, cy, w-1-cx, h-1-cy) < radius:
                    continue
                edges = []
                for k in range(16):
                    angle = k*pi/8
                    def pixel(r):
                        return pixels.getpixel((cx+round(r*cos(angle)), cy+round(r*sin(angle))))
                    edges.append(max(0, pixel(radius-2) - min(pixel(radius), pixel(radius-1))))
                # A borda em baixo-relevo do tema clássico tem uma metade escura.
                if sum(e > 45 for e in edges) < 6 or sum(e > 35 for e in edges[8:]) < 3:
                    continue
                score = sum(edges) - 6*(abs(cx-expected_x)+abs(cy-expected_y))
                if best is None or score > best[0]:
                    best = score, cx, cy
    if best is None:
        raise RadioIlegivel("Contorno do botão Terceiro ilegível.")
    _, cx, cy = best
    center = [pixels.getpixel((cx+dx, cy+dy)) for dx in (-1,0,1) for dy in (-1,0,1)]
    # Um ponto de 2x2 aparece com o tema clássico. Exigir contraste ao redor
    # evita interpretar a borda externa ou uma linha atravessando o campo como marca.
    ring = [pixels.getpixel((cx+dx, cy+dy)) for dx,dy in
            ((-3,0),(3,0),(0,-3),(0,3),(-2,-2),(2,-2),(-2,2),(2,2))]
    dark_square = any(all(pixels.getpixel((cx+dx+i, cy+dy+j)) < 120
                          for i,j in ((0,0),(1,0),(0,1),(1,1)))
                      for dx in range(-2, 2) for dy in range(-2, 2))
    if (dark_square or sum(v < 120 for v in center) >= 5) and sum(v >= 160 for v in ring) >= 5:
        return True, cx, cy
    if min(center) >= 165:
        return False, cx, cy
    raise RadioIlegivel("Aguardando uma leitura nítida da marca de Terceiro.")
