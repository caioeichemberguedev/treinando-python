"""E-018-T6: ponta a ponta web <-> terminal com a mesma carreira em SQLite.

Cenários (o que já estava coberto em outros arquivos não se repete aqui):
1. Carreira criada na web, "Seguir" no meio e jogo fechado (E-019: não há
   mais "Salvar e sair" — a fase decidida já está gravada), continuada pelo
   terminal (`menu.carregar_jogo` com `input` simulado) até o fim da
   temporada.
2. Carreira criada no terminal, saída no meio, continuada pela web até o
   campeão (`test_saves_sqlite_integracao.py` só carrega e abre a fase).
3. Web: duas temporadas completas + "reinício do servidor" (estado em
   memória zerado e `TestClient` novo) e "Continuar" em `/saves`; e o mesmo
   reinício no meio de uma temporada, sem clicar em "Seguir".
4. Nenhum arquivo fora de `tmp_path` é tocado (o `saves/` real não muda).

Já cobertos em outros arquivos: "Seguir" e fechar/continuar na web
(`test_jogo_salva.py`), terminal -> terminal
(`test_saves_sqlite_integracao.py`), gravação a cada momento do fluxo web
(`test_jogo_salva.py`).
"""

import os
import random
import re

import pytest
from fastapi.testclient import TestClient

import menu
import persistencia
import web.estado as estado
from equipe import Equipe
from web.main import app

# Valor real, lido na importação (antes de qualquer fixture de isolamento).
DIR_SAVES_REAL = persistencia.DIR_SAVES
ARQUIVO_EQUIPES_REAL = persistencia.ARQUIVO_EQUIPES

CAMPEONATO = "Copa do Brasil"
TIME_DO_JOGADOR = 1  # São Paulo

client = TestClient(app)


def _retrato_do_disco_real():
    """Nomes, tamanhos e datas dos arquivos reais que os testes não podem tocar."""
    retrato = {}
    if os.path.isdir(DIR_SAVES_REAL):
        for nome in sorted(os.listdir(DIR_SAVES_REAL)):
            info = os.stat(os.path.join(DIR_SAVES_REAL, nome))
            retrato[nome] = (info.st_size, info.st_mtime_ns)
    if os.path.exists(ARQUIVO_EQUIPES_REAL):
        info = os.stat(ARQUIVO_EQUIPES_REAL)
        retrato["<equipes.json>"] = (info.st_size, info.st_mtime_ns)
    return retrato


@pytest.fixture(autouse=True)
def ambiente_isolado(tmp_path, monkeypatch):
    """16 times da Copa do Brasil (elenco padrão) em `tmp_path`; confere no
    fim que o `saves/` e o `equipes.json` reais ficaram intactos (cenário 4)."""
    retrato_antes = _retrato_do_disco_real()
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(tmp_path / "equipes.json"))
    monkeypatch.setattr(persistencia, "DIR_SAVES", str(tmp_path / "saves"))
    monkeypatch.setattr(estado, "_jogo_atual", None)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    persistencia.restaurar_equipes_padrao()
    yield
    assert _retrato_do_disco_real() == retrato_antes
    assert os.path.commonpath([persistencia.DIR_SAVES, str(tmp_path)]) == str(tmp_path)


# --- helpers: web -----------------------------------------------------------

def _ids(times):
    return [time.id for time in times]


def _novo_jogo_web():
    resposta = client.post(
        "/novo-jogo/time", data={"campeonato": CAMPEONATO, "time": str(TIME_DO_JOGADOR)}, follow_redirects=False
    )
    assert resposta.status_code == 303
    return estado.obter_jogo()


def _decidir_fase_atual(cliente=client):
    """Deixa a fase atual decidida (sem "Avançar"): ida, volta e, no empate
    do agregado, pênaltis cobrando no canto 1."""
    resposta = cliente.get("/fase", follow_redirects=False)
    while resposta.status_code == 303:
        if resposta.headers["location"] == "/fase/partida":
            assert cliente.post("/fase/partida/jogar", follow_redirects=False).status_code == 303
        else:
            assert resposta.headers["location"] == "/fase/penaltis"
            cliente.get("/fase/penaltis")
            while True:
                r = cliente.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)
                assert r.status_code == 303
                if r.headers["location"] == "/fase":
                    break
        resposta = cliente.get("/fase", follow_redirects=False)
    assert resposta.status_code == 200


def _jogar_ate_o_campeao(cliente=client):
    """Joga a temporada pela web até a tela do campeão; devolve as fases jogadas."""
    fases = 0
    while True:
        _decidir_fase_atual(cliente)
        fases += 1
        resposta = cliente.post("/fase/seguir", follow_redirects=False)
        assert resposta.status_code == 303
        assert resposta.headers["location"] in ("/carreira", "/campeao")
        if resposta.headers["location"] == "/campeao":
            assert cliente.get("/campeao").status_code == 200
            return fases


def _continuar_pela_tela_de_saves(cliente, nome_save):
    """Simula o jogador abrindo `/saves` e clicando em "Continuar"."""
    tela = cliente.get("/saves")
    assert tela.status_code == 200
    assert nome_save in tela.text
    resposta = cliente.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    assert cliente.get("/carreira").status_code == 200
    return estado.obter_jogo()


# --- helpers: terminal ------------------------------------------------------

def _criar_carreira_pelo_terminal_e_sair_no_meio(monkeypatch):
    """Novo jogo no terminal ("1" para tudo) e "sair" depois das oitavas."""
    # E-023: "s" = pesos padrão; "sair" só entre fases (não entre ida e volta).
    monkeypatch.setattr(
        "builtins.input",
        lambda mensagem="": "s" if "(s/n)" in mensagem else ("sair" if "próxima fase" in mensagem else "1"),
    )
    menu.novo_jogo(persistencia.carregar_equipes())
    saves = persistencia.listar_saves()
    assert len(saves) == 1
    return saves[0]


def _continuar_pelo_terminal_ate_o_fim(monkeypatch):
    """`carregar_jogo` escolhe o save 1, joga tudo com "1" e não segue para a
    próxima temporada no menu pós-temporada."""
    perguntas = []

    def responder(mensagem=""):
        perguntas.append(mensagem)
        return "1"

    monkeypatch.setattr("builtins.input", responder)
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)
    menu.carregar_jogo(persistencia.carregar_equipes())
    return perguntas


# --- cenário 1: web -> terminal ---------------------------------------------

def test_carreira_da_web_salva_no_meio_e_concluida_pelo_terminal(monkeypatch):
    jogo = _novo_jogo_web()
    nome_save = jogo.nome_save
    assert len(jogo.classificados) == 16

    _decidir_fase_atual()  # oitavas
    ids_quartas = _ids(jogo.fase_atual["proximos"])
    resposta = client.post("/fase/seguir", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    estado.encerrar_jogo()  # o jogador fecha o jogo (tudo já está gravado)

    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["temporada"] == 2026
    assert _ids(dados["classificados"]) == ids_quartas

    perguntas = _continuar_pelo_terminal_ate_o_fim(monkeypatch)

    # O terminal ofereceu "ENTER / sair" entre quartas->semi e semi->final
    # (as perguntas "sair" entre ida e volta do E-023 dependem do sorteio).
    assert sum("próxima fase" in p for p in perguntas) == 2
    assert persistencia.listar_saves() == [nome_save]
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["campeonato"] == CAMPEONATO
    assert dados["time_escolhido"].id == TIME_DO_JOGADOR
    assert dados["temporada"] == 2027
    assert dados["classificados"] is None
    assert len(dados["historico"]) == 1
    temporada = dados["historico"][0]
    assert temporada["temporada"] == 2026
    # E-014: as oitavas (jogadas na web antes do "sair") também entram.
    assert [len(fase["confrontos"]) for fase in temporada["fases"]] == [8, 4, 2, 1]
    assert temporada["campeao"] in ids_quartas


def test_carreira_da_web_salva_depois_das_oitavas_e_concluida_pela_web_guarda_as_4_fases():
    """Cenário do E-014 na web: decidir as oitavas, "Seguir", fechar o jogo,
    continuar a carreira e terminar → histórico com as 4 fases."""
    jogo = _novo_jogo_web()
    nome_save = jogo.nome_save
    _decidir_fase_atual()  # oitavas
    oitavas = jogo.fases_da_temporada[0]
    client.post("/fase/seguir", follow_redirects=False)
    estado.encerrar_jogo()

    jogo = _continuar_pela_tela_de_saves(client, nome_save)
    assert jogo.fases_da_temporada == [oitavas]

    assert _jogar_ate_o_campeao() == 3
    dados = persistencia.carregar_jogo_salvo(nome_save)
    temporada = dados["historico"][0]
    assert [len(fase["confrontos"]) for fase in temporada["fases"]] == [8, 4, 2, 1]
    assert temporada["fases"][0] == oitavas
    assert temporada["campeao"] == jogo.campeao.id == temporada["fases"][-1]["confrontos"][0][2]
    assert dados["historico"] == jogo.historico
    assert dados["fases_da_temporada"] == []


def test_carreira_da_web_concluida_pelo_terminal_volta_para_a_web(monkeypatch):
    """Depois do terminal fechar a temporada, a web mostra 2026 encerrada e
    o "Seguir" sorteia 2027 (E-024)."""
    jogo = _novo_jogo_web()
    nome_save = jogo.nome_save
    _decidir_fase_atual()
    client.post("/fase/seguir", follow_redirects=False)
    estado.encerrar_jogo()
    _continuar_pelo_terminal_ate_o_fim(monkeypatch)
    historico_do_terminal = persistencia.carregar_jogo_salvo(nome_save)["historico"]

    jogo = _continuar_pela_tela_de_saves(client, nome_save)

    assert jogo.nome_save == nome_save
    assert jogo.temporada == 2026
    assert jogo.campeao.id == historico_do_terminal[0]["campeao"]
    assert client.post("/campeao/continuar", follow_redirects=False).status_code == 303
    assert jogo.temporada == 2027
    assert len(jogo.classificados) == 16
    assert jogo.historico == historico_do_terminal
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["temporada"] == 2027
    assert _ids(dados["classificados"]) == _ids(jogo.classificados)
    assert persistencia.listar_saves() == [nome_save]


# --- cenário 2: terminal -> web ---------------------------------------------

def test_carreira_do_terminal_continuada_pela_web_ate_o_campeao(monkeypatch):
    nome_save = _criar_carreira_pelo_terminal_e_sair_no_meio(monkeypatch)
    ids_quartas = _ids(persistencia.carregar_jogo_salvo(nome_save)["classificados"])
    assert len(ids_quartas) == 8

    jogo = _continuar_pela_tela_de_saves(client, nome_save)
    assert jogo.nome_save == nome_save
    assert _ids(jogo.classificados) == ids_quartas

    fases_jogadas = _jogar_ate_o_campeao()

    assert fases_jogadas == 3  # quartas, semi, final
    assert jogo.campeao is not None
    assert jogo.campeao.id in ids_quartas
    assert persistencia.listar_saves() == [nome_save]
    assert os.listdir(persistencia.DIR_SAVES) == [os.path.basename(persistencia._caminho_save(nome_save))]
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["temporada"] == 2027
    assert dados["classificados"] is None
    assert dados["time_escolhido"].id == TIME_DO_JOGADOR
    assert dados["historico"] == jogo.historico
    assert len(dados["historico"]) == 1
    assert dados["historico"][0]["campeao"] == jogo.campeao.id
    assert [len(fase["confrontos"]) for fase in dados["historico"][0]["fases"]] == [8, 4, 2, 1]


# --- cenário 3: reinício do servidor ----------------------------------------

def _reiniciar_servidor(monkeypatch):
    """Perde o jogo em memória (como reiniciar o uvicorn) e abre um cliente novo."""
    monkeypatch.setattr(estado, "_jogo_atual", None)
    return TestClient(app)


def test_duas_temporadas_na_web_e_reinicio_do_servidor_continua_do_save(monkeypatch):
    jogo = _novo_jogo_web()
    nome_save = jogo.nome_save
    _jogar_ate_o_campeao()
    assert client.post("/campeao/continuar", follow_redirects=False).status_code == 303
    _jogar_ate_o_campeao()
    historico_antes = list(jogo.historico)
    assert [registro["temporada"] for registro in historico_antes] == [2026, 2027]
    assert [len(registro["fases"]) for registro in historico_antes] == [4, 4]

    novo_cliente = _reiniciar_servidor(monkeypatch)
    assert estado.obter_jogo() is None
    assert novo_cliente.get("/fase", follow_redirects=False).status_code != 200

    jogo = _continuar_pela_tela_de_saves(novo_cliente, nome_save)

    assert jogo.nome_save == nome_save
    assert jogo.temporada == 2027
    assert jogo.campeao.id == historico_antes[-1]["campeao"]
    assert novo_cliente.post("/campeao/continuar", follow_redirects=False).status_code == 303
    assert jogo.temporada == 2028
    assert jogo.historico == historico_antes
    assert jogo.time_escolhido.id == TIME_DO_JOGADOR
    assert len(jogo.classificados) == 16
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["temporada"] == 2028
    assert _ids(dados["classificados"]) == _ids(jogo.classificados)
    assert dados["historico"] == historico_antes
    assert persistencia.listar_saves() == [nome_save]

    # Segue jogando no mesmo arquivo depois do reinício.
    _jogar_ate_o_campeao(novo_cliente)
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert [registro["temporada"] for registro in dados["historico"]] == [2026, 2027, 2028]
    assert dados["historico"] == jogo.historico
    assert persistencia.listar_saves() == [nome_save]


def test_reinicio_no_meio_da_temporada_sem_seguir_continua_da_fase_decidida(monkeypatch):
    """A fase decidida já está no disco (gravação automática): reiniciar sem
    clicar em "Seguir" retoma na fase seguinte, não na mesma."""
    jogo = _novo_jogo_web()
    nome_save = jogo.nome_save
    _decidir_fase_atual()  # oitavas
    ids_quartas = _ids(jogo.fase_atual["proximos"])

    novo_cliente = _reiniciar_servidor(monkeypatch)
    jogo = _continuar_pela_tela_de_saves(novo_cliente, nome_save)

    assert jogo.nome_save == nome_save
    assert jogo.temporada == 2026
    assert _ids(jogo.classificados) == ids_quartas
    assert _jogar_ate_o_campeao(novo_cliente) == 3
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["temporada"] == 2027
    assert dados["historico"] == jogo.historico
    assert persistencia.listar_saves() == [nome_save]


# --- cenário 4 ---------------------------------------------------------------

def test_saves_dos_testes_ficam_em_tmp_path(tmp_path):
    jogo = _novo_jogo_web()

    caminho = persistencia._caminho_save(jogo.nome_save)
    assert os.path.exists(caminho)
    assert os.path.commonpath([caminho, str(tmp_path)]) == str(tmp_path)
    assert os.path.abspath(persistencia.DIR_SAVES) != os.path.abspath(DIR_SAVES_REAL)


# --- E-024-T6: elenco da carreira ----------------------------------------------

def _valores_por_id(times):
    return {time.id: time.to_dict() for time in times}


def _html(cliente, url):
    """HTML da tela sem os ids de `clipPath`, que mudam a cada render."""
    resposta = cliente.get(url)
    assert resposta.status_code == 200
    return re.sub(r"escudo-clip-\d+", "escudo-clip", resposta.text)


def _financas_pelo_historico(historico):
    """Saldo que cada time deve ter: base + um prêmio por vitória e título."""
    financas = {time.id: time.financas for time in persistencia.carregar_equipes()[CAMPEONATO]}
    for temporada in historico:
        financas[temporada["campeao"]] += Equipe.PREMIO_TITULO
        for fase in temporada["fases"]:
            for confronto in fase["confrontos"]:
                financas[confronto[2]] += Equipe.PREMIO_VITORIA
    return financas


def test_carregar_entre_temporadas_mostra_as_mesmas_telas_e_os_16_times(monkeypatch):
    """Dashboard (com as estatísticas) e campeão ficam idênticos aos de antes
    de fechar: a última temporada não conta em dobro."""
    jogo = _novo_jogo_web()
    _jogar_ate_o_campeao()
    telas = [_html(client, url) for url in ("/carreira", "/campeao")]
    valores = _valores_por_id(jogo.times_do_campeonato)
    assert len(valores) == 16
    with open(persistencia._caminho_save(jogo.nome_save), "rb") as arquivo:
        bytes_antes = arquivo.read()

    novo_cliente = _reiniciar_servidor(monkeypatch)
    carregado = _continuar_pela_tela_de_saves(novo_cliente, jogo.nome_save)

    assert carregado is not jogo
    assert [_html(novo_cliente, url) for url in ("/carreira", "/campeao")] == telas
    assert _valores_por_id(carregado.times_do_campeonato) == valores
    with open(persistencia._caminho_save(jogo.nome_save), "rb") as arquivo:
        assert arquivo.read() == bytes_antes


def test_carregar_no_meio_mantem_vivos_e_eliminados_evoluidos(monkeypatch):
    jogo = _novo_jogo_web()
    _decidir_fase_atual()
    client.post("/fase/seguir", follow_redirects=False)
    valores = _valores_por_id(jogo.times_do_campeonato)

    carregado = _continuar_pela_tela_de_saves(_reiniciar_servidor(monkeypatch), jogo.nome_save)

    assert _valores_por_id(carregado.times_do_campeonato) == valores
    elenco = {id(time) for time in carregado.times_do_campeonato}
    assert len(carregado.classificados) == 8
    assert all(id(time) in elenco for time in carregado.classificados)


@pytest.mark.parametrize("semente", [1, 2, 3, 4])
@pytest.mark.parametrize("como", ["trocar_pesos", "salvar_de_novo"])
def test_regravar_retrato_atrasado_e_recarregar_nao_paga_premio_em_dobro(monkeypatch, como, semente):
    """Com a fase seguinte já montada na memória (bots premiados), regrava o
    retrato antigo e recarrega, em toda fase de duas temporadas. O saldo de
    cada um dos 16 times, eliminados inclusive, tem que bater com o
    histórico: um prêmio por vitória, mais o que a virada pagou e gastou."""
    random.seed(semente)
    nome_save = _novo_jogo_web().nome_save
    salvar_real = persistencia.salvar_jogo
    retratos_atrasados = 0
    saldo_das_viradas = dict.fromkeys(range(1, 17), 0)

    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    for _ in range(2):
        while estado.obter_jogo().campeao is None:
            if como == "salvar_de_novo":
                monkeypatch.setattr(persistencia, "salvar_jogo", travado)
            _decidir_fase_atual()
            client.post("/fase/seguir", follow_redirects=False)
            client.get("/fase", follow_redirects=False)  # monta a fase seguinte
            monkeypatch.setattr(persistencia, "salvar_jogo", salvar_real)

            url = "/carreira/configuracoes" if como == "trocar_pesos" else "/carreira/salvar"
            assert client.post(url, follow_redirects=False).status_code == 303
            jogo = estado.obter_jogo()
            assert jogo.save_pendente is None
            no_disco = _valores_por_id(persistencia.carregar_jogo_salvo(nome_save)["elenco"])
            assert len(no_disco) == 16
            retratos_atrasados += no_disco != _valores_por_id(jogo.times_do_campeonato)
            _continuar_pela_tela_de_saves(client, nome_save)

        jogo = estado.obter_jogo()
        saldos = {time.id: time.financas for time in jogo.times_do_campeonato}
        premios = _financas_pelo_historico(jogo.historico)
        assert saldos == {id_time: premios[id_time] + saldo_das_viradas[id_time] for id_time in premios}
        client.post("/campeao/continuar", follow_redirects=False)
        for time in jogo.times_do_campeonato:
            saldo_das_viradas[time.id] += time.financas - saldos[time.id]

    assert len(jogo.historico) == 2
    # Só há retrato atrasado enquanto o jogador está vivo na fase seguinte.
    assert retratos_atrasados > 0 or all(
        TIME_DO_JOGADOR not in [c[2] for c in temporada["fases"][0]["confrontos"]]
        for temporada in jogo.historico
    )


# --- E-024 (game-tester): entre temporadas, de um lado para o outro -------------

def _elenco_no_disco(nome_save):
    return _valores_por_id(persistencia.carregar_jogo_salvo(nome_save)["elenco"])


def _terminal_com_investimento(monkeypatch, resposta):
    """Teclado do terminal: "1" para tudo, menos na etapa de investimento."""
    etapas = []

    def responder(mensagem=""):
        if "para investir" in mensagem:
            etapas.append(mensagem)
            return resposta
        return "s" if "(s/n)" in mensagem else "1"

    monkeypatch.setattr("builtins.input", responder)
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)
    return etapas


def test_carreira_do_terminal_entre_temporadas_abre_na_web_com_os_mesmos_16_times(monkeypatch):
    _terminal_com_investimento(monkeypatch, "sair")
    menu.novo_jogo(persistencia.carregar_equipes())
    (nome_save,) = persistencia.listar_saves()
    no_disco = _elenco_no_disco(nome_save)
    assert len(no_disco) == 16

    jogo = _continuar_pela_tela_de_saves(client, nome_save)

    assert (jogo.temporada, jogo.campeao.id) == (2026, jogo.historico[-1]["campeao"])
    assert _valores_por_id(jogo.times_do_campeonato) == no_disco
    assert _elenco_no_disco(nome_save) == no_disco


def test_carreira_da_web_entre_temporadas_abre_na_etapa_do_terminal_com_os_mesmos_16_times(monkeypatch):
    jogo = _novo_jogo_web()
    _jogar_ate_o_campeao()
    na_web = _valores_por_id(jogo.times_do_campeonato)
    recebidos = []
    virar_real = menu.virar_temporada

    def espiao(times, *args):
        recebidos.append(_valores_por_id(times))
        return virar_real(times, *args)

    monkeypatch.setattr(menu, "virar_temporada", espiao)
    etapas = _terminal_com_investimento(monkeypatch, "sair")
    menu.carregar_jogo(persistencia.carregar_equipes())
    assert len(etapas) == 1 and recebidos == []
    assert _elenco_no_disco(jogo.nome_save) == na_web

    etapas = _terminal_com_investimento(monkeypatch, "")
    menu.carregar_jogo(persistencia.carregar_equipes())
    assert len(etapas) == 1
    assert recebidos == [na_web]
    assert len(_elenco_no_disco(jogo.nome_save)) == 16
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["temporada"] == 2028
