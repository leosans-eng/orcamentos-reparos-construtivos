"""Área Comum: regras da conta e condomínios com o total conferido."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from orc_motor.comum import (
    CatalogoComum,
    DadosCondominio,
    Esquadria,
    Estrutura,
    OcorrenciaComum,
    ParametrosComum,
    codigos_necessarios,
    ler_rascunho_area_comum,
    orcar_condominio,
)
from orc_motor.orcamento import ErroOrcamento, Preco, TabelaPrecos

D = Decimal
PASTA = Path(__file__).parent / "comum"


def ler(nome: str) -> str:
    return (PASTA / nome).read_text(encoding="utf-8")


ESPERADOS = json.loads(ler("esperados.json"))
_catalogo = json.loads(ler("catalogo.json"))
CATALOGO = CatalogoComum.de_dicts(_catalogo["anomalias"], _catalogo["composicoes"])
_precos = json.loads(ler("precos.json"))
PRECOS = TabelaPrecos(
    {codigo: Preco(custo, desc) for codigo, (custo, desc) in _precos["itens"].items()},
    mes=_precos["mes"],
    uf=_precos["uf"],
)


# ------------------------------------------------------------- 5 condomínios
# Rascunhos do ORC sem nomes. O total esperado saiu do ORC de antes do
# orc_motor. O 1 é um condomínio real; o 5 é o mesmo com três estruturas
# diferentes; 3 e 4 estão em formatos antigos de rascunho.

@pytest.mark.parametrize("nome", ESPERADOS)
def test_condominio(nome):
    estruturas, condominio, anomalias = ler_rascunho_area_comum(ler(f"{nome}.json"))
    orcamento = orcar_condominio(
        estruturas,
        condominio,
        anomalias,
        CATALOGO,
        PRECOS,
        ParametrosComum(bdi_percent=condominio.bdi_percent),
    )
    obtido = [[s.titulo, str(s.subtotal)] for s in orcamento.secoes]
    assert obtido == ESPERADOS[nome]["secoes"]
    assert orcamento.total == D(ESPERADOS[nome]["total"])
    assert not orcamento.codigos_sem_preco


@pytest.mark.parametrize("nome", ESPERADOS)
def test_codigos_necessarios_bastam(nome):
    _estruturas, condominio, anomalias = ler_rascunho_area_comum(ler(f"{nome}.json"))
    codigos = codigos_necessarios(anomalias, CATALOGO, condominio)
    assert codigos and set(codigos) <= set(PRECOS.itens)


# ------------------------------------------------------------------- regras

def item(codigo, tipo_calculo, coeficiente=1, **extra):
    fator = {"tipo_calculo": tipo_calculo, "coeficiente": coeficiente, **extra}
    return {"id": codigo, "tipo": "sinapi", "codigo_sinapi": codigo, "fatores": [fator]}


def catalogo(itens, *, percentuais=(), pintura=()):
    reparo = {
        "id": "r1",
        "nome": "Reparo padrão",
        "itens": list(itens),
        "percentuais_aba1": list(percentuais),
    }
    return {
        "anomalias": {"Trinca": {"reparos": [reparo]}},
        "pintura": {"nome": "PINTURA", "itens": list(pintura)},
    }


BLOCO = Estrutura(
    "bloco",
    "Bloco padrão",
    quantidade=2,
    medidas={
        "qtd_pavimentos": 4,
        "perimetro_paredes_externas_bloco_m": 50,
        "perimetro_platibanda_bloco_m": 50,
    },
)
SALAO = Estrutura(
    "salao",
    "Salão de festas",
    quantidade=1,
    tipo="outra",
    medidas={"qtd_pavimentos": 1, "perimetro_paredes_externas_bloco_m": 30},
)
UM_REAL = TabelaPrecos({"1": Preco(1), "2": Preco(1)})
SEM_BDI = ParametrosComum(bdi_percent=0)
# 2 blocos × (50 m × 2,70 m × 4 pavimentos + 50 m × 1 m de platibanda)
FACHADA = D(1180)


def orcar(dados, ocorrencias, estruturas=(BLOCO,), condominio=None, parametros=SEM_BDI):
    return orcar_condominio(
        estruturas,
        condominio or DadosCondominio(),
        ocorrencias,
        CatalogoComum.de_dicts(dados),
        UM_REAL,
        parametros,
    )


def test_pe_direito_platibanda_e_laje_vem_dos_parametros():
    dados = catalogo([item("1", "area_fachada_total")])
    assert orcar(dados, [OcorrenciaComum("Trinca")]).total == FACHADA
    outros = replace(
        SEM_BDI, pe_direito_padrao_m=3, platibanda_padrao_m=0, acrescimo_laje_m=0
    )
    assert orcar(dados, [OcorrenciaComum("Trinca")], parametros=outros).total == 1200


def test_medida_informada_vale_mais_que_o_padrao():
    bloco = replace(BLOCO, medidas={**BLOCO.medidas, "pe_direito_m": "2,90"})
    dados = catalogo([item("1", "area_fachada_total")])
    assert orcar(dados, [OcorrenciaComum("Trinca")], [bloco]).total == 1300


def test_folga_da_pingadeira():
    bloco = replace(BLOCO, esquadrias={"j1": Esquadria("1,20", "1,00", "", 3)})
    dados = catalogo([item("1", "pingadeira_total")])
    ocorrencias = [OcorrenciaComum("Trinca")]
    # 3 janelas × 4 pavimentos × 2 blocos × (largura + folga)
    assert orcar(dados, ocorrencias, [bloco]).total == D("30.72")
    sem_folga = replace(SEM_BDI, folga_pingadeira_m=0)
    assert orcar(dados, ocorrencias, [bloco], parametros=sem_folga).total == D("28.80")


def test_percentual_da_anomalia_incide_sobre_a_area_cheia():
    dados = catalogo([item("1", "pct_pintura_fachada")])
    assert orcar(dados, [OcorrenciaComum("Trinca", percentual=50)]).total == FACHADA / 2


def test_pintura_usa_o_maior_percentual_das_anomalias():
    dados = catalogo(
        [], percentuais=["pintura_fachada"], pintura=[item("1", "pct_pintura_fachada")]
    )
    anomalias = [OcorrenciaComum("Trinca", percentual=p) for p in (30, 70)]
    assert orcar(dados, anomalias).total == FACHADA * D("0.7")
    assert orcar(dados, []).total == 0


def test_percentual_fixado_a_mao_prevalece():
    dados = catalogo(
        [], percentuais=["pintura_fachada"], pintura=[item("1", "pct_pintura_fachada")]
    )
    bloco = replace(BLOCO, percentuais={"pintura_fachada": 10})
    assert orcar(dados, [OcorrenciaComum("Trinca")], [bloco]).total == FACHADA / 10


def test_etapa_fixa_pode_ser_desligada():
    dados = catalogo([], pintura=[item("1", "fixo", 5)])
    assert orcar(dados, []).total == 5
    assert orcar(dados, [], condominio=DadosCondominio(considerar_pintura=False)).total == 0


def test_local_da_anomalia():
    dados = catalogo([item("1", "area_fachada_total")])
    orcamento = orcar(dados, [OcorrenciaComum("Trinca", local="salao")], [BLOCO, SALAO])
    assert orcamento.secoes[0].titulo == "Trinca — Salão de festas"
    # 30 m × 2,70 m (sem perímetro de platibanda informado)
    assert orcamento.total == 81
    assert orcar(
        dados, [OcorrenciaComum("Trinca", local="condominio")], [BLOCO, SALAO]
    ).total == FACHADA + 81


def test_formula_e_calculada_em_cada_estrutura():
    """2 blocos de 4 pavimentos + 3 de 6 = 26 pavimentos, não (4 + 6) × 5."""
    outro = replace(BLOCO, id="b2", nome="Bloco alto", quantidade=3)
    outro = replace(outro, medidas={**BLOCO.medidas, "qtd_pavimentos": 6})
    formula = item("1", "por_pavimento")
    formula["fatores"].append({"tipo_calculo": "por_bloco", "coeficiente": 1})
    assert orcar(catalogo([formula]), [OcorrenciaComum("Trinca")], [BLOCO, outro]).total == 26


def test_perguntas_e_respostas():
    dados = catalogo([item("1", "variavel", 2, pergunta="Quantos metros?")])
    ocorrencia = OcorrenciaComum("Trinca", respostas={"Quantos metros?": "3,5"})
    assert CatalogoComum.de_dicts(dados).perguntas(ocorrencia) == ("Quantos metros?",)
    assert orcar(dados, [ocorrencia]).total == 7


def test_composicao_propria_soma_os_componentes_em_2_casas():
    dados = catalogo(
        [{"id": "p", "tipo": "propria", "composicao_catalogo_id": "c1", "codigo": "47",
          "fatores": [{"tipo_calculo": "fixo", "coeficiente": 10}]}]
    )
    composicao = {
        "id": "c1", "codigo": "47", "nome": "Vedação", "unidade": "M",
        "componentes": [
            {"tipo": "sinapi", "codigo": "1", "coeficiente": 0.333},
            {"tipo": "mercado", "codigo": "x", "custo_unitario": 2, "coeficiente": 1},
        ],
    }
    cat = CatalogoComum.de_dicts(dados, [composicao])
    anomalias = [OcorrenciaComum("Trinca")]
    assert codigos_necessarios(anomalias, cat) == ("1",)
    linha = orcar_condominio(
        [BLOCO], DadosCondominio(), anomalias, cat, UM_REAL, SEM_BDI
    ).linhas[0]
    assert (linha.preco_unitario, linha.total) == (D("2.33"), D("23.30"))
    assert linha.propria and linha.tem_preco and linha.descricao == "Vedação"
    sem_preco = orcar_condominio(
        [BLOCO], DadosCondominio(), anomalias, cat, TabelaPrecos({}), SEM_BDI
    )
    assert sem_preco.codigos_sem_preco == ("47",)


def test_codigos_de_anomalia_em_outra_edificacao():
    """O local não existe na estrutura de exemplo usada só para achar os códigos."""
    cat = CatalogoComum.de_dicts(catalogo([item("1", "fixo")]))
    assert codigos_necessarios([OcorrenciaComum("Trinca", local="salao")], cat) == ("1",)


@pytest.mark.parametrize(
    "estruturas, ocorrencias, trecho",
    [
        ([], [], "pelo menos uma estrutura"),
        ([BLOCO, BLOCO], [], "mesmo id"),
        ([replace(BLOCO, id="condominio")], [], "não pode ser usado"),
        ([replace(BLOCO, tipo="torre")], [], "tipo desconhecido"),
        ([replace(BLOCO, medidas={"altura": 3})], [], "campo desconhecido: altura"),
        ([replace(BLOCO, esquadrias={"j9": Esquadria()})], [], "esquadria desconhecida"),
        ([BLOCO], [OcorrenciaComum("Outra")], "Anomalia não encontrada"),
        ([BLOCO], [OcorrenciaComum("Trinca", local="salao")], "não existe no condomínio"),
    ],
)
def test_erros(estruturas, ocorrencias, trecho):
    with pytest.raises(ErroOrcamento, match=trecho):
        orcar(catalogo([]), ocorrencias, estruturas)


# ----------------------------------------------------------------- rascunho

@pytest.mark.parametrize(
    "conteudo, trecho",
    [
        ("{", "corrompido"),
        ("[]", "não contém um rascunho"),
        ("{}", "não contém um rascunho"),
        ('{"versao": "x"}', "não contém um rascunho"),
        ('{"versao": 7}', "versão mais nova"),
    ],
)
def test_rascunho_invalido(conteudo, trecho):
    with pytest.raises(ErroOrcamento, match=trecho):
        ler_rascunho_area_comum(conteudo)


def test_rascunho_so_traz_os_percentuais_fixados():
    estruturas, _condominio, anomalias = ler_rascunho_area_comum(ler("condominio_5.json"))
    assert [e.nome for e in estruturas] == ["Bloco padrão", "Bloco adaptado", "Salão de festas"]
    assert [dict(e.percentuais) for e in estruturas] == [{"pintura_fachada": "80"}, {}, {}]
    assert {a.local for a in anomalias} == {
        "residencial", "condominio", "bloco-adaptado", "salao",
    }
