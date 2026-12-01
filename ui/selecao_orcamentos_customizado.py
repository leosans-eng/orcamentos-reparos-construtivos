"""Tela de seleção de orçamentos customizados antes da edição."""

import tkinter as tk
from tkinter import messagebox, ttk

from core.composicoes_proprias_storage import listar as listar_composicoes_catalogo
from core.orcamento_storage import (
    adicionar_orcamento_importado,
    criar_orcamento,
    duplicar_orcamento,
    excluir_orcamento,
    listar_orcamentos_resumo,
    obter_cache_lista,
    obter_orcamento_dict,
    renomear_orcamento,
)
from core.texto_busca import texto_busca
from core.ui_prefs import (
    ORDENACAO_ATUALIZADO,
    ORDENACAO_CRIADO,
    ORDENACOES_LISTA_ORCAMENTOS,
    definir_pref,
    obter_pref,
)
from ui.dialogo_importar_i9 import DialogoImportarI9
from ui.icones import (
    criar_botao_ttk_com_icone,
    criar_icone_svg,
    criar_label_icone,
    definir_estado_botao_icone,
)
from ui.recarga_catalogo import RecarregadorLista
from ui.temas import cores_tema, estilos_botao
from ui.widgets import (
    confirmar_exclusao_com_espera,
    ControleAtualizacaoPagina,
    criar_barra_modulo,
    formatar_data_iso_brasil,
    perguntar_texto,
)


class SelecaoOrcamentosCustomizadoFrame(tk.Frame):
    def __init__(self, parent, ctx, *, on_abrir, on_voltar):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cores = cores
        self._estilos = estilos_botao(self)
        self.ctx = ctx
        self.on_abrir = on_abrir
        self.on_voltar = on_voltar
        self._icones_botoes = []
        self._resumos_cache: list[dict] = []
        self._recarregador = RecarregadorLista(
            self,
            obter_cache=obter_cache_lista,
            carregar_rede=lambda: listar_orcamentos_resumo(forcar_rede=True),
            ao_aplicar=self._aplicar_lista_resumos,
            ao_erro=self._ao_erro_recarga_lista,
            ao_inicio=self._ao_inicio_carregamento,
            ao_fim=self._ao_fim_carregamento,
        )
        self._montar()

    def _montar_botao_recarregar_cabecalho(self, parent):
        self._controle_atualizacao = ControleAtualizacaoPagina(
            parent,
            command=self.recarregar_lista,
            refs=self._icones_botoes,
        )

    def _ao_erro_recarga_lista(self, mensagem: str, avisar_erro: bool):
        if avisar_erro:
            messagebox.showwarning(
                "Recarregar",
                mensagem,
                parent=self.winfo_toplevel(),
            )

    def _ao_inicio_carregamento(self):
        if getattr(self, "_controle_atualizacao", None) is not None:
            self._controle_atualizacao.definir_ativo(True)
        if not self._resumos_cache and not self.tree.get_children():
            self._definir_status_lista("Carregando orçamentos…")

    def _ao_fim_carregamento(self):
        if getattr(self, "_controle_atualizacao", None) is not None:
            self._controle_atualizacao.definir_ativo(False)
        if self._resumos_cache or self.tree.get_children():
            self._definir_status_lista("")
        else:
            self._definir_status_lista("Nenhum orçamento encontrado.")

    def _definir_status_lista(self, texto: str):
        if getattr(self, "_lbl_status_lista", None) is None:
            return
        self._lbl_status_lista.config(text=texto)

    def recarregar_lista(self, *, forcar_rede: bool = True):
        self._recarregador.solicitar(forcar_rede=forcar_rede, avisar_erro=True)

    def _texto_referencia(self):
        ref = self.ctx.sinapi_referencia_rotulo
        if ref == "BASE AUSENTE":
            return "Base não carregada"
        return f"Referência SINAPI: {ref}"

    def _montar(self):
        criar_barra_modulo(
            self,
            "Orçamento Customizado",
            self.on_voltar,
            texto_referencia=self._texto_referencia(),
            montar_acoes_apos_titulo=self._montar_botao_recarregar_cabecalho,
        )

        cores = self._cores
        estilos = self._estilos
        fundo = cores.fundo
        conteudo = tk.Frame(self, bg=fundo)
        conteudo.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        tk.Label(
            conteudo,
            text="Selecione um orçamento para editar ou crie um novo.",
            bg=fundo,
            fg=cores.texto,
            font=("Arial", 10),
        ).pack(anchor="w", padx=4, pady=(0, 8))

        painel_lista = tk.LabelFrame(
            conteudo,
            text="Orçamentos salvos",
            bg=fundo,
            fg=cores.texto_suave,
            padx=8,
            pady=8,
        )
        painel_lista.pack(fill="both", expand=True, padx=4)

        linha_botoes = tk.Frame(painel_lista, bg=fundo)
        linha_botoes.pack(fill="x", pady=(0, 8))

        criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Novo orçamento",
            nome_icone="add-circle-outline",
            command=self._novo_orcamento,
            estilo=estilos.compacto_adicionar,
            cor_icone=estilos.icone_adicionar,
            refs=self._icones_botoes,
        ).pack(side="left", padx=(0, 4))

        self.btn_abrir = criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Abrir orçamento",
            nome_icone="folder-open-outline",
            command=self._abrir_selecionado,
            estilo=estilos.compacto,
            cor_icone=estilos.icone,
            refs=self._icones_botoes,
        )
        definir_estado_botao_icone(self.btn_abrir, "disabled")
        self.btn_abrir.pack(side="left", padx=(0, 4))

        self.btn_copiar = criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Copiar orçamento",
            nome_icone="copy-outline",
            command=self._copiar_selecionado,
            estilo=estilos.compacto,
            cor_icone=estilos.icone,
            refs=self._icones_botoes,
        )
        definir_estado_botao_icone(self.btn_copiar, "disabled")
        self.btn_copiar.pack(side="left", padx=(0, 4))

        criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Editar nome",
            nome_icone="pencil",
            command=self._renomear_selecionado,
            estilo=estilos.compacto_editar,
            cor_icone=estilos.icone_editar,
            refs=self._icones_botoes,
        ).pack(side="left", padx=(0, 4))

        criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Excluir",
            nome_icone="trash-outline",
            command=self._excluir_selecionado,
            estilo=estilos.compacto_excluir,
            cor_icone=estilos.icone_excluir,
            refs=self._icones_botoes,
        ).pack(side="left", padx=(0, 4))

        criar_botao_ttk_com_icone(
            linha_botoes,
            texto="Importar i9",
            nome_icone="attach-outline",
            command=self._importar_i9,
            estilo=estilos.compacto,
            cor_icone=estilos.icone,
            refs=self._icones_botoes,
        ).pack(side="left")

        self.var_busca = tk.StringVar()
        self.var_busca.trace_add("write", lambda *_a: self._atualizar_lista())
        self._ordenacao = obter_pref("ordenacao_lista_orcamentos", ORDENACAO_CRIADO)
        if self._ordenacao not in ORDENACOES_LISTA_ORCAMENTOS:
            self._ordenacao = ORDENACAO_CRIADO

        linha_busca = tk.Frame(painel_lista, bg=fundo)
        linha_busca.pack(fill="x", pady=(0, 6))
        criar_label_icone(
            linha_busca,
            "funnel-outline",
            texto="Filtrar:",
            bg=fundo,
            fg=cores.texto_suave,
            cor=cores.titulo,
            refs=self._icones_botoes,
        ).pack(side="left", padx=(0, 4))
        ttk.Entry(linha_busca, textvariable=self.var_busca, width=36).pack(
            side="left", padx=(0, 0), fill="x", expand=True
        )

        self._lbl_status_lista = tk.Label(
            painel_lista,
            text="",
            bg=fundo,
            fg=cores.texto_suave,
            font=("Arial", 9),
            anchor="w",
        )
        self._lbl_status_lista.pack(fill="x", pady=(0, 4))

        container_tree = tk.Frame(painel_lista, bg=fundo)
        container_tree.pack(fill="both", expand=True)

        colunas = ("nome", "criado_em", "atualizado_em", "etapas", "itens")
        self.tree = ttk.Treeview(
            container_tree, columns=colunas, show="headings", height=16
        )
        self.tree.heading("nome", text="Nome")
        self.tree.heading(
            "criado_em",
            text="Criado em",
            command=lambda: self._ordenar_por(ORDENACAO_CRIADO),
        )
        self.tree.heading(
            "atualizado_em",
            text="Atualizado em",
            command=lambda: self._ordenar_por(ORDENACAO_ATUALIZADO),
        )
        self.tree.heading("etapas", text="Etapas")
        self.tree.heading("itens", text="Itens")
        self.tree.column("nome", width=280, stretch=True)
        self.tree.column("criado_em", width=130, anchor="center", stretch=False)
        self.tree.column("atualizado_em", width=130, anchor="center", stretch=False)
        self.tree.column("etapas", width=60, anchor="center", stretch=False)
        self.tree.column("itens", width=60, anchor="center", stretch=False)
        scroll = ttk.Scrollbar(container_tree, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self._ao_duplo_clique)
        self.tree.bind("<Return>", self._ao_duplo_clique)
        self.tree.bind("<<TreeviewSelect>>", self._ao_selecionar)
        self.tree.bind("<Button-3>", self._ao_botao_direito)
        # Atalhos como no Windows Explorer. O Delete passa pela mesma pergunta
        # do botão Excluir (que só libera a confirmação depois de 5 segundos).
        self.tree.bind("<F2>", lambda _e: self._atalho(self._renomear_selecionado))
        self.tree.bind("<Delete>", lambda _e: self._atalho(self._excluir_selecionado))
        self._atualizar_rotulos_ordenacao()

        self._lista_fingerprint = None

    def recarregar(self, *, forcar_rede: bool = False):
        self._recarregador.solicitar(forcar_rede=forcar_rede, avisar_erro=False)

    def _aplicar_lista_resumos(self, resumos):
        self._resumos_cache = list(resumos)
        fingerprint = self._fingerprint_resumos(resumos)
        if fingerprint == self._lista_fingerprint:
            return
        self._lista_fingerprint = fingerprint
        self._preencher_lista(resumos)

    @staticmethod
    def _fingerprint_resumos(resumos):
        return tuple(
            (
                resumo.get("id"),
                resumo.get("nome"),
                resumo.get("versao"),
                resumo.get("atualizado_em"),
                resumo.get("grupos"),
                resumo.get("itens"),
            )
            for resumo in resumos
        )

    def _orcamento_selecionado_id(self):
        selecao = self.tree.selection()
        if not selecao:
            return None
        return selecao[0]

    def _ao_selecionar(self, _event=None):
        tem_selecao = bool(self.tree.selection())
        estado = "normal" if tem_selecao else "disabled"
        definir_estado_botao_icone(self.btn_abrir, estado)
        definir_estado_botao_icone(self.btn_copiar, estado)

    def _ao_duplo_clique(self, _event=None):
        if self._orcamento_selecionado_id():
            self._abrir_selecionado()

    def _atalho(self, acao):
        """F2/Delete só agem com um orçamento selecionado (sem aviso se não houver)."""
        if self._orcamento_selecionado_id():
            acao()
        return "break"

    def _ao_botao_direito(self, event):
        """Menu com as ações do orçamento clicado (copiar, editar nome, excluir)."""
        linha = self.tree.identify_row(event.y)
        if not linha:
            return None
        self.tree.selection_set(linha)
        self.tree.focus(linha)
        self.tree.focus_set()

        cores = self._cores
        estilos = self._estilos
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=cores.fundo_cartao,
            fg=cores.texto,
            activebackground=cores.fundo_destaque,
            activeforeground=cores.titulo,
            relief="solid",
            bd=1,
            font=("Segoe UI", 9),
        )
        # As imagens precisam de uma referência viva enquanto o menu existe.
        menu._icones = []

        def item(texto, nome_icone, cor_icone, comando, *, cor_texto=None, atalho="", negrito=False):
            icone = criar_icone_svg(menu, nome_icone, altura=16, cor=cor_icone)
            menu._icones.append(icone)
            opcoes = {}
            if cor_texto:
                opcoes = {"foreground": cor_texto, "activeforeground": cor_texto}
            if negrito:
                opcoes["font"] = ("Segoe UI", 9, "bold")
            menu.add_command(
                label=f"  {texto}",
                image=icone,
                compound="left",
                command=comando,
                accelerator=atalho,
                **opcoes,
            )

        # "Abrir" em negrito: é o que o duplo clique faz (padrão do Windows).
        item(
            "Abrir",
            "folder-open-outline",
            estilos.icone,
            self._abrir_selecionado,
            atalho="Enter",
            negrito=True,
        )
        item("Copiar orçamento", "copy-outline", estilos.icone, self._copiar_selecionado)
        item(
            "Editar nome",
            "pencil",
            estilos.icone_editar,
            self._renomear_selecionado,
            atalho="F2",
        )
        menu.add_separator()
        item(
            "Excluir",
            "trash-outline",
            estilos.icone_excluir,
            self._excluir_selecionado,
            cor_texto=cores.perigo,
            atalho="Delete",
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _abrir_selecionado(self):
        orcamento_id = self._orcamento_selecionado_id()
        if not orcamento_id:
            messagebox.showinfo(
                "Orçamento",
                "Selecione um orçamento na lista.",
                parent=self.winfo_toplevel(),
            )
            return
        self.on_abrir(orcamento_id)

    def _atualizar_lista(self):
        resumos = self._resumos_cache
        if not resumos:
            cache = obter_cache_lista()
            if cache is not None:
                resumos = cache
                self._resumos_cache = list(cache)
            elif self._recarregador.em_andamento:
                self._definir_status_lista("Carregando orçamentos…")
                return
        self._preencher_lista(resumos)

    def _ordenar_por(self, campo: str):
        if campo not in ORDENACOES_LISTA_ORCAMENTOS:
            return
        self._ordenacao = campo
        definir_pref("ordenacao_lista_orcamentos", campo)
        self._atualizar_rotulos_ordenacao()
        self._atualizar_lista()

    def _atualizar_rotulos_ordenacao(self):
        criado = "Criado em"
        atualizado = "Atualizado em"
        if self._ordenacao == ORDENACAO_CRIADO:
            criado = "Criado em ▼"
        elif self._ordenacao == ORDENACAO_ATUALIZADO:
            atualizado = "Atualizado em ▼"
        self.tree.heading("criado_em", text=criado)
        self.tree.heading("atualizado_em", text=atualizado)

    @staticmethod
    def _chave_ordenacao(resumo: dict, campo: str):
        valor = str(resumo.get(campo) or "")
        return valor

    def _resumos_ordenados(self, resumos):
        campo = getattr(self, "_ordenacao", ORDENACAO_CRIADO)
        if campo == ORDENACAO_CRIADO:
            # Mantém a ordem da API/cache (padrão atual da lista).
            return list(resumos)
        return sorted(
            resumos,
            key=lambda r: (
                self._chave_ordenacao(r, ORDENACAO_ATUALIZADO),
                str(r.get("nome") or "").casefold(),
            ),
            reverse=True,
        )

    def _preencher_lista(self, resumos):
        selecionado = self._orcamento_selecionado_id()
        filtro = texto_busca(self.var_busca.get())
        for item in self.tree.get_children():
            self.tree.delete(item)

        for resumo in self._resumos_ordenados(resumos):
            nome = resumo.get("nome", "")
            if filtro and filtro not in texto_busca(nome):
                continue
            self.tree.insert(
                "",
                "end",
                iid=resumo["id"],
                values=(
                    nome,
                    formatar_data_iso_brasil(resumo.get("criado_em", "")),
                    formatar_data_iso_brasil(resumo.get("atualizado_em", "")),
                    resumo.get("grupos", 0),
                    resumo.get("itens", 0),
                ),
            )
        if selecionado and self.tree.exists(selecionado):
            self.tree.selection_set(selecionado)
            self.tree.focus(selecionado)
        self._ao_selecionar()

    def _novo_orcamento(self):
        nome = perguntar_texto(
            self.winfo_toplevel(),
            "Novo orçamento",
            "Nome do novo orçamento:",
        )
        if not nome or not nome.strip():
            return
        novo_id = criar_orcamento(nome)
        self.on_abrir(novo_id)

    def _renomear_selecionado(self):
        orcamento_id = self._orcamento_selecionado_id()
        if not orcamento_id:
            messagebox.showinfo(
                "Orçamento",
                "Selecione um orçamento na lista.",
                parent=self.winfo_toplevel(),
            )
            return
        registro = obter_orcamento_dict(orcamento_id)
        nome_atual = registro.get("nome", "") if registro else ""
        nome = perguntar_texto(
            self.winfo_toplevel(),
            "Editar nome",
            "Novo nome do orçamento:",
            valor_inicial=nome_atual,
        )
        if not nome or not nome.strip():
            return
        try:
            renomear_orcamento(orcamento_id, nome)
            self.recarregar_lista(forcar_rede=True)
            if self.tree.exists(orcamento_id):
                self.tree.selection_set(orcamento_id)
                self.tree.focus(orcamento_id)
        except ValueError as exc:
            mensagem = str(exc)
            messagebox.showwarning("Orçamento", mensagem, parent=self.winfo_toplevel())
            if "Recarregue" in mensagem:
                self.recarregar_lista(forcar_rede=True)

    def _copiar_selecionado(self):
        orcamento_id = self._orcamento_selecionado_id()
        if not orcamento_id:
            messagebox.showinfo(
                "Orçamento",
                "Selecione um orçamento na lista.",
                parent=self.winfo_toplevel(),
            )
            return
        registro = obter_orcamento_dict(orcamento_id)
        nome_atual = registro.get("nome", "Sem nome") if registro else "Sem nome"
        nome = perguntar_texto(
            self.winfo_toplevel(),
            "Copiar orçamento",
            "Nome da cópia:",
            valor_inicial=f"{nome_atual} - CÓPIA",
        )
        if not nome or not nome.strip():
            return
        try:
            novo_id = duplicar_orcamento(orcamento_id, nome)
            self.recarregar_lista(forcar_rede=True)
            if self.tree.exists(novo_id):
                self.tree.selection_set(novo_id)
                self.tree.focus(novo_id)
        except ValueError as exc:
            messagebox.showwarning("Orçamento", str(exc), parent=self.winfo_toplevel())

    def _excluir_selecionado(self):
        orcamento_id = self._orcamento_selecionado_id()
        if not orcamento_id:
            messagebox.showinfo(
                "Orçamento",
                "Selecione um orçamento na lista.",
                parent=self.winfo_toplevel(),
            )
            return
        registro = obter_orcamento_dict(orcamento_id)
        nome = registro.get("nome", "Sem nome") if registro else "Sem nome"
        if not confirmar_exclusao_com_espera(
            self.winfo_toplevel(),
            "Excluir orçamento",
            f'Excluir o orçamento "{nome}"?\nEsta ação não pode ser desfeita.',
            "Excluir orçamento",
        ):
            return
        try:
            excluir_orcamento(orcamento_id)
            self._resumos_cache = [
                resumo
                for resumo in self._resumos_cache
                if str(resumo.get("id")) != str(orcamento_id)
            ]
            self._lista_fingerprint = self._fingerprint_resumos(self._resumos_cache)
            self._preencher_lista(self._resumos_cache)
            self.recarregar_lista(forcar_rede=True)
        except ValueError as exc:
            messagebox.showwarning("Orçamento", str(exc), parent=self.winfo_toplevel())

    def _importar_i9(self):
        # Import só aqui: o leitor de planilhas i9 carrega o openpyxl, que é
        # pesado e não precisa entrar na abertura do programa.
        from core.importacao_i9 import importar_planilha_i9

        def ao_importar(caminho):
            try:
                resultado = importar_planilha_i9(
                    caminho,
                    listar_composicoes_catalogo(),
                    self.ctx.sinapi,
                )
            except (OSError, ValueError) as exc:
                messagebox.showerror(
                    "Importar i9",
                    str(exc),
                    parent=self.winfo_toplevel(),
                )
                raise

            novo_id = adicionar_orcamento_importado(resultado.orcamento)

            resumo = (
                f'Orçamento "{resultado.orcamento.nome}" importado com sucesso.\n'
                f"{resultado.grupos_importados} etapa(s) e "
                f"{resultado.itens_importados} item(ns) adicionados."
            )
            if resultado.avisos:
                avisos = "\n".join(f"• {aviso}" for aviso in resultado.avisos[:8])
                if len(resultado.avisos) > 8:
                    avisos += f"\n• ... e mais {len(resultado.avisos) - 8} aviso(s)."
                messagebox.showwarning(
                    "Importar i9",
                    f"{resumo}\n\nAvisos:\n{avisos}",
                    parent=self.winfo_toplevel(),
                )
            else:
                messagebox.showinfo(
                    "Importar i9",
                    resumo,
                    parent=self.winfo_toplevel(),
                )
            self.on_abrir(novo_id)

        DialogoImportarI9(self.winfo_toplevel(), on_importar=ao_importar)
