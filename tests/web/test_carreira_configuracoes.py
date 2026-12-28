"""E-023-T12: configurações da carreira na web (`/carreira/configuracoes`).

O GET mostra os pesos atuais e não muda nada; o POST válido troca os pesos
e regrava o mesmo retrato da última gravação (ou o pendente, com save
travado), PRG para `/carreira`; o POST inválido volta 400 com `.erros` sem
mudar nada. `DIR_SAVES` fica em `tmp_path` (fixture `saves_isolados` do
`tests/conftest.py`).
"""

import json
import re

import pytest
from fastapi.testclient import TestClient

import persistencia
import web.estado as estado
from equipe import Equipe
from partida import Pesos
from web.main import app

client = TestClient(app)

SALVAR_REAL = persistencia.salvar_jogo
IDS_COPA = [905, 906, 907, 908]
VALORES_NOVOS = {"peso_forca": "8", "peso_financas": "0", "peso_torcida": "10", "peso_mando": "3"}
PESOS_NOVOS = Pesos(forca=8, financas=0, torcida=10, mando=3)


@pytest.fixture(autouse=True)
def equipes_de_teste(tmp_path, monkeypatch):
    """`equipes.json` de teste ("Copa Teste" com 4 times) e nenhum jogo em
    memória."""
    dados = {
        "Copa Teste": [
            {"id": id_time, "nome": f"Copa {letra}", "financas": 1_000_000, "fas": 100_000, "titulos": 0, "forca": 50}
            for id_time, letra in zip(IDS_COPA, "EFGH")
        ],
    }
    arquivo = tmp_path / "equipes.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo))
    monkeypatch.setattr(estado, "_jogo_atual", None)
    yield


class SalvarTravado:
    """Falso de `persistencia.salvar_jogo`: sempre levanta `SaveTravado`."""

    def __init__(self):
        self.tentativas = 0

    def __call__(self, *args, **kwargs):
        self.tentativas += 1
        raise persistencia.SaveTravado(persistencia.MENSAGEM_SAVE_TRAVADO)


def _novo_jogo(pesos=None):
    """Novo jogo pela web (grava o save), sem seguir o 303 para `/fase`."""
    dados = {"campeonato": "Copa Teste", "time": str(IDS_COPA[0]), **(pesos or {})}
    resposta = client.post("/novo-jogo/time", data=dados, follow_redirects=False)
    assert resposta.status_code == 303
    return estado.obter_jogo()


def _ids(times):
    return None if times is None else [time.id for time in times]


def _retrato_do_save(nome_save):
    dados = persistencia.carregar_jogo_salvo(nome_save)
    return dados["temporada"], _ids(dados["classificados"]), dados["fases_da_temporada"]


# --- GET ------------------------------------------------------------------


def test_get_sem_jogo_responde_404():
    assert client.get("/carreira/configuracoes").status_code == 404


def test_get_mostra_os_pesos_atuais():
    _novo_jogo({"peso_forca": "7", "peso_financas": "2", "peso_torcida": "0", "peso_mando": "10"})

    resposta = client.get("/carreira/configuracoes")

    assert resposta.status_code == 200
    html = resposta.text
    assert 'name="peso_forca" min="0" max="10" step="1" value="7"' in html
    assert 'name="peso_financas" min="0" max="10" step="1" value="2"' in html
    assert 'name="peso_torcida" min="0" max="10" step="1" value="0"' in html
    assert 'name="peso_mando" min="0" max="10" step="1" value="10"' in html
    assert "a partir da próxima partida" in html
    assert 'class="card card-estreito configuracoes-carreira pesos-partida"' in html
    assert "<legend>Pesos da partida</legend>" in html
    assert 'aria-invalid' not in html


def test_get_tem_titulo_descritivo_com_o_time():
    _novo_jogo()

    html = client.get("/carreira/configuracoes").text

    assert '<p class="rotulo">Carreira</p>' in html
    assert re.search(r'<h1><span class="time"><svg[^>]*>.*?</svg>Configurações de Copa E</span></h1>', html, re.S)


def test_get_nao_muda_estado_nem_grava(monkeypatch):
    jogo = _novo_jogo()
    chamadas = []
    monkeypatch.setattr(persistencia, "salvar_jogo", lambda *a, **k: chamadas.append(a))

    client.get("/carreira/configuracoes")

    assert chamadas == []
    assert jogo.pesos == Pesos()


def test_dashboard_tem_link_para_as_configuracoes():
    _novo_jogo()

    html = client.get("/carreira").text

    assert '/carreira/configuracoes">Configurações da carreira</a>' in html
    assert "Configurações da carreira" in html


# --- POST válido ------------------------------------------------------------


def test_post_sem_jogo_responde_404():
    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 404


def test_post_valido_troca_os_pesos_e_regrava_o_mesmo_retrato():
    jogo = _novo_jogo()
    # Monta a fase (GET /fase): a memória muda, o retrato gravado não.
    client.get("/fase")
    retrato_antes = _retrato_do_save(jogo.nome_save)

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    assert jogo.pesos == PESOS_NOVOS
    dados = persistencia.carregar_jogo_salvo(jogo.nome_save)
    assert dados["pesos"] == PESOS_NOVOS
    assert _retrato_do_save(jogo.nome_save) == retrato_antes
    assert dados["time_escolhido"].id == IDS_COPA[0]


def test_post_valido_com_retrato_de_fase_fechada(monkeypatch):
    """O retrato regravado é o `ultimo_retrato`, não a memória atual."""
    jogo = _novo_jogo()
    fases = [{"nome_fase": "X", "confrontos": []}]
    estado.salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados[:2], fases)
    retrato_antes = _retrato_do_save(jogo.nome_save)
    assert retrato_antes[1] == _ids(jogo.classificados[:2])

    client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert _retrato_do_save(jogo.nome_save) == retrato_antes
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == PESOS_NOVOS


def test_post_em_branco_volta_ao_padrao():
    jogo = _novo_jogo({"peso_forca": "9"})

    resposta = client.post("/carreira/configuracoes", data={"peso_forca": " "}, follow_redirects=False)

    assert resposta.status_code == 303
    assert jogo.pesos == Pesos()
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == Pesos()


def test_post_sem_nome_save_so_troca_em_memoria(monkeypatch):
    jogo = _novo_jogo()
    jogo.nome_save = None
    chamadas = []
    monkeypatch.setattr(persistencia, "salvar_jogo", lambda *a, **k: chamadas.append(a))

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert jogo.pesos == PESOS_NOVOS
    assert chamadas == []


# --- POST inválido ----------------------------------------------------------


@pytest.mark.parametrize("valor", ["11", "-1", "abc", "5.5", "²"])
def test_post_invalido_responde_400_e_nada_muda(valor, monkeypatch):
    jogo = _novo_jogo()
    retrato_antes = _retrato_do_save(jogo.nome_save)
    chamadas = []
    monkeypatch.setattr(persistencia, "salvar_jogo", lambda *a, **k: chamadas.append(a))

    resposta = client.post(
        "/carreira/configuracoes", data={**VALORES_NOVOS, "peso_torcida": valor}, follow_redirects=False
    )

    assert resposta.status_code == 400
    html = resposta.text
    assert 'class="erros"' in html
    assert "Torcida: digite um número inteiro entre 0 e 10." in html
    assert 'name="peso_torcida" min="0" max="10" step="1" value="' in html
    assert 'aria-invalid="true"' in html
    assert "card-erro" in html
    assert chamadas == []
    assert jogo.pesos == Pesos()
    monkeypatch.setattr(persistencia, "salvar_jogo", SALVAR_REAL)
    assert _retrato_do_save(jogo.nome_save) == retrato_antes
    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == Pesos()


# --- save travado -------------------------------------------------------------


def test_post_com_save_travado_mostra_o_aviso_sem_500(monkeypatch):
    jogo = _novo_jogo()
    retrato = jogo.ultimo_retrato
    travado = SalvarTravado()
    monkeypatch.setattr(persistencia, "salvar_jogo", travado)

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert travado.tentativas == 1
    assert jogo.pesos == PESOS_NOVOS
    assert jogo.save_pendente == retrato
    html = client.get("/carreira").text
    assert persistencia.MENSAGEM_SAVE_TRAVADO in html


def test_post_com_pendente_regrava_o_pendente_com_os_pesos_novos(monkeypatch):
    jogo = _novo_jogo()
    travado = SalvarTravado()
    monkeypatch.setattr(persistencia, "salvar_jogo", travado)
    pendente_classificados = jogo.classificados[:2]
    estado.salvar_jogo_em_andamento(jogo, jogo.temporada, pendente_classificados, [])
    assert jogo.save_pendente is not None
    monkeypatch.setattr(persistencia, "salvar_jogo", SALVAR_REAL)

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert jogo.save_pendente is None
    dados = persistencia.carregar_jogo_salvo(jogo.nome_save)
    assert dados["pesos"] == PESOS_NOVOS
    assert _ids(dados["classificados"]) == _ids(pendente_classificados)
    assert persistencia.MENSAGEM_SAVE_TRAVADO not in client.get("/carreira").text


# --- carreira carregada -------------------------------------------------------


def test_post_apos_carregar_save_no_meio_da_temporada_grava_os_pesos():
    """Carregar no meio da temporada não grava (E-018), então não há
    `ultimo_retrato`; mesmo assim o save relido precisa ter os pesos novos
    e o mesmo retrato de antes (critério de aceite da T12)."""
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    retrato_antes = _retrato_do_save(nome_save)
    estado._jogo_atual = None

    resposta = client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    assert resposta.status_code == 303

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert estado.obter_jogo().pesos == PESOS_NOVOS
    assert persistencia.carregar_jogo_salvo(nome_save)["pesos"] == PESOS_NOVOS
    assert _retrato_do_save(nome_save) == retrato_antes


def test_carregar_no_meio_da_temporada_nao_grava_nada(monkeypatch):
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    estado._jogo_atual = None
    chamadas = []
    monkeypatch.setattr(persistencia, "salvar_jogo", lambda *a, **k: chamadas.append(a))

    resposta = client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    assert chamadas == []
    assert estado.obter_jogo().ultimo_retrato is not None


def test_post_apos_carregar_com_fases_fechadas_mantem_as_fases():
    """Save com fases já fechadas da temporada: o retrato regravado após
    carregar mantém classificados e fases iguais."""
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    fases = [{"nome_fase": "X", "confrontos": []}]
    estado.salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados[:2], fases)
    retrato_antes = _retrato_do_save(nome_save)
    assert retrato_antes[2] == fases
    estado._jogo_atual = None

    client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert _retrato_do_save(nome_save) == retrato_antes
    assert persistencia.carregar_jogo_salvo(nome_save)["pesos"] == PESOS_NOVOS


def test_post_apos_carregar_entre_temporadas_regrava_o_sorteio():
    """Save entre temporadas (classificados None): carregar sorteia e grava;
    o POST regrava esse sorteio com os pesos novos."""
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    estado.salvar_jogo_em_andamento(jogo, jogo.temporada + 1, None)
    assert _retrato_do_save(nome_save)[1] is None
    estado._jogo_atual = None

    client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    retrato_sorteado = _retrato_do_save(nome_save)
    assert retrato_sorteado[1] is not None
    assert sorted(retrato_sorteado[1]) == sorted(IDS_COPA)
    assert retrato_sorteado[2] == []

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert _retrato_do_save(nome_save) == retrato_sorteado
    assert _ids(estado.obter_jogo().classificados) == retrato_sorteado[1]
    assert persistencia.carregar_jogo_salvo(nome_save)["pesos"] == PESOS_NOVOS


def test_post_apos_carregar_entre_temporadas_com_save_travado(monkeypatch):
    """Carregar entre temporadas com o save travado deixa o sorteio pendente;
    o POST (ainda travado) mantém o mesmo sorteio pendente, sem 500;
    destravado, o POST seguinte grava o sorteio com os pesos novos."""
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    estado.salvar_jogo_em_andamento(jogo, jogo.temporada + 1, None)
    estado._jogo_atual = None
    travado = SalvarTravado()
    monkeypatch.setattr(persistencia, "salvar_jogo", travado)

    resposta = client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    assert resposta.status_code == 303
    jogo = estado.obter_jogo()
    assert jogo.save_pendente is not None
    sorteio = _ids(jogo.save_pendente[1])
    assert sorteio is not None

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)
    assert resposta.status_code == 303
    assert travado.tentativas == 2
    assert _ids(jogo.save_pendente[1]) == sorteio
    assert persistencia.MENSAGEM_SAVE_TRAVADO in client.get("/carreira").text

    monkeypatch.setattr(persistencia, "salvar_jogo", SALVAR_REAL)
    client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)
    assert jogo.save_pendente is None
    dados = persistencia.carregar_jogo_salvo(nome_save)
    assert dados["pesos"] == PESOS_NOVOS
    assert _ids(dados["classificados"]) == sorteio


def test_post_apos_carregar_no_meio_com_save_travado_sem_500(monkeypatch):
    jogo = _novo_jogo()
    nome_save = jogo.nome_save
    retrato_antes = _retrato_do_save(nome_save)
    estado._jogo_atual = None
    client.post(f"/saves/{nome_save}/carregar", follow_redirects=False)
    travado = SalvarTravado()
    monkeypatch.setattr(persistencia, "salvar_jogo", travado)

    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)

    assert resposta.status_code == 303
    assert travado.tentativas == 1
    jogo = estado.obter_jogo()
    pendente = jogo.save_pendente
    assert pendente is not None
    assert (pendente[0], _ids(pendente[1]), pendente[2]) == retrato_antes
    assert persistencia.MENSAGEM_SAVE_TRAVADO in client.get("/carreira").text


# --- prêmio dos rivais não vai em dobro (B-025) --------------------------------


def _valores(times):
    """`{id: (financas, fas)}` de cada time."""
    return {time.id: (time.financas, time.fas) for time in times}


def _valores_do_save(nome_save):
    return _valores(persistencia.carregar_jogo_salvo(nome_save)["classificados"])


def _carregar(nome_save):
    estado._jogo_atual = None
    assert client.post(f"/saves/{nome_save}/carregar", follow_redirects=False).status_code == 303
    return estado.obter_jogo()


def _trocar_pesos():
    resposta = client.post("/carreira/configuracoes", data=VALORES_NOVOS, follow_redirects=False)
    assert resposta.status_code == 303


def _com_um_premio(jogo, valores_antes):
    """Valores esperados com a fase montada: `valores_antes` mais UM
    resultado para cada bot do único confronto já decidido."""
    ((time_a, time_b, vencedor, *_),) = jogo.fase_atual["confrontos"]
    perdedor = time_b if vencedor == time_a else time_a
    esperado = dict(valores_antes)
    financas, fas = esperado[vencedor.id]
    esperado[vencedor.id] = (financas + Equipe.PREMIO_VITORIA, fas + Equipe.FAS_POR_VITORIA)
    financas, fas = esperado[perdedor.id]
    esperado[perdedor.id] = (financas, fas - Equipe.FAS_PERDIDOS_NA_ELIMINACAO)
    return esperado


@pytest.mark.parametrize("carregado", [False, True], ids=["jogo_novo", "save_carregado"])
def test_trocar_pesos_com_a_fase_montada_nao_grava_o_premio_dos_bots(carregado):
    jogo = _novo_jogo()
    if carregado:
        jogo = _carregar(jogo.nome_save)
    antes = _valores(jogo.classificados)
    client.get("/fase")
    assert _valores(jogo.classificados) == _com_um_premio(jogo, antes)

    _trocar_pesos()

    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["pesos"] == PESOS_NOVOS
    assert _valores_do_save(jogo.nome_save) == antes


@pytest.mark.parametrize("carregado", [False, True], ids=["jogo_novo", "save_carregado"])
def test_trocar_pesos_e_recarregar_da_um_premio_so_aos_bots(carregado):
    jogo = _novo_jogo()
    if carregado:
        jogo = _carregar(jogo.nome_save)
    antes = _valores(jogo.classificados)
    client.get("/fase")
    _trocar_pesos()

    jogo = _carregar(jogo.nome_save)
    client.get("/fase")

    assert _valores(jogo.classificados) == _com_um_premio(jogo, antes)


def test_trocar_pesos_depois_da_ida_mantem_a_fase_parcial_e_um_premio_so():
    jogo = _novo_jogo()
    antes = _valores(jogo.classificados)
    client.get("/fase")
    esperado = _com_um_premio(jogo, antes)
    assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 303
    fase_parcial = persistencia.carregar_jogo_salvo(jogo.nome_save)["fase_parcial"]
    assert fase_parcial is not None

    _trocar_pesos()

    assert persistencia.carregar_jogo_salvo(jogo.nome_save)["fase_parcial"] == fase_parcial
    assert _valores_do_save(jogo.nome_save) == esperado

    jogo = _carregar(jogo.nome_save)
    client.get("/fase")

    assert _valores(jogo.classificados) == esperado


def test_trocar_pesos_nao_troca_os_objetos_da_memoria():
    jogo = _novo_jogo()
    client.get("/fase")

    _trocar_pesos()

    do_roster = {time.id: time for time in jogo.times_do_campeonato}
    assert all(time is do_roster[time.id] for time in jogo.classificados)
    assert jogo.time_escolhido is do_roster[IDS_COPA[0]]
