"""Comparação de textos para filtros e buscas.

Ignora acentos e maiúsculas: "AGUA" encontra "Água", "acao" encontra "AÇÃO".
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache


@lru_cache(maxsize=4096)
def texto_busca(texto) -> str:
    """Versão do texto boa para comparar: sem acento, minúscula e sem espaços extras."""
    if texto is None:
        return ""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.casefold().split())


def contem(consulta: str, *textos) -> bool:
    """A consulta aparece em algum dos textos (ignorando acentos e maiúsculas)?"""
    alvo = texto_busca(consulta)
    if not alvo:
        return True
    return any(alvo in texto_busca(t) for t in textos)
