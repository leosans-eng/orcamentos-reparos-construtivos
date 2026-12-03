import os
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from core.sinapi_api import (
    REGIME_PADRAO_ROTULO,
    REGIMES,
    SinapiApiErro,
    get_cliente_sinapi_api,
    rotulo_mes,
)
from core.sinapi_busca import (
    TIPO_TODOS,
    VALORES_FILTRO_TIPO,
    nome_tipo_sinapi,
    obter_unidades_sinapi,
    pesquisar_sinapi,
    tipo_sinapi_para_filtro,
)
from core.sinapi_loader import obter_xlsx_sinapi_referencia_mais_recente
from core.ui_prefs import definir_pref, obter_pref
from ui.grafico_historico import GraficoHistorico
from ui.icones import carregar_png_icone, criar_botao_ttk_com_icone, criar_label_icone
from ui.temas import cores_tema
from ui.widgets import (
    PLACEHOLDER_ESTADO,
    criar_barra_modulo,
    estado_do_combo,
    formatar_moeda_br,
    valores_combo_estado,
)

# Debounce proposital (ms): evita rebuscar a cada tecla enquanto o usuário digita.
DEBOUNCE_BUSCA_MS = 300
UNIDADE_TODAS = "Todas"
TEXTO_SEM_ITEM = "Selecione um item na lista para ver os detalhes e o histórico de preços."
# Espaço reservado aos botões "Ver insumos" e "Ver histórico de preços".
LARGURA_BOTOES_ITEM = 330
UFS = (
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
)


def _variacao(atual, base):
    if atual is None or base in (None, 0):
        return "—"
    pct = (atual / base - 1) * 100
    if abs(pct) < 0.005:
        return "0,00%"
    return f"{pct:+.2f}%".replace(".", ",")


def _meses_no_calendario(pontos):
    """Preenche os meses que faltam entre o primeiro e o último ponto com None.

    O gráfico espaça os pontos por igual; sem isso, 04/2019 e 09/2024
    ficariam lado a lado como se fossem meses seguidos.
    """
    if not pontos:
        return []
    valores = {p.referencia: p.valor for p in pontos}
    ano, mes = map(int, pontos[0].referencia.split("-"))
    fim = pontos[-1].referencia
    serie = []
    while True:
        chave = f"{ano:04d}-{mes:02d}"
        serie.append((rotulo_mes(chave), valores.get(chave)))
        if chave >= fim:
            return serie
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def _numero_br(valor, casas):
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _percentual(fracao, casas=1):
    return f"{_numero_br(fracao * 100, casas)}%"


def _coeficiente(valor):
    """8.62 -> '8,62'; até 7 casas, sem zeros sobrando."""
    texto = f"{valor:.7f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def _texto_divisao(divisao):
    partes = [(g, f) for g, f in sorted(divisao.items(), key=lambda gf: gf[1], reverse=True) if f >= 0.005]
    if not partes:
        return ""
    return "Divisão do custo: " + " · ".join(f"{g} {_percentual(f, 0)}" for g, f in partes)


def _resumir(texto, limite=70):
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def _texto_variacao(variacao):
    """Frase sobre a mudança do custo em relação ao mês anterior do servidor."""
    if variacao is None:
        return ""
    de, para = rotulo_mes(variacao.mes_anterior), rotulo_mes(variacao.mes_atual)
    pct = variacao.percentual
    if abs(pct) < 0.005:
        return f"De {de} para {para}, o custo não mudou."
    verbo = "subiu" if pct > 0 else "caiu"
    texto = f"De {de} para {para}, o custo {verbo} {_numero_br(abs(pct), 2)}%."
    item, pontos = variacao.contribuicoes[0] if variacao.contribuicoes else (None, 0.0)
    if item is not None and abs(pontos) >= 0.005:
        def com_sinal(valor):
            return ("+" if valor > 0 else "−") + _numero_br(abs(valor), 2)

        texto += (
            f" Maior impacto: {_resumir(item.descricao)}, que responde por "
            f"{com_sinal(pontos)} dos {com_sinal(pct)} pontos."
        )
    return texto


class ConsultaSinapiFrame(tk.Frame):
    def __init__(self, parent, ctx, on_voltar):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cores = cores
        self.ctx = ctx
        self.on_voltar = on_voltar
        self._job_busca = None
        self._ultima_largura_wrap = 0
        self._refs_icones = []
        # Cada busca/histórico recebe um número; respostas atrasadas são descartadas.
        self._seq_busca = 0
        self._seq_historico = 0
        self._usando_servidor = True
        self._referencia_servidor = ""
        self._meses_servidor: list[str] = []
        self._cache_historico: dict[tuple, list] = {}
        # Painel aberto embaixo: "", "historico" ou "insumos".
        self._painel_aberto = str(obter_pref("painel_item_sinapi", "") or "")
        self._seq_insumos = 0
        # Itens da árvore de insumos que são composições ainda não abertas: iid -> código.
        self._composicoes_fechadas: dict[str, str] = {}
        # (tipo, código, estado, regime) do item selecionado, ou None.
        self._item_atual: tuple | None = None
        self._montar()
        ctx.registrar_callback_sinapi(self._ao_atualizar_sinapi)
        self._carregar_meses_servidor()

    # ------------------------------------------------------------ montagem

    def _montar(self):
        cores = self._cores
        fundo = cores.fundo
        self._icone_excel = None
        self.label_referencia = criar_barra_modulo(
            self,
            "Consulta SINAPI",
            self.on_voltar,
            texto_referencia=self._texto_referencia(),
            montar_acoes_antes_referencia=self._montar_botao_sinapi_cabecalho,
        )

        painel_busca = tk.LabelFrame(
            self,
            text="Pesquisar insumo ou composição",
            bg=fundo,
            fg=cores.texto,
            padx=10,
            pady=8,
        )
        painel_busca.pack(fill="x", padx=16, pady=(0, 8))

        linha_filtros = tk.Frame(painel_busca, bg=fundo)
        linha_filtros.pack(fill="x")

        def rotulo(texto, coluna, primeiro=False):
            tk.Label(linha_filtros, text=texto, bg=fundo, fg=cores.texto).grid(
                row=0, column=coluna, padx=(4 if primeiro else 16, 6), pady=4, sticky="w"
            )

        rotulo("Estado:", 0, primeiro=True)
        self.combo_estado = ttk.Combobox(
            linha_filtros,
            values=valores_combo_estado(self._estados_disponiveis()),
            width=14,
            state="readonly",
        )
        self.combo_estado.grid(row=0, column=1, padx=4, pady=4, sticky="w")
        self.combo_estado.set(PLACEHOLDER_ESTADO)

        rotulo("Regime:", 2)
        self.combo_regime = ttk.Combobox(
            linha_filtros,
            values=list(REGIMES),
            width=15,
            state="readonly",
        )
        self.combo_regime.grid(row=0, column=3, padx=4, pady=4, sticky="w")
        self.combo_regime.set(REGIME_PADRAO_ROTULO)

        rotulo("Unidade:", 4)
        self.combo_unidade = ttk.Combobox(
            linha_filtros,
            values=[UNIDADE_TODAS],
            width=10,
            state="readonly",
        )
        self.combo_unidade.grid(row=0, column=5, padx=4, pady=4, sticky="w")
        self.combo_unidade.set(UNIDADE_TODAS)

        rotulo("Tipo (I/C):", 6)
        self.combo_tipo = ttk.Combobox(
            linha_filtros,
            values=list(VALORES_FILTRO_TIPO),
            width=12,
            state="readonly",
        )
        self.combo_tipo.grid(row=0, column=7, padx=4, pady=4, sticky="w")
        self.combo_tipo.set(TIPO_TODOS)

        criar_label_icone(
            linha_filtros,
            "funnel-outline",
            texto="Pesquisar:",
            bg=fundo,
            fg=cores.texto_suave,
            cor=cores.titulo,
            refs=self._refs_icones,
        ).grid(row=0, column=8, padx=(16, 6), pady=4, sticky="w")

        self.var_busca = tk.StringVar()
        self.entrada_busca = ttk.Entry(linha_filtros, textvariable=self.var_busca, width=40)
        self.entrada_busca.grid(row=0, column=9, padx=4, pady=4, sticky="ew")
        linha_filtros.columnconfigure(9, weight=1)

        self._atualizar_unidades()


        self.label_status = tk.Label(
            self,
            text="Selecione o estado e digite para pesquisar.",
            font=("Arial", 9),
            fg=cores.texto_suave,
            bg=fundo,
            anchor="w",
        )
        self.label_status.pack(fill="x", padx=18, pady=(0, 4))

        # O histórico vai embaixo, com altura fixa; os resultados ocupam o resto.
        self._montar_historico()

        painel_resultados = tk.LabelFrame(
            self,
            text="Resultados",
            bg=fundo,
            fg=cores.texto,
            padx=8,
            pady=6,
        )
        painel_resultados.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        colunas = ("codigo", "tipo_ic", "descricao", "unidade", "custo")
        self.tree = ttk.Treeview(
            painel_resultados,
            columns=colunas,
            show="headings",
            height=8,
            selectmode="browse",
        )
        self.tree.heading("codigo", text="Código")
        self.tree.heading("tipo_ic", text="I/C")
        self.tree.heading("descricao", text="Descrição")
        self.tree.heading("unidade", text="Unid.")
        self.tree.heading("custo", text="Custo unit. (R$)")

        self.tree.column("codigo", width=60, minwidth=50, stretch=False, anchor="center")
        self.tree.column("tipo_ic", width=40, minwidth=36, stretch=False, anchor="center")
        self.tree.column("descricao", width=500, minwidth=200, stretch=True)
        self.tree.column("unidade", width=60, minwidth=50, stretch=False, anchor="center")
        self.tree.column("custo", width=110, minwidth=90, stretch=False, anchor="e")

        scroll_y = ttk.Scrollbar(painel_resultados, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.bind("<Configure>", self._ao_redimensionar)
        self.var_busca.trace_add("write", self._ao_digitar)
        self.combo_estado.bind("<<ComboboxSelected>>", self._ao_mudar_estado)
        self.combo_regime.bind("<<ComboboxSelected>>", self._ao_mudar_regime)
        self.combo_unidade.bind("<<ComboboxSelected>>", lambda _e: self._executar_busca())
        self.combo_tipo.bind("<<ComboboxSelected>>", lambda _e: self._executar_busca())
        self.tree.bind("<<TreeviewSelect>>", self._ao_selecionar_item)

    def _montar_historico(self):
        """
        Painel do item selecionado. Os dados do item ficam sempre visíveis;
        histórico e insumos só aparecem quando o usuário pede (ocupam espaço
        em monitores menores), um de cada vez. A escolha fica salva.
        """
        cores = self._cores
        fundo = cores.fundo
        painel = tk.LabelFrame(
            self,
            text="Item selecionado",
            bg=fundo,
            fg=cores.texto,
            padx=8,
            pady=6,
        )
        painel.pack(side="bottom", fill="x", padx=16, pady=(0, 12))

        cabecalho = tk.Frame(painel, bg=fundo)
        cabecalho.pack(fill="x")
        self.botao_historico = criar_botao_ttk_com_icone(
            cabecalho,
            texto="",
            nome_icone="analytics-outline",
            command=lambda: self._alternar_painel("historico"),
            cor_icone=cores.titulo,
            refs=self._refs_icones,
        )
        self.botao_historico.pack(side="right", anchor="n", padx=(6, 0))
        self.botao_insumos = criar_botao_ttk_com_icone(
            cabecalho,
            texto="",
            nome_icone="cube-outline",
            command=lambda: self._alternar_painel("insumos"),
            cor_icone=cores.titulo,
            refs=self._refs_icones,
        )
        self.botao_insumos.pack(side="right", anchor="n", padx=(12, 0))
        self.label_item = tk.Label(
            cabecalho,
            text=TEXTO_SEM_ITEM,
            font=("Arial", 9),
            fg=cores.texto,
            bg=fundo,
            justify="left",
            anchor="w",
        )
        self.label_item.pack(side="left", fill="x", expand=True)

        corpo = tk.Frame(painel, bg=fundo)
        self.corpo_historico = corpo
        corpo.columnconfigure(0, weight=3, uniform="hist")
        corpo.columnconfigure(1, weight=2, uniform="hist")

        self.grafico = GraficoHistorico(corpo)
        self.grafico.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        quadro_tabela = tk.Frame(corpo, bg=fundo)
        quadro_tabela.grid(row=0, column=1, sticky="nsew")
        colunas = ("mes", "valor", "anterior", "inicio")
        self.tabela_historico = ttk.Treeview(
            quadro_tabela, columns=colunas, show="headings", height=8, selectmode="none"
        )
        for coluna, titulo, largura in (
            ("mes", "Mês", 70),
            ("valor", "Valor (R$)", 110),
            ("anterior", "Mês anterior", 95),
            ("inicio", "Desde o início", 100),
        ):
            self.tabela_historico.heading(coluna, text=titulo)
            self.tabela_historico.column(
                coluna,
                width=largura,
                minwidth=60,
                anchor="center" if coluna == "mes" else "e",
                stretch=True,
            )
        rolagem = ttk.Scrollbar(quadro_tabela, orient="vertical", command=self.tabela_historico.yview)
        self.tabela_historico.configure(yscrollcommand=rolagem.set)
        self.tabela_historico.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        self._montar_insumos(painel)
        self._aplicar_paineis()

    def _montar_insumos(self, painel):
        cores = self._cores
        fundo = cores.fundo
        corpo = tk.Frame(painel, bg=fundo)
        self.corpo_insumos = corpo

        quadro = tk.Frame(corpo, bg=fundo)
        quadro.pack(fill="x")
        colunas = ("codigo", "tipo_ic", "unidade", "coeficiente", "preco", "total", "participacao")
        self.arvore_insumos = ttk.Treeview(
            quadro, columns=colunas, show="tree headings", height=8, selectmode="browse"
        )
        self.arvore_insumos.heading("#0", text="Descrição", anchor="w")
        self.arvore_insumos.column("#0", width=420, minwidth=200, stretch=True)
        for coluna, titulo, largura, ancora in (
            ("codigo", "Código", 70, "center"),
            ("tipo_ic", "I/C", 40, "center"),
            ("unidade", "Unid.", 60, "center"),
            ("coeficiente", "Coeficiente", 95, "e"),
            ("preco", "Preço unit. (R$)", 115, "e"),
            ("total", "Total (R$)", 105, "e"),
            ("participacao", "Part.", 65, "e"),
        ):
            self.arvore_insumos.heading(coluna, text=titulo)
            self.arvore_insumos.column(coluna, width=largura, minwidth=40, stretch=False, anchor=ancora)
        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.arvore_insumos.yview)
        self.arvore_insumos.configure(yscrollcommand=rolagem.set)
        self.arvore_insumos.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")
        self.arvore_insumos.bind("<<TreeviewOpen>>", self._ao_abrir_composicao)

        self.label_resumo_custo = tk.Label(
            corpo, text="", font=("Arial", 9), fg=cores.texto, bg=fundo, anchor="w", justify="left"
        )
        self.label_resumo_custo.pack(fill="x", pady=(6, 0))
        # Só aparece quando o servidor tem mais de um mês para comparar.
        self.label_variacao = tk.Label(
            corpo, text="", font=("Arial", 9), fg=cores.texto_suave, bg=fundo, anchor="w", justify="left"
        )

    def _aplicar_paineis(self):
        self.corpo_historico.pack_forget()
        self.corpo_insumos.pack_forget()
        if self._painel_aberto == "historico":
            self.corpo_historico.pack(fill="x", pady=(6, 0))
        elif self._painel_aberto == "insumos":
            self.corpo_insumos.pack(fill="x", pady=(6, 0))
        self.botao_historico.config(
            text="Ocultar histórico" if self._painel_aberto == "historico" else "Ver histórico de preços"
        )
        self.botao_insumos.config(
            text="Ocultar insumos" if self._painel_aberto == "insumos" else "Ver insumos"
        )

    def _alternar_painel(self, nome):
        self._painel_aberto = "" if self._painel_aberto == nome else nome
        self._aplicar_paineis()
        definir_pref("painel_item_sinapi", self._painel_aberto)
        self._carregar_painel()

    def _carregar_painel(self):
        if self._painel_aberto == "historico":
            self._carregar_historico()
        elif self._painel_aberto == "insumos":
            self._carregar_insumos()

    # ------------------------------------------------------- cabeçalho

    def _estados_disponiveis(self):
        return self.ctx.obter_estados() or list(UFS)

    def _texto_referencia(self):
        if self._usando_servidor_ok():
            meses = self._meses_servidor
            texto = f"Referência SINAPI: {rotulo_mes(self._referencia_servidor)} · servidor"
            if len(meses) > 1:
                texto += f" · histórico: {len(meses)} meses entre {rotulo_mes(meses[0])} e {rotulo_mes(meses[-1])}"
            return texto
        ref = self.ctx.sinapi_referencia_local
        if ref in ("", "BASE AUSENTE"):
            return "Base não carregada"
        return f"Referência SINAPI: {ref} · neste computador"

    def _usando_servidor_ok(self):
        return getattr(self, "_usando_servidor", False) and bool(getattr(self, "_referencia_servidor", ""))

    def _atualizar_cabecalho(self):
        if self.label_referencia is not None:
            self.label_referencia.config(text=self._texto_referencia())

    def _cor_status(self, mensagem, *, vazio=False):
        cores = self._cores
        texto = (mensagem or "").lower()
        if "indisponível" in texto or "nenhum item" in texto or "sem conexão" in texto:
            return cores.perigo
        if vazio or "limita" in texto:
            return "#ffb74d" if cores.escuro else "#a67c00"
        return cores.texto_suave

    def _montar_botao_sinapi_cabecalho(self, parent):
        cores = self._cores
        kwargs_botao = {
            "text": "Abrir SINAPI Completa",
            "command": self._abrir_sinapi_real,
            "bg": cores.fundo,
            "activebackground": cores.fundo_hover,
            "relief": "flat",
            "bd": 0,
            "padx": 4,
            "pady": 0,
            "cursor": "hand2",
            "font": ("Arial", 9),
            "fg": cores.texto,
            "activeforeground": cores.texto,
            "highlightthickness": 0,
        }
        try:
            self._icone_excel = carregar_png_icone(self, "excel24.png")
            kwargs_botao["image"] = self._icone_excel
            kwargs_botao["compound"] = "left"
        except (FileNotFoundError, OSError, tk.TclError):
            pass
        tk.Button(parent, **kwargs_botao).pack(side="right", padx=(0, 10))

    def _abrir_sinapi_real(self):
        caminho = obter_xlsx_sinapi_referencia_mais_recente()
        if caminho is None or not caminho.is_file():
            messagebox.showwarning(
                "SINAPI Real",
                (
                    "Nenhum arquivo Excel da SINAPI foi encontrado em "
                    "sinapi/sinapi_referencia.\n\n"
                    "Aguarde a atualização automática ou verifique a pasta."
                ),
                parent=self.winfo_toplevel(),
            )
            return
        try:
            os.startfile(str(caminho))
        except OSError as exc:
            messagebox.showerror(
                "SINAPI Real",
                f"Não foi possível abrir o arquivo:\n{caminho}\n\n{exc}",
                parent=self.winfo_toplevel(),
            )

    # ---------------------------------------------- trabalho em segundo plano

    def _em_segundo_plano(self, trabalho, ao_terminar):
        """Roda `trabalho()` numa thread e entrega (resultado, erro) na interface."""
        self.ctx.iniciar_consumo_fila_ui()

        def executar():
            try:
                resultado, erro = trabalho(), None
            except Exception as exc:  # entregue à interface, que decide o que mostrar
                resultado, erro = None, exc
            self.ctx._agendar_na_janela(lambda: self._se_existe(ao_terminar, resultado, erro))

        threading.Thread(target=executar, daemon=True).start()

    def _se_existe(self, funcao, *args):
        try:
            if self.winfo_exists():
                funcao(*args)
        except tk.TclError:
            pass

    def _carregar_meses_servidor(self):
        cliente = get_cliente_sinapi_api()

        def trabalho():
            atuais = cliente.referencias()
            try:
                antigos = cliente.meses_historico()
            except SinapiApiErro:
                antigos = []  # sem histórico antigo, a consulta segue com os meses atuais
            return atuais, antigos

        def ao_terminar(resultado, erro):
            atuais, antigos = resultado if erro is None else ([], [])
            if not atuais:
                self._usando_servidor = False
            else:
                self._usando_servidor = True
                self._meses_servidor = sorted(set(atuais) | set(antigos))
                self._referencia_servidor = atuais[-1]
            self._atualizar_cabecalho()

        self._em_segundo_plano(trabalho, ao_terminar)

    # ------------------------------------------------------------ layout

    def _ao_redimensionar(self, event=None):
        if event is not None and event.widget is not self:
            return
        self.ajustar_layout()

    def ajustar_layout(self):
        self.update_idletasks()
        largura = self.winfo_width()
        if largura < 200:
            return
        if largura == self._ultima_largura_wrap:
            return
        self._ultima_largura_wrap = largura
        # Margem horizontal dos painéis (padx 16) + padding interno
        wrap = max(280, largura - 56)
        self.label_item.config(wraplength=max(240, wrap - LARGURA_BOTOES_ITEM))

    # ------------------------------------------------------------ filtros

    def _unidade_selecionada(self):
        valor = self.combo_unidade.get().strip()
        return None if not valor or valor == UNIDADE_TODAS else valor

    def _tipo_selecionado(self):
        return tipo_sinapi_para_filtro(self.combo_tipo.get())

    def _regime_selecionado(self):
        return REGIMES.get(self.combo_regime.get(), REGIMES[REGIME_PADRAO_ROTULO])

    def _aplicar_unidades(self, unidades):
        valores = [UNIDADE_TODAS] + list(unidades)
        atual = self.combo_unidade.get().strip()
        self.combo_unidade["values"] = valores
        if atual in valores:
            self.combo_unidade.set(atual)
        else:
            self.combo_unidade.set(UNIDADE_TODAS)

    def _atualizar_unidades(self, consulta=None):
        estado = estado_do_combo(self.combo_estado.get())
        if consulta is None:
            consulta = self.var_busca.get() if hasattr(self, "var_busca") else ""
        texto = consulta
        if texto and texto.strip():
            unidades = obter_unidades_sinapi(self.ctx.sinapi, estado or None, texto)
        else:
            unidades = obter_unidades_sinapi(self.ctx.sinapi, estado or None)
        self._aplicar_unidades(unidades)

    def _ao_mudar_estado(self, _event=None):
        self._limpar_historico()
        self._executar_busca()

    def _ao_mudar_regime(self, _event=None):
        self._limpar_historico()
        self._executar_busca()

    def _ao_atualizar_sinapi(self):
        estados = self._estados_disponiveis()
        self.combo_estado["values"] = valores_combo_estado(estados)
        if self.combo_estado.get() not in self.combo_estado["values"]:
            self.combo_estado.set(PLACEHOLDER_ESTADO)
        self._atualizar_cabecalho()
        if self.var_busca.get().strip():
            self._executar_busca()

    def _ao_digitar(self, *_args):
        if self._job_busca is not None:
            self.after_cancel(self._job_busca)
        self._job_busca = self.after(DEBOUNCE_BUSCA_MS, self._executar_busca)

    # ------------------------------------------------------------- busca

    def _executar_busca(self):
        if self._job_busca is not None:
            self.after_cancel(self._job_busca)
            self._job_busca = None

        estado = estado_do_combo(self.combo_estado.get())
        consulta = self.var_busca.get()
        unidade = self._unidade_selecionada()
        tipo = self._tipo_selecionado()
        regime = self._regime_selecionado()

        if not estado:
            self.label_status.config(
                text="Selecione um estado antes de pesquisar.",
                fg=self._cores.perigo,
            )
            return
        if not consulta.strip():
            self._preencher_resultados(None)
            self.label_status.config(
                text="Digite palavras ou o código do insumo ou composição para pesquisar.",
                fg=self._cores.texto_suave,
            )
            return

        self._seq_busca += 1
        seq = self._seq_busca
        self.label_status.config(text="Pesquisando no servidor da SINAPI…", fg=self._cores.texto_suave)
        cliente = get_cliente_sinapi_api()

        def trabalho():
            return cliente.pesquisar(consulta, estado, regime=regime, unidade=unidade, tipo=tipo)

        def ao_terminar(resultado, erro):
            if seq != self._seq_busca:
                return  # o usuário já digitou outra coisa
            if erro is None:
                self._usando_servidor = True
                if resultado.referencia:
                    self._referencia_servidor = resultado.referencia
                self._atualizar_cabecalho()
                self._mostrar_busca(resultado.resultados, resultado.mensagem, resultado.unidades)
                return
            self._buscar_neste_computador(estado, consulta, unidade, tipo, regime, erro)

        self._em_segundo_plano(trabalho, ao_terminar)

    def _buscar_neste_computador(self, estado, consulta, unidade, tipo, regime, erro):
        """Plano B: sem servidor, pesquisa a base baixada neste computador."""
        self._usando_servidor = False
        self._atualizar_cabecalho()
        motivo = str(erro) if isinstance(erro, SinapiApiErro) else "O servidor da SINAPI não respondeu."
        if self.ctx.sinapi_local.empty:
            self._preencher_resultados(None)
            self.label_status.config(
                text=f"{motivo} E não há base SINAPI neste computador.",
                fg=self._cores.perigo,
            )
            return
        resultados, mensagem, unidades = pesquisar_sinapi(
            self.ctx.sinapi_local, estado, consulta, unidade=unidade, tipo=tipo
        )
        aviso = f"{motivo} Mostrando a base deste computador ({self.ctx.sinapi_referencia_local})"
        if regime != REGIMES[REGIME_PADRAO_ROTULO]:
            aviso += ", que só tem o não desonerado"
        self._mostrar_busca(resultados, f"{aviso}. {mensagem}", unidades, cor=self._cores.perigo)

    def _mostrar_busca(self, resultados, mensagem, unidades, cor=None):
        self._aplicar_unidades(unidades)
        self._preencher_resultados(resultados)
        self.label_status.config(
            text=mensagem,
            fg=cor or self._cor_status(mensagem, vazio=resultados.empty),
        )

    def _preencher_resultados(self, df):
        self.tree.delete(*self.tree.get_children())
        self._limpar_historico()
        if df is None:
            return
        for _, linha in df.iterrows():
            self.tree.insert(
                "",
                "end",
                values=(
                    str(linha.get("codigo", "")),
                    str(linha.get("tipo", "")).strip().upper()[:1] or "—",
                    str(linha.get("descricao", "")),
                    str(linha.get("unidade", "")),
                    formatar_moeda_br(linha.get("custo", 0)),
                ),
            )

    # --------------------------------------------------------- histórico

    def _limpar_historico(self):
        self._seq_historico += 1
        self._item_atual = None
        self.tabela_historico.delete(*self.tabela_historico.get_children())
        self.label_item.config(text=TEXTO_SEM_ITEM)
        self.grafico.mostrar_aviso("Selecione um item para ver o histórico de preços.")
        self._limpar_insumos("Selecione uma composição para ver os insumos.")

    def _ao_selecionar_item(self, _event=None):
        selecionado = self.tree.selection()
        if not selecionado:
            return
        valores = self.tree.item(selecionado[0], "values")
        if len(valores) < 5:
            return
        codigo, tipo_ic, descricao, unidade, _custo = valores
        estado = estado_do_combo(self.combo_estado.get())
        regime = self._regime_selecionado()
        rotulo_regime = self.combo_regime.get()
        tipo_rotulo = nome_tipo_sinapi(tipo_ic) or tipo_ic
        self.label_item.config(
            text=f"{codigo} · {tipo_rotulo} · {unidade} · {estado} · {rotulo_regime}\n{descricao}"
        )
        self._item_atual = (tipo_ic, codigo, estado, regime)
        # Descarta histórico e insumos ainda chegando do item anterior.
        self._seq_historico += 1
        self._limpar_insumos("")
        self.tabela_historico.delete(*self.tabela_historico.get_children())
        self.grafico.mostrar_aviso("Selecione um item para ver o histórico de preços.")
        self._carregar_painel()

    def _carregar_historico(self):
        """Busca (ou reaproveita) o histórico do item selecionado e desenha."""
        if self._item_atual is None:
            return
        tipo_ic, codigo, estado, regime = self._item_atual
        self.tabela_historico.delete(*self.tabela_historico.get_children())

        if not self._usando_servidor:
            self.grafico.mostrar_aviso(
                "O histórico vem do servidor da SINAPI, que está sem conexão agora."
            )
            return

        chave = (tipo_ic, codigo, estado, regime)
        if chave in self._cache_historico:
            self._mostrar_historico(self._cache_historico[chave])
            return

        self._seq_historico += 1
        seq = self._seq_historico
        self.grafico.mostrar_aviso("Carregando o histórico…")
        cliente = get_cliente_sinapi_api()

        def ao_terminar(pontos, erro):
            if seq != self._seq_historico:
                return
            if erro is not None:
                motivo = str(erro) if isinstance(erro, SinapiApiErro) else "Não foi possível carregar o histórico."
                self.grafico.mostrar_aviso(motivo)
                return
            self._cache_historico[chave] = pontos
            self._mostrar_historico(pontos)

        self._em_segundo_plano(
            lambda: cliente.historico(tipo_ic, codigo, estado, regime=regime), ao_terminar
        )

    # ----------------------------------------------------------- insumos

    def _limpar_insumos(self, mensagem):
        self._seq_insumos += 1
        self._composicoes_fechadas.clear()
        self.arvore_insumos.delete(*self.arvore_insumos.get_children())
        self.label_resumo_custo.config(text=mensagem, fg=self._cores.texto_suave)
        self._mostrar_variacao("")

    def _mostrar_variacao(self, texto):
        self.label_variacao.config(text=texto)
        if texto:
            self.label_variacao.pack(fill="x")
        else:
            self.label_variacao.pack_forget()

    def _carregar_insumos(self):
        if self._item_atual is None:
            self._limpar_insumos("Selecione uma composição para ver os insumos.")
            return
        tipo_ic, codigo, estado, regime = self._item_atual
        if tipo_ic != "C":
            self._limpar_insumos("Este item é um insumo. Selecione uma composição (C) para ver do que ela é feita.")
            return
        if not self._usando_servidor:
            self._limpar_insumos("Os insumos vêm do servidor da SINAPI, que está sem conexão agora.")
            return
        if self.arvore_insumos.get_children():
            return  # já mostrando esta composição
        self._limpar_insumos("Carregando os insumos…")
        seq = self._seq_insumos
        cliente = get_cliente_sinapi_api()

        def ao_terminar(composicao, erro):
            if seq != self._seq_insumos:
                return
            if erro is not None or composicao is None:
                motivo = str(erro) if isinstance(erro, SinapiApiErro) else "Não foi possível carregar os insumos."
                self._limpar_insumos(motivo)
                return
            if not composicao.itens:
                self._limpar_insumos("A SINAPI não lista itens para esta composição.")
                return
            self._preencher_itens("", composicao.itens, composicao.custo)
            self.label_resumo_custo.config(text="Calculando a divisão do custo…", fg=self._cores.texto_suave)
            self._carregar_resumo_custo(seq, codigo, estado, regime)

        self._em_segundo_plano(lambda: cliente.composicao(codigo, estado, regime=regime), ao_terminar)

    def _preencher_itens(self, pai, itens, custo_pai):
        """Insere os itens de uma composição, do que mais pesa no custo ao que menos pesa."""
        for item in sorted(itens, key=lambda i: i.total or 0.0, reverse=True):
            participacao = (
                _percentual(item.total / custo_pai) if item.total is not None and custo_pai else "—"
            )
            iid = self.arvore_insumos.insert(
                pai,
                "end",
                text=item.descricao,
                values=(
                    item.codigo,
                    item.tipo,
                    item.unidade,
                    _coeficiente(item.coeficiente),
                    formatar_moeda_br(item.preco) if item.preco is not None else "sem preço",
                    formatar_moeda_br(item.total) if item.total is not None else "—",
                    participacao,
                ),
            )
            if item.tipo == "C":
                # Filho provisório só para mostrar a seta; os itens vêm ao abrir.
                self.arvore_insumos.insert(iid, "end", text="Carregando…")
                self._composicoes_fechadas[iid] = item.codigo

    def _ao_abrir_composicao(self, _event=None):
        iid = self.arvore_insumos.focus()
        codigo = self._composicoes_fechadas.pop(iid, None)
        if codigo is None or self._item_atual is None:
            return
        _tipo, _codigo, estado, regime = self._item_atual
        seq = self._seq_insumos
        cliente = get_cliente_sinapi_api()

        def ao_terminar(composicao, erro):
            if seq != self._seq_insumos or not self.arvore_insumos.exists(iid):
                return
            self.arvore_insumos.delete(*self.arvore_insumos.get_children(iid))
            if erro is not None or composicao is None or not composicao.itens:
                self.arvore_insumos.insert(iid, "end", text="Não foi possível carregar os itens.")
                self._composicoes_fechadas[iid] = codigo  # tenta de novo ao reabrir
                return
            self._preencher_itens(iid, composicao.itens, composicao.custo)

        self._em_segundo_plano(lambda: cliente.composicao(codigo, estado, regime=regime), ao_terminar)

    def _carregar_resumo_custo(self, seq, codigo, estado, regime):
        cliente = get_cliente_sinapi_api()

        def trabalho():
            return (
                cliente.divisao_do_custo(codigo, estado, regime=regime),
                cliente.variacao_mes_anterior(codigo, estado, regime=regime),
            )

        def ao_terminar(resultado, erro):
            if seq != self._seq_insumos:
                return
            if erro is not None:
                self.label_resumo_custo.config(text="")
                return
            divisao, variacao = resultado
            self.label_resumo_custo.config(text=_texto_divisao(divisao), fg=self._cores.texto)
            self._mostrar_variacao(_texto_variacao(variacao))

        self._em_segundo_plano(trabalho, ao_terminar)

    def _mostrar_historico(self, pontos):
        # Começa no primeiro mês com preço: itens criados em 2024 não
        # arrastam o gráfico (nem a tabela) até 2019.
        inicio = next((i for i, p in enumerate(pontos) if p.valor is not None), len(pontos))
        pontos = pontos[inicio:]
        dados = [(rotulo_mes(p.referencia), p.valor) for p in pontos]
        self.grafico.mostrar(_meses_no_calendario(pontos))
        com_preco = [(m, v) for m, v in dados if v is not None]
        if len(com_preco) == 1:
            mes, valor = com_preco[0]
            self.grafico.mostrar_aviso(
                f"Só há preço de {mes} para este item neste estado: {formatar_moeda_br(valor)}."
            )

        primeiro = next((v for _m, v in dados if v is not None), None)
        anterior = None
        linhas = []
        for mes, valor in dados:
            linhas.append(
                (
                    mes,
                    formatar_moeda_br(valor) if valor is not None else "sem preço",
                    _variacao(valor, anterior),
                    _variacao(valor, primeiro),
                )
            )
            if valor is not None:
                anterior = valor
        # Mais recente no topo da tabela.
        for linha in reversed(linhas):
            self.tabela_historico.insert("", "end", values=linha)

    def focar(self):
        self.entrada_busca.focus_set()
        self.after_idle(self.ajustar_layout)
