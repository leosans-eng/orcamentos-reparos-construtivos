"""Portas: onde ficam, para que lado abrem e a largura padrão.

As portas só completam o desenho: não mudam área nem perímetro de nada.

Regras de obra usadas para a porta "nascer" certa:
- abre PARA DENTRO do cômodo. Entre Sala/Circulação e um cômodo, abre para o
  cômodo; na parede externa, abre para dentro do apartamento; entre dois
  cômodos do mesmo tipo, abre para o menor;
- a dobradiça fica do lado do vão mais perto de um canto desse cômodo, para a
  folha aberta encostar na parede mais próxima;
- largura padrão de 0,80 m, ou 0,70 m se um dos lados for banheiro.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Sequence

from orc_motor.desenho.comodos import Comodo, ponto_dentro
from orc_motor.desenho.geometria import (
    Ponto,
    distancia,
    normal_esquerda,
    ponto_no_segmento,
    unidade_direcao,
)
from orc_motor.desenho.modelo import Porta

LARGURA_PADRAO_M = 0.80
LARGURA_BANHEIRO_M = 0.70
LARGURA_MINIMA_M = 0.30

# Cômodos "de passagem": a porta não abre para eles.
_PASSAGEM = ("sala", "circulacao", "corredor", "hall", "entrada")
_BANHEIRO = ("banheiro", "wc", "bwc", "lavabo")
_SONDA_M = 0.02  # quanto andar para cada lado da parede para achar o cômodo


def _chave(nome: str) -> str:
    texto = unicodedata.normalize("NFKD", str(nome or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.casefold().split())


def _comeca_com(nome: str, opcoes: Sequence[str]) -> bool:
    chave = _chave(nome)
    return any(re.match(rf"{o}\b", chave) for o in opcoes)


def eh_banheiro(nome: str) -> bool:
    return _comeca_com(nome, _BANHEIRO)


def eh_passagem(nome: str) -> bool:
    return _comeca_com(nome, _PASSAGEM)


def _comodo_em(comodos: Sequence[Comodo], ponto: Ponto) -> Comodo | None:
    for comodo in comodos:
        if ponto_dentro(ponto, comodo):
            return comodo
    return None


def comodos_dos_lados(
    comodos: Sequence[Comodo], a: Ponto, b: Ponto
) -> tuple[Comodo | None, Comodo | None]:
    """Cômodos à esquerda e à direita do vão a→b (None = lado de fora)."""
    meio = Ponto((a.x + b.x) / 2, (a.y + b.y) / 2)
    n = normal_esquerda(a, b)
    esquerda = _comodo_em(comodos, Ponto(meio.x + n.x * _SONDA_M, meio.y + n.y * _SONDA_M))
    direita = _comodo_em(comodos, Ponto(meio.x - n.x * _SONDA_M, meio.y - n.y * _SONDA_M))
    return esquerda, direita


def largura_padrao(comodos: Sequence[Comodo], a: Ponto, b: Ponto) -> float:
    """0,70 m se a parede a→b, neste ponto, dá para um banheiro; senão 0,80 m."""
    lados = comodos_dos_lados(comodos, a, b)
    if any(c is not None and eh_banheiro(c.nome) for c in lados):
        return LARGURA_BANHEIRO_M
    return LARGURA_PADRAO_M


def _abre_para_esquerda(esquerda: Comodo | None, direita: Comodo | None) -> bool:
    if esquerda is None or direita is None:
        return direita is None  # parede externa: abre para o lado de dentro
    passagem_e, passagem_d = eh_passagem(esquerda.nome), eh_passagem(direita.nome)
    if passagem_e != passagem_d:
        return passagem_d  # abre para o cômodo que não é passagem
    return esquerda.area_m2 <= direita.area_m2  # mesmo tipo: abre para o menor


def _sem_pontos_alinhados(pts: Sequence[Ponto]) -> list[Ponto]:
    """Tira vértices no meio de um lado reto (encontros de parede do outro lado)."""
    saida = list(pts)
    mudou = True
    while mudou and len(saida) > 3:
        mudou = False
        for i in range(len(saida)):
            anterior, atual, proximo = saida[i - 1], saida[i], saida[(i + 1) % len(saida)]
            if distancia(atual, ponto_no_segmento(atual, anterior, proximo)) < 1e-6:
                del saida[i]
                mudou = True
                break
    return saida


def _folgas_ate_os_cantos(
    comodo: Comodo, a: Ponto, b: Ponto
) -> tuple[float, float] | None:
    """Distância de cada ponta do vão (a, b) até o canto do cômodo naquele lado."""
    pts = _sem_pontos_alinhados(comodo.pontos)
    meio = Ponto((a.x + b.x) / 2, (a.y + b.y) / 2)
    u = unidade_direcao(a, b)
    for i in range(len(pts)):
        c, d = pts[i], pts[(i + 1) % len(pts)]
        if distancia(c, d) < 1e-9:
            continue
        v = unidade_direcao(c, d)
        if abs(u.x * v.y - u.y * v.x) > 1e-3:
            continue
        if distancia(meio, ponto_no_segmento(meio, c, d)) > 1e-3:
            continue
        # Posições ao longo da parede, com o meio do vão no zero.
        tc = (c.x - meio.x) * u.x + (c.y - meio.y) * u.y
        td = (d.x - meio.x) * u.x + (d.y - meio.y) * u.y
        ta = (a.x - meio.x) * u.x + (a.y - meio.y) * u.y
        tb = (b.x - meio.x) * u.x + (b.y - meio.y) * u.y
        return ta - min(tc, td), max(tc, td) - tb
    return None


def porta_automatica(comodos: Sequence[Comodo], a: Ponto, b: Ponto) -> Porta:
    """Porta no vão a→b, abrindo como normalmente se constrói (ver o topo do arquivo)."""
    esquerda, direita = comodos_dos_lados(comodos, a, b)
    para_esquerda = _abre_para_esquerda(esquerda, direita)
    destino = esquerda if para_esquerda else direita
    folgas = _folgas_ate_os_cantos(destino, a, b) if destino is not None else None
    if folgas is not None and folgas[1] < folgas[0] - 1e-6:
        # Canto mais perto da ponta b: a dobradiça vai para lá. Olhando de b
        # para a, os lados se invertem.
        return Porta(dobradica=b, batente=a, abre_para_esquerda=not para_esquerda)
    return Porta(dobradica=a, batente=b, abre_para_esquerda=para_esquerda)


def folha_aberta(porta: Porta) -> Ponto:
    """Ponta da folha com a porta aberta a 90°."""
    n = normal_esquerda(porta.dobradica, porta.batente)
    if not porta.abre_para_esquerda:
        n = Ponto(-n.x, -n.y)
    w = porta.largura_m
    return Ponto(porta.dobradica.x + n.x * w, porta.dobradica.y + n.y * w)


def trocar_dobradica(porta: Porta) -> Porta:
    """Dobradiça na outra ponta do vão; continua abrindo para o mesmo cômodo."""
    return Porta(porta.batente, porta.dobradica, not porta.abre_para_esquerda)


def trocar_sentido(porta: Porta) -> Porta:
    """Abre para o outro lado da parede."""
    return Porta(porta.dobradica, porta.batente, not porta.abre_para_esquerda)


def com_largura(porta: Porta, largura: float) -> Porta:
    """Muda a largura mantendo a dobradiça no lugar."""
    u = unidade_direcao(porta.dobradica, porta.batente)
    batente = Ponto(porta.dobradica.x + u.x * largura, porta.dobradica.y + u.y * largura)
    return Porta(porta.dobradica, batente, porta.abre_para_esquerda)


__all__ = [
    "LARGURA_BANHEIRO_M",
    "LARGURA_MINIMA_M",
    "LARGURA_PADRAO_M",
    "com_largura",
    "comodos_dos_lados",
    "eh_banheiro",
    "eh_passagem",
    "folha_aberta",
    "largura_padrao",
    "porta_automatica",
    "trocar_dobradica",
    "trocar_sentido",
]
