"""Os desenhos de teste dão o resultado gravado em desenhos/esperados.json."""

from __future__ import annotations

import json

import pytest

from orc_motor.tests.gerar_esperados import ARQUIVO_ESPERADOS, PASTA, resultado_do_desenho

ESPERADOS = json.loads(ARQUIVO_ESPERADOS.read_text(encoding="utf-8"))
DESENHOS = sorted(PASTA.glob("*.orccad"))


def test_todo_desenho_tem_resultado_esperado():
    assert sorted(ESPERADOS) == [d.name for d in DESENHOS]
    assert len(DESENHOS) >= 5


@pytest.mark.parametrize("arquivo", DESENHOS, ids=lambda a: a.stem)
def test_medidas(arquivo):
    obtido = resultado_do_desenho(arquivo.read_text(encoding="utf-8"))
    # Medidas são Decimal em 2 casas: comparação exata.
    assert obtido["medidas"] == ESPERADOS[arquivo.name]["medidas"]
    assert obtido["volume"] == ESPERADOS[arquivo.name]["volume"]


@pytest.mark.parametrize("arquivo", DESENHOS, ids=lambda a: a.stem)
def test_comodos(arquivo):
    obtido = resultado_do_desenho(arquivo.read_text(encoding="utf-8"))["comodos"]
    esperado = ESPERADOS[arquivo.name]["comodos"]
    assert [c["nome"] for c in obtido] == [c["nome"] for c in esperado]
    for o, e in zip(obtido, esperado):
        for campo in ("area_m2", "perimetro_m", "area_util_m2", "perimetro_util_m"):
            if e[campo] is None:
                assert o[campo] is None
            else:
                assert o[campo] == pytest.approx(e[campo], abs=1e-9)
        for campo in ("pontos", "poligono_util"):
            assert len(o[campo]) == len(e[campo])
            for po, pe in zip(o[campo], e[campo]):
                assert po == pytest.approx(pe, abs=1e-9)
