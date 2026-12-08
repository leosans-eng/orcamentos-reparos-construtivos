import threading
import tkinter as tk
from tkinter import messagebox, ttk

from core.api_client import get_client
from core.api_config import carregar_config, salvar_config
from core.api_exceptions import ApiError
from core.app_state import cor_estado_sinapi
from ui.dialogo_admin_usuarios import abrir_dialogo_admin_usuarios, usuario_atual_eh_admin
from ui.icones import criar_botao_ttk_com_icone, criar_label_icone, definir_estado_botao_icone
from ui.temas import aplicar_chrome_dialogo, aplicar_tema, opcoes_tema, rotulo_tema, salvar_tema, tema_salvo
from ui.widgets import (
    aplicar_icone_janela,
    centralizar_janela,
    criar_botao_cancelar,
    criar_botao_fechar,
    focar_entrada_apos_exibir,
    montar_opcoes_senha,
    preparar_toplevel,
    vincular_tooltip,
)


def _cor_aviso(cores) -> str:
    return "#ffb74d" if cores.escuro else "#b26a00"


def _texto_ultima_verificacao() -> str:
    """Ex.: "Última verificação: hoje às 10:35" (lido do status da SINAPI)."""
    from datetime import date, datetime, timedelta

    from sinapi.atualizador_sinapi import carregar_status

    bruto = carregar_status().get("ultima_verificacao")
    try:
        quando = datetime.fromisoformat(str(bruto))
    except (TypeError, ValueError):
        return ""
    hora = quando.strftime("%H:%M")
    if quando.date() == date.today():
        dia = "hoje"
    elif quando.date() == date.today() - timedelta(days=1):
        dia = "ontem"
    else:
        dia = quando.strftime("%d/%m/%Y")
    return f"Última verificação: {dia} às {hora}"


def _formatar_http_status(http: str) -> str:
    if not http or http == "—":
        return ""
    partes: list[str] = []
    for trecho in http.replace("->", " ").split():
        codigo = trecho.strip()
        if codigo and codigo not in partes:
            partes.append(codigo)
    if not partes:
        return ""
    if len(partes) == 1:
        return f"HTTP {partes[0]}"
    return f"HTTP {' -> '.join(partes)}"


class DialogoTrocarSenha(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        preparar_toplevel(self)
        aplicar_chrome_dialogo(self)
        cores = self._cores
        estilos = self._estilos
        fundo = cores.fundo
        cartao = cores.fundo_cartao
        self._refs_icones: list = []
        self.title("Trocar senha")
        aplicar_icone_janela(self)
        self.configure(bg=fundo)
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        painel = tk.Frame(self, bg=fundo, padx=20, pady=16)
        painel.pack(fill="x")

        tk.Label(
            painel,
            text="Trocar senha",
            font=("Arial", 12, "bold"),
            fg=cores.texto,
            bg=fundo,
        ).pack(anchor="w", pady=(0, 12))

        form = tk.Frame(
            painel,
            bg=cartao,
            highlightbackground=cores.borda_suave,
            highlightthickness=1,
        )
        form.pack(fill="x")
        inner = tk.Frame(form, bg=cartao, padx=14, pady=12)
        inner.pack(fill="x")

        self.var_atual = tk.StringVar()
        self.var_nova = tk.StringVar()
        self.var_confirmar = tk.StringVar()

        self._entrada_atual = self._campo(inner, "Senha atual:", self.var_atual, 0)
        entrada_nova = self._campo(inner, "Nova senha:", self.var_nova, 2)
        entrada_confirmar = self._campo(inner, "Confirmar nova senha:", self.var_confirmar, 4)
        montar_opcoes_senha(
            inner,
            [self._entrada_atual, entrada_nova, entrada_confirmar],
            ao_confirmar=self._confirmar,
            bg=cartao,
            cor_aviso=_cor_aviso(cores),
        ).grid(row=6, column=0, sticky="ew", pady=(8, 0))

        self._lbl_erro = tk.Label(
            painel,
            text="",
            font=("Arial", 9),
            fg=cores.perigo,
            bg=fundo,
            wraplength=320,
            justify="left",
        )
        self._lbl_erro.pack(anchor="w", pady=(10, 8))

        botoes = ttk.Frame(painel)
        botoes.pack(fill="x")
        criar_botao_cancelar(botoes, self.destroy).pack(side="right")
        criar_botao_ttk_com_icone(
            botoes,
            texto="Salvar",
            nome_icone="save-outline",
            command=self._confirmar,
            estilo=estilos.salvar,
            cor_icone=estilos.icone_salvar,
            refs=self._refs_icones,
        ).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.update_idletasks()
        centralizar_janela(self, parent)
        focar_entrada_apos_exibir(self._entrada_atual)

    def _campo(self, parent, rotulo, variavel, linha):
        cores = self._cores
        tk.Label(
            parent,
            text=rotulo,
            bg=cores.fundo_cartao,
            fg=cores.texto_suave,
            font=("Arial", 9),
        ).grid(row=linha, column=0, sticky="w", pady=(0 if linha == 0 else 8, 4))
        entrada = ttk.Entry(parent, textvariable=variavel, width=32, show="•")
        entrada.grid(row=linha + 1, column=0, sticky="ew")
        return entrada

    def _confirmar(self):
        senha_atual = self.var_atual.get()
        senha_nova = self.var_nova.get()
        confirmar = self.var_confirmar.get()
        if not senha_atual:
            self._lbl_erro.config(text="Informe a senha atual.")
            return
        if not senha_nova:
            self._lbl_erro.config(text="Informe a nova senha.")
            return
        if len(senha_nova) < 6:
            self._lbl_erro.config(text="A nova senha deve ter pelo menos 6 caracteres.")
            return
        if senha_nova != confirmar:
            self._lbl_erro.config(text="A confirmação não confere com a nova senha.")
            return

        try:
            get_client().trocar_senha(senha_atual, senha_nova)
        except ApiError as exc:
            self._lbl_erro.config(text=exc.mensagem)
            return

        config = carregar_config()
        if config.get("salvar_senha"):
            salvar_config(
                config.get("base_url", ""),
                salvar_usuario=config.get("salvar_usuario", False),
                salvar_senha=True,
                usuario=config.get("usuario", ""),
                senha=senha_nova,
            )

        messagebox.showinfo(
            "Trocar senha",
            "Senha alterada com sucesso.",
            parent=self,
        )
        self.destroy()


class DialogoConfiguracoes(tk.Toplevel):
    def __init__(self, parent, ctx, *, offline=False):
        super().__init__(parent)
        preparar_toplevel(self)
        self.ctx = ctx
        self.offline = offline
        self._refs_icones: list = []
        self._traces: list = []
        self._combo_tema = None
        self._trocando_tema = False
        self._job_tema = None
        # Sem servidor (modo offline) não há conta nem usuários para mostrar.
        self._eh_admin = False if offline else usuario_atual_eh_admin()
        self.var_tema = tk.StringVar(master=self)

        self.title("Configurações")
        aplicar_icone_janela(self)
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self._montar()
        self.update_idletasks()
        centralizar_janela(self, parent)

    def _janela_app(self):
        if self.ctx.janela is not None:
            return self.ctx.janela
        master = self.master
        return master if isinstance(master, tk.Tk) else self.winfo_toplevel()

    def _soltar_traces(self):
        for variavel, trace_id in self._traces:
            try:
                variavel.trace_remove("write", trace_id)
            except tk.TclError:
                pass
        self._traces.clear()

    def _montar(self):
        self._soltar_traces()
        self._refs_icones.clear()
        self._combo_tema = None
        for filho in list(self.winfo_children()):
            try:
                filho.destroy()
            except tk.TclError:
                pass

        cores, estilos = aplicar_chrome_dialogo(self)
        fundo = cores.fundo
        cartao = cores.fundo_cartao

        painel = tk.Frame(self, bg=fundo, padx=20, pady=16)
        painel.pack(fill="both", expand=True)

        tk.Label(
            painel,
            text="Configurações",
            font=("Arial", 12, "bold"),
            fg=cores.texto,
            bg=fundo,
        ).pack(anchor="w", pady=(0, 14))

        secao = tk.Frame(painel, bg=cartao, highlightbackground=cores.borda_suave, highlightthickness=1)
        secao.pack(fill="x", pady=(0, 12))
        secao_inner = tk.Frame(secao, bg=cartao, padx=14, pady=12)
        secao_inner.pack(fill="x")

        self._montar_secao_servidor_sinapi(painel, cores, estilos, antes_de=secao)

        self._titulo_secao(secao_inner, "server", "Base SINAPI neste computador", cores, pady_baixo=4)
        tk.Label(
            secao_inner,
            text="Reserva para quando o servidor não responde. Atualizada pelo site da Caixa.",
            font=("Arial", 8),
            fg=cores.texto_suave,
            bg=cartao,
        ).pack(anchor="w", pady=(0, 8))

        linha_acao = tk.Frame(secao_inner, bg=cartao)
        linha_acao.pack(fill="x")

        self._btn_verificar = criar_botao_ttk_com_icone(
            linha_acao,
            texto="Verificar SINAPI",
            nome_icone="sync-outline",
            command=self._verificar_sinapi,
            estilo=estilos.compacto,
            cor_icone=cores.titulo,
            refs=self._refs_icones,
        )
        self._btn_verificar.pack(side="left")

        # Situação da base: mesmo quadradinho e mesmas cores do rodapé.
        quadro_status = tk.Frame(linha_acao, bg=cartao)
        quadro_status.pack(side="left", padx=(18, 0), fill="x", expand=True)

        linha_situacao = tk.Frame(quadro_status, bg=cartao)
        linha_situacao.pack(anchor="w")
        self._quadrado_sinapi = tk.Frame(linha_situacao, width=8, height=8, bg=cores.texto_suave)
        self._quadrado_sinapi.pack(side="left", padx=(0, 6))
        self._lbl_status = tk.Label(
            linha_situacao,
            text="",
            font=("Arial", 9, "bold"),
            fg=cores.texto,
            bg=cartao,
        )
        self._lbl_status.pack(side="left")

        self._lbl_detalhe = tk.Label(
            quadro_status,
            text="",
            font=("Arial", 8),
            fg=cores.texto_suave,
            bg=cartao,
            wraplength=230,
            justify="left",
        )
        self._lbl_detalhe.pack(anchor="w")

        self._lbl_verificacao = tk.Label(
            quadro_status,
            text="",
            font=("Arial", 8),
            fg=cores.texto_suave,
            bg=cartao,
        )
        self._lbl_verificacao.pack(anchor="w")
        # O código de resposta do site da Caixa fica só na dica (é técnico).
        self._dica_http = ""
        for widget in (self._quadrado_sinapi, self._lbl_status, self._lbl_verificacao):
            vincular_tooltip(widget, lambda: self._dica_http or "Sem resposta registrada.")

        secao_conta = tk.Frame(
            painel, bg=cartao, highlightbackground=cores.borda_suave, highlightthickness=1
        )
        secao_conta.pack(fill="x", pady=(0, 12))
        conta_inner = tk.Frame(secao_conta, bg=cartao, padx=14, pady=12)
        conta_inner.pack(fill="x")

        if self.offline:
            self._titulo_secao(conta_inner, "person", "Modo offline", cores)
            tk.Label(
                conta_inner,
                text=(
                    "Os dados ficam só neste computador. Conta e "
                    "usuários não estão disponíveis sem o servidor."
                ),
                font=("Arial", 9),
                fg=cores.texto_suave,
                bg=cartao,
                wraplength=330,
                justify="left",
            ).pack(anchor="w")
        else:
            self._titulo_secao(conta_inner, "person", "Conta", cores)

            cliente = get_client()
            try:
                me = cliente.obter_me()
            except ApiError:
                me = cliente._me_cache or {}
            usuario = cliente.username or me.get("username") or "—"

            # Rótulos e campos na mesma grade: "Usuário" e "Nome" alinhados.
            grade = tk.Frame(conta_inner, bg=cartao)
            grade.pack(fill="x", pady=(0, 10))
            grade.columnconfigure(1, weight=1)
            for linha, rotulo in enumerate(("Usuário:", "Nome:")):
                tk.Label(
                    grade,
                    text=rotulo,
                    font=("Arial", 9),
                    fg=cores.texto_suave,
                    bg=cartao,
                ).grid(row=linha, column=0, sticky="w", padx=(0, 10), pady=(0, 6))
            tk.Label(
                grade,
                text=usuario,
                font=("Arial", 9, "bold"),
                fg=cores.texto,
                bg=cartao,
            ).grid(row=0, column=1, sticky="w", pady=(0, 6))

            self.var_nome = tk.StringVar(master=self, value=me.get("nome") or "")
            self._nome_salvo = self.var_nome.get()
            entrada_nome = ttk.Entry(grade, textvariable=self.var_nome, width=26)
            entrada_nome.grid(row=1, column=1, sticky="ew", pady=(0, 6))
            entrada_nome.bind("<Return>", lambda _e: self._salvar_nome())
            self.btn_salvar_nome = ttk.Button(
                grade,
                text="Salvar nome",
                command=self._salvar_nome,
                style="Compact.TButton",
                state="disabled",
            )
            self.btn_salvar_nome.grid(row=1, column=2, sticky="w", padx=(6, 0), pady=(0, 6))
            self._lbl_nome = tk.Label(
                grade, text="", font=("Arial", 8), fg=cores.texto_suave, bg=cartao
            )
            self._lbl_nome.grid(row=2, column=1, columnspan=2, sticky="w", pady=(0, 6))
            self._lbl_nome.grid_remove()  # só aparece quando há mensagem

            def ao_digitar_nome(*_args):
                mudou = " ".join(self.var_nome.get().split()) != self._nome_salvo
                self.btn_salvar_nome.config(state="normal" if mudou else "disabled")
                self._avisar_nome("")

            self._traces.append(
                (self.var_nome, self.var_nome.trace_add("write", ao_digitar_nome))
            )

            ttk.Button(
                conta_inner,
                text="Trocar senha",
                command=self._trocar_senha,
                style="Compact.TButton",
            ).pack(anchor="w")

        secao_aparencia = tk.Frame(
            painel, bg=cartao, highlightbackground=cores.borda_suave, highlightthickness=1
        )
        secao_aparencia.pack(fill="x", pady=(0, 12))
        aparencia_inner = tk.Frame(secao_aparencia, bg=cartao, padx=14, pady=12)
        aparencia_inner.pack(fill="x")

        self._titulo_secao(
            aparencia_inner, "color-palette", "Aparência", cores, pady_baixo=6
        )
        tk.Label(
            aparencia_inner,
            text="Tema visual da interface (Hub, botões, listas e campos).",
            font=("Arial", 9),
            fg=cores.texto_suave,
            bg=cartao,
        ).pack(anchor="w", pady=(0, 8))

        janela_app = self._janela_app()
        self._opcoes_tema = opcoes_tema(janela_app)
        self._rotulo_para_id = {rotulo: tema_id for tema_id, rotulo in self._opcoes_tema}
        rotulos = [rotulo for _tema_id, rotulo in self._opcoes_tema]
        atual = rotulo_tema(tema_salvo())
        if atual not in self._rotulo_para_id:
            atual = rotulo_tema("orc")
        self.var_tema.set(atual)

        combo_tema = ttk.Combobox(
            aparencia_inner,
            textvariable=self.var_tema,
            values=rotulos,
            state="readonly",
            width=28,
        )
        combo_tema.pack(anchor="w")
        try:
            combo_tema.current(rotulos.index(atual))
        except ValueError:
            if rotulos:
                combo_tema.current(0)
        combo_tema.bind("<<ComboboxSelected>>", self._ao_trocar_tema)
        self._combo_tema = combo_tema

        if self._eh_admin:
            secao_admin = tk.Frame(
                painel, bg=cartao, highlightbackground=cores.borda_suave, highlightthickness=1
            )
            secao_admin.pack(fill="x", pady=(0, 12))
            admin_inner = tk.Frame(secao_admin, bg=cartao, padx=14, pady=12)
            admin_inner.pack(fill="x")

            self._titulo_secao(
                admin_inner, "people", "Administração", cores, pady_baixo=6
            )
            tk.Label(
                admin_inner,
                text="Gerencie usuários, senhas e permissões.",
                font=("Arial", 9),
                fg=cores.texto_suave,
                bg=cartao,
            ).pack(anchor="w", pady=(0, 8))
            ttk.Button(
                admin_inner,
                text="Administrar usuários",
                command=self._abrir_admin_usuarios,
                style="Compact.TButton",
            ).pack(anchor="w")

        botoes = ttk.Frame(painel)
        botoes.pack(fill="x", pady=(4, 0))
        criar_botao_fechar(botoes, self.destroy).pack(side="right")

        for variavel in (
            self.ctx.status_sinapi,
            self.ctx.status_servidor_sinapi,
            self.ctx.http_servidor_sinapi,
        ):
            if variavel is not None:
                trace_id = variavel.trace_add("write", lambda *_: self._atualizar_status())
                self._traces.append((variavel, trace_id))

        self._atualizar_status()

    def _montar_secao_servidor_sinapi(self, painel, cores, estilos, *, antes_de):
        """Situação do servidor da SINAPI e números desta sessão."""
        if getattr(self, "_job_desempenho", None) is not None:
            self.after_cancel(self._job_desempenho)  # troca de tema remonta a janela
            self._job_desempenho = None
        cartao = cores.fundo_cartao
        secao = tk.Frame(painel, bg=cartao, highlightbackground=cores.borda_suave, highlightthickness=1)
        # Fica acima da seção da base deste computador, que já foi posicionada.
        secao.pack(fill="x", pady=(0, 12), before=antes_de)
        inner = tk.Frame(secao, bg=cartao, padx=14, pady=12)
        inner.pack(fill="x")

        self._titulo_secao(inner, "cloud-download-outline", "Servidor da SINAPI", cores, pady_baixo=4)
        tk.Label(
            inner,
            text="Preços, pesquisas e histórico do ORC vêm daqui.",
            font=("Arial", 8),
            fg=cores.texto_suave,
            bg=cartao,
        ).pack(anchor="w", pady=(0, 8))

        linha = tk.Frame(inner, bg=cartao)
        linha.pack(fill="x")
        self._btn_testar_servidor = criar_botao_ttk_com_icone(
            linha,
            texto="Testar conexão",
            nome_icone="sync-outline",
            command=self._testar_servidor_sinapi,
            estilo=estilos.compacto,
            cor_icone=cores.titulo,
            refs=self._refs_icones,
        )
        self._btn_testar_servidor.pack(side="left")

        quadro = tk.Frame(linha, bg=cartao)
        quadro.pack(side="left", padx=(18, 0), fill="x", expand=True)
        self._quadro_servidor = quadro
        linha_status = tk.Frame(quadro, bg=cartao)
        linha_status.pack(anchor="w")
        self._quadrado_servidor = tk.Frame(linha_status, width=8, height=8, bg=cores.texto_suave)
        self._quadrado_servidor.pack(side="left", padx=(0, 6))
        self._lbl_servidor = tk.Label(
            linha_status, text="Conectando…", font=("Arial", 9, "bold"), fg=cores.texto, bg=cartao
        )
        self._lbl_servidor.pack(side="left")
        self._lbl_servidor_detalhe = tk.Label(
            quadro, text="", font=("Arial", 8), fg=cores.texto_suave, bg=cartao,
            wraplength=230, justify="left",
        )
        self._lbl_servidor_detalhe.pack(anchor="w")

        # Desempenho do servidor nesta sessão, em duas colunas alinhadas.
        self._grade_desempenho = tk.Frame(inner, bg=cartao)
        self._grade_desempenho.pack(fill="x", pady=(10, 0))
        self._celulas_desempenho: list[tuple[tk.Label, tk.Label]] = []
        # Depois do layout, para medir o recuo da coluna de valores.
        self._job_desempenho = self.after_idle(self._atualizar_desempenho)

        self._testar_servidor_sinapi(forcar=False)

    def _linhas_desempenho(self) -> list[tuple[str, str]]:
        from core.sinapi_remota import SinapiDaApi

        ctx = self.ctx
        if ctx.sinapi_pela_api:
            em_uso = "Servidor"
        elif ctx._sinapi_carregando:
            em_uso = "Carregando…"
        elif ctx.sinapi_falha_api:
            em_uso = "Este computador (nova tentativa a cada minuto)"
        else:
            em_uso = "Este computador"
        linhas = [("Base em uso", em_uso)]
        if isinstance(ctx.sinapi, SinapiDaApi):
            linhas += ctx.sinapi.estatisticas.linhas()
        return linhas

    def _atualizar_desempenho(self):
        """Atualiza a tabela a cada 2 s enquanto a janela está aberta."""
        self._job_desempenho = None
        try:
            if not self._grade_desempenho.winfo_exists():
                return
        except (tk.TclError, AttributeError):
            return
        cores = self._cores
        cartao = cores.fundo_cartao
        linhas = self._linhas_desempenho()
        # Valores começam na mesma coluna do status ("Conectado…") logo acima.
        recuo = self._quadro_servidor.winfo_rootx() - self._grade_desempenho.winfo_rootx()
        if recuo > 0:
            self._grade_desempenho.columnconfigure(0, minsize=recuo)
        while len(self._celulas_desempenho) < len(linhas):
            i = len(self._celulas_desempenho)
            rotulo = tk.Label(self._grade_desempenho, font=("Arial", 8), fg=cores.texto_suave, bg=cartao, anchor="w")
            valor = tk.Label(self._grade_desempenho, font=("Arial", 8), fg=cores.texto, bg=cartao, anchor="w")
            rotulo.grid(row=i, column=0, sticky="w", pady=1)
            valor.grid(row=i, column=1, sticky="w", pady=1)
            self._celulas_desempenho.append((rotulo, valor))
        for i, (rotulo, valor) in enumerate(self._celulas_desempenho):
            if i < len(linhas):
                rotulo.config(text=linhas[i][0])
                valor.config(text=linhas[i][1])
                rotulo.grid()
                valor.grid()
            else:
                rotulo.grid_remove()
                valor.grid_remove()
        self._job_desempenho = self.after(2000, self._atualizar_desempenho)

    def _testar_servidor_sinapi(self, forcar=True):
        from core.sinapi_api import get_cliente_sinapi_api, rotulo_mes

        cores = self._cores
        self._quadrado_servidor.config(bg=cor_estado_sinapi("andamento", cores))
        self._lbl_servidor.config(text="Conectando…")
        self._lbl_servidor_detalhe.config(text="")
        definir_estado_botao_icone(self._btn_testar_servidor, "disabled")
        cliente = get_cliente_sinapi_api()

        def mostrar(meses, erro):
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            definir_estado_botao_icone(self._btn_testar_servidor, "normal")
            if erro is None:
                # Servidor respondeu: se o ORC estava na base do PC, volta a usá-lo já.
                self.ctx.reconectar_sinapi()
            if erro is not None:
                self._quadrado_servidor.config(bg=cor_estado_sinapi("erro", cores))
                self._lbl_servidor.config(text="Sem conexão")
                self._lbl_servidor_detalhe.config(
                    text=f"{erro} O ORC usa a base deste computador enquanto isso."
                )
                return
            if not meses:
                self._quadrado_servidor.config(bg=cor_estado_sinapi("atencao", cores))
                self._lbl_servidor.config(text="Conectado, mas sem meses carregados")
                return
            self._quadrado_servidor.config(bg=cor_estado_sinapi("ok", cores))
            self._lbl_servidor.config(text=f"Conectado · referência {rotulo_mes(meses[-1])}")
            quantidade = "1 mês" if len(meses) == 1 else f"{len(meses)} meses"
            self._lbl_servidor_detalhe.config(
                text=f"Histórico: {rotulo_mes(meses[0])} a {rotulo_mes(meses[-1])} ({quantidade})"
            )

        def trabalho():
            try:
                mostrar_args = (cliente.referencias(forcar=forcar), None)
            except Exception as exc:  # mostrado ao usuário na própria seção
                mostrar_args = (None, exc)
            self.ctx._agendar_na_janela(lambda: mostrar(*mostrar_args))

        self.ctx.iniciar_consumo_fila_ui()
        threading.Thread(target=trabalho, daemon=True).start()

    def _titulo_secao(self, parent, nome_icone, texto, cores, *, pady_baixo=10):
        criar_label_icone(
            parent,
            nome_icone,
            texto=texto,
            altura=16,
            cor=cores.titulo,
            bg=cores.fundo_cartao,
            fg=cores.titulo,
            fonte=("Arial", 10, "bold"),
            refs=self._refs_icones,
        ).pack(anchor="w", pady=(0, pady_baixo))

    def _trocar_senha(self):
        DialogoTrocarSenha(self)

    def _salvar_nome(self):
        nome = " ".join(self.var_nome.get().split())
        if nome == self._nome_salvo:
            return
        if len(nome) > 120:
            self._avisar_nome("O nome pode ter no máximo 120 caracteres.")
            return
        try:
            atualizado = get_client().definir_meu_nome(nome)
        except ApiError as exc:
            messagebox.showwarning("Nome", exc.mensagem, parent=self)
            return
        self._nome_salvo = atualizado.get("nome") or ""
        self.var_nome.set(self._nome_salvo)
        self.btn_salvar_nome.config(state="disabled")
        self._avisar_nome("Nome salvo." if self._nome_salvo else "Nome removido.")

    def _avisar_nome(self, texto: str):
        self._lbl_nome.config(text=texto)
        if texto:
            self._lbl_nome.grid()
        else:
            self._lbl_nome.grid_remove()

    def _fechar_lista_tema(self):
        combo = self._combo_tema
        if combo is None:
            return
        try:
            combo.tk.call("ttk::combobox::Unpost", combo)
        except tk.TclError:
            pass
        try:
            self.focus_set()
        except tk.TclError:
            pass

    def _ao_trocar_tema(self, _event=None):
        if self._trocando_tema:
            return
        tema_id = self._rotulo_para_id.get((self.var_tema.get() or "").strip(), "orc")
        self._trocando_tema = True
        self._fechar_lista_tema()
        self._job_tema = self.after(10, lambda: self._concluir_troca_tema(tema_id))

    def _concluir_troca_tema(self, tema_id):
        self._job_tema = None
        try:
            if not self.winfo_exists():
                return
            janela_app = self._janela_app()
            aplicado = aplicar_tema(janela_app, tema_id)
            salvar_tema(aplicado)
            if aplicado != tema_id:
                messagebox.showwarning(
                    "Tema visual",
                    f"Não foi possível aplicar “{rotulo_tema(tema_id)}”. "
                    "O tema Padrão ORC foi restaurado.",
                    parent=self,
                )
            self._montar()
            self.update_idletasks()
            centralizar_janela(self, self.master)
            try:
                self.grab_set()
                self.lift()
            except tk.TclError:
                pass
        finally:
            try:
                if self.winfo_exists():
                    self._trocando_tema = False
            except tk.TclError:
                pass

    def _abrir_admin_usuarios(self):
        abrir_dialogo_admin_usuarios(self)

    _TEXTO_ESTADO_SINAPI = {
        "ok": "atualizada",
        "andamento": "verificando…",
        "atencao": "usando a base deste computador",
        "erro": "indisponível",
    }

    def _atualizar_status(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        estado, explicacao = self.ctx.estado_sinapi()
        referencia = self.ctx.sinapi_referencia_rotulo
        if referencia == "BASE AUSENTE":
            titulo = "Nenhuma base SINAPI carregada"
        elif referencia == "Carregando...":
            titulo = "Carregando a base SINAPI…"
        else:
            titulo = f"Referência {referencia} · {self._TEXTO_ESTADO_SINAPI[estado]}"

        self._quadrado_sinapi.config(bg=cor_estado_sinapi(estado, self._cores))
        self._lbl_status.config(text=titulo)
        # Explicação só quando há algo a dizer além de "atualizada".
        # Sem explicação, a linha some (senão fica um espaço vazio no cartão).
        detalhe = "" if estado in ("ok", "andamento") else (explicacao or "")
        self._lbl_detalhe.config(text=detalhe)
        if detalhe:
            self._lbl_detalhe.pack(anchor="w", before=self._lbl_verificacao)
        else:
            self._lbl_detalhe.pack_forget()
        self._lbl_verificacao.config(text=_texto_ultima_verificacao())

        http = self.ctx.http_servidor_sinapi.get() if self.ctx.http_servidor_sinapi else ""
        texto_http = _formatar_http_status(http or "")
        self._dica_http = (
            f"Resposta do site da Caixa na última consulta: {texto_http}" if texto_http else ""
        )

        ocupado = estado == "andamento" or self.ctx._sinapi_verificando
        definir_estado_botao_icone(self._btn_verificar, "disabled" if ocupado else "normal")

    def _verificar_sinapi(self):
        if self.ctx._sinapi_verificando:
            return
        self.ctx.aplicar_status_servidor("Verificando...", "—")
        self.ctx.iniciar_verificacao_sinapi(silencioso=True)

    def destroy(self):
        job_desempenho = getattr(self, "_job_desempenho", None)
        if job_desempenho is not None:
            try:
                self.after_cancel(job_desempenho)
            except (tk.TclError, ValueError):
                pass
            self._job_desempenho = None
        job = self._job_tema
        if job is not None:
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
            self._job_tema = None
        self._soltar_traces()
        super().destroy()


def abrir_dialogo_configuracoes(parent, ctx, *, offline=False):
    DialogoConfiguracoes(parent, ctx, offline=offline)
