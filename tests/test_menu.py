import random

import pytest

import investimento
import menu
import persistencia
from equipe import Equipe
from investimento import Compra
from partida import Pesos


def _simular_teclado(monkeypatch, respostas):
    """Faz `input()` devolver, em ordem, cada item de `respostas` — como se o
    jogador tivesse digitado essas linhas no terminal.
    """
    entradas = iter(respostas)
    monkeypatch.setattr("builtins.input", lambda _mensagem="": next(entradas))


@pytest.fixture
def chamadas_salvar(monkeypatch):
    """Troca `menu.salvar_equipes` por um registrador — os testes nunca
    gravam no `equipes.json` real. Devolve a lista de chamadas feitas.
    """
    chamadas = []
    monkeypatch.setattr(menu, "salvar_equipes", lambda equipes: chamadas.append(equipes))
    return chamadas


@pytest.fixture
def equipes():
    return {
        "Campeonato Teste": [
            Equipe("Time A", forca=50),
            Equipe("Time B", forca=60),
            Equipe("Time C", forca=70),
        ],
    }


def test_opcoes_antigas_de_elenco_caem_em_opcao_invalida(monkeypatch, capsys, equipes, chamadas_salvar):
    """`a`/`r`/`n` (adicionar/remover/renomear) não existem mais: cada uma
    mostra "Opção inválida." e o elenco não muda.
    """
    _simular_teclado(monkeypatch, ["1", "a", "r", "n", "v", "n"])
    nomes_antes = [time.nome for time in equipes["Campeonato Teste"]]

    menu.editar_equipes(equipes)

    assert [time.nome for time in equipes["Campeonato Teste"]] == nomes_antes
    assert chamadas_salvar == []
    assert capsys.readouterr().out.count("Opção inválida.") == 3


def test_listagem_mostra_so_editar_e_voltar(monkeypatch, capsys, equipes, chamadas_salvar):
    """O menu de equipes não oferece mais adicionar/remover/renomear."""
    _simular_teclado(monkeypatch, ["1", "v", "n"])

    menu.editar_equipes(equipes)

    saida = capsys.readouterr().out
    assert "Adicionar equipe" not in saida
    assert "Remover equipe" not in saida
    assert "Renomear equipe" not in saida
    assert "Editar finanças/fãs/força" in saida


def test_editar_forca_sem_saves_continua_funcionando(monkeypatch, equipes, chamadas_salvar):
    """Sem carreira salva, a opção `e` edita a força e salva o elenco."""
    monkeypatch.setattr(menu, "listar_saves", lambda: [])
    _simular_teclado(monkeypatch, ["1", "e", "1", "3", "77", "v", "v", "n"])

    menu.editar_equipes(equipes)

    assert equipes["Campeonato Teste"][0].forca == 77
    assert len(chamadas_salvar) == 1


def test_editar_com_saves_edita_e_salva_normalmente(monkeypatch, capsys, equipes, chamadas_salvar):
    """Com carreira salva, a opção `e` também edita e salva o elenco base —
    cada carreira já guarda sua própria cópia dos times.
    """
    monkeypatch.setattr(menu, "listar_saves", lambda: ["x"])
    _simular_teclado(monkeypatch, ["1", "e", "1", "3", "77", "v", "v", "n"])

    menu.editar_equipes(equipes)

    assert equipes["Campeonato Teste"][0].forca == 77
    assert len(chamadas_salvar) == 1
    assert "Não é possível editar" not in capsys.readouterr().out


def test_listagem_mostra_aviso_de_carreiras_novas(monkeypatch, capsys, equipes, chamadas_salvar):
    """A tela de equipes avisa que a edição só vale para carreiras novas."""
    _simular_teclado(monkeypatch, ["1", "v", "n"])

    menu.editar_equipes(equipes)

    assert "carreiras novas" in capsys.readouterr().out


def test_rodar_temporada_grava_historico_com_ids(monkeypatch):
    """O histórico passado ao último `salvar_jogo` guarda o campeão e os
    times de cada confronto pelo `id` (int), não pelo nome.
    """
    chamadas = []
    monkeypatch.setattr(menu, "salvar_jogo", lambda *args, **kwargs: chamadas.append(args))
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    monkeypatch.setattr("builtins.input", lambda _mensagem="": "1")
    time_a = Equipe("Time A", id=901)
    time_b = Equipe("Time B", id=902)

    menu.rodar_temporada("1_01_01_2026", "Campeonato Teste", time_a, 2026, [time_a, time_b], [time_a, time_b])

    historico = chamadas[-1][5]
    assert len(historico) == 1
    temporada_info = historico[0]
    assert type(temporada_info["campeao"]) is int
    assert temporada_info["campeao"] in (901, 902)
    for fase in temporada_info["fases"]:
        for confronto in fase["confrontos"]:
            assert len(confronto) == 5
            assert all(type(valor) is int for valor in confronto)
    # A ordem do par é a do mando (sorteado na final sem campanha).
    assert set(temporada_info["fases"][-1]["confrontos"][0][:2]) == {901, 902}


def _rodar_com_espiao(monkeypatch, *args):
    """Roda `menu.rodar_temporada(*args)` com `salvar_jogo` trocado por um
    espião e o `input` sempre "1". Devolve as chamadas de gravação (só os
    argumentos posicionais, sem as gravações de fase parcial do E-023) e
    os históricos vistos no fim da temporada.
    """
    chamadas = []
    historicos = []

    def fim_de_temporada(campeonato, temporada, campeao, historico):
        historicos.append(historico)
        return False

    def espiao(*a, **kwargs):
        if kwargs.get("fase_parcial") is None:
            chamadas.append(a)

    monkeypatch.setattr(menu, "salvar_jogo", espiao)
    monkeypatch.setattr(menu, "menu_pos_temporada", fim_de_temporada)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    monkeypatch.setattr("builtins.input", lambda _mensagem="": "1")
    menu.rodar_temporada(*args)
    return chamadas, historicos


def _quatro_times():
    return [Equipe(f"Time {letra}", id=900 + n) for n, letra in enumerate("ABCD", start=1)]


def test_rodar_temporada_grava_as_fases_no_meio_e_nao_no_fim(monkeypatch):
    """E-014: a gravação depois da semifinal leva as fases (7º argumento,
    posicional); a do campeão coroado `(temporada+1, None)` vai sem fases.
    """
    times = _quatro_times()
    chamadas, historicos = _rodar_com_espiao(
        monkeypatch, "1_01_01_2026", "Campeonato Teste", times[0], 2026, list(times), times
    )

    meio, fim = chamadas
    assert len(meio[4]) == 2
    assert [len(fase["confrontos"]) for fase in meio[6]] == [2]
    assert fim[3] == 2027 and fim[4] is None
    assert len(fim) == 6  # sem fases_da_temporada
    fases = historicos[0][-1]["fases"]
    assert [len(fase["confrontos"]) for fase in fases] == [2, 1]
    assert fases[0] == meio[6][0]


def test_rodar_temporada_soma_as_fases_carregadas(monkeypatch):
    """Retomada no meio: as fases recebidas vêm antes das jogadas agora, e
    a lista do chamador não é alterada.
    """
    times = _quatro_times()
    semi = {
        "nome_fase": "Semifinal - Campeonato Teste",
        "confrontos": [[901, 902, 901, 1, 0], [903, 904, 903, 2, 1]],
    }
    recebidas = [semi]
    chamadas, historicos = _rodar_com_espiao(
        monkeypatch, "1_01_01_2026", "Campeonato Teste", times[0], 2026, [times[0], times[2]], times, [], recebidas
    )

    fases = historicos[0][-1]["fases"]
    assert [len(fase["confrontos"]) for fase in fases] == [2, 1]
    assert fases[0] == semi
    assert recebidas == [semi]
    assert chamadas[-1][4] is None and len(chamadas[-1]) == 6


def test_rodar_temporada_sorteada_ignora_fases_recebidas(monkeypatch):
    """Com `classificados=None` a temporada é sorteada agora: começa sem
    fases, mesmo que alguma venha por engano.
    """
    times = _quatro_times()
    lixo = [{"nome_fase": "Final - X", "confrontos": [[901, 902, 901, 1, 0]]}]
    chamadas, historicos = _rodar_com_espiao(
        monkeypatch, "1_01_01_2026", "Campeonato Teste", times[0], 2026, None, times, [], lixo
    )

    assert len(chamadas[0]) == 6  # gravação do sorteio, sem fases
    assert [len(fase["confrontos"]) for fase in historicos[0][-1]["fases"]] == [2, 1]


def test_carregar_jogo_repassa_as_fases_do_save(monkeypatch):
    times = _quatro_times()
    fases = [{"nome_fase": "Semifinal - Campeonato Teste", "confrontos": [[901, 902, 901, 1, 0]]}]
    dados = {
        "campeonato": "Campeonato Teste",
        "time_escolhido": times[0],
        "elenco": times,
        "temporada": 2026,
        "classificados": [times[0], times[2]],
        "historico": [],
        "fases_da_temporada": fases,
    }
    chamadas = []
    monkeypatch.setattr(menu, "escolher_save", lambda acao: "1_01_01_2026")
    monkeypatch.setattr(menu, "carregar_jogo_salvo", lambda nome: dados)
    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: chamadas.append(args))

    menu.carregar_jogo({"Campeonato Teste": times})

    assert len(chamadas) == 1
    assert chamadas[0][0] == "1_01_01_2026"
    assert chamadas[0][7] is fases


def test_carregar_jogo_save_sem_chave_de_fases_repassa_lista_vazia(monkeypatch):
    """Borda: dict de save sem `fases_da_temporada` (formato antigo) não quebra."""
    times = _quatro_times()
    dados = {
        "campeonato": "Campeonato Teste",
        "time_escolhido": times[0],
        "elenco": times,
        "temporada": 2026,
        "classificados": [times[0], times[2]],
        "historico": [],
    }
    chamadas = []
    monkeypatch.setattr(menu, "escolher_save", lambda acao: "1_01_01_2026")
    monkeypatch.setattr(menu, "carregar_jogo_salvo", lambda nome: dados)
    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: chamadas.append(args))

    menu.carregar_jogo({"Campeonato Teste": times})

    assert chamadas[0][7] == []


def test_save_travado_no_meio_repete_a_gravacao_com_as_fases(monkeypatch):
    """Borda: save travado na gravação do meio → a nova tentativa leva as
    mesmas fases (E-015-T1 + E-014-T4)."""
    times = _quatro_times()
    chamadas = []
    falhas = [1]

    def salvar_travando_uma_vez(*args, **kwargs):
        if kwargs.get("fase_parcial") is not None:
            return
        chamadas.append(args)
        if len(args) == 7 and falhas[0] > 0:
            falhas[0] -= 1
            raise menu.SaveTravado("travado")

    monkeypatch.setattr(menu, "salvar_jogo", salvar_travando_uma_vez)
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *a: False)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    monkeypatch.setattr("builtins.input", lambda _mensagem="": "1")

    menu.rodar_temporada("1_01_01_2026", "Campeonato Teste", times[0], 2026, list(times), times)

    meio = [c for c in chamadas if len(c) == 7]
    assert len(meio) == 2
    assert meio[0][6] == meio[1][6]
    assert [len(f["confrontos"]) for f in meio[1][6]] == [2]


def test_rodar_temporada_com_bye_registra_todas_as_fases(monkeypatch):
    """Borda: total ímpar (3 times, um bye) — gravação do meio leva a 1ª
    fase e o histórico termina com todas as fases jogadas."""
    times = _quatro_times()[:3]
    chamadas, historicos = _rodar_com_espiao(
        monkeypatch, "1_01_01_2026", "Campeonato Teste", times[0], 2026, list(times), times
    )

    meio = [c for c in chamadas if len(c) == 7]
    fases = historicos[0][-1]["fases"]
    assert len(fases) == len(meio) + 1
    assert meio[-1][6] == fases[:-1]
    assert chamadas[-1][4] is None and len(chamadas[-1]) == 6


@pytest.fixture
def historico_em_ids():
    """Uma temporada com semifinais e final entre os ids 1-4 do catálogo
    (São Paulo, Palmeiras, Corinthians, Santos), campeão São Paulo.
    """
    return [{
        "temporada": 2026,
        "campeao": 1,
        "fases": [
            {"nome_fase": "Semifinal - Copa do Brasil", "confrontos": [[1, 2, 1, 5, 4], [3, 4, 3, 3, 2]]},
            {"nome_fase": "Final - Copa do Brasil", "confrontos": [[1, 3, 1, 4, 3]]},
        ],
    }]


def test_exibir_historico_jogos_mostra_nomes_do_catalogo(monkeypatch, capsys, historico_em_ids):
    _simular_teclado(monkeypatch, ["1"])

    menu.exibir_historico_jogos(historico_em_ids)

    saida = capsys.readouterr().out
    for nome in ("São Paulo", "Palmeiras", "Corinthians", "Santos"):
        assert nome in saida
    assert "Campeão: São Paulo" in saida
    assert "[1," not in saida
    assert "-> 1" not in saida


def test_exibir_campeoes_conta_por_id_e_mostra_nome(capsys, historico_em_ids):
    historico = historico_em_ids + [
        {"temporada": 2027, "campeao": 1, "fases": []},
        {"temporada": 2028, "campeao": 3, "fases": []},
    ]

    menu.exibir_campeoes(historico)

    saida = capsys.readouterr().out
    assert "2026: São Paulo" in saida
    assert "2028: Corinthians" in saida
    assert "São Paulo: 2 título(s)" in saida
    assert "Corinthians: 1 título(s)" in saida


def test_exibir_classificacao_mostra_nomes_do_catalogo(monkeypatch, capsys, historico_em_ids):
    _simular_teclado(monkeypatch, ["1"])

    menu.exibir_classificacao(historico_em_ids)

    saida = capsys.readouterr().out
    assert "Campeão: São Paulo" in saida
    assert "Vice-campeão: Corinthians" in saida
    assert "Semifinal: Palmeiras, Santos" in saida


def test_exibicoes_com_id_desconhecido_mostram_time_numerado(monkeypatch, capsys):
    historico = [{
        "temporada": 2026,
        "campeao": 999,
        "fases": [{"nome_fase": "Final", "confrontos": [[999, 1, 999, 5, 4]]}],
    }]
    _simular_teclado(monkeypatch, ["1", "1"])

    menu.exibir_historico_jogos(historico)
    menu.exibir_campeoes(historico)
    menu.exibir_classificacao(historico)

    saida = capsys.readouterr().out
    assert "Campeão: Time #999" in saida
    assert "2026: Time #999" in saida
    assert "Time #999: 1 título(s)" in saida
    assert "Vice-campeão: São Paulo" in saida


# --- Entrada numérica com caractere que não é decimal (B-026) ---


@pytest.mark.parametrize("entrada", ["²", "1²", "①"])
def test_escolher_valor_recusa_digito_nao_decimal_e_pergunta_de_novo(monkeypatch, capsys, entrada):
    """`"²".isdigit()` é verdadeiro, mas `int("²")` levanta `ValueError`."""
    _simular_teclado(monkeypatch, [entrada, "2"])

    assert menu.escolher_valor("> ", 1, 3) == 2
    assert capsys.readouterr().out.count("Digite um número inteiro entre 1 e 3.") == 1


# --- Ida e volta no terminal (E-023-T10) ---


def test_escolher_pesos_padrao_com_s_ou_enter(monkeypatch):
    _simular_teclado(monkeypatch, ["s", ""])

    assert menu.escolher_pesos() == Pesos()
    assert menu.escolher_pesos() == Pesos()


def test_escolher_pesos_personalizados_e_resposta_invalida(monkeypatch, capsys):
    _simular_teclado(monkeypatch, ["talvez", "n", "8", "11", "0", "3", "10"])

    assert menu.escolher_pesos() == Pesos(forca=8, financas=0, torcida=3, mando=10)
    saida = capsys.readouterr().out
    assert "Responda 's' ou 'n'." in saida
    assert "entre 0 e 10" in saida


def test_novo_jogo_grava_e_repassa_os_pesos_escolhidos(monkeypatch):
    times = _quatro_times()
    temporadas = []
    monkeypatch.setattr(menu, "escolher_campeonato", lambda equipes: "Campeonato Teste")
    monkeypatch.setattr(menu, "escolher_time", lambda lista: lista[0])
    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: temporadas.append(args))
    _simular_teclado(monkeypatch, ["n", "1", "2", "3", "4"])

    menu.novo_jogo({"Campeonato Teste": times})

    esperado = Pesos(forca=1, financas=2, torcida=3, mando=4)
    nome_save = temporadas[0][0]
    assert persistencia.carregar_jogo_salvo(nome_save)["pesos"] == esperado
    assert temporadas[0][8] == esperado


def _input_por_trecho(monkeypatch, respostas, padrao="1"):
    """`input` que responde `respostas[trecho]` quando o trecho aparece na
    pergunta (o primeiro que bater) e `padrao` no resto. Guarda as perguntas."""
    perguntas = []

    def responder(mensagem=""):
        perguntas.append(mensagem)
        for trecho, resposta in respostas.items():
            if trecho in mensagem:
                return resposta
        return padrao

    monkeypatch.setattr("builtins.input", responder)
    return perguntas


def _carregar_pelo_menu(monkeypatch, nome_save, times):
    monkeypatch.setattr(menu, "escolher_save", lambda acao: nome_save)
    menu.carregar_jogo({"Campeonato Teste": times})


@pytest.fixture
def terminal_real(monkeypatch):
    """Grava de verdade (em `tmp_path`, via conftest), sem limpar a tela e
    sem abrir o menu de fim de temporada."""
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: False)


def _financas(times, ids):
    return {t.id: (t.financas, t.fas) for t in times if t.id in ids}


def test_ida_salva_e_retomada_continua_na_volta(monkeypatch, capsys, terminal_real):
    random.seed(10)
    times = _quatro_times()
    nome = persistencia.gerar_nome_save()
    pesos = Pesos(forca=2, financas=4, torcida=6, mando=9)
    _input_por_trecho(monkeypatch, {"jogo de volta": "sair"})

    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], pesos)

    depois_da_ida = persistencia.carregar_jogo_salvo(nome)
    parcial = depois_da_ida["fase_parcial"]
    assert parcial is not None and parcial["pendente"]["volta"] is None
    assert depois_da_ida["pesos"] == pesos
    assert depois_da_ida["fases_da_temporada"] == []
    assert [t.id for t in depois_da_ida["classificados"]] == [t.id for t in times]
    ids_bots = {times[2].id, times[3].id}
    financas_bots = _financas(depois_da_ida["classificados"], ids_bots)
    capsys.readouterr()

    _input_por_trecho(monkeypatch, {"próxima fase": "sair"}, padrao="")
    _carregar_pelo_menu(monkeypatch, nome, times)

    saida = capsys.readouterr().out
    assert "Jogo de ida (já disputado)" in saida
    assert "Jogo de volta:" in saida
    assert "Jogo de ida:" not in saida
    fechada = persistencia.carregar_jogo_salvo(nome)
    assert fechada["fase_parcial"] is None
    assert fechada["pesos"] == pesos
    (semi,) = fechada["fases_da_temporada"]
    assert len(semi["detalhes"]) == 2
    bots = [c for c in semi["confrontos"] if set(c[:2]) == ids_bots]
    assert bots == parcial["confrontos"]
    vencedor_bot = next(t for t in fechada["classificados"] if t.id in ids_bots)
    assert _financas([vencedor_bot], ids_bots) == {vencedor_bot.id: financas_bots[vencedor_bot.id]}

    _input_por_trecho(monkeypatch, {}, padrao="")
    _carregar_pelo_menu(monkeypatch, nome, times)

    final = persistencia.carregar_jogo_salvo(nome)
    assert final["temporada"] == 2027 and final["fase_parcial"] is None
    assert final["pesos"] == pesos
    fases = final["historico"][-1]["fases"]
    assert [len(f["confrontos"]) for f in fases] == [2, 1]
    assert all("detalhes" in f for f in fases)


def test_retomar_ida_nao_soma_financas_dos_bots_em_dobro(monkeypatch, terminal_real):
    """Os bots da fase (já somados no retrato da ida) ficam iguais depois
    de retomar a volta: o retrato ao fechar a fase traz os mesmos valores."""
    random.seed(4)
    times = _quatro_times()
    nome = persistencia.gerar_nome_save()
    _input_por_trecho(monkeypatch, {"jogo de volta": "sair"})
    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], Pesos())
    antes = {t.id: (t.financas, t.fas) for t in persistencia.carregar_jogo_salvo(nome)["classificados"]}

    retratos = []
    salvar_real = persistencia.salvar_jogo

    def salvar_e_guardar(*args, **kwargs):
        retratos.append({t.id: (t.financas, t.fas) for t in args[4]})
        salvar_real(*args, **kwargs)

    monkeypatch.setattr(menu, "salvar_jogo", salvar_e_guardar)
    _input_por_trecho(monkeypatch, {"próxima fase": "sair"}, padrao="")
    _carregar_pelo_menu(monkeypatch, nome, times)

    assert retratos  # volta empatada e/ou fase fechada
    for retrato in retratos:
        for id_time, valores in retrato.items():
            if id_time not in (times[0].id, times[1].id):
                assert valores == antes[id_time]


def test_volta_empatada_salva_e_carregar_vai_direto_aos_penaltis(monkeypatch, capsys, terminal_real):
    import campeonato
    from partida import Partida

    monkeypatch.setattr(campeonato, "simular_partida", lambda m, v, pesos, rng=None: Partida(m, v, 1, 1))
    times = _quatro_times()
    nome = persistencia.gerar_nome_save()
    _input_por_trecho(monkeypatch, {"ENTER para os pênaltis": "sair"})

    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], Pesos())

    parcial = persistencia.carregar_jogo_salvo(nome)["fase_parcial"]
    assert parcial["pendente"]["ida"] == [1, 1]
    assert parcial["pendente"]["volta"] == [1, 1]
    capsys.readouterr()

    perguntas = _input_por_trecho(monkeypatch, {"próxima fase": "sair"}, padrao="")
    _carregar_pelo_menu(monkeypatch, nome, times)

    saida = capsys.readouterr().out
    assert "Jogo de volta (já disputado)" in saida
    assert "Jogo de volta:" not in saida
    assert "ENTER para os pênaltis" in perguntas[0]
    assert any("canto" in p for p in perguntas)
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["fase_parcial"] is None
    jogador = next(
        d for c, d in zip(dados["fases_da_temporada"][0]["confrontos"], dados["fases_da_temporada"][0]["detalhes"])
        if times[0].id in c[:2]
    )
    assert jogador["penaltis"] is not None


def test_rodar_temporada_passa_os_pesos_a_toda_gravacao_e_a_proxima_temporada(monkeypatch):
    times = _quatro_times()
    pesos = Pesos(mando=0)
    gravacoes = []
    temporadas = []
    rodar_real = menu.rodar_temporada

    def rodar_e_espiar(*args):
        temporadas.append(args)
        if len(temporadas) == 1:
            return rodar_real(*args)

    monkeypatch.setattr(menu, "salvar_jogo", lambda *a, **k: gravacoes.append(k))
    monkeypatch.setattr(menu, "rodar_temporada", rodar_e_espiar)
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: True)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    monkeypatch.setattr("builtins.input", lambda _mensagem="": "1")

    menu.rodar_temporada("1_01_01_2026", "Campeonato Teste", times[0], 2026, None, times, [], [], pesos)

    assert gravacoes and all(k.get("pesos") is pesos for k in gravacoes)
    assert len(temporadas) == 2
    assert temporadas[1][0] == "1_01_01_2026"
    assert temporadas[1][8] is pesos


def test_carregar_jogo_repassa_pesos_e_fase_parcial(monkeypatch):
    times = _quatro_times()
    parcial = {"nome_fase": "x", "confrontos": [], "detalhes": [], "pendente": {}}
    dados = {
        "campeonato": "Campeonato Teste",
        "time_escolhido": times[0],
        "elenco": times,
        "temporada": 2026,
        "classificados": list(times),
        "historico": [],
        "fases_da_temporada": [],
        "pesos": Pesos(torcida=1),
        "fase_parcial": parcial,
    }
    chamadas = []
    monkeypatch.setattr(menu, "escolher_save", lambda acao: "1_01_01_2026")
    monkeypatch.setattr(menu, "carregar_jogo_salvo", lambda nome: dados)
    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: chamadas.append(args))

    menu.carregar_jogo({"Campeonato Teste": times})

    assert chamadas[0][8] == Pesos(torcida=1)
    assert chamadas[0][9] is parcial


# --- Configurações e histórico com 2 jogos no terminal (E-023-T14) ---


def _partida_sem_empate(pesos_recebidos):
    """`simular_partida` falso: o time de menor id vence por 1 x 0 em casa
    e empata 0 x 0 fora (agregado nunca empata, sem pênaltis). Guarda os
    pesos de cada chamada em `pesos_recebidos`."""
    from partida import Partida

    def simular(mandante, visitante, pesos, rng=None):
        pesos_recebidos.append(pesos)
        gols = 1 if mandante.id < visitante.id else 0
        return Partida(mandante, visitante, gols, 0)

    return simular


def _input_em_sequencia(monkeypatch, respostas, ao_perguntar=None):
    """`input` que responde a lista `respostas[trecho]` em ordem (um item
    por pergunta que contém o trecho). Pergunta sem resposta prevista
    levanta erro (o teste nunca fica esperando input)."""
    filas = {trecho: list(itens) for trecho, itens in respostas.items()}

    def responder(mensagem=""):
        if ao_perguntar is not None:
            ao_perguntar(mensagem)
        for trecho, fila in filas.items():
            if trecho in mensagem and fila:
                return fila.pop(0)
        raise AssertionError(f"Pergunta sem resposta no teste: {mensagem!r}")

    monkeypatch.setattr("builtins.input", responder)
    return filas


def test_config_entre_fases_troca_os_pesos_grava_e_vale_na_proxima_fase(monkeypatch, terminal_real):
    import campeonato

    pesos_recebidos = []
    monkeypatch.setattr(campeonato, "simular_partida", _partida_sem_empate(pesos_recebidos))
    times = _quatro_times()
    nome = persistencia.gerar_nome_save()
    antigos = Pesos()
    novos = Pesos(forca=1, financas=2, torcida=3, mando=4)
    pesos_no_save = []

    def ao_perguntar(mensagem):
        if "próxima fase" in mensagem:
            pesos_no_save.append(persistencia.carregar_jogo_salvo(nome)["pesos"])

    filas = _input_em_sequencia(monkeypatch, {
        "jogo de volta": ["", ""],
        "próxima fase": ["config", ""],
        "Peso da força": ["1"],
        "Peso das finanças": ["2"],
        "Peso da torcida": ["3"],
        "Peso do mando": ["4"],
    }, ao_perguntar)

    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], antigos)

    assert all(not fila for fila in filas.values())
    # Semifinal (2 confrontos x 2 jogos) com os antigos; final com os novos.
    assert pesos_recebidos[:4] == [antigos] * 4
    assert pesos_recebidos[4:] == [novos] * 2
    # Antes do config o save tinha os antigos; logo depois, já os novos.
    assert pesos_no_save == [antigos, novos]
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["temporada"] == 2027 and dados["pesos"] == novos
    assert [len(f["confrontos"]) for f in dados["historico"][-1]["fases"]] == [2, 1]


def test_config_entre_fases_regrava_o_mesmo_retrato(monkeypatch, terminal_real):
    import campeonato

    monkeypatch.setattr(campeonato, "simular_partida", _partida_sem_empate([]))
    times = _quatro_times()
    nome = persistencia.gerar_nome_save()
    retratos = []

    def ao_perguntar(mensagem):
        if "próxima fase" in mensagem:
            retratos.append(persistencia.carregar_jogo_salvo(nome))

    _input_em_sequencia(monkeypatch, {
        "jogo de volta": [""],
        "próxima fase": ["config", "sair"],
        "Peso da força": ["0"],
        "Peso das finanças": ["0"],
        "Peso da torcida": ["0"],
        "Peso do mando": ["10"],
    }, ao_perguntar)

    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], Pesos())

    antes, depois = retratos
    assert depois["pesos"] == Pesos(forca=0, financas=0, torcida=0, mando=10)
    assert depois["temporada"] == antes["temporada"] == 2026
    assert [t.id for t in depois["classificados"]] == [t.id for t in antes["classificados"]]
    assert depois["fases_da_temporada"] == antes["fases_da_temporada"]
    assert depois["fase_parcial"] is None
    assert persistencia.carregar_jogo_salvo(nome)["pesos"] == depois["pesos"]


def test_config_mostra_os_pesos_atuais_e_valida_a_faixa(monkeypatch, capsys):
    _simular_teclado(monkeypatch, ["11", "7", "6", "5", "4"])

    novos = menu.configurar_pesos(Pesos(forca=8, financas=0, torcida=3, mando=10))

    assert novos == Pesos(forca=7, financas=6, torcida=5, mando=4)
    saida = capsys.readouterr().out
    assert "força 8 | finanças 0 | torcida 3 | mando de campo 10" in saida
    assert "entre 0 e 10" in saida


def test_menu_pos_temporada_configuracoes_grava_e_proxima_temporada_usa(monkeypatch):
    import campeonato

    monkeypatch.setattr(campeonato, "simular_partida", _partida_sem_empate([]))
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    times = _quatro_times()[:2]
    nome = persistencia.gerar_nome_save()
    temporadas = []
    rodar_real = menu.rodar_temporada

    def rodar_e_espiar(*args):
        temporadas.append(args)
        if len(temporadas) == 1:
            return rodar_real(*args)

    monkeypatch.setattr(menu, "rodar_temporada", rodar_e_espiar)
    # Final direto: volta, menu "6" + 4 pesos, menu "4" (seguir).
    _simular_teclado(monkeypatch, ["", "6", "9", "8", "7", "6", "4"])

    menu.rodar_temporada(nome, "Campeonato Teste", times[0], 2026, list(times), times, [], [], Pesos())

    novos = Pesos(forca=9, financas=8, torcida=7, mando=6)
    dados = persistencia.carregar_jogo_salvo(nome)
    assert dados["pesos"] == novos
    assert dados["temporada"] == 2027 and dados["classificados"] is None
    assert len(dados["historico"]) == 1
    assert temporadas[1][3] == 2027 and temporadas[1][8] == novos


def test_menu_pos_temporada_opcao_6_devolve_configurar(monkeypatch, capsys):
    _simular_teclado(monkeypatch, ["6"])

    assert menu.menu_pos_temporada("Copa", 2026, "Time A", []) == menu.CONFIGURAR_PESOS
    assert "6 - Configurações da carreira" in capsys.readouterr().out


def test_exibir_historico_jogos_mostra_ida_volta_agregado_e_penaltis(monkeypatch, capsys):
    historico = [{
        "temporada": 2027,
        "campeao": 1,
        "fases": [
            {
                "nome_fase": "Semifinal - Copa do Brasil",
                "confrontos": [[1, 2, 1, 3, 1], [3, 4, 3, 2, 2]],
                "detalhes": [
                    {"jogos": [[1, 2, 2, 1], [2, 1, 0, 1]], "penaltis": None},
                    {"jogos": [[3, 4, 2, 1], [4, 3, 1, 0]], "penaltis": [4, 3]},
                ],
            },
        ],
    }]
    _simular_teclado(monkeypatch, ["1"])

    menu.exibir_historico_jogos(historico)

    linhas = capsys.readouterr().out.splitlines()
    sao_paulo = next(linha for linha in linhas if linha.startswith("São Paulo"))
    corinthians = next(linha for linha in linhas if linha.startswith("Corinthians"))
    assert "2x1 | 1x0" in sao_paulo and "(agregado 3x1) -> São Paulo" in sao_paulo
    assert "pên." not in sao_paulo
    assert "2x1 | 0x1" in corinthians
    assert "(agregado 2x2, pên. 4x3) -> Corinthians" in corinthians
    assert "jogo único" not in "\n".join(linhas)


def test_exibir_historico_jogos_fase_antiga_mostra_jogo_unico(monkeypatch, capsys, historico_em_ids):
    _simular_teclado(monkeypatch, ["1"])

    menu.exibir_historico_jogos(historico_em_ids)

    linhas = capsys.readouterr().out.splitlines()
    final = next(linha for linha in linhas if linha.startswith("São Paulo") and "4 x 3" in linha)
    assert final.endswith("-> São Paulo (jogo único (pênaltis))")
    assert sum("(jogo único (pênaltis))" in linha for linha in linhas) == 3
    assert "agregado" not in "\n".join(linhas)


# --- A carreira joga com cópias do elenco base (E-024-T4) ---


def _valores(times):
    return [time.to_dict() for time in times]


@pytest.fixture
def temporada_previsivel(monkeypatch, terminal_real):
    """Temporadas sem pênaltis: o time de menor id sempre vence."""
    monkeypatch.setattr("campeonato.simular_partida", _partida_sem_empate([]))


def _iniciar_carreira(monkeypatch, times):
    """Novo jogo com o primeiro time do primeiro campeonato e pesos padrão."""
    _input_por_trecho(monkeypatch, {"> ": "1"}, padrao="")
    menu.novo_jogo({"Campeonato Teste": times})


def test_novo_jogo_nao_altera_o_elenco_base(monkeypatch, temporada_previsivel):
    times = _quatro_times()
    antes = _valores(times)

    _iniciar_carreira(monkeypatch, times)

    (nome,) = persistencia.listar_saves()
    salvo = persistencia.carregar_jogo_salvo(nome)
    assert salvo["temporada"] == 2027
    assert salvo["time_escolhido"].titulos == 1  # a carreira evoluiu
    assert _valores(times) == antes


@pytest.mark.parametrize("no_meio", [True, False], ids=["no_meio_da_temporada", "entre_temporadas"])
def test_carregar_jogo_nao_altera_o_elenco_base(monkeypatch, temporada_previsivel, no_meio):
    """Joga a temporada carregada e a seguinte (sorteada do elenco base)."""
    times = _quatro_times()
    antes = _valores(times)
    nome = persistencia.gerar_nome_save()
    persistencia.salvar_jogo(nome, "Campeonato Teste", times[0], 2026, list(times) if no_meio else None)
    seguir = iter([True, False])
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: next(seguir))
    _input_por_trecho(monkeypatch, {}, padrao="")

    _carregar_pelo_menu(monkeypatch, nome, times)

    salvo = persistencia.carregar_jogo_salvo(nome)
    assert salvo["temporada"] == 2028
    assert salvo["time_escolhido"].titulos == 2
    assert _valores(times) == antes


def test_segunda_carreira_na_mesma_sessao_comeca_com_os_valores_base(monkeypatch, temporada_previsivel):
    times = _quatro_times()
    antes = _valores(times)
    _iniciar_carreira(monkeypatch, times)
    (primeira,) = persistencia.listar_saves()

    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: None)  # só o save inicial
    _iniciar_carreira(monkeypatch, times)

    (segunda,) = set(persistencia.listar_saves()) - {primeira}
    salvo = persistencia.carregar_jogo_salvo(segunda)
    assert sorted(_valores(salvo["classificados"]), key=lambda time: time["id"]) == antes


def test_editar_equipe_depois_de_jogar_nao_grava_a_evolucao(monkeypatch, tmp_path, temporada_previsivel):
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(tmp_path / "equipes.json"))
    times = _quatro_times()
    esperado = _valores(times)
    esperado[0]["forca"] = 77
    persistencia.salvar_equipes({"Campeonato Teste": times})
    opcoes = iter([
        "1", "1", "1",  # novo jogo: campeonato e time
        "3", "1", "e", "3", "v", "v",  # editar equipes: força do time escolhido
        "6",
    ])
    respostas = {"Número da equipe": "1", "Nova força": "77", "Editar outro campeonato": "n"}

    def responder(mensagem=""):
        if mensagem == "> ":
            return next(opcoes)
        return next((resposta for trecho, resposta in respostas.items() if trecho in mensagem), "")

    monkeypatch.setattr("builtins.input", responder)

    menu.menu_principal()

    assert _valores(persistencia.carregar_equipes()["Campeonato Teste"]) == esperado


@pytest.mark.parametrize("carregada", [False, True], ids=["novo_jogo", "carregar_jogo"])
def test_time_escolhido_e_o_mesmo_objeto_da_lista_e_nao_do_elenco_base(monkeypatch, carregada):
    times = _quatro_times()
    chamadas = []
    monkeypatch.setattr(menu, "rodar_temporada", lambda *args: chamadas.append(args))
    if carregada:
        nome = persistencia.gerar_nome_save()
        persistencia.salvar_jogo(nome, "Campeonato Teste", times[0], 2026, list(times))
        _carregar_pelo_menu(monkeypatch, nome, times)
    else:
        _iniciar_carreira(monkeypatch, times)

    (args,) = chamadas
    escolhido, classificados, jogados = args[2], args[4], args[5]
    assert [time.id for time in jogados] == [time.id for time in times]  # mesma ordem
    assert any(time is escolhido for time in jogados)
    assert any(time is escolhido for time in classificados)
    ids_base = {id(time) for time in times}
    assert not any(id(time) in ids_base for time in jogados + classificados)


# --- Etapa de investimento entre as temporadas (E-024-T5) ---

HISTORICO_2026 = [{
    "temporada": 2026,
    "campeao": 902,
    "fases": [{"nome_fase": "Final - Campeonato Teste", "confrontos": [[901, 902, 902, 1, 2]]}],
}]


def _times_evoluidos():
    """Quatro times com valores diferentes entre si e do elenco base."""
    times = _quatro_times()
    for indice, time in enumerate(times):
        time.forca = 40 + 5 * indice
        time.financas = 3_000_000 + 1_000_000 * indice
        time.fas = 100_000 + 10_000 * indice
    return times


@pytest.fixture
def entre_temporadas(temporada_previsivel):
    """Carreira do Time A salva entre a 2026 e a 2027. Devolve
    `(nome_save, times)`, com os times como estão no save."""
    nome = persistencia.gerar_nome_save()
    times = _times_evoluidos()
    persistencia.salvar_jogo(nome, "Campeonato Teste", times[0], 2027, None, HISTORICO_2026, elenco=times)
    return nome, times


def _renda_da_virada(time):
    """O que o time recebe na virada: cota + bilheteria da torcida atual."""
    return investimento.COTA_POR_TEMPORADA + time.fas * investimento.RENDA_POR_TORCEDOR


def _por_id(times):
    return {time.id: time.to_dict() for time in times}


def _parar_depois_de_gravar(monkeypatch):
    """A temporada nova é sorteada e gravada, mas nenhuma fase é jogada."""
    monkeypatch.setattr(menu, "gerar_rodadas", lambda *args, **kwargs: iter(()))


def _virada_esperada(times, compra, semente):
    """Valores dos times depois da virada com essa semente (em cópias)."""
    copias = menu._copiar_times(times)
    random.seed(semente)
    investimento.virar_temporada(copias, copias[0], compra)
    return _por_id(copias)


def test_investir_grava_a_temporada_nova_com_forca_torcida_e_saldo(monkeypatch, capsys, entre_temporadas):
    nome, times = entre_temporadas
    jogador = times[0]
    compra = Compra(pontos_forca=3, pacotes_marketing=2)
    esperado = _virada_esperada(times, compra, semente=7)
    _parar_depois_de_gravar(monkeypatch)
    _simular_teclado(monkeypatch, ["s", "3", "2", "s"])
    random.seed(7)

    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    salvo = persistencia.carregar_jogo_salvo(nome)
    assert salvo["temporada"] == 2027
    assert sorted(time.id for time in salvo["classificados"]) == [901, 902, 903, 904]
    assert salvo["historico"] == HISTORICO_2026
    escolhido = salvo["time_escolhido"]
    custo = investimento.custo_da_compra(jogador.forca, compra)
    assert escolhido.forca == jogador.forca + 3
    assert escolhido.fas == jogador.fas + 2 * investimento.TORCEDORES_POR_PACOTE
    assert escolhido.financas == jogador.financas + _renda_da_virada(jogador) - custo
    assert _por_id(salvo["elenco"]) == esperado  # rivais também investiram

    saida = capsys.readouterr().out
    resumo = saida[saida.index("--- Resumo dos investimentos ---"):]
    assert f"Time #901: força {jogador.forca} -> {escolhido.forca} (+3)" in resumo
    assert f"Gasto: R$ {custo:,} | Saldo: R$ {escolhido.financas:,}" in resumo
    assert resumo.count("\n- ") == 3


def test_enter_pula_o_investimento_mas_recebe_cota_e_bilheteria(monkeypatch, entre_temporadas):
    nome, times = entre_temporadas
    esperado = _virada_esperada(times, Compra(), semente=8)
    _parar_depois_de_gravar(monkeypatch)
    _simular_teclado(monkeypatch, [""])
    random.seed(8)

    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    salvo = persistencia.carregar_jogo_salvo(nome)
    assert salvo["classificados"] is not None
    assert salvo["time_escolhido"].financas == times[0].financas + _renda_da_virada(times[0])
    assert salvo["time_escolhido"].forca == times[0].forca
    assert _por_id(salvo["elenco"]) == esperado


def test_sair_da_etapa_nao_grava_e_carregar_volta_a_ela_sem_cota_em_dobro(monkeypatch, entre_temporadas):
    nome, times = entre_temporadas
    _parar_depois_de_gravar(monkeypatch)
    # Na segunda vez monta uma compra e desiste antes de confirmar.
    for respostas in (["sair"], ["s", "1", "1", "n", "sair"]):
        _simular_teclado(monkeypatch, respostas)
        _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

        salvo = persistencia.carregar_jogo_salvo(nome)
        assert salvo["temporada"] == 2027 and salvo["classificados"] is None
        assert _por_id(salvo["elenco"]) == _por_id(times)

    _simular_teclado(monkeypatch, [""])
    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    escolhido = persistencia.carregar_jogo_salvo(nome)["time_escolhido"]
    assert escolhido.financas == times[0].financas + _renda_da_virada(times[0])


def test_seguir_para_a_proxima_temporada_abre_a_etapa_uma_vez(monkeypatch, temporada_previsivel):
    """Novo jogo não abre a etapa; ela vem entre a primeira e a segunda."""
    seguir = iter([True, False])
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: next(seguir))
    etapas = []

    def etapa(time, temporada, pesos):
        etapas.append((time.id, temporada))
        return Compra()

    monkeypatch.setattr(menu, "escolher_investimento", etapa)

    _iniciar_carreira(monkeypatch, _quatro_times())

    assert etapas == [(901, 2027)]


def test_carregar_no_meio_da_temporada_nao_abre_a_etapa_nem_paga_cota(monkeypatch, temporada_previsivel):
    nome = persistencia.gerar_nome_save()
    times = _times_evoluidos()
    persistencia.salvar_jogo(nome, "Campeonato Teste", times[0], 2027, list(times), HISTORICO_2026, elenco=times)

    def etapa_proibida(*args):
        raise AssertionError("a etapa não deveria abrir no meio da temporada")

    monkeypatch.setattr(menu, "escolher_investimento", etapa_proibida)
    _input_por_trecho(monkeypatch, {"próxima fase": "sair"}, padrao="")

    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    salvo = persistencia.carregar_jogo_salvo(nome)
    assert len(salvo["fases_da_temporada"]) == 1
    # Só o prêmio de quem venceu a semifinal, sem cota para ninguém.
    vivos = {time.id for time in salvo["classificados"]}
    for antes, depois in zip(times, salvo["elenco"]):
        premio = Equipe.PREMIO_VITORIA if depois.id in vivos else 0
        assert (depois.id, depois.financas, depois.forca) == (antes.id, antes.financas + premio, antes.forca)


def test_rivais_eliminados_continuam_evoluidos_ao_sair_carregar_e_terminar(monkeypatch, entre_temporadas):
    """Investe, joga a semifinal, sai, carrega e termina: a evolução dos
    eliminados continua no save, somada só ao resultado dos jogos."""
    nome, times = entre_temporadas
    esperado = _virada_esperada(times, Compra(), semente=9)
    _input_por_trecho(monkeypatch, {"próxima fase": "sair"}, padrao="")
    random.seed(9)
    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    meio = persistencia.carregar_jogo_salvo(nome)
    vivos = {time.id for time in meio["classificados"]}
    assert len(vivos) == 2
    assert {time.id: time.forca for time in meio["elenco"]} == {i: t["forca"] for i, t in esperado.items()}
    eliminados = {i: time for i, time in _por_id(meio["elenco"]).items() if i not in vivos}
    for id_time, time in eliminados.items():
        assert time["financas"] == esperado[id_time]["financas"]
        assert time["fas"] == esperado[id_time]["fas"] - Equipe.FAS_PERDIDOS_NA_ELIMINACAO

    _input_por_trecho(monkeypatch, {}, padrao="")
    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    fim = persistencia.carregar_jogo_salvo(nome)
    assert fim["temporada"] == 2028 and fim["classificados"] is None
    depois = _por_id(fim["elenco"])
    assert {i: depois[i] for i in eliminados} == eliminados
    # O que os finalistas ganharam depois de carregar chegou ao elenco.
    campeao = fim["historico"][-1]["campeao"]
    antes = _por_id(meio["elenco"])[campeao]
    assert depois[campeao]["titulos"] == antes["titulos"] + 1
    assert depois[campeao]["financas"] == antes["financas"] + Equipe.PREMIO_VITORIA + Equipe.PREMIO_TITULO


def test_rival_campeao_de_carreira_carregada_no_meio_leva_o_titulo_ao_elenco(monkeypatch, temporada_previsivel):
    """Os classificados carregados são os objetos do elenco: o que um rival
    ganha no jogo é gravado com `classificados=None`."""
    nome = persistencia.gerar_nome_save()
    times = _times_evoluidos()
    # Jogador = Time D; quem tem o menor id (Time A) é sempre o campeão.
    persistencia.salvar_jogo(nome, "Campeonato Teste", times[3], 2027, list(times), HISTORICO_2026, elenco=times)
    _input_por_trecho(monkeypatch, {}, padrao="")

    _carregar_pelo_menu(monkeypatch, nome, _quatro_times())

    salvo = persistencia.carregar_jogo_salvo(nome)
    assert salvo["classificados"] is None
    campeao = _por_id(salvo["elenco"])[901]
    assert campeao["titulos"] == times[0].titulos + 1
    assert campeao["financas"] == times[0].financas + 2 * Equipe.PREMIO_VITORIA + Equipe.PREMIO_TITULO


def test_toda_gravacao_do_terminal_leva_o_elenco_inteiro(monkeypatch, terminal_real):
    """Novo jogo, ida, volta empatada, fase fechada, `config`, fim de
    temporada, opção 6 e temporada nova: nenhuma grava sem o elenco."""
    from partida import Partida

    gravacoes = []

    def salvar(nome, campeonato, time, temporada, classificados, *args, **kwargs):
        parcial = kwargs.get("fase_parcial")
        if classificados is None:
            momento = "fim"
        elif parcial is not None:
            momento = "ida" if parcial["pendente"]["volta"] is None else "volta"
        else:
            momento = "sorteio" if len(classificados) == 4 else "fase"
        gravacoes.append((momento, temporada, [t.id for t in kwargs.get("elenco") or []]))

    def penaltis(time_a, time_b, interativo=False):
        """O jogador (menor id) sempre passa."""
        return (time_a, 5, 4) if time_a.id < time_b.id else (time_b, 4, 5)

    monkeypatch.setattr("campeonato.simular_partida", lambda m, v, pesos, rng=None: Partida(m, v, 1, 1))
    monkeypatch.setattr("campeonato.disputa_penaltis", penaltis)
    monkeypatch.setattr(menu, "salvar_jogo", salvar)
    fim_de_temporada = iter([menu.CONFIGURAR_PESOS, True, False])
    monkeypatch.setattr(menu, "menu_pos_temporada", lambda *args: next(fim_de_temporada))
    monkeypatch.setattr(menu, "configurar_pesos", lambda pesos: Pesos(mando=0))
    entre_fases = iter(["config"])

    def responder(mensagem=""):
        if mensagem == "> ":
            return "1"
        return next(entre_fases, "") if "próxima fase" in mensagem else ""

    monkeypatch.setattr("builtins.input", responder)

    menu.novo_jogo({"Campeonato Teste": _quatro_times()})

    assert [momento for momento, temporada, _ in gravacoes if temporada == 2026] == [
        "sorteio", "ida", "volta", "fase", "fase", "ida", "volta",
    ]
    assert [momento for momento, temporada, _ in gravacoes if temporada == 2027][:3] == ["fim", "fim", "sorteio"]
    assert all(elenco == [901, 902, 903, 904] for *_, elenco in gravacoes)


def test_rival_ausente_de_save_antigo_entra_com_o_valor_base_e_passa_a_ser_salvo(monkeypatch, temporada_previsivel):
    nome = persistencia.gerar_nome_save()
    jogador = _times_evoluidos()[0]
    persistencia.salvar_jogo(nome, "Campeonato Teste", jogador, 2027, None, HISTORICO_2026)
    base = _quatro_times()
    antes = _valores(base)
    esperado = _virada_esperada([jogador] + base[1:], Compra(), semente=6)
    _parar_depois_de_gravar(monkeypatch)
    _simular_teclado(monkeypatch, [""])
    random.seed(6)

    _carregar_pelo_menu(monkeypatch, nome, base)

    assert _por_id(persistencia.carregar_jogo_salvo(nome)["elenco"]) == esperado
    assert _valores(base) == antes


def test_compra_invalida_mostra_o_erro_e_pergunta_de_novo(monkeypatch, capsys):
    time = _times_evoluidos()[0]
    antes = time.to_dict()
    acima_da_forca = investimento.FORCA_MAXIMA - time.forca + 1
    caro = investimento.maximo_de_pontos(time.forca, investimento.dinheiro_disponivel(time)) + 1
    acima_do_limite = investimento.LIMITE_PACOTES_MARKETING + 1
    _simular_teclado(monkeypatch, [
        "talvez", "s", str(acima_da_forca), str(caro), "1", str(acima_do_limite), "0", "talvez", "s",
    ])

    compra = menu.escolher_investimento(time, 2027, Pesos())

    assert compra == Compra(pontos_forca=1)
    assert time.to_dict() == antes  # a etapa só pergunta
    saida = capsys.readouterr().out
    assert "Opção inválida." in saida
    for invalida in (Compra(acima_da_forca), Compra(caro), Compra(1, acima_do_limite)):
        erros = investimento.erros_da_compra(time, invalida)
        assert erros and all(erro in saida for erro in erros)
    assert "Responda 's' ou 'n'." in saida


def test_etapa_mostra_saldo_cota_bilheteria_e_precos(monkeypatch, capsys):
    time = _times_evoluidos()[0]
    _simular_teclado(monkeypatch, ["sair"])

    assert menu.escolher_investimento(time, 2027, Pesos()) is None

    saida = capsys.readouterr().out
    assert "Investimento para a temporada 2027" in saida
    for valor in (
        time.financas,
        investimento.COTA_POR_TEMPORADA,
        investimento.renda_de_bilheteria(time),
        investimento.dinheiro_disponivel(time),
        investimento.custo_do_ponto(time.forca + 1),
        investimento.PRECO_PACOTE_MARKETING,
    ):
        assert f"R$ {valor:,}" in saida
    assert f"Cada torcedor rende R$ {investimento.RENDA_POR_TORCEDOR:,} de bilheteria todo ano" in saida
    assert "Guardar uma reserva também ajuda nas partidas, mas pouco." in saida
    assert "é 0:" not in saida


def test_etapa_avisa_quando_o_peso_e_zero(monkeypatch, capsys):
    _simular_teclado(monkeypatch, [""])

    menu.escolher_investimento(_times_evoluidos()[0], 2027, Pesos(forca=0, financas=0, torcida=0))

    saida = capsys.readouterr().out
    assert "O peso da força é 0" in saida
    assert (
        "O peso da torcida é 0: marketing não muda as partidas, mas continua rendendo bilheteria todo ano."
    ) in saida
    assert "O peso das finanças é 0" in saida
    assert "Guardar uma reserva" not in saida


def test_etapa_com_forca_maxima_so_aceita_marketing(monkeypatch, capsys):
    time = _times_evoluidos()[0]
    time.forca = investimento.FORCA_MAXIMA
    _simular_teclado(monkeypatch, ["s", "1", "0", "1", "s"])

    assert menu.escolher_investimento(time, 2027, Pesos()) == Compra(pacotes_marketing=1)
    assert "já está no máximo" in capsys.readouterr().out


def test_texto_negativo_e_soma_acima_do_saldo_sao_recusados(monkeypatch, capsys):
    """Cada parte cabe no dinheiro sozinha, mas a soma das duas não."""
    time = _times_evoluidos()[0]
    disponivel = investimento.dinheiro_disponivel(time)
    pontos = investimento.maximo_de_pontos(time.forca, disponivel)
    pacotes = investimento.maximo_de_pacotes(disponivel)
    assert not investimento.erros_da_compra(time, Compra(0, pacotes))
    erros_da_soma = investimento.erros_da_compra(time, Compra(pontos, pacotes))
    assert erros_da_soma
    _simular_teclado(monkeypatch, [
        "s", "abc", "-1", "1.5", "", str(pontos), "xyz", "-2", str(pacotes), "0", "s",
    ])

    assert menu.escolher_investimento(time, 2027, Pesos()) == Compra(pontos_forca=pontos)

    saida = capsys.readouterr().out
    assert saida.count("Digite um número inteiro") == 6
    assert erros_da_soma[0] in saida
