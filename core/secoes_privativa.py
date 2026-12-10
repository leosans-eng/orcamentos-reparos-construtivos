"""Seções (títulos) da planilha da Área Privativa."""

from __future__ import annotations

from core.app_state import NOMES_GRUPOS_REPARO
from core.orcamento_customizado import arredondar

GRUPO_REPINTURA = "repintura"
TITULO_REPINTURA = "Repintura após intervenções"

_TITULOS = {**NOMES_GRUPOS_REPARO, GRUPO_REPINTURA: TITULO_REPINTURA}
_GRUPOS = {titulo.casefold(): grupo for grupo, titulo in _TITULOS.items()}


def titulos_padrao() -> list[str]:
    return list(_TITULOS.values())


def titulo_do_grupo(grupo: str) -> str:
    """Título legível do grupo gravado no cadastro. Texto livre volta como está."""
    grupo = str(grupo or "").strip()
    return _TITULOS.get(grupo, grupo)


def grupo_do_titulo(titulo: str) -> str:
    """Contrário de titulo_do_grupo: o que deve ser gravado no cadastro."""
    titulo = str(titulo or "").strip()
    return _GRUPOS.get(titulo.casefold(), titulo)


def _ordem(titulo: str) -> int:
    if titulo == TITULO_REPINTURA.upper():
        return 4
    if "ACOMPANHAMENTO" in titulo:
        return 1
    if "PISOS" in titulo or "AZULEJOS" in titulo:
        return 2
    if "ENTULHO" in titulo or "LIMPEZA" in titulo:
        return 5
    return 3


def organizar_secoes(linhas: list[dict]) -> list[tuple[str, float, list[dict]]]:
    """Junta os itens em (título, subtotal, itens), na ordem da planilha.

    Cada título sai uma vez só, qualquer que seja a ordem em que as anomalias
    foram adicionadas.
    """
    secoes: dict[str, list[dict]] = {}
    for linha in linhas:
        grupo = linha["Anomalia"]
        if linha["Grupo Planilha"] == GRUPO_REPINTURA:
            grupo = GRUPO_REPINTURA
        secoes.setdefault(titulo_do_grupo(grupo).upper(), []).append(linha)
    return [
        (titulo, arredondar(sum(item["Total s/ BDI"] for item in itens)), itens)
        for titulo, itens in sorted(secoes.items(), key=lambda par: _ordem(par[0]))
    ]
