"""Orçamento da Área Comum: do condomínio e das anomalias ao total."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Mapping, Sequence

from orc_motor.comum.anomalias import (
    ETAPAS_ORCAMENTO_FIXAS,
    itens_efetivos_reparo,
    normalizar_catalogo,
    obter_reparo,
    perguntas_variaveis_reparo,
)
from orc_motor.comum.calculos import RegrasMedida, numero
from orc_motor.comum.condominio import (
    CHAVES_MEDIDA_CONDOMINIO,
    CHAVES_MEDIDA_ESTRUTURA,
    CHAVES_PCT_CONDOMINIO,
    CHAVES_PCT_ESTRUTURA,
    ESQUADRIAS_MODELO,
    LOCAL_CONDOMINIO,
    LOCAL_RESIDENCIAL,
    TIPO_OUTRA,
    TIPO_RESIDENCIAL,
    VERSAO_RASCUNHO,
    local_valido,
    locais_do_rascunho,
    normalizar_rascunho,
    quantitativos_do_rascunho,
    quantitativos_por_local,
)
from orc_motor.comum.montagem import Grupos, Servico, montar_grupos
from orc_motor.comum.percentuais import percentuais_automaticos
from orc_motor.numeros import arredondar, para_decimal
from orc_motor.orcamento import (
    ErroOrcamento,
    Linha,
    Orcamento,
    Parametros,
    Secao,
    TabelaPrecos,
    calcular_totais,
    montar_linha,
)

# Um número, ou o texto como se digita no ORC ("12,5", "2*3,40", "1/3").
Numero = Decimal | float | int | str


# ------------------------------------------------------------------ dados

@dataclass(frozen=True)
class ParametrosComum(Parametros):
    """Os parâmetros da Área Comum: sem aluguel nem acompanhamento técnico."""

    bdi_percent: Decimal = Decimal("30.62")
    aluguel: Decimal = Decimal(0)
    incluir_acompanhamento: bool = False
    casas_quantidade: int = 4
    # Valem para a estrutura que não informar a medida.
    pe_direito_padrao_m: Decimal = Decimal("2.60")
    platibanda_padrao_m: Decimal = Decimal("1.00")
    # A pingadeira passa um pouco da largura da janela, e a fachada inclui a
    # espessura da laje de cada pavimento.
    folga_pingadeira_m: Decimal = Decimal("0.08")
    acrescimo_laje_m: Decimal = Decimal("0.10")

    @property
    def regras(self) -> RegrasMedida:
        return RegrasMedida(float(self.folga_pingadeira_m), float(self.acrescimo_laje_m))


@dataclass(frozen=True)
class Esquadria:
    largura: Numero = ""
    altura: Numero = ""
    peitoril: Numero = ""
    qtd_por_pavimento: Numero = ""


@dataclass(frozen=True)
class Estrutura:
    """N construções iguais: "Bloco padrão × 15", "Salão de festas × 1"…"""

    id: str
    nome: str
    quantidade: Numero
    tipo: str = TIPO_RESIDENCIAL
    # Chaves em CHAVES_MEDIDA_ESTRUTURA, por unidade (um bloco ou um pavimento).
    medidas: Mapping[str, Numero] = field(default_factory=dict)
    # id em ESQUADRIAS_MODELO ("j1", "cobogo_1"…) → Esquadria.
    esquadrias: Mapping[str, Esquadria] = field(default_factory=dict)
    # Só os percentuais fixados à mão. Os outros saem das anomalias.
    percentuais: Mapping[str, Numero] = field(default_factory=dict)
    tipo_estrutura: str = ""
    tipo_cobertura: str = ""


@dataclass(frozen=True)
class DadosCondominio:
    nome: str = ""
    municipio: str = ""
    uf: str = ""
    # Chaves em CHAVES_MEDIDA_CONDOMINIO: caixas por bloco.
    medidas: Mapping[str, Numero] = field(default_factory=dict)
    # Só os fixados à mão, como em Estrutura.
    percentuais: Mapping[str, Numero] = field(default_factory=dict)
    considerar_servicos_preliminares: bool = True
    considerar_pintura: bool = True
    considerar_destinacao_entulho: bool = True
    considerar_limpeza_geral: bool = True
    duas_demaos_fundo_selador: bool = True
    # O BDI gravado no rascunho. O cálculo usa o de ParametrosComum.
    bdi_percent: Decimal | None = None


@dataclass(frozen=True)
class OcorrenciaComum:
    """Uma anomalia do catálogo, o reparo escolhido e onde ela acontece."""

    anomalia: str  # id (ou nome) no catálogo
    reparo_id: str = ""  # vazio: o primeiro reparo do cadastro
    percentual: Numero = 100
    # "residencial", "condominio" ou o id de uma estrutura.
    local: str = LOCAL_RESIDENCIAL
    # Pergunta do cadastro → resposta (ver CatalogoComum.perguntas).
    respostas: Mapping[str, Numero] = field(default_factory=dict)


@dataclass(frozen=True)
class ItemComum:
    id: str
    codigo: str
    unidade: str
    propria: bool  # composição própria, não SINAPI


@dataclass(frozen=True)
class ReparoComum:
    id: str
    nome: str
    itens: tuple[ItemComum, ...]


@dataclass(frozen=True)
class AnomaliaComum:
    id: str
    nome: str
    reparos: tuple[ReparoComum, ...]


def _itens(itens: Iterable[Mapping]) -> tuple[ItemComum, ...]:
    servicos = (Servico(item, 0) for item in itens)
    return tuple(ItemComum(s.item["id"], s.codigo, s.unidade, s.proprio) for s in servicos)


@dataclass(frozen=True)
class CatalogoComum:
    """Cadastro de anomalias e o que ele cita: composições e etapas."""

    anomalias: Mapping
    composicoes: Mapping[str, Mapping] = field(default_factory=dict)
    etapas: Mapping[str, Mapping] = field(default_factory=dict)
    # Versão do catálogo na API, se veio de lá.
    versao: int | None = None

    @classmethod
    def de_dicts(
        cls,
        catalogo: Mapping,
        composicoes: Iterable[Mapping] = (),
        etapas: Iterable[Mapping] = (),
        versao: int | None = None,
    ) -> CatalogoComum:
        """A partir dos JSON do ORC (anomalias, composições próprias e etapas)."""
        return cls(
            normalizar_catalogo(catalogo),
            {str(c.get("id")): c for c in composicoes},
            {str(e.get("id")): e for e in etapas},
            versao,
        )

    def lista(self) -> tuple[AnomaliaComum, ...]:
        """As anomalias, com os reparos e os itens de cada uma."""
        return tuple(
            AnomaliaComum(
                anomalia["id"],
                nome,
                tuple(
                    ReparoComum(
                        r["id"], r["nome"], _itens(itens_efetivos_reparo(r, self.etapas))
                    )
                    for r in anomalia["reparos"]
                ),
            )
            for nome, anomalia in self.anomalias["anomalias"].items()
        )

    def etapas_fixas(self) -> tuple[ReparoComum, ...]:
        """Serviços preliminares, pintura, entulho e limpeza. O id é a chave da etapa."""
        return tuple(
            ReparoComum(
                meta["chave"],
                self.anomalias[meta["chave"]]["nome"],
                _itens(self.anomalias[meta["chave"]]["itens"]),
            )
            for meta in ETAPAS_ORCAMENTO_FIXAS
        )

    def nome_da_anomalia(self, referencia: str) -> str | None:
        """Nome da anomalia com este id; na falta, com este nome."""
        cadastro = self.anomalias["anomalias"]
        for nome, anomalia in cadastro.items():
            if anomalia["id"] == referencia:
                return nome
        return referencia if referencia in cadastro else None

    def perguntas(self, ocorrencia: OcorrenciaComum) -> tuple[str, ...]:
        """O que falta perguntar ao usuário para orçar a anomalia."""
        nome = self.nome_da_anomalia(ocorrencia.anomalia)
        reparo = obter_reparo(nome, ocorrencia.reparo_id, self.anomalias)
        return tuple(p["pergunta"] for p in perguntas_variaveis_reparo(reparo, self.etapas))


# ------------------------------------------------- para o formato do rascunho

def _texto(valor) -> str:
    if isinstance(valor, str):
        return valor
    return "" if valor is None else format(para_decimal(valor), "f")


def _textos(valores: Mapping, conhecidas, onde: str) -> dict[str, str]:
    for chave in valores:
        if chave not in conhecidas:
            raise ErroOrcamento(f"{onde}: campo desconhecido: {chave}")
    return {chave: _texto(valor) for chave, valor in valores.items()}


def _estrutura_para_dict(estrutura: Estrutura, parametros: ParametrosComum) -> dict:
    if estrutura.tipo not in (TIPO_RESIDENCIAL, TIPO_OUTRA):
        raise ErroOrcamento(f"{estrutura.nome}: tipo desconhecido: {estrutura.tipo}")
    ids = {modelo["id"] for modelo in ESQUADRIAS_MODELO}
    for ident in estrutura.esquadrias:
        if ident not in ids:
            raise ErroOrcamento(f"{estrutura.nome}: esquadria desconhecida: {ident}")
    esquadrias = []
    for modelo in ESQUADRIAS_MODELO:
        dados = estrutura.esquadrias.get(modelo["id"], Esquadria())
        esquadrias.append(
            {
                **modelo,
                "dim_x": _texto(dados.largura),
                "dim_y": _texto(dados.altura),
                "h_peitoril": _texto(dados.peitoril),
                "qtd_por_pav": _texto(dados.qtd_por_pavimento),
            }
        )
    medidas = {
        "pe_direito_m": parametros.pe_direito_padrao_m,
        "altura_platibanda_m": parametros.platibanda_padrao_m,
        **estrutura.medidas,
    }
    return {
        "id": estrutura.id,
        "nome": estrutura.nome,
        "tipo": estrutura.tipo,
        "quantidade": _texto(estrutura.quantidade),
        "medidas": _textos(medidas, CHAVES_MEDIDA_ESTRUTURA, estrutura.nome),
        "percentuais": _textos(estrutura.percentuais, CHAVES_PCT_ESTRUTURA, estrutura.nome),
        "esquadrias": esquadrias,
    }


def _condominio_para_dict(
    estruturas: Sequence[Estrutura],
    condominio: DadosCondominio,
    parametros: ParametrosComum,
) -> dict:
    if not estruturas:
        raise ErroOrcamento("Informe pelo menos uma estrutura.")
    ids = [e.id for e in estruturas]
    if len(set(ids)) != len(ids):
        raise ErroOrcamento("Há duas estruturas com o mesmo id.")
    for ident in ids:
        if not ident or ident in (LOCAL_RESIDENCIAL, LOCAL_CONDOMINIO):
            raise ErroOrcamento(f"Este id não pode ser usado numa estrutura: {ident!r}")
    return {
        "dados_iniciais": {
            "medidas": _textos(condominio.medidas, CHAVES_MEDIDA_CONDOMINIO, "Condomínio"),
            "percentuais": _textos(
                condominio.percentuais, CHAVES_PCT_CONDOMINIO, "Condomínio"
            ),
        },
        "estruturas": [_estrutura_para_dict(e, parametros) for e in estruturas],
    }


def _ocorrencias_para_dict(
    ocorrencias: Iterable[OcorrenciaComum], catalogo: CatalogoComum, dados: dict
) -> list[dict]:
    locais = {chave for chave, _rotulo in locais_do_rascunho(dados)}
    saida = []
    for indice, ocorrencia in enumerate(ocorrencias):
        nome = catalogo.nome_da_anomalia(ocorrencia.anomalia)
        if nome is None:
            raise ErroOrcamento(f"Anomalia não encontrada no cadastro: {ocorrencia.anomalia}")
        if ocorrencia.local not in locais:
            raise ErroOrcamento(
                f"{nome}: o local {ocorrencia.local} não existe no condomínio."
            )
        saida.append(
            {
                "id": str(indice),
                "nome": nome,
                "reparo_id": ocorrencia.reparo_id,
                "percentual": _texto(ocorrencia.percentual),
                "local": ocorrencia.local,
                "variaveis": [
                    {"pergunta": pergunta, "valor": _texto(valor)}
                    for pergunta, valor in ocorrencia.respostas.items()
                ],
            }
        )
    return saida


def _preencher_percentuais(dados: dict, ocorrencias: list[dict], catalogo: CatalogoComum) -> None:
    """Completa os percentuais da aba 1 que não foram fixados à mão."""
    destinos = {e["id"]: e["percentuais"] for e in dados["estruturas"]}
    destinos[LOCAL_CONDOMINIO] = dados["dados_iniciais"]["percentuais"]
    automaticos = percentuais_automaticos(
        dados, ocorrencias, catalogo.anomalias, catalogo.etapas
    )
    for (origem, chave), valor in automaticos.items():
        # 4 casas, como o campo da aba 1 mostra.
        destinos[origem].setdefault(chave, _texto(arredondar(valor, 4)))


# ------------------------------------------------------------------ cálculo

def _grupos(
    estruturas: Sequence[Estrutura],
    condominio: DadosCondominio,
    anomalias: Iterable[OcorrenciaComum],
    catalogo: CatalogoComum,
    parametros: ParametrosComum,
) -> Grupos:
    dados = _condominio_para_dict(estruturas, condominio, parametros)
    ocorrencias = _ocorrencias_para_dict(anomalias, catalogo, dados)
    _preencher_percentuais(dados, ocorrencias, catalogo)
    return montar_grupos(
        ocorrencias,
        catalogo.anomalias,
        quantitativos=quantitativos_do_rascunho(dados, parametros.regras),
        quantitativos_por_local=quantitativos_por_local(
            dados, percentuais_cheios=True, regras=parametros.regras
        ),
        rotulos_locais=dict(locais_do_rascunho(dados)),
        etapas_por_id=catalogo.etapas,
        etapas_fixas={
            "servicos_preliminares": condominio.considerar_servicos_preliminares,
            "pintura": condominio.considerar_pintura,
            "destinacao_entulho": condominio.considerar_destinacao_entulho,
            "limpeza_geral": condominio.considerar_limpeza_geral,
        },
        duas_demaos_fundo_selador=condominio.duas_demaos_fundo_selador,
    )


def _composicao(servico: Servico, catalogo: CatalogoComum) -> Mapping | None:
    return catalogo.composicoes.get(str(servico.item.get("composicao_catalogo_id") or ""))


def _codigo_sinapi(componente: Mapping) -> str:
    """Código do componente, ou vazio se o preço dele é de mercado."""
    if componente.get("tipo") == "mercado":
        return ""
    return str(componente.get("codigo") or "").strip()


def _linha_propria(
    servico: Servico, catalogo: CatalogoComum, precos: TabelaPrecos, parametros: ParametrosComum
) -> Linha:
    """Composição própria: o preço é a soma dos componentes, em 2 casas."""
    composicao = _composicao(servico, catalogo)
    dados = composicao or servico.item
    custo = Decimal(0)
    completa = composicao is not None
    for componente in (composicao or {}).get("componentes") or []:
        codigo = _codigo_sinapi(componente)
        preco = precos.obter(codigo) if codigo else None
        if preco is not None:
            unitario = preco.custo
        else:
            unitario = para_decimal(componente.get("custo_unitario") or 0) if not codigo else 0
            completa = completa and not codigo
        custo += unitario * para_decimal(componente.get("coeficiente") or 0)
    quantidade = arredondar(servico.quantidade, parametros.casas_quantidade)
    unitario = arredondar(custo)
    return Linha(
        codigo=str(dados.get("codigo") or servico.codigo),
        descricao=str(dados.get("nome") or "Composição"),
        unidade=str(dados.get("unidade") or servico.unidade),
        quantidade=quantidade,
        preco_unitario=unitario,
        total=arredondar(unitario * quantidade),
        tem_preco=completa,
        propria=True,
    )


def orcar_condominio(
    estruturas: Sequence[Estrutura],
    condominio: DadosCondominio,
    anomalias: Iterable[OcorrenciaComum],
    catalogo: CatalogoComum,
    precos: TabelaPrecos,
    parametros: ParametrosComum = ParametrosComum(),
) -> Orcamento:
    """O mesmo orçamento que a Área Comum do ORC monta, antes de edições à mão.

    Uma seção por anomalia, entre as etapas fixas (serviços preliminares antes;
    pintura, entulho e limpeza depois).
    """
    grupos = _grupos(estruturas, condominio, anomalias, catalogo, parametros)
    secoes = []
    for grupo in grupos:
        linhas = tuple(
            _linha_propria(servico, catalogo, precos, parametros)
            if servico.proprio
            else montar_linha(
                servico.codigo, servico.unidade, servico.quantidade, precos, parametros
            )
            for servico in grupo.servicos
        )
        secoes.append(Secao(grupo.titulo, linhas))
    totais = calcular_totais((l for secao in secoes for l in secao.linhas), parametros)
    return Orcamento(tuple(secoes), totais, parametros, precos)


def codigos_necessarios(
    anomalias: Iterable[OcorrenciaComum],
    catalogo: CatalogoComum,
    condominio: DadosCondominio = DadosCondominio(),
) -> tuple[str, ...]:
    """Códigos SINAPI a buscar antes de orcar_condominio (inclui os das composições)."""
    # As medidas não mudam os códigos: bastam o catálogo e as anomalias.
    estrutura = Estrutura("x", "", 1)
    ocorrencias = [
        OcorrenciaComum(o.anomalia, o.reparo_id, o.percentual) for o in anomalias
    ]
    codigos: dict[str, None] = {}
    for grupo in _grupos([estrutura], condominio, ocorrencias, catalogo, ParametrosComum()):
        for servico in grupo.servicos:
            if not servico.proprio:
                codigos[servico.codigo] = None
                continue
            for componente in (_composicao(servico, catalogo) or {}).get("componentes") or []:
                if _codigo_sinapi(componente):
                    codigos[_codigo_sinapi(componente)] = None
    return tuple(codigos)


# ----------------------------------------------------------------- rascunho

def ler_rascunho_area_comum(
    conteudo: str,
) -> tuple[list[Estrutura], DadosCondominio, list[OcorrenciaComum]]:
    """Lê um rascunho da Área Comum do ORC (versão 6 ou anterior).

    As edições feitas à mão na grade do orçamento (quantidades trocadas, itens e
    etapas acrescentados) não são lidas.
    """
    try:
        bruto = json.loads(conteudo)
    except (TypeError, ValueError):
        raise ErroOrcamento("O rascunho está corrompido ou incompleto.") from None
    if not isinstance(bruto, dict) or "versao" not in bruto:
        raise ErroOrcamento("O arquivo não contém um rascunho de Área Comum.")
    try:
        versao = int(bruto["versao"])
    except (TypeError, ValueError):
        raise ErroOrcamento("O arquivo não contém um rascunho de Área Comum.") from None
    if versao > VERSAO_RASCUNHO:
        raise ErroOrcamento("Este rascunho foi salvo em uma versão mais nova do ORC.")
    dados = normalizar_rascunho(bruto)

    manuais = dados["percentuais_manuais"]
    if manuais is not None:
        manuais = {tuple(par) for par in manuais}

    def fixados(origem: str, percentuais: dict) -> dict:
        # Rascunho antigo, sem a lista dos fixados: vale o que está escrito.
        if manuais is None:
            return {chave: valor for chave, valor in percentuais.items() if valor}
        return {c: valor for c, valor in percentuais.items() if (origem, c) in manuais}

    estruturas = [
        Estrutura(
            id=e["id"],
            nome=e["nome"],
            quantidade=e["quantidade"],
            tipo=e["tipo"],
            medidas=e["medidas"],
            esquadrias={
                j["id"]: Esquadria(j["dim_x"], j["dim_y"], j["h_peitoril"], j["qtd_por_pav"])
                for j in e["esquadrias"]
                if j["dim_x"] or j["dim_y"] or j["h_peitoril"] or j["qtd_por_pav"]
            },
            percentuais=fixados(e["id"], e["percentuais"]),
            tipo_estrutura=e["tipo_estrutura"],
            tipo_cobertura=e["tipo_cobertura"],
        )
        for e in dados["estruturas"]
    ]
    iniciais = dados["dados_iniciais"]
    condominio = DadosCondominio(
        nome=dados["condominio"]["nome"],
        municipio=dados["condominio"]["municipio"],
        uf=dados["condominio"]["uf"],
        medidas=iniciais["medidas"],
        percentuais=fixados(LOCAL_CONDOMINIO, iniciais["percentuais"]),
        considerar_servicos_preliminares=dados["considerar_servicos_preliminares"],
        considerar_pintura=dados["considerar_pintura"],
        considerar_destinacao_entulho=dados["considerar_destinacao_entulho"],
        considerar_limpeza_geral=dados["considerar_limpeza_geral"],
        duas_demaos_fundo_selador=dados["duas_demaos_fundo_selador"],
        bdi_percent=para_decimal(numero(iniciais["bdi_percent"])),
    )
    ocorrencias = [
        OcorrenciaComum(
            anomalia=a["nome"],
            reparo_id=a["reparo_id"],
            percentual=a["percentual"],
            local=local_valido(dados, a["local"]),
            respostas={v["pergunta"]: v["valor"] for v in a.get("variaveis") or []},
        )
        for a in dados["anomalias_orcamento"]
    ]
    return estruturas, condominio, ocorrencias
