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

from PIL import Image, ImageDraw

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


def planejar(tamanho_mm, redondo, folga_fixa=None):
    """Melhor aproveitamento. Empate: prefere as marcas padrão e depois a maior folga."""
    melhor = None
    for folga in ((folga_fixa,) if folga_fixa is not None else (1.0, 0.5, 0.1)):
        sangria = 0.0 if redondo else min(folga / 2, 1.0)  # no wave os círculos se encostam
        for marcas in (MARCAS_PADRAO, MARCAS_BORDA):
            ax0, ay0, ax1, ay1 = area_livre(marcas, sangria)
            for fileiras in _arranjos(tamanho_mm, folga, ax1 - ax0, ay1 - ay0, redondo):
                fileiras = [f for f in fileiras if f]
                pontos = [p for f in fileiras for p in f]
                chave = (len(pontos), marcas == MARCAS_PADRAO, folga, -len(fileiras))
                if pontos and (melhor is None or chave > melhor[0]):
                    # centraliza o conjunto na área livre
                    xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]
                    dx = ax0 + (ax1 - ax0 - (max(xs) + min(xs))) / 2
                    dy = ay0 + (ay1 - ay0 - (max(ys) + min(ys))) / 2
                    fileiras = [[(x + dx, y + dy) for x, y in f] for f in fileiras]
                    melhor = (chave, {'tamanho': tamanho_mm, 'redondo': redondo, 'folga': folga, 'sangria': sangria,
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


def _quadrado(cx, cy, d):
    """Corte de um quadrado de cantos arredondados, mais o sobrecorte no final."""
    r = d / 2
    c = min(CANTO_QUADRADO, r)
    meio = (cx - r, cy)
    pts = [meio]
    for qx, qy, inicio in ((cx - r + c, cy + r - c, 180), (cx + r - c, cy + r - c, 90),
                           (cx + r - c, cy - r + c, 0), (cx - r + c, cy - r + c, 270)):
        for k in range(7):
            ang = math.radians(inicio - 15 * k)
            pts.append((qx + c * math.cos(ang), qy + c * math.sin(ang)))
    return pts + [meio, (cx - r, cy + SOBRECORTE)]


def caminhos(plano):
    """Trajetos da faca (mm na folha), usados no PLT e na pré-visualização."""
    d = plano['tamanho']
    saida = []
    for n, fileira in enumerate(plano['fileiras']):
        if plano['redondo']:  # cobrinha: vai para a direita, volta para a esquerda e desce para a próxima
            saida.append(_onda(fileira, d))
        else:
            saida += [_quadrado(x, y, d) for x, y in (fileira[::-1] if n % 2 else fileira)]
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


def preparar_adesivo(img, plano, zoom=1.0, dpi=DPI_ARTE):
    """Imagem preenchendo o adesivo (com a sangria); redondo sai recortado em círculo."""
    lado = round((plano['tamanho'] + 2 * plano['sangria']) / 25.4 * dpi)
    escala = lado / min(img.size) * zoom
    w, h = max(1, round(img.width * escala)), max(1, round(img.height * escala))
    fundo = (255, 255, 255)
    if plano.get('botton'):  # arte reduzida: a volta do botton continua na cor da borda dela, sem anel branco
        rgb = img.convert('RGB')
        w0, h0 = rgb.size
        borda = [rgb.getpixel((x, y)) for x in range(0, w0, max(1, w0 // 50)) for y in (0, h0 - 1)]
        borda += [rgb.getpixel((x, y)) for y in range(0, h0, max(1, h0 // 50)) for x in (0, w0 - 1)]
        fundo = tuple(sorted(canal)[len(borda) // 2] for canal in zip(*borda))
    quadro = Image.new('RGB', (lado, lado), fundo)
    quadro.paste(img.resize((w, h), Image.LANCZOS), ((lado - w) // 2, (lado - h) // 2))
    if plano['redondo']:
        mascara = Image.new('L', (lado * 4, lado * 4), 0)
        ImageDraw.Draw(mascara).ellipse((0, 0, lado * 4 - 1, lado * 4 - 1), fill=255)
        quadro.putalpha(mascara.resize((lado, lado), Image.LANCZOS))
    return quadro


def montar_pdf(plano, marcas_gabarito, adesivo=None, mostrar_corte=False, guias=False):
    """Folha A4. Sem `adesivo` e com `mostrar_corte` vira o gabarito em branco."""
    doc = fitz.open()
    pg = doc.new_page(width=FOLHA[0] * PT, height=FOLHA[1] * PT)
    desenhar_marcas(pg, marcas_gabarito, plano['marcas'])
    if adesivo is not None:
        buf = io.BytesIO()
        adesivo.save(buf, 'PNG', compress_level=6)
        lado, xref = plano['tamanho'] + 2 * plano['sangria'], None
        for cx, cy in plano['centros']:
            r = fitz.Rect(cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2) * PT
            if xref is None:
                xref = pg.insert_image(r, stream=buf.getvalue())
            else:
                pg.insert_image(r, xref=xref)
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
    t = f'{plano["tamanho"] / 10:g}'.replace('.', ',')
    return f'{"Redondo" if plano["redondo"] else "Quadrado"} {t}x{t} cm - {len(plano["centros"])} un'


def salvar_par(plano, marcas_gabarito, destino_pdf, adesivo=None):
    """Grava o PDF e, com o mesmo nome, o PLT de corte."""
    destino_pdf = Path(destino_pdf)
    montar_pdf(plano, marcas_gabarito, adesivo, mostrar_corte=adesivo is None, guias=adesivo is None).save(str(destino_pdf), garbage=4, deflate=True)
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
    est = {'grande': None, 'pequena': None, 'agendado': None, 'foto': None}
    v_forma = tk.StringVar(value=cfg.get('modelo_forma', 'redondo'))
    v_tam = tk.StringVar(value=cfg.get('modelo_tamanho', '3'))
    v_folga = tk.BooleanVar(value=cfg.get('modelo_folga', False))
    v_botton = tk.IntVar(value=cfg.get('botton_tamanho', 44))
    v_arte = tk.StringVar()
    v_nome_arte = tk.StringVar(value='Nenhuma imagem escolhida')
    v_nome = tk.StringVar()
    v_msg = tk.StringVar(value='Escolha o tamanho e a imagem.' if bottons else 'Escolha o formato, o tamanho e a imagem.')
    v_info = tk.StringVar()

    lateral = tema.cartao(aba, 18, width=px(350))
    lateral.pack(side='left', fill='y')
    lateral.pack_propagate(False)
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
        for rotulo, valor in (('Redondo', 'redondo'), ('Quadrado', 'quadrado')):
            ttk.Radiobutton(linha, text=rotulo, value=valor, variable=v_forma).pack(side='left', padx=(0, px(14)))
        ttk.Label(linha, text='cm', style='Suave.TLabel').pack(side='right')
        ttk.Combobox(linha, textvariable=v_tam, width=5, values=[f'{t:g}'.replace('.', ',') for t in TAMANHOS_CM]).pack(side='right', padx=(0, px(6)))
    ttk.Checkbutton(lateral, text='Deixar 1 mm entre os cortes', variable=v_folga).pack(anchor='w', pady=(px(8), 0))
    ttk.Label(lateral, textvariable=v_info, wraplength=px(310), justify='left', style='Suave.TLabel').pack(anchor='w', pady=(px(6), 0))

    tema.secao(lateral, 'Imagem', 2, topo=14)
    ttk.Entry(lateral, textvariable=v_nome_arte, state='readonly', takefocus=False).pack(fill='x')
    ttk.Button(lateral, text='Escolher imagem...', command=lambda: escolher()).pack(fill='x', pady=(px(8), 0))
    escalas, confirmar = {}, []
    for chave, rotulo, de, ate, valor in (('zoom', 'Zoom', 50, 200, 100), ('sat', 'Saturação', 0, 30, cfg.get('saturacao', 10))):
        linha = ttk.Frame(lateral)
        linha.pack(fill='x', pady=(px(8), 0))
        ttk.Label(linha, text=rotulo, width=9, style='Suave.TLabel').pack(side='left')
        escala = ttk.Scale(linha, from_=de, to=ate, orient='horizontal')
        escala.set(valor)
        escala.pack(side='left', fill='x', expand=True)
        escalas[chave] = escala
        confirmar.append(campo_numero(linha, escala, lambda: agendar(), '+' if chave == 'sat' else ''))

    tema.secao(lateral, 'Nome do arquivo ou nº do pedido', 3, topo=14)
    ttk.Entry(lateral, textvariable=v_nome).pack(fill='x')

    atalhos = ttk.Frame(lateral)
    atalhos.pack(side='bottom', fill='x', pady=(px(8), 0))
    ttk.Button(atalhos, text='Última pasta usada', style='Discreto.TButton', command=lambda: abrir(Path(cfg.get('pasta_saida', pasta_padrao)))).pack(side='left', fill='x', expand=True)
    ttk.Button(atalhos, text='Modelos de corte', style='Discreto.TButton', command=lambda: abrir(PASTA_CORTE)).pack(side='left', fill='x', expand=True, padx=(px(8), 0))
    ttk.Button(lateral, text='Salvar PDF + PLT', style='Principal.TButton', command=lambda: salvar()).pack(side='bottom', fill='x')
    ttk.Label(lateral, textvariable=v_msg, wraplength=px(310), justify='left', style='Suave.TLabel').pack(side='bottom', anchor='w', pady=(0, px(10)))

    def plano_atual():
        if bottons:
            return planejar_botton(v_botton.get(), 1.0 if v_folga.get() else None)
        try:
            cm = float(v_tam.get().lower().split('x')[0].replace('cm', '').replace(',', '.').strip())
        except ValueError:
            raise ValueError('Digite o tamanho em centímetros, por exemplo 3 ou 3,5.') from None
        if not 1 <= cm <= 20:
            raise ValueError('Use um tamanho entre 1 e 20 cm.')
        return planejar(cm * 10, v_forma.get() == 'redondo', 1.0 if v_folga.get() else None)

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
            v_info.set(f'{len(plano["centros"])} adesivos por folha, {entre}.{perto}')
        try:
            adesivo = None
            if est['pequena'] is not None:
                adesivo = preparar_adesivo(aplicar_saturacao(est['pequena'], int(escalas['sat'].get())), plano,
                                           escalas['zoom'].get() / 100, dpi=120)
            doc = montar_pdf(plano, marcas_gabarito, adesivo, mostrar_corte=True, guias=True)
            folha = doc[0].rect
            fator = max(min((tela.winfo_width() - px(36)) / folha.width, (tela.winfo_height() - px(36)) / folha.height), 0.2)
            est['foto'] = tk.PhotoImage(data=doc[0].get_pixmap(matrix=fitz.Matrix(fator, fator), alpha=False).tobytes('png'))
            tema.mostrar_folha(tela, est['foto'])
            if est['grande'] is not None:
                dpi = min(est['grande'].size) / (plano['tamanho'] / 25.4) / (escalas['zoom'].get() / 100)
                v_msg.set(f'Atenção: imagem com pouca resolução (~{dpi:.0f} dpi).' if dpi < 200
                          else 'Tudo pronto para salvar.')
        except Exception as e:  # noqa: BLE001
            v_msg.set(f'Não foi possível montar a pré-visualização: {e}')

    def escolher():
        caminho = filedialog.askopenfilename(title='Escolha a imagem', initialdir=cfg.get('pasta_imagens', str(Path.home() / 'Desktop')),
                                             filetypes=[('Imagem ou PDF', '*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.webp'), ('Todos', '*.*')])
        if not caminho:
            return
        try:
            v_msg.set('Carregando a imagem...')
            aba.update_idletasks()
            est['grande'] = carregar_arte(caminho)
            est['pequena'] = carregar_arte(caminho, dpi_pdf=150, largura_max=700)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Imagem', f'Não consegui abrir essa imagem:\n{e}')
            return
        v_arte.set(caminho)
        v_nome_arte.set(Path(caminho).name)
        v_nome.set(Path(caminho).stem)
        cfg['pasta_imagens'] = str(Path(caminho).parent)
        gravar_config(cfg)
        agendar()

    def abrir(pasta):
        pasta.mkdir(parents=True, exist_ok=True)
        os.startfile(str(pasta))  # noqa: S606

    def salvar():
        for ajustar in confirmar:
            ajustar()
        if est['grande'] is None:
            messagebox.showwarning('Imagem', 'Escolha a imagem primeiro.')
            return
        nome = re.sub(r'[\\/:*?"<>|]', '', v_nome.get()).strip(' .')
        if not nome:
            messagebox.showwarning('Nome', 'Digite o nome do arquivo ou o número do pedido.')
            return
        try:
            plano = plano_atual()
            pasta = perguntar_pasta(cfg, pasta_padrao)
            if pasta is None:
                return
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f'{nome} - {nome_modelo(plano)}.pdf'
            if destino.exists() and not messagebox.askyesno('Arquivo existe', f'{destino.name} já existe. Substituir?'):
                return
            v_msg.set('Gerando em alta qualidade...')
            aba.update_idletasks()
            adesivo = preparar_adesivo(aplicar_saturacao(est['grande'], int(escalas['sat'].get())), plano, escalas['zoom'].get() / 100)
            salvar_par(plano, marcas_gabarito, destino, adesivo)
            if bottons:
                cfg['botton_tamanho'] = v_botton.get()
            else:
                cfg.update(modelo_forma=v_forma.get(), modelo_tamanho=v_tam.get(), modelo_folga=v_folga.get())
            gravar_config(cfg)
            v_msg.set(f'Salvos em {pasta}:\n{destino.name}\n{destino.with_suffix(".plt").name}')
            messagebox.showinfo('Pronto', f'PDF e PLT salvos em:\n{pasta}')
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Erro ao salvar', str(e))

    for variavel in (v_forma, v_tam, v_folga, v_botton):
        variavel.trace_add('write', agendar)
    tela.bind('<Configure>', agendar)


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
            fileira_de = [n for n, f in enumerate(p['fileiras']) for _ in f]
            for i, a in enumerate(pts):
                for j in range(i + 1, len(pts)):
                    b = pts[j]
                    dist = math.dist(a, b) if redondo else max(abs(a[0] - b[0]), abs(a[1] - b[1]))
                    minimo = d if redondo and fileira_de[i] == fileira_de[j] else d + p['folga']
                    assert dist >= minimo - 1e-6, (cm, redondo, dist, minimo)
            ax0, ay0, ax1, ay1 = area_livre(p['marcas'], p['sangria'])
            assert all(ax0 - 1e-6 <= x - d / 2 and x + d / 2 <= ax1 + 1e-6 and ay0 - 1e-6 <= y - d / 2 and y + d / 2 <= ay1 + 1e-6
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
                    for canto in ((q[0] - d / 2, q[1]), (q[0] + d / 2, q[1]), (q[0], q[1] - d / 2 + 0), (q[0], q[1] + d / 2)):
                        a, b = canto
                        assert any(abs(x - a) < d / 2 + 0.1 and abs(y - b) < d / 2 + 0.1 for x, y in faca)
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
    assert len(planejar(30, True)['centros']) == 60 and len(planejar(40, True)['centros']) == 35
    print(f'autoteste OK | etiquetas 2027: maior diferença entre corte e gabarito {pior:.2f} mm')


if __name__ == '__main__':
    if sys.argv[1:] == ['biblioteca']:
        import gerador_etiquetas as g
        gerar_biblioteca(g.Gabarito().marcas, g.GABARITO)
        print('Pasta criada:', PASTA_CORTE)
    else:
        _autoteste()
