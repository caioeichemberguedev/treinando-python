"""Testes do repositório da carreira (`dados/repositorios/carreira.py`)."""

import inspect
import re
import shutil
import sqlite3

import pytest

from dados.conexao import conectar
from dados.migrar import PASTA_MIGRACOES, migrar, versao_do_banco
from dados.repositorios import carreira as repo
from dados.repositorios.carreira import gravar_carreira, ler_carreira
from equipe import Equipe
from partida import Pesos


def _campos(time):
    return (time.id, time.nome, time.financas, time.fas, time.titulos, time.forca, time.cores)


def _time(id_time, nome, financas=1_000, fas=200, titulos=0, forca=50, cores=None):
    return Equipe(nome, financas, fas, titulos, forca, cores, id=id_time)


_CONTAGENS = {
    "times": "SELECT COUNT(*) FROM times",
    "carreira": "SELECT COUNT(*) FROM carreira",
    "classificados": "SELECT COUNT(*) FROM classificados",
}


def _contar(conn, tabela):
    return conn.execute(_CONTAGENS[tabela]).fetchone()[0]


def test_ida_e_volta_preserva_campos_e_ordem(conn):
    escolhido = _time(1, "São Paulo", 5_000, 300, 2, 80, ["#FF0000", "#FFFFFF", "#000000"])
    classificados = [
        _time(3, "Grêmio", 3_000, 100, 1, 70, ["#0000FF"]),
        _time(1, "São Paulo", 5_000, 300, 2, 80, ["#FF0000", "#FFFFFF", "#000000"]),
        _time(2, "D'Alessandro FC", 2_000, 50, 0, 40, None),
    ]
    gravar_carreira(conn, "Copa do Brasil", 2027, escolhido, classificados)

    lido = ler_carreira(conn)

    assert lido["campeonato"] == "Copa do Brasil"
    assert lido["temporada"] == 2027
    assert _campos(lido["time_escolhido"]) == _campos(escolhido)
    assert [t.id for t in lido["classificados"]] == [3, 1, 2]
    assert [_campos(t) for t in lido["classificados"]] == [_campos(t) for t in classificados]
    assert all(isinstance(t, Equipe) for t in lido["classificados"])


def test_classificados_none_e_cores_none_voltam_none(conn):
    gravar_carreira(conn, "Copa do Mundo 2026", 2026, _time(17, "Brasil", cores=None), None)

    lido = ler_carreira(conn)

    assert lido["classificados"] is None
    assert lido["time_escolhido"].cores is None
    assert conn.execute("SELECT chaveamento_sorteado FROM carreira").fetchone()[0] == 0


def test_lista_vazia_de_classificados_volta_lista_vazia(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [])

    assert ler_carreira(conn)["classificados"] == []


def test_escolhido_eliminado_volta_com_o_proprio_retrato(conn):
    escolhido = _time(1, "São Paulo", financas=777, fas=11)
    gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [_time(2, "Santos"), _time(3, "Grêmio")])

    lido = ler_carreira(conn)

    assert _campos(lido["time_escolhido"]) == _campos(escolhido)
    assert [t.id for t in lido["classificados"]] == [2, 3]


def test_escolhido_classificado_vale_o_retrato_do_classificado(conn):
    escolhido = _time(1, "São Paulo", financas=1_000)
    classificado = _time(1, "São Paulo", financas=9_999)
    gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [_time(2, "Santos"), classificado])

    lido = ler_carreira(conn)
    escolhido_lido = lido["time_escolhido"]
    classificado_lido = lido["classificados"][1]

    assert escolhido_lido.financas == 9_999
    assert classificado_lido.financas == 9_999
    assert escolhido_lido is not classificado_lido
    assert escolhido_lido == classificado_lido
    assert _contar(conn, "times") == 2


def test_gravar_de_novo_com_menos_classificados_nao_deixa_sobra(conn):
    gravar_carreira(
        conn, "Copa do Brasil", 2026, _time(1, "São Paulo"),
        [_time(i, f"Time {i}") for i in range(1, 9)],
    )
    gravar_carreira(
        conn, "Copa do Brasil", 2026, _time(1, "São Paulo"),
        [_time(5, "Time 5"), _time(1, "São Paulo")],
    )

    assert _contar(conn, "carreira") == 1
    assert _contar(conn, "classificados") == 2
    assert _contar(conn, "times") == 2
    ids_times = [linha[0] for linha in conn.execute("SELECT id FROM times ORDER BY id")]
    assert ids_times == [1, 5]
    assert [t.id for t in ler_carreira(conn)["classificados"]] == [5, 1]


def test_sem_linha_de_carreira_devolve_none(conn):
    assert ler_carreira(conn) is None


def test_time_sem_id_levanta_value_error_e_nao_grava_nada(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [_time(2, "Santos")])
    conn.commit()

    with pytest.raises(ValueError, match="Time sem id não pode ser salvo na carreira: Sem Id"):
        with conn:
            gravar_carreira(conn, "Copa do Mundo 2026", 2030, _time(1, "São Paulo"), [Equipe("Sem Id")])

    lido = ler_carreira(conn)
    assert lido["campeonato"] == "Copa do Brasil"
    assert lido["temporada"] == 2026
    assert [t.id for t in lido["classificados"]] == [2]


def test_escolhido_sem_id_levanta_value_error(conn):
    with pytest.raises(ValueError):
        with conn:
            gravar_carreira(conn, "Copa do Brasil", 2026, Equipe("Sem Id"), None)

    assert ler_carreira(conn) is None
    assert _contar(conn, "times") == 0


def test_erro_no_meio_da_gravacao_faz_rollback_dentro_de_with_conn(conn):
    with conn:
        gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [_time(2, "Santos")])

    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            # forca 101 viola o CHECK depois dos DELETEs.
            gravar_carreira(conn, "Copa do Brasil", 2027, _time(1, "São Paulo", forca=101), None)

    lido = ler_carreira(conn)
    assert lido["temporada"] == 2026
    assert [t.id for t in lido["classificados"]] == [2]


def test_repositorio_nao_faz_commit(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None)

    assert conn.in_transaction
    conn.rollback()
    assert ler_carreira(conn) is None


def test_codigo_sem_select_asterisco_nem_sql_montado_com_valor():
    fonte = inspect.getsource(repo)

    assert "SELECT *" not in fonte.upper()
    assert not re.search(r'f"[^"]*(SELECT|INSERT|DELETE|UPDATE)', fonte, re.IGNORECASE)
    assert not re.search(r'(SELECT|INSERT|DELETE|UPDATE)[^"]*"\s*(%|\+)', fonte, re.IGNORECASE)


def test_mesmo_objeto_como_escolhido_e_classificado_volta_em_objetos_separados(conn):
    sao_paulo = _time(1, "São Paulo", financas=4_321)
    gravar_carreira(conn, "Copa do Brasil", 2026, sao_paulo, [sao_paulo, _time(2, "Santos")])

    lido = ler_carreira(conn)

    assert lido["time_escolhido"] is not lido["classificados"][0]
    assert lido["time_escolhido"] == lido["classificados"][0]
    assert lido["time_escolhido"].financas == 4_321
    assert _contar(conn, "times") == 2


def test_valores_nos_limites_zero_e_cem_e_lista_de_cores_vazia(conn):
    escolhido = _time(1, "São Paulo", financas=0, fas=0, titulos=0, forca=0, cores=[])
    classificado = _time(2, "Santos", forca=100, cores=["#000000", "#111111", "#222222", "#333333"])
    gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [classificado])

    lido = ler_carreira(conn)

    assert _campos(lido["time_escolhido"]) == _campos(escolhido)
    assert _campos(lido["classificados"][0]) == _campos(classificado)


def test_valor_negativo_levanta_integrity_error_e_preserva_save_anterior(conn):
    with conn:
        gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None)

    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            gravar_carreira(conn, "Copa do Brasil", 2027, _time(1, "São Paulo"), [_time(2, "Santos", fas=-1)])

    lido = ler_carreira(conn)
    assert lido["temporada"] == 2026
    assert lido["classificados"] is None


def test_classificado_repetido_levanta_integrity_error_e_preserva_save_anterior(conn):
    with conn:
        gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [_time(2, "Santos")])

    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            gravar_carreira(
                conn, "Copa do Brasil", 2027, _time(1, "São Paulo"),
                [_time(3, "Grêmio"), _time(3, "Grêmio")],
            )

    lido = ler_carreira(conn)
    assert lido["temporada"] == 2026
    assert [t.id for t in lido["classificados"]] == [2]


def test_sem_id_no_meio_dos_classificados_nao_executa_sql(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [_time(2, "Santos")])

    with pytest.raises(ValueError):
        gravar_carreira(conn, "Copa do Brasil", 2027, _time(1, "São Paulo"), [_time(3, "Grêmio"), Equipe("X")])

    # Sem rollback: se algum DELETE tivesse rodado, a carreira já teria sumido.
    lido = ler_carreira(conn)
    assert lido["temporada"] == 2026
    assert [t.id for t in lido["classificados"]] == [2]


# --- pesos da carreira (E-023-T5) ------------------------------------------

def _pesos_gravados(conn):
    linha = conn.execute(
        "SELECT peso_forca, peso_financas, peso_torcida, peso_mando FROM carreira"
    ).fetchone()
    return tuple(linha)


def test_pesos_fazem_ida_e_volta(conn):
    pesos = Pesos(forca=8, financas=0, torcida=3, mando=10)
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None, pesos)

    lido = ler_carreira(conn)

    assert lido["pesos"] == pesos
    assert isinstance(lido["pesos"], Pesos)
    assert _pesos_gravados(conn) == (8, 0, 3, 10)


def test_sem_pesos_grava_o_padrao_equilibrado(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None)

    assert ler_carreira(conn)["pesos"] == Pesos()
    assert _pesos_gravados(conn) == (5, 5, 5, 5)


def test_regravar_troca_os_pesos(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None, Pesos(mando=0))
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None, Pesos(forca=10))

    assert ler_carreira(conn)["pesos"] == Pesos(forca=10)
    assert _contar(conn, "carreira") == 1


def test_banco_sem_migracao_003_le_pesos_padrao(tmp_path):
    pasta = tmp_path / "migracoes_v2"
    pasta.mkdir()
    for nome in ("001_inicial.sql", "002_fases_em_andamento.sql"):
        shutil.copy(PASTA_MIGRACOES / nome, pasta / nome)
    banco = conectar(":memory:")
    try:
        migrar(banco, pasta)
        assert versao_do_banco(banco) == 2
        gravar_carreira(banco, "Copa do Brasil", 2026, _time(1, "São Paulo"), None)

        assert ler_carreira(banco)["pesos"] == Pesos()
    finally:
        banco.close()


# --- elenco inteiro da carreira (E-024-T3) ----------------------------------

def _elenco_variado(total=16):
    """Times com todos os valores diferentes entre si, fora da ordem de id."""
    return [
        _time(i, f"Time {i}", financas=i * 1_000, fas=i * 10, titulos=i, forca=50 + i, cores=[f"#0000{i:02X}"])
        for i in range(total, 0, -1)
    ]


@pytest.mark.parametrize("quantos_vivos", [None, 4])
def test_elenco_inteiro_faz_ida_e_volta(conn, quantos_vivos):
    elenco = _elenco_variado()
    classificados = None if quantos_vivos is None else elenco[:quantos_vivos]
    gravar_carreira(conn, "Copa do Brasil", 2027, elenco[-1], classificados, elenco=elenco)

    lido = ler_carreira(conn)

    assert [_campos(t) for t in lido["elenco"]] == [_campos(t) for t in reversed(elenco)]
    assert _campos(lido["time_escolhido"]) == _campos(elenco[-1])
    if classificados is None:
        assert lido["classificados"] is None
    else:
        assert [_campos(t) for t in lido["classificados"]] == [_campos(t) for t in classificados]


def test_regravar_com_elenco_atualiza_sem_duplicar(conn):
    elenco = _elenco_variado()
    gravar_carreira(conn, "Copa do Brasil", 2026, elenco[0], elenco, elenco=elenco)
    elenco[5].forca = 99
    gravar_carreira(conn, "Copa do Brasil", 2026, elenco[0], elenco[:8], elenco=elenco)

    assert _contar(conn, "times") == 16
    assert _contar(conn, "classificados") == 8
    forcas = {t.id: t.forca for t in ler_carreira(conn)["elenco"]}
    assert forcas == {t.id: t.forca for t in elenco}


def test_time_repetido_vale_classificado_depois_escolhido_depois_elenco(conn):
    elenco = [_time(i, f"Time {i}", financas=1) for i in (1, 2, 3)]
    escolhido = _time(1, "Time 1", financas=20)
    gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [_time(2, "Time 2", financas=300)], elenco=elenco)
    assert [t.financas for t in ler_carreira(conn)["elenco"]] == [20, 300, 1]

    gravar_carreira(conn, "Copa do Brasil", 2026, escolhido, [_time(1, "Time 1", financas=300)], elenco=elenco)
    assert [t.financas for t in ler_carreira(conn)["elenco"]] == [300, 1, 1]


def test_sem_elenco_grava_so_escolhido_e_classificados(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), [_time(3, "Grêmio"), _time(2, "Santos")])

    assert [t.id for t in ler_carreira(conn)["elenco"]] == [1, 2, 3]


def test_elenco_com_time_sem_id_nao_executa_sql(conn):
    gravar_carreira(conn, "Copa do Brasil", 2026, _time(1, "São Paulo"), None)

    with pytest.raises(ValueError, match="Sem Id"):
        gravar_carreira(conn, "Copa do Brasil", 2027, _time(1, "São Paulo"), None, elenco=[Equipe("Sem Id")])

    assert ler_carreira(conn)["temporada"] == 2026
