"""Testes de `dados.repositorios.fase_parcial` (E-023-T20): a fase em jogo
salva depois do jogo de ida do jogador (ou da volta empatada)."""

import copy
import inspect
import re
import sqlite3

import pytest

from dados.repositorios import fase_parcial as repo_fase_parcial
from dados.repositorios.fase_parcial import gravar_fase_parcial, ler_fase_parcial
from dados.repositorios.historico import gravar_fases_em_andamento, ler_fases_em_andamento

# Quartas com 4 confrontos: 3 dos bots decididos (um nos pênaltis) e o do
# jogador (1 x 2) pendente.
SO_A_IDA = {
    "nome_fase": "Quartas de final - Copa do Brasil",
    "confrontos": [
        [3, 4, 3, 3, 1],
        [5, 6, 6, 2, 2],
        [7, 8, 8, 0, 2],
    ],
    "detalhes": [
        {"jogos": [[3, 4, 2, 0], [4, 3, 1, 1]], "penaltis": None},
        {"jogos": [[5, 6, 1, 1], [6, 5, 1, 1]], "penaltis": [3, 4]},
        {"jogos": [[7, 8, 0, 1], [8, 7, 1, 0]], "penaltis": None},
    ],
    "pendente": {"id_a": 1, "id_b": 2, "ida": [2, 1], "volta": None},
}

# Final (2 times): nenhum bot, volta jogada e empatada no agregado.
FINAL_VOLTA_EMPATADA = {
    "nome_fase": "Final - Copa do Brasil",
    "confrontos": [],
    "detalhes": [],
    "pendente": {"id_a": 2, "id_b": 1, "ida": [1, 0], "volta": [0, 1]},
}


def _contar(conn, tabela):
    # `tabela` é sempre um nome fixo do próprio teste, nunca valor de fora.
    return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


def test_banco_sem_fase_parcial_le_none(conn):
    assert ler_fase_parcial(conn) is None


@pytest.mark.parametrize("fase", [SO_A_IDA, FINAL_VOLTA_EMPATADA], ids=["so_a_ida", "volta_empatada"])
def test_ida_e_volta_devolve_exatamente_a_mesma_fase(conn, fase):
    gravar_fase_parcial(conn, fase)

    lida = ler_fase_parcial(conn)

    assert lida == fase
    assert type(lida["confrontos"]) is list
    assert all(type(confronto) is list for confronto in lida["confrontos"])
    assert type(lida["pendente"]["ida"]) is list


def test_ida_mais_volta_empatada_com_bots(conn):
    fase = copy.deepcopy(SO_A_IDA)
    fase["pendente"]["volta"] = [1, 2]

    gravar_fase_parcial(conn, fase)

    assert ler_fase_parcial(conn) == fase


def test_bots_com_e_sem_penaltis_voltam_como_gravados(conn):
    gravar_fase_parcial(conn, SO_A_IDA)

    detalhes = ler_fase_parcial(conn)["detalhes"]

    assert [detalhe["penaltis"] for detalhe in detalhes] == [None, [3, 4], None]
    assert _contar(conn, "partidas_fase_parcial") == 6


def test_fase_de_2_times_sem_bots_nao_grava_confrontos(conn):
    gravar_fase_parcial(conn, FINAL_VOLTA_EMPATADA)

    assert _contar(conn, "fase_parcial") == 1
    assert _contar(conn, "confrontos_fase_parcial") == 0
    lida = ler_fase_parcial(conn)
    assert lida["confrontos"] == [] and lida["detalhes"] == []


def test_none_apaga_a_fase_anterior_com_cascata(conn):
    gravar_fase_parcial(conn, SO_A_IDA)

    gravar_fase_parcial(conn, None)

    assert ler_fase_parcial(conn) is None
    for tabela in ("fase_parcial", "confrontos_fase_parcial", "partidas_fase_parcial"):
        assert _contar(conn, tabela) == 0


def test_regravar_substitui_sem_duplicar(conn):
    gravar_fase_parcial(conn, SO_A_IDA)
    gravar_fase_parcial(conn, SO_A_IDA)
    gravar_fase_parcial(conn, FINAL_VOLTA_EMPATADA)

    assert ler_fase_parcial(conn) == FINAL_VOLTA_EMPATADA
    assert _contar(conn, "fase_parcial") == 1
    assert _contar(conn, "confrontos_fase_parcial") == 0
    assert _contar(conn, "partidas_fase_parcial") == 0


def test_detalhes_desalinhados_levanta_value_error(conn):
    fase = copy.deepcopy(SO_A_IDA)
    fase["detalhes"].pop()

    with pytest.raises(ValueError, match="mesmo tamanho"):
        gravar_fase_parcial(conn, fase)


def test_volta_com_gol_negativo_falha_e_mantem_anterior(conn):
    with conn:
        gravar_fase_parcial(conn, SO_A_IDA)
    fase = copy.deepcopy(SO_A_IDA)
    fase["pendente"]["volta"] = [-1, 0]

    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            gravar_fase_parcial(conn, fase)

    assert ler_fase_parcial(conn) == SO_A_IDA


def test_ids_de_time_desconhecidos_sao_aceitos_sem_fk(conn):
    """Como no histórico: a identidade vem do catálogo, sem FK para `times`."""
    fase = copy.deepcopy(FINAL_VOLTA_EMPATADA)
    fase["pendente"].update(id_a=9001, id_b=9002)

    gravar_fase_parcial(conn, fase)

    assert ler_fase_parcial(conn) == fase


def test_independente_das_fases_em_andamento(conn):
    fases = [{"nome_fase": "Oitavas de final - Copa do Brasil",
              "confrontos": [[1, 9, 1, 3, 2]]}]
    gravar_fases_em_andamento(conn, fases)

    gravar_fase_parcial(conn, SO_A_IDA)
    gravar_fase_parcial(conn, None)

    assert ler_fases_em_andamento(conn) == fases


def test_gravar_nao_altera_a_fase_recebida(conn):
    fase = copy.deepcopy(SO_A_IDA)

    gravar_fase_parcial(conn, fase)

    assert fase == SO_A_IDA


def test_gravar_nao_faz_commit(conn):
    gravar_fase_parcial(conn, SO_A_IDA)

    assert conn.in_transaction
    conn.rollback()
    assert ler_fase_parcial(conn) is None


def test_ler_nao_abre_transacao(conn):
    with conn:
        gravar_fase_parcial(conn, SO_A_IDA)

    ler_fase_parcial(conn)

    assert not conn.in_transaction


def test_codigo_sem_select_asterisco_nem_sql_montado_com_valor():
    codigo = inspect.getsource(repo_fase_parcial)

    assert not re.search(r"SELECT\s+\*", codigo, re.IGNORECASE)
    assert not re.search(r"\bf[\"']", codigo)
    assert not re.search(r"[\"']\s*%\s*\(", codigo)
    assert "commit" not in codigo.replace("não fazem commit", "")
