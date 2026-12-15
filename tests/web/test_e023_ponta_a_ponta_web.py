"""E-023-T19: ponta a ponta na web e entre web e terminal (ida e volta).

- (a) mesma semente → terminal e web gravam a temporada no mesmo formato
  (confrontos com 2 jogos, mesma 1ª fase, mesma regra de mando da final) e
  exatamente a mesma fase parcial;
- (b) save `.db` da versão 2 (antes da migração 003) carrega na web, joga
  até o fim da temporada e mostra as fases antigas como "Jogo único
  (pênaltis)" no histórico web (e no terminal, lendo o mesmo save);
- (c) pesos não padrão sobrevivem a salvar, carregar e configurar, passando
  pela web e pelo terminal na mesma carreira;
- (d) campeonato com total ímpar (bye) roda até o campeão na web;
- (e) sair depois da ida (ou da volta empatada) e carregar continua do
  ponto certo, nas 4 combinações (terminal/web → terminal/web), sem
  resimular os bots nem somar finanças/fãs em dobro.

O lado só-terminal de (b), (c) e (d) fica em
`tests/test_e023_ponta_a_ponta.py`. `DIR_SAVES` fica em `tmp_path`
(fixture `saves_isolados` do `tests/conftest.py`); o `equipes.json` de cada
teste também. Nome de save da web sempre por `obter_jogo().nome_save`.
"""

import json
import os
import random
import re
import shutil

import pytest
from fastapi.testclient import TestClient

import campeonato
import menu
import persistencia
import web.estado as estado
from dados.conexao import abrir
from dados.migrar import PASTA_MIGRACOES, migrar, versao_atual, versao_do_banco
from dados.repositorios.carreira import gravar_carreira
from dados.repositorios.historico import gravar_fases_em_andamento, gravar_historico
from equipe import Equipe
from estatisticas import pontos_na_temporada
from partida import MANDANTE, VISITANTE, Partida, Pesos
from web.main import app

client = TestClient(app)

CAMPEONATO = "Copa Teste"
SEMENTE = 2026
CHIP_JOGO_UNICO = '<span class="chip">Jogo único (pênaltis)</span>'
CHIP_IDA_E_VOLTA = '<span class="chip chip-acido">Ida e volta</span>'

# Save da versão 2: temporada 2026 inteira e as quartas de 2027, todas no
# formato antigo (jogo único, gols = pênaltis, sem "detalhes").
HISTORICO_V2 = [{
    "temporada": 2026,
    "campeao": 8,
    "fases": [
        {
            "nome_fase": "Quartas de Final - Copa Teste",
            "confrontos": [[1, 2, 1, 4, 3], [3, 4, 4, 2, 3], [5, 6, 5, 5, 4], [7, 8, 8, 3, 4]],
        },
        {"nome_fase": "Semifinal - Copa Teste", "confrontos": [[1, 4, 1, 4, 2], [5, 8, 8, 3, 5]]},
        {"nome_fase": "Final - Copa Teste", "confrontos": [[1, 8, 8, 4, 5]]},
    ],
}]
QUARTAS_V2 = {
    "nome_fase": "Quartas de Final - Copa Teste",
    "confrontos": [[2, 1, 1, 3, 4], [3, 4, 3, 5, 3], [6, 5, 6, 4, 2], [8, 7, 8, 5, 4]],
}
CLASSIFICADOS_V2 = [1, 3, 6, 8]
JOGADOR_V2 = 1


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    """Nenhum jogo em memória e o terminal sem limpar a tela."""
    monkeypatch.setattr(estado, "_jogo_atual", None)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    yield
    estado.encerrar_jogo()


# --- auxiliares: dados ---------------------------------------------------------


def _usar_equipes(tmp_path, monkeypatch, quantidade):
    """`equipes.json` de teste com os ids 1..`quantidade` (forças diferentes)
    em `CAMPEONATO`."""
    dados = {
        CAMPEONATO: [
            {"id": i, "nome": f"Time {i}", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 40 + 5 * i}
            for i in range(1, quantidade + 1)
        ],
    }
    arquivo = tmp_path / "equipes.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))


def _criar_save_v2(tmp_path, nome_save):
    """Monta `saves/<nome_save>.db` na versão 2 (só as migrações 001 e 002),
    com a carreira na temporada 2027, o histórico de 2026 e as quartas de
    2027 já jogadas — tudo no formato antigo (sem pesos nem partidas)."""
    pasta = tmp_path / "migracoes_v2"
    pasta.mkdir(exist_ok=True)
    for nome_migracao in ("001_inicial.sql", "002_fases_em_andamento.sql"):
        shutil.copy(PASTA_MIGRACOES / nome_migracao, pasta / nome_migracao)

    por_id = {time.id: time for time in persistencia.carregar_equipes()[CAMPEONATO]}
    classificados = [por_id[id_time] for id_time in CLASSIFICADOS_V2]
    os.makedirs(persistencia.DIR_SAVES, exist_ok=True)
    with abrir(persistencia._caminho_save(nome_save), criar=True) as conn:
        migrar(conn, pasta)
        assert versao_do_banco(conn) == 2
        with conn:
            gravar_carreira(conn, CAMPEONATO, 2027, por_id[JOGADOR_V2], classificados)
            gravar_historico(conn, HISTORICO_V2)
            gravar_fases_em_andamento(conn, [QUARTAS_V2])


def _versao_do_save(nome_save):
    with abrir(persistencia._caminho_save(nome_save), somente_leitura=True) as conn:
        return versao_do_banco(conn)


def _ler_save(nome_save):
    return persistencia.carregar_jogo_salvo(nome_save)


def _financas_e_fas(times):
    return {time.id: (time.financas, time.fas) for time in times}


def _formulario_de_pesos(pesos):
    return {
        "peso_forca": str(pesos.forca),
        "peso_financas": str(pesos.financas),
        "peso_torcida": str(pesos.torcida),
        "peso_mando": str(pesos.mando),
    }


# --- auxiliares: motor ---------------------------------------------------------


def _gols(gols_mandante, gols_visitante):
    return sorted(
        [(5 + 5 * i, MANDANTE) for i in range(gols_mandante)]
        + [(7 + 5 * i, VISITANTE) for i in range(gols_visitante)]
    )


def _motor_por_ataque(monkeypatch, registro):
    """`campeonato.simular_partida` determinístico: cada time marca o próprio
    id em gols (o de id maior sempre vence, nunca há empate no agregado nem
    pênaltis). Guarda `(id_mandante, id_visitante, pesos)` em `registro`."""

    def simular(mandante, visitante, pesos, rng=None):
        registro.append((mandante.id, visitante.id, pesos))
        return Partida(mandante, visitante, mandante.id, visitante.id, _gols(mandante.id, visitante.id))

    monkeypatch.setattr(campeonato, "simular_partida", simular)


def _motor_do_confronto(monkeypatch, id_jogador, placares_do_jogador, registro):
    """`campeonato.simular_partida` falso: os jogos do jogador devolvem, em
    ordem, `placares_do_jogador` (`(gols_mandante, gols_visitante)`; um 3º
    jogo estoura `IndexError`); os dos bots dão 2 x 0 para o time de menor
    id, em casa ou fora (sem pênaltis). Guarda `(id_mandante,
    id_visitante)` de cada jogo em `registro`."""
    jogos_do_jogador = []

    def simular(mandante, visitante, pesos, rng=None):
        registro.append((mandante.id, visitante.id))
        if id_jogador in (mandante.id, visitante.id):
            gols_m, gols_v = placares_do_jogador[len(jogos_do_jogador)]
            jogos_do_jogador.append((mandante.id, visitante.id))
        elif mandante.id < visitante.id:
            gols_m, gols_v = 2, 0
        else:
            gols_m, gols_v = 0, 2
        return Partida(mandante, visitante, gols_m, gols_v, _gols(gols_m, gols_v))

    monkeypatch.setattr(campeonato, "simular_partida", simular)


# --- auxiliares: web -----------------------------------------------------------


def _novo_jogo_web(id_time, pesos=None):
    dados = {"campeonato": CAMPEONATO, "time": str(id_time)}
    if pesos is not None:
        dados.update(_formulario_de_pesos(pesos))
    resposta = client.post("/novo-jogo/time", data=dados, follow_redirects=False)
    assert resposta.status_code == 303
    return estado.obter_jogo()


def _montar_fase_web():
    """`GET /fase` (monta a fase) e devolve para onde ela mandou."""
    resposta = client.get("/fase", follow_redirects=False)
    assert resposta.status_code in (200, 303)
    return resposta.headers.get("location")


def _jogar_web():
    resposta = client.post("/fase/partida/jogar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/partida"


def _cobrar_penaltis_web():
    assert client.get("/fase/penaltis").status_code == 200
    while True:
        resposta = client.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/fase":
            return


def _decidir_fase_web():
    """Ida, volta e, no empate do agregado, pênaltis no canto 1."""
    resposta = client.get("/fase", follow_redirects=False)
    while resposta.status_code == 303:
        if resposta.headers["location"] == "/fase/partida":
            _jogar_web()
        else:
            assert resposta.headers["location"] == "/fase/penaltis"
            _cobrar_penaltis_web()
        resposta = client.get("/fase", follow_redirects=False)
    assert resposta.status_code == 200


def _jogar_ate_o_campeao_web():
    while True:
        _decidir_fase_web()
        resposta = client.post("/fase/seguir", follow_redirects=False)
        assert resposta.status_code == 303
        if resposta.headers["location"] == "/campeao":
            assert client.get("/campeao").status_code == 200
            return


def _carregar_web(nome_save):
    """"Reinicia o servidor" (descarta o jogo em memória) e carrega o save."""
    estado.encerrar_jogo()
    resposta = client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    return estado.obter_jogo()


# --- auxiliares: terminal ------------------------------------------------------


def _teclado(monkeypatch, respostas, padrao="1"):
    """`input` simulado: `respostas[trecho]` responde a pergunta que contém
    o trecho (o primeiro que bater). Texto = sempre a mesma resposta; lista
    = uma resposta por pergunta, em ordem (acabou a lista → erro, para o
    teste nunca entrar num laço sem fim). Perguntas sem trecho recebem
    `padrao`. Devolve a lista das perguntas feitas."""
    filas = {trecho: (list(r) if isinstance(r, list) else r) for trecho, r in respostas.items()}
    perguntas = []

    def responder(mensagem=""):
        perguntas.append(mensagem)
        for trecho, resposta in filas.items():
            if trecho not in mensagem:
                continue
            if isinstance(resposta, str):
                return resposta
            if not resposta:
                raise AssertionError(f"Pergunta a mais no teste: {mensagem!r}")
            return resposta.pop(0)
        return padrao

    monkeypatch.setattr("builtins.input", responder)
    return perguntas


def _responder_pesos(pesos):
    return {
        "Peso da força": [str(pesos.forca)],
        "Peso das finanças": [str(pesos.financas)],
        "Peso da torcida": [str(pesos.torcida)],
        "Peso do mando": [str(pesos.mando)],
    }


def _carregar_terminal(monkeypatch, nome_save):
    estado.encerrar_jogo()
    monkeypatch.setattr(menu, "escolher_save", lambda acao: nome_save)
    menu.carregar_jogo(persistencia.carregar_equipes())


# --- auxiliares: conferências --------------------------------------------------


def _conferir_ida_e_volta(fase):
    """Fase nova: `"detalhes"` alinhado, 2 jogos por confronto, `time_a` em
    casa na ida e `time_b` na volta, agregado = soma dos 2 jogos e pênaltis
    só no empate do agregado."""
    assert len(fase["detalhes"]) == len(fase["confrontos"])
    for (id_a, id_b, id_vencedor, gols_a, gols_b), detalhe in zip(fase["confrontos"], fase["detalhes"]):
        ida, volta = detalhe["jogos"]
        assert ida[:2] == [id_a, id_b]
        assert volta[:2] == [id_b, id_a]
        assert (gols_a, gols_b) == (ida[2] + volta[3], ida[3] + volta[2])
        if gols_a == gols_b:
            pen_a, pen_b = detalhe["penaltis"]
            assert id_vencedor == (id_a if pen_a > pen_b else id_b)
        else:
            assert detalhe["penaltis"] is None
            assert id_vencedor == (id_a if gols_a > gols_b else id_b)


def _conferir_mando_da_final(fases):
    """Final (2 times): quem tem a melhor campanha nas fases anteriores
    manda a volta (`time_b`); campanha igual = sorteio (qualquer ordem)."""
    id_a, id_b = fases[-1]["confrontos"][0][:2]
    anteriores = fases[:-1]
    assert pontos_na_temporada(anteriores, id_b) >= pontos_na_temporada(anteriores, id_a)


def _fase_sem_ordem(fase):
    """Fase com os confrontos (e seus detalhes) em ordem fixa: a web põe o
    confronto do jogador no fim da fase, o terminal na posição do
    chaveamento — mesmo conteúdo, ordem diferente."""
    pares = sorted(zip(fase["confrontos"], fase["detalhes"]), key=lambda par: par[0])
    return fase["nome_fase"], pares


# --- (a) paridade terminal x web ------------------------------------------------


def test_mesma_semente_terminal_e_web_gravam_a_temporada_no_mesmo_formato(tmp_path, monkeypatch):
    _usar_equipes(tmp_path, monkeypatch, 8)
    _motor_por_ataque(monkeypatch, [])
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)
    _teclado(monkeypatch, {"> ": ["1", "8"], "pesos padrão": ["s"]})

    random.seed(SEMENTE)
    menu.novo_jogo(persistencia.carregar_equipes())
    (nome_terminal,) = persistencia.listar_saves()

    random.seed(SEMENTE)
    jogo = _novo_jogo_web(8)
    _jogar_ate_o_campeao_web()

    terminal = _ler_save(nome_terminal)
    web = _ler_save(jogo.nome_save)
    assert jogo.nome_save != nome_terminal
    for dados in (terminal, web):
        assert dados["temporada"] == 2027 and dados["classificados"] is None
        assert dados["pesos"] == Pesos() and dados["fase_parcial"] is None
        (temporada,) = dados["historico"]
        assert temporada["campeao"] == 8
        assert [len(f["confrontos"]) for f in temporada["fases"]] == [4, 2, 1]
        for fase in temporada["fases"]:
            _conferir_ida_e_volta(fase)
        _conferir_mando_da_final(temporada["fases"])
    fases_terminal = terminal["historico"][0]["fases"]
    fases_web = web["historico"][0]["fases"]
    assert [f["nome_fase"] for f in fases_terminal] == [f["nome_fase"] for f in fases_web]
    # 1ª fase: mesmo sorteio de chaveamento e de mando, mesmos jogos.
    assert _fase_sem_ordem(fases_terminal[0]) == _fase_sem_ordem(fases_web[0])
    # Diferença conhecida (CLAUDE.md): a web põe o vencedor do jogador no fim
    # dos classificados, então os pares das fases seguintes podem mudar — o
    # formato e a regra de mando da final (conferidos acima) são os mesmos.


def test_mesma_semente_terminal_e_web_gravam_a_mesma_fase_parcial(tmp_path, monkeypatch):
    """Motor de verdade (o `random` com a mesma semente): sorteio do
    chaveamento, mando, bots (com pênaltis automáticos) e a ida do jogador
    saem iguais nas duas interfaces."""
    _usar_equipes(tmp_path, monkeypatch, 8)
    _teclado(monkeypatch, {"> ": ["1", "3"], "pesos padrão": ["s"], "jogo de volta": "sair"})

    random.seed(SEMENTE)
    menu.novo_jogo(persistencia.carregar_equipes())
    (nome_terminal,) = persistencia.listar_saves()

    random.seed(SEMENTE)
    jogo = _novo_jogo_web(3)
    assert _montar_fase_web() == "/fase/partida"
    _jogar_web()

    terminal = _ler_save(nome_terminal)
    web = _ler_save(jogo.nome_save)
    assert terminal["fase_parcial"] is not None
    assert terminal["fase_parcial"] == web["fase_parcial"]
    assert len(terminal["fase_parcial"]["confrontos"]) == 3
    assert [t.id for t in terminal["classificados"]] == [t.id for t in web["classificados"]]
    assert _financas_e_fas(terminal["classificados"]) == _financas_e_fas(web["classificados"])
    assert terminal["fases_da_temporada"] == web["fases_da_temporada"] == []


# --- (b) save da versão 2 -------------------------------------------------------


def test_save_v2_carrega_na_web_termina_a_temporada_e_mostra_jogo_unico(tmp_path, monkeypatch, capsys):
    _usar_equipes(tmp_path, monkeypatch, 8)
    nome = persistencia.gerar_nome_save()
    _criar_save_v2(tmp_path, nome)
    random.seed(23)

    jogo = _carregar_web(nome)

    assert jogo.pesos == Pesos()
    assert jogo.fases_da_temporada == [QUARTAS_V2]
    assert jogo.fase_atual is None
    assert client.get("/carreira").status_code == 200
    _jogar_ate_o_campeao_web()

    dados = _ler_save(nome)
    assert _versao_do_save(nome) == versao_atual()
    assert dados["temporada"] == 2028 and dados["classificados"] is None
    assert dados["pesos"] == Pesos() and dados["fase_parcial"] is None
    assert dados["historico"][0] == HISTORICO_V2[0]
    fases_2027 = dados["historico"][1]["fases"]
    assert fases_2027[0] == QUARTAS_V2  # a fase antiga continua sem "detalhes"
    assert [len(f["confrontos"]) for f in fases_2027] == [4, 2, 1]
    for fase in fases_2027[1:]:
        _conferir_ida_e_volta(fase)
    _conferir_mando_da_final(fases_2027)

    jogos_2026 = client.get("/historico/1/jogos")
    jogos_2027 = client.get("/historico/2/jogos")
    assert jogos_2026.status_code == jogos_2027.status_code == 200
    assert jogos_2026.text.count(CHIP_JOGO_UNICO) == 3
    assert CHIP_IDA_E_VOLTA not in jogos_2026.text
    assert jogos_2027.text.count(CHIP_JOGO_UNICO) == 1
    assert jogos_2027.text.count(CHIP_IDA_E_VOLTA) == 2
    assert client.get("/carreira").status_code == 200

    # O mesmo save, terminado na web, no histórico do terminal.
    _teclado(monkeypatch, {"Escolha uma temporada": ["2"]})
    capsys.readouterr()
    menu.exibir_historico_jogos(dados["historico"])
    linhas = capsys.readouterr().out.splitlines()
    assert sum("(jogo único (pênaltis))" in linha for linha in linhas) == 4
    assert sum("(agregado" in linha for linha in linhas) == 3


# --- (c) pesos não padrão entre web e terminal ----------------------------------


def _campo_de_peso_com_valor(html, nome_campo, valor):
    return re.search(rf'name="{nome_campo}"[^>]*value="{valor}"', html) is not None


def test_pesos_nao_padrao_sobrevivem_entre_web_e_terminal(tmp_path, monkeypatch):
    _usar_equipes(tmp_path, monkeypatch, 8)
    registro = []
    _motor_por_ataque(monkeypatch, registro)
    escolhidos = Pesos(forca=3, financas=7, torcida=0, mando=10)
    da_web = Pesos(forca=1, financas=2, torcida=3, mando=4)
    do_terminal = Pesos(forca=0, financas=0, torcida=0, mando=9)

    # Web: novo jogo com pesos, ida das quartas (fase parcial gravada).
    jogo = _novo_jogo_web(8, escolhidos)
    nome = jogo.nome_save
    assert _ler_save(nome)["pesos"] == escolhidos
    assert _montar_fase_web() == "/fase/partida"
    _jogar_web()
    parcial = _ler_save(nome)["fase_parcial"]
    assert parcial is not None
    assert registro and all(pesos == escolhidos for *_, pesos in registro)

    # Web: carrega, vê os pesos na configuração e troca entre a ida e a volta.
    carregado = _carregar_web(nome)
    assert carregado.pesos == escolhidos
    tela = client.get("/carreira/configuracoes")
    assert tela.status_code == 200
    assert _campo_de_peso_com_valor(tela.text, "peso_financas", 7)
    assert _campo_de_peso_com_valor(tela.text, "peso_mando", 10)
    resposta = client.post("/carreira/configuracoes", data=_formulario_de_pesos(da_web), follow_redirects=False)
    assert resposta.status_code == 303
    dados = _ler_save(nome)
    assert dados["pesos"] == da_web
    assert dados["fase_parcial"] == parcial
    jogos_antes = len(registro)
    _jogar_web()  # volta, já com os pesos novos
    assert [pesos for *_, pesos in registro[jogos_antes:]] == [da_web]
    dados = _ler_save(nome)
    assert dados["pesos"] == da_web and dados["fase_parcial"] is None

    # Terminal: carrega, joga a semifinal com os pesos da web e troca em `config`.
    jogos_antes = len(registro)
    _teclado(monkeypatch, {
        "jogo de volta": "",
        "próxima fase": ["config", "sair"],
        **_responder_pesos(do_terminal),
    })
    _carregar_terminal(monkeypatch, nome)
    assert len(registro) > jogos_antes
    assert all(pesos == da_web for *_, pesos in registro[jogos_antes:])
    dados = _ler_save(nome)
    assert dados["pesos"] == do_terminal
    assert [len(f["confrontos"]) for f in dados["fases_da_temporada"]] == [4, 2]

    # Web: carrega com os pesos do terminal e termina a temporada.
    carregado = _carregar_web(nome)
    assert carregado.pesos == do_terminal
    jogos_antes = len(registro)
    _jogar_ate_o_campeao_web()
    assert len(registro) - jogos_antes == 2
    assert all(pesos == do_terminal for *_, pesos in registro[jogos_antes:])
    dados = _ler_save(nome)
    assert dados["temporada"] == 2027 and dados["pesos"] == do_terminal

    # A temporada seguinte continua com eles.
    assert client.post("/campeao/continuar", follow_redirects=False).status_code == 303
    jogos_antes = len(registro)
    assert _montar_fase_web() == "/fase/partida"
    assert len(registro) > jogos_antes
    assert all(pesos == do_terminal for *_, pesos in registro[jogos_antes:])
    assert _ler_save(nome)["pesos"] == do_terminal


# --- (d) total ímpar (bye) ------------------------------------------------------


@pytest.mark.parametrize("semente", [1, 2, 3, 4, 5])
def test_campeonato_com_bye_roda_ate_o_campeao_na_web(tmp_path, monkeypatch, semente):
    _usar_equipes(tmp_path, monkeypatch, 5)
    random.seed(semente)

    jogo = _novo_jogo_web(1)
    _jogar_ate_o_campeao_web()

    dados = _ler_save(jogo.nome_save)
    assert dados["temporada"] == 2027 and dados["classificados"] is None
    (temporada,) = dados["historico"]
    fases = temporada["fases"]
    # 5 times → 2 confrontos + bye → 3 times → 1 confronto + bye → final.
    assert [len(f["confrontos"]) for f in fases] == [2, 1, 1]
    vivos = set(range(1, 6))
    for fase in fases:
        _conferir_ida_e_volta(fase)
        jogaram = {id_time for confronto in fase["confrontos"] for id_time in confronto[:2]}
        sem_jogo = vivos - jogaram
        assert jogaram <= vivos
        assert len(sem_jogo) == len(vivos) % 2  # só o bye fica de fora
        vivos = {confronto[2] for confronto in fase["confrontos"]} | sem_jogo
    assert vivos == {temporada["campeao"]} == {jogo.campeao.id}
    _conferir_mando_da_final(fases)
    jogos = client.get("/historico/1/jogos")
    assert jogos.status_code == 200
    assert jogos.text.count(CHIP_IDA_E_VOLTA) == 3
    assert CHIP_JOGO_UNICO not in jogos.text


# --- (e) sair no meio do confronto e carregar na outra interface ----------------


JOGADOR = 1
PLACARES_DO_JOGADOR = {
    # Ida 2 x 1 e volta 0 x 0: decidido no agregado depois de carregar.
    "ida": [(2, 1), (0, 0)],
    # Ida 1 x 0 e volta 1 x 0 para o mandante: agregado 1 x 1, pênaltis.
    "volta_empatada": [(1, 0), (1, 0)],
}


def _sair_no_meio_pelo_terminal(monkeypatch, momento):
    times = persistencia.carregar_equipes()[CAMPEONATO]
    jogador = next(time for time in times if time.id == JOGADOR)
    if momento == "ida":
        _teclado(monkeypatch, {"jogo de volta": ["sair"]})
    else:
        _teclado(monkeypatch, {"jogo de volta": [""], "ENTER para os pênaltis": ["sair"]})
    nome = persistencia.gerar_nome_save()
    menu.rodar_temporada(nome, CAMPEONATO, jogador, 2026, list(times), times, [], [], Pesos())
    return nome


def _sair_no_meio_pela_web(momento):
    jogo = _novo_jogo_web(JOGADOR)
    assert _montar_fase_web() == "/fase/partida"
    _jogar_web()
    if momento == "volta_empatada":
        _jogar_web()
    nome = jogo.nome_save
    estado.encerrar_jogo()
    return nome


def _continuar_pelo_terminal(monkeypatch, capsys, nome, momento):
    if momento == "ida":
        respostas = {"jogo de volta": [""], "ENTER para os pênaltis": [], "próxima fase": ["sair"]}
    else:
        respostas = {"jogo de volta": [], "ENTER para os pênaltis": [""], "próxima fase": ["sair"]}
    perguntas = _teclado(monkeypatch, respostas)
    capsys.readouterr()

    _carregar_terminal(monkeypatch, nome)

    saida = capsys.readouterr().out
    if momento == "ida":
        assert "Jogo de ida (já disputado)" in saida
        assert "Jogo de ida:" not in saida
        assert "Jogo de volta:" in saida
    else:
        assert "Jogo de volta (já disputado)" in saida
        assert "Jogo de volta:" not in saida
        assert "ENTER para os pênaltis" in perguntas[0]


def _continuar_pela_web(nome, momento):
    jogo = _carregar_web(nome)
    destino = _montar_fase_web()
    if momento == "ida":
        assert destino == "/fase/partida"
        assert "Começar jogo de volta" in client.get("/fase/partida").text
        _jogar_web()
    else:
        assert destino == "/fase/penaltis"
        _cobrar_penaltis_web()
    assert jogo.fase_atual["confronto_pendente"] is None


@pytest.mark.parametrize("momento", ["ida", "volta_empatada"])
@pytest.mark.parametrize("origem, destino", [
    ("terminal", "web"),
    ("web", "terminal"),
    ("terminal", "terminal"),
    ("web", "web"),
])
def test_sair_no_meio_do_confronto_e_carregar_continua_do_ponto_certo(
    tmp_path, monkeypatch, capsys, origem, destino, momento
):
    _usar_equipes(tmp_path, monkeypatch, 8)
    registro = []
    _motor_do_confronto(monkeypatch, JOGADOR, PLACARES_DO_JOGADOR[momento], registro)
    random.seed(7)

    if origem == "terminal":
        nome = _sair_no_meio_pelo_terminal(monkeypatch, momento)
    else:
        nome = _sair_no_meio_pela_web(momento)

    salvo = _ler_save(nome)
    parcial = salvo["fase_parcial"]
    assert parcial is not None
    assert (parcial["pendente"]["volta"] is None) == (momento == "ida")
    assert salvo["fases_da_temporada"] == []
    financas_no_save = _financas_e_fas(salvo["classificados"])
    jogador_no_save = Equipe.from_dict(salvo["time_escolhido"].to_dict())
    jogos_antes = len(registro)

    if destino == "terminal":
        _continuar_pelo_terminal(monkeypatch, capsys, nome, momento)
    else:
        _continuar_pela_web(nome, momento)

    # Nenhum bot foi resimulado: só a volta do jogador (se faltava) foi jogada.
    novos = registro[jogos_antes:]
    assert len(novos) == (1 if momento == "ida" else 0)
    assert all(JOGADOR in jogo for jogo in novos)

    depois = _ler_save(nome)
    assert depois["fase_parcial"] is None
    (fase,) = depois["fases_da_temporada"]
    _conferir_ida_e_volta(fase)
    pares = list(zip(fase["confrontos"], fase["detalhes"]))
    bots = [(c, d) for c, d in pares if JOGADOR not in c[:2]]
    assert bots == list(zip(parcial["confrontos"], parcial["detalhes"]))

    ((confronto, detalhe),) = [(c, d) for c, d in pares if JOGADOR in c[:2]]
    pendente = parcial["pendente"]
    id_a, id_b = pendente["id_a"], pendente["id_b"]
    assert confronto[:2] == [id_a, id_b]
    assert detalhe["jogos"][0] == [id_a, id_b, *pendente["ida"]]
    if momento == "ida":
        assert detalhe["jogos"][1] == [id_b, id_a, 0, 0]
        assert detalhe["penaltis"] is None
    else:
        volta_a, volta_b = pendente["volta"]
        assert detalhe["jogos"][1] == [id_b, id_a, volta_b, volta_a]
        assert detalhe["penaltis"] is not None

    # Finanças/fãs: os bots ficam como no save da ida; o jogador soma o
    # resultado do confronto uma vez só.
    for time in depois["classificados"]:
        if time.id not in (id_a, id_b):
            assert (time.financas, time.fas) == financas_no_save[time.id]
    esperado = Equipe.from_dict(jogador_no_save.to_dict())
    if confronto[2] == JOGADOR:
        esperado.registrar_vitoria()
    else:
        esperado.registrar_eliminacao()
    jogador = depois["time_escolhido"]
    assert (jogador.financas, jogador.fas) == (esperado.financas, esperado.fas)
