"""Leitura dos catálogos de anomalias, como a API do ORC os entrega."""

from __future__ import annotations

import json
from typing import Any

from orc_motor.comum.anomalias import ORIGENS_ETAPAS_FIXAS, VERSAO_CATALOGO
from orc_motor.comum.orcamento import CatalogoComum
from orc_motor.orcamento import ErroOrcamento
from orc_motor.privativa import Catalogo, catalogo_de_dict

AREA_PRIVATIVA = "area-privativa"
AREA_COMUM = "area-comum"


def _ler(conteudo: str | bytes | dict, o_que: str) -> dict:
    if isinstance(conteudo, (str, bytes)):
        try:
            conteudo = json.loads(conteudo)
        except ValueError:
            raise ErroOrcamento(f"{o_que}: o conteúdo está corrompido.") from None
    if not isinstance(conteudo, dict):
        raise ErroOrcamento(f"{o_que}: formato não reconhecido.")
    return conteudo


def _lista(conteudo, chave: str, o_que: str) -> list[dict]:
    if conteudo is None:
        return []
    lista = _ler(conteudo, o_que).get(chave)
    if not isinstance(lista, list) or not all(isinstance(i, dict) for i in lista):
        raise ErroOrcamento(f"{o_que}: formato não reconhecido.")
    return lista


def _area(resposta: dict, dados: dict) -> str:
    area = resposta.get("area")
    if area in (AREA_PRIVATIVA, AREA_COMUM):
        return area
    if area is not None:
        raise ErroOrcamento(f"Catálogo de anomalias: área desconhecida: {area}")
    if "itens_gerais" in dados:
        return AREA_PRIVATIVA
    if ORIGENS_ETAPAS_FIXAS & dados.keys():
        return AREA_COMUM
    raise ErroOrcamento("Catálogo de anomalias: não dá para saber a área.")


def ler_catalogo(
    conteudo: str | bytes | dict[str, Any],
    *,
    composicoes: str | bytes | dict[str, Any] | None = None,
    etapas: str | bytes | dict[str, Any] | None = None,
) -> Catalogo | CatalogoComum:
    """Catálogo pronto para orcar_unidade ou orcar_condominio, conforme a área.

    `conteudo` é a resposta de GET /api/anomalias/{area}, em texto ou já lida. O
    JSON de anomalias puro, sem o envelope da API, também serve.

    Na Área Comum, `composicoes` é a resposta de GET /api/composicoes/catalogo
    e `etapas`, a de GET /api/etapas/catalogo. Sem as composições, os itens que dependem
    delas saem sem preço.
    """
    resposta = _ler(conteudo, "Catálogo de anomalias")
    dados = resposta
    versao = None
    if "dados" in resposta:
        dados = _ler(resposta["dados"], "Catálogo de anomalias")
        versao = resposta.get("versao")
    if not isinstance(dados.get("anomalias"), dict):
        raise ErroOrcamento("Catálogo de anomalias: formato não reconhecido.")
    try:
        if _area(resposta, dados) == AREA_PRIVATIVA:
            return catalogo_de_dict(dados, versao)
        if int(dados.get("versao") or VERSAO_CATALOGO) > VERSAO_CATALOGO:
            raise ErroOrcamento("O catálogo foi salvo em uma versão mais nova do ORC.")
        return CatalogoComum.de_dicts(
            dados,
            _lista(composicoes, "composicoes", "Composições próprias"),
            _lista(etapas, "etapas", "Etapas pré-definidas"),
            versao,
        )
    except ErroOrcamento:
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ErroOrcamento("Catálogo de anomalias: formato não reconhecido.") from exc
