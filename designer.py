"""Aba Designer: monta a arte da etiqueta (fundo, textos e imagens) e entrega um PNG pronto.

Todas as medidas do desenho são frações da etiqueta, então a prévia é igual à arte final.
Autoteste: python designer.py
"""
import copy
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

BASE = Path(__file__).resolve().parent
RASCUNHO = BASE / 'design.json'  # o desenho em andamento, para não se perder ao fechar
PASTA_MODELOS = BASE / 'modelos'
PASTA_ARTES = Path.home() / 'OneDrive' / 'GRÁFICA' / 'Artes Etiquetas' / 'Adevisos Escolares PNG'
LARGURA_FINAL = 2480  # 600 dpi na etiqueta grande
TIPOS_IMAGEM = [('Imagens', '*.png *.jpg *.jpeg *.webp *.tif *.tiff'), ('Todos', '*.*')]


# ---------------------------------------------------------------- desenho

@lru_cache(maxsize=1)
def listar_fontes():
    """{nome: arquivo} das fontes instaladas no Windows (do sistema e do usuário)."""
    pastas = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts',
              Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'Windows' / 'Fonts']
    fontes = {}
    for pasta in pastas:
        for arquivo in sorted(pasta.glob('*')):
            if arquivo.suffix.lower() not in ('.ttf', '.otf', '.ttc'):
                continue
            try:
                familia, estilo = ImageFont.truetype(str(arquivo), 12).getname()
            except Exception:  # noqa: BLE001 - arquivo de fonte que o Pillow não lê
                continue
            fontes[familia if estilo in ('Regular', None) else f'{familia} {estilo}'] = str(arquivo)
    return dict(sorted(fontes.items(), key=lambda p: p[0].lower()))


def fonte_padrao():
    fontes = listar_fontes()
    for nome in ('Cooper Black', 'Comic Sans MS Bold', 'Arial Bold'):
        if nome in fontes:
            return fontes[nome]
    return next(iter(fontes.values()))


@lru_cache(maxsize=700)
def amostra(nome, arquivo, altura, cor):
    """O nome da fonte escrito com ela mesma (RGBA). None se ela não tem letras (fontes de símbolos)."""
    if any(s in nome.lower() for s in ('wingdings', 'webdings', 'symbol', 'marlett', 'mdl2', 'icons', 'mt extra', 'emoji')):
        return None
    try:
        fonte = ImageFont.truetype(arquivo, altura)
        vazio = fonte.getmask('\U0010fffd')
        falta = (vazio.size, bytes(vazio))
        for letra in 'Aae':
            m = fonte.getmask(letra)
            if not m.getbbox() or (m.size, bytes(m)) == falta:
                return None
        x0, y0, x1, y1 = fonte.getbbox(nome)
        img = Image.new('RGBA', (max(1, x1 - x0), max(1, y1 - y0)), ImageColor.getrgb(cor) + (0,))
        ImageDraw.Draw(img).text((-x0, -y0), nome, font=fonte, fill=cor)
    except (OSError, ValueError):
        return None
    if img.height > altura * 1.35:  # letras muito altas: reduz para caber na linha
        teto = round(altura * 1.35)
        img = img.resize((max(1, round(img.width * teto / img.height)), teto), Image.LANCZOS)
    return img


def novo_design():
    return {'fundo': {'cor': '#dff2dc', 'cor2': None, 'imagem': None, 'zoom': 1.0, 'x': 0.5, 'y': 0.5},
            'itens': [novo_texto('Nome da\nCriança', 0.62, 0.5)]}


def novo_texto(texto='Texto', x=0.5, y=0.5):
    return {'tipo': 'texto', 'texto': texto, 'fonte': fonte_padrao(), 'cor': '#ffffff', 'cor_contorno': '#f7b9c8',
            'contorno': 0.08, 'tamanho': 0.34, 'entrelinha': 1.0, 'alinhar': 'centro', 'giro': 0, 'x': x, 'y': y}


def nova_imagem(caminho, x=0.17, y=0.5):
    return {'tipo': 'imagem', 'caminho': str(caminho), 'tamanho': 0.9, 'borda': 0.0, 'cor_contorno': '#ffffff',
            'espelhar': False, 'giro': 0, 'x': x, 'y': y}


@lru_cache(maxsize=16)
def _abrir(caminho, _modificado):
    img = ImageOps.exif_transpose(Image.open(caminho)).convert('RGBA')
    caixa = img.getchannel('A').getbbox()  # tira a sobra transparente em volta do desenho
    return img.crop(caixa) if caixa else img


def abrir_imagem(caminho):
    return _abrir(str(caminho), os.path.getmtime(caminho))


@lru_cache(maxsize=64)
def _camada(chave, altura):
    """Um texto ou imagem já desenhado (RGBA), na escala de uma etiqueta com `altura` pixels."""
    item = json.loads(chave)
    if item['tipo'] == 'texto':
        corpo = max(4, round(item['tamanho'] * altura))
        fonte = ImageFont.truetype(item['fonte'], corpo)
        traco = round(item['contorno'] * corpo)
        linhas = item['texto'].split('\n')
        passo = corpo * item['entrelinha']
        larguras = [fonte.getlength(linha) for linha in linhas]
        folga = traco + corpo
        img = Image.new('RGBA', (int(max(larguras) + 2 * folga), int(passo * len(linhas) + 2 * folga)), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # primeiro todos os contornos, depois todas as letras: uma linha não cobre a outra
        alinhar = item.get('alinhar', 'centro')
        bloco = max(larguras)
        for contorno in ([True, False] if traco else [False]):
            cor = item['cor_contorno'] if contorno else item['cor']
            for i, linha in enumerate(linhas):
                y = folga + passo * (i + 0.5)
                palavras = linha.split()
                if alinhar == 'justificar' and i < len(linhas) - 1 and len(palavras) > 1:
                    # a última linha do parágrafo fica à esquerda, como em qualquer editor
                    vao = (bloco - sum(fonte.getlength(p) for p in palavras)) / (len(palavras) - 1)
                    x = folga
                    for p in palavras:
                        d.text((x, y), p, font=fonte, anchor='lm', fill=cor, stroke_width=traco if contorno else 0, stroke_fill=cor)
                        x += fonte.getlength(p) + vao
                    continue
                if alinhar in ('esquerda', 'justificar'):
                    ponto, ancora = folga, 'lm'
                elif alinhar == 'direita':
                    ponto, ancora = folga + bloco, 'rm'
                else:
                    ponto, ancora = folga + bloco / 2, 'mm'
                d.text((ponto, y), linha, font=fonte, anchor=ancora, fill=cor,
                       stroke_width=traco if contorno else 0, stroke_fill=cor)
    else:
        origem = abrir_imagem(item['caminho'])
        h = max(4, round(item['tamanho'] * altura))
        img = origem.resize((max(1, round(origem.width * h / origem.height)), h), Image.LANCZOS)
        if item['espelhar']:
            img = ImageOps.mirror(img)
        borda = round(item['borda'] * altura)
        if borda:  # contorno tipo adesivo: engorda a silhueta
            com_folga = ImageOps.expand(img, borda * 2, (0, 0, 0, 0))
            silhueta = com_folga.getchannel('A').filter(ImageFilter.GaussianBlur(borda / 1.8))
            silhueta = silhueta.point(lambda a: 255 if a > 9 else 0).filter(ImageFilter.GaussianBlur(0.8))
            img = Image.new('RGBA', com_folga.size, ImageColor.getrgb(item['cor_contorno']) + (0,))
            img.putalpha(silhueta)
            img.alpha_composite(com_folga)
    if item['giro']:
        img = img.rotate(item['giro'], expand=True, resample=Image.BICUBIC)
    caixa = img.getchannel('A').getbbox()
    if not caixa:
        return Image.new('RGBA', (1, 1), (0, 0, 0, 0))
    # corta por igual dos dois lados para o centro continuar no mesmo lugar
    dx = min(caixa[0], img.width - caixa[2])
    dy = min(caixa[1], img.height - caixa[3])
    return img.crop((dx, dy, img.width - dx, img.height - dy))


def camada(item, altura):
    fixo = {k: v for k, v in item.items() if k not in ('x', 'y')}
    if item['tipo'] == 'imagem':
        fixo['_modificado'] = os.path.getmtime(item['caminho'])
    return _camada(json.dumps(fixo, sort_keys=True), altura)


@lru_cache(maxsize=3)
def _fundo_pronto(chave, largura, altura, _modificado):
    return _montar_fundo(json.loads(chave), largura, altura)


def _fundo(f, largura, altura):
    """O fundo só é refeito quando ele mesmo muda: mexer em texto não custa nada."""
    mod = os.path.getmtime(f['imagem']) if f.get('imagem') else 0  # imagem que sumiu levanta OSError, como antes
    return _fundo_pronto(json.dumps(f, sort_keys=True), largura, altura, mod).copy()


def _montar_fundo(f, largura, altura):
    img = Image.new('RGB', (largura, altura), f['cor'])
    if f.get('cor2'):  # degradê de cima para baixo
        mascara = Image.linear_gradient('L').resize((largura, altura))
        img.paste(Image.new('RGB', (largura, altura), f['cor2']), mask=mascara)
    if f.get('imagem'):
        origem = abrir_imagem(f['imagem'])
        escala = max(largura / origem.width, altura / origem.height) * f['zoom']
        # recorta primeiro e amplia só o que aparece
        w, h = largura / escala, altura / escala
        x0, y0 = (origem.width - w) * f['x'], (origem.height - h) * f['y']
        parte = origem.resize((largura, altura), Image.LANCZOS, box=(x0, y0, x0 + w, y0 + h))
        img.paste(parte, mask=parte.getchannel('A'))
    return img


def renderizar(design, largura, proporcao):
    """Devolve (imagem RGB, caixas de cada item em pixels, avisos)."""
    altura = round(largura / proporcao)
    avisos, caixas = [], []
    try:
        img = _fundo(design['fundo'], largura, altura)
    except OSError:
        img = _fundo(dict(design['fundo'], imagem=None), largura, altura)
        avisos.append(f'Não encontrei a imagem de fundo: {design["fundo"]["imagem"]}')
    for item in design['itens']:
        try:
            c = camada(item, altura)
        except OSError:
            avisos.append(f'Não encontrei o arquivo: {item.get("caminho") or item.get("fonte")}')
            caixas.append(None)
            continue
        x0 = round(item['x'] * largura - c.width / 2)
        y0 = round(item['y'] * altura - c.height / 2)
        img.paste(c, (x0, y0), c)
        caixas.append((x0, y0, x0 + c.width, y0 + c.height))
    return img, caixas, avisos


def nome_da_arte(design):
    texto = next((i['texto'] for i in design['itens'] if i['tipo'] == 'texto' and i['texto'].strip()), 'Etiqueta')
    return re.sub(r'[\\/:*?"<>|]', '', ' '.join(texto.split()))[:60].strip(' .') or 'Etiqueta'


def caminho_livre(pasta, nome):
    destino, n = pasta / f'{nome}.png', 2
    while destino.exists():
        destino, n = pasta / f'{nome} ({n}).png', n + 1
    return destino


def ler_design(caminho):
    """Lê um modelo salvo; completa campos que faltem e recusa arquivo que não é modelo."""
    dados = json.loads(Path(caminho).read_text(encoding='utf-8'))
    design = {'fundo': {**novo_design()['fundo'], **dados['fundo']}, 'itens': []}
    for item in dados['itens']:
        base = novo_texto() if item['tipo'] == 'texto' else nova_imagem(item['caminho'])
        design['itens'].append({**base, **item})
    return design


# ---------------------------------------------------------------- interface

def lista_de_fontes(pai, fontes, ao_escolher):
    """Lista em que cada fonte aparece escrita com ela mesma. Só desenha as linhas visíveis."""
    import tkinter as tk
    from tkinter import ttk

    from PIL import ImageTk

    import tema
    px = tema.px
    linha = px(32)
    est = {'nomes': [], 'sel': None, 'fotos': [], 'agendado': False}
    tela = tk.Canvas(pai, background=tema.CAMPO, width=1, height=px(64), highlightthickness=px(1), takefocus=1,
                     highlightbackground=tema.BORDA, highlightcolor=tema.DESTAQUE_CLARO, yscrollincrement=linha)
    rolagem = ttk.Scrollbar(pai, command=tela.yview)

    def desenhar():
        est['agendado'] = False
        tela.delete('all')
        est['fotos'] = []
        topo = tela.canvasy(0)
        primeiro = max(0, int(topo // linha))
        for n in range(primeiro, min(len(est['nomes']), int((topo + tela.winfo_height()) // linha) + 1)):
            nome, y = est['nomes'][n], n * linha
            if n == est['sel']:
                tela.create_rectangle(0, y, tela.winfo_width(), y + linha, fill=tema.DESTAQUE, width=0)
            img = amostra(nome, fontes[nome], px(17), tema.TEXTO)
            if img is None:
                tela.create_text(px(10), y + linha // 2, anchor='w', text=f'{nome}  (símbolos)', fill=tema.SUAVE, font=tema.FONTE)
            else:
                est['fotos'].append(ImageTk.PhotoImage(img))
                tela.create_image(px(10), y + linha // 2, anchor='w', image=est['fotos'][-1])

    def agendar(*_):
        if not est['agendado']:
            est['agendado'] = True
            tela.after_idle(desenhar)

    def rolou_vista(a, b):
        rolagem.set(a, b)
        agendar()

    def ver():
        n, altura = est['sel'], tela.winfo_height()
        total = len(est['nomes']) * linha
        if n is None or altura < linha or total <= altura:
            return
        topo = tela.canvasy(0)
        if not (topo <= n * linha and (n + 1) * linha <= topo + altura):
            tela.yview_moveto(max(0, n * linha - (altura - linha) / 2) / total)

    def mostrar(nomes):
        est.update(nomes=list(nomes), sel=None)
        tela.configure(scrollregion=(0, 0, 1, len(est['nomes']) * linha))
        tela.yview_moveto(0)
        agendar()

    def marcar(nome):
        est['sel'] = est['nomes'].index(nome) if nome in est['nomes'] else None
        ver()
        agendar()

    def escolher(n):
        if 0 <= n < len(est['nomes']):
            est['sel'] = n
            ver()
            agendar()
            ao_escolher(est['nomes'][n])

    def clicou(ev):
        tela.focus_set()
        escolher(int(tela.canvasy(ev.y) // linha))

    def roda(ev):
        if len(est['nomes']) * linha > tela.winfo_height():
            tela.yview_scroll(-3 if ev.delta > 0 else 3, 'units')

    tela.configure(yscrollcommand=rolou_vista)
    tela.bind('<Configure>', lambda _e: (ver(), agendar()))
    tela.bind('<Button-1>', clicou)
    tela.bind('<MouseWheel>', roda)
    tela.bind('<Up>', lambda _e: escolher((est['sel'] or 0) - 1))
    tela.bind('<Down>', lambda _e: escolher(0 if est['sel'] is None else est['sel'] + 1))
    rolagem.pack(side='right', fill='y')
    tela.pack(side='left', fill='both', expand=True)
    return mostrar, marcar


def montar_aba(aba, proporcao, ao_gerar):
    """Desenha o editor dentro de `aba`. `ao_gerar(caminho_png)` recebe a arte pronta."""
    import tkinter as tk
    from tkinter import colorchooser, filedialog, messagebox, ttk

    from PIL import ImageTk

    import tema
    px = tema.px
    try:
        inicial = ler_design(RASCUNHO)
    except Exception:  # noqa: BLE001 - sem rascunho ainda
        inicial = novo_design()
    est = {'d': inicial, 'sel': 0 if inicial['itens'] else None, 'agendado': None, 'carregando': False,
           'caixas': [], 'origem': (0, 0), 'tamanho': (1, 1), 'arrasto': None, 'foto': None, 'gerados': set()}
    fontes = listar_fontes()
    nomes_fontes = {v: k for k, v in fontes.items()}

    def item():
        return None if est['sel'] is None else est['d']['itens'][est['sel']]

    quadro_previa, tela = tema.palco(aba, 'Sua etiqueta', 'A linha tracejada é a margem de segurança do corte')
    tela.configure(height=px(215))
    quadro_previa.pack(fill='x')
    v_msg = tk.StringVar(value='Clique em um item para selecionar. Arraste para mover; role o mouse para mudar o tamanho.')
    ttk.Label(quadro_previa, textvariable=v_msg, style='Suave.TLabel').pack(anchor='w', padx=px(4), pady=(px(8), 0))

    rodape = ttk.Frame(aba, style='Janela.TFrame')
    rodape.pack(side='bottom', fill='x', pady=(px(14), 0))
    corpo = ttk.Frame(aba, style='Janela.TFrame')
    corpo.pack(fill='both', expand=True, pady=(px(14), 0))
    col1, col2, col3 = (tema.cartao(corpo, 14, width=px(largura)) for largura in (290, 300, 380))
    col1.pack(side='left', fill='y')
    col1.pack_propagate(False)
    col3.pack(side='right', fill='y')
    col3.pack_propagate(False)
    col2.pack(side='left', fill='both', expand=True, padx=px(14))
    col2.pack_propagate(False)

    def lista_escura(pai, **kw):
        return tk.Listbox(pai, activestyle='none', exportselection=False, font=tema.FONTE, **tema.plano(**kw))

    def dupla(pai, opcoes, topo=6):
        b = ttk.Frame(pai)
        b.pack(fill='x', pady=(px(topo), 0))
        for i, (rotulo, comando) in enumerate(opcoes):
            ttk.Button(b, text=rotulo, command=comando, width=1).pack(side='left', expand=True, fill='x', padx=(px(6) if i else 0, 0))

    # coluna 1: itens e fundo
    tema.secao(col1, 'Itens da etiqueta', topo=0)
    lista_itens = lista_escura(col1, height=2)
    lista_itens.pack(fill='both', expand=True)
    dupla(col1, (('+ Texto', lambda: adicionar(novo_texto())), ('+ Imagem', lambda: adicionar_imagem())), 8)
    dupla(col1, (('↑ Frente', lambda: reordenar(1)), ('↓ Trás', lambda: reordenar(-1)), ('Excluir', lambda: excluir())))
    tema.secao(col1, 'Fundo', topo=14)
    dupla(col1, (('Cor...', lambda: cor_fundo('cor')), ('Degradê...', lambda: cor_fundo('cor2'))), 0)
    dupla(col1, (('Imagem...', lambda: imagem_fundo()), ('Limpar', lambda: limpar_fundo())))

    # coluna 2: texto e fonte
    tema.secao(col2, 'Escrita', topo=0)
    caixa_texto = tk.Text(col2, height=2, width=1, insertbackground=tema.TEXTO, font=('Segoe UI', 11),
                          padx=px(8), pady=px(6), undo=True, **tema.plano())
    caixa_texto.pack(fill='x')
    tema.secao(col2, 'Fonte', topo=12)
    ttk.Label(col2, text='Digite para procurar', style='Suave.TLabel').pack(anchor='w', pady=(0, px(4)))
    v_busca = tk.StringVar()
    ttk.Entry(col2, textvariable=v_busca).pack(fill='x', pady=(0, px(6)))
    q = ttk.Frame(col2)
    q.pack(fill='both', expand=True)
    mostrar_fontes, marcar_nome = lista_de_fontes(q, fontes, lambda nome: mudar('fonte', fontes[nome]))

    # coluna 3: aparência
    tema.secao(col3, 'Aparência', topo=0)
    dupla(col3, (('Cor da letra...', lambda: cor_item('cor')), ('Cor do contorno...', lambda: cor_item('cor_contorno'))), 0)
    dupla(col3, (('Conta-gotas: letra', lambda: conta_gotas('cor')), ('Conta-gotas: contorno', lambda: conta_gotas('cor_contorno'))))
    tema.secao(col3, 'Alinhamento do texto', topo=10)
    dupla(col3, (('Esquerda', lambda: mudar('alinhar', 'esquerda')), ('Centro', lambda: mudar('alinhar', 'centro')),
                 ('Direita', lambda: mudar('alinhar', 'direita')), ('Justificar', lambda: mudar('alinhar', 'justificar'))), 0)
    ajustes = ttk.Frame(col3)
    ajustes.pack(fill='x', pady=(px(10), 0))
    escalas, numeros = {}, {}
    for chave, rotulo, de, ate in (('tamanho', 'Tamanho', 0.08, 1.5), ('contorno', 'Contorno da letra', 0, 0.25),
                                   ('borda', 'Borda da imagem', 0, 0.08), ('entrelinha', 'Espaço entre linhas', 0.6, 1.6),
                                   ('giro', 'Girar', -180, 180)):
        linha = ttk.Frame(ajustes)
        linha.pack(fill='x', pady=px(4))
        ttk.Label(linha, text=rotulo, width=19, style='Suave.TLabel').pack(side='left')
        mult = 1 if chave == 'giro' else 100  # os campos mostram porcentagem (o giro, graus)
        v_num = tk.StringVar()
        spin = ttk.Spinbox(linha, textvariable=v_num, from_=de * mult, to=ate * mult, increment=1, width=6, justify='center')
        spin.pack(side='right', padx=(px(8), 0))
        escala = ttk.Scale(linha, from_=de, to=ate, orient='horizontal', length=px(100))
        escala.pack(side='left', fill='x', expand=True)
        escalas[chave] = escala
        numeros[chave] = (spin, v_num, mult)
    v_espelhar = tk.BooleanVar()
    ttk.Checkbutton(col3, text='Espelhar imagem', variable=v_espelhar, command=lambda: mudar('espelhar', v_espelhar.get())).pack(anchor='w', pady=(px(8), 0))

    for n, (rotulo, comando) in enumerate((('Novo', lambda: novo()), ('Abrir modelo...', lambda: abrir_modelo()),
                                           ('Salvar modelo...', lambda: salvar_modelo()))):
        ttk.Button(rodape, text=rotulo, style='Rodape.TButton', command=comando).pack(side='left', padx=(px(8) if n else 0, 0))
    ttk.Button(rodape, text='Gerar etiqueta', style='Gerar.TButton', command=lambda: gerar()).pack(side='right')

    def agendar(atraso=15):
        if not est['agendado']:
            est['agendado'] = aba.after(atraso, desenhar)

    def desenhar():
        est['agendado'] = None
        cw, ch = tela.winfo_width(), tela.winfo_height()
        if cw < 50 or ch < 50:
            return
        largura = int(min(cw - px(24), (ch - px(24)) * proporcao))
        try:
            img, caixas, avisos = renderizar(est['d'], largura, proporcao)
        except Exception as e:  # noqa: BLE001
            v_msg.set(f'Não foi possível desenhar: {e}')
            return
        ox, oy = (cw - img.width) // 2, (ch - img.height) // 2
        est.update(caixas=caixas, origem=(ox, oy), tamanho=img.size, foto=ImageTk.PhotoImage(img), previa=img)
        tela.delete('all')
        tela.create_image(ox, oy, anchor='nw', image=est['foto'])
        margem = img.height * 0.05  # guia de segurança do corte (não sai na arte)
        tela.create_rectangle(ox + margem, oy + margem, ox + img.width - margem, oy + img.height - margem, outline='#808080', dash=(2, 4))
        if est['sel'] is not None and caixas[est['sel']]:
            x0, y0, x1, y1 = caixas[est['sel']]
            tela.create_rectangle(ox + x0, oy + y0, ox + x1, oy + y1, outline=tema.CIANO, width=px(2), dash=(6, 3))
        if avisos:
            v_msg.set('\n'.join(avisos))
        try:
            RASCUNHO.write_text(json.dumps(est['d'], ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError as e:
            v_msg.set(f'Não consegui guardar o rascunho: {e}')

    def rotulo_item(i):
        if i['tipo'] == 'texto':
            return 'Texto: ' + ' '.join(i['texto'].split())
        return 'Imagem: ' + Path(i['caminho']).name

    def atualizar_lista():
        lista_itens.delete(0, 'end')
        for i in est['d']['itens']:
            lista_itens.insert('end', rotulo_item(i))
        if est['sel'] is not None:
            lista_itens.selection_set(est['sel'])
            lista_itens.see(est['sel'])

    def filtrar_fontes(*_):
        termo = v_busca.get().lower()
        mostrar_fontes(nome for nome in fontes if termo in nome.lower())
        marcar_fonte()

    def marcar_fonte():
        i = item()
        marcar_nome(nomes_fontes.get(i['fonte']) if i and i['tipo'] == 'texto' else None)

    def selecionar(n):
        est['sel'] = n
        i = item()
        est['carregando'] = True
        caixa_texto.configure(state='normal')
        caixa_texto.delete('1.0', 'end')
        eh_texto = bool(i) and i['tipo'] == 'texto'
        if eh_texto:
            caixa_texto.insert('1.0', i['texto'])
            caixa_texto.edit_reset()
        caixa_texto.configure(state='normal' if eh_texto else 'disabled')
        for chave, escala in escalas.items():
            if i is None:  # fundo selecionado
                ativo = chave == 'tamanho' and bool(est['d']['fundo']['imagem'])
                if ativo:
                    escala.set(est['d']['fundo']['zoom'])
            else:
                ativo = chave in i
                if ativo:
                    escala.set(i[chave])
            escala.state(['!disabled'] if ativo else ['disabled'])
            if ativo:
                mostrar_numero(chave)
            escala.master.pack_forget()  # só aparecem os ajustes que valem para o que está selecionado
            if ativo:
                escala.master.pack(fill='x', pady=px(4))
        v_espelhar.set(bool(i and i.get('espelhar')))
        atualizar_lista()
        marcar_fonte()
        est['carregando'] = False
        agendar()

    def mudar(chave, valor):
        if est['carregando']:
            return
        i = item()
        if i is None:
            if chave == 'tamanho' and est['d']['fundo']['imagem']:
                est['d']['fundo']['zoom'] = max(1.0, valor)
                agendar()
        elif chave in i:
            i[chave] = valor
            agendar()

    def texto_digitado(_=None):
        caixa_texto.edit_modified(False)
        i = item()
        if est['carregando'] or not i or i['tipo'] != 'texto':
            return
        i['texto'] = caixa_texto.get('1.0', 'end-1c')
        atualizar_lista()
        agendar(150)

    def adicionar(novo_item):
        est['d']['itens'].append(novo_item)
        selecionar(len(est['d']['itens']) - 1)

    def adicionar_imagem():
        caminho = filedialog.askopenfilename(title='Escolha a imagem (de preferência PNG sem fundo)', filetypes=TIPOS_IMAGEM)
        if not caminho:
            return
        try:
            abrir_imagem(caminho)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Imagem', f'Não consegui abrir essa imagem:\n{e}')
            return
        adicionar(nova_imagem(caminho))

    def excluir():
        if est['sel'] is None:
            return
        del est['d']['itens'][est['sel']]
        selecionar(min(est['sel'], len(est['d']['itens']) - 1) if est['d']['itens'] else None)

    def reordenar(passo):
        n, itens = est['sel'], est['d']['itens']
        if n is None or not 0 <= n + passo < len(itens):
            return
        itens[n], itens[n + passo] = itens[n + passo], itens[n]
        selecionar(n + passo)

    def escolher_cor(atual):
        return colorchooser.askcolor(color=atual, title='Escolha a cor')[1]

    def cor_item(chave):
        i = item()
        if not i or chave not in i:
            v_msg.set('Selecione um texto (ou uma imagem, para a cor da borda).')
            return
        cor = escolher_cor(i[chave])
        if cor:
            i[chave] = cor
            agendar()

    def conta_gotas(chave):
        i = item()
        if not i or chave not in i:
            v_msg.set('Selecione um texto para usar o conta-gotas.')
            return
        est['gota'] = chave
        tela.configure(cursor='crosshair')
        v_msg.set('Conta-gotas: clique na imagem, na cor que você quer usar. (Esc cancela)')

    def pegar_cor(ev):
        chave, est['gota'] = est['gota'], None
        tela.configure(cursor='')
        previa = est.get('previa')
        x, y = ev.x - est['origem'][0], ev.y - est['origem'][1]
        i = item()
        if not previa or not i or not (0 <= x < previa.width and 0 <= y < previa.height):
            v_msg.set('Conta-gotas cancelado: clique dentro da etiqueta.')
            return
        i[chave] = '#%02x%02x%02x' % previa.getpixel((int(x), int(y)))[:3]
        v_msg.set(f'Cor escolhida: {i[chave]}')
        agendar()

    def cor_fundo(chave):
        f = est['d']['fundo']
        cor = escolher_cor(f[chave] or f['cor'])
        if cor:
            f[chave] = cor
            if f['imagem']:
                v_msg.set('A imagem de fundo cobre a cor. Use "Limpar" para tirá-la.')
            agendar()

    def imagem_fundo():
        caminho = filedialog.askopenfilename(title='Imagem de fundo', filetypes=TIPOS_IMAGEM)
        if not caminho:
            return
        try:
            abrir_imagem(caminho)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Fundo', f'Não consegui abrir essa imagem:\n{e}')
            return
        est['d']['fundo'].update(imagem=caminho, zoom=1.0, x=0.5, y=0.5)
        selecionar(None)

    def limpar_fundo():
        est['d']['fundo'].update(imagem=None, cor2=None, zoom=1.0)
        selecionar(est['sel'])

    def trocar_design(d):
        est['d'] = d
        selecionar(0 if d['itens'] else None)

    def novo():
        if messagebox.askyesno('Novo', 'Começar uma etiqueta nova? O desenho atual será descartado (salve como modelo se quiser guardar).'):
            trocar_design(novo_design())

    def abrir_modelo():
        PASTA_MODELOS.mkdir(exist_ok=True)
        caminho = filedialog.askopenfilename(title='Abrir modelo', initialdir=str(PASTA_MODELOS), filetypes=[('Modelo', '*.json')])
        if caminho:
            try:
                trocar_design(ler_design(caminho))
            except Exception as e:  # noqa: BLE001
                messagebox.showerror('Modelo', f'Esse arquivo não é um modelo válido:\n{e}')

    def salvar_modelo():
        PASTA_MODELOS.mkdir(exist_ok=True)
        caminho = filedialog.asksaveasfilename(title='Salvar modelo', initialdir=str(PASTA_MODELOS), defaultextension='.json',
                                               initialfile=f'{nome_da_arte(est["d"])}.json', filetypes=[('Modelo', '*.json')])
        if caminho:
            try:
                Path(caminho).write_text(json.dumps(est['d'], ensure_ascii=False, indent=2), encoding='utf-8')
                v_msg.set(f'Modelo salvo: {caminho}')
            except OSError as e:
                messagebox.showerror('Modelo', str(e))

    def gerar():
        try:
            v_msg.set('Gerando a arte em alta qualidade...')
            aba.update_idletasks()
            img, _, avisos = renderizar(copy.deepcopy(est['d']), LARGURA_FINAL, proporcao)
            if avisos:
                messagebox.showerror('Falta um arquivo', '\n'.join(avisos))
                return
            pasta = PASTA_ARTES if PASTA_ARTES.is_dir() else BASE / 'artes'
            pasta.mkdir(parents=True, exist_ok=True)
            nome = nome_da_arte(est['d'])
            destino = pasta / f'{nome}.png'
            if destino not in est['gerados']:  # nunca sobrescreve arte que já existia antes
                destino = caminho_livre(pasta, nome)
            img.save(destino, dpi=(600, 600))
            est['gerados'].add(destino)
            v_msg.set(f'Arte salva: {destino}')
            ao_gerar(str(destino))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Erro ao gerar', str(e))

    def clicou(ev):
        tela.focus_set()
        if est.get('gota'):
            pegar_cor(ev)
            return
        x, y = ev.x - est['origem'][0], ev.y - est['origem'][1]
        achado = None
        for n in range(len(est['caixas']) - 1, -1, -1):
            c = est['caixas'][n]
            if c and c[0] <= x <= c[2] and c[1] <= y <= c[3]:
                achado = n
                break
        selecionar(achado)
        alvo = item() or est['d']['fundo']
        est['arrasto'] = (ev.x, ev.y, alvo['x'], alvo['y'])

    def arrastou(ev):
        if not est['arrasto']:
            return
        x0, y0, ix, iy = est['arrasto']
        dx, dy = (ev.x - x0) / est['tamanho'][0], (ev.y - y0) / est['tamanho'][1]
        i = item()
        if i:
            i['x'], i['y'] = min(max(ix + dx, 0), 1), min(max(iy + dy, 0), 1)
        elif est['d']['fundo']['imagem']:  # o fundo anda junto com o mouse
            f = est['d']['fundo']
            f['x'], f['y'] = min(max(ix - dx * 2, 0), 1), min(max(iy - dy * 2, 0), 1)
        agendar()

    def valor_da_escala(chave):
        v = float(escalas[chave].get())
        return round(v) if chave == 'giro' else round(v, 4)

    def mostrar_numero(chave):
        _, v_num, mult = numeros[chave]
        v_num.set(f'{round(float(escalas[chave].get()) * mult, 1):g}')

    def numero_digitado(chave, _=None):
        _, v_num, mult = numeros[chave]
        escala = escalas[chave]
        try:
            valor = float(v_num.get().replace(',', '.').replace('%', '')) / mult
        except ValueError:
            mostrar_numero(chave)
            return
        escala.set(min(max(valor, float(escala.cget('from'))), float(escala.cget('to'))))
        mostrar_numero(chave)
        mudar(chave, valor_da_escala(chave))

    def rolou(ev):
        escala = escalas['tamanho']
        if not escala.instate(['disabled']):
            fator = 1.04 if ev.delta > 0 else 1 / 1.04
            escala.set(min(max(float(escala.get()) * fator, escala.cget('from')), escala.cget('to')))
            mostrar_numero('tamanho')
            mudar('tamanho', float(escala.get()))

    def seta(dx, dy):
        i = item()
        if i:
            i['x'] += dx / est['tamanho'][0]
            i['y'] += dy / est['tamanho'][1]
            agendar()

    for chave, escala in escalas.items():
        escala.configure(command=lambda v, c=chave: (mostrar_numero(c), mudar(c, valor_da_escala(c))))
        spin = numeros[chave][0]
        spin.configure(command=lambda c=chave: numero_digitado(c))
        spin.bind('<Return>', lambda _e, c=chave: numero_digitado(c))
        spin.bind('<FocusOut>', lambda _e, c=chave: numero_digitado(c))
    caixa_texto.bind('<<Modified>>', texto_digitado)
    lista_itens.bind('<<ListboxSelect>>', lambda _e: lista_itens.curselection() and selecionar(lista_itens.curselection()[0]))
    v_busca.trace_add('write', filtrar_fontes)
    tela.bind('<Configure>', lambda _e: agendar())
    tela.bind('<Button-1>', clicou)
    tela.bind('<B1-Motion>', arrastou)
    tela.bind('<MouseWheel>', rolou)
    tela.bind('<Delete>', lambda _e: excluir())
    tela.bind('<Escape>', lambda _e: (est.update(gota=None), tela.configure(cursor='')))
    for tecla, d in (('Left', (-1, 0)), ('Right', (1, 0)), ('Up', (0, -1)), ('Down', (0, 1))):
        tela.bind(f'<{tecla}>', lambda _e, d=d: seta(*d))
    filtrar_fontes()
    selecionar(est['sel'])


def _autoteste():
    import tempfile
    d = novo_design()
    img, caixas, avisos = renderizar(d, LARGURA_FINAL, 3.386)
    assert img.size == (2480, 732) and not avisos and caixas[0]
    with tempfile.TemporaryDirectory() as pasta:
        figura = Path(pasta) / 'bola.png'
        base = Image.new('RGBA', (300, 300), (0, 0, 0, 0))
        ImageDraw.Draw(base).ellipse((50, 50, 250, 250), fill='#ff0000')
        base.save(figura)
        sem, com = nova_imagem(figura), dict(nova_imagem(figura), borda=0.04)
        extra = camada(com, 732).width - camada(sem, 732).width
        assert 40 <= extra <= 75, extra  # borda de ~29 px de cada lado
        d['itens'] = [com]
        d['fundo'].update(imagem=str(figura), zoom=2.0, cor2='#000000')
        assert not renderizar(d, 800, 3.386)[2]
        modelo = Path(pasta) / 'm.json'
        modelo.write_text(json.dumps(d), encoding='utf-8')
        assert ler_design(modelo) == d
        d['itens'][0]['caminho'] = str(Path(pasta) / 'sumiu.png')
        assert renderizar(d, 800, 3.386)[2]
        assert caminho_livre(Path(pasta), 'bola').name == 'bola (2).png'
    t = novo_texto('Ana Maria\nBia')
    t.update(contorno=0, cor='#000000')
    lado = {}
    for modo in ('esquerda', 'centro', 'direita', 'justificar'):
        c = camada(dict(t, alinhar=modo), 732).getchannel('A')
        linha_curta = c.crop((0, c.height * 3 // 4, c.width, c.height)).getbbox()  # "Bia", a linha de baixo
        lado[modo] = (linha_curta[0], c.width - linha_curta[2])
    assert lado['esquerda'][0] < lado['centro'][0] < lado['direita'][0], lado
    assert lado['justificar'][0] == lado['esquerda'][0]
    j = camada(dict(novo_texto('A B\nlinha comprida aqui'), contorno=0, alinhar='justificar'), 732)
    assert j.width > 100
    assert nome_da_arte({'itens': [novo_texto('Ana:\nPré/I')]}) == 'Ana PréI'
    todas = listar_fontes()
    sem = [n for n, a in todas.items() if amostra(n, a, 25, '#ffffff') is None]
    assert amostra('Arial', todas['Arial'], 25, '#ffffff').width > 40
    assert 'Wingdings' not in todas or 'Wingdings' in sem
    assert len(sem) < len(todas) // 4, sem
    print('autoteste OK |', len(todas), 'fontes |', len(sem), 'sem amostra:', ', '.join(sem))


if __name__ == '__main__':
    _autoteste()
