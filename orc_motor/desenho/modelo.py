"""O desenho como dado: camadas Externa, Hall e paredes internas.

Coordenadas em metros (float). O formato em dicionário é o mesmo que o ORC
grava no .orccad e nos rascunhos da Área Comum.
"""

from __future__ import annotations

from dataclasses import dataclass

from orc_motor.desenho.geometria import (
    Ponto,
    desenho_camadas_para_dict,
    dict_para_camadas,
)


@dataclass(frozen=True)
class Camada:
    pontos: tuple[Ponto, ...] = ()
    fechado: bool = False

    @property
    def desenhada(self) -> bool:
        return len(self.pontos) >= 2


@dataclass(frozen=True)
class NomeComodo:
    """Nome dado pelo usuário a um cômodo; vale para o cômodo que contém `posicao`."""

    posicao: Ponto
    nome: str


@dataclass(frozen=True)
class Desenho:
    externa: Camada = Camada()
    hall: Camada = Camada()
    paredes: tuple[Camada, ...] = ()
    nomes_comodos: tuple[NomeComodo, ...] = ()
    # 0 = medidas pelo eixo das paredes, sem descontar espessura.
    espessura_paredes_m: float = 0.0


def desenho_de_dict(dados) -> Desenho:
    """Lê o dicionário do desenho (formatos antigo e novo)."""
    camadas = dict_para_camadas(dados)

    def camada(chave: str) -> Camada:
        pontos, fechado = camadas.get(chave, ([], False))
        return Camada(tuple(pontos), bool(fechado))

    paredes = tuple(
        camada(chave)
        for chave in sorted(
            (c for c in camadas if c.startswith("parede_")),
            key=lambda c: int(c.split("_", 1)[1]),
        )
    )

    nomes: list[NomeComodo] = []
    espessura = 0.0
    if isinstance(dados, dict):
        for item in dados.get("nomes_comodos") or []:
            try:
                nomes.append(
                    NomeComodo(Ponto(float(item["x"]), float(item["y"])), str(item["nome"]))
                )
            except (KeyError, TypeError, ValueError):
                continue
        try:
            espessura = max(0.0, float(dados.get("espessura_paredes_m") or 0))
        except (TypeError, ValueError):
            espessura = 0.0

    return Desenho(
        externa=camada("externa"),
        hall=camada("hall"),
        paredes=paredes,
        nomes_comodos=tuple(nomes),
        espessura_paredes_m=espessura,
    )


def desenho_em_dict(desenho: Desenho) -> dict:
    """Dicionário no mesmo formato que o painel de desenho do ORC exporta."""
    dados = desenho_camadas_para_dict(
        externa_pontos=desenho.externa.pontos,
        externa_fechado=desenho.externa.fechado,
        hall_pontos=desenho.hall.pontos,
        hall_fechado=desenho.hall.fechado,
        paredes=[(p.pontos, p.fechado) for p in desenho.paredes],
    )
    if desenho.nomes_comodos:
        dados["nomes_comodos"] = [
            {"x": float(n.posicao.x), "y": float(n.posicao.y), "nome": n.nome}
            for n in desenho.nomes_comodos
        ]
    if desenho.espessura_paredes_m > 0:
        dados["espessura_paredes_m"] = float(desenho.espessura_paredes_m)
    return dados


__all__ = [
    "Camada",
    "Desenho",
    "NomeComodo",
    "desenho_de_dict",
    "desenho_em_dict",
]
