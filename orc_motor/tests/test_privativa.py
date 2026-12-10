"""Área Privativa: regras da conta e orçamentos já emitidos."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from orc_motor.comodos import COMODOS_PRIVATIVA, comodo_do_ambiente
from orc_motor.orcamento import ErroOrcamento, Parametros, Preco, TabelaPrecos
from orc_motor.privativa import (
    MedidasComodo,
    Ocorrencia,
    catalogo_de_dict,
    codigos_necessarios,
    grupo_do_titulo,
    orcar_unidade,
    previa_da_ocorrencia,
    titulo_do_grupo,
    titulos_padrao,
)

D = Decimal
EMITIDOS = json.loads(
    (Path(__file__).parent / "orcamentos" / "emitidos.json").read_text(encoding="utf-8")
)


# ------------------------------------------------------- orçamentos emitidos
# 23 orçamentos reais de 2026, sem nomes e com os preços da época. Antes da regra
# única de arredondamento (1.6.4), o total da linha nem sempre fechava com
# quantidade × preço; por isso 14 deles saíram com alguns centavos de diferença
# ("total_emitido") do total de hoje ("total").

@pytest.mark.parametrize("caso", EMITIDOS["orcamentos"])
def test_orcamento_emitido(caso):
    orcamento = orcar_unidade(
        [MedidasComodo(c["nome"], *(D(c[k]) for k in ("piso", "rev_arg", "rev_cer", "perimetro")))
         for c in caso["comodos"]],
        [Ocorrencia(a["anomalia"], tuple(a["comodos"])) for a in caso["anomalias"]],
        catalogo_de_dict(EMITIDOS["catalogo"]),
        TabelaPrecos({codigo: Preco(D(valor)) for codigo, valor in caso["precos"].items()}),
        Parametros(
            bdi_percent=D(caso["bdi_percent"]),
            aluguel=D(caso["aluguel"]),
            incluir_eventuais=caso["incluir_eventuais"],
            incluir_acompanhamento=caso["incluir_acompanhamento"],
        ),
    )
    assert orcamento.codigos_sem_preco == ()
    assert orcamento.total == D(caso["total"])
    assert abs(orcamento.total - D(caso["total_emitido"])) <= D("0.15")


# ------------------------------------------------------------------- regras

def etapa(codigo, tipo="area_piso", coeficiente=1, repintura=False):
    dados = {"codigo_sinapi": codigo, "unidade": "m²", "tipo_calculo": tipo,
             "coeficiente": coeficiente}
    return {**dados, "grupo_planilha": "repintura"} if repintura else dados


CATALOGO = catalogo_de_dict({
    "anomalias": {
        "Trinca A": {"grupo_reparo": "reparo_trincas",
                     "etapas": [etapa("1"), etapa("9", "area_rev_arg", repintura=True)]},
        "Trinca B": {"grupo_reparo": "reparo_trincas",
                     "etapas": [etapa("2", "por_comodo", 2),
                                etapa("9", "area_rev_arg", repintura=True)]},
        "Forro": {"grupo_reparo": "Substituição do forro", "etapas": [etapa("3")]},
        "Piso": {"grupo_reparo": "reparo_pisos_ceramicos",
                 "etapas": [etapa("4"), etapa("5", "perimetro")]},
        "Sem título": {"etapas": [etapa("6", "fixo", 3)]},
    },
    "itens_gerais": {
        "acompanhamento_tecnico": {"descricao": "Acompanhamento Técnico", "tipo": "checkbox",
                                   "etapas": [etapa("7", "fixo", 16)]},
        "limpeza_geral": {"descricao": "Limpeza geral", "tipo": "automatico",
                          "etapas": [etapa("8", "fixo", 2)]},
    },
})
PRECOS = TabelaPrecos({str(n): Preco(D(10), f"Item {n}") for n in range(1, 10)})
SALA = MedidasComodo("Sala", D("12.285"), D("30"), D(0), D("14.1"))
QUARTO = MedidasComodo("Dormitório 1", D("8.285"), D("20"), D(0), D("11"))
SIMPLES = Parametros(bdi_percent=0, aluguel=0, incluir_acompanhamento=False)


def orcar(*anomalias, parametros=SIMPLES, precos=PRECOS):
    return orcar_unidade([SALA, QUARTO], [Ocorrencia(n, c) for n, c in anomalias],
                         CATALOGO, precos, parametros)


def titulos(orcamento):
    return [s.titulo for s in orcamento.secoes]


def quantidades(orcamento):
    return {l.codigo: l.quantidade for l in orcamento.linhas}


def test_soma_os_comodos_antes_de_arredondar():
    # 12,285 + 8,285 = 20,57 (arredondando cada um daria 12,29 + 8,29 = 20,58)
    assert quantidades(orcar(("Piso", ("Sala", "Dormitório 1"))))["4"] == D("20.57")


def test_repintura_do_mesmo_comodo_entra_uma_vez():
    q = quantidades(orcar(("Trinca A", ("Sala",)), ("Trinca B", ("Sala", "Dormitório 1"))))
    assert [l.quantidade for l in orcar(("Trinca A", ("Sala",)), ("Trinca B", ("Sala",))).linhas
            if l.codigo == "9"] == [D(30)]
    assert q["2"] == D(4)


def test_titulo_sai_uma_vez_so_e_na_ordem():
    o = orcar(("Trinca A", ("Sala",)), ("Forro", ("Sala",)), ("Trinca B", ("Sala",)),
              ("Piso", ("Sala",)), parametros=Parametros())
    assert titulos(o) == [
        "ACOMPANHAMENTO TÉCNICO", "REPARO DE PISOS CERÂMICOS",
        "INTERVENÇÃO DE FISSURAS E TRINCAS", "SUBSTITUIÇÃO DO FORRO",
        "REPINTURA APÓS INTERVENÇÕES", "LIMPEZA GERAL",
    ]
    assert sum(s.subtotal for s in o.secoes) == o.totais.sem_bdi


def test_anomalia_sem_titulo_usa_o_nome():
    assert "SEM TÍTULO" in titulos(orcar(("Sem título", ("Sala",))))


def test_totais():
    # Forro: 12,29 × 10 = 122,90; limpeza: 2 × 10 = 20,00
    o = orcar(("Forro", ("Sala",)), parametros=Parametros(
        bdi_percent=D("30.45"), aluguel=1000, incluir_eventuais=True,
        incluir_acompanhamento=False))
    t = o.totais
    assert (t.sem_bdi, t.bdi, t.com_bdi) == (D("142.90"), D("43.51"), D("186.41"))
    assert (t.eventuais, t.aluguel, t.total) == (D("18.64"), D(1000), D("1205.05"))
    assert o.total == t.total


def test_acompanhamento():
    assert "7" not in quantidades(orcar())
    assert quantidades(orcar(parametros=Parametros()))["7"] == 16
    assert quantidades(orcar(parametros=Parametros(horas_acompanhamento=8)))["7"] == 8


def test_codigo_sem_preco_aparece_e_entra_zerado():
    o = orcar(("Forro", ("Sala",)), precos=TabelaPrecos({"8": Preco(D(10))}))
    assert o.codigos_sem_preco == ("3",)
    assert o.total == D("20.00")


def test_codigos_necessarios():
    pedido = [Ocorrencia("Piso", ("Sala",)), Ocorrencia("Forro", ("Sala",))]
    assert codigos_necessarios(pedido, CATALOGO, SIMPLES) == ["4", "5", "3", "8"]


def test_previa_mostra_comodo_a_comodo():
    linhas = previa_da_ocorrencia(
        Ocorrencia("Trinca A", ("Sala", "Dormitório 1")), [SALA, QUARTO], CATALOGO, PRECOS, SIMPLES)
    assert [(l.comodo, l.linha.codigo) for l in linhas] == [
        ("Sala", "1"), ("Sala", "9"), ("Dormitório 1", "1"), ("Dormitório 1", "9")]


@pytest.mark.parametrize("anomalia, comodo, parte", [
    ("Não existe", "Sala", "Não existe"), ("Forro", "Cozinha", "Cozinha")])
def test_erros_dizem_o_que_falta(anomalia, comodo, parte):
    with pytest.raises(ErroOrcamento, match=parte):
        orcar((anomalia, (comodo,)))


def test_comodo_repetido_e_recusado():
    with pytest.raises(ErroOrcamento):
        orcar_unidade([SALA, SALA], [], CATALOGO, PRECOS, SIMPLES)


def test_titulos_vao_e_voltam():
    for titulo in titulos_padrao():
        assert titulo_do_grupo(grupo_do_titulo(titulo.upper())) == titulo
    assert grupo_do_titulo("Outro título") == "Outro título"


@pytest.mark.parametrize("ambiente, comodo", [
    ("DORMITÓRIO 1", "Dormitório 1"), ("  circulação 2 ", "Circulação"),
    ("COZINHA/ÁREA DE SERVIÇO", "Cozinha"), ("Garagem", None), (None, None)])
def test_comodo_do_ambiente(ambiente, comodo):
    assert comodo_do_ambiente(ambiente) == comodo


def test_todo_comodo_da_lista_se_reconhece():
    assert all(comodo_do_ambiente(nome) == nome for nome in COMODOS_PRIVATIVA)
