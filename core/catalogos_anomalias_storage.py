"""Catálogos de anomalias (Área Privativa e Área Comum) guardados no servidor.

Leitura:
  1. Pergunta ao servidor só a versão do catálogo (resposta pequena).
  2. Se a cópia deste computador (cache) for da mesma versão, usa a cópia.
  3. Senão, baixa o catálogo inteiro e atualiza a cópia.
  Se o servidor não responder, usa a cópia; sem cópia, usa o JSON que vem
  com o programa. Assim o ORC continua abrindo mesmo com a rede fora.

Gravação (só admin): sempre no servidor, informando a versão que foi
aberta. Se outro admin salvou antes, o servidor recusa (conflito) em vez
de apagar o trabalho dele.

No modo offline (app_offline.py) tudo continua nos arquivos locais.
"""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from app_paths import cache_servidor_dir
from core.api_exceptions import ApiError

AREA_PRIVATIVA = "area-privativa"
AREA_COMUM = "area-comum"

_modo_local = False
# Versão do servidor que cada catálogo tinha na última leitura feita aqui.
_versoes: dict[str, int | None] = {AREA_PRIVATIVA: None, AREA_COMUM: None}


class CatalogoAnomaliasError(Exception):
    """Falha ao salvar o catálogo no servidor; a mensagem é para o usuário."""


def ativar_modo_local() -> None:
    """Modo offline: lê e grava só os arquivos JSON deste computador."""
    global _modo_local
    _modo_local = True


def modo_local() -> bool:
    return _modo_local


def caminho_cache(area: str) -> Path:
    return cache_servidor_dir() / f"anomalias_{area.replace('-', '_')}.json"


def arquivos_cache() -> list[Path]:
    return [caminho_cache(area) for area in (AREA_PRIVATIVA, AREA_COMUM)]


def versao_carregada(area: str) -> int | None:
    """Versão do servidor que este computador leu por último (None = desconhecida)."""
    return _versoes.get(area)


def _ler_cache(area: str) -> dict[str, Any] | None:
    try:
        bruto = json.loads(caminho_cache(area).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(bruto, dict) or not isinstance(bruto.get("dados"), dict):
        return None
    try:
        bruto["versao"] = int(bruto.get("versao"))
    except (TypeError, ValueError):
        return None
    return bruto


def _gravar_cache(area: str, versao: int, dados: dict) -> None:
    destino = caminho_cache(area)
    temporario = destino.with_name(destino.name + ".tmp")
    try:
        temporario.write_text(
            json.dumps({"versao": versao, "dados": dados}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporario, destino)
    except OSError:
        pass  # Sem cache o ORC só baixa de novo da próxima vez.


def carregar(area: str, ler_local: Callable[[], dict]) -> dict[str, Any]:
    """Devolve o catálogo da área. `ler_local` lê o JSON que vem com o programa."""
    if _modo_local:
        return ler_local()

    from core.api_client import get_client

    cache = _ler_cache(area)
    try:
        cliente = get_client()
        if cache is not None:
            versao = cliente.obter_versao_catalogo_anomalias(area)
            if versao == cache["versao"]:
                _versoes[area] = versao
                return deepcopy(cache["dados"])
        resposta = cliente.obter_catalogo_anomalias(area)
    except ApiError:
        if cache is not None:
            _versoes[area] = cache["versao"]
            return deepcopy(cache["dados"])
        _versoes[area] = None
        return ler_local()

    versao = int(resposta["versao"])
    dados = resposta.get("dados") or {}
    _gravar_cache(area, versao, dados)
    _versoes[area] = versao
    return deepcopy(dados)


def mudou_no_servidor(area: str) -> bool:
    """True se o servidor tem uma versão diferente da que este computador leu.

    Consulta só a versão (resposta pequena). Sem rede ou no modo offline: False.
    """
    if _modo_local:
        return False
    from core.api_client import get_client

    try:
        versao = get_client().obter_versao_catalogo_anomalias(area)
    except ApiError:
        return False
    return versao != _versoes.get(area)


def salvar(
    area: str,
    dados: dict[str, Any],
    gravar_local: Callable[[dict], Path],
    *,
    versao: int | None = None,
) -> Path | None:
    """Grava o catálogo. Devolve o arquivo no modo offline, ou None (servidor).

    `versao` é a versão que estava valendo quando a tela de edição abriu;
    se omitida, usa a última lida por este computador.
    """
    if _modo_local:
        return gravar_local(dados)

    from core.api_client import get_client
    from core.api_exceptions import ConflitoVersaoError

    versao_base = versao if versao is not None else _versoes.get(area)
    if versao_base is None:
        # Leu o JSON do programa porque o servidor estava fora: salvar agora
        # poderia sobrescrever o catálogo do servidor com uma versão antiga.
        raise CatalogoAnomaliasError(
            "Não foi possível confirmar a versão do catálogo no servidor.\n"
            "Verifique a conexão, feche esta janela e abra de novo antes de salvar."
        )
    try:
        resposta = get_client().salvar_catalogo_anomalias(area, dados, versao_base)
    except ConflitoVersaoError as exc:
        raise CatalogoAnomaliasError(exc.mensagem) from exc
    except ApiError as exc:
        raise CatalogoAnomaliasError(
            f"Não foi possível salvar no servidor.\n{exc.mensagem}"
        ) from exc

    nova_versao = int(resposta["versao"])
    _gravar_cache(area, nova_versao, resposta.get("dados") or dados)
    _versoes[area] = nova_versao
    return None
