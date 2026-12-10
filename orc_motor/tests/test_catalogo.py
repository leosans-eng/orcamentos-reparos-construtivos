"""ler_catalogo e os ids fixos de anomalias e itens."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from orc_motor.catalogo import ler_catalogo
from orc_motor.comum import (
    CatalogoComum,
    DadosCondominio,
    Estrutura,
    OcorrenciaComum,
    ParametrosComum,
    orcar_condominio,
)
from orc_motor.comum.anomalias import normalizar_catalogo
from orc_motor.identificadores import com_ids_privativa
from orc_motor.orcamento import ErroOrcamento, Parametros, Preco, TabelaPrecos
from orc_motor.privativa import Catalogo, MedidasComodo, Ocorrencia, orcar_unidade
from orc_motor.tests.test_comum import ler

PRIVATIVA = {
    "anomalias": {
        "Trinca": {
            "grupo_reparo": "reparo_trincas",
            "comodos_permitidos": ["Cozinha", "Sala"],
            "etapas": [
                {"codigo_sinapi": "1", "unidade": "m", "tipo_calculo": "fixo"},
                {"codigo_sinapi": "2", "unidade": "m", "tipo_calculo": "fixo"},
                {"codigo_sinapi": "1", "unidade": "m", "tipo_calculo": "area_piso"},
            ],
        },
        "Mofo": {"grupo_reparo": "Mofo", "etapas": []},
    },
    "itens_gerais": {
        "limpeza_geral": {
            "descricao": "Limpeza",
            "tipo": "automatico",
            "etapas": [{"codigo_sinapi": "3", "unidade": "H", "tipo_calculo": "fixo"}],
        }
    },
}
COMUM = json.loads(ler("catalogo.json"))


def resposta(dados, area, versao=7):
    """Como a API responde a GET /api/anomalias/{area}."""
    return {
        "area": area,
        "versao": versao,
        "atualizado_em": "2026-12-10T12:00:00Z",
        "atualizado_por": None,
        "dados": dados,
    }


# ------------------------------------------------------------------ leitura

@pytest.mark.parametrize("converter", [json.dumps, dict, lambda r: json.dumps(r).encode()])
def test_resposta_da_api(converter):
    catalogo = ler_catalogo(converter(resposta(PRIVATIVA, "area-privativa")))
    assert isinstance(catalogo, Catalogo)
    assert (list(catalogo.anomalias), catalogo.versao) == (["Trinca", "Mofo"], 7)
    catalogo = ler_catalogo(converter(resposta(COMUM["anomalias"], "area-comum")))
    assert isinstance(catalogo, CatalogoComum)
    assert (len(catalogo.lista()), catalogo.versao) == (26, 7)


def test_json_sem_o_envelope_da_api():
    assert isinstance(ler_catalogo(json.dumps(PRIVATIVA)), Catalogo)
    catalogo = ler_catalogo(json.dumps(COMUM["anomalias"]))
    assert isinstance(catalogo, CatalogoComum) and catalogo.versao is None


def test_composicoes_e_etapas_da_api():
    catalogo = ler_catalogo(
        resposta(COMUM["anomalias"], "area-comum"),
        composicoes=json.dumps({"versao": 1, "composicoes": COMUM["composicoes"]}),
        etapas={"versao": 1, "etapas": [{"id": "e1", "nome": "Etapa", "itens": []}]},
    )
    assert len(catalogo.composicoes) == len(COMUM["composicoes"])
    assert list(catalogo.etapas) == ["e1"]


def test_catalogo_vazio_do_servidor():
    """O que a API devolve quando ninguém cadastrou nada."""
    assert not ler_catalogo(resposta({"anomalias": {}}, "area-comum")).lista()
    vazio = ler_catalogo(resposta({"anomalias": {}, "itens_gerais": {}}, "area-privativa"))
    assert not vazio.anomalias


@pytest.mark.parametrize(
    "conteudo, trecho",
    [
        ("{", "corrompido"),
        ("[]", "formato não reconhecido"),
        ({}, "formato não reconhecido"),
        ({"anomalias": []}, "formato não reconhecido"),
        ({"anomalias": {}}, "não dá para saber a área"),
        (resposta({"anomalias": {}}, "area-nova"), "área desconhecida"),
        (resposta({"anomalias": {"A": {"etapas": [{}]}}}, "area-privativa"), "não reconhecido"),
        (resposta({"anomalias": {}, "versao": 2}, "area-comum"), "versão mais nova"),
    ],
)
def test_catalogo_invalido(conteudo, trecho):
    with pytest.raises(ErroOrcamento, match=trecho):
        ler_catalogo(conteudo)


def test_comodos_permitidos():
    catalogo = ler_catalogo(PRIVATIVA)
    assert catalogo.anomalias["Trinca"].comodos_permitidos == ("Sala", "Cozinha")
    assert "Residência Inteira" in catalogo.anomalias["Mofo"].comodos_permitidos


# ---------------------------------------------------------------------- ids

def todos_os_ids(catalogo):
    if isinstance(catalogo, Catalogo):
        ids = [a.id for a in catalogo.anomalias.values()]
        ids += [e.id for a in catalogo.anomalias.values() for e in a.etapas]
        return ids + [e.id for g in catalogo.itens_gerais for e in g.etapas]
    ids = [a.id for a in catalogo.lista()]
    reparos = [r for a in catalogo.lista() for r in a.reparos]
    ids += [r.id for r in reparos]
    return ids + [i.id for r in (*reparos, *catalogo.etapas_fixas()) for i in r.itens]


def sem_ids(valor):
    if isinstance(valor, dict):
        return {c: sem_ids(v) for c, v in valor.items() if c != "id"}
    return [sem_ids(v) for v in valor] if isinstance(valor, list) else valor


@pytest.mark.parametrize("dados", [PRIVATIVA, COMUM["anomalias"], sem_ids(COMUM["anomalias"])])
def test_ids_nao_se_repetem_nem_mudam(dados):
    antes = deepcopy(dados)
    ids = todos_os_ids(ler_catalogo(dados))
    assert all(ids) and len(set(ids)) == len(ids)
    assert todos_os_ids(ler_catalogo(json.dumps(dados))) == ids
    assert dados == antes  # quem chamou não vê o próprio catálogo mudar


def test_ids_derivados_nao_mudam_entre_versoes_do_pacote():
    """Se este teste falhar, todo catálogo ainda sem ids ganha ids diferentes."""
    catalogo = ler_catalogo(PRIVATIVA)
    assert catalogo.anomalias["Trinca"].id == "25d82805-9089-5da0-96f8-210d8424254e"
    assert catalogo.anomalias["Trinca"].etapas[2].id == "780280a3-868a-5d7f-89d8-c831a306915d"
    sem = ler_catalogo(sem_ids(COMUM["anomalias"])).lista()[0]
    assert (sem.id, sem.reparos[0].id, sem.reparos[0].itens[0].id) == (
        "adc914fb-c53b-5665-b37a-631ea125fb09",
        "386785f5-90e8-5a3a-aced-ca5d2a8e7170",
        "1f92c0f0-64bf-53b2-b180-fc19b871393a",
    )


def test_ids_gravados_sao_mantidos():
    original = {i["id"] for a in COMUM["anomalias"]["anomalias"].values()
                for r in a["reparos"] for i in r["itens"]}
    lido = {i.id for a in ler_catalogo(COMUM["anomalias"]).lista()
            for r in a.reparos for i in r.itens}
    assert lido == original


def test_renomear_mantem_o_id_e_o_nome_antigo_ganha_outro():
    dados = com_ids_privativa(PRIVATIVA)
    antes = ler_catalogo(dados).anomalias["Trinca"]
    dados["anomalias"]["Trinca no forro"] = dados["anomalias"].pop("Trinca")
    dados["anomalias"]["Trinca"] = {"grupo_reparo": "Trinca", "etapas": []}
    depois = ler_catalogo(dados)
    assert depois.anomalias["Trinca no forro"].id == antes.id
    assert depois.anomalias["Trinca no forro"].etapas == antes.etapas
    assert depois.anomalias["Trinca"].id != antes.id
    assert depois.buscar(antes.id).nome == "Trinca no forro"


def test_renomear_na_area_comum():
    dados = normalizar_catalogo(sem_ids(COMUM["anomalias"]))
    antes = ler_catalogo(dados).lista()[0]
    dados["anomalias"]["Nome novo"] = dados["anomalias"].pop(antes.nome)
    depois = ler_catalogo(dados)
    assert depois.nome_da_anomalia(antes.id) == "Nome novo"
    assert depois.lista()[-1].reparos == antes.reparos


def test_trocar_a_ordem_ou_o_coeficiente_dos_itens_mantem_o_id():
    dados = deepcopy(PRIVATIVA)
    antes = {e.codigo: e.id for e in ler_catalogo(dados).anomalias["Trinca"].etapas[1:2]}
    dados["anomalias"]["Trinca"]["etapas"].reverse()
    dados["anomalias"]["Trinca"]["etapas"][1]["coeficiente"] = 9
    assert ler_catalogo(dados).anomalias["Trinca"].etapas[1].id == antes["2"]


# ------------------------------------------------------------- orçar pelo id

def test_orcar_unidade_pelo_id():
    catalogo = ler_catalogo(PRIVATIVA)
    precos = TabelaPrecos({c: Preco(10) for c in "123"})

    def total(referencia):
        return orcar_unidade(
            [MedidasComodo("Sala", piso=5)],
            [Ocorrencia(referencia, ("Sala",))],
            catalogo,
            precos,
            Parametros(bdi_percent=0, aluguel=0),
        ).total

    assert total(catalogo.anomalias["Trinca"].id) == total("Trinca") == 80
    with pytest.raises(ErroOrcamento, match="não encontrada"):
        total("outro-id")


def test_orcar_condominio_pelo_id():
    catalogo = ler_catalogo(COMUM["anomalias"])
    anomalia = catalogo.lista()[0]

    def secoes(referencia):
        return orcar_condominio(
            [Estrutura("b", "Bloco", 2, medidas={"qtd_pavimentos": 4})],
            DadosCondominio(),
            [OcorrenciaComum(referencia, anomalia.reparos[0].id)],
            catalogo,
            TabelaPrecos({}),
            ParametrosComum(),
        ).secoes

    assert secoes(anomalia.id) == secoes(anomalia.nome)


def test_etapas_fixas():
    etapas = {e.id: e for e in ler_catalogo(COMUM["anomalias"]).etapas_fixas()}
    assert list(etapas) == [
        "servicos_preliminares", "pintura", "destinacao_entulho", "limpeza_geral",
    ]
    assert any(item.propria for item in etapas["servicos_preliminares"].itens)
