"""Formato do arquivo .orccad (texto JSON). Não lê nem grava disco: entra e sai texto.

    {"tipo": "orccad", "versao": 1, "desenho": {"externa": {...}, "hall": {...}, ...}}
"""

from __future__ import annotations

import json

from orc_motor.desenho.modelo import Desenho, desenho_de_dict, desenho_em_dict

EXTENSAO = ".orccad"
TIPO_ARQUIVO = "orccad"
# 2: portas e espessura externa/interna/por parede. Versões antigas do ORC
# recusam o arquivo (avisando para atualizar) em vez de perder essas informações.
VERSAO_ARQUIVO = 2


class ErroOrccad(ValueError):
    """Arquivo inválido. A mensagem já serve para mostrar ao usuário."""


def ler_orccad_dados(conteudo: str) -> dict:
    """Confere tipo e versão e devolve o dicionário do desenho, como foi gravado."""
    try:
        dados = json.loads(conteudo)
    except (json.JSONDecodeError, TypeError):
        raise ErroOrccad("O arquivo está danificado ou não é um desenho do ORCCAD.") from None

    if not isinstance(dados, dict) or dados.get("tipo") != TIPO_ARQUIVO:
        raise ErroOrccad("Este arquivo não é um desenho do ORCCAD.")

    versao = dados.get("versao")
    if isinstance(versao, bool) or not isinstance(versao, int):
        raise ErroOrccad("O arquivo não informa a versão do desenho.")
    if versao > VERSAO_ARQUIVO:
        raise ErroOrccad(
            "Este desenho foi feito numa versão mais nova do ORCCAD. "
            "Atualize o programa para abri-lo."
        )
    if versao < 1:
        raise ErroOrccad("A versão do desenho é inválida.")

    desenho = dados.get("desenho")
    if not isinstance(desenho, dict):
        raise ErroOrccad("O arquivo está danificado ou não é um desenho do ORCCAD.")
    return desenho


def ler_orccad(conteudo: str) -> Desenho:
    return desenho_de_dict(ler_orccad_dados(conteudo))


def gravar_orccad(desenho: Desenho | dict) -> str:
    """Texto do arquivo .orccad. Aceita o Desenho ou o dicionário do painel."""
    dados = desenho_em_dict(desenho) if isinstance(desenho, Desenho) else desenho
    return json.dumps(
        {"tipo": TIPO_ARQUIVO, "versao": VERSAO_ARQUIVO, "desenho": dados},
        ensure_ascii=False,
        indent=2,
    )
