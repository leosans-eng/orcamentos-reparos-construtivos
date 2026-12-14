"""Recarga de catálogo da API sem bloquear a interface Tkinter."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class _RecarregadorBase:
    def __init__(
        self,
        widget,
        *,
        obter_cache,
        carregar_rede,
        ao_aplicar,
        ao_erro=None,
        ao_inicio=None,
        ao_fim=None,
    ):
        self._widget = widget
        self._obter_cache = obter_cache
        self._carregar_rede = carregar_rede
        self._ao_aplicar = ao_aplicar
        self._ao_erro = ao_erro
        self._ao_inicio = ao_inicio
        self._ao_fim = ao_fim
        self._em_andamento = False
        self._pendente: dict | None = None

    def solicitar(self, *, forcar_rede: bool = False, avisar_erro: bool = True) -> None:
        if not forcar_rede:
            cache = self._obter_cache()
            if cache is not None:
                self._ao_aplicar(cache)

        if self._em_andamento:
            if forcar_rede:
                self._pendente = {
                    "forcar_rede": True,
                    "avisar_erro": avisar_erro,
                }
            return
        self._em_andamento = True
        if self._ao_inicio is not None:
            self._ao_inicio()

        def trabalho():
            erro: str | None = None
            dados = None
            try:
                dados = self._carregar_rede()
            except Exception as exc:
                erro = str(exc) or "Não foi possível atualizar os dados."

            def concluir():
                try:
                    if erro is not None:
                        if self._ao_erro is not None:
                            self._ao_erro(erro, avisar_erro)
                    elif dados is not None:
                        self._ao_aplicar(dados)
                finally:
                    self._em_andamento = False
                    if self._ao_fim is not None:
                        try:
                            self._ao_fim()
                        except Exception:
                            pass
                    pendente = self._pendente
                    self._pendente = None
                    if pendente is not None:
                        self.solicitar(**pendente)

            try:
                self._widget.after(0, concluir)
            except Exception:
                self._em_andamento = False

        threading.Thread(target=trabalho, daemon=True).start()

    @property
    def em_andamento(self) -> bool:
        return self._em_andamento


class RecarregadorCatalogo(_RecarregadorBase):
    def __init__(
        self,
        widget,
        *,
        obter_cache: Callable[[], dict | None],
        carregar_rede: Callable[[], dict],
        ao_aplicar: Callable[[dict], None],
        ao_erro: Callable[[str, bool], None] | None = None,
        ao_inicio: Callable[[], None] | None = None,
        ao_fim: Callable[[], None] | None = None,
    ):
        super().__init__(
            widget,
            obter_cache=obter_cache,
            carregar_rede=carregar_rede,
            ao_aplicar=ao_aplicar,
            ao_erro=ao_erro,
            ao_inicio=ao_inicio,
            ao_fim=ao_fim,
        )


class RecarregadorLista(_RecarregadorBase):
    """Recarga de listas da API sem bloquear a interface Tkinter."""

    def __init__(
        self,
        widget,
        *,
        obter_cache: Callable[[], list | None],
        carregar_rede: Callable[[], list],
        ao_aplicar: Callable[[list], None],
        ao_erro: Callable[[str, bool], None] | None = None,
        ao_inicio: Callable[[], None] | None = None,
        ao_fim: Callable[[], None] | None = None,
    ):
        super().__init__(
            widget,
            obter_cache=obter_cache,
            carregar_rede=carregar_rede,
            ao_aplicar=ao_aplicar,
            ao_erro=ao_erro,
            ao_inicio=ao_inicio,
            ao_fim=ao_fim,
        )


class VigiaCatalogoAnomalias:
    """Traz anomalias cadastradas no servidor sem precisar reabrir o ORC.

    `verificar()` pergunta ao servidor só a versão do catálogo, em segundo
    plano. Se mudou, baixa o catálogo e entrega para `ao_aplicar` na thread
    da interface. Chamadas muito próximas são ignoradas.
    """

    INTERVALO_S = 20

    def __init__(self, widget, ctx, area: str, *, carregar, ao_aplicar):
        self._widget = widget
        self._ctx = ctx
        self._area = area
        self._carregar = carregar
        self._ao_aplicar = ao_aplicar
        self._em_andamento = False
        self._ultima = 0.0

    def verificar(self, *, agora: bool = False) -> None:
        from core import catalogos_anomalias_storage as catalogos

        if catalogos.modo_local() or self._em_andamento:
            return
        if not agora and time.monotonic() - self._ultima < self.INTERVALO_S:
            return
        self._em_andamento = True
        self._ultima = time.monotonic()
        self._ctx.iniciar_consumo_fila_ui()

        def aplicar(dados):
            try:
                if self._widget.winfo_exists():
                    self._ao_aplicar(dados)
            finally:
                self._em_andamento = False

        def trabalho():
            dados = None
            try:
                if catalogos.mudou_no_servidor(self._area):
                    dados = self._carregar()
            except Exception as exc:
                print(f"[ORC] Falha ao conferir o catálogo {self._area}: {exc}")
            if dados is None:
                self._em_andamento = False
                return
            self._ctx._agendar_na_janela(lambda: aplicar(dados))

        threading.Thread(target=trabalho, daemon=True).start()
