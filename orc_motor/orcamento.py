"""O que todo orçamento tem: preços, parâmetros, linhas, seções e totais."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Mapping

from orc_motor.numeros import arredondar, para_decimal

CEM = Decimal(100)


class ErroOrcamento(ValueError):
    """Não dá para orçar. A mensagem já serve para mostrar ao usuário."""


@dataclass(frozen=True)
class Preco:
    custo: Decimal
    descricao: str = ""

    def __post_init__(self):
        object.__setattr__(self, "custo", para_decimal(self.custo))


@dataclass(frozen=True)
class TabelaPrecos:
    """Preços já buscados por quem chama: código → Preco.

    Mês, UF e regime são só informativos: dizem de onde os preços vieram.
    """

    itens: Mapping[str, Preco]
    mes: str = ""
    uf: str = ""
    regime: str = "não desonerado"

    def obter(self, codigo: str) -> Preco | None:
        return self.itens.get(codigo)


@dataclass(frozen=True)
class Parametros:
    bdi_percent: Decimal = Decimal("30.45")
    incluir_eventuais: bool = False
    eventuais_percent: Decimal = Decimal(10)
    aluguel: Decimal = Decimal(1000)
    incluir_acompanhamento: bool = True
    # Vazio: vale a quantidade de horas do catálogo.
    horas_acompanhamento: Decimal | None = None
    # A planilha mostra a quantidade com estas casas, e o total da linha usa a
    # quantidade já arredondada (por isso a conta fecha na calculadora).
    casas_quantidade: int = 2

    def __post_init__(self):
        for campo in ("bdi_percent", "eventuais_percent", "aluguel", "horas_acompanhamento"):
            valor = getattr(self, campo)
            if valor is not None:
                object.__setattr__(self, campo, para_decimal(valor))


@dataclass(frozen=True)
class Linha:
    codigo: str
    descricao: str
    unidade: str
    quantidade: Decimal
    preco_unitario: Decimal
    total: Decimal
    tem_preco: bool = True
    propria: bool = False  # composição própria, não SINAPI


@dataclass(frozen=True)
class Secao:
    titulo: str
    linhas: tuple[Linha, ...]

    @property
    def subtotal(self) -> Decimal:
        return sum((linha.total for linha in self.linhas), Decimal("0.00"))


@dataclass(frozen=True)
class Totais:
    sem_bdi: Decimal
    bdi: Decimal
    com_bdi: Decimal
    eventuais: Decimal
    aluguel: Decimal
    total: Decimal


@dataclass(frozen=True)
class Orcamento:
    secoes: tuple[Secao, ...]
    totais: Totais
    parametros: Parametros
    precos: TabelaPrecos = field(repr=False)

    @property
    def linhas(self) -> tuple[Linha, ...]:
        return tuple(linha for secao in self.secoes for linha in secao.linhas)

    @property
    def total(self) -> Decimal:
        return self.totais.total

    @property
    def codigos_sem_preco(self) -> tuple[str, ...]:
        """Códigos que entraram por R$ 0,00 porque não estão na tabela de preços."""
        return tuple(dict.fromkeys(l.codigo for l in self.linhas if not l.tem_preco))


def montar_linha(
    codigo: str, unidade: str, quantidade, precos: TabelaPrecos, parametros: Parametros
) -> Linha:
    """Preço em 2 casas × quantidade como aparece = total em 2 casas."""
    preco = precos.obter(codigo)
    quantidade = arredondar(quantidade, parametros.casas_quantidade)
    unitario = arredondar(preco.custo if preco else 0)
    return Linha(
        codigo=codigo,
        descricao=preco.descricao if preco else "Código não encontrado",
        unidade=unidade,
        quantidade=quantidade,
        preco_unitario=unitario,
        total=arredondar(unitario * quantidade),
        tem_preco=preco is not None,
    )


def calcular_totais(linhas: Iterable[Linha], parametros: Parametros) -> Totais:
    """BDI uma vez só, sobre o total. Eventuais sobre o total com BDI."""
    sem_bdi = arredondar(sum((linha.total for linha in linhas), Decimal(0)))
    bdi = arredondar(sem_bdi * parametros.bdi_percent / CEM)
    com_bdi = sem_bdi + bdi
    eventuais = arredondar(
        com_bdi * parametros.eventuais_percent / CEM if parametros.incluir_eventuais else 0
    )
    aluguel = arredondar(parametros.aluguel)
    return Totais(sem_bdi, bdi, com_bdi, eventuais, aluguel, com_bdi + eventuais + aluguel)
