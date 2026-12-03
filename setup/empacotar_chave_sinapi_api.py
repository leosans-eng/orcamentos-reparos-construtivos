"""Gera dados/sinapi_api.dat (chave do servidor da SINAPI, criptografada) a partir do .env."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.idebras_secrets import cifrar_texto  # noqa: E402
from core.sinapi_api import NOME_ARQUIVO_CHAVE, _ler_env  # noqa: E402


def main() -> int:
    origem = ROOT / ".env"
    chave = _ler_env(origem).get("api_key_sinapi", "").strip() if origem.is_file() else ""
    if not chave:
        print("ERRO: api_key_sinapi ausente no .env da raiz do projeto.")
        print("Sem ela, a Consulta SINAPI do executavel nao acessa o servidor.")
        return 1

    destino = ROOT / "dados" / NOME_ARQUIVO_CHAVE
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(cifrar_texto(chave))
    print(f"Chave do servidor da SINAPI criptografada: {destino.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
