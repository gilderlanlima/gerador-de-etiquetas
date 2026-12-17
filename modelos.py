"""Aba Modelos: adesivos redondos e quadrados em A4, com o PDF de impressão e o corte em PLT.

O PDF e o PLT saem da mesma geometria (em mm), por isso sempre batem. As coordenadas seguem o
ETIQUETAS 2027.plt: origem no centro da marca do canto superior esquerdo, X do plotter = altura da folha,
Y do plotter = largura, 40 unidades por mm.

Autoteste: python modelos.py          Recriar a pasta "modelos de corte": python modelos.py biblioteca
"""
import io
import math
import re
import shutil
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    import fitz

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

BASE = Path(__file__).resolve().parent
PASTA_CORTE = BASE / 'modelos de corte'
PLT_ETIQUETAS = BASE / 'gabarito' / 'ETIQUETAS 2027.plt'
PT = 72 / 25.4  # pontos por mm
UNID = 40  # unidades do plotter por mm
FOLHA = (210, 297)
TAMANHOS_CM = (2, 2.5, 3, 3.5, 4, 4.5, 5, 6, 7, 8, 9, 10)
# Bottons: tamanho -> (diâmetro do corte do papel, área segura para texto), em mm. O papel dá a volta na peça.
BOTTONS = {32: (44, 29), 44: (54, 41), 58: (70, 54)}

# Centros das marcas de registro: (x esquerda, y topo, x direita, y base) em mm.
MARCAS_PADRAO = (8.0, 8.98, 202.0, 289.98)  # as mesmas do gabarito das etiquetas 2027
MARCAS_BORDA = (4.0, 7.5, 206.0, 290.5)  # perto da borda, só quando cabem mais adesivos
CANTO_QUADRADO = 1.5  # raio do canto, mm
SOBRECORTE = 1.0  # a faca passa um pouco do início para soltar o adesivo
DPI_ARTE = 600


def area_livre(marcas, sangria):
    """Retângulo onde os cortes podem ficar sem a impressão encostar nas marcas (linhas de 1 mm)."""
    x0, y0, x1, y1 = marcas
    folga = 0.5 + sangria
    return (x0 + folga, y0 + folga, x1 - folga, y1 - folga)


def _arranjos(d, folga, largura, altura, redondo):
    """Arranjos possíveis como lista de fileiras de centros (canto da área = 0,0).

    Redondos usam corte wave em fileiras horizontais: na fileira os círculos se encostam; a folga fica entre elas.
    """
    passo = d + folga
    ao_longo = d if redondo else passo
    cabe = lambda sobra, p: int(sobra / p + 1e-9) + 1 if sobra >= -1e-9 else 0
    for deitado in (redondo,):  # wave sempre na horizontal, mesmo quando em pé caberia mais
        a, b = (altura, largura) if deitado else (largura, altura)  # a: entre fileiras; b: ao longo

        def fileira(u, inicio, deitado=deitado):
            pontos = [(u, inicio + j * ao_longo) for j in range(cabe(b - inicio - d / 2, ao_longo))]
            return [(v, w) for w, v in pontos] if deitado else pontos

        yield [fileira(d / 2 + i * passo, d / 2) for i in range(cabe(a - d, passo))]
        if not redondo:
            continue
        minimo = math.sqrt(passo ** 2 - (d / 2) ** 2)  # fileiras intercaladas encaixam uma na outra
        for n in range(2, 40):
            salto = (a - d) / (n - 1)
            if salto < minimo - 1e-9:
                break
            if salto < passo:
                yield [fileira(d / 2 + i * salto, d if i % 2 else d / 2) for i in range(n)]


def _grade(w, h, folga, largura, altura):
    """Quadrados ou retângulos w x h em colunas (cada coluna = uma fileira de centros)."""
    cabe = lambda sobra, p: int(sobra / p + 1e-9) + 1 if sobra >= -1e-9 else 0
    colunas, linhas = cabe(largura - w, w + folga), cabe(altura - h, h + folga)
    return [[(w / 2 + i * (w + folga), h / 2 + j * (h + folga)) for j in range(linhas)] for i in range(colunas)]


def planejar(tamanho_mm, redondo, folga_fixa=None, altura_mm=None, raio=CANTO_QUADRADO, cantos=(True, True, True, True)):
    """Melhor aproveitamento. Empate: prefere as marcas padrão e depois a maior folga.

    `tamanho_mm` é o diâmetro (redondo) ou a largura; `altura_mm` só vale para quadrado/retângulo.
    O retângulo também é testado girado em 90 graus, e a arte gira junto.
    `raio` (mm) e `cantos` (sup. esq., sup. dir., inf. dir., inf. esq., como a etiqueta é vista) valem só para quadrado/retângulo.
    """
    altura_mm = tamanho_mm if redondo or not altura_mm else altura_mm
    orientacoes = [(tamanho_mm, altura_mm, False)]
    if not redondo and tamanho_mm != altura_mm:
        orientacoes.append((altura_mm, tamanho_mm, True))
    melhor = None
    for folga in ((folga_fixa,) if folga_fixa is not None else (1.0, 0.5, 0.1)):
        sangria = 0.0 if redondo else min(folga / 2, 1.0)  # no wave os círculos se encostam
        for marcas in (MARCAS_PADRAO, MARCAS_BORDA):
            ax0, ay0, ax1, ay1 = area_livre(marcas, sangria)
            for w, h, girado in orientacoes:
                arranjos = _arranjos(w, folga, ax1 - ax0, ay1 - ay0, True) if redondo else [_grade(w, h, folga, ax1 - ax0, ay1 - ay0)]
                for fileiras in arranjos:
                    fileiras = [f for f in fileiras if f]
                    pontos = [p for f in fileiras for p in f]
                    chave = (len(pontos), marcas == MARCAS_PADRAO, folga, -len(fileiras), not girado)
                    if pontos and (melhor is None or chave > melhor[0]):
                        # centraliza o conjunto na área livre
                        xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]
                        dx = ax0 + (ax1 - ax0 - (max(xs) + min(xs))) / 2
                        dy = ay0 + (ay1 - ay0 - (max(ys) + min(ys))) / 2
                        fileiras = [[(x + dx, y + dy) for x, y in f] for f in fileiras]
                        melhor = (chave, {'tamanho': tamanho_mm, 'largura': tamanho_mm, 'altura': altura_mm, 'w': w, 'h': h,
                                          'girado': girado, 'raio': raio, 'cantos': tuple(cantos), 'redondo': redondo, 'folga': folga, 'sangria': sangria,
                                          'marcas': marcas, 'fileiras': fileiras, 'centros': [p for f in fileiras for p in f]})
    if melhor is None:
        raise ValueError('Esse tamanho não cabe na folha A4.')
    return melhor[1]


def planejar_botton(botton, folga_fixa=None):
    corte, segura = BOTTONS[botton]
    return {**planejar(corte, True, folga_fixa), 'botton': botton, 'segura': segura}


# ---------------------------------------------------------------- corte (PLT)

def _onda(centros, d):
    """Corte wave de uma fileira de círculos encostados: vai alternando as metades e volta fechando."""
    r = d / 2
    (x0, y0), (xn, yn) = centros[0], centros[-1]
    comp = math.hypot(xn - x0, yn - y0)
    ux, uy = ((xn - x0) / comp, (yn - y0) / comp) if comp else (1.0, 0.0)
    pontos = []

    def arco(centro, de, ate):
        n = max(1, math.ceil(math.radians(abs(ate - de)) * r / 0.35))
        for k in range(n + 1):
            t = math.radians(de + (ate - de) * k / n)
            p = (centro[0] + r * (math.cos(t) * ux - math.sin(t) * uy), centro[1] + r * (math.cos(t) * uy + math.sin(t) * ux))
            if not pontos or math.dist(p, pontos[-1]) > 1e-3:
                pontos.append(p)

    lado = [1 if i % 2 == 0 else -1 for i in range(len(centros))]
    for i, c in enumerate(centros):  # ida
        arco(c, 180 - lado[i] * 90 if i == 0 else 180, 180 - lado[i] * 180)
    for i in range(len(centros) - 1, -1, -1):  # volta pela outra metade
        arco(centros[i], 0, -lado[i] * 180)
    s = lado[0]
    arco(centros[0], -s * 180, -s * 270)  # fecha no ponto de partida
    arco(centros[0], -s * 270, -s * 270 - s * math.degrees(SOBRECORTE / r))
    return pontos


def _quadrado(cx, cy, w, h, raio=CANTO_QUADRADO, cantos=(True, True, True, True)):
    """Corte de um retângulo, mais o sobrecorte no final.

    `cantos` diz quais cantos são arredondados, na ordem do trajeto na folha (y cresce para baixo):
    inferior esquerdo, inferior direito, superior direito, superior esquerdo. Os outros ficam em ângulo reto.
    """
    rx, ry = w / 2, h / 2
    c = max(0.0, min(raio, rx, ry))
    meio = (cx - rx, cy)
    pts = [meio]
    for (sx, sy, inicio), redondo in zip(((-1, 1, 180), (1, 1, 90), (1, -1, 0), (-1, -1, 270)), cantos):
        if c <= 0 or not redondo:
            pts.append((cx + sx * rx, cy + sy * ry))
            continue
        qx, qy = cx + sx * (rx - c), cy + sy * (ry - c)
        for k in range(7):
            ang = math.radians(inicio - 15 * k)
            pts.append((qx + c * math.cos(ang), qy + c * math.sin(ang)))
    return pts + [meio, (cx - rx, cy + SOBRECORTE)]


def cantos_na_folha(cantos, girado):
    """Cantos escolhidos (sup. esq., sup. dir., inf. dir., inf. esq.) na ordem do corte: inf. esq., inf. dir., sup. dir., sup. esq.

    Se o retângulo foi girado 90 graus (anti-horário) na folha, cada canto vai para o seu novo lugar.
    """
    se, sd, id_, ie = cantos
    return (se, ie, id_, sd) if girado else (ie, id_, sd, se)


def caminhos(plano):
    """Trajetos da faca (mm na folha), usados no PLT e na pré-visualização."""
    d = plano['tamanho']
    saida = []
    for n, fileira in enumerate(plano['fileiras']):
        if plano['redondo']:  # cobrinha: vai para a direita, volta para a esquerda e desce para a próxima
            saida.append(_onda(fileira, d))
        else:
            na_folha = cantos_na_folha(plano.get('cantos', (True,) * 4), plano.get('girado'))
            saida += [_quadrado(x, y, plano['w'], plano['h'], plano.get('raio', CANTO_QUADRADO), na_folha) for x, y in (fileira[::-1] if n % 2 else fileira)]
    return saida


def gerar_plt(plano):
    x0, y0, x1, y1 = plano['marcas']
    comp, larg = round((y1 - y0) * UNID), round((x1 - x0) * UNID)
    cmds = ['U0,14', 'D0,94']  # risquinho inicial para alinhar a lâmina, como no arquivo das etiquetas
    for caminho in caminhos(plano):
        pts = [f'{round((y - y0) * UNID)},{round((x - x0) * UNID)}' for x, y in caminho]
        cmds.append('U' + pts[0])
        cmds += ['D' + p for p in pts[1:]]
    cmds.append(f'U{comp},0;!PG;!PG;')
    return f'IN;FSIZE{comp},{larg} BD:103,0;TB26,{comp},{larg};CT1;' + ' '.join(cmds) + '\r\n'


def ler_contornos(texto):
    """Contornos de um PLT em unidades do plotter."""
    contornos = []
    for letra, a, b in re.findall(r'\b([UD])(-?\d+),(-?\d+)', texto):
        if letra == 'U':
            contornos.append([(int(a), int(b))])
        else:
            contornos[-1].append((int(a), int(b)))
    return [c for c in contornos if len(c) > 2]


# ---------------------------------------------------------------- impressão (PDF)

def desenhar_marcas(pg, marcas_gabarito, posicao=MARCAS_PADRAO):
    """Copia as marcas de registro do gabarito; em outra `posicao`, cada barra acompanha o seu canto."""
    for d in marcas_gabarito:
        desloca = fitz.Point(0, 0)
        if all(i[0] == 're' for i in d['items']):  # barras dos cantos (o triângulo não muda)
            meio = (d['rect'].tl + d['rect'].br) / 2
            desloca.x = (posicao[0] - MARCAS_PADRAO[0] if meio.x < FOLHA[0] / 2 * PT else posicao[2] - MARCAS_PADRAO[2]) * PT
            desloca.y = (posicao[1] - MARCAS_PADRAO[1] if meio.y < FOLHA[1] / 2 * PT else posicao[3] - MARCAS_PADRAO[3]) * PT
        sh = pg.new_shape()
        for it in d['items']:
            if it[0] == 're':
                sh.draw_rect(it[1] + (desloca.x, desloca.y, desloca.x, desloca.y))
            elif it[0] == 'l':
                sh.draw_line(it[1] + desloca, it[2] + desloca)
        sh.finish(fill=d['fill'], color=None, even_odd=bool(d.get('even_odd')), closePath=True)
        sh.commit()


def _branco_externo_na_cor(quadro, cor):
    """O branco da arte que encosta na borda (folga em volta do logo) passa a ter a cor da folha.

    Acha a região no tamanho pequeno (rápido) e aplica no tamanho cheio multiplicando pela cor: o branco vira a cor e o
    contorno anti-serrilhado do logo se mistura sem deixar halo branco; o branco de dentro do desenho não é tocado.
    """
    original, folga = quadro, 8  # moldura branca: o suavizado da máscara não clareia a borda do adesivo
    quadro = ImageOps.expand(original, border=folga, fill=(255, 255, 255))
    escala = min(1.0, 400 / max(quadro.size))
    pequeno = quadro.resize((max(1, round(quadro.width * escala)), max(1, round(quadro.height * escala))), Image.BILINEAR)
    quase_branco = ImageChops.difference(pequeno, Image.new('RGB', pequeno.size, (255, 255, 255))).convert('L').point(lambda v: 255 if v <= 40 else 0)
    w, h = quase_branco.size
    for x, y in [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]:
        if quase_branco.getpixel((x, y)) == 255:
            ImageDraw.floodfill(quase_branco, (x, y), 128)
    regiao = quase_branco.point(lambda v: 255 if v == 128 else 0).filter(ImageFilter.MaxFilter(3))
    mascara = regiao.resize(quadro.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))
    pronto = Image.composite(ImageChops.multiply(quadro, Image.new('RGB', quadro.size, cor)), quadro, mascara)
    return pronto.crop((folga, folga, folga + original.width, folga + original.height))


def preparar_adesivo(img, plano, zoom=1.0, dpi=DPI_ARTE, margem=0.0, inteira=False, cor_folha=None):
    """Imagem preenchendo o adesivo (com a sangria); redondo sai recortado em círculo.

    Se o retângulo foi girado na folha, a arte é desenhada em pé e gira junto com ele.
    `margem` (mm) deixa uma borda em volta da arte, medida a partir do corte; `inteira` mostra a imagem toda (sem cortar as pontas).
    `cor_folha` (r, g, b): o branco que sobra em volta da arte fica dessa cor, para não aparecer anel branco.
    """
    mm = lambda v: round((v + 2 * plano['sangria']) / 25.4 * dpi)
    largura, altura = (mm(plano['h']), mm(plano['w'])) if plano.get('girado') else (mm(plano['w']), mm(plano['h']))
    inset = round((plano['sangria'] + margem) / 25.4 * dpi) if margem > 0 else 0
    caixa = (max(1, largura - 2 * inset), max(1, altura - 2 * inset))
    escolher_escala = min if inteira else max
    escala = escolher_escala(caixa[0] / img.width, caixa[1] / img.height) * zoom
    w, h = max(1, round(img.width * escala)), max(1, round(img.height * escala))
    fundo = (255, 255, 255)
    if plano.get('botton'):  # arte reduzida: a volta do botton continua na cor da borda dela, sem anel branco
        rgb = img.convert('RGB')
        w0, h0 = rgb.size
        borda = [rgb.getpixel((x, y)) for x in range(0, w0, max(1, w0 // 50)) for y in (0, h0 - 1)]
        borda += [rgb.getpixel((x, y)) for y in range(0, h0, max(1, h0 // 50)) for x in (0, w0 - 1)]
        fundo = tuple(sorted(canal)[len(borda) // 2] for canal in zip(*borda))
    quadro = Image.new('RGB', (largura, altura), fundo)
    miolo = Image.new('RGB', caixa, fundo)
    miolo.paste(img.resize((w, h), Image.LANCZOS), ((caixa[0] - w) // 2, (caixa[1] - h) // 2))
    quadro.paste(miolo, (inset, inset))
    if cor_folha is not None and not plano.get('botton'):
        quadro = _branco_externo_na_cor(quadro, cor_folha)
    if plano['redondo']:
        mascara = Image.new('L', (largura * 4, altura * 4), 0)
        ImageDraw.Draw(mascara).ellipse((0, 0, largura * 4 - 1, altura * 4 - 1), fill=255)
        quadro.putalpha(mascara.resize((largura, altura), Image.LANCZOS))
    return quadro.rotate(90, expand=True) if plano.get('girado') else quadro


def distribuir(posicoes, quantidades, modo='blocos'):
    """Qual imagem vai em cada posição da folha: lista com o índice da imagem de cada adesivo.

    `quantidades`: uma por imagem; None = automática. As automáticas dividem igualmente o que sobra depois das fixas
    (o resto vai para as primeiras). Se as fixas não preenchem a folha e não há automática, as posições que faltam
    são completadas imagem a imagem, para não sobrar adesivo em branco. `modo` 'blocos' agrupa cada imagem em
    sequência (fácil de separar na hora de cortar); 'alternadas' intercala uma de cada.
    """
    n = len(quantidades)
    if n == 0 or posicoes <= 0:
        return []
    final, restante = [], posicoes
    for q in quantidades:
        usado = min(max(q or 0, 0), restante) if q is not None else 0
        final.append(usado)
        restante -= usado
    autos = [i for i, q in enumerate(quantidades) if q is None]
    destino = autos if autos else list(range(n))
    for k in range(restante):
        final[destino[k % len(destino)]] += 1
    if modo == 'alternadas':
        fila, mapa = list(final), []
        while len(mapa) < posicoes:
            for i in range(n):
                if fila[i] > 0:
                    mapa.append(i)
                    fila[i] -= 1
        return mapa
    return [i for i, c in enumerate(final) for _ in range(c)]


def montar_pdf(plano, marcas_gabarito, adesivo=None, mostrar_corte=False, guias=False, fundo=None, mapa=None):
    """Folha A4. Sem `adesivo` e com `mostrar_corte` vira o gabarito em branco. `fundo` (r, g, b) pinta a folha toda.

    `adesivo` pode ser uma lista de imagens; então `mapa` (de {@link distribuir}) diz qual vai em cada posição.
    """
    doc = fitz.open()
    pg = doc.new_page(width=FOLHA[0] * PT, height=FOLHA[1] * PT)
    if fundo is not None:
        pg.draw_rect(pg.rect, color=None, fill=tuple(c / 255 for c in fundo))
    desenhar_marcas(pg, marcas_gabarito, plano['marcas'])
    if adesivo is not None:
        lista = list(adesivo) if isinstance(adesivo, (list, tuple)) else [adesivo]
        mapa = mapa if mapa is not None and len(lista) > 1 else [0] * len(plano['centros'])
        lw, lh, xrefs = plano['w'] + 2 * plano['sangria'], plano['h'] + 2 * plano['sangria'], {}
        for (cx, cy), indice in zip(plano['centros'], mapa):
            r = fitz.Rect(cx - lw / 2, cy - lh / 2, cx + lw / 2, cy + lh / 2) * PT
            if indice not in xrefs:
                buf = io.BytesIO()
                lista[indice].save(buf, 'PNG', compress_level=6)
                xrefs[indice] = pg.insert_image(r, stream=buf.getvalue())
            else:
                pg.insert_image(r, xref=xrefs[indice])
    if mostrar_corte:
        sh = pg.new_shape()
        for caminho in caminhos(plano):
            sh.draw_polyline([fitz.Point(x * PT, y * PT) for x, y in caminho])
            sh.finish(color=(1, 0, 0.6) if adesivo is not None else (0, 0, 0), width=0.4, closePath=False)
        sh.commit()
    if guias and plano.get('botton'):  # só na prévia e no gabarito em branco: frente visível e área segura
        for diametro, cor, traco in ((plano['botton'], (0, 0.35, 1), None), (plano['segura'], (0, 0.65, 0.3), '[2 2] 0')):
            for tinta, largura, pontilhado in (((1, 1, 1), 1.8, None), (cor, 0.8, traco)):  # filete branco: aparece em qualquer arte
                sh = pg.new_shape()
                for cx, cy in plano['centros']:
                    sh.draw_circle(fitz.Point(cx * PT, cy * PT), diametro / 2 * PT)
                sh.finish(color=tinta, width=largura, dashes=pontilhado)
                sh.commit()
    return doc


def nome_modelo(plano):
    if plano.get('botton'):
        return f'Botton {plano["botton"]} mm (corte {plano["tamanho"]:g} mm) - {len(plano["centros"])} un'
    cm = lambda mm: f'{mm / 10:g}'.replace('.', ',')
    if plano['redondo']:
        return f'Redondo {cm(plano["tamanho"])}x{cm(plano["tamanho"])} cm - {len(plano["centros"])} un'
    tipo = 'Quadrado' if plano['largura'] == plano['altura'] else 'Retangular'
    return f'{tipo} {cm(plano["largura"])}x{cm(plano["altura"])} cm - {len(plano["centros"])} un'


def salvar_par(plano, marcas_gabarito, destino_pdf, adesivo=None, fundo=None, mapa=None):
    """Grava o PDF e, com o mesmo nome, o PLT de corte."""
    destino_pdf = Path(destino_pdf)
    montar_pdf(plano, marcas_gabarito, adesivo, mostrar_corte=adesivo is None, guias=adesivo is None, fundo=fundo, mapa=mapa).save(str(destino_pdf), garbage=4, deflate=True)
    destino_pdf.with_suffix('.plt').write_bytes(gerar_plt(plano).encode('ascii'))


def gerar_biblioteca(marcas_gabarito, gabarito_pdf):
    PASTA_CORTE.mkdir(exist_ok=True)
    for redondo in (True, False):
        for cm in TAMANHOS_CM:
            plano = planejar(cm * 10, redondo)
            salvar_par(plano, marcas_gabarito, PASTA_CORTE / f'{nome_modelo(plano)}.pdf')
    for botton in BOTTONS:
        plano = planejar_botton(botton)
        salvar_par(plano, marcas_gabarito, PASTA_CORTE / f'{nome_modelo(plano)}.pdf')
    shutil.copyfile(PLT_ETIQUETAS, PASTA_CORTE / 'ETIQUETAS 2027.plt')
    shutil.copyfile(gabarito_pdf, PASTA_CORTE / 'ETIQUETAS 2027.pdf')


# ---------------------------------------------------------------- interface

def perguntar_pasta(cfg, pasta_padrao):
    """Pergunta onde salvar, abrindo na última pasta usada. None = cancelou."""
    from tkinter import filedialog
    inicial = Path(cfg.get('pasta_saida', pasta_padrao))
    if not inicial.is_dir():
        inicial = Path.home() / 'Desktop'
    escolhida = filedialog.askdirectory(title='Em qual pasta salvar?', initialdir=str(inicial))
    if not escolhida:
        return None
    cfg['pasta_saida'] = escolhida
    return Path(escolhida)


def campo_numero(linha, escala, ao_mudar, prefixo=''):
    """Caixa para digitar a % do controle deslizante. Devolve confirmar(), que ajusta o que ficou pela metade."""
    import tkinter as tk
    from tkinter import ttk
    de, ate = int(float(escala.cget('from'))), int(float(escala.cget('to')))
    texto, digitando = tk.StringVar(value=str(int(escala.get()))), [False]
    ttk.Label(linha, text=prefixo, width=2, anchor='e').pack(side='left')
    caixa = ttk.Entry(linha, textvariable=texto, width=4, justify='right')
    caixa.pack(side='left')
    ttk.Label(linha, text='%').pack(side='left')

    def arrastou(_v=None):
        if not digitando[0]:
            texto.set(str(int(escala.get())))
        ao_mudar()

    def aplicar(valor):
        digitando[0] = True
        escala.set(valor)
        digitando[0] = False

    def digitou(_e=None):
        t = texto.get().strip().lstrip('+').rstrip('%')
        if not t.isdigit() or int(t) < de:  # ainda digitando (ex.: "1" a caminho de 150)
            return
        if int(t) > ate:
            texto.set(str(ate))
        aplicar(min(int(t), ate))

    def confirmar(_e=None):
        t = texto.get().strip().lstrip('+').rstrip('%')
        if t.isdigit():
            aplicar(min(max(int(t), de), ate))
        texto.set(str(int(escala.get())))

    escala.configure(command=arrastou)
    caixa.bind('<KeyRelease>', digitou)
    caixa.bind('<Return>', confirmar)
    caixa.bind('<FocusOut>', confirmar)
    caixa.bind('<FocusIn>', lambda _e: caixa.after_idle(lambda: caixa.select_range(0, 'end')))
    return confirmar


def montar_aba(aba, marcas_gabarito, carregar_arte, aplicar_saturacao, cfg, gravar_config, pasta_padrao, bottons=False):
    """Aba de adesivos; com `bottons`, a mesma tela só com os três tamanhos da máquina de botton."""
    import os
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    import tema
    px = tema.px
    est = {'imagens': [], 'grande': None, 'pequena': None, 'agendado': None, 'foto': None, 'fundo': None, 'pix': None, 'origem': (0, 0), 'pegando': False}
    v_forma = tk.StringVar(value=cfg.get('modelo_forma', 'redondo'))
    v_tam = tk.StringVar(value=cfg.get('modelo_tamanho', '3'))
    v_alt = tk.StringVar(value=cfg.get('modelo_altura', cfg.get('modelo_tamanho', '3')))
    v_folga = tk.BooleanVar(value=cfg.get('modelo_folga', False))
    v_raio = tk.StringVar(value=cfg.get('modelo_raio', f'{CANTO_QUADRADO:g}'.replace('.', ',')))
    v_cantos = [tk.BooleanVar(value=v) for v in cfg.get('modelo_cantos', [True, True, True, True])]
    v_margem = tk.StringVar(value=cfg.get('modelo_margem', '1'))  # 1 mm de folga é o padrão; o campo continua editável
    v_inteira = tk.BooleanVar(value=cfg.get('modelo_inteira', False))
    v_proporcao = tk.BooleanVar(value=cfg.get('modelo_proporcao', False))
    seguir_proporcao = lambda *_: None
    v_botton = tk.IntVar(value=cfg.get('botton_tamanho', 44))
    v_arte = tk.StringVar()
    rotulos_distribuicao = {'Em blocos': 'blocos', 'Alternadas': 'alternadas'}
    v_dist = tk.StringVar(value={v: k for k, v in rotulos_distribuicao.items()}.get(cfg.get('modelo_distribuicao', 'blocos'), 'Em blocos'))
    v_nome_arte = tk.StringVar(value='Nenhuma imagem escolhida')
    v_nome = tk.StringVar()
    v_msg = tk.StringVar(value='Escolha o tamanho e a imagem.' if bottons else 'Escolha o formato e o tamanho. Sem imagem, salva só o gabarito com o corte.')
    v_info = tk.StringVar()

    carta = tema.cartao(aba, 14, width=px(350))
    carta.pack(side='left', fill='y')
    carta.pack_propagate(False)
    # Salvar e a mensagem ficam fixos embaixo; o resto rola se a janela for baixa (nada fica escondido atrás do botão).
    atalhos = ttk.Frame(carta)
    atalhos.pack(side='bottom', fill='x', pady=(px(6), 0))
    ttk.Button(atalhos, text='Última pasta usada', style='Discreto.TButton', command=lambda: abrir(Path(cfg.get('pasta_saida', pasta_padrao)))).pack(side='left', fill='x', expand=True)
    ttk.Button(atalhos, text='Modelos de corte', style='Discreto.TButton', command=lambda: abrir(PASTA_CORTE)).pack(side='left', fill='x', expand=True, padx=(px(8), 0))
    ttk.Button(carta, text='Salvar PDF + PLT', style='Principal.TButton', command=lambda: salvar()).pack(side='bottom', fill='x')
    ttk.Label(carta, textvariable=v_msg, wraplength=px(310), justify='left', style='Suave.TLabel').pack(side='bottom', anchor='w', pady=(px(4), px(8)))

    rolagem = tk.Canvas(carta, background=ttk.Style().lookup('TFrame', 'background') or tema.CARTAO, highlightthickness=0)
    barra_rolagem = ttk.Scrollbar(carta, orient='vertical', command=rolagem.yview)
    rolagem.configure(yscrollcommand=barra_rolagem.set)
    rolagem.pack(side='left', fill='both', expand=True)
    lateral = ttk.Frame(rolagem)
    janela_conteudo = rolagem.create_window((0, 0), window=lateral, anchor='nw')

    def ajustar_rolagem(_=None):
        rolagem.configure(scrollregion=rolagem.bbox('all'))
        rolagem.itemconfigure(janela_conteudo, width=rolagem.winfo_width())
        if lateral.winfo_reqheight() > rolagem.winfo_height() > 1:
            barra_rolagem.pack(side='right', fill='y', before=rolagem)
        else:
            barra_rolagem.pack_forget()
            rolagem.yview_moveto(0)

    def rodar_roda(e):
        if barra_rolagem.winfo_ismapped():
            rolagem.yview_scroll(-1 if e.delta > 0 else 1, 'units')

    lateral.bind('<Configure>', ajustar_rolagem)
    rolagem.bind('<Configure>', ajustar_rolagem)
    carta.bind('<Enter>', lambda e: carta.bind_all('<MouseWheel>', rodar_roda))
    carta.bind('<Leave>', lambda e: None if str(carta.winfo_containing(e.x_root, e.y_root)).startswith(str(carta)) else carta.unbind_all('<MouseWheel>'))
    quadro_previa, tela = tema.palco(aba, 'Pré-visualização', 'Rosa: corte   Azul: frente do botton   Verde: área do texto' if bottons
                                    else 'A linha rosa é o corte e não é impressa')
    quadro_previa.pack(side='left', fill='both', expand=True, padx=(px(16), 0))

    tema.secao(lateral, 'Tamanho do botton' if bottons else 'Formato e tamanho', 1, topo=0)
    linha = ttk.Frame(lateral)
    linha.pack(fill='x')
    if bottons:
        for mm in BOTTONS:
            ttk.Radiobutton(linha, text=f'{mm} mm', value=mm, variable=v_botton).pack(side='left', padx=(0, px(18)))
    else:
        for rotulo, valor in (('Redondo', 'redondo'), ('Quadrado ou retângulo', 'quadrado')):
            ttk.Radiobutton(linha, text=rotulo, value=valor, variable=v_forma).pack(side='left', padx=(0, px(14)))
        medidas = ttk.Frame(lateral)
        medidas.pack(fill='x', pady=(px(6), 0))
        rotulo_larg = ttk.Label(medidas, text='Largura', style='Suave.TLabel')
        rotulo_larg.pack(side='left')
        valores = [f'{t:g}'.replace('.', ',') for t in TAMANHOS_CM]
        ttk.Combobox(medidas, textvariable=v_tam, width=5, values=valores).pack(side='left', padx=(px(6), px(10)))
        grupo_alt = ttk.Frame(medidas)
        ttk.Label(grupo_alt, text='Altura', style='Suave.TLabel').pack(side='left')
        ttk.Combobox(grupo_alt, textvariable=v_alt, width=5, values=valores).pack(side='left', padx=(px(6), 0))
        unidade = ttk.Label(medidas, text='cm', style='Suave.TLabel')
        unidade.pack(side='left', padx=(px(6), 0))

        grupo_cantos = ttk.Frame(lateral)
        linha_raio = ttk.Frame(grupo_cantos)
        linha_raio.pack(fill='x')
        ttk.Label(linha_raio, text='Cantos arredondados', style='Suave.TLabel').pack(side='left')
        ttk.Combobox(linha_raio, textvariable=v_raio, width=4, values=[str(n) for n in range(0, 16)]).pack(side='left', padx=(px(8), px(6)))
        ttk.Label(linha_raio, text='mm', style='Suave.TLabel').pack(side='left')
        escolha = ttk.Frame(grupo_cantos)
        escolha.pack(fill='x', pady=(px(4), 0))
        for i, (rotulo, var) in enumerate(zip(('Superior esquerdo', 'Superior direito', 'Inferior esquerdo', 'Inferior direito'),
                                              (v_cantos[0], v_cantos[1], v_cantos[3], v_cantos[2]))):
            ttk.Checkbutton(escolha, text=rotulo, variable=var).grid(row=i // 2, column=i % 2, sticky='w', padx=(0, px(14)))

        def ajustar_campos(*_):  # redondo: só o diâmetro; quadrado/retângulo: largura e altura
            redondo = v_forma.get() == 'redondo'
            rotulo_larg.configure(text='Diâmetro' if redondo else 'Largura')
            if redondo:
                grupo_alt.pack_forget()
                grupo_cantos.pack_forget()
            else:
                grupo_alt.pack(side='left', before=unidade)
                grupo_cantos.pack(fill='x', pady=(px(10), 0), after=medidas)

        def acompanhar_largura(*_):  # quadrado: a altura segue a largura enquanto as duas forem iguais
            if est.get('largura_ant') == v_alt.get() or not v_alt.get():
                v_alt.set(v_tam.get())
            est['largura_ant'] = v_tam.get()

        def seguir_proporcao_da_imagem(*_):  # altura = largura x proporção da imagem (a imagem entra inteira, sem cortar)
            if not v_proporcao.get() or est['grande'] is None or v_forma.get() == 'redondo':
                return
            try:
                larg = float(v_tam.get().replace(',', '.').strip())
            except ValueError:
                return
            iw, ih = est['grande'].size
            est['largura_ant'] = v_tam.get()
            v_alt.set(f'{larg * ih / iw:.1f}'.replace('.', ',').removesuffix(',0'))

        seguir_proporcao = seguir_proporcao_da_imagem
        est['largura_ant'] = v_tam.get()
        v_tam.trace_add('write', acompanhar_largura)
        v_tam.trace_add('write', seguir_proporcao_da_imagem)
        v_forma.trace_add('write', ajustar_campos)
        ajustar_campos()
    ttk.Checkbutton(lateral, text='Deixar 1 mm entre os cortes', variable=v_folga).pack(anchor='w', pady=(px(6), 0))
    ttk.Label(lateral, textvariable=v_info, wraplength=px(310), justify='left', style='Suave.TLabel').pack(anchor='w', pady=(px(4), 0))

    tema.secao(lateral, 'Imagem', 2, topo=6)
    ttk.Entry(lateral, textvariable=v_nome_arte, state='readonly', takefocus=False).pack(fill='x')
    botoes_img = ttk.Frame(lateral)
    botoes_img.pack(fill='x', pady=(px(6), 0))
    ttk.Button(botoes_img, text='Escolher...', command=lambda: escolher()).pack(side='left', fill='x', expand=True)
    ttk.Button(botoes_img, text='+ Adicionar', style='Discreto.TButton', command=lambda: escolher(adicionar=True)).pack(side='left', padx=(px(6), 0))
    ttk.Button(botoes_img, text='Limpar', style='Discreto.TButton', command=lambda: sem_imagem()).pack(side='left', padx=(px(6), 0))
    lista_imgs = ttk.Frame(lateral)
    lista_imgs.pack(fill='x')
    if not bottons:
        ttk.Checkbutton(lateral, text='Imagem inteira (sem cortar as pontas)', variable=v_inteira).pack(anchor='w', pady=(px(4), 0))
        ttk.Checkbutton(lateral, text='Altura segue a proporção da imagem', variable=v_proporcao,
                        command=lambda: seguir_proporcao()).pack(anchor='w', pady=(0, 0))
        linha_margem = ttk.Frame(lateral)
        linha_margem.pack(fill='x', pady=(px(4), 0))
        ttk.Label(linha_margem, text='Margem da imagem', style='Suave.TLabel').pack(side='left')
        ttk.Combobox(linha_margem, textvariable=v_margem, width=4, values=[str(n) for n in range(0, 11)]).pack(side='left', padx=(px(8), px(6)))
        ttk.Label(linha_margem, text='mm', style='Suave.TLabel').pack(side='left')
    escalas, confirmar = {}, []
    for chave, rotulo, de, ate, valor in (('zoom', 'Zoom', 50, 200, 100), ('sat', 'Saturação', 0, 30, cfg.get('saturacao', 10))):
        linha = ttk.Frame(lateral)
        linha.pack(fill='x', pady=(px(3), 0))
        ttk.Label(linha, text=rotulo, width=9, style='Suave.TLabel').pack(side='left')
        escala = ttk.Scale(linha, from_=de, to=ate, orient='horizontal')
        escala.set(valor)
        escala.pack(side='left', fill='x', expand=True)
        escalas[chave] = escala
        confirmar.append(campo_numero(linha, escala, lambda: agendar(), '+' if chave == 'sat' else ''))

    linha_cor = ttk.Frame(lateral)
    linha_cor.pack(fill='x', pady=(px(6), 0))
    ttk.Label(linha_cor, text='Cor da folha', width=11, style='Suave.TLabel').pack(side='left')
    amostra = tk.Label(linha_cor, width=3, relief='solid', borderwidth=1, background='#FFFFFF')
    amostra.pack(side='left', padx=(0, px(8)))
    ttk.Button(linha_cor, text='Conta-gotas', command=lambda: pegar_cor()).pack(side='left')
    ttk.Button(linha_cor, text='Branca', style='Discreto.TButton', command=lambda: definir_fundo(None)).pack(side='left', padx=(px(6), 0))

    tema.secao(lateral, 'Nome do arquivo ou nº do pedido', 3, topo=6)
    ttk.Entry(lateral, textvariable=v_nome).pack(fill='x')

    def plano_atual():
        if bottons:
            return planejar_botton(v_botton.get(), 1.0 if v_folga.get() else None)
        def cm_de(texto, nome):
            try:
                cm = float(texto.lower().split('x')[0].replace('cm', '').replace(',', '.').strip())
            except ValueError:
                raise ValueError(f'Digite {nome} em centímetros, por exemplo 3 ou 3,5.') from None
            if not 1 <= cm <= 20:
                raise ValueError(f'Use {nome} entre 1 e 20 cm.')
            return cm * 10

        redondo = v_forma.get() == 'redondo'
        largura = cm_de(v_tam.get(), 'o diâmetro' if redondo else 'a largura')
        altura = None if redondo else cm_de(v_alt.get(), 'a altura')
        try:
            raio = float(v_raio.get().lower().replace('mm', '').replace(',', '.').strip() or 0)
        except ValueError:
            raise ValueError('Digite o arredondamento em milímetros, por exemplo 2 ou 2,5.') from None
        if not 0 <= raio <= 50:
            raise ValueError('Use um arredondamento entre 0 e 50 mm.')
        return planejar(largura, redondo, 1.0 if v_folga.get() else None, altura, raio, tuple(v.get() for v in v_cantos))

    def margem_atual():
        try:
            m = float(v_margem.get().lower().replace('mm', '').replace(',', '.').strip() or 0)
        except ValueError:
            raise ValueError('Digite a margem em milímetros, por exemplo 2 ou 2,5.') from None
        if not 0 <= m <= 30:
            raise ValueError('Use uma margem entre 0 e 30 mm.')
        return m

    def definir_fundo(cor):
        est['fundo'] = cor
        amostra.configure(background='#%02X%02X%02X' % cor if cor else '#FFFFFF')
        agendar()

    def pegar_cor():
        if est['pix'] is None:
            v_msg.set('Espere a pré-visualização aparecer para pegar a cor.')
            return
        est['pegando'] = True
        tela.configure(cursor='crosshair')
        v_msg.set('Clique na pré-visualização, na cor que a folha deve ter.')

    def clicou_na_previa(e):
        if not est['pegando'] or est['pix'] is None:
            return
        x, y = e.x - est['origem'][0], e.y - est['origem'][1]
        est['pegando'] = False
        tela.configure(cursor='')
        if 0 <= x < est['pix'].width and 0 <= y < est['pix'].height:
            definir_fundo(tuple(est['pix'].pixel(x, y))[:3])
        else:
            v_msg.set('Clique em cima da folha para pegar a cor.')

    def quantidades_atuais():
        quantidades = []
        for imagem in est['imagens']:
            texto = imagem['qtd'].get().strip()
            if not texto:
                quantidades.append(None)
            elif texto.isdigit():
                quantidades.append(int(texto))
            else:
                raise ValueError('A quantidade de cada imagem deve ser um número inteiro, ou fique em branco para dividir igual.')
        return quantidades

    def adesivos_atuais(plano, tamanho='grande', dpi=None):
        """Uma arte pronta por imagem escolhida e o mapa de qual vai em cada posição da folha."""
        if not est['imagens']:
            return None, None
        extra = {} if dpi is None else {'dpi': dpi}
        artes = [preparar_adesivo(aplicar_saturacao(i[tamanho], int(escalas['sat'].get())), plano, escalas['zoom'].get() / 100,
                                  margem=margem_atual(), inteira=v_inteira.get(), cor_folha=est['fundo'], **extra) for i in est['imagens']]
        mapa = distribuir(len(plano['centros']), quantidades_atuais(), rotulos_distribuicao.get(v_dist.get(), 'blocos'))
        return artes, mapa

    def sincronizar_imagens():
        primeira = est['imagens'][0] if est['imagens'] else None
        est['grande'], est['pequena'] = (primeira['grande'], primeira['pequena']) if primeira else (None, None)
        quantas = len(est['imagens'])
        v_arte.set(primeira['caminho'] if primeira else '')
        v_nome_arte.set('Nenhuma imagem escolhida' if not quantas else (primeira['nome'] if quantas == 1 else f'{quantas} imagens na cartela'))
        for filho in lista_imgs.winfo_children():
            filho.destroy()
        if quantas >= 2:
            for n, imagem in enumerate(est['imagens']):
                linha = ttk.Frame(lista_imgs)
                linha.pack(fill='x', pady=(px(3), 0))
                nome = imagem['nome'] if len(imagem['nome']) <= 24 else imagem['nome'][:21] + '...'
                ttk.Label(linha, text=f'{n + 1}. {nome}', style='Suave.TLabel').pack(side='left')
                ttk.Button(linha, text='×', width=2, style='Discreto.TButton', command=lambda i=n: tirar_imagem(i)).pack(side='right')
                ttk.Entry(linha, textvariable=imagem['qtd'], width=4, justify='center').pack(side='right', padx=(px(6), px(6)))
                ttk.Label(linha, text='Qtd', style='Suave.TLabel').pack(side='right')
            modo = ttk.Frame(lista_imgs)
            modo.pack(fill='x', pady=(px(6), 0))
            ttk.Label(modo, text='Distribuir', style='Suave.TLabel').pack(side='left')
            ttk.Combobox(modo, textvariable=v_dist, values=list(rotulos_distribuicao), state='readonly', width=12).pack(side='left', padx=(px(8), 0))
            ttk.Label(lista_imgs, text='Qtd em branco divide igual o que sobra.', style='Suave.TLabel').pack(anchor='w', pady=(px(2), 0))

    def tirar_imagem(posicao):
        del est['imagens'][posicao]
        sincronizar_imagens()
        agendar()

    def ampliar():
        try:
            plano = plano_atual()
            adesivo, mapa = adesivos_atuais(plano)
        except ValueError as e:
            v_msg.set(str(e))
            return
        doc = montar_pdf(plano, marcas_gabarito, adesivo, mostrar_corte=True, guias=True, fundo=est['fundo'], mapa=mapa)
        janela = tk.Toplevel(aba)
        janela.title('Ampliar a pré-visualização')
        janela.geometry(f'{px(1100)}x{px(820)}')
        niveis, atual, foto = (50, 100, 200, 300, 400), [200], [None]
        rotulo = tk.StringVar()
        barra = ttk.Frame(janela)
        barra.pack(fill='x', padx=px(10), pady=px(8))
        quadro = ttk.Frame(janela)
        quadro.pack(fill='both', expand=True)
        quadro.rowconfigure(0, weight=1)
        quadro.columnconfigure(0, weight=1)
        area = tk.Canvas(quadro, background=tema.CAMPO, highlightthickness=0, cursor='fleur')
        area.grid(row=0, column=0, sticky='nsew')
        barra_v = ttk.Scrollbar(quadro, orient='vertical', command=area.yview)
        barra_h = ttk.Scrollbar(quadro, orient='horizontal', command=area.xview)
        barra_v.grid(row=0, column=1, sticky='ns')
        barra_h.grid(row=1, column=0, sticky='ew')
        area.configure(yscrollcommand=barra_v.set, xscrollcommand=barra_h.set)

        def desenhar(novo=None):
            x0, y0 = area.xview()[0], area.yview()[0]
            atual[0] = novo or atual[0]
            fator = 96 / 72 * atual[0] / 100  # 100% = tamanho real na tela
            foto[0] = tk.PhotoImage(data=doc[0].get_pixmap(matrix=fitz.Matrix(fator, fator), alpha=False).tobytes('png'))
            area.delete('all')
            area.create_image(0, 0, anchor='nw', image=foto[0])
            area.configure(scrollregion=(0, 0, foto[0].width(), foto[0].height()))
            area.xview_moveto(x0)
            area.yview_moveto(y0)
            rotulo.set(f'{atual[0]}%')

        def passo(delta):
            i = min(max(niveis.index(atual[0]) + delta, 0), len(niveis) - 1)
            desenhar(niveis[i])

        ttk.Button(barra, text='−', width=3, command=lambda: passo(-1)).pack(side='left')
        ttk.Label(barra, textvariable=rotulo, width=6, anchor='center', style='Forte.TLabel').pack(side='left', padx=px(6))
        ttk.Button(barra, text='+', width=3, command=lambda: passo(1)).pack(side='left')
        ttk.Label(barra, text='Arraste para mover. Roda do mouse rola; Ctrl + roda dá zoom. Tamanho real = 100%.', style='Suave.TLabel').pack(side='left', padx=px(14))
        area.bind('<ButtonPress-1>', lambda e: area.scan_mark(e.x, e.y))
        area.bind('<B1-Motion>', lambda e: area.scan_dragto(e.x, e.y, gain=1))
        area.bind('<MouseWheel>', lambda e: area.yview_scroll(-1 if e.delta > 0 else 1, 'units'))
        area.bind('<Control-MouseWheel>', lambda e: passo(1 if e.delta > 0 else -1))
        janela.after(50, desenhar)

    def agendar(*_):
        if est['agendado']:
            aba.after_cancel(est['agendado'])
        est['agendado'] = aba.after(250, previa)

    def previa():
        est['agendado'] = None
        tela.delete('all')
        try:
            plano = plano_atual()
        except ValueError as e:
            v_info.set(str(e))
            return
        folga = f'{plano["folga"]:g}'.replace('.', ',')
        perto = '' if plano['marcas'] == MARCAS_PADRAO else ' Marcas mais perto da borda para caber mais.'
        entre = 'em corte wave, ' + folga + ' mm entre as fileiras' if plano['redondo'] else folga + ' mm entre os cortes'
        if bottons:
            v_info.set(f'{len(plano["centros"])} bottons por folha. Corte de {plano["tamanho"]} mm; aparecem {plano["botton"]} mm '
                       f'na frente. Deixe o texto dentro de {plano["segura"]} mm.')
        else:
            girado = ' Girados em 90° para caber mais.' if plano['girado'] else ''
            v_info.set(f'{len(plano["centros"])} adesivos por folha, {entre}.{girado}{perto}')
        try:
            adesivo, mapa = adesivos_atuais(plano, 'pequena', 120)
            if mapa and len(est['imagens']) > 1:
                contagem = [mapa.count(i) for i in range(len(est['imagens']))]
                v_info.set(v_info.get() + f' Cartela com {len(contagem)} imagens: ' + ' + '.join(str(c) for c in contagem) + '.')
            doc = montar_pdf(plano, marcas_gabarito, adesivo, mostrar_corte=True, guias=True, fundo=est['fundo'], mapa=mapa)
            folha = doc[0].rect
            fator = max(min((tela.winfo_width() - px(36)) / folha.width, (tela.winfo_height() - px(36)) / folha.height), 0.2)
            est['pix'] = doc[0].get_pixmap(matrix=fitz.Matrix(fator, fator), alpha=False)
            est['foto'] = tk.PhotoImage(data=est['pix'].tobytes('png'))
            est['origem'] = (tela.winfo_width() // 2 - est['foto'].width() // 2, tela.winfo_height() // 2 - est['foto'].height() // 2)
            tema.mostrar_folha(tela, est['foto'])
            if est['imagens']:
                dpi = min(25.4 * min(i['grande'].width / plano['w'], i['grande'].height / plano['h']) for i in est['imagens']) / (escalas['zoom'].get() / 100)
                v_msg.set(f'Atenção: imagem com pouca resolução (~{dpi:.0f} dpi).' if dpi < 200
                          else 'Tudo pronto para salvar.')
            elif not bottons:
                v_msg.set('Sem imagem: vai salvar só o gabarito com o corte.')
        except Exception as e:  # noqa: BLE001
            v_msg.set(f'Não foi possível montar a pré-visualização: {e}')

    def escolher(adicionar=False):
        caminhos = filedialog.askopenfilenames(title='Escolha as imagens (pode marcar várias)', initialdir=cfg.get('pasta_imagens', str(Path.home() / 'Desktop')),
                                               filetypes=[('Imagem ou PDF', '*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.webp'), ('Todos', '*.*')])
        if not caminhos:
            return
        novas = []
        for n, caminho in enumerate(caminhos, 1):
            try:
                v_msg.set(f'Carregando a imagem {n} de {len(caminhos)}...')
                aba.update_idletasks()
                novas.append({'caminho': caminho, 'nome': Path(caminho).name, 'grande': carregar_arte(caminho),
                              'pequena': carregar_arte(caminho, dpi_pdf=150, largura_max=700), 'qtd': tk.StringVar()})
            except Exception as e:  # noqa: BLE001
                messagebox.showerror('Imagem', f'Não consegui abrir {Path(caminho).name}:\n{e}')
        if not novas:
            return
        for imagem in novas:
            imagem['qtd'].trace_add('write', agendar)
        est['imagens'] = (est['imagens'] if adicionar else []) + novas
        quantas = len(est['imagens'])
        v_nome.set(Path(est['imagens'][0]['caminho']).stem if quantas == 1 else f"{Path(est['imagens'][0]['caminho']).stem} e mais {quantas - 1}")
        cfg['pasta_imagens'] = str(Path(caminhos[0]).parent)
        gravar_config(cfg)
        sincronizar_imagens()
        seguir_proporcao()
        agendar()

    def sem_imagem():
        est['imagens'] = []
        sincronizar_imagens()
        agendar()

    def abrir(pasta):
        pasta.mkdir(parents=True, exist_ok=True)
        os.startfile(str(pasta))  # noqa: S606

    def salvar():
        for ajustar in confirmar:
            ajustar()
        nome = re.sub(r'[\\/:*?"<>|]', '', v_nome.get()).strip(' .')
        if est['imagens'] and not nome:
            messagebox.showwarning('Nome', 'Digite o nome do arquivo ou o número do pedido.')
            return
        try:
            plano = plano_atual()
            pasta = perguntar_pasta(cfg, pasta_padrao)
            if pasta is None:
                return
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / (f'{nome} - {nome_modelo(plano)}.pdf' if nome else f'{nome_modelo(plano)}.pdf')
            if destino.exists() and not messagebox.askyesno('Arquivo existe', f'{destino.name} já existe. Substituir?'):
                return
            v_msg.set('Gerando em alta qualidade...')
            aba.update_idletasks()
            adesivo, mapa = adesivos_atuais(plano)
            salvar_par(plano, marcas_gabarito, destino, adesivo, fundo=est['fundo'], mapa=mapa)
            if bottons:
                cfg['botton_tamanho'] = v_botton.get()
            else:
                cfg.update(modelo_forma=v_forma.get(), modelo_tamanho=v_tam.get(), modelo_altura=v_alt.get(), modelo_folga=v_folga.get(), modelo_raio=v_raio.get(),
                           modelo_cantos=[v.get() for v in v_cantos], modelo_margem=v_margem.get(),
                           modelo_inteira=v_inteira.get(), modelo_proporcao=v_proporcao.get(), modelo_distribuicao=rotulos_distribuicao.get(v_dist.get(), 'blocos'))
            gravar_config(cfg)
            v_msg.set(f'Salvos em {pasta}:\n{destino.name}\n{destino.with_suffix(".plt").name}')
            messagebox.showinfo('Pronto', f'PDF e PLT salvos em:\n{pasta}')
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Erro ao salvar', str(e))

    for variavel in (v_forma, v_tam, v_alt, v_folga, v_botton, v_raio, v_margem, v_inteira, v_dist, *v_cantos):
        variavel.trace_add('write', agendar)
    tela.bind('<Configure>', agendar)
    tela.bind('<Button-1>', clicou_na_previa)
    ttk.Button(quadro_previa.winfo_children()[0], text='Ampliar prévia', style='Discreto.TButton', command=ampliar).pack(side='right', padx=(0, px(12)))


# ---------------------------------------------------------------- autoteste

def _autoteste():
    import gerador_etiquetas as g
    gab = g.Gabarito()
    # 1) a conversão folha -> plotter reproduz o corte das etiquetas que já funciona na máquina
    originais = ler_contornos(PLT_ETIQUETAS.read_text(encoding='ascii', errors='ignore'))
    x0, y0 = MARCAS_PADRAO[:2]
    centros = [((min(b for _, b in c) + max(b for _, b in c)) / 2 / UNID + x0,
                (min(a for a, _ in c) + max(a for a, _ in c)) / 2 / UNID + y0) for c in originais]
    espacos = [(((r.x0 + r.x1) / 2) / PT, ((r.y0 + r.y1) / 2) / PT) for r in gab.espacos]
    pior = max(min(math.dist(c, e) for e in espacos) for c in centros)
    assert len(originais) == len(espacos) == 68 and pior < 1.0, (len(originais), pior)
    # 2) cada modelo: nada se sobrepõe, nada invade as marcas, e o PLT bate com o PDF
    for redondo in (True, False):
        for cm in TAMANHOS_CM:
            p = planejar(cm * 10, redondo)
            d, pts = p['tamanho'], p['centros']
            w, h = p['w'], p['h']
            fileira_de = [n for n, f in enumerate(p['fileiras']) for _ in f]
            for i, a in enumerate(pts):
                for j in range(i + 1, len(pts)):
                    b = pts[j]
                    minimo = d if redondo and fileira_de[i] == fileira_de[j] else d + p['folga']
                    if redondo:
                        assert math.dist(a, b) >= minimo - 1e-6, (cm, redondo, a, b)
                    else:
                        assert abs(a[0] - b[0]) >= w + p['folga'] - 1e-6 or abs(a[1] - b[1]) >= h + p['folga'] - 1e-6, (cm, a, b)
            ax0, ay0, ax1, ay1 = area_livre(p['marcas'], p['sangria'])
            assert all(ax0 - 1e-6 <= x - w / 2 and x + w / 2 <= ax1 + 1e-6 and ay0 - 1e-6 <= y - h / 2 and y + h / 2 <= ay1 + 1e-6
                       for x, y in pts), (cm, redondo)
            cortes = ler_contornos(gerar_plt(p))
            assert len(cortes) == (len(p['fileiras']) if redondo else len(pts))
            faca = [(b / UNID + p['marcas'][0], a / UNID + p['marcas'][1]) for c in cortes for a, b in c]
            assert min(min(c) for c in cortes) >= (0, 0)
            for q in pts:  # a faca dá a volta completa em cada adesivo
                if redondo:
                    angulos = sorted(math.degrees(math.atan2(y - q[1], x - q[0])) for x, y in faca if abs(math.dist((x, y), q) - d / 2) < 0.05)
                    buraco = max((b - a) % 360 for a, b in zip(angulos, angulos[1:] + angulos[:1]))
                    assert buraco < 3, (cm, q, buraco)
                else:
                    perto = [(x, y) for x, y in faca if abs(x - q[0]) <= w / 2 + 0.1 and abs(y - q[1]) <= h / 2 + 0.1]
                    assert max(x for x, _ in perto) >= q[0] + w / 2 - 0.1 and min(x for x, _ in perto) <= q[0] - w / 2 + 0.1, (cm, q)
                    assert max(y for _, y in perto) >= q[1] + h / 2 - 0.1 and min(y for _, y in perto) <= q[1] - h / 2 + 0.1, (cm, q)
            if redondo:  # nenhum salto da faca com a lâmina abaixada
                assert all(math.dist(c[i], c[i + 1]) < 0.45 * UNID for c in cortes for i in range(len(c) - 1))
            print(f'{nome_modelo(p):32} folga {p["folga"]:g} mm | marcas {"padrão" if p["marcas"] == MARCAS_PADRAO else "borda"}')
    for botton in BOTTONS:
        p = planejar_botton(botton)
        ax0, ay0, ax1, ay1 = area_livre(p['marcas'], 0)
        r = p['tamanho'] / 2
        assert all(ax0 - 1e-6 <= x - r and x + r <= ax1 + 1e-6 and ay0 - 1e-6 <= y - r and y + r <= ay1 + 1e-6 for x, y in p['centros'])
        assert all(math.dist(a, b) >= p['tamanho'] - 1e-6 for i, a in enumerate(p['centros']) for b in p['centros'][i + 1:])
        assert len(ler_contornos(gerar_plt(p))) == len(p['fileiras'])
        azul = preparar_adesivo(Image.new('RGB', (300, 300), (10, 20, 200)), p, zoom=0.5, dpi=100)
        assert azul.getpixel((azul.width // 2, 3))[:3] == (10, 20, 200)  # sem anel branco na volta
        print(f'{nome_modelo(p):38} folga {p["folga"]:g} mm')
    for p in [planejar(cm * 10, True) for cm in TAMANHOS_CM] + [planejar_botton(b) for b in BOTTONS]:
        for f, c in zip(p['fileiras'], caminhos(p)):  # fileira deitada, começando pela esquerda, de cima para baixo
            assert len({round(y, 6) for _, y in f}) == 1 and f[0] == min(f) and abs(c[0][0] - f[0][0]) < 1e-6
        assert [f[0][1] for f in p['fileiras']] == sorted(f[0][1] for f in p['fileiras'])
    for larg, alt in ((30, 50), (50, 30), (25, 100), (200, 20)):  # retângulos, inclusive girados
        p = planejar(larg, False, None, alt)
        assert {round(p['w']), round(p['h'])} == {larg, alt} and p['largura'] == larg and p['altura'] == alt
        assert all(max(abs(a[0] - b[0]) - p['w'], abs(a[1] - b[1]) - p['h']) >= p['folga'] - 1e-6
                   for i, a in enumerate(p['centros']) for b in p['centros'][i + 1:]), (larg, alt)
        art = preparar_adesivo(Image.new('RGB', (400, 300), (9, 9, 9)), p, dpi=50)
        assert abs(art.width / art.height / ((p['w'] + 2 * p['sangria']) / (p['h'] + 2 * p['sangria'])) - 1) < 0.05
        print(f'{nome_modelo(p):32} {"girado" if p["girado"] else "em pé"}')
    for girado in (False, True):  # só o superior esquerdo da etiqueta arredondado: vira o canto certo na folha
        q = _quadrado(100, 100, 50, 30, 5, cantos_na_folha((True, False, False, False), girado))
        vivo = lambda x, y: any(math.dist(pt, (x, y)) < 1e-6 for pt in q)
        vivos = {'se': vivo(75, 85), 'sd': vivo(125, 85), 'ie': vivo(75, 115), 'id': vivo(125, 115)}
        esperado = {'se': True, 'sd': True, 'ie': False, 'id': True} if girado else {'se': False, 'sd': True, 'ie': True, 'id': True}
        assert vivos == esperado, (girado, vivos)
    pq = planejar(40, False, None, 40)
    com = preparar_adesivo(Image.new('RGB', (200, 100), (0, 0, 255)), pq, dpi=50, margem=5, inteira=True)
    assert com.getpixel((2, 2))[:3] == (255, 255, 255) and com.getpixel((com.width // 2, com.height // 2))[:3] == (0, 0, 255)
    sem = preparar_adesivo(Image.new('RGB', (200, 100), (0, 0, 255)), pq, dpi=50)
    assert sem.getpixel((2, 2))[:3] == (0, 0, 255)  # sem margem a arte vai até a sangria
    assert len(_quadrado(0, 0, 30, 30, 0)) == 7 and len(_quadrado(0, 0, 30, 30, 3)) == 31
    assert len(planejar(30, True)['centros']) == 60 and len(planejar(40, True)['centros']) == 35
    pf = planejar(60, True)  # cor da folha: a página toda sai na cor escolhida, inclusive os cantos
    folha = montar_pdf(pf, gab.marcas, preparar_adesivo(Image.new('RGB', (100, 100), (240, 220, 200)), pf, dpi=50), fundo=(240, 220, 200))[0]
    pix = folha.get_pixmap(matrix=fitz.Matrix(0.5, 0.5), alpha=False)
    assert pix.pixel(pix.width - 2, pix.height - 2) == (240, 220, 200) and pix.pixel(1, pix.height // 2) == (240, 220, 200)
    logo = Image.new('RGB', (600, 600), (255, 255, 255))  # logo redondo em quadrado branco, com um furo branco dentro do desenho
    ImageDraw.Draw(logo).ellipse((100, 100, 500, 500), fill=(240, 220, 200), outline=(90, 40, 20), width=10)
    ImageDraw.Draw(logo).ellipse((280, 280, 320, 320), fill=(255, 255, 255))
    pr = planejar(60, True)
    for cor_folha, anel_esperado in (((240, 220, 200), (240, 220, 200)), (None, (255, 255, 255))):
        ad = preparar_adesivo(logo, pr, dpi=100, cor_folha=cor_folha)
        cx, cy, r = ad.width / 2, ad.height / 2, ad.width / 2
        anel = ad.getpixel((round(cx + 0.9 * r * 0.7071), round(cy + 0.9 * r * 0.7071)))[:3]
        assert max(abs(a - b) for a, b in zip(anel, anel_esperado)) <= 6, (cor_folha, anel)
        assert ad.getpixel((round(cx), round(cy)))[:3] == (255, 255, 255)  # o branco de dentro do desenho continua branco
    # 4) várias imagens na mesma cartela: a distribuição preenche a folha e cada imagem aparece só onde deve
    assert distribuir(21, [None] * 5) == [0] * 5 + [1] * 4 + [2] * 4 + [3] * 4 + [4] * 4, 'divide igual, o resto vai para as primeiras'
    assert distribuir(6, [None, None, None], 'alternadas') == [0, 1, 2, 0, 1, 2]
    assert distribuir(8, [2, None, None]) == [0, 0, 1, 1, 1, 2, 2, 2], 'fixas primeiro, automáticas dividem o resto'
    assert distribuir(5, [10, 3]) == [0] * 5, 'fixa maior que a folha é cortada na folha'
    assert distribuir(6, [1, 1]) == [0, 0, 0, 1, 1, 1], 'sem automática, completa imagem a imagem'
    assert distribuir(7, [3, 2, None], 'alternadas') == [0, 1, 2, 0, 1, 2, 0] and len(distribuir(0, [None])) == 0
    pm = planejar(60, True)
    cores = [(200, 30, 30), (30, 160, 60), (30, 60, 200)]
    ads = [preparar_adesivo(Image.new('RGB', (100, 100), c), pm, dpi=50) for c in cores]
    mapa = distribuir(len(pm['centros']), [None] * 3)
    folha = montar_pdf(pm, gab.marcas, ads, mapa=mapa)[0]
    assert len({i[0] for i in folha.get_images()}) == 3, 'uma imagem embutida por arte, reaproveitada nas repetições'
    pix = folha.get_pixmap(matrix=fitz.Matrix(0.5, 0.5), alpha=False)
    achados = []
    for (cx, cy), i in zip(pm['centros'], mapa):
        cor = pix.pixel(round(cx * PT * 0.5), round(cy * PT * 0.5))
        achados.append(max(abs(a - b) for a, b in zip(cor, cores[i])) <= 8)
    assert all(achados), 'cada posição saiu com a cor da imagem que o mapa mandou'
    assert len({i[0] for i in montar_pdf(pm, gab.marcas, ads[0])[0].get_images()}) == 1, 'uma imagem só continua funcionando como antes'
    print(f'autoteste OK | etiquetas 2027: maior diferença entre corte e gabarito {pior:.2f} mm')


if __name__ == '__main__':
    if sys.argv[1:] == ['biblioteca']:
        import gerador_etiquetas as g
        gerar_biblioteca(g.Gabarito().marcas, g.GABARITO)
        print('Pasta criada:', PASTA_CORTE)
    else:
        _autoteste()
