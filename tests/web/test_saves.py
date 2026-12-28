import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import catalogo
import persistencia
import web.estado as estado
import web.rotas.saves as saves_rotas
from equipe import Equipe
from partida import Pesos
from web.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def equipes_e_saves_de_teste(tmp_path, monkeypatch):
    """Isola os testes de um `equipes.json` e de um diretório `saves/` de
    teste (nunca os reais do projeto), e reseta o "jogo em andamento" em
    memória entre os testes.
    """
    dados = {
        "Campeonato Teste": [
            {"id": 901, "nome": "Time A", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
            {"id": 902, "nome": "Time B", "financas": 1_000_000, "fas": 1_000, "titulos": 0, "forca": 50},
        ],
    }
    arquivo_equipes = tmp_path / "equipes.json"
    arquivo_equipes.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(persistencia, "ARQUIVO_EQUIPES", str(arquivo_equipes))
    monkeypatch.setattr(persistencia, "DIR_SAVES", str(tmp_path / "saves"))

    monkeypatch.setattr(estado, "_jogo_atual", None)
    yield


def _criar_save(
    nome,
    campeonato="Campeonato Teste",
    time_escolhido=None,
    temporada=2026,
    classificados="padrao",
    historico=None,
    fases_da_temporada=None,
):
    time_escolhido = time_escolhido or Equipe("Time A", id=901)
    if classificados == "padrao":
        classificados = [Equipe("Time A", id=901), Equipe("Time B", id=902)]
    persistencia.salvar_jogo(
        nome, campeonato, time_escolhido, temporada, classificados, historico, fases_da_temporada
    )


def test_tela_saves_sem_nenhuma_carreira_mostra_mensagem_vazia():
    resposta = client.get("/saves")

    assert resposta.status_code == 200
    assert "Nenhuma carreira salva" in resposta.text


def test_tela_saves_lista_os_dados_certos():
    _criar_save("1_01_01_2026", temporada=2027)

    resposta = client.get("/saves")

    assert resposta.status_code == 200
    assert "1_01_01_2026" in resposta.text
    assert "Time A" in resposta.text
    assert "Campeonato Teste" in resposta.text
    assert "2027" in resposta.text


def test_carregar_save_valido_redireciona_e_preenche_o_estado():
    _criar_save("1_01_01_2026", temporada=2027)

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"

    jogo = estado.obter_jogo()
    assert jogo is not None
    assert jogo.campeonato == "Campeonato Teste"
    assert jogo.time_escolhido.nome == "Time A"
    assert jogo.time_escolhido.id == 901
    assert jogo.temporada == 2027
    assert {str(time) for time in jogo.classificados} == {"Time A", "Time B"}
    assert jogo.historico == []


def test_carregar_save_leva_ao_dashboard_e_o_fluxo_da_fase_funciona():
    """Carregar abre o dashboard (`/carreira`, E-019); de lá, "Jogar próxima
    fase" (`GET /fase`) funciona normalmente — mesma asserção
    usada nos testes do ID-001 (com o time do jogador presente na fase, o
    fluxo redireciona para a partida de ida, E-023).
    """
    _criar_save("1_01_01_2026")
    carregar = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)
    assert carregar.headers["location"] == "/carreira"
    assert client.get("/carreira").status_code == 200

    resposta = client.get("/fase", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/fase/partida"


def test_carregar_save_com_classificados_none_sorteia_a_partir_do_elenco_base():
    _criar_save("1_01_01_2026", classificados=None)

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/carreira"
    jogo = estado.obter_jogo()
    assert jogo.classificados is not None
    assert {str(time) for time in jogo.classificados} == {"Time A", "Time B"}


def test_carregar_save_copia_o_historico_para_o_estado():
    historico = [{"temporada": 2026, "campeao": 901, "fases": []}]
    _criar_save("1_01_01_2026", temporada=2027, historico=historico)

    client.post("/saves/1_01_01_2026/carregar")

    jogo = estado.obter_jogo()
    assert jogo.historico == historico


def test_carregar_save_inexistente_retorna_404():
    resposta = client.post("/saves/save_fantasma/carregar")

    assert resposta.status_code == 404


def test_confirmar_exclusao_mostra_tela_de_confirmacao_sem_excluir():
    _criar_save("1_01_01_2026")

    resposta = client.get("/saves/1_01_01_2026/excluir")

    assert resposta.status_code == 200
    assert "certeza" in resposta.text.lower()
    assert "1_01_01_2026" in resposta.text
    assert "1_01_01_2026" in persistencia.listar_saves()


def test_confirmar_exclusao_de_save_inexistente_retorna_404():
    resposta = client.get("/saves/save_fantasma/excluir")

    assert resposta.status_code == 404


def test_excluir_save_existente_some_da_listagem_seguinte():
    _criar_save("1_01_01_2026")

    resposta = client.post("/saves/1_01_01_2026/excluir", follow_redirects=False)

    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/saves"
    assert "1_01_01_2026" not in persistencia.listar_saves()

    resposta_lista = client.get("/saves")
    assert "1_01_01_2026" not in resposta_lista.text


def test_excluir_save_inexistente_retorna_404():
    resposta = client.post("/saves/save_fantasma/excluir")

    assert resposta.status_code == 404


def test_tela_saves_mostra_um_escudo_por_carreira():
    _criar_save("1_01_01_2026")

    resposta = client.get("/saves")

    assert resposta.status_code == 200
    assert resposta.text.count('class="escudo"') == 1


def test_tela_saves_save_antigo_sem_cores_usa_cores_do_catalogo():
    """Retrato do time escolhido sem cores no save (`cores` NULL): o
    escudo busca as cores pelo id no catálogo do elenco padrão."""
    _criar_save("1_01_01_2026", time_escolhido=Equipe("São Paulo", id=1))

    resposta = client.get("/saves")

    assert resposta.status_code == 200
    assert resposta.text.count('class="escudo"') == 1
    assert "#E30613" in resposta.text


def test_tela_saves_mostra_nome_do_catalogo_do_adm():
    """O save guarda o retrato antigo ("São Paulo"), mas a tela resolve o
    nome pelo id no catálogo editado pelo adm."""
    catalogo.salvar_time_no_catalogo(1, "Nome Adm", ["#FF0000"])
    _criar_save("1_01_01_2026", time_escolhido=Equipe("São Paulo", id=1))
    _criar_save("2_01_01_2026")

    resposta = client.get("/saves")

    assert resposta.status_code == 200
    assert "Nome Adm" in resposta.text
    assert "São Paulo" not in resposta.text
    assert "Time A" in resposta.text


def _bytes_do_save(nome):
    return Path(persistencia._caminho_save(nome)).read_bytes()


def test_carregar_save_guarda_o_nome_do_save_no_estado():
    _criar_save("1_01_01_2026")

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().nome_save == "1_01_01_2026"


def test_carregar_save_no_meio_da_temporada_nao_grava_nada():
    """Com `classificados` já preenchidos, carregar não regrava o arquivo
    nem cria outro (paridade com `menu.carregar_jogo`)."""
    _criar_save("1_01_01_2026", temporada=2027)
    antes = _bytes_do_save("1_01_01_2026")
    arquivos_antes = sorted(os.listdir(persistencia.DIR_SAVES))

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    assert _bytes_do_save("1_01_01_2026") == antes
    assert sorted(os.listdir(persistencia.DIR_SAVES)) == arquivos_antes
    assert persistencia.listar_saves() == ["1_01_01_2026"]


def test_carregar_save_com_classificados_none_sem_historico_grava_o_sorteio_no_mesmo_arquivo():
    _criar_save("1_01_01_2026", classificados=None)
    arquivos_antes = sorted(os.listdir(persistencia.DIR_SAVES))

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    jogo = estado.obter_jogo()
    salvo = persistencia.carregar_jogo_salvo("1_01_01_2026")
    assert salvo["classificados"] is not None
    assert [time.id for time in salvo["classificados"]] == [time.id for time in jogo.classificados]
    assert salvo["temporada"] == 2026
    assert salvo["historico"] == []
    assert salvo["time_escolhido"].id == 901
    assert sorted(os.listdir(persistencia.DIR_SAVES)) == arquivos_antes
    assert persistencia.listar_saves() == ["1_01_01_2026"]


def test_carregar_save_com_classificados_none_preserva_a_ordem_do_sorteio(monkeypatch):
    """A ordem gravada é exatamente a do estado — força um sorteio que
    inverte a ordem do elenco para não depender da sorte."""
    monkeypatch.setattr(saves_rotas, "sortear_classificados", lambda times: list(reversed(times)))
    _criar_save("1_01_01_2026", classificados=None)

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    salvo = persistencia.carregar_jogo_salvo("1_01_01_2026")
    assert [time.id for time in estado.obter_jogo().classificados] == [902, 901]
    assert [time.id for time in salvo["classificados"]] == [902, 901]


def test_carregar_save_none_com_elenco_insuficiente_da_400_e_nao_grava():
    """Sem times suficientes para sortear, o carregar falha antes de gravar:
    o arquivo continua igual e nenhum jogo fica em andamento."""
    _criar_save("1_01_01_2026", campeonato="Campeonato Vazio", classificados=None)
    antes = _bytes_do_save("1_01_01_2026")
    arquivos_antes = sorted(os.listdir(persistencia.DIR_SAVES))

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 400
    assert _bytes_do_save("1_01_01_2026") == antes
    assert sorted(os.listdir(persistencia.DIR_SAVES)) == arquivos_antes
    assert estado.obter_jogo() is None


def test_carregar_save_inexistente_nao_cria_arquivo():
    _criar_save("1_01_01_2026")
    arquivos_antes = sorted(os.listdir(persistencia.DIR_SAVES))

    resposta = client.post("/saves/9_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 404
    assert sorted(os.listdir(persistencia.DIR_SAVES)) == arquivos_antes
    assert estado.obter_jogo() is None


# --- E-019-T6: sem a mensagem do antigo "Salvar e sair" ---


@pytest.mark.parametrize("url", ["/saves", "/saves?salvo=1"])
def test_tela_saves_nao_mostra_progresso_salvo(url):
    _criar_save("1_01_01_2026")

    resposta = client.get(url)

    assert resposta.status_code == 200
    assert "Progresso salvo!" not in resposta.text
    assert "1_01_01_2026" in resposta.text


# --- B-020: o time do jogador é um objeto só depois de carregar ---


def _jogar_ate_o_campeao(jogo):
    """Joga (ida, volta e, no empate, pênaltis no canto 1) e segue até a
    temporada ter campeão."""
    while jogo.campeao is None:
        resposta = client.get("/fase", follow_redirects=False)
        while resposta.status_code == 303:
            if resposta.headers["location"] == "/fase/partida":
                assert client.post("/fase/partida/jogar", follow_redirects=False).status_code == 303
            else:
                assert resposta.headers["location"] == "/fase/penaltis"
                client.get("/fase/penaltis")
                while True:
                    cobranca = client.post("/fase/penaltis", data={"canto": "1"}, follow_redirects=False)
                    assert cobranca.status_code == 303
                    if cobranca.headers["location"] == "/fase":
                        break
            resposta = client.get("/fase", follow_redirects=False)
        seguir = client.post("/fase/seguir", follow_redirects=False)
        assert seguir.status_code == 303


def _esta_na_lista(objeto, lista):
    return any(item is objeto for item in lista)


def test_carregar_no_meio_da_temporada_ficha_soma_o_titulo_do_jogador():
    bicampeao = Equipe("Time A", id=901, titulos=2)
    _criar_save("1_01_01_2026", time_escolhido=bicampeao, classificados=[bicampeao, Equipe("Time B", id=902)])

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)
    jogo = estado.obter_jogo()

    assert _esta_na_lista(jogo.time_escolhido, jogo.classificados)

    _jogar_ate_o_campeao(jogo)
    esperado = 2 + (1 if jogo.campeao.id == 901 else 0)

    html = client.get("/carreira").text
    assert f"<dt>Títulos</dt><dd>{esperado}</dd>" in html


def test_carregar_entre_temporadas_sorteia_com_o_proprio_time_escolhido():
    _criar_save("1_01_01_2026", time_escolhido=Equipe("Time A", id=901, titulos=2), classificados=None)

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)
    jogo = estado.obter_jogo()

    assert jogo.time_escolhido.titulos == 2
    assert _esta_na_lista(jogo.time_escolhido, jogo.classificados)
    assert _esta_na_lista(jogo.time_escolhido, jogo.times_do_campeonato)

    _jogar_ate_o_campeao(jogo)
    esperado = 2 + (1 if jogo.campeao.id == 901 else 0)
    assert jogo.time_escolhido.titulos == esperado

    resposta = client.post("/campeao/continuar", follow_redirects=False)

    assert resposta.status_code == 303
    assert _esta_na_lista(jogo.time_escolhido, jogo.classificados)
    assert _esta_na_lista(jogo.time_escolhido, jogo.times_do_campeonato)
    assert f"<dt>Títulos</dt><dd>{esperado}</dd>" in client.get("/carreira").text


# --- E-014-T5: fases da temporada em andamento ---------------------------------

FASES_EM_ANDAMENTO = [
    {"nome_fase": "Semifinal - Campeonato Teste", "confrontos": [[901, 903, 901, 2, 1], [902, 904, 902, 1, 0]]},
]


def test_carregar_save_no_meio_da_temporada_devolve_as_fases_do_save():
    _criar_save("1_01_01_2026", fases_da_temporada=FASES_EM_ANDAMENTO)

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.status_code == 303
    assert estado.obter_jogo().fases_da_temporada == FASES_EM_ANDAMENTO


def test_carregar_save_no_meio_com_fases_nao_grava_nada():
    _criar_save("1_01_01_2026", fases_da_temporada=FASES_EM_ANDAMENTO)
    antes = _bytes_do_save("1_01_01_2026")

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert _bytes_do_save("1_01_01_2026") == antes


def test_carregar_save_antigo_sem_fases_comeca_com_lista_vazia():
    _criar_save("1_01_01_2026")

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().fases_da_temporada == []


def test_carregar_save_entre_temporadas_comeca_sem_fases_e_grava_vazio():
    _criar_save("1_01_01_2026", temporada=2027, classificados=None)

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().fases_da_temporada == []
    assert persistencia.carregar_jogo_salvo("1_01_01_2026")["fases_da_temporada"] == []


# --- E-022-T12: carreiras salvas em cards ---


def test_t12_lista_de_saves_em_cards_com_excluir_de_perigo():
    _criar_save("1_01_01_2026", temporada=2027)

    texto = client.get("/saves").text

    assert 'class="cabecalho-tela"' in texto
    assert texto.count('class="card card-save"') == 1
    assert '<span class="chip">Campeonato Teste</span>' in texto
    assert '<span class="chip chip-acido">Temporada 2027</span>' in texto
    assert 'class="save-arquivo"' in texto
    assert re.search(
        r'<a href="[^"]*/saves/1_01_01_2026/excluir" class="botao botao-perigo botao-pequeno"[^>]*>Excluir</a>',
        texto,
    )
    assert '<form method="post" action="http://testserver/saves/1_01_01_2026/carregar">' in texto
    assert re.search(r'<button type="submit" class="botao"[^>]*>Continuar</button>', texto)
    assert "<table" not in texto


def test_t12_um_card_por_carreira():
    _criar_save("1_01_01_2026")
    _criar_save("2_01_01_2026")

    texto = client.get("/saves").text

    assert texto.count('class="card card-save"') == 2
    assert texto.count('class="escudo"') == 2


def test_t12_lista_vazia_em_card_com_link_para_novo_jogo():
    texto = client.get("/saves").text

    assert 'class="card card-estreito saves-vazio"' in texto
    assert "Nenhuma carreira salva" in texto
    assert re.search(r'<a class="botao" href="[^"]*/novo-jogo">Novo jogo</a>', texto)
    assert "card-save" not in texto


def test_t12_confirmacao_de_exclusao_em_card_de_erro():
    _criar_save("1_01_01_2026")

    texto = client.get("/saves/1_01_01_2026/excluir").text

    assert 'class="card card-estreito card-erro' in texto
    assert '<form method="post" action="http://testserver/saves/1_01_01_2026/excluir">' in texto
    assert '<button type="submit" class="botao botao-perigo">Confirmar exclusão</button>' in texto
    assert re.search(r'<a class="botao botao-secundario" href="[^"]*/saves">Cancelar</a>', texto)


# --- E-023-T9: pesos da partida ao carregar -----------------------------------

PESOS_DA_CARREIRA = Pesos(forca=8, financas=0, torcida=3, mando=10)


def _criar_save_com_pesos(nome, classificados="padrao", pesos=PESOS_DA_CARREIRA):
    time_escolhido = Equipe("Time A", id=901)
    if classificados == "padrao":
        classificados = [time_escolhido, Equipe("Time B", id=902)]
    persistencia.salvar_jogo(nome, "Campeonato Teste", time_escolhido, 2026, classificados, pesos=pesos)


def test_t9_carregar_save_no_meio_mantem_os_pesos():
    _criar_save_com_pesos("1_01_01_2026")

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().pesos == PESOS_DA_CARREIRA


def test_t9_carregar_save_entre_temporadas_regrava_os_mesmos_pesos():
    _criar_save_com_pesos("1_01_01_2026", classificados=None)

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().pesos == PESOS_DA_CARREIRA
    assert persistencia.carregar_jogo_salvo("1_01_01_2026")["pesos"] == PESOS_DA_CARREIRA


def test_t9_carregar_save_sem_pesos_usa_o_padrao():
    _criar_save("1_01_01_2026")

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert estado.obter_jogo().pesos == Pesos()


# --- E-024-T6: elenco no save e temporada encerrada ao carregar -----------------

FASE_FINAL_2026 = {"nome_fase": "Final - Campeonato Teste", "confrontos": [[901, 902, 902, 3, 4]]}
HISTORICO_2026 = [{"temporada": 2026, "campeao": 902, "fases": [FASE_FINAL_2026]}]


def _criar_save_entre_temporadas(nome="1_01_01_2026", historico=HISTORICO_2026, elenco=None):
    persistencia.salvar_jogo(
        nome, "Campeonato Teste", Equipe("Time A", id=901, financas=3_000_000), 2027, None, historico,
        pesos=PESOS_DA_CARREIRA, elenco=elenco,
    )


def test_t6_carregar_entre_temporadas_volta_para_a_temporada_encerrada_sem_gravar():
    _criar_save_entre_temporadas(elenco=[Equipe("Time B", id=902, financas=7_000_000, titulos=1)])
    antes = _bytes_do_save("1_01_01_2026")

    resposta = client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert resposta.headers["location"] == "/carreira"
    jogo = estado.obter_jogo()
    assert jogo.temporada == 2026
    assert jogo.fases_da_temporada == [FASE_FINAL_2026]
    assert jogo.fase_atual is None
    assert jogo.ultimo_retrato == (2027, None, [], None)
    assert (jogo.campeao.id, jogo.campeao.financas, jogo.campeao.titulos) == (902, 7_000_000, 1)
    assert _esta_na_lista(jogo.campeao, jogo.times_do_campeonato)
    assert "Temporada 2026 encerrada." in client.get("/carreira").text
    assert client.get("/campeao").status_code == 200
    assert client.get("/fase", follow_redirects=False).headers["location"] == "/campeao"
    assert _bytes_do_save("1_01_01_2026") == antes


def test_t6_trocar_os_pesos_na_temporada_encerrada_regrava_entre_temporadas():
    _criar_save_entre_temporadas(elenco=[Equipe("Time B", id=902, financas=7_000_000, titulos=1)])
    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)
    novos = {"peso_forca": "1", "peso_financas": "2", "peso_torcida": "3", "peso_mando": "4"}

    assert client.post("/carreira/configuracoes", data=novos, follow_redirects=False).status_code == 303

    dados = persistencia.carregar_jogo_salvo("1_01_01_2026")
    assert (dados["temporada"], dados["classificados"], dados["fases_da_temporada"]) == (2027, None, [])
    assert dados["historico"] == HISTORICO_2026
    assert dados["pesos"] == Pesos(forca=1, financas=2, torcida=3, mando=4)
    assert {time.id: time.financas for time in dados["elenco"]} == {901: 3_000_000, 902: 7_000_000}


def test_t6_continuar_depois_de_carregar_comeca_a_temporada_do_save():
    _criar_save_entre_temporadas()
    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    assert client.post("/campeao/continuar", follow_redirects=False).status_code == 303

    dados = persistencia.carregar_jogo_salvo("1_01_01_2026")
    assert dados["temporada"] == 2027
    assert sorted(time.id for time in dados["classificados"]) == [901, 902]
    assert dados["historico"] == HISTORICO_2026


def test_t6_campeao_fora_do_elenco_sorteia_e_grava():
    historico = [{"temporada": 2026, "campeao": 999, "fases": []}]
    _criar_save_entre_temporadas(historico=historico)

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    jogo = estado.obter_jogo()
    assert jogo.campeao is None
    assert jogo.temporada == 2027
    salvo = persistencia.carregar_jogo_salvo("1_01_01_2026")
    assert [time.id for time in salvo["classificados"]] == [time.id for time in jogo.classificados]


def test_t6_carregar_no_meio_usa_os_mesmos_objetos_do_elenco_com_a_evolucao():
    time_a = Equipe("Time A", id=901, financas=2_000_000)
    eliminado = Equipe("Time B", id=902, financas=5_000_000, forca=77)
    persistencia.salvar_jogo(
        "1_01_01_2026", "Campeonato Teste", time_a, 2026, [time_a], elenco=[time_a, eliminado]
    )

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)

    jogo = estado.obter_jogo()
    assert [time.id for time in jogo.times_do_campeonato] == [901, 902]
    assert (jogo.times_do_campeonato[1].financas, jogo.times_do_campeonato[1].forca) == (5_000_000, 77)
    assert jogo.classificados[0] is jogo.times_do_campeonato[0] is jogo.time_escolhido


def test_t6_save_antigo_sem_o_rival_completa_pela_base_e_passa_a_salva_lo():
    time_a = Equipe("Time A", id=901)
    persistencia.salvar_jogo("1_01_01_2026", "Campeonato Teste", time_a, 2026, [time_a])
    assert len(persistencia.carregar_jogo_salvo("1_01_01_2026")["elenco"]) == 1

    client.post("/saves/1_01_01_2026/carregar", follow_redirects=False)
    rival = estado.obter_jogo().times_do_campeonato[1]
    assert (rival.id, rival.financas) == (902, 1_000_000)
    client.post("/carreira/configuracoes", data={"peso_forca": "1"}, follow_redirects=False)

    elenco = persistencia.carregar_jogo_salvo("1_01_01_2026")["elenco"]
    assert {time.id: time.financas for time in elenco}[902] == 1_000_000
