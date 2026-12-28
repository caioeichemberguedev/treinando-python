"""E-024-T9: ponta a ponta do investimento, atravessando web, terminal e save.

Cenários que os testes de cada interface (`tests/test_menu.py`,
`tests/web/test_investimento_web.py`) não cobrem:

1. três viradas com investimento numa sessão só, na web e no terminal;
2. a carreira troca de interface a cada etapa (investe numa, joga na outra),
   com a etapa aberta e abandonada nas duas antes de confirmar;
3. mesma semente e mesma compra dão a mesma virada nos dois lados, em três
   viradas seguidas de uma carreira já evoluída;
4. save sem os rivais, completado pelo elenco base.

As contas saem do que está no disco (`_conferir_temporada`): o histórico diz
os prêmios de cada time e a evolução diz o que ele comprou, então uma cota ou
bilheteria a mais (ou a menos) em qualquer um dos 16 times aparece no saldo.

`DIR_SAVES` fica em `tmp_path` (`tests/conftest.py`); o `equipes.json` também.
"""

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import menu
import persistencia
import web.estado as estado
from campeonato import completar_elenco, sortear_classificados
from equipe import Equipe
from investimento import (
    COTA_POR_TEMPORADA,
    TORCEDORES_POR_PACOTE,
    Compra,
    custo_da_compra,
    dinheiro_disponivel,
    maximo_de_pacotes,
    maximo_de_pontos,
    renda_de_bilheteria,
    virar_temporada,
)
from web.main import app

CAMPEONATO = "Copa do Brasil"
JOGADOR = 1
IDS = list(range(1, 17))
VIRADAS = 3
TELA_DE_INVESTIMENTO = "/carreira/investimento"
CONTINUAR = "/campeao/continuar"
LIMITE_DE_PASSOS = 2_000
"""Perguntas ou requisições de uma sessão: passar disso é um laço sem fim."""

client = TestClient(app)


@pytest.fixture(autouse=True)
def ambiente(tmp_path, monkeypatch):
    """Elenco base de teste (16 times diferentes entre si) e nenhum jogo na web."""
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(tmp_path / "equipes.json"))
    monkeypatch.setattr(estado, "_jogo_atual", None)
    monkeypatch.setattr(menu.os, "system", lambda comando: 0)
    persistencia.restaurar_equipes_padrao()
    _mudar_elenco_base(financas=8_000_000, fas=80_000, forca=42)
    assert [time.id for time in _elenco_base()] == IDS


# --- auxiliares: disco e contas -------------------------------------------------


def _elenco_base():
    return persistencia.carregar_equipes()[CAMPEONATO]


def _mudar_elenco_base(financas, fas, forca):
    """Regrava o `equipes.json` de teste, com valores diferentes por time."""
    equipes = persistencia.carregar_equipes()
    for time in equipes[CAMPEONATO]:
        time.financas = financas + 100_000 * time.id
        time.fas = fas + 1_000 * time.id
        time.forca = forca + time.id
    persistencia.salvar_equipes(equipes)


def _por_id(times):
    return {time.id: time for time in times}


def _valores(times):
    return {time.id: time.to_dict() for time in times}


def _no_disco(nome_save):
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados is not None
    return dados


def _elenco_no_disco(nome_save):
    """Os 16 times da carreira por id, conferindo que nenhum falta no save."""
    elenco = _por_id(_no_disco(nome_save)["elenco"])
    assert sorted(elenco) == IDS
    return elenco


def _arquivo_do_save(nome_save):
    return Path(persistencia._caminho_save(nome_save))


def _unico_save():
    (nome_save,) = persistencia.listar_saves()
    return nome_save


def _planejar(time):
    """Compra que mistura força e marketing e ainda guarda uma reserva."""
    disponivel = dinheiro_disponivel(time)
    compra = Compra(maximo_de_pontos(time.forca, disponivel // 2), maximo_de_pacotes(disponivel // 4))
    assert compra.pontos_forca > 0 and compra.pacotes_marketing > 0
    return compra


def _conferir_temporada(antes, depois, temporada, virada=True, fases=None):
    """Confere os 16 times entre dois retratos do disco e devolve `{id: Compra}`.

    `antes` e `depois` são elencos por id; entre eles houve os jogos de
    `fases` (padrão: a `temporada` inteira do histórico) e, com `virada`, uma
    única virada: uma cota e uma bilheteria (pela torcida de `antes`) por
    time. O que sobra da torcida, tirando os jogos, tem que ser um número
    inteiro de pacotes de marketing.
    """
    confrontos = [c for fase in fases or temporada["fases"] for c in fase["confrontos"]]
    compras = {}
    for id_time in IDS:
        time, evoluido = antes[id_time], depois[id_time]
        vitorias = sum(c[2] == id_time for c in confrontos)
        derrotas = sum(id_time in c[:2] and c[2] != id_time for c in confrontos)
        titulos = int(temporada["campeao"] == id_time)
        torcida_dos_jogos = (
            vitorias * Equipe.FAS_POR_VITORIA
            - derrotas * Equipe.FAS_PERDIDOS_NA_ELIMINACAO
            + titulos * Equipe.FAS_POR_TITULO
        )
        pacotes, sobra = divmod(evoluido.fas - time.fas - torcida_dos_jogos, TORCEDORES_POR_PACOTE)
        assert sobra == 0, f"torcida do time {id_time}"
        compra = Compra(evoluido.forca - time.forca, pacotes)
        renda = COTA_POR_TEMPORADA + renda_de_bilheteria(time) if virada else 0
        premios = vitorias * Equipe.PREMIO_VITORIA + titulos * Equipe.PREMIO_TITULO
        saldo = time.financas + renda + premios - custo_da_compra(time.forca, compra)
        assert evoluido.financas == saldo, f"saldo do time {id_time}"
        assert evoluido.titulos == time.titulos + titulos
        compras[id_time] = compra
    if not virada:
        assert set(compras.values()) == {Compra()}
    return compras


def _conferir_carreira(nome_save, retratos, planos):
    """`retratos[i]` = elenco no fim da temporada `2026 + i`; `planos[i]` =
    compra do jogador na virada seguinte."""
    dados = _no_disco(nome_save)
    historico = dados["historico"]
    assert len(retratos) == len(planos) + 1 == VIRADAS + 1
    assert [temporada["temporada"] for temporada in historico] == [2026 + i for i in range(VIRADAS + 1)]
    assert (dados["temporada"], dados["classificados"]) == (2026 + VIRADAS + 1, None)
    assert dados["time_escolhido"].id == JOGADOR

    _conferir_temporada(_por_id(_elenco_base()), retratos[0], historico[0], virada=False)
    for i, plano in enumerate(planos):
        compras = _conferir_temporada(retratos[i], retratos[i + 1], historico[i + 1])
        assert compras.pop(JOGADOR) == plano
        assert any(compra != Compra() for compra in compras.values())  # rivais também


# --- auxiliares: web --------------------------------------------------------------


def _postar(url, **campos):
    resposta = client.post(url, data=campos, follow_redirects=False)
    assert resposta.status_code == 303, f"{url}: {resposta.status_code}"
    return resposta.headers["location"]


def _decidir_fase_na_web():
    """Joga o confronto do jogador, de onde estiver, até a fase ficar decidida."""
    for _ in range(LIMITE_DE_PASSOS):
        resposta = client.get("/fase", follow_redirects=False)
        if resposta.status_code == 200:
            return
        if resposta.headers["location"] == "/fase/partida":
            _postar("/fase/partida/jogar")
        else:
            assert resposta.headers["location"] == "/fase/penaltis"
            client.get("/fase/penaltis")
            _postar("/fase/penaltis", canto="1")
    raise AssertionError("A fase não terminou na web.")


def _jogar_na_web():
    """Joga do ponto em que a carreira está até a tela do campeão."""
    for _ in IDS:  # nunca há mais fases que times
        _decidir_fase_na_web()
        if _postar("/fase/seguir") == "/campeao":
            return
    raise AssertionError("A temporada não terminou na web.")


def _novo_jogo_na_web():
    _postar("/novo-jogo/time", campeonato=CAMPEONATO, time=str(JOGADOR))
    return estado.obter_jogo().nome_save


def _carregar_na_web(nome_save):
    """Abre a carreira como depois de reiniciar o servidor."""
    estado.encerrar_jogo()
    assert _postar(f"/saves/{nome_save}/carregar") == "/carreira"
    return estado.obter_jogo()


def _investir_na_web(compra):
    destino = _postar(
        CONTINUAR, pontos_forca=str(compra.pontos_forca), pacotes_marketing=str(compra.pacotes_marketing)
    )
    assert destino == "/carreira"


def _abrir_e_largar_a_etapa_na_web(nome_save):
    """Carrega, olha a etapa duas vezes e fecha sem confirmar."""
    jogo = _carregar_na_web(nome_save)
    assert _valores(jogo.times_do_campeonato) == _valores(_elenco_no_disco(nome_save).values())
    for _ in range(2):
        assert client.get(TELA_DE_INVESTIMENTO, follow_redirects=False).status_code == 200
    estado.encerrar_jogo()


# --- auxiliares: terminal -----------------------------------------------------------


def _usar_teclado(monkeypatch, menus, etapa=None, sair_do_jogo=False):
    """`input` simulado. `menus` responde, em ordem, as perguntas `"> "`;
    `etapa()` é chamada a cada etapa de investimento e devolve a `Compra`
    (`Compra()` = ENTER) ou `None` (`sair`). Com `sair_do_jogo`, sai na
    primeira chance durante os jogos. Pergunta desconhecida, menu além do
    previsto ou perguntas demais derrubam o teste, para ele nunca ficar num
    laço. Devolve a lista das perguntas feitas."""
    menus = iter(menus)
    perguntas = []
    compras = []

    def responder(mensagem=""):
        perguntas.append(mensagem)
        assert len(perguntas) <= LIMITE_DE_PASSOS, "perguntas demais no terminal"
        if mensagem == "> ":
            resposta = next(menus, None)
            assert resposta is not None, "menu a mais no terminal"
            return resposta
        if "para investir" in mensagem:
            assert etapa is not None, "a etapa de investimento não deveria abrir"
            compra = etapa()
            if compra is None:
                return "sair"
            compras.append(compra)
            return "" if compra == Compra() else "s"
        if "Pontos de força" in mensagem:
            return str(compras[-1].pontos_forca)
        if "Pacotes de marketing" in mensagem:
            return str(compras[-1].pacotes_marketing)
        if "Confirmar o investimento" in mensagem or "pesos padrão" in mensagem:
            return "s"
        if "'sair'" in mensagem:
            return "sair" if sair_do_jogo else ""
        assert "canto" in mensagem.lower() or "goleiro" in mensagem.lower(), f"pergunta inesperada: {mensagem!r}"
        return "1"

    monkeypatch.setattr("builtins.input", responder)
    return perguntas


def _novo_jogo_no_terminal(monkeypatch):
    """Uma temporada pelo terminal, voltando ao menu no fim."""
    _usar_teclado(monkeypatch, ["1", str(JOGADOR), "5"])
    menu.novo_jogo(persistencia.carregar_equipes())
    return _unico_save()


def _carregar_no_terminal():
    """`carregar_jogo` de verdade: a lista de saves consome um `"1"` de `menus`."""
    menu.carregar_jogo(persistencia.carregar_equipes())


def _abrir_e_largar_a_etapa_no_terminal(monkeypatch):
    perguntas = _usar_teclado(monkeypatch, ["1"], etapa=lambda: None)
    _carregar_no_terminal()
    assert sum("para investir" in pergunta for pergunta in perguntas) == 1


# --- 1. três viradas numa sessão só -----------------------------------------------


def test_tres_viradas_com_investimento_na_web():
    random.seed(1)
    nome_save = _novo_jogo_na_web()
    _jogar_na_web()
    retratos, planos = [_elenco_no_disco(nome_save)], []

    for _ in range(VIRADAS):
        planos.append(_planejar(retratos[-1][JOGADOR]))
        assert client.get(TELA_DE_INVESTIMENTO, follow_redirects=False).status_code == 200
        _investir_na_web(planos[-1])
        _jogar_na_web()
        retratos.append(_elenco_no_disco(nome_save))

    _conferir_carreira(nome_save, retratos, planos)
    assert _valores(estado.obter_jogo().times_do_campeonato) == _valores(retratos[-1].values())


def test_tres_viradas_com_investimento_no_terminal(monkeypatch):
    random.seed(2)
    retratos, planos = [], []

    def etapa():
        retratos.append(_elenco_no_disco(_unico_save()))
        planos.append(_planejar(retratos[-1][JOGADOR]))
        return planos[-1]

    _usar_teclado(monkeypatch, ["1", str(JOGADOR)] + ["4"] * VIRADAS + ["5"], etapa)
    menu.novo_jogo(persistencia.carregar_equipes())

    nome_save = _unico_save()
    retratos.append(_elenco_no_disco(nome_save))
    _conferir_carreira(nome_save, retratos, planos)


# --- 2. a carreira passa de uma interface para a outra --------------------------------


@pytest.mark.parametrize("comeca_na_web", [True, False], ids=["comeca_na_web", "comeca_no_terminal"])
def test_carreira_troca_de_interface_e_recebe_uma_renda_por_virada(monkeypatch, comeca_na_web):
    """Quem confirma a virada numa interface joga a temporada na outra. Antes,
    a etapa é aberta e largada nas duas, sem mudar um byte do save."""
    random.seed(3)
    if comeca_na_web:
        nome_save = _novo_jogo_na_web()
        _jogar_na_web()
        estado.encerrar_jogo()
    else:
        nome_save = _novo_jogo_no_terminal(monkeypatch)
    retratos, planos = [_elenco_no_disco(nome_save)], []

    investe_na_web = not comeca_na_web
    for _ in range(VIRADAS):
        entre_temporadas = _arquivo_do_save(nome_save).read_bytes()
        _abrir_e_largar_a_etapa_na_web(nome_save)
        _abrir_e_largar_a_etapa_no_terminal(monkeypatch)
        _abrir_e_largar_a_etapa_na_web(nome_save)
        assert _arquivo_do_save(nome_save).read_bytes() == entre_temporadas

        planos.append(_planejar(retratos[-1][JOGADOR]))
        if investe_na_web:
            _carregar_na_web(nome_save)
            _investir_na_web(planos[-1])
        else:
            _usar_teclado(monkeypatch, ["1"], etapa=lambda: planos[-1], sair_do_jogo=True)
            _carregar_no_terminal()
            assert _no_disco(nome_save)["fase_parcial"] is not None  # saiu depois da ida

        # Fechar e voltar depois de confirmar: a etapa não existe mais.
        _carregar_na_web(nome_save)
        assert client.post(CONTINUAR, follow_redirects=False).status_code == 404
        if investe_na_web:
            estado.encerrar_jogo()
            _usar_teclado(monkeypatch, ["1", "5"])  # sem `etapa`: se ela abrir, falha
            _carregar_no_terminal()
        else:
            _jogar_na_web()
            estado.encerrar_jogo()
        retratos.append(_elenco_no_disco(nome_save))
        investe_na_web = not investe_na_web

    _conferir_carreira(nome_save, retratos, planos)
    assert persistencia.listar_saves() == [nome_save]


# --- 3. paridade ------------------------------------------------------------------------


@pytest.mark.parametrize("planejar", [_planejar, lambda time: Compra()], ids=["investe", "pula"])
def test_mesma_semente_e_compra_dao_a_mesma_virada_em_tres_temporadas(monkeypatch, capsys, planejar):
    """Do mesmo save, web e terminal gravam a virada que `virar_temporada` e
    o sorteio dão com a mesma semente, e mostram o mesmo resumo."""
    random.seed(4)
    nome_save = _novo_jogo_na_web()
    _jogar_na_web()

    def virada_no_disco():
        dados = _no_disco(nome_save)
        return dados["temporada"], [time.id for time in dados["classificados"]], _valores(dados["elenco"])

    for virada in range(VIRADAS):
        entre_temporadas = _arquivo_do_save(nome_save).read_bytes()
        semente = 100 + virada
        compra = planejar(_elenco_no_disco(nome_save)[JOGADOR])

        times = completar_elenco(_no_disco(nome_save)["elenco"], _elenco_base())
        random.seed(semente)
        virar_temporada(times, _por_id(times)[JOGADOR], compra)
        esperada = (2027 + virada, [time.id for time in sortear_classificados(times)], _valores(times))

        _carregar_na_web(nome_save)
        random.seed(semente)
        _investir_na_web(compra)
        assert virada_no_disco() == esperada
        resumo = client.get("/carreira").context["resumo_investimento"]
        estado.encerrar_jogo()

        _arquivo_do_save(nome_save).write_bytes(entre_temporadas)
        do_terminal = []
        # A tela é limpa logo depois da gravação da virada, antes dos jogos.
        monkeypatch.setattr(menu.os, "system", lambda comando: do_terminal.append(virada_no_disco()))
        _usar_teclado(monkeypatch, ["1"], etapa=lambda: compra, sair_do_jogo=True)
        capsys.readouterr()
        random.seed(semente)
        _carregar_no_terminal()
        assert do_terminal == [esperada]
        saida = capsys.readouterr().out
        for evolucao in [resumo["jogador"], *resumo["rivais"]]:
            assert menu._texto_da_evolucao(evolucao) in saida
        assert f"Gasto: R$ {resumo['jogador'].gasto:,} | Saldo: R$ {resumo['saldo']:,}" in saida

        _carregar_na_web(nome_save)
        _jogar_na_web()


# --- 4. save sem os rivais ----------------------------------------------------------------


def _tirar_do_save_quem_nao_joga(nome_save):
    """Regrava a carreira como antes do E-024: só o escolhido e os vivos.
    Devolve os times que ficaram, por id."""
    dados = _no_disco(nome_save)
    persistencia.salvar_jogo(
        nome_save, dados["campeonato"], dados["time_escolhido"], dados["temporada"], dados["classificados"],
        dados["historico"], dados["fases_da_temporada"], pesos=dados["pesos"],
    )
    return _por_id(_no_disco(nome_save)["elenco"])


def _virar_e_jogar(monkeypatch, nome_save, na_web, plano):
    """Carrega entre temporadas, investe e joga a temporada numa interface só."""
    if na_web:
        _carregar_na_web(nome_save)
        _investir_na_web(plano)
        _jogar_na_web()
        estado.encerrar_jogo()
    else:
        _usar_teclado(monkeypatch, ["1", "5"], etapa=lambda: plano)
        _carregar_no_terminal()


@pytest.mark.parametrize("abre_na_web", [True, False], ids=["abre_na_web", "abre_no_terminal"])
def test_save_so_com_o_time_do_jogador_completa_pela_base_e_mantem_a_evolucao(monkeypatch, abre_na_web):
    """Depois da primeira gravação o elenco base não conta mais: ele muda, a
    carreira segue na outra interface e as contas continuam fechando."""
    random.seed(5)
    nome_save = _novo_jogo_na_web()
    _jogar_na_web()
    estado.encerrar_jogo()
    salvos = _tirar_do_save_quem_nao_joga(nome_save)
    assert list(salvos) == [JOGADOR]
    antes = _por_id(_elenco_base()) | salvos

    for indice, na_web in enumerate((abre_na_web, not abre_na_web), start=1):
        plano = _planejar(antes[JOGADOR])
        _virar_e_jogar(monkeypatch, nome_save, na_web, plano)
        depois = _elenco_no_disco(nome_save)
        compras = _conferir_temporada(antes, depois, _no_disco(nome_save)["historico"][indice])
        assert compras[JOGADOR] == plano
        antes = depois
        _mudar_elenco_base(financas=1_000, fas=10, forca=1)


@pytest.mark.parametrize("abre_na_web", [True, False], ids=["abre_na_web", "abre_no_terminal"])
def test_save_do_meio_da_temporada_sem_os_eliminados_completa_pela_base(monkeypatch, abre_na_web):
    """Os eliminados nas oitavas voltam com os valores base, sem cota, e a
    virada seguinte (na outra interface) paga uma renda a cada time."""
    random.seed(6)
    nome_save = _novo_jogo_na_web()
    _decidir_fase_na_web()
    estado.encerrar_jogo()
    salvos = _tirar_do_save_quem_nao_joga(nome_save)
    assert len(salvos) in (8, 9)  # os vivos e, se caiu, o time do jogador
    ao_abrir = _por_id(_elenco_base()) | salvos

    if abre_na_web:
        _carregar_na_web(nome_save)
        _jogar_na_web()
        estado.encerrar_jogo()
    else:
        _usar_teclado(monkeypatch, ["1", "5"])
        _carregar_no_terminal()
    fim_de_2026 = _elenco_no_disco(nome_save)
    temporada = _no_disco(nome_save)["historico"][0]
    assert len(temporada["fases"]) == 4
    _conferir_temporada(ao_abrir, fim_de_2026, temporada, virada=False, fases=temporada["fases"][1:])

    plano = _planejar(fim_de_2026[JOGADOR])
    _virar_e_jogar(monkeypatch, nome_save, not abre_na_web, plano)
    compras = _conferir_temporada(fim_de_2026, _elenco_no_disco(nome_save), _no_disco(nome_save)["historico"][1])
    assert compras[JOGADOR] == plano
