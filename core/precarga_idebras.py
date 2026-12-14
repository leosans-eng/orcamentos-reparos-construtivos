"""Conexão única com o Idebras, iniciada em segundo plano após o login no ORC.

Quando a Área Privativa abre, a sessão e a lista de conjuntos já estão prontas.
"""

from __future__ import annotations

import threading

from core.idebras_client import ConjuntoIdebras, IdebrasClient

_cliente: IdebrasClient | None = None
_trava_cliente = threading.Lock()
# Se o módulo abrir no meio da conexão, espera a que já está em andamento.
_trava_carga = threading.Lock()


def obter_cliente() -> IdebrasClient:
    global _cliente
    with _trava_cliente:
        if _cliente is None:
            _cliente = IdebrasClient()
        return _cliente


def conjuntos_prontos() -> list[ConjuntoIdebras]:
    """Conjuntos já carregados (lista vazia se ainda não houver). Não acessa a rede."""
    return list(obter_cliente().conjuntos)


def carregar_conjuntos() -> list[ConjuntoIdebras]:
    """Conjuntos do Idebras. Só acessa a rede se ainda não tiverem sido carregados."""
    cliente = obter_cliente()
    with _trava_carga:
        if not cliente.conjuntos:
            cliente.listar_conjuntos()
        return list(cliente.conjuntos)


def iniciar_precarga_idebras() -> None:
    def trabalho():
        try:
            carregar_conjuntos()
        except Exception as exc:
            # Sem aviso ao usuário: a Área Privativa tenta de novo ao abrir.
            print(f"[ORC] Idebras indisponível na abertura: {exc}")

    threading.Thread(target=trabalho, daemon=True).start()
