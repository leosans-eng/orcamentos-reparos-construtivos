"""Desenho do ORCCAD: geometria, cômodos, medidas e o arquivo .orccad."""

from orc_motor.desenho.arquivo import (
    EXTENSAO,
    VERSAO_ARQUIVO,
    ErroOrccad,
    gravar_orccad,
    ler_orccad,
    ler_orccad_dados,
)
from orc_motor.desenho.comodos import Comodo
from orc_motor.desenho.geometria import Ponto
from orc_motor.desenho.medidas import (
    CAMPOS_MEDIDAS,
    MedidasEstrutura,
    Volume,
    detectar_comodos,
    espessura_da_parede,
    medidas_dos_resultados,
    medidas_estrutura,
    volume_estrutura,
)
from orc_motor.desenho.modelo import (
    Camada,
    Desenho,
    NomeComodo,
    Porta,
    desenho_de_dict,
    desenho_em_dict,
)
from orc_motor.desenho.portas import (
    LARGURA_BANHEIRO_M,
    LARGURA_PADRAO_M,
    folha_aberta,
    porta_automatica,
)

__all__ = [
    "CAMPOS_MEDIDAS",
    "EXTENSAO",
    "LARGURA_BANHEIRO_M",
    "LARGURA_PADRAO_M",
    "VERSAO_ARQUIVO",
    "Camada",
    "Comodo",
    "Desenho",
    "ErroOrccad",
    "MedidasEstrutura",
    "NomeComodo",
    "Ponto",
    "Porta",
    "Volume",
    "desenho_de_dict",
    "desenho_em_dict",
    "detectar_comodos",
    "espessura_da_parede",
    "folha_aberta",
    "gravar_orccad",
    "ler_orccad",
    "ler_orccad_dados",
    "medidas_dos_resultados",
    "medidas_estrutura",
    "porta_automatica",
    "volume_estrutura",
]
