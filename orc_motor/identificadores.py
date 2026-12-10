"""Ids fixos das anomalias e dos itens dos catálogos.

O id fica gravado no próprio catálogo, e continua o mesmo quando a anomalia muda
de nome. Um catálogo antigo, ainda sem ids, recebe ids derivados dos nomes: dão
sempre os mesmos, em qualquer computador, até alguém salvar o catálogo no ORC.
"""

from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Iterable

# Nunca mudar: todos os ids derivados saem daqui.
_ESPACO = uuid.UUID("5b0f3a52-5d0c-4a53-9d5e-0c5f8c1f7a64")


def novo_id() -> str:
    return str(uuid.uuid4())


def id_derivado(*partes) -> str:
    return str(uuid.uuid5(_ESPACO, "\n".join(str(parte).strip() for parte in partes)))


def _atribuir(registros: Iterable[tuple[dict, tuple]]) -> None:
    """Dá um id a cada registro que não tem, ou que repete o de outro."""
    usados: set[str] = set()
    sem_id = []
    for registro, partes in registros:
        ident = str(registro.get("id") or "").strip()
        if ident and ident not in usados:
            usados.add(ident)
            registro["id"] = ident
        else:
            sem_id.append((registro, partes))
    # Só depois dos gravados: um id derivado não pode tomar o de uma anomalia
    # renomeada, se alguém criar outra com o nome antigo dela.
    for registro, partes in sem_id:
        n = 1
        while (ident := id_derivado(*partes, n)) in usados:
            n += 1
        usados.add(ident)
        registro["id"] = ident


def _dicts(valores) -> list[dict]:
    return [v for v in valores or () if isinstance(v, dict)]


def _codigo(item: dict) -> str:
    return str(
        item.get("codigo_sinapi")
        or item.get("codigo")
        or item.get("composicao_catalogo_id")
        or ""
    )


def _anomalias(dados: dict, area: str) -> dict[str, dict]:
    anomalias = dados.get("anomalias")
    if not isinstance(anomalias, dict):
        return {}
    validas = {nome: a for nome, a in anomalias.items() if isinstance(a, dict)}
    _atribuir((a, (area, "anomalia", nome)) for nome, a in validas.items())
    return validas


def com_ids_privativa(dados: dict) -> dict:
    """Cópia do catálogo da Área Privativa em que todos têm id."""
    dados = deepcopy(dados)
    etapas = [
        (etapa, ("privativa", "item", anomalia["id"], _codigo(etapa)))
        for anomalia in _anomalias(dados, "privativa").values()
        for etapa in _dicts(anomalia.get("etapas"))
    ]
    gerais = dados.get("itens_gerais")
    for chave, geral in (gerais if isinstance(gerais, dict) else {}).items():
        if isinstance(geral, dict):
            etapas += [
                (etapa, ("privativa", "item", chave, _codigo(etapa)))
                for etapa in _dicts(geral.get("etapas"))
            ]
    _atribuir(etapas)
    return dados


def com_ids_comum(dados: dict, chaves_etapas_fixas: Iterable[str]) -> dict:
    """Cópia do catálogo da Área Comum em que todos têm id."""
    dados = deepcopy(dados)
    anomalias = _anomalias(dados, "comum").values()
    reparos = [
        (reparo, ("comum", "reparo", anomalia["id"], reparo.get("nome") or ""))
        for anomalia in anomalias
        for reparo in _dicts(anomalia.get("reparos"))
    ]
    _atribuir(reparos)
    itens = [
        (item, ("comum", "item", reparo["id"], _codigo(item)))
        for reparo, _partes in reparos
        for item in _dicts(reparo.get("itens"))
    ]
    for anomalia in anomalias:  # formato antigo: itens direto na anomalia
        itens += [
            (item, ("comum", "item", anomalia["id"], _codigo(item)))
            for item in _dicts(anomalia.get("etapas"))
        ]
    for chave in chaves_etapas_fixas:
        etapa = dados.get(chave)
        if isinstance(etapa, dict):
            itens += [
                (item, ("comum", "item", chave, _codigo(item)))
                for item in _dicts(etapa.get("itens"))
            ]
    _atribuir(itens)
    return dados
