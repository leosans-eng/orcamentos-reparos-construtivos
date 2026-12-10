"""Casos de borda da detecção de cômodos (fora do padrão dos apartamentos).

Valores conferidos contra o código do ORC antes da mudança para o orc_motor.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from orc_motor.desenho import (
    Camada,
    Desenho,
    NomeComodo,
    Ponto,
    detectar_comodos,
    medidas_estrutura,
)


def _linha(*pontos, fechado=False):
    return Camada(tuple(Ponto(x, y) for x, y in pontos), fechado)


def _areas(comodos):
    return [(c.nome, round(c.area_exibida, 2)) for c in comodos]


def test_armario_solto_e_descontado_do_comodo_em_volta():
    desenho = Desenho(
        externa=_linha((0, 0), (12, 0), (12, 6), (0, 6), fechado=True),
        paredes=(
            _linha((7, 0), (7, 6)),
            _linha((2, 2), (3, 2), (3, 3), (2, 3), fechado=True),
        ),
        nomes_comodos=(NomeComodo(Ponto(9, 3), "Quarto"),),
        espessura_externa_m=0.2,
        espessura_interna_m=0.2,
    )
    assert _areas(detectar_comodos(desenho)) == [
        ("Cômodo 1", 36.08),
        ("Quarto", 26.32),
        ("Cômodo 3", 0.64),
    ]


def test_parede_com_folga_encosta_e_parede_solta_e_ignorada():
    desenho = Desenho(
        externa=_linha((0, 0), (10, 0), (10, 5), (5, 5), (5, 10), (0, 10), fechado=True),
        paredes=(_linha((5, 0.05), (5, 5)), _linha((2, 8), (3, 8))),
    )
    assert _areas(detectar_comodos(desenho)) == [("Cômodo 1", 50.0), ("Cômodo 2", 25.0)]


def test_sem_paredes_nao_ha_comodos():
    desenho = Desenho(externa=_linha((0, 0), (4, 0), (4, 4), (0, 4), fechado=True))
    assert detectar_comodos(desenho) == []


def test_externa_aberta_mede_perimetro_e_o_hall_fechado_mede_tudo():
    desenho = Desenho(
        externa=_linha((0, 0), (9, 0), (9, 7)),
        hall=_linha((1, 1), (4, 1), (4, 3), (1, 3), fechado=True),
    )
    medidas = medidas_estrutura(desenho)
    assert medidas.area_construida_m2 is None
    assert medidas.perimetro_beiral_m == Decimal("16.00")
    assert medidas.area_piso_hall_pav_m2 == Decimal("6.00")
    assert medidas.perimetro_hall_parede_pav_m == Decimal("10.00")
    assert len(medidas.preenchidas()) == 7


@pytest.mark.parametrize("espessura", [0.0, 0.15])
def test_nome_vale_para_o_comodo_que_contem_o_ponto(espessura):
    desenho = Desenho(
        externa=_linha((0, 0), (6, 0), (6, 4), (0, 4), fechado=True),
        paredes=(_linha((3, 0), (3, 4)),),
        nomes_comodos=(NomeComodo(Ponto(1, 1), "Dormitório 2"), NomeComodo(Ponto(5, 3), "Dormitório 1")),
        espessura_externa_m=espessura,
        espessura_interna_m=espessura,
    )
    nomes = sorted(c.nome for c in detectar_comodos(desenho))
    assert nomes == ["Dormitório 1", "Dormitório 2"]
