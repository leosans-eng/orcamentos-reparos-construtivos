"""Lista fixa de cômodos da Área Privativa."""

from __future__ import annotations

import html
import re
import unicodedata

COMODOS_PRIVATIVA = (
    "Sala",
    "Circulação",
    "Dormitório 1",
    "Dormitório 2",
    "Banheiro",
    "Cozinha",
    "Área de Serviço",
    "Área Externa",
    "Varanda",
    "Residência Inteira",
)


def normalizar_ambiente(texto: str | None) -> str:
    """Sem acento, sem espaço sobrando e em maiúsculas, para comparar nomes."""
    if texto is None:
        return ""
    texto = html.unescape(str(texto)).strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).upper()


_POR_CHAVE = {normalizar_ambiente(nome): nome for nome in COMODOS_PRIVATIVA}


def comodo_do_ambiente(nome: str | None) -> str | None:
    """Cômodo da lista que corresponde a um ambiente do Idebras (None se nenhum)."""
    chave = normalizar_ambiente(nome)
    if chave in _POR_CHAVE:
        return _POR_CHAVE[chave]
    if chave.startswith("COZINHA/") and "AREA DE SERVICO" in chave:
        return "Cozinha"
    if chave.startswith("CIRCULACAO"):
        return "Circulação"
    return None
