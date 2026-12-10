"""Persistência dos rascunhos de Área Comum.

Os rascunhos ficam no servidor (compartilhados pela equipe). Arquivos JSON
locais continuam existindo para: o autosave (proteção contra travamento,
só deste computador), importar rascunhos antigos e o modo offline.

A "origem" de um rascunho aberto é um texto: o caminho do arquivo ou
"servidor:<id>". O nome e a versão do rascunho do servidor ficam guardados
aqui, para o salvar conferir se ninguém alterou o rascunho nesse meio-tempo.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from app_paths import area_comum_autosave_path, area_comum_rascunhos_dir
from orc_motor.comum.condominio import (
    VERSAO_RASCUNHO,
    normalizar_rascunho,
    rascunho_para_salvar,
)
from core.api_exceptions import ApiError, ConflitoVersaoError


class RascunhoAreaComumError(ValueError):
    """Arquivo de rascunho inválido ou incompatível."""


class RascunhoConflitoError(RascunhoAreaComumError):
    """Outra pessoa salvou o rascunho do servidor depois que ele foi aberto aqui."""


class RascunhoNaoEncontradoError(RascunhoAreaComumError):
    """O rascunho do servidor foi excluído."""


PREFIXO_SERVIDOR = "servidor:"
CHAVE_META_SERVIDOR = "rascunho_servidor"

_modo_local = False
# id -> {"id", "nome", "versao"} dos rascunhos do servidor abertos/salvos aqui.
_metas: dict[str, dict] = {}


def ativar_modo_local() -> None:
    """Modo offline: rascunhos só em arquivos JSON deste computador."""
    global _modo_local
    _modo_local = True


def modo_local() -> bool:
    return _modo_local


def origem_servidor(rascunho_id: str) -> str:
    return f"{PREFIXO_SERVIDOR}{rascunho_id}"


def id_da_origem(origem) -> str | None:
    texto = str(origem or "")
    if texto.startswith(PREFIXO_SERVIDOR):
        return texto[len(PREFIXO_SERVIDOR):] or None
    return None


def meta_servidor(origem) -> dict | None:
    rascunho_id = id_da_origem(origem)
    if rascunho_id is None:
        return None
    meta = _metas.get(rascunho_id)
    return dict(meta) if meta else None


def nome_da_origem(origem) -> str:
    """Texto curto para a barra da tela: nome do rascunho ou do arquivo."""
    meta = meta_servidor(origem)
    if meta is not None:
        return meta.get("nome") or "Rascunho do servidor"
    if id_da_origem(origem) is not None:
        return "Rascunho do servidor"
    return Path(str(origem)).name


def _guardar_meta(resposta: dict) -> str:
    rascunho_id = str(resposta["id"])
    _metas[rascunho_id] = {
        "id": rascunho_id,
        "nome": str(resposta.get("nome") or ""),
        "versao": int(resposta.get("versao") or 1),
    }
    return origem_servidor(rascunho_id)


def pasta_rascunhos() -> Path:
    return area_comum_rascunhos_dir()


def caminho_autosave() -> Path:
    return area_comum_autosave_path()


# Campo extra só do autosave: de qual arquivo .json o trabalho veio.
CHAVE_ORIGEM_AUTOSAVE = "arquivo_origem"


def _ler_json(caminho: Path) -> dict:
    return normalizar_rascunho(_ler_json_bruto(caminho))


def _ler_json_bruto(caminho: Path) -> dict:
    """Lê e valida o arquivo, sem normalizar (preserva campos extras)."""
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RascunhoAreaComumError(f"Não foi possível ler o arquivo:\n{caminho}") from exc
    except json.JSONDecodeError as exc:
        raise RascunhoAreaComumError("O arquivo JSON está corrompido ou incompleto.") from exc
    return _validar_bruto(bruto)


def _validar_bruto(bruto) -> dict:
    if not isinstance(bruto, dict):
        raise RascunhoAreaComumError("O arquivo não contém um rascunho de Área Comum.")
    versao = bruto.get("versao", 0)
    try:
        versao_int = int(versao)
    except (TypeError, ValueError):
        versao_int = 0
    if versao_int > VERSAO_RASCUNHO:
        raise RascunhoAreaComumError(
            "Este rascunho foi salvo em uma versão mais nova do ORC."
        )
    return bruto


def carregar_rascunho(caminho) -> dict:
    return _ler_json(Path(caminho))


def _gravar_json(destino: Path, payload: dict) -> None:
    """Grava num arquivo temporário e só depois substitui o destino.

    Se o programa fechar no meio da gravação, o arquivo anterior continua
    inteiro (em vez de ficar um JSON pela metade).
    """
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporario, destino)


def salvar_rascunho(dados: dict, caminho) -> Path:
    destino = Path(caminho)
    _gravar_json(destino, rascunho_para_salvar(dados))
    return destino


def carregar_autosave() -> tuple[dict, str | None] | None:
    """Devolve (rascunho normalizado, caminho do arquivo de origem ou None)."""
    caminho = caminho_autosave()
    if not caminho.is_file():
        return None
    try:
        bruto = _ler_json_bruto(caminho)
    except RascunhoAreaComumError:
        return None
    origem = str(bruto.get(CHAVE_ORIGEM_AUTOSAVE) or "").strip() or None
    meta = bruto.get(CHAVE_META_SERVIDOR)
    if id_da_origem(origem) and isinstance(meta, dict) and meta.get("id"):
        # Volta a lembrar a versão do servidor em que o trabalho se baseava.
        _guardar_meta(meta)
    return normalizar_rascunho(bruto), origem


def salvar_autosave(dados: dict, caminho_origem=None) -> Path:
    destino = caminho_autosave()
    payload = rascunho_para_salvar(dados)
    payload[CHAVE_ORIGEM_AUTOSAVE] = str(caminho_origem) if caminho_origem else ""
    meta = meta_servidor(caminho_origem)
    if meta is not None:
        payload[CHAVE_META_SERVIDOR] = meta
    _gravar_json(destino, payload)
    return destino


def limpar_autosave() -> None:
    caminho = caminho_autosave()
    try:
        if caminho.is_file():
            caminho.unlink()
    except OSError:
        pass


# --- Rascunhos no servidor -------------------------------------------------


def _erro_api(exc: ApiError, acao: str) -> RascunhoAreaComumError:
    if isinstance(exc, ConflitoVersaoError):
        return RascunhoConflitoError(exc.mensagem)
    if exc.status_code == 404:
        return RascunhoNaoEncontradoError(
            "Este rascunho não existe mais no servidor."
        )
    return RascunhoAreaComumError(f"Não foi possível {acao}.\n{exc.mensagem}")


def listar_servidor(q: str | None = None) -> list[dict]:
    from core.api_client import get_client

    try:
        return get_client().listar_rascunhos_area_comum(q)
    except ApiError as exc:
        raise _erro_api(exc, "carregar a lista de rascunhos") from exc


def abrir_servidor(rascunho_id: str) -> tuple[dict, str]:
    """Baixa o rascunho. Devolve (rascunho normalizado, origem)."""
    from core.api_client import get_client

    try:
        resposta = get_client().obter_rascunho_area_comum(str(rascunho_id))
    except ApiError as exc:
        raise _erro_api(exc, "abrir o rascunho") from exc
    dados = normalizar_rascunho(_validar_bruto(resposta.get("dados")))
    return dados, _guardar_meta(resposta)


def salvar_servidor(dados: dict, *, nome: str, origem=None) -> str:
    """Cria (sem origem do servidor) ou atualiza o rascunho. Devolve a origem."""
    from core.api_client import get_client

    payload = rascunho_para_salvar(dados)
    cliente = get_client()
    meta = meta_servidor(origem)
    try:
        if meta is None:
            resposta = cliente.criar_rascunho_area_comum(nome, payload)
        else:
            resposta = cliente.atualizar_rascunho_area_comum(
                meta["id"], nome, payload, int(meta["versao"])
            )
    except ApiError as exc:
        raise _erro_api(exc, "salvar o rascunho no servidor") from exc
    return _guardar_meta(resposta)


def excluir_servidor(rascunho_id: str) -> None:
    from core.api_client import get_client

    try:
        get_client().excluir_rascunho_area_comum(str(rascunho_id))
    except ApiError as exc:
        if exc.status_code == 404:
            return  # já não existia: o objetivo foi atingido
        raise _erro_api(exc, "excluir o rascunho") from exc
    _metas.pop(str(rascunho_id), None)
