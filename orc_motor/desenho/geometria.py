"""Geometria e snap estilo CAD para o desenho de metragens.

Unidades internas: metros. A conversão para pixels fica na camada de interface.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, hypot, radians, sin
from typing import Sequence

EPSILON = 1e-9

# Prioridade no estilo AutoCAD: extremidade vence meio, que vence perpendicular, etc.
_PRIORIDADE = {
    "primeiro": 0,
    "fim": 1,
    "int": 2,
    "meio": 3,
    "perp": 4,
    "perto": 5,
    "igual": 6,
    "guia": 7,
    "orto": 8,
    "polar": 9,
    "grade": 10,
    "livre": 11,
}

ROTULO_SNAP = {
    "primeiro": "Completar",
    "fim": "Fim",
    "int": "Int",
    "meio": "Meio",
    "perp": "Perp",
    "perto": "Na linha",
    "igual": "Igual",
    "guia": "Guia",
    "orto": "Orto",
    "polar": "Polar",
    "grade": "Grade",
    "livre": "",
}

ANGULOS_ORTO = (0.0, 90.0, 180.0, 270.0)
ANGULOS_POLAR = (0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0)


@dataclass(frozen=True)
class Ponto:
    x: float
    y: float


@dataclass(frozen=True)
class ConfigSnap:
    ortho: bool = False
    polar: bool = True
    trava_orto: bool = False
    osnap: bool = True
    grade: bool = True
    passo_grade: float = 0.1
    guias: bool = True
    # "Na linha": gruda em qualquer ponto de uma linha (usado nas paredes,
    # para a ponta encostar exatamente na parede vizinha).
    perto: bool = False


@dataclass(frozen=True)
class ResultadoSnap:
    ponto: Ponto
    tipo: str
    ancoras_guia: tuple[Ponto, ...] = ()

    @property
    def rotulo(self) -> str:
        return ROTULO_SNAP.get(self.tipo, "")


@dataclass(frozen=True)
class ResultadoDesenho:
    pontos_m: tuple[Ponto, ...]
    area_m2: float
    perimetro_m: float
    comprimento_m: float
    fechado: bool

    def valor_para(self, tipo_campo: str) -> float:
        """tipo_campo: 'area' ou 'perimetro'."""
        if tipo_campo == "area":
            return self.area_m2
        return self.perimetro_m


def distancia(a: Ponto, b: Ponto) -> float:
    return hypot(a.x - b.x, a.y - b.y)


def quase_iguais(a: Ponto, b: Ponto, eps: float = 1e-7) -> bool:
    return distancia(a, b) <= eps


def angulo_graus(origem: Ponto, destino: Ponto) -> float:
    """Ângulo em graus, 0° = leste, sentido anti-horário (Y para cima)."""
    return (degrees(atan2(destino.y - origem.y, destino.x - origem.x)) + 360.0) % 360.0


def ponto_na_direcao(origem: Ponto, destino: Ponto, comprimento: float) -> Ponto:
    dx = destino.x - origem.x
    dy = destino.y - origem.y
    d = hypot(dx, dy)
    if d < EPSILON:
        return origem
    f = comprimento / d
    return Ponto(origem.x + dx * f, origem.y + dy * f)


def projetar_orto(origem: Ponto, cursor: Ponto) -> Ponto:
    if abs(cursor.x - origem.x) >= abs(cursor.y - origem.y):
        return Ponto(cursor.x, origem.y)
    return Ponto(origem.x, cursor.y)


def projetar_polar(origem: Ponto, cursor: Ponto, passo_graus: float = 45.0) -> Ponto:
    dx = cursor.x - origem.x
    dy = cursor.y - origem.y
    if hypot(dx, dy) < EPSILON or passo_graus <= 0:
        return Ponto(origem.x, origem.y)
    passo = radians(passo_graus)
    angulo = round(atan2(dy, dx) / passo) * passo
    ux, uy = cos(angulo), sin(angulo)
    proj = dx * ux + dy * uy
    return Ponto(origem.x + proj * ux, origem.y + proj * uy)


def _direcao_exata(graus: float) -> tuple[float, float]:
    """Vetor unitário do ângulo; 0°/90°/180°/270° sem resíduo de arredondamento."""
    if graus % 90 == 0:
        return {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}[
            int(graus) % 360
        ]
    rad = radians(graus)
    return cos(rad), sin(rad)


def assistir_angulo(
    origem: Ponto,
    cursor: Ponto,
    angulos: Sequence[float],
    abertura_m: float,
    *,
    dist_min: float = 0.2,
) -> Ponto | None:
    """Se o cursor estiver perto de um ângulo típico, projeta nele; senão None (livre)."""
    dx = cursor.x - origem.x
    dy = cursor.y - origem.y
    dist = hypot(dx, dy)
    if dist < dist_min or abertura_m <= 0:
        return None
    melhor: tuple[float, Ponto] | None = None
    for graus in angulos:
        ux, uy = _direcao_exata(graus)
        proj = dx * ux + dy * uy
        if proj < 0:
            continue
        alvo = Ponto(origem.x + proj * ux, origem.y + proj * uy)
        perp = hypot(cursor.x - alvo.x, cursor.y - alvo.y)
        if perp <= abertura_m and (melhor is None or perp < melhor[0]):
            melhor = (perp, alvo)
    return None if melhor is None else melhor[1]


def snap_grade(ponto: Ponto, passo: float) -> Ponto:
    if passo <= 0:
        return ponto
    return Ponto(round(ponto.x / passo) * passo, round(ponto.y / passo) * passo)


def passo_grade_visivel(px_por_metro: float, alvo_px: float = 32.0) -> float:
    if px_por_metro <= 0:
        return 1.0
    for passo in (0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0):
        if passo * px_por_metro >= alvo_px:
            return passo
    return 50.0


def ponto_no_segmento(p: Ponto, a: Ponto, b: Ponto) -> Ponto:
    dx, dy = b.x - a.x, b.y - a.y
    compr2 = dx * dx + dy * dy
    if compr2 < EPSILON:
        return a
    t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / compr2
    t = max(0.0, min(1.0, t))
    return Ponto(a.x + t * dx, a.y + t * dy)


def pe_perpendicular(p: Ponto, a: Ponto, b: Ponto) -> Ponto | None:
    dx, dy = b.x - a.x, b.y - a.y
    compr2 = dx * dx + dy * dy
    if compr2 < EPSILON:
        return None
    t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / compr2
    if t < 0.0 or t > 1.0:
        return None
    pe = Ponto(a.x + t * dx, a.y + t * dy)
    if quase_iguais(pe, a) or quase_iguais(pe, b) or quase_iguais(pe, p):
        return None
    return pe


def ponto_na_reta_com_x(origem: Ponto, alvo: Ponto, x: float) -> Ponto | None:
    """Ponto da semirreta origem→alvo que tem a coordenada X dada."""
    dx = alvo.x - origem.x
    if abs(dx) < EPSILON:
        return None
    t = (x - origem.x) / dx
    if t <= EPSILON:
        return None
    return Ponto(x, origem.y + t * (alvo.y - origem.y))


def ponto_na_reta_com_y(origem: Ponto, alvo: Ponto, y: float) -> Ponto | None:
    """Ponto da semirreta origem→alvo que tem a coordenada Y dada."""
    dy = alvo.y - origem.y
    if abs(dy) < EPSILON:
        return None
    t = (y - origem.y) / dy
    if t <= EPSILON:
        return None
    return Ponto(origem.x + t * (alvo.x - origem.x), y)


def intersecao_semirreta_segmento(
    origem: Ponto, alvo: Ponto, a: Ponto, b: Ponto
) -> Ponto | None:
    """Onde a semirreta origem→alvo encontra o segmento a–b (ou None)."""
    rx, ry = alvo.x - origem.x, alvo.y - origem.y
    sx, sy = b.x - a.x, b.y - a.y
    den = rx * sy - ry * sx
    if abs(den) < EPSILON:
        return None
    qx, qy = a.x - origem.x, a.y - origem.y
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    if t <= EPSILON or u < -1e-9 or u > 1.0 + 1e-9:
        return None
    return Ponto(origem.x + t * rx, origem.y + t * ry)


def estender_ate_linhas(
    a: Ponto, b: Ponto, segmentos: Sequence[tuple[Ponto, Ponto]]
) -> tuple[Ponto, Ponto]:
    """Estica (ou encurta) a–b até as linhas mais próximas de cada lado.

    Usado no Offset de paredes: a parede nova vai de uma parede à outra.
    Se não houver linha de um lado, aquela ponta fica onde está.
    """
    meio = Ponto((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)
    u = unidade_direcao(a, b)
    atras, frente = None, None
    for c, d in segmentos:
        sx, sy = d.x - c.x, d.y - c.y
        den = u.x * sy - u.y * sx
        if abs(den) < EPSILON:
            continue
        qx, qy = c.x - meio.x, c.y - meio.y
        t = (qx * sy - qy * sx) / den
        w = (qx * u.y - qy * u.x) / den
        if w < -1e-9 or w > 1 + 1e-9:
            continue
        if t > 1e-6 and (frente is None or t < frente):
            frente = t
        elif t < -1e-6 and (atras is None or t > atras):
            atras = t
    novo_a = a if atras is None else Ponto(meio.x + u.x * atras, meio.y + u.y * atras)
    novo_b = b if frente is None else Ponto(meio.x + u.x * frente, meio.y + u.y * frente)
    return novo_a, novo_b


def intersecao_segmentos(a1: Ponto, a2: Ponto, b1: Ponto, b2: Ponto) -> Ponto | None:
    den = (a1.x - a2.x) * (b1.y - b2.y) - (a1.y - a2.y) * (b1.x - b2.x)
    if abs(den) < EPSILON:
        return None
    t = ((a1.x - b1.x) * (b1.y - b2.y) - (a1.y - b1.y) * (b1.x - b2.x)) / den
    u = -((a1.x - a2.x) * (a1.y - b1.y) - (a1.y - a2.y) * (a1.x - b1.x)) / den
    if t < 0.0 or t > 1.0 or u < 0.0 or u > 1.0:
        return None
    ponto = Ponto(a1.x + t * (a2.x - a1.x), a1.y + t * (a2.y - a1.y))
    for extremo in (a1, a2, b1, b2):
        if quase_iguais(ponto, extremo):
            return None
    return ponto


def perimetro(pontos: Sequence[Ponto], *, fechado: bool) -> float:
    n = len(pontos)
    if n < 2:
        return 0.0
    total = 0.0
    trechos = n if fechado else n - 1
    for i in range(trechos):
        total += distancia(pontos[i], pontos[(i + 1) % n])
    return total


def area_poligono(pontos: Sequence[Ponto]) -> float:
    n = len(pontos)
    if n < 3:
        return 0.0
    soma = 0.0
    for i in range(n):
        x1, y1 = pontos[i].x, pontos[i].y
        x2, y2 = pontos[(i + 1) % n].x, pontos[(i + 1) % n].y
        soma += x1 * y2 - x2 * y1
    return abs(soma) / 2.0


def resultado_desenho(pontos: Sequence[Ponto], *, fechado: bool) -> ResultadoDesenho:
    pts = tuple(pontos)
    fechado_ok = bool(fechado and len(pts) >= 3)
    peri = perimetro(pts, fechado=fechado_ok)
    area = area_poligono(pts) if fechado_ok else 0.0
    return ResultadoDesenho(
        pontos_m=pts,
        area_m2=area,
        perimetro_m=peri,
        comprimento_m=peri,
        fechado=fechado_ok,
    )


def retangulo_eixos(a: Ponto, b: Ponto) -> tuple[Ponto, ...]:
    return (
        Ponto(a.x, a.y),
        Ponto(b.x, a.y),
        Ponto(b.x, b.y),
        Ponto(a.x, b.y),
    )


def normal_esquerda(a: Ponto, b: Ponto) -> Ponto:
    """Normal unitária à esquerda de a→b (Y para cima)."""
    dx, dy = b.x - a.x, b.y - a.y
    d = hypot(dx, dy)
    if d < EPSILON:
        return Ponto(0.0, 0.0)
    return Ponto(-dy / d, dx / d)


def lado_do_ponto(cursor: Ponto, a: Ponto, b: Ponto) -> float:
    """Sinal do lado de a→b onde está o cursor (+1 esquerda, -1 direita)."""
    cruz = (b.x - a.x) * (cursor.y - a.y) - (b.y - a.y) * (cursor.x - a.x)
    if abs(cruz) < EPSILON:
        return 1.0
    return 1.0 if cruz > 0 else -1.0


def unidade_direcao(a: Ponto, b: Ponto) -> Ponto:
    """Vetor unitário de a→b; se coincidentes, eixo X."""
    dx, dy = b.x - a.x, b.y - a.y
    d = hypot(dx, dy)
    if d < EPSILON:
        return Ponto(1.0, 0.0)
    return Ponto(dx / d, dy / d)


def ponto_deslocado(origem: Ponto, direcao: Ponto, metros: float) -> Ponto:
    return Ponto(origem.x + direcao.x * metros, origem.y + direcao.y * metros)


def segmento_com_comprimento(
    a: Ponto, b: Ponto, comprimento: float
) -> tuple[Ponto, Ponto]:
    """Novo segmento a partir de `a` na direção a→b, com o comprimento dado."""
    if comprimento < 0:
        comprimento = abs(comprimento)
    u = unidade_direcao(a, b)
    return a, ponto_deslocado(a, u, max(comprimento, EPSILON * 10))


def comprimento_ao_longo(a: Ponto, b: Ponto, cursor: Ponto) -> float:
    """Projeção do cursor na direção a→b (mínimo ~0,1 m), a partir de a."""
    u = unidade_direcao(a, b)
    proj = (cursor.x - a.x) * u.x + (cursor.y - a.y) * u.y
    return max(0.1, abs(proj))


def offset_segmento(
    a: Ponto, b: Ponto, distancia: float, lado: float
) -> tuple[Ponto, Ponto]:
    """Segmento paralelo a a→b, deslocado `distancia` no sentido de `lado` (+1/-1)."""
    if distancia < 0:
        distancia = abs(distancia)
        lado = -lado
    n = normal_esquerda(a, b)
    sx, sy = n.x * distancia * lado, n.y * distancia * lado
    return Ponto(a.x + sx, a.y + sy), Ponto(b.x + sx, b.y + sy)


def offset_segmento_comprimento(
    a: Ponto, b: Ponto, distancia: float, lado: float, comprimento: float
) -> tuple[Ponto, Ponto]:
    """Parede paralela com comprimento editável (ancorado em a)."""
    base_a, base_b = segmento_com_comprimento(a, b, comprimento)
    return offset_segmento(base_a, base_b, distancia, lado)


def offset_retangulo(
    a: Ponto, b: Ponto, profundidade: float, lado: float
) -> tuple[Ponto, ...]:
    """Retângulo: lado a–b da externa + profundidade para o lado indicado."""
    a2, b2 = offset_segmento(a, b, profundidade, lado)
    return (a, b, b2, a2)


def offset_retangulo_comprimento(
    a: Ponto, b: Ponto, profundidade: float, lado: float, comprimento: float
) -> tuple[Ponto, ...]:
    """Retângulo de profundidade fixa e comprimento editável ao longo da parede."""
    base_a, base_b = segmento_com_comprimento(a, b, comprimento)
    return offset_retangulo(base_a, base_b, profundidade, lado)


def segmento_mais_proximo(
    cursor: Ponto,
    segmentos: Sequence[tuple[Ponto, Ponto]],
    *,
    max_dist: float | None = None,
) -> tuple[int, Ponto, Ponto, float] | None:
    melhor: tuple[int, Ponto, Ponto, float] | None = None
    for i, (a, b) in enumerate(segmentos):
        pe = ponto_no_segmento(cursor, a, b)
        d = distancia(cursor, pe)
        if max_dist is not None and d > max_dist:
            continue
        if melhor is None or d < melhor[3]:
            melhor = (i, a, b, d)
    return melhor


def _considerar(
    candidatos: list,
    ponto: Ponto,
    tipo: str,
    cursor: Ponto,
    constrained: Ponto,
    abertura: float,
    ancoras: tuple[Ponto, ...] = (),
) -> None:
    d = min(distancia(ponto, cursor), distancia(ponto, constrained))
    if d <= abertura:
        candidatos.append((_PRIORIDADE[tipo], d, ResultadoSnap(ponto, tipo, ancoras)))


def _angulos_assistencia(config: ConfigSnap) -> tuple[float, ...]:
    if config.polar:
        return ANGULOS_POLAR
    if config.ortho:
        return ANGULOS_ORTO
    return ()


def resolver_snap(
    cursor: Ponto,
    *,
    origem: Ponto | None,
    vertices: Sequence[Ponto],
    segmentos: Sequence[tuple[Ponto, Ponto]],
    config: ConfigSnap,
    abertura: float,
    abertura_guia: float | None = None,
    pode_fechar: bool = False,
    ponto_fechamento: Ponto | None = None,
) -> ResultadoSnap:
    """Resolve assistência de ângulo, osnap, guias e grade.

    Orto/Polar puxam o cursor para 90°/45° só quando ele já está perto desses
    eixos; caso contrário o traço permanece livre.
    """
    abertura = max(abertura, EPSILON)
    ab_guia = max(
        abertura_guia if abertura_guia is not None else abertura * 2.4,
        abertura,
    )
    constrained = cursor
    tipo_base = "livre"
    if origem is not None:
        if config.trava_orto:
            constrained = projetar_orto(origem, cursor)
            tipo_base = "orto"
        else:
            angulos = _angulos_assistencia(config)
            if angulos:
                assistido = assistir_angulo(origem, cursor, angulos, abertura)
                if assistido is not None:
                    constrained = assistido
                    tipo_base = "polar" if config.polar else "orto"

    # Com Orto/Polar valendo, o ponto final precisa ficar na direção travada.
    travado = origem is not None and tipo_base in ("orto", "polar")

    candidatos: list[tuple[int, float, ResultadoSnap]] = []

    if config.osnap:
        for v in vertices:
            if origem is not None and quase_iguais(v, origem):
                continue
            if (
                pode_fechar
                and ponto_fechamento is not None
                and quase_iguais(v, ponto_fechamento)
            ):
                _considerar(
                    candidatos, v, "primeiro", cursor, constrained, abertura * 1.4
                )
            else:
                _considerar(candidatos, v, "fim", cursor, constrained, abertura)

        for a, b in segmentos:
            meio = Ponto((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)
            _considerar(candidatos, meio, "meio", cursor, constrained, abertura * 0.9)
            if origem is not None:
                pe = pe_perpendicular(origem, a, b)
                if pe is not None:
                    _considerar(
                        candidatos, pe, "perp", cursor, constrained, abertura * 0.9
                    )

        if travado:
            # Onde a direção travada (Orto/Polar) encontra uma linha.
            for a, b in segmentos:
                inter = intersecao_semirreta_segmento(origem, constrained, a, b)
                if inter is not None and not quase_iguais(inter, origem):
                    _considerar(
                        candidatos, inter, "int", cursor, constrained, abertura
                    )
        elif config.perto:
            for a, b in segmentos:
                _considerar(
                    candidatos,
                    ponto_no_segmento(cursor, a, b),
                    "perto",
                    cursor,
                    constrained,
                    abertura * 0.75,
                    (a, b),
                )

        segs = list(segmentos)
        for i, (a1, a2) in enumerate(segs):
            for b1, b2 in segs[i + 1 :]:
                inter = intersecao_segmentos(a1, a2, b1, b2)
                if inter is not None:
                    _considerar(
                        candidatos, inter, "int", cursor, constrained, abertura * 0.9
                    )

    if config.guias:
        verts = [
            v
            for v in vertices
            if origem is None or not quase_iguais(v, origem)
        ]
        if travado:
            # A guia marca o ponto SOBRE a direção travada: assim a linha
            # continua 100% reta e ainda alinha com o outro vértice.
            for v in verts:
                for alvo in (
                    ponto_na_reta_com_y(origem, constrained, v.y),
                    ponto_na_reta_com_x(origem, constrained, v.x),
                ):
                    if alvo is not None:
                        _considerar(
                            candidatos, alvo, "guia", cursor, constrained, ab_guia, (v,)
                        )
            verts = []  # as guias livres abaixo entortariam a linha
        for v in verts:
            if abs(cursor.y - v.y) <= ab_guia or abs(constrained.y - v.y) <= ab_guia:
                _considerar(
                    candidatos,
                    Ponto(cursor.x, v.y),
                    "guia",
                    cursor,
                    constrained,
                    ab_guia,
                    (v,),
                )
                _considerar(
                    candidatos,
                    Ponto(constrained.x, v.y),
                    "guia",
                    cursor,
                    constrained,
                    ab_guia,
                    (v,),
                )
            if abs(cursor.x - v.x) <= ab_guia or abs(constrained.x - v.x) <= ab_guia:
                _considerar(
                    candidatos,
                    Ponto(v.x, cursor.y),
                    "guia",
                    cursor,
                    constrained,
                    ab_guia,
                    (v,),
                )
                _considerar(
                    candidatos,
                    Ponto(v.x, constrained.y),
                    "guia",
                    cursor,
                    constrained,
                    ab_guia,
                    (v,),
                )
        for vx in verts:
            for vy in verts:
                _considerar(
                    candidatos,
                    Ponto(vx.x, vy.y),
                    "guia",
                    cursor,
                    constrained,
                    ab_guia,
                    (vx, vy),
                )

        if origem is not None:
            direcao = constrained
            compr_atual = distancia(origem, direcao)
            if compr_atual > EPSILON:
                for a, b in segmentos:
                    comprimento = distancia(a, b)
                    if comprimento < EPSILON:
                        continue
                    if abs(compr_atual - comprimento) <= ab_guia:
                        alvo = ponto_na_direcao(origem, direcao, comprimento)
                        _considerar(
                            candidatos,
                            alvo,
                            "igual",
                            cursor,
                            constrained,
                            ab_guia,
                            (a, b),
                        )

    if candidatos:
        candidatos.sort(key=lambda item: (item[0], item[1]))
        return candidatos[0][2]

    ponto = constrained
    tipo = tipo_base
    if config.grade and config.passo_grade > 0 and travado:
        # Arredonda o COMPRIMENTO, não as coordenadas: a direção não muda.
        compr = distancia(origem, ponto)
        arred = round(compr / config.passo_grade) * config.passo_grade
        if arred > EPSILON:
            return ResultadoSnap(ponto_na_direcao(origem, ponto, arred), tipo)
        return ResultadoSnap(ponto, tipo)
    if config.grade and config.passo_grade > 0:
        grade = snap_grade(ponto, config.passo_grade)
        if not quase_iguais(grade, ponto):
            return ResultadoSnap(grade, "grade")
        ponto = grade
    return ResultadoSnap(ponto, tipo)


def camada_para_dict(pontos: Sequence[Ponto], *, fechado: bool) -> dict:
    pts = list(pontos or [])
    return {
        "pontos": [{"x": float(p.x), "y": float(p.y)} for p in pts],
        "fechado": bool(fechado) and len(pts) >= 3,
    }


def desenho_para_dict(pontos: Sequence[Ponto], *, fechado: bool) -> dict:
    """Compatível: um polígono vira a camada externa."""
    return {
        "externa": camada_para_dict(pontos, fechado=fechado),
        "hall": camada_para_dict([], fechado=False),
    }


def desenho_camadas_para_dict(
    *,
    externa_pontos: Sequence[Ponto],
    externa_fechado: bool,
    hall_pontos: Sequence[Ponto],
    hall_fechado: bool,
    paredes: Sequence[tuple] = (),
) -> dict:
    """Cada parede: (pontos, fechado) ou (pontos, fechado, espessura_m ou None)."""
    dados = {
        "externa": camada_para_dict(externa_pontos, fechado=externa_fechado),
        "hall": camada_para_dict(hall_pontos, fechado=hall_fechado),
    }
    saida = []
    for parede in paredes:
        pts, fechado = parede[0], parede[1]
        if len(pts) < 2:
            continue
        item = camada_para_dict(pts, fechado=fechado)
        espessura = parede[2] if len(parede) > 2 else None
        if espessura is not None:
            item["espessura_m"] = float(espessura)
        saida.append(item)
    if saida:
        dados["paredes"] = saida
    return dados


def dict_para_pontos(dados) -> tuple[list[Ponto], bool]:
    """Lê uma camada; se vier o formato antigo, usa a raiz."""
    if not isinstance(dados, dict):
        return [], False
    if "pontos" not in dados and isinstance(dados.get("externa"), dict):
        dados = dados["externa"]
    pontos: list[Ponto] = []
    for item in dados.get("pontos") or []:
        if not isinstance(item, dict):
            continue
        try:
            pontos.append(Ponto(float(item["x"]), float(item["y"])))
        except (KeyError, TypeError, ValueError):
            continue
    fechado = bool(dados.get("fechado")) and len(pontos) >= 3
    return pontos, fechado


def dict_para_camadas(dados) -> dict[str, tuple[list[Ponto], bool]]:
    """Normaliza formato antigo e novo para {externa, hall}."""
    if not isinstance(dados, dict):
        return {
            "externa": ([], False),
            "hall": ([], False),
        }
    if isinstance(dados.get("externa"), dict) or isinstance(dados.get("hall"), dict):
        camadas = {
            "externa": dict_para_pontos(dados.get("externa") or {}),
            "hall": dict_para_pontos(dados.get("hall") or {}),
        }
        # Paredes internas (ORCCAD avulso): cada uma vira "parede_1", "parede_2"…
        paredes = dados.get("paredes")
        if isinstance(paredes, list):
            n = 0
            for item in paredes:
                pts, fechado = dict_para_pontos(item if isinstance(item, dict) else {})
                if len(pts) >= 2:
                    n += 1
                    camadas[f"parede_{n}"] = (pts, fechado)
        return camadas
    # Formato legado: um único polígono = externa.
    return {
        "externa": dict_para_pontos(dados),
        "hall": ([], False),
    }
