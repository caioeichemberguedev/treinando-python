"""Testes da migração 003 — pesos, partidas, pênaltis e fase parcial (E-023-T2)."""

import shutil
import sqlite3

import pytest

from dados.conexao import conectar
from dados.migrar import PASTA_MIGRACOES, migrar, versao_atual, versao_do_banco
from dados.repositorios.carreira import gravar_carreira, ler_carreira
from dados.repositorios.historico import (
    gravar_fases_em_andamento,
    gravar_historico,
    ler_fases_em_andamento,
    ler_historico,
)
from equipe import Equipe

ARQUIVO_003 = PASTA_MIGRACOES / "003_partidas_e_pesos.sql"

TABELAS_NOVAS = {
    "partidas", "partidas_em_andamento", "fase_parcial",
    "confrontos_fase_parcial", "partidas_fase_parcial",
}

TABELAS_V3 = {
    "times", "carreira", "classificados", "temporadas", "fases", "confrontos",
    "fases_em_andamento", "confrontos_em_andamento", *TABELAS_NOVAS,
}

PESOS = ("peso_forca", "peso_financas", "peso_torcida", "peso_mando")

HISTORICO = [{
    "temporada": 2026,
    "campeao": 1,
    "fases": [
        {"nome_fase": "Semifinal - Copa do Brasil",
         "confrontos": [[1, 2, 1, 4, 2], [3, 4, 4, 3, 5]]},
        {"nome_fase": "Final - Copa do Brasil",
         "confrontos": [[1, 4, 1, 5, 4]]},
    ],
}]

FASES_EM_ANDAMENTO = [
    {"nome_fase": "Quartas de final - Copa do Brasil",
     "confrontos": [[1, 2, 1, 5, 3], [3, 4, 3, 4, 2]]},
]


def _tabelas(conn):
    return {
        linha[0] for linha in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _colunas(conn, tabela):
    # `tabela` é sempre um nome fixo do próprio teste, nunca valor de fora.
    return [linha["name"] for linha in conn.execute(f"PRAGMA table_info({tabela})")]


def _contar(conn, tabela):
    # `tabela` é sempre um nome fixo do próprio teste, nunca valor de fora.
    return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


@pytest.fixture
def pasta_ate_002(tmp_path):
    """Pasta só com a 001 e a 002 reais — monta um banco na versão 2."""
    pasta = tmp_path / "migracoes_v2"
    pasta.mkdir()
    for nome in ("001_inicial.sql", "002_fases_em_andamento.sql"):
        shutil.copy(PASTA_MIGRACOES / nome, pasta / nome)
    return pasta


@pytest.fixture
def banco():
    conn = conectar(":memory:")
    yield conn
    conn.close()


@pytest.fixture
def com_carreira(conn):
    """Banco migrado com uma carreira gravada (a linha única de carreira)."""
    escolhido = Equipe("Time 1", 100, 50, 0, forca=70, id=1)
    with conn:
        gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [escolhido])
    return conn


def _inserir_confronto_historico(conn):
    """Cria temporada → fase → confronto do histórico e devolve o id do confronto."""
    temporada_id = conn.execute(
        "INSERT INTO temporadas (ano, campeao_id) VALUES (?, ?)", (2026, 1)
    ).lastrowid
    fase_id = conn.execute(
        "INSERT INTO fases (temporada_id, ordem, nome) VALUES (?, ?, ?)",
        (temporada_id, 1, "Final"),
    ).lastrowid
    return conn.execute(
        "INSERT INTO confrontos (fase_id, ordem, time_a_id, time_b_id, "
        "vencedor_id, gols_a, gols_b) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (fase_id, 1, 1, 2, 1, 3, 2),
    ).lastrowid


def _inserir_confronto_em_andamento(conn):
    fase_id = conn.execute(
        "INSERT INTO fases_em_andamento (ordem, nome) VALUES (?, ?)",
        (1, "Oitavas de final"),
    ).lastrowid
    return conn.execute(
        "INSERT INTO confrontos_em_andamento (fase_id, ordem, time_a_id, "
        "time_b_id, vencedor_id, gols_a, gols_b) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (fase_id, 1, 1, 2, 1, 3, 2),
    ).lastrowid


def _inserir_confronto_fase_parcial(conn, *, ordem=1, penaltis_a=None,
                                    penaltis_b=None, vencedor=1):
    return conn.execute(
        "INSERT INTO confrontos_fase_parcial (ordem, time_a_id, time_b_id, "
        "vencedor_id, gols_a, gols_b, penaltis_a, penaltis_b) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (ordem, 1, 2, vencedor, 2, 2, penaltis_a, penaltis_b),
    ).lastrowid


def _inserir_partida(conn, tabela, confronto_id, *, ordem=1, mandante=1,
                     visitante=2, gols_mandante=2, gols_visitante=1):
    # `tabela` é sempre um nome fixo do próprio teste, nunca valor de fora.
    conn.execute(
        f"INSERT INTO {tabela} (confronto_id, ordem, mandante_id, visitante_id, "
        "gols_mandante, gols_visitante) VALUES (?, ?, ?, ?, ?, ?)",
        (confronto_id, ordem, mandante, visitante, gols_mandante, gols_visitante),
    )


def _inserir_fase_parcial(conn, *, id_linha=1, time_a=1, time_b=2, gols_ida_a=1,
                          gols_ida_b=0, gols_volta_a=None, gols_volta_b=None):
    conn.execute(
        "INSERT INTO fase_parcial (id, nome, time_a_id, time_b_id, gols_ida_a, "
        "gols_ida_b, gols_volta_a, gols_volta_b) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (id_linha, "Quartas de final", time_a, time_b, gols_ida_a, gols_ida_b,
         gols_volta_a, gols_volta_b),
    )


# Tabelas de partidas e a função que cria o confronto "dono" de cada uma.
TABELAS_DE_PARTIDAS = [
    ("partidas", _inserir_confronto_historico),
    ("partidas_em_andamento", _inserir_confronto_em_andamento),
    ("partidas_fase_parcial", _inserir_confronto_fase_parcial),
]


# --- estrutura ---------------------------------------------------------------

def test_banco_novo_migra_ate_a_3_com_todas_as_tabelas(banco):
    migrar(banco)

    assert versao_atual() == 3
    assert versao_do_banco(banco) == 3
    assert _tabelas(banco) == TABELAS_V3


def test_carreira_ganha_as_quatro_colunas_de_peso(conn):
    assert _colunas(conn, "carreira")[-4:] == list(PESOS)


@pytest.mark.parametrize("tabela", [
    "confrontos", "confrontos_em_andamento", "confrontos_fase_parcial",
])
def test_confrontos_ganham_os_penaltis(conn, tabela):
    assert _colunas(conn, tabela)[-2:] == ["penaltis_a", "penaltis_b"]


def test_cria_os_indices_das_partidas(conn):
    indices = {
        linha[0] for linha in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name LIKE 'partidas%' AND name NOT LIKE 'sqlite_%'"
        )
    }
    assert indices == {
        "idx_partidas_confronto",
        "idx_partidas_em_andamento_confronto",
        "idx_partidas_fase_parcial_confronto",
    }


def test_arquivo_nao_controla_transacao_nem_versao():
    texto = ARQUIVO_003.read_text(encoding="utf-8").upper()
    for proibido in ("BEGIN", "COMMIT", "USER_VERSION"):
        assert proibido not in texto


# --- banco v2 migrando para v3 -----------------------------------------------

def test_banco_v2_com_carreira_e_historico_migra_sem_perder_nada(banco, pasta_ate_002):
    migrar(banco, pasta_ate_002)
    assert versao_do_banco(banco) == 2
    escolhido = Equipe("Time 1", 100, 50, 0, forca=70, cores=["#FF0000"], id=1)
    outros = [Equipe(f"Time {i}", 80, 40, 1, forca=60, id=i) for i in (2, 3, 4)]
    with banco:
        gravar_carreira(banco, "Copa do Brasil", 2027, escolhido,
                        [escolhido, *outros])
        gravar_historico(banco, HISTORICO)
        gravar_fases_em_andamento(banco, FASES_EM_ANDAMENTO)
    contagens_antes = {
        tabela: _contar(banco, tabela)
        for tabela in _tabelas(banco)
    }
    carreira_antes = ler_carreira(banco)

    migrar(banco)

    assert versao_do_banco(banco) == 3
    assert _tabelas(banco) == TABELAS_V3
    for tabela, quantidade in contagens_antes.items():
        assert _contar(banco, tabela) == quantidade, tabela
    for tabela in TABELAS_NOVAS:
        assert _contar(banco, tabela) == 0, tabela
    assert ler_historico(banco) == HISTORICO
    assert ler_fases_em_andamento(banco) == FASES_EM_ANDAMENTO
    carreira_depois = ler_carreira(banco)
    assert carreira_depois["temporada"] == carreira_antes["temporada"]
    assert carreira_depois["time_escolhido"].to_dict() == escolhido.to_dict()
    assert [t.to_dict() for t in carreira_depois["classificados"]] == [
        t.to_dict() for t in carreira_antes["classificados"]
    ]
    pesos = banco.execute(
        "SELECT peso_forca, peso_financas, peso_torcida, peso_mando FROM carreira"
    ).fetchone()
    assert tuple(pesos) == (5, 5, 5, 5)
    penaltis = banco.execute(
        "SELECT penaltis_a, penaltis_b FROM confrontos "
        "UNION ALL SELECT penaltis_a, penaltis_b FROM confrontos_em_andamento"
    ).fetchall()
    assert len(penaltis) == 5
    assert all(tuple(linha) == (None, None) for linha in penaltis)


# --- pesos -------------------------------------------------------------------

@pytest.mark.parametrize("coluna", PESOS)
@pytest.mark.parametrize("valor", [0, 10])
def test_peso_nos_limites_e_aceito(com_carreira, coluna, valor):
    # `coluna` vem só de PESOS, nomes fixos do próprio teste.
    com_carreira.execute(f"UPDATE carreira SET {coluna} = ?", (valor,))

    assert com_carreira.execute(f"SELECT {coluna} FROM carreira").fetchone()[0] == valor


@pytest.mark.parametrize("coluna", PESOS)
@pytest.mark.parametrize("valor", [11, -1, None])
def test_peso_fora_de_0_a_10_ou_nulo_da_integrity_error(com_carreira, coluna, valor):
    with pytest.raises(sqlite3.IntegrityError):
        # `coluna` vem só de PESOS, nomes fixos do próprio teste.
        com_carreira.execute(f"UPDATE carreira SET {coluna} = ?", (valor,))


# --- partidas (as 3 tabelas) -------------------------------------------------

@pytest.mark.parametrize("tabela, criar_confronto", TABELAS_DE_PARTIDAS)
def test_aceita_ida_e_volta_validas(conn, tabela, criar_confronto):
    confronto_id = criar_confronto(conn)
    _inserir_partida(conn, tabela, confronto_id, ordem=1, mandante=1, visitante=2)
    _inserir_partida(conn, tabela, confronto_id, ordem=2, mandante=2, visitante=1,
                     gols_mandante=0, gols_visitante=0)

    assert _contar(conn, tabela) == 2


@pytest.mark.parametrize("tabela, criar_confronto", TABELAS_DE_PARTIDAS)
@pytest.mark.parametrize("campos", [
    {"gols_mandante": -1},        # gols negativos
    {"gols_visitante": -1},
    {"ordem": 3},                 # só existem ida (1) e volta (2)
    {"ordem": 0},
    {"visitante": 1},             # mandante = visitante
    {"mandante": None},
])
def test_partida_invalida_da_integrity_error(conn, tabela, criar_confronto, campos):
    confronto_id = criar_confronto(conn)

    with pytest.raises(sqlite3.IntegrityError):
        _inserir_partida(conn, tabela, confronto_id, **campos)


@pytest.mark.parametrize("tabela, criar_confronto", TABELAS_DE_PARTIDAS)
def test_ordem_repetida_no_mesmo_confronto_da_integrity_error(conn, tabela, criar_confronto):
    confronto_id = criar_confronto(conn)
    _inserir_partida(conn, tabela, confronto_id, ordem=1)

    with pytest.raises(sqlite3.IntegrityError):
        _inserir_partida(conn, tabela, confronto_id, ordem=1, mandante=2, visitante=1)


@pytest.mark.parametrize("tabela, _", TABELAS_DE_PARTIDAS)
def test_partida_de_confronto_inexistente_da_integrity_error(conn, tabela, _):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_partida(conn, tabela, 999)


@pytest.mark.parametrize("tabela, criar_confronto, tabela_confronto", [
    ("partidas", _inserir_confronto_historico, "confrontos"),
    ("partidas_em_andamento", _inserir_confronto_em_andamento,
     "confrontos_em_andamento"),
    ("partidas_fase_parcial", _inserir_confronto_fase_parcial,
     "confrontos_fase_parcial"),
])
def test_apagar_confronto_apaga_as_partidas_em_cascata(
        conn, tabela, criar_confronto, tabela_confronto):
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    confronto_id = criar_confronto(conn)
    _inserir_partida(conn, tabela, confronto_id, ordem=1)
    _inserir_partida(conn, tabela, confronto_id, ordem=2, mandante=2, visitante=1)

    # `tabela_confronto` é nome fixo do próprio teste.
    conn.execute(f"DELETE FROM {tabela_confronto} WHERE id = ?", (confronto_id,))

    assert _contar(conn, tabela) == 0


def test_apagar_temporada_apaga_as_partidas_em_cascata(conn):
    confronto_id = _inserir_confronto_historico(conn)
    _inserir_partida(conn, "partidas", confronto_id)

    conn.execute("DELETE FROM temporadas")

    assert _contar(conn, "confrontos") == 0
    assert _contar(conn, "partidas") == 0


# --- pênaltis nos confrontos -------------------------------------------------

@pytest.mark.parametrize("tabela", ["confrontos", "confrontos_em_andamento"])
def test_penaltis_validos_sao_aceitos(conn, tabela):
    criar = (_inserir_confronto_historico if tabela == "confrontos"
             else _inserir_confronto_em_andamento)
    confronto_id = criar(conn)

    # `tabela` é nome fixo do próprio teste.
    conn.execute(
        f"UPDATE {tabela} SET penaltis_a = ?, penaltis_b = ? WHERE id = ?",
        (4, 3, confronto_id),
    )

    assert tuple(conn.execute(
        f"SELECT penaltis_a, penaltis_b FROM {tabela} WHERE id = ?",
        (confronto_id,),
    ).fetchone()) == (4, 3)


@pytest.mark.parametrize("tabela", ["confrontos", "confrontos_em_andamento"])
@pytest.mark.parametrize("coluna", ["penaltis_a", "penaltis_b"])
def test_penalti_negativo_da_integrity_error(conn, tabela, coluna):
    criar = (_inserir_confronto_historico if tabela == "confrontos"
             else _inserir_confronto_em_andamento)
    confronto_id = criar(conn)

    with pytest.raises(sqlite3.IntegrityError):
        # `tabela`/`coluna` são nomes fixos do próprio teste.
        conn.execute(f"UPDATE {tabela} SET {coluna} = ? WHERE id = ?",
                     (-1, confronto_id))


@pytest.mark.parametrize("campos", [
    {"penaltis_a": -1, "penaltis_b": 3},
    {"penaltis_a": 4, "penaltis_b": -1},
])
def test_penalti_negativo_na_fase_parcial_da_integrity_error(conn, campos):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_confronto_fase_parcial(conn, **campos)


# --- confrontos da fase parcial ----------------------------------------------

def test_confronto_da_fase_parcial_valido_com_e_sem_penaltis(conn):
    _inserir_confronto_fase_parcial(conn, ordem=1)
    _inserir_confronto_fase_parcial(conn, ordem=2, penaltis_a=5, penaltis_b=4)

    assert _contar(conn, "confrontos_fase_parcial") == 2


def test_confronto_da_fase_parcial_com_vencedor_fora_do_par_da_integrity_error(conn):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_confronto_fase_parcial(conn, vencedor=9)


def test_ordem_repetida_na_fase_parcial_da_integrity_error(conn):
    _inserir_confronto_fase_parcial(conn, ordem=1)

    with pytest.raises(sqlite3.IntegrityError):
        _inserir_confronto_fase_parcial(conn, ordem=1)


# --- fase parcial (linha única) ----------------------------------------------

def test_fase_parcial_aceita_a_linha_1_so_com_a_ida(conn):
    _inserir_fase_parcial(conn)

    linha = conn.execute(
        "SELECT gols_volta_a, gols_volta_b FROM fase_parcial WHERE id = 1"
    ).fetchone()
    assert tuple(linha) == (None, None)


def test_fase_parcial_aceita_a_volta_com_os_dois_gols(conn):
    _inserir_fase_parcial(conn, gols_volta_a=0, gols_volta_b=1)

    assert _contar(conn, "fase_parcial") == 1


@pytest.mark.parametrize("id_linha", [2, 0])
def test_fase_parcial_recusa_id_diferente_de_1(conn, id_linha):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_fase_parcial(conn, id_linha=id_linha)


def test_fase_parcial_recusa_segunda_linha(conn):
    _inserir_fase_parcial(conn)

    with pytest.raises(sqlite3.IntegrityError):
        _inserir_fase_parcial(conn)


@pytest.mark.parametrize("campos", [
    {"gols_volta_a": 1},                       # volta com só um dos gols
    {"gols_volta_b": 2},
    {"gols_ida_a": -1},                        # gols negativos
    {"gols_ida_b": -1},
    {"gols_volta_a": -1, "gols_volta_b": 0},
    {"gols_volta_a": 0, "gols_volta_b": -1},
    {"gols_ida_a": None},                      # a ida é obrigatória
    {"time_b": 1},                             # time contra si mesmo
])
def test_fase_parcial_invalida_da_integrity_error(conn, campos):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir_fase_parcial(conn, **campos)


def test_fase_parcial_sem_nome_da_integrity_error(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO fase_parcial (id, nome, time_a_id, time_b_id, "
            "gols_ida_a, gols_ida_b) VALUES (?, ?, ?, ?, ?, ?)",
            (1, None, 1, 2, 0, 0),
        )
