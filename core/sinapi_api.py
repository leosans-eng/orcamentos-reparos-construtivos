"""
Cliente do servidor da SINAPI (API AV SI): pesquisa, meses disponíveis,
histórico de preços de um item e itens de cada composição.

A pesquisa segue as mesmas regras da busca local (core/sinapi_busca.py):
o servidor devolve os itens que contêm cada palavra digitada (ou um
sinônimo dela), e a filtragem e a ordenação finais são feitas aqui.

Limitações atuais do servidor (pedidos anotados para a equipe da API):
- cada pesquisa devolve no máximo 500 itens por tipo;
- não há rota de histórico: o histórico é montado com uma consulta por mês;
- a busca por código é só exata (sem "começa com").
"""

from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter

from app_paths import app_dir, bundle_dir, env_paths, is_frozen
from core.sinapi_base import COLUNAS_BUSCA, SinapiBase
from core.sinapi_busca import (
    SINONIMOS,
    _consulta_parece_codigo,
    _radical,
    normalizar_texto,
    pesquisar_sinapi,
    tokenizar_consulta,
)

URL_PADRAO = "https://avsi.56-126-8-99.sslip.io"
NOME_ARQUIVO_CHAVE = "sinapi_api.dat"

REGIME_NAO_DESONERADO = "nao_desonerado"
REGIME_DESONERADO = "desonerado"
# Rótulo mostrado na tela -> valor que o servidor entende.
REGIMES = {
    "Não desonerado": REGIME_NAO_DESONERADO,
    "Desonerado": REGIME_DESONERADO,
}
REGIME_PADRAO_ROTULO = "Não desonerado"

LIMITE_POR_PEDIDO = 500
TEMPO_LIMITE_S = 15
CONSULTAS_EM_PARALELO = 8
VALIDADE_REFERENCIAS_S = 10 * 60

_ENDPOINT_POR_TIPO = {"C": "composicoes", "I": "insumos"}


class SinapiApiErro(Exception):
    """Falha ao falar com o servidor; a mensagem já é para o usuário."""


@dataclass
class ResultadoPesquisa:
    resultados: pd.DataFrame
    mensagem: str
    unidades: list[str]
    referencia: str  # "AAAA-MM"


@dataclass
class PontoHistorico:
    referencia: str  # "AAAA-MM"
    valor: float | None  # None = item sem preço naquele mês/estado


@dataclass
class ItemComposicao:
    tipo: str  # "I" (insumo) ou "C" (composição auxiliar)
    codigo: str
    descricao: str
    unidade: str
    coeficiente: float
    preco: float | None  # preço do insumo ou custo da composição auxiliar

    @property
    def total(self) -> float | None:
        return None if self.preco is None else self.coeficiente * self.preco


@dataclass
class Composicao:
    codigo: str
    descricao: str
    unidade: str
    custo: float | None
    referencia: str
    itens: list[ItemComposicao]


@dataclass
class VariacaoComposicao:
    """Quanto o custo mudou entre dois meses e quais itens mais pesaram nisso."""
    mes_anterior: str
    mes_atual: str
    custo_anterior: float
    custo_atual: float
    # (item, pontos percentuais do custo anterior), do maior impacto ao menor.
    contribuicoes: list[tuple[ItemComposicao, float]]

    @property
    def percentual(self) -> float:
        return (self.custo_atual / self.custo_anterior - 1) * 100


# Classificação dos insumos na SINAPI -> grupo mostrado no resumo do custo.
GRUPOS_CUSTO = ("Material", "Mão de obra", "Encargos complementares", "Equipamento", "Outros")


def grupo_da_classificacao(classificacao: str) -> str:
    texto = normalizar_texto(classificacao or "")
    if texto.startswith("material"):
        return "Material"
    if texto.startswith("mao de obra"):
        return "Mão de obra"
    if texto.startswith("encargos"):
        return "Encargos complementares"
    if texto.startswith("equipamento"):
        return "Equipamento"
    return "Outros"


# ---------------------------------------------------------------- chave


def _ler_env(caminho: Path) -> dict[str, str]:
    valores: dict[str, str] = {}
    try:
        linhas = caminho.read_text(encoding="utf-8").splitlines()
    except OSError:
        return valores
    for linha in linhas:
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            chave, valor = linha.split("=", 1)
            valores[chave.strip()] = valor.strip().strip('"').strip("'")
    return valores


def _chave_empacotada() -> str:
    from core.idebras_secrets import decifrar_texto

    for base in (bundle_dir(), app_dir()):
        caminho = base / "dados" / NOME_ARQUIVO_CHAVE
        if caminho.is_file():
            try:
                return decifrar_texto(caminho.read_bytes()).strip()
            except OSError:
                continue
    return ""


def carregar_chave_api() -> str:
    """
    No executável instalado, só a chave criptografada que vai junto com ele.
    Em desenvolvimento, `api_key_sinapi` do .env (ou variável de ambiente).
    """
    empacotada = _chave_empacotada()
    if is_frozen():
        return empacotada
    chave = os.environ.get("api_key_sinapi") or os.environ.get("API_KEY_SINAPI") or ""
    if not chave:
        for caminho in env_paths():
            if caminho.is_file():
                chave = _ler_env(caminho).get("api_key_sinapi", "")
                if chave:
                    break
    return chave.strip() or empacotada


# --------------------------------------------------------------- cliente


def _para_float(valor) -> float | None:
    if valor in (None, ""):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


class ClienteSinapiApi:
    def __init__(self, url: str | None = None, chave: str | None = None):
        self.url = (url or os.environ.get("ORC_SINAPI_API_URL") or URL_PADRAO).rstrip("/")
        self.chave = carregar_chave_api() if chave is None else chave
        self._sessao = requests.Session()
        self._sessao.headers["X-API-Key"] = self.chave
        adaptador = HTTPAdapter(pool_connections=4, pool_maxsize=CONSULTAS_EM_PARALELO * 2)
        self._sessao.mount("https://", adaptador)
        self._sessao.mount("http://", adaptador)
        self._referencias: list[str] = []
        self._referencias_em = 0.0
        self._trava = threading.Lock()
        # Um mês publicado não muda: composições e classificações podem ficar guardadas.
        self._composicoes: dict[tuple, Composicao | None] = {}
        self._classificacoes: dict[str, str] = {}

    @property
    def configurado(self) -> bool:
        return bool(self.chave)

    def _get(self, caminho: str, **params):
        if not self.chave:
            raise SinapiApiErro(
                "Este computador não tem a chave de acesso ao servidor da SINAPI."
            )
        params = {k: v for k, v in params.items() if v not in (None, "")}
        try:
            resposta = self._sessao.get(
                f"{self.url}{caminho}", params=params, timeout=TEMPO_LIMITE_S
            )
        except requests.Timeout as exc:
            raise SinapiApiErro("O servidor da SINAPI demorou demais para responder.") from exc
        except requests.RequestException as exc:
            raise SinapiApiErro(
                "Sem conexão com o servidor da SINAPI. Verifique a internet."
            ) from exc
        if resposta.status_code in (401, 403):
            raise SinapiApiErro("O servidor da SINAPI recusou a chave de acesso deste computador.")
        if resposta.status_code == 404:
            return None
        if resposta.status_code >= 400:
            raise SinapiApiErro(
                f"O servidor da SINAPI respondeu com erro (código {resposta.status_code})."
            )
        try:
            return resposta.json()
        except ValueError as exc:
            raise SinapiApiErro("O servidor da SINAPI enviou uma resposta inválida.") from exc

    # ------------------------------------------------------------ meses

    def referencias(self, *, forcar: bool = False) -> list[str]:
        """Meses carregados no servidor, do mais antigo ao mais recente ("AAAA-MM")."""
        with self._trava:
            recente = time.monotonic() - self._referencias_em < VALIDADE_REFERENCIAS_S
            if self._referencias and recente and not forcar:
                return list(self._referencias)
        dados = self._get("/api/sinapi/referencias") or []
        meses = sorted(
            str(item.get("ano_mes")) for item in dados if re.fullmatch(r"\d{4}-\d{2}", str(item.get("ano_mes", "")))
        )
        with self._trava:
            self._referencias = meses
            self._referencias_em = time.monotonic()
        return list(meses)

    # --------------------------------------------------------- pesquisa

    def pesquisar(
        self,
        consulta: str,
        uf: str,
        *,
        regime: str = REGIME_NAO_DESONERADO,
        unidade: str | None = None,
        tipo: str | None = None,
        limite: int = 250,
    ) -> ResultadoPesquisa:
        texto = (consulta or "").strip()
        vazio = pd.DataFrame(columns=list(COLUNAS_BUSCA))
        if not texto:
            return ResultadoPesquisa(
                vazio, "Digite palavras ou o código do insumo ou composição para pesquisar.", [], ""
            )
        endpoints = [_ENDPOINT_POR_TIPO[tipo]] if tipo in _ENDPOINT_POR_TIPO else list(_ENDPOINT_POR_TIPO.values())

        if _consulta_parece_codigo(texto):
            codigo = re.sub(r"[\s.]", "", texto)
            pedidos = [(ep, f"/api/sinapi/{ep}/{codigo}", {}) for ep in endpoints]
        else:
            tokens = tokenizar_consulta(texto)
            if not tokens:
                return ResultadoPesquisa(vazio, "Use ao menos uma palavra com 2 ou mais letras.", [], "")
            termos: list[str] = []
            for token in tokens:
                for termo in [_radical(token), *(normalizar_texto(s) for s in SINONIMOS.get(token, ()))]:
                    if termo not in termos:
                        termos.append(termo)
            pedidos = [
                (ep, f"/api/sinapi/{ep}", {"busca": termo, "limite": LIMITE_POR_PEDIDO})
                for ep in endpoints
                for termo in termos
            ]

        def executar(pedido):
            ep, caminho, extra = pedido
            return ep, self._get(caminho, uf=uf, regime=regime, **extra)

        with ThreadPoolExecutor(min(CONSULTAS_EM_PARALELO, len(pedidos))) as executor:
            respostas = list(executor.map(executar, pedidos))

        catalogo: dict[str, tuple[str, str, str]] = {}
        precos: dict[str, float] = {}
        referencia = ""
        cortada = False
        for ep, dados in respostas:
            if not dados:
                continue
            tipo_item = "C" if ep == "composicoes" else "I"
            itens = dados.get("itens") if "itens" in dados and "codigo" not in dados else [dados]
            referencia = referencia or str(dados.get("ref") or "")
            if "itens" in dados and len(itens) >= LIMITE_POR_PEDIDO:
                cortada = True
            for item in itens:
                codigo = str(item.get("codigo", "")).strip()
                if not codigo:
                    continue
                catalogo[codigo] = (str(item.get("descricao") or ""), str(item.get("unidade") or ""), tipo_item)
                valor = _para_float(item.get("custo") if tipo_item == "C" else item.get("preco"))
                if valor is not None:
                    precos[codigo] = valor

        base = SinapiBase(
            pd.DataFrame(
                [(c, d, u, t) for c, (d, u, t) in catalogo.items()],
                columns=["codigo", "descricao", "unidade", "tipo"],
            ),
            pd.DataFrame(
                [(c, uf, v) for c, v in precos.items()],
                columns=["codigo", "estado", "custo"],
            ),
        )
        if base.empty:
            mensagem = "Nenhum insumo ou composição encontrada. Tente sinônimos ou menos palavras."
            return ResultadoPesquisa(vazio, mensagem, [], referencia)

        resultados, mensagem, unidades = pesquisar_sinapi(
            base, uf, texto, unidade=unidade, tipo=tipo, limite=limite
        )
        if cortada:
            mensagem += " O servidor limita cada pesquisa a 500 itens: acrescente palavras para refinar."
        return ResultadoPesquisa(resultados, mensagem, unidades, referencia)

    # -------------------------------------------------------- histórico

    def historico(
        self, tipo: str, codigo: str, uf: str, *, regime: str = REGIME_NAO_DESONERADO
    ) -> list[PontoHistorico]:
        """Valor do item em cada mês disponível no servidor, do mais antigo ao mais recente."""
        endpoint = _ENDPOINT_POR_TIPO.get(str(tipo).upper()[:1])
        if endpoint is None:
            return []
        meses = self.referencias()
        campo = "custo" if endpoint == "composicoes" else "preco"

        def um_mes(mes: str) -> PontoHistorico:
            dados = self._get(f"/api/sinapi/{endpoint}/{codigo}", uf=uf, ref=mes, regime=regime)
            return PontoHistorico(mes, _para_float(dados.get(campo)) if dados else None)

        if not meses:
            return []
        with ThreadPoolExecutor(min(CONSULTAS_EM_PARALELO, len(meses))) as executor:
            return list(executor.map(um_mes, meses))

    # ----------------------------------------------------- composições

    def composicao(
        self, codigo: str, uf: str, *, regime: str = REGIME_NAO_DESONERADO, ref: str | None = None
    ) -> Composicao | None:
        """Composição com seus itens no estado, regime e mês pedidos (None se não existe)."""
        chave = (str(codigo), uf, regime, ref)
        with self._trava:
            if chave in self._composicoes:
                return self._composicoes[chave]
        dados = self._get(f"/api/sinapi/composicoes/{codigo}", uf=uf, regime=regime, ref=ref)
        resultado = None
        if dados:
            itens = [
                ItemComposicao(
                    tipo="C" if str(item.get("tipo", "")).upper().startswith("C") else "I",
                    codigo=str(item.get("codigo_item", "")),
                    descricao=str(item.get("descricao") or ""),
                    unidade=str(item.get("unidade") or ""),
                    coeficiente=_para_float(item.get("coeficiente")) or 0.0,
                    preco=_para_float(item.get("preco_ou_custo")),
                )
                for item in dados.get("itens") or []
            ]
            resultado = Composicao(
                codigo=str(dados.get("codigo", codigo)),
                descricao=str(dados.get("descricao") or ""),
                unidade=str(dados.get("unidade") or ""),
                custo=_para_float(dados.get("custo")),
                referencia=str(dados.get("ref") or ref or ""),
                itens=itens,
            )
        with self._trava:
            self._composicoes[chave] = resultado
        return resultado

    def _classificacao(self, codigo: str) -> str:
        with self._trava:
            if codigo in self._classificacoes:
                return self._classificacoes[codigo]
        dados = self._get(f"/api/sinapi/insumos/{codigo}") or {}
        classificacao = str(dados.get("classificacao") or "")
        with self._trava:
            self._classificacoes[codigo] = classificacao
        return classificacao

    def divisao_do_custo(
        self, codigo: str, uf: str, *, regime: str = REGIME_NAO_DESONERADO, ref: str | None = None
    ) -> dict[str, float]:
        """
        Abre a composição até os insumos finais e soma o custo por grupo
        (Material, Mão de obra...). Devolve {grupo: fração do total}.
        """
        folhas: dict[str, float] = {}
        nivel = [(str(codigo), 1.0, frozenset())]
        profundidade = 0
        with ThreadPoolExecutor(CONSULTAS_EM_PARALELO) as executor:
            while nivel and profundidade < 10:
                profundidade += 1
                detalhes = list(executor.map(
                    lambda n: self.composicao(n[0], uf, regime=regime, ref=ref), nivel
                ))
                proximo = []
                for (cod, quantidade, caminho), det in zip(nivel, detalhes):
                    if det is None:
                        continue
                    for item in det.itens:
                        qtd = quantidade * item.coeficiente
                        if item.tipo == "C":
                            if item.codigo not in caminho:  # nunca entrar em ciclo
                                proximo.append((item.codigo, qtd, caminho | {cod}))
                        elif item.preco is not None:
                            folhas[item.codigo] = folhas.get(item.codigo, 0.0) + qtd * item.preco
                nivel = proximo
            classificacoes = dict(zip(folhas, executor.map(self._classificacao, folhas)))
        total = sum(folhas.values())
        if total <= 0:
            return {}
        grupos: dict[str, float] = {}
        for cod, valor in folhas.items():
            grupo = grupo_da_classificacao(classificacoes.get(cod, ""))
            grupos[grupo] = grupos.get(grupo, 0.0) + valor / total
        return grupos

    def variacao_mes_anterior(
        self, codigo: str, uf: str, *, regime: str = REGIME_NAO_DESONERADO
    ) -> VariacaoComposicao | None:
        """Compara o mês mais recente com o anterior (None se o servidor tem só um mês)."""
        meses = self.referencias()
        if len(meses) < 2:
            return None
        anterior_mes, atual_mes = meses[-2], meses[-1]
        anterior = self.composicao(codigo, uf, regime=regime, ref=anterior_mes)
        atual = self.composicao(codigo, uf, regime=regime, ref=atual_mes)
        if not anterior or not atual or not anterior.custo or atual.custo is None:
            return None
        antes = {(i.tipo, i.codigo): i for i in anterior.itens}
        depois = {(i.tipo, i.codigo): i for i in atual.itens}
        contribuicoes = []
        for chave in antes.keys() | depois.keys():
            item = depois.get(chave) or antes[chave]
            diferenca = ((depois[chave].total or 0.0) if chave in depois else 0.0) - (
                (antes[chave].total or 0.0) if chave in antes else 0.0
            )
            contribuicoes.append((item, diferenca / anterior.custo * 100))
        contribuicoes.sort(key=lambda par: abs(par[1]), reverse=True)
        return VariacaoComposicao(anterior_mes, atual_mes, anterior.custo, atual.custo, contribuicoes)


_cliente: ClienteSinapiApi | None = None
_trava_cliente = threading.Lock()


def get_cliente_sinapi_api() -> ClienteSinapiApi:
    global _cliente
    with _trava_cliente:
        if _cliente is None:
            _cliente = ClienteSinapiApi()
        return _cliente


def rotulo_mes(referencia: str) -> str:
    """'2026-10' -> '10/2026'."""
    if re.fullmatch(r"\d{4}-\d{2}", referencia or ""):
        return f"{referencia[5:]}/{referencia[:4]}"
    return referencia or ""
