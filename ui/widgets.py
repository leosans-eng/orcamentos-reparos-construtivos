import ctypes
import sys
import tkinter as tk
from datetime import datetime, timedelta, timezone
from tkinter import ttk

from app_paths import icon_path
from core.texto_busca import texto_busca

COR_BORDA_PADRAO = "#006699"
COR_BORDA_HOVER = "#004466"
COR_FUNDO_CARTAO = "#ffffff"
COR_FUNDO_HOVER = "#f5fafc"
COR_TITULO_PADRAO = "#006699"
COR_TITULO_HOVER = "#004466"

PLACEHOLDER_ESTADO = "— Selecione —"
FUSO_HORARIO_BRASIL = timezone(timedelta(hours=-3))


def formatar_data_iso_brasil(iso_texto: str) -> str:
    """Formata data/hora ISO (UTC) para exibição em GMT-3."""
    if not iso_texto:
        return "—"
    try:
        texto = str(iso_texto).replace("Z", "+00:00")
        dt = datetime.fromisoformat(texto)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(FUSO_HORARIO_BRASIL).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(iso_texto)


def valores_combo_estado(estados):
    return [PLACEHOLDER_ESTADO] + list(estados)


def estado_do_combo(valor):
    texto = (valor or "").strip()
    if not texto or texto == PLACEHOLDER_ESTADO:
        return ""
    return texto


def aplicar_icone_janela(janela):
    """Aplica o ícone do ORC em janelas pop-up (Toplevel)."""
    icone = icon_path()
    if icone is None:
        return
    try:
        janela.iconbitmap(icone)
    except tk.TclError:
        pass


def preparar_toplevel(janela):
    """Oculta o Toplevel até centralizar_janela exibi-lo na posição correta."""
    try:
        janela.withdraw()
    except tk.TclError:
        pass


def _obter_area_util_tela(janela, parent=None):
    """Retorna (x, y, largura, altura) da área visível do monitor (sem barra de tarefas)."""
    referencia = janela
    if parent is not None:
        try:
            if parent.winfo_exists():
                referencia = parent
        except tk.TclError:
            pass

    if sys.platform == "win32":
        try:
            class RECT(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_ulong),
                    ("rcMonitor", RECT),
                    ("rcWork", RECT),
                    ("dwFlags", ctypes.c_ulong),
                ]

            user32 = ctypes.windll.user32
            hwnd = int(referencia.winfo_id())
            monitor = user32.MonitorFromWindow(hwnd, 2)
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                area = info.rcWork
                return (
                    area.left,
                    area.top,
                    area.right - area.left,
                    area.bottom - area.top,
                )
        except (AttributeError, OSError, tk.TclError, TypeError, ValueError):
            pass

    try:
        return (
            referencia.winfo_vrootx(),
            referencia.winfo_vrooty(),
            referencia.winfo_vrootwidth(),
            referencia.winfo_vrootheight(),
        )
    except tk.TclError:
        pass

    return 0, 0, janela.winfo_screenwidth(), janela.winfo_screenheight()


def _parse_wm_size(janela):
    try:
        tamanho = str(janela.wm_geometry() or "").split("+", 1)[0].split("-", 1)[0]
        if "x" in tamanho:
            partes = tamanho.lower().split("x")
            return int(float(partes[0])), int(float(partes[1]))
    except (TypeError, ValueError, IndexError):
        pass
    return None, None


def _dimensoes_janela(janela, largura=None, altura=None):
    """Largura/altura alvo sem mapear a janela (evita o salto na tela)."""
    janela.update_idletasks()
    req_w = max(int(janela.winfo_reqwidth()), 1)
    req_h = max(int(janela.winfo_reqheight()), 1)
    geo_w, geo_h = _parse_wm_size(janela)
    mapped = False
    try:
        mapped = bool(janela.winfo_ismapped())
    except tk.TclError:
        pass
    atual_w = janela.winfo_width()
    atual_h = janela.winfo_height()

    # Toplevel oculto costuma ficar em 200x200 (padrão do Tk). Esse valor não
    # pode ganhar do reqheight, senão o diálogo fica cortado — ou, se o
    # conteúdo for menor, infla a janela e deixa um rodapé vazio.
    def _escolher(explicito, req, geo, atual):
        if explicito is not None:
            return max(int(explicito), 1)
        valor = req
        if geo and geo > valor and geo > 200:
            valor = geo
        if mapped and atual > valor and atual > 200:
            valor = atual
        return max(int(valor), 1)

    return (
        _escolher(largura, req_w, geo_w, atual_w),
        _escolher(altura, req_h, geo_h, atual_h),
    )


def _relayout_pack(janela):
    """Refaz o pack dos filhos diretos após a janela ganhar o tamanho real.

    Com a janela oculta o Tk costuma alocar 200x200. Os widgets extras ficam
    com altura 1 e o packer não redistribui quando o tamanho muda — só depois
    de um pack_forget/pack com a janela já mapeada.
    """
    filhos = []
    for filho in janela.winfo_children():
        try:
            info = filho.pack_info()
        except tk.TclError:
            continue
        if info:
            filhos.append((filho, info))
    if not filhos:
        return
    for filho, _info in filhos:
        filho.pack_forget()
    for filho, info in filhos:
        filho.pack(**info)
    janela.update_idletasks()


def centralizar_janela(janela, parent=None, *, largura=None, altura=None):
    """Posiciona e só então exibe a janela, já no tamanho certo."""
    largura, altura = _dimensoes_janela(janela, largura, altura)
    area_x, area_y, area_largura, area_altura = _obter_area_util_tela(janela, parent)
    x = area_x + max(0, (area_largura - largura) // 2)
    y = area_y + max(0, (area_altura - altura) // 2)
    geometria = f"{largura}x{altura}+{x}+{y}"
    janela.geometry(geometria)
    janela.update_idletasks()
    try:
        janela.deiconify()
    except tk.TclError:
        pass
    janela.update_idletasks()
    # No Windows o tamanho definido com a janela oculta às vezes é ignorado.
    if janela.winfo_width() < largura or janela.winfo_height() < altura:
        janela.geometry(geometria)
        janela.update_idletasks()
    _relayout_pack(janela)


def focar_entrada_apos_exibir(entrada, *, selecionar=False):
    """Coloca o foco no campo após a janela ser exibida e centralizada."""
    def aplicar():
        try:
            if not entrada.winfo_exists():
                return
            entrada.focus_set()
            if selecionar:
                entrada.select_range(0, "end")
                entrada.icursor("end")
        except tk.TclError:
            pass

    entrada.after_idle(aplicar)


def perguntar_texto(
    parent,
    titulo,
    mensagem,
    valor_inicial="",
    texto_ok="OK",
    *,
    largura_entrada=44,
    minsize=None,
    padding=(16, 14),
):
    """Diálogo de entrada de texto com ícone do ORC (substitui simpledialog.askstring)."""
    from ui.temas import aplicar_chrome_dialogo

    resultado: list[str | None] = [None]
    dialog = tk.Toplevel(parent)
    preparar_toplevel(dialog)
    cores, estilos = aplicar_chrome_dialogo(dialog)
    dialog.title(titulo)
    aplicar_icone_janela(dialog)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.resizable(bool(minsize), False)
    if minsize:
        dialog.minsize(*minsize)

    painel = tk.Frame(dialog, bg=cores.fundo, padx=padding[0], pady=padding[1])
    painel.pack(fill="x")

    tk.Label(
        painel,
        text=mensagem,
        bg=cores.fundo,
        fg=cores.texto,
        justify="left",
        anchor="w",
    ).pack(fill="x", pady=(0, 8))

    var_texto = tk.StringVar(value=valor_inicial)
    entrada = ttk.Entry(painel, textvariable=var_texto, width=largura_entrada)
    entrada.pack(fill="x", pady=(0, 12))

    linha_botoes = ttk.Frame(painel)
    linha_botoes.pack(fill="x")

    def cancelar():
        dialog.destroy()

    def confirmar():
        resultado[0] = var_texto.get()
        dialog.destroy()

    criar_botao_cancelar(linha_botoes, cancelar).pack(side="right", padx=(6, 0))
    ttk.Button(linha_botoes, text=texto_ok, command=confirmar, style=estilos.adicionar).pack(
        side="right"
    )

    entrada.bind("<Return>", lambda _e: confirmar())
    entrada.bind("<Escape>", lambda _e: cancelar())
    dialog.protocol("WM_DELETE_WINDOW", cancelar)
    centralizar_janela(dialog, parent)
    focar_entrada_apos_exibir(entrada, selecionar=True)
    parent.wait_window(dialog)
    return resultado[0]


def perguntar_escolha(parent, titulo, mensagem, opcoes):
    """Diálogo com um botão por opção. Retorna a opção escolhida ou None."""
    from ui.temas import aplicar_chrome_dialogo

    escolhido = {"valor": None}
    dialog = tk.Toplevel(parent)
    preparar_toplevel(dialog)
    cores, _estilos = aplicar_chrome_dialogo(dialog)
    fundo = cores.fundo
    dialog.title(titulo)
    aplicar_icone_janela(dialog)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.resizable(False, False)

    painel = tk.Frame(dialog, bg=fundo, padx=20, pady=16)
    painel.pack(fill="x")

    tk.Label(
        painel,
        text=mensagem,
        bg=fundo,
        fg=cores.texto,
        justify="left",
        anchor="w",
        wraplength=420,
    ).pack(fill="x", pady=(0, 14))

    botoes = tk.Frame(painel, bg=fundo)
    botoes.pack()

    def escolher(valor):
        escolhido["valor"] = valor
        dialog.destroy()

    for opcao in opcoes:
        ttk.Button(
            botoes,
            text=str(opcao),
            command=lambda valor=opcao: escolher(valor),
            style="Compact.TButton",
            width=8,
        ).pack(side="left", padx=6)

    linha_fechar = tk.Frame(painel, bg=fundo)
    linha_fechar.pack(fill="x", pady=(16, 0))
    criar_botao_fechar(linha_fechar, command=dialog.destroy).pack(side="right")

    dialog.bind("<Escape>", lambda _e: dialog.destroy())
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    dialog.update_idletasks()
    centralizar_janela(dialog, parent)
    parent.wait_window(dialog)
    return escolhido["valor"]


def centralizar_janela_principal(janela, largura, altura):
    """Define tamanho e posição da janela principal (pode estar oculta)."""
    janela.update_idletasks()
    area_x, area_y, area_largura, area_altura = _obter_area_util_tela(janela)
    x = area_x + max(0, (area_largura - largura) // 2)
    y = area_y + max(0, (area_altura - altura) // 2)
    janela.geometry(f"{int(largura)}x{int(altura)}+{int(x)}+{int(y)}")


def _configurar_botao_colorido(
    style, nome, *, background, active, pressed, padding, foreground="black"
):
    style.configure(
        nome,
        background=background,
        foreground=foreground,
        borderwidth=1,
        focuscolor="none",
        padding=padding,
    )
    style.map(
        nome,
        background=[
            ("disabled", "#e0e0e0"),
            ("active", active),
            ("pressed", pressed),
        ],
        foreground=[
            ("disabled", "#9e9e9e"),
            ("active", foreground),
            ("pressed", foreground),
        ],
    )


def _us_para_br_numero(texto_us: str) -> str:
    """Converte número em texto US (1,234.56) para BR (1.234,56)."""
    return texto_us.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_moeda_br(valor) -> str:
    """Formata valor em reais com separador de milhar (ex.: R$ 3.056.524,10)."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    return "R$ " + _us_para_br_numero(f"{numero:,.2f}")


def formatar_decimal_br(valor, casas: int = 4) -> str:
    """Formata decimal/quantidade com ponto nos milhares e vírgula decimal."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    if casas <= 0 or v == int(v):
        return _us_para_br_numero(f"{int(v):,}")
    texto_us = f"{v:,.{casas}f}".rstrip("0").rstrip(".")
    return _us_para_br_numero(texto_us)


def formatar_quantidade_edicao(valor, casas: int = 4) -> str:
    """Quantidade para campos de edição — sem separador de milhar."""
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    if casas <= 0 or v == int(v):
        return str(int(v))
    texto = f"{v:.{casas}f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def parse_decimal_br(texto) -> float:
    """Interpreta número em notação brasileira (vírgula decimal, ponto opcional de milhar)."""
    normalizado = str(texto).strip()
    if not normalizado:
        raise ValueError("valor vazio")
    if "," in normalizado:
        normalizado = normalizado.replace(".", "").replace(",", ".")
    return float(normalizado)


def parse_quantidade_expressao(texto) -> float:
    """
    Interpreta quantidade com suporte a expressão aritmética simples.

    Exemplos: ``12,5``, ``10*15``, ``2+3*4``, ``(1,5+2)*3``.
    Aceita ``+ - * /`` e parênteses; vírgula como decimal.
    """
    import ast
    import operator as op
    import re

    bruto = str(texto).strip().replace(" ", "")
    if not bruto:
        raise ValueError("valor vazio")

    # Sem operadores: mantém regra brasileira (ponto de milhar + vírgula decimal).
    if not re.search(r"[+\-*/()]", bruto):
        return parse_decimal_br(bruto)

    # Em expressões, vírgula é sempre decimal (sem milhar).
    expressao = bruto.replace(",", ".")
    if not re.fullmatch(r"[0-9+\-*/().]+", expressao):
        raise ValueError("expressão inválida")

    operadores = {
        ast.Add: op.add,
        ast.Sub: op.sub,
        ast.Mult: op.mul,
        ast.Div: op.truediv,
        ast.USub: op.neg,
        ast.UAdd: op.pos,
    }

    def _avaliar(no):
        if isinstance(no, ast.Expression):
            return _avaliar(no.body)
        if isinstance(no, ast.Constant) and isinstance(no.value, (int, float)):
            return float(no.value)
        if isinstance(no, ast.UnaryOp) and type(no.op) in operadores:
            return operadores[type(no.op)](_avaliar(no.operand))
        if isinstance(no, ast.BinOp) and type(no.op) in operadores:
            esquerdo = _avaliar(no.left)
            direito = _avaliar(no.right)
            if isinstance(no.op, ast.Div) and direito == 0:
                raise ValueError("divisão por zero")
            return operadores[type(no.op)](esquerdo, direito)
        raise ValueError("expressão inválida")

    try:
        arvore = ast.parse(expressao, mode="eval")
        return float(_avaliar(arvore))
    except (SyntaxError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError("expressão inválida") from exc


def _configurar_checkbutton_plano(
    style, nome: str, fundo: str, texto: str, texto_desabilitado: str | None = None
) -> None:
    """Checkbox ttk do tema, sem o recorte cinza atrás do texto."""
    try:
        style.layout(
            nome,
            [
                (
                    "Checkbutton.padding",
                    {
                        "sticky": "nswe",
                        "children": [
                            ("Checkbutton.indicator", {"side": "left", "sticky": ""}),
                            ("Checkbutton.label", {"side": "left", "sticky": "w"}),
                        ],
                    },
                )
            ],
        )
    except tk.TclError:
        pass
    style.configure(
        nome,
        background=fundo,
        foreground=texto,
        focuscolor=fundo,
    )
    style.map(
        nome,
        background=[
            ("active", fundo),
            ("selected", fundo),
            ("pressed", fundo),
            ("!disabled", fundo),
        ],
        foreground=[
            ("active", texto),
            ("selected", texto),
            ("disabled", texto_desabilitado or texto),
        ],
    )


def configurar_estilos_ttk(root, *, forcar=False, tema_id: str | None = None):
    """Estilos achatados de botões (mesmo padrão do Gerador de Relatórios Fotográficos)."""
    if getattr(root, "_orc_estilos_ttk", False) and not forcar:
        return
    from ui.temas import cores_tema, tema_usa_imagens

    style = ttk.Style(root)
    tema = str(
        tema_id
        or getattr(root, "_orc_tema_atual", None)
        or ""
    ).strip()
    pixmap = tema_usa_imagens(tema) if tema else False
    cores = cores_tema(root, tema or None)
    fg_botao = "#f5f5f5" if cores.escuro else "black"

    botoes_orc = (
        ("Add.TButton", "#2e7d32", "#43a047", "#1b5e20", (8, 3)),
        ("Add.Compact.TButton", "#2e7d32", "#43a047", "#1b5e20", (4, 1)),
        ("Delete.TButton", "#c62828", "#e53935", "#b71c1c", (8, 3)),
        ("Delete.Compact.TButton", "#c62828", "#e53935", "#b71c1c", (4, 1)),
        ("Edit.TButton", "#1565c0", "#1976d2", "#0d47a1", (8, 3)),
        ("Edit.Compact.TButton", "#1565c0", "#1976d2", "#0d47a1", (4, 1)),
        ("Accent.TButton", "#e65100", "#f57c00", "#bf360c", (8, 3)),
        ("Accent.Compact.TButton", "#e65100", "#f57c00", "#bf360c", (4, 1)),
        ("Save.TButton", "#2e7d32", "#43a047", "#1b5e20", (8, 3)),
    )
    if pixmap:
        verde_txt = "#81c784" if cores.escuro else "#2e7d32"
        vermelho_txt = cores.perigo
        azul_txt = cores.titulo
        cores_texto = {
            "Add.TButton": verde_txt,
            "Add.Compact.TButton": verde_txt,
            "Save.TButton": verde_txt,
            "Delete.TButton": vermelho_txt,
            "Delete.Compact.TButton": vermelho_txt,
            "Edit.TButton": azul_txt,
            "Edit.Compact.TButton": azul_txt,
            "Close.TButton": vermelho_txt,
        }
        for nome, _bg, _active, _pressed, padding in botoes_orc:
            kwargs = {"padding": padding, "focuscolor": "none"}
            cor_txt = cores_texto.get(nome)
            if cor_txt:
                kwargs["foreground"] = cor_txt
            style.configure(nome, **kwargs)
            if cor_txt:
                style.map(
                    nome,
                    foreground=[("active", cor_txt), ("pressed", cor_txt)],
                )
        for nome, padding in (
            ("Close.TButton", (8, 3)),
            ("Secondary.TButton", (8, 3)),
            ("Secondary.Compact.TButton", (4, 1)),
            ("Muted.Compact.TButton", (4, 1)),
        ):
            kwargs = {"padding": padding, "focuscolor": "none"}
            if nome == "Close.TButton":
                kwargs["foreground"] = vermelho_txt
            style.configure(nome, **kwargs)
            if nome == "Close.TButton":
                style.map(
                    nome,
                    foreground=[("active", vermelho_txt), ("pressed", vermelho_txt)],
                )
    else:
        for nome, bg, active, pressed, padding in botoes_orc:
            _configurar_botao_colorido(
                style,
                nome,
                background=bg,
                active=active,
                pressed=pressed,
                padding=padding,
                foreground=fg_botao,
            )

    if pixmap and cores.escuro:
        # Botão desativado legível e diferente do ativo: o Forest escuro usa
        # cinza-escuro sobre o fundo cinza e o Azure escuro usa branco.
        style.map("TButton", foreground=[("disabled", "#8c8c8c")])

    style.configure("Compact.TButton", padding=(4, 1), focuscolor="none")
    if not pixmap:
        style.configure(
            "Close.TButton",
            background="#fffafa",
            foreground="#b71c1c",
            borderwidth=0,
            focuscolor="none",
            padding=(8, 3),
        )
        style.map(
            "Close.TButton",
            background=[("active", "#ffebee"), ("pressed", "#ffcdd2")],
            foreground=[("active", "#b71c1c"), ("pressed", "#7f0000")],
        )
        style.configure(
            "Secondary.TButton",
            background="#eceff1",
            foreground="#37474f",
            borderwidth=1,
            focuscolor="none",
            padding=(8, 3),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#cfd8dc"), ("pressed", "#b0bec5")],
            foreground=[("active", "#263238"), ("pressed", "#263238")],
        )
        style.map(
            "Compact.TButton",
            background=[
                ("disabled", "#e0e0e0"),
                ("pressed", "#d5d5d5"),
                ("active", "#e8e8e8"),
            ],
            foreground=[
                ("disabled", "#9e9e9e"),
            ],
        )
        style.configure(
            "Secondary.Compact.TButton",
            background="#eceff1",
            foreground="#37474f",
            borderwidth=1,
            focuscolor="none",
            padding=(4, 1),
        )
        style.map(
            "Secondary.Compact.TButton",
            background=[
                ("disabled", "#e0e0e0"),
                ("active", "#cfd8dc"),
                ("pressed", "#b0bec5"),
            ],
            foreground=[
                ("disabled", "#9e9e9e"),
                ("active", "#263238"),
                ("pressed", "#263238"),
            ],
        )
        style.configure(
            "Muted.Compact.TButton",
            background="#e8e8e8",
            foreground="#9e9e9e",
            borderwidth=1,
            focuscolor="none",
            padding=(4, 1),
        )
        style.map(
            "Muted.Compact.TButton",
            background=[("active", "#e8e8e8"), ("pressed", "#e8e8e8")],
            foreground=[("active", "#9e9e9e"), ("pressed", "#9e9e9e")],
        )
    _configurar_checkbutton_plano(
        style, "Cartao.TCheckbutton", cores.fundo_cartao, cores.texto_suave
    )
    _configurar_checkbutton_plano(
        style,
        "Fundo.TCheckbutton",
        cores.fundo,
        cores.texto,
        cores.texto_suave,
    )
    try:
        style.configure("TLabelframe", background=cores.fundo)
        style.configure(
            "TLabelframe.Label",
            background=cores.fundo,
            foreground=cores.texto,
        )
    except tk.TclError:
        pass
    if not pixmap:
        _configurar_abas_notebook(style, cores)
    root._orc_estilos_ttk = True


def _configurar_abas_notebook(style, cores) -> None:
    """No tema padrão, as abas nativas quase somem no fundo. Destaca seleção e hover."""
    try:
        style.element_create("Orc.Notebook.tab", "from", "clam")
    except tk.TclError:
        pass
    try:
        style.layout(
            "TNotebook.Tab",
            [
                (
                    "Orc.Notebook.tab",
                    {
                        "sticky": "nswe",
                        "children": [
                            (
                                "Notebook.padding",
                                {
                                    "side": "top",
                                    "sticky": "nswe",
                                    "children": [
                                        (
                                            "Notebook.label",
                                            {"side": "top", "sticky": ""},
                                        )
                                    ],
                                },
                            )
                        ],
                    },
                )
            ],
        )
    except tk.TclError:
        return
    fundo_aba = "#d4e4ee"
    fundo_hover = "#b9d3e4"
    style.configure("TNotebook", background=cores.fundo, borderwidth=0, tabmargins=(6, 6, 6, 0))
    style.configure(
        "TNotebook.Tab",
        background=fundo_aba,
        foreground=cores.titulo,
        padding=(14, 4),
        font=("Segoe UI", 10),
        borderwidth=0,
        focuscolor=cores.fundo,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", cores.titulo), ("active", fundo_hover)],
        foreground=[("selected", "#ffffff"), ("active", cores.titulo_hover)],
        expand=[("selected", (1, 2, 1, 0))],
    )


def confirmar_exclusao_com_espera(
    parent,
    titulo,
    mensagem,
    texto_confirmar,
    segundos=5,
    estilo_confirmar="Delete.TButton",
):
    """Diálogo de exclusão com contagem regressiva antes de habilitar a confirmação."""
    from ui.temas import aplicar_chrome_dialogo

    dialog = tk.Toplevel(parent)
    preparar_toplevel(dialog)
    cores, _estilos = aplicar_chrome_dialogo(dialog)
    dialog.title(titulo)
    aplicar_icone_janela(dialog)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.resizable(False, False)

    resultado = {"confirmed": False}
    restante = segundos
    timer_id: list[str | None] = [None]

    frame = ttk.Frame(dialog, padding=16)
    frame.pack(fill="both", expand=True)

    ttk.Label(frame, text=mensagem, wraplength=380, justify="center").pack(pady=(0, 12))

    countdown_var = tk.StringVar(value=f"Aguarde {restante}s para confirmar...")
    ttk.Label(frame, textvariable=countdown_var, foreground=cores.perigo).pack(pady=(0, 12))

    botoes = ttk.Frame(frame)
    botoes.pack(fill="x")

    def cancelar():
        if timer_id[0] is not None:
            dialog.after_cancel(timer_id[0])
        dialog.destroy()

    def confirmar():
        resultado["confirmed"] = True
        cancelar()

    btn_confirmar = ttk.Button(
        botoes,
        text=texto_confirmar,
        command=confirmar,
        state="disabled",
        style=estilo_confirmar,
    )
    criar_botao_cancelar(botoes, cancelar).pack(side="right", padx=(6, 0))
    btn_confirmar.pack(side="right")

    def tick():
        nonlocal restante
        restante -= 1
        if restante > 0:
            countdown_var.set(f"Aguarde {restante}s para confirmar...")
            timer_id[0] = dialog.after(1000, tick)
        else:
            countdown_var.set("")
            btn_confirmar.config(state="normal")

    timer_id[0] = dialog.after(1000, tick)
    dialog.protocol("WM_DELETE_WINDOW", cancelar)
    centralizar_janela(dialog, parent)
    parent.wait_window(dialog)
    return bool(resultado["confirmed"])


def _ponteiro_dentro(widget):
    x, y = widget.winfo_pointerx(), widget.winfo_pointery()
    alvo = widget.winfo_containing(x, y)
    while alvo:
        if alvo == widget:
            return True
        alvo = alvo.master
    return False


def aplicar_hover_cartao(
    cartao,
    widgets,
    cor_borda_normal=COR_BORDA_PADRAO,
    cor_borda_hover=COR_BORDA_HOVER,
    cor_fundo_normal=COR_FUNDO_CARTAO,
    cor_fundo_hover=COR_FUNDO_HOVER,
    cor_titulo_normal=COR_TITULO_PADRAO,
    cor_titulo_hover=COR_TITULO_HOVER,
    destacar_com_foco=False,
):
    """Hover estável: funciona ao mover o mouse entre o cartão e os labels internos.

    Com ``destacar_com_foco``, o cartão também fica destacado enquanto tem o
    foco do teclado (Tab/setas), mesmo com o mouse longe.
    """
    estado = {"hover": False, "foco": False, "job": None}

    def aplicar(estilo_hover):
        cor_borda = cor_borda_hover if estilo_hover else cor_borda_normal
        cor_fundo = cor_fundo_hover if estilo_hover else cor_fundo_normal
        cartao.configure(highlightbackground=cor_borda, bg=cor_fundo)
        for w in widgets:
            try:
                if isinstance(w, (tk.Label, tk.Frame)):
                    opts = {"bg": cor_fundo}
                    if isinstance(w, tk.Label):
                        try:
                            cor_fg = w.cget("fg")
                        except tk.TclError:
                            cor_fg = ""
                        if cor_fg in (
                            COR_TITULO_PADRAO,
                            COR_TITULO_HOVER,
                            cor_borda_normal,
                            cor_titulo_normal,
                            cor_titulo_hover,
                        ):
                            opts["fg"] = (
                                cor_titulo_hover if estilo_hover else cor_titulo_normal
                            )
                    w.configure(**opts)
            except tk.TclError:
                pass

    def verificar():
        estado["job"] = None
        dentro = _ponteiro_dentro(cartao)
        if dentro and not estado["hover"]:
            estado["hover"] = True
            aplicar(True)
        elif not dentro and estado["hover"]:
            estado["hover"] = False
            aplicar(estado["foco"])

    def agendar_verificacao(_event=None):
        if estado["job"] is not None:
            cartao.after_cancel(estado["job"])
        estado["job"] = cartao.after(40, verificar)

    def ao_entrar(_event=None):
        if estado["job"] is not None:
            cartao.after_cancel(estado["job"])
            estado["job"] = None
        if not estado["hover"]:
            estado["hover"] = True
            aplicar(True)

    cartao.bind("<Enter>", ao_entrar)
    cartao.bind("<Leave>", agendar_verificacao)
    for w in widgets:
        w.bind("<Enter>", ao_entrar)
        w.bind("<Leave>", agendar_verificacao)

    if destacar_com_foco:
        def ao_mudar_foco(tem_foco):
            estado["foco"] = tem_foco
            try:
                aplicar(tem_foco or estado["hover"])
            except tk.TclError:
                pass

        cartao.bind("<FocusIn>", lambda _e: ao_mudar_foco(True), add="+")
        cartao.bind("<FocusOut>", lambda _e: ao_mudar_foco(False), add="+")


def criar_botao_voltar(parent, command, bg_parent=None):
    """Botão 'Voltar ao início' no mesmo padrão visual dos cartões do Hub."""
    import tkinter.font as tkfont

    from ui.icones import criar_icone_svg
    from ui.temas import cores_tema

    cores = cores_tema(parent)
    try:
        fonte = tkfont.Font(root=parent, family="Arial", size=10, weight="bold")
        altura_icone = max(12, fonte.metrics("ascent"))
    except tk.TclError:
        fonte = ("Arial", 10, "bold")
        altura_icone = 13

    icone = criar_icone_svg(
        parent,
        "return-up-back",
        altura=altura_icone,
        cor=cores.titulo,
        cortar_margens=True,
    )

    btn = tk.Frame(
        parent,
        bg=cores.fundo_cartao,
        highlightbackground=cores.borda,
        highlightthickness=2,
        cursor="hand2",
    )
    lbl = tk.Label(
        btn,
        text="Voltar",
        image=icone,
        compound="left",
        font=fonte,
        fg=cores.titulo,
        bg=cores.fundo_cartao,
        padx=12,
        pady=6,
        bd=0,
        highlightthickness=0,
        cursor="hand2",
    )
    lbl.image = icone  # type: ignore[attr-defined]
    lbl.pack()
    btn._orc_img_voltar = icone  # type: ignore[attr-defined]

    def ao_clicar(_event=None):
        command()

    btn.bind("<Button-1>", ao_clicar)
    lbl.bind("<Button-1>", ao_clicar)
    aplicar_hover_cartao(
        btn,
        [lbl],
        cor_borda_normal=cores.borda,
        cor_borda_hover=cores.borda_hover,
        cor_fundo_normal=cores.fundo_cartao,
        cor_fundo_hover=cores.fundo_hover,
        cor_titulo_normal=cores.titulo,
        cor_titulo_hover=cores.titulo_hover,
    )

    return btn


def _limitar_posicao_a_area(x, y, largura, altura, area, margem=4):
    """Mantém o retângulo dentro da área de trabalho do monitor."""
    area_x, area_y, area_w, area_h = area
    x_min = area_x + margem
    y_min = area_y + margem
    x_max = area_x + area_w - largura - margem
    y_max = area_y + area_h - altura - margem
    if x_max < x_min:
        x = x_min
    else:
        x = min(max(int(x), x_min), x_max)
    if y_max < y_min:
        y = y_min
    else:
        y = min(max(int(y), y_min), y_max)
    return x, y


# Tempo com o mouse parado antes de uma dica aparecer. Vale para todas as
# dicas do programa: quem só passa o mouse não vê nada piscando.
ESPERA_DICA_MS = 200


def vincular_tooltip(widget, texto):
    """Exibe texto quando o mouse para sobre o widget (no mesmo monitor).

    A dica aparece centralizada embaixo do widget, depois de ``ESPERA_DICA_MS``
    sem o mouse se mexer. ``texto`` pode ser uma função, chamada a cada
    exibição (texto que muda).
    """
    estado = {"janela": None, "after": None}

    def _cancelar_espera():
        if estado["after"] is not None:
            try:
                widget.after_cancel(estado["after"])
            except (tk.TclError, ValueError):
                pass
            estado["after"] = None

    def _agendar(_event=None):
        if estado["janela"] is not None:
            return
        _cancelar_espera()
        try:
            estado["after"] = widget.after(ESPERA_DICA_MS, _mostrar)
        except tk.TclError:
            estado["after"] = None

    def _mostrar():
        estado["after"] = None
        if estado["janela"] is not None:
            return
        try:
            janela = tk.Toplevel(widget)
        except tk.TclError:
            return  # o widget foi destruído durante a espera
        janela.wm_overrideredirect(True)
        try:
            janela.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(
            janela,
            text=texto() if callable(texto) else texto,
            background="#ffffe0",
            foreground="#000000",
            relief="solid",
            borderwidth=1,
            font=("Arial", 9),
            padx=6,
            pady=3,
            justify="left",
        ).pack()
        janela.update_idletasks()
        largura = janela.winfo_reqwidth()
        altura = janela.winfo_reqheight()
        try:
            referencia = widget.winfo_toplevel()
        except tk.TclError:
            referencia = widget
        area = _obter_area_util_tela(referencia)
        _area_x, area_y, _area_w, area_h = area
        x = widget.winfo_rootx() + widget.winfo_width() // 2 - largura // 2
        y = widget.winfo_rooty() + widget.winfo_height() + 4
        if y + altura > area_y + area_h - 8:
            y = widget.winfo_rooty() - altura - 4
        x, y = _limitar_posicao_a_area(x, y, largura, altura, area)
        janela.wm_geometry(f"+{x}+{y}")
        estado["janela"] = janela

    def _esconder(_event=None):
        _cancelar_espera()
        if estado["janela"] is not None:
            try:
                estado["janela"].destroy()
            except tk.TclError:
                pass
            estado["janela"] = None

    widget.bind("<Enter>", _agendar)
    widget.bind("<Motion>", _agendar, add="+")
    widget.bind("<Leave>", _esconder)
    # Clicar esconde a dica. O botão esquerdo tem ligação própria porque o Tk
    # só chama a mais específica (<ButtonPress-1> ganha de <ButtonPress>).
    widget.bind("<ButtonPress>", _esconder, add="+")
    widget.bind("<ButtonPress-1>", _esconder, add="+")


class DicaAoParar:
    """Dica ao lado do mouse, mostrada só depois que ele para.

    Pensada para tabelas: passar o mouse por cima não faz dicas piscarem, e a
    dica surge onde o mouse parou (não onde entrou). Depois de aparecer, fica
    fixa até o mouse sair do alvo. `chave` identifica o alvo (célula, widget).
    """

    ESPERA_MS = ESPERA_DICA_MS

    def __init__(self, dono: tk.Misc):
        self._dono = dono
        self._janela: tk.Toplevel | None = None
        self._after = None
        self.chave = None

    @property
    def visivel(self) -> bool:
        return self._janela is not None

    def agendar(self, texto: str, x_root: int, y_root: int, chave=None) -> None:
        if chave != self.chave:
            self.esconder()
            self.chave = chave
        elif self._janela is not None:
            return  # já aparecendo neste alvo
        self._cancelar_espera()
        x, y = x_root + 14, y_root + 18
        try:
            self._after = self._dono.after(
                self.ESPERA_MS, lambda: self._mostrar(texto, x, y)
            )
        except tk.TclError:
            self._after = None

    def esconder(self, _event=None) -> None:
        self._cancelar_espera()
        if self._janela is not None:
            try:
                self._janela.destroy()
            except tk.TclError:
                pass
            self._janela = None
        self.chave = None

    def _cancelar_espera(self) -> None:
        if self._after is not None:
            try:
                self._dono.after_cancel(self._after)
            except (tk.TclError, ValueError):
                pass
            self._after = None

    def _mostrar(self, texto: str, x: int, y: int) -> None:
        self._after = None
        try:
            janela = tk.Toplevel(self._dono)
        except tk.TclError:
            return
        janela.wm_overrideredirect(True)
        try:
            janela.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(
            janela,
            text=texto,
            background="#ffffe0",
            foreground="#000000",
            relief="solid",
            borderwidth=1,
            font=("Arial", 9),
            padx=6,
            pady=3,
            justify="left",
        ).pack()
        janela.update_idletasks()
        area = _obter_area_util_tela(self._dono.winfo_toplevel())
        x, y = _limitar_posicao_a_area(
            x, y, janela.winfo_reqwidth(), janela.winfo_reqheight(), area
        )
        janela.wm_geometry(f"+{x}+{y}")
        self._janela = janela


def criar_barra_modulo(
    parent,
    titulo,
    on_voltar,
    *,
    texto_referencia=None,
    montar_acoes_antes_referencia=None,
    montar_acoes_apos_titulo=None,
    montar_acoes_antes_titulo=None,
    bg=None,
):
    """Barra superior: Voltar ao início, título da página e referência opcional na mesma linha."""
    from ui.temas import cores_tema

    cores = cores_tema(parent)
    if bg is None:
        bg = cores.fundo
    barra = tk.Frame(parent, bg=bg)
    barra.pack(fill="x", padx=10, pady=(8, 8))

    criar_botao_voltar(barra, on_voltar, bg_parent=bg).pack(side="left")

    if montar_acoes_antes_titulo is not None:
        montar_acoes_antes_titulo(barra)

    tk.Label(
        barra,
        text=titulo,
        font=("Arial", 14, "bold"),
        fg=cores.titulo,
        bg=bg,
    ).pack(side="left", padx=(12, 4))

    if montar_acoes_apos_titulo is not None:
        montar_acoes_apos_titulo(barra)

    label_referencia = None
    if texto_referencia is not None or montar_acoes_antes_referencia is not None:
        lado_direito = tk.Frame(barra, bg=bg)
        lado_direito.pack(side="right")

        if texto_referencia is not None:
            label_referencia = tk.Label(
                lado_direito,
                text=texto_referencia,
                font=("Arial", 9),
                fg=cores.texto_suave,
                bg=bg,
            )
            label_referencia.pack(side="right")

        if montar_acoes_antes_referencia is not None:
            montar_acoes_antes_referencia(lado_direito)

    return label_referencia


class ControleAtualizacaoPagina:
    """Botão 'Atualizar página' com barrinha de progresso ao lado."""

    def __init__(self, parent, *, command, refs, bg=None):
        from ui.icones import criar_botao_ttk_so_icone, definir_estado_botao_icone
        from ui.temas import cores_tema

        cores = cores_tema(parent)
        if bg is None:
            bg = cores.fundo
        self._definir_estado = definir_estado_botao_icone
        self.botao = criar_botao_ttk_so_icone(
            parent,
            nome_icone="sync-outline",
            command=command,
            estilo="Compact.TButton",
            cor_icone=cores.titulo,
            refs=refs,
        )
        self.botao.pack(side="left", padx=(0, 6))
        vincular_tooltip(self.botao, "Atualizar página")

        self.barra = ttk.Progressbar(
            parent,
            mode="indeterminate",
            length=72,
        )
        self.label = tk.Label(
            parent,
            text="",
            bg=bg,
            fg=cores.texto_suave,
            font=("Arial", 8),
        )

    def definir_ativo(self, ativo: bool):
        if ativo:
            self._definir_estado(self.botao, "disabled")
            if not self.barra.winfo_ismapped():
                self.barra.pack(side="left", padx=(0, 6))
            if not self.label.winfo_ismapped():
                self.label.pack(side="left", padx=(0, 8))
            self.label.config(text="Atualizando…")
            self.barra.start(12)
            return

        try:
            self.barra.stop()
        except tk.TclError:
            pass
        if self.barra.winfo_ismapped():
            self.barra.pack_forget()
        if self.label.winfo_ismapped():
            self.label.pack_forget()
        self.label.config(text="")
        self._definir_estado(self.botao, "normal")


def criar_botao_fechar(parent, command, texto="Fechar"):
    """Botão Fechar/Cancelar com ícone close.svg vermelho."""
    return _botao_fechar_cancelar(parent, command, texto, variante="fechar")


def criar_botao_cancelar(parent, command, texto="Cancelar"):
    """Botão Cancelar com ícone close.svg (vermelho no pixmap; contraste no ORC)."""
    return _botao_fechar_cancelar(parent, command, texto, variante="cancelar")


def _botao_fechar_cancelar(parent, command, texto, *, variante):
    from ui.icones import criar_botao_ttk_com_icone
    from ui.temas import cores_tema, estilos_botao, tema_usa_imagens

    cores = cores_tema(parent)
    estilos = estilos_botao(parent)
    pixmap = tema_usa_imagens()
    if variante == "fechar" and not pixmap:
        estilo = "Close.TButton"
        cor_icone = cores.perigo
    else:
        estilo = estilos.excluir
        cor_icone = cores.perigo if pixmap else "#000000"
    return criar_botao_ttk_com_icone(
        parent,
        texto=texto,
        nome_icone="close",
        command=command,
        estilo=estilo,
        cor_icone=cor_icone,
    )


class CampoListaPesquisavel(tk.Frame):
    """Campo com lista suspensa pesquisável (abre no clique e fecha ao clicar fora)."""

    def __init__(
        self,
        parent,
        *,
        textvariable=None,
        on_escolher=None,
        normalizar=None,
        altura_lista=8,
        largura_minima_lista=280,
        bg=None,
    ):
        from ui.temas import cores_tema

        if bg is None:
            bg = cores_tema(parent).fundo
        super().__init__(parent, bg=bg)
        self.on_escolher = on_escolher
        self._normalizar = normalizar
        self._altura_lista = altura_lista
        self._largura_minima_lista = largura_minima_lista
        self._opcoes = []
        self._popup = None
        self._lista = None
        self._scroll = None
        self._ignorando_foco = False
        self._fechando_escolha = False
        self._id_clique_fora = None
        self._id_esconder = None
        self._alvo_bind_clique = None
        self._id_configure_topo = None
        self._grab_para_restaurar = None
        self.var = textvariable if textvariable is not None else tk.StringVar()

        self.btn_seta = ttk.Button(
            self,
            text="▼",
            width=3,
            style="Compact.TButton",
            command=self._ao_botao_seta,
        )
        self.btn_seta.configure(takefocus=False)
        self.btn_seta.pack(side="right", padx=(2, 0))
        self.entrada = ttk.Entry(self, textvariable=self.var)
        self.entrada.pack(side="left", fill="x", expand=True)

        self.entrada.bind("<ButtonRelease-1>", self._ao_clicar)
        self.entrada.bind("<KeyRelease>", self._ao_digitar)
        self.entrada.bind("<Down>", self._ao_seta_baixo)
        self.entrada.bind("<Return>", self._ao_return)
        self.entrada.bind("<Escape>", self._ao_escape)
        self.entrada.bind("<FocusOut>", self._ao_foco_sair)
        self.btn_seta.bind("<ButtonPress-1>", self._ao_pressionar_interno, add="+")
        self.bind("<Destroy>", self._ao_destruir)
        self._vincular_clique_fora()

    def _vincular_clique_fora(self):
        """Fecha a lista no clique fora, sem bind_all (no Windows isso trava ttk.Entry)."""
        try:
            alvo = self.winfo_toplevel()
            self._alvo_bind_clique = alvo
            self._id_clique_fora = alvo.bind(
                "<ButtonPress-1>", self._ao_clique_fora, add="+"
            )
        except tk.TclError:
            self._alvo_bind_clique = None
            self._id_clique_fora = None

    def definir_opcoes(self, opcoes):
        self._opcoes = list(opcoes)

    def get(self) -> str:
        return self.var.get()

    def set(self, valor: str):
        self.var.set(valor or "")

    def fechar_lista(self):
        self._cancelar_esconder()
        self._desvincular_configure_topo()
        popup = self._popup
        self._popup = None
        self._lista = None
        self._scroll = None
        if popup is not None:
            try:
                if popup.winfo_exists():
                    popup.withdraw()
                    popup.destroy()
            except tk.TclError:
                pass
        self._restaurar_grab()

    def _lembrar_grab(self):
        try:
            self._grab_para_restaurar = self.grab_current()
        except tk.TclError:
            self._grab_para_restaurar = None

    def _restaurar_grab(self):
        alvo = self._grab_para_restaurar
        self._grab_para_restaurar = None
        if alvo is None:
            return
        try:
            if alvo.winfo_exists():
                alvo.grab_set()
        except tk.TclError:
            pass

    def _normalizar_texto(self, texto: str) -> str:
        if self._normalizar is not None:
            return self._normalizar(texto)
        return texto_busca(texto)  # ignora acentos e maiúsculas

    def _consulta_filtro(self) -> str:
        return self._normalizar_texto(self.var.get().strip())

    def _opcoes_filtradas(self, forcar_todas: bool = False):
        if forcar_todas:
            return list(self._opcoes)
        consulta = self._consulta_filtro()
        if not consulta:
            return list(self._opcoes)
        return [
            opcao
            for opcao in self._opcoes
            if consulta in self._normalizar_texto(opcao)
        ]

    def _popup_ativo(self) -> bool:
        return self._popup is not None and bool(self._popup.winfo_exists())

    def _altura_popup_px(self) -> int:
        return max(8, int(self._altura_lista)) * 22 + 6

    def _posicionar_popup(self):
        if not self._popup_ativo():
            return
        self.update_idletasks()
        try:
            x = self.winfo_rootx()
            y_campo = self.winfo_rooty()
            h_campo = self.winfo_height()
            largura = max(self.winfo_width(), self._largura_minima_lista)
            try:
                referencia = self.winfo_toplevel()
            except tk.TclError:
                referencia = self
            area = _obter_area_util_tela(referencia)
            _area_x, area_y, _area_w, area_h = area
        except tk.TclError:
            return

        altura = self._altura_popup_px()
        y = y_campo + h_campo
        # Prefere abrir para baixo, mesmo que ultrapasse a janela do diálogo.
        # Só sobe se não couber no monitor.
        if y + altura > area_y + area_h - 8:
            y_acima = y_campo - altura
            if y_acima >= area_y + 8:
                y = y_acima
            else:
                altura = max(160, area_y + area_h - y - 8)
        x, y = _limitar_posicao_a_area(x, y, largura, altura, area)
        self._popup.geometry(f"{int(largura)}x{int(altura)}+{int(x)}+{int(y)}")
        try:
            self._popup.deiconify()
            self._popup.lift()
        except tk.TclError:
            pass

    def _ponto_interno(self, x, y) -> bool:
        widgets = [self, self.entrada, self.btn_seta]
        if self._popup_ativo():
            widgets.extend([self._popup, self._lista, self._scroll])
        for widget in widgets:
            try:
                if widget is None or not widget.winfo_ismapped():
                    continue
                x0 = widget.winfo_rootx()
                y0 = widget.winfo_rooty()
                x1 = x0 + max(widget.winfo_width(), 1)
                y1 = y0 + max(widget.winfo_height(), 1)
                if x0 <= x < x1 and y0 <= y < y1:
                    return True
            except tk.TclError:
                continue
        return False

    def _ponteiro_interno(self) -> bool:
        try:
            return self._ponto_interno(self.winfo_pointerx(), self.winfo_pointery())
        except tk.TclError:
            return False

    def _ao_clique_fora(self, event):
        if not self._popup_ativo():
            return
        try:
            interno = self._ponto_interno(event.x_root, event.y_root)
        except tk.TclError:
            interno = False
        if interno:
            return
        self.fechar_lista()

    def _criar_popup(self):
        from ui.temas import cores_tema, texto_contraste

        self._lembrar_grab()
        cores = cores_tema(self)
        popup = tk.Toplevel(self)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg=cores.borda_suave)
        lista = tk.Listbox(
            popup,
            height=self._altura_lista,
            exportselection=False,
            activestyle="dotbox",
            font=("Segoe UI", 9),
            bg=cores.fundo_cartao,
            fg=cores.texto,
            selectbackground=cores.titulo,
            selectforeground=texto_contraste(cores.titulo),
            highlightbackground=cores.borda_suave,
            highlightcolor=cores.titulo,
            highlightthickness=1,
            relief="flat",
            borderwidth=0,
            takefocus=True,
        )
        scroll = ttk.Scrollbar(popup, orient="vertical", command=lista.yview)
        lista.configure(yscrollcommand=scroll.set)
        lista.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        lista.bind("<ButtonRelease-1>", self._ao_escolher)
        lista.bind("<Return>", self._ao_escolher)
        lista.bind("<Escape>", lambda _e: self._fechar_e_focar())
        for widget in (popup, lista, scroll):
            widget.bind("<ButtonPress-1>", self._ao_pressionar_interno, add="+")
            widget.bind("<B1-Motion>", self._ao_pressionar_interno, add="+")
            widget.bind("<ButtonRelease-1>", self._ao_soltar_interno, add="+")
        self._popup = popup
        self._lista = lista
        self._scroll = scroll
        self._desvincular_configure_topo()
        try:
            topo = self.winfo_toplevel()
            self._id_configure_topo = topo.bind(
                "<Configure>", self._ao_configurar_topo, add="+"
            )
        except tk.TclError:
            self._id_configure_topo = None

    def _fechar_e_focar(self):
        self.fechar_lista()
        try:
            self.entrada.focus_set()
        except tk.TclError:
            pass

    def _ao_pressionar_interno(self, _event=None):
        self._ignorando_foco = True
        self._cancelar_esconder()

    def _ao_soltar_interno(self, _event=None):
        self.after(250, self._liberar_foco)

    def _ao_botao_seta(self):
        if self._fechando_escolha:
            return
        if self._popup_ativo():
            self.fechar_lista()
            return
        self._abrir_no_clique()

    def _ao_configurar_topo(self, event):
        try:
            if event.widget is not self.winfo_toplevel():
                return
        except tk.TclError:
            return
        self._posicionar_popup()

    def _desvincular_configure_topo(self):
        funcid = self._id_configure_topo
        self._id_configure_topo = None
        if not funcid:
            return
        try:
            self.winfo_toplevel().unbind("<Configure>", funcid)
        except tk.TclError:
            pass

    def _mostrar_lista(self, forcar_todas: bool = False):
        if self._fechando_escolha:
            return
        opcoes = self._opcoes_filtradas(forcar_todas=forcar_todas)
        self._ignorando_foco = True
        try:
            if not self._popup_ativo():
                self._criar_popup()
            self._lista.delete(0, "end")
            for opcao in opcoes:
                self._lista.insert("end", opcao)
            if opcoes:
                self._lista.selection_clear(0, "end")
                self._lista.selection_set(0)
                self._lista.activate(0)
                self._lista.see(0)
            self._posicionar_popup()
            self._popup.lift()
        finally:
            try:
                self.entrada.focus_set()
            except tk.TclError:
                pass
            self.after(200, self._liberar_foco)

    def _liberar_foco(self):
        if self._ponteiro_interno():
            self._ignorando_foco = True
            return
        self._ignorando_foco = False

    def _cancelar_esconder(self):
        job = self._id_esconder
        self._id_esconder = None
        if job is None:
            return
        try:
            self.after_cancel(job)
        except tk.TclError:
            pass

    def _selecionar_texto(self):
        try:
            self.entrada.focus_set()
            self.entrada.selection_range(0, "end")
            self.entrada.icursor("end")
        except tk.TclError:
            pass

    def _ao_clicar(self, _event=None):
        if self._fechando_escolha:
            return "break"
        self.after_idle(self._abrir_no_clique)

    def _abrir_no_clique(self):
        if self._fechando_escolha:
            return
        self._mostrar_lista(forcar_todas=True)
        self.after_idle(self._selecionar_texto)

    def _ao_seta_baixo(self, _event=None):
        self._mostrar_lista()
        if self._popup_ativo() and self._lista.size() > 0:
            self._ignorando_foco = True
            self._lista.focus_set()
            self.after(50, lambda: setattr(self, "_ignorando_foco", False))
        return "break"

    def _resolver_unico(self):
        texto = self.var.get().strip()
        if not texto:
            return None
        if texto in self._opcoes:
            return texto
        filtradas = self._opcoes_filtradas()
        if len(filtradas) == 1:
            return filtradas[0]
        return None

    def _ao_return(self, _event=None):
        if self._popup_ativo() and self._lista is not None and self._lista.size() > 0:
            if not self._lista.curselection():
                self._lista.selection_set(0)
            self._ao_escolher()
            return "break"
        unico = self._resolver_unico()
        if unico is not None:
            self._confirmar_valor(unico)
            return "break"
        return None

    def _ao_escape(self, _event=None):
        if self._popup_ativo():
            self.fechar_lista()
            return "break"
        return None

    def _ao_foco_sair(self, _event=None):
        if self._ignorando_foco or self._ponteiro_interno():
            return
        self._cancelar_esconder()
        self._id_esconder = self.after(200, self._esconder_lista_se_foco_fora)

    def _esconder_lista_se_foco_fora(self):
        self._id_esconder = None
        if self._ignorando_foco or self._ponteiro_interno():
            return
        try:
            foco = self.focus_get()
        except tk.TclError:
            self.fechar_lista()
            return
        internos = (self.entrada, self._lista, self.btn_seta, self._popup, self._scroll)
        if foco in internos:
            return
        try:
            atual = foco
            while atual is not None:
                if atual in (self._popup, self._lista, self._scroll):
                    return
                atual = getattr(atual, "master", None)
        except tk.TclError:
            pass
        self.fechar_lista()

    def _ao_digitar(self, event=None):
        if self._fechando_escolha:
            return
        if event is not None and event.keysym in (
            "Up",
            "Down",
            "Left",
            "Right",
            "Return",
            "Tab",
            "Escape",
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Home",
            "End",
        ):
            return
        self._mostrar_lista(forcar_todas=False)

    def _ao_escolher(self, _event=None):
        if not self._popup_ativo() or self._lista is None:
            return
        selecao = self._lista.curselection()
        if not selecao:
            return
        self._confirmar_valor(self._lista.get(selecao[0]))

    def _confirmar_valor(self, valor: str):
        self.var.set(valor)
        self._fechando_escolha = True
        self.fechar_lista()
        if self.on_escolher is not None:
            self.on_escolher(valor)
        else:
            try:
                self.entrada.focus_set()
                self.entrada.selection_range(0, "end")
            except tk.TclError:
                pass
        self.after(300, self._liberar_escolha)

    def _liberar_escolha(self):
        self._fechando_escolha = False

    def _ao_destruir(self, event):
        if event.widget is not self:
            return
        self.fechar_lista()
        funcid = self._id_clique_fora
        alvo = self._alvo_bind_clique
        self._id_clique_fora = None
        self._alvo_bind_clique = None
        if not funcid:
            return
        try:
            if alvo is not None:
                alvo.unbind("<ButtonPress-1>", funcid)
        except (tk.TclError, TypeError, AttributeError):
            pass



# ---------------------------------------------------------------------------
# Campos de senha (login, trocar senha, novo usuário, redefinir senha)
# ---------------------------------------------------------------------------


def caps_lock_ligado() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.GetKeyState(0x14) & 1)  # 0x14 = Caps Lock
    except (AttributeError, OSError):
        return False


def montar_opcoes_senha(parent, entradas, *, ao_confirmar, bg, cor_aviso, texto="Mostrar senhas"):
    """Linha com "Mostrar senhas" e o aviso de Caps Lock, ligada aos campos.

    - Enter em um campo passa para o próximo; no último, chama ``ao_confirmar``.
    - O aviso de Caps Lock aparece só enquanto um campo de senha tem o foco.
    ``entradas`` é a lista de campos na ordem da tela; os de senha são os que
    têm ``show`` definido. Devolve o Frame da linha (para posicionar).
    """
    linha = tk.Frame(parent, bg=bg)
    var_mostrar = tk.BooleanVar(master=parent, value=False)
    senhas = [e for e in entradas if str(e.cget("show"))]

    def alternar():
        for entrada in senhas:
            try:
                entrada.configure(show="" if var_mostrar.get() else "•")
            except tk.TclError:
                pass

    ttk.Checkbutton(
        linha,
        text=texto,
        variable=var_mostrar,
        command=alternar,
        style="Cartao.TCheckbutton",
    ).pack(side="left")
    lbl_caps = tk.Label(linha, text="", font=("Segoe UI", 9, "bold"), fg=cor_aviso, bg=bg)
    lbl_caps.pack(side="right")

    def atualizar_caps(_evento=None):
        try:
            foco = parent.focus_get()
        except (tk.TclError, KeyError):
            foco = None
        ligado = foco in senhas and caps_lock_ligado()
        lbl_caps.config(text="Caps Lock ativado" if ligado else "")

    for indice, entrada in enumerate(entradas):
        if indice + 1 < len(entradas):
            proxima = entradas[indice + 1]

            def ir(_e, alvo=proxima):
                alvo.focus_set()
                alvo.icursor("end")
                return "break"

            entrada.bind("<Return>", ir)
        else:
            entrada.bind("<Return>", lambda _e: (ao_confirmar(), "break")[1])
        if entrada in senhas:
            entrada.bind("<KeyRelease>", atualizar_caps, add="+")
            entrada.bind("<FocusIn>", atualizar_caps, add="+")
            entrada.bind("<FocusOut>", lambda _e: parent.after_idle(atualizar_caps), add="+")
    linha._orc_var_mostrar = var_mostrar  # mantém a variável viva
    return linha
