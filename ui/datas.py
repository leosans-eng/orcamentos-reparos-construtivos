"""Datas vindas do servidor, escritas do jeito que uma pessoa leria."""

from __future__ import annotations

from datetime import datetime, timedelta


def ler_data_servidor(valor) -> datetime | None:
    """Converte a data ISO da API (UTC) para o horário deste computador."""
    if not valor:
        return None
    try:
        data = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return None
    if data.tzinfo is None:
        return data
    return data.astimezone().replace(tzinfo=None)


def rotulo_data_servidor(valor, *, vazio: str = "—", agora: datetime | None = None) -> str:
    """"Agora há pouco", "Hoje, 14:32", "Ontem, 09:10" ou "05/12/2026 14:32"."""
    data = ler_data_servidor(valor)
    if data is None:
        return vazio
    agora = agora or datetime.now()
    # O último acesso só é gravado de 5 em 5 minutos; abaixo disso, "agora há pouco".
    if agora - data < timedelta(minutes=10):
        return "Agora há pouco"
    hora = data.strftime("%H:%M")
    if data.date() == agora.date():
        return f"Hoje, {hora}"
    if data.date() == (agora - timedelta(days=1)).date():
        return f"Ontem, {hora}"
    return data.strftime("%d/%m/%Y %H:%M")
