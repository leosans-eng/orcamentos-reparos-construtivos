"""Seções do orçamento da Área Comum: quais serviços entram e em que quantidade.

Aqui ainda não há preço. O ORC usa o resultado para montar a planilha editável;
orcar_condominio, para calcular o total.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from orc_motor.comum.anomalias import (
    ETAPAS_ORCAMENTO_FIXAS,
    NOMES_ETAPAS_FIXAS,
    TIPO_ITEM_CATALOGO_PROPRIA,
    ajustar_demaos_fundo_selador,
    fator_percentual_anomalia,
    itens_efetivos_reparo,
    limitar_revestimento_fachada,
    normalizar_etapa_orcamento_fixa,
    obter_reparo,
    quantidade_de_item,
    titulo_grupo_orcamento,
)
from orc_motor.comum.condominio import LOCAL_RESIDENCIAL

ORIGEM_ANOMALIA = "anomalia"


@dataclass(frozen=True)
class Servico:
    """Um item do catálogo com a quantidade já calculada."""

    item: Mapping
    quantidade: float

    @property
    def proprio(self) -> bool:
        return self.item.get("tipo") == TIPO_ITEM_CATALOGO_PROPRIA

    @property
    def codigo(self) -> str:
        return str(self.item.get("codigo_sinapi") or self.item.get("codigo") or "").strip()

    @property
    def unidade(self) -> str:
        return str(self.item.get("unidade") or "")


@dataclass(frozen=True)
class Grupo:
    """Uma seção: a de uma anomalia ou uma etapa fixa (pintura, entulho…)."""

    titulo: str
    origem: str  # ORIGEM_ANOMALIA ou a chave da etapa fixa
    servicos: tuple[Servico, ...]
    anomalia_id: str = ""
    etapa_predefinida_id: str = ""


@dataclass(frozen=True)
class Grupos:
    inicio: tuple[Grupo, ...]
    anomalias: tuple[Grupo, ...]
    fim: tuple[Grupo, ...]

    def __iter__(self):
        yield from self.inicio
        yield from self.anomalias
        yield from self.fim


def local_da_anomalia(anomalia: dict, quantitativos_por_local: dict | None) -> str:
    """Local da anomalia; um local que não existe mais volta a "Blocos residenciais"."""
    local = str((anomalia or {}).get("local") or LOCAL_RESIDENCIAL)
    if quantitativos_por_local and local not in quantitativos_por_local:
        return LOCAL_RESIDENCIAL
    return local


def limites_fachada_por_local(
    anomalias,
    catalogo,
    quantitativos: dict,
    etapas_por_id=None,
    quantitativos_por_local: dict | None = None,
):
    """limitar_revestimento_fachada dentro de cada local.

    A fachada do salão não "empresta" área para o reboco dos blocos: cada local
    tem o próprio teto (a área de fachada dele).
    """
    if not quantitativos_por_local:
        return limitar_revestimento_fachada(anomalias, catalogo, quantitativos, etapas_por_id)
    por_local: dict[str, list] = {}
    for anomalia in anomalias or []:
        local = local_da_anomalia(anomalia, quantitativos_por_local)
        por_local.setdefault(local, []).append(anomalia)
    limites: dict = {}
    avisos: dict = {}
    for local, grupo in por_local.items():
        lim, av = limitar_revestimento_fachada(
            grupo, catalogo, quantitativos_por_local[local], etapas_por_id
        )
        limites.update(lim)
        avisos.update(av)
    return limites, avisos


def _servicos(itens, quantitativos, *, fator=1.0, variaveis=None, limites=None):
    saida = []
    for item in itens or []:
        servico_id = str(item.get("id") or "")
        if limites and servico_id in limites:
            quantidade = float(limites[servico_id])
        else:
            quantidade = quantidade_de_item(item, quantitativos, variaveis) * fator
        servico = Servico(item, max(0.0, quantidade))
        if servico.proprio or servico.codigo:
            saida.append(servico)
    return tuple(saida)


def _grupo_etapa_fixa(chave, catalogo, quantitativos, duas_demaos) -> Grupo | None:
    etapa = normalizar_etapa_orcamento_fixa((catalogo or {}).get(chave), chave)
    itens = list(etapa.get("itens") or [])
    if not itens:
        return None
    if chave == "pintura":
        itens = ajustar_demaos_fundo_selador(itens, duas_demaos=bool(duas_demaos))
    titulo = str(etapa.get("nome") or "").strip() or NOMES_ETAPAS_FIXAS[chave]
    return Grupo(titulo, chave, _servicos(itens, quantitativos))


def montar_grupos(
    anomalias: Iterable[dict],
    catalogo: dict,
    *,
    quantitativos: dict,
    quantitativos_por_local: dict | None = None,
    rotulos_locais: dict | None = None,
    etapas_por_id: dict | None = None,
    etapas_fixas: Mapping[str, bool] | None = None,
    duas_demaos_fundo_selador: bool = True,
) -> Grupos:
    """Etapas do início, anomalias (na ordem em que vieram) e etapas do fim.

    Cada anomalia usa os quantitativos do seu local; as etapas fixas usam
    `quantitativos` (blocos residenciais, com os percentuais da aba 1). Uma
    anomalia que não está no catálogo fica de fora.
    """
    anomalias = list(anomalias or [])
    etapas_fixas = etapas_fixas or {}
    fixas: dict[str, list[Grupo]] = {"inicio": [], "fim": []}
    for meta in ETAPAS_ORCAMENTO_FIXAS:
        chave = meta["chave"]
        if not etapas_fixas.get(chave, True):
            continue
        grupo = _grupo_etapa_fixa(chave, catalogo, quantitativos, duas_demaos_fundo_selador)
        if grupo is not None:
            fixas[meta["posicao"]].append(grupo)

    limites, _avisos = limites_fachada_por_local(
        anomalias, catalogo, quantitativos, etapas_por_id, quantitativos_por_local
    )
    das_anomalias = []
    for anomalia in anomalias:
        nome = str(anomalia.get("nome") or "").strip()
        reparo = obter_reparo(nome, anomalia.get("reparo_id") or "", catalogo)
        if reparo is None:
            continue
        titulo = titulo_grupo_orcamento(anomalia, reparo)
        local = local_da_anomalia(anomalia, quantitativos_por_local)
        if local != LOCAL_RESIDENCIAL and (rotulos_locais or {}).get(local):
            titulo = f"{titulo} — {rotulos_locais[local]}"
        anomalia_id = str(anomalia.get("id") or "")
        das_anomalias.append(
            Grupo(
                titulo,
                ORIGEM_ANOMALIA,
                _servicos(
                    itens_efetivos_reparo(reparo, etapas_por_id),
                    (quantitativos_por_local or {}).get(local, quantitativos),
                    fator=fator_percentual_anomalia(anomalia.get("percentual")),
                    variaveis=anomalia.get("variaveis"),
                    limites=limites.get(anomalia_id),
                ),
                anomalia_id,
                str(reparo.get("etapa_predefinida_id") or ""),
            )
        )
    return Grupos(tuple(fixas["inicio"]), tuple(das_anomalias), tuple(fixas["fim"]))
