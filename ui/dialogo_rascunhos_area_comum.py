"""Janela "Abrir rascunho": lista os rascunhos de Área Comum do servidor."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

from core.area_comum_storage import (
    RascunhoAreaComumError,
    excluir_servidor,
    listar_servidor,
    pasta_rascunhos,
)
from core.texto_busca import texto_busca
from ui.datas import rotulo_data_servidor
from ui.icones import (
    IndicadorAmpulheta,
    criar_botao_ttk_com_icone,
    definir_estado_botao_icone,
)
from ui.temas import aplicar_chrome_dialogo
from ui.widgets import (
    aplicar_icone_janela,
    centralizar_janela,
    confirmar_exclusao_com_espera,
    criar_botao_cancelar,
    focar_entrada_apos_exibir,
    preparar_toplevel,
)


class DialogoRascunhosServidor(tk.Toplevel):
    """Escolhe um rascunho do servidor ou importa um arquivo JSON antigo.

    ao_abrir(id)        — chamado com o id escolhido, depois de fechar a janela.
    ao_importar(caminho) — chamado com o arquivo JSON escolhido.
    ao_excluir(id)      — avisa a tela que um rascunho foi excluído.
    """

    def __init__(self, parent, *, ao_abrir, ao_importar, ao_excluir=None, id_aberto=None):
        super().__init__(parent)
        preparar_toplevel(self)
        cores, estilos = aplicar_chrome_dialogo(self)
        fundo = cores.fundo
        self._ao_abrir = ao_abrir
        self._ao_importar = ao_importar
        self._ao_excluir = ao_excluir
        self._id_aberto = str(id_aberto) if id_aberto else None
        self._refs_icones: list = []
        self._rascunhos: list[dict] = []
        self._fila: queue.Queue = queue.Queue()
        self._after_lista = None
        self._carregando = False

        self.title("Abrir rascunho")
        aplicar_icone_janela(self)
        self.configure(bg=fundo)
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
        self.minsize(720, 420)

        painel = tk.Frame(self, bg=fundo, padx=20, pady=16)
        painel.pack(fill="both", expand=True)

        tk.Label(
            painel,
            text="Rascunhos de Área Comum",
            font=("Arial", 12, "bold"),
            fg=cores.texto,
            bg=fundo,
        ).pack(anchor="w", pady=(0, 12))

        linha = tk.Frame(painel, bg=fundo)
        linha.pack(fill="x", pady=(0, 8))
        tk.Label(linha, text="Buscar:", font=("Arial", 9), fg=cores.texto_suave, bg=fundo).pack(
            side="left", padx=(0, 6)
        )
        self.var_busca = tk.StringVar(master=self)
        self._entrada_busca = ttk.Entry(linha, textvariable=self.var_busca, width=32)
        self._entrada_busca.pack(side="left")
        self.var_busca.trace_add("write", lambda *_a: self._preencher())
        self._entrada_busca.bind("<Down>", self._descer_para_lista)
        self._entrada_busca.bind("<Return>", lambda _e: self._abrir())

        criar_botao_ttk_com_icone(
            linha,
            texto="Importar arquivo…",
            nome_icone="attach-outline",
            command=self._importar,
            estilo=estilos.compacto,
            cor_icone=cores.titulo,
            refs=self._refs_icones,
        ).pack(side="right")

        container = tk.Frame(painel, bg=fundo)
        container.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(
            container,
            columns=("nome", "por", "quando"),
            show="headings",
            height=12,
            selectmode="browse",
        )
        self.tree.heading("nome", text="Rascunho", anchor="w")
        self.tree.heading("por", text="Alterado por", anchor="w")
        self.tree.heading("quando", text="Alterado em")
        self.tree.column("nome", width=330, stretch=True)
        self.tree.column("por", width=170, stretch=False)
        self.tree.column("quando", width=140, anchor="center", stretch=False)
        scroll = ttk.Scrollbar(container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._atualizar_botoes())
        self.tree.bind("<Double-1>", lambda _e: self._abrir())
        self.tree.bind("<Return>", lambda _e: self._abrir())
        self.tree.bind("<Delete>", lambda _e: self._excluir())

        rodape = tk.Frame(painel, bg=fundo)
        rodape.pack(fill="x", pady=(12, 0))

        slot_amp = tk.Frame(rodape, bg=fundo, width=24, height=24)
        slot_amp.pack(side="left")
        slot_amp.pack_propagate(False)
        self._ampulheta = IndicadorAmpulheta(
            slot_amp, altura=18, cor=cores.titulo, bg=fundo, refs=self._refs_icones
        )
        # Avisos (carregando, lista vazia, erro) ficam no rodapé, ao lado da ampulheta.
        self._lbl_vazio = tk.Label(
            rodape, text="", font=("Arial", 9), fg=cores.texto_suave, bg=fundo,
            wraplength=330, justify="left",
        )
        self._lbl_vazio.pack(side="left", padx=(4, 0))

        criar_botao_cancelar(rodape, self.destroy).pack(side="right")
        self.btn_abrir = criar_botao_ttk_com_icone(
            rodape,
            texto="Abrir",
            nome_icone="folder-open-outline",
            command=self._abrir,
            estilo=estilos.salvar,
            cor_icone=estilos.icone_salvar,
            refs=self._refs_icones,
        )
        self.btn_abrir.pack(side="right", padx=(0, 8))
        self.btn_excluir = criar_botao_ttk_com_icone(
            rodape,
            texto="Excluir",
            nome_icone="trash-outline",
            command=self._excluir,
            estilo=estilos.compacto_excluir,
            cor_icone=estilos.icone_excluir,
            refs=self._refs_icones,
        )
        self.btn_excluir.pack(side="right", padx=(0, 8))
        self._atualizar_botoes()

        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.update_idletasks()
        centralizar_janela(self, parent)
        focar_entrada_apos_exibir(self._entrada_busca)
        self._recarregar()

    # --- lista ---------------------------------------------------------------

    def _recarregar(self):
        if self._carregando:
            return
        self._carregando = True
        self._lbl_vazio.config(text="Carregando rascunhos do servidor…")
        self._ampulheta.iniciar()
        fila = self._fila

        def trabalho():
            try:
                fila.put(("ok", listar_servidor()))
            except RascunhoAreaComumError as exc:
                fila.put(("erro", str(exc)))
            except Exception:  # noqa: BLE001 — qualquer falha vira aviso na tela
                traceback.print_exc()
                fila.put(("erro", "Não foi possível carregar a lista de rascunhos."))

        threading.Thread(target=trabalho, daemon=True).start()
        self._after_lista = self.after(100, self._receber)

    def _receber(self):
        self._after_lista = None
        try:
            status, dado = self._fila.get_nowait()
        except queue.Empty:
            self._after_lista = self.after(100, self._receber)
            return
        self._carregando = False
        self._ampulheta.parar()
        if status == "erro":
            self._lbl_vazio.config(text=dado)
            return
        self._rascunhos = list(dado)
        self._preencher()

    def _filtrados(self) -> list[dict]:
        termo = texto_busca(self.var_busca.get())
        if not termo:
            return self._rascunhos
        return [r for r in self._rascunhos if termo in texto_busca(r.get("nome", ""))]

    def _preencher(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        visiveis = self._filtrados()
        for rascunho in visiveis:
            nome = rascunho.get("nome", "")
            if str(rascunho.get("id")) == self._id_aberto:
                nome = f"{nome}  (aberto)"
            self.tree.insert(
                "",
                "end",
                iid=str(rascunho.get("id")),
                values=(
                    nome,
                    rascunho.get("atualizado_por") or "—",
                    rotulo_data_servidor(rascunho.get("atualizado_em")),
                ),
            )
        if visiveis:
            primeiro = self.tree.get_children()[0]
            self.tree.selection_set(primeiro)
            self.tree.focus(primeiro)
            self._lbl_vazio.config(text="")
        elif self._rascunhos:
            self._lbl_vazio.config(text="Nenhum rascunho com esse nome.")
        else:
            self._lbl_vazio.config(
                text=(
                    "Ainda não há rascunhos no servidor. Para trazer um rascunho "
                    "salvo neste computador, use “Importar arquivo…”."
                )
            )
        self._atualizar_botoes()

    def _descer_para_lista(self, _event=None):
        filhos = self.tree.get_children()
        if filhos:
            self.tree.focus_set()
            self.tree.focus(self.tree.selection()[0] if self.tree.selection() else filhos[0])
        return "break"

    def _selecionado(self) -> str | None:
        selecao = self.tree.selection()
        return selecao[0] if selecao else None

    def _atualizar_botoes(self):
        estado = "normal" if self._selecionado() else "disabled"
        definir_estado_botao_icone(self.btn_abrir, estado)
        definir_estado_botao_icone(self.btn_excluir, estado, apagar=True)

    def _nome_de(self, rascunho_id: str) -> str:
        for rascunho in self._rascunhos:
            if str(rascunho.get("id")) == rascunho_id:
                return str(rascunho.get("nome") or "")
        return ""

    # --- ações ---------------------------------------------------------------

    def _abrir(self):
        rascunho_id = self._selecionado()
        if not rascunho_id:
            return
        self.destroy()
        self._ao_abrir(rascunho_id)

    def _importar(self):
        caminho = filedialog.askopenfilename(
            title="Importar rascunho salvo neste computador",
            initialdir=str(pasta_rascunhos()),
            filetypes=[("Rascunho JSON", "*.json"), ("Todos os arquivos", "*.*")],
            parent=self,
        )
        if not caminho:
            return
        self.destroy()
        self._ao_importar(caminho)

    def _excluir(self):
        rascunho_id = self._selecionado()
        if not rascunho_id:
            return
        nome = self._nome_de(rascunho_id)
        aviso = (
            "\nEle está aberto na tela e continuará lá como rascunho não salvo."
            if rascunho_id == self._id_aberto
            else ""
        )
        if not confirmar_exclusao_com_espera(
            self,
            "Excluir rascunho",
            f"Excluir o rascunho “{nome}” do servidor?\n"
            f"Ele some para toda a equipe e não pode ser recuperado.{aviso}",
            "Excluir rascunho",
        ):
            return
        try:
            excluir_servidor(rascunho_id)
        except RascunhoAreaComumError as exc:
            messagebox.showwarning("Excluir rascunho", str(exc), parent=self)
            return
        self._rascunhos = [r for r in self._rascunhos if str(r.get("id")) != rascunho_id]
        if self._ao_excluir is not None:
            self._ao_excluir(rascunho_id)
        if rascunho_id == self._id_aberto:
            self._id_aberto = None
        self._preencher()

    def destroy(self):
        if self._after_lista is not None:
            try:
                self.after_cancel(self._after_lista)
            except (tk.TclError, ValueError):
                pass
            self._after_lista = None
        try:
            self._ampulheta.liberar()
        except (tk.TclError, AttributeError):
            pass
        super().destroy()
