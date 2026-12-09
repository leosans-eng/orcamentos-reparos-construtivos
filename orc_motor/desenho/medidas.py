"""O que sai do desenho para o orçamento: cômodos, medidas da estrutura e volume."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from orc_motor.desenho import comodos as _comodos
from orc_motor.desenho.comodos import Comodo, medidas_uteis, ordenar_comodos, ponto_dentro
from orc_motor.desenho.geometria import Ponto, ResultadoDesenho, resultado_desenho
from orc_motor.desenho.modelo import Camada, Desenho
from orc_motor.numeros import arredondar, para_decimal

# Campos que "Salvar planta no orçamento" preenche: (chave, tipo, camada).
CAMPOS_MEDIDAS = (
    ("area_construida_m2", "area", "externa"),
    ("perimetro_beiral_m", "perimetro", "externa"),
    ("perimetro_paredes_externas_bloco_m", "perimetro", "externa"),
    ("perimetro_platibanda_bloco_m", "perimetro", "externa"),
    ("perimetro_hall_parede_pav_m", "perimetro", "hall"),
    ("perimetro_hall_rodape_pav_m", "perimetro", "hall"),
    ("area_laje_hall_pav_m2", "area", "hall"),
    ("area_piso_hall_pav_m2", "area", "hall"),
)


@dataclass(frozen=True)
class MedidasEstrutura:
    """As 8 medidas, em 2 casas. None = não dá para medir (camada vazia ou aberta)."""

    area_construida_m2: Decimal | None = None
    perimetro_beiral_m: Decimal | None = None
    perimetro_paredes_externas_bloco_m: Decimal | None = None
    perimetro_platibanda_bloco_m: Decimal | None = None
    perimetro_hall_parede_pav_m: Decimal | None = None
    perimetro_hall_rodape_pav_m: Decimal | None = None
    area_laje_hall_pav_m2: Decimal | None = None
    area_piso_hall_pav_m2: Decimal | None = None

    def preenchidas(self) -> dict[str, Decimal]:
        """Só as medidas com valor, na ordem dos campos."""
        valores = {chave: getattr(self, chave) for chave, _tipo, _camada in CAMPOS_MEDIDAS}
        return {chave: valor for chave, valor in valores.items() if valor is not None}


@dataclass(frozen=True)
class Volume:
    """Contorno externo levantado pela altura, para a visão 3D (não entra em conta)."""

    contorno: tuple[Ponto, ...]  # vazio se a Externa não está fechada
    pavimentos: int
    pe_direito_m: Decimal
    platibanda_m: Decimal
    altura_laje_m: Decimal  # pé-direito × pavimentos
    altura_total_m: Decimal  # laje + platibanda
    niveis_lajes_m: tuple[Decimal, ...]  # altura de cada laje, do 1º pavimento ao topo


def resultado_camada(camada: Camada) -> ResultadoDesenho | None:
    if not camada.desenhada:
        return None
    return resultado_desenho(camada.pontos, fechado=camada.fechado)


def medidas_dos_resultados(
    externa: ResultadoDesenho | None, hall: ResultadoDesenho | None
) -> MedidasEstrutura:
    """Medidas a partir da área e do perímetro já calculados de cada camada."""
    resultados = {"externa": externa, "hall": hall}
    valores = {}
    for chave, tipo, nome_camada in CAMPOS_MEDIDAS:
        resultado = resultados[nome_camada]
        if resultado is None or (tipo == "area" and not resultado.fechado):
            continue
        valor = resultado.valor_para(tipo)
        if valor <= 0:
            continue
        valores[chave] = arredondar(valor, 2)
    return MedidasEstrutura(**valores)


def medidas_estrutura(desenho: Desenho) -> MedidasEstrutura:
    return medidas_dos_resultados(
        resultado_camada(desenho.externa), resultado_camada(desenho.hall)
    )


def _segmentos(pontos, fechado: bool) -> list[tuple[Ponto, Ponto]]:
    """Lados da camada; o lado de fechamento só conta com 3 pontos ou mais."""
    n = len(pontos)
    if n < 2:
        return []
    saida = [(pontos[i], pontos[i + 1]) for i in range(n - 1)]
    if fechado and n >= 3:
        saida.append((pontos[-1], pontos[0]))
    return saida


def detectar_comodos(desenho: Desenho) -> list[Comodo]:
    """Cômodos formados pela Externa + paredes internas (vazio se não há paredes).

    Cada cômodo traz nome (o dado pelo usuário ou "Cômodo N"), área e perímetro
    brutos e, se houver espessura de parede, área, perímetro e polígono úteis.
    Vêm na ordem padrão (Sala, Circulação, Dormitórios…).
    """
    paredes = [p for p in desenho.paredes if p.desenhada]
    if not paredes:
        return []
    externa = desenho.externa
    linhas = [(externa.pontos, externa.fechado)] + [(p.pontos, p.fechado) for p in paredes]
    recuos = recuos_das_paredes(desenho)
    finais = []
    for comodo in _comodos.detectar_comodos(linhas):
        nome = comodo.nome
        for nome_salvo in desenho.nomes_comodos:
            if ponto_dentro(nome_salvo.posicao, comodo):
                nome = nome_salvo.nome
        extra = {}
        if desenho.tem_espessura:
            util = medidas_uteis(comodo, recuos, desenho.espessura_interna_m / 2.0)
            if util is None:
                extra = {"area_util_m2": 0.0, "perimetro_util_m": 0.0}
            else:
                extra = {
                    "area_util_m2": util[0],
                    "perimetro_util_m": util[1],
                    "poligono_util": util[2],
                }
        finais.append(replace(comodo, nome=nome, **extra))
    return ordenar_comodos(finais)


def espessura_da_parede(desenho: Desenho, parede: Camada) -> float:
    """Espessura que vale para a parede interna: a própria ou a geral."""
    return parede.espessura_m if parede.espessura_m is not None else desenho.espessura_interna_m


def recuos_das_paredes(desenho: Desenho) -> list[tuple[Ponto, Ponto, float]]:
    """Cada linha desenhada e quanto a parede dela avança para dentro do cômodo."""
    recuos = [
        (a, b, desenho.espessura_externa_m)
        for a, b in _segmentos(desenho.externa.pontos, desenho.externa.fechado)
    ]
    for parede in desenho.paredes:
        metade = espessura_da_parede(desenho, parede) / 2.0
        recuos += [(a, b, metade) for a, b in _segmentos(parede.pontos, parede.fechado)]
    return recuos


def volume_estrutura(
    desenho: Desenho, pavimentos: int, pe_direito: Decimal, platibanda: Decimal
) -> Volume:
    pavimentos = max(0, int(pavimentos or 0))
    pe = max(Decimal(0), para_decimal(pe_direito or 0))
    plat = max(Decimal(0), para_decimal(platibanda or 0))
    externa = desenho.externa
    contorno = externa.pontos if externa.fechado and len(externa.pontos) >= 3 else ()
    altura_laje = pe * pavimentos
    return Volume(
        contorno=tuple(contorno),
        pavimentos=pavimentos,
        pe_direito_m=pe,
        platibanda_m=plat,
        altura_laje_m=altura_laje,
        altura_total_m=altura_laje + plat,
        niveis_lajes_m=tuple(pe * n for n in range(1, pavimentos + 1)),
    )
