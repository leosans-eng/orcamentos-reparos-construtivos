"""Arquivos de desenho do ORCCAD avulso (aberto pelo Hub).

O formato do .orccad (e a checagem da versão) fica em orc_motor.desenho.arquivo;
aqui só a parte de disco: pasta padrão, leitura e gravação segura.
"""

from __future__ import annotations

import os
from pathlib import Path

from app_paths import orccad_desenhos_dir
from orc_motor.desenho.arquivo import (
    EXTENSAO,
    ErroOrccad,
    gravar_orccad,
    ler_orccad_dados,
)

# Nome antigo do erro, usado pelas telas.
DesenhoORCCADError = ErroOrccad

__all__ = [
    "EXTENSAO",
    "DesenhoORCCADError",
    "carregar_desenho",
    "pasta_desenhos",
    "salvar_desenho",
]


def pasta_desenhos() -> Path:
    return orccad_desenhos_dir()


def salvar_desenho(desenho: dict, caminho) -> None:
    """Grava o desenho sem risco de deixar um arquivo pela metade.

    Escreve primeiro num arquivo temporário e só depois troca pelo definitivo.
    """
    caminho = Path(caminho)
    temporario = caminho.with_name(caminho.name + ".tmp")
    with open(temporario, "w", encoding="utf-8") as arquivo:
        arquivo.write(gravar_orccad(desenho))
    os.replace(temporario, caminho)


def carregar_desenho(caminho) -> dict:
    """Lê um arquivo .orccad e devolve o desenho ({externa, hall, ...})."""
    try:
        conteudo = Path(caminho).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ErroOrccad("O arquivo não foi encontrado.") from None
    except UnicodeDecodeError:
        raise ErroOrccad("O arquivo está danificado ou não é um desenho do ORCCAD.") from None
    except OSError as exc:
        raise ErroOrccad(f"Não foi possível ler o arquivo:\n{exc}") from None
    return ler_orccad_dados(conteudo)
