"""E-023-T19: ponta a ponta no terminal (ida e volta).

Cenários do critério de aceite que só precisam do terminal (`menu.py`):

- (b) save `.db` da versão 2 (antes da migração 003), com histórico e fases
  da temporada em andamento, carrega, joga até o fim da temporada e mostra as
  fases antigas como "jogo único (pênaltis)" no histórico do terminal;
- (c) pesos não padrão sobrevivem a salvar, carregar e configurar (prompt
  `config` entre fases e opção 6 do fim de temporada);
- (d) campeonato com total ímpar (bye) roda até o campeão.

A paridade com a web, o mesmo save carregado na outra interface e o lado web
dos cenários ficam em `tests/web/test_e023_ponta_a_ponta_web.py`.

`DIR_SAVES` fica em `tmp_path` (fixture `saves_isolados` do
`tests/conftest.py`); o `equipes.json` de cada teste também.
"""

import json
import os
import random
import shutil

import pytest

import campeonato
import menu
import persistencia
from dados.conexao import abrir
from dados.migrar import PASTA_MIGRACOES, migrar, versao_atual, versao_do_banco
from dados.repositorios.carreira import gravar_carreira
from dados.repositorios.historico import gravar_fases_em_andamento, gravar_historico
from estatisticas import pontos_na_temporada
from partida import MANDANTE, VISITANTE, Partida, Pesos

CAMPEONATO = "Copa Teste"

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
def terminal_sem_tela(monkeypatch):
    """Não limpa a tela do terminal durante os testes."""
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)


# --- auxiliares ---------------------------------------------------------------


def _usar_equipes(tmp_path, monkeypatch, quantidade):
    """`equipes.json` de teste com os ids 1..`quantidade` (forças diferentes)
    em `CAMPEONATO`. Devolve o elenco carregado (`dict` do campeonato)."""
    dados = {
        CAMPEONATO: [
            {"id": i, "nome": f"Time {i}", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 40 + 5 * i}
            for i in range(1, quantidade + 1)
        ],
    }
    arquivo = tmp_path / "equipes.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))
    return persistencia.carregar_equipes()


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


def _motor_por_ataque(monkeypatch, registro):
    """`campeonato.simular_partida` determinístico: cada time marca o próprio
    id em gols (o de id maior sempre vence, nunca há empate no agregado).
    Guarda `(id_mandante, id_visitante, pesos)` de cada jogo em `registro`."""

    def simular(mandante, visitante, pesos, rng=None):
        registro.append((mandante.id, visitante.id, pesos))
        gols = sorted(
            [(5 + 5 * i, MANDANTE) for i in range(mandante.id)]
            + [(7 + 5 * i, VISITANTE) for i in range(visitante.id)]
        )
        return Partida(mandante, visitante, mandante.id, visitante.id, gols)

    monkeypatch.setattr(campeonato, "simular_partida", simular)


def _carregar_pelo_menu(monkeypatch, nome_save):
    monkeypatch.setattr(menu, "escolher_save", lambda acao: nome_save)
    menu.carregar_jogo(persistencia.carregar_equipes())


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
        assert id_vencedor in (id_a, id_b)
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


# --- (b) save da versão 2 -------------------------------------------------------


def test_save_v2_carrega_termina_a_temporada_e_mostra_jogo_unico_no_terminal(tmp_path, monkeypatch, capsys):
    _usar_equipes(tmp_path, monkeypatch, 8)
    nome = persistencia.gerar_nome_save()
    _criar_save_v2(tmp_path, nome)
    random.seed(23)
    # Fim de temporada (menu real): ver os jogos de 2026, depois os de 2027,
    # e voltar ao menu principal.
    _teclado(monkeypatch, {"> ": ["1", "1", "5"], "Escolha uma temporada": ["1", "2"]})

    _carregar_pelo_menu(monkeypatch, nome)

    dados = persistencia.carregar_jogo_salvo(nome)
    assert _versao_do_save(nome) == versao_atual()
    assert dados["temporada"] == 2028 and dados["classificados"] is None
    assert dados["pesos"] == Pesos()
    assert dados["fase_parcial"] is None
    assert dados["historico"][0] == HISTORICO_V2[0]
    fases_2027 = dados["historico"][1]["fases"]
    assert fases_2027[0] == QUARTAS_V2  # a fase antiga continua sem "detalhes"
    assert [len(f["confrontos"]) for f in fases_2027] == [4, 2, 1]
    for fase in fases_2027[1:]:
        _conferir_ida_e_volta(fase)
    _conferir_mando_da_final(fases_2027)

    saida = capsys.readouterr().out
    _, jogos_2026, jogos_2027 = saida.split("Temporadas disputadas:")
    linhas_2026 = jogos_2026.splitlines()
    linhas_2027 = jogos_2027.splitlines()
    assert sum("(jogo único (pênaltis))" in linha for linha in linhas_2026) == 7
    assert not any("(agregado" in linha for linha in linhas_2026)
    assert sum("(jogo único (pênaltis))" in linha for linha in linhas_2027) == 4
    assert sum("(agregado" in linha for linha in linhas_2027) == 3


# --- (c) pesos não padrão -------------------------------------------------------


def _responder_pesos(pesos):
    return {
        "Peso da força": [str(pesos.forca)],
        "Peso das finanças": [str(pesos.financas)],
        "Peso da torcida": [str(pesos.torcida)],
        "Peso do mando": [str(pesos.mando)],
    }


def test_pesos_nao_padrao_sobrevivem_a_salvar_carregar_e_configurar_no_terminal(tmp_path, monkeypatch):
    _usar_equipes(tmp_path, monkeypatch, 8)
    registro = []
    _motor_por_ataque(monkeypatch, registro)
    escolhidos = Pesos(forca=3, financas=7, torcida=0, mando=10)
    entre_fases = Pesos(forca=1, financas=2, torcida=3, mando=4)
    fim_de_temporada = Pesos(forca=9, financas=8, torcida=7, mando=6)

    # Novo jogo com pesos personalizados; time 8 (o mais forte); sai depois das quartas.
    _teclado(monkeypatch, {
        "> ": ["1", "8"],
        "pesos padrão": ["n"],
        **_responder_pesos(escolhidos),
        "jogo de volta": "",
        "próxima fase": ["sair"],
    })
    menu.novo_jogo(persistencia.carregar_equipes())
    (nome,) = persistencia.listar_saves()
    assert persistencia.carregar_jogo_salvo(nome)["pesos"] == escolhidos
    assert registro and all(pesos == escolhidos for *_, pesos in registro)

    # Carrega, joga a semifinal com os pesos do save e troca em `config`.
    jogos_antes = len(registro)
    _teclado(monkeypatch, {
        "jogo de volta": "",
        "próxima fase": ["config", "sair"],
        **_responder_pesos(entre_fases),
    })
    _carregar_pelo_menu(monkeypatch, nome)
    assert all(pesos == escolhidos for *_, pesos in registro[jogos_antes:])
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["pesos"] == entre_fases
    assert [len(f["confrontos"]) for f in dados["fases_da_temporada"]] == [4, 2]

    # Carrega, joga a final com os pesos novos e troca de novo no fim da temporada.
    jogos_antes = len(registro)
    _teclado(monkeypatch, {"jogo de volta": "", "> ": ["6", "5"], **_responder_pesos(fim_de_temporada)})
    _carregar_pelo_menu(monkeypatch, nome)
    assert len(registro) - jogos_antes == 2
    assert all(pesos == entre_fases for *_, pesos in registro[jogos_antes:])
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["pesos"] == fim_de_temporada
    assert dados["temporada"] == 2027 and dados["classificados"] is None

    # A temporada seguinte (sorteada ao carregar, depois de pular o
    # investimento do E-024) já usa os últimos pesos.
    jogos_antes = len(registro)
    _teclado(monkeypatch, {"para investir": "", "jogo de volta": "", "próxima fase": ["sair"]})
    _carregar_pelo_menu(monkeypatch, nome)
    assert len(registro) > jogos_antes
    assert all(pesos == fim_de_temporada for *_, pesos in registro[jogos_antes:])
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["pesos"] == fim_de_temporada
    assert dados["temporada"] == 2027 and len(dados["fases_da_temporada"]) == 1


# --- (d) total ímpar (bye) ------------------------------------------------------


@pytest.mark.parametrize("semente", [1, 2, 3, 4, 5])
def test_campeonato_com_bye_roda_ate_o_campeao_no_terminal(tmp_path, monkeypatch, semente):
    times = _usar_equipes(tmp_path, monkeypatch, 5)[CAMPEONATO]
    jogador = times[0]
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)
    _teclado(monkeypatch, {})  # ENTER/canto "1" em tudo
    random.seed(semente)
    nome = persistencia.gerar_nome_save()

    menu.rodar_temporada(nome, CAMPEONATO, jogador, 2026, None, times, [], [], Pesos())

    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2027 and dados["classificados"] is None
    (temporada,) = dados["historico"]
    fases = temporada["fases"]
    # 5 times → 2 confrontos + bye → 3 times → 1 confronto + bye → final.
    assert [len(f["confrontos"]) for f in fases] == [2, 1, 1]
    vivos = {time.id for time in times}
    for fase in fases:
        _conferir_ida_e_volta(fase)
        jogaram = {id_time for confronto in fase["confrontos"] for id_time in confronto[:2]}
        sem_jogo = vivos - jogaram
        assert jogaram <= vivos
        assert len(sem_jogo) == len(vivos) % 2  # só o bye fica de fora
        vivos = {confronto[2] for confronto in fase["confrontos"]} | sem_jogo
    assert vivos == {temporada["campeao"]}
    _conferir_mando_da_final(fases)
