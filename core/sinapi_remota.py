"""SINAPI lida do servidor (API AV SI), com a mesma cara da SinapiBase local.

Os módulos do ORC consultam a SINAPI por poucos métodos (obter_linha,
estados_do_codigo, obter_tipo, estados, empty...). Esta classe responde a
esses mesmos métodos, mas com dados do servidor, então nenhum módulo precisa
saber de onde o preço veio.

Para a interface não esperar a internet a cada linha:

- na abertura do ORC, os códigos usados nos dados salvos (orçamentos,
  composições próprias, etapas, anomalias) vêm num pedido só (rota de lote);
- cada código vem com o preço nos 27 estados de uma vez;
- o que já veio fica guardado em memória (um mês publicado não muda).

Se o servidor ou a internet cair no meio do uso, a base deste computador
(`reserva`) assume e o rodapé avisa.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from core.sinapi_api import (
    REGIME_NAO_DESONERADO,
    ClienteSinapiApi,
    SinapiApiErro,
    _para_float,
)
from core.sinapi_base import COLUNAS_BUSCA, SinapiBase

UFS = (
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
)

_LISTAS_DO_LOTE = (("composicoes", "C"), ("insumos", "I"))
# Códigos SINAPI nunca começam com zero ("0033" é código de composição própria;
# o servidor o leria como 33, que é outro item).
_RE_CODIGO = re.compile(r"[1-9]\d{0,5}")


@dataclass
class _Item:
    """Um código SINAPI como o servidor devolveu (preço por estado)."""

    codigo: str
    tipo: str
    descricao: str
    unidade: str
    precos: dict[str, float]


@dataclass
class Estatisticas:
    """Desempenho do servidor nesta sessão, mostrado nas Configurações."""

    pedidos: int = 0
    segundos: float = 0.0
    nao_encontrados: int = 0
    pedidos_na_hora: int = 0  # códigos que não estavam guardados e fizeram a tela esperar
    pesquisas: int = 0
    segundos_pesquisas: float = 0.0
    carga_codigos: int = 0
    carga_segundos: float = 0.0
    quedas: int = 0
    reconexoes: int = 0
    falha: str = ""  # motivo da última queda
    _trava: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def somar_pedido(self, segundos: float) -> None:
        with self._trava:
            self.pedidos += 1
            self.segundos += segundos

    def linhas(self) -> list[tuple[str, str]]:
        """(rótulo, valor) para exibir em tabela."""
        media_pedido = f"{self.segundos / self.pedidos * 1000:.0f} ms" if self.pedidos else "—"
        media_pesquisa = (
            f"{self.segundos_pesquisas / self.pesquisas:.1f} s".replace(".", ",")
            if self.pesquisas
            else "—"
        )
        carga = f"{self.carga_codigos} códigos em {self.carga_segundos:.1f} s".replace(".", ",")
        return [
            ("Carga inicial", carga),
            ("Pedidos de preço", f"{self.pedidos} (média {media_pedido})"),
            ("Esperas na tela", str(self.pedidos_na_hora)),
            ("Pesquisas", f"{self.pesquisas} (média {media_pesquisa})"),
            ("Quedas do servidor", self._texto_quedas()),
        ]

    def _texto_quedas(self) -> str:
        if not self.quedas:
            return "0"
        situacao = "o servidor voltou" if self.reconexoes >= self.quedas else "ainda fora"
        return f"{self.quedas} ({situacao})"

    def resumo(self) -> str:
        return " · ".join(f"{rotulo}: {valor}" for rotulo, valor in self.linhas())


class SinapiDaApi:
    """Base SINAPI servida pela API, com a base local como reserva."""

    remota = True

    def __init__(
        self,
        cliente: ClienteSinapiApi,
        reserva: SinapiBase,
        referencia: str,
        *,
        regime: str = REGIME_NAO_DESONERADO,
    ):
        self.cliente = cliente
        self.reserva = reserva
        self.referencia = referencia
        self.regime = regime
        self.em_reserva = False
        self.ao_cair: Callable[[str], None] | None = None
        self.estatisticas = Estatisticas()
        self._itens: dict[str, _Item | None] = {}
        # Preço de um estado vindo de uma pesquisa (antes de pedir o código inteiro).
        self._parciais: dict[tuple[str, str], tuple[str, str, str, float]] = {}
        self._tipo_pesquisado: dict[str, str] = {}
        self._linhas: dict[tuple[str, str], pd.Series] = {}
        self._trava = threading.Lock()

    # ---------------------------------------------------------- servidor

    def _pedir(self, codigos: list[str], tipo_provavel: str = "") -> dict[str, _Item | None]:
        """Busca vários códigos num pedido só (composições e insumos juntos).

        Códigos que o servidor não tem voltam como None. Se um número existir
        como composição e como insumo, fica a composição, a não ser que a
        pesquisa tenha indicado insumo (`tipo_provavel`).
        """
        inicio = time.monotonic()
        dados = self.cliente.lote(
            [int(c) for c in codigos], ref=self.referencia, regime=self.regime
        )
        self.estatisticas.somar_pedido(time.monotonic() - inicio)
        achados: dict[str, _Item] = {}
        for lista, tipo in _LISTAS_DO_LOTE:
            for dados_item in dados[lista]:
                codigo = str(dados_item.get("codigo", "")).strip()
                if codigo in achados and tipo_provavel != tipo:
                    continue
                precos = {}
                for uf, valor in (dados_item.get("por_uf") or {}).items():
                    numero = _para_float(valor)
                    if numero is not None:
                        precos[str(uf)] = numero
                achados[codigo] = _Item(
                    codigo,
                    tipo,
                    str(dados_item.get("descricao") or ""),
                    str(dados_item.get("unidade") or ""),
                    precos,
                )
        resultado = {codigo: achados.get(codigo) for codigo in codigos}
        self.estatisticas.nao_encontrados += sum(item is None for item in resultado.values())
        return resultado

    def _cair(self, erro: Exception) -> None:
        if self.em_reserva:
            return
        self.em_reserva = True
        self.estatisticas.quedas += 1
        self.estatisticas.falha = str(erro)
        print("SINAPI: servidor indisponível, usando a base deste computador:", erro)
        if self.ao_cair is not None:
            self.ao_cair(str(erro))

    def reconectar(self) -> bool:
        """Testa o servidor de novo. Se respondeu, volta a usá-lo (o que já veio continua guardado)."""
        if not self.em_reserva:
            return True
        try:
            self.cliente.referencias(forcar=True)
        except SinapiApiErro:
            return False
        self.em_reserva = False
        self.estatisticas.reconexoes += 1
        print("SINAPI: servidor de volta.")
        return True

    def pre_carregar(self, codigos: Iterable[str]) -> int:
        """Busca de uma vez os códigos que ainda não estão guardados.

        Levanta SinapiApiErro se o servidor falhar (quem chama decide usar a
        base local). Devolve quantos códigos foram pedidos.
        """
        faltam = sorted({str(c).strip() for c in codigos} - set(self._itens))
        faltam = [c for c in faltam if _RE_CODIGO.fullmatch(c)]
        if not faltam:
            return 0
        itens = self._pedir(faltam)
        with self._trava:
            self._itens.update(itens)
        return len(faltam)

    def _item(self, codigo: str) -> _Item | None:
        codigo = str(codigo or "").strip()
        if not codigo:
            return None
        if codigo in self._itens:
            return self._itens[codigo]
        if not _RE_CODIGO.fullmatch(codigo):
            return None
        self.estatisticas.pedidos_na_hora += 1
        item = self._pedir([codigo], self._tipo_pesquisado.get(codigo, ""))[codigo]
        with self._trava:
            self._itens[codigo] = item
        return item

    # ------------------------------------------- mesma interface da base

    @property
    def empty(self) -> bool:
        return self.reserva.empty if self.em_reserva else False

    def estados(self) -> list[str]:
        return self.reserva.estados() if self.em_reserva else list(UFS)

    def estados_do_codigo(self, codigo: str) -> list[str]:
        if self.em_reserva:
            return self.reserva.estados_do_codigo(codigo)
        try:
            item = self._item(codigo)
        except SinapiApiErro as erro:
            self._cair(erro)
            return self.reserva.estados_do_codigo(codigo)
        return sorted(item.precos) if item else []

    def obter_tipo(self, codigo: str) -> str:
        if self.em_reserva:
            return self.reserva.obter_tipo(codigo)
        codigo = str(codigo or "").strip()
        item = self._itens.get(codigo)
        if item:
            return item.tipo
        if codigo in self._tipo_pesquisado:
            return self._tipo_pesquisado[codigo]
        try:
            item = self._item(codigo)
        except SinapiApiErro as erro:
            self._cair(erro)
            return self.reserva.obter_tipo(codigo)
        return item.tipo if item else ""

    def obter_linha(self, codigo: str, estado: str):
        if self.em_reserva:
            return self.reserva.obter_linha(codigo, estado)
        codigo = str(codigo or "").strip()
        estado = str(estado or "").strip()
        if not codigo or not estado:
            return None
        chave = (codigo, estado)
        linha = self._linhas.get(chave)
        if linha is not None:
            return linha
        if codigo not in self._itens and chave in self._parciais:
            tipo, descricao, unidade, custo = self._parciais[chave]
            return self._guardar_linha(chave, tipo, descricao, unidade, custo)
        try:
            item = self._item(codigo)
        except SinapiApiErro as erro:
            self._cair(erro)
            return self.reserva.obter_linha(codigo, estado)
        if item is None or estado not in item.precos:
            return None
        return self._guardar_linha(
            chave, item.tipo, item.descricao, item.unidade, item.precos[estado]
        )

    def _guardar_linha(self, chave, tipo, descricao, unidade, custo) -> pd.Series:
        codigo, estado = chave
        linha = pd.Series(
            {
                "codigo": codigo,
                "descricao": descricao,
                "unidade": unidade,
                "tipo": tipo,
                "estado": estado,
                "custo": custo,
            }
        )
        self._linhas[chave] = linha
        return linha

    def dataframe_estado(self, estado: str) -> pd.DataFrame:
        """Itens já trazidos do servidor para o estado (usado na lista de unidades)."""
        if self.em_reserva:
            return self.reserva.dataframe_estado(estado)
        estado = str(estado or "").strip()
        linhas = {
            item.codigo: (item.codigo, item.descricao, item.unidade, item.tipo, estado, item.precos[estado])
            for item in list(self._itens.values())
            if item and estado in item.precos
        }
        for (codigo, uf), (tipo, descricao, unidade, custo) in list(self._parciais.items()):
            if uf == estado and codigo not in linhas:
                linhas[codigo] = (codigo, descricao, unidade, tipo, estado, custo)
        return pd.DataFrame(list(linhas.values()), columns=list(COLUNAS_BUSCA))

    @property
    def catalogo(self) -> pd.DataFrame:
        if self.em_reserva:
            return self.reserva.catalogo
        linhas = [
            (i.codigo, i.descricao, i.unidade, i.tipo) for i in list(self._itens.values()) if i
        ]
        return pd.DataFrame(linhas, columns=["codigo", "descricao", "unidade", "tipo"])

    # --------------------------------------------------------- pesquisa

    def pesquisar_no_servidor(self, estado, consulta, unidade=None, tipo=None, limite=250):
        """Mesmo retorno de pesquisar_sinapi: (resultados, mensagem, unidades)."""
        from core.sinapi_busca import pesquisar_sinapi

        if self.em_reserva:
            return pesquisar_sinapi(self.reserva, estado, consulta, unidade=unidade, tipo=tipo, limite=limite)
        inicio = time.monotonic()
        try:
            resultado = self.cliente.pesquisar(
                consulta, estado, regime=self.regime, unidade=unidade, tipo=tipo, limite=limite
            )
        except SinapiApiErro as erro:
            self._cair(erro)
            return pesquisar_sinapi(self.reserva, estado, consulta, unidade=unidade, tipo=tipo, limite=limite)
        self.estatisticas.pesquisas += 1
        self.estatisticas.segundos_pesquisas += time.monotonic() - inicio
        df = resultado.resultados
        if not df.empty:
            with self._trava:
                for cod, tp, desc, un, custo in zip(
                    df["codigo"].astype(str), df["tipo"], df["descricao"], df["unidade"], df["custo"]
                ):
                    valor = _para_float(custo)
                    if valor is not None:
                        self._parciais[(cod, estado)] = (str(tp)[:1], str(desc), str(un), valor)
                        self._tipo_pesquisado[cod] = str(tp)[:1]
        return resultado.resultados, resultado.mensagem, resultado.unidades


# ------------------------------------------------------------ códigos usados

_CHAVES_CODIGO = ("codigo", "codigo_sinapi")


def _codigos_no_json(obj, acumulado: set[str]) -> None:
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            if chave in _CHAVES_CODIGO and isinstance(valor, (str, int)):
                texto = str(valor).strip()
                if _RE_CODIGO.fullmatch(texto):
                    acumulado.add(texto)
            else:
                _codigos_no_json(valor, acumulado)
    elif isinstance(obj, list):
        for valor in obj:
            _codigos_no_json(valor, acumulado)


def codigos_usados_no_orc() -> set[str]:
    """Códigos SINAPI citados nos dados salvos deste computador."""
    import app_paths

    arquivos: list[Path] = [
        app_paths.orcamentos_customizados_path(),
        app_paths.composicoes_proprias_path(),
        app_paths.etapas_predefinidas_path(),
        app_paths.anomalias_area_privativa_path(),
        app_paths.anomalias_area_comum_path(),
    ]
    arquivos += sorted(app_paths.area_comum_rascunhos_dir().glob("*.json"))
    arquivos += sorted(app_paths.cache_servidor_dir().glob("*.json"))
    codigos: set[str] = set()
    for arquivo in arquivos:
        try:
            _codigos_no_json(json.loads(arquivo.read_text(encoding="utf-8")), codigos)
        except (OSError, ValueError):
            continue
    return codigos
