import json
import os
import random
import re

import pytest
from fastapi.testclient import TestClient

import campeonato
import catalogo
import persistencia
import web.estado as estado
from investimento import dinheiro_disponivel
from partida import Partida, Pesos
from web.main import app

client = TestClient(app)


def _partida_sem_gols(mandante, visitante, pesos, rng=None):
    """`simular_partida` falso: sempre 0x0 (agregado empatado)."""
    return Partida(mandante, visitante, 0, 0)


def _empatar_confronto_do_jogador():
    """Leva o confronto do jogador à disputa de pênaltis (E-023): monta a
    fase (`GET /fase`) e joga a ida e a volta por `POST /fase/partida/jogar`
    com o motor trocado por 0x0 — agregado empatado."""
    client.get("/fase", follow_redirects=False)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(campeonato, "simular_partida", _partida_sem_gols)
        for _ in range(2):
            assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 303


def _resolver_disputa_penaltis_ate_o_fim(canto="1"):
    """Sequência de `POST /fase/penaltis` com o mesmo `canto` a cada
    cobrança, até a disputa terminar e o fluxo redirecionar de volta pra
    `/fase`. Usado quando o teste só precisa que a disputa termine (vitória
    ou derrota do time do jogador não importam), sem controlar o resultado.
    Pressupõe a ida e a volta já jogadas com o agregado empatado.
    """
    client.get("/fase/penaltis")  # garante que a disputa foi criada
    while True:
        resposta = client.post("/fase/penaltis", data={"canto": canto}, follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/fase":
            return resposta
        assert resposta.headers["location"] == "/fase/penaltis"


def _passar_pela_fase_atual():
    """Segue o fluxo padrão de uma fase: `GET /fase`; enquanto o confronto
    do jogador estiver pendente, joga a ida e a volta (`/fase/partida`) e,
    se o agregado empatar, a disputa de pênaltis. Retorna a resposta final
    de `GET /fase` (200).
    """
    resposta = client.get("/fase", follow_redirects=False)
    while resposta.status_code == 303:
        destino = resposta.headers["location"]
        if destino == "/fase/partida":
            assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 303
        else:
            assert destino == "/fase/penaltis"
            _resolver_disputa_penaltis_ate_o_fim()
        resposta = client.get("/fase", follow_redirects=False)
    assert resposta.status_code == 200
    return resposta


@pytest.fixture(autouse=True)
def equipes_de_teste(tmp_path, monkeypatch):
    """Isola os testes de um `equipes.json` de teste (nunca o real do
    projeto) e reseta o "jogo em andamento" em memória entre os testes.
    """
    dados = {
        "Campeonato Teste": [
            {"id": 901, "nome": "Time A", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 902, "nome": "Time B", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
        ],
        "Outro Campeonato": [
            {"id": 903, "nome": "Time C", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 904, "nome": "Time D", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
        ],
        "Copa Teste": [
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


def test_tela_novo_jogo_lista_campeonatos():
    resposta = client.get("/novo-jogo")

    assert resposta.status_code == 200
    assert "Campeonato Teste" in resposta.text
    assert "Outro Campeonato" in resposta.text


def test_escolher_campeonato_valido_mostra_os_times_certos():
    resposta = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"}, follow_redirects=False)

    assert resposta.status_code == 200
    assert "Time A" in resposta.text
    assert "Time B" in resposta.text
    assert "Time C" not in resposta.text


def test_escolher_campeonato_inexistente_retorna_404():
    resposta = client.post("/novo-jogo", data={"campeonato": "Campeonato Fantasma"})

    assert resposta.status_code == 404


def test_escolher_time_valido_redireciona_e_preenche_o_estado():
    resposta = client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": "901"},
        follow_redirects=False,
    )

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase"

    jogo = estado.obter_jogo()
    assert jogo is not None
    assert jogo.campeonato == "Campeonato Teste"
    assert jogo.time_escolhido.id == 901
    assert jogo.time_escolhido.nome == "Time A"
    assert jogo.temporada == 2026
    assert {str(time) for time in jogo.classificados} == {"Time A", "Time B"}


def test_escolher_time_inexistente_retorna_404():
    resposta = client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": "999"},
    )

    assert resposta.status_code == 404


def test_escolher_time_de_outro_campeonato_retorna_404():
    resposta = client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": "903"},
    )

    assert resposta.status_code == 404


@pytest.mark.parametrize("valor", ["abc", "Time A", ""])
def test_escolher_time_com_id_nao_numerico_nunca_da_500(valor):
    resposta = client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": valor},
    )

    assert resposta.status_code in (404, 422)
    assert estado.obter_jogo() is None


def test_escolher_campeonato_usa_o_id_como_valor_do_radio():
    resposta = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"})

    assert 'value="901"' in resposta.text
    assert 'value="902"' in resposta.text
    assert 'value="Time A"' not in resposta.text


def test_fase_sem_jogo_em_andamento_retorna_404():
    resposta = client.get("/fase")

    assert resposta.status_code == 404


def test_seguir_fase_sem_jogo_em_andamento_retorna_404():
    resposta = client.post("/fase/seguir")

    assert resposta.status_code == 404


def test_campeao_sem_jogo_definido_retorna_404():
    resposta = client.get("/campeao")

    assert resposta.status_code == 404


def test_fase_com_confronto_do_jogador_redireciona_para_a_partida():
    """Enquanto o confronto do jogador não foi decidido, GET /fase não
    exibe a fase — redireciona pra /fase/partida (ida e volta, E-023).
    """
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})

    resposta = client.get("/fase", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/partida"


def test_fase_com_agregado_empatado_redireciona_para_os_penaltis():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _empatar_confronto_do_jogador()

    resposta = client.get("/fase", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/penaltis"


def test_tela_penaltis_mostra_o_placar_e_pede_a_escolha_do_jogador():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _empatar_confronto_do_jogador()

    resposta = client.get("/fase/penaltis")

    assert resposta.status_code == 200
    assert "Time A" in resposta.text
    assert "Time B" in resposta.text
    assert "canto" in resposta.text.lower()


def test_penaltis_sem_disputa_em_andamento_retorna_404():
    resposta = client.post("/fase/penaltis", data={"canto": "1"})

    assert resposta.status_code == 404


def _iniciar_disputa_de_teste():
    """Começa um jogo com 2 times e abre a disputa de pênaltis do jogador.
    Retorna o estado da disputa (`jogo.disputa_penaltis["estado"]`).
    """
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _empatar_confronto_do_jogador()
    client.get("/fase/penaltis")
    return estado.obter_jogo().disputa_penaltis["estado"]


def _placar_da_disputa(estado_disputa):
    return (
        estado_disputa["gols_a"],
        estado_disputa["gols_b"],
        list(estado_disputa["sequencia_a"]),
        list(estado_disputa["sequencia_b"]),
    )


def test_penaltis_sem_escolha_volta_com_aleatorio_marcado_sem_cobrar():
    estado_disputa = _iniciar_disputa_de_teste()
    antes = _placar_da_disputa(estado_disputa)

    resposta = client.post("/fase/penaltis", data={}, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/penaltis?aleatorio=1"
    assert _placar_da_disputa(estado_disputa) == antes


def test_tela_penaltis_com_param_aleatorio_marca_a_opcao():
    _iniciar_disputa_de_teste()

    com_param = client.get("/fase/penaltis?aleatorio=1")
    sem_param = client.get("/fase/penaltis")

    assert com_param.status_code == 200
    assert _radios_marcados(com_param.text) == ["aleatorio"]
    assert sem_param.status_code == 200
    assert _radios_marcados(sem_param.text) == []


def _radios_de_canto(html):
    """Lista as tags `<input type="radio" name="canto" ...>` do HTML."""
    return re.findall(r'<input\b[^>]*type="radio"[^>]*name="canto"[^>]*>', html)


def _radios_marcados(html):
    """Valores dos radios de canto que vêm com o atributo `checked`."""
    marcados = []
    for tag in _radios_de_canto(html):
        if re.search(r"\schecked\b", tag):
            marcados.append(re.search(r'value="([^"]*)"', tag).group(1))
    return marcados


def test_tela_penaltis_lista_os_quatro_radios_de_canto():
    _iniciar_disputa_de_teste()

    resposta = client.get("/fase/penaltis")

    valores = [re.search(r'value="([^"]*)"', tag).group(1) for tag in _radios_de_canto(resposta.text)]
    assert valores == ["1", "2", "3", "aleatorio"]


def test_tela_penaltis_nao_tem_radios_obrigatorios():
    _iniciar_disputa_de_teste()

    resposta = client.get("/fase/penaltis")

    radios = _radios_de_canto(resposta.text)
    assert radios
    assert all("required" not in tag for tag in radios)
    assert "required" not in resposta.text


def test_penaltis_canto_vazio_equivale_a_nao_escolher():
    """`canto=""` é tratado igual ao campo ausente: volta com Aleatório marcado."""
    estado_disputa = _iniciar_disputa_de_teste()

    resposta = client.post("/fase/penaltis", data={"canto": ""}, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/penaltis?aleatorio=1"
    assert estado_disputa["sequencia_a"] == []
    assert estado_disputa["sequencia_b"] == []
    assert estado_disputa["gols_a"] == 0
    assert estado_disputa["gols_b"] == 0


@pytest.mark.parametrize("canto", ["1", "2", "3"])
def test_penaltis_canto_escolhido_e_usado_no_chute(monkeypatch, canto):
    estado_disputa = _iniciar_disputa_de_teste()
    monkeypatch.setattr(random, "randint", lambda a, b: int(canto))  # goleiro adivinha

    resposta = client.post("/fase/penaltis", data={"canto": canto}, follow_redirects=False)

    assert resposta.status_code == 303
    assert estado_disputa["sequencia_a"] == ["🔴"]
    assert estado_disputa["gols_a"] == 0


def test_penaltis_aleatorio_na_vez_do_goleiro_aplica_cobranca_do_adversario(monkeypatch):
    estado_disputa = _iniciar_disputa_de_teste()
    client.post("/fase/penaltis", data={"canto": "1"})
    assert len(estado_disputa["sequencia_a"]) == 1  # agora é a vez do goleiro
    antes_a = list(estado_disputa["sequencia_a"])
    valores = iter([2, 2])  # chute do adversário no 2, goleiro sorteado no 2 → defesa
    monkeypatch.setattr(random, "randint", lambda a, b: next(valores))

    resposta = client.post("/fase/penaltis", data={"canto": "aleatorio"}, follow_redirects=False)

    assert resposta.status_code == 303
    assert estado_disputa["sequencia_a"] == antes_a
    assert estado_disputa["sequencia_b"] == ["🔴"]
    assert estado_disputa["gols_b"] == 0


def test_penaltis_sem_escolha_na_vez_do_goleiro_nao_aplica_cobranca():
    estado_disputa = _iniciar_disputa_de_teste()
    client.post("/fase/penaltis", data={"canto": "1"})
    antes = _placar_da_disputa(estado_disputa)

    resposta = client.post("/fase/penaltis", data={}, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/penaltis?aleatorio=1"
    assert _placar_da_disputa(estado_disputa) == antes
    tela = client.get("/fase/penaltis?aleatorio=1")
    assert _radios_marcados(tela.text) == ["aleatorio"]
    assert "Defender" in tela.text


def test_penaltis_aleatorio_sorteia_e_aplica_uma_cobranca(monkeypatch):
    estado_disputa = _iniciar_disputa_de_teste()
    valores = iter([1, 2])  # chute no 1, goleiro pula no 2 → gol
    monkeypatch.setattr(random, "randint", lambda a, b: next(valores))

    resposta = client.post("/fase/penaltis", data={"canto": "aleatorio"}, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/penaltis"
    assert len(estado_disputa["sequencia_a"]) == 1
    assert len(estado_disputa["sequencia_b"]) == 0
    assert estado_disputa["gols_a"] == 1


@pytest.mark.parametrize("canto", ["4", "x"])
def test_penaltis_canto_invalido_retorna_400(canto):
    _iniciar_disputa_de_teste()

    resposta = client.post("/fase/penaltis", data={"canto": canto})

    assert resposta.status_code == 400


def test_penaltis_sem_escolha_e_sem_disputa_retorna_404():
    resposta = client.post("/fase/penaltis", data={}, follow_redirects=False)

    assert resposta.status_code == 404


def test_botao_da_tela_de_penaltis_conforme_a_vez():
    estado_disputa = _iniciar_disputa_de_teste()

    vez_do_chute = client.get("/fase/penaltis")
    assert len(estado_disputa["sequencia_a"]) == len(estado_disputa["sequencia_b"])  # vez do jogador chutar
    assert "Cobrar" in vez_do_chute.text
    assert "Defender" not in vez_do_chute.text

    client.post("/fase/penaltis", data={"canto": "1"})
    vez_do_goleiro = client.get("/fase/penaltis")
    assert len(estado_disputa["sequencia_a"]) > len(estado_disputa["sequencia_b"])  # vez do goleiro
    assert "Defender" in vez_do_goleiro.text


def test_seguir_fase_com_confronto_pendente_retorna_400():
    """Não dá pra seguir de fase com o confronto do jogador ainda em
    aberto — precisa passar pela disputa de pênaltis primeiro.
    """
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    client.get("/fase")  # monta a fase (confronto_pendente ainda não decidido)

    resposta = client.post("/fase/seguir")

    assert resposta.status_code == 400


def test_fase_mostra_o_nome_da_fase_e_os_confrontos():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})

    resposta = _passar_pela_fase_atual()

    assert "Final" in resposta.text
    assert "Time A" in resposta.text
    assert "Time B" in resposta.text


def test_fase_repetida_nao_recalcula_o_resultado():
    """GET /fase repetido (sem passar por /fase/seguir), depois do
    confronto do jogador decidido, tem que mostrar sempre o mesmo resultado
    já fechado, sem sortear de novo a cada request.
    """
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()

    primeira = client.get("/fase")
    segunda = client.get("/fase")

    # O id do clipPath de cada escudo é único por render (contador em
    # web/escudo.py), então é normalizado antes de comparar.
    def sem_ids_de_escudo(html):
        return re.sub(r"escudo-clip-\d+", "escudo-clip-N", html)

    assert sem_ids_de_escudo(primeira.text) == sem_ids_de_escudo(segunda.text)


def test_penaltis_corte_antecipado_decide_o_confronto_do_jogador(monkeypatch):
    """Mesmo cenário de corte antecipado de
    `tests/test_penaltis.py::test_disputa_encerra_antecipadamente_quando_alcance_e_impossivel`,
    dirigido via `/fase/penaltis`: o time do jogador abre 3x0 (sempre acerta
    o chute, o goleiro adversário nunca defende; o goleiro do jogador
    sempre defende o adversário) e a disputa termina sem completar as 5
    rodadas, sem depender de qual lado do par o jogador caiu.

    Usa a "Copa Teste" (4 times): a 1ª fase não é a final, então vencer nos
    pênaltis não pode contar título (desde o E-018 a final coroa o campeão
    assim que fica decidida).
    """
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})
    _empatar_confronto_do_jogador()
    client.get("/fase/penaltis")  # garante que a disputa foi criada antes do monkeypatch

    valores = iter([1, 2, 1, 1] * 3)
    monkeypatch.setattr(random, "randint", lambda a, b: next(valores))

    resposta = None
    for _ in range(6):
        resposta = client.post("/fase/penaltis", data={"canto": "aleatorio"}, follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/fase":
            break
        assert resposta.headers["location"] == "/fase/penaltis"

    assert resposta.headers["location"] == "/fase"

    jogo = estado.obter_jogo()
    # O confronto do jogador entra por último (depois do resolvido sozinho).
    time_a, time_b, vencedor, gols_a, gols_b, detalhe = jogo.fase_atual["confrontos"][-1]
    assert vencedor.id == 905
    assert vencedor.titulos == 0  # título só é contado no campeão da temporada
    assert jogo.campeao is None
    assert (gols_a, gols_b) == (0, 0)  # agregado das 2 partidas 0x0
    if time_a.id == 905:
        assert detalhe["penaltis"] == (3, 0)
    else:
        assert detalhe["penaltis"] == (0, 3)


def test_fluxo_completo_ate_o_campeao_com_dois_times():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})

    resposta_fase = _passar_pela_fase_atual()
    assert resposta_fase.status_code == 200

    resposta_seguir = client.post("/fase/seguir", follow_redirects=False)
    assert resposta_seguir.status_code == 303
    assert resposta_seguir.headers["location"] == "/campeao"

    resposta_campeao = client.get("/campeao")
    assert resposta_campeao.status_code == 200
    assert "Campeão" in resposta_campeao.text
    assert "Time A" in resposta_campeao.text or "Time B" in resposta_campeao.text

    jogo = estado.obter_jogo()
    assert jogo.campeao.id in (901, 902)
    assert jogo.campeao.titulos == 1


def test_fluxo_completo_ate_o_campeao_com_quatro_times():
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})

    ids_esperados = {905, 906, 907, 908}
    rodadas = 0

    while True:
        resposta_fase = _passar_pela_fase_atual()
        assert resposta_fase.status_code == 200

        resposta_seguir = client.post("/fase/seguir", follow_redirects=False)
        assert resposta_seguir.status_code == 303
        rodadas += 1

        if resposta_seguir.headers["location"] == "/campeao":
            break

        assert resposta_seguir.headers["location"] == "/carreira"
        assert rodadas < 5, "Temporada com 4 times não deveria levar mais de 2 fases pra terminar."

    resposta_campeao = client.get("/campeao")
    assert resposta_campeao.status_code == 200
    assert "Campeão" in resposta_campeao.text

    jogo = estado.obter_jogo()
    assert jogo.campeao.id in ids_esperados
    assert rodadas == 2


def test_campeao_acumula_a_temporada_concluida_no_historico():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    jogo = estado.obter_jogo()
    assert len(jogo.historico) == 1
    assert jogo.historico[0]["temporada"] == 2026
    assert jogo.historico[0]["campeao"] == jogo.campeao.id


def test_historico_da_temporada_guarda_ids_e_nao_objetos_equipe():
    """Com 4 times (2 fases), o histórico gravado ao chegar em /campeao usa
    o formato de ids do save: campeão `int` e confrontos `[int, int, int,
    int, int]`. `fases_da_temporada` já guarda esse mesmo formato (E-014),
    então o histórico recebe uma cópia idêntica, sem converter de novo.
    """
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})
    while True:
        _passar_pela_fase_atual()
        resposta = client.post("/fase/seguir", follow_redirects=False)
        if resposta.headers["location"] == "/campeao":
            break

    jogo = estado.obter_jogo()
    registro = jogo.historico[-1]
    assert type(registro["campeao"]) is int
    assert registro["campeao"] == jogo.campeao.id
    assert len(registro["fases"]) == 2
    ids_validos = {905, 906, 907, 908}
    assert registro["fases"] == jogo.fases_da_temporada
    assert registro["fases"] is not jogo.fases_da_temporada
    for fase in registro["fases"]:
        for confronto in fase["confrontos"]:
            assert isinstance(confronto, list)
            assert len(confronto) == 5
            assert all(type(valor) is int for valor in confronto)
            assert set(confronto[:3]) <= ids_validos
    assert json.loads(json.dumps(jogo.historico)) == jogo.historico
    assert json.loads(json.dumps(jogo.fases_da_temporada)) == jogo.fases_da_temporada


def test_fase_decidida_nos_penaltis_entra_em_ids_com_o_placar_da_disputa():
    """E-014: o confronto do jogador, decidido nos pênaltis, entra em
    `fases_da_temporada` já em ids, por último, com o placar da disputa."""
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})
    client.get("/fase", follow_redirects=False)
    jogo = estado.obter_jogo()
    pendente = jogo.fase_atual["confronto_pendente"]
    assert pendente is not None
    ids_pendente = {pendente[0].id, pendente[1].id}

    _empatar_confronto_do_jogador()
    _resolver_disputa_penaltis_ate_o_fim()

    assert len(jogo.fases_da_temporada) == 1
    fase = jogo.fases_da_temporada[0]
    assert fase["nome_fase"] == jogo.fase_atual["nome_fase"]
    assert len(fase["confrontos"]) == 2
    assert len(fase["detalhes"]) == 2
    for confronto, detalhe in zip(fase["confrontos"], fase["detalhes"]):
        assert type(confronto) is list
        assert all(type(valor) is int for valor in confronto)
        assert confronto[2] in confronto[:2]
        assert (confronto[3] != confronto[4]) == (detalhe["penaltis"] is None)
    ultimo = fase["confrontos"][-1]
    assert set(ultimo[:2]) == ids_pendente
    assert ultimo[3:] == [0, 0]  # agregado 0x0
    pen_a, pen_b = fase["detalhes"][-1]["penaltis"]
    vencedor = ultimo[0] if pen_a > pen_b else ultimo[1]
    assert ultimo[2] == vencedor
    assert vencedor in {time.id for time in jogo.fase_atual["proximos"]}


def test_historico_coroado_nao_muda_ao_comecar_a_proxima_temporada():
    """A cópia das fases que vai para o histórico não pode depender da lista
    `fases_da_temporada`: limpar/encher a lista na temporada seguinte não
    altera o registro da temporada já coroada."""
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})
    while True:
        _passar_pela_fase_atual()
        resposta = client.post("/fase/seguir", follow_redirects=False)
        if resposta.headers["location"] == "/campeao":
            break
    jogo = estado.obter_jogo()
    registro_antes = json.dumps(jogo.historico)

    jogo.fases_da_temporada.append({"nome_fase": "Intrusa", "confrontos": []})
    assert json.dumps(jogo.historico) == registro_antes
    jogo.fases_da_temporada.pop()

    client.post("/campeao/continuar")
    assert jogo.fases_da_temporada == []
    _passar_pela_fase_atual()

    assert json.dumps(jogo.historico[:1]) == registro_antes
    assert len(jogo.historico[0]["fases"]) == 2
    assert len(jogo.fases_da_temporada) == 1


def test_continuar_para_proxima_temporada_sem_campeao_definido_retorna_404():
    resposta = client.post("/campeao/continuar")

    assert resposta.status_code == 404


def test_continuar_para_proxima_temporada_reinicia_o_ciclo():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    resposta = client.post("/campeao/continuar", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"

    jogo = estado.obter_jogo()
    assert jogo.temporada == 2027
    assert jogo.campeao is None
    assert jogo.fase_atual is None
    assert jogo.fases_da_temporada == []
    assert {str(time) for time in jogo.classificados} == {"Time A", "Time B"}

    # A nova temporada segue o fluxo normal (inclusive pênaltis do jogador de novo).
    resposta_fase = _passar_pela_fase_atual()
    assert resposta_fase.status_code == 200


def test_continuar_para_proxima_temporada_preserva_a_progressao_das_equipes():
    """Finanças/fãs/títulos ganhos durante a temporada não podem se perder ao
    continuar pra próxima: o roster completo do campeonato
    (`jogo.times_do_campeonato`) precisa ser reaproveitado por identidade, e
    não recarregado do zero a partir de `equipes.json`.
    """
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    jogo = estado.obter_jogo()
    campeao = jogo.campeao
    financas_apos_titulo = campeao.financas
    assert financas_apos_titulo > 1_000_000  # prêmio de vitória + prêmio de título, somados ao valor inicial

    disponivel = dinheiro_disponivel(campeao)
    client.post("/campeao/continuar")

    jogo = estado.obter_jogo()
    equipe_na_nova_temporada = next(time for time in jogo.classificados if time == campeao)
    assert equipe_na_nova_temporada is campeao  # mesmo objeto, progressão preservada
    # O campeão pode ser o rival, que investe na virada (E-024): o saldo parte
    # do que ele ganhou, menos o que gastou.
    resumo = jogo.resumo_investimento
    evolucao = next(e for e in [resumo["jogador"], *resumo["rivais"]] if e.id_time == campeao.id)
    assert equipe_na_nova_temporada.financas == disponivel - evolucao.gasto


def test_completar_duas_temporadas_acumula_dois_itens_no_historico():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    client.post("/fase/seguir")
    client.post("/campeao/continuar")

    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    jogo = estado.obter_jogo()
    assert len(jogo.historico) == 2
    assert jogo.historico[0]["temporada"] == 2026
    assert jogo.historico[1]["temporada"] == 2027


# --- Escudos nas telas de jogo (ID-005-T4) ---

CORES_TIME_A = ["#123456", "#ABCDEF", "#0F0F0F"]
CORES_TIME_B = ["#FEDCBA", "#654321", "#F0F0F0"]


def _contar_escudos(html):
    return html.count('class="escudo"')


def _dar_cores_aos_times_de_teste():
    """Regrava o `equipes.json` de teste com cores em Time A/Time B, para
    conferir que o hex de cada time chega no HTML.
    """
    caminho = persistencia.ARQUIVO_EQUIPES
    with open(caminho, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    dados["Campeonato Teste"][0]["cores"] = CORES_TIME_A
    dados["Campeonato Teste"][1]["cores"] = CORES_TIME_B
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo)


def test_escolher_time_mostra_um_escudo_grande_por_time():
    resposta = client.post("/novo-jogo", data={"campeonato": "Copa Teste"})

    assert resposta.status_code == 200
    assert _contar_escudos(resposta.text) == 4
    assert resposta.text.count('height="40"') == 4


def test_escolher_time_mostra_as_cores_do_time():
    _dar_cores_aos_times_de_teste()

    resposta = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"})

    for cor in CORES_TIME_A + CORES_TIME_B:
        assert cor in resposta.text


def test_fase_mostra_escudos_do_seu_time_e_de_cada_confronto():
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})

    resposta = _passar_pela_fase_atual()

    confrontos = estado.obter_jogo().fase_atual["confrontos"]
    assert len(confrontos) == 2
    assert _contar_escudos(resposta.text) >= 2 * len(confrontos) + 1  # 1 por time + o "Seu time"
    assert 'aria-label="Escudo do Copa E"' in resposta.text


def test_fase_mostra_as_cores_dos_times():
    _dar_cores_aos_times_de_teste()
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})

    resposta = _passar_pela_fase_atual()

    for cor in CORES_TIME_A + CORES_TIME_B:
        assert cor in resposta.text


def test_penaltis_mostra_escudo_do_jogador_e_do_adversario():
    _dar_cores_aos_times_de_teste()
    _iniciar_disputa_de_teste()

    resposta = client.get("/fase/penaltis")

    assert resposta.status_code == 200
    assert 'aria-label="Escudo do Time A"' in resposta.text
    assert 'aria-label="Escudo do Time B"' in resposta.text
    assert _contar_escudos(resposta.text) == 4  # 2 no placar (48) + 2 nas linhas de cobranças (20)
    for cor in CORES_TIME_A + CORES_TIME_B:
        assert cor in resposta.text


def test_campeao_mostra_escudo_em_destaque():
    _dar_cores_aos_times_de_teste()
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    resposta = client.get("/campeao")

    assert resposta.status_code == 200
    assert 'height="96"' in resposta.text
    campeao = estado.obter_jogo().campeao
    assert f'aria-label="Escudo do {campeao}"' in resposta.text
    for cor in campeao.cores:
        assert cor in resposta.text


# --- Nome e cores do catálogo do adm nas telas de jogo (ID-008-T8) ---

NOME_NOVO_ID_1 = "Tricolor Editado"
CORES_NOVAS_ID_1 = ["#112233", "#445566"]
NOME_NOVO_ID_2 = "Alviverde Editado"
CORES_NOVAS_ID_2 = ["#778899", "#AABBCC", "#DDEEFF", "#012345"]


def _adicionar_campeonato_com_ids_do_catalogo():
    """Acrescenta ao `equipes.json` de teste um campeonato com os ids 1 e 2
    do catálogo (São Paulo e Palmeiras), para o jogo depender do catálogo.
    """
    caminho = persistencia.ARQUIVO_EQUIPES
    with open(caminho, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    dados["Campeonato Catálogo"] = [
        {"id": 1, "nome": "São Paulo", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
        {"id": 2, "nome": "Palmeiras", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
    ]
    with open(caminho, "w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo)


def _iniciar_jogo_e_editar_catalogo():
    """Começa o jogo com o id 1 e só DEPOIS edita os ids 1 e 2 no catálogo
    (o jogo em andamento foi montado com os nomes/cores antigos).
    """
    _adicionar_campeonato_com_ids_do_catalogo()
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Catálogo", "time": "1"})
    catalogo.salvar_time_no_catalogo(1, NOME_NOVO_ID_1, CORES_NOVAS_ID_1)
    catalogo.salvar_time_no_catalogo(2, NOME_NOVO_ID_2, CORES_NOVAS_ID_2)


def _assert_mostra_nomes_e_cores_novos(html):
    assert NOME_NOVO_ID_1 in html
    assert NOME_NOVO_ID_2 in html
    assert "São Paulo" not in html
    assert "Palmeiras" not in html
    for cor in CORES_NOVAS_ID_1 + CORES_NOVAS_ID_2:
        assert cor in html


def test_escolher_time_mostra_o_nome_editado_no_catalogo():
    _adicionar_campeonato_com_ids_do_catalogo()
    catalogo.salvar_time_no_catalogo(1, NOME_NOVO_ID_1, CORES_NOVAS_ID_1)

    resposta = client.post("/novo-jogo", data={"campeonato": "Campeonato Catálogo"})

    assert resposta.status_code == 200
    assert NOME_NOVO_ID_1 in resposta.text
    assert "São Paulo" not in resposta.text
    assert "Palmeiras" in resposta.text


def test_penaltis_mostra_nome_e_cores_editados_com_jogo_em_andamento():
    _iniciar_jogo_e_editar_catalogo()
    _empatar_confronto_do_jogador()

    resposta = client.get("/fase/penaltis")

    assert resposta.status_code == 200
    _assert_mostra_nomes_e_cores_novos(resposta.text)


def test_fase_mostra_nome_e_cores_editados_com_jogo_em_andamento():
    _iniciar_jogo_e_editar_catalogo()

    resposta = _passar_pela_fase_atual()

    assert "Seu time: <strong class=\"time\">" in resposta.text
    _assert_mostra_nomes_e_cores_novos(resposta.text)


def test_campeao_mostra_nome_e_cores_editados_com_jogo_em_andamento():
    _iniciar_jogo_e_editar_catalogo()
    _passar_pela_fase_atual()
    client.post("/fase/seguir")

    resposta = client.get("/campeao")

    assert resposta.status_code == 200
    campeao = estado.obter_jogo().campeao
    nome_novo, cores_novas = {
        1: (NOME_NOVO_ID_1, CORES_NOVAS_ID_1),
        2: (NOME_NOVO_ID_2, CORES_NOVAS_ID_2),
    }[campeao.id]
    destaque = resposta.text.split('class="destaque"')[1].split("</p>")[0]
    assert nome_novo in destaque
    assert f'aria-label="Escudo do {nome_novo}"' in destaque
    for cor in cores_novas:
        assert cor in destaque
    assert "São Paulo" not in resposta.text
    assert "Palmeiras" not in resposta.text


def test_telas_de_jogo_com_times_de_teste_seguem_com_o_nome_do_equipes_json():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _empatar_confronto_do_jogador()

    penaltis = client.get("/fase/penaltis")
    _resolver_disputa_penaltis_ate_o_fim()
    fase = client.get("/fase")
    client.post("/fase/seguir")
    campeao = client.get("/campeao")

    for html in (penaltis.text, fase.text):
        assert ">Time A</span>" in html
        assert ">Time B</span>" in html
    assert re.search(r">Time [AB]</span>", campeao.text)


# --- Novo jogo e escolha de time em cards (E-022-T11) ----------------------------

def test_t11_novo_jogo_usa_opcoes_com_um_radio_por_campeonato():
    texto = client.get("/novo-jogo").text

    assert 'class="opcoes' in texto
    assert texto.count('name="campeonato"') == 3
    for nome in ("Campeonato Teste", "Outro Campeonato", "Copa Teste"):
        assert f'value="{nome}"' in texto
    assert "lista-escolha" not in texto
    assert 'class="acoes-centro"' in texto
    assert ">Continuar</button>" in texto


def test_t11_novo_jogo_passa_times_e_fases_de_cada_campeonato():
    resposta = client.get("/novo-jogo")

    resumo = {c["nome"]: (c["total_times"], c["total_fases"]) for c in resposta.context["campeonatos"]}
    assert resumo == {
        "Campeonato Teste": (2, 1),
        "Outro Campeonato": (2, 1),
        "Copa Teste": (4, 2),
    }


def test_t11_novo_jogo_mostra_chips_de_times_e_fases():
    texto = client.get("/novo-jogo").text

    assert '<span class="chip">4 times</span>' in texto
    assert '<span class="chip">2 fases</span>' in texto
    assert '<span class="chip">1 fase</span>' in texto
    assert "1 fases" not in texto


def test_t11_escolher_time_tem_metricas_sem_emojis():
    texto = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"}).text

    for emoji in ("💰", "👥", "⚡", "🏆"):
        assert emoji not in texto
    for rotulo in ("Finanças", "Torcedores", "Força", "Títulos"):
        assert f'<span class="metrica-rotulo">{rotulo}</span>' in texto
    assert '<span class="metrica-valor">R$ 1,000,000</span>' in texto
    assert '<span class="metrica-valor">50/100</span>' in texto
    assert 'class="metricas-compactas"' in texto


def test_t11_escolher_time_sem_dl_dentro_do_label():
    texto = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"}).text

    for tag in ("<dl", "<dt", "<dd"):
        assert tag not in texto


def test_t11_radio_do_time_nomeado_pelo_nome_e_descrito_pelas_metricas():
    texto = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"}).text

    assert 'aria-labelledby="time-901-nome"' in texto
    assert 'aria-describedby="time-901-metricas"' in texto
    assert 'id="time-901-nome"' in texto
    assert 'id="time-901-metricas"' in texto


def test_t11_escolher_time_usa_opcoes_e_nao_lista_escolha():
    texto = client.post("/novo-jogo", data={"campeonato": "Copa Teste"}).text

    assert 'class="opcoes' in texto
    assert texto.count('class="opcao ') == 4
    assert texto.count('name="time"') == 4
    assert "lista-escolha" not in texto
    assert 'class="acoes-centro"' in texto
    assert ">Começar carreira</button>" in texto


def _equipes_extra(monkeypatch, tmp_path, dados):
    arquivo = tmp_path / "equipes_extra.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))


def _time(id_time, nome, financas=1_000_000):
    return {"id": id_time, "nome": nome, "financas": financas, "fas": 1_000, "titulos": 0, "forca": 50}


def test_t11_borda_campeonato_impar_conta_fase_do_bye(monkeypatch, tmp_path):
    _equipes_extra(monkeypatch, tmp_path, {"Impar": [_time(921, "I1"), _time(922, "I2"), _time(923, "I3")]})

    resposta = client.get("/novo-jogo")

    assert resposta.context["campeonatos"] == [{"nome": "Impar", "total_times": 3, "total_fases": 2}]
    assert '<span class="chip">3 times</span>' in resposta.text
    assert '<span class="chip">2 fases</span>' in resposta.text


def test_t11_borda_campeonato_de_um_time_usa_singular_e_zero_fases(monkeypatch, tmp_path):
    _equipes_extra(monkeypatch, tmp_path, {"Solo": [_time(931, "S1")]})

    texto = client.get("/novo-jogo").text

    assert '<span class="chip">1 time</span>' in texto
    assert '<span class="chip">0 fases</span>' in texto


def test_t11_borda_nome_de_campeonato_com_caracteres_especiais_e_escapado_e_aceito(monkeypatch, tmp_path):
    nome = 'Copa "A" & <B>'
    _equipes_extra(monkeypatch, tmp_path, {nome: [_time(941, "E1"), _time(942, "E2")]})

    texto = client.get("/novo-jogo").text
    assert 'value="Copa &#34;A&#34; &amp; &lt;B&gt;"' in texto
    assert "<B>" not in texto

    escolha = client.post("/novo-jogo", data={"campeonato": nome})
    assert escolha.status_code == 200
    assert texto.count('name="campeonato"') == 1
    assert 'id="time-941-nome"' in escolha.text and 'id="time-942-metricas"' in escolha.text


def test_t11_borda_ids_aria_do_card_existem_para_cada_time():
    texto = client.post("/novo-jogo", data={"campeonato": "Copa Teste"}).text

    referencias = re.findall(r'aria-(?:labelledby|describedby)="([^"]+)"', texto)
    # 2 por card de time (4 times) + 1 ajuda por campo de peso (E-023-T9).
    assert len([ref for ref in referencias if ref.startswith("time-")]) == 8
    assert len([ref for ref in referencias if ref.startswith("ajuda-peso_")]) == 4
    assert len(referencias) == 12
    for ref in referencias:
        assert texto.count(f'id="{ref}"') == 1


def test_t11_borda_financas_zeradas_aparecem_no_card(monkeypatch, tmp_path):
    _equipes_extra(monkeypatch, tmp_path, {"Pobre": [_time(951, "P1", financas=0), _time(952, "P2")]})

    texto = client.post("/novo-jogo", data={"campeonato": "Pobre"}).text

    assert '<span class="metrica-valor">R$ 0</span>' in texto


def test_t11_borda_fluxo_completo_pelos_cards_cria_o_jogo():
    client.get("/novo-jogo")
    client.post("/novo-jogo", data={"campeonato": "Copa Teste"})
    resposta = client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "906"}, follow_redirects=False)

    assert resposta.status_code == 303
    jogo = estado.obter_jogo()
    assert jogo is not None
    assert jogo.time_escolhido.id == 906


# --- Fase em cards de confronto (E-022-T8) ----------------------------------------

def _fase_com_o_jogador_na_copa_teste():
    """Jogo novo na "Copa Teste" (4 times) com a 1ª fase decidida: o jogador
    está num dos 2 confrontos."""
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})
    return _passar_pela_fase_atual()


def _fase_sem_o_jogador():
    """Estado montado à mão com o jogador fora dos classificados: a fase sai
    decidida direto, sem pênaltis, e sem o confronto do jogador."""
    elenco = persistencia.carregar_equipes()
    jogador = elenco["Campeonato Teste"][0]
    estado.iniciar_jogo("Copa Teste", jogador, 2026, list(elenco["Copa Teste"]))
    resposta = client.get("/fase")
    assert resposta.status_code == 200
    return resposta


def test_t8_fase_com_o_jogador_tem_um_destaque_e_mini_cards_para_os_outros():
    resposta = _fase_com_o_jogador_na_copa_teste()

    contexto = resposta.context
    texto = resposta.text
    assert texto.count("card-destaque") == 1
    destaque = texto.split("card-destaque")[1].split("</section>")[0]
    assert ">Copa E</span>" in destaque
    assert 'height="48"' in destaque
    assert 'class="placar-gols"' in destaque
    assert texto.count('class="card confronto"') == len(contexto["outros_confrontos"]) == 1


def test_t8_fase_com_o_jogador_eliminado_nao_tem_destaque():
    resposta = _fase_sem_o_jogador()

    texto = resposta.text
    assert "card-destaque" not in texto
    assert texto.count('class="card confronto"') == len(resposta.context["confrontos"]) == 2


@pytest.mark.parametrize("montar", [_fase_com_o_jogador_na_copa_teste, _fase_sem_o_jogador])
def test_t8_classificado_aparece_uma_vez_por_confronto(montar):
    resposta = montar()

    confrontos = resposta.context["confrontos"]
    assert resposta.text.count(">Classificado</span>") == len(confrontos)
    assert resposta.text.count("confronto-vencedor") == len(confrontos)


def test_t8_fase_tem_um_escudo_por_time_sem_coluna_de_vencedor():
    resposta = _fase_sem_o_jogador()

    assert _contar_escudos(resposta.text) == 2 * len(resposta.context["confrontos"]) + 1


def test_t8_fase_mostra_o_placar_de_cada_confronto():
    resposta = _fase_sem_o_jogador()

    for _, _, _, gols_a, gols_b, _ in resposta.context["confrontos"]:
        assert f'<p class="confronto-placar">{gols_a} x {gols_b}</p>' in resposta.text


def test_t8_fase_mostra_o_progresso_quando_existe():
    resposta = _fase_com_o_jogador_na_copa_teste()

    assert resposta.context["progresso"] == {"numero": 1, "total": 2}
    assert '<span class="chip chip-acido">Fase 1 de 2</span>' in resposta.text


def test_t8_fase_sem_progresso_nao_mostra_o_chip():
    resposta = _fase_sem_o_jogador()

    assert resposta.context["progresso"] is None
    assert "Fase 1 de" not in resposta.text


def test_t8_fase_sem_tabela_e_com_cabecalho_em_cards():
    resposta = _fase_com_o_jogador_na_copa_teste()

    texto = resposta.text
    assert "<table" not in texto
    assert 'class="cabecalho-tela cabecalho-fase"' in texto
    assert "Copa Teste · Temporada 2026" in texto
    assert 'class="acoes-centro"' in texto


# --- Pênaltis com placar grande e cantos em cards (E-022-T9) ----------------------

def test_t9_penaltis_tem_placar_grande_e_sem_tabela():
    _iniciar_disputa_de_teste()

    texto = client.get("/fase/penaltis").text

    assert 'class="placar placar-penaltis"' in texto
    assert '<span class="placar-gols">0<span class="placar-x"> x </span>0</span>' in texto
    assert texto.count('height="48"') == 2
    assert "<table" not in texto
    assert "Campeonato Teste · Temporada 2026" in texto


def test_t9_penaltis_sem_cobrancas_mostra_o_vazio_nas_duas_linhas():
    _iniciar_disputa_de_teste()

    texto = client.get("/fase/penaltis").text

    assert texto.count("Ainda sem cobranças") == 2
    assert "cobranca-gol" not in texto
    assert "cobranca-perdeu" not in texto


def test_t9_bolinhas_batem_com_as_sequencias_e_tem_texto_oculto():
    estado_disputa = _iniciar_disputa_de_teste()
    client.post("/fase/penaltis", data={"canto": "1"})

    texto = client.get("/fase/penaltis").text

    total = len(estado_disputa["sequencia_a"]) + len(estado_disputa["sequencia_b"])
    assert total == 1
    assert texto.count("cobranca-gol") + texto.count("cobranca-perdeu") == total
    bolinhas = re.findall(r'<li class="cobranca (cobranca-gol|cobranca-perdeu)">(.*?)</li>', texto)
    assert len(bolinhas) == total
    for classe, conteudo in bolinhas:
        oculto = "gol" if classe == "cobranca-gol" else "perdeu"
        assert conteudo == f'<span class="visualmente-oculto">{oculto}</span>'
    assert texto.count("Ainda sem cobranças") == 1


def test_t9_bolinha_segue_o_resultado_de_cada_cobranca():
    estado_disputa = _iniciar_disputa_de_teste()
    client.post("/fase/penaltis", data={"canto": "1"})
    client.post("/fase/penaltis", data={"canto": "2"})

    texto = client.get("/fase/penaltis").text

    sequencias = estado_disputa["sequencia_a"] + estado_disputa["sequencia_b"]
    assert texto.count("cobranca-gol") == sequencias.count("🟢")
    assert texto.count("cobranca-perdeu") == sequencias.count("🔴")
    assert "🟢" not in texto and "🔴" not in texto


def test_t9_tres_cantos_e_aleatorio_dentro_das_opcoes():
    _iniciar_disputa_de_teste()

    texto = client.get("/fase/penaltis").text

    assert texto.count('class="opcoes opcoes-cantos"') == 1
    opcoes = texto.split('class="opcoes opcoes-cantos"')[1].split("</ul>")[0]
    valores = [re.search(r'value="([^"]*)"', tag).group(1) for tag in _radios_de_canto(opcoes)]
    assert valores == ["1", "2", "3", "aleatorio"]
    assert opcoes.count('class="opcao opcao-canto"') == 4
    for nome in ["Canto esquerdo", "Meio", "Canto direito", "Aleatório"]:
        assert nome in opcoes
    assert "lista-escolha" not in texto


@pytest.mark.parametrize("cantos_antes, rotulo, pergunta", [
    ([], "Sua vez de bater", "Escolha o canto do seu chute:"),
    (["1"], "Vez do seu goleiro", "Para qual canto seu goleiro vai pular?"),
])
def test_t9_rotulo_da_vez_conforme_o_turno(cantos_antes, rotulo, pergunta):
    _iniciar_disputa_de_teste()
    for canto in cantos_antes:
        client.post("/fase/penaltis", data={"canto": canto})

    texto = client.get("/fase/penaltis").text

    assert f"<h2>{rotulo}</h2>" in texto
    assert f"<legend>{pergunta}</legend>" in texto


def test_t9_cobrar_e_defender_so_aparecem_no_botao():
    _iniciar_disputa_de_teste()

    vez_do_chute = client.get("/fase/penaltis").text
    assert vez_do_chute.count("Cobrar") == 1
    assert ">Cobrar</button>" in vez_do_chute
    assert "Defender" not in vez_do_chute

    client.post("/fase/penaltis", data={"canto": "1"})
    vez_do_goleiro = client.get("/fase/penaltis").text
    assert vez_do_goleiro.count("Defender") == 1
    assert ">Defender</button>" in vez_do_goleiro
    assert "Cobrar" not in vez_do_goleiro


# --- Campeão em card com placar da final (E-022-T10) ------------------------------

def _jogar_temporada_de_teste_ate_o_campeao():
    """Campeonato Teste tem 2 times: a primeira fase já é a final."""
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    _passar_pela_fase_atual()
    assert client.post("/fase/seguir", follow_redirects=False).headers["location"] == "/campeao"
    return estado.obter_jogo()


def _bloco_do_placar_da_final(texto):
    return texto.split('class="placar placar-final"')[1].split("</section>")[0]


def test_t10_campeao_sem_emojis_e_em_card_destaque():
    _jogar_temporada_de_teste_ate_o_campeao()

    texto = client.get("/campeao").text

    for emoji in ("🏆", "🎉", "😢"):
        assert emoji not in texto
    assert 'class="card card-destaque card-campeao"' in texto
    assert "Campeão · Campeonato Teste 2026" in texto
    assert "<h1>Campeão da Campeonato Teste 2026</h1>" in texto


def test_t10_campeao_mostra_o_placar_da_final_com_os_dois_finalistas():
    jogo = _jogar_temporada_de_teste_ate_o_campeao()
    id_a, id_b, _, gols_a, gols_b = jogo.historico[-1]["fases"][-1]["confrontos"][0]

    texto = client.get("/campeao").text

    # Final jogada agora é ida e volta (E-023-T15): título sem "(pênaltis)".
    assert "<h2>Final</h2>" in texto
    assert "Final (pênaltis)" not in texto
    placar = _bloco_do_placar_da_final(texto)
    assert f'<span class="placar-gols">{gols_a}<span class="placar-x"> x </span>{gols_b}</span>' in placar
    # Os finalistas saem do histórico (ids), então o nome vem do catálogo.
    assert f">{catalogo.nome_para_exibir(id_a)}</span>" in placar
    assert f">{catalogo.nome_para_exibir(id_b)}</span>" in placar
    assert placar.count('height="20"') == 2


def test_t10_campeao_marca_o_vencedor_da_final():
    jogo = _jogar_temporada_de_teste_ate_o_campeao()
    id_a, _, id_vencedor, _, _ = jogo.historico[-1]["fases"][-1]["confrontos"][0]

    placar = _bloco_do_placar_da_final(client.get("/campeao").text)

    lados = re.findall(r'<div class="placar-lado( confronto-vencedor)?">', placar)
    assert len(lados) == 2
    esperado = [" confronto-vencedor", ""] if id_vencedor == id_a else ["", " confronto-vencedor"]
    assert lados == esperado
    # O campeão também é marcado em texto (chip), não só por negrito/cor.
    assert placar.count('<span class="chip chip-destaque">Campeão</span>') == 1
    lado_vencedor = placar.split('confronto-vencedor">')[1].split("</div>")[0]
    assert '<span class="chip chip-destaque">Campeão</span>' in lado_vencedor


def test_t10_campeao_com_historico_vazio_nao_mostra_a_final():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    jogo = estado.obter_jogo()
    jogo.campeao = jogo.time_escolhido
    assert jogo.historico == []

    resposta = client.get("/campeao")

    assert resposta.status_code == 200
    assert "Final" not in resposta.text
    assert "placar-final" not in resposta.text


def test_t10_campeao_chip_conforme_o_jogador_foi_ou_nao_campeao():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    jogo = estado.obter_jogo()

    jogo.campeao = jogo.time_escolhido
    venceu = client.get("/campeao").text
    jogo.campeao = next(t for t in jogo.times_do_campeonato if t != jogo.time_escolhido)
    perdeu = client.get("/campeao").text

    assert '<span class="chip chip-destaque">Você foi campeão</span>' in venceu
    assert "Seu time não foi campeão" not in venceu
    assert '<span class="chip">Seu time não foi campeão</span>' in perdeu
    assert "Você foi campeão" not in perdeu


def test_t10_campeao_tem_seguir_primario_e_voltar_secundario():
    _jogar_temporada_de_teste_ate_o_campeao()

    texto = client.get("/campeao").text

    assert '<a class="botao" href="http://testserver/carreira/investimento">Seguir</a>' in texto
    assert "/campeao/continuar" not in texto  # "Seguir" não pula o investimento
    assert re.search(r'<a class="botao botao-secundario" href="[^"]*/">Voltar ao início</a>', texto)
    assert 'class="acoes-centro"' in texto


# --- E-023-T15: ida, volta, agregado e pênaltis na fase e no campeão ---------------

def _linha_do_jogo(rotulo, mandante, visitante, gols_mandante, gols_visitante):
    """HTML de um <li> de `.jogos-confronto`: mandante primeiro, "(em casa)"."""
    return (
        f'<li><span class="rotulo">{rotulo}</span> <span class="jogo-confronto">'
        f'<span class="jogo-mandante">{catalogo.nome_para_exibir(mandante)} '
        f'<span class="jogo-casa">(em casa)</span></span> '
        f'<span class="jogo-gols">{gols_mandante} x {gols_visitante}</span> '
        f'<span class="jogo-visitante">{catalogo.nome_para_exibir(visitante)}</span></span></li>'
    )


def _partida_vence_o_maior_id(mandante, visitante, pesos, rng=None):
    """`simular_partida` falso: o time de maior id faz 1 x 0 em casa e fora
    (agregado 2 x 0, nunca vai para os pênaltis)."""
    if mandante.id > visitante.id:
        return Partida(mandante, visitante, 1, 0)
    return Partida(mandante, visitante, 0, 1)


def test_t15_fase_mostra_ida_e_volta_com_o_mandante_de_cada_jogo():
    resposta = _fase_com_o_jogador_na_copa_teste()
    texto = resposta.text
    confrontos = resposta.context["confrontos"]

    assert texto.count('<ol class="jogos-confronto">') == len(confrontos) == 2
    assert texto.count('<span class="jogo-casa">(em casa)</span>') == 2 * len(confrontos)
    for time_a, time_b, _, _, _, detalhe in confrontos:
        ida, volta = detalhe["jogos"]
        # Ida na casa do time_a, volta na casa do time_b.
        assert ida.mandante is time_a and volta.mandante is time_b
        linha_ida = _linha_do_jogo("Ida", time_a, time_b, ida.gols_mandante, ida.gols_visitante)
        linha_volta = _linha_do_jogo("Volta", time_b, time_a, volta.gols_mandante, volta.gols_visitante)
        assert linha_ida in texto
        assert linha_volta in texto
        assert texto.index(linha_ida) < texto.index(linha_volta)


def test_t15_card_do_jogador_tem_agregado_e_os_dois_jogos():
    resposta = _fase_com_o_jogador_na_copa_teste()

    destaque = resposta.text.split("card-jogo-jogador")[1].split("</section>")[0]

    assert '<span class="placar-gols">' in destaque
    assert '<p class="placar-legenda">Agregado' in destaque
    assert destaque.count('<ol class="jogos-confronto">') == 1
    assert destaque.index('class="placar-legenda"') < destaque.index('class="jogos-confronto"')


def test_t15_mini_card_le_na_ordem_time_placar_agregado_time_jogos():
    resposta = _fase_com_o_jogador_na_copa_teste()

    mini = resposta.text.split('<li class="card confronto">')[1].split("</ol>")[0]

    posicoes = [
        mini.index('class="confronto-time'),
        mini.index('class="confronto-placar"'),
        mini.index('class="placar-legenda"'),
        mini.rindex('class="confronto-time'),
        mini.index('class="jogos-confronto"'),
    ]
    assert posicoes == sorted(posicoes)
    assert mini.count('class="confronto-time') == 2


def test_t15_fase_decidida_no_agregado_nao_fala_em_penaltis(monkeypatch):
    monkeypatch.setattr(campeonato, "simular_partida", _partida_vence_o_maior_id)
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"})

    resposta = _passar_pela_fase_atual()

    for *_, detalhe in resposta.context["confrontos"]:
        assert detalhe["penaltis"] is None
    assert "Pênaltis" not in resposta.text
    assert "Decidido nos pênaltis" not in resposta.text
    assert resposta.text.count('<p class="placar-legenda">Agregado</p>') == 2
    # O chip "Classificado" continua, um por confronto.
    assert resposta.text.count(">Classificado</span>") == 2


def _campeao_com_final(fase_final):
    """Jogo no "Campeonato Teste" (ids 901 e 902) com a temporada atual
    encerrada pela `fase_final` (formato de ids do histórico)."""
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"})
    jogo = estado.obter_jogo()
    id_campeao = fase_final["confrontos"][0][2]
    jogo.campeao = next(t for t in jogo.times_do_campeonato if t.id == id_campeao)
    jogo.historico = [{"temporada": jogo.temporada, "campeao": id_campeao, "fases": [fase_final]}]
    return client.get("/campeao").text


def test_t15_campeao_final_de_ida_e_volta_com_os_dois_jogos_e_agregado():
    texto = _campeao_com_final({
        "nome_fase": "Final",
        "confrontos": [[901, 902, 902, 1, 3]],
        "detalhes": [{"jogos": [[901, 902, 1, 2], [902, 901, 1, 0]], "penaltis": None}],
    })

    card = texto.split('class="card card-final"')[1].split("</section>")[0]
    assert "<h2>Final</h2>" in card
    assert '<span class="placar-gols">1<span class="placar-x"> x </span>3</span>' in card
    assert '<p class="placar-legenda">Agregado</p>' in card
    assert "Pênaltis" not in card
    linha_ida = _linha_do_jogo("Ida", 901, 902, 1, 2)
    linha_volta = _linha_do_jogo("Volta", 902, 901, 1, 0)
    assert linha_ida in card and linha_volta in card
    assert card.index(linha_ida) < card.index(linha_volta)
    # Os jogos vêm só com o nome: os 2 escudos são os do placar.
    assert card.count('class="escudo"') == 2


def test_t15_campeao_final_empatada_mostra_os_penaltis():
    texto = _campeao_com_final({
        "nome_fase": "Final",
        "confrontos": [[901, 902, 901, 2, 2]],
        "detalhes": [{"jogos": [[901, 902, 2, 1], [902, 901, 1, 0]], "penaltis": [4, 3]}],
    })

    card = texto.split('class="card card-final"')[1].split("</section>")[0]
    assert "<h2>Final</h2>" in card
    assert '<p class="placar-legenda">Agregado · Pênaltis 4 x 3</p>' in card
    assert card.count("<li>") == 2


def test_t15_campeao_final_de_save_antigo_continua_jogo_unico():
    texto = _campeao_com_final({"nome_fase": "Final", "confrontos": [[901, 902, 901, 4, 3]]})

    card = texto.split('class="card card-final"')[1].split("</section>")[0]
    assert "<h2>Final (pênaltis)</h2>" in card
    assert '<span class="placar-gols">4<span class="placar-x"> x </span>3</span>' in card
    assert "jogos-confronto" not in card
    assert "Agregado" not in card


def test_t15_penaltis_na_orientacao_do_confronto_quando_o_time_b_vence(monkeypatch):
    """Agregado 2 x 2 (1 x 1 nos 2 jogos) e o time_b vence os pênaltis por
    4 x 2: a legenda fica "Pênaltis 2 x 4" (time_a à esquerda, como o placar)."""
    monkeypatch.setattr(campeonato, "simular_partida",
                        lambda mandante, visitante, pesos, rng=None: Partida(mandante, visitante, 1, 1))
    monkeypatch.setattr(campeonato, "disputa_penaltis",
                        lambda time_a, time_b, interativo=False: (time_b, 2, 4))

    resposta = _fase_sem_o_jogador()

    confrontos = resposta.context["confrontos"]
    assert len(confrontos) == 2
    for time_a, time_b, vencedor, gols_a, gols_b, detalhe in confrontos:
        assert (gols_a, gols_b) == (2, 2)
        assert vencedor is time_b
        assert list(detalhe["penaltis"]) == [2, 4]
    assert resposta.text.count('<p class="placar-legenda">Agregado · Pênaltis 2 x 4</p>') == 2
    assert "Pênaltis 4 x 2" not in resposta.text
    assert resposta.text.count('<span class="jogo-gols">1 x 1</span>') == 4


def test_t15_campeao_final_nos_penaltis_vencida_pelo_time_b():
    texto = _campeao_com_final({
        "nome_fase": "Final",
        "confrontos": [[901, 902, 902, 1, 1]],
        "detalhes": [{"jogos": [[901, 902, 0, 1], [902, 901, 0, 1]], "penaltis": [3, 5]}],
    })

    card = texto.split('class="card card-final"')[1].split("</section>")[0]
    assert "<h2>Final</h2>" in card
    assert '<p class="placar-legenda">Agregado · Pênaltis 3 x 5</p>' in card
    assert _linha_do_jogo("Ida", 901, 902, 0, 1) in card
    assert _linha_do_jogo("Volta", 902, 901, 0, 1) in card
    lado_vencedor = card.split('confronto-vencedor">')[1].split("</div>")[0]
    assert catalogo.nome_para_exibir(902) in lado_vencedor


# --- E-023-T9: pesos da partida no novo jogo ----------------------------------

PESOS_ESCOLHIDOS = {"peso_forca": "8", "peso_financas": "0", "peso_torcida": "3", "peso_mando": "10"}


def _saves_no_disco():
    pasta = persistencia.DIR_SAVES
    return sorted(os.listdir(pasta)) if os.path.isdir(pasta) else []


def test_t9_novo_jogo_sem_os_campos_de_peso_grava_o_padrao():
    resposta = client.post(
        "/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"}, follow_redirects=False
    )

    assert resposta.status_code == 303
    jogo = estado.obter_jogo()
    assert jogo.pesos == Pesos()
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == Pesos(5, 5, 5, 5)


def test_t9_novo_jogo_com_os_campos_de_peso_grava_os_valores_escolhidos():
    resposta = client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": "901", **PESOS_ESCOLHIDOS},
        follow_redirects=False,
    )

    assert resposta.status_code == 303
    esperado = Pesos(forca=8, financas=0, torcida=3, mando=10)
    jogo = estado.obter_jogo()
    assert jogo.pesos == esperado
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == esperado


def test_t9_campo_de_peso_em_branco_vale_o_padrao():
    dados = {"campeonato": "Campeonato Teste", "time": "901", **PESOS_ESCOLHIDOS, "peso_torcida": "  "}

    client.post("/novo-jogo/time", data=dados, follow_redirects=False)

    assert estado.obter_jogo().pesos == Pesos(forca=8, financas=0, torcida=5, mando=10)


@pytest.mark.parametrize("valor", ["11", "-1", "abc", "2.5", "²", "100"])
def test_t9_peso_invalido_da_400_com_mensagem_e_sem_criar_save(valor):
    dados = {"campeonato": "Campeonato Teste", "time": "902", **PESOS_ESCOLHIDOS, "peso_mando": valor}

    resposta = client.post("/novo-jogo/time", data=dados, follow_redirects=False)

    assert resposta.status_code == 400
    assert '<ul class="erros" role="alert">' in resposta.text
    assert "Mando de campo: digite um número inteiro entre 0 e 10." in resposta.text
    assert estado.obter_jogo() is None
    assert _saves_no_disco() == []


def test_t9_tela_com_erro_mantem_o_time_e_os_valores_digitados():
    dados = {"campeonato": "Campeonato Teste", "time": "902", **PESOS_ESCOLHIDOS, "peso_forca": "11"}

    texto = client.post("/novo-jogo/time", data=dados).text

    assert re.search(r'<input type="radio" name="time" value="902" required checked', texto)
    assert not re.search(r'value="901" required checked', texto)
    assert re.search(r'name="peso_forca"[^>]*value="11"', texto)
    assert re.search(r'name="peso_mando"[^>]*value="10"', texto)
    assert "Força: digite um número inteiro entre 0 e 10." in texto
    assert "Mando de campo:" not in texto


def test_t9_varios_pesos_invalidos_mostram_um_erro_por_campo():
    dados = {"campeonato": "Campeonato Teste", "time": "901",
             "peso_forca": "11", "peso_financas": "x", "peso_torcida": "5", "peso_mando": "5"}

    texto = client.post("/novo-jogo/time", data=dados).text

    assert texto.count("digite um número inteiro entre 0 e 10.") == 2


def test_t9_erros_ficam_dentro_do_card_dos_pesos_antes_do_fieldset():
    dados = {"campeonato": "Campeonato Teste", "time": "901", **PESOS_ESCOLHIDOS, "peso_forca": "11"}

    texto = client.post("/novo-jogo/time", data=dados).text

    card = re.search(
        r'<div class="card card-estreito pesos-partida card-erro">\s*<ul class="erros" role="alert">.*?</ul>\s*'
        r'<fieldset class="grupo-campos">',
        texto,
        re.DOTALL,
    )
    assert card
    assert "Força: digite um número inteiro entre 0 e 10." in card.group(0)
    assert texto.count('<ul class="erros"') == 1
    assert "<section" not in texto.split('<form method="post"')[1]


def test_t9_so_o_peso_invalido_recebe_aria_invalid():
    dados = {"campeonato": "Campeonato Teste", "time": "901",
             "peso_forca": "11", "peso_financas": "x", "peso_torcida": "5", "peso_mando": "  "}

    texto = client.post("/novo-jogo/time", data=dados).text

    for nome, invalido in [("peso_forca", True), ("peso_financas", True), ("peso_torcida", False),
                           ("peso_mando", False)]:
        campo = re.search(rf'<input type="number" id="campo-{nome}"[^>]*>', texto).group(0)
        assert ('aria-invalid="true"' in campo) is invalido, nome
    assert texto.count("aria-invalid") == 2


def test_t9_campo_so_com_espacos_volta_com_o_padrao_na_tela_de_erro():
    dados = {"campeonato": "Campeonato Teste", "time": "901", **PESOS_ESCOLHIDOS,
             "peso_forca": "11", "peso_torcida": "   "}

    texto = client.post("/novo-jogo/time", data=dados).text

    assert re.search(r'name="peso_torcida"[^>]*value="5"', texto)
    assert 'value="   "' not in texto


def test_t9_valor_digitado_com_espacos_volta_sem_os_espacos():
    dados = {"campeonato": "Campeonato Teste", "time": "901", **PESOS_ESCOLHIDOS, "peso_forca": " 11 "}

    texto = client.post("/novo-jogo/time", data=dados).text

    assert re.search(r'name="peso_forca"[^>]*value="11"', texto)


def test_t9_formulario_do_novo_jogo_tem_os_quatro_campos_de_peso():
    texto = client.post("/novo-jogo", data={"campeonato": "Campeonato Teste"}).text

    for nome in PESOS_ESCOLHIDOS:
        campo = re.search(rf'<input type="number" id="campo-{nome}" name="{nome}"[^>]*>', texto)
        assert campo, nome
        assert 'min="0"' in campo.group(0)
        assert 'max="10"' in campo.group(0)
        assert 'value="5"' in campo.group(0)
        assert f'<label for="campo-{nome}">' in texto
    assert texto.count('<div class="campo">') == 4
    assert "<legend>Pesos da partida</legend>" in texto
    assert '<ul class="erros"' not in texto
    assert "aria-invalid" not in texto
    assert '<div class="card card-estreito pesos-partida">' in texto
