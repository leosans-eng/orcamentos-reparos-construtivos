"""Leitura e gravação do .orccad, com checagem de tipo e versão."""

from __future__ import annotations

import json

import pytest

from orc_motor.desenho import (
    Camada,
    Desenho,
    ErroOrccad,
    NomeComodo,
    VERSAO_ARQUIVO,
    Ponto,
    gravar_orccad,
    ler_orccad,
    ler_orccad_dados,
)


def _arquivo(**campos) -> str:
    base = {"tipo": "orccad", "versao": 1, "desenho": {"externa": {"pontos": [], "fechado": False}}}
    base.update(campos)
    return json.dumps(base)


def test_ida_e_volta_mantem_o_desenho():
    desenho = Desenho(
        externa=Camada((Ponto(0, 0), Ponto(4, 0), Ponto(4, 3)), True),
        hall=Camada((Ponto(1, 1), Ponto(2, 1)), False),
        paredes=(Camada((Ponto(2, 0), Ponto(2, 3)), False),),
        nomes_comodos=(NomeComodo(Ponto(3, 1), "Cozinha"),),
        espessura_externa_m=0.12,
        espessura_interna_m=0.12,
    )
    assert ler_orccad(gravar_orccad(desenho)) == desenho


def test_grava_tipo_e_versao():
    dados = json.loads(gravar_orccad(Desenho()))
    assert dados["tipo"] == "orccad"
    assert dados["versao"] == VERSAO_ARQUIVO == 2


def test_aceita_o_dicionario_do_painel():
    painel = {"externa": {"pontos": [{"x": 0, "y": 0}, {"x": 1, "y": 0}], "fechado": False}}
    assert ler_orccad_dados(gravar_orccad(painel)) == painel


@pytest.mark.parametrize(
    "conteudo, trecho",
    [
        ("isto não é json", "danificado"),
        (json.dumps([1, 2]), "não é um desenho"),
        (_arquivo(tipo="outro"), "não é um desenho"),
        (_arquivo(versao=3), "versão mais nova"),
        (_arquivo(versao=0), "inválida"),
        (_arquivo(versao="1"), "não informa a versão"),
        (_arquivo(versao=True), "não informa a versão"),
        (_arquivo(desenho=[]), "danificado"),
    ],
)
def test_recusa_arquivo_invalido(conteudo, trecho):
    with pytest.raises(ErroOrccad, match=trecho):
        ler_orccad(conteudo)


def test_arquivo_sem_versao_e_recusado():
    conteudo = json.dumps({"tipo": "orccad", "desenho": {}})
    with pytest.raises(ErroOrccad, match="não informa a versão"):
        ler_orccad(conteudo)


def test_pontos_com_defeito_sao_ignorados():
    conteudo = _arquivo(
        desenho={
            "externa": {
                "pontos": [{"x": 0, "y": 0}, {"x": "a", "y": 1}, {"x": 5}, {"x": 5, "y": 0}],
                "fechado": True,
            },
        }
    )
    desenho = ler_orccad(conteudo)
    assert desenho.externa.pontos == (Ponto(0, 0), Ponto(5, 0))
    # Com menos de 3 pontos não há polígono fechado.
    assert desenho.externa.fechado is False
