"""Equilíbrio do investimento entre temporadas (E-024-T2).

Joga carreiras inteiras sem interface, com as regras reais (partidas,
pênaltis, prêmios e `virar_temporada`), e confere as metas do plano. O
primeiro time faz o papel do jogador, com uma estratégia fixa de compra.

Se uma meta falhar depois de mudar um número do jogo, o equilíbrio mudou:
ajuste `partida.COEF_FORCA` ou as constantes de `investimento.py`, não a meta.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import mean, pstdev

import pytest

from campeonato import montar_confrontos_fase, registro_da_fase, sortear_classificados
from equipe import Equipe
from investimento import (
    COTA_POR_TEMPORADA,
    Compra,
    dinheiro_disponivel,
    maximo_de_pacotes,
    maximo_de_pontos,
    virar_temporada,
)
from partida import Pesos

TIMES = 16
TEMPORADAS = 15
CARREIRAS = 100
SEMENTE = 2024

PRIMEIRA_TEMPORADA_MADURA = 4
"""Os títulos do investidor e do poupador são comparados a partir daqui."""

FORCA_PARA_DIVERSIFICAR = 80
"""A partir desta força o investidor divide a verba com o marketing."""


# --- Estratégias do jogador -------------------------------------------------


def poupador(time: Equipe) -> Compra:
    """Nunca gasta."""
    return Compra()


def investidor(time: Equipe) -> Compra:
    """Gasta até uma cota por ano: só força e, com o time forte, meio a meio."""
    if time.forca < FORCA_PARA_DIVERSIFICAR:
        return Compra(pontos_forca=maximo_de_pontos(time.forca, COTA_POR_TEMPORADA))
    metade = COTA_POR_TEMPORADA // 2
    return Compra(
        pontos_forca=maximo_de_pontos(time.forca, metade),
        pacotes_marketing=maximo_de_pacotes(metade),
    )


def gastador(time: Equipe) -> Compra:
    """Gasta tudo o que tem em força."""
    return Compra(pontos_forca=maximo_de_pontos(time.forca, dinheiro_disponivel(time)))


ESTRATEGIAS = (poupador, investidor, gastador)


# --- Simulação --------------------------------------------------------------


@dataclass
class Medidas:
    """O que as carreiras de uma estratégia mostraram.

    `titulos[t]` conta os títulos do jogador na temporada `t` (a partir de 1),
    somando todas as carreiras. As forças são dos rivais, uma lista por
    carreira, depois da virada da temporada 5 e da 10.
    """

    carreiras: int
    titulos: dict[int, int] = field(
        default_factory=lambda: dict.fromkeys(range(1, TEMPORADAS + 1), 0)
    )
    forcas_apos_5: list[list[int]] = field(default_factory=list)
    forcas_apos_10: list[list[int]] = field(default_factory=list)
    fatias_do_maior_campeao: list[float] = field(default_factory=list)

    def fatia_de_titulos(self, desde: int = 1) -> float:
        """Fração das temporadas, a partir de `desde`, vencidas pelo jogador."""
        titulos = sum(n for temporada, n in self.titulos.items() if temporada >= desde)
        return titulos / (self.carreiras * (TEMPORADAS - desde + 1))


def _jogar_temporada(times: list[Equipe], pesos: Pesos) -> Equipe:
    vivos, fases = sortear_classificados(times), []
    while len(vivos) > 1:
        nome, confrontos, _, vivos = montar_confrontos_fase(
            vivos, pesos=pesos, fases_da_temporada=fases
        )
        fases.append(registro_da_fase(nome, confrontos))
    vivos[0].sagrar_campea()
    return vivos[0]


def simular_carreiras(
    estrategia: Callable[[Equipe], Compra],
    pesos: Pesos,
    carreiras: int = CARREIRAS,
    semente: int = SEMENTE,
) -> Medidas:
    """Joga `carreiras` de `TEMPORADAS` temporadas com o jogador na `estrategia`.

    A semente vai para o módulo `random`, porque os pênaltis automáticos só
    usam ele; o estado anterior é devolvido no fim.
    """
    medidas = Medidas(carreiras)
    estado_anterior = random.getstate()
    random.seed(semente)
    try:
        for _ in range(carreiras):
            times = [Equipe(f"Time {id_time}", id=id_time) for id_time in range(1, TIMES + 1)]
            jogador, rivais = times[0], times[1:]
            for temporada in range(1, TEMPORADAS + 1):
                if _jogar_temporada(times, pesos) is jogador:
                    medidas.titulos[temporada] += 1
                virar_temporada(times, jogador, estrategia(jogador))
                if temporada == 5:
                    medidas.forcas_apos_5.append([rival.forca for rival in rivais])
                elif temporada == 10:
                    medidas.forcas_apos_10.append([rival.forca for rival in rivais])
            medidas.fatias_do_maior_campeao.append(
                max(time.titulos for time in times) / TEMPORADAS
            )
    finally:
        random.setstate(estado_anterior)
    return medidas


# --- Metas do plano ---------------------------------------------------------


@pytest.fixture(scope="module")
def medidas() -> dict[str, Medidas]:
    """As três estratégias com os pesos padrão (simuladas uma vez só)."""
    return {
        estrategia.__name__: simular_carreiras(estrategia, Pesos())
        for estrategia in ESTRATEGIAS
    }


@pytest.fixture(params=[estrategia.__name__ for estrategia in ESTRATEGIAS])
def medida(request, medidas) -> Medidas:
    return medidas[request.param]


def test_rivais_crescem_no_ritmo_esperado(medida):
    assert 68 <= mean(map(mean, medida.forcas_apos_5)) <= 85
    assert 83 <= mean(map(mean, medida.forcas_apos_10)) <= 97


def test_rivais_evoluem_diferente_uns_dos_outros(medida):
    assert mean(map(pstdev, medida.forcas_apos_5)) >= 3


def test_nenhuma_estrategia_domina_os_titulos(medida):
    chance_justa = 1 / TIMES

    assert medida.fatia_de_titulos() <= 3 * chance_justa


def test_maior_campeao_nao_monopoliza_a_carreira(medida):
    assert mean(medida.fatias_do_maior_campeao) <= 0.30


def test_investir_rende_pelo_menos_o_dobro_de_titulos(medidas):
    do_investidor = medidas["investidor"].fatia_de_titulos(PRIMEIRA_TEMPORADA_MADURA)
    do_poupador = medidas["poupador"].fatia_de_titulos(PRIMEIRA_TEMPORADA_MADURA)

    assert do_investidor > 0
    assert do_investidor >= 2 * do_poupador


def _titulos_por_estrategia(pesos: Pesos) -> tuple[float, float]:
    """Fatias de títulos `(investidor, poupador)` nas temporadas maduras."""
    return tuple(
        simular_carreiras(estrategia, pesos).fatia_de_titulos(PRIMEIRA_TEMPORADA_MADURA)
        for estrategia in (investidor, poupador)
    )


def test_so_com_forca_investir_vence_poupar():
    do_investidor, do_poupador = _titulos_por_estrategia(Pesos(forca=10, financas=0))

    assert do_investidor > do_poupador


def test_so_com_financas_poupar_vence_investir():
    """Esperado: sem força nem torcida, gastar só tira dinheiro da partida."""
    do_investidor, do_poupador = _titulos_por_estrategia(
        Pesos(forca=0, financas=10, torcida=0)
    )

    assert do_poupador >= do_investidor
