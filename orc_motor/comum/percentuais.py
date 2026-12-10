"""Percentuais da aba 1 (pintura da fachada, telhas…) que saem das anomalias.

Cada percentual é o maior entre as anomalias que o afetam naquela estrutura;
sem nenhuma, fica vazio.
"""

from __future__ import annotations

from typing import Iterable, Iterator

from orc_motor.comum.anomalias import (
    obter_reparo,
    percentuais_aba1_validos,
    percentuais_dos_fatores,
)
from orc_motor.comum.calculos import numero
from orc_motor.comum.condominio import (
    CHAVES_PCT_CONDOMINIO,
    CHAVES_PCT_ESTRUTURA,
    CHAVES_PCT_SO_RESIDENCIAL,
    LOCAL_CONDOMINIO,
    LOCAL_RESIDENCIAL,
    estruturas_do_local,
    local_valido,
    residencial,
)


def campos_percentuais(dados: dict) -> Iterator[tuple[str, str]]:
    """(id da estrutura ou "condominio", chave) de cada percentual da aba 1."""
    for estrutura in (dados or {}).get("estruturas") or []:
        for chave in CHAVES_PCT_ESTRUTURA:
            if residencial(estrutura) or chave not in CHAVES_PCT_SO_RESIDENCIAL:
                yield estrutura.get("id"), chave
    for chave in CHAVES_PCT_CONDOMINIO:
        yield LOCAL_CONDOMINIO, chave


def percentuais_do_reparo(reparo: dict | None, etapas_por_id=None) -> list[str]:
    """Percentuais da aba 1 que o reparo afeta: os que ele declara (ex.: pintura
    da fachada) e os que a fórmula dele usa (ex.: telhas)."""
    reparo = reparo or {}
    chaves = set(percentuais_aba1_validos(reparo.get("percentuais_aba1")))
    chaves.update(percentuais_dos_fatores(reparo, etapas_por_id))
    return sorted(chaves)


def anomalias_por_campo(
    dados: dict, anomalias: Iterable[dict], catalogo: dict, etapas_por_id=None
) -> dict[tuple[str, str], list[tuple[float, str]]]:
    """(origem, chave) → [(percentual, nome da anomalia)] das que afetam o campo."""
    campos: dict[tuple[str, str], list[tuple[float, str]]] = {
        campo: [] for campo in campos_percentuais(dados)
    }
    ids_por_local: dict[str, list] = {}
    for anomalia in anomalias or []:
        reparo = obter_reparo(
            anomalia.get("nome") or "", anomalia.get("reparo_id") or "", catalogo
        )
        chaves = percentuais_do_reparo(reparo, etapas_por_id)
        if not chaves:
            continue
        valor = numero(anomalia.get("percentual") or "100", percentual=True)
        local = local_valido(dados, str(anomalia.get("local") or LOCAL_RESIDENCIAL))
        if local not in ids_por_local:
            ids_por_local[local] = [e.get("id") for e in estruturas_do_local(dados, local)]
        origens = list(ids_por_local[local])
        # Caixas: anomalias dos blocos residenciais ou do condomínio inteiro.
        if local in (LOCAL_RESIDENCIAL, LOCAL_CONDOMINIO):
            origens.append(LOCAL_CONDOMINIO)
        nome = str(anomalia.get("nome") or "anomalia")
        for origem in origens:
            for chave in chaves:
                if (origem, chave) in campos:
                    campos[(origem, chave)].append((valor, nome))
    return campos


def percentuais_automaticos(
    dados: dict, anomalias: Iterable[dict], catalogo: dict, etapas_por_id=None
) -> dict[tuple[str, str], float]:
    """(origem, chave) → percentual. Só os campos afetados por alguma anomalia."""
    campos = anomalias_por_campo(dados, anomalias, catalogo, etapas_por_id)
    return {campo: max(lista)[0] for campo, lista in campos.items() if lista}
