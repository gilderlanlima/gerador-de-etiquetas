"""Visual do programa: cores, fontes, medidas e os componentes arredondados usados pelas três abas."""
import ctypes

from PIL import Image, ImageDraw, ImageTk

# cores da marca: #134BF5, #24E9FF e #101A24
TOPO = '#101A24'
FUNDO = '#0A1118'
CARTAO = '#131D28'
CAMPO = '#0C141D'
BORDA = '#243446'
TEXTO = '#EAF0F7'
SUAVE = '#8FA0B5'
DESTAQUE = '#134BF5'
DESTAQUE_CLARO = '#2E61FF'
DESTAQUE_ESCURO = '#0E3CC9'
CIANO = '#24E9FF'
BOTAO = '#1E2C3C'
BOTAO_CLARO = '#293B4F'

FONTE = ('Segoe UI', 10)
FONTE_PEQUENA = ('Segoe UI', 9)
FONTE_FORTE = ('Segoe UI Semibold', 10)
FONTE_TITULO = ('Segoe UI Semibold', 14)
FONTE_BOTAO = ('Segoe UI Semibold', 11)

_escala = 1.0
_imagens = []  # o Tk não guarda referência das imagens


def preparar_dpi():
    """Chamar antes de criar a janela: sem isso o Windows estica o programa e ele fica borrado."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001 - Windows antigo
        pass


def px(n):
    """Medida desenhada para 100% convertida para a escala da tela."""
    return round(n * _escala)


def _foto(img):
    foto = ImageTk.PhotoImage(img)
    _imagens.append(foto)
    return foto


def _desenho(largura, altura, pintar):
    """Desenha em 4x e reduz, para as bordas saírem lisas."""
    img = Image.new('RGBA', (largura * 4, altura * 4), (0, 0, 0, 0))
    pintar(ImageDraw.Draw(img), 4)
    return _foto(img.resize((largura, altura), Image.LANCZOS))


def _caixa(lado, raio, cor, borda=None, espessura=1):
    return _desenho(lado, lado, lambda d, f: d.rounded_rectangle(
        (0, 0, lado * f - 1, lado * f - 1), raio * f, fill=cor, outline=borda, width=px(espessura) * f if borda else 0))


def _botao(estilo, nome, normal, cima, apertado, fundo, texto, fonte, recuo, borda=None):
    lado, raio = px(28), px(7)
    estilo.element_create(f'{nome}.fundo', 'image', _caixa(lado, raio, normal, borda),
                          ('pressed', _caixa(lado, raio, apertado, borda)), ('active', _caixa(lado, raio, cima, borda)),
                          border=px(9), padding=0, sticky='nsew')
    estilo.layout(nome, [(f'{nome}.fundo', {'sticky': 'nswe', 'children': [
        ('Button.padding', {'sticky': 'nswe', 'children': [('Button.label', {'sticky': 'nswe'})]})]})])
    estilo.configure(nome, background=fundo, foreground=texto, font=fonte, padding=recuo, anchor='center', focuscolor=fundo)
    estilo.map(nome, background=[('active', fundo)], foreground=[('active', TEXTO)])


def _indicadores(estilo):
    lado, largura = px(18), px(26)

    def marca(redondo, marcado):
        def pintar(d, f):
            area = (f, f, lado * f - f, lado * f - f)
            cor, borda = (DESTAQUE, DESTAQUE_CLARO) if marcado else (CAMPO, '#3A4F66')
            if redondo:
                d.ellipse(area, fill=cor, outline=borda, width=px(1) * f)
                if marcado:
                    d.ellipse([v * f for v in (lado * .32, lado * .32, lado * .68, lado * .68)], fill='#FFFFFF')
            else:
                d.rounded_rectangle(area, px(4) * f, fill=cor, outline=borda, width=px(1) * f)
                if marcado:
                    d.line([(lado * x * f, lado * y * f) for x, y in ((.26, .52), (.43, .69), (.75, .33))],
                           fill='#FFFFFF', width=px(2) * f, joint='curve')
        return _desenho(largura, lado, pintar)

    for nome, base, redondo in (('TRadiobutton', 'Radiobutton', True), ('TCheckbutton', 'Checkbutton', False)):
        estilo.element_create(f'{nome}.marca', 'image', marca(redondo, False), ('selected', marca(redondo, True)), sticky='w')
        estilo.layout(nome, [(f'{base}.padding', {'sticky': 'nswe', 'children': [
            (f'{nome}.marca', {'side': 'left', 'sticky': ''}), (f'{base}.label', {'side': 'left', 'sticky': 'nswe'})]})])
        estilo.configure(nome, background=CARTAO, foreground=TEXTO, padding=(0, px(2)))
        estilo.map(nome, background=[('active', CARTAO)])


def _deslizante(estilo):
    largura, altura, risco, pino = px(24), px(20), px(4), px(16)
    trilho = _desenho(largura, altura, lambda d, f: d.rounded_rectangle(
        (0, (altura - risco) // 2 * f, largura * f - 1, ((altura - risco) // 2 + risco) * f), risco * f // 2, fill='#2B3F55'))

    def bola(cor):
        return _desenho(pino, pino, lambda d, f: d.ellipse(
            (f, f, pino * f - f, pino * f - f), fill=cor, outline=DESTAQUE_CLARO, width=px(4) * f))

    estilo.element_create('Trilho.trough', 'image', trilho, border=(px(6), 0), sticky='ew')
    estilo.element_create('Pino.slider', 'image', bola('#FFFFFF'), ('active', bola(CIANO)), sticky='')
    estilo.layout('Horizontal.TScale', [('Trilho.trough', {'sticky': 'ew', 'children': [
        ('Pino.slider', {'side': 'left', 'sticky': ''})]})])
    estilo.configure('Horizontal.TScale', background=CARTAO)


def aplicar(raiz, estilo):
    """Configura os estilos de toda a janela."""
    global _escala
    _escala = max(1.0, raiz.winfo_fpixels('1i') / 96)
    estilo.theme_use('clam')
    raiz.configure(background=FUNDO)
    estilo.configure('.', background=CARTAO, foreground=TEXTO, fieldbackground=CAMPO, font=FONTE, bordercolor=BORDA,
                     lightcolor=CAMPO, darkcolor=CAMPO, troughcolor=CAMPO, focuscolor=CARTAO)
    estilo.configure('Janela.TFrame', background=FUNDO)
    estilo.configure('Topo.TFrame', background=TOPO)
    for nome, fundo, cor, fonte in (('TLabel', CARTAO, TEXTO, FONTE), ('Suave.TLabel', CARTAO, SUAVE, FONTE_PEQUENA),
                                    ('Forte.TLabel', CARTAO, TEXTO, FONTE_FORTE), ('Passo.TLabel', CARTAO, CIANO, FONTE_FORTE),
                                    ('Marca.TLabel', TOPO, TEXTO, FONTE_TITULO), ('Lema.TLabel', TOPO, SUAVE, FONTE_PEQUENA),
                                    ('Solto.TLabel', FUNDO, SUAVE, FONTE_PEQUENA)):
        estilo.configure(nome, background=fundo, foreground=cor, font=fonte)

    estilo.element_create('Cartao.fundo', 'image', _caixa(px(40), px(12), CARTAO, BORDA), border=px(14), padding=0, sticky='nsew')
    estilo.layout('Cartao.TFrame', [('Cartao.fundo', {'sticky': 'nswe'})])
    estilo.configure('Cartao.TFrame', background=FUNDO)

    lado, raio = px(28), px(7)
    estilo.element_create('Campo.fundo', 'image', _caixa(lado, raio, CAMPO, BORDA),
                          ('focus', _caixa(lado, raio, CAMPO, DESTAQUE_CLARO)), border=px(9), padding=0, sticky='nsew')
    estilo.layout('TEntry', [('Campo.fundo', {'sticky': 'nswe', 'children': [
        ('Entry.padding', {'sticky': 'nswe', 'children': [('Entry.textarea', {'sticky': 'nswe'})]})]})])
    estilo.configure('TEntry', background=CARTAO, foreground=TEXTO, insertcolor=TEXTO, padding=(px(10), px(7)),
                     selectbackground=DESTAQUE, selectforeground='#FFFFFF')
    estilo.map('TEntry', background=[('readonly', CARTAO)], fieldbackground=[('readonly', CARTAO)],
               foreground=[('readonly', TEXTO)])
    def seta(cor):  # a seta padrão tem fundo quadrado e estraga o canto arredondado
        return _desenho(px(14), px(10), lambda d, f: d.line(
            [(px(14) * x * f, px(10) * y * f) for x, y in ((.15, .3), (.5, .7), (.85, .3))], fill=cor, width=px(2) * f, joint='curve'))

    estilo.element_create('Seta.downarrow', 'image', seta(SUAVE), ('active', seta(TEXTO)), padding=0, sticky='')
    estilo.layout('TCombobox', [('Campo.fundo', {'sticky': 'nswe', 'children': [
        ('Seta.downarrow', {'side': 'right', 'sticky': ''}),
        ('Combobox.padding', {'sticky': 'nswe', 'children': [('Combobox.textarea', {'sticky': 'nswe'})]})]})])
    estilo.configure('TCombobox', background=CAMPO, foreground=TEXTO, insertcolor=TEXTO, 
                     padding=(px(10), px(6), px(8), px(6)), bordercolor=CAMPO, lightcolor=CAMPO, darkcolor=CAMPO)
    estilo.map('TCombobox', background=[('active', CAMPO)])
    for opcao, valor in (('background', CAMPO), ('foreground', TEXTO), ('selectBackground', DESTAQUE),
                         ('selectForeground', '#FFFFFF'), ('borderWidth', 0), ('font', FONTE)):
        raiz.option_add(f'*TCombobox*Listbox.{opcao}', valor)

    _botao(estilo, 'TButton', BOTAO, BOTAO_CLARO, BORDA, CARTAO, TEXTO, FONTE, (px(8), px(6)))
    _botao(estilo, 'Principal.TButton', DESTAQUE, DESTAQUE_CLARO, DESTAQUE_ESCURO, CARTAO, '#FFFFFF', FONTE_BOTAO, (px(16), px(10)))
    _botao(estilo, 'Gerar.TButton', DESTAQUE, DESTAQUE_CLARO, DESTAQUE_ESCURO, FUNDO, '#FFFFFF', FONTE_BOTAO, (px(34), px(9)))
    _botao(estilo, 'Rodape.TButton', BOTAO, BOTAO_CLARO, BORDA, FUNDO, TEXTO, FONTE, (px(14), px(7)))
    _botao(estilo, 'Discreto.TButton', CARTAO, BOTAO, BORDA, CARTAO, SUAVE, FONTE_PEQUENA, (px(8), px(5)), BORDA)
    _botao(estilo, 'Nav.TButton', TOPO, BOTAO, BORDA, TOPO, SUAVE, FONTE_FORTE, (px(18), px(7)))
    _botao(estilo, 'NavAtiva.TButton', DESTAQUE, DESTAQUE, DESTAQUE_ESCURO, TOPO, '#FFFFFF', FONTE_FORTE, (px(18), px(7)))

    _indicadores(estilo)
    _deslizante(estilo)

    estilo.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
        ('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})]})])
    estilo.configure('Vertical.TScrollbar', background=BOTAO_CLARO, troughcolor=CAMPO, bordercolor=CAMPO,
                     lightcolor=BOTAO_CLARO, darkcolor=BOTAO_CLARO, arrowsize=px(10), gripcount=0)
    # o Notebook só troca as telas; a navegação fica no cabeçalho
    estilo.layout('Limpo.TNotebook', [('Notebook.client', {'sticky': 'nswe'})])
    estilo.layout('Limpo.TNotebook.Tab', [])
    estilo.configure('Limpo.TNotebook', background=FUNDO, borderwidth=0, padding=0, tabmargins=0,
                     bordercolor=FUNDO, lightcolor=FUNDO, darkcolor=FUNDO)


def barra_escura(raiz):
    """Pinta a barra de título do Windows com a cor do cabeçalho."""
    try:
        raiz.update_idletasks()
        janela = ctypes.windll.user32.GetParent(raiz.winfo_id())
        r, g, b = (int(TOPO[i:i + 2], 16) for i in (1, 3, 5))
        for atributo, valor in ((20, 1), (35, b << 16 | g << 8 | r)):
            v = ctypes.c_int(valor)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(janela, atributo, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:  # noqa: BLE001 - fica a barra padrão
        pass


def cartao(pai, recuo=16, **kw):
    from tkinter import ttk
    return ttk.Frame(pai, style='Cartao.TFrame', padding=px(recuo), **kw)


def secao(pai, titulo, passo=None, topo=18):
    """Título de um bloco, com o número do passo em destaque."""
    from tkinter import ttk
    linha = ttk.Frame(pai)
    linha.pack(fill='x', pady=(px(topo), px(6)))
    if passo:
        ttk.Label(linha, text=f'{passo:02d}', style='Passo.TLabel').pack(side='left', padx=(0, px(8)))
    ttk.Label(linha, text=titulo, style='Forte.TLabel').pack(side='left')


def plano(**extra):
    """Opções para Listbox e Text no mesmo padrão dos campos."""
    return dict(background=CAMPO, foreground=TEXTO, selectbackground=DESTAQUE, selectforeground='#FFFFFF',
                relief='flat', borderwidth=0, highlightthickness=px(1), highlightbackground=BORDA,
                highlightcolor=DESTAQUE_CLARO, **extra)


def palco(pai, titulo, detalhe=''):
    """Cartão de pré-visualização. Devolve (cartão, canvas)."""
    import tkinter as tk
    from tkinter import ttk
    caixa = cartao(pai, 12)
    linha = ttk.Frame(caixa)
    linha.pack(fill='x', padx=px(4), pady=(0, px(8)))
    ttk.Label(linha, text=titulo, style='Forte.TLabel').pack(side='left')
    ttk.Label(linha, text=detalhe, style='Suave.TLabel').pack(side='right')
    tela = tk.Canvas(caixa, background=CAMPO, highlightthickness=0, width=1, height=1)
    tela.pack(fill='both', expand=True)
    return caixa, tela


def mostrar_folha(tela, foto):
    """Centraliza a folha no canvas, com sombra."""
    cx, cy = tela.winfo_width() // 2, tela.winfo_height() // 2
    x0, y0 = cx - foto.width() // 2, cy - foto.height() // 2
    tela.delete('all')
    tela.create_rectangle(x0 + px(5), y0 + px(6), x0 + foto.width() + px(5), y0 + foto.height() + px(6), fill='#04080C', width=0)
    tela.create_image(x0, y0, anchor='nw', image=foto)


def vazio(tela, titulo, detalhe):
    cx, cy = tela.winfo_width() // 2, tela.winfo_height() // 2
    tela.delete('all')
    tela.create_rectangle(cx - px(46), cy - px(104), cx + px(46), cy + px(22), outline='#35495F', dash=(4, 4), width=px(1))
    tela.create_text(cx, cy - px(41), text='A4', fill='#4A6480', font=FONTE_TITULO)
    tela.create_text(cx, cy + px(52), text=titulo, fill=TEXTO, font=FONTE_BOTAO)
    tela.create_text(cx, cy + px(78), text=detalhe, fill=SUAVE, font=FONTE_PEQUENA)
