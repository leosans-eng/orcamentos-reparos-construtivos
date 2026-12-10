"""Grava desenhos/esperados.json com o resultado atual de cada desenho de teste.

Rodar só quando uma mudança de resultado for intencional (e revisar o diff):
    python -m orc_motor.tests.gerar_esperados
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from orc_motor.desenho import detectar_comodos, ler_orccad, medidas_estrutura, volume_estrutura

PASTA = Path(__file__).resolve().parent / "desenhos"
ARQUIVO_ESPERADOS = PASTA / "esperados.json"

# Parâmetros fixos do volume nos testes: 4 pavimentos de 2,80 m e platibanda de 1,10 m.
VOLUME_TESTE = {"pavimentos": 4, "pe_direito": Decimal("2.80"), "platibanda": Decimal("1.10")}


def _pontos(pontos) -> list[list[float]]:
    return [[p.x, p.y] for p in pontos]


def resultado_do_desenho(conteudo: str) -> dict:
    desenho = ler_orccad(conteudo)
    volume = volume_estrutura(desenho, **VOLUME_TESTE)
    return {
        "medidas": {k: str(v) for k, v in medidas_estrutura(desenho).preenchidas().items()},
        "comodos": [
            {
                "nome": c.nome,
                "area_m2": c.area_m2,
                "perimetro_m": c.perimetro_m,
                "area_util_m2": c.area_util_m2,
                "perimetro_util_m": c.perimetro_util_m,
                "pontos": _pontos(c.pontos),
                "poligono_util": _pontos(c.poligono_util),
            }
            for c in detectar_comodos(desenho)
        ],
        "volume": {
            "contorno": _pontos(volume.contorno),
            "altura_laje_m": str(volume.altura_laje_m),
            "altura_total_m": str(volume.altura_total_m),
            "niveis_lajes_m": [str(n) for n in volume.niveis_lajes_m],
        },
    }


def main() -> None:
    esperados = {
        arquivo.name: resultado_do_desenho(arquivo.read_text(encoding="utf-8"))
        for arquivo in sorted(PASTA.glob("*.orccad"))
    }
    ARQUIVO_ESPERADOS.write_text(
        json.dumps(esperados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{len(esperados)} desenhos gravados em {ARQUIVO_ESPERADOS}")


if __name__ == "__main__":
    main()
