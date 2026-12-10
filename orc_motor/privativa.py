"""Orçamento da Área Privativa (uma unidade)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Iterator, Mapping, Sequence

from orc_motor.comodos import COMODOS_PRIVATIVA
from orc_motor.identificadores import com_ids_privativa
from orc_motor.numeros import para_decimal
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

ZERO = Decimal(0)
ACOMPANHAMENTO = "acompanhamento_tecnico"
GRUPO_REPINTURA = "repintura"

# ------------------------------------------------------------------ títulos

TITULO_REPINTURA = "Repintura após intervenções"
_TITULOS = {
    "reparo_pisos_ceramicos": "Reparo de Pisos Cerâmicos",
    "reparo_azulejos": "Reparo de Azulejos",
    "reparo_trincas": "Intervenção de fissuras e trincas",
    "reparo_esquadrias": "Reparo de infiltrações por esquadrias",
    "reparo_umidade_teto": "Reparo de umidade no teto",
    "reparo_umidade_parede": "Reparo de umidade na parede",
    "reparo_dr": "Instalação de Dispositivo DR",
    GRUPO_REPINTURA: TITULO_REPINTURA,
}
_GRUPOS = {titulo.casefold(): grupo for grupo, titulo in _TITULOS.items()}


def titulos_padrao() -> list[str]:
    return list(_TITULOS.values())


def titulo_do_grupo(grupo: str) -> str:
    """Título legível do grupo gravado no cadastro. Texto livre volta como está."""
    grupo = str(grupo or "").strip()
    return _TITULOS.get(grupo, grupo)


def grupo_do_titulo(titulo: str) -> str:
    """Contrário de titulo_do_grupo: o que deve ser gravado no cadastro."""
    titulo = str(titulo or "").strip()
    return _GRUPOS.get(titulo.casefold(), titulo)


def _ordem_secao(titulo: str) -> int:
    if titulo == TITULO_REPINTURA.upper():
        return 4
    if "ACOMPANHAMENTO" in titulo:
        return 1
    if "PISOS" in titulo or "AZULEJOS" in titulo:
        return 2
    if "ENTULHO" in titulo or "LIMPEZA" in titulo:
        return 5
    return 3


# ------------------------------------------------------------------ dados

@dataclass(frozen=True)
class MedidasComodo:
    """Medidas de um cômodo: áreas em m² e perímetro em m."""

    nome: str
    piso: Decimal = ZERO
    rev_arg: Decimal = ZERO  # parede com revestimento argamassado
    rev_cer: Decimal = ZERO  # parede com revestimento cerâmico
    perimetro: Decimal = ZERO

    def __post_init__(self):
        for campo in ("piso", "rev_arg", "rev_cer", "perimetro"):
            object.__setattr__(self, campo, para_decimal(getattr(self, campo)))


@dataclass(frozen=True)
class Ocorrencia:
    """Uma anomalia e os cômodos em que ela aparece."""

    anomalia: str  # id (ou nome) no catálogo
    comodos: tuple[str, ...]


@dataclass(frozen=True)
class Etapa:
    codigo: str
    unidade: str
    tipo_calculo: str
    coeficiente: Decimal = Decimal(1)
    grupo_planilha: str = ""
    id: str = ""

    @property
    def repintura(self) -> bool:
        return self.grupo_planilha == GRUPO_REPINTURA


@dataclass(frozen=True)
class Anomalia:
    nome: str
    grupo: str
    etapas: tuple[Etapa, ...]
    id: str = ""
    # Onde a anomalia pode ser marcada.
    comodos_permitidos: tuple[str, ...] = tuple(COMODOS_PRIVATIVA)


@dataclass(frozen=True)
class ItemGeral:
    """Item do orçamento inteiro (ex.: limpeza), que não depende dos cômodos."""

    chave: str
    descricao: str
    tipo: str
    etapas: tuple[Etapa, ...]


@dataclass(frozen=True)
class Catalogo:
    anomalias: Mapping[str, Anomalia]
    itens_gerais: tuple[ItemGeral, ...] = ()
    # Versão do catálogo na API, se veio de lá.
    versao: int | None = None

    def buscar(self, referencia: str) -> Anomalia | None:
        """A anomalia com este id; na falta, com este nome."""
        for anomalia in self.anomalias.values():
            if anomalia.id and anomalia.id == referencia:
                return anomalia
        return self.anomalias.get(referencia)


@dataclass(frozen=True)
class LinhaComodo:
    """Linha da prévia: um item de uma anomalia num cômodo."""

    comodo: str
    grupo_planilha: str
    linha: Linha


def _etapas(dados: Iterable[dict] | None) -> tuple[Etapa, ...]:
    return tuple(
        Etapa(
            codigo=str(item["codigo_sinapi"]).strip(),
            unidade=str(item.get("unidade") or ""),
            tipo_calculo=str(item.get("tipo_calculo") or ""),
            coeficiente=para_decimal(item.get("coeficiente", 1)),
            grupo_planilha=str(item.get("grupo_planilha") or ""),
            id=item["id"],
        )
        for item in dados or ()
    )


def _comodos_permitidos(nomes: Iterable[str] | None) -> tuple[str, ...]:
    if nomes is None:
        return tuple(COMODOS_PRIVATIVA)
    nomes = {str(nome) for nome in nomes}
    return tuple(comodo for comodo in COMODOS_PRIVATIVA if comodo in nomes)


def catalogo_de_dict(dados: dict, versao: int | None = None) -> Catalogo:
    """Catálogo no formato do JSON de anomalias da Área Privativa."""
    dados = com_ids_privativa(dados)
    return Catalogo(
        anomalias={
            nome: Anomalia(
                nome=nome,
                grupo=grupo_do_titulo(item.get("grupo_reparo")) or nome,
                etapas=_etapas(item.get("etapas")),
                id=item["id"],
                comodos_permitidos=_comodos_permitidos(item.get("comodos_permitidos")),
            )
            for nome, item in (dados.get("anomalias") or {}).items()
        },
        itens_gerais=tuple(
            ItemGeral(
                chave=chave,
                descricao=str(item.get("descricao") or chave),
                tipo=str(item.get("tipo") or ""),
                etapas=_etapas(item.get("etapas")),
            )
            for chave, item in (dados.get("itens_gerais") or {}).items()
        ),
        versao=versao,
    )


# ------------------------------------------------------------------ contas

def quantidade_da_etapa(etapa: Etapa, medidas: MedidasComodo | None) -> Decimal:
    """Quantidade de uma etapa num cômodo, sem arredondar."""
    if etapa.tipo_calculo in ("por_comodo", "fixo"):
        return etapa.coeficiente
    if medidas is None:
        return ZERO
    base = {
        "area_piso": medidas.piso,
        "area_rev_arg": medidas.rev_arg,
        "area_rev_cer": medidas.rev_cer,
        "perimetro": medidas.perimetro,
    }.get(etapa.tipo_calculo, ZERO)
    return base * etapa.coeficiente


def _itens_gerais(
    catalogo: Catalogo, parametros: Parametros
) -> Iterator[tuple[ItemGeral, Etapa, Decimal]]:
    for item in catalogo.itens_gerais:
        acompanhamento = item.chave == ACOMPANHAMENTO
        if item.tipo != "automatico" and not (
            item.tipo == "checkbox" and acompanhamento and parametros.incluir_acompanhamento
        ):
            continue
        for etapa in item.etapas:
            quantidade = quantidade_da_etapa(etapa, None)
            if acompanhamento and parametros.horas_acompanhamento is not None:
                quantidade = parametros.horas_acompanhamento
            yield item, etapa, quantidade


def codigos_necessarios(
    anomalias: Iterable[Ocorrencia], catalogo: Catalogo, parametros: Parametros
) -> list[str]:
    """Códigos SINAPI cujo preço é preciso buscar para fazer este orçamento."""
    codigos: dict[str, None] = {}
    for ocorrencia in anomalias:
        anomalia = catalogo.buscar(ocorrencia.anomalia)
        if anomalia:
            codigos.update(dict.fromkeys(etapa.codigo for etapa in anomalia.etapas))
    codigos.update(dict.fromkeys(e.codigo for _i, e, _q in _itens_gerais(catalogo, parametros)))
    return list(codigos)


def _medidas_por_nome(comodos: Iterable[MedidasComodo]) -> dict[str, MedidasComodo]:
    por_nome: dict[str, MedidasComodo] = {}
    for comodo in comodos:
        if comodo.nome in por_nome:
            raise ErroOrcamento(f"O cômodo {comodo.nome} aparece mais de uma vez.")
        por_nome[comodo.nome] = comodo
    return por_nome


def _medidas(por_nome: Mapping[str, MedidasComodo], nome: str) -> MedidasComodo:
    if nome not in por_nome:
        raise ErroOrcamento(f"Faltam as medidas do cômodo {nome}.")
    return por_nome[nome]


def previa_da_ocorrencia(
    ocorrencia: Ocorrencia,
    comodos: Sequence[MedidasComodo],
    catalogo: Catalogo,
    precos: TabelaPrecos,
    parametros: Parametros,
) -> list[LinhaComodo]:
    """Itens de uma anomalia, cômodo a cômodo, como se fosse a única do orçamento."""
    anomalia = catalogo.buscar(ocorrencia.anomalia)
    if anomalia is None:
        return []
    por_nome = _medidas_por_nome(comodos)
    linhas: list[LinhaComodo] = []
    repintados: set[tuple[str, str]] = set()
    for nome in ocorrencia.comodos:
        medidas = _medidas(por_nome, nome)
        for etapa in anomalia.etapas:
            if etapa.repintura:
                if (nome, etapa.codigo) in repintados:
                    continue
                repintados.add((nome, etapa.codigo))
            linhas.append(LinhaComodo(nome, etapa.grupo_planilha, montar_linha(
                etapa.codigo, etapa.unidade, quantidade_da_etapa(etapa, medidas),
                precos, parametros,
            )))
    return linhas


def orcar_unidade(
    comodos: Sequence[MedidasComodo],
    anomalias: Sequence[Ocorrencia],
    catalogo: Catalogo,
    precos: TabelaPrecos,
    parametros: Parametros = Parametros(),
) -> Orcamento:
    """Orçamento de uma unidade.

    Cada item soma os cômodos e só então arredonda. A repintura de um mesmo
    cômodo com o mesmo código entra uma vez só, mesmo pedida por várias anomalias.
    """
    por_nome = _medidas_por_nome(comodos)
    # (grupo, grupo da planilha, código, unidade) → quantidade
    somas: dict[tuple[str, str, str, str], Decimal] = {}

    def somar(grupo: str, etapa: Etapa, quantidade: Decimal) -> None:
        chave = (grupo, etapa.grupo_planilha, etapa.codigo, etapa.unidade)
        somas[chave] = somas.get(chave, ZERO) + quantidade

    repintados: set[tuple[str, str]] = set()
    for ocorrencia in anomalias:
        anomalia = catalogo.buscar(ocorrencia.anomalia)
        if anomalia is None:
            raise ErroOrcamento(f"Anomalia não encontrada no cadastro: {ocorrencia.anomalia}")
        for nome in ocorrencia.comodos:
            medidas = _medidas(por_nome, nome)
            for etapa in anomalia.etapas:
                if etapa.repintura:
                    if (nome, etapa.codigo) in repintados:
                        continue
                    repintados.add((nome, etapa.codigo))
                somar(anomalia.grupo, etapa, quantidade_da_etapa(etapa, medidas))

    for item, etapa, quantidade in _itens_gerais(catalogo, parametros):
        somar(item.descricao, etapa, quantidade)

    por_titulo: dict[str, list[Linha]] = {}
    for (grupo, grupo_planilha, codigo, unidade), quantidade in somas.items():
        if grupo_planilha == GRUPO_REPINTURA:
            grupo = GRUPO_REPINTURA
        por_titulo.setdefault(titulo_do_grupo(grupo).upper(), []).append(
            montar_linha(codigo, unidade, quantidade, precos, parametros)
        )
    secoes = tuple(
        Secao(titulo, tuple(linhas))
        for titulo, linhas in sorted(por_titulo.items(), key=lambda par: _ordem_secao(par[0]))
    )
    return Orcamento(
        secoes=secoes,
        totais=calcular_totais((l for s in secoes for l in s.linhas), parametros),
        parametros=parametros,
        precos=precos,
    )
