"""Catálogo de anomalias da Área Comum: leitura e gravação (servidor ou arquivo).

As contas e o formato do catálogo ficam em orc_motor.comum.anomalias.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app_paths import (
    anomalias_area_comum_path,
    anomalias_area_comum_path_gravacao,
)
from core import catalogos_anomalias_storage as catalogos
from orc_motor.comum.anomalias import (
    ETAPAS_ORCAMENTO_FIXAS,
    VERSAO_CATALOGO,
    catalogo_vazio,
    itens_servicos_da_etapa,
    normalizar_catalogo,
    normalizar_etapa_orcamento_fixa,
)


def semear_etapas_orcamento_fixas(catalogo: dict[str, Any]) -> bool:
    """Preenche etapas fixas vazias a partir das etapas pré-definidas. Retorna se alterou."""
    if not isinstance(catalogo, dict):
        return False

    vazias: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for meta in ETAPAS_ORCAMENTO_FIXAS:
        chave = meta["chave"]
        etapa = normalizar_etapa_orcamento_fixa(catalogo.get(chave), chave)
        catalogo[chave] = etapa
        if not etapa.get("itens"):
            vazias.append((meta, etapa))
    if not vazias:
        return False

    try:
        from core.etapas_predefinidas_storage import (
            carregar,
            listar,
            obter_cache_catalogo,
        )

        if obter_cache_catalogo() is None:
            carregar()
        etapas = listar()
    except (ValueError, OSError, TypeError, ImportError):
        return False

    por_nome = {
        str(item.get("nome") or "").strip().casefold(): item for item in etapas
    }
    alterou = False
    for meta, etapa in vazias:
        encontrada = por_nome.get(str(meta.get("nome") or "").casefold())
        if encontrada is None:
            continue
        etapa["itens"] = itens_servicos_da_etapa(
            encontrada, tipo_calculo_padrao="fixo"
        )
        if not (etapa.get("nome") or "").strip():
            etapa["nome"] = encontrada.get("nome") or meta["nome"]
        catalogo[meta["chave"]] = etapa
        alterou = True
    return alterou


def _ler_arquivo(caminho: Path | None = None) -> dict[str, Any]:
    origem = caminho or anomalias_area_comum_path()
    if not Path(origem).is_file():
        return catalogo_vazio()
    try:
        with open(origem, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return catalogo_vazio()


def carregar_catalogo(caminho: Path | None = None) -> dict[str, Any]:
    """Com `caminho`, lê aquele arquivo; sem, busca o catálogo no servidor."""
    if caminho is not None:
        bruto = _ler_arquivo(caminho)
    else:
        bruto = catalogos.carregar(catalogos.AREA_COMUM, _ler_arquivo)
    dados = normalizar_catalogo(bruto)
    semear_etapas_orcamento_fixas(dados)
    return dados


def _payload_catalogo(dados: dict[str, Any]) -> dict[str, Any]:
    payload = normalizar_catalogo(dados)
    payload["versao"] = VERSAO_CATALOGO
    return payload


def salvar_catalogo(
    dados: dict[str, Any], caminho: Path | None = None, *, versao: int | None = None
) -> Path | None:
    """Grava no servidor (devolve None) ou, com `caminho`/offline, no arquivo."""
    if caminho is not None:
        return _gravar_arquivo(_payload_catalogo(dados), caminho)
    return catalogos.salvar(
        catalogos.AREA_COMUM, _payload_catalogo(dados), _gravar_arquivo, versao=versao
    )


def _gravar_arquivo(payload: dict[str, Any], caminho: Path | None = None) -> Path:
    destino = caminho or anomalias_area_comum_path_gravacao()
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return destino
