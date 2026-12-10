"""Canvas de desenho 2D (polilinha/retângulo) com snap no estilo CAD.

Destinado a preencher metragens da Área Comum: o usuário desenha em metros
(Orto, Polar, osnap e guias) e o painel devolve área e perímetro.
"""

from __future__ import annotations

import math
import tkinter as tk
import unicodedata
from tkinter import ttk

from orc_motor.desenho.geometria import (
    ConfigSnap,
    Ponto,
    ResultadoDesenho,
    ResultadoSnap,
    angulo_graus,
    area_poligono,
    comprimento_ao_longo,
    dict_para_camadas,
    distancia,
    estender_ate_linhas,
    lado_do_ponto,
    normal_esquerda,
    offset_retangulo,
    offset_retangulo_comprimento,
    offset_segmento,
    offset_segmento_comprimento,
    passo_grade_visivel,
    perimetro,
    ponto_na_direcao,
    ponto_no_segmento,
    quase_iguais,
    resolver_snap,
    resultado_desenho,
    retangulo_eixos,
    segmento_mais_proximo,
    unidade_direcao,
)
from orc_motor.desenho import (
    CAMPOS_MEDIDAS,
    Camada,
    Comodo,
    Desenho,
    NomeComodo,
    Porta,
    desenho_de_dict,
    desenho_em_dict,
    detectar_comodos,
    folha_aberta,
    porta_automatica,
)
from orc_motor.desenho.comodos import (
    completar_nome_comodo,
    nome_automatico,
    opcoes_nome_comodo,
    ponto_dentro,
)
from orc_motor.desenho.portas import (
    LARGURA_MINIMA_M,
    com_largura,
    largura_padrao,
    trocar_dobradica,
    trocar_sentido,
)
from orc_motor.desenho.edicao import (
    HistoricoDesenho,
    ajustar_comprimento,
    apagar_segmentos,
    copiar_camadas,
    extremos_segmento,
    indices_segmentos,
    mover_vertices,
    selecionar_por_retangulo,
    trechos_restantes,
    vertices_da_selecao,
)
from ui.icones import criar_botao_ttk_so_icone
from ui.temas import cores_tema, estilos_botao
from ui.widgets import (
    _configurar_checkbutton_plano,
    formatar_decimal_br,
    parse_decimal_br,
    vincular_tooltip,
)

# (chave, rótulo, tipo_medida, camada)
_ROTULOS_MEDIDAS = {
    "area_construida_m2": "Área construída / cobertura",
    "perimetro_beiral_m": "Perímetro de beiral (calha)",
    "perimetro_paredes_externas_bloco_m": "Perímetro de paredes externas (bloco)",
    "perimetro_platibanda_bloco_m": "Perímetro de platibanda (bloco)",
    "perimetro_hall_parede_pav_m": "Perímetro de parede do hall (pavimento)",
    "perimetro_hall_rodape_pav_m": "Perímetro de rodapé do hall (pavimento)",
    "area_laje_hall_pav_m2": "Área da laje do hall (pavimento)",
    "area_piso_hall_pav_m2": "Área de piso do hall (pavimento)",
}
# O que cada campo mede vem do orc_motor; aqui só o texto da tela.
CAMPOS_DESENHO_AREA_COMUM = tuple(
    (chave, _ROTULOS_MEDIDAS[chave], tipo, camada) for chave, tipo, camada in CAMPOS_MEDIDAS
)

CHAVES_MEDIDA_ORCCAD = frozenset(
    chave for chave, _rotulo, _tipo, _camada in CAMPOS_DESENHO_AREA_COMUM
)

COR_EXTERNA = "#006699"
COR_HALL = "#2e7d32"
COR_PAREDE = "#795548"
COR_MASSA_PAREDE = "#e3d9d4"  # faixa com a espessura real da parede
COR_PORTA = "#37474f"
COR_PORTA_SOLTA = "#e53935"  # porta que ficou fora de qualquer parede
FUNDO_CANVAS = "#fbfcfd"
COR_ROTULO_COMODO = "#455a64"
COR_SELECAO = "#1e88e5"
COR_GRIP = "#1565c0"
COR_GRIP_QUENTE = "#e53935"
COR_JANELA = "#1e88e5"
COR_CRUZAMENTO = "#2e7d32"

_TOL_LINHA_PX = 8.0
_TOL_GRIP_PX = 7.0
_ARRASTE_MIN_PX = 4.0

_ZOOM_MIN = 8.0
_ZOOM_MAX = 400.0
_ABERTURA_PX = 16.0
_ABERTURA_GUIA_PX = 36.0
_PASSO_GRADE_SNAP = 0.1


class PainelDesenho2D(tk.Frame):
    """Widget reutilizável: desenho em metros com Orto, Polar e snap."""

    def __init__(self, parent, *, on_resultado=None, paredes=False, hall=True):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cores = cores
        self.on_resultado = on_resultado
        # Sem hall (ex.: salão de festas): sem a camada HALL nem o Offset que a cria.
        self._com_hall = bool(hall)
        self._camadas = {
            "externa": {"pontos": [], "fechado": False},
            "hall": {"pontos": [], "fechado": False},
        }
        self.camada_ativa = "externa"
        # Paredes internas (ORCCAD avulso): cada parede é uma camada própria,
        # "parede_1", "parede_2"…, uma linha aberta (ou fechada, se o usuário
        # clicar no primeiro ponto). Assim selecionar, mover, apagar e editar
        # cota funcionam nelas sem código à parte.
        self._com_paredes = bool(paredes)
        self._prox_parede = 1
        self._cache_comodos: tuple = (None, [])
        self._comodo_destacado: int | None = None
        # Nomes dados pelo usuário: (ponto, nome). O nome vale para o cômodo
        # que contém o ponto, então continua certo quando surgem paredes novas.
        self._nomes_comodos: list[tuple[Ponto, str]] = []
        # Espessuras gerais em metros (0 = medidas pelo eixo). Cada parede
        # interna pode ter a sua em self._camadas["parede_N"]["espessura"].
        self.espessura_externa = 0.0
        self.espessura_interna = 0.0
        # Portas: só completam o desenho, não mudam medidas.
        self._portas: list[Porta] = []
        self._porta_sel: int | None = None
        self._porta_previa: Porta | None = None
        self._porta_ref: Ponto | None = None  # canto de onde se mede a porta
        # "selecao" é o estado sem comando: clique seleciona, como no AutoCAD.
        self._ferramenta = "selecao"
        self._canto_ret = None
        self._buffer = ""
        self._shift = False
        self._espaco = False
        self._zoom = 40.0
        self._ox = 72.0
        self._oy = 520.0
        self._vista_ok = False
        self._enquadrar_pendente = False
        self._job_enquadrar = None
        self._pan = None
        self._ultimo_snap: ResultadoSnap | None = None
        self._cursor_tela = (0.0, 0.0)
        self._binds_janela: list[tuple] = []
        self._seqs_bind_all: list[str] = []
        self._refs_icones: list = []
        self._offset_modo = None  # None | "segmento" | "retangulo"
        self._offset_fase = None  # None | "distancia" | "comprimento"
        self._offset_seg = None  # (Ponto, Ponto) selecionado na externa
        self._offset_dist = None  # distância vazia confirmada (m)
        self._offset_lado = None  # +1 / -1
        self._offset_comp = None  # comprimento editável (m)
        self._offset_hall_backup = None
        self._chips_camada: dict = {}

        self._selecao: set[tuple[str, int]] = set()
        self._hover_linha: tuple[str, int] | None = None
        self._janela_sel: list[float] | None = None  # [sx0, sy0, sx1, sy1]
        self._janela_por_arraste = False
        self._press_xy: tuple[float, float] | None = None
        self._mover_base: Ponto | None = None
        self._grip: tuple[str, int, Ponto] | None = None
        self._grip_por_arraste = False
        self._editor_cota = None
        self._historico = HistoricoDesenho()
        self.revisao = 0

        self.var_ortho = tk.BooleanVar(value=False)
        self.var_polar = tk.BooleanVar(value=True)
        self.var_osnap = tk.BooleanVar(value=True)
        self.var_grade = tk.BooleanVar(value=True)
        self.var_guias = tk.BooleanVar(value=True)

        self._montar()
        self.canvas.bind("<Configure>", self._ao_configurar)

    @property
    def pontos(self) -> list[Ponto]:
        return self._camadas[self.camada_ativa]["pontos"]

    @pontos.setter
    def pontos(self, valor: list[Ponto]):
        self._camadas[self.camada_ativa]["pontos"] = list(valor)

    @property
    def fechado(self) -> bool:
        return bool(self._camadas[self.camada_ativa]["fechado"])

    @fechado.setter
    def fechado(self, valor: bool):
        self._camadas[self.camada_ativa]["fechado"] = bool(valor)

    def resultado_camada(self, camada: str) -> ResultadoDesenho | None:
        dados = self._camadas.get(camada) or {}
        pts = dados.get("pontos") or []
        if len(pts) < 2:
            return None
        return resultado_desenho(pts, fechado=bool(dados.get("fechado")))

    def resultado(self) -> ResultadoDesenho | None:
        return self.resultado_camada(self.camada_ativa)

    def resultados(self) -> dict[str, ResultadoDesenho | None]:
        return {
            "externa": self.resultado_camada("externa"),
            "hall": self.resultado_camada("hall"),
        }

    def tem_desenho(self) -> bool:
        return any(len(d["pontos"]) >= 2 for d in self._camadas.values())

    def tem_paredes(self) -> bool:
        return any(len(self._camadas[k]["pontos"]) >= 2 for k in self._chaves_paredes())

    # ------------------------------------------------------------------
    # Paredes internas e cômodos
    # ------------------------------------------------------------------

    @staticmethod
    def _eh_parede(nome) -> bool:
        return isinstance(nome, str) and nome.startswith("parede_")

    def _nome_camada(self, nome: str | None = None) -> str:
        nome = nome or self.camada_ativa
        if self._eh_parede(nome):
            return "Paredes"
        return "Externa" if nome == "externa" else "Hall"

    def _cor_camada(self, nome: str | None = None) -> str:
        nome = nome or self.camada_ativa
        if self._eh_parede(nome):
            return COR_PAREDE
        return COR_EXTERNA if nome == "externa" else COR_HALL

    def _chaves_paredes(self) -> list[str]:
        return [k for k in self._camadas if self._eh_parede(k)]

    def _remover_paredes_vazias(self):
        for chave in self._chaves_paredes():
            if len(self._camadas[chave]["pontos"]) < 2:
                del self._camadas[chave]
        self._selecao = {s for s in self._selecao if s[0] in self._camadas}

    def _nova_parede(self):
        """Ativa uma parede nova e vazia; as anteriores ficam como estão."""
        self._remover_paredes_vazias()
        numeros = [
            int(k.split("_", 1)[1])
            for k in self._chaves_paredes()
            if k.split("_", 1)[1].isdigit()
        ]
        self._prox_parede = max([self._prox_parede - 1, *numeros]) + 1
        chave = f"parede_{self._prox_parede}"
        self._prox_parede += 1
        self._camadas[chave] = {"pontos": [], "fechado": False}
        self.camada_ativa = chave
        self._atualizar_chips_camada()

    def _terminar_parede(self, *, continuar: bool):
        """Enter/botão direito: encerra a parede atual (e já prepara a próxima)."""
        self._buffer = ""
        self._canto_ret = None
        self._nova_parede()
        self._ferramenta = "polilinha" if continuar else "selecao"
        self._ultimo_snap = None
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(
            "Parede pronta. Clique para começar outra ou Esc para sair."
            if continuar
            else ""
        )

    def comodos(self) -> list[Comodo]:
        """Cômodos formados pela Externa + paredes (vazio se não há paredes)."""
        if not self._com_paredes:
            return []
        desenho = self.desenho()
        if not any(p.desenhada for p in desenho.paredes):
            return []
        # Portas não mudam os cômodos: ficam fora da chave do cache.
        chave = (
            desenho.externa,
            desenho.paredes,
            desenho.nomes_comodos,
            desenho.espessura_externa_m,
            desenho.espessura_interna_m,
        )
        if self._cache_comodos[0] != chave:
            self._cache_comodos = (chave, detectar_comodos(desenho))
        return self._cache_comodos[1]

    def desenho(self) -> Desenho:
        """O desenho atual no formato do orc_motor."""
        externa = self._camadas["externa"]
        hall = self._camadas["hall"]
        return Desenho(
            externa=Camada(tuple(externa["pontos"]), bool(externa["fechado"])),
            hall=Camada(tuple(hall["pontos"]), bool(hall["fechado"])),
            paredes=tuple(
                Camada(tuple(d["pontos"]), bool(d["fechado"]), d.get("espessura"))
                for d in (self._camadas[k] for k in self._chaves_paredes())
                if len(d["pontos"]) >= 2
            ),
            nomes_comodos=tuple(NomeComodo(p, n) for p, n in self._nomes_comodos),
            espessura_externa_m=self.espessura_externa,
            espessura_interna_m=self.espessura_interna,
            portas=tuple(self._portas),
        )

    def nomes_dos_outros_comodos(self, indice: int) -> list[str]:
        return [c.nome for i, c in enumerate(self.comodos()) if i != indice]

    def renomear_comodo(self, indice: int, nome: str):
        """Dá nome ao cômodo; vazio (ou "Cômodo N") volta ao nome automático."""
        comodos = self.comodos()
        if not 0 <= indice < len(comodos):
            return
        comodo = comodos[indice]
        nome = " ".join((nome or "").split())[:40]
        novos = [(p, n) for p, n in self._nomes_comodos if not ponto_dentro(p, comodo)]
        if nome and not nome_automatico(nome):
            novos.append((comodo.rotulo, nome))
        if novos == self._nomes_comodos:
            return
        self._registrar()
        self._nomes_comodos = novos
        self._redesenhar_estatico()
        self._avisar_resultado()

    def definir_espessura(self, tipo: str, metros: float):
        """Espessura geral das paredes "externa" ou "interna" (em metros)."""
        metros = max(0.0, float(metros))
        atributo = "espessura_externa" if tipo == "externa" else "espessura_interna"
        if abs(metros - getattr(self, atributo)) < 1e-9:
            return
        self._registrar()
        setattr(self, atributo, metros)
        self._redesenhar_estatico()
        self._avisar_resultado()

    def espessura_parede(self, chave: str) -> float:
        """Espessura que vale para a parede interna (a própria ou a geral)."""
        return self.espessura_interna if self._camadas[chave].get("espessura") is None else self._camadas[chave]["espessura"]

    def definir_espessura_parede(self, chave: str, metros: float | None):
        """Espessura própria de uma parede interna; None volta para a geral."""
        dados = self._camadas.get(chave)
        if dados is None or not self._eh_parede(chave):
            return
        if metros is not None:
            metros = max(0.0, float(metros))
        atual = dados.get("espessura")
        if atual == metros or (atual is not None and metros is not None and abs(atual - metros) < 1e-9):
            return
        self._registrar()
        if metros is None:
            dados.pop("espessura", None)
        else:
            dados["espessura"] = metros
        self._redesenhar_estatico()
        self._avisar_resultado()

    def _comodo_em(self, sx: float, sy: float) -> int | None:
        ponto = self._tela_para_mundo(sx, sy)
        for i, comodo in enumerate(self.comodos()):
            if ponto_dentro(ponto, comodo):
                return i
        return None

    def destacar_comodo(self, indice: int | None):
        if indice == self._comodo_destacado:
            return
        self._comodo_destacado = indice
        self._redesenhar_estatico()

    def _limpar_estado_offset(self, *, restaurar_hall: bool = False):
        if restaurar_hall and self._offset_hall_backup is not None:
            self._camadas[self._offset_hall_backup.get("camada", "hall")] = {
                "pontos": list(self._offset_hall_backup["pontos"]),
                "fechado": bool(self._offset_hall_backup["fechado"]),
            }
        self._offset_seg = None
        self._offset_modo = None
        self._offset_fase = None
        self._offset_dist = None
        self._offset_lado = None
        self._offset_comp = None
        self._offset_hall_backup = None
        if self._ferramenta.startswith("offset"):
            self._ferramenta = "selecao"

    # ------------------------------------------------------------------
    # Estado, histórico e API pública
    # ------------------------------------------------------------------

    def _estado(self) -> dict:
        return {
            "camadas": copiar_camadas(self._camadas),
            "ativa": self.camada_ativa,
            "nomes": list(self._nomes_comodos),
            "portas": list(self._portas),
            "espessuras": (self.espessura_externa, self.espessura_interna),
        }

    def _restaurar(self, estado: dict):
        self._camadas = copiar_camadas(estado["camadas"])
        self._nomes_comodos = list(estado.get("nomes", []))
        self._portas = list(estado.get("portas", []))
        self._porta_sel = None
        self.espessura_externa, self.espessura_interna = estado.get(
            "espessuras", (self.espessura_externa, self.espessura_interna)
        )
        ativa = estado.get("ativa") or "externa"
        self.camada_ativa = ativa if ativa in self._camadas else "externa"
        if self._eh_parede(ativa) and ativa not in self._camadas:
            self._nova_parede()

    def _registrar(self, estado: dict | None = None):
        """Guarda o estado anterior a uma alteração (para Ctrl+Z)."""
        self._historico.registrar(estado if estado is not None else self._estado())
        self.revisao += 1

    def _cancelar_comandos(self):
        if self._canto_ret is not None and len(self.pontos) == 1 and not self.fechado:
            self.pontos.clear()
        self._canto_ret = None
        self._buffer = ""
        self._janela_sel = None
        self._janela_por_arraste = False
        self._mover_base = None
        self._grip = None
        self._grip_por_arraste = False
        self._fechar_editor_cota()
        self._porta_previa = None
        self._porta_ref = None
        if self._ferramenta.startswith("offset"):
            self._limpar_estado_offset(restaurar_hall=True)

    def _apos_mudanca_historico(self, mensagem: str):
        self._selecao.clear()
        self._hover_linha = None
        if self._ferramenta not in ("polilinha",):
            self._ferramenta = "selecao"
        self.revisao += 1
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(mensagem)

    def desfazer(self):
        if self._ferramenta == "retangulo" and self._canto_ret is not None:
            self._canto_ret = None
            self.pontos.clear()
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status("Retângulo cancelado.")
            return
        self._cancelar_comandos()
        anterior = self._historico.desfazer(self._estado())
        if anterior is None:
            self._set_status("Nada para desfazer.")
            return
        self._restaurar(anterior)
        self._apos_mudanca_historico("Desfeito. Ctrl+Y refaz.")

    def refazer(self):
        self._cancelar_comandos()
        proximo = self._historico.refazer(self._estado())
        if proximo is None:
            self._set_status("Nada para refazer.")
            return
        self._restaurar(proximo)
        self._apos_mudanca_historico("Refeito.")

    def tem_pontos(self, camada: str) -> int:
        return len(self._camadas.get(camada, {}).get("pontos") or [])

    def limpar(self):
        self._cancelar_comandos()
        if self._eh_parede(self.camada_ativa):
            # Na camada Paredes, "Limpar" apaga todas as paredes.
            if any(self._camadas[k]["pontos"] for k in self._chaves_paredes()):
                self._registrar()
            sem_parede = set(self._portas_das_camadas(set(self._chaves_paredes())))
            self._portas = [p for i, p in enumerate(self._portas) if i not in sem_parede]
            self._porta_sel = None
            for chave in self._chaves_paredes():
                del self._camadas[chave]
            self._selecao = {s for s in self._selecao if s[0] in self._camadas}
            self._nova_parede()
            self._ultimo_snap = None
            self._ferramenta = "selecao"
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._avisar_resultado()
            self._set_status("")
            return
        if self.pontos or self.fechado:
            self._registrar()
        sem_parede = set(self._portas_das_camadas({self.camada_ativa}))
        self._portas = [p for i, p in enumerate(self._portas) if i not in sem_parede]
        self._porta_sel = None
        self.pontos.clear()
        self.fechado = False
        self._ultimo_snap = None
        self._selecao = {s for s in self._selecao if s[0] != self.camada_ativa}
        self._ferramenta = "selecao"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(self._msg_inicio())

    def limpar_tudo(self):
        self._cancelar_comandos()
        if any(d["pontos"] for d in self._camadas.values()) or self._portas:
            self._registrar()
        self._portas = []
        self._porta_sel = None
        for chave in self._chaves_paredes():
            del self._camadas[chave]
        for chave in self._camadas:
            self._camadas[chave] = {"pontos": [], "fechado": False}
        if self._eh_parede(self.camada_ativa):
            self._nova_parede()
        self._ultimo_snap = None
        self._selecao.clear()
        self._ferramenta = "selecao"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(self._msg_inicio())

    def exportar(self) -> dict:
        return desenho_em_dict(self.desenho())

    def carregar(self, dados):
        camadas = dict_para_camadas(dados)
        for chave in self._chaves_paredes():
            del self._camadas[chave]
        for chave, (pts, fechado) in camadas.items():
            if self._eh_parede(chave) and not self._com_paredes:
                continue
            self._camadas[chave] = {"pontos": list(pts), "fechado": fechado}
        # Nomes e espessura ANTES de qualquer redesenho ou aviso: senão a tabela
        # de cômodos era montada com os do desenho anterior.
        self._nomes_comodos = []
        self._portas = []
        self._porta_sel = None
        self.espessura_externa = self.espessura_interna = 0.0
        if self._com_paredes:
            lido = desenho_de_dict(dados)
            self._nomes_comodos = [(n.posicao, n.nome) for n in lido.nomes_comodos]
            self._portas = list(lido.portas)
            self.espessura_externa = lido.espessura_externa_m
            self.espessura_interna = lido.espessura_interna_m
            # lido.paredes vem na mesma ordem das chaves parede_1, parede_2…
            for chave, parede in zip(self._chaves_paredes(), lido.paredes):
                if parede.espessura_m is not None:
                    self._camadas[chave]["espessura"] = parede.espessura_m
        self.camada_ativa = "externa"
        self._limpar_estado_offset(restaurar_hall=False)
        self._cancelar_comandos()
        self._ultimo_snap = None
        self._selecao.clear()
        self._historico.limpar()
        self.revisao = 0
        self._ferramenta = "selecao"
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._prox_parede = len(self._chaves_paredes()) + 1
        if self.tem_desenho():
            self.enquadrar_quando_visivel()
            self._set_status("Planta carregada.")
        else:
            self._set_status(self._msg_inicio())

    def _msg_inicio(self) -> str:
        return ""

    def vincular_atalhos(self, janela):
        """F3/F7/F8/F10/F11 em qualquer foco da janela (bind_all)."""
        self._desvincular_atalhos()

        def desta_janela(handler):
            def inner(event):
                try:
                    widget = event.widget
                    if isinstance(widget, str):
                        widget = janela.nametowidget(widget)
                    if widget.winfo_toplevel() is not janela:
                        return None
                except tk.TclError:
                    return None
                return handler(event)

            return inner

        pares = (
            ("<F3>", lambda e: self._alternar(self.var_osnap)),
            ("<F7>", lambda e: self._alternar(self.var_grade)),
            ("<F8>", lambda e: self._alternar(self.var_ortho)),
            ("<F10>", lambda e: self._alternar(self.var_polar)),
            ("<F11>", lambda e: self._alternar(self.var_guias)),
            ("<Shift_L>", lambda e: self._set_shift(True)),
            ("<KeyRelease-Shift_L>", lambda e: self._set_shift(False)),
            ("<Shift_R>", lambda e: self._set_shift(True)),
            ("<KeyRelease-Shift_R>", lambda e: self._set_shift(False)),
            ("<space>", self._ao_espaco),
            ("<KeyRelease-space>", lambda e: self._set_espaco(False)),
            ("<Home>", self._ao_home),
            ("<Control-z>", self._ao_desfazer_tecla),
            ("<Control-Z>", self._ao_refazer_tecla),
            ("<Control-y>", self._ao_refazer_tecla),
            ("<Control-Y>", self._ao_refazer_tecla),
            ("<Delete>", self._ao_delete),
        )
        for seq, handler in pares:
            wrapped = desta_janela(handler)
            if seq.startswith("<F"):
                if seq == "<F10>":
                    janela.bind_all(seq, wrapped)
                else:
                    janela.bind_all(seq, wrapped, add="+")
                self._seqs_bind_all.append(seq)
            else:
                janela.bind(seq, wrapped)
                self.canvas.bind(seq, wrapped)
                self._binds_janela.append((janela, seq))
                self._binds_janela.append((self.canvas, seq))
        janela.bind("<Destroy>", self._ao_destruir_janela, add="+")

    def desvincular_atalhos(self):
        self._desvincular_atalhos()

    def _desvincular_atalhos(self):
        for janela, seq in self._binds_janela:
            try:
                janela.unbind(seq)
            except tk.TclError:
                pass
        self._binds_janela.clear()
        for seq in self._seqs_bind_all:
            try:
                self.unbind_all(seq)
            except tk.TclError:
                pass
        self._seqs_bind_all.clear()

    def _ao_destruir_janela(self, event):
        if event.widget is event.widget.winfo_toplevel():
            self._desvincular_atalhos()

    def _montar(self):
        cores = self._cores
        estilos = estilos_botao(self)
        barra = ttk.Frame(self, padding=(8, 6))
        barra.pack(fill="x")

        camadas_chip = [("externa", "EXTERNA", COR_EXTERNA)]
        if self._com_hall:
            camadas_chip.append(("hall", "HALL", COR_HALL))
        if self._com_paredes:
            camadas_chip.append(("paredes", "PAREDES", COR_PAREDE))
        dicas_camada = {
            "externa": "Parte externa do edifício (fachada, beiral, cobertura).",
            "hall": "Hall interno: desenhe do zero ou use Offset a partir de uma parede externa.",
            "paredes": (
                "Paredes internas: cada parede que liga um lado a outro\n"
                "divide a planta em cômodos. Enter termina uma parede."
            ),
        }
        for chave, rotulo, cor in camadas_chip:
            chip = tk.Label(
                barra,
                text=rotulo,
                padx=8,
                pady=2,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
            )
            chip.pack(side="left", padx=(0, 4))
            chip.bind("<Button-1>", lambda _e, c=chave: self._ativar_camada(c))
            vincular_tooltip(chip, dicas_camada[chave])
            self._chips_camada[chave] = (chip, cor)
        self._atualizar_chips_camada()

        ttk.Separator(barra, orient="vertical").pack(side="left", fill="y", padx=8)

        def _btn(nome_icone, comando, padx, titulo, detalhe):
            botao = criar_botao_ttk_so_icone(
                barra,
                nome_icone=nome_icone,
                command=comando,
                estilo=estilos.compacto,
                cor_icone=estilos.icone,
                refs=self._refs_icones,
            )
            if nome_icone.startswith("cad-offset") and not (self._com_hall or self._com_paredes):
                return botao  # o Offset cria o hall; sem hall, fica de fora
            botao.pack(side="left", padx=padx)
            vincular_tooltip(botao, f"{titulo}\n{detalhe}" if detalhe else titulo)
            return botao

        _btn(
            "analytics-outline",
            lambda: self._usar("polilinha"),
            (0, 0),
            "Polilinha",
            "Desenhe de ponto a ponto na camada ativa.\n"
            "Clique nos vértices ou digite a medida em metros e Enter.\n"
            "Atalho: L.",
        )
        _btn(
            "square-outline",
            lambda: self._usar("retangulo"),
            (4, 4),
            "Retângulo",
            "Retângulo alinhado aos eixos na camada ativa:\n"
            "clique em dois cantos opostos.",
        )
        _btn(
            "cad-offset",
            lambda: self._usar_offset("segmento"),
            (4, 0),
            "Offset (lado)",
            "Parede paralela no estilo AutoCAD OFFSET.\n"
            + (
                "Na camada Paredes: clique qualquer linha e digite a distância;\n"
                "a parede nova vai de uma linha à outra.\n"
                if self._com_paredes
                else ""
            )
            + "1) Clique a parede da Externa\n"
            "2) Digite a distância vazia (m) e Enter\n"
            "3) Digite ou arraste o comprimento da nova parede e Enter/clique.",
        )
        _btn(
            "cad-offset-rect",
            lambda: self._usar_offset("retangulo"),
            (4, 4),
            "Offset (retângulo)",
            "Hall retangular a partir de uma parede.\n"
            + (
                "Na camada Paredes: cria um cômodo encostado na linha (ex.: armário).\n"
                if self._com_paredes
                else ""
            )
            +
            "1) Clique a parede da Externa\n"
            "2) Digite a distância vazia / profundidade (m) e Enter\n"
            "3) Estique o comprimento (digite ou arraste) e Enter/clique.",
        )
        if self._com_paredes:
            _btn(
                "cad-porta",
                self.iniciar_porta,
                (0, 4),
                "Porta",
                "Clique numa parede para colocar a porta, ou digite a distância\n"
                "até o canto verde e tecle Enter.\n"
                "Botão direito na porta: trocar lado, sentido ou largura. Atalho: P.",
            )
        _btn(
            "cad-move",
            self.iniciar_mover,
            (0, 12),
            "Mover",
            "Move as linhas selecionadas; as paredes vizinhas esticam.\n"
            "1) Selecione (clique ou janela)  2) Ponto base  3) Destino\n"
            "No destino, digite a distância (m) e tecle Enter. Atalho: M.",
        )
        _btn(
            "checkmark-circle-outline",
            self.fechar_poligono,
            (0, 0),
            "Completar",
            "Fecha o polígono da camada ativa e calcula área/perímetro.\n"
            "Atalho: C, Enter ou botão direito.",
        )
        _btn(
            "arrow-undo-sharp",
            self.desfazer,
            (4, 0),
            "Desfazer",
            "Desfaz a última alteração (vértice, offset, mover, apagar…).\n"
            "Atalho: Ctrl+Z. Backspace remove só o último vértice ao desenhar.",
        )
        _btn(
            "arrow-redo-sharp",
            self.refazer,
            (4, 4),
            "Refazer",
            "Refaz o que foi desfeito.\nAtalho: Ctrl+Y.",
        )
        _btn(
            "trash-outline",
            self.limpar,
            (0, 0),
            "Limpar camada",
            (
                "Apaga só a camada ativa (Externa, Hall ou todas as paredes).\n"
                if self._com_paredes
                else "Apaga só a camada ativa (Externa ou Hall).\n"
            )
            +
            "Para apagar linhas selecionadas, use Delete.",
        )
        _btn(
            "expand",
            self._enquadrar,
            (12, 0),
            "Enquadrar",
            "Ajusta o zoom para ver o desenho inteiro.\nAtalho: Home.",
        )

        btn_ajuda = tk.Label(
            barra,
            text="?",
            bg=cores.fundo_destaque,
            fg=cores.titulo,
            font=("Arial", 9, "bold"),
            width=2,
            cursor="hand2",
            relief="solid",
            bd=1,
        )
        btn_ajuda.pack(side="left", padx=(10, 0))
        vincular_tooltip(
            btn_ajuda,
            "EXTERNA e HALL são dois polígonos no mesmo desenho\n"
            "Sem comando ativo (Esc), o clique seleciona linhas:\n"
            "  arrastar → direita: janela azul (só o que estiver inteiro dentro)\n"
            "  arrastar ← esquerda: cruzamento verde (tudo o que tocar)\n"
            "  Clique substitui · Shift+clique adiciona/remove · clique no vazio limpa\n"
            "  Shift+janela acrescenta à seleção · Esc limpa\n"
            "L: linha (polilinha) · Seleção: M move · Delete apaga · grips arrastam vértices\n"
            "Duplo clique numa linha: digitar o novo comprimento\n"
            "Offset: 1º distância vazia · 2º comprimento (digite ou arraste)\n"
            "Shift: trava H/V · F11: guias · digite medida + Enter\n"
            "Ctrl+Z / Ctrl+Y · roda: zoom · espaço+arraste: pan"
            + (
                "\nPAREDES: Enter ou botão direito termina a parede e começa outra"
                "\nP: porta · botão direito numa parede: espessura só dela"
                if self._com_paredes
                else ""
            ),
        )

        moldura = ttk.Frame(self)
        moldura.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.canvas = tk.Canvas(
            moldura,
            bg="#fbfcfd",
            highlightthickness=1,
            highlightbackground=cores.borda_suave,
            cursor="crosshair",
            takefocus=True,
        )
        self.canvas.pack(fill="both", expand=True)

        rodape = ttk.Frame(self, padding=(8, 4))
        rodape.pack(fill="x")
        self._chips = {}
        dicas_chip = {
            "ortho": (
                "ORTO (F8): sugere horizontal e vertical quando o cursor\n"
                "se aproxima desses eixos. Não impede outros ângulos.\n"
                "Segure Shift para travar em 90°."
            ),
            "polar": (
                "POLAR (F10): sugere 0°, 45°, 90°… quando o cursor\n"
                "se aproxima desses ângulos. Fora disso o traço é livre."
            ),
            "osnap": (
                "SNAP (F3): o cursor gruda em extremidades, meios,\n"
                "interseções e o primeiro ponto (completar polígono)."
            ),
            "grade": "GRADE (F7): o ponto clicado alinha à malha de 10 cm.",
            "guias": (
                "GUIAS (F11): alinha com X/Y de pontos já desenhados\n"
                "(mesmo de longe) e sugere o mesmo comprimento de um lado anterior."
            ),
        }
        for chave, var, rotulo, tecla in (
            ("ortho", self.var_ortho, "ORTO", "F8"),
            ("polar", self.var_polar, "POLAR", "F10"),
            ("osnap", self.var_osnap, "SNAP", "F3"),
            ("grade", self.var_grade, "GRADE", "F7"),
            ("guias", self.var_guias, "GUIAS", "F11"),
        ):
            chip = tk.Label(
                rodape,
                text=f"{rotulo} {tecla}",
                padx=8,
                pady=2,
                font=("Segoe UI", 8, "bold"),
                cursor="hand2",
            )
            chip.pack(side="left", padx=(0, 4))
            chip.bind("<Button-1>", lambda _e, v=var, k=chave: self._clique_chip(v, k))
            var.trace_add("write", lambda *_a: self._atualizar_chips())
            vincular_tooltip(chip, dicas_chip[chave])
            self._chips[chave] = chip

        self._status = ttk.Label(rodape, text="")
        self._status.pack(side="right")

        self._atualizar_chips()
        self._ligar_canvas()

    def _ligar_canvas(self):
        c = self.canvas
        c.bind("<Button-1>", self._ao_clique)
        c.bind("<Double-Button-1>", self._ao_duplo_clique)
        c.bind("<B1-Motion>", self._ao_arraste)
        c.bind("<ButtonRelease-1>", self._ao_soltar)
        c.bind("<Button-2>", self._ao_pan_inicio)
        c.bind("<B2-Motion>", self._ao_pan_move)
        c.bind("<ButtonRelease-2>", self._ao_pan_fim)
        c.bind("<Button-3>", self._ao_direito)
        c.bind("<Motion>", self._ao_mover)
        c.bind("<Enter>", lambda e: c.focus_set())
        c.bind("<MouseWheel>", self._ao_roda)
        c.bind("<Button-4>", lambda e: self._zoom_em(e.x, e.y, 1.12))
        c.bind("<Button-5>", lambda e: self._zoom_em(e.x, e.y, 1 / 1.12))
        c.bind("<Key>", self._ao_tecla)
        c.bind("<Return>", self._ao_enter)
        c.bind("<KP_Enter>", self._ao_enter)
        c.bind("<Escape>", self._ao_escape)
        c.bind("<BackSpace>", self._ao_backspace)

    def _foco_em_campo(self) -> bool:
        w = self.winfo_toplevel().focus_get()
        if w is None:
            return False
        return w.winfo_class() in {"TEntry", "Entry", "TCombobox", "Text", "TSpinbox"}

    def _alternar(self, var: tk.BooleanVar, irmao: tk.BooleanVar | None = None):
        var.set(not var.get())
        if var.get() and irmao is not None:
            irmao.set(False)
        self._atualizar_chips()
        self._atualizar_volante()
        return "break"

    def _clique_chip(self, var: tk.BooleanVar, chave: str):
        self._alternar(var)

    def _set_shift(self, ativo: bool):
        self._shift = bool(ativo)
        self._atualizar_chips()
        self._atualizar_volante()
        return "break"

    def _ao_espaco(self, event):
        if self._foco_em_campo():
            return None
        self._set_espaco(True)
        return "break"

    def _set_espaco(self, ativo: bool):
        self._espaco = bool(ativo)
        try:
            self.canvas.config(cursor="fleur" if self._espaco or self._pan else "crosshair")
        except tk.TclError:
            pass
        return "break"

    def _ao_desfazer_tecla(self, event):
        if self._foco_em_campo():
            return None
        self.desfazer()
        return "break"

    def _ao_refazer_tecla(self, event):
        if self._foco_em_campo():
            return None
        self.refazer()
        return "break"

    def _ao_delete(self, event):
        if self._foco_em_campo():
            return None
        self.apagar_selecao()
        return "break"

    def _ao_home(self, event):
        if self._foco_em_campo():
            return None
        self._enquadrar()
        return "break"

    def _config_snap(self) -> ConfigSnap:
        return ConfigSnap(
            ortho=bool(self.var_ortho.get()),
            polar=bool(self.var_polar.get()),
            trava_orto=bool(self._shift),
            osnap=bool(self.var_osnap.get()),
            grade=bool(self.var_grade.get()),
            passo_grade=_PASSO_GRADE_SNAP,
            guias=bool(self.var_guias.get()),
            perto=self._com_paredes
            and (
                self._eh_parede(self.camada_ativa)
                or (self._grip is not None and self._eh_parede(self._grip[0]))
            ),
        )

    def _mundo_para_tela(self, x: float, y: float) -> tuple[float, float]:
        return self._ox + x * self._zoom, self._oy - y * self._zoom

    def _tela_para_mundo(self, sx: float, sy: float) -> Ponto:
        return Ponto((sx - self._ox) / self._zoom, (self._oy - sy) / self._zoom)

    def _abertura_m(self) -> float:
        return _ABERTURA_PX / max(self._zoom, EPSILON_ZOOM)

    def _abertura_guia_m(self) -> float:
        return min(2.5, max(0.3, _ABERTURA_GUIA_PX / max(self._zoom, EPSILON_ZOOM)))

    def _origem_atual(self) -> Ponto | None:
        if self._ferramenta == "retangulo":
            return self._canto_ret
        if self._ferramenta == "mover":
            return self._mover_base
        if self._grip is not None:
            return self._grip[2]
        if self._ferramenta == "polilinha" and self.pontos and not self.fechado:
            return self.pontos[-1]
        return None

    def _vertices_snap(self) -> list[Ponto]:
        verts: list[Ponto] = []
        for dados in self._camadas.values():
            verts.extend(dados["pontos"])
        return verts

    def _segmentos_snap(self) -> list[tuple[Ponto, Ponto]]:
        segs: list[tuple[Ponto, Ponto]] = []
        for dados in self._camadas.values():
            segs.extend(_pares(dados["pontos"], fechado=bool(dados["fechado"])))
        return segs

    def _resolver(self, sx: float, sy: float) -> ResultadoSnap:
        cursor = self._tela_para_mundo(sx, sy)
        return resolver_snap(
            cursor,
            origem=self._origem_atual(),
            vertices=self._vertices_snap(),
            segmentos=self._segmentos_snap(),
            config=self._config_snap(),
            abertura=self._abertura_m(),
            abertura_guia=self._abertura_guia_m(),
            pode_fechar=(
                self._ferramenta == "polilinha"
                and len(self.pontos) >= 3
                and not self.fechado
            ),
            ponto_fechamento=self.pontos[0] if self.pontos else None,
        )

    def _ativar_camada(self, camada: str):
        if camada == "paredes":
            if self._eh_parede(self.camada_ativa):
                self._atualizar_chips_camada()
                return
            self._cancelar_comandos()
            if self._ferramenta in ("mover", "retangulo"):
                self._ferramenta = "selecao"
            self._nova_parede()
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._avisar_resultado()
            self._set_status(self._msg_inicio())
            return
        if camada not in self._camadas or camada == self.camada_ativa:
            self._atualizar_chips_camada()
            return
        self._cancelar_comandos()
        if self._ferramenta in ("mover", "retangulo"):
            self._ferramenta = "selecao"
        self.camada_ativa = camada
        self._remover_paredes_vazias()
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(self._msg_inicio())

    def _atualizar_chips_camada(self):
        for chave, (chip, cor) in self._chips_camada.items():
            ativo = chave == self.camada_ativa or (
                chave == "paredes" and self._eh_parede(self.camada_ativa)
            )
            chip.config(
                bg=cor if ativo else self._cores.fundo_cartao_off,
                fg="#ffffff" if ativo else self._cores.texto_suave,
            )

    def _usar_offset(self, modo: str):
        para_paredes = self._eh_parede(self.camada_ativa)
        if para_paredes:
            if not self.tem_desenho():
                self._set_status("Desenhe alguma linha antes de usar Offset.")
                return
        elif len(self._camadas["externa"]["pontos"]) < 2:
            self._set_status("Desenhe e complete a Externa antes de usar Offset.")
            return
        self._cancelar_comandos()
        self._selecao.clear()
        if para_paredes:
            # Na camada Paredes o resultado vira uma parede nova (não o Hall).
            self._nova_parede()
        alvo = self.camada_ativa if para_paredes else "hall"
        self._offset_hall_backup = {
            "camada": alvo,
            "pontos": list(self._camadas[alvo]["pontos"]),
            "fechado": bool(self._camadas[alvo]["fechado"]),
            "estado": self._estado(),
        }
        self._ferramenta = f"offset_{modo}"
        self._offset_modo = modo
        self._offset_fase = "parede"
        self._buffer = ""
        self._canto_ret = None
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._set_status(
            f"Offset ({'retângulo' if modo == 'retangulo' else 'lado'}): "
            + ("clique uma linha." if para_paredes else "clique uma parede da EXTERNA.")
        )

    def _offset_para_paredes(self) -> bool:
        backup = self._offset_hall_backup
        return bool(backup) and self._eh_parede(backup.get("camada"))

    def _offset_alvo(self) -> str:
        backup = self._offset_hall_backup
        return (backup or {}).get("camada", "hall")

    def _segmentos_offset(self) -> list[tuple[Ponto, Ponto]]:
        """Linhas que podem servir de base (e de limite) para o Offset."""
        if not self._offset_para_paredes():
            return self._segmentos_externa()
        alvo = self._offset_alvo()
        segs: list[tuple[Ponto, Ponto]] = []
        for nome, dados in self._camadas.items():
            if nome in ("hall", alvo):
                continue
            segs.extend(_pares(dados["pontos"], fechado=bool(dados["fechado"])))
        return segs

    def _segmentos_externa(self) -> list[tuple[Ponto, Ponto]]:
        dados = self._camadas["externa"]
        return _pares(dados["pontos"], fechado=bool(dados["fechado"]))

    def _geometria_offset_atual(
        self, *, distancia: float | None = None, comprimento: float | None = None
    ):
        if self._offset_seg is None:
            return None
        a, b = self._offset_seg
        dist = self._offset_dist if distancia is None else distancia
        comp = self._offset_comp if comprimento is None else comprimento
        lado = self._offset_lado
        if dist is None or dist <= 0 or comp is None or comp <= 0 or lado is None:
            return None
        if self._offset_modo == "retangulo":
            pts = list(offset_retangulo_comprimento(a, b, dist, lado, comp))
            if self._offset_para_paredes():
                # Paredes: um "U" encostado na linha base (o 4º lado já existe).
                return [pts[1], pts[2], pts[3], pts[0]]
            return pts
        a2, b2 = offset_segmento_comprimento(a, b, dist, lado, comp)
        return [a2, b2]

    def _atualizar_rascunho_offset(self):
        pts = self._geometria_offset_atual()
        if pts is None:
            return
        self.camada_ativa = self._offset_alvo()
        self.pontos = pts
        self.fechado = (
            self._offset_modo == "retangulo"
            and len(pts) >= 3
            and not self._offset_para_paredes()
        )
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()

    def _confirmar_distancia_offset(self, metros: float, cursor: Ponto | None = None):
        if self._offset_seg is None or metros <= 0:
            return
        a, b = self._offset_seg
        ref = cursor or self._tela_para_mundo(*self._cursor_tela)
        self._offset_lado = lado_do_ponto(ref, a, b)
        self._offset_dist = metros
        if self._offset_para_paredes() and self._offset_modo == "segmento":
            self._criar_parede_offset()
            return
        self._offset_comp = max(0.1, distancia(a, b))
        self._offset_fase = "comprimento"
        self._buffer = ""
        self._atualizar_rascunho_offset()
        self._set_status(
            "Distância ok. Agora o COMPRIMENTO da parede: digite (m) e Enter, "
            "arraste o mouse ou clique para confirmar."
        )

    def _parede_offset_preview(self, a: Ponto, b: Ponto, dist: float, lado: float):
        """Parede paralela que vai de uma linha à outra."""
        a2, b2 = offset_segmento(a, b, dist, lado)
        return estender_ate_linhas(a2, b2, self._segmentos_offset())

    def _criar_parede_offset(self):
        a, b = self._offset_seg
        p, q = self._parede_offset_preview(a, b, self._offset_dist, self._offset_lado)
        alvo = self._offset_alvo()
        self._registrar(self._offset_hall_backup["estado"])
        self._camadas[alvo] = {"pontos": [p, q], "fechado": False}
        modo = self._offset_modo
        self._limpar_estado_offset(restaurar_hall=False)
        self._buffer = ""
        self._nova_parede()
        self._avisar_resultado()
        # Continua no Offset, como no AutoCAD: dá para fazer várias seguidas.
        self._usar_offset(modo)
        self._set_status(
            f"Parede criada ({formatar_decimal_br(distancia(p, q), 2)} m). "
            "Clique outra linha para repetir ou Esc para sair."
        )

    def _confirmar_comprimento_offset(self, comprimento: float | None = None):
        if self._offset_fase != "comprimento":
            return
        if comprimento is not None:
            if comprimento <= 0:
                self._set_status("Informe um comprimento maior que zero.")
                return
            self._offset_comp = comprimento
        if self._offset_comp is None or self._offset_comp <= 0:
            self._set_status("Defina o comprimento (digite ou arraste).")
            return
        self._atualizar_rascunho_offset()
        modo = self._offset_modo
        if self._offset_hall_backup is not None:
            self._registrar(self._offset_hall_backup["estado"])
        para_paredes = self._offset_para_paredes()
        self._limpar_estado_offset(restaurar_hall=False)
        self._ferramenta = "selecao" if modo == "retangulo" else "polilinha"
        self._buffer = ""
        if para_paredes:
            self._ferramenta = "selecao"
            self._nova_parede()
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._avisar_resultado()
            self._set_status("Paredes criadas. Ctrl+Z desfaz.")
            return
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        if modo == "retangulo":
            self._set_status(
                "Hall retangular criado. Limpe o Hall para refazer ou continue editando."
            )
        else:
            self._set_status(
                "Parede do hall criada com o comprimento definido. "
                "Continue a polilinha ou Complete."
            )

    def _ao_configurar(self, event):
        if event.widget is not self.canvas or event.width < 20:
            return
        if self._enquadrar_pendente and event.width >= 80 and event.height >= 80:
            self._concluir_enquadramento()
            return
        if not self._vista_ok:
            self._ox = 72.0
            self._oy = event.height - 48.0
            self._vista_ok = True
        self._redesenhar_estatico()
        self._atualizar_volante()

    def _ao_clique(self, event):
        self.canvas.focus_set()
        if self._espaco:
            self._ao_pan_inicio(event)
            return
        if self._ferramenta.startswith("offset"):
            cursor = self._tela_para_mundo(event.x, event.y)
            if self._offset_fase == "comprimento":
                if self._buffer:
                    try:
                        self._confirmar_comprimento_offset(
                            parse_decimal_br(self._buffer)
                        )
                    except ValueError:
                        self._set_status("Comprimento inválido.")
                    return
                self._offset_comp = comprimento_ao_longo(
                    self._offset_seg[0], self._offset_seg[1], cursor
                )
                self._confirmar_comprimento_offset()
                return
            achado = segmento_mais_proximo(
                cursor,
                self._segmentos_offset(),
                max_dist=max(0.8, self._abertura_m() * 3),
            )
            if achado is None:
                self._set_status(
                    "Clique mais perto de uma linha."
                    if self._offset_para_paredes()
                    else "Clique mais perto de uma parede da Externa."
                )
                return
            _i, a, b, _d = achado
            self._offset_seg = (a, b)
            self._offset_fase = "distancia"
            self._ultimo_snap = ResultadoSnap(cursor, "livre")
            self._atualizar_volante()
            self._set_status(
                "Parede selecionada. Digite a DISTÂNCIA VAZIA (m) e Enter "
                "(o lado segue o cursor)."
            )
            return
        if self._ferramenta == "porta":
            self._cursor_tela = (event.x, event.y)
            self._calcular_previa_porta()
            self._colocar_porta()
            return
        if self._ferramenta == "selecao":
            self._clique_selecao(event)
            return
        if self._ferramenta == "mover":
            self._clique_mover(event)
            return
        if self.fechado and self._eh_parede(self.camada_ativa):
            self._nova_parede()
        if self.fechado:
            self._set_status(
                "Polígono desta camada completo. Limpar, Desfazer ou troque de camada."
            )
            return
        snap = self._resolver(event.x, event.y)
        self._ultimo_snap = snap
        if self._ferramenta == "retangulo":
            self._clique_retangulo(snap.ponto)
            return
        self._clique_polilinha(snap)

    # ------------------------------------------------------------------
    # Portas e espessura por parede
    # ------------------------------------------------------------------

    def _linhas_com_chave(self) -> list[tuple[str, int, Ponto, Ponto]]:
        """(camada, índice, a, b) de cada lado da Externa e das paredes internas."""
        saida = []
        for nome in ["externa"] + self._chaves_paredes():
            dados = self._camadas[nome]
            pts = dados["pontos"]
            n = len(pts)
            for i in indices_segmentos(n, bool(dados["fechado"])):
                ia, ib = extremos_segmento(n, i)
                saida.append((nome, i, pts[ia], pts[ib]))
        return saida

    def _linha_da_porta(self, porta: Porta) -> tuple[str, int, Ponto, Ponto] | None:
        for nome, i, a, b in self._linhas_com_chave():
            if _no_segmento(porta.dobradica, a, b) and _no_segmento(porta.batente, a, b):
                return nome, i, a, b
        return None

    def _espessura_da_linha(self, nome: str) -> float:
        if nome == "externa":
            return self.espessura_externa
        return self.espessura_parede(nome)

    def iniciar_porta(self):
        if not self._com_paredes:
            return
        self._cancelar_comandos()
        self._selecao.clear()
        self._porta_sel = None
        if self._eh_parede(self.camada_ativa) and self.pontos and not self.fechado:
            self._nova_parede()
        self._ferramenta = "porta"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._set_status(
            "Porta: aponte uma parede e clique, ou digite a distância até o canto verde "
            "e Enter. Esc sai."
        )

    def _calcular_previa_porta(self) -> None:
        """Porta que seria colocada no cursor (ou na distância digitada)."""
        self._porta_previa = None
        self._porta_ref = None
        cursor = self._tela_para_mundo(*self._cursor_tela)
        linhas = self._linhas_com_chave()
        achado = segmento_mais_proximo(
            cursor,
            [(a, b) for _n, _i, a, b in linhas],
            max_dist=max(0.3, _TOL_LINHA_PX * 2 / self._zoom),
        )
        if achado is None:
            return
        i, a, b, _d = achado
        nome = linhas[i][0]
        u = _unitario(a, b)
        p = ponto_no_segmento(cursor, a, b)
        t_cursor = (p.x - a.x) * u.x + (p.y - a.y) * u.y
        trecho = self._trecho_livre(nome, linhas[i][1], a, b, t_cursor)
        if trecho is None:
            return  # cursor em cima do encontro com outra parede
        livre_de, livre_ate = trecho
        if livre_ate - livre_de < LARGURA_MINIMA_M:
            return
        comodos = self.comodos()
        largura = min(
            largura_padrao(comodos, _andar(p, u, -0.01), _andar(p, u, 0.01)),
            livre_ate - livre_de,
        )
        # Referência: a face da parede mais perto do cursor (o "canto" de verdade,
        # já descontando a espessura de quem chega nesta parede).
        if t_cursor - livre_de <= livre_ate - t_cursor:
            t_ref, sinal = livre_de, 1.0
        else:
            t_ref, sinal = livre_ate, -1.0
        if self._buffer:
            try:
                ate_vao = parse_decimal_br(self._buffer)
            except ValueError:
                return
        else:
            # Centro do vão no cursor, com o começo arredondado a cada 5 cm.
            ate_vao = max(0.0, round((abs(t_cursor - t_ref) - largura / 2) / 0.05) * 0.05)
        t_perto = t_ref + sinal * ate_vao
        t_longe = t_perto + sinal * largura
        deslocar = 0.0
        if max(t_perto, t_longe) > livre_ate + 1e-9:
            deslocar = livre_ate - max(t_perto, t_longe)
        elif min(t_perto, t_longe) < livre_de - 1e-9:
            deslocar = livre_de - min(t_perto, t_longe)
        if self._buffer and abs(deslocar) > 1e-6:
            return  # a distância digitada não cabe neste trecho da parede
        perto = _andar(a, u, t_perto + deslocar)
        longe = _andar(a, u, t_longe + deslocar)
        self._porta_ref = _andar(a, u, t_ref)
        self._porta_previa = porta_automatica(comodos, perto, longe)

    def _trecho_livre(
        self, nome: str, indice: int, a: Ponto, b: Ponto, t_cursor: float
    ) -> tuple[float, float] | None:
        """Trecho da linha a→b (em metros a partir de a) sem outra parede no caminho.

        Onde outra parede encosta ou cruza, a massa dela ocupa um pedaço desta
        linha: a parede externa avança a espessura inteira para dentro; uma
        parede interna, metade para cada lado do eixo.
        """
        comprimento = distancia(a, b)
        ocupados = []
        for outro, j, c, d in self._linhas_com_chave():
            if outro == nome and j == indice:
                continue
            cruzamento = _cruzamento(a, b, c, d)
            if cruzamento is None:
                continue
            t, seno = cruzamento
            espessura = self._espessura_da_linha(outro)
            meia = espessura if outro == "externa" else espessura / 2
            if meia <= 0:
                continue
            meia /= seno  # parede chegando torta ocupa mais
            ocupados.append((t - meia, t + meia))
        if any(de < t_cursor < ate for de, ate in ocupados):
            return None
        livre_de = max([0.0] + [ate for de, ate in ocupados if ate <= t_cursor])
        livre_ate = min([comprimento] + [de for de, ate in ocupados if de >= t_cursor])
        return livre_de, livre_ate

    def _colocar_porta(self) -> None:
        porta = self._porta_previa
        if porta is None:
            self._set_status(
                "A porta não cabe aí. Aponte outra parede ou digite outra distância."
                if self._buffer
                else "Aponte uma parede para colocar a porta."
            )
            return
        if any(_portas_se_cruzam(porta, outra) for outra in self._portas):
            self._set_status("Já existe uma porta neste lugar.")
            return
        self._registrar()
        self._portas.append(porta)
        self._buffer = ""
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(
            f"Porta de {formatar_decimal_br(porta.largura_m, 2)} m colocada. "
            "Clique em outra parede ou Esc para sair."
        )

    def _porta_em(self, sx: float, sy: float) -> int | None:
        """Índice da porta sob o cursor (vão, folha ou área do giro)."""
        c = self._tela_para_mundo(sx, sy)
        tol = _TOL_LINHA_PX / self._zoom
        for indice in range(len(self._portas) - 1, -1, -1):
            porta = self._portas[indice]
            d, b, f = porta.dobradica, porta.batente, folha_aberta(porta)
            if distancia(c, ponto_no_segmento(c, d, b)) <= tol:
                return indice
            if distancia(c, ponto_no_segmento(c, d, f)) <= tol:
                return indice
            vx, vy = c.x - d.x, c.y - d.y
            dentro_do_giro = (
                math.hypot(vx, vy) <= porta.largura_m
                and vx * (b.x - d.x) + vy * (b.y - d.y) >= 0
                and vx * (f.x - d.x) + vy * (f.y - d.y) >= 0
            )
            if dentro_do_giro:
                return indice
        return None

    def _selecionar_porta(self, indice: int | None) -> None:
        self._porta_sel = indice
        if indice is not None:
            self._selecao.clear()
        self._redesenhar_estatico()
        self._atualizar_volante()
        if indice is not None:
            porta = self._portas[indice]
            self._set_status(
                f"Porta de {formatar_decimal_br(porta.largura_m, 2)} m. Clique duas vezes para "
                "mudar a largura; botão direito para mais opções; Delete apaga."
            )

    def _trocar_porta(self, indice: int, nova: Porta, mensagem: str) -> None:
        if not 0 <= indice < len(self._portas) or nova == self._portas[indice]:
            return
        self._registrar()
        self._portas[indice] = nova
        self._porta_sel = indice
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(mensagem)

    def apagar_porta(self, indice: int) -> None:
        if not 0 <= indice < len(self._portas):
            return
        self._registrar()
        del self._portas[indice]
        self._porta_sel = None
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status("Porta apagada. Ctrl+Z desfaz.")

    def _portas_nas_linhas(self, linhas: set[tuple[str, int]]) -> list[int]:
        """Portas que estão em alguma das linhas (camada, índice) indicadas."""
        saida = []
        for indice, porta in enumerate(self._portas):
            linha = self._linha_da_porta(porta)
            if linha is not None and (linha[0], linha[1]) in linhas:
                saida.append(indice)
        return saida

    def _portas_das_camadas(self, nomes: set[str]) -> list[int]:
        saida = []
        for indice, porta in enumerate(self._portas):
            linha = self._linha_da_porta(porta)
            if linha is not None and linha[0] in nomes:
                saida.append(indice)
        return saida

    def _abrir_editor_largura(self, indice: int) -> None:
        porta = self._portas[indice]
        meio = Ponto(
            (porta.dobradica.x + porta.batente.x) / 2, (porta.dobradica.y + porta.batente.y) / 2
        )

        def aplicar(texto: str) -> None:
            try:
                metros = parse_decimal_br(texto)
            except ValueError:
                self._set_status("Largura inválida.")
                return
            if metros < LARGURA_MINIMA_M:
                self._set_status(
                    f"A largura mínima é {formatar_decimal_br(LARGURA_MINIMA_M, 2)} m."
                )
                return
            nova = com_largura(self._portas[indice], metros)
            linha = self._linha_da_porta(self._portas[indice])
            if linha is not None and not _no_segmento(nova.batente, linha[2], linha[3]):
                nova = trocar_dobradica(
                    com_largura(trocar_dobradica(self._portas[indice]), metros)
                )
                if not _no_segmento(nova.dobradica, linha[2], linha[3]):
                    self._set_status("Com essa largura a porta não cabe nesta parede.")
                    return
            self._trocar_porta(
                indice, nova, f"Largura da porta: {formatar_decimal_br(metros, 2)} m. Ctrl+Z desfaz."
            )

        self._editor_numero(
            meio, formatar_decimal_br(porta.largura_m, 2), "porta", indice, aplicar,
            "Digite a largura da porta (m) e Enter. Esc cancela.",
        )

    def _abrir_editor_espessura_parede(self, chave: str, indice: int) -> None:
        a, b = self._extremos(chave, indice)
        meio = Ponto((a.x + b.x) / 2, (a.y + b.y) / 2)
        propria = self._camadas[chave].get("espessura")

        def aplicar(texto: str) -> None:
            texto = texto.strip()
            if not texto:
                self.definir_espessura_parede(chave, None)
                self._set_status("A parede voltou a usar a espessura geral das internas.")
                return
            try:
                cm = parse_decimal_br(texto)
            except ValueError:
                cm = -1
            if not 0 <= cm <= 100:
                self._set_status("Espessura inválida: use de 0 a 100 cm.")
                return
            self.definir_espessura_parede(chave, cm / 100.0)
            self._set_status(
                f"Esta parede agora tem {formatar_decimal_br(cm, 1)} cm. Ctrl+Z desfaz."
            )

        self._editor_numero(
            meio,
            "" if propria is None else formatar_decimal_br(propria * 100, 1),
            "espessura",
            indice,
            aplicar,
            "Espessura desta parede em cm e Enter. Vazio volta para a espessura geral.",
        )

    def _editor_numero(self, onde: Ponto, valor: str, tipo: str, indice: int, aplicar, dica: str):
        """Campo pequeno sobre o desenho (mesmo visual do editor de cota)."""
        self._fechar_editor_cota()
        sx, sy = self._mundo_para_tela(onde.x, onde.y)
        var = tk.StringVar(value=valor)
        entrada = tk.Entry(
            self.canvas, textvariable=var, width=7, justify="center",
            font=("Segoe UI", 9, "bold"), relief="solid", bd=1,
        )
        item = self.canvas.create_window(sx, sy - 14, window=entrada)
        self._editor_cota = (entrada, item, tipo, indice)

        def confirmar(_e=None):
            texto = var.get()
            self._fechar_editor_cota()
            aplicar(texto)
            return "break"

        def cancelar(_e=None):
            self._fechar_editor_cota()
            self._set_status("")
            return "break"

        entrada.bind("<Return>", confirmar)
        entrada.bind("<KP_Enter>", confirmar)
        entrada.bind("<Escape>", cancelar)
        entrada.bind("<FocusOut>", lambda _e: self._fechar_editor_cota())
        entrada.focus_set()
        entrada.select_range(0, "end")
        self._set_status(dica)

    def _menu_contexto(self, event) -> bool:
        """Botão direito sem comando ativo: opções da porta ou da parede sob o cursor."""
        if not self._com_paredes:
            return False
        menu = tk.Menu(self.canvas, tearoff=0)
        indice = self._porta_em(event.x, event.y)
        if indice is not None:
            self._selecionar_porta(indice)
            porta = self._portas[indice]
            menu.add_command(
                label="Trocar o lado da dobradiça",
                command=lambda: self._trocar_porta(
                    indice, trocar_dobradica(porta), "Dobradiça trocada de lado. Ctrl+Z desfaz."
                ),
            )
            menu.add_command(
                label="Abrir para o outro lado",
                command=lambda: self._trocar_porta(
                    indice, trocar_sentido(porta), "A porta agora abre para o outro lado. Ctrl+Z desfaz."
                ),
            )
            menu.add_command(
                label="Mudar a largura…", command=lambda: self._abrir_editor_largura(indice)
            )
            menu.add_separator()
            menu.add_command(label="Apagar porta", command=lambda: self.apagar_porta(indice))
        else:
            linha = self._linha_em(event.x, event.y)
            if linha is None or not (linha[0] == "externa" or self._eh_parede(linha[0])):
                return False
            chave, i = linha
            if self._eh_parede(chave):
                menu.add_command(
                    label="Espessura desta parede…",
                    command=lambda: self._abrir_editor_espessura_parede(chave, i),
                )
                if self._camadas[chave].get("espessura") is not None:
                    menu.add_command(
                        label="Usar a espessura geral",
                        command=lambda: self.definir_espessura_parede(chave, None),
                    )
                menu.add_separator()
            menu.add_command(label="Colocar porta", command=self.iniciar_porta)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return True

    def _desenhar_massa_paredes(self):
        """Faixa clara com a espessura real de cada parede (só para ver)."""
        if not self._com_paredes:
            return
        c = self.canvas

        def faixa(a: Ponto, b: Ponto, n: Ponto, de: float, ate: float):
            pts = (_andar(a, n, de), _andar(b, n, de), _andar(b, n, ate), _andar(a, n, ate))
            coords = []
            for p in pts:
                coords.extend(self._mundo_para_tela(p.x, p.y))
            c.create_polygon(*coords, fill=COR_MASSA_PAREDE, outline="", tags="estatico")

        externa = self._camadas["externa"]
        t = self.espessura_externa
        if t > 0 and externa["fechado"] and len(externa["pontos"]) >= 3:
            pts = externa["pontos"]
            para_dentro = 1.0 if _area_com_sinal(pts) > 0 else -1.0
            for a, b in _pares(pts, fechado=True):
                n = normal_esquerda(a, b)
                faixa(a, b, Ponto(n.x * para_dentro, n.y * para_dentro), 0.0, t)
        for chave in self._chaves_paredes():
            dados = self._camadas[chave]
            t = self.espessura_parede(chave)
            if t <= 0:
                continue
            for a, b in _pares(dados["pontos"], fechado=bool(dados["fechado"])):
                faixa(a, b, normal_esquerda(a, b), -t / 2, t / 2)
            pts = dados["pontos"]
            externa_segs = _pares(externa["pontos"], fechado=bool(externa["fechado"]))
            outras = [
                seg
                for k in self._chaves_paredes()
                if k != chave
                for seg in _pares(self._camadas[k]["pontos"], fechado=bool(self._camadas[k]["fechado"]))
            ]
            for posicao, p in enumerate(pts):
                # Encontro de paredes (dobra ou ponta em outra parede): preenche o
                # canto. Na linha Externa não, para a massa não vazar para fora.
                if any(_no_segmento(p, c, d) for c, d in externa_segs):
                    continue
                dobra = dados["fechado"] or 0 < posicao < len(pts) - 1
                if not dobra and not any(_no_segmento(p, c, d) for c, d in outras):
                    continue
                x1, y1 = self._mundo_para_tela(p.x - t / 2, p.y - t / 2)
                x2, y2 = self._mundo_para_tela(p.x + t / 2, p.y + t / 2)
                c.create_rectangle(x1, y1, x2, y2, fill=COR_MASSA_PAREDE, outline="", tags="estatico")

    def _desenhar_portas(self):
        for indice, porta in enumerate(self._portas):
            linha = self._linha_da_porta(porta)
            if linha is None:
                cor = COR_PORTA_SOLTA
            elif indice == self._porta_sel:
                cor = COR_SELECAO
            else:
                cor = COR_PORTA
            self._desenhar_porta(porta, linha, cor, "estatico")

    def _desenhar_porta(self, porta: Porta, linha, cor: str, tag: str, tracejado: bool = False):
        """Vão na parede, batentes, folha aberta a 90° e o arco do giro."""
        c = self.canvas
        d, b = porta.dobradica, porta.batente
        folha = folha_aberta(porta)
        lado = _unitario(d, folha)  # para onde a porta abre
        n = normal_esquerda(d, b)
        # de/ate: onde a massa da parede começa e termina, medido ao longo de n.
        # desloc: da linha até a face da parede do lado em que a porta abre.
        if linha is None:
            de, ate, desloc = 0.0, 0.0, 0.0
        elif linha[0] == "externa":
            # A linha Externa é a face de fora; a parede fica toda para dentro.
            t = self.espessura_externa
            # "Dentro" vem do sentido do lado da Externa, não do sentido da porta
            # (dobradiça → batente), que pode ser o contrário.
            sinal = 1.0 if _area_com_sinal(self._camadas["externa"]["pontos"]) > 0 else -1.0
            m = normal_esquerda(linha[2], linha[3])
            dentro = Ponto(m.x * sinal, m.y * sinal)
            para_dentro = 1.0 if n.x * dentro.x + n.y * dentro.y > 0 else -1.0
            de, ate = sorted((0.0, t * para_dentro))
            abre_para_dentro = lado.x * dentro.x + lado.y * dentro.y > 0
            desloc = t if abre_para_dentro else 0.0
        else:
            t = self._espessura_da_linha(linha[0])
            de, ate, desloc = -t / 2, t / 2, t / 2
        if linha is not None:
            # Abre o vão: apaga a linha e a massa da parede entre os batentes.
            margem = 2 / self._zoom
            if ate - de > 1e-9:
                pts = (_andar(d, n, de - margem), _andar(b, n, de - margem),
                       _andar(b, n, ate + margem), _andar(d, n, ate + margem))
                coords = []
                for p in pts:
                    coords.extend(self._mundo_para_tela(p.x, p.y))
                c.create_polygon(*coords, fill=FUNDO_CANVAS, outline="", tags=tag)
            x1, y1 = self._mundo_para_tela(d.x, d.y)
            x2, y2 = self._mundo_para_tela(b.x, b.y)
            c.create_line(x1, y1, x2, y2, fill=FUNDO_CANVAS, width=5, tags=tag)
        meia_px = max(ate - de, 8 / self._zoom)
        centro = (de + ate) / 2
        for p in (d, b):
            j1 = _andar(p, n, centro - meia_px / 2)
            j2 = _andar(p, n, centro + meia_px / 2)
            self._linha_tela(j1, j2, COR_PAREDE, 2, tag)
        # Folha e arco partem da face da parede do lado em que a porta abre.
        giro = _andar(d, lado, desloc)
        ponta = _andar(folha, lado, desloc)
        fechada = _andar(b, lado, desloc)
        extra = {"dash": (4, 3)} if tracejado else {}
        self._linha_tela(giro, ponta, cor, 2, tag, **extra)
        gx, gy = self._mundo_para_tela(giro.x, giro.y)
        r = porta.largura_m * self._zoom
        inicio = _angulo_tela(gx, gy, *self._mundo_para_tela(fechada.x, fechada.y))
        fim = _angulo_tela(gx, gy, *self._mundo_para_tela(ponta.x, ponta.y))
        extensao = (fim - inicio + 180) % 360 - 180
        c.create_arc(
            gx - r, gy - r, gx + r, gy + r, start=inicio, extent=extensao,
            style="arc", outline=cor, width=1, tags=tag, **extra,
        )

    def _volante_porta(self):
        """Prévia da porta no cursor, com a distância até o canto de referência."""
        self._calcular_previa_porta()
        porta, ref = self._porta_previa, self._porta_ref
        if porta is not None:
            linha = self._linha_da_porta(porta)
            self._desenhar_porta(porta, linha, "#f9a825", "volante", tracejado=True)
            perto = min((porta.dobradica, porta.batente), key=lambda p: distancia(p, ref))
            x1, y1 = self._mundo_para_tela(ref.x, ref.y)
            x2, y2 = self._mundo_para_tela(perto.x, perto.y)
            c = self.canvas
            c.create_rectangle(x1 - 4, y1 - 4, x1 + 4, y1 + 4, outline="#43a047", width=2, tags="volante")
            if distancia(ref, perto) > 1e-6:
                c.create_line(x1, y1, x2, y2, fill="#43a047", width=2, dash=(6, 4), tags="volante")
            texto = (
                f"{self._buffer} m  (Enter coloca)"
                if self._buffer
                else f"{formatar_decimal_br(distancia(ref, perto), 2)} m do canto"
            )
            c.create_text(
                (x1 + x2) / 2, (y1 + y2) / 2 - 14, text=texto, fill="#2e7d32",
                font=("Segoe UI", 9, "bold"), tags="volante",
            )
        live = self._texto_live(None)
        if live:
            self._status.config(text=live)

    def _sair_da_porta(self):
        self._buffer = ""
        self._porta_previa = None
        self._porta_ref = None
        self._ferramenta = "selecao"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._set_status("")

    def _portas_movidas(self, destino: Ponto) -> list[Porta]:
        """Portas cuja parede foi movida inteira vão junto com ela."""
        base = self._mover_base
        dx, dy = destino.x - base.x, destino.y - base.y
        movidos = vertices_da_selecao(self._camadas, self._selecao)
        saida = []
        for porta in self._portas:
            linha = self._linha_da_porta(porta)
            if linha is not None:
                nome, i = linha[0], linha[1]
                ia, ib = extremos_segmento(len(self._camadas[nome]["pontos"]), i)
                if (nome, ia) in movidos and (nome, ib) in movidos:
                    porta = Porta(
                        Ponto(porta.dobradica.x + dx, porta.dobradica.y + dy),
                        Ponto(porta.batente.x + dx, porta.batente.y + dy),
                        porta.abre_para_esquerda,
                    )
            saida.append(porta)
        return saida

    def _linha_tela(self, a: Ponto, b: Ponto, cor: str, largura: int, tag: str, **kwargs):
        x1, y1 = self._mundo_para_tela(a.x, a.y)
        x2, y2 = self._mundo_para_tela(b.x, b.y)
        self.canvas.create_line(x1, y1, x2, y2, fill=cor, width=largura, tags=tag, **kwargs)

    # ------------------------------------------------------------------
    # Seleção (estado sem comando), grips, mover, apagar e cotas
    # ------------------------------------------------------------------

    def _linha_em(self, sx: float, sy: float, tol_px: float = _TOL_LINHA_PX):
        """Linha (camada, índice) mais próxima do ponto de tela, ou None."""
        cursor = self._tela_para_mundo(sx, sy)
        melhor = None
        for nome, dados in self._camadas.items():
            pts = dados["pontos"]
            n = len(pts)
            for i in indices_segmentos(n, bool(dados["fechado"])):
                ia, ib = extremos_segmento(n, i)
                pe = ponto_no_segmento(cursor, pts[ia], pts[ib])
                d = distancia(cursor, pe) * self._zoom
                if d <= tol_px and (melhor is None or d < melhor[0]):
                    melhor = (d, (nome, i))
        return melhor[1] if melhor else None

    def _grips(self) -> set[tuple[str, int]]:
        return vertices_da_selecao(self._camadas, self._selecao)

    def _grip_em(self, sx: float, sy: float):
        for nome, idx in self._grips():
            p = self._camadas[nome]["pontos"][idx]
            gx, gy = self._mundo_para_tela(p.x, p.y)
            if abs(gx - sx) <= _TOL_GRIP_PX and abs(gy - sy) <= _TOL_GRIP_PX:
                return nome, idx
        return None

    def _clique_selecao(self, event):
        self._press_xy = (event.x, event.y)
        shift = bool(event.state & 0x0001)
        if self._grip is not None:
            self._soltar_grip(self._resolver(event.x, event.y).ponto)
            return
        if self._janela_sel is not None:
            self._janela_sel[2], self._janela_sel[3] = event.x, event.y
            self._concluir_janela(shift)
            return
        grip = self._grip_em(event.x, event.y)
        if grip is not None:
            nome, idx = grip
            self._grip = (nome, idx, self._camadas[nome]["pontos"][idx])
            self._grip_por_arraste = False
            self._ultimo_snap = self._resolver(event.x, event.y)
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status(
                "Grip ativo: clique o novo lugar do vértice ou digite a distância (m) e Enter. "
                "Esc cancela."
            )
            return
        porta = self._porta_em(event.x, event.y) if not shift else None
        if porta is not None:
            self._selecionar_porta(porta)
            return
        self._porta_sel = None
        linha = self._linha_em(event.x, event.y)
        if linha is not None:
            if shift:
                if linha in self._selecao:
                    self._selecao.discard(linha)
                else:
                    self._selecao.add(linha)
            else:
                self._selecao = {linha}
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._status_selecao()
            return
        self._janela_sel = [event.x, event.y, event.x, event.y]
        self._janela_por_arraste = False
        self._atualizar_volante()

    def _concluir_janela(self, com_shift: bool):
        sx0, sy0, sx1, sy1 = self._janela_sel
        self._janela_sel = None
        self._porta_sel = None
        self._janela_por_arraste = False
        if abs(sx1 - sx0) < 2 and abs(sy1 - sy0) < 2:
            if not com_shift:
                self._selecao.clear()
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._status_selecao()
            return
        achadas = selecionar_por_retangulo(
            self._camadas,
            self._tela_para_mundo(sx0, sy0),
            self._tela_para_mundo(sx1, sy1),
            cruzamento=sx1 < sx0,
        )
        if com_shift:
            self._selecao |= achadas
        else:
            self._selecao = set(achadas)
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._status_selecao()

    def _status_selecao(self):
        n = len(self._selecao)
        if not n:
            self._set_status(self._msg_inicio())
            return
        total = sum(
            distancia(*self._extremos(nome, i)) for nome, i in self._selecao
        )
        self._set_status(
            f"{n} linha(s) · {formatar_decimal_br(total, 2)} m"
        )

    def _extremos(self, nome: str, i: int) -> tuple[Ponto, Ponto]:
        pts = self._camadas[nome]["pontos"]
        ia, ib = extremos_segmento(len(pts), i)
        return pts[ia], pts[ib]

    def _soltar_grip(self, destino: Ponto):
        if self._grip is None:
            return
        nome, idx, original = self._grip
        self._grip = None
        self._grip_por_arraste = False
        self._buffer = ""
        if quase_iguais(destino, original):
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._status_selecao()
            return
        self._registrar()
        self._camadas = mover_vertices(
            self._camadas, [(nome, idx)], destino.x - original.x, destino.y - original.y
        )
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status("Vértice movido. Ctrl+Z desfaz.")

    def iniciar_mover(self):
        if self._ferramenta.startswith("offset") or self._ferramenta in (
            "polilinha",
            "retangulo",
        ):
            self._cancelar_comandos()
            self._ferramenta = "selecao"
        if not self._selecao:
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status(
                "Mover: primeiro selecione linhas (clique ou janela) e pressione M."
            )
            return
        self._grip = None
        self._janela_sel = None
        self._ferramenta = "mover"
        self._mover_base = None
        self._buffer = ""
        self.canvas.focus_set()
        self._atualizar_volante()
        self._set_status("Mover: clique o PONTO BASE (use o snap).")

    def _clique_mover(self, event):
        snap = self._resolver(event.x, event.y)
        self._ultimo_snap = snap
        if self._mover_base is None:
            self._mover_base = snap.ponto
            self._atualizar_volante()
            self._set_status(
                "Mover: clique o DESTINO ou digite a distância (m) e Enter "
                "(a direção segue o cursor)."
            )
            return
        self._aplicar_mover(snap.ponto)

    def _camadas_movidas(self, destino: Ponto):
        base = self._mover_base
        vertices = vertices_da_selecao(self._camadas, self._selecao)
        return mover_vertices(
            self._camadas, vertices, destino.x - base.x, destino.y - base.y
        )

    def _aplicar_mover(self, destino: Ponto):
        if self._mover_base is None:
            return
        if not quase_iguais(destino, self._mover_base):
            self._registrar()
            self._portas = self._portas_movidas(destino)
            self._camadas = self._camadas_movidas(destino)
            msg = "Linhas movidas. Ctrl+Z desfaz."
        else:
            msg = "Destino igual à base: nada foi movido."
        self._mover_base = None
        self._buffer = ""
        self._ferramenta = "selecao"
        self._selecao.clear()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(msg)

    def apagar_selecao(self):
        if self._ferramenta == "selecao" and self._porta_sel is not None:
            self.apagar_porta(self._porta_sel)
            return
        if self._ferramenta not in ("selecao",) or not self._selecao:
            self._set_status("Selecione linhas para apagar (clique ou janela).")
            return
        novas = copiar_camadas(self._camadas)
        for nome, dados in list(novas.items()):
            indices = [i for camada, i in self._selecao if camada == nome]
            if not indices:
                continue
            if self._eh_parede(nome):
                # Apagar o meio de uma parede deixa duas paredes.
                del novas[nome]
                for trecho in trechos_restantes(
                    dados["pontos"], bool(dados["fechado"]), indices
                ):
                    if len(trecho) >= 2:
                        novas[f"parede_{self._prox_parede}"] = {
                            "pontos": trecho,
                            "fechado": False,
                        }
                        self._prox_parede += 1
                continue
            resultado = apagar_segmentos(dados["pontos"], bool(dados["fechado"]), indices)
            if resultado is None:
                rotulo = self._nome_camada(nome)
                self._set_status(
                    f"{rotulo}: apagar essas linhas dividiria o desenho em partes. "
                    "Apague linhas vizinhas ou a camada inteira."
                )
                return
            dados["pontos"], dados["fechado"] = resultado
        sem_parede = set(self._portas_nas_linhas(set(self._selecao)))
        self._registrar()
        self._portas = [p for i, p in enumerate(self._portas) if i not in sem_parede]
        self._camadas = novas
        if self.camada_ativa not in self._camadas:
            self._nova_parede()
        n = len(self._selecao)
        self._selecao.clear()
        self._hover_linha = None
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(f"{n} linha(s) apagada(s). Ctrl+Z desfaz.")

    def _ao_duplo_clique(self, event):
        if self._ferramenta != "selecao" or self._espaco:
            return None
        self._janela_sel = None
        porta = self._porta_em(event.x, event.y)
        if porta is not None:
            self._abrir_editor_largura(porta)
            return "break"
        linha = self._linha_em(event.x, event.y, tol_px=_TOL_LINHA_PX + 6)
        if linha is None:
            indice = self._comodo_em(event.x, event.y)
            if indice is not None:
                self.abrir_editor_nome(indice)
            return "break"
        self._abrir_editor_cota(*linha)
        return "break"

    def abrir_editor_nome(self, indice: int):
        """Campo sobre o desenho para dar nome ao cômodo."""
        comodos = self.comodos()
        if not 0 <= indice < len(comodos):
            return
        self._fechar_editor_cota()
        comodo = comodos[indice]
        sx, sy = self._mundo_para_tela(comodo.rotulo.x, comodo.rotulo.y)
        var = tk.StringVar()
        entrada = criar_campo_nome_comodo(
            self.canvas, var, self.nomes_dos_outros_comodos(indice), comodo.nome,
            justify="center", font=("Segoe UI", 9, "bold"),
        )
        item = self.canvas.create_window(sx, sy - 7, window=entrada)
        self._editor_cota = (entrada, item, "comodo", indice)

        def aplicar(_e=None):
            texto = nome_do_campo(entrada)
            cancelar()
            self.renomear_comodo(indice, texto)
            return "break"

        def cancelar(_e=None):
            self._fechar_editor_cota()
            self._set_status("")
            return "break"

        def ao_sair(_e=None):
            entrada.after_idle(lambda: None if foco_no_campo_nome(entrada) else cancelar())

        entrada.bind("<Return>", aplicar)
        entrada.bind("<KP_Enter>", aplicar)
        entrada.bind("<<NomeEscolhido>>", aplicar)
        entrada.bind("<Escape>", cancelar)
        entrada.bind("<FocusOut>", ao_sair)
        entrada.focus_set()
        entrada.select_range(0, "end")
        self._set_status("Escolha na lista ou digite o nome e Enter. Vazio volta ao nome automático.")

    def _abrir_editor_cota(self, nome: str, indice: int):
        self._fechar_editor_cota()
        a, b = self._extremos(nome, indice)
        atual = distancia(a, b)
        xm, ym = self._mundo_para_tela((a.x + b.x) / 2, (a.y + b.y) / 2)
        var = tk.StringVar(value=formatar_decimal_br(atual, 2))
        entrada = tk.Entry(
            self.canvas,
            textvariable=var,
            width=9,
            justify="center",
            font=("Segoe UI", 9, "bold"),
            relief="solid",
            bd=1,
        )
        item = self.canvas.create_window(xm, ym - 14, window=entrada)
        self._editor_cota = (entrada, item, nome, indice)

        def aplicar(_e=None):
            texto = var.get()
            self._fechar_editor_cota()
            try:
                metros = parse_decimal_br(texto)
            except ValueError:
                self._set_status("Comprimento inválido.")
                return "break"
            self._aplicar_cota(nome, indice, metros)
            return "break"

        def cancelar(_e=None):
            self._fechar_editor_cota()
            self._set_status("Edição de cota cancelada.")
            return "break"

        entrada.bind("<Return>", aplicar)
        entrada.bind("<KP_Enter>", aplicar)
        entrada.bind("<Escape>", cancelar)
        entrada.bind("<FocusOut>", lambda _e: self._fechar_editor_cota())
        entrada.focus_set()
        entrada.select_range(0, "end")
        self._set_status(
            "Digite o novo comprimento (m) e Enter. A linha seguinte acompanha; Esc cancela."
        )

    def _fechar_editor_cota(self):
        editor = self._editor_cota
        self._editor_cota = None
        if editor is None:
            return
        entrada, item, _nome, _indice = editor
        try:
            self.canvas.delete(item)
            entrada.destroy()
            self.canvas.focus_set()
        except tk.TclError:
            pass

    def _aplicar_cota(self, nome: str, indice: int, metros: float):
        if metros <= 0:
            self._set_status("Informe um comprimento maior que zero.")
            return
        dados = self._camadas[nome]
        n = len(dados["pontos"])
        if indice not in indices_segmentos(n, bool(dados["fechado"])):
            return
        self._registrar()
        dados["pontos"] = ajustar_comprimento(
            dados["pontos"], bool(dados["fechado"]), indice, metros
        )
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(
            f"Linha ajustada para {formatar_decimal_br(metros, 2)} m. Ctrl+Z desfaz."
        )

    def _clique_polilinha(self, snap: ResultadoSnap):
        if (
            snap.tipo == "primeiro"
            and len(self.pontos) >= 3
            and quase_iguais(snap.ponto, self.pontos[0])
        ):
            self.fechar_poligono()
            return
        if self.pontos and quase_iguais(snap.ponto, self.pontos[-1]):
            return
        self._registrar()
        self.pontos.append(snap.ponto)
        self._buffer = ""
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        n = len(self.pontos)
        if n == 1:
            self._set_status("Próximo ponto. Digite a medida (m) e Enter, ou clique.")
        else:
            self._set_status("Continue, clique no primeiro ponto ou Completar.")

    def _clique_retangulo(self, ponto: Ponto):
        if self._canto_ret is None:
            self._canto_ret = ponto
            self.pontos = [ponto]
            self._set_status("Clique o canto oposto do retângulo.")
            self._redesenhar_estatico()
            self._atualizar_volante()
            return
        if quase_iguais(ponto, self._canto_ret):
            return
        anterior = self._estado()
        anterior["camadas"][self.camada_ativa] = {"pontos": [], "fechado": False}
        self._registrar(anterior)
        self.pontos = list(retangulo_eixos(self._canto_ret, ponto))
        self._canto_ret = None
        self.fechado = True
        self._buffer = ""
        self._ferramenta = "selecao"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status("Retângulo completo. Aplique a metragem ou limpe para outro desenho.")

    def _ao_mover(self, event):
        self._cursor_tela = (event.x, event.y)
        if self._pan is not None:
            self._ao_pan_move(event)
            return
        if self._ferramenta == "porta":
            self._atualizar_volante()
            return
        if self._ferramenta == "selecao" and self._grip is None:
            if self._janela_sel is not None:
                self._janela_sel[2], self._janela_sel[3] = event.x, event.y
            self._hover_linha = (
                None if self._janela_sel is not None else self._linha_em(event.x, event.y)
            )
            self._ultimo_snap = None
            self._atualizar_volante()
            return
        if (
            self._ferramenta.startswith("offset")
            and self._offset_fase == "comprimento"
            and self._offset_seg is not None
            and not self._buffer
        ):
            cursor = self._tela_para_mundo(event.x, event.y)
            self._offset_comp = comprimento_ao_longo(
                self._offset_seg[0], self._offset_seg[1], cursor
            )
            self._atualizar_rascunho_offset()
            return
        self._ultimo_snap = self._resolver(event.x, event.y)
        self._atualizar_volante()

    def _arrastou(self, event) -> bool:
        if self._press_xy is None:
            return False
        x0, y0 = self._press_xy
        return math.hypot(event.x - x0, event.y - y0) >= _ARRASTE_MIN_PX

    def _ao_arraste(self, event):
        if self._pan is not None or self._espaco:
            self._ao_pan_move(event)
            return
        if self._ferramenta != "selecao":
            self._ao_mover(event)
            return
        if self._grip is not None:
            if self._arrastou(event):
                self._grip_por_arraste = True
            self._cursor_tela = (event.x, event.y)
            self._ultimo_snap = self._resolver(event.x, event.y)
            self._atualizar_volante()
            return
        if self._janela_sel is not None:
            if self._arrastou(event):
                self._janela_por_arraste = True
            self._janela_sel[2], self._janela_sel[3] = event.x, event.y
            self._atualizar_volante()

    def _ao_soltar(self, event):
        if self._pan is not None:
            self._ao_pan_fim()
            return
        if self._ferramenta != "selecao":
            return
        if self._grip is not None and self._grip_por_arraste:
            self._soltar_grip(self._resolver(event.x, event.y).ponto)
        elif self._janela_sel is not None and self._janela_por_arraste:
            self._janela_sel[2], self._janela_sel[3] = event.x, event.y
            self._concluir_janela(bool(event.state & 0x0001))
        elif self._janela_sel is not None:
            self._janela_sel = None
            self._janela_por_arraste = False
            if not (event.state & 0x0001) and self._selecao:
                self._selecao.clear()
                self._redesenhar_estatico()
            self._atualizar_volante()
            self._status_selecao()
        self._press_xy = None

    def _ao_pan_inicio(self, event):
        self._pan = (event.x, event.y, self._ox, self._oy)
        self.canvas.config(cursor="fleur")
        return "break"

    def _ao_pan_move(self, event):
        if self._pan is None:
            return
        x0, y0, ox, oy = self._pan
        self._ox = ox + (event.x - x0)
        self._oy = oy + (event.y - y0)
        self._redesenhar_estatico()
        self._atualizar_volante()

    def _ao_pan_fim(self, _event=None):
        self._pan = None
        self.canvas.config(cursor="fleur" if self._espaco else "crosshair")

    def _ao_direito(self, event):
        self.canvas.focus_set()
        if self._ferramenta.startswith("offset"):
            self._cancelar_offset()
            return "break"
        if self._ferramenta == "porta":
            self._sair_da_porta()
            return "break"
        if self._ferramenta == "selecao" and self._grip is None and self._menu_contexto(event):
            return "break"
        if self._ferramenta in ("selecao", "mover"):
            return self._ao_escape()
        if self._ferramenta == "retangulo" and self._canto_ret is not None:
            self._canto_ret = None
            self.pontos.clear()
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status("Retângulo cancelado.")
            return "break"
        if self._eh_parede(self.camada_ativa) and self._ferramenta == "polilinha":
            self._terminar_parede(continuar=bool(self.pontos))
            return "break"
        if len(self.pontos) >= 3 and not self.fechado:
            self.fechar_poligono()
        elif self.pontos and not self.fechado:
            self._desfazer()
        return "break"

    def _ao_roda(self, event):
        fator = 1.12 if event.delta > 0 else 1 / 1.12
        self._zoom_em(event.x, event.y, fator)
        return "break"

    def _zoom_em(self, sx, sy, fator):
        mundo = self._tela_para_mundo(sx, sy)
        novo = min(_ZOOM_MAX, max(_ZOOM_MIN, self._zoom * fator))
        self._zoom = novo
        self._ox = sx - mundo.x * self._zoom
        self._oy = sy + mundo.y * self._zoom
        self._redesenhar_estatico()
        self._atualizar_volante()

    def _ancora_inicio(self, snap: ResultadoSnap | None) -> Ponto | None:
        """Ponto de referência para digitar a distância do 1º ponto.

        Guia: o vértice de onde a guia sai. Em cima de uma linha: o canto
        (ou encontro de paredes) mais próximo nessa linha.
        """
        if snap is None or self._origem_atual() is not None:
            return None
        if self._ferramenta not in ("polilinha", "retangulo") or self.fechado:
            return None
        if snap.tipo == "guia" and len(snap.ancoras_guia) == 1:
            ancora = snap.ancoras_guia[0]
        elif snap.tipo == "perto" and len(snap.ancoras_guia) == 2:
            a, b = snap.ancoras_guia
            na_linha = [
                v
                for v in self._vertices_snap()
                if distancia(v, ponto_no_segmento(v, a, b)) < 1e-6
            ]
            ancora = min(na_linha + [a, b], key=lambda v: distancia(v, snap.ponto))
        else:
            return None
        if quase_iguais(ancora, snap.ponto):
            return None
        return ancora

    def _ao_tecla(self, event):
        ch = event.char or ""
        if ch and ch in "0123456789,.":
            digitando_offset = (
                self._ferramenta.startswith("offset")
                and self._offset_fase in ("distancia", "comprimento")
            )
            digitando_edicao = (
                self._ferramenta == "mover" and self._mover_base is not None
            ) or self._grip is not None
            desenhando = (
                self._ferramenta in ("polilinha", "retangulo")
                and self.pontos
                and not self.fechado
            ) or self._ancora_inicio(self._ultimo_snap) is not None
            desenhando = desenhando or self._ferramenta == "porta"
            if not (digitando_offset or digitando_edicao or desenhando):
                return "break"
            if ch in ",." and ("," in self._buffer or "." in self._buffer):
                return "break"
            self._buffer += "," if ch == "." else ch
            if digitando_offset and self._offset_fase == "comprimento":
                try:
                    self._offset_comp = parse_decimal_br(self._buffer)
                    if self._offset_comp > 0:
                        self._atualizar_rascunho_offset()
                        return "break"
                except ValueError:
                    pass
            self._atualizar_volante()
            return "break"
        tecla = (event.keysym or "").lower()
        if tecla == "c" and not self._buffer and self._ferramenta == "polilinha":
            self.fechar_poligono()
            return "break"
        if tecla == "m" and not self._buffer and self._ferramenta == "selecao":
            self.iniciar_mover()
            return "break"
        if tecla == "p" and not self._buffer and self._com_paredes:
            if self._ferramenta != "porta":
                self.iniciar_porta()
            return "break"
        if tecla == "l" and not self._buffer:
            # Como no AutoCAD: L = LINE (se já estiver desenhando, continua).
            if self._ferramenta != "polilinha":
                self._usar("polilinha")
            return "break"
        return None

    def _ao_enter(self, _event=None):
        if self._ferramenta == "porta":
            self._calcular_previa_porta()
            self._colocar_porta()
            return "break"
        if self._ferramenta.startswith("offset"):
            if self._offset_fase == "comprimento":
                if self._buffer:
                    try:
                        metros = parse_decimal_br(self._buffer)
                    except ValueError:
                        self._set_status("Comprimento inválido.")
                        return "break"
                    self._confirmar_comprimento_offset(metros)
                else:
                    self._confirmar_comprimento_offset()
                return "break"
            if self._buffer:
                self._confirmar_distancia()
                return "break"
            self._set_status("Digite a distância vazia (m) e Enter.")
            return "break"
        if self._buffer:
            self._confirmar_distancia()
            return "break"
        if self._ferramenta == "polilinha":
            if self._eh_parede(self.camada_ativa):
                self._terminar_parede(continuar=True)
            else:
                self.fechar_poligono()
        return "break"

    def _cancelar_offset(self):
        self._buffer = ""
        self._limpar_estado_offset(restaurar_hall=True)
        self._atualizar_chips_camada()
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status("Offset cancelado.")

    def _ao_escape(self, _event=None):
        if self._ferramenta.startswith("offset"):
            if self._buffer:
                self._buffer = ""
                self._atualizar_volante()
                if self._offset_fase == "comprimento":
                    self._set_status(
                        "Valor digitado cancelado. Arraste, digite outro ou Esc."
                    )
                else:
                    self._set_status(
                        "Distância cancelada. Digite outra ou Esc de novo."
                    )
                return "break"
            if self._offset_fase == "comprimento":
                # Volta para redigitar a distância vazia.
                if self._offset_hall_backup is not None:
                    self._camadas[self._offset_alvo()] = {
                        "pontos": list(self._offset_hall_backup["pontos"]),
                        "fechado": bool(self._offset_hall_backup["fechado"]),
                    }
                self._offset_fase = "distancia"
                self._offset_dist = None
                self._offset_lado = None
                self._offset_comp = None
                self._redesenhar_estatico()
                self._atualizar_volante()
                self._avisar_resultado()
                self._set_status(
                    "Comprimento cancelado. Digite de novo a distância vazia (m)."
                )
                return "break"
            self._cancelar_offset()
            return "break"
        if self._editor_cota is not None:
            self._fechar_editor_cota()
            return "break"
        if self._buffer:
            self._buffer = ""
            self._atualizar_volante()
            self._set_status("Medida digitada cancelada.")
            return "break"
        if self._ferramenta == "porta":
            self._sair_da_porta()
            return "break"
        if self._ferramenta == "mover":
            self._mover_base = None
            self._ferramenta = "selecao"
            self._atualizar_volante()
            self._set_status("Mover cancelado. A seleção foi mantida.")
            return "break"
        if self._grip is not None:
            self._grip = None
            self._grip_por_arraste = False
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._status_selecao()
            return "break"
        if self._janela_sel is not None:
            self._janela_sel = None
            self._atualizar_volante()
            self._status_selecao()
            return "break"
        if self._canto_ret is not None:
            self._canto_ret = None
            self.pontos.clear()
        if self._ferramenta in ("polilinha", "retangulo") and self._eh_parede(
            self.camada_ativa
        ):
            self._terminar_parede(continuar=False)
            return "break"
        if self._ferramenta in ("polilinha", "retangulo"):
            # Como no AutoCAD: Esc encerra o comando e mantém o que foi desenhado.
            self._ferramenta = "selecao"
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status("")
            return "break"
        if self._selecao or self._porta_sel is not None:
            self._selecao.clear()
            self._porta_sel = None
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status(self._msg_inicio())
        return "break"

    def _ao_backspace(self, _event=None):
        if self._buffer:
            self._buffer = self._buffer[:-1]
            self._atualizar_volante()
            return "break"
        if self._ferramenta in ("polilinha", "retangulo"):
            self._desfazer()
        return "break"

    def _confirmar_distancia(self):
        if self._ferramenta.startswith("offset"):
            if self._offset_seg is None or self._offset_fase not in (
                "distancia",
                "parede",
            ):
                self._set_status("Selecione antes uma parede da Externa.")
                return
            try:
                metros = parse_decimal_br(self._buffer)
            except ValueError:
                self._set_status("Distância inválida.")
                return
            if metros <= 0:
                self._set_status("Informe uma distância maior que zero.")
                return
            self._confirmar_distancia_offset(metros)
            return
        origem = self._origem_atual()
        editando = self._ferramenta == "mover" or self._grip is not None
        ancora = self._ancora_inicio(self._ultimo_snap) if origem is None else None
        if ancora is not None:
            try:
                metros = parse_decimal_br(self._buffer)
            except ValueError:
                self._set_status("Medida inválida.")
                return
            if metros <= 0:
                self._set_status("Informe uma distância maior que zero.")
                return
            ponto = ponto_na_direcao(ancora, self._ultimo_snap.ponto, metros)
            self._buffer = ""
            if self._ferramenta == "retangulo":
                self._clique_retangulo(ponto)
            else:
                self._clique_polilinha(ResultadoSnap(ponto, "orto"))
            return
        if origem is None or (self.fechado and not editando):
            self._buffer = ""
            return
        try:
            metros = parse_decimal_br(self._buffer)
        except ValueError:
            self._set_status("Medida inválida.")
            return
        if metros <= 0:
            self._set_status("Informe um comprimento maior que zero.")
            return
        destino = self._ultimo_snap.ponto if self._ultimo_snap else origem
        if quase_iguais(destino, origem):
            self._set_status("Aponte o cursor na direção desejada antes do Enter.")
            return
        ponto = ponto_na_direcao(origem, destino, metros)
        self._buffer = ""
        if self._ferramenta == "mover":
            self._aplicar_mover(ponto)
            return
        if self._grip is not None:
            self._soltar_grip(ponto)
            return
        if self._ferramenta == "retangulo":
            self._clique_retangulo(ponto)
            return
        snap_falso = ResultadoSnap(ponto, "orto")
        self._clique_polilinha(snap_falso)

    def _desfazer(self):
        """Backspace ao desenhar: tira o último vértice (ou reabre o polígono)."""
        if self._ferramenta == "retangulo" and self._canto_ret is not None:
            self._canto_ret = None
            self.pontos.clear()
        elif self.fechado:
            self._registrar()
            self.fechado = False
            self._ferramenta = "polilinha"
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._avisar_resultado()
            self._set_status("Polígono reaberto. Continue ou complete de novo.")
            return
        elif self.pontos:
            self._registrar()
            self.pontos.pop()
        self._buffer = ""
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()

    def fechar_poligono(self):
        if self.fechado:
            return
        if len(self.pontos) < 3:
            self._set_status("São necessários pelo menos 3 pontos para completar.")
            return
        self._registrar()
        self.fechado = True
        self._buffer = ""
        self._ferramenta = "selecao"
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        self._set_status(
            "Parede fechada."
            if self._eh_parede(self.camada_ativa)
            else "Polígono completo. Aplique a metragem ou limpe para outro desenho."
        )

    def _usar(self, ferramenta: str):
        self._cancelar_comandos()
        self._selecao.clear()
        if self._eh_parede(self.camada_ativa) and self.pontos:
            self._nova_parede()  # cada comando começa uma parede nova
        nome = self._nome_camada()
        if self.fechado:
            self._ferramenta = "selecao"
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status(
                f"A camada {nome} já tem um polígono completo. "
                "Use Limpar camada, edite as linhas ou troque de camada."
            )
            return
        if ferramenta == "retangulo" and self.pontos:
            self._ferramenta = "selecao"
            self._redesenhar_estatico()
            self._atualizar_volante()
            self._set_status(
                f"A camada {nome} já tem linhas. Limpe-a para desenhar um retângulo."
            )
            return
        self._ferramenta = ferramenta
        self._redesenhar_estatico()
        self._atualizar_volante()
        self._avisar_resultado()
        if ferramenta == "retangulo":
            self._set_status("Retângulo na camada ativa: clique dois cantos opostos.")
        elif self.pontos:
            self._set_status("Polilinha: continuando do último ponto da camada.")
        else:
            self._set_status(
                "Polilinha na camada ativa. Polar sugere 45°/90° sem bloquear."
            )

    def enquadrar_quando_visivel(self):
        """Enquadra o desenho assim que o canvas tiver tamanho real."""
        self._enquadrar_pendente = True
        if self._aplicar_enquadramento():
            self._enquadrar_pendente = False
            return
        self._agendar_enquadramento(0)

    def _agendar_enquadramento(self, tentativas: int):
        if self._job_enquadrar is not None:
            try:
                self.after_cancel(self._job_enquadrar)
            except (tk.TclError, ValueError):
                pass
            self._job_enquadrar = None
        if tentativas > 30 or not self._enquadrar_pendente:
            return
        self._job_enquadrar = self.after(
            40, lambda: self._tentar_enquadrar(tentativas)
        )

    def _tentar_enquadrar(self, tentativas: int):
        self._job_enquadrar = None
        if not self._enquadrar_pendente:
            return
        if self._aplicar_enquadramento():
            self._enquadrar_pendente = False
            return
        self._agendar_enquadramento(tentativas + 1)

    def _concluir_enquadramento(self):
        if self._aplicar_enquadramento():
            self._enquadrar_pendente = False

    def _enquadrar(self):
        self._enquadrar_pendente = False
        self._aplicar_enquadramento()

    def _aplicar_enquadramento(self) -> bool:
        try:
            w = int(self.canvas.winfo_width())
            h = int(self.canvas.winfo_height())
        except tk.TclError:
            return False
        if w < 80 or h < 80:
            return False
        todos: list[Ponto] = []
        for dados in self._camadas.values():
            todos.extend(dados["pontos"])
        if len(todos) < 1:
            self._ox, self._oy, self._zoom = 72.0, h - 48.0, 40.0
            self._vista_ok = True
            self._redesenhar_estatico()
            return True
        xs = [p.x for p in todos]
        ys = [p.y for p in todos]
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        dx = max(maxx - minx, 1.0)
        dy = max(maxy - miny, 1.0)
        margem = 56
        zoom = min((w - 2 * margem) / dx, (h - 2 * margem) / dy)
        self._zoom = min(_ZOOM_MAX, max(_ZOOM_MIN, zoom))
        cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
        self._ox = w / 2.0 - cx * self._zoom
        self._oy = h / 2.0 + cy * self._zoom
        self._vista_ok = True
        self._redesenhar_estatico()
        self._atualizar_volante()
        return True

    def _avisar_resultado(self):
        if self.on_resultado:
            self.on_resultado(self.resultados())

    def _set_status(self, texto: str):
        self._status.config(text=texto)

    def _atualizar_chips(self):
        cores = self._cores
        estados = {
            "ortho": bool(self.var_ortho.get()) or bool(self._shift),
            "polar": self.var_polar.get(),
            "osnap": self.var_osnap.get(),
            "grade": self.var_grade.get(),
            "guias": self.var_guias.get(),
        }
        for chave, chip in self._chips.items():
            ligado = estados[chave]
            chip.config(
                bg=cores.titulo if ligado else cores.fundo_cartao_off,
                fg="#ffffff" if ligado else cores.texto_suave,
            )

    def _redesenhar_estatico(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 4 or h < 4:
            return
        c.delete("estatico")
        cores = self._cores
        c.create_rectangle(0, 0, w, h, fill="#fbfcfd", outline="", tags="estatico")
        passo = passo_grade_visivel(self._zoom)
        x0, y0 = self._tela_para_mundo(0, h).x, self._tela_para_mundo(0, h).y
        x1, y1 = self._tela_para_mundo(w, 0).x, self._tela_para_mundo(w, 0).y
        minx, maxx = min(x0, x1), max(x0, x1)
        miny, maxy = min(y0, y1), max(y0, y1)
        gx = _alinha_grade(minx, passo)
        while gx <= maxx:
            sx, _ = self._mundo_para_tela(gx, 0)
            major = _eh_major(gx, passo)
            cor = "#c5d6de" if major else "#e8eef1"
            c.create_line(sx, 0, sx, h, fill=cor, tags="estatico")
            if major:
                c.create_text(
                    sx + 4, h - 12, text=_fmt_eixo(gx), anchor="w", fill="#7a8a94",
                    font=("Segoe UI", 7), tags="estatico",
                )
            gx += passo
        gy = _alinha_grade(miny, passo)
        while gy <= maxy:
            _, sy = self._mundo_para_tela(0, gy)
            major = _eh_major(gy, passo)
            cor = "#c5d6de" if major else "#e8eef1"
            c.create_line(0, sy, w, sy, fill=cor, tags="estatico")
            if major:
                c.create_text(
                    6, sy - 4, text=_fmt_eixo(gy), anchor="sw", fill="#7a8a94",
                    font=("Segoe UI", 7), tags="estatico",
                )
            gy += passo
        ox, oy = self._mundo_para_tela(0, 0)
        c.create_line(0, oy, w, oy, fill=cores.titulo, width=1, tags="estatico")
        c.create_line(ox, 0, ox, h, fill=cores.titulo, width=1, tags="estatico")

        self._desenhar_destaque_comodo()
        self._desenhar_massa_paredes()

        for nome, cor_linha, fill_poly in (
            ("externa", COR_EXTERNA, "#d7e8f2"),
            ("hall", COR_HALL, "#c8e6c9"),
        ):
            dados = self._camadas[nome]
            pts = dados["pontos"]
            fechado = bool(dados["fechado"])
            ativa = nome == self.camada_ativa
            if fechado and len(pts) >= 3:
                coords = []
                for p in pts:
                    sx, sy = self._mundo_para_tela(p.x, p.y)
                    coords.extend((sx, sy))
                c.create_polygon(
                    *coords,
                    fill=fill_poly,
                    outline="",
                    stipple="gray25",
                    tags="estatico",
                )
            pares = _pares(pts, fechado=fechado)
            if (
                ativa
                and self._ferramenta == "retangulo"
                and self._canto_ret is not None
                and len(pts) == 1
            ):
                pares = []
            espessura = 3 if ativa else 2
            for a, b in pares:
                x1, y1 = self._mundo_para_tela(a.x, a.y)
                x2, y2 = self._mundo_para_tela(b.x, b.y)
                c.create_line(
                    x1, y1, x2, y2, fill=cor_linha, width=espessura, tags="estatico"
                )
                if ativa:
                    self._cota_segmento(a, b)
            for i, p in enumerate(pts):
                sx, sy = self._mundo_para_tela(p.x, p.y)
                if i == 0:
                    cor_pt = cor_linha
                else:
                    cor_pt = cores.perigo if ativa else cor_linha
                r = 5 if (ativa and i == 0) else 4
                c.create_rectangle(
                    sx - r, sy - r, sx + r, sy + r,
                    fill=cor_pt, outline=cor_pt, tags="estatico",
                )

        self._desenhar_paredes()
        self._desenhar_portas()
        self._desenhar_rotulos_comodos()

        if self._offset_seg is not None:
            a, b = self._offset_seg
            x1, y1 = self._mundo_para_tela(a.x, a.y)
            x2, y2 = self._mundo_para_tela(b.x, b.y)
            c.create_line(
                x1, y1, x2, y2, fill="#f9a825", width=4, tags="estatico"
            )

    def _desenhar_paredes(self):
        c = self.canvas
        modo_paredes = self._eh_parede(self.camada_ativa)
        for nome in self._chaves_paredes():
            dados = self._camadas[nome]
            pts = dados["pontos"]
            ativa = nome == self.camada_ativa
            pares = _pares(pts, fechado=bool(dados["fechado"]))
            if (
                ativa
                and self._ferramenta == "retangulo"
                and self._canto_ret is not None
                and len(pts) == 1
            ):
                pares = []
            for a, b in pares:
                x1, y1 = self._mundo_para_tela(a.x, a.y)
                x2, y2 = self._mundo_para_tela(b.x, b.y)
                c.create_line(
                    x1, y1, x2, y2,
                    fill=COR_PAREDE,
                    width=3 if modo_paredes else 2,
                    tags="estatico",
                )
                if modo_paredes:
                    texto = None
                    if dados.get("espessura") is not None:
                        texto = (
                            f"{formatar_decimal_br(distancia(a, b), 2)} m · "
                            f"{formatar_decimal_br(dados['espessura'] * 100, 1)} cm"
                        )
                    self._cota_segmento(a, b, texto=texto)
            if ativa:
                for p in pts:
                    sx, sy = self._mundo_para_tela(p.x, p.y)
                    c.create_rectangle(
                        sx - 3, sy - 3, sx + 3, sy + 3,
                        fill=COR_PAREDE, outline=COR_PAREDE, tags="estatico",
                    )

    def _desenhar_destaque_comodo(self):
        indice = self._comodo_destacado
        comodos = self.comodos()
        if indice is None or not 0 <= indice < len(comodos):
            return
        coords = []
        for p in comodos[indice].pontos:
            coords.extend(self._mundo_para_tela(p.x, p.y))
        self.canvas.create_polygon(
            *coords, fill="#ffe082", outline="", tags="estatico"
        )

    def _desenhar_rotulos_comodos(self):
        c = self.canvas
        for comodo in self.comodos():
            if len(comodo.poligono_util) >= 3:
                # Contorno da área útil (descontando a espessura das paredes).
                coords = []
                for p in comodo.poligono_util:
                    coords.extend(self._mundo_para_tela(p.x, p.y))
                c.create_polygon(
                    *coords, fill="", outline="#a1887f", dash=(3, 3), tags="estatico"
                )
            tela = [self._mundo_para_tela(p.x, p.y) for p in comodo.pontos]
            largura = max(x for x, _ in tela) - min(x for x, _ in tela)
            altura = max(y for _, y in tela) - min(y for _, y in tela)
            if largura < 56 or altura < 32:
                continue  # pequeno demais na tela para caber o nome
            sx, sy = self._mundo_para_tela(comodo.rotulo.x, comodo.rotulo.y)
            c.create_text(
                sx, sy - 7, text=comodo.nome, fill=COR_ROTULO_COMODO,
                font=("Segoe UI", 8, "bold"), tags="estatico",
            )
            c.create_text(
                sx, sy + 7,
                text=f"{formatar_decimal_br(comodo.area_exibida, 2)} m²",
                fill=COR_ROTULO_COMODO, font=("Segoe UI", 8), tags="estatico",
            )

    def _cota_segmento(self, a: Ponto, b: Ponto, *, texto: str | None = None):
        metros = distancia(a, b)
        if metros < 1e-6:
            return
        x1, y1 = self._mundo_para_tela(a.x, a.y)
        x2, y2 = self._mundo_para_tela(b.x, b.y)
        if hypot_tela(x1, y1, x2, y2) < 36:
            return
        dx, dy = x2 - x1, y2 - y1
        comp = hypot_tela(x1, y1, x2, y2)
        nx, ny = -dy / comp, dx / comp
        mx, my = (x1 + x2) / 2 + nx * 12, (y1 + y2) / 2 + ny * 12
        self.canvas.create_text(
            mx, my,
            text=texto or f"{formatar_decimal_br(metros, 2)} m",
            fill="#c62828",
            font=("Segoe UI", 8, "bold"),
            tags="estatico",
        )

    def _atualizar_volante(self):
        c = self.canvas
        c.delete("volante")
        snap = self._ultimo_snap
        origem = self._origem_atual()
        cores = self._cores

        if self._ferramenta == "porta":
            self._volante_porta()
            return

        if self._ferramenta.startswith("offset"):
            cursor = self._tela_para_mundo(*self._cursor_tela)
            if self._offset_seg is None:
                achado = segmento_mais_proximo(
                    cursor,
                    self._segmentos_offset(),
                    max_dist=max(0.8, self._abertura_m() * 3),
                )
                if achado is not None:
                    _i, a, b, _d = achado
                    x1, y1 = self._mundo_para_tela(a.x, a.y)
                    x2, y2 = self._mundo_para_tela(b.x, b.y)
                    c.create_line(
                        x1, y1, x2, y2, fill="#f9a825", width=3, dash=(4, 3), tags="volante"
                    )
            elif self._offset_fase == "comprimento":
                a, b = self._offset_seg
                comp = self._offset_comp or max(0.1, distancia(a, b))
                if self._buffer:
                    try:
                        comp = parse_decimal_br(self._buffer)
                    except ValueError:
                        pass
                if comp <= 0:
                    comp = 0.1
                pts = self._geometria_offset_atual(comprimento=comp)
                if pts and self._offset_modo == "retangulo":
                    coords = []
                    for p in pts:
                        sx, sy = self._mundo_para_tela(p.x, p.y)
                        coords.extend((sx, sy))
                    c.create_polygon(
                        *coords,
                        outline=COR_HALL,
                        fill="#c8e6c9",
                        dash=(4, 3),
                        tags="volante",
                    )
                elif pts and len(pts) >= 2:
                    x1, y1 = self._mundo_para_tela(pts[0].x, pts[0].y)
                    x2, y2 = self._mundo_para_tela(pts[1].x, pts[1].y)
                    c.create_line(
                        x1, y1, x2, y2, fill=COR_HALL, width=3, dash=(6, 4), tags="volante"
                    )
                texto = (
                    f"Comp. {self._buffer} m  (Enter)"
                    if self._buffer
                    else f"Comp. {formatar_decimal_br(comp, 2)} m  (Enter ou clique)"
                )
                xm, ym = self._mundo_para_tela((a.x + b.x) / 2, (a.y + b.y) / 2)
                c.create_text(
                    xm, ym - 18, text=texto, fill="#333333",
                    font=("Segoe UI", 9, "bold"), tags="volante",
                )
            else:
                a, b = self._offset_seg
                lado = lado_do_ponto(cursor, a, b)
                dist = 1.0
                if self._buffer:
                    try:
                        dist = parse_decimal_br(self._buffer)
                    except ValueError:
                        dist = 1.0
                if dist <= 0:
                    dist = 1.0
                if self._offset_modo == "retangulo":
                    pts = offset_retangulo(a, b, dist, lado)
                    coords = []
                    for p in pts:
                        sx, sy = self._mundo_para_tela(p.x, p.y)
                        coords.extend((sx, sy))
                    c.create_polygon(
                        *coords,
                        outline=COR_HALL,
                        fill="#c8e6c9",
                        dash=(4, 3),
                        tags="volante",
                    )
                else:
                    if self._offset_para_paredes():
                        a2, b2 = self._parede_offset_preview(a, b, dist, lado)
                    else:
                        a2, b2 = offset_segmento(a, b, dist, lado)
                    x1, y1 = self._mundo_para_tela(a2.x, a2.y)
                    x2, y2 = self._mundo_para_tela(b2.x, b2.y)
                    c.create_line(
                        x1, y1, x2, y2,
                        fill=self._cor_camada(self._offset_alvo()),
                        width=3, dash=(6, 4), tags="volante",
                    )
                texto = (
                    f"Dist. {self._buffer} m  (Enter)"
                    if self._buffer
                    else "Digite a distância vazia (m) e Enter"
                )
                xm, ym = self._mundo_para_tela((a.x + b.x) / 2, (a.y + b.y) / 2)
                c.create_text(
                    xm, ym - 18, text=texto, fill="#333333",
                    font=("Segoe UI", 9, "bold"), tags="volante",
                )
            live = self._texto_live(snap)
            if live:
                self._status.config(text=live)
            return

        self._desenhar_edicao_volante()

        editando = self._ferramenta == "mover" or self._grip is not None
        if origem is not None and snap is not None and (not self.fechado or editando):
            x1, y1 = self._mundo_para_tela(origem.x, origem.y)
            x2, y2 = self._mundo_para_tela(snap.ponto.x, snap.ponto.y)
            c.create_line(
                x1, y1, x2, y2, fill="#5b6b75", width=2, dash=(6, 4), tags="volante"
            )
            metros = distancia(origem, snap.ponto)
            ang = angulo_graus(origem, snap.ponto)
            texto = f"{formatar_decimal_br(metros, 2)} m  {ang:.0f}°"
            if self._buffer:
                texto = f"{self._buffer} m  (Enter confirma)"
            c.create_text(
                (x1 + x2) / 2,
                (y1 + y2) / 2 - 16,
                text=texto,
                fill="#333333",
                font=("Segoe UI", 9, "bold"),
                tags="volante",
            )
            if self._ferramenta == "retangulo" and self._canto_ret is not None:
                pts = retangulo_eixos(self._canto_ret, snap.ponto)
                coords = []
                for p in pts:
                    sx, sy = self._mundo_para_tela(p.x, p.y)
                    coords.extend((sx, sy))
                cor_ativa = self._cor_camada()
                c.create_polygon(
                    *coords, outline=cor_ativa, fill="#d7e8f2", dash=(4, 3), tags="volante"
                )
            elif len(self.pontos) >= 2 and not self.fechado:
                fx, fy = self._mundo_para_tela(self.pontos[0].x, self.pontos[0].y)
                c.create_line(x2, y2, fx, fy, fill="#9aaa73", dash=(3, 4), tags="volante")

        ancora = self._ancora_inicio(snap)
        if ancora is not None:
            # Medida a partir da referência: digite a distância e Enter.
            x1, y1 = self._mundo_para_tela(ancora.x, ancora.y)
            x2, y2 = self._mundo_para_tela(snap.ponto.x, snap.ponto.y)
            c.create_line(x1, y1, x2, y2, fill="#43a047", width=2, dash=(6, 4), tags="volante")
            c.create_rectangle(
                x1 - 4, y1 - 4, x1 + 4, y1 + 4, outline="#43a047", width=2, tags="volante"
            )
            if self._buffer:
                texto = f"{self._buffer} m  (Enter confirma)"
            else:
                texto = f"{formatar_decimal_br(distancia(ancora, snap.ponto), 2)} m"
            c.create_text(
                (x1 + x2) / 2, (y1 + y2) / 2 - 14, text=texto, fill="#2e7d32",
                font=("Segoe UI", 9, "bold"), tags="volante",
            )

        if snap is not None:
            self._desenhar_guias(snap)
            self._marcador_snap(snap)

        live = self._texto_live(snap)
        if live:
            self._status.config(text=live)

    def _linha_volante(self, a: Ponto, b: Ponto, cor: str, largura: int, **kwargs):
        x1, y1 = self._mundo_para_tela(a.x, a.y)
        x2, y2 = self._mundo_para_tela(b.x, b.y)
        self.canvas.create_line(
            x1, y1, x2, y2, fill=cor, width=largura, tags="volante", **kwargs
        )

    def _desenhar_edicao_volante(self):
        """Destaque de seleção, janela/cruzamento, grips e fantasma do mover."""
        c = self.canvas
        if (
            self._ferramenta not in ("selecao", "mover")
            and self._grip is None
            and not self._selecao
            and self._janela_sel is None
        ):
            return

        hover = self._hover_linha
        if hover and hover not in self._selecao:
            try:
                self._linha_volante(*self._extremos(*hover), "#90caf9", 5)
            except (IndexError, KeyError):
                pass

        for chave in list(self._selecao):
            try:
                self._linha_volante(*self._extremos(*chave), COR_SELECAO, 4)
            except (IndexError, KeyError):
                continue

        snap = self._ultimo_snap
        if (
            self._ferramenta == "mover"
            and self._mover_base is not None
            and snap is not None
        ):
            ghost = self._camadas_movidas(snap.ponto)
            for nome, i in list(self._selecao):
                pts = ghost[nome]["pontos"]
                n = len(pts)
                if i not in indices_segmentos(n, bool(ghost[nome]["fechado"])):
                    continue
                ia, ib = extremos_segmento(n, i)
                self._linha_volante(pts[ia], pts[ib], COR_SELECAO, 3, dash=(6, 4))

        if self._grip is not None and snap is not None:
            nome, idx, _orig = self._grip
            dest = snap.ponto
            pts = self._camadas[nome]["pontos"]
            n = len(pts)
            if 0 <= idx < n:
                fechado = bool(self._camadas[nome]["fechado"]) and n >= 3
                vizinhos = []
                if idx > 0 or fechado:
                    vizinhos.append((idx - 1) % n)
                if idx < n - 1 or fechado:
                    vizinhos.append((idx + 1) % n)
                for j in vizinhos:
                    self._linha_volante(pts[j], dest, COR_GRIP_QUENTE, 2, dash=(4, 3))

        for nome, idx in self._grips():
            p = self._camadas[nome]["pontos"][idx]
            quente = (
                self._grip is not None
                and self._grip[0] == nome
                and self._grip[1] == idx
            )
            if quente and snap is not None:
                p = snap.ponto
            sx, sy = self._mundo_para_tela(p.x, p.y)
            r = 5
            c.create_rectangle(
                sx - r,
                sy - r,
                sx + r,
                sy + r,
                fill=COR_GRIP_QUENTE if quente else COR_GRIP,
                outline="#ffffff",
                width=1,
                tags="volante",
            )

        if self._janela_sel is not None:
            sx0, sy0, sx1, sy1 = self._janela_sel
            cruzamento = sx1 < sx0
            cor = COR_CRUZAMENTO if cruzamento else COR_JANELA
            fill = "#c8e6c9" if cruzamento else "#bbdefb"
            kwargs = dict(
                outline=cor,
                fill=fill,
                stipple="gray25",
                width=2,
                tags="volante",
            )
            if cruzamento:
                kwargs["dash"] = (4, 3)
            c.create_rectangle(sx0, sy0, sx1, sy1, **kwargs)

    def _texto_live(self, snap: ResultadoSnap | None) -> str:
        if self._ferramenta == "porta":
            porta = self._porta_previa
            if porta is None:
                return (
                    "Porta  ·  a distância digitada não cabe nesta parede"
                    if self._buffer
                    else "Porta  ·  aponte uma parede"
                )
            partes = ["Porta", f"{formatar_decimal_br(porta.largura_m, 2)} m"]
            if self._buffer:
                partes.append(f"digitando {self._buffer} m do canto verde  ·  Enter coloca")
            else:
                partes.append("clique para colocar ou digite a distância até o canto verde")
            return "  ·  ".join(partes)
        if self._ferramenta.startswith("offset"):
            partes = [self._nome_camada()]
            partes.append(f"Offset {self._offset_modo or ''}".strip())
            if self._offset_fase == "comprimento":
                partes.append("esticar comprimento")
                if self._offset_comp:
                    partes.append(f"{formatar_decimal_br(self._offset_comp, 2)} m")
            elif self._offset_fase == "distancia":
                partes.append("distância vazia")
            if self._buffer:
                partes.append(f"digitando {self._buffer} m")
            return "  ·  ".join(partes)

        if self._grip is not None:
            partes = ["Grip"]
            orig = self._grip[2]
            if snap is not None:
                partes.append(f"{formatar_decimal_br(distancia(orig, snap.ponto), 2)} m")
                if snap.rotulo:
                    partes.append(snap.rotulo)
            if self._buffer:
                partes.append(f"digitando {self._buffer} m")
            else:
                partes.append("clique o destino ou Enter")
            return "  ·  ".join(partes)

        if self._ferramenta == "mover":
            partes = [f"Mover · {len(self._selecao)} linha(s)"]
            if self._mover_base is None:
                partes.append("clique o ponto base")
            elif snap is not None:
                metros = distancia(self._mover_base, snap.ponto)
                partes.append(f"{formatar_decimal_br(metros, 2)} m")
                partes.append(f"{angulo_graus(self._mover_base, snap.ponto):.0f}°")
                if snap.rotulo:
                    partes.append(snap.rotulo)
            if self._buffer:
                partes.append(f"digitando {self._buffer} m")
            elif self._mover_base is not None:
                partes.append("clique o destino ou Enter")
            return "  ·  ".join(partes)

        if self._ferramenta == "selecao":
            if self._janela_sel is not None:
                return ""
            n = len(self._selecao)
            if not n:
                return ""
            total = sum(
                distancia(*self._extremos(nome, i)) for nome, i in self._selecao
            )
            return f"{n} linha(s) · {formatar_decimal_br(total, 2)} m"

        partes = [self._nome_camada()]
        if snap and snap.rotulo:
            partes.append(snap.rotulo)
        if not self._buffer and self._ancora_inicio(snap) is not None:
            partes.append("digite a distância a partir do ponto verde e tecle Enter")
        if self.pontos:
            if self.fechado:
                res = resultado_desenho(self.pontos, fechado=True)
                partes.append(f"Área {formatar_decimal_br(res.area_m2, 2)} m²")
                partes.append(f"Perím. {formatar_decimal_br(res.perimetro_m, 2)} m")
            else:
                compr = perimetro(self.pontos, fechado=False)
                if snap and self._origem_atual():
                    compr += distancia(self._origem_atual(), snap.ponto)
                partes.append(f"Perím. {formatar_decimal_br(compr, 2)} m")
                if len(self.pontos) >= 2 and not self._eh_parede(self.camada_ativa):
                    pts = list(self.pontos)
                    if snap:
                        pts.append(snap.ponto)
                    if len(pts) >= 3:
                        area = area_poligono(pts)
                        partes.append(f"Se completar: {formatar_decimal_br(area, 2)} m²")
        if self._buffer:
            partes.append(f"digitando {self._buffer} m")
        return "  ·  ".join(partes) if partes else self._status.cget("text")

    def _desenhar_guias(self, snap: ResultadoSnap):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        ancoras = list(snap.ancoras_guia) if snap.tipo != "perto" else []
        origem = self._origem_atual()
        if origem is not None and snap.tipo in {"orto", "guia", "grade", "polar", "igual"}:
            ancoras.append(origem)
        vistos = set()
        for a in ancoras:
            chave = (round(a.x, 6), round(a.y, 6))
            if chave in vistos:
                continue
            vistos.add(chave)
            sx, sy = self._mundo_para_tela(a.x, a.y)
            if abs(a.y - snap.ponto.y) <= 1e-6:
                self.canvas.create_line(0, sy, w, sy, fill="#43a047", dash=(5, 4), tags="volante")
            if abs(a.x - snap.ponto.x) <= 1e-6:
                self.canvas.create_line(sx, 0, sx, h, fill="#43a047", dash=(5, 4), tags="volante")

    def _marcador_snap(self, snap: ResultadoSnap):
        sx, sy = self._mundo_para_tela(snap.ponto.x, snap.ponto.y)
        cor = "#f9a825" if snap.tipo != "guia" else "#43a047"
        r = 7 if snap.tipo == "primeiro" else 6
        if snap.tipo in {"fim", "primeiro", "orto", "polar", "grade", "livre"}:
            self.canvas.create_rectangle(
                sx - r, sy - r, sx + r, sy + r, outline=cor, width=2, fill="", tags="volante"
            )
        elif snap.tipo == "meio":
            self.canvas.create_polygon(
                sx, sy - r, sx + r, sy + r, sx - r, sy + r,
                outline=cor, fill="", width=2, tags="volante",
            )
        elif snap.tipo == "int":
            self.canvas.create_line(sx - r, sy - r, sx + r, sy + r, fill=cor, width=2, tags="volante")
            self.canvas.create_line(sx - r, sy + r, sx + r, sy - r, fill=cor, width=2, tags="volante")
        elif snap.tipo == "igual":
            self.canvas.create_line(sx - r, sy, sx + r, sy, fill=cor, width=2, tags="volante")
            self.canvas.create_line(sx, sy - r, sx, sy + r, fill=cor, width=2, tags="volante")
            self.canvas.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, outline=cor, width=2, tags="volante")
        elif snap.tipo == "perp":
            self.canvas.create_line(sx - r, sy + r, sx + r, sy + r, fill=cor, width=2, tags="volante")
            self.canvas.create_line(sx - r, sy + r, sx - r, sy - r, fill=cor, width=2, tags="volante")
        else:
            self.canvas.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, outline=cor, width=2, tags="volante")
        if snap.rotulo:
            self.canvas.create_text(
                sx + 12, sy - 12, text=snap.rotulo, anchor="w",
                fill=cor, font=("Segoe UI", 8, "bold"), tags="volante",
            )


EPSILON_ZOOM = 1e-6


def _no_segmento(p: Ponto, a: Ponto, b: Ponto, tol: float = 1e-4) -> bool:
    return distancia(p, ponto_no_segmento(p, a, b)) <= tol


def _unitario(a: Ponto, b: Ponto) -> Ponto:
    return unidade_direcao(a, b)


def _andar(p: Ponto, direcao: Ponto, metros: float) -> Ponto:
    return Ponto(p.x + direcao.x * metros, p.y + direcao.y * metros)


def _area_com_sinal(pts) -> float:
    """Positiva se os pontos giram no sentido anti-horário (Y para cima)."""
    n = len(pts)
    return sum(pts[i].x * pts[(i + 1) % n].y - pts[(i + 1) % n].x * pts[i].y for i in range(n)) / 2


def _portas_se_cruzam(p: Porta, q: Porta) -> bool:
    """Os vãos das duas portas estão na mesma linha e se sobrepõem?"""
    a, b = p.dobradica, p.batente
    if not (_no_segmento(q.dobradica, a, b, 1e-4) or _no_segmento(q.batente, a, b, 1e-4)):
        # Nenhuma ponta de q dentro do vão de p: só se p estiver dentro de q.
        return _no_segmento(a, q.dobradica, q.batente, 1e-4) and _no_segmento(
            b, q.dobradica, q.batente, 1e-4
        )
    u = _unitario(a, b)
    lado = abs((q.dobradica.x - a.x) * -u.y + (q.dobradica.y - a.y) * u.x)
    lado = max(lado, abs((q.batente.x - a.x) * -u.y + (q.batente.y - a.y) * u.x))
    if lado > 1e-4:
        return False  # outra linha, só encosta
    tq = sorted(((q.dobradica.x - a.x) * u.x + (q.dobradica.y - a.y) * u.y,
                 (q.batente.x - a.x) * u.x + (q.batente.y - a.y) * u.y))
    return tq[1] > 1e-6 and tq[0] < p.largura_m - 1e-6


def _cruzamento(a: Ponto, b: Ponto, c: Ponto, d: Ponto) -> tuple[float, float] | None:
    """Onde a linha c→d toca a→b (inclusive nas pontas): (metros a partir de a, seno do ângulo).

    None se não se tocam ou se são paralelas (uma continua a outra).
    """
    rx, ry = b.x - a.x, b.y - a.y
    sx, sy = d.x - c.x, d.y - c.y
    den = rx * sy - ry * sx
    comp_r, comp_s = math.hypot(rx, ry), math.hypot(sx, sy)
    if comp_r < 1e-9 or comp_s < 1e-9:
        return None
    seno = abs(den) / (comp_r * comp_s)
    if seno < 0.02:
        return None
    qx, qy = c.x - a.x, c.y - a.y
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    folga_t, folga_u = 1e-6 / comp_r, 1e-6 / comp_s
    if not (-folga_t <= t <= 1 + folga_t and -folga_u <= u <= 1 + folga_u):
        return None
    return t * comp_r, seno


def _angulo_tela(cx: float, cy: float, x: float, y: float) -> float:
    """Ângulo do Tk (graus, anti-horário, Y da tela para baixo)."""
    return math.degrees(math.atan2(-(y - cy), x - cx))


def _pares(pontos, *, fechado: bool):
    n = len(pontos)
    if n < 2:
        return []
    saida = [(pontos[i], pontos[i + 1]) for i in range(n - 1)]
    if fechado and n >= 3:
        saida.append((pontos[-1], pontos[0]))
    return saida


def _alinha_grade(valor: float, passo: float) -> float:
    return math.floor(valor / passo) * passo


def _eh_major(valor: float, passo: float) -> bool:
    base = passo * 5
    return abs(round(valor / base) * base - valor) < max(passo * 1e-6, 1e-9)


def _fmt_eixo(valor: float) -> str:
    if abs(valor) < 1e-9:
        return "0"
    return formatar_decimal_br(valor, 2)


def hypot_tela(x1, y1, x2, y2) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def criar_campo_nome_comodo(parent, var, nomes_dos_outros, nome_atual, **opcoes):
    """Campo do nome do cômodo com a lista de nomes padrão logo abaixo.

    A lista nunca pega o foco: o que se digita vai sempre para o campo.
    Digitar filtra a lista e marca o primeiro nome que combina ("ban" →
    Banheiro); Enter usa o nome marcado ou, se nenhum combinar, o texto digitado.
    Setas sobem e descem na lista; um clique escolhe e gera <<NomeEscolhido>>.
    """
    todas = opcoes_nome_comodo(nomes_dos_outros, nome_atual)
    var.set("" if nome_automatico(nome_atual) else nome_atual)
    campo = ttk.Entry(parent, textvariable=var, width=18, **opcoes)
    cores = cores_tema(parent)
    janela = campo.winfo_toplevel()
    lista = tk.Listbox(
        janela,
        activestyle="none",
        takefocus=0,
        exportselection=False,
        relief="solid",
        borderwidth=1,
        highlightthickness=0,
        font=("Segoe UI", 9),
        bg=cores.fundo_cartao,
        fg=cores.texto,
        selectbackground=cores.titulo,
        selectforeground="#ffffff",
    )
    campo.opcoes_nome = todas
    campo.lista_nomes = lista
    visiveis: list[str] = []

    def marcar(i):
        lista.selection_clear(0, "end")
        if i is not None and 0 <= i < len(visiveis):
            lista.selection_set(i)
            lista.see(i)

    def marcado():
        sel = lista.curselection()
        return visiveis[sel[0]] if sel else None

    def posicionar():
        if not visiveis or not campo.winfo_ismapped():
            lista.place_forget()
            return
        lista.configure(height=len(visiveis))
        janela.update_idletasks()
        altura = lista.winfo_reqheight()
        y_campo = campo.winfo_rooty() - janela.winfo_rooty()
        cabe_embaixo = y_campo + campo.winfo_height() + altura <= janela.winfo_height()
        if cabe_embaixo:
            lista.place(in_=campo, x=0, rely=1, y=-1, relwidth=1, anchor="nw")
        else:
            lista.place(in_=campo, x=0, rely=0, y=1, relwidth=1, anchor="sw")
        lista.lift()

    def filtrar(_e=None):
        digitado = _sem_acento(var.get().strip())
        if digitado:
            comeca = [n for n in todas if _sem_acento(n).startswith(digitado)]
            contem = [n for n in todas if n not in comeca and digitado in _sem_acento(n)]
            novos = comeca + contem
        else:
            novos = list(todas)
        visiveis[:] = novos
        lista.delete(0, "end")
        for nome in novos:
            lista.insert("end", " " + nome)  # folga da borda
        marcar(0 if digitado and novos else None)
        posicionar()

    def mover(passo):
        if not visiveis:
            return "break"
        sel = lista.curselection()
        i = 0 if not sel else min(max(sel[0] + passo, 0), len(visiveis) - 1)
        marcar(i)
        return "break"

    def ao_digitar(evento):
        if evento.keysym in ("Return", "KP_Enter", "Escape", "Up", "Down", "Tab"):
            return
        filtrar()

    def ao_passar(evento):
        if visiveis:
            marcar(lista.nearest(evento.y))

    def ao_clicar(evento):
        if visiveis:
            var.set(visiveis[lista.nearest(evento.y)])
            marcar(None)
            campo.event_generate("<<NomeEscolhido>>")
        return "break"

    campo.nome_marcado = marcado
    campo.bind("<KeyRelease>", ao_digitar, add="+")
    campo.bind("<Down>", lambda _e: mover(1), add="+")
    campo.bind("<Up>", lambda _e: mover(-1), add="+")
    campo.bind("<Map>", lambda _e: campo.after_idle(posicionar), add="+")
    campo.bind("<Destroy>", lambda _e: lista.destroy() if lista.winfo_exists() else None, add="+")
    lista.bind("<Motion>", ao_passar)
    lista.bind("<Button-1>", ao_clicar)
    lista.bind("<ButtonRelease-1>", lambda _e: "break")
    filtrar()
    return campo


def nome_do_campo(campo) -> str:
    """Nome marcado na lista; sem marcação, o texto digitado (completado se der)."""
    marcado = getattr(campo, "nome_marcado", lambda: None)()
    if marcado:
        return marcado
    return completar_nome_comodo(campo.get(), getattr(campo, "opcoes_nome", ()))


def foco_no_campo_nome(campo) -> bool:
    """True se o foco ainda está no campo."""
    try:
        return str(campo.tk.call("focus")).startswith(str(campo))
    except tk.TclError:
        return False


def _sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in texto if not unicodedata.combining(c)).casefold()


class PreviaDesenho2D(tk.Frame):
    """Canvas só de leitura da planta salva no orçamento."""

    def __init__(self, parent, *, largura=340, altura=260):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cores = cores
        self._camadas = {
            "externa": ([], False),
            "hall": ([], False),
        }
        self.canvas = tk.Canvas(
            self,
            width=largura,
            height=altura,
            bg="#fbfcfd",
            highlightthickness=1,
            highlightbackground=cores.borda_suave,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._ao_configurar)
        self._texto_vazio = "Sem planta"

    def definir(self, dados):
        self._camadas = dict_para_camadas(dados)
        self._redesenhar()

    def _ao_configurar(self, _event=None):
        self._redesenhar()

    def _redesenhar(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 8 or h < 8:
            return
        c.delete("all")
        cores = self._cores
        c.create_rectangle(0, 0, w, h, fill="#fbfcfd", outline="")
        todos: list[Ponto] = []
        for pts, _fechado in self._camadas.values():
            todos.extend(pts)
        if len(todos) < 2:
            c.create_text(
                w / 2,
                h / 2,
                text=self._texto_vazio,
                fill=cores.texto_suave,
                font=("Segoe UI", 9),
                justify="center",
                width=max(120, w - 24),
            )
            return
        xs = [p.x for p in todos]
        ys = [p.y for p in todos]
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        dx = max(maxx - minx, 0.5)
        dy = max(maxy - miny, 0.5)
        margem = 28
        zoom = min((w - 2 * margem) / dx, (h - 2 * margem) / dy)
        zoom = max(zoom, 1e-6)
        cx, cy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
        ox = w / 2.0 - cx * zoom
        oy = h / 2.0 + cy * zoom

        def tela(p: Ponto) -> tuple[float, float]:
            return ox + p.x * zoom, oy - p.y * zoom

        for nome, cor, fill in (
            ("externa", COR_EXTERNA, "#d7e8f2"),
            ("hall", COR_HALL, "#c8e6c9"),
        ):
            pts, fechado = self._camadas.get(nome, ([], False))
            if fechado and len(pts) >= 3:
                coords = []
                for p in pts:
                    coords.extend(tela(p))
                c.create_polygon(*coords, fill=fill, outline="", stipple="gray25")
            for a, b in _pares(pts, fechado=fechado):
                x1, y1 = tela(a)
                x2, y2 = tela(b)
                c.create_line(x1, y1, x2, y2, fill=cor, width=2)
        c.create_text(
            8,
            h - 6,
            text="Planta baixa",
            anchor="sw",
            fill=cores.texto_suave,
            font=("Segoe UI", 8),
        )


def _area_assinada_xy(pts: list[tuple[float, float]]) -> float:
    soma = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        soma += x1 * y2 - x2 * y1
    return soma / 2.0


# Vista isométrica: mesma "folha de papel" e mesmo azul da planta baixa.
_ISO_PAPEL = "#fbfcfd"
_ISO_TOPO = "#e9f4f9"
_ISO_PAREDE_CLARA = "#d6eaf4"
_ISO_PAREDE_ESCURA = "#93bcd2"
_ISO_SOMBRA = "#e3e8ec"
_ISO_DESTAQUE = "#f4b860"
_ISO_DESTAQUE_LINHA = "#c77700"
# Luz vinda da frente e da esquerda de quem olha (coordenadas já giradas).
_ISO_LUZ = (-0.6, -0.8)


def _misturar_hex(cor_a: str, cor_b: str, fator: float) -> str:
    """Cor entre cor_a (fator 0) e cor_b (fator 1)."""
    fator = max(0.0, min(1.0, fator))
    a = [int(cor_a[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(cor_b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * fator):02x}" for x, y in zip(a, b))


def _ordem_paredes(paredes: list[tuple]) -> list[int]:
    """Ordem de desenho das paredes visíveis, da mais distante para a mais próxima.

    paredes: [(rx_a, ry_a, rx_b, ry_b)] com a planta já girada; quanto maior
    ry, mais longe de quem olha. As paredes são verticais e não se cruzam
    (planta simples), então basta comparar, onde duas se sobrepõem na
    horizontal da tela, qual está mais longe. Isso dá uma ordem exata.
    """

    def ry_em(parede, x):
        xa, ya, xb, yb = parede
        if abs(xb - xa) < 1e-12:
            return max(ya, yb)
        return ya + (yb - ya) * (x - xa) / (xb - xa)

    n = len(paredes)
    depois_de = [[] for _ in range(n)]  # i deve vir antes de cada j listado
    pendentes = [0] * n
    for i in range(n):
        ai, bi = sorted((paredes[i][0], paredes[i][2]))
        for j in range(i + 1, n):
            aj, bj = sorted((paredes[j][0], paredes[j][2]))
            inicio, fim = max(ai, aj), min(bi, bj)
            if fim - inicio <= 1e-9:
                continue
            meio = (inicio + fim) / 2.0
            if ry_em(paredes[i], meio) >= ry_em(paredes[j], meio):
                longe, perto = i, j
            else:
                longe, perto = j, i
            depois_de[longe].append(perto)
            pendentes[perto] += 1
    fila = sorted(
        (i for i in range(n) if pendentes[i] == 0),
        key=lambda i: -max(paredes[i][1], paredes[i][3]),
    )
    ordem = []
    while fila:
        i = fila.pop(0)
        ordem.append(i)
        for j in depois_de[i]:
            pendentes[j] -= 1
            if pendentes[j] == 0:
                fila.append(j)
    if len(ordem) < n:  # não deveria acontecer; garante que nada suma
        resto = [i for i in range(n) if i not in ordem]
        resto.sort(key=lambda i: -max(paredes[i][1], paredes[i][3]))
        ordem.extend(resto)
    return ordem


class VistaIsometricaBloco(tk.Frame):
    """Bloco em 3D (isométrico) a partir da planta externa.

    Desenhado com polígonos do próprio Canvas: paredes da mais distante para a
    mais próxima, a laje da cobertura sobre elas e, por fim, a platibanda (um
    muro fino na borda da laje). Cada parte recebe uma etiqueta
    ("paredes", "platibanda", "cobertura", "pavimentos", "beiral") para poder ser
    destacada.
    """

    def __init__(self, parent, *, largura=340, altura=168):
        cores = cores_tema(parent)
        super().__init__(parent, bg=cores.fundo)
        self._cores = cores
        self._pontos: list[Ponto] = []
        self._fechado = False
        self._pe_direito = 0.0
        self._pavimentos = 0
        self._platibanda = 0.0
        self._blocos = 1
        self._destaque: str | None = None
        self._angulo = math.radians(-38)
        self._arrastando = False
        self._ultimo_x = 0
        self._job_giro = None
        self._var_linhas = tk.BooleanVar(value=True)
        self.canvas = tk.Canvas(
            self,
            width=largura,
            height=altura,
            bg=_ISO_PAPEL,
            highlightthickness=1,
            highlightbackground=cores.borda_suave,
            highlightcolor=cores.borda_suave,
            takefocus=0,
            cursor="fleur",
        )
        self.canvas.pack(fill="both", expand=True)
        _configurar_checkbutton_plano(
            ttk.Style(self),
            "Iso.TCheckbutton",
            _ISO_PAPEL,
            cores.texto_suave,
        )
        ttk.Checkbutton(
            self.canvas,
            text="Linhas",
            variable=self._var_linhas,
            command=self._redesenhar,
            style="Iso.TCheckbutton",
            takefocus=False,
        ).place(relx=1.0, rely=1.0, anchor="se", x=-8, y=-4)
        self.canvas.bind("<Configure>", lambda _e: self._redesenhar())
        self.canvas.bind("<ButtonPress-1>", self._iniciar_giro)
        self.canvas.bind("<B1-Motion>", self._girar)
        self.canvas.bind("<ButtonRelease-1>", self._soltar_giro)

    def definir(
        self,
        pontos,
        fechado,
        pe_direito: float,
        pavimentos: float,
        *,
        platibanda: float = 0.0,
        blocos: float = 1,
    ) -> None:
        self._pontos = list(pontos or [])
        self._fechado = bool(fechado) and len(self._pontos) >= 3
        try:
            self._pe_direito = max(0.0, float(pe_direito or 0))
        except (TypeError, ValueError):
            self._pe_direito = 0.0
        try:
            self._pavimentos = max(0, int(round(float(pavimentos or 0))))
        except (TypeError, ValueError):
            self._pavimentos = 0
        try:
            self._platibanda = max(0.0, float(platibanda or 0))
        except (TypeError, ValueError):
            self._platibanda = 0.0
        try:
            self._blocos = max(1, int(round(float(blocos or 1))))
        except (TypeError, ValueError):
            self._blocos = 1
        self._redesenhar()

    def destacar(self, parte: str | None) -> None:
        """Acende uma parte do bloco (None apaga o destaque)."""
        if parte == self._destaque:
            return
        self._destaque = parte
        self._redesenhar()

    def _iniciar_giro(self, event):
        self._arrastando = True
        self._ultimo_x = event.x

    def _girar(self, event):
        if not self._arrastando:
            return
        self._angulo += (event.x - self._ultimo_x) * 0.012
        self._ultimo_x = event.x
        self._pedir_redesenho()

    def _soltar_giro(self, _event):
        self._arrastando = False

    def _pedir_redesenho(self):
        if self._job_giro is not None:
            return
        self._job_giro = self.after(16, self._executar_redesenho)

    def _executar_redesenho(self):
        self._job_giro = None
        self._redesenhar()

    def _redesenhar(self):
        c = self.canvas
        try:
            w, h = c.winfo_width(), c.winfo_height()
        except tk.TclError:
            return
        if w < 8 or h < 8:
            return
        c.delete("all")
        if not self._fechado:
            self._mensagem(c, w, h, "Sem planta")
            return
        if self._pe_direito <= 0 or self._pavimentos <= 0:
            self._mensagem(c, w, h, "Sem pé-direito ou pavimentos")
            return

        pe = self._pe_direito
        pav = self._pavimentos
        altura_pav = pe * pav
        altura_total = altura_pav + self._platibanda
        cos_a = math.cos(self._angulo)
        sin_a = math.sin(self._angulo)

        contorno = [(p.x, p.y) for p in self._pontos]
        if _area_assinada_xy(contorno) < 0:
            contorno.reverse()
        # Planta girada: rx = horizontal da tela, ry = profundidade (maior = mais longe).
        girado = [(x * cos_a - y * sin_a, x * sin_a + y * cos_a) for x, y in contorno]
        n = len(girado)

        # Sombra no chão: o contorno "arrastado" para trás e para a direita.
        desloc_x, desloc_y = 0.45 * altura_total, 0.6 * altura_total
        sombra = [(x + desloc_x, y + desloc_y) for x, y in girado]

        def proj(rx, ry, z):
            return rx, ry * 0.5 + z

        amostras = [proj(x, y, 0.0) for x, y in girado]
        amostras += [proj(x, y, altura_total) for x, y in girado]
        amostras += [proj(x, y, 0.0) for x, y in sombra]
        minx = min(a[0] for a in amostras)
        maxx = max(a[0] for a in amostras)
        miny = min(a[1] for a in amostras)
        maxy = max(a[1] for a in amostras)
        margem, margem_baixo = 14, 26  # embaixo: espaço para o título e "Linhas"
        zoom = min(
            (w - 2 * margem) / max(maxx - minx, 0.5),
            (h - margem - margem_baixo) / max(maxy - miny, 0.5),
        )
        zoom = max(zoom, 1e-6)
        ox = w / 2.0 - (minx + maxx) / 2.0 * zoom
        oy = margem + maxy * zoom

        def tela(rx, ry, z):
            sx, sy = proj(rx, ry, z)
            return ox + sx * zoom, oy - sy * zoom

        linhas = self._var_linhas.get()
        cor_linha = COR_EXTERNA if linhas else ""
        destaque = self._destaque

        def cores_parte(parte, fill):
            if destaque == parte:
                # Mistura com o tom da face para o destaque não achatar o volume.
                return _misturar_hex(fill, _ISO_DESTAQUE, 0.72), _ISO_DESTAQUE_LINHA
            return fill, cor_linha

        c.create_rectangle(0, 0, w, h, fill=_ISO_PAPEL, outline="")

        # 1) Sombra (sem contorno; os pedaços se juntam numa mancha só).
        pts_sombra = []
        for x, y in sombra:
            pts_sombra.extend(tela(x, y, 0.0))
        c.create_polygon(*pts_sombra, fill=_ISO_SOMBRA, outline="")
        for i in range(n):
            a, b = girado[i], girado[(i + 1) % n]
            sa, sb = sombra[i], sombra[(i + 1) % n]
            c.create_polygon(
                *tela(a[0], a[1], 0.0), *tela(b[0], b[1], 0.0),
                *tela(sb[0], sb[1], 0.0), *tela(sa[0], sa[1], 0.0),
                fill=_ISO_SOMBRA, outline="",
            )

        # 2) Prédio até a laje: paredes viradas para quem olha (da mais distante
        #    para a mais próxima) e a laje por cima delas.
        trechos = []  # (segmento, normal para fora, tom do lado de fora)
        for i in range(n):
            (ax, ay), (bx, by) = girado[i], girado[(i + 1) % n]
            comp = math.hypot(bx - ax, by - ay)
            if comp < 1e-9:
                continue
            normal_x, normal_y = (by - ay) / comp, -(bx - ax) / comp  # para fora
            luz = normal_x * _ISO_LUZ[0] + normal_y * _ISO_LUZ[1]
            tom = _misturar_hex(_ISO_PAREDE_ESCURA, _ISO_PAREDE_CLARA, (luz + 1.0) / 2.0)
            trechos.append(((ax, ay, bx, by), normal_y, tom))
        frente = [t for t in trechos if t[1] < -1e-9]
        for indice in _ordem_paredes([t[0] for t in frente]):
            (ax, ay, bx, by), _ny, tom = frente[indice]
            fill, contorno_cor = cores_parte("paredes", tom)
            c.create_polygon(
                *tela(ax, ay, 0.0), *tela(bx, by, 0.0),
                *tela(bx, by, altura_pav), *tela(ax, ay, altura_pav),
                fill=fill, outline=contorno_cor, tags=("paredes",),
            )
            if linhas or destaque == "pavimentos":
                cor_pav = _ISO_DESTAQUE_LINHA if destaque == "pavimentos" else COR_EXTERNA
                largura_pav = 2 if destaque == "pavimentos" else 1
                for andar in range(1, pav):
                    z = andar * pe
                    c.create_line(
                        *tela(ax, ay, z), *tela(bx, by, z),
                        fill=cor_pav, width=largura_pav, tags=("pavimentos",),
                    )
            if destaque == "pe_direito":
                # Pé-direito é a altura de um pavimento: as arestas verticais
                # do térreo, do chão até a primeira laje. Desenhadas junto com
                # a parede, a parede seguinte (mais próxima) já as encobre.
                for x, y in ((ax, ay), (bx, by)):
                    c.create_line(
                        *tela(x, y, 0.0), *tela(x, y, pe),
                        fill=_ISO_DESTAQUE_LINHA, width=3, tags=("pe_direito",),
                    )
        pts_laje = []
        for x, y in girado:
            pts_laje.extend(tela(x, y, altura_pav))
        fill_t, contorno_t = cores_parte("cobertura", _ISO_TOPO)
        c.create_polygon(*pts_laje, fill=fill_t, outline=contorno_t, tags=("cobertura",))

        # 3) Platibanda: um muro fino na borda da laje. Nos trechos da frente
        #    aparece o lado de fora; nos do fundo, o lado de dentro (voltado para
        #    a laje). Tudo aqui fica acima da laje, então vem depois dela; entre
        #    si, os trechos seguem a mesma ordem do mais distante ao mais próximo.
        if self._platibanda > 0:
            visiveis = [t for t in trechos if abs(t[1]) > 1e-9]
            for indice in _ordem_paredes([t[0] for t in visiveis]):
                (ax, ay, bx, by), normal_y, tom = visiveis[indice]
                if normal_y < 0:  # lado de fora
                    base = _misturar_hex(tom, COR_EXTERNA, 0.22)
                else:  # lado de dentro: na sombra do próprio muro
                    base = _misturar_hex(_ISO_PAREDE_ESCURA, COR_EXTERNA, 0.18)
                fill_p, contorno_p = cores_parte("platibanda", base)
                c.create_polygon(
                    *tela(ax, ay, altura_pav), *tela(bx, by, altura_pav),
                    *tela(bx, by, altura_total), *tela(ax, ay, altura_total),
                    fill=fill_p, outline=contorno_p, tags=("platibanda",),
                )

        # Beiral/calha é uma medida linear: acende só o contorno mais alto.
        # Por ser a linha mais alta, nada fica na frente dela em nenhum ângulo.
        if destaque == "beiral":
            pts_borda = []
            for x, y in girado:
                pts_borda.extend(tela(x, y, altura_total))
            pts_borda.extend(pts_borda[:2])
            c.create_line(
                *pts_borda, fill=_ISO_DESTAQUE_LINHA, width=3, tags=("beiral",)
            )

        # 4) Selo com a quantidade de blocos (quadrado, no canto).
        if self._blocos > 1:
            item = c.create_text(
                10, 9, text=f"{self._blocos} blocos", anchor="nw",
                fill=self._cores.texto_suave, font=("Segoe UI", 8),
            )
            x1, y1, x2, y2 = c.bbox(item)
            caixa = c.create_rectangle(
                x1 - 4, y1 - 2, x2 + 4, y2 + 2,
                fill=_ISO_PAPEL, outline=self._cores.borda_suave,
            )
            c.tag_lower(caixa, item)

        c.create_text(
            8,
            h - 6,
            text="Visão isométrica",
            anchor="sw",
            fill=self._cores.texto_suave,
            font=("Segoe UI", 8),
        )

    def _mensagem(self, canvas, largura, altura, texto):
        canvas.create_rectangle(0, 0, largura, altura, fill=_ISO_PAPEL, outline="")
        canvas.create_text(
            largura / 2,
            altura / 2,
            text=texto,
            fill=self._cores.texto_suave,
            font=("Segoe UI", 9),
            justify="center",
            width=max(120, largura - 24),
        )
