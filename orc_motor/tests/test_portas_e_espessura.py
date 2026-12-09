"""Portas (só informativas) e espessura externa, interna e por parede."""

from __future__ import annotations

import json

import pytest

from orc_motor.desenho import (
    Camada,
    Desenho,
    NomeComodo,
    Ponto,
    Porta,
    desenho_de_dict,
    desenho_em_dict,
    detectar_comodos,
    folha_aberta,
    gravar_orccad,
    ler_orccad,
    porta_automatica,
)
from orc_motor.desenho.portas import com_largura, largura_padrao, trocar_dobradica, trocar_sentido


def _linha(*pontos, fechado=False, espessura=None):
    return Camada(tuple(Ponto(x, y) for x, y in pontos), fechado, espessura)


def _perto(p: Ponto, x: float, y: float) -> bool:
    return abs(p.x - x) < 1e-9 and abs(p.y - y) < 1e-9


# 6 x 4 m: Sala à esquerda (x de 0 a 3); à direita, Banheiro embaixo (y de 0
# a 1,5) e Dormitório em cima.
def _planta(**campos) -> Desenho:
    return Desenho(
        externa=_linha((0, 0), (6, 0), (6, 4), (0, 4), fechado=True),
        paredes=(_linha((3, 0), (3, 4)), _linha((3, 1.5), (6, 1.5))),
        nomes_comodos=(
            NomeComodo(Ponto(1, 2), "Sala"),
            NomeComodo(Ponto(4.5, 0.7), "Banheiro"),
            NomeComodo(Ponto(4.5, 3), "Dormitório 1"),
        ),
        **campos,
    )


def _comodo(comodos, nome):
    return next(c for c in comodos if c.nome == nome)


# ------------------------------------------------------------------ espessura


def test_externa_e_interna_separadas():
    comodos = detectar_comodos(_planta(espessura_externa_m=0.20, espessura_interna_m=0.10))
    sala = _comodo(comodos, "Sala")
    # Externa toda para dentro (0,20); interna pelo eixo (0,05 para cada lado).
    assert sala.area_util_m2 == pytest.approx((3 - 0.20 - 0.05) * (4 - 0.40))


def test_parede_com_espessura_propria():
    planta = _planta(espessura_externa_m=0.20, espessura_interna_m=0.10)
    grossa = (replace_espessura(planta.paredes[0], 0.30), planta.paredes[1])
    comodos = detectar_comodos(Desenho(**{**planta.__dict__, "paredes": grossa}))
    sala = _comodo(comodos, "Sala")
    banheiro = _comodo(comodos, "Banheiro")
    assert sala.area_util_m2 == pytest.approx((3 - 0.20 - 0.15) * (4 - 0.40))
    # Banheiro: parede grossa à esquerda (0,15), fina em cima (0,05), externa embaixo e à direita.
    assert banheiro.area_util_m2 == pytest.approx((3 - 0.15 - 0.20) * (1.5 - 0.20 - 0.05))


def test_so_a_parede_propria_sem_espessura_geral():
    planta = _planta()
    paredes = (replace_espessura(planta.paredes[0], 0.10), planta.paredes[1])
    comodos = detectar_comodos(Desenho(**{**planta.__dict__, "paredes": paredes}))
    assert _comodo(comodos, "Sala").area_util_m2 == pytest.approx((3 - 0.05) * 4)


def test_arquivo_antigo_com_uma_espessura_vale_para_todas():
    dados = desenho_em_dict(_planta())
    dados["espessura_paredes_m"] = 0.15
    desenho = desenho_de_dict(dados)
    assert desenho.espessura_externa_m == desenho.espessura_interna_m == 0.15
    assert all(p.espessura_m is None for p in desenho.paredes)


def replace_espessura(camada: Camada, metros: float) -> Camada:
    return Camada(camada.pontos, camada.fechado, metros)


# ------------------------------------------------------------------ portas


def test_porta_entre_sala_e_banheiro():
    comodos = detectar_comodos(_planta())
    a, b = Ponto(3, 0.1), Ponto(3, 0.8)
    assert largura_padrao(comodos, a, b) == 0.70
    porta = porta_automatica(comodos, a, b)
    # Abre para o banheiro (x > 3) e a dobradiça fica junto do canto de baixo.
    assert _perto(porta.dobradica, 3, 0.1)
    assert _perto(folha_aberta(porta), 3.7, 0.1)


def test_dobradica_vai_para_o_canto_mais_perto():
    comodos = detectar_comodos(_planta())
    # Vão de y=2,9 a y=3,7 na parede Sala | Dormitório: canto de cima (y=4) está mais perto.
    porta = porta_automatica(comodos, Ponto(3, 2.9), Ponto(3, 3.7))
    assert largura_padrao(comodos, Ponto(3, 2.9), Ponto(3, 3.7)) == 0.80
    assert _perto(porta.dobradica, 3, 3.7)
    assert _perto(folha_aberta(porta), 3.8, 3.7)


def test_porta_de_entrada_abre_para_dentro():
    comodos = detectar_comodos(_planta())
    porta = porta_automatica(comodos, Ponto(1.8, 0), Ponto(1.0, 0))
    assert _perto(porta.dobradica, 1.0, 0)
    assert _perto(folha_aberta(porta), 1.0, 0.8)


def test_entre_dois_comodos_abre_para_o_menor():
    comodos = detectar_comodos(_planta())
    porta = porta_automatica(comodos, Ponto(5.2, 1.5), Ponto(4.5, 1.5))
    fim = folha_aberta(porta)
    assert fim.y < 1.5  # banheiro (menor) fica embaixo
    assert _perto(porta.dobradica, 5.2, 1.5)  # canto da direita (x=6) mais perto


def test_trocas_e_largura():
    comodos = detectar_comodos(_planta())
    porta = porta_automatica(comodos, Ponto(3, 0.1), Ponto(3, 0.8))
    outra_ponta = trocar_dobradica(porta)
    assert _perto(outra_ponta.dobradica, 3, 0.8)
    assert folha_aberta(outra_ponta).x > 3  # continua abrindo para o banheiro
    assert folha_aberta(trocar_sentido(porta)).x < 3
    larga = com_largura(porta, 0.9)
    assert _perto(larga.dobradica, 3, 0.1) and larga.largura_m == pytest.approx(0.9)


def test_porta_nao_muda_medidas():
    sem = detectar_comodos(_planta(espessura_externa_m=0.15, espessura_interna_m=0.15))
    porta = Porta(Ponto(3, 0.1), Ponto(3, 0.8), False)
    com = detectar_comodos(
        _planta(espessura_externa_m=0.15, espessura_interna_m=0.15, portas=(porta,))
    )
    assert [(c.nome, c.area_util_m2, c.perimetro_util_m) for c in sem] == [
        (c.nome, c.area_util_m2, c.perimetro_util_m) for c in com
    ]


# ------------------------------------------------------------------ arquivo


def test_ida_e_volta_com_portas_e_espessuras():
    planta = _planta(
        espessura_externa_m=0.18,
        espessura_interna_m=0.12,
        portas=(Porta(Ponto(3, 0.1), Ponto(3, 0.8), False),),
    )
    planta = Desenho(**{**planta.__dict__, "paredes": (replace_espessura(planta.paredes[0], 0.25), planta.paredes[1])})
    texto = gravar_orccad(planta)
    assert ler_orccad(texto) == planta
    dados = json.loads(texto)["desenho"]
    assert dados["paredes"][0]["espessura_m"] == 0.25
    assert "espessura_m" not in dados["paredes"][1]


def test_porta_com_defeito_e_ignorada():
    dados = desenho_em_dict(_planta())
    dados["portas"] = [
        {"dobradica": {"x": 1, "y": 0}},
        {"dobradica": {"x": 1, "y": 0}, "batente": {"x": 1, "y": 0}},
        {"dobradica": {"x": 1, "y": 0}, "batente": {"x": 1.8, "y": 0}, "abre_para_esquerda": True},
    ]
    assert len(desenho_de_dict(dados).portas) == 1
