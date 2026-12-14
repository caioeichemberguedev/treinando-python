"""E-023-T21: gravar e retomar o jogo de ida na web.

Ao terminar a ida do jogador (e a volta com o agregado empatado), a web
grava a fase parcial (`campeonato.montar_fase_parcial`); carregar o save
remonta a fase (`retomar_fase_parcial`) sem resimular os bots nem somar
finanças/fãs de novo e continua na volta (ou nos pênaltis). Fechar a fase
apaga a fase parcial do save. Save travado, "Tentar salvar de novo" e a
tela de configurações também levam a fase parcial junto.

`DIR_SAVES` fica em `tmp_path` (fixture `saves_isolados` do
`tests/conftest.py`).
"""

import json

import pytest
from fastapi.testclient import TestClient

import campeonato
import persistencia
import web.estado as estado
from partida import MANDANTE, VISITANTE, Partida, Pesos
from web.main import app

client = TestClient(app)

CAMPEONATO = "Copa Teste"
JOGADOR = 905
ADVERSARIO = 906
SCRIPT_PARTIDA = "js/partida.js"


@pytest.fixture(autouse=True)
def equipes_de_teste(tmp_path, monkeypatch):
    """`equipes.json` de teste (4 times: o jogador e mais um confronto de
    bots) e nenhum jogo em memória."""
    dados = {
        CAMPEONATO: [
            {"id": 905, "nome": "Copa E", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 906, "nome": "Copa F", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 907, "nome": "Copa G", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 908, "nome": "Copa H", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
        ],
    }
    arquivo = tmp_path / "equipes.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))
    monkeypatch.setattr(estado, "_jogo_atual", None)
    yield
    estado.encerrar_jogo()


# --- auxiliares ---------------------------------------------------------------


def _motor_fixo(monkeypatch, placares_do_jogador):
    """Troca `campeonato.simular_partida`: os jogos do jogador devolvem, em
    ordem, `placares_do_jogador` (`(gols_mandante, gols_visitante)`, o
    último se repete), com os minutos dos gols; os jogos dos bots dão 2 x 0
    para o time de menor id, em casa ou fora (agregado 4 x 0, sem
    pênaltis)."""
    jogos_do_jogador = []

    def simular(mandante, visitante, pesos, rng=None):
        if JOGADOR in (mandante.id, visitante.id):
            indice = min(len(jogos_do_jogador), len(placares_do_jogador) - 1)
            gols_m, gols_v = placares_do_jogador[indice]
            jogos_do_jogador.append((mandante.id, visitante.id))
        elif mandante.id < visitante.id:
            gols_m, gols_v = 2, 0
        else:
            gols_m, gols_v = 0, 2
        gols = sorted(
            [(10 + 7 * i, MANDANTE) for i in range(gols_m)] + [(12 + 9 * i, VISITANTE) for i in range(gols_v)]
        )
        return Partida(mandante, visitante, gols_m, gols_v, gols)

    monkeypatch.setattr(campeonato, "simular_partida", simular)
    return jogos_do_jogador


def _novo_jogo():
    resposta = client.post(
        "/novo-jogo/time", data={"campeonato": CAMPEONATO, "time": str(JOGADOR)}, follow_redirects=False
    )
    assert resposta.status_code == 303
    assert client.get("/fase", follow_redirects=False).headers["location"] == "/fase/partida"
    return estado.obter_jogo()


def _jogar():
    resposta = client.post("/fase/partida/jogar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/partida"


def _ler_save(nome_save):
    return persistencia.carregar_jogo_salvo(nome_save)


def _carregar(nome_save):
    """"Reinicia o servidor" (descarta o jogo em memória) e carrega o save."""
    estado.encerrar_jogo()
    resposta = client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    return estado.obter_jogo()


def _confrontos_em_ids(confrontos):
    return [[c[0].id, c[1].id, c[2].id, c[3], c[4]] for c in confrontos]


def _financas_e_fas(times):
    return {time.id: (time.financas, time.fas) for time in times}


def _travar(monkeypatch):
    original = persistencia.salvar_jogo

    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    return original


# --- gravar a ida ---------------------------------------------------------------


def test_fim_da_ida_grava_a_fase_parcial_com_os_bots_e_a_ida(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 1)])
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    bots = _confrontos_em_ids(jogo.fase_atual["confrontos"])

    _jogar()

    dados = _ler_save(jogo.nome_save)
    parcial = dados["fase_parcial"]
    assert parcial is not None
    assert parcial["nome_fase"] == jogo.fase_atual["nome_fase"]
    assert parcial["confrontos"] == bots
    assert len(parcial["detalhes"]) == len(bots)
    assert parcial["pendente"] == {"id_a": time_a.id, "id_b": time_b.id, "ida": [2, 1], "volta": None}
    # A lista gravada é a da fase em jogo, e nenhuma fase foi fechada ainda.
    assert [time.id for time in dados["classificados"]] == [time.id for time in jogo.classificados]
    assert dados["fases_da_temporada"] == []
    assert jogo.ultimo_retrato[3] == parcial


def test_volta_empatada_grava_a_fase_parcial_com_a_volta(monkeypatch):
    _motor_fixo(monkeypatch, [(1, 0), (1, 0)])  # agregado 1 x 1
    jogo = _novo_jogo()

    _jogar()
    _jogar()

    parcial = _ler_save(jogo.nome_save)["fase_parcial"]
    assert parcial["pendente"]["ida"] == [1, 0]
    # Volta: time_b em casa venceu 1 x 0 → do ponto de vista de time_a, 0 x 1.
    assert parcial["pendente"]["volta"] == [0, 1]


def test_fechar_a_fase_apaga_a_fase_parcial_do_save(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 0), (0, 0)])
    jogo = _novo_jogo()

    _jogar()
    assert _ler_save(jogo.nome_save)["fase_parcial"] is not None
    _jogar()

    dados = _ler_save(jogo.nome_save)
    assert dados["fase_parcial"] is None
    assert len(dados["fases_da_temporada"]) == 1
    assert jogo.ultimo_retrato[3] is None


def test_fechar_a_fase_pelos_penaltis_apaga_a_fase_parcial(monkeypatch):
    _motor_fixo(monkeypatch, [(1, 1), (0, 0)])
    jogo = _novo_jogo()
    _jogar()
    _jogar()
    assert _ler_save(jogo.nome_save)["fase_parcial"]["pendente"]["volta"] == [0, 0]

    client.get("/fase/penaltis")
    while True:
        resposta = client.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)
        if resposta.headers["location"] == "/fase":
            break

    assert _ler_save(jogo.nome_save)["fase_parcial"] is None


# --- retomar --------------------------------------------------------------------


def test_carregar_depois_da_ida_continua_na_volta_com_o_placar_da_ida(monkeypatch):
    _motor_fixo(monkeypatch, [(3, 1)])
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()
    bots_antes = _confrontos_em_ids(jogo.fase_atual["confrontos"])
    financas_antes = _financas_e_fas(jogo.classificados)

    carregado = _carregar(jogo.nome_save)

    assert carregado is not jogo
    assert carregado.fase_atual is not None
    assert _confrontos_em_ids(carregado.fase_atual["confrontos"]) == bots_antes
    assert _financas_e_fas(carregado.classificados) == financas_antes
    pendente = carregado.fase_atual["confronto_pendente"]
    assert (pendente[0].id, pendente[1].id) == (time_a.id, time_b.id)
    ida = carregado.fase_atual["partidas_jogador"][0]
    assert (ida.mandante.id, ida.visitante.id, ida.gols_mandante, ida.gols_visitante) == (time_a.id, time_b.id, 3, 1)

    resposta = client.get("/fase", follow_redirects=False)
    assert resposta.headers["location"] == "/fase/partida"
    tela = client.get("/fase/partida")
    assert tela.status_code == 200
    assert "Começar jogo de volta" in tela.text
    assert "Jogo de ida" in tela.text
    assert 'data-placar="mandante">3<' in tela.text
    assert 'data-placar="visitante">1<' in tela.text


def test_carregar_nao_resimula_os_bots(monkeypatch):
    jogos_do_jogador = _motor_fixo(monkeypatch, [(1, 0)])
    jogo = _novo_jogo()
    _jogar()

    chamadas = []
    original = campeonato.simular_partida

    def espiao(*args, **kwargs):
        chamadas.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(campeonato, "simular_partida", espiao)
    _carregar(jogo.nome_save)
    client.get("/fase", follow_redirects=False)
    client.get("/fase/partida")

    assert chamadas == []
    assert len(jogos_do_jogador) == 1


def test_volta_depois_de_retomar_fecha_a_fase_com_os_bots_do_save(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 0), (0, 1)])  # agregado 3 x 0 para time_a
    jogo = _novo_jogo()
    _jogar()
    bots = _confrontos_em_ids(jogo.fase_atual["confrontos"])
    carregado = _carregar(jogo.nome_save)
    financas_retomadas = _financas_e_fas(carregado.classificados)

    _jogar()

    assert carregado.fase_atual["confronto_pendente"] is None
    dados = _ler_save(carregado.nome_save)
    assert dados["fase_parcial"] is None
    fase = dados["fases_da_temporada"][0]
    assert fase["confrontos"][: len(bots)] == bots
    assert len(fase["detalhes"]) == len(fase["confrontos"])
    jogos_do_jogador = fase["detalhes"][-1]["jogos"]
    assert [jogo_[2:] for jogo_ in jogos_do_jogador] == [[2, 0], [0, 1]]
    # Só o confronto do jogador mexeu em finanças/fãs depois de carregar.
    ids_do_jogador = set(fase["confrontos"][-1][:2])
    depois = _financas_e_fas(carregado.classificados)
    for id_time, valores in financas_retomadas.items():
        if id_time not in ids_do_jogador:
            assert depois[id_time] == valores


def test_carregar_depois_da_volta_empatada_vai_direto_aos_penaltis(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 2), (1, 1)])
    jogo = _novo_jogo()
    _jogar()
    _jogar()

    carregado = _carregar(jogo.nome_save)

    assert len(carregado.fase_atual["partidas_jogador"]) == 2
    resposta = client.get("/fase", follow_redirects=False)
    assert resposta.headers["location"] == "/fase/penaltis"
    assert client.get("/fase/penaltis").status_code == 200
    resposta_partida = client.get("/fase/partida")
    assert "Ir para os pênaltis" in resposta_partida.text


def test_partida_retomada_nao_carrega_o_relogio_ao_vivo(monkeypatch):
    _motor_fixo(monkeypatch, [(0, 0)])
    jogo = _novo_jogo()
    _jogar()
    # Jogada agora (com os minutos): o relógio ao vivo é carregado.
    assert SCRIPT_PARTIDA in client.get("/fase/partida").text

    _carregar(jogo.nome_save)
    tela = client.get("/fase/partida")

    # Ida 0 x 0 vinda do save: sem minutos, sem relógio — nem no 0 x 0.
    assert SCRIPT_PARTIDA not in tela.text


def test_volta_jogada_depois_de_retomar_carrega_o_relogio(monkeypatch):
    _motor_fixo(monkeypatch, [(1, 1), (2, 0)])
    jogo = _novo_jogo()
    _jogar()
    _carregar(jogo.nome_save)

    _jogar()

    assert SCRIPT_PARTIDA in client.get("/fase/partida").text


def test_carregar_save_do_terminal_com_fase_parcial(monkeypatch):
    """Fase parcial gravada pelo terminal (mesmo formato, via
    `persistencia.salvar_jogo`) também é retomada na web."""
    # A ida veio do "terminal": a 1ª partida simulada do jogador é a volta.
    _motor_fixo(monkeypatch, [(0, 0)])
    times = persistencia.carregar_equipes()[CAMPEONATO]
    por_id = {time.id: time for time in times}
    jogador, adversario = por_id[JOGADOR], por_id[ADVERSARIO]
    bot = campeonato.simular_confronto(por_id[907], por_id[908], Pesos())
    ida = Partida(jogador, adversario, 1, 0)
    nome_fase = f"{campeonato.nome_da_fase(2)} - {CAMPEONATO}"
    parcial = campeonato.montar_fase_parcial(nome_fase, [bot], (jogador, adversario), [ida])
    classificados = [jogador, adversario, por_id[907], por_id[908]]
    persistencia.salvar_jogo(
        "7_1_1_2026", CAMPEONATO, jogador, 2026, classificados, [], [], pesos=Pesos(), fase_parcial=parcial
    )

    carregado = _carregar("7_1_1_2026")

    assert _confrontos_em_ids(carregado.fase_atual["confrontos"]) == [[907, 908, 907, 4, 0]]
    assert client.get("/fase", follow_redirects=False).headers["location"] == "/fase/partida"
    assert "Começar jogo de volta" in client.get("/fase/partida").text
    _jogar()
    dados = _ler_save("7_1_1_2026")
    assert dados["fase_parcial"] is None
    assert len(dados["fases_da_temporada"]) == 1


# --- save travado e configurações ---------------------------------------------


def test_save_travado_na_ida_fica_pendente_e_tentar_de_novo_grava_a_fase_parcial(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 1)])
    jogo = _novo_jogo()
    original = _travar(monkeypatch)

    _jogar()

    assert jogo.save_pendente is not None
    parcial_pendente = jogo.save_pendente[3]
    assert parcial_pendente["pendente"]["ida"] == [2, 1]
    tela = client.get("/fase/partida")
    assert tela.status_code == 200
    assert persistencia.MENSAGEM_SAVE_TRAVADO in tela.text
    assert _ler_save(jogo.nome_save)["fase_parcial"] is None

    monkeypatch.setattr(persistencia, "salvar_jogo", original)
    resposta = client.post("/carreira/salvar", follow_redirects=False)

    assert resposta.status_code == 303
    assert jogo.save_pendente is None
    assert _ler_save(jogo.nome_save)["fase_parcial"] == parcial_pendente


def test_configuracoes_depois_da_ida_regravam_a_fase_parcial(monkeypatch):
    _motor_fixo(monkeypatch, [(1, 0)])
    jogo = _novo_jogo()
    _jogar()
    parcial = _ler_save(jogo.nome_save)["fase_parcial"]

    resposta = client.post(
        "/carreira/configuracoes",
        data={"peso_forca": "9", "peso_financas": "1", "peso_torcida": "2", "peso_mando": "3"},
        follow_redirects=False,
    )

    assert resposta.status_code == 303
    dados = _ler_save(jogo.nome_save)
    assert dados["pesos"] == Pesos(forca=9, financas=1, torcida=2, mando=3)
    assert dados["fase_parcial"] == parcial


def test_configuracoes_depois_de_carregar_nao_apagam_a_fase_parcial(monkeypatch):
    """Carregar não grava; o `ultimo_retrato` lido do save precisa trazer a
    fase parcial para as configurações não apagarem o jogo de ida."""
    _motor_fixo(monkeypatch, [(1, 0)])
    jogo = _novo_jogo()
    _jogar()
    parcial = _ler_save(jogo.nome_save)["fase_parcial"]
    carregado = _carregar(jogo.nome_save)
    assert carregado.ultimo_retrato[3] == parcial

    client.post(
        "/carreira/configuracoes",
        data={"peso_forca": "0", "peso_financas": "0", "peso_torcida": "0", "peso_mando": "10"},
        follow_redirects=False,
    )

    dados = _ler_save(carregado.nome_save)
    assert dados["pesos"] == Pesos(forca=0, financas=0, torcida=0, mando=10)
    assert dados["fase_parcial"] == parcial


# --- casos de borda -------------------------------------------------------------


def test_volta_depois_de_retomar_tem_o_mando_invertido(monkeypatch):
    jogos_do_jogador = _motor_fixo(monkeypatch, [(1, 0), (0, 0)])
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()
    _carregar(jogo.nome_save)

    _jogar()

    # Ida com time_a em casa; a volta (depois de carregar) com time_b em casa.
    assert jogos_do_jogador == [(time_a.id, time_b.id), (time_b.id, time_a.id)]


def test_gets_depois_de_carregar_com_fase_parcial_nao_gravam(monkeypatch):
    _motor_fixo(monkeypatch, [(2, 1)])
    jogo = _novo_jogo()
    _jogar()
    _carregar(jogo.nome_save)

    gravacoes = []
    original = persistencia.salvar_jogo

    def espiao(*args, **kwargs):
        gravacoes.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(persistencia, "salvar_jogo", espiao)
    for url in ("/fase/partida", "/carreira", "/historico", "/carreira/configuracoes", "/"):
        assert client.get(url).status_code == 200, url
    assert client.get("/fase", follow_redirects=False).status_code == 303

    assert gravacoes == []


def test_registrar_vitoria_e_eliminacao_nao_duplicam_ao_retomar(monkeypatch):
    """Finanças/fãs: memória antes de carregar == save == memória depois
    de carregar e navegar."""
    _motor_fixo(monkeypatch, [(1, 1)])
    jogo = _novo_jogo()
    _jogar()
    antes = _financas_e_fas(jogo.classificados)
    no_save = _financas_e_fas(_ler_save(jogo.nome_save)["classificados"])

    carregado = _carregar(jogo.nome_save)
    client.get("/fase", follow_redirects=False)
    client.get("/fase/partida")

    assert no_save == antes
    assert _financas_e_fas(carregado.classificados) == antes


def test_retomar_com_bye_mantem_o_bye_nos_proximos(tmp_path, monkeypatch):
    """5 times: o bye avança direto e continua nos proximos ao retomar."""
    dados = {
        CAMPEONATO: [
            {"id": 900 + i, "nome": f"Copa {i}", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50}
            for i in range(4, 9)
        ],
    }
    arquivo = tmp_path / "equipes_bye.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))
    _motor_fixo(monkeypatch, [(2, 0), (0, 1)])  # agregado 3 x 0
    for _ in range(50):  # sorteio: recomeça até o jogador não ficar com o bye
        client.post("/novo-jogo/time", data={"campeonato": CAMPEONATO, "time": str(JOGADOR)})
        if client.get("/fase", follow_redirects=False).headers.get("location") == "/fase/partida":
            break
    jogo = estado.obter_jogo()
    _jogar()
    proximos_antes = [time.id for time in jogo.fase_atual["proximos"]]

    carregado = _carregar(jogo.nome_save)

    assert [time.id for time in carregado.fase_atual["proximos"]] == proximos_antes
    _jogar()
    assert carregado.fase_atual["confronto_pendente"] is None
    assert len(carregado.fase_atual["proximos"]) == 3
    assert _ler_save(carregado.nome_save)["fase_parcial"] is None


def test_ida_da_web_e_retomada_pelo_terminal(monkeypatch):
    """menu.carregar_jogo repassa a fase parcial gravada pela web para
    rodar_temporada, e ela remonta com os mesmos bots e a mesma ida."""
    import menu

    _motor_fixo(monkeypatch, [(3, 2)])
    jogo = _novo_jogo()
    _jogar()
    bots = _confrontos_em_ids(jogo.fase_atual["confrontos"])
    nome_save = jogo.nome_save
    estado.encerrar_jogo()

    capturado = {}

    def falso_rodar_temporada(*args):
        capturado["args"] = args

    monkeypatch.setattr(menu, "escolher_save", lambda _acao: nome_save)
    monkeypatch.setattr(menu, "rodar_temporada", falso_rodar_temporada)
    menu.carregar_jogo(persistencia.carregar_equipes())

    args = capturado["args"]
    classificados, fase_parcial = args[4], args[9]
    assert fase_parcial is not None
    _nome, confrontos, _pendente, _proximos, partidas = campeonato.retomar_fase_parcial(classificados, fase_parcial)
    assert _confrontos_em_ids(confrontos) == bots
    assert [(p.gols_mandante, p.gols_visitante) for p in partidas] == [(3, 2)]


def test_fase_parcial_inconsistente_ao_carregar(monkeypatch):
    """Fase parcial com id que não está nos classificados = save inválido:
    404 (como save não encontrado), sem 500 e sem trocar o jogo em
    memória — nem deixá-lo meio carregado."""
    _motor_fixo(monkeypatch, [(1, 0)])
    times = persistencia.carregar_equipes()[CAMPEONATO]
    por_id = {time.id: time for time in times}
    jogador, adversario = por_id[JOGADOR], por_id[ADVERSARIO]
    bot = campeonato.simular_confronto(por_id[907], por_id[908], Pesos())
    nome_fase = f"{campeonato.nome_da_fase(2)} - {CAMPEONATO}"
    parcial = campeonato.montar_fase_parcial(
        nome_fase, [bot], (jogador, adversario), [Partida(jogador, adversario, 1, 0)]
    )
    # Classificados sem 907/908: a fase parcial aponta para times ausentes.
    persistencia.salvar_jogo(
        "8_1_1_2026", CAMPEONATO, jogador, 2026, [jogador, adversario], [], [], pesos=Pesos(),
        fase_parcial=parcial,
    )
    estado.encerrar_jogo()
    cliente = TestClient(app, raise_server_exceptions=False)

    resposta = cliente.post("/saves/8_1_1_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 404
    assert estado.obter_jogo() is None

    # Com um jogo em andamento, ele continua intacto depois da tentativa.
    jogo = _novo_jogo()
    fase_antes = jogo.fase_atual
    resposta = cliente.post("/saves/8_1_1_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 404
    assert estado.obter_jogo() is jogo
    assert jogo.fase_atual is fase_antes
    assert jogo.nome_save != "8_1_1_2026"
