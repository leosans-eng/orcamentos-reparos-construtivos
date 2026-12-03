import re
import unicodedata
from typing import cast

import pandas as pd

from core.sinapi_base import COLUNAS_BUSCA, SinapiBase

# Sinônimos: palavra digitada -> termos que a SINAPI usa para a mesma coisa.
# Só entram termos equivalentes (não categorias), e vale só nessa direção:
# um sinônimo não puxa outro. Tudo sem acento e em minúsculas.
SINONIMOS = {
    "reboco": ["emboco", "massa unica"],
    "emboco": ["reboco", "massa unica"],
    "trinca": ["fissura"],
    "rachadura": ["fissura", "trinca"],
    "fissura": ["trinca"],
    "azulejo": ["revestimento ceramico"],
    "drywall": ["gesso acartonado"],
    "telhado": ["telhamento"],
    "pintar": ["pintura"],
    "demolir": ["demolicao"],
    "remover": ["remocao"],
    "limpar": ["limpeza"],
    "impermeabilizar": ["impermeabilizacao"],
}

# Pontuação de cada palavra encontrada (maior = aparece antes na lista).
PESO_DIGITADA = 10
PESO_SINONIMO = 6
# Bônus quando a palavra está no início da descrição, onde a SINAPI diz o
# que o item é ("EMBOÇO, EM ARGAMASSA..." vem antes de "...PARA EMBOÇO").
BONUS_INICIO = 8
TAMANHO_INICIO = 45

STOPWORDS = {
    "de", "da", "do", "das", "dos", "para", "com", "em", "a", "o", "e",
    "um", "uma", "ao", "na", "no", "nas", "nos", "por", "ate", "até",
}

TIPO_TODOS = "Todos"
TIPO_INSUMO = "Insumo"
TIPO_COMPOSICAO = "Composição"
VALORES_FILTRO_TIPO = (TIPO_TODOS, TIPO_INSUMO, TIPO_COMPOSICAO)


def nome_tipo_sinapi(valor) -> str:
    letra = str(valor or "").strip().upper()[:1]
    if letra == "I":
        return TIPO_INSUMO
    if letra == "C":
        return TIPO_COMPOSICAO
    if letra == "P":
        return "Composição própria"
    return ""


def tipo_sinapi_para_filtro(selecao) -> str | None:
    texto = str(selecao or "").strip()
    if texto == TIPO_INSUMO:
        return "I"
    if texto == TIPO_COMPOSICAO:
        return "C"
    return None


def normalizar_texto(texto):
    if texto is None:
        return ""
    texto = str(texto).strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto.lower()


def tokenizar_consulta(consulta):
    norm = normalizar_texto(consulta)
    tokens = re.findall(r"[a-z0-9]+", norm)
    return [t for t in tokens if len(t) >= 2 and t not in STOPWORDS]


def _radical(palavra: str) -> str:
    """
    Corta o final da palavra para aceitar variações:
    "ceramica" acha "cerâmico", "parede" acha "paredes" e
    "impermeabilizacao" acha "impermeabilizante".
    """
    for final in ("coes", "cao"):
        if len(palavra) > len(final) + 4 and palavra.endswith(final):
            return palavra[: -len(final)]
    if len(palavra) > 4 and palavra.endswith("s"):
        palavra = palavra[:-1]
    if len(palavra) >= 6 and palavra[-1] in "aoe":
        palavra = palavra[:-1]
    return palavra


def _padrao_termo(termo: str) -> str:
    """
    Regex em que cada palavra do termo começa uma palavra da descrição, em
    sequência. Assim "reparo" não acha "preparo" e "forma" não acha "plataforma".
    """
    partes = [re.escape(_radical(p)) + r"[a-z0-9]*" for p in termo.split()]
    return r"\b" + r"\W+".join(partes)


def termos_da_palavra(token: str) -> list[tuple[str, int]]:
    """Padrões que contam como acerto para uma palavra digitada, com o peso de cada um."""
    termos = [(_padrao_termo(token), PESO_DIGITADA)]
    for sinonimo in SINONIMOS.get(token, ()):
        termos.append((_padrao_termo(sinonimo), PESO_SINONIMO))
    return termos


def _consulta_parece_codigo(consulta):
    limpo = re.sub(r"[\s.]", "", consulta.strip())
    return bool(limpo) and limpo.isdigit()


def _normalizar_codigo(codigo) -> str:
    return normalizar_texto(codigo).replace(".", "")


def _pontuar_codigo(codigo, consulta_codigo: str) -> int:
    """
    Prioriza código exato, depois prefixo (142 → 1427), depois substring (103142).
    """
    codigo_norm = _normalizar_codigo(codigo)
    if not consulta_codigo or not codigo_norm:
        return 0
    if codigo_norm == consulta_codigo:
        return 100_000
    if codigo_norm.startswith(consulta_codigo):
        # Entre prefixos, códigos mais curtos (mais próximos do digitado) vêm antes.
        return 50_000 - (len(codigo_norm) - len(consulta_codigo))
    pos = codigo_norm.find(consulta_codigo)
    if pos >= 0:
        # Substring no meio/fim fica bem abaixo dos prefixos.
        return 10_000 - pos * 100 - (len(codigo_norm) - len(consulta_codigo)) * 10
    return 0


def _as_base(sinapi: SinapiBase) -> SinapiBase:
    return sinapi


def _filtrar_por_estado(sinapi, estado):
    base = _as_base(sinapi)
    return base.dataframe_estado(estado)


# Descrições já sem acento, por tabela. Tirar acentos de ~15 mil descrições
# leva ~0,2 s; como a tabela de cada estado não muda depois de carregada,
# isso é feito uma vez só, e não a cada letra digitada.
_LIMITE_CACHE_DESCRICOES = 6
_TAMANHO_MINIMO_CACHE = 2000
_cache_descricoes: dict[int, tuple[pd.DataFrame, pd.Series]] = {}


def _descricoes_normalizadas(df: pd.DataFrame) -> pd.Series:
    chave = id(df)
    guardado = _cache_descricoes.get(chave)
    # Guarda a própria tabela junto, para o id não ser reaproveitado por outra.
    if guardado is not None and guardado[0] is df:
        return guardado[1]
    descricoes = cast(pd.Series, df["descricao"].astype(str).map(normalizar_texto))
    # Tabelas pequenas (resultado de uma pesquisa no servidor) mudam a cada
    # busca e são rápidas de preparar: não ocupam o espaço da base grande.
    if len(df) < _TAMANHO_MINIMO_CACHE:
        return descricoes
    if len(_cache_descricoes) >= _LIMITE_CACHE_DESCRICOES:
        _cache_descricoes.pop(next(iter(_cache_descricoes)))
    _cache_descricoes[chave] = (df, descricoes)
    return descricoes


def _pontos_da_palavra(descricoes_norm: pd.Series, termos) -> pd.Series:
    """
    Pontos de cada descrição para UMA palavra digitada: o melhor entre a
    própria palavra e seus sinônimos. Zero = a palavra não aparece.
    """
    pontos = pd.Series(0, index=descricoes_norm.index)
    for padrao, peso in termos:
        acha = descricoes_norm.str.contains(padrao, regex=True, na=False)
        if not acha.any():
            continue
        achadas = cast(pd.Series, descricoes_norm[acha])
        no_inicio = achadas.str.contains(
            rf"^.{{0,{TAMANHO_INICIO - 1}}}?{padrao}", regex=True, na=False
        )
        pontos_termo = pd.Series(0, index=descricoes_norm.index)
        pontos_termo[acha] = peso + no_inicio.astype(int) * BONUS_INICIO
        pontos = pontos.clip(lower=pontos_termo)
    return pontos


def _ordenar_com_pontos(resultados, pontos):
    resultados = resultados.assign(_score=pontos)
    resultados = resultados.sort_values(by=["_score", "codigo"], ascending=[False, True])
    return resultados.drop(columns=["_score"])


def _ordenar_por_codigo(resultados, consulta_codigo: str):
    """Código exato primeiro, depois prefixo, depois o número no meio."""
    if resultados.empty:
        return resultados
    pontos = resultados["codigo"].map(lambda c: _pontuar_codigo(c, consulta_codigo))
    return _ordenar_com_pontos(resultados, pontos)


def _unidades_do_dataframe(df):
    if df.empty or "unidade" not in df.columns:
        return []
    unidades = df["unidade"].dropna().astype(str).str.strip().unique()
    return sorted(u for u in unidades if u)


def _filtrar_por_consulta(df, consulta, permitir_parcial=True):
    """
    Filtra um DataFrame já restrito ao estado e devolve os resultados já
    ordenados do mais para o menos relevante.
    Retorna (resultados, busca_parcial).

    Todas as palavras digitadas (ou um sinônimo de cada) precisam aparecer.
    Se nenhum item tiver todas, e `permitir_parcial` for verdadeiro, mostra
    os que têm o maior número delas, marcados como busca parcial.
    """
    texto = consulta.strip()
    if not texto:
        return df.iloc[0:0].copy(), False

    if _consulta_parece_codigo(texto):
        codigo_busca = re.sub(r"[\s.]", "", texto)
        mask = df["codigo"].astype(str).str.replace(".", "", regex=False).str.contains(
            codigo_busca, regex=False, na=False
        )
        return _ordenar_por_codigo(df[mask].copy(), codigo_busca), False

    tokens = tokenizar_consulta(texto)
    if not tokens:
        return df.iloc[0:0].copy(), False

    descricoes_norm = _descricoes_normalizadas(df)
    acertos = pd.Series(0, index=df.index)
    pontos = pd.Series(0, index=df.index)
    for token in tokens:
        pontos_palavra = _pontos_da_palavra(descricoes_norm, termos_da_palavra(token))
        acertos += (pontos_palavra > 0).astype(int)
        pontos += pontos_palavra

    mascara = acertos == len(tokens)
    parcial = False
    if not mascara.any():
        maior = int(acertos.max()) if len(acertos) else 0
        if not permitir_parcial or maior == 0:
            return df.iloc[0:0].copy(), False
        mascara = acertos == maior
        parcial = True

    return _ordenar_com_pontos(df[mascara].copy(), pontos[mascara]), parcial


def obter_unidades_sinapi(sinapi, estado=None, consulta=None):
    """Unidades distintas na base, opcionalmente restritas ao estado e à consulta."""
    base = _as_base(sinapi)
    if base.empty:
        return []
    df = base.dataframe_estado(estado) if estado else base.catalogo
    if df.empty:
        return []
    if consulta and consulta.strip():
        df, _ = _filtrar_por_consulta(df, consulta)
    return _unidades_do_dataframe(df)


def _filtrar_por_unidade(df, unidade):
    if df.empty or not unidade or unidade == "Todas":
        return df
    if "unidade" not in df.columns:
        return df
    alvo = str(unidade).strip().upper()
    return df[df["unidade"].astype(str).str.strip().str.upper() == alvo].copy()


def _filtrar_por_tipo(df, tipo):
    if df.empty or not tipo or "tipo" not in df.columns:
        return df
    alvo = str(tipo).strip().upper()[:1]
    return df[df["tipo"].astype(str).str.strip().str.upper().str[:1] == alvo].copy()


def pesquisar_sinapi(sinapi, estado, consulta, unidade=None, tipo=None, limite=250):
    """
    Busca insumos/composições em uma única passagem de filtro.
    Retorna (resultados, mensagem, unidades_disponiveis).
    """
    no_servidor = getattr(sinapi, "pesquisar_no_servidor", None)
    if no_servidor is not None:
        # SINAPI vinda da API: a pesquisa é feita lá (ver core/sinapi_remota.py).
        return no_servidor(estado, consulta, unidade=unidade, tipo=tipo, limite=limite)

    colunas = list(COLUNAS_BUSCA)
    vazio = pd.DataFrame(columns=colunas)

    df = _filtrar_por_estado(sinapi, estado)
    if df.empty:
        return vazio, "Nenhum item para o estado selecionado.", []

    texto = consulta.strip()
    if not texto:
        return vazio, "Digite palavras ou o código do insumo ou composição para pesquisar.", _unidades_do_dataframe(df)

    tokens = tokenizar_consulta(texto)
    if not _consulta_parece_codigo(texto) and not tokens:
        return vazio, "Use ao menos uma palavra com 2 ou mais letras.", _unidades_do_dataframe(df)

    resultados, parcial = _filtrar_por_consulta(df, texto)
    unidades = _unidades_do_dataframe(resultados)

    if resultados.empty:
        return vazio, "Nenhum insumo ou composição encontrada. Tente sinônimos ou menos palavras.", unidades

    resultados = _filtrar_por_tipo(resultados, tipo)
    if not isinstance(resultados, pd.DataFrame) or resultados.empty:
        sufixo_tipo = ""
        if tipo == "I":
            sufixo_tipo = " do tipo Insumo"
        elif tipo == "C":
            sufixo_tipo = " do tipo Composição"
        return (
            vazio,
            f"Nenhum insumo ou composição encontrada{sufixo_tipo}. "
            "Tente sinônimos ou menos palavras.",
            unidades,
        )

    resultados = _filtrar_por_unidade(resultados, unidade)
    if not isinstance(resultados, pd.DataFrame) or resultados.empty:
        sufixo_un = f" na unidade {unidade}" if unidade and unidade != "Todas" else ""
        return vazio, f"Nenhum insumo ou composição encontrada{sufixo_un}. Tente sinônimos ou menos palavras.", unidades

    total = len(resultados)
    exibidos = resultados.head(limite)
    sufixo_parcial = " (correspondência parcial — nem todas as palavras)" if parcial else ""
    msg = f"{len(exibidos)} de {total} insumo(s) ou composição(ões) encontrada(s){sufixo_parcial}."
    if total > limite:
        msg += f" Exibindo as {limite} mais relevantes."

    return exibidos, msg, unidades


def buscar_sinapi(sinapi, estado, consulta, limite=250, modo_parcial=False, unidade=None, tipo=None):
    """
    Busca insumos ou composições SINAPI no DataFrame carregado.

    Retorna (DataFrame resultados, mensagem_status).
    Pensado para reutilização futura em módulo de composições próprias.
    """
    resultados, mensagem, _unidades = pesquisar_sinapi(
        sinapi,
        estado,
        consulta,
        unidade=unidade,
        tipo=tipo,
        limite=limite,
    )
    return resultados, mensagem


def obter_item_sinapi(sinapi, codigo, estado):
    """Retorna uma linha da base ou None."""
    base = _as_base(sinapi)
    if base.empty:
        return None
    return base.obter_linha(codigo, estado)


def estados_com_codigo(sinapi, codigo) -> list[str]:
    """UFs em que o código SINAPI possui preço na base carregada."""
    base = _as_base(sinapi)
    codigo = str(codigo or "").strip()
    if base.empty or not codigo:
        return []
    return base.estados_do_codigo(codigo)


def escolher_estado_fallback_sinapi(sinapi, codigo) -> str:
    """UF alternativa quando o código não existe no estado de referência (SP preferido)."""
    estados_alt = estados_com_codigo(sinapi, codigo)
    if "SP" in estados_alt:
        return "SP"
    if estados_alt:
        return estados_alt[0]
    return ""


def codigo_disponivel_no_estado(sinapi, codigo, estado) -> bool:
    """True quando o código SINAPI existe na base para o estado informado."""
    estado = str(estado or "").strip()
    if not estado:
        return False
    return obter_item_sinapi(sinapi, codigo, estado) is not None


def deve_fixar_estado_sinapi(sinapi, codigo, estado_escolhido, estado_referencia) -> bool:
    """Fixação de UF só é necessária quando o código não existe no estado de referência."""
    estado_escolhido = str(estado_escolhido or "").strip()
    estado_referencia = str(estado_referencia or "").strip()
    if not estado_escolhido:
        return False
    if not estado_referencia or estado_escolhido == estado_referencia:
        return False
    return not codigo_disponivel_no_estado(sinapi, codigo, estado_referencia)


def item_sinapi_ausente(sinapi, codigo, estado) -> bool:
    """True quando o código não existe na base SINAPI para o estado selecionado."""
    if not str(estado or "").strip():
        return False
    return obter_item_sinapi(sinapi, codigo, estado) is None
