"""E-023-T11: confronto do jogador em ida e volta na web.

`GET /fase/partida` (só leitura) e `POST /fase/partida/jogar` (um jogo por
POST, PRG); `/fase` redireciona para a partida enquanto o confronto está
pendente e para os pênaltis só no empate do agregado; a fase é gravada,
com os `"detalhes"`, quando a volta (ou os pênaltis) decide. A tela ainda
é a básica, sem JavaScript, mas já com o contrato do HTML da decisão 8
(`.relogio`, placar com `aria-live`, `<ol class="gols-partida">` com
`data-minuto`/`data-lado`, controles de velocidade com `hidden`).

`DIR_SAVES` fica em `tmp_path` (fixture `saves_isolados` do
`tests/conftest.py`).
"""

import json
import random
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import campeonato
import persistencia
import web.estado as estado
from equipe import Equipe
from partida import MANDANTE, VISITANTE, Partida, Pesos
from web.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def equipes_de_teste(tmp_path, monkeypatch):
    """`equipes.json` de teste (2 e 4 times) e nenhum jogo em memória."""
    dados = {
        "Campeonato Teste": [
            {"id": 901, "nome": "Time A", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 902, "nome": "Time B", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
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


# --- auxiliares ---------------------------------------------------------------


def _novo_jogo(campeonato_nome="Campeonato Teste", time=901):
    resposta = client.post(
        "/novo-jogo/time", data={"campeonato": campeonato_nome, "time": str(time)}, follow_redirects=False
    )
    assert resposta.status_code == 303
    jogo = estado.obter_jogo()
    assert client.get("/fase", follow_redirects=False).headers["location"] == "/fase/partida"
    return jogo


def _motor_fixo(monkeypatch, placares):
    """Troca `campeonato.simular_partida` por um que devolve, em ordem, os
    placares `(gols_mandante, gols_visitante)` (o último se repete), com
    gols em minutos fixos, e guarda os pesos recebidos."""
    chamadas = []

    def simular(mandante, visitante, pesos, rng=None):
        gols_m, gols_v = placares[min(len(chamadas), len(placares) - 1)]
        chamadas.append(pesos)
        gols = sorted(
            [(10 + 7 * i, MANDANTE) for i in range(gols_m)] + [(12 + 9 * i, VISITANTE) for i in range(gols_v)]
        )
        return Partida(mandante, visitante, gols_m, gols_v, gols)

    monkeypatch.setattr(campeonato, "simular_partida", simular)
    return chamadas


def _jogar():
    resposta = client.post("/fase/partida/jogar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/partida"


def _bytes_do_save(jogo):
    return Path(persistencia._caminho_save(jogo.nome_save)).read_bytes()


def _sem_ids_de_escudo(html):
    return re.sub(r"escudo-clip-\d+", "escudo-clip-N", html)


def _jogador_mandante_da_ida(jogo):
    time_a, _ = jogo.fase_atual["confronto_pendente"]
    return time_a == jogo.time_escolhido


def _resolver_penaltis():
    client.get("/fase/penaltis")
    while True:
        resposta = client.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/fase":
            return


# --- GET /fase/partida ----------------------------------------------------------


def test_partida_sem_jogo_retorna_404():
    assert client.get("/fase/partida").status_code == 404


def test_jogar_sem_jogo_retorna_404():
    assert client.post("/fase/partida/jogar").status_code == 404


def test_partida_com_a_fase_ainda_nao_montada_redireciona_para_a_fase():
    client.post("/novo-jogo/time", data={"campeonato": "Campeonato Teste", "time": "901"}, follow_redirects=False)

    resposta = client.get("/fase/partida", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase"
    assert estado.obter_jogo().fase_atual is None  # quem monta a fase é o /fase


def test_antes_da_ida_mostra_o_card_do_jogo_e_o_botao_de_comecar():
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]

    resposta = client.get("/fase/partida")

    assert resposta.status_code == 200
    texto = resposta.text
    assert resposta.context["partida"] is None
    assert resposta.context["proxima_acao"]["tipo"] == "jogar"
    assert '<button type="submit" class="botao">Começar jogo de ida</button>' in texto
    assert '<form method="post" action="http://testserver/fase/partida/jogar">' in texto
    assert "<h2>Jogo de ida</h2>" in texto
    assert "gols-partida" not in texto
    em_casa = "Em casa" if time_a == jogo.time_escolhido else "Fora"
    assert f'<span class="chip">{em_casa}</span>' in texto
    assert f">{time_a.nome}</span>" in texto and f">{time_b.nome}</span>" in texto
    assert "<script" not in texto.lower()


def test_ida_jogada_mostra_placar_gols_e_o_botao_da_volta(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 1)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]

    _jogar()

    ida, = jogo.fase_atual["partidas_jogador"]
    assert (ida.mandante, ida.visitante) == (time_a, time_b)
    assert jogo.fase_atual["confronto_pendente"] == (time_a, time_b)
    texto = client.get("/fase/partida").text
    assert "<h2>Jogo de ida</h2>" in texto
    assert '<p class="relogio">' in texto
    assert (
        '<span class="placar-gols"><span data-placar="mandante">2</span>'
        '<span class="placar-x"> x </span><span data-placar="visitante">1</span></span>'
    ) in texto
    gols = re.findall(r'<li data-minuto="(\d+)" data-lado="(\w+)">', texto)
    assert gols == [(str(minuto), lado) for minuto, lado in ida.gols]
    assert [int(minuto) for minuto, _ in gols] == sorted(int(minuto) for minuto, _ in gols)
    assert "<h2>Agregado parcial</h2>" in texto
    assert '<button type="submit" class="botao">Começar jogo de volta</button>' in texto


def test_cada_gol_mostra_o_time_que_marcou(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 1)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]

    _jogar()

    lista = client.get("/fase/partida").text.split('<ol class="gols-partida"')[1].split("</ol>")[0]
    itens = re.findall(r'<li data-minuto="\d+" data-lado="(\w+)">(.*?)</li>', lista, re.S)
    assert [lado for lado, _ in itens] == [MANDANTE, VISITANTE]
    assert f">{time_a.nome}</span>" in itens[0][1]
    assert f">{time_b.nome}</span>" in itens[1][1]


def test_controles_de_velocidade_vem_escondidos_para_o_js():
    _novo_jogo()
    _jogar()

    texto = client.get("/fase/partida").text

    assert re.search(r'<div class="controles-velocidade"[^>]*\shidden>', texto)
    botoes = re.findall(r'<button type="button"[^>]*>([^<]*)</button>', texto)
    assert botoes == ["Lenta", "Normal", "Rápida", "Pular para o fim"]
    assert all(" hidden" in tag for tag in re.findall(r'<button type="button"[^>]*>', texto))
    assert re.findall(r"<button[^>]*data-velocidade=\"(\w+)\"", texto) == ["lenta", "normal", "rapida", "fim"]
    assert "aria-pressed" not in texto  # quem marca a velocidade escolhida é o JS


def test_ida_sem_gols_mostra_sem_gols_e_lista_vazia_some(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(0, 0)])

    _jogar()

    texto = client.get("/fase/partida").text
    assert "Sem gols" in texto
    assert "gols-partida" not in texto
    assert texto.count("js/partida.js") == 1  # 0x0 também roda o relógio


# --- relógio ao vivo (E-023-T16) -------------------------------------------------

SCRIPT_DA_PARTIDA = '<script defer src="http://testserver/static/js/partida.js"></script>'
SCRIPT_COM_JS = '<script src="http://testserver/static/js/com-js.js"></script>'


def test_script_da_partida_e_servido():
    resposta = client.get("/static/js/partida.js")

    assert resposta.status_code == 200
    assert "javascript" in resposta.headers["content-type"]
    codigo = resposta.text
    assert ".innerHTML" not in codigo  # texto só por textContent
    assert "insertAdjacentHTML" not in codigo
    assert ".style" not in codigo  # sem estilo inline
    for velocidade in ("lenta", "normal", "rapida", "fim"):
        assert velocidade in codigo


def test_partida_jogada_referencia_o_script_uma_vez(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 1)])
    _jogar()

    texto = client.get("/fase/partida").text

    assert texto.count("<script") == 2  # com-js.js (anti-spoiler, T18) + partida.js
    assert texto.count(SCRIPT_DA_PARTIDA) == 1
    assert texto.count(SCRIPT_COM_JS) == 1


def test_contrato_do_html_para_o_relogio(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(3, 2)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()

    texto = client.get("/fase/partida").text

    # O relógio não é região viva (seria lido a cada minuto); quem narra é a
    # região escondida, com o texto inteiro (aria-atomic).
    assert (
        '<p class="relogio"><span data-relogio-visivel aria-hidden="true">90\'</span>'
        '<span class="visualmente-oculto" data-relogio-falado>90 minutos</span></p>'
    ) in texto
    assert texto.count("aria-live") == 1
    assert '<p class="visualmente-oculto" data-narracao aria-live="polite" aria-atomic="true"></p>' in texto
    # Os nomes da narração vêm de atributos já renderizados (nada de dado em innerHTML).
    assert (
        f'<div class="placar placar-partida" data-nome-mandante="{time_a.nome}" '
        f'data-nome-visitante="{time_b.nome}">'
    ) in texto
    minutos = [int(m) for m in re.findall(r'<li data-minuto="(\d+)"', texto)]
    assert len(minutos) == 5
    assert minutos == sorted(minutos)
    # A próxima ação (que o JS revela no fim) vem depois do script no HTML.
    assert texto.index(SCRIPT_DA_PARTIDA) < texto.index('class="proxima-acao"')


def test_nome_com_aspas_fica_escapado_no_atributo(monkeypatch):
    from web.templates_config import templates

    _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0)])
    _jogar()
    monkeypatch.setitem(templates.env.globals, "nome_time", lambda time: 'Time "<A>"')

    texto = client.get("/fase/partida").text

    assert 'data-nome-mandante="Time &#34;&lt;A&gt;&#34;"' in texto
    assert 'data-nome-visitante="Time &#34;&lt;A&gt;&#34;"' in texto


def test_sem_js_a_tela_mostra_o_resultado_final(monkeypatch):
    """Sem JavaScript nada some: placar final, todos os gols, 90', "Fim de
    jogo", o agregado e a próxima ação já vêm no HTML."""
    _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 1)])
    _jogar()

    texto = client.get("/fase/partida").text

    assert '<span data-placar="mandante">2</span>' in texto
    assert '<span data-placar="visitante">1</span>' in texto
    assert len(re.findall(r"<li data-minuto=", texto)) == 3
    assert "Fim de jogo" in texto
    assert "<h2>Agregado parcial</h2>" in texto
    assert '<button type="submit" class="botao">Começar jogo de volta</button>' in texto


def test_partida_retomada_sem_minutos_nao_anima(monkeypatch):
    """Partida reconstruída de save (placar sem os minutos dos gols): mostra
    o placar final e não carrega o relógio."""
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    jogo.fase_atual["partidas_jogador"] = [Partida(time_a, time_b, 2, 1, [])]

    texto = client.get("/fase/partida").text

    assert '<span data-placar="mandante">2</span>' in texto
    assert '<span data-placar="visitante">1</span>' in texto
    assert "gols-partida" not in texto
    assert "<script" not in texto.lower()
    assert re.search(r'<div class="controles-velocidade"[^>]*\shidden>', texto)


def test_get_partida_repetido_nao_muda_nada_nem_grava(monkeypatch):
    jogo = _novo_jogo()
    _jogar()
    partidas = list(jogo.fase_atual["partidas_jogador"])
    gols = list(partidas[0].gols)
    bytes_antes = _bytes_do_save(jogo)

    primeira = client.get("/fase/partida")
    segunda = client.get("/fase/partida")

    assert _sem_ids_de_escudo(primeira.text) == _sem_ids_de_escudo(segunda.text)
    assert jogo.fase_atual["partidas_jogador"] == partidas
    assert jogo.fase_atual["partidas_jogador"][0].gols == gols
    assert _bytes_do_save(jogo) == bytes_antes


def test_jogar_usa_os_pesos_da_carreira(monkeypatch):
    client.post(
        "/novo-jogo/time",
        data={"campeonato": "Campeonato Teste", "time": "901", "peso_forca": "9", "peso_mando": "0"},
        follow_redirects=False,
    )
    client.get("/fase", follow_redirects=False)
    chamadas = _motor_fixo(monkeypatch, [(1, 0)])

    _jogar()
    _jogar()

    assert chamadas == [Pesos(forca=9, mando=0)] * 2


# --- volta: agregado decidido -------------------------------------------------


def test_volta_decidida_fecha_e_grava_a_fase_com_os_detalhes(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    # O jogador vence 2x0 em casa e empata 0x0 fora (ou o contrário).
    _motor_fixo(monkeypatch, [(2, 0), (0, 0)] if jogador_em_casa else [(0, 0), (2, 0)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]

    _jogar()
    assert jogo.fases_da_temporada == []  # a ida não fecha a fase (gravar a ida é da T21)
    _jogar()

    assert jogo.fase_atual["confronto_pendente"] is None
    assert jogo.disputa_penaltis is None
    confronto = jogo.fase_atual["confrontos"][-1]
    assert confronto[:3] == (time_a, time_b, jogo.time_escolhido)
    assert confronto[5]["penaltis"] is None
    assert jogo.fase_atual["proximos"][-1] is jogo.time_escolhido
    fase, = jogo.fases_da_temporada
    assert len(fase["detalhes"]) == len(fase["confrontos"]) == 2
    dados = persistencia.carregar_jogo_salvo(jogo.nome_save)
    assert dados["fases_da_temporada"] == jogo.fases_da_temporada
    assert dados["fases_da_temporada"][0]["detalhes"][-1]["penaltis"] is None
    assert [t.id for t in dados["classificados"]] == [t.id for t in jogo.fase_atual["proximos"]]

    texto = client.get("/fase/partida").text
    assert "<h2>Jogo de volta</h2>" in texto
    assert "<h2>Agregado</h2>" in texto
    assert re.search(r'<a class="botao" href="[^"]*/fase">Ver a fase</a>', texto)
    assert "Começar jogo" not in texto
    assert "Ir para os pênaltis" not in texto


def test_terceiro_post_de_jogo_responde_400_sem_mudar_nada(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0), (0, 0)])
    _jogar()
    _jogar()
    partidas = list(jogo.fase_atual["partidas_jogador"])
    confrontos = list(jogo.fase_atual["confrontos"])
    bytes_antes = _bytes_do_save(jogo)

    resposta = client.post("/fase/partida/jogar", follow_redirects=False)

    assert resposta.status_code == 400
    assert jogo.fase_atual["partidas_jogador"] == partidas
    assert jogo.fase_atual["confrontos"] == confrontos
    assert _bytes_do_save(jogo) == bytes_antes


def test_gol_fora_nao_desempata_vai_para_os_penaltis(monkeypatch):
    """Ida 2x1 para o mandante, volta 1x0 para o outro: agregado 2x2."""
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 1), (1, 0)])

    _jogar()
    _jogar()

    assert jogo.fase_atual["confronto_pendente"] is not None
    assert jogo.fases_da_temporada == []
    assert client.get("/fase", follow_redirects=False).headers["location"] == "/fase/penaltis"


# --- volta: agregado empatado -------------------------------------------------


def test_agregado_empatado_mostra_o_link_dos_penaltis(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 1)])

    _jogar()
    _jogar()

    texto = client.get("/fase/partida").text
    assert re.search(r'<a class="botao" href="[^"]*/fase/penaltis">Ir para os pênaltis</a>', texto)
    assert "Agregado empatado" in texto
    assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 400
    assert len(jogo.fase_atual["partidas_jogador"]) == 2
    assert client.post("/fase/seguir", follow_redirects=False).status_code == 400


def test_penaltis_so_abrem_depois_da_ida_e_da_volta():
    jogo = _novo_jogo()

    antes_da_ida = client.get("/fase/penaltis", follow_redirects=False)
    _jogar()
    antes_da_volta = client.get("/fase/penaltis", follow_redirects=False)

    for resposta in (antes_da_ida, antes_da_volta):
        assert resposta.status_code == 303
        assert resposta.headers["location"] == "/fase/partida"
    assert jogo.disputa_penaltis is None
    assert client.post("/fase/penaltis", data={"canto": "1"}).status_code == 404


def test_penaltis_fecham_o_confronto_com_ida_volta_e_disputa(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    _motor_fixo(monkeypatch, [(1, 1)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()
    _jogar()

    _resolver_penaltis()

    time_a_c, time_b_c, vencedor, gols_a, gols_b, detalhe = jogo.fase_atual["confrontos"][-1]
    assert (time_a_c, time_b_c) == (time_a, time_b)
    assert (gols_a, gols_b) == (2, 2)
    pen_a, pen_b = detalhe["penaltis"]
    assert vencedor is (time_a if pen_a > pen_b else time_b)
    assert [(p.mandante, p.visitante) for p in detalhe["jogos"]] == [(time_a, time_b), (time_b, time_a)]
    salvo = persistencia.carregar_jogo_salvo(jogo.nome_save)["fases_da_temporada"][0]
    assert salvo["detalhes"][-1] == {
        "jogos": [[time_a.id, time_b.id, 1, 1], [time_b.id, time_a.id, 1, 1]],
        "penaltis": [pen_a, pen_b],
    }

    texto = client.get("/fase/partida").text
    assert f"Pênaltis {pen_a} x {pen_b}" in texto
    assert re.search(r'<a class="botao" href="[^"]*/fase">Ver a fase</a>', texto)


# --- fase.html com agregado ----------------------------------------------------


def test_fase_mostra_os_confrontos_com_agregado_e_penaltis_so_quando_houve(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    _motor_fixo(monkeypatch, [(3, 0), (1, 1)] if jogador_em_casa else [(1, 1), (0, 3)])
    _jogar()
    _jogar()

    resposta = client.get("/fase")

    assert resposta.status_code == 200
    destaque = resposta.text.split("card-jogo-jogador")[1].split("</section>")[0]
    assert '<p class="placar-legenda">Agregado</p>' in destaque
    assert "Decidido nos pênaltis" not in resposta.text
    for _, _, _, gols_a, gols_b, detalhe in resposta.context["confrontos"]:
        assert len(detalhe["jogos"]) == 2
    bot = resposta.context["outros_confrontos"][0]
    if bot[5]["penaltis"] is not None:
        pen_a, pen_b = bot[5]["penaltis"]
        assert f"Agregado · Pênaltis {pen_a} x {pen_b}" in resposta.text


# --- final: mando pela campanha ----------------------------------------------


def _fase_em_que_vence(id_time, id_rival):
    """Fase já jogada (formato de ids) em que `id_time` vence os 2 jogos."""
    return {
        "nome_fase": "Semifinal",
        "confrontos": [[id_time, id_rival, id_time, 3, 0]],
        "detalhes": [{"jogos": [[id_time, id_rival, 2, 0], [id_rival, id_time, 0, 1]], "penaltis": None}],
    }


@pytest.mark.parametrize("melhor", [0, 1])
def test_final_quem_tem_melhor_campanha_manda_a_volta(melhor):
    jogador, rival = Equipe("Copa E", id=905), Equipe("Copa F", id=906)
    melhor_time = (jogador, rival)[melhor]
    estado.iniciar_jogo(
        "Copa Teste",
        jogador,
        2026,
        [jogador, rival],
        fases_da_temporada=[_fase_em_que_vence(melhor_time.id, 999)],
    )

    assert client.get("/fase", follow_redirects=False).headers["location"] == "/fase/partida"

    jogo = estado.obter_jogo()
    _, time_b = jogo.fase_atual["confronto_pendente"]
    assert time_b is melhor_time
    texto = client.get("/fase/partida").text
    em_casa_na_ida = "Fora" if melhor_time is jogador else "Em casa"
    assert f'<span class="chip">{em_casa_na_ida}</span>' in texto


# --- temporada inteira pelo TestClient ----------------------------------------


@pytest.mark.parametrize("semente", [0, 1, 2, 3])
def test_temporada_inteira_ida_volta_penaltis_ate_o_campeao(semente):
    random.seed(semente)
    jogo = _novo_jogo("Copa Teste", 905)
    passos = []

    for _ in range(20):
        resposta = client.get("/fase", follow_redirects=False)
        if resposta.status_code == 303:
            destino = resposta.headers["location"]
            if destino == "/fase/partida":
                assert client.get("/fase/partida").status_code == 200
                _jogar()
                passos.append("jogo")
            else:
                assert destino == "/fase/penaltis"
                assert len(jogo.fase_atual["partidas_jogador"]) == 2
                _resolver_penaltis()
                passos.append("penaltis")
            continue
        assert resposta.status_code == 200
        assert "Agregado" in resposta.text
        passos.append("fase")
        seguir = client.post("/fase/seguir", follow_redirects=False)
        if seguir.headers["location"] == "/campeao":
            break
    else:
        pytest.fail("a temporada não terminou")

    assert jogo.campeao is not None
    assert client.get("/campeao").status_code == 200
    # Sem o jogador eliminado, cada fase dele tem exatamente 2 jogos antes.
    assert passos[:2] == ["jogo", "jogo"]
    historico = persistencia.carregar_jogo_salvo(jogo.nome_save)["historico"]
    assert len(historico) == 1
    for fase in historico[0]["fases"]:
        assert len(fase["detalhes"]) == len(fase["confrontos"])
        for confronto, detalhe in zip(fase["confrontos"], fase["detalhes"]):
            assert len(detalhe["jogos"]) == 2
            assert (confronto[3] == confronto[4]) == (detalhe["penaltis"] is not None)


# --- save travado ---------------------------------------------------------------


def test_volta_decidida_com_save_travado_nao_da_500(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0), (0, 0)])

    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    _jogar()
    _jogar()

    assert jogo.save_pendente is not None
    temporada, _, fases, fase_parcial = jogo.save_pendente
    assert temporada == 2027  # final decidida: retrato da próxima temporada
    assert fase_parcial is None  # fase fechada: sem jogo de ida salvo
    tela = client.get("/fase/partida")
    assert tela.status_code == 200
    assert persistencia.MENSAGEM_SAVE_TRAVADO in tela.text


# --- casos de borda (game-tester) ------------------------------------------------


def _contar_registros(monkeypatch):
    """Espiona `registrar_vitoria`/`registrar_eliminacao`: devolve os dicts
    `{id_time: vezes}` de cada um."""
    vitorias, eliminacoes = {}, {}
    vitoria_original = Equipe.registrar_vitoria
    eliminacao_original = Equipe.registrar_eliminacao

    def vitoria(self):
        vitorias[self.id] = vitorias.get(self.id, 0) + 1
        vitoria_original(self)

    def eliminacao(self):
        eliminacoes[self.id] = eliminacoes.get(self.id, 0) + 1
        eliminacao_original(self)

    monkeypatch.setattr(Equipe, "registrar_vitoria", vitoria)
    monkeypatch.setattr(Equipe, "registrar_eliminacao", eliminacao)
    return vitorias, eliminacoes


def _vencer_penaltis(monkeypatch):
    """Disputa em que o jogador sempre marca (chuta no 2) e sempre defende
    (pula no 1), com o `randint` dos pênaltis fixo em 1."""
    import penaltis
    from web.rotas.jogo import _turno_atual

    monkeypatch.setattr(penaltis.random, "randint", lambda a, b: 1)
    client.get("/fase/penaltis")
    jogo = estado.obter_jogo()
    for _ in range(40):
        canto = "2" if _turno_atual(jogo.disputa_penaltis["estado"]) == "a" else "1"
        resposta = client.post("/fase/penaltis", data={"canto": canto}, follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/fase":
            return
    pytest.fail("a disputa não terminou")


@pytest.mark.parametrize("empate", [False, True])
def test_vitoria_e_eliminacao_registradas_uma_vez_por_confronto(monkeypatch, empate):
    vitorias, eliminacoes = _contar_registros(monkeypatch)
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    if empate:
        _motor_fixo(monkeypatch, [(1, 1)])
    else:
        _motor_fixo(monkeypatch, [(2, 0), (0, 0)] if jogador_em_casa else [(0, 0), (2, 0)])

    # GETs repetidos antes, entre e depois dos jogos não registram nada.
    client.get("/fase/partida")
    _jogar()
    client.get("/fase/partida")
    _jogar()
    client.get("/fase/partida")
    client.get("/fase", follow_redirects=False)
    if empate:
        _vencer_penaltis(monkeypatch)
    client.get("/fase/partida")
    client.get("/fase")

    assert sum(vitorias.values()) == 2
    assert sum(eliminacoes.values()) == 2
    assert all(v == 1 for v in vitorias.values())
    assert all(v == 1 for v in eliminacoes.values())
    assert set(vitorias) | set(eliminacoes) == {905, 906, 907, 908}
    assert vitorias.get(905) == 1


@pytest.mark.parametrize("jogador_time_a", [True, False])
def test_penaltis_vencedor_e_placar_do_ponto_de_vista_do_time_a(monkeypatch, jogador_time_a):
    """O jogador vence a disputa sendo `time_a` ou `time_b` do confronto:
    o vencedor e os pênaltis do detalhe ficam do lado certo."""
    from types import SimpleNamespace

    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"}, follow_redirects=False)
    jogo = estado.obter_jogo()
    indice = jogo.classificados.index(jogo.time_escolhido)
    jogador_e_time_x = indice % 2 == 0
    # decidir_mando: random() < 0.5 -> (time_x, time_y).
    valor = 0.0 if jogador_e_time_x == jogador_time_a else 0.9
    monkeypatch.setattr(campeonato, "random", SimpleNamespace(random=lambda: valor))
    client.get("/fase", follow_redirects=False)
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    assert (time_a is jogo.time_escolhido) == jogador_time_a

    _motor_fixo(monkeypatch, [(0, 0)])
    _jogar()
    _jogar()
    _vencer_penaltis(monkeypatch)

    _, _, vencedor, gols_a, gols_b, detalhe = jogo.fase_atual["confrontos"][-1]
    assert vencedor is jogo.time_escolhido
    assert (gols_a, gols_b) == (0, 0)
    pen_a, pen_b = detalhe["penaltis"]
    assert (pen_a > pen_b) == jogador_time_a
    assert jogo.fase_atual["proximos"][-1] is jogo.time_escolhido
    salvo = persistencia.carregar_jogo_salvo(jogo.nome_save)["fases_da_temporada"][0]
    id_a, id_b, id_vencedor, _, _ = salvo["confrontos"][-1]
    assert (id_a, id_b, id_vencedor) == (time_a.id, time_b.id, 905)
    assert salvo["detalhes"][-1]["penaltis"] == [pen_a, pen_b]


def test_get_partida_com_penaltis_pendentes_nao_abre_disputa_nem_grava(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(0, 0)])
    _jogar()
    _jogar()
    bytes_antes = _bytes_do_save(jogo)

    for _ in range(3):
        assert client.get("/fase/partida").status_code == 200

    assert jogo.disputa_penaltis is None
    assert jogo.fases_da_temporada == []
    assert _bytes_do_save(jogo) == bytes_antes


def test_get_partida_depois_de_decidido_nao_regrava_nem_fecha_de_novo(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    _motor_fixo(monkeypatch, [(1, 0), (0, 0)] if jogador_em_casa else [(0, 0), (1, 0)])
    _jogar()
    _jogar()
    bytes_antes = _bytes_do_save(jogo)
    fases = list(jogo.fases_da_temporada)

    primeira = client.get("/fase/partida")
    segunda = client.get("/fase/partida")

    assert _sem_ids_de_escudo(primeira.text) == _sem_ids_de_escudo(segunda.text)
    assert jogo.fases_da_temporada == fases
    assert _bytes_do_save(jogo) == bytes_antes
    assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 400


def test_jogador_eliminado_partida_redireciona_e_jogar_da_400(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    # O jogador perde 0x2 em casa e 0x0 fora (ou o contrário).
    _motor_fixo(monkeypatch, [(0, 2), (0, 0)] if jogador_em_casa else [(0, 0), (0, 2)])
    _jogar()
    _jogar()
    assert jogo.fase_atual["proximos"][-1] is not jogo.time_escolhido
    assert client.post("/fase/seguir", follow_redirects=False).status_code == 303

    # Próxima fase sem o jogador: sai decidida; /fase/partida volta para /fase.
    assert client.get("/fase").status_code == 200
    resposta = client.get("/fase/partida", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase"
    assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 400


# --- visual da tela de partida (E-023-T18) -----------------------------------


def _card(texto, classe):
    """Trecho do HTML de `<section class="card ... classe">` até o `</section>`."""
    return texto.split(classe, 1)[1].split("</section>", 1)[0]


def test_anti_spoiler_marca_com_js_antes_do_card(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 1)])
    _jogar()

    texto = client.get("/fase/partida").text

    # Síncrono (sem defer) e antes do card: o <html> já tem `com-js` quando
    # o placar é desenhado; o partida.js (defer) vem depois do card.
    assert texto.index(SCRIPT_COM_JS) < texto.index("card-partida") < texto.index(SCRIPT_DA_PARTIDA)


@pytest.mark.parametrize("caso", ["antes_da_ida", "retomada"])
def test_sem_relogio_nao_marca_com_js(caso):
    """Sem o partida.js ninguém poria `partida-pronta`: o com-js.js também
    não pode vir, senão o resultado ficaria escondido até o `load`."""
    jogo = _novo_jogo()
    if caso == "retomada":
        time_a, time_b = jogo.fase_atual["confronto_pendente"]
        jogo.fase_atual["partidas_jogador"] = [Partida(time_a, time_b, 2, 1, [])]
        jogo.fase_atual["partidas_retomadas"] = 1

    texto = client.get("/fase/partida").text

    assert "com-js.js" not in texto
    assert "partida.js" not in texto


def test_script_com_js_e_servido_e_libera_a_tela_no_load():
    resposta = client.get("/static/js/com-js.js")

    assert resposta.status_code == 200
    assert "javascript" in resposta.headers["content-type"]
    codigo = resposta.text
    assert 'classList.add("com-js")' in codigo
    # Rede de segurança: se o partida.js não rodar, o `load` libera a tela.
    assert 'addEventListener("load"' in codigo
    assert 'classList.add("partida-pronta")' in codigo
    assert ".innerHTML" not in codigo
    assert ".style" not in codigo


def test_partida_js_marca_pronta_em_todos_os_caminhos():
    codigo = client.get("/static/js/partida.js").text

    assert 'classList.add("partida-pronta")' in codigo
    # try/finally em volta de toda a montagem: return antecipado ou erro
    # também liberam a tela.
    assert re.search(r"try\s*\{\s*iniciar\(\);\s*\}\s*finally\s*\{\s*marcarPronta\(\);\s*\}", codigo)


def test_relogio_e_gols_falam_minutos_para_o_leitor_de_tela(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0)])
    _jogar()

    texto = client.get("/fase/partida").text

    assert '<span class="visualmente-oculto" data-relogio-falado>90 minutos</span>' in texto
    assert (
        '<span class="gol-minuto">10<span aria-hidden="true">\'</span>'
        '<span class="visualmente-oculto"> minutos</span></span>'
    ) in texto


def test_lista_de_gols_tem_rotulo_e_papel_de_lista(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(2, 2)])
    _jogar()

    texto = client.get("/fase/partida").text

    assert '<ol class="gols-partida" role="list" aria-label="Gols">' in texto


def test_placar_grande_poe_o_mandante_primeiro_com_casa_e_fora(monkeypatch):
    """Na volta o mandante é o `time_b` do confronto: ele vem primeiro no
    placar grande, marcado "Casa"; o agregado segue na ordem da ida."""
    jogo = _novo_jogo("Copa Teste", 905)
    _motor_fixo(monkeypatch, [(1, 0), (0, 0)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()
    _jogar()

    texto = client.get("/fase/partida").text
    card = _card(texto, "card-partida")

    assert card.index(f">{time_b.nome}</span>") < card.index(f">{time_a.nome}</span>")
    assert re.findall(r'<span class="rotulo placar-mando">(\w+)</span>', card) == ["Casa", "Fora"]
    placar_agregado = _card(texto, "card-agregado").split('class="jogos-confronto"')[0]
    assert placar_agregado.index(f">{time_a.nome}</span>") < placar_agregado.index(f">{time_b.nome}</span>")


def test_agregado_lista_ida_e_volta_com_o_mandante_marcado(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    _motor_fixo(monkeypatch, [(2, 1), (0, 0)])
    time_a, time_b = jogo.fase_atual["confronto_pendente"]
    _jogar()

    agregado_ida = _card(client.get("/fase/partida").text, "card-agregado")
    assert agregado_ida.count("<li>") == 1
    assert '<span class="rotulo">Ida</span>' in agregado_ida

    _jogar()

    agregado = _card(client.get("/fase/partida").text, "card-agregado")
    assert agregado.count('<ol class="jogos-confronto">') == 1
    assert (
        f'<li><span class="rotulo">Ida</span> <span class="jogo-confronto"><span class="jogo-mandante">'
        f'{time_a.nome} <span class="jogo-casa">(em casa)</span></span> '
        f'<span class="jogo-gols">2 x 1</span> <span class="jogo-visitante">{time_b.nome}</span></span></li>'
    ) in agregado
    assert (
        f'<li><span class="rotulo">Volta</span> <span class="jogo-confronto"><span class="jogo-mandante">'
        f'{time_b.nome} <span class="jogo-casa">(em casa)</span></span> '
        f'<span class="jogo-gols">0 x 0</span> <span class="jogo-visitante">{time_a.nome}</span></span></li>'
    ) in agregado


def test_contexto_traz_os_jogos_disputados(monkeypatch):
    jogo = _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0)])

    assert client.get("/fase/partida").context["jogos"] == []
    _jogar()

    assert client.get("/fase/partida").context["jogos"] == jogo.fase_atual["partidas_jogador"]


def test_confronto_decidido_leva_a_ver_a_fase_e_nao_mais_seguir(monkeypatch):
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    _motor_fixo(monkeypatch, [(2, 0), (0, 0)] if jogador_em_casa else [(0, 0), (2, 0)])
    _jogar()
    _jogar()

    texto = client.get("/fase/partida").text

    assert re.search(r'<a class="botao" href="[^"]*/fase">Ver a fase</a>', texto)
    assert ">Seguir<" not in texto
    # A tela da fase continua com "Seguir".
    assert '<button type="submit" class="botao">Seguir</button>' in client.get("/fase").text


def test_pre_jogo_tem_casa_e_fora_e_o_mando_do_jogador():
    jogo = _novo_jogo()
    time_a, time_b = jogo.fase_atual["confronto_pendente"]

    card = _card(client.get("/fase/partida").text, "card-pre-jogo")

    assert card.index(f">{time_a.nome}</span>") < card.index(f">{time_b.nome}</span>")
    assert re.findall(r'<span class="rotulo placar-mando">(\w+)</span>', card) == ["Casa", "Fora"]
    assert '<span class="visualmente-oculto">Seu time joga: </span>' in card


def test_controles_de_velocidade_sao_botoes_secundarios_pequenos(monkeypatch):
    _novo_jogo()
    _motor_fixo(monkeypatch, [(1, 0)])
    _jogar()

    texto = client.get("/fase/partida").text

    classes = re.findall(r'<button type="button" class="([^"]*)" data-velocidade=', texto)
    assert classes == ["botao botao-secundario botao-pequeno"] * 4


def test_fase_com_detalhe_sem_jogos_nao_quebra(monkeypatch):
    """O `set ida, volta` da macro da fase fica protegido por `if`."""
    jogo = _novo_jogo("Copa Teste", 905)
    jogador_em_casa = _jogador_mandante_da_ida(jogo)
    _motor_fixo(monkeypatch, [(2, 0), (0, 0)] if jogador_em_casa else [(0, 0), (2, 0)])
    _jogar()
    _jogar()
    for confronto in jogo.fase_atual["confrontos"]:
        confronto[5]["jogos"] = []

    resposta = client.get("/fase")

    assert resposta.status_code == 200
    assert "jogos-confronto" not in resposta.text


# --- CSS da partida (E-023-T18) ----------------------------------------------


@pytest.fixture(scope="module")
def css():
    return re.sub(r"/\*.*?\*/", "", client.get("/static/css/estilo.css").text, flags=re.DOTALL)


def _regra(css, seletor):
    achado = re.search(r"(?:^|\})\s*" + re.escape(seletor) + r"\s*\{([^}]*)\}", css)
    assert achado, f"regra {seletor!r} não encontrada"
    return achado.group(1)


@pytest.mark.parametrize(
    "classe",
    [
        ".cabecalho-partida",
        ".card-partida",
        ".relogio",
        ".estado-partida",
        ".placar-partida",
        ".gols-partida",
        ".card-agregado",
        ".placar-agregado",
        ".card-pre-jogo",
        ".placar-pre-jogo",
        ".proxima-acao",
        ".controles-velocidade",
    ],
)
def test_toda_classe_da_partida_tem_estilo(css, classe):
    assert re.search(re.escape(classe) + r"(?![-\w])[^{}]*\{", css), classe


def test_secao_da_partida_existe():
    assert "/* Partida (E-023)" in client.get("/static/css/estilo.css").text


def test_cards_da_partida_com_40rem_centralizados(css):
    regra = _regra(css, ".card-partida,\n.card-agregado,\n.card-pre-jogo,\n.proxima-acao")

    assert "max-width: 40rem" in regra
    assert "margin: 0 auto" in regra


def test_relogio_mono_azul_tabular_e_sem_pular(css):
    relogio = _regra(css, ".relogio")

    assert "font-family: var(--fonte-numeros)" in relogio
    assert "color: var(--cor-acido)" in relogio
    assert "font-variant-numeric: tabular-nums" in relogio
    assert "clamp(" in relogio
    assert "min-height" in relogio
    estado_partida = _regra(css, ".estado-partida")
    assert "font-family: var(--fonte-numeros)" in estado_partida
    assert "min-width" in estado_partida


def test_lista_de_gols_sem_marcador(css):
    assert "list-style: none" in _regra(css, ".gols-partida")


def test_controles_quebram_e_tem_44px(css):
    assert "flex-wrap: wrap" in _regra(css, ".controles-velocidade")
    assert "min-height: 2.75rem" in _regra(css, ".controles-velocidade .botao")


def test_velocidade_escolhida_tem_sinal_alem_da_cor(css):
    ativo = _regra(css, '.controles-velocidade .botao[aria-pressed="true"]')

    assert "border-color: var(--cor-acido)" in ativo
    assert "box-shadow" in ativo
    assert "content:" in _regra(css, '.controles-velocidade .botao[aria-pressed="true"]::before')


def test_hidden_vence_o_display_do_botao(css):
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important;\s*\}", css)


def test_anti_spoiler_esconde_o_resultado_ate_partida_pronta(css):
    grupo = re.search(r"((?:\.com-js:not\(\.partida-pronta\)[^,{]+,?\s*)+)\{([^}]*)\}", css)

    assert grupo
    seletores, corpo = grupo.groups()
    assert "visibility: hidden" in corpo
    for alvo in (".placar-gols", ".gols-partida", ".card-agregado", ".proxima-acao", ".relogio"):
        assert alvo in seletores, alvo


def test_placares_da_partida_empilham_no_celular(css):
    achado = re.search(
        r"@media \(max-width: 30rem\)\s*\{\s*\.placar-partida,\s*\.placar-agregado,\s*\.placar-pre-jogo\s*\{([^}]*)\}",
        css,
    )

    assert achado
    assert "grid-template-columns: 1fr" in achado.group(1)
