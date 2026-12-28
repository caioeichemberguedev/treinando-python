"""Ponta a ponta e robustez do save em SQLite (E-013-T6).

Temporadas jogadas pelo terminal (`menu.rodar_temporada` com `input`
simulado) gravando no `.db`, e duas conexões no mesmo arquivo ao mesmo
tempo (terminal + web). O cenário web (listar/carregar/excluir uma carreira
criada pelo terminal) está em `tests/web/test_saves_sqlite_integracao.py`.

Tudo em `tmp_path` (DIR_SAVES/ARQUIVO_EQUIPES via monkeypatch): o `saves/`
real e o `equipes.json` real nunca são tocados.
"""

import os
import shutil
import sqlite3

import pytest

import catalogo
from campeonato import completar_elenco
from dados import conexao
import menu
import persistencia
from dados.conexao import abrir
from dados.migrar import PASTA_MIGRACOES, migrar, versao_atual, versao_do_banco
from dados.repositorios.carreira import gravar_carreira
from equipe import Equipe
from partida import Pesos

CAMPEONATO = "Copa do Brasil"  # 16 times: oitavas, quartas, semi e final


@pytest.fixture(autouse=True)
def ambiente_isolado(tmp_path, monkeypatch):
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(tmp_path / "equipes.json"))
    monkeypatch.setattr(persistencia, "DIR_SAVES", str(tmp_path / "saves"))
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    persistencia.restaurar_equipes_padrao()  # grava no equipes.json de teste


@pytest.fixture
def times():
    return persistencia.carregar_equipes()[CAMPEONATO]


def _ids(equipes):
    return [equipe.id for equipe in equipes]


def _espionar_salvar_jogo(monkeypatch):
    """Envolve o `salvar_jogo` real usado pelo menu e guarda os argumentos
    de cada chamada (os classificados como lista de ids, no momento da
    chamada, e as fases da temporada em andamento, E-014).
    """
    chamadas = []
    salvar_real = persistencia.salvar_jogo

    def salvar_e_registrar(
        nome_save, campeonato, time_escolhido, temporada, classificados, historico=None, fases_da_temporada=None,
        **kwargs,
    ):
        # Gravações do jogo de ida (fase parcial, E-023) não entram na lista.
        if kwargs.get("fase_parcial") is None:
            chamadas.append({
                "temporada": temporada,
                "classificados": None if classificados is None else _ids(classificados),
                "fases_da_temporada": list(fases_da_temporada or []),
            })
        salvar_real(
            nome_save, campeonato, time_escolhido, temporada, classificados, historico, fases_da_temporada, **kwargs
        )

    monkeypatch.setattr(menu, "salvar_jogo", salvar_e_registrar)
    return chamadas


# --- 2. Temporadas inteiras pelo terminal --------------------------------


def test_temporadas_inteiras_pelo_terminal_acumulam_no_historico(monkeypatch, times):
    """Joga a 2026 inteira sem sair, segue para a 2027 e para no fim dela."""
    nome = persistencia.gerar_nome_save()
    time_escolhido = times[0]
    # ENTER pula a etapa de investimento entre as temporadas (E-024).
    monkeypatch.setattr("builtins.input", lambda mensagem="": "" if "para investir" in mensagem else "1")

    retratos_no_fim_da_temporada = []

    def fim_de_temporada(campeonato, temporada, campeao, historico):
        retratos_no_fim_da_temporada.append(persistencia.carregar_jogo_salvo(nome))
        return temporada == 2026  # segue só depois da primeira

    monkeypatch.setattr(menu, "menu_pos_temporada", fim_de_temporada)

    menu.rodar_temporada(nome, CAMPEONATO, time_escolhido, 2026, None, times)

    assert len(retratos_no_fim_da_temporada) == 2
    depois_da_2026, depois_da_2027 = retratos_no_fim_da_temporada

    assert depois_da_2026["campeonato"] == CAMPEONATO
    assert depois_da_2026["time_escolhido"].id == time_escolhido.id
    assert depois_da_2026["temporada"] == 2027
    assert depois_da_2026["classificados"] is None
    assert [t["temporada"] for t in depois_da_2026["historico"]] == [2026]
    fases = depois_da_2026["historico"][0]["fases"]
    assert [len(fase["confrontos"]) for fase in fases] == [8, 4, 2, 1]
    final = fases[-1]["confrontos"][0]
    assert depois_da_2026["historico"][0]["campeao"] == final[2]

    assert depois_da_2027["temporada"] == 2028
    assert depois_da_2027["classificados"] is None
    assert [t["temporada"] for t in depois_da_2027["historico"]] == [2026, 2027]
    # A 2026 continua idêntica depois de a 2027 ser gravada por cima.
    assert depois_da_2027["historico"][0] == depois_da_2026["historico"][0]
    for temporada in depois_da_2027["historico"]:
        assert sum(len(fase["confrontos"]) for fase in temporada["fases"]) == 15

    assert persistencia.listar_saves() == [nome]
    assert os.listdir(persistencia.DIR_SAVES) == [f"{nome}.db"]


# --- 3. Sair no meio e carregar --------------------------------------------


def test_sair_no_meio_e_carregar_devolve_os_mesmos_classificados_na_ordem(monkeypatch, times):
    chamadas = _espionar_salvar_jogo(monkeypatch)
    monkeypatch.setattr(
        "builtins.input", lambda mensagem="": "sair" if "próxima fase" in mensagem else "1"
    )
    nome = persistencia.gerar_nome_save()
    time_escolhido = times[3]

    menu.rodar_temporada(nome, CAMPEONATO, time_escolhido, 2026, None, times)

    # 1ª gravação: chaveamento sorteado (16); 2ª: quem passou das oitavas.
    assert [len(c["classificados"]) for c in chamadas] == [16, 8]
    sorteio, depois_das_oitavas = (c["classificados"] for c in chamadas)
    # A ordem sorteada vem de random.shuffle: o teste não depende dela,
    # só de ela ser preservada. Os 8 que avançaram saem de pares do sorteio.
    for posicao, id_time in enumerate(depois_das_oitavas):
        assert id_time in sorteio[2 * posicao:2 * posicao + 2]

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2026
    assert dados["historico"] == []
    assert dados["time_escolhido"].id == time_escolhido.id
    assert _ids(dados["classificados"]) == depois_das_oitavas

    # Carregar de novo devolve a mesma coisa (nada foi regravado).
    assert _ids(persistencia.carregar_jogo_salvo(nome)["classificados"]) == depois_das_oitavas


def _teclado_que_sai(monkeypatch, saidas):
    """`input` que responde 'sair' nas `saidas` primeiras perguntas de
    "próxima fase" e "1" em todo o resto (pênaltis, menus).
    """
    restantes = [saidas]

    def responder(mensagem=""):
        if "próxima fase" in mensagem and restantes[0] > 0:
            restantes[0] -= 1
            return "sair"
        return "1"

    monkeypatch.setattr("builtins.input", responder)


def _terminar_carregando(monkeypatch, nome, times, vezes=1):
    """Carrega a carreira pelo menu `vezes` vezes e devolve os históricos
    vistos no fim da temporada (o jogo para ali, sem seguir para a próxima).
    """
    historicos = []

    def fim_de_temporada(campeonato, temporada, campeao, historico):
        historicos.append(historico)
        return False

    monkeypatch.setattr(menu, "menu_pos_temporada", fim_de_temporada)
    monkeypatch.setattr(menu, "escolher_save", lambda acao: nome)
    for _ in range(vezes):
        menu.carregar_jogo({CAMPEONATO: times})
    return historicos


def test_save_no_meio_guarda_as_fases_ja_jogadas(monkeypatch, times):
    """E-014: cada gravação no meio da temporada leva as fases já fechadas."""
    chamadas = _espionar_salvar_jogo(monkeypatch)
    _teclado_que_sai(monkeypatch, 1)
    nome = persistencia.gerar_nome_save()

    menu.rodar_temporada(nome, CAMPEONATO, times[3], 2026, None, times)

    assert [len(c["fases_da_temporada"]) for c in chamadas] == [0, 1]
    dados = persistencia.carregar_jogo_salvo(nome)
    assert [len(f["confrontos"]) for f in dados["fases_da_temporada"]] == [8]
    assert dados["fases_da_temporada"] == chamadas[-1]["fases_da_temporada"]


def test_sair_depois_das_oitavas_carregar_e_terminar_fecha_com_4_fases(monkeypatch, times):
    """Critério do E-014: sair depois das oitavas, carregar e terminar →
    histórico da temporada com 8, 4, 2 e 1 confrontos."""
    _teclado_que_sai(monkeypatch, 1)
    nome = persistencia.gerar_nome_save()
    menu.rodar_temporada(nome, CAMPEONATO, times[3], 2026, None, times)
    oitavas = persistencia.carregar_jogo_salvo(nome)["fases_da_temporada"]

    historicos = _terminar_carregando(monkeypatch, nome, times)

    assert len(historicos) == 1
    fases = historicos[0][-1]["fases"]
    assert [len(fase["confrontos"]) for fase in fases] == [8, 4, 2, 1]
    assert fases[0] == oitavas[0]
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2027
    assert dados["classificados"] is None
    assert dados["fases_da_temporada"] == []
    temporada = dados["historico"][-1]
    assert [len(fase["confrontos"]) for fase in temporada["fases"]] == [8, 4, 2, 1]
    assert temporada["campeao"] == temporada["fases"][-1]["confrontos"][0][2]


def test_sair_duas_vezes_tambem_fecha_com_4_fases(monkeypatch, times):
    """Sai depois das oitavas, carrega, sai depois das quartas, carrega e
    termina: a temporada continua com as 4 fases."""
    _teclado_que_sai(monkeypatch, 2)
    nome = persistencia.gerar_nome_save()
    menu.rodar_temporada(nome, CAMPEONATO, times[3], 2026, None, times)
    assert len(persistencia.carregar_jogo_salvo(nome)["fases_da_temporada"]) == 1

    historicos = _terminar_carregando(monkeypatch, nome, times, vezes=2)

    assert len(historicos) == 1
    dados = persistencia.carregar_jogo_salvo(nome)
    temporada = dados["historico"][-1]
    assert [len(fase["confrontos"]) for fase in temporada["fases"]] == [8, 4, 2, 1]
    assert temporada["campeao"] == temporada["fases"][-1]["confrontos"][0][2]
    assert dados["fases_da_temporada"] == []


def test_carregar_entre_temporadas_soma_o_titulo_no_time_do_jogador(monkeypatch, times):
    """B-020: carreira salva entre temporadas com o jogador já bicampeão.
    Ao carregar pelo terminal, o sorteio usa o `time_escolhido` carregado
    (e não o objeto do elenco base), então um título novo soma nos 2 da
    carreira e vai para o save — sem depender de quem vence."""
    nome = persistencia.gerar_nome_save()
    escolhido = persistencia.carregar_equipes()[CAMPEONATO][0]
    escolhido.titulos = 2
    persistencia.salvar_jogo(nome, CAMPEONATO, escolhido, 2027, None, [])
    monkeypatch.setattr("builtins.input", lambda mensagem="": "1")
    campeoes = []

    def fim_de_temporada(campeonato, temporada, campeao, historico):
        campeoes.append(historico[-1]["campeao"])
        return False

    monkeypatch.setattr(menu, "menu_pos_temporada", fim_de_temporada)

    menu.carregar_jogo({CAMPEONATO: times})

    assert len(campeoes) == 1
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2028
    assert dados["time_escolhido"].id == escolhido.id
    assert dados["time_escolhido"].titulos == 2 + (1 if campeoes[0] == escolhido.id else 0)


def test_carregar_entre_temporadas_jogador_campeao_soma_o_titulo_deterministico(monkeypatch, times):
    """B-020, versão determinística: os pênaltis são forçados para o
    `time_a` vencer, e o jogador é sempre o `time_a` nos seus jogos
    (interativo), então ele é campeão sempre. Sem a unificação, o título
    cairia no objeto do elenco base e o save ficaria com 2."""
    import campeonato
    from partida import Partida

    def penaltis_jogador_sempre_vence(time_a, time_b, interativo=False):
        return time_a, 5, 4

    # E-023: todo jogo 0x0, então todo confronto vai para os pênaltis.
    monkeypatch.setattr(campeonato, "simular_partida", lambda m, v, pesos, rng=None: Partida(m, v, 0, 0))
    monkeypatch.setattr(campeonato, "disputa_penaltis", penaltis_jogador_sempre_vence)
    nome = persistencia.gerar_nome_save()
    escolhido = persistencia.carregar_equipes()[CAMPEONATO][0]
    escolhido.titulos = 2
    persistencia.salvar_jogo(nome, CAMPEONATO, escolhido, 2027, None, [])
    monkeypatch.setattr("builtins.input", lambda mensagem="": "1")
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)

    menu.carregar_jogo({CAMPEONATO: times})

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["historico"][-1]["campeao"] == escolhido.id
    assert dados["time_escolhido"].titulos == 3
    # O elenco base recebido não foi alterado (unificar devolve lista nova).
    assert next(t for t in times if t.id == escolhido.id).titulos == 0


def test_carregar_entre_temporadas_sorteia_com_o_objeto_do_jogador(monkeypatch, times):
    """B-020: o sorteio do terminal recebe o próprio `time_escolhido`
    carregado (identidade), independente de quem vence."""
    sorteios = []
    sortear_real = menu.sortear_classificados

    def sortear_e_espiar(lista):
        sorteios.append(lista)
        return sortear_real(lista)

    escolhidos = []
    rodadas_real = menu.gerar_rodadas

    def rodadas_e_espiar(classificados, time_escolhido=None, campeonato="", **kwargs):
        escolhidos.append(time_escolhido)
        return rodadas_real(classificados, time_escolhido, campeonato, **kwargs)

    monkeypatch.setattr(menu, "sortear_classificados", sortear_e_espiar)
    monkeypatch.setattr(menu, "gerar_rodadas", rodadas_e_espiar)
    nome = persistencia.gerar_nome_save()
    escolhido = persistencia.carregar_equipes()[CAMPEONATO][0]
    escolhido.titulos = 2
    persistencia.salvar_jogo(nome, CAMPEONATO, escolhido, 2027, None, [])
    monkeypatch.setattr("builtins.input", lambda mensagem="": "1")
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)

    menu.carregar_jogo({CAMPEONATO: times})

    assert len(sorteios) == 1 and len(escolhidos) == 1
    assert escolhidos[0].titulos >= 2
    assert any(time is escolhidos[0] for time in sorteios[0])


# --- 4. Concorrência: duas conexões no mesmo .db ---------------------------


def _salvar_carreira_inicial(times):
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4])
    return nome


def test_salvar_jogo_funciona_com_outra_conexao_aberta_lendo(times):
    nome = _salvar_carreira_inicial(times)
    caminho = persistencia._caminho_save(nome)

    with abrir(caminho, somente_leitura=True) as leitor:
        antes = leitor.execute("SELECT temporada FROM carreira").fetchone()["temporada"]
        assert antes == 2026

        persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:2])

        # O leitor (fora de transação) já enxerga o retrato novo.
        posicoes = leitor.execute(
            "SELECT time_id FROM classificados ORDER BY posicao"
        ).fetchall()
        assert [linha["time_id"] for linha in posicoes] == _ids(times[:2])

    assert _ids(persistencia.carregar_jogo_salvo(nome)["classificados"]) == _ids(times[:2])
    assert persistencia.excluir_jogo_salvo(nome) is True


def test_carregar_le_o_retrato_anterior_enquanto_outra_conexao_escreve(monkeypatch, times):
    """Outra conexão com `BEGIN IMMEDIATE` (escrita em andamento, sem
    commit): `carregar_jogo_salvo` não trava nem vê o que não foi gravado.
    """
    monkeypatch.setattr(conexao, "TIMEOUT_SEGUNDOS", 0.2)
    nome = _salvar_carreira_inicial(times)
    caminho = persistencia._caminho_save(nome)

    with abrir(caminho, criar=False) as escritor:
        escritor.execute("BEGIN IMMEDIATE")
        escritor.execute("UPDATE carreira SET temporada = ? WHERE id = 1", (9999,))
        escritor.execute("DELETE FROM classificados WHERE posicao > ?", (1,))

        dados = persistencia.carregar_jogo_salvo(nome)
        assert dados is not None
        assert dados["temporada"] == 2026
        assert _ids(dados["classificados"]) == _ids(times[:4])
        assert persistencia.listar_saves() == [nome]

        escritor.rollback()

    assert persistencia.carregar_jogo_salvo(nome)["temporada"] == 2026
    assert persistencia.excluir_jogo_salvo(nome) is True
    assert not os.path.exists(caminho)


def test_salvar_com_leitura_presa_falha_por_timeout_e_mantem_o_save(monkeypatch, times):
    """Robustez: se outra conexão segura uma leitura (transação aberta)
    além do `TIMEOUT_SEGUNDOS`, `salvar_jogo` desiste com `SaveTravado`
    (causa: "database is locked", E-015) e o save anterior fica inteiro
    (rollback).
    """
    monkeypatch.setattr(conexao, "TIMEOUT_SEGUNDOS", 0.2)
    nome = _salvar_carreira_inicial(times)
    caminho = persistencia._caminho_save(nome)
    historico = [{"temporada": 2026, "campeao": times[0].id, "fases": []}]

    with abrir(caminho, somente_leitura=True) as leitor:
        leitor.execute("BEGIN")
        leitor.execute("SELECT temporada FROM carreira").fetchone()

        with pytest.raises(persistencia.SaveTravado) as erro:
            persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2027, None, historico)
        assert isinstance(erro.value.__cause__, sqlite3.OperationalError)
        assert "locked" in str(erro.value.__cause__)

        leitor.rollback()

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2026
    assert _ids(dados["classificados"]) == _ids(times[:4])
    assert dados["historico"] == []

    # Sem a leitura presa, a mesma gravação passa.
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2027, None, historico)
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2027
    assert dados["classificados"] is None
    assert dados["historico"] == historico
    assert persistencia.excluir_jogo_salvo(nome) is True


# --- 5. Pesos da carreira no save (E-023-T5) --------------------------------


def _pesos_no_arquivo(nome):
    with abrir(persistencia._caminho_save(nome), somente_leitura=True) as conn:
        linha = conn.execute(
            "SELECT peso_forca, peso_financas, peso_torcida, peso_mando FROM carreira"
        ).fetchone()
    return tuple(linha)


def test_pesos_fazem_ida_e_volta_no_save(times):
    nome = persistencia.gerar_nome_save()
    pesos = Pesos(forca=8, financas=0, torcida=3, mando=10)

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4], pesos=pesos)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["pesos"] == pesos
    assert _pesos_no_arquivo(nome) == (8, 0, 3, 10)


def test_salvar_jogo_sem_pesos_grava_o_padrao(times):
    nome = _salvar_carreira_inicial(times)

    assert _pesos_no_arquivo(nome) == (5, 5, 5, 5)
    assert persistencia.carregar_jogo_salvo(nome)["pesos"] == Pesos()


def test_regravar_sem_pesos_volta_ao_padrao(times):
    """`None` = `Pesos()`: os chamadores do jogo sempre passam os pesos."""
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4], pesos=Pesos(mando=0))

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4])

    assert persistencia.carregar_jogo_salvo(nome)["pesos"] == Pesos()


def test_save_da_versao_2_carrega_com_pesos_padrao(tmp_path, times):
    pasta = tmp_path / "migracoes_v2"
    pasta.mkdir()
    for nome_migracao in ("001_inicial.sql", "002_fases_em_andamento.sql"):
        shutil.copy(PASTA_MIGRACOES / nome_migracao, pasta / nome_migracao)
    nome = persistencia.gerar_nome_save()
    os.makedirs(persistencia.DIR_SAVES, exist_ok=True)
    with abrir(persistencia._caminho_save(nome), criar=True) as conn:
        migrar(conn, pasta)
        assert versao_do_banco(conn) == 2
        with conn:
            gravar_carreira(conn, CAMPEONATO, 2027, times[0], times[:4])

    dados = persistencia.carregar_jogo_salvo(nome)

    assert dados["pesos"] == Pesos()
    assert dados["temporada"] == 2027
    assert _ids(dados["classificados"]) == _ids(times[:4])
    assert _pesos_no_arquivo(nome) == (5, 5, 5, 5)


# --- 6. Fase parcial no save (E-023-T20) ------------------------------------


def _fase_parcial(times, volta=None):
    """Quartas de 8 times: 3 bots decididos (um nos pênaltis) e o jogador
    (times[0]) com a ida jogada contra times[1]."""
    ids = _ids(times[:8])
    return {
        "nome_fase": "Quartas de final - Copa do Brasil",
        "confrontos": [
            [ids[2], ids[3], ids[2], 3, 1],
            [ids[4], ids[5], ids[5], 2, 2],
            [ids[6], ids[7], ids[7], 0, 2],
        ],
        "detalhes": [
            {"jogos": [[ids[2], ids[3], 2, 0], [ids[3], ids[2], 1, 1]], "penaltis": None},
            {"jogos": [[ids[4], ids[5], 1, 1], [ids[5], ids[4], 1, 1]], "penaltis": [3, 4]},
            {"jogos": [[ids[6], ids[7], 0, 1], [ids[7], ids[6], 1, 0]], "penaltis": None},
        ],
        "pendente": {"id_a": ids[0], "id_b": ids[1], "ida": [2, 1], "volta": volta},
    }


def _contar_no_save(nome, tabela):
    # `tabela` é sempre um nome fixo do próprio teste, nunca valor de fora.
    with abrir(persistencia._caminho_save(nome), somente_leitura=True) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


def test_fase_parcial_so_com_a_ida_faz_ida_e_volta_no_save(times):
    nome = persistencia.gerar_nome_save()
    fase = _fase_parcial(times)

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:8], fase_parcial=fase)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["fase_parcial"] == fase
    # A fase parcial nunca entra nas fases já fechadas da temporada.
    assert dados["fases_da_temporada"] == []


def test_fase_parcial_com_volta_empatada_e_fases_anteriores(times):
    nome = persistencia.gerar_nome_save()
    fase = _fase_parcial(times, volta=[0, 1])
    oitavas = [{"nome_fase": "Oitavas de final - Copa do Brasil",
                "confrontos": [[times[0].id, times[8].id, times[0].id, 3, 2]]}]

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:8],
                             fases_da_temporada=oitavas, fase_parcial=fase)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["fase_parcial"] == fase
    assert dados["fases_da_temporada"] == oitavas


def test_fase_parcial_final_sem_bots(times):
    nome = persistencia.gerar_nome_save()
    fase = {
        "nome_fase": "Final - Copa do Brasil",
        "confrontos": [],
        "detalhes": [],
        "pendente": {"id_a": times[1].id, "id_b": times[0].id, "ida": [0, 0], "volta": None},
    }

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:2], fase_parcial=fase)

    assert persistencia.carregar_jogo_salvo(nome)["fase_parcial"] == fase


def test_salvar_sem_fase_parcial_apaga_a_anterior(times):
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:8],
                             fase_parcial=_fase_parcial(times))

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4])

    assert persistencia.carregar_jogo_salvo(nome)["fase_parcial"] is None
    for tabela in ("fase_parcial", "confrontos_fase_parcial", "partidas_fase_parcial"):
        assert _contar_no_save(nome, tabela) == 0


def test_fase_parcial_sem_classificados_levanta_antes_de_tocar_no_arquivo(times):
    nome = persistencia.gerar_nome_save()

    with pytest.raises(ValueError, match="fase parcial"):
        persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2027, None,
                                 fase_parcial=_fase_parcial(times))

    assert not os.path.exists(persistencia._caminho_save(nome))


def test_fase_parcial_invalida_mantem_o_save_anterior(times):
    nome = persistencia.gerar_nome_save()
    fase = _fase_parcial(times)
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:8], fase_parcial=fase)
    invalida = _fase_parcial(times, volta=[-1, 0])

    with pytest.raises(sqlite3.IntegrityError):
        persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2027, times[:8], fase_parcial=invalida)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2026
    assert dados["fase_parcial"] == fase


def test_save_da_versao_2_carrega_sem_fase_parcial(tmp_path, times):
    pasta = tmp_path / "migracoes_v2"
    pasta.mkdir()
    for nome_migracao in ("001_inicial.sql", "002_fases_em_andamento.sql"):
        shutil.copy(PASTA_MIGRACOES / nome_migracao, pasta / nome_migracao)
    nome = persistencia.gerar_nome_save()
    os.makedirs(persistencia.DIR_SAVES, exist_ok=True)
    with abrir(persistencia._caminho_save(nome), criar=True) as conn:
        migrar(conn, pasta)
        assert versao_do_banco(conn) == 2
        with conn:
            gravar_carreira(conn, CAMPEONATO, 2027, times[0], times[:4])

    dados = persistencia.carregar_jogo_salvo(nome)

    assert dados["fase_parcial"] is None


# --- 7. Elenco inteiro no save (E-024-T3) -----------------------------------


def _evoluir(times):
    """Dá valores diferentes a cada time, como depois de várias temporadas."""
    for posicao, time in enumerate(times, start=1):
        time.financas = posicao * 1_000
        time.fas = posicao * 10
        time.titulos = posicao
        time.forca = 50 + posicao


def _dicts(equipes):
    return [equipe.to_dict() for equipe in equipes]


def test_elenco_volta_igual_entre_temporadas(times):
    _evoluir(times)
    nome = persistencia.gerar_nome_save()

    persistencia.salvar_jogo(nome, CAMPEONATO, times[2], 2027, None, elenco=times)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert len(dados["elenco"]) == 16
    assert _dicts(dados["elenco"]) == _dicts(times)
    assert dados["classificados"] is None
    assert dados["time_escolhido"] is dados["elenco"][2]


def test_elenco_no_meio_da_temporada_inclui_eliminados_e_usa_os_mesmos_objetos(times):
    _evoluir(times)
    nome = persistencia.gerar_nome_save()
    vivos = [times[7], times[0], times[12], times[3]]

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, vivos, elenco=times)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert _dicts(dados["elenco"]) == _dicts(times)
    assert _ids(dados["classificados"]) == _ids(vivos)
    por_id = {time.id: time for time in dados["elenco"]}
    assert dados["time_escolhido"] is por_id[times[0].id]
    assert all(time is por_id[time.id] for time in dados["classificados"])


def test_regravar_carreira_carregada_nao_duplica_o_elenco(times):
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, times[:4], elenco=times)
    dados = persistencia.carregar_jogo_salvo(nome)
    dados["classificados"][1].registrar_vitoria()

    persistencia.salvar_jogo(
        nome, CAMPEONATO, dados["time_escolhido"], 2026, dados["classificados"], elenco=dados["elenco"]
    )

    assert _contar_no_save(nome, "times") == 16
    assert _dicts(persistencia.carregar_jogo_salvo(nome)["elenco"]) == _dicts(dados["elenco"])


def test_retrato_do_classificado_vale_mais_que_o_escolhido_e_o_elenco_vivos(times):
    """O B-025 depende disto: a web regrava classificados congelados junto
    com objetos vivos, já premiados, do escolhido e do elenco."""
    congelados = [Equipe.from_dict(time.to_dict()) for time in times[:4]]
    for time in times:
        time.registrar_vitoria()
    nome = persistencia.gerar_nome_save()

    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2026, congelados, elenco=times)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert _dicts(dados["classificados"]) == _dicts(congelados)
    assert _dicts(dados["elenco"]) == _dicts(congelados + times[4:])


def test_save_sem_os_rivais_carrega_e_completa_com_a_base(times):
    """Save sem `elenco` (como os de antes do E-024): só escolhido e vivos."""
    times[1].forca = 77
    nome = _salvar_carreira_inicial(times)
    base = persistencia.carregar_equipes()[CAMPEONATO]

    salvos = persistencia.carregar_jogo_salvo(nome)["elenco"]
    elenco = completar_elenco(salvos, base)

    assert _ids(salvos) == _ids(times[:4])
    assert _ids(elenco) == _ids(base)
    assert elenco[1] is salvos[1] and elenco[1].forca == 77
    assert all(time is da_base for time, da_base in zip(elenco[4:], base[4:], strict=True))


def test_edicao_do_adm_aparece_no_elenco_carregado(times):
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, CAMPEONATO, times[0], 2027, None, elenco=times)

    catalogo.salvar_time_no_catalogo(times[9].id, "Time do Adm", ["#123456"])

    editado = persistencia.carregar_jogo_salvo(nome)["elenco"][9]
    assert (editado.id, editado.nome, editado.cores) == (times[9].id, "Time do Adm", ["#123456"])


def test_elenco_nao_precisou_de_migracao_nova():
    assert versao_atual() == 3
