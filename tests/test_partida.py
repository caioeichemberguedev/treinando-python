"""Testes do motor de partida (E-023): `Pesos` da carreira (T1) e
`simular_partida` (T4)."""

import random
from dataclasses import FrozenInstanceError

import pytest

from equipe import Equipe
from partida import (
    LIMITE_VANTAGEM,
    MANDANTE,
    MINUTOS_DA_PARTIDA,
    PESO_MAXIMO,
    PESO_MINIMO,
    PESO_PADRAO,
    VISITANTE,
    Partida,
    Pesos,
    calcular_vantagem,
    gols_esperados,
    simular_partida,
)

CAMPOS = ("forca", "financas", "torcida", "mando")


def test_constantes_dos_pesos():
    assert (PESO_MINIMO, PESO_PADRAO, PESO_MAXIMO) == (0, 5, 10)


def test_pesos_padrao_sao_equilibrados():
    pesos = Pesos()

    for campo in CAMPOS:
        assert getattr(pesos, campo) == 5


@pytest.mark.parametrize("campo", CAMPOS)
@pytest.mark.parametrize("valor", [PESO_MINIMO, PESO_MAXIMO])
def test_aceita_os_limites(campo, valor):
    pesos = Pesos(**{campo: valor})

    assert getattr(pesos, campo) == valor


@pytest.mark.parametrize(
    "argumentos",
    [
        {"forca": 11},
        {"mando": -1},
        {"torcida": True},
        {"financas": "5"},
        {"forca": 5.0},
        {"mando": None},
        {"torcida": False},
    ],
)
def test_valor_invalido_levanta_value_error(argumentos):
    with pytest.raises(ValueError):
        Pesos(**argumentos)


def test_mensagem_de_erro_cita_o_campo_e_os_limites():
    with pytest.raises(ValueError, match="forca.*entre 0 e 10"):
        Pesos(forca=11)


def test_pesos_sao_imutaveis():
    pesos = Pesos()

    with pytest.raises(FrozenInstanceError):
        pesos.forca = 3


def test_pesos_iguais_sao_iguais():
    assert Pesos(forca=2, mando=8) == Pesos(forca=2, mando=8)
    assert Pesos() == Pesos(5, 5, 5, 5)
    assert Pesos(forca=2) != Pesos()


def test_pesos_iguais_tem_mesmo_hash():
    assert hash(Pesos(torcida=0)) == hash(Pesos(torcida=0))


@pytest.mark.parametrize("campo", CAMPOS)
def test_todos_os_campos_sao_imutaveis(campo):
    pesos = Pesos()

    with pytest.raises(FrozenInstanceError):
        setattr(pesos, campo, 1)


def test_mensagem_de_erro_de_tipo_cita_o_campo():
    with pytest.raises(ValueError, match="financas.*inteiro"):
        Pesos(financas="5")


@pytest.mark.parametrize("campo", CAMPOS)
@pytest.mark.parametrize("valor", [-100, 11, 1000])
def test_fora_da_faixa_em_qualquer_campo(campo, valor):
    with pytest.raises(ValueError):
        Pesos(**{campo: valor})


def test_campo_desconhecido_levanta_type_error():
    with pytest.raises(TypeError):
        Pesos(sorte=5)


# --- simular_partida (T4) ---------------------------------------------------

PARTIDAS_ESTATISTICAS = 4000
SEMENTE = 2023


def _time(id_time, forca=50, financas=10_000_000, fas=100_000):
    return Equipe(f"Time {id_time}", financas=financas, fas=fas, forca=forca, id=id_time)


def _resumo(mandante, visitante, pesos, semente=SEMENTE, partidas=PARTIDAS_ESTATISTICAS):
    """Simula `partidas` jogos e devolve as frações de vitória do mandante,
    empate e vitória do visitante, e a média de gols por jogo."""
    rng = random.Random(semente)
    vitorias_m = empates = vitorias_v = gols = 0
    for _ in range(partidas):
        partida = simular_partida(mandante, visitante, pesos, rng=rng)
        gols += partida.gols_mandante + partida.gols_visitante
        if partida.gols_mandante > partida.gols_visitante:
            vitorias_m += 1
        elif partida.gols_mandante < partida.gols_visitante:
            vitorias_v += 1
        else:
            empates += 1
    return {
        "mandante": vitorias_m / partidas,
        "empate": empates / partidas,
        "visitante": vitorias_v / partidas,
        "media_gols": gols / partidas,
    }


def test_simular_partida_devolve_partida_com_os_times():
    mandante, visitante = _time(1), _time(2)

    partida = simular_partida(mandante, visitante, Pesos(), rng=random.Random(1))

    assert isinstance(partida, Partida)
    assert partida.mandante is mandante
    assert partida.visitante is visitante


@pytest.mark.parametrize("semente", range(50))
def test_gols_ordenados_no_intervalo_e_contagem_bate(semente):
    partida = simular_partida(
        _time(1, forca=90), _time(2, forca=10), Pesos(forca=10), rng=random.Random(semente)
    )

    minutos = [minuto for minuto, _ in partida.gols]
    assert minutos == sorted(minutos)
    assert all(1 <= minuto <= MINUTOS_DA_PARTIDA for minuto in minutos)
    assert all(lado in (MANDANTE, VISITANTE) for _, lado in partida.gols)
    assert sum(lado == MANDANTE for _, lado in partida.gols) == partida.gols_mandante
    assert sum(lado == VISITANTE for _, lado in partida.gols) == partida.gols_visitante


def test_mesma_semente_mesmo_resultado():
    mandante, visitante = _time(1), _time(2)

    primeira = simular_partida(mandante, visitante, Pesos(), rng=random.Random(42))
    segunda = simular_partida(mandante, visitante, Pesos(), rng=random.Random(42))

    assert primeira == segunda


def test_sem_rng_usa_o_modulo_random():
    mandante, visitante = _time(1), _time(2)

    random.seed(7)
    primeira = simular_partida(mandante, visitante, Pesos())
    random.seed(7)
    segunda = simular_partida(mandante, visitante, Pesos())

    assert primeira == segunda


def test_sementes_diferentes_variam_o_resultado():
    mandante, visitante = _time(1), _time(2)

    resultados = {
        tuple(simular_partida(mandante, visitante, Pesos(), rng=random.Random(s)).gols)
        for s in range(30)
    }

    assert len(resultados) > 1


def test_times_iguais_e_pesos_padrao_parecem_futebol():
    resumo = _resumo(_time(1), _time(2), Pesos())

    assert 2.0 <= resumo["media_gols"] <= 3.2
    assert 0.40 <= resumo["mandante"] <= 0.55
    assert 0.20 <= resumo["empate"] <= 0.35


def test_pesos_zerados_e_times_iguais_sao_equilibrados():
    resumo = _resumo(_time(1), _time(2), Pesos(0, 0, 0, 0))

    assert abs(resumo["mandante"] - resumo["visitante"]) < 0.05


def test_mando_aumenta_a_vitoria_do_mandante_sem_exagero():
    sem_mando = _resumo(_time(1), _time(2), Pesos(mando=0))
    mando_maximo = _resumo(_time(1), _time(2), Pesos(mando=10))

    assert mando_maximo["mandante"] > sem_mando["mandante"]
    assert mando_maximo["mandante"] < 0.70


@pytest.mark.parametrize("fraco_em_casa", [False, True])
def test_limite_deixa_o_mais_fraco_vencer_as_vezes(fraco_em_casa):
    forte, fraco = _time(1, forca=100), _time(2, forca=0)
    pesos = Pesos(10, 10, 10, 10)

    if fraco_em_casa:
        vitorias_do_fraco = _resumo(fraco, forte, pesos)["mandante"]
    else:
        vitorias_do_fraco = _resumo(forte, fraco, pesos)["visitante"]

    assert vitorias_do_fraco >= 0.02


def test_forca_favorece_o_mais_forte():
    pesos = Pesos(forca=10, torcida=0, mando=0)

    resumo = _resumo(_time(1, forca=80), _time(2, forca=20), pesos)

    assert resumo["mandante"] > resumo["visitante"]


def test_vantagem_fica_dentro_do_limite():
    forte = _time(1, forca=100, financas=10**9, fas=10**9)
    fraco = _time(2, forca=0, financas=0, fas=0)

    assert calcular_vantagem(forte, fraco, Pesos(10, 10, 10, 10)) == LIMITE_VANTAGEM
    assert calcular_vantagem(fraco, forte, Pesos(10, 10, 0, 0)) == -LIMITE_VANTAGEM


def test_pesos_zerados_nao_dao_vantagem():
    forte, fraco = _time(1, forca=100, fas=500_000), _time(2, forca=0, fas=0)
    zerados = Pesos(0, 0, 0, 0)

    assert calcular_vantagem(forte, fraco, zerados) == 0
    assert gols_esperados(forte, fraco, zerados) == pytest.approx((1.3, 1.3))


def test_torcida_so_soma_para_o_mandante():
    com_torcida = _time(1, fas=200_000)
    sem_torcida = _time(2, fas=0)
    so_torcida = Pesos(forca=0, financas=0, torcida=10, mando=0)

    assert calcular_vantagem(com_torcida, sem_torcida, so_torcida) > 0
    # A torcida do visitante não conta; mandante sem torcida não ganha nada.
    assert calcular_vantagem(sem_torcida, com_torcida, so_torcida) == 0


@pytest.mark.parametrize(
    ("financas_m", "fas_m", "financas_v", "fas_v"),
    [
        (0, 0, 0, 0),
        (0, 100_000, 10_000_000, 0),
        (10_000_000, 0, 0, 100_000),
    ],
)
def test_financas_e_torcida_zeradas_nao_dividem_por_zero(financas_m, fas_m, financas_v, fas_v):
    mandante = _time(1, financas=financas_m, fas=fas_m)
    visitante = _time(2, financas=financas_v, fas=fas_v)

    partida = simular_partida(mandante, visitante, Pesos(10, 10, 10, 10), rng=random.Random(3))

    assert partida.gols_mandante >= 0
    assert partida.gols_visitante >= 0


def test_financas_dos_dois_zeradas_nao_contam():
    so_financas = Pesos(forca=0, financas=10, torcida=0, mando=0)

    assert calcular_vantagem(_time(1, financas=0), _time(2, financas=0), so_financas) == 0


def test_simular_partida_nao_altera_os_times():
    mandante, visitante = _time(1, forca=70), _time(2, forca=30)
    antes = (mandante.to_dict(), visitante.to_dict())

    simular_partida(mandante, visitante, Pesos(), rng=random.Random(5))

    assert (mandante.to_dict(), visitante.to_dict()) == antes
