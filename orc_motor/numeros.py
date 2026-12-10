"""Números do orçamento: conversão para Decimal e o único arredondamento do pacote."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from math import isfinite

CASAS_DINHEIRO = 2


def para_decimal(valor) -> Decimal:
    """Converte int, float, str ou Decimal em Decimal.

    O float passa por um texto com 10 casas, como o ORC sempre fez: assim
    2,675 (que no binário é 2,67499999…) continua sendo 2,675.
    """
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, bool):
        raise TypeError("Valor lógico não é número.")
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        if not isfinite(valor):
            raise ValueError(f"Número inválido: {valor}")
        return Decimal(f"{valor:.10f}")
    if isinstance(valor, str):
        try:
            return Decimal(valor.strip())
        except InvalidOperation:
            raise ValueError(f"Número inválido: {valor!r}") from None
    raise TypeError(f"Tipo não numérico: {type(valor).__name__}")


def arredondar(valor, casas: int = CASAS_DINHEIRO) -> Decimal:
    """Arredondamento comercial (0,005 sobe), igual à calculadora e ao Excel."""
    return para_decimal(valor).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
