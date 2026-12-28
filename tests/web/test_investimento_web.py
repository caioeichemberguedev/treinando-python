"""E-024-T7: etapa de investimento entre temporadas na web.

`GET /carreira/investimento` só mostra; `POST /campeao/continuar` paga cota
e bilheteria, aplica as compras, sorteia e grava uma vez. Os valores
esperados saem das funções e constantes de `investimento.py`, que podem ser
recalibradas. `DIR_SAVES` fica em `tmp_path` (`tests/conftest.py`).
"""

import html
import json
import random
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import menu
import persistencia
import web.estado as estado
import web.rotas.jogo as rotas_jogo
from investimento import (
    COTA_POR_TEMPORADA,
    FORCA_MAXIMA,
    LIMITE_PACOTES_MARKETING,
    PRECO_PACOTE_MARKETING,
    RENDA_POR_TORCEDOR,
    TORCEDORES_POR_PACOTE,
    Compra,
    custo_da_compra,
    dinheiro_disponivel,
    maximo_de_pacotes,
    maximo_de_pontos,
    renda_de_bilheteria,
    rivais_que_mais_cresceram,
)
from partida import Pesos
from web.main import app

client = TestClient(app)

TELA = "/carreira/investimento"
CONTINUAR = "/campeao/continuar"
TITULO_DO_RESUMO = "<h2>Resumo dos investimentos</h2>"
SALVAR_REAL = persistencia.salvar_jogo


@pytest.fixture(autouse=True)
def equipes_de_teste(tmp_path, monkeypatch):
    """`equipes.json` de teste com 8 times e nenhum jogo em memória."""
    dados = {
        "Copa Teste": [
            {"id": 905 + i, "nome": f"Copa {letra}", "financas": 10_000_000, "fas": 100_000, "titulos": 0, "forca": 50}
            for i, letra in enumerate("EFGHIJKL")
        ],
    }
    arquivo = tmp_path / "equipes.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))
    monkeypatch.setattr(estado, "_jogo_atual", None)


def _decidir_fase():
    """Joga o que falta do confronto do jogador até a fase ficar decidida."""
    while True:
        resposta = client.get("/fase", follow_redirects=False)
        if resposta.status_code == 200:
            return
        if resposta.headers["location"] == "/fase/partida":
            client.post("/fase/partida/jogar", follow_redirects=False)
        else:
            client.get("/fase/penaltis")
            client.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)


@pytest.fixture
def jogo():
    """Carreira jogada pela web até o campeão, já em `/campeao`."""
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"}, follow_redirects=False)
    while True:
        _decidir_fase()
        if client.post("/fase/seguir", follow_redirects=False).headers["location"] == "/campeao":
            return estado.obter_jogo()


@pytest.fixture
def gravacoes(jogo, monkeypatch):
    """Conta as gravações feitas depois do campeão, sem impedi-las."""
    chamadas = []

    def espiao(*args, **kwargs):
        chamadas.append(args)
        return SALVAR_REAL(*args, **kwargs)

    monkeypatch.setattr(persistencia, "salvar_jogo", espiao)
    return chamadas


def _valores(times):
    return {time.id: time.to_dict() for time in times}


def _bytes_do_save(jogo):
    return Path(persistencia._caminho_save(jogo.nome_save)).read_bytes()


def _retrato(jogo):
    """Tudo o que um GET ou um POST inválido não pode mudar."""
    return (
        jogo.temporada, jogo.campeao, list(jogo.classificados), list(jogo.fases_da_temporada),
        jogo.save_pendente, jogo.resumo_investimento, _valores(jogo.times_do_campeonato), _bytes_do_save(jogo),
    )


def _continuar(**campos):
    return client.post(CONTINUAR, data=campos, follow_redirects=False)


def _texto(resposta):
    return html.unescape(resposta.text)


# --- GET /carreira/investimento ---------------------------------------------


def test_tela_sem_jogo_retorna_404():
    assert client.get(TELA).status_code == 404


def test_tela_sem_campeao_volta_para_a_carreira():
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "905"}, follow_redirects=False)

    resposta = client.get(TELA, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"


def test_abrir_a_tela_varias_vezes_nao_muda_estado_nem_grava(jogo, gravacoes):
    antes = _retrato(jogo)

    for _ in range(3):
        assert client.get(TELA).status_code == 200

    assert _retrato(jogo) == antes
    assert gravacoes == []


def test_tela_mostra_as_parcelas_do_dinheiro_e_explica_a_bilheteria(jogo):
    time = jogo.time_escolhido

    resposta = client.get(TELA)

    assert resposta.context["saldo"] == {
        "financas": time.financas,
        "cota": COTA_POR_TEMPORADA,
        "bilheteria": renda_de_bilheteria(time),
        "disponivel": dinheiro_disponivel(time),
    }
    for valor in resposta.context["saldo"].values():
        assert f"<dd>R$ {valor:,}</dd>" in resposta.text
    assert "torcedores rendem dinheiro todo ano" in resposta.text
    assert f"Para a temporada {jogo.temporada + 1}" in resposta.text
    assert "<script" not in resposta.text


def test_selects_so_trazem_o_que_cabe_no_dinheiro(jogo):
    time = jogo.time_escolhido
    disponivel = dinheiro_disponivel(time)

    contexto = client.get(TELA).context

    reforcos, marketing = contexto["reforcos"]["opcoes"], contexto["marketing"]["opcoes"]
    assert [opcao["valor"] for opcao in reforcos] == list(range(maximo_de_pontos(time.forca, disponivel) + 1))
    assert [opcao["valor"] for opcao in marketing] == list(range(maximo_de_pacotes(disponivel) + 1))
    assert all(opcao["custo"] <= disponivel for opcao in reforcos + marketing)


def test_opcao_mostra_a_forca_final_e_o_custo_total(jogo):
    forca = jogo.time_escolhido.forca
    custo = custo_da_compra(forca, Compra(pontos_forca=2))

    assert f"+2 (força {forca + 2}) — R$ {custo:,}</option>" in client.get(TELA).text


def test_time_com_forca_maxima_so_ve_a_opcao_nenhum_reforco(jogo):
    jogo.time_escolhido.forca = FORCA_MAXIMA

    resposta = client.get(TELA)

    assert resposta.status_code == 200
    assert [opcao["valor"] for opcao in resposta.context["reforcos"]["opcoes"]] == [0]
    assert "A força do time já está no máximo." in resposta.text


@pytest.mark.parametrize("pesos, trechos", [
    (Pesos(), ["Guardar uma reserva também ajuda nas partidas, mas pouco."]),
    (Pesos(financas=0), ["O peso das finanças é 0"]),
    (Pesos(forca=0), ["Guardar uma reserva", "O peso da força é 0"]),
    (Pesos(torcida=0), ["Guardar uma reserva", "continua rendendo bilheteria todo ano"]),
])
def test_avisos_de_reserva_e_de_peso_zero(jogo, pesos, trechos):
    jogo.pesos = pesos

    resposta = client.get(TELA)

    avisos = re.findall(r'<p class="aviso">(.*?)</p>', resposta.text)
    assert len(avisos) == len(trechos)
    for aviso, trecho in zip(avisos, trechos):
        assert trecho in aviso


# --- POST /campeao/continuar -------------------------------------------------


def test_investir_aplica_a_compra_e_grava_uma_vez(jogo, gravacoes):
    time = jogo.time_escolhido
    compra = Compra(pontos_forca=2, pacotes_marketing=1)
    antes = time.to_dict()
    saldo_esperado = dinheiro_disponivel(time) - custo_da_compra(time.forca, compra)

    resposta = _continuar(pontos_forca="2", pacotes_marketing="1")

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    assert (time.forca, time.fas, time.financas) == (
        antes["forca"] + 2, antes["fas"] + TORCEDORES_POR_PACOTE, saldo_esperado
    )
    assert len(gravacoes) == 1
    dados = persistencia.carregar_jogo_salvo(jogo.nome_save)
    assert dados["temporada"] == jogo.temporada == 2027
    assert [t.id for t in dados["classificados"]] == [t.id for t in jogo.classificados]
    assert _valores(dados["elenco"]) == _valores(jogo.times_do_campeonato)


@pytest.mark.parametrize("campos", [{}, {"pontos_forca": "", "pacotes_marketing": " "}, {"pontos_forca": "0"}])
def test_pular_paga_cota_e_bilheteria_a_todos_e_os_rivais_investem(jogo, campos):
    time = jogo.time_escolhido
    forca, fas = time.forca, time.fas
    disponiveis = {t.id: dinheiro_disponivel(t) for t in jogo.times_do_campeonato}

    assert _continuar(**campos).status_code == 303

    assert (time.forca, time.fas, time.financas) == (forca, fas, disponiveis[time.id])
    rivais = [t for t in jogo.times_do_campeonato if t is not time]
    assert all(rival.financas <= disponiveis[rival.id] for rival in rivais)
    assert any(rival.financas < disponiveis[rival.id] for rival in rivais)


def test_repetir_o_post_retorna_404_sem_segunda_cota_nem_compra(jogo, gravacoes):
    _continuar(pontos_forca="1")
    antes = _retrato(jogo)

    resposta = _continuar(pontos_forca="1")

    assert resposta.status_code == 404
    assert _retrato(jogo) == antes
    assert len(gravacoes) == 1


@pytest.mark.parametrize("campo, rotulo", [("pontos_forca", "Reforços"), ("pacotes_marketing", "Marketing")])
@pytest.mark.parametrize("valor", ["abc", "-1", "1.5", "²", "①", "٣", "+1", "9" * 5000])
def test_valor_que_nao_e_numero_retorna_400_sem_mudar_nada(jogo, gravacoes, campo, rotulo, valor):
    antes = _retrato(jogo)

    resposta = _continuar(**{campo: valor})

    assert resposta.status_code == 400
    assert resposta.context["erros"] == [f"{rotulo}: escolha uma das opções da lista."]
    assert '<ul class="erros" role="alert">' in resposta.text
    assert _retrato(jogo) == antes
    assert gravacoes == []


def test_acima_dos_limites_retorna_400_com_os_erros_da_regra(jogo, gravacoes):
    antes = _retrato(jogo)

    resposta = _continuar(pontos_forca=str(FORCA_MAXIMA), pacotes_marketing=str(LIMITE_PACOTES_MARKETING + 1))

    assert resposta.status_code == 400
    assert len(resposta.context["erros"]) == 2
    assert f"A força não pode passar de {FORCA_MAXIMA}" in _texto(resposta)
    assert f"O limite de marketing é de {LIMITE_PACOTES_MARKETING} pacotes" in _texto(resposta)
    assert _retrato(jogo) == antes
    assert gravacoes == []


def test_soma_acima_do_disponivel_retorna_400_e_mantem_a_escolha(jogo, gravacoes):
    """Cada escolha cabe sozinha, mas as duas juntas não."""
    time = jogo.time_escolhido
    disponivel = dinheiro_disponivel(time)
    pontos, pacotes = maximo_de_pontos(time.forca, disponivel), maximo_de_pacotes(disponivel)
    antes = _retrato(jogo)

    resposta = _continuar(pontos_forca=str(pontos), pacotes_marketing=str(pacotes))

    assert resposta.status_code == 400
    assert "O investimento custa" in _texto(resposta)
    assert f'<option value="{pontos}" selected>' in resposta.text
    assert f'<option value="{pacotes}" selected>' in resposta.text
    assert _retrato(jogo) == antes
    assert gravacoes == []


def test_investir_depois_de_recarregar_a_carreira_paga_uma_cota_so(jogo, monkeypatch):
    disponivel = dinheiro_disponivel(jogo.time_escolhido)
    client.get(TELA)
    monkeypatch.setattr(estado, "_jogo_atual", None)
    client.post(f"/saves/{jogo.nome_save}/carregar", follow_redirects=False)

    assert client.get(TELA).status_code == 200
    assert _continuar().status_code == 303

    assert estado.obter_jogo().time_escolhido.financas == disponivel


# --- save travado --------------------------------------------------------------


def test_save_travado_guarda_o_elenco_investido_e_tentar_de_novo_nao_investe_outra_vez(jogo, monkeypatch):
    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    bytes_antes = _bytes_do_save(jogo)
    monkeypatch.setattr(persistencia, "salvar_jogo", travado)

    assert _continuar(pontos_forca="2").status_code == 303

    investidos = _valores(jogo.times_do_campeonato)
    temporada, pendentes, fases, fase_parcial = jogo.save_pendente
    assert (temporada, fases, fase_parcial) == (2027, [], None)
    assert _valores(pendentes) == investidos
    assert _bytes_do_save(jogo) == bytes_antes
    assert persistencia.MENSAGEM_SAVE_TRAVADO in _texto(client.get("/carreira"))

    monkeypatch.setattr(persistencia, "salvar_jogo", SALVAR_REAL)
    assert client.post("/carreira/salvar", follow_redirects=False).status_code == 303

    assert jogo.save_pendente is None
    assert _valores(jogo.times_do_campeonato) == investidos
    assert _valores(persistencia.carregar_jogo_salvo(jogo.nome_save)["elenco"]) == investidos


# --- resumo no dashboard ---------------------------------------------------------


def test_resumo_mostra_o_time_e_os_rivais_que_mais_cresceram(jogo, monkeypatch):
    evolucoes = []
    virar_real = rotas_jogo.virar_temporada

    def espiao(*args, **kwargs):
        evolucoes.extend(virar_real(*args, **kwargs))
        return list(evolucoes)

    monkeypatch.setattr(rotas_jogo, "virar_temporada", espiao)
    forca = jogo.time_escolhido.forca
    _continuar(pontos_forca="2")

    resposta = client.get("/carreira")

    resumo = resposta.context["resumo_investimento"]
    assert resumo["jogador"] == next(e for e in evolucoes if e.id_time == 905)
    assert resumo["rivais"] == rivais_que_mais_cresceram(evolucoes, 905)
    assert resumo["saldo"] == jogo.time_escolhido.financas
    secao = resposta.text.split(TITULO_DO_RESUMO, 1)[1].split("</section>", 1)[0]
    assert f"<dd>{forca} → {forca + 2}</dd>" in secao
    for rival in resumo["rivais"]:
        assert f"<td>{rival.forca_antes} → {rival.forca_depois}</td>" in secao


def test_resumo_some_depois_da_primeira_fase_fechada(jogo):
    assert TITULO_DO_RESUMO not in client.get("/carreira").text
    _continuar()
    client.get("/fase", follow_redirects=False)  # fase montada, ainda não fechada
    assert TITULO_DO_RESUMO in client.get("/carreira").text

    _decidir_fase()

    assert TITULO_DO_RESUMO not in client.get("/carreira").text


def test_pular_aparece_no_resumo_como_dinheiro_guardado(jogo):
    _continuar()

    assert "Você guardou o dinheiro nesta virada." in client.get("/carreira").text


def test_novo_jogo_nao_tem_resumo(jogo):
    _continuar()
    client.post("/novo-jogo/time", data={"campeonato": "Copa Teste", "time": "906"}, follow_redirects=False)

    assert TITULO_DO_RESUMO not in client.get("/carreira").text


# --- validação E-024-T7/T10: paridade, bilheteria e retratos -----------------------


def test_opcoes_custam_o_que_o_post_cobra(jogo):
    """O custo mostrado em cada `<option>` é o que sai do saldo."""
    time = jogo.time_escolhido
    contexto = client.get(TELA).context
    pontos = contexto["reforcos"]["opcoes"][3]
    pacotes = contexto["marketing"]["opcoes"][2]
    disponivel = contexto["saldo"]["disponivel"]

    _continuar(pontos_forca=str(pontos["valor"]), pacotes_marketing=str(pacotes["valor"]))

    assert time.financas == disponivel - pontos["custo"] - pacotes["custo"]
    assert time.forca == pontos["forca"]
    assert jogo.resumo_investimento["jogador"].gasto == pontos["custo"] + pacotes["custo"]


def test_bilheteria_da_web_usa_a_torcida_de_antes_da_compra(jogo):
    time = jogo.time_escolhido
    financas, fas = time.financas, time.fas

    _continuar(pacotes_marketing="3")

    assert time.financas == financas + COTA_POR_TEMPORADA + fas * RENDA_POR_TORCEDOR - 3 * PRECO_PACOTE_MARKETING


@pytest.mark.parametrize("montar_fase", [False, True])
def test_trocar_pesos_com_a_virada_pendente_grava_sem_investir_outra_vez(jogo, monkeypatch, montar_fase):
    def travado(*args, **kwargs):
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)

    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    _continuar(pontos_forca="2", pacotes_marketing="1")
    investidos = _valores(jogo.times_do_campeonato)
    if montar_fase:  # os bots da fase nova já receberam prêmio, só na memória
        client.get("/fase", follow_redirects=False)
        assert _valores(jogo.times_do_campeonato) != investidos

    monkeypatch.setattr(persistencia, "salvar_jogo", SALVAR_REAL)
    pesos = {"peso_forca": "9", "peso_financas": "1", "peso_torcida": "0", "peso_mando": "5"}
    assert client.post("/carreira/configuracoes", data=pesos, follow_redirects=False).status_code == 303

    assert jogo.save_pendente is None
    salvo = persistencia.carregar_jogo_salvo(jogo.nome_save)
    assert salvo["pesos"] == Pesos(forca=9, financas=1, torcida=0, mando=5)
    assert salvo["temporada"] == 2027
    assert _valores(salvo["elenco"]) == investidos


class _DepoisDeGravar(Exception):
    """Interrompe o terminal logo depois da gravação da virada."""


@pytest.mark.parametrize("pontos, pacotes", [(0, 0), (3, 2)])
def test_mesma_semente_da_a_mesma_virada_no_terminal_e_na_web(jogo, monkeypatch, pontos, pacotes):
    nome = jogo.nome_save
    caminho = Path(persistencia._caminho_save(nome))
    entre_temporadas = caminho.read_bytes()

    client.post(f"/saves/{nome}/carregar", follow_redirects=False)
    random.seed(77)
    _continuar(pontos_forca=str(pontos), pacotes_marketing=str(pacotes))
    da_web = persistencia.carregar_jogo_salvo(nome)

    caminho.write_bytes(entre_temporadas)

    def parar(comando):
        raise _DepoisDeGravar

    teclas = iter(["s", str(pontos), str(pacotes), "s"])
    monkeypatch.setattr("builtins.input", lambda *args: next(teclas))
    monkeypatch.setattr(menu, "escolher_save", lambda acao: nome)
    monkeypatch.setattr(menu.os, "system", parar)
    random.seed(77)
    with pytest.raises(_DepoisDeGravar):
        menu.carregar_jogo(persistencia.carregar_equipes())
    do_terminal = persistencia.carregar_jogo_salvo(nome)

    assert _valores(do_terminal["elenco"]) == _valores(da_web["elenco"])
    assert [t.id for t in do_terminal["classificados"]] == [t.id for t in da_web["classificados"]]
    assert do_terminal["temporada"] == da_web["temporada"] == 2027


@pytest.mark.parametrize("pesos", [Pesos(), Pesos(financas=0, forca=0, torcida=0)])
def test_avisos_da_web_sao_os_mesmos_do_terminal(jogo, capsys, pesos):
    jogo.pesos = pesos
    avisos = client.get(TELA).context["avisos"]

    menu._exibir_opcoes_de_investimento(jogo.time_escolhido, jogo.temporada + 1, pesos)

    saida = capsys.readouterr().out
    assert avisos
    assert all(aviso in saida for aviso in avisos)
    assert saida.count(menu.COR_TXT.ATENCAO) == len(avisos)
