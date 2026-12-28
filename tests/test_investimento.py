"""Testes das regras de investimento entre temporadas (E-024-T1 e T10).

Usam as constantes do módulo, não números fixos: a T2 pode ajustá-las.
"""

import random
from dataclasses import FrozenInstanceError

import pytest

from equipe import Equipe
from investimento import (
    COTA_POR_TEMPORADA,
    FORCA_MAXIMA,
    LIMITE_PACOTES_MARKETING,
    PRECO_PACOTE_MARKETING,
    RENDA_POR_TORCEDOR,
    RIVAL_GASTO_MAXIMO,
    RIVAL_GASTO_MINIMO,
    TORCEDORES_POR_PACOTE,
    Compra,
    Evolucao,
    custo_da_compra,
    custo_do_ponto,
    custo_dos_reforcos,
    decidir_compra_do_rival,
    dinheiro_disponivel,
    erros_da_compra,
    maximo_de_pacotes,
    maximo_de_pontos,
    renda_de_bilheteria,
    rivais_que_mais_cresceram,
    virar_temporada,
)

RICO = 1_000_000_000
COMPRA_PEQUENA = Compra(pontos_forca=2, pacotes_marketing=1)
FAS = 100_000
RENDA_DA_VIRADA = COTA_POR_TEMPORADA + FAS * RENDA_POR_TORCEDOR
"""O que um `_time()` padrão recebe na virada: cota + bilheteria."""


def _time(id_time=1, forca=50, financas=10_000_000, fas=FAS):
    return Equipe(f"Time {id_time}", financas=financas, fas=fas, forca=forca, id=id_time)


def _elenco(quantidade=16):
    return [_time(id_time) for id_time in range(1, quantidade + 1)]


def _retrato(times):
    return [time.to_dict() for time in times]


# --- Compra -----------------------------------------------------------------


def test_compra_padrao_e_pular():
    assert Compra() == Compra(pontos_forca=0, pacotes_marketing=0)


@pytest.mark.parametrize("campo", ["pontos_forca", "pacotes_marketing"])
@pytest.mark.parametrize("valor", [-1, True, False, 1.0, "1", None])
def test_compra_com_valor_invalido_levanta_value_error(campo, valor):
    with pytest.raises(ValueError, match=campo):
        Compra(**{campo: valor})


def test_compra_e_imutavel():
    with pytest.raises(FrozenInstanceError):
        Compra().pontos_forca = 3


# --- Preços -----------------------------------------------------------------


def test_preco_do_ponto_sempre_crescente():
    precos = [custo_do_ponto(nivel) for nivel in range(1, FORCA_MAXIMA + 1)]

    assert precos[0] > 0
    assert all(atual < seguinte for atual, seguinte in zip(precos, precos[1:]))


@pytest.mark.parametrize("nivel", [0, -1, FORCA_MAXIMA + 1])
def test_preco_fora_da_escala_levanta_value_error(nivel):
    with pytest.raises(ValueError):
        custo_do_ponto(nivel)


def test_custo_dos_reforcos_e_a_soma_dos_pontos():
    assert custo_dos_reforcos(50, 3) == (
        custo_do_ponto(51) + custo_do_ponto(52) + custo_do_ponto(53)
    )
    assert custo_dos_reforcos(50, 0) == 0


def test_custo_da_compra_soma_reforcos_e_marketing():
    compra = Compra(pontos_forca=2, pacotes_marketing=3)

    assert custo_da_compra(50, compra) == custo_dos_reforcos(50, 2) + 3 * PRECO_PACOTE_MARKETING


@pytest.mark.parametrize("forca", [0, 50, 80, 99])
@pytest.mark.parametrize("dinheiro", [0, 1, COTA_POR_TEMPORADA, 14_000_000, RICO])
def test_maximo_de_pontos_cabe_e_mais_um_nao(forca, dinheiro):
    pontos = maximo_de_pontos(forca, dinheiro)

    assert custo_dos_reforcos(forca, pontos) <= dinheiro
    if forca + pontos < FORCA_MAXIMA:
        assert custo_dos_reforcos(forca, pontos + 1) > dinheiro


def test_maximo_de_pontos_com_dinheiro_exato():
    assert maximo_de_pontos(50, custo_dos_reforcos(50, 4)) == 4


def test_maximo_de_pontos_com_forca_maxima_e_zero():
    assert maximo_de_pontos(FORCA_MAXIMA, RICO) == 0


@pytest.mark.parametrize(
    "dinheiro, esperado",
    [
        (-1, 0),
        (0, 0),
        (PRECO_PACOTE_MARKETING - 1, 0),
        (PRECO_PACOTE_MARKETING, 1),
        (RICO, LIMITE_PACOTES_MARKETING),
    ],
)
def test_maximo_de_pacotes(dinheiro, esperado):
    assert maximo_de_pacotes(dinheiro) == esperado


@pytest.mark.parametrize("fas", [0, 1, FAS, 2_345_678])
def test_bilheteria_e_proporcional_a_torcida_sem_alterar_a_equipe(fas):
    equipe = _time(fas=fas)
    antes = equipe.to_dict()

    assert renda_de_bilheteria(equipe) == fas * RENDA_POR_TORCEDOR
    assert equipe.to_dict() == antes


def test_dinheiro_disponivel_soma_cota_e_bilheteria_sem_alterar_a_equipe():
    equipe = _time()
    antes = equipe.to_dict()

    assert dinheiro_disponivel(equipe) == antes["financas"] + RENDA_DA_VIRADA
    assert equipe.to_dict() == antes


# --- Validação --------------------------------------------------------------


def _financas_para(compra, folga=0):
    """Finanças para que o disponível seja o custo da compra + `folga`."""
    return custo_da_compra(50, compra) - RENDA_DA_VIRADA + folga


def test_compra_que_usa_todo_o_dinheiro_e_valida():
    compra = Compra(pontos_forca=20, pacotes_marketing=5)

    assert erros_da_compra(_time(financas=_financas_para(compra)), compra) == []


def test_erro_quando_custa_mais_que_o_disponivel():
    compra = Compra(pontos_forca=20, pacotes_marketing=5)

    erros = erros_da_compra(_time(financas=_financas_para(compra, folga=-1)), compra)

    assert len(erros) == 1
    assert "disponíveis" in erros[0]


def test_erros_de_forca_e_de_marketing_aparecem_juntos():
    equipe = _time(forca=FORCA_MAXIMA - 1, financas=RICO)

    erros = erros_da_compra(equipe, Compra(2, LIMITE_PACOTES_MARKETING + 1))

    assert len(erros) == 2
    assert "força" in erros[0]
    assert "marketing" in erros[1]


def test_chegar_a_forca_maxima_e_ao_limite_de_marketing_e_valido():
    equipe = _time(forca=FORCA_MAXIMA - 1, financas=RICO)

    assert erros_da_compra(equipe, Compra(1, LIMITE_PACOTES_MARKETING)) == []


# --- Rivais -----------------------------------------------------------------


@pytest.mark.parametrize("forca", [0, 50, 90, FORCA_MAXIMA])
@pytest.mark.parametrize("financas", [0, 10_000_000, RICO])
def test_compra_do_rival_e_valida_e_respeita_o_teto_de_gasto(forca, financas):
    rival = _time(forca=forca, financas=financas)
    antes = rival.to_dict()

    for semente in range(100):
        compra = decidir_compra_do_rival(rival, random.Random(semente))

        assert erros_da_compra(rival, compra) == []
        assert custo_da_compra(forca, compra) <= RIVAL_GASTO_MAXIMO * dinheiro_disponivel(rival)
    assert rival.to_dict() == antes


def test_rival_com_forca_maxima_so_compra_marketing():
    rival = _time(forca=FORCA_MAXIMA, financas=RICO)

    assert decidir_compra_do_rival(rival, random.Random(1)) == Compra(0, LIMITE_PACOTES_MARKETING)


def test_rival_com_forca_maxima_usa_a_verba_inteira_em_marketing():
    """A fatia da força não fica parada: com o limite de pacotes longe, o
    gasto é a verba sorteada, arredondada para baixo em pacotes."""
    financas = 5 * PRECO_PACOTE_MARKETING
    rival = _time(forca=FORCA_MAXIMA, financas=financas)

    for semente in range(50):
        parte = random.Random(semente).uniform(RIVAL_GASTO_MINIMO, RIVAL_GASTO_MAXIMO)
        verba = int((financas + RENDA_DA_VIRADA) * parte)

        compra = decidir_compra_do_rival(rival, random.Random(semente))

        assert compra == Compra(0, maximo_de_pacotes(verba))


def test_rivais_iguais_nao_evoluem_todos_iguais():
    rng = random.Random(1)

    assert len({decidir_compra_do_rival(_time(), rng) for _ in range(15)}) > 1


def test_rival_sem_rng_usa_o_modulo_random():
    random.seed(7)
    primeira = decidir_compra_do_rival(_time())
    random.seed(7)

    assert decidir_compra_do_rival(_time()) == primeira


# --- virar_temporada --------------------------------------------------------


def test_virada_aplica_a_compra_do_jogador():
    times = _elenco()
    jogador = times[4]
    gasto = custo_da_compra(50, COMPRA_PEQUENA)

    evolucoes = virar_temporada(times, jogador, COMPRA_PEQUENA, random.Random(1))

    assert jogador.forca == 52
    assert jogador.fas == FAS + TORCEDORES_POR_PACOTE
    assert jogador.financas == 10_000_000 + RENDA_DA_VIRADA - gasto
    assert evolucoes[4] == Evolucao(5, 50, 52, FAS, jogador.fas, gasto)


def test_marketing_so_aumenta_a_bilheteria_da_virada_seguinte():
    times = _elenco()
    jogador = times[0]

    virar_temporada(times, jogador, Compra(pacotes_marketing=1), random.Random(1))
    saldo = jogador.financas
    assert saldo == 10_000_000 + RENDA_DA_VIRADA - PRECO_PACOTE_MARKETING

    virar_temporada(times, jogador, Compra(), random.Random(1))
    ganho_do_pacote = TORCEDORES_POR_PACOTE * RENDA_POR_TORCEDOR
    assert jogador.financas == saldo + RENDA_DA_VIRADA + ganho_do_pacote


def test_pular_paga_cota_e_bilheteria_a_todos_e_os_rivais_investem():
    times = _elenco()
    jogador = times[0]

    evolucoes = virar_temporada(times, jogador, Compra(), random.Random(1))

    assert [evolucao.id_time for evolucao in evolucoes] == [time.id for time in times]
    assert evolucoes[0].gasto == 0
    assert jogador.forca == 50
    assert all(evolucao.gasto > 0 for evolucao in evolucoes[1:])
    for time, evolucao in zip(times, evolucoes):
        assert time.financas == 10_000_000 + RENDA_DA_VIRADA - evolucao.gasto
        assert (time.forca, time.fas) == (evolucao.forca_depois, evolucao.torcida_depois)


@pytest.mark.parametrize(
    "compra",
    [
        Compra(pontos_forca=FORCA_MAXIMA),
        Compra(pacotes_marketing=LIMITE_PACOTES_MARKETING + 1),
        Compra(pontos_forca=FORCA_MAXIMA - 50),
    ],
    ids=["forca acima do maximo", "marketing acima do limite", "sem dinheiro"],
)
def test_compra_invalida_nao_muda_nenhum_time(compra):
    times = _elenco()
    antes = _retrato(times)

    with pytest.raises(ValueError):
        virar_temporada(times, times[-1], compra, random.Random(1))

    assert _retrato(times) == antes


@pytest.mark.parametrize("id_escolhido", [1, 99], ids=["copia do time", "fora da lista"])
def test_time_escolhido_que_nao_e_objeto_da_lista_nao_muda_nada(id_escolhido):
    times = _elenco()
    antes = _retrato(times)

    with pytest.raises(ValueError):
        virar_temporada(times, _time(id_escolhido), Compra(), random.Random(1))

    assert _retrato(times) == antes


def test_mesma_semente_mesmo_resultado():
    primeiros, segundos = _elenco(), _elenco()

    evolucoes_1 = virar_temporada(primeiros, primeiros[0], COMPRA_PEQUENA, random.Random(42))
    evolucoes_2 = virar_temporada(segundos, segundos[0], COMPRA_PEQUENA, random.Random(42))

    assert evolucoes_1 == evolucoes_2
    assert _retrato(primeiros) == _retrato(segundos)


def test_compra_do_jogador_nao_muda_a_dos_rivais():
    primeiros, segundos = _elenco(), _elenco()

    virar_temporada(primeiros, primeiros[3], Compra(), random.Random(42))
    virar_temporada(segundos, segundos[3], COMPRA_PEQUENA, random.Random(42))

    assert _retrato(primeiros[:3] + primeiros[4:]) == _retrato(segundos[:3] + segundos[4:])


def test_muitas_viradas_mantem_saldo_e_forca_dentro_dos_limites():
    times = _elenco()
    times[1].financas = 0
    times[2].forca = FORCA_MAXIMA
    rng = random.Random(3)

    for _ in range(100):
        jogador = times[0]
        tudo_em_forca = Compra(maximo_de_pontos(jogador.forca, dinheiro_disponivel(jogador)))
        virar_temporada(times, jogador, tudo_em_forca, rng)

        assert all(time.financas >= 0 for time in times)
        assert all(time.forca <= FORCA_MAXIMA for time in times)
    assert times[0].forca == FORCA_MAXIMA


# --- rivais_que_mais_cresceram ----------------------------------------------


def _evolucao(id_time, forca_ganha, torcida_ganha=0):
    return Evolucao(id_time, 50, 50 + forca_ganha, 1000, 1000 + torcida_ganha, 0)


def test_rivais_ordenados_por_forca_depois_torcida_depois_id():
    evolucoes = [
        _evolucao(5, 3),
        _evolucao(1, 9),
        _evolucao(4, 3),
        _evolucao(3, 3, torcida_ganha=10),
        _evolucao(2, 7),
    ]

    rivais = rivais_que_mais_cresceram(evolucoes, id_jogador=1, quantos=4)

    assert [rival.id_time for rival in rivais] == [2, 3, 4, 5]


def test_rivais_que_mais_cresceram_devolve_tres_por_padrao():
    evolucoes = [_evolucao(id_time, id_time) for id_time in range(1, 7)]

    assert [rival.id_time for rival in rivais_que_mais_cresceram(evolucoes, 6)] == [5, 4, 3]
