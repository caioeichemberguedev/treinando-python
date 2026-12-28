import json
import random

import pytest

import campeonato
from campeonato import (
    adversario_na_proxima_fase,
    agregado_do_confronto,
    completar_elenco,
    confronto_ida_e_volta,
    decidir_mando,
    eh_fase_final,
    exibir_rodada,
    gerar_rodadas,
    montar_classificacao,
    montar_confrontos_fase,
    montar_fase_parcial,
    numero_da_fase,
    registro_da_fase,
    retomar_fase_parcial,
    simular_confronto,
    sortear_classificados,
    total_de_fases,
    unificar_time_escolhido,
)
from equipe import Equipe
from partida import Partida, Pesos


def test_sortear_classificados_retorna_os_mesmos_times():
    """O sorteio só reordena os times recebidos — não perde nem inventa
    nenhum.
    """
    times = [Equipe("A"), Equipe("B"), Equipe("C"), Equipe("D")]

    classificados = sortear_classificados(times)

    assert sorted(str(time) for time in classificados) == ["A", "B", "C", "D"]


def test_sortear_classificados_nao_altera_lista_original():
    """A função devolve uma cópia embaralhada — a lista recebida continua na
    ordem original.
    """
    times = [Equipe("A"), Equipe("B"), Equipe("C"), Equipe("D")]
    original = list(times)

    sortear_classificados(times)

    assert times == original


def test_montar_confrontos_fase_sem_time_escolhido_resolve_tudo():
    """Fase sem o time do jogador: todos os confrontos voltam resolvidos e
    não há confronto pendente.
    """
    classificados = [Equipe("A"), Equipe("B"), Equipe("C"), Equipe("D")]

    nome_fase, confrontos_resolvidos, confronto_pendente, proximos_parciais = (
        montar_confrontos_fase(classificados, time_escolhido=None, campeonato="Liga X")
    )

    assert nome_fase == "Semifinal - Liga X"
    assert confronto_pendente is None
    assert len(confrontos_resolvidos) == 2
    assert len(proximos_parciais) == 2

    pares_resolvidos = {
        frozenset((time_a.nome, time_b.nome)) for time_a, time_b, *_ in confrontos_resolvidos
    }
    assert pares_resolvidos == {frozenset(("A", "B")), frozenset(("C", "D"))}

    for time_a, time_b, vencedor, gols_a, gols_b, detalhe in confrontos_resolvidos:
        assert vencedor in (time_a, time_b)
        assert vencedor in proximos_parciais
        assert len(detalhe["jogos"]) == 2


def test_montar_confrontos_fase_com_time_escolhido_deixa_so_seu_par_pendente():
    """Só o confronto do time do jogador fica pendente; os demais são
    resolvidos automaticamente.
    """
    time_a, time_b, time_c, time_d = Equipe("A"), Equipe("B"), Equipe("C"), Equipe("D")
    classificados = [time_a, time_b, time_c, time_d]

    nome_fase, confrontos_resolvidos, confronto_pendente, proximos_parciais = (
        montar_confrontos_fase(classificados, time_escolhido=time_b)
    )

    assert nome_fase == "Semifinal"
    assert set(confronto_pendente) == {time_a, time_b}
    assert len(confrontos_resolvidos) == 1
    assert {confrontos_resolvidos[0][0], confrontos_resolvidos[0][1]} == {time_c, time_d}
    assert len(proximos_parciais) == 1
    assert proximos_parciais[0] in (time_c, time_d)


def test_montar_confrontos_fase_numero_impar_da_bye_para_ultimo_classificado():
    """Com número ímpar de classificados, o último time avança direto (bye)
    para a próxima fase, igual ao que `gerar_rodadas` já faz.
    """
    time_a, time_b, time_c = Equipe("A"), Equipe("B"), Equipe("C")
    classificados = [time_a, time_b, time_c]

    nome_fase, confrontos_resolvidos, confronto_pendente, proximos_parciais = (
        montar_confrontos_fase(classificados, time_escolhido=None)
    )

    assert confronto_pendente is None
    assert len(confrontos_resolvidos) == 1
    assert {confrontos_resolvidos[0][0], confrontos_resolvidos[0][1]} == {time_a, time_b}
    assert len(proximos_parciais) == 2
    assert time_c in proximos_parciais


def test_montar_confrontos_fase_bye_nao_afeta_lista_original_de_classificados():
    """A função não deve alterar a lista `classificados` recebida (trabalha
    sobre uma cópia interna).
    """
    classificados = [Equipe("A"), Equipe("B"), Equipe("C")]
    original = list(classificados)

    montar_confrontos_fase(classificados, time_escolhido=None)

    assert classificados == original


def _confrontos_de_semifinal():
    """Dois confrontos já resolvidos entre times de teste (ids 901-904),
    no formato de `gerar_rodadas`: (time_a, time_b, vencedor, gols_a, gols_b).
    """
    time_a = Equipe("Time A", id=901)
    time_b = Equipe("Time B", id=902)
    time_c = Equipe("Time C", id=903)
    time_d = Equipe("Time D", id=904)
    return [
        (time_a, time_b, time_a, 4, 2),
        (time_c, time_d, time_d, 3, 5),
    ]


def test_registro_da_fase_troca_equipes_por_ids():
    """Cada confronto vira uma lista [id_a, id_b, id_vencedor, gols_a, gols_b]."""
    confrontos = _confrontos_de_semifinal()

    registro = registro_da_fase("Semifinal - Liga X", confrontos)

    assert registro == {
        "nome_fase": "Semifinal - Liga X",
        "confrontos": [
            [901, 902, 901, 4, 2],
            [903, 904, 904, 3, 5],
        ],
    }


def test_registro_da_fase_sobrevive_ida_e_volta_pelo_json():
    """O registro já sai no formato do JSON (listas, não tuplas): gravar e
    ler de volta não muda nada.
    """
    registro = registro_da_fase("Semifinal", _confrontos_de_semifinal())

    assert json.loads(json.dumps(registro)) == registro


def test_registro_da_fase_nao_altera_confrontos_recebidos():
    """A lista de confrontos recebida continua igual (mesmos objetos)."""
    confrontos = _confrontos_de_semifinal()
    original = list(confrontos)

    registro_da_fase("Semifinal", confrontos)

    assert len(confrontos) == len(original)
    for recebido, esperado in zip(confrontos, original):
        assert recebido is esperado


def test_montar_classificacao_funciona_com_registro_em_ids():
    """`montar_classificacao` aceita o histórico gravado com ids."""
    time_a = Equipe("Time A", id=901)
    time_b = Equipe("Time B", id=902)
    time_c = Equipe("Time C", id=903)
    time_d = Equipe("Time D", id=904)
    semifinal = [(time_a, time_b, time_a, 4, 2), (time_c, time_d, time_d, 3, 5)]
    final = [(time_a, time_d, time_d, 2, 4)]

    fases = [
        registro_da_fase("Semifinal - Liga X", semifinal),
        registro_da_fase("Final - Liga X", final),
    ]

    assert montar_classificacao(fases) == [
        ("Campeão", [904]),
        ("Vice-campeão", [901]),
        ("Semifinal", [902, 903]),
    ]


def _times(*nomes):
    """Cria uma `Equipe` por nome, com ids 1, 2, 3... na ordem recebida."""
    return [Equipe(nome, id=indice) for indice, nome in enumerate(nomes, start=1)]


def test_adversario_na_proxima_fase_quatro_times_pares_consecutivos():
    """Com 4 times, C enfrenta D e D enfrenta C, na Semifinal."""
    time_a, time_b, time_c, time_d = _times("A", "B", "C", "D")
    classificados = [time_a, time_b, time_c, time_d]

    assert adversario_na_proxima_fase(classificados, time_c) == ("Semifinal", time_d)
    assert adversario_na_proxima_fase(classificados, time_d) == ("Semifinal", time_c)


def test_adversario_na_proxima_fase_acrescenta_sufixo_do_campeonato():
    """O nome da fase ganha o sufixo " - <campeonato>", como no histórico."""
    time_a, time_b, time_c, time_d = _times("A", "B", "C", "D")

    resultado = adversario_na_proxima_fase(
        [time_a, time_b, time_c, time_d], time_c, campeonato="Copa X"
    )

    assert resultado == ("Semifinal - Copa X", time_d)


def test_adversario_na_proxima_fase_tres_times_ultimo_ganha_bye():
    """Com 3 times, o último avança direto (adversário `None`) e os outros
    dois se enfrentam na Final.
    """
    time_a, time_b, time_c = _times("A", "B", "C")
    classificados = [time_a, time_b, time_c]

    assert adversario_na_proxima_fase(classificados, time_c) == ("Final", None)
    assert adversario_na_proxima_fase(classificados, time_a) == ("Final", time_b)


def test_adversario_na_proxima_fase_time_fora_da_lista_devolve_none():
    """Time que não está nos classificados (ex.: eliminado) não tem próximo
    adversário.
    """
    time_a, time_b, time_c, time_d = _times("A", "B", "C", "D")

    assert adversario_na_proxima_fase([time_a, time_b, time_c], time_d) is None


def test_adversario_na_proxima_fase_lista_com_um_time_ou_vazia_devolve_none():
    """Sem pelo menos 2 times não há fase a jogar."""
    (time_a,) = _times("A")

    assert adversario_na_proxima_fase([time_a], time_a) is None
    assert adversario_na_proxima_fase([], time_a) is None


def test_adversario_na_proxima_fase_nao_altera_lista_recebida():
    """A função trabalha sobre uma cópia — nem o bye mexe na lista original."""
    classificados = _times("A", "B", "C")
    original = list(classificados)

    adversario_na_proxima_fase(classificados, classificados[0])
    adversario_na_proxima_fase(classificados, classificados[-1])

    assert classificados == original
    assert all(antes is depois for antes, depois in zip(original, classificados))


def test_adversario_na_proxima_fase_compara_equipes_pelo_id():
    """O time do jogador pode ser outro objeto `Equipe` com o mesmo id (ex.:
    depois de carregar um save) — continua sendo encontrado.
    """
    time_a, time_b, time_c, time_d = _times("A", "B", "C", "D")
    copia_de_c = Equipe("C renomeado", id=time_c.id)

    resultado = adversario_na_proxima_fase([time_a, time_b, time_c, time_d], copia_de_c)

    assert resultado == ("Semifinal", time_d)


def test_adversario_na_proxima_fase_bate_com_confronto_pendente_real():
    """Para listas de 2 a 9 times e o jogador em cada posição, o adversário
    previsto é o outro time do `confronto_pendente` de
    `montar_confrontos_fase`, com o mesmo nome de fase; e adversário `None`
    corresponde a não haver pendente (jogador no bye).
    """
    random.seed(19)

    for total in range(2, 10):
        for posicao in range(total):
            classificados = sortear_classificados(
                _times(*(f"T{numero}" for numero in range(1, total + 1)))
            )
            jogador = classificados[posicao]

            previsto = adversario_na_proxima_fase(classificados, jogador, campeonato="Copa X")
            nome_fase, _, confronto_pendente, _ = montar_confrontos_fase(
                classificados, time_escolhido=jogador, campeonato="Copa X"
            )

            nome_previsto, adversario = previsto
            assert nome_previsto == nome_fase
            if confronto_pendente is None:
                assert adversario is None
                assert jogador == classificados[-1]
            else:
                time_a, time_b = confronto_pendente
                assert jogador in (time_a, time_b)
                esperado = time_b if time_a == jogador else time_a
                assert adversario == esperado


def test_adversario_na_proxima_fase_bate_com_fluxo_web_jogador_no_fim_de_proximos():
    """Reproduz a ordem do fluxo web: os confrontos resolvidos entram em
    `proximos` na ordem do chaveamento, depois o bye, e só por último o
    vencedor do confronto do jogador (`_concluir_disputa_penaltis`). Prevendo
    sobre essa lista `proximos`, o adversário/fase previstos são os que a
    fase seguinte (`montar_confrontos_fase(proximos, ...)`) de fato monta,
    fase após fase, até o fim da temporada ou a eliminação do jogador.
    """
    for semente in range(40):
        random.seed(semente)
        for total in range(2, 17):
            classificados = sortear_classificados(
                _times(*(f"T{numero}" for numero in range(1, total + 1)))
            )
            jogador = random.choice(classificados)

            while len(classificados) >= 2:
                previsto = adversario_na_proxima_fase(classificados, jogador, campeonato="Copa X")
                nome_fase, _, pendente, proximos = montar_confrontos_fase(
                    classificados, time_escolhido=jogador, campeonato="Copa X"
                )

                if jogador not in classificados:
                    assert previsto is None
                    assert pendente is None
                else:
                    assert previsto is not None
                    assert previsto[0] == nome_fase
                    if pendente is None:
                        assert previsto[1] is None
                    else:
                        time_a, time_b = pendente
                        esperado = time_b if time_a == jogador else time_a
                        assert previsto[1] == esperado
                        # Web: vencedor do confronto do jogador vai para o FIM.
                        proximos = proximos + [random.choice(pendente)]

                classificados = proximos


def test_unificar_time_escolhido_troca_pelo_proprio_objeto_escolhido():
    """O elemento de mesmo id vira o próprio `time_escolhido` (identidade,
    não só igualdade), e os demais seguem os mesmos objetos."""
    time_a, time_b, time_c = _times("A", "B", "C")
    escolhido = Equipe("B (retrato da carreira)", id=2, titulos=2)

    unificada = unificar_time_escolhido(escolhido, [time_a, time_b, time_c])

    assert unificada[1] is escolhido
    assert unificada[1] is not time_b
    assert unificada[0] is time_a
    assert unificada[2] is time_c


def test_unificar_time_escolhido_mantem_a_ordem():
    time_a, time_b, time_c, time_d = _times("A", "B", "C", "D")
    escolhido = Equipe("C", id=3)

    unificada = unificar_time_escolhido(escolhido, [time_d, time_c, time_b, time_a])

    assert [time.id for time in unificada] == [4, 3, 2, 1]
    assert unificada[1] is escolhido


def test_unificar_time_escolhido_nao_altera_lista_recebida():
    time_a, time_b = _times("A", "B")
    times = [time_a, time_b]
    escolhido = Equipe("A", id=1)

    unificada = unificar_time_escolhido(escolhido, times)

    assert unificada is not times
    assert times[0] is time_a
    assert times[1] is time_b


def test_unificar_time_escolhido_com_none_devolve_none():
    assert unificar_time_escolhido(Equipe("A", id=1), None) is None


def test_unificar_time_escolhido_sem_o_time_devolve_copia_igual():
    time_a, time_b = _times("A", "B")
    times = [time_a, time_b]

    unificada = unificar_time_escolhido(Equipe("Z", id=99), times)

    assert unificada is not times
    assert all(novo is antigo for novo, antigo in zip(unificada, times))
    assert len(unificada) == 2


# --- Elenco da carreira (E-024-T3) ---


def test_completar_elenco_usa_salvos_na_ordem_da_base_e_base_para_ausentes():
    time_a, time_b, time_c = _times("A", "B", "C")
    salvo_c = Equipe("C", id=3, forca=80)
    salvo_a = Equipe("A", id=1, forca=70)

    elenco = completar_elenco([salvo_c, salvo_a], [time_a, time_b, time_c])

    assert len(elenco) == 3
    assert elenco[0] is salvo_a
    assert elenco[1] is time_b
    assert elenco[2] is salvo_c


def test_completar_elenco_nao_altera_as_listas_recebidas():
    time_a, time_b = _times("A", "B")
    salvo_b = Equipe("B", id=2, forca=80)
    salvos, base = [salvo_b], [time_a, time_b]

    elenco = completar_elenco(salvos, base)

    assert elenco is not base
    assert len(salvos) == 1 and salvos[0] is salvo_b
    assert len(base) == 2 and base[0] is time_a and base[1] is time_b
    assert time_b.forca == Equipe.FORCA_INICIAL


def test_completar_elenco_sem_salvos_devolve_copia_da_base():
    base = _times("A", "B")

    elenco = completar_elenco([], base)

    assert elenco is not base
    assert all(novo is antigo for novo, antigo in zip(elenco, base, strict=True))


def test_completar_elenco_ignora_salvo_fora_da_base_e_times_sem_id():
    sem_id_base, sem_id_salvo = Equipe("X"), Equipe("Y")

    elenco = completar_elenco([Equipe("Z", id=99), sem_id_salvo], [sem_id_base])

    assert len(elenco) == 1
    assert elenco[0] is sem_id_base


# --- Progresso "fase N de M" (E-022-T2) ---


@pytest.mark.parametrize(
    ("total_times", "esperado"),
    [(16, 4), (32, 5), (12, 4), (3, 2), (2, 1), (1, 0), (0, 0)],
)
def test_total_de_fases(total_times, esperado):
    """Fases até sobrar 1 time; o ímpar avança direto (12, 6, 3, 2 = 4)."""
    assert total_de_fases(total_times) == esperado


@pytest.mark.parametrize(
    ("times_na_fase", "total_times", "esperado"),
    [
        (16, 16, (1, 4)),
        (8, 16, (2, 4)),
        (2, 16, (4, 4)),
        (6, 12, (2, 4)),
        (3, 12, (3, 4)),
    ],
)
def test_numero_da_fase(times_na_fase, total_times, esperado):
    """N conta a partir da primeira fase; M é sempre o total de fases."""
    resultado = numero_da_fase(times_na_fase, total_times)

    assert resultado == esperado
    assert resultado[1] == total_de_fases(total_times)


@pytest.mark.parametrize(
    ("times_na_fase", "total_times"),
    [(1, 16), (17, 16), (2, 0), (2, 1)],
)
def test_numero_da_fase_sem_resposta_devolve_none(times_na_fase, total_times):
    """Sem fase para jogar ou com mais times que o campeonato → None."""
    assert numero_da_fase(times_na_fase, total_times) is None


# --- Bordas do progresso "fase N de M" (tester, E-022-T2) ---


@pytest.mark.parametrize("total_times", [-1, -16])
def test_total_de_fases_negativo_devolve_zero(total_times):
    """Valor negativo (dado corrompido) não entra em laço nem dá negativo."""
    assert total_de_fases(total_times) == 0


@pytest.mark.parametrize(("times_na_fase", "total_times"), [(-2, 16), (0, 16), (2, -4)])
def test_numero_da_fase_valores_zerados_ou_negativos_devolve_none(times_na_fase, total_times):
    """Zero ou negativo em qualquer argumento → None, sem exceção."""
    assert numero_da_fase(times_na_fase, total_times) is None


@pytest.mark.parametrize("total_times", [2, 3, 5, 7, 12, 16, 17, 31, 32])
def test_numero_da_fase_bate_com_o_chaveamento_real(total_times):
    """Jogando o mata-mata de verdade (com byes nos ímpares), as fases saem
    numeradas 1, 2, ..., M e M é o número de fases que `gerar_rodadas` produz."""
    random.seed(total_times)
    classificados = [Equipe(f"T{i}", id=i) for i in range(1, total_times + 1)]
    numeros = []
    times_na_fase = len(classificados)
    for _, _, proximos in gerar_rodadas(classificados):
        numeros.append(numero_da_fase(times_na_fase, total_times))
        times_na_fase = len(proximos)

    total = total_de_fases(total_times)
    assert len(numeros) == total
    assert numeros == [(n, total) for n in range(1, total + 1)]


# --- Ida e volta (E-023-T8) ---


class _RngFixo:
    """`rng` falso: devolve sempre o mesmo `random()` e conta as chamadas."""

    def __init__(self, valor):
        self.valor = valor
        self.chamadas = 0

    def random(self):
        self.chamadas += 1
        return self.valor


def _fase_com_jogos(nome, jogos_por_confronto):
    """Fase nova (com `"detalhes"`) a partir dos jogos em ids.

    `jogos_por_confronto` = `[(id_a, id_b, [[id_m, id_v, gm, gv], ...]), ...]`;
    vencedor/gols do confronto não importam para a campanha.
    """
    return {
        "nome_fase": nome,
        "confrontos": [[id_a, id_b, id_a, 0, 0] for id_a, id_b, _ in jogos_por_confronto],
        "detalhes": [{"jogos": jogos, "penaltis": None} for _, _, jogos in jogos_por_confronto],
    }


def _roteirizar_partidas(monkeypatch, placares):
    """Troca `simular_partida` por uma que devolve os `placares`
    `(gols_mandante, gols_visitante)` na ordem e registra as chamadas."""
    fila = list(placares)
    chamadas = []

    def falsa(mandante, visitante, pesos, rng=None):
        chamadas.append((mandante, visitante, pesos, rng))
        gols_m, gols_v = fila.pop(0)
        return Partida(mandante, visitante, gols_m, gols_v)

    monkeypatch.setattr(campeonato, "simular_partida", falsa)
    return chamadas


def _roteirizar_penaltis(monkeypatch, pen_a, pen_b):
    """Troca `disputa_penaltis` por uma de placar fixo e registra as chamadas."""
    chamadas = []

    def falsa(time_a, time_b, interativo=False):
        chamadas.append((time_a, time_b, interativo))
        return (time_a if pen_a > pen_b else time_b), pen_a, pen_b

    monkeypatch.setattr(campeonato, "disputa_penaltis", falsa)
    return chamadas


def test_eh_fase_final_so_com_dois_times():
    assert eh_fase_final(_times("A", "B"))
    assert not eh_fase_final(_times("A", "B", "C"))
    assert not eh_fase_final(_times("A", "B", "C", "D"))


@pytest.mark.parametrize(("valor", "esperado"), [(0.1, ("X", "Y")), (0.9, ("Y", "X"))])
def test_decidir_mando_fora_da_final_sorteia_as_duas_ordens(valor, esperado):
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)

    time_a, time_b = decidir_mando(time_x, time_y, False, [], rng=_RngFixo(valor))

    assert (str(time_a), str(time_b)) == esperado


def test_decidir_mando_fora_da_final_ignora_campanha():
    """Mesmo com campanha muito melhor de Y, fora da final vale o sorteio."""
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    fases = [_fase_com_jogos("Semi", [(2, 9, [[2, 9, 5, 0], [9, 2, 0, 5]])])]

    time_a, time_b = decidir_mando(time_x, time_y, False, fases, rng=_RngFixo(0.1))

    assert time_a is time_x and time_b is time_y


def test_decidir_mando_com_rng_real_produz_as_duas_ordens():
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    rng = random.Random(7)

    mandantes_da_ida = {decidir_mando(time_x, time_y, False, [], rng=rng)[0].id for _ in range(50)}

    assert mandantes_da_ida == {1, 2}


def test_decidir_mando_final_melhor_campanha_manda_a_volta():
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    # X: vitória + empate = 4 pontos; Y: 2 vitórias = 6 pontos.
    fases = [_fase_com_jogos("Semi", [
        (1, 3, [[1, 3, 1, 0], [3, 1, 2, 2]]),
        (2, 4, [[2, 4, 1, 0], [4, 2, 0, 1]]),
    ])]
    rng = _RngFixo(0.1)

    assert decidir_mando(time_x, time_y, True, fases, rng=rng) == (time_x, time_y)
    assert decidir_mando(time_y, time_x, True, fases, rng=rng) == (time_x, time_y)
    assert rng.chamadas == 0


def test_decidir_mando_final_desempata_pelo_saldo():
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    # Os dois com 6 pontos; X com saldo +5, Y com +2.
    fases = [_fase_com_jogos("Semi", [
        (1, 3, [[1, 3, 3, 0], [3, 1, 0, 2]]),
        (2, 4, [[2, 4, 1, 0], [4, 2, 0, 1]]),
    ])]

    assert decidir_mando(time_x, time_y, True, fases, rng=_RngFixo(0.1)) == (time_y, time_x)


def test_decidir_mando_final_desempata_pelos_gols_marcados():
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    # Os dois com 6 pontos e saldo +2; Y marcou 6 gols, X marcou 2.
    fases = [_fase_com_jogos("Semi", [
        (1, 3, [[1, 3, 1, 0], [3, 1, 0, 1]]),
        (2, 4, [[2, 4, 3, 2], [4, 2, 2, 3]]),
    ])]

    assert decidir_mando(time_x, time_y, True, fases, rng=_RngFixo(0.1)) == (time_x, time_y)


@pytest.mark.parametrize(("valor", "esperado"), [(0.1, (1, 2)), (0.9, (2, 1))])
def test_decidir_mando_final_empatada_em_tudo_vai_para_o_sorteio(valor, esperado):
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    fases = [_fase_com_jogos("Semi", [
        (1, 3, [[1, 3, 1, 0], [3, 1, 1, 1]]),
        (2, 4, [[2, 4, 1, 0], [4, 2, 1, 1]]),
    ])]

    time_a, time_b = decidir_mando(time_x, time_y, True, fases, rng=_RngFixo(valor))

    assert (time_a.id, time_b.id) == esperado


def test_decidir_mando_final_sem_pontos_sorteia():
    """Nenhuma fase (`None`) ou só fases antigas: ninguém tem pontos."""
    time_x, time_y = Equipe("X", id=1), Equipe("Y", id=2)
    antiga = {"nome_fase": "Semi", "confrontos": [[1, 3, 1, 4, 3]]}

    assert decidir_mando(time_x, time_y, True, None, rng=_RngFixo(0.9)) == (time_y, time_x)
    assert decidir_mando(time_x, time_y, True, [antiga], rng=_RngFixo(0.1)) == (time_x, time_y)


def test_agregado_soma_do_ponto_de_vista_de_time_a():
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)

    agregado = agregado_do_confronto(Partida(time_a, time_b, 2, 1), Partida(time_b, time_a, 3, 1))

    assert agregado == (3, 4)


def test_simular_confronto_ida_em_casa_de_a_e_volta_em_casa_de_b(monkeypatch):
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    pesos = Pesos(forca=7)
    rng = random.Random(1)
    chamadas = _roteirizar_partidas(monkeypatch, [(2, 0), (1, 1)])
    penaltis = _roteirizar_penaltis(monkeypatch, 5, 4)

    a, b, vencedor, gols_a, gols_b, detalhe = simular_confronto(time_a, time_b, pesos, rng)

    assert chamadas == [(time_a, time_b, pesos, rng), (time_b, time_a, pesos, rng)]
    assert penaltis == []
    assert (a, b, vencedor, gols_a, gols_b) == (time_a, time_b, time_a, 3, 1)
    assert detalhe["penaltis"] is None
    assert [(p.gols_mandante, p.gols_visitante) for p in detalhe["jogos"]] == [(2, 0), (1, 1)]


def test_simular_confronto_volta_virando_o_agregado(monkeypatch):
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    _roteirizar_partidas(monkeypatch, [(1, 0), (3, 1)])
    _roteirizar_penaltis(monkeypatch, 5, 4)

    _, _, vencedor, gols_a, gols_b, detalhe = simular_confronto(time_a, time_b, Pesos())

    assert vencedor is time_b
    assert (gols_a, gols_b) == (2, 3)
    assert detalhe["penaltis"] is None


def test_gol_fora_nao_decide_vai_para_os_penaltis(monkeypatch):
    """Ida 2x1 (A em casa) e volta 1x0 (B em casa): agregado 2x2 — B fez o
    gol fora, mas isso não desempata; decide nos pênaltis."""
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    _roteirizar_partidas(monkeypatch, [(2, 1), (1, 0)])
    penaltis = _roteirizar_penaltis(monkeypatch, 4, 3)

    _, _, vencedor, gols_a, gols_b, detalhe = simular_confronto(time_a, time_b, Pesos())

    assert penaltis == [(time_a, time_b, False)]
    assert (gols_a, gols_b) == (2, 2)
    assert detalhe["penaltis"] == (4, 3)
    assert vencedor is time_a


def test_vencedor_dos_penaltis_e_o_vencedor_do_confronto(monkeypatch):
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    _roteirizar_partidas(monkeypatch, [(0, 0), (0, 0)])
    _roteirizar_penaltis(monkeypatch, 2, 4)

    _, _, vencedor, _, _, detalhe = simular_confronto(time_a, time_b, Pesos())

    assert vencedor is time_b
    assert detalhe["penaltis"] == (2, 4)


def test_simular_confronto_real_respeita_agregado_e_penaltis():
    """Sem mocks: agregado = soma dos jogos, empate sempre vai para os
    pênaltis e o vencedor bate com o desempate."""
    random.seed(23)
    rng = random.Random(23)
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    empates = 0
    for _ in range(300):
        a, b, vencedor, gols_a, gols_b, detalhe = simular_confronto(time_a, time_b, Pesos(), rng)
        ida, volta = detalhe["jogos"]
        assert (ida.mandante, ida.visitante) == (a, b)
        assert (volta.mandante, volta.visitante) == (b, a)
        assert (gols_a, gols_b) == agregado_do_confronto(ida, volta)
        if gols_a == gols_b:
            empates += 1
            pen_a, pen_b = detalhe["penaltis"]
            assert pen_a != pen_b
            assert vencedor is (a if pen_a > pen_b else b)
        else:
            assert detalhe["penaltis"] is None
            assert vencedor is (a if gols_a > gols_b else b)
    assert empates > 0


def test_simular_confronto_nao_registra_vitoria(monkeypatch):
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    _roteirizar_partidas(monkeypatch, [(3, 0), (0, 0)])
    antes = [(t.financas, t.fas) for t in (time_a, time_b)]

    simular_confronto(time_a, time_b, Pesos())

    assert [(t.financas, t.fas) for t in (time_a, time_b)] == antes


def test_confronto_ida_e_volta_valida_os_penaltis():
    time_a, time_b = Equipe("A", id=1), Equipe("B", id=2)
    empate = (Partida(time_a, time_b, 1, 0), Partida(time_b, time_a, 1, 0))
    decidido = (Partida(time_a, time_b, 2, 0), Partida(time_b, time_a, 1, 0))

    with pytest.raises(ValueError):
        confronto_ida_e_volta(time_a, time_b, *empate)
    with pytest.raises(ValueError):
        confronto_ida_e_volta(time_a, time_b, *empate, penaltis=(3, 3))
    with pytest.raises(ValueError):
        confronto_ida_e_volta(time_a, time_b, *decidido, penaltis=(3, 2))
    assert confronto_ida_e_volta(time_a, time_b, *empate, penaltis=[3, 5])[2] is time_b


def test_registro_da_fase_com_tuplas_de_6_gera_detalhes_alinhados():
    a, b, c, d = _times("A", "B", "C", "D")
    sem_penaltis = confronto_ida_e_volta(a, b, Partida(a, b, 2, 0), Partida(b, a, 1, 1))
    com_penaltis = confronto_ida_e_volta(
        c, d, Partida(c, d, 1, 0), Partida(d, c, 1, 0), penaltis=(3, 4)
    )

    registro = registro_da_fase("Semifinal - Copa", [sem_penaltis, com_penaltis])

    assert registro == {
        "nome_fase": "Semifinal - Copa",
        "confrontos": [[1, 2, 1, 3, 1], [3, 4, 4, 1, 1]],
        "detalhes": [
            {"jogos": [[1, 2, 2, 0], [2, 1, 1, 1]], "penaltis": None},
            {"jogos": [[3, 4, 1, 0], [4, 3, 1, 0]], "penaltis": [3, 4]},
        ],
    }
    assert json.loads(json.dumps(registro)) == registro


def test_registro_da_fase_com_tuplas_de_5_continua_sem_detalhes():
    a, b = _times("A", "B")

    registro = registro_da_fase("Final", [(a, b, a, 4, 3)])

    assert registro == {"nome_fase": "Final", "confrontos": [[1, 2, 1, 4, 3]]}


def test_registro_da_fase_nao_mistura_formatos():
    a, b, c, d = _times("A", "B", "C", "D")
    novo = confronto_ida_e_volta(a, b, Partida(a, b, 1, 0), Partida(b, a, 0, 0))

    with pytest.raises(ValueError):
        registro_da_fase("Semi", [novo, (c, d, c, 4, 3)])


def test_exibir_rodada_ida_e_volta(capsys):
    a, b, c, d = _times("A", "B", "C", "D")
    com_penaltis = confronto_ida_e_volta(
        a, b, Partida(a, b, 2, 1), Partida(b, a, 1, 0), penaltis=(4, 3)
    )
    sem_penaltis = confronto_ida_e_volta(c, d, Partida(c, d, 0, 1), Partida(d, c, 0, 2))

    exibir_rodada("Semifinal", [com_penaltis, sem_penaltis])

    linhas = capsys.readouterr().out.strip().splitlines()
    assert linhas[1] == "A 2x1 | 0x1 B (agregado 2x2, pên. 4x3) -> A"
    assert linhas[2] == "C 0x1 | 2x0 D (agregado 2x1) -> C"


def test_exibir_rodada_continua_aceitando_tuplas_de_5(capsys):
    a, b = _times("A", "B")

    exibir_rodada("Final", [(a, b, b, 3, 5)])

    assert "A 3 x 5 B -> B" in capsys.readouterr().out


def _fase_dos_bots(classificados, escolhido):
    """Simula os bots como a web/terminal farão (simular_confronto +
    registrar_*), deixando o par do jogador pendente."""
    copia = list(classificados)
    bye = campeonato._separar_bye(copia)
    resolvidos, proximos, pendente = [], [], None
    for i in range(0, len(copia), 2):
        time_a, time_b = copia[i], copia[i + 1]
        if escolhido in (time_a, time_b):
            pendente = (time_a, time_b)
            continue
        confronto = simular_confronto(time_a, time_b, Pesos())
        vencedor = confronto[2]
        perdedor = time_b if vencedor is time_a else time_a
        vencedor.registrar_vitoria()
        perdedor.registrar_eliminacao()
        resolvidos.append(confronto)
        proximos.append(vencedor)
    if bye is not None:
        proximos.append(bye)
    return resolvidos, pendente, proximos


@pytest.mark.parametrize("total", [2, 5, 8])
@pytest.mark.parametrize("com_volta", [False, True])
def test_retomar_fase_parcial_desfaz_montar_fase_parcial(monkeypatch, total, com_volta):
    random.seed(total)
    classificados = _times(*[f"T{i}" for i in range(1, total + 1)])
    resolvidos, pendente, proximos = _fase_dos_bots(classificados, classificados[0])
    time_a, time_b = pendente
    partidas = [Partida(time_a, time_b, 1, 0, [(10, "mandante")])]
    if com_volta:
        partidas.append(Partida(time_b, time_a, 1, 0, [(80, "mandante")]))

    fase_parcial = montar_fase_parcial("Fase X", resolvidos, pendente, partidas)

    assert json.loads(json.dumps(fase_parcial)) == fase_parcial
    assert fase_parcial["pendente"] == {
        "id_a": time_a.id,
        "id_b": time_b.id,
        "ida": [1, 0],
        "volta": [0, 1] if com_volta else None,
    }

    monkeypatch.setattr(Equipe, "registrar_vitoria", lambda self: pytest.fail("registrou vitória"))
    monkeypatch.setattr(Equipe, "registrar_eliminacao", lambda self: pytest.fail("registrou eliminação"))
    monkeypatch.setattr(campeonato, "simular_partida", lambda *a, **k: pytest.fail("simulou partida"))
    monkeypatch.setattr(campeonato, "disputa_penaltis", lambda *a, **k: pytest.fail("bateu pênaltis"))

    nome, retomados, pendente_retomado, proximos_retomados, partidas_retomadas = (
        retomar_fase_parcial(classificados, fase_parcial)
    )

    assert nome == "Fase X"
    assert registro_da_fase(nome, retomados) == registro_da_fase(nome, resolvidos)
    for original, retomado in zip(resolvidos, retomados):
        assert all(x is y for x, y in zip(original[:3], retomado[:3]))
        for jogo_original, jogo_retomado in zip(original[5]["jogos"], retomado[5]["jogos"]):
            assert jogo_retomado.mandante is jogo_original.mandante
            assert jogo_retomado.visitante is jogo_original.visitante
            assert jogo_retomado.gols == []
    assert pendente_retomado[0] is time_a and pendente_retomado[1] is time_b
    assert len(proximos_retomados) == len(proximos)
    assert all(x is y for x, y in zip(proximos_retomados, proximos))
    placares = [(p.mandante, p.visitante, p.gols_mandante, p.gols_visitante) for p in partidas]
    assert [
        (p.mandante, p.visitante, p.gols_mandante, p.gols_visitante) for p in partidas_retomadas
    ] == placares
    assert all(p.mandante is q.mandante for p, q in zip(partidas_retomadas, partidas))


def test_retomar_fase_parcial_poe_o_bye_no_fim_dos_proximos():
    a, b, c = _times("A", "B", "C")
    fase_parcial = montar_fase_parcial("Final", [], (a, b), [Partida(a, b, 0, 0)])

    _, resolvidos, pendente, proximos, _ = retomar_fase_parcial([a, b, c], fase_parcial)

    assert resolvidos == []
    assert pendente[0] is a and pendente[1] is b
    assert len(proximos) == 1 and proximos[0] is c


def test_retomar_fase_parcial_nao_altera_os_argumentos():
    a, b, c, d = _times("A", "B", "C", "D")
    bot = confronto_ida_e_volta(c, d, Partida(c, d, 1, 0), Partida(d, c, 1, 0), penaltis=(5, 4))
    fase_parcial = montar_fase_parcial("Semi", [bot], (a, b), [Partida(a, b, 2, 2)])
    classificados = [a, b, c, d]
    copia = json.loads(json.dumps(fase_parcial))

    _, resolvidos, _, _, _ = retomar_fase_parcial(classificados, fase_parcial)

    assert fase_parcial == copia
    assert classificados == [a, b, c, d]
    assert resolvidos[0][5]["penaltis"] == (5, 4)


def test_retomar_fase_parcial_id_desconhecido_levanta_value_error():
    a, b, c, d = _times("A", "B", "C", "D")
    fase_parcial = montar_fase_parcial("Semi", [], (a, b), [Partida(a, b, 0, 0)])

    with pytest.raises(ValueError):
        retomar_fase_parcial([c, d], fase_parcial)


def test_montar_fase_parcial_valida_partidas_e_mando():
    a, b = _times("A", "B")

    with pytest.raises(ValueError):
        montar_fase_parcial("Final", [], (a, b), [])
    with pytest.raises(ValueError):
        montar_fase_parcial("Final", [], (a, b), [Partida(b, a, 0, 0)])
    with pytest.raises(ValueError):
        montar_fase_parcial("Final", [], (a, b), [Partida(a, b, 0, 0), Partida(a, b, 0, 0)])
    with pytest.raises(ValueError):
        montar_fase_parcial(
            "Final", [], (a, b), [Partida(a, b, 0, 0), Partida(b, a, 0, 0), Partida(a, b, 0, 0)]
        )


def test_montar_fase_parcial_sem_bots_tem_listas_vazias():
    a, b = _times("A", "B")

    fase_parcial = montar_fase_parcial("Final", [], (a, b), [Partida(a, b, 3, 1)])

    assert fase_parcial["confrontos"] == []
    assert fase_parcial["detalhes"] == []


@pytest.mark.parametrize("com_volta", [False, True])
def test_fase_parcial_ida_e_volta_real_pelo_banco(monkeypatch, com_volta):
    """montar_fase_parcial -> gravar_fase_parcial -> ler_fase_parcial ->
    retomar_fase_parcial num banco em memória: o formato de campeonato.py
    é o mesmo do repositório (T20), com bye, bot nos pênaltis e bot no
    agregado."""
    from dados.conexao import abrir
    from dados.migrar import migrar
    from dados.repositorios.fase_parcial import gravar_fase_parcial, ler_fase_parcial

    a, b, c, d, e, f, g = _times("A", "B", "C", "D", "E", "F", "G")
    classificados = [a, b, c, d, e, f, g]  # 7 times: G é o bye
    bot_penaltis = confronto_ida_e_volta(
        c, d, Partida(c, d, 2, 1), Partida(d, c, 1, 0), penaltis=(4, 3)
    )
    bot_agregado = confronto_ida_e_volta(
        e, f, Partida(e, f, 0, 1), Partida(f, e, 0, 3)
    )
    resolvidos = [bot_penaltis, bot_agregado]
    partidas = [Partida(a, b, 2, 0)]
    if com_volta:
        partidas.append(Partida(b, a, 2, 0))

    fase_parcial = montar_fase_parcial("Quartas", resolvidos, (a, b), partidas)

    with abrir(":memory:") as conn:
        migrar(conn)
        with conn:
            gravar_fase_parcial(conn, fase_parcial)
        lida = ler_fase_parcial(conn)

    assert lida == fase_parcial

    monkeypatch.setattr(Equipe, "registrar_vitoria", lambda self: pytest.fail("registrou vitória"))
    monkeypatch.setattr(Equipe, "registrar_eliminacao", lambda self: pytest.fail("registrou eliminação"))
    nome, retomados, pendente, proximos, partidas_retomadas = retomar_fase_parcial(
        classificados, lida
    )

    assert nome == "Quartas"
    assert registro_da_fase(nome, retomados) == registro_da_fase(nome, resolvidos)
    assert retomados[0][2] is c and retomados[0][5]["penaltis"] == (4, 3)
    assert retomados[1][2] is e and retomados[1][3:5] == (3, 1)
    assert retomados[1][5]["penaltis"] is None
    assert pendente[0] is a and pendente[1] is b
    assert [t.id for t in proximos] == [c.id, e.id, g.id]
    assert all(x is y for x, y in zip(proximos, [c, e, g]))
    assert [
        (p.mandante.id, p.visitante.id, p.gols_mandante, p.gols_visitante)
        for p in partidas_retomadas
    ] == [(p.mandante.id, p.visitante.id, p.gols_mandante, p.gols_visitante) for p in partidas]


# --- gerar_rodadas com ida e volta (E-023-T10) ---


def _partidas_fixas(placares):
    """`simular_partida` falso: devolve, em ordem, os placares
    `(gols_mandante, gols_visitante)` de `placares` (o último se repete) e
    registra cada chamada `(mandante, visitante, pesos)`."""
    chamadas = []

    def simular(mandante, visitante, pesos, rng=None):
        indice = min(len(chamadas), len(placares) - 1)
        chamadas.append((mandante, visitante, pesos))
        gols_m, gols_v = placares[indice]
        return Partida(mandante, visitante, gols_m, gols_v)

    return simular, chamadas


def _teclado(monkeypatch, resposta="1"):
    """`input` que sempre responde `resposta` e guarda as perguntas feitas."""
    perguntas = []

    def responder(mensagem=""):
        perguntas.append(mensagem)
        return resposta

    monkeypatch.setattr("builtins.input", responder)
    return perguntas


def test_gerar_rodadas_temporada_inteira_com_dois_jogos_por_confronto(monkeypatch, capsys):
    random.seed(23)
    perguntas = _teclado(monkeypatch)
    classificados = _times(*[f"T{i}" for i in range(1, 9)])
    pesos = Pesos(forca=7, financas=2, torcida=4, mando=9)
    vistos = []
    simular_real = campeonato.simular_partida

    def espiar(mandante, visitante, pesos_recebidos, rng=None):
        vistos.append(pesos_recebidos)
        return simular_real(mandante, visitante, pesos_recebidos, rng)

    monkeypatch.setattr(campeonato, "simular_partida", espiar)

    fases = list(gerar_rodadas(classificados, classificados[0], "Liga X", pesos=pesos))

    assert [len(confrontos) for _, confrontos, _ in fases] == [4, 2, 1]
    for nome_fase, confrontos, proximos in fases:
        assert [c[2] for c in confrontos] == proximos
        for time_a, time_b, vencedor, gols_a, gols_b, detalhe in confrontos:
            ida, volta = detalhe["jogos"]
            assert (ida.mandante, ida.visitante) == (time_a, time_b)
            assert (volta.mandante, volta.visitante) == (time_b, time_a)
            assert (gols_a, gols_b) == agregado_do_confronto(ida, volta)
            assert (detalhe["penaltis"] is None) == (gols_a != gols_b)
        assert "detalhes" in registro_da_fase(nome_fase, confrontos)
    assert vistos and all(p is pesos for p in vistos)
    saida = capsys.readouterr().out
    assert "Jogo de ida:" in saida
    # Pedido de canto só existe quando o agregado do jogador empatou.
    jogador_empatou = any(
        c[3] == c[4] for _, confrontos, _ in fases for c in confrontos if classificados[0] in c[:2]
    )
    assert any("canto" in p for p in perguntas) == jogador_empatou


def test_gerar_rodadas_jogador_vencendo_no_agregado_nao_pede_canto(monkeypatch, capsys):
    simular, _ = _partidas_fixas([(2, 0), (0, 2)])  # A 2x0 em casa e 2x0 fora
    monkeypatch.setattr(campeonato, "simular_partida", simular)
    perguntas = _teclado(monkeypatch)
    a, b = _times("A", "B")

    (nome_fase, confrontos, proximos), = gerar_rodadas([a, b], a)

    saida = capsys.readouterr().out
    assert "Jogo de ida:" in saida and "Jogo de volta:" in saida
    assert "Agregado:" in saida
    assert not any("canto" in p for p in perguntas)
    assert confrontos[0][5]["penaltis"] is None


def test_gerar_rodadas_agregado_empatado_vai_aos_penaltis_interativos(monkeypatch, capsys):
    simular, _ = _partidas_fixas([(1, 1)])
    monkeypatch.setattr(campeonato, "simular_partida", simular)
    perguntas = _teclado(monkeypatch, "")  # ENTER: chute/defesa sorteados
    a, b = _times("A", "B")

    (_, confrontos, proximos), = gerar_rodadas([a, b], a)

    assert any("canto" in p for p in perguntas)
    time_a, time_b, vencedor, gols_a, gols_b, detalhe = confrontos[0]
    pen_a, pen_b = detalhe["penaltis"]
    assert (gols_a, gols_b) == (2, 2)
    assert vencedor is (time_a if pen_a > pen_b else time_b)
    assert proximos == [vencedor]
    assert "pênaltis" in capsys.readouterr().out


def _fase_com_pontos(id_time, vitorias):
    """Fase nova (com detalhes) em que `id_time` vence `vitorias` jogos por 1x0."""
    jogos = [[id_time, 999, 1, 0] for _ in range(vitorias)] + [[999, id_time, 0, 0]] * (2 - vitorias)
    return {
        "nome_fase": "Semifinal",
        "confrontos": [[id_time, 999, id_time, vitorias, 0]],
        "detalhes": [{"jogos": jogos, "penaltis": None}],
    }


@pytest.mark.parametrize("melhor", [0, 1])
def test_gerar_rodadas_final_melhor_campanha_manda_a_volta(monkeypatch, melhor):
    """A final usa a campanha das fases recebidas (montadas à mão): quem
    tem mais pontos vira `time_b` (manda o 2º jogo), nos bots e no jogador."""
    monkeypatch.setattr(campeonato, "disputa_penaltis", lambda a, b, interativo=False: (a, 5, 4))
    _teclado(monkeypatch)
    x, y = _times("X", "Y")
    melhor_time, pior_time = (x, y) if melhor == 0 else (y, x)
    fases = [_fase_com_pontos(melhor_time.id, 2), _fase_com_pontos(pior_time.id, 1)]

    for escolhido in (None, x):
        (_, confrontos, _), = gerar_rodadas([x, y], escolhido, fases_da_temporada=fases)
        assert confrontos[0][:2] == (pior_time, melhor_time)


def test_gerar_rodadas_final_usa_tambem_as_fases_jogadas_agora(monkeypatch):
    """Sem fases recebidas, a campanha das fases geradas no próprio
    generator decide o mando da final."""
    random.seed(5)
    _teclado(monkeypatch)
    classificados = _times("A", "B", "C", "D")
    fases_jogadas = []
    for nome_fase, confrontos, proximos in gerar_rodadas(classificados):
        if len(proximos) == 1:
            time_a, time_b = confrontos[0][:2]
            campanha_a = campeonato.pontos_na_temporada(fases_jogadas, time_a.id)
            campanha_b = campeonato.pontos_na_temporada(fases_jogadas, time_b.id)
            assert campanha_b >= campanha_a
        fases_jogadas.append(registro_da_fase(nome_fase, confrontos))


def test_gerar_rodadas_grava_fase_parcial_depois_da_ida(monkeypatch):
    random.seed(8)
    _teclado(monkeypatch)
    classificados = _times("A", "B", "C", "D", "E")
    gravadas = []

    rodadas = gerar_rodadas(
        classificados, classificados[0], ao_gravar_fase_parcial=lambda parcial: gravadas.append(parcial)
    )
    _, confrontos, _ = next(rodadas)

    primeira = gravadas[0]
    assert primeira["pendente"]["volta"] is None
    assert len(primeira["confrontos"]) == 1  # o outro par; o bye (E) não entra
    bot = next(c for c in confrontos if classificados[0] not in c[:2])
    assert primeira["confrontos"][0] == [bot[0].id, bot[1].id, bot[2].id, bot[3], bot[4]]


def test_gerar_rodadas_volta_empatada_grava_de_novo_com_a_volta(monkeypatch):
    simular, _ = _partidas_fixas([(1, 0), (1, 0)])
    monkeypatch.setattr(campeonato, "simular_partida", simular)
    monkeypatch.setattr(campeonato, "disputa_penaltis", lambda a, b, interativo=False: (a, 5, 4))
    _teclado(monkeypatch)
    a, b = _times("A", "B")
    gravadas = []

    list(gerar_rodadas([a, b], a, ao_gravar_fase_parcial=gravadas.append))

    assert len(gravadas) == 2
    assert gravadas[0]["pendente"]["volta"] is None
    assert gravadas[1]["pendente"]["ida"] == [1, 0]
    assert gravadas[1]["pendente"]["volta"] == [0, 1]


def test_gerar_rodadas_sair_depois_da_ida_para_sem_produzir_a_fase(monkeypatch):
    random.seed(3)
    monkeypatch.setattr("builtins.input", lambda mensagem="": "sair" if "volta" in mensagem else "1")
    a, b, c, d = _times("A", "B", "C", "D")
    gravadas = []

    fases = list(gerar_rodadas([a, b, c, d], a, ao_gravar_fase_parcial=gravadas.append))

    assert fases == []
    assert len(gravadas) == 1


def test_gerar_rodadas_retoma_a_fase_parcial_sem_rejogar_a_ida(monkeypatch, capsys):
    """Retomar: a ida não é simulada de novo, os bots ficam com os mesmos
    placares, ninguém soma finanças/fãs em dobro e a ordem do chaveamento
    é a mesma de quem não saiu."""
    random.seed(11)
    monkeypatch.setattr("builtins.input", lambda mensagem="": "sair" if "volta" in mensagem else "1")
    classificados = _times("A", "B", "C", "D", "E", "F")
    jogador = classificados[2]
    gravadas = []
    assert list(gerar_rodadas(classificados, jogador, ao_gravar_fase_parcial=gravadas.append)) == []
    parcial = gravadas[0]
    financas = {t.id: (t.financas, t.fas) for t in classificados}
    capsys.readouterr()

    simular, chamadas = _partidas_fixas([(3, 0)])
    monkeypatch.setattr(campeonato, "simular_partida", simular)
    _teclado(monkeypatch)
    rodadas = gerar_rodadas(classificados, jogador, fase_parcial=parcial, ao_gravar_fase_parcial=gravadas.append)
    _, confrontos, proximos = next(rodadas)

    saida = capsys.readouterr().out
    assert "Jogo de ida (já disputado)" in saida
    assert "Jogo de volta:" in saida
    assert len(chamadas) == 1  # só a volta do jogador
    registro = registro_da_fase("x", confrontos)
    bots = [c for c in registro["confrontos"] if jogador.id not in c[:2]]
    assert bots == parcial["confrontos"]
    # Pares na ordem do chaveamento: [A,B], [C,D], [E,F].
    assert [{c[0].id, c[1].id} for c in confrontos] == [
        {classificados[0].id, classificados[1].id},
        {classificados[2].id, classificados[3].id},
        {classificados[4].id, classificados[5].id},
    ]
    assert proximos == [c[2] for c in confrontos]
    jogador_e_adversario = {classificados[2].id, classificados[3].id}
    for time in classificados:
        if time.id not in jogador_e_adversario:
            assert (time.financas, time.fas) == financas[time.id]


# --- montar_confrontos_fase com ida e volta (E-023-T11) ---


def test_montar_confrontos_fase_bots_em_ida_e_volta_com_os_pesos(monkeypatch):
    """Os confrontos dos outros saem em tuplas de 6 (ida com `time_a` em
    casa, volta com `time_b`), gols = agregado, pênaltis só no empate e
    com os pesos recebidos."""
    random.seed(5)
    simular_real = campeonato.simular_partida
    vistos = []

    def espiar(mandante, visitante, pesos, rng=None):
        vistos.append(pesos)
        return simular_real(mandante, visitante, pesos, rng)

    monkeypatch.setattr(campeonato, "simular_partida", espiar)
    pesos = Pesos(forca=9, financas=1, torcida=2, mando=8)
    classificados = _times(*[f"T{i}" for i in range(1, 9)])

    _, confrontos, pendente, proximos = montar_confrontos_fase(classificados, classificados[0], pesos=pesos)

    assert len(confrontos) == 3
    assert len(vistos) == 6 and all(p is pesos for p in vistos)
    for time_a, time_b, vencedor, gols_a, gols_b, detalhe in confrontos:
        ida, volta = detalhe["jogos"]
        assert (ida.mandante, ida.visitante) == (time_a, time_b)
        assert (volta.mandante, volta.visitante) == (time_b, time_a)
        assert (gols_a, gols_b) == agregado_do_confronto(ida, volta)
        assert (detalhe["penaltis"] is None) == (gols_a != gols_b)
    assert proximos == [c[2] for c in confrontos]
    assert set(pendente) == {classificados[0], classificados[1]}


def test_montar_confrontos_fase_registra_vitoria_e_eliminacao_dos_bots(monkeypatch):
    simular, _ = _partidas_fixas([(2, 0), (0, 0)])  # time_a vence 2x0 no agregado
    monkeypatch.setattr(campeonato, "simular_partida", simular)
    a, b = _times("A", "B")
    antes = {a.id: (a.financas, a.fas), b.id: (b.financas, b.fas)}

    _, confrontos, _, proximos = montar_confrontos_fase([a, b], rng=random.Random(1))

    time_a, time_b, vencedor = confrontos[0][:3]
    assert vencedor is time_a and proximos == [time_a]
    assert time_a.financas > antes[time_a.id][0]  # registrar_vitoria
    assert time_b.financas == antes[time_b.id][0]
    assert time_b.fas <= antes[time_b.id][1]  # registrar_eliminacao


def test_montar_confrontos_fase_sorteio_de_mando_cobre_as_duas_ordens():
    ordens = set()
    for semente in range(30):
        a, b, c, d = _times("A", "B", "C", "D")
        _, _, pendente, _ = montar_confrontos_fase([a, b, c, d], a, rng=random.Random(semente))
        ordens.add(pendente[0].nome)
    assert ordens == {"A", "B"}


@pytest.mark.parametrize("melhor", [0, 1])
def test_montar_confrontos_fase_final_melhor_campanha_manda_a_volta(melhor):
    """Final (2 times): quem tem mais pontos em `fases_da_temporada` vira
    `time_b` do pendente — mesma regra do terminal."""
    x, y = _times("X", "Y")
    melhor_time = (x, y)[melhor]
    fases = [_fase_com_pontos(melhor_time.id, 2)]

    for semente in range(10):
        _, _, pendente, _ = montar_confrontos_fase(
            [x, y], x, fases_da_temporada=fases, rng=random.Random(semente)
        )
        assert pendente[1] is melhor_time


def test_jogar_proxima_partida_ida_em_casa_do_time_a_e_volta_do_time_b():
    a, b = _times("A", "B")
    rng = random.Random(3)

    ida = campeonato.jogar_proxima_partida((a, b), [], Pesos(), rng)
    volta = campeonato.jogar_proxima_partida((a, b), [ida], Pesos(), rng)

    assert (ida.mandante, ida.visitante) == (a, b)
    assert (volta.mandante, volta.visitante) == (b, a)


def test_jogar_proxima_partida_sem_terceiro_jogo():
    a, b = _times("A", "B")
    jogos = [Partida(a, b, 1, 0), Partida(b, a, 0, 0)]

    with pytest.raises(ValueError):
        campeonato.jogar_proxima_partida((a, b), jogos, Pesos())
    assert len(jogos) == 2


def test_mando_do_proximo_jogo_ida_do_time_a_e_volta_do_time_b():
    a, b = _times("A", "B")
    ida = Partida(a, b, 1, 0)

    assert campeonato.mando_do_proximo_jogo((a, b), []) == (a, b)
    assert campeonato.mando_do_proximo_jogo((a, b), [ida]) == (b, a)


def test_mando_do_proximo_jogo_sem_terceiro_jogo():
    a, b = _times("A", "B")
    jogos = [Partida(a, b, 1, 0), Partida(b, a, 0, 0)]

    with pytest.raises(ValueError):
        campeonato.mando_do_proximo_jogo((a, b), jogos)


def test_agregado_parcial_do_ponto_de_vista_do_time_a():
    a, b = _times("A", "B")
    ida, volta = Partida(a, b, 2, 1), Partida(b, a, 3, 0)

    assert campeonato.agregado_parcial([]) == (0, 0)
    assert campeonato.agregado_parcial([ida]) == (2, 1)
    assert campeonato.agregado_parcial([ida, volta]) == agregado_do_confronto(ida, volta) == (2, 4)
