import os

import pytest

import persistencia
from equipe import Equipe
from partida import Pesos
from web.estado import (
    encerrar_jogo,
    iniciar_jogo,
    obter_jogo,
    registrar_retrato_carregado,
    salvar_jogo_em_andamento,
)

NOME_SAVE = "3_01_01_2026"


def _time_escolhido():
    return Equipe("Time A")


def _classificados():
    return [Equipe("Time A"), Equipe("Time B")]


def test_iniciar_jogo_sem_historico_comeca_com_lista_vazia():
    iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert obter_jogo().historico == []


def test_iniciar_jogo_com_historico_usa_os_dados_recebidos():
    historico = [{"temporada": 2026, "campeao": "Time A", "fases": []}]

    iniciar_jogo("Campeonato Teste", _time_escolhido(), 2027, _classificados(), historico=historico)

    assert obter_jogo().historico == historico


def test_iniciar_jogo_copia_o_historico_recebido_em_vez_de_guardar_a_referencia():
    historico = [{"temporada": 2026, "campeao": "Time A", "fases": []}]

    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2027, _classificados(), historico=historico)

    assert jogo.historico is not historico

    historico.append({"temporada": 2027, "campeao": "Time B", "fases": []})
    assert len(jogo.historico) == 1

    jogo.historico.append({"temporada": 2028, "campeao": "Time C", "fases": []})
    assert len(historico) == 2


def test_iniciar_jogo_sem_times_do_campeonato_comeca_com_lista_vazia():
    iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert obter_jogo().times_do_campeonato == []


def test_iniciar_jogo_guarda_times_do_campeonato_por_identidade_mas_copia_a_lista():
    time_a = Equipe("Time A")
    time_b = Equipe("Time B")
    times = [time_a, time_b]

    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, list(times), times_do_campeonato=times)

    assert jogo.times_do_campeonato == times
    assert jogo.times_do_campeonato is not times
    assert jogo.times_do_campeonato[0] is time_a  # mesmo objeto, não uma cópia

    times.append(Equipe("Time C"))
    assert len(jogo.times_do_campeonato) == 2


@pytest.fixture
def dir_saves(tmp_path, monkeypatch):
    """Aponta `saves/` para uma pasta de teste (nunca o `saves/` real)."""
    pasta = tmp_path / "saves"
    monkeypatch.setattr(persistencia, "DIR_SAVES", str(pasta))
    return pasta


def _times_com_id():
    return [Equipe("Time A", id=901), Equipe("Time B", id=902), Equipe("Time C", id=903)]


def test_iniciar_jogo_guarda_o_nome_save():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), nome_save=NOME_SAVE)

    assert jogo.nome_save == NOME_SAVE
    assert obter_jogo().nome_save == NOME_SAVE


def test_iniciar_jogo_sem_nome_save_fica_none():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert jogo.nome_save is None


def test_encerrar_jogo_zera_o_jogo_em_andamento():
    iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), nome_save=NOME_SAVE)

    encerrar_jogo()

    assert obter_jogo() is None


def test_salvar_jogo_em_andamento_grava_temporada_e_classificados_recebidos(dir_saves):
    time_a, time_b, time_c = _times_com_id()
    historico = [{"temporada": 2025, "campeao": 902, "fases": [
        {"nome_fase": "Final", "confrontos": [[901, 902, 902, 1, 2]]},
    ]}]
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b, time_c],
                        historico=historico, nome_save=NOME_SAVE)

    salvar_jogo_em_andamento(jogo, 2027, [time_c, time_a])

    assert (dir_saves / f"{NOME_SAVE}.db").exists()
    dados = persistencia.carregar_jogo_salvo(NOME_SAVE)
    assert dados["campeonato"] == "Campeonato Teste"
    assert dados["time_escolhido"] == time_a
    # Retrato do "depois": vem dos parâmetros, não de jogo.temporada/classificados.
    assert dados["temporada"] == 2027
    assert [time.id for time in dados["classificados"]] == [903, 901]
    assert dados["historico"] == jogo.historico == historico
    # Nada muda no jogo em memória.
    assert jogo.temporada == 2026
    assert [time.id for time in jogo.classificados] == [901, 902, 903]


def test_salvar_jogo_em_andamento_com_classificados_none_grava_temporada_nova(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)

    salvar_jogo_em_andamento(jogo, 2027, None)

    dados = persistencia.carregar_jogo_salvo(NOME_SAVE)
    assert dados["temporada"] == 2027
    assert dados["classificados"] is None
    assert dados["historico"] == []


def test_salvar_jogo_em_andamento_sem_nome_save_nao_grava_nada(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b])

    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])

    assert not dir_saves.exists() or os.listdir(dir_saves) == []
    assert persistencia.listar_saves() == []


def test_salvar_jogo_em_andamento_historico_no_formato_do_terminal(dir_saves):
    # Histórico montado com `registro_da_fase` + `campeao.id`, como o terminal faz.
    from campeonato import registro_da_fase

    time_a, time_b, time_c = _times_com_id()
    fase = registro_da_fase("Final", [(time_a, time_b, time_b, 3, 4)])
    historico = [{"temporada": 2026, "campeao": time_b.id, "fases": [fase]}]
    jogo = iniciar_jogo("Campeonato Teste", time_c, 2026, [time_a, time_b, time_c],
                        historico=historico, nome_save=NOME_SAVE)

    salvar_jogo_em_andamento(jogo, 2027, None)

    dados = persistencia.carregar_jogo_salvo(NOME_SAVE)
    assert dados["historico"] == jogo.historico
    assert dados["historico"][0]["fases"][0]["confrontos"] == [[901, 902, 902, 3, 4]]


def test_salvar_jogo_em_andamento_duas_vezes_regrava_o_mesmo_arquivo(dir_saves):
    time_a, time_b, time_c = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b, time_c], nome_save=NOME_SAVE)

    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b, time_c])
    salvar_jogo_em_andamento(jogo, 2026, [time_a])

    assert sorted(os.listdir(dir_saves)) == [f"{NOME_SAVE}.db"]
    dados = persistencia.carregar_jogo_salvo(NOME_SAVE)
    assert [time.id for time in dados["classificados"]] == [901]


def test_novo_iniciar_jogo_sem_nome_save_nao_herda_o_nome_anterior():
    iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), nome_save=NOME_SAVE)

    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert jogo.nome_save is None


def test_encerrar_jogo_sem_jogo_em_andamento_nao_quebra():
    encerrar_jogo()
    encerrar_jogo()

    assert obter_jogo() is None


# --- E-014-T5: fases da temporada em andamento ---------------------------------

FASES_EM_ANDAMENTO = [
    {"nome_fase": "Semifinal - Campeonato Teste", "confrontos": [[901, 902, 901, 2, 1], [903, 904, 903, 1, 0]]},
]


def test_iniciar_jogo_sem_fases_da_temporada_comeca_com_lista_vazia():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert jogo.fases_da_temporada == []


def test_iniciar_jogo_copia_as_fases_da_temporada_recebidas():
    fases = list(FASES_EM_ANDAMENTO)

    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), fases_da_temporada=fases)

    assert jogo.fases_da_temporada == FASES_EM_ANDAMENTO
    assert jogo.fases_da_temporada is not fases
    fases.append({"nome_fase": "Final", "confrontos": []})
    assert len(jogo.fases_da_temporada) == 1


def test_salvar_jogo_em_andamento_no_meio_grava_as_fases_da_temporada(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE,
                        fases_da_temporada=FASES_EM_ANDAMENTO)

    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fases_da_temporada"] == FASES_EM_ANDAMENTO


def test_salvar_jogo_em_andamento_com_classificados_none_grava_fases_vazias(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE,
                        fases_da_temporada=FASES_EM_ANDAMENTO)
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])

    salvar_jogo_em_andamento(jogo, 2027, None)

    dados = persistencia.carregar_jogo_salvo(NOME_SAVE)
    assert dados["classificados"] is None
    assert dados["fases_da_temporada"] == []
    assert jogo.fases_da_temporada == FASES_EM_ANDAMENTO  # a memória não muda


def test_salvar_jogo_em_andamento_com_fases_explicitas_usa_as_recebidas(dir_saves):
    """A nova tentativa do save pendente (E-015) grava as fases do momento
    da falha, não as da memória atual."""
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE,
                        fases_da_temporada=FASES_EM_ANDAMENTO)

    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b], [])

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fases_da_temporada"] == []


# --- E-023-T9: pesos da partida e último retrato ------------------------------

def test_iniciar_jogo_sem_pesos_usa_o_padrao_equilibrado():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    assert jogo.pesos == Pesos()


def test_iniciar_jogo_guarda_os_pesos_recebidos():
    pesos = Pesos(forca=8, financas=0, torcida=3, mando=10)

    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), pesos=pesos)

    assert jogo.pesos == pesos


def test_salvar_jogo_em_andamento_grava_os_pesos_do_jogo(dir_saves):
    time_a, time_b, _ = _times_com_id()
    pesos = Pesos(forca=8, financas=0, torcida=3, mando=10)
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE, pesos=pesos)

    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["pesos"] == pesos


def test_ultimo_retrato_comeca_none():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados(), nome_save=NOME_SAVE)

    assert jogo.ultimo_retrato is None


def test_ultimo_retrato_igual_aos_argumentos_da_ultima_gravacao(dir_saves):
    time_a, time_b, time_c = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b, time_c], nome_save=NOME_SAVE,
                        fases_da_temporada=FASES_EM_ANDAMENTO)

    salvar_jogo_em_andamento(jogo, 2026, [time_c, time_a])

    assert jogo.ultimo_retrato == (2026, [time_c, time_a], FASES_EM_ANDAMENTO, None)

    salvar_jogo_em_andamento(jogo, 2027, None)

    assert jogo.ultimo_retrato == (2027, None, [], None)


def test_ultimo_retrato_guarda_copias_das_listas(dir_saves):
    time_a, time_b, _ = _times_com_id()
    classificados = [time_a, time_b]
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, classificados, nome_save=NOME_SAVE,
                        fases_da_temporada=FASES_EM_ANDAMENTO)

    salvar_jogo_em_andamento(jogo, 2026, classificados)
    classificados.pop()
    jogo.fases_da_temporada.append({"nome_fase": "Nova", "confrontos": []})

    _temporada, classificados_retrato, fases_retrato, _fase_parcial = jogo.ultimo_retrato
    assert classificados_retrato == [time_a, time_b]
    assert classificados_retrato[0] is not time_a
    assert classificados_retrato[0].to_dict() == time_a.to_dict()
    assert fases_retrato == FASES_EM_ANDAMENTO


def test_ultimo_retrato_nao_muda_quando_o_save_esta_travado(dir_saves, monkeypatch):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])
    retrato_gravado = jogo.ultimo_retrato

    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)

    assert salvar_jogo_em_andamento(jogo, 2027, None) is False
    assert jogo.ultimo_retrato == retrato_gravado
    assert jogo.save_pendente == (2027, None, [], None)


def test_salvar_sem_nome_save_nao_preenche_ultimo_retrato():
    jogo = iniciar_jogo("Campeonato Teste", _time_escolhido(), 2026, _classificados())

    salvar_jogo_em_andamento(jogo, 2026, jogo.classificados)

    assert jogo.ultimo_retrato is None


# --- fase parcial (jogo de ida salvo, E-023-T21) -------------------------------

FASE_PARCIAL = {
    "nome_fase": "Final - Campeonato Teste",
    "confrontos": [],
    "detalhes": [],
    "pendente": {"id_a": 901, "id_b": 902, "ida": [2, 1], "volta": None},
}


def test_salvar_com_fase_parcial_grava_e_guarda_no_ultimo_retrato(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)

    assert salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b], fase_parcial=FASE_PARCIAL) is True

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fase_parcial"] == FASE_PARCIAL
    assert jogo.ultimo_retrato == (2026, [time_a, time_b], [], FASE_PARCIAL)


def test_salvar_sem_fase_parcial_apaga_a_gravada(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b], fase_parcial=FASE_PARCIAL)

    salvar_jogo_em_andamento(jogo, 2026, [time_a])

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fase_parcial"] is None
    assert jogo.ultimo_retrato[3] is None


def test_salvar_temporada_nova_descarta_a_fase_parcial(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)

    assert salvar_jogo_em_andamento(jogo, 2027, None, fase_parcial=FASE_PARCIAL) is True

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fase_parcial"] is None
    assert jogo.ultimo_retrato == (2027, None, [], None)


def test_save_travado_guarda_a_fase_parcial_no_pendente_e_repete_com_ela(dir_saves, monkeypatch):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)
    original = persistencia.salvar_jogo

    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    assert salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b], fase_parcial=FASE_PARCIAL) is False
    assert jogo.save_pendente == (2026, [time_a, time_b], [], FASE_PARCIAL)

    monkeypatch.setattr(persistencia, "salvar_jogo", original)
    assert salvar_jogo_em_andamento(jogo, *jogo.save_pendente) is True

    assert persistencia.carregar_jogo_salvo(NOME_SAVE)["fase_parcial"] == FASE_PARCIAL


def test_registrar_retrato_carregado_guarda_a_fase_parcial():
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)

    registrar_retrato_carregado(jogo, 2026, [time_a, time_b], FASES_EM_ANDAMENTO, FASE_PARCIAL)
    assert jogo.ultimo_retrato == (2026, [time_a, time_b], FASES_EM_ANDAMENTO, FASE_PARCIAL)

    registrar_retrato_carregado(jogo, 2027, None, [], FASE_PARCIAL)
    assert jogo.ultimo_retrato == (2027, None, [], None)

    registrar_retrato_carregado(jogo, 2026, [time_a], None)
    assert jogo.ultimo_retrato == (2026, [time_a], [], None)


# --- retrato congelado (B-025) --------------------------------------------------


def _jogo_com_dois_times():
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)
    return jogo, time_a, time_b


def test_ultimo_retrato_nao_muda_quando_os_times_da_memoria_mudam(dir_saves):
    jogo, time_a, time_b = _jogo_com_dois_times()
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])
    antes = time_b.to_dict()

    time_b.registrar_vitoria()

    assert jogo.ultimo_retrato[1][1].to_dict() == antes


def test_save_pendente_nao_muda_quando_os_times_da_memoria_mudam(dir_saves, monkeypatch):
    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    jogo, time_a, time_b = _jogo_com_dois_times()
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])
    antes = time_b.to_dict()

    time_b.registrar_vitoria()

    assert jogo.save_pendente[1][1].to_dict() == antes


def test_retrato_carregado_nao_muda_quando_os_times_da_memoria_mudam():
    jogo, time_a, time_b = _jogo_com_dois_times()
    registrar_retrato_carregado(jogo, 2026, [time_a, time_b], [])
    antes = time_b.to_dict()

    time_b.registrar_vitoria()

    assert jogo.ultimo_retrato[1][1].to_dict() == antes


def test_regravar_retrato_com_o_time_escolhido_classificado_usa_o_valor_do_retrato(dir_saves):
    jogo, time_a, time_b = _jogo_com_dois_times()
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])
    antes = time_a.to_dict()

    time_a.registrar_vitoria()
    salvar_jogo_em_andamento(jogo, *jogo.ultimo_retrato)

    escolhido = persistencia.carregar_jogo_salvo(NOME_SAVE)["time_escolhido"]
    assert (escolhido.financas, escolhido.fas) == (antes["financas"], antes["fas"])


@pytest.mark.parametrize("entre_temporadas", [False, True], ids=["eliminado", "entre_temporadas"])
def test_regravar_retrato_sem_o_time_escolhido_usa_o_valor_da_memoria(dir_saves, entre_temporadas):
    """Fora dos classificados, o time do jogador não joga até a próxima
    gravação: a memória ainda vale o mesmo que na hora do retrato."""
    time_a, time_b, time_c = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b, time_c], nome_save=NOME_SAVE)
    time_a.registrar_eliminacao()
    salvar_jogo_em_andamento(jogo, 2026, None if entre_temporadas else [time_b, time_c])

    salvar_jogo_em_andamento(jogo, *jogo.ultimo_retrato)

    escolhido = persistencia.carregar_jogo_salvo(NOME_SAVE)["time_escolhido"]
    assert (escolhido.financas, escolhido.fas) == (time_a.financas, time_a.fas)


# --- E-024-T6: elenco inteiro em toda gravação ----------------------------------


def _jogo_com_eliminado():
    """Três times no elenco; o C já foi eliminado e tem valores evoluídos."""
    time_a, time_b, time_c = _times_com_id()
    time_c.registrar_vitoria()
    time_c.registrar_eliminacao()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b],
                        times_do_campeonato=[time_a, time_b, time_c], nome_save=NOME_SAVE)
    return jogo, time_a, time_b, time_c


def _elenco_salvo():
    elenco = persistencia.carregar_jogo_salvo(NOME_SAVE)["elenco"]
    return {time.id: (time.financas, time.fas, time.titulos, time.forca) for time in elenco}


def _valores(times):
    return {time.id: (time.financas, time.fas, time.titulos, time.forca) for time in times}


@pytest.mark.parametrize("entre_temporadas", [False, True], ids=["no_meio", "entre_temporadas"])
def test_salvar_grava_o_elenco_inteiro_com_os_eliminados(dir_saves, entre_temporadas):
    jogo, time_a, time_b, time_c = _jogo_com_eliminado()

    salvar_jogo_em_andamento(jogo, 2026, None if entre_temporadas else [time_a, time_b])

    assert _elenco_salvo() == _valores([time_a, time_b, time_c])


def test_salvar_sem_times_do_campeonato_grava_so_escolhido_e_classificados(dir_saves):
    time_a, time_b, _ = _times_com_id()
    jogo = iniciar_jogo("Campeonato Teste", time_a, 2026, [time_a, time_b], nome_save=NOME_SAVE)

    salvar_jogo_em_andamento(jogo, 2026, [time_b])

    assert set(_elenco_salvo()) == {901, 902}


def test_regravar_retrato_mantem_o_eliminado_e_nao_adianta_o_premio_do_classificado(dir_saves):
    jogo, time_a, time_b, _ = _jogo_com_eliminado()
    salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b])
    antes = _elenco_salvo()

    time_b.registrar_vitoria()  # a fase seguinte foi montada só na memória
    salvar_jogo_em_andamento(jogo, *jogo.ultimo_retrato)

    assert _elenco_salvo() == antes


def test_tentar_de_novo_o_pendente_grava_o_elenco_do_momento_da_falha(dir_saves, monkeypatch):
    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    jogo, time_a, time_b, time_c = _jogo_com_eliminado()
    na_falha = _valores([time_a, time_b, time_c])
    with monkeypatch.context() as mp:
        mp.setattr(persistencia, "salvar_jogo", travado)
        assert salvar_jogo_em_andamento(jogo, 2026, [time_a, time_b]) is False

    time_b.registrar_vitoria()
    assert salvar_jogo_em_andamento(jogo, *jogo.save_pendente) is True

    assert _elenco_salvo() == na_falha
