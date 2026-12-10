"""Sincroniza o orçamento da Área Comum com anomalias e etapas pré-definidas."""

from __future__ import annotations

from copy import deepcopy

from core.composicoes_proprias import obter_composicao_por_id
from core.etapas_predefinidas import aplicar_etapa_no_orcamento
from core.orcamento_customizado import TIPO_COMPOSICAO_PROPRIA, OrcamentoCustomizado
from core.sinapi_busca import escolher_estado_fallback_sinapi, obter_item_sinapi
from orc_motor.comum.anomalias import ETAPAS_ORCAMENTO_FIXAS, ORIGENS_ETAPAS_FIXAS
from orc_motor.comum.calculos import numero
from orc_motor.comum.montagem import ORIGEM_ANOMALIA, Grupo, montar_grupos


def _catalogo_composicoes(catalogo_composicoes):
    if catalogo_composicoes is not None:
        return catalogo_composicoes
    try:
        from core.composicoes_proprias_storage import listar as listar_composicoes

        return listar_composicoes()
    except (ValueError, OSError, TypeError):
        return []


def _custo_sinapi(sinapi, codigo: str, uf: str) -> tuple[float, str, str, str, str]:
    codigo = str(codigo or "").strip()
    uf = str(uf or "").strip()
    if not codigo or sinapi is None:
        return 0.0, "", "", uf, ""
    linha = obter_item_sinapi(sinapi, codigo, uf) if uf else None
    estado = uf
    if linha is None:
        alt = escolher_estado_fallback_sinapi(sinapi, codigo)
        if alt:
            linha = obter_item_sinapi(sinapi, codigo, alt)
            estado = alt
    if linha is None:
        return 0.0, "", "", estado, ""
    try:
        custo = float(linha.get("custo", 0) or 0)
    except (TypeError, ValueError):
        custo = 0.0
    tipo_ic = str(linha.get("tipo") or "").strip().upper()[:1]
    return (
        custo,
        str(linha.get("descricao") or "").strip(),
        str(linha.get("unidade") or "").strip(),
        estado,
        tipo_ic if tipo_ic in ("I", "C") else "",
    )


def _marcar_manual(grupo: dict | None) -> None:
    if grupo is None:
        return
    grupo["origem"] = "manual"


def _marcar_itens_origem_anomalia(grupo: dict | None) -> None:
    if grupo is None:
        return
    for item in grupo.get("itens") or []:
        item["origem_anomalia"] = True


def _chave_item_orcamento(item: dict) -> tuple:
    if item.get("tipo") == TIPO_COMPOSICAO_PROPRIA:
        return (
            "P",
            str(item.get("composicao_catalogo_id") or ""),
            str(item.get("codigo") or ""),
        )
    return ("S", str(item.get("codigo") or ""), "")


def _mesclar_grupo_anomalia(antigo: dict, novo: dict) -> dict:
    """Mantém itens extras, UF fixada e quantidades manuais ao reconstruir a etapa."""
    novo["id"] = antigo.get("id") or novo.get("id")
    itens_antigos = list(antigo.get("itens") or [])
    if itens_antigos and not any(i.get("origem_anomalia") for i in itens_antigos):
        for item in itens_antigos:
            item["origem_anomalia"] = True

    extras = [i for i in itens_antigos if not i.get("origem_anomalia")]
    template_novos = list(novo.get("itens") or [])
    for item in template_novos:
        item["origem_anomalia"] = True

    etapa_mudou = str(antigo.get("etapa_predefinida_id") or "") != str(
        novo.get("etapa_predefinida_id") or ""
    )
    if etapa_mudou:
        novo["itens"] = template_novos + extras
        return novo

    if not template_novos:
        for item in itens_antigos:
            if item.get("origem_anomalia") and not item.get("qtd_manual"):
                item["quantidade"] = 0.0
        novo["itens"] = itens_antigos
        return novo

    fila_por_chave: dict[tuple, list] = {}
    for item in itens_antigos:
        if not item.get("origem_anomalia"):
            continue
        fila_por_chave.setdefault(_chave_item_orcamento(item), []).append(item)

    mesclados = []
    for item in template_novos:
        fila = fila_por_chave.get(_chave_item_orcamento(item)) or []
        if not fila:
            mesclados.append(item)
            continue
        velho = fila.pop(0)
        item["id"] = velho.get("id") or item.get("id")
        if velho.get("estado_fixado"):
            item["estado"] = velho.get("estado")
            item["estado_fixado"] = True
            try:
                item["custo_unitario"] = float(
                    velho.get("custo_unitario") or item.get("custo_unitario") or 0
                )
            except (TypeError, ValueError):
                pass
        if velho.get("discriminar_componentes"):
            item["discriminar_componentes"] = True
        if velho.get("qtd_manual"):
            item["quantidade"] = velho.get("quantidade")
            item["qtd_manual"] = True
        mesclados.append(item)

    # Ordem do cadastro; itens digitados à mão ficam depois.
    novo["itens"] = mesclados + extras
    return novo


def _grupo_do_orcamento(grupo: Grupo, sinapi, uf: str, catalogo_composicoes) -> dict:
    """A seção calculada pelo motor, no formato da planilha editável."""
    tmp = OrcamentoCustomizado()
    grupo_id = tmp.adicionar_grupo(grupo.titulo)
    for servico in grupo.servicos:
        item = servico.item
        if servico.proprio:
            catalogo_id = str(item.get("composicao_catalogo_id") or "").strip()
            composicao = (
                obter_composicao_por_id(catalogo_composicoes, catalogo_id)
                if catalogo_id
                else None
            )
            tmp.adicionar_composicao_propria(
                grupo_id,
                (composicao or {}).get("id", catalogo_id),
                (composicao or {}).get("codigo") or item.get("codigo") or "",
                (composicao or {}).get("nome")
                or item.get("nome")
                or item.get("codigo")
                or "Composição",
                (composicao or {}).get("unidade") or item.get("unidade") or "un",
                servico.quantidade,
                permitir_zero=True,
            )
            continue
        custo, desc, unid, estado, tipo_ic = _custo_sinapi(sinapi, servico.codigo, uf)
        tmp.adicionar_item_sinapi(
            grupo_id,
            servico.codigo,
            desc or servico.codigo,
            unid or servico.unidade,
            custo,
            servico.quantidade,
            estado or uf,
            tipo_ic,
            permitir_zero=True,
        )
    saida = deepcopy(tmp.obter_grupo(grupo_id))
    saida["origem"] = grupo.origem
    saida["anomalia_id"] = grupo.anomalia_id
    saida["etapa_predefinida_id"] = grupo.etapa_predefinida_id
    _marcar_itens_origem_anomalia(saida)
    return saida


def _flags_etapas_fixas(
    *,
    considerar_servicos_preliminares: bool = True,
    considerar_pintura: bool = True,
    considerar_destinacao_entulho: bool = True,
    considerar_limpeza_geral: bool = True,
    considerar_etapas_fixas: dict | None = None,
) -> dict[str, bool]:
    flags = {
        "servicos_preliminares": bool(considerar_servicos_preliminares),
        "pintura": bool(considerar_pintura),
        "destinacao_entulho": bool(considerar_destinacao_entulho),
        "limpeza_geral": bool(considerar_limpeza_geral),
    }
    if isinstance(considerar_etapas_fixas, dict):
        for chave in ORIGENS_ETAPAS_FIXAS:
            if chave in considerar_etapas_fixas:
                flags[chave] = bool(considerar_etapas_fixas.get(chave))
    return flags


def sincronizar_grupos_anomalias(
    orcamento: OrcamentoCustomizado,
    *,
    anomalias: list[dict],
    catalogo: dict,
    quantitativos: dict,
    etapas_por_id: dict,
    quantitativos_por_local: dict | None = None,
    rotulos_locais: dict | None = None,
    sinapi,
    uf: str,
    catalogo_composicoes=None,
    considerar_servicos_preliminares: bool = True,
    considerar_pintura: bool = True,
    considerar_destinacao_entulho: bool = True,
    considerar_limpeza_geral: bool = True,
    considerar_etapas_fixas: dict | None = None,
    duas_demaos_fundo_selador: bool = True,
) -> None:
    """Reconstrói grupos auto (SP / anomalias / pintura / entulho / limpeza) e preserva manuais.

    Ordem final: etapas de início → anomalias → manuais → etapas de fim.
    Cada anomalia usa os quantitativos do seu local (quantitativos_por_local);
    as etapas fixas usam `quantitativos` (blocos residenciais).
    """
    catalogo_composicoes = _catalogo_composicoes(catalogo_composicoes)
    flags = _flags_etapas_fixas(
        considerar_servicos_preliminares=considerar_servicos_preliminares,
        considerar_pintura=considerar_pintura,
        considerar_destinacao_entulho=considerar_destinacao_entulho,
        considerar_limpeza_geral=considerar_limpeza_geral,
        considerar_etapas_fixas=considerar_etapas_fixas,
    )

    grupos = montar_grupos(
        anomalias,
        catalogo,
        quantitativos=quantitativos,
        quantitativos_por_local=quantitativos_por_local,
        rotulos_locais=rotulos_locais,
        etapas_por_id=etapas_por_id,
        etapas_fixas=flags,
        duas_demaos_fundo_selador=duas_demaos_fundo_selador,
    )

    def converter(grupo: Grupo) -> dict:
        return _grupo_do_orcamento(grupo, sinapi, uf, catalogo_composicoes)

    por_origem_fixa = {g.origem: converter(g) for g in (*grupos.inicio, *grupos.fim)}
    grupos_anomalia = [converter(g) for g in grupos.anomalias]

    origens_auto = {ORIGEM_ANOMALIA, *ORIGENS_ETAPAS_FIXAS}
    manuais = [
        g for g in (orcamento.grupos or []) if g.get("origem") not in origens_auto
    ]
    por_anomalia = {
        str(g.get("anomalia_id") or ""): g for g in grupos_anomalia
    }

    merged_fixas: dict[str, dict] = {}
    anomalias_mescladas: list[dict] = []
    usados_anomalia: set[str] = set()
    for antigo in orcamento.grupos or []:
        origem = antigo.get("origem")
        if origem in ORIGENS_ETAPAS_FIXAS:
            novo = por_origem_fixa.get(origem)
            if novo is None:
                continue
            merged_fixas[origem] = _mesclar_grupo_anomalia(antigo, novo)
            continue
        if origem == ORIGEM_ANOMALIA:
            aid = str(antigo.get("anomalia_id") or "")
            novo = por_anomalia.get(aid)
            if novo is None:
                continue
            anomalias_mescladas.append(_mesclar_grupo_anomalia(antigo, novo))
            usados_anomalia.add(aid)
            continue

    for grupo in grupos_anomalia:
        aid = str(grupo.get("anomalia_id") or "")
        if aid not in usados_anomalia:
            anomalias_mescladas.append(grupo)

    resultado: list[dict] = []
    for meta in ETAPAS_ORCAMENTO_FIXAS:
        if meta.get("posicao") != "inicio":
            continue
        chave = meta["chave"]
        grupo = merged_fixas.get(chave) or por_origem_fixa.get(chave)
        if grupo is not None:
            resultado.append(grupo)
    resultado.extend(anomalias_mescladas)

    ids_resultado = {g.get("id") for g in resultado}
    for grupo in manuais:
        if grupo.get("id") not in ids_resultado:
            resultado.append(grupo)
            ids_resultado.add(grupo.get("id"))

    for meta in ETAPAS_ORCAMENTO_FIXAS:
        if meta.get("posicao") != "fim":
            continue
        chave = meta["chave"]
        grupo = merged_fixas.get(chave) or por_origem_fixa.get(chave)
        if grupo is not None:
            resultado.append(grupo)

    orcamento.grupos = resultado


def migrar_extras_para_grupos(
    orcamento: OrcamentoCustomizado,
    extras: list[dict],
    *,
    etapas_por_id: dict,
    sinapi,
    uf: str,
    catalogo_composicoes=None,
) -> None:
    """Converte extras_orcamento antigos em etapas manuais do OrcamentoCustomizado."""
    if not extras:
        return
    catalogo_composicoes = _catalogo_composicoes(catalogo_composicoes)
    grupo_itens_id = None
    for extra in extras:
        if not isinstance(extra, dict):
            continue
        if extra.get("tipo") == "etapa":
            nome = str(extra.get("nome") or "").strip() or "Etapa"
            qtd = numero(extra.get("quantidade") or "1")
            if qtd <= 0:
                qtd = 1.0
            etapa_id = str(extra.get("etapa_predefinida_id") or "")
            etapa = etapas_por_id.get(etapa_id)
            if etapa:
                grupo_id, _avisos = aplicar_etapa_no_orcamento(
                    orcamento,
                    etapa,
                    sinapi,
                    uf,
                    catalogo_composicoes,
                    quantidade=qtd,
                    nome_override=nome,
                )
            else:
                grupo_id = orcamento.adicionar_grupo(nome)
            _marcar_manual(orcamento.obter_grupo(grupo_id))
            continue
        if grupo_itens_id is None:
            grupo_itens_id = orcamento.adicionar_grupo("Itens específicos")
            _marcar_manual(orcamento.obter_grupo(grupo_itens_id))
        codigo = str(extra.get("codigo_sinapi") or "").strip()
        if not codigo:
            continue
        qtd = numero(extra.get("quantidade") or "1")
        if qtd <= 0:
            qtd = 1.0
        custo, desc, unid, estado, tipo_ic = _custo_sinapi(
            sinapi, codigo, extra.get("estado") or uf
        )
        try:
            custo_extra = float(extra.get("custo_unitario") or 0)
        except (TypeError, ValueError):
            custo_extra = 0.0
        if custo_extra:
            custo = custo_extra
        orcamento.adicionar_item_sinapi(
            grupo_itens_id,
            codigo,
            extra.get("descricao") or extra.get("nome") or desc or codigo,
            extra.get("unidade") or unid,
            custo,
            qtd,
            estado or uf,
            tipo_ic,
        )
