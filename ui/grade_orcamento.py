import tkinter as tk
from tkinter import ttk
from typing import Literal

from core.orcamento_customizado import TIPO_GRUPO
from core.texto_busca import texto_busca
from ui.icones import criar_icone_svg
from ui.temas import cores_grade, cores_tema
from ui.widgets import DicaAoParar

TkAnchor = Literal["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"]
Coluna = tuple[str, str, int, TkAnchor, int]

COLUNAS: tuple[Coluna, ...] = (
    ("item", "Item", 68, "center", 0),
    ("codigo", "Código", 72, "center", 0),
    ("tipo_ic", "I/C", 40, "center", 0),
    ("descricao", "Descrição", 180, "w", 1),
    ("quantidade", "Qtd.", 64, "w", 0),
    ("unidade", "Unid.", 48, "w", 0),
    ("custo_unit", "Custo unit.", 92, "w", 0),
    ("custo_bdi", "Custo c/ BDI", 92, "w", 0),
    ("total", "Total", 96, "center", 0),
)

LIMIAR_ARRASTE_PX = 8


class GradeOrcamento(tk.Frame):
    """Grade orçamentária com Canvas — uma linha (Frame) por item, altura variável."""

    def __init__(
        self,
        parent,
        on_duplo_clique_qtd=None,
        on_duplo_clique_codigo=None,
        on_duplo_clique_descricao_grupo=None,
        on_duplo_clique_item_grupo=None,
        on_tecla_delete=None,
        on_salvar_nome_grupo=None,
        on_reordenar_item=None,
        on_reordenar_etapa=None,
        on_menu_contexto=None,
        on_previa_composicao=None,
        grupo_renomeavel=None,
    ):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cg = cores_grade(self)
        self.on_duplo_clique_qtd = on_duplo_clique_qtd
        self.on_duplo_clique_codigo = on_duplo_clique_codigo
        self.on_duplo_clique_descricao_grupo = on_duplo_clique_descricao_grupo
        self.on_duplo_clique_item_grupo = on_duplo_clique_item_grupo
        self.on_tecla_delete = on_tecla_delete
        self.on_salvar_nome_grupo = on_salvar_nome_grupo
        self.on_reordenar_item = on_reordenar_item
        self.on_reordenar_etapa = on_reordenar_etapa
        self.on_menu_contexto = on_menu_contexto
        self.on_previa_composicao = on_previa_composicao
        # grupo_renomeavel(grupo_id) -> bool: etapas cujo nome não pode ser
        # trocado (ex.: geradas por anomalia) não mostram "Alterar descrição".
        self.grupo_renomeavel = grupo_renomeavel
        self._dica = DicaAoParar(self)
        self._icone_previa = None
        self._linhas = []
        self._selecao_metas: list[dict] = []
        self._ancora_indice: int | None = None
        self._tem_itens_depreciados = False
        self._largura_descricao = 280
        self._reconstruindo = False
        self._fracao_scroll_salva = 0.0
        self._edicao: dict | None = None
        self._drag: dict | None = None
        self._marcador_drop = None
        self._lbl_vazio = None
        self._frame_construcao: tk.Frame | None = None
        self._lbl_vazio_construcao: tk.Label | None = None
        self._filtro = ""
        self._montar()
        self._carregar_icone_previa()

    def _carregar_icone_previa(self):
        if self.on_previa_composicao is None:
            return
        try:
            self._icone_previa = criar_icone_svg(
                self, "search-outline", altura=14, cor=self._cg.marcador
            )
        except (ImportError, FileNotFoundError, tk.TclError, OSError):
            self._icone_previa = None

    def _montar(self):
        cg = self._cg
        self.cabecalho = tk.Frame(self, bg=cg.cabecalho, highlightbackground=cg.borda, highlightthickness=1)
        self.cabecalho.pack(fill="x")

        for col, (_chave, titulo, largura_min, anchor, peso) in enumerate(COLUNAS):
            tk.Label(
                self.cabecalho,
                text=titulo,
                font=("Arial", 9, "bold"),
                bg=cg.cabecalho,
                fg=cg.texto_cabecalho,
                anchor=anchor,
                padx=4,
                pady=6,
            ).grid(row=0, column=col, sticky="nsew", padx=(0, 1))
            self.cabecalho.columnconfigure(col, minsize=largura_min, weight=peso)

        container = tk.Frame(self, bg=cores_tema(self).fundo)
        container.pack(fill="both", expand=True, pady=(2, 0))

        self.canvas = tk.Canvas(
            container, highlightthickness=0, bg=cg.fundo, takefocus=1
        )
        self.scrollbar = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        self.frame_linhas, self._lbl_vazio = self._criar_frame_linhas()
        self._janela_canvas = self.canvas.create_window((0, 0), window=self.frame_linhas, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.canvas.bind("<Configure>", self._ao_redimensionar_canvas)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        for alvo in (self, container, self.canvas, self.cabecalho):
            self._vincular_tecla_delete(alvo)

    def _criar_frame_linhas(self) -> tuple[tk.Frame, tk.Label]:
        """Quadro que recebe as linhas, e o rótulo de grade vazia dele."""
        frame = tk.Frame(self.canvas, bg=self._cg.fundo)
        frame.bind("<Configure>", self._atualizar_scrollregion)
        frame.bind("<MouseWheel>", self._on_mousewheel)
        self._vincular_tecla_delete(frame)
        lbl_vazio = tk.Label(
            frame,
            text="",
            font=("Arial", 10),
            fg=self._cg.vazio,
            bg=self._cg.fundo,
            justify="center",
            pady=28,
        )
        return frame, lbl_vazio

    # Buffer duplo: durante a reconstrução as linhas novas vão para um quadro
    # que ainda não está na tela; no fim ele substitui o visível de uma vez.
    # Montar fora da tela e mostrar tudo junto custa menos da metade de montar
    # linha a linha num quadro visível, e o quadro antigo é descartado inteiro.

    def _descartar_frame_construcao(self):
        frame = self._frame_construcao
        self._frame_construcao = None
        self._lbl_vazio_construcao = None
        if frame is not None:
            try:
                frame.destroy()
            except tk.TclError:
                pass

    def _trocar_para_frame_construcao(self):
        novo = self._frame_construcao
        if novo is None:
            return
        antigo = self.frame_linhas
        self.canvas.itemconfigure(self._janela_canvas, window=novo)
        self.frame_linhas = novo
        self._lbl_vazio = self._lbl_vazio_construcao
        self._frame_construcao = None
        self._lbl_vazio_construcao = None
        self._destruir_aos_poucos(antigo)

    def _destruir_aos_poucos(self, frame, lote=12):
        """Destrói o quadro antigo em pequenos lotes, com a grade nova já na tela.

        Destruir ~1.000 widgets de uma vez travava a tela por ~0,5 s; em lotes
        entre um evento e outro, o usuário não percebe.
        """
        try:
            filhos = list(frame.winfo_children())
        except tk.TclError:
            return

        def passo():
            for widget in filhos[:lote]:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
            del filhos[:lote]
            if filhos:
                try:
                    self.after(1, passo)
                    return
                except tk.TclError:
                    pass  # grade sendo fechada: destrói o resto agora
            try:
                frame.destroy()
            except tk.TclError:
                pass

        try:
            self.after(1, passo)
        except tk.TclError:
            frame.destroy()

    def _vincular_tecla_delete(self, widget):
        for tecla in ("<Delete>", "<KP_Delete>"):
            widget.bind(tecla, self._ao_tecla_delete, add="+")

    def _ao_tecla_delete(self, event):
        if self.on_tecla_delete is not None:
            self.on_tecla_delete(event)
            return "break"


    def _conteudo_cabe_no_canvas(self):
        self.update_idletasks()
        bbox = self.canvas.bbox("all")
        if not bbox:
            return True
        return (bbox[3] - bbox[1]) <= self.canvas.winfo_height()

    def _on_mousewheel(self, event):
        if not event.delta:
            return
        if self._conteudo_cabe_no_canvas():
            return
        pos = self.canvas.yview()
        if event.delta > 0 and pos[0] <= 0:
            return
        if event.delta < 0 and pos[1] >= 1:
            return
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _atualizar_scrollregion(self, _event=None):
        if self._reconstruindo:
            return
        bbox = self.canvas.bbox("all")
        if bbox:
            self.canvas.configure(scrollregion=bbox)

    def iniciar_reconstrucao(self):
        self.update_idletasks()
        self._reconstruindo = True
        try:
            self._fracao_scroll_salva = float(self.canvas.yview()[0])
        except tk.TclError:
            self._fracao_scroll_salva = 0.0
        # Sobra de uma reconstrução interrompida por erro: descarta.
        self._descartar_frame_construcao()
        self._frame_construcao, self._lbl_vazio_construcao = self._criar_frame_linhas()

    def salvar_fracao_scroll(self):
        return self._fracao_scroll_salva

    def _soma_colunas_fixas(self) -> int:
        total = 0
        for col, (_chave, _titulo, largura_min, _anchor, peso) in enumerate(COLUNAS):
            if peso:
                continue
            info = self.cabecalho.grid_columnconfigure(col)
            minsize = int(info.get("minsize") or largura_min)
            total += max(largura_min, minsize)
        return total + len(COLUNAS)

    def _aplicar_largura_descricao(self, largura_canvas: int):
        largura = max(int(largura_canvas), 400)
        nova = max(120, largura - self._soma_colunas_fixas() - 24)
        if nova == self._largura_descricao:
            return  # as linhas já foram criadas com essa largura
        self._largura_descricao = nova
        for linha in self._linhas:
            if linha.get("lbl_descricao"):
                linha["lbl_descricao"].config(wraplength=self._largura_descricao)

    def _uniformizar_colunas(
        self,
        chaves=("quantidade", "unidade", "custo_unit", "custo_bdi", "total"),
    ):
        """A mesma largura em todas as linhas, para um texto longo não empurrar a quantidade.

        winfo_reqwidth() já vem certo logo após criar o Label; não é preciso
        forçar um passe de layout (update_idletasks) antes de medir, o que
        custava quase 1 s numa grade de ~100 linhas.
        """
        for chave in chaves:
            col = next(i for i, item in enumerate(COLUNAS) if item[0] == chave)
            _chave, _titulo, minimo, _anchor, peso = COLUNAS[col]
            largura = minimo
            for lbl in self.cabecalho.grid_slaves(row=0, column=col):
                largura = max(largura, lbl.winfo_reqwidth())
            for linha in self._linhas:
                for lbl in linha["frame"].grid_slaves(row=0, column=col):
                    largura = max(largura, lbl.winfo_reqwidth())
            largura += 2
            self.cabecalho.columnconfigure(col, minsize=largura, weight=peso)
            for linha in self._linhas:
                linha["frame"].columnconfigure(col, minsize=largura, weight=peso)

    def _ao_redimensionar_canvas(self, event):
        largura = max(event.width, 400)
        self.canvas.itemconfig(self._janela_canvas, width=largura)
        self._aplicar_largura_descricao(largura)
        self._atualizar_scrollregion()

    def limpar(self):
        self._dica.esconder()
        self._encerrar_edicao_inline(descartar=True)
        self._encerrar_arraste(limpar_apenas=True)
        if self._frame_construcao is None:
            for linha in self._linhas:
                linha["frame"].destroy()
        # Em reconstrução, as linhas antigas somem junto com o quadro antigo
        # na troca (destruir uma a uma, ainda na tela, era bem mais caro).
        self._linhas.clear()
        self._selecao_metas.clear()
        self._ancora_indice = None
        self._tem_itens_depreciados = False
        self._ocultar_vazio()

    def definir_vazio(self, texto: str | None):
        """Mostra mensagem central quando a grade não tem linhas."""
        if not texto or self._linhas:
            self._ocultar_vazio()
            return
        if self._lbl_vazio is None:
            return
        self._lbl_vazio.config(text=texto)
        self._lbl_vazio.pack(fill="x", expand=True)

    def _ocultar_vazio(self):
        if self._lbl_vazio is None:
            return
        try:
            self._lbl_vazio.pack_forget()
        except tk.TclError:
            pass

    def tem_itens_depreciados(self) -> bool:
        return self._tem_itens_depreciados

    def salvar_posicao_scroll(self):
        self.update_idletasks()
        try:
            return float(self.canvas.yview()[0])
        except tk.TclError:
            return 0.0

    def restaurar_fracao_scroll(self, fracao_top):
        self.update_idletasks()
        bbox = self.canvas.bbox("all")
        if not bbox:
            return
        self.canvas.configure(scrollregion=bbox)
        self.update_idletasks()
        self.canvas.yview_moveto(max(0.0, min(1.0, fracao_top)))

    def finalizar_reconstrucao(self, fracao_top=None, metas_selecionadas=None):
        if fracao_top is None:
            fracao_top = self._fracao_scroll_salva
        self._uniformizar_colunas()
        self._aplicar_largura_descricao(self.canvas.winfo_width())
        self._trocar_para_frame_construcao()
        self._reconstruindo = False
        self.restaurar_fracao_scroll(fracao_top)
        if metas_selecionadas is not None:
            existentes = [
                meta
                for meta in metas_selecionadas
                if self._indice_por_meta(meta) is not None
            ]
            if existentes:
                self.selecionar_metas(existentes)
            else:
                self._selecao_metas.clear()
                self._ancora_indice = None
                self._atualizar_destaques()

    def adicionar_linha(
        self,
        meta,
        valores,
        estilo="item",
        alerta_depreciado=False,
        alerta_estado_alternativo=False,
        alerta_discriminar=False,
    ):
        idx = len(self._linhas)
        self._ocultar_vazio()
        cg = self._cg
        cor_fundo = cg.grupo if estilo == "grupo" else cg.fundo
        if alerta_depreciado and estilo != "grupo":
            cor_fundo = cg.alerta_depreciado
            self._tem_itens_depreciados = True
        elif alerta_discriminar and estilo != "grupo":
            cor_fundo = cg.discriminar
        elif alerta_estado_alternativo and estilo != "grupo":
            cor_fundo = cg.estado_alternativo
        elif estilo != "grupo" and idx % 2 == 1:
            cor_fundo = cg.zebra

        pai = self._frame_construcao if self._frame_construcao is not None else self.frame_linhas
        frame = tk.Frame(
            pai,
            bg=cor_fundo,
            highlightbackground=cg.borda,
            highlightthickness=0,
        )
        frame.pack(fill="x", pady=(0, 1))
        frame.bind("<MouseWheel>", self._on_mousewheel)

        fonte = ("Arial", 9, "bold") if estilo == "grupo" else ("Arial", 9)
        cor_texto = cg.composicao if estilo == "composicao" else cg.texto

        widgets = {}
        dicas = []  # (widget, texto) das células que mudam com duplo clique
        for col, (chave, _titulo, largura_min, anchor, peso) in enumerate(COLUNAS):
            texto = valores.get(chave, "")
            if chave == "descricao":
                lbl = tk.Label(
                    frame,
                    text=texto,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor="w",
                    justify="left",
                    wraplength=self._largura_descricao,
                    padx=4,
                    pady=5,
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))
                widgets["lbl_descricao"] = lbl
                if estilo == "grupo" and self._grupo_pode_renomear(meta):
                    dicas.append((lbl, "Duplo clique para alterar a descrição"))
                if estilo == "grupo":
                    lbl.config(cursor="hand2" if self._grupo_pode_renomear(meta) else "")
                    lbl.bind(
                        "<Double-1>",
                        lambda _e, m=meta, l=lbl: self._iniciar_edicao_nome_grupo(m, l),
                    )
            elif chave == "codigo" and estilo != "grupo":
                lbl = tk.Label(
                    frame,
                    text=texto,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor=anchor,
                    padx=4,
                    pady=5,
                    cursor="hand2",
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))
                lbl.bind("<Double-1>", lambda _e, m=meta: self._duplo_clique_codigo(m))
                if self.on_duplo_clique_codigo is not None:
                    dicas.append((lbl, "Duplo clique para alterar o código"))
            elif chave == "item" and estilo == "grupo":
                cursor_item = "fleur" if self.on_reordenar_etapa else "hand2"
                texto_item = f"⠿ {texto}" if self.on_reordenar_etapa else texto
                lbl = tk.Label(
                    frame,
                    text=texto_item,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor=anchor,
                    padx=4,
                    pady=5,
                    cursor=cursor_item,
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))
                lbl.bind(
                    "<Double-1>",
                    lambda _e, m=meta: self._duplo_clique_item_grupo(m),
                )
                if self.on_reordenar_etapa:
                    dicas.append((
                        lbl,
                        "Arraste para reordenar a etapa\nDuplo clique: escolher posição",
                    ))
            elif chave == "item":
                lbl = tk.Label(
                    frame,
                    text=texto,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor=anchor,
                    padx=4,
                    pady=5,
                    cursor="fleur" if self.on_reordenar_item else "",
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(10, 1))
                if self.on_reordenar_item:
                    dicas.append((lbl, "Arraste para reordenar o item"))
            elif chave == "quantidade" and estilo != "grupo" and texto:
                lbl = tk.Label(
                    frame,
                    text=texto,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor=anchor,
                    padx=4,
                    pady=5,
                    cursor="hand2",
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))
                lbl.bind("<Double-1>", lambda _e, m=meta: self._duplo_clique_qtd(m))
                if self.on_duplo_clique_qtd is not None:
                    dicas.append((lbl, "Duplo clique para alterar o quantitativo"))
                widgets["lbl_quantidade"] = lbl
            elif (
                chave == "tipo_ic"
                and estilo == "composicao"
                and self.on_previa_composicao is not None
            ):
                if self._icone_previa is not None:
                    lbl = tk.Label(
                        frame,
                        image=self._icone_previa,
                        bg=cor_fundo,
                        cursor="hand2",
                        padx=4,
                        pady=5,
                    )
                    lbl.image = self._icone_previa
                else:
                    lbl = tk.Label(
                        frame,
                        text="🔎",
                        font=fonte,
                        fg=cg.marcador,
                        bg=cor_fundo,
                        cursor="hand2",
                        padx=4,
                        pady=5,
                    )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))
                widgets["lbl_previa"] = lbl
            else:
                lbl = tk.Label(
                    frame,
                    text=texto,
                    font=fonte,
                    fg=cor_texto,
                    bg=cor_fundo,
                    anchor=anchor,
                    padx=4,
                    pady=5,
                )
                lbl.grid(row=0, column=col, sticky="nsew", padx=(0, 1))

            frame.columnconfigure(col, minsize=largura_min, weight=peso)

        registro = {
            "frame": frame,
            "meta": meta,
            "estilo": estilo,
            "cor_base": cor_fundo,
            "cor_texto": cor_texto,
            "lbl_descricao": widgets.get("lbl_descricao"),
            "valores": dict(valores),
        }
        self._linhas.append(registro)

        if any(self._meta_coincide(meta, sel) for sel in self._selecao_metas):
            self._aplicar_destaque(registro)

        self._vincular_selecao(frame, idx)
        self._vincular_tecla_delete(frame)
        for filho in frame.winfo_children():
            self._vincular_selecao(filho, idx)
            self._vincular_tecla_delete(filho)
            filho.bind("<MouseWheel>", self._on_mousewheel)
        for lbl, texto_dica in dicas:
            self._vincular_dica(lbl, texto_dica)
        lupa = widgets.get("lbl_previa")
        if lupa is not None:
            self._vincular_previa_composicao(lupa, meta)

    def _grupo_pode_renomear(self, meta) -> bool:
        if self.on_salvar_nome_grupo is None and self.on_duplo_clique_descricao_grupo is None:
            return False
        if self.grupo_renomeavel is None:
            return True
        return bool(self.grupo_renomeavel(meta.get("id")))

    def _vincular_dica(self, widget, texto):
        """Dica ao parar o mouse; some ao sair, clicar ou rolar."""
        widget.bind(
            "<Motion>",
            lambda e, w=widget: self._dica.agendar(texto, e.x_root, e.y_root, w),
            add="+",
        )
        widget.bind("<Leave>", self._dica.esconder, add="+")
        widget.bind("<ButtonPress>", self._dica.esconder, add="+")
        widget.bind("<MouseWheel>", self._dica.esconder, add="+")

    def _vincular_selecao(self, widget, indice_linha):
        widget.bind(
            "<ButtonPress-1>",
            lambda event, i=indice_linha: self._ao_pressionar_linha(i, event),
        )
        widget.bind("<B1-Motion>", self._ao_arrastar_linha)
        widget.bind("<ButtonRelease-1>", self._ao_soltar_linha)
        widget.bind(
            "<Button-3>",
            lambda event, i=indice_linha: self._ao_botao_direito(i, event),
        )

    def _vincular_previa_composicao(self, widget, meta):
        tooltip = "Ver itens da composição"
        if meta.get("discriminar_componentes"):
            tooltip += "\nMarcada para discriminar no Excel/Word"

        def ao_pressionar(_event):
            return "break"

        def ao_soltar(_event):
            try:
                widget.event_generate("<Leave>")
            except tk.TclError:
                pass
            if self.on_previa_composicao:
                self.on_previa_composicao(dict(meta))
            return "break"

        widget.bind("<ButtonPress-1>", ao_pressionar)
        widget.bind("<B1-Motion>", lambda _e: "break")
        widget.bind("<ButtonRelease-1>", ao_soltar)
        self._vincular_dica(widget, tooltip)

    def _ao_botao_direito(self, indice_linha, event):
        if indice_linha < 0 or indice_linha >= len(self._linhas):
            return
        meta = dict(self._linhas[indice_linha]["meta"])
        if not any(self._meta_coincide(meta, sel) for sel in self._selecao_metas):
            self._selecao_metas = [meta]
            self._ancora_indice = indice_linha
            self._atualizar_destaques()
        self.focus_set()
        self.canvas.focus_set()
        if self.on_menu_contexto is not None:
            self.on_menu_contexto(meta, event)

    def aplicar_filtro(self, texto: str | None):
        """Filtra linhas por código/descrição/número; etapas acompanham itens encontrados."""
        # Sem acento e sem diferença de maiúsculas: "AGUA" encontra "ÁGUA".
        consulta = texto_busca(texto)
        self._filtro = consulta
        if self._marcador_drop is not None:
            self._remover_marcador_drop()
        for linha in self._linhas:
            try:
                linha["frame"].pack_forget()
            except tk.TclError:
                pass
        indices = self._indices_visiveis_filtro(consulta)
        for indice in indices:
            try:
                self._linhas[indice]["frame"].pack(fill="x", pady=(0, 1))
            except tk.TclError:
                pass
        self._atualizar_scrollregion()

    def _indices_visiveis_filtro(self, consulta: str):
        if not consulta:
            return list(range(len(self._linhas)))
        mostrar: set[int] = set()
        for indice, linha in enumerate(self._linhas):
            meta = linha["meta"]
            vals = linha.get("valores") or {}
            desc = texto_busca(vals.get("descricao", ""))
            codigo = texto_busca(vals.get("codigo", ""))
            num = texto_busca(vals.get("item", ""))
            if meta.get("tipo") == TIPO_GRUPO:
                if consulta in desc or consulta in num:
                    mostrar.add(indice)
                    for j in range(indice + 1, len(self._linhas)):
                        if self._linhas[j]["meta"].get("tipo") == TIPO_GRUPO:
                            break
                        mostrar.add(j)
                continue
            if consulta in desc or consulta in codigo or consulta in num:
                mostrar.add(indice)
                for j in range(indice - 1, -1, -1):
                    if self._linhas[j]["meta"].get("tipo") == TIPO_GRUPO:
                        mostrar.add(j)
                        break
        return sorted(mostrar)

    def _encerrar_edicao_inline(self, *, descartar=False):
        edicao = self._edicao
        if edicao is None:
            return
        self._edicao = None
        entrada = edicao.get("entrada")
        label = edicao.get("label")
        if entrada is not None:
            try:
                entrada.destroy()
            except tk.TclError:
                pass
        if label is not None and not descartar:
            try:
                label.grid(**edicao["grid"])
            except tk.TclError:
                pass

    def _iniciar_edicao_inline(self, label, meta, modo: str, valor_inicial: str):
        if self._reconstruindo:
            return
        self._encerrar_edicao_inline(descartar=False)
        try:
            info = label.grid_info()
        except tk.TclError:
            return
        grid = {k: info[k] for k in ("row", "column", "sticky", "padx", "pady")}
        label.grid_remove()

        parent = label.master
        entrada = tk.Entry(
            parent,
            font=("Arial", 9),
            bg=self._cg.fundo,
            fg=self._cg.texto,
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=self._cg.marcador,
            highlightcolor=self._cg.marcador,
        )
        entrada.insert(0, valor_inicial)
        entrada.selection_range(0, tk.END)
        entrada.grid(**grid)
        entrada.focus_set()

        self._edicao = {
            "entrada": entrada,
            "label": label,
            "meta": dict(meta),
            "modo": modo,
            "grid": grid,
            "confirmando": False,
        }

        entrada.bind("<Return>", lambda _e: self._confirmar_edicao_inline())
        entrada.bind("<KP_Enter>", lambda _e: self._confirmar_edicao_inline())
        entrada.bind("<Escape>", lambda _e: self._cancelar_edicao_inline())
        entrada.bind("<FocusOut>", lambda _e: self._ao_focus_out_edicao())

    def _ao_focus_out_edicao(self):
        edicao = self._edicao
        if edicao is None or edicao.get("confirmando"):
            return
        job = edicao.get("focus_out_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
        edicao["focus_out_job"] = self.after(50, self._confirmar_edicao_inline)

    def _cancelar_edicao_inline(self):
        edicao = self._edicao
        if edicao is None:
            return
        edicao["confirmando"] = True
        job = edicao.get("focus_out_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
        texto_original = edicao["label"].cget("text")
        self._encerrar_edicao_inline(descartar=False)
        try:
            edicao["label"].config(text=texto_original)
        except tk.TclError:
            pass
        return "break"

    def _confirmar_edicao_inline(self):
        edicao = self._edicao
        if edicao is None or edicao.get("confirmando"):
            return "break"
        edicao["confirmando"] = True
        job = edicao.get("focus_out_job")
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
            edicao["focus_out_job"] = None
        texto = edicao["entrada"].get()
        meta = edicao["meta"]
        modo = edicao["modo"]
        ok = False
        try:
            if modo == "nome_grupo" and self.on_salvar_nome_grupo:
                ok = bool(self.on_salvar_nome_grupo(meta.get("id"), texto))
            else:
                ok = True
        except Exception:
            ok = False
        if ok:
            self._edicao = None
            try:
                edicao["entrada"].destroy()
            except tk.TclError:
                pass
        else:
            edicao["confirmando"] = False
            try:
                edicao["entrada"].focus_set()
                edicao["entrada"].selection_range(0, tk.END)
            except tk.TclError:
                self._encerrar_edicao_inline(descartar=False)
        return "break"

    def _iniciar_edicao_nome_grupo(self, meta, label):
        if self.on_salvar_nome_grupo is None:
            self._duplo_clique_descricao_grupo(meta)
            return
        self._iniciar_edicao_inline(label, meta, "nome_grupo", label.cget("text"))

    def _duplo_clique_qtd(self, meta):
        if self.on_duplo_clique_qtd and meta.get("tipo") != TIPO_GRUPO:
            self.on_duplo_clique_qtd(meta.get("id"))

    def _duplo_clique_codigo(self, meta):
        if self.on_duplo_clique_codigo and meta.get("tipo") != TIPO_GRUPO:
            self.on_duplo_clique_codigo(dict(meta))

    def _duplo_clique_descricao_grupo(self, meta):
        if self.on_duplo_clique_descricao_grupo and meta.get("tipo") == TIPO_GRUPO:
            self.on_duplo_clique_descricao_grupo(meta.get("id"))

    def _duplo_clique_item_grupo(self, meta):
        if self.on_duplo_clique_item_grupo and meta.get("tipo") == TIPO_GRUPO:
            self.on_duplo_clique_item_grupo(meta.get("id"))

    def _meta_coincide(self, a, b):
        return a.get("tipo") == b.get("tipo") and a.get("id") == b.get("id")

    def _indice_por_meta(self, meta):
        for indice, linha in enumerate(self._linhas):
            if self._meta_coincide(linha["meta"], meta):
                return indice
        return None

    def _ao_pressionar_linha(self, indice_linha, event):
        self._dica.esconder()
        if self._edicao is not None:
            return
        if indice_linha < 0 or indice_linha >= len(self._linhas):
            return
        meta = dict(self._linhas[indice_linha]["meta"])
        self._drag = {
            "indice_origem": indice_linha,
            "meta": meta,
            "y0": event.y_root,
            "ativo": False,
            "novo_indice": None,
            "ctrl": bool(event.state & 0x4),
            "shift": bool(event.state & 0x1),
        }
        self._ao_clicar_linha(indice_linha, event)

    def _ao_arrastar_linha(self, event):
        drag = self._drag
        if drag is None:
            return
        meta = drag["meta"]
        eh_etapa = meta.get("tipo") == TIPO_GRUPO
        if eh_etapa:
            if self.on_reordenar_etapa is None:
                return
        elif self.on_reordenar_item is None:
            return
        if drag["ctrl"] or drag["shift"]:
            return
        if abs(event.y_root - drag["y0"]) < LIMIAR_ARRASTE_PX and not drag["ativo"]:
            return
        if not drag["ativo"]:
            drag["ativo"] = True
            try:
                self.canvas.configure(cursor="fleur")
            except tk.TclError:
                pass
        self._auto_rolar_durante_arraste(event.y_root)
        if eh_etapa:
            destino = self._resolver_destino_arraste_etapa(meta, event.y_root)
        else:
            destino = self._resolver_destino_arraste(meta, event.y_root)
        drag["novo_indice"] = None if destino is None else destino["novo_indice"]
        self._atualizar_marcador_drop(destino)

    def _ao_soltar_linha(self, event):
        drag = self._drag
        if drag is None:
            return
        ativo = drag.get("ativo")
        meta = drag.get("meta") or {}
        novo_indice = drag.get("novo_indice")
        self._encerrar_arraste()
        if not ativo or novo_indice is None:
            return
        entidade_id = meta.get("id")
        if not entidade_id:
            return
        if meta.get("tipo") == TIPO_GRUPO:
            if self.on_reordenar_etapa is not None:
                self.on_reordenar_etapa(entidade_id, novo_indice)
            return
        if self.on_reordenar_item is not None:
            self.on_reordenar_item(entidade_id, novo_indice)

    def _encerrar_arraste(self, *, limpar_apenas=False):
        self._drag = None
        self._remover_marcador_drop()
        if limpar_apenas:
            return
        try:
            self.canvas.configure(cursor="")
        except tk.TclError:
            pass

    def _auto_rolar_durante_arraste(self, y_root):
        if self._conteudo_cabe_no_canvas():
            return
        topo = self.canvas.winfo_rooty()
        base = topo + self.canvas.winfo_height()
        if y_root < topo + 36:
            self.canvas.yview_scroll(-1, "units")
        elif y_root > base - 36:
            self.canvas.yview_scroll(1, "units")

    def _indice_linha_em_y_root(self, y_root):
        for indice, linha in enumerate(self._linhas):
            frame = linha["frame"]
            try:
                topo = frame.winfo_rooty()
                base = topo + frame.winfo_height()
            except tk.TclError:
                continue
            if topo <= y_root <= base:
                return indice
        return None

    def _itens_da_etapa(self, grupo_id):
        return [
            (indice, linha["meta"])
            for indice, linha in enumerate(self._linhas)
            if linha["meta"].get("tipo") != TIPO_GRUPO
            and linha["meta"].get("grupo_id") == grupo_id
        ]

    def _etapas_na_grade(self):
        return [
            (indice, linha["meta"])
            for indice, linha in enumerate(self._linhas)
            if linha["meta"].get("tipo") == TIPO_GRUPO
        ]

    def _bloco_vertical_etapa(self, grupo_id):
        """Retorna (indice_header, frame_header, y_topo, y_base) do bloco da etapa."""
        header_idx = None
        frame_header = None
        for indice, linha in enumerate(self._linhas):
            meta = linha["meta"]
            if meta.get("tipo") == TIPO_GRUPO and meta.get("id") == grupo_id:
                header_idx = indice
                frame_header = linha["frame"]
                break
        if header_idx is None or frame_header is None:
            return None
        try:
            y_topo = frame_header.winfo_rooty()
            y_base = y_topo + frame_header.winfo_height()
        except tk.TclError:
            return None
        for indice in range(header_idx + 1, len(self._linhas)):
            meta = self._linhas[indice]["meta"]
            if meta.get("tipo") == TIPO_GRUPO:
                break
            if meta.get("grupo_id") != grupo_id:
                break
            frame = self._linhas[indice]["frame"]
            try:
                y_base = frame.winfo_rooty() + frame.winfo_height()
            except tk.TclError:
                pass
        return header_idx, frame_header, y_topo, y_base

    def _resolver_destino_arraste_etapa(self, meta_origem, y_root):
        etapas = self._etapas_na_grade()
        if len(etapas) < 2:
            return None
        ids = [m["id"] for _, m in etapas]
        origem_id = meta_origem.get("id")
        if origem_id not in ids:
            return None
        ids_sem = [etapa_id for etapa_id in ids if etapa_id != origem_id]

        alvo_id = None
        for etapa_id in ids:
            if etapa_id == origem_id:
                continue
            bloco = self._bloco_vertical_etapa(etapa_id)
            if bloco is None:
                continue
            _idx, _frame, y_topo, y_base = bloco
            if y_topo <= y_root <= y_base:
                alvo_id = etapa_id
                meio = (y_topo + y_base) / 2
                antes = y_root < meio
                break
        else:
            # Acima da primeira / abaixo da última etapa (exceto a própria origem).
            primeiro_id = ids[0] if ids[0] != origem_id else (ids[1] if len(ids) > 1 else None)
            ultimo_id = ids[-1] if ids[-1] != origem_id else (ids[-2] if len(ids) > 1 else None)
            if primeiro_id:
                bloco = self._bloco_vertical_etapa(primeiro_id)
                if bloco and y_root < bloco[2]:
                    alvo_id = primeiro_id
                    antes = True
            if alvo_id is None and ultimo_id:
                bloco = self._bloco_vertical_etapa(ultimo_id)
                if bloco and y_root > bloco[3]:
                    alvo_id = ultimo_id
                    antes = False
            if alvo_id is None:
                return None

        try:
            pos = ids_sem.index(alvo_id)
        except ValueError:
            return None
        insert_at = pos if antes else pos + 1
        insert_at = max(0, min(insert_at, len(ids_sem)))
        ids_sem.insert(insert_at, origem_id)
        novo_indice = ids_sem.index(origem_id)
        if novo_indice == ids.index(origem_id):
            return None
        bloco_alvo = self._bloco_vertical_etapa(alvo_id)
        if bloco_alvo is None:
            return None
        return {
            "novo_indice": novo_indice,
            "ancora": bloco_alvo[1],
            "antes": antes,
        }

    def _resolver_destino_arraste(self, meta_origem, y_root):
        grupo_id = meta_origem.get("grupo_id")
        if not grupo_id:
            return None
        itens = self._itens_da_etapa(grupo_id)
        if len(itens) < 2:
            return None

        ids = [m["id"] for _, m in itens]
        origem_id = meta_origem.get("id")
        if origem_id not in ids:
            return None
        ids_sem = [item_id for item_id in ids if item_id != origem_id]

        indice_linha = self._indice_linha_em_y_root(y_root)
        insert_at = None
        ancora_pack = None
        antes = True

        if indice_linha is not None:
            meta_alvo = self._linhas[indice_linha]["meta"]
            if meta_alvo.get("tipo") == TIPO_GRUPO:
                if meta_alvo.get("id") == grupo_id:
                    insert_at = 0
                    ancora_pack = self._linhas[indice_linha]["frame"]
                    antes = False
                else:
                    return None
            elif meta_alvo.get("grupo_id") != grupo_id:
                return None
            elif meta_alvo.get("id") == origem_id:
                return None
            else:
                frame = self._linhas[indice_linha]["frame"]
                meio = frame.winfo_rooty() + max(frame.winfo_height(), 1) / 2
                antes = y_root < meio
                try:
                    pos = ids_sem.index(meta_alvo["id"])
                except ValueError:
                    return None
                insert_at = pos if antes else pos + 1
                ancora_pack = frame
        else:
            # Fora de qualquer linha: se estiver na faixa vertical da etapa, usa início/fim.
            primeiro_idx, _ = itens[0]
            ultimo_idx, _ = itens[-1]
            try:
                topo_etapa = self._linhas[primeiro_idx]["frame"].winfo_rooty()
                base_etapa = (
                    self._linhas[ultimo_idx]["frame"].winfo_rooty()
                    + self._linhas[ultimo_idx]["frame"].winfo_height()
                )
            except tk.TclError:
                return None
            if y_root < topo_etapa:
                insert_at = 0
                ancora_pack = self._linhas[primeiro_idx]["frame"]
                antes = True
            elif y_root > base_etapa:
                insert_at = len(ids_sem)
                ancora_pack = self._linhas[ultimo_idx]["frame"]
                antes = False
            else:
                return None

        if insert_at is None:
            return None
        insert_at = max(0, min(insert_at, len(ids_sem)))
        ids_sem.insert(insert_at, origem_id)
        novo_indice = ids_sem.index(origem_id)
        indice_atual = ids.index(origem_id)
        if novo_indice == indice_atual:
            return None
        return {
            "novo_indice": novo_indice,
            "ancora": ancora_pack,
            "antes": antes,
        }

    def _atualizar_marcador_drop(self, destino):
        self._remover_marcador_drop()
        if not destino or destino.get("ancora") is None:
            return
        marcador = tk.Frame(self.frame_linhas, bg=self._cg.marcador, height=3)
        try:
            if destino.get("antes"):
                marcador.pack(fill="x", before=destino["ancora"])
            else:
                marcador.pack(fill="x", after=destino["ancora"])
        except tk.TclError:
            try:
                marcador.destroy()
            except tk.TclError:
                pass
            return
        self._marcador_drop = marcador

    def _remover_marcador_drop(self):
        if self._marcador_drop is None:
            return
        try:
            self._marcador_drop.destroy()
        except tk.TclError:
            pass
        self._marcador_drop = None

    def _ao_clicar_linha(self, indice_linha, event):
        if indice_linha < 0 or indice_linha >= len(self._linhas):
            return
        meta = dict(self._linhas[indice_linha]["meta"])
        ctrl = bool(event.state & 0x4)
        shift = bool(event.state & 0x1)

        if shift and self._ancora_indice is not None:
            inicio = min(self._ancora_indice, indice_linha)
            fim = max(self._ancora_indice, indice_linha)
            self._selecao_metas = [
                dict(self._linhas[i]["meta"]) for i in range(inicio, fim + 1)
            ]
        elif ctrl:
            if any(self._meta_coincide(meta, sel) for sel in self._selecao_metas):
                self._selecao_metas = [
                    sel
                    for sel in self._selecao_metas
                    if not self._meta_coincide(meta, sel)
                ]
            else:
                self._selecao_metas.append(meta)
            self._ancora_indice = indice_linha
        else:
            self._selecao_metas = [meta]
            self._ancora_indice = indice_linha

        self.focus_set()
        self.canvas.focus_set()
        self._atualizar_destaques()

    def _atualizar_destaques(self):
        for linha in self._linhas:
            if any(self._meta_coincide(linha["meta"], sel) for sel in self._selecao_metas):
                self._aplicar_destaque(linha)
            else:
                self._remover_destaque(linha)

    def selecionar_meta(self, meta, rolar=False):
        self._selecao_metas = [dict(meta)]
        self._ancora_indice = self._indice_por_meta(meta)
        self._atualizar_destaques()
        if rolar:
            indice = self._ancora_indice
            if indice is not None:
                self._rolar_para_linha(self._linhas[indice]["frame"])

    def selecionar_metas(self, metas):
        self._selecao_metas = [dict(meta) for meta in metas]
        if self._selecao_metas:
            self._ancora_indice = self._indice_por_meta(self._selecao_metas[0])
        else:
            self._ancora_indice = None
        self._atualizar_destaques()

    def selecionar_por_id(self, tipo, item_id, rolar=True):
        for linha in self._linhas:
            if linha["meta"].get("tipo") == tipo and linha["meta"].get("id") == item_id:
                self.selecionar_meta(linha["meta"], rolar=rolar)
                return

    def selecionar_item(self, item_id, rolar=True):
        for linha in self._linhas:
            meta = linha["meta"]
            if meta.get("id") == item_id and meta.get("tipo") != TIPO_GRUPO:
                self.selecionar_meta(meta, rolar=rolar)
                return

    def _rolar_para_linha(self, frame):
        self.update_idletasks()
        y = frame.winfo_y()
        altura_visivel = self.canvas.winfo_height()
        altura_total = self.frame_linhas.winfo_height()
        if altura_total <= altura_visivel:
            return
        fracao = max(0.0, min(1.0, (y - altura_visivel * 0.2) / (altura_total - altura_visivel)))
        self.canvas.yview_moveto(fracao)

    def _aplicar_destaque(self, linha):
        if linha["estilo"] == "grupo":
            cor = self._cg.grupo_selecao
            fg = self._cg.texto_grupo_selecao
        else:
            cor = self._cg.item_selecao
            fg = linha["cor_texto"]
        try:
            linha["frame"].configure(bg=cor)
        except tk.TclError:
            pass
        for widget in linha["frame"].winfo_children():
            try:
                widget.configure(bg=cor, fg=fg)
            except tk.TclError:
                pass

    def _remover_destaque(self, linha):
        cor = linha["cor_base"]
        fg = linha["cor_texto"]
        try:
            linha["frame"].configure(bg=cor)
        except tk.TclError:
            pass
        for widget in linha["frame"].winfo_children():
            try:
                widget.configure(bg=cor, fg=fg)
            except tk.TclError:
                pass

    def obter_meta_selecionada(self):
        if not self._selecao_metas:
            return None
        return dict(self._selecao_metas[0])

    def obter_metas_selecionadas(self):
        return [dict(meta) for meta in self._selecao_metas]

    def obter_grupo_id_selecionado(self):
        meta = self.obter_meta_selecionada()
        if not meta:
            return None
        if meta.get("tipo") == TIPO_GRUPO:
            return meta.get("id")
        return meta.get("grupo_id")
