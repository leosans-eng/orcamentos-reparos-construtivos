"""Arredondamento único, medidas, volume e as regras do pacote (sem tela, só biblioteca padrão)."""

from __future__ import annotations

import ast
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from orc_motor.desenho import (
    Camada,
    Desenho,
    Ponto,
    medidas_estrutura,
    volume_estrutura,
)
from orc_motor.numeros import arredondar, para_decimal

RAIZ_PACOTE = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "valor, esperado",
    [
        (2.675, "2.68"),  # no binário é 2,67499…; o round() do Python daria 2,67
        (2.665, "2.67"),
        (1.005, "1.01"),
        (-1.005, "-1.01"),
        (Decimal("0.125"), "0.13"),
        ("10.004", "10.00"),
        (7, "7.00"),
    ],
)
def test_arredondar_metade_para_cima(valor, esperado):
    resultado = arredondar(valor)
    assert isinstance(resultado, Decimal)
    assert str(resultado) == esperado


def test_arredondar_outras_casas():
    assert str(arredondar(1.23456, 4)) == "1.2346"


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), "abc", True, None])
def test_para_decimal_recusa_o_que_nao_e_numero(valor):
    with pytest.raises((ValueError, TypeError)):
        para_decimal(valor)


def _retangulo(largura, altura, fechado=True):
    return Camada((Ponto(0, 0), Ponto(largura, 0), Ponto(largura, altura), Ponto(0, altura)), fechado)


def test_medidas_de_um_retangulo():
    medidas = medidas_estrutura(Desenho(externa=_retangulo(10, 8.333), hall=_retangulo(3, 2)))
    assert medidas.area_construida_m2 == Decimal("83.33")
    assert medidas.perimetro_beiral_m == Decimal("36.67")
    assert medidas.perimetro_paredes_externas_bloco_m == Decimal("36.67")
    assert medidas.perimetro_platibanda_bloco_m == Decimal("36.67")
    assert medidas.area_piso_hall_pav_m2 == Decimal("6.00")
    assert medidas.perimetro_hall_rodape_pav_m == Decimal("10.00")


def test_camada_aberta_nao_tem_area():
    medidas = medidas_estrutura(Desenho(externa=_retangulo(10, 8, fechado=False)))
    assert medidas.area_construida_m2 is None
    assert medidas.perimetro_beiral_m == Decimal("28.00")
    assert medidas.area_piso_hall_pav_m2 is None


def test_desenho_vazio_nao_tem_medidas():
    assert medidas_estrutura(Desenho()).preenchidas() == {}


def test_volume():
    volume = volume_estrutura(Desenho(externa=_retangulo(10, 8)), 3, Decimal("2.8"), Decimal("1.1"))
    assert volume.altura_laje_m == Decimal("8.4")
    assert volume.altura_total_m == Decimal("9.5")
    assert volume.niveis_lajes_m == (Decimal("2.8"), Decimal("5.6"), Decimal("8.4"))
    assert len(volume.contorno) == 4


def test_volume_sem_contorno_fechado():
    volume = volume_estrutura(Desenho(externa=_retangulo(10, 8, fechado=False)), 2, Decimal("3"), 0)
    assert volume.contorno == ()
    assert volume.altura_total_m == Decimal("6")


def _modulos_importados(arquivo: Path) -> set[str]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes.update(a.name.split(".")[0] for a in no.names)
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            nomes.add(no.module.split(".")[0])
    return nomes


CODIGO_DO_PACOTE = [
    p for p in RAIZ_PACOTE.rglob("*.py") if "tests" not in p.relative_to(RAIZ_PACOTE).parts
]


@pytest.mark.parametrize("arquivo", CODIGO_DO_PACOTE, ids=lambda p: p.name)
def test_so_biblioteca_padrao_e_nada_de_tela(arquivo):
    """Regras 1 e 5: nada de tkinter, disco, rede ou bibliotecas de fora."""
    importados = _modulos_importados(arquivo)
    proibidos = {"tkinter", "os", "pathlib", "shutil", "socket", "urllib", "http", "requests"}
    assert not importados & proibidos
    de_fora = {m for m in importados if m not in sys.stdlib_module_names and m != "orc_motor"}
    assert not de_fora
    assert "open(" not in arquivo.read_text(encoding="utf-8")


def test_versao_minima_do_python():
    assert sys.version_info >= (3, 11)
