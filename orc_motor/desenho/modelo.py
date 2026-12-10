"""O desenho como dado: camadas Externa, Hall e paredes internas.

Coordenadas em metros (float). O formato em dicionário é o mesmo que o ORC
grava no .orccad e nos rascunhos da Área Comum.
Campos novos (portas, espessura externa/interna e por parede) são opcionais:
quem não os conhece continua lendo as linhas normalmente.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from orc_motor.desenho.geometria import (
    Ponto,
    desenho_camadas_para_dict,
    dict_para_camadas,
    dict_para_pontos,
    distancia,
)


@dataclass(frozen=True)
class Camada:
    pontos: tuple[Ponto, ...] = ()
    fechado: bool = False
    # Só paredes internas: espessura própria (m). None = usa a geral das internas.
    espessura_m: float | None = None

    @property
    def desenhada(self) -> bool:
        return len(self.pontos) >= 2


@dataclass(frozen=True)
class NomeComodo:
    """Nome dado pelo usuário a um cômodo; vale para o cômodo que contém `posicao`."""

    posicao: Ponto
    nome: str


@dataclass(frozen=True)
class Porta:
    """Porta desenhada numa parede. Só informa: não muda área nem perímetro.

    O vão vai da `dobradica` (onde a folha gira) até o `batente` (onde ela
    fecha). `abre_para_esquerda` diz para que lado a folha abre, olhando da
    dobradiça para o batente.
    """

    dobradica: Ponto
    batente: Ponto
    abre_para_esquerda: bool = True

    @property
    def largura_m(self) -> float:
        return distancia(self.dobradica, self.batente)


@dataclass(frozen=True)
class Desenho:
    externa: Camada = Camada()
    hall: Camada = Camada()
    paredes: tuple[Camada, ...] = ()
    nomes_comodos: tuple[NomeComodo, ...] = ()
    # Espessuras gerais (m). 0 = medidas pelo eixo, sem descontar parede.
    # A linha Externa é a face de fora: a parede externa fica toda para dentro.
    # Paredes internas são desenhadas pelo eixo: metade para cada lado.
    espessura_externa_m: float = 0.0
    espessura_interna_m: float = 0.0
    portas: tuple[Porta, ...] = ()

    @property
    def tem_espessura(self) -> bool:
        return (
            self.espessura_externa_m > 0
            or self.espessura_interna_m > 0
            or any((p.espessura_m or 0) > 0 for p in self.paredes)
        )


def _metros(valor) -> float | None:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return max(0.0, numero) if numero == numero else None  # descarta NaN


def _ponto(item) -> Ponto:
    return Ponto(float(item["x"]), float(item["y"]))


def desenho_de_dict(dados) -> Desenho:
    """Lê o dicionário do desenho (formatos antigo e novo)."""
    camadas = dict_para_camadas(dados)

    def camada(chave: str) -> Camada:
        pontos, fechado = camadas.get(chave, ([], False))
        return Camada(tuple(pontos), bool(fechado))

    # Espessura própria de cada parede, na mesma ordem de dict_para_camadas
    # (que pula paredes com menos de 2 pontos).
    espessuras_paredes: list[float | None] = []
    if isinstance(dados, dict) and isinstance(dados.get("paredes"), list):
        for item in dados["paredes"]:
            item = item if isinstance(item, dict) else {}
            if len(dict_para_pontos(item)[0]) >= 2:
                espessuras_paredes.append(
                    _metros(item["espessura_m"]) if "espessura_m" in item else None
                )

    chaves = sorted(
        (c for c in camadas if c.startswith("parede_")),
        key=lambda c: int(c.split("_", 1)[1]),
    )
    paredes = tuple(
        replace(
            camada(chave),
            espessura_m=espessuras_paredes[i] if i < len(espessuras_paredes) else None,
        )
        for i, chave in enumerate(chaves)
    )

    nomes: list[NomeComodo] = []
    portas: list[Porta] = []
    externa_m = interna_m = 0.0
    if isinstance(dados, dict):
        for item in dados.get("nomes_comodos") or []:
            try:
                nomes.append(NomeComodo(_ponto(item), str(item["nome"])))
            except (KeyError, TypeError, ValueError):
                continue
        for item in dados.get("portas") or []:
            try:
                porta = Porta(
                    _ponto(item["dobradica"]),
                    _ponto(item["batente"]),
                    bool(item.get("abre_para_esquerda", True)),
                )
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if porta.largura_m > 1e-6:
                portas.append(porta)
        # Arquivos antigos têm uma espessura só, para todas as paredes.
        antiga = _metros(dados.get("espessura_paredes_m")) or 0.0
        externa_m = _metros(dados.get("espessura_externa_m", antiga)) or 0.0
        interna_m = _metros(dados.get("espessura_interna_m", antiga)) or 0.0

    return Desenho(
        externa=camada("externa"),
        hall=camada("hall"),
        paredes=paredes,
        nomes_comodos=tuple(nomes),
        espessura_externa_m=externa_m,
        espessura_interna_m=interna_m,
        portas=tuple(portas),
    )


def desenho_em_dict(desenho: Desenho) -> dict:
    """Dicionário no mesmo formato que o painel de desenho do ORC exporta."""
    dados = desenho_camadas_para_dict(
        externa_pontos=desenho.externa.pontos,
        externa_fechado=desenho.externa.fechado,
        hall_pontos=desenho.hall.pontos,
        hall_fechado=desenho.hall.fechado,
        paredes=[(p.pontos, p.fechado, p.espessura_m) for p in desenho.paredes],
    )
    if desenho.nomes_comodos:
        dados["nomes_comodos"] = [
            {"x": float(n.posicao.x), "y": float(n.posicao.y), "nome": n.nome}
            for n in desenho.nomes_comodos
        ]
    if desenho.espessura_externa_m > 0:
        dados["espessura_externa_m"] = float(desenho.espessura_externa_m)
    if desenho.espessura_interna_m > 0:
        dados["espessura_interna_m"] = float(desenho.espessura_interna_m)
    if desenho.portas:
        dados["portas"] = [porta_em_dict(p) for p in desenho.portas]
    return dados


def porta_em_dict(porta: Porta) -> dict:
    return {
        "dobradica": {"x": float(porta.dobradica.x), "y": float(porta.dobradica.y)},
        "batente": {"x": float(porta.batente.x), "y": float(porta.batente.y)},
        "abre_para_esquerda": bool(porta.abre_para_esquerda),
    }


__all__ = [
    "Camada",
    "Desenho",
    "NomeComodo",
    "Porta",
    "desenho_de_dict",
    "desenho_em_dict",
    "porta_em_dict",
]
