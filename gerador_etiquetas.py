"""Gerador de etiquetas A4: troca a arte em todos os espaços do gabarito e salva em PDF.

Uso normal: duplo clique em "Gerar Etiquetas.bat".
Uso por linha de comando: python gerador_etiquetas.py ARTE PEDIDO SAIDA.pdf [saturacao_%]
"""
import io
import json
import os
import re
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # versões antigas do PyMuPDF
    import fitz

from PIL import Image, ImageEnhance

import designer
import modelos

BASE = Path(__file__).resolve().parent
GABARITO = BASE / 'gabarito' / 'GABARITO A4 sem arte.pdf'
CONFIG = BASE / 'config.json'
ICONE = BASE / 'assets' / 'icone.ico'
LOGO = BASE / 'assets' / 'logo.png'

SATURACAO_PADRAO = 10  # % de saturação extra (leve), pensado para vinil fosco
DPI_ARTE_PDF = 600
DPI_PREVIA = 110
TOLERANCIA_PROPORCAO = 0.02
FONTE_PEDIDO = 'hebo'  # Helvetica-Bold
TAMANHO_PEDIDO = 9
LARGURA_MAX_PEDIDO = 300  # número + código de barras
# Espaço do número do pedido (faixa em branco entre o bloco médio e o pequeno).
CENTRO_X_PEDIDO = 369.2
SEPARACAO_BARRAS = 12  # entre o número e o código; também é a zona de silêncio do código
ALTURA_BARRAS = 13  # a faixa tem ~18,8 pt: sobra ~1 mm acima e abaixo
MODULO_BARRAS = 0.85  # barra mais fina (0,30 mm)
MODULO_BARRAS_MIN = 0.6

# Code 128: larguras barra/espaço dos valores 0-105 (104 = início B) e a parada.
CODE128 = (
    '212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 '
    '123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 '
    '232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 '
    '313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 '
    '111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 '
    '111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 '
    '114311 411113 411311 113141 114131 311141 411131 211412 211214 211232'
).split()
CODE128_PARADA = '2331112'


class Gabarito:
    """Lê do PDF do gabarito: tamanho da folha, posição de cada etiqueta e as marcas de registro."""

    def __init__(self, caminho=GABARITO):
        pagina = fitz.open(str(caminho))[0]
        self.pagina_rect = fitz.Rect(pagina.rect)
        self.espacos, self.marcas, vistos = [], [], set()
        for d in pagina.get_drawings():
            chave = tuple(round(v, 2) for v in d['rect'])
            if chave in vistos:
                continue
            if d['type'] == 's' and len(d['items']) == 2 and all(i[0] == 'l' for i in d['items']):
                vistos.add(chave)
                self.espacos.append(fitz.Rect(d['rect']))
            elif d['type'] == 'f':
                vistos.add(chave)
                self.marcas.append(d)
        if not self.espacos:
            raise RuntimeError('O gabarito não tem espaços de etiqueta.')
        medios = [r for r in self.espacos if r.width > 150]
        pequenos = [r for r in self.espacos if r.height < r.width and r.width <= 150]
        self.faixa_pedido = (max(r.y1 for r in medios), min(r.y0 for r in pequenos))
        maior = max(self.espacos, key=lambda r: r.width * r.height)
        self.proporcao = max(maior.width, maior.height) / min(maior.width, maior.height)
        self.maior_lado_pt = max(max(r.width, r.height) for r in self.espacos)


def carregar_arte(caminho, dpi_pdf=DPI_ARTE_PDF, largura_max=None):
    """Abre PDF, PNG, JPG... e devolve uma imagem RGB (fundo transparente vira branco)."""
    caminho = Path(caminho)
    if caminho.suffix.lower() == '.pdf':
        pix = fitz.open(str(caminho))[0].get_pixmap(dpi=dpi_pdf, alpha=False, colorspace=fitz.csRGB)
        img = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    else:
        img = Image.open(caminho)
        img.load()
        if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
            img = img.convert('RGBA')
            fundo = Image.new('RGB', img.size, (255, 255, 255))
            fundo.paste(img, mask=img.split()[-1])
            img = fundo
        else:
            img = img.convert('RGB')
    if largura_max and max(img.size) > largura_max:
        fator = largura_max / max(img.size)
        img = img.resize((round(img.width * fator), round(img.height * fator)), Image.LANCZOS)
    return img


def ajustar_proporcao(img, proporcao):
    """Mesma proporção das etiquetas: pequena diferença estica; maior diferença corta no centro.

    Devolve (imagem, aviso ou None).
    """
    r = img.width / img.height
    if r < 1:  # arte em pé: gira para ficar deitada como as etiquetas
        img = img.rotate(90, expand=True)
        r = img.width / img.height
    desvio = r / proporcao - 1
    if abs(desvio) <= TOLERANCIA_PROPORCAO:
        return img, None
    if r > proporcao:
        nova_largura = round(img.height * proporcao)
        esq = (img.width - nova_largura) // 2
        img = img.crop((esq, 0, esq + nova_largura, img.height))
        lado = 'dos lados'
    else:
        nova_altura = round(img.width / proporcao)
        topo = (img.height - nova_altura) // 2
        img = img.crop((0, topo, img.width, topo + nova_altura))
        lado = 'de cima e de baixo'
    return img, f'A arte tem proporção diferente da etiqueta ({abs(desvio) * 100:.0f}%): foi cortado um pouco {lado}. Confira na pré-visualização.'


def aplicar_saturacao(img, percentual):
    return ImageEnhance.Color(img).enhance(1 + percentual / 100) if percentual else img


def code128(texto):
    """Larguras (em módulos) de barras e espaços alternados, começando por barra. Conjunto B."""
    if any(not 32 <= ord(c) <= 126 for c in texto):
        raise ValueError('O número do pedido tem caracteres que não cabem no código de barras (acentos, por exemplo).')
    valores = [104] + [ord(c) - 32 for c in texto]
    verificador = sum(v * max(i, 1) for i, v in enumerate(valores)) % 103
    return [int(n) for n in ''.join(CODE128[v] for v in valores + [verificador]) + CODE128_PARADA]


def desenhar_pedido(pg, faixa, pedido):
    """Número do pedido e, ao lado, o código de barras dele, centralizados na faixa em branco."""
    y_topo, y_base = faixa
    meio = (y_topo + y_base) / 2
    larguras = code128(pedido)
    tamanho = TAMANHO_PEDIDO
    largura_texto = fitz.get_text_length(pedido, fontname=FONTE_PEDIDO, fontsize=tamanho)
    modulo = min(MODULO_BARRAS, (LARGURA_MAX_PEDIDO - largura_texto - SEPARACAO_BARRAS) / sum(larguras))
    if modulo < MODULO_BARRAS_MIN:
        raise ValueError('Número do pedido longo demais: o código de barras ficaria ilegível.')
    x = CENTRO_X_PEDIDO - (largura_texto + SEPARACAO_BARRAS + modulo * sum(larguras)) / 2
    pg.insert_text((x, meio + tamanho * 0.35), pedido, fontname=FONTE_PEDIDO, fontsize=tamanho, color=(0, 0, 0))
    x += largura_texto + SEPARACAO_BARRAS
    sh = pg.new_shape()
    for i, n in enumerate(larguras):
        if i % 2 == 0:
            sh.draw_rect(fitz.Rect(x, meio - ALTURA_BARRAS / 2, x + n * modulo, meio + ALTURA_BARRAS / 2))
        x += n * modulo
    sh.finish(fill=(0, 0, 0), color=None)
    sh.commit()


def montar_pdf(gab, arte, pedido, saturacao):
    """Cria a folha: marcas de registro do gabarito + arte em cada espaço + número do pedido e código de barras."""
    arte, aviso = ajustar_proporcao(arte, gab.proporcao)
    arte = aplicar_saturacao(arte, saturacao)
    buf = io.BytesIO()
    arte.save(buf, 'PNG', compress_level=6)  # sem perda

    doc = fitz.open()
    pg = doc.new_page(width=gab.pagina_rect.width, height=gab.pagina_rect.height)

    modelos.desenhar_marcas(pg, gab.marcas)

    xref = None
    for r in gab.espacos:
        giro = 90 if r.height > r.width else 0
        if xref is None:
            xref = pg.insert_image(r, stream=buf.getvalue(), rotate=giro, keep_proportion=False)
        else:
            pg.insert_image(r, xref=xref, rotate=giro, keep_proportion=False)

    if pedido:
        desenhar_pedido(pg, gab.faixa_pedido, pedido)

    doc.set_metadata({'title': f'Etiquetas - pedido {pedido}', 'producer': 'Gerador de Etiquetas'})
    return doc, aviso


def dpi_efetivo(gab, arte):
    """Resolução da arte no maior tamanho em que ela é impressa (lado maior da etiqueta)."""
    return max(arte.size) / (gab.maior_lado_pt / 72)


def nome_de_arquivo(pedido):
    return re.sub(r'[^A-Za-z0-9_-]', '', pedido)


def salvar(doc, caminho):
    doc.save(str(caminho), garbage=4, deflate=True)


# ---------------------------------------------------------------- interface

def ler_config():
    try:
        return json.loads(CONFIG.read_text(encoding='utf-8'))
    except Exception:
        return {}


def gravar_config(cfg):
    try:
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


def abrir_janela():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    gab = Gabarito()
    cfg = ler_config()
    pasta_saida_padrao = str(Path.home() / 'Desktop' / 'Etiquetas Geradas')

    try:  # faz a barra de tarefas mostrar o ícone do programa, e não o do Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ideianobolso.gerador.etiquetas')
    except Exception:
        pass
    raiz = tk.Tk()
    raiz.title('Gerador de Etiquetas A4')
    try:
        raiz.iconbitmap(default=str(ICONE))
    except Exception:
        pass
    raiz.geometry('1060x800')
    raiz.minsize(980, 720)

    fundo, painel_cor, texto, suave, destaque = '#14181f', '#1d232c', '#e6eaf0', '#8b95a5', '#134BF5'
    raiz.configure(background=fundo)
    estilo = ttk.Style(raiz)
    estilo.theme_use('clam')
    estilo.configure('.', background=fundo, foreground=texto, fieldbackground=painel_cor, bordercolor='#2b3340',
                     lightcolor=painel_cor, darkcolor=painel_cor, troughcolor=painel_cor, font=('Segoe UI', 10))
    estilo.configure('TFrame', background=fundo)
    estilo.configure('TLabel', background=fundo, foreground=texto)
    estilo.configure('Suave.TLabel', background=fundo, foreground=suave)
    estilo.configure('TEntry', fieldbackground=painel_cor, foreground=texto, insertcolor=texto, padding=5)
    estilo.map('TEntry', fieldbackground=[('readonly', painel_cor)], foreground=[('readonly', texto)])
    estilo.configure('TButton', background='#2a3240', foreground=texto, padding=6, borderwidth=0, focusthickness=0)
    estilo.map('TButton', background=[('active', '#364054'), ('pressed', '#364054')])
    estilo.configure('Principal.TButton', background=destaque, foreground='#ffffff', font=('Segoe UI', 11, 'bold'))
    estilo.map('Principal.TButton', background=[('active', '#2f63ff'), ('pressed', '#0f3bd0')])
    estilo.configure('Horizontal.TScale', background=fundo, troughcolor=painel_cor)

    estado = {'arte_pequena': None, 'arte_grande': None, 'agendado': None, 'foto': None, 'dpi': 0}
    v_arte = tk.StringVar(value=cfg.get('ultima_arte', ''))
    v_pedido = tk.StringVar()
    v_sat = tk.IntVar(value=cfg.get('saturacao', SATURACAO_PADRAO))
    v_msg = tk.StringVar(value='Escolha a arte e digite o número do pedido.')

    estilo.configure('TNotebook', background=fundo, borderwidth=0, tabmargins=(14, 8, 14, 0))
    estilo.configure('TNotebook.Tab', background='#2a3240', foreground=suave, padding=(18, 7), font=('Segoe UI', 10, 'bold'))
    estilo.map('TNotebook.Tab', background=[('selected', destaque)], foreground=[('selected', '#ffffff')])
    abas = ttk.Notebook(raiz)
    abas.pack(fill='both', expand=True)
    aba_etiquetas = ttk.Frame(abas)
    abas.add(aba_etiquetas, text='Gerar Etiquetas')
    aba_designer = ttk.Frame(abas)
    abas.add(aba_designer, text='Designer')
    aba_modelos = ttk.Frame(abas)
    abas.add(aba_modelos, text='Modelos')

    lateral = ttk.Frame(aba_etiquetas, padding=14)
    lateral.pack(side='left', fill='y')
    painel = ttk.Frame(aba_etiquetas, padding=(0, 14, 14, 14))
    painel.pack(side='left', fill='both', expand=True)

    try:
        from PIL import ImageTk
        logo = Image.open(LOGO)
        logo.thumbnail((210, 160), Image.LANCZOS)
        estado['logo'] = ImageTk.PhotoImage(logo)
        ttk.Label(lateral, image=estado['logo']).pack(anchor='w', pady=(0, 14))
    except Exception:
        pass

    ttk.Label(lateral, text='1. Arte', font=('Segoe UI', 10, 'bold')).pack(anchor='w')
    ttk.Entry(lateral, textvariable=v_arte, width=38, state='readonly').pack(fill='x', pady=(2, 4))
    ttk.Button(lateral, text='Escolher arte...', command=lambda: escolher_arte()).pack(anchor='w')

    ttk.Label(lateral, text='2. Número do pedido', font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(16, 0))
    entrada_pedido = ttk.Entry(lateral, textvariable=v_pedido, width=30, font=('Segoe UI', 11))
    entrada_pedido.pack(fill='x', pady=(2, 0))
    ttk.Label(lateral, text='Ex.: 2612040HX1G2VH', style='Suave.TLabel').pack(anchor='w')

    ttk.Label(lateral, text='3. Saturação (vinil fosco)', font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(16, 0))
    linha = ttk.Frame(lateral)
    linha.pack(fill='x')
    escala = ttk.Scale(linha, from_=0, to=30, orient='horizontal')
    escala.set(v_sat.get())
    escala.pack(side='left', fill='x', expand=True)
    confirmar_sat = modelos.campo_numero(linha, escala, lambda: agendar_previa(), '+')

    ttk.Button(lateral, text='SALVAR PDF', style='Principal.TButton', command=lambda: salvar_pdf()).pack(fill='x', pady=(22, 4), ipady=8)
    ttk.Button(lateral, text='Abrir última pasta usada', command=lambda: abrir_pasta()).pack(fill='x')
    ttk.Label(lateral, textvariable=v_msg, wraplength=300, justify='left', style='Suave.TLabel').pack(anchor='w', pady=(14, 0))

    tela = tk.Canvas(painel, background='#0d1015', highlightthickness=0)
    tela.pack(fill='both', expand=True)

    def agendar_previa(*_):
        if estado['agendado']:
            raiz.after_cancel(estado['agendado'])
        estado['agendado'] = raiz.after(350, previa)

    def previa():
        estado['agendado'] = None
        if not estado['arte_pequena']:
            return
        try:
            doc, aviso = montar_pdf(gab, estado['arte_pequena'], v_pedido.get().strip(), int(escala.get()))
            pix = doc[0].get_pixmap(dpi=DPI_PREVIA, alpha=False)
            largura_tela = max(tela.winfo_width(), 200)
            altura_tela = max(tela.winfo_height(), 200)
            fator = min(largura_tela / pix.width, altura_tela / pix.height, 1.0)
            if fator < 1.0:
                pix = doc[0].get_pixmap(matrix=fitz.Matrix(DPI_PREVIA / 72 * fator, DPI_PREVIA / 72 * fator), alpha=False)
            estado['foto'] = tk.PhotoImage(data=pix.tobytes('png'))
            tela.delete('all')
            tela.create_image(largura_tela // 2, altura_tela // 2, image=estado['foto'])
            partes = []
            if aviso:
                partes.append(aviso)
            if estado['dpi'] and estado['dpi'] < 200:
                partes.append(f'Atenção: arte com pouca resolução (~{estado["dpi"]:.0f} dpi). Prefira um arquivo maior.')
            if partes:
                v_msg.set('\n'.join(partes))
            elif estado['arte_grande']:
                v_msg.set(f'Pré-visualização pronta. Resolução da arte: ~{estado["dpi"]:.0f} dpi.')
        except Exception as e:  # noqa: BLE001
            v_msg.set(f'Não foi possível montar a pré-visualização: {e}')

    def escolher_arte():
        inicial = str(Path(v_arte.get()).parent) if v_arte.get() else cfg.get('pasta_artes', str(Path.home() / 'Desktop'))
        caminho = filedialog.askopenfilename(
            title='Escolha a arte', initialdir=inicial,
            filetypes=[('Arte', '*.pdf *.png *.jpg *.jpeg *.tif *.tiff *.webp'), ('Todos', '*.*')])
        if caminho:
            carregar(caminho)

    def carregar(caminho):
        try:
            v_msg.set('Carregando a arte...')
            raiz.update_idletasks()
            estado['arte_grande'] = carregar_arte(caminho)
            estado['arte_pequena'] = carregar_arte(caminho, dpi_pdf=150, largura_max=1400)
            estado['dpi'] = dpi_efetivo(gab, estado['arte_grande'])
            v_arte.set(caminho)
            cfg['ultima_arte'] = caminho
            cfg['pasta_artes'] = str(Path(caminho).parent)
            gravar_config(cfg)
            previa()
        except Exception as e:  # noqa: BLE001
            estado['arte_grande'] = estado['arte_pequena'] = None
            messagebox.showerror('Arte', f'Não consegui abrir essa arte:\n{e}')

    def abrir_pasta():
        pasta = Path(cfg.get('pasta_saida', pasta_saida_padrao))
        pasta.mkdir(parents=True, exist_ok=True)
        os.startfile(str(pasta))  # noqa: S606

    def salvar_pdf():
        confirmar_sat()
        pedido = v_pedido.get().strip()
        if not estado['arte_grande']:
            messagebox.showwarning('Arte', 'Escolha a arte primeiro.')
            return
        if not nome_de_arquivo(pedido):
            messagebox.showwarning('Pedido', 'Digite o número do pedido.')
            entrada_pedido.focus_set()
            return
        pasta = modelos.perguntar_pasta(cfg, pasta_saida_padrao)
        if pasta is None:
            return
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / f'{nome_de_arquivo(pedido)}.pdf'
        if destino.exists() and not messagebox.askyesno('Arquivo existe', f'{destino.name} já existe. Substituir?'):
            return
        try:
            v_msg.set('Gerando o PDF em alta qualidade...')
            raiz.update_idletasks()
            doc, aviso = montar_pdf(gab, estado['arte_grande'], pedido, int(escala.get()))
            salvar(doc, destino)
            cfg['saturacao'] = int(escala.get())
            gravar_config(cfg)
            v_msg.set(f'Salvo: {destino}' + (f'\n{aviso}' if aviso else ''))
            messagebox.showinfo('Pronto', f'PDF salvo:\n{destino}')
        except Exception as e:  # noqa: BLE001
            messagebox.showerror('Erro ao salvar', str(e))

    def arte_do_designer(caminho):
        abas.select(aba_etiquetas)
        carregar(caminho)
        entrada_pedido.focus_set()

    estilo.configure('TCheckbutton', background=fundo, foreground=texto)
    estilo.map('TCheckbutton', background=[('active', fundo)])
    try:
        designer.montar_aba(aba_designer, gab.proporcao, (fundo, painel_cor, texto, destaque), arte_do_designer)
    except Exception as e:  # noqa: BLE001 - o gerador continua funcionando sem o editor
        ttk.Label(aba_designer, text=f'O Designer não abriu: {e}', padding=20).pack()

    for tipo in ('TRadiobutton', 'TCombobox'):
        estilo.configure(tipo, background=fundo, foreground=texto, fieldbackground=painel_cor, arrowcolor=texto)
    estilo.map('TRadiobutton', background=[('active', fundo)])
    for tipo in ('TRadiobutton', 'TCheckbutton'):  # marcado em azul, desmarcado escuro
        estilo.map(tipo, indicatorbackground=[('selected', destaque), ('!selected', painel_cor)],
                   indicatorforeground=[('selected', '#ffffff'), ('!selected', painel_cor)])
    try:
        modelos.montar_aba(aba_modelos, gab.marcas, (fundo, painel_cor, texto, destaque), carregar_arte,
                           aplicar_saturacao, cfg, gravar_config, pasta_saida_padrao)
    except Exception as e:  # noqa: BLE001
        ttk.Label(aba_modelos, text=f'A aba Modelos não abriu: {e}', padding=20).pack()

    v_pedido.trace_add('write', agendar_previa)
    tela.bind('<Configure>', agendar_previa)
    if v_arte.get() and Path(v_arte.get()).exists():
        raiz.after(200, lambda: carregar(v_arte.get()))
    entrada_pedido.focus_set()
    raiz.mainloop()


def linha_de_comando(args):
    arte, pedido, saida = args[0], args[1], args[2]
    saturacao = float(args[3]) if len(args) > 3 else SATURACAO_PADRAO
    gab = Gabarito()
    img = carregar_arte(arte)
    doc, aviso = montar_pdf(gab, img, pedido, saturacao)
    salvar(doc, saida)
    print(f'OK {saida} | espaços: {len(gab.espacos)} | resolução ~{dpi_efetivo(gab, img):.0f} dpi' + (f' | {aviso}' if aviso else ''))


if __name__ == '__main__':
    if len(sys.argv) >= 4:
        linha_de_comando(sys.argv[1:])
    else:
        abrir_janela()
