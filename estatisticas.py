"""Estatísticas da carreira (E-019).

Funções puras sobre o formato de ids do histórico — sem `Equipe`, sem I/O e
sem nada da web. Cada "temporada" é um dict no formato gravado em
`historico`:

    {"temporada": 2026, "campeao": id_campeao_ou_None,
     "fases": [{"nome_fase": "Final - Copa X",
                "confrontos": [[id_a, id_b, id_vencedor, gols_a, gols_b]]}]}

A temporada em andamento entra como mais um item, com `"campeao": None`.

Fase do formato ida e volta (E-023) ganha a chave `"detalhes"`, alinhada
com `"confrontos"` (mesmo tamanho e ordem):

    {"jogos": [[id_mandante, id_visitante, gols_mandante, gols_visitante],
               [...]],
     "penaltis": [pen_a, pen_b] | None}

Nela `gols_a`/`gols_b` do confronto são o agregado dos 2 jogos; em fase
antiga (sem `"detalhes"`) são os pênaltis do jogo único. Ninguém lê
`"detalhes"` direto: use `detalhe_do_confronto`.

Dois níveis de leitura do histórico de um time:

- `confrontos_do_time` — um item por CONFRONTO (quem passou de fase), com
  os gols do confronto como gravados (agregado na fase nova, pênaltis na
  antiga).
- `partidas_do_time` — um item por JOGO (ida e volta separados), base de
  `resumo_da_carreira`. Confronto antigo vira 1 jogo sem gols (vitória de
  quem passou, derrota de quem caiu), porque os gols antigos eram de
  pênalti.
"""

from collections.abc import Iterator

SEPARADOR_CAMPEONATO = " - "
CASAS_DECIMAIS_APROVEITAMENTO = 1
PONTOS_VITORIA = 3
PONTOS_EMPATE = 1
PONTOS_DERROTA = 0
VITORIA = "vitoria"
EMPATE = "empate"
DERROTA = "derrota"
ROTULO_CAMPEAO = "Campeão"
ROTULO_VICE = "Vice-campeão"
ROTULO_EM_ANDAMENTO = "Em andamento"
ROTULO_NAO_REGISTRADA = "Não registrada"
PROFUNDIDADE_CAMPEAO = 0


def nome_fase_curto(nome_fase: str) -> str:
    """Tira o sufixo `" - <campeonato>"` do nome da fase gravado."""
    return nome_fase.split(SEPARADOR_CAMPEONATO)[0]


def confrontos_do_time(
    temporadas: list[dict], id_time: int
) -> Iterator[tuple[int, str, int, bool, int, int]]:
    """Produz cada confronto de `id_time`, na ordem (temporada, fase).

    Cada item é `(temporada, nome_fase_curto, id_adversario, venceu,
    gols_pro, gols_contra)`, com os gols do ponto de vista do time (trocados
    quando ele é o `id_b` do confronto). Os gols são os do confronto como
    gravados (agregado na fase nova, pênaltis na antiga); para estatística
    por jogo use `partidas_do_time`.
    """
    for temporada in temporadas:
        for fase in temporada.get("fases", []):
            nome_fase = nome_fase_curto(fase["nome_fase"])
            for id_a, id_b, id_vencedor, gols_a, gols_b in fase["confrontos"]:
                if id_a == id_time:
                    id_adversario, gols_pro, gols_contra = id_b, gols_a, gols_b
                elif id_b == id_time:
                    id_adversario, gols_pro, gols_contra = id_a, gols_b, gols_a
                else:
                    continue
                yield (
                    temporada["temporada"],
                    nome_fase,
                    id_adversario,
                    id_vencedor == id_time,
                    gols_pro,
                    gols_contra,
                )


def _resultado(gols_pro: int, gols_contra: int) -> str:
    """`VITORIA`, `EMPATE` ou `DERROTA` pelo placar de UM jogo."""
    if gols_pro > gols_contra:
        return VITORIA
    if gols_pro == gols_contra:
        return EMPATE
    return DERROTA


def partidas_do_time(
    temporadas: list[dict], id_time: int
) -> Iterator[tuple[int, str, int, str, int, int]]:
    """Produz cada JOGO de `id_time`, na ordem (temporada, fase, jogo).

    Cada item é `(temporada, nome_fase_curto, id_adversario, resultado,
    gols_pro, gols_contra)`, com `resultado` em `VITORIA`/`EMPATE`/
    `DERROTA` pelo placar do jogo (pênaltis não mudam o resultado). Fase
    nova (ida e volta) dá 2 jogos por confronto; confronto antigo (jogo
    único decidido nos pênaltis) dá 1 jogo com 0 x 0 de gols, vitória de
    quem passou e derrota de quem caiu.
    """
    for temporada in temporadas:
        for fase in temporada.get("fases", []):
            nome_fase = nome_fase_curto(fase["nome_fase"])
            for indice, confronto in enumerate(fase["confrontos"]):
                id_a, id_b, id_vencedor = confronto[:3]
                if id_time not in (id_a, id_b):
                    continue
                id_adversario = id_b if id_a == id_time else id_a
                detalhe = detalhe_do_confronto(fase, indice)
                if detalhe["jogo_unico"]:
                    resultado = VITORIA if id_vencedor == id_time else DERROTA
                    yield (
                        temporada["temporada"], nome_fase, id_adversario,
                        resultado, 0, 0,
                    )
                    continue
                for id_mandante, _, gols_m, gols_v in detalhe["jogos"]:
                    if id_mandante == id_time:
                        gols_pro, gols_contra = gols_m, gols_v
                    else:
                        gols_pro, gols_contra = gols_v, gols_m
                    yield (
                        temporada["temporada"], nome_fase, id_adversario,
                        _resultado(gols_pro, gols_contra),
                        gols_pro, gols_contra,
                    )


def resumo_da_carreira(temporadas: list[dict], id_time: int) -> dict:
    """Resume a carreira de `id_time` nas `temporadas` recebidas (E-023).

    Devolve `{"jogos", "vitorias", "empates", "derrotas", "aproveitamento",
    "gols_marcados", "gols_sofridos", "titulos"}`, contando JOGOS (ver
    `partidas_do_time`): gols são só de partida (nunca de pênalti) e
    `aproveitamento` é por pontos — `pontos / (3 * jogos) * 100` com 1
    casa decimal, ou `None` sem jogos. `titulos` conta as temporadas com
    `campeao == id_time` (temporada em andamento, com `campeao` `None`,
    nunca conta).
    """
    contagem = {VITORIA: 0, EMPATE: 0, DERROTA: 0}
    gols_marcados = gols_sofridos = 0
    for _, _, _, resultado, gols_pro, gols_contra in partidas_do_time(
        temporadas, id_time
    ):
        contagem[resultado] += 1
        gols_marcados += gols_pro
        gols_sofridos += gols_contra

    jogos = sum(contagem.values())
    pontos = (
        contagem[VITORIA] * PONTOS_VITORIA
        + contagem[EMPATE] * PONTOS_EMPATE
        + contagem[DERROTA] * PONTOS_DERROTA
    )
    aproveitamento = (
        round(
            pontos / (PONTOS_VITORIA * jogos) * 100,
            CASAS_DECIMAIS_APROVEITAMENTO,
        )
        if jogos
        else None
    )
    titulos = sum(
        1 for temporada in temporadas if temporada.get("campeao") == id_time
    )
    return {
        "jogos": jogos,
        "vitorias": contagem[VITORIA],
        "empates": contagem[EMPATE],
        "derrotas": contagem[DERROTA],
        "aproveitamento": aproveitamento,
        "gols_marcados": gols_marcados,
        "gols_sofridos": gols_sofridos,
        "titulos": titulos,
    }


def _campanha(
    temporada: dict, rotulo: str, profundidade: int | None
) -> dict:
    """Monta o dict de retorno de `campanha_na_temporada`."""
    return {
        "temporada": temporada["temporada"],
        "rotulo": rotulo,
        "campeao": temporada.get("campeao"),
        "profundidade": profundidade,
    }


def campanha_na_temporada(temporada: dict, id_time: int) -> dict:
    """Diz até onde `id_time` chegou numa temporada.

    Devolve `{"temporada", "rotulo", "campeao", "profundidade"}`.
    `profundidade` é o número de confrontos da fase em que o time caiu
    (menor = foi mais longe; 0 = campeão) ou `None` quando não dá para
    julgar: temporada em andamento com o time ainda vivo ("Em andamento")
    ou concluída sem nenhuma derrota registrada do time ("Não registrada",
    fases perdidas ao retomar no meio — ID-014). O campeão vale mesmo sem
    nenhum jogo registrado.
    """
    if temporada.get("campeao") == id_time and id_time is not None:
        return _campanha(temporada, ROTULO_CAMPEAO, PROFUNDIDADE_CAMPEAO)

    fases = temporada.get("fases", [])
    concluida = temporada.get("campeao") is not None
    for indice, fase in enumerate(fases):
        for id_a, id_b, id_vencedor, _, _ in fase["confrontos"]:
            if id_time in (id_a, id_b) and id_vencedor != id_time:
                profundidade = len(fase["confrontos"])
                if concluida and indice == len(fases) - 1:
                    return _campanha(temporada, ROTULO_VICE, profundidade)
                rotulo = f"Eliminado na {nome_fase_curto(fase['nome_fase'])}"
                return _campanha(temporada, rotulo, profundidade)

    rotulo = ROTULO_NAO_REGISTRADA if concluida else ROTULO_EM_ANDAMENTO
    return _campanha(temporada, rotulo, None)


def melhor_campanha(campanhas: list[dict]) -> dict | None:
    """Escolhe a campanha de menor `profundidade` (a que foi mais longe).

    Devolve `{"rotulo", "temporadas"}`; empates juntam as temporadas na
    ordem recebida (o rótulo é o da primeira). Campanhas com `profundidade`
    `None` ("Em andamento", "Não registrada") são ignoradas; sem nenhuma
    julgável, devolve `None`.
    """
    julgaveis = [c for c in campanhas if c["profundidade"] is not None]
    if not julgaveis:
        return None
    melhor = min(julgaveis, key=lambda campanha: campanha["profundidade"])
    return {
        "rotulo": melhor["rotulo"],
        "temporadas": [
            c["temporada"]
            for c in julgaveis
            if c["profundidade"] == melhor["profundidade"]
        ],
    }


def confronto_da_final(temporada: dict) -> dict | None:
    """Devolve a partida da final de uma temporada concluída (E-022).

    Formato: `{"id_a", "id_b", "id_vencedor", "gols_a", "gols_b", "jogos",
    "penaltis", "jogo_unico"}`; as 3 últimas vêm de `detalhe_do_confronto`
    (E-023): final nova traz os 2 jogos, `gols_a`/`gols_b` = agregado e
    `penaltis` `[pen_a, pen_b]` ou `None`; final de save antigo traz
    `"jogos": []`, `"jogo_unico": True` e os pênaltis também em
    `gols_a`/`gols_b`. Só
    devolve quando a temporada tem campeão, a última fase tem exatamente 1
    confronto e o vencedor dele é o campeão; senão (sem fases, em andamento,
    histórico incompleto) devolve `None`. Não altera o dict recebido.
    """
    campeao = temporada.get("campeao")
    fases = temporada.get("fases", [])
    if campeao is None or not fases:
        return None
    confrontos = fases[-1]["confrontos"]
    if len(confrontos) != 1:
        return None
    id_a, id_b, id_vencedor, gols_a, gols_b = confrontos[0][:5]
    if id_vencedor != campeao:
        return None
    detalhe = detalhe_do_confronto(fases[-1], 0)
    return {
        "id_a": id_a,
        "id_b": id_b,
        "id_vencedor": id_vencedor,
        "gols_a": gols_a,
        "gols_b": gols_b,
        "jogos": detalhe["jogos"],
        "penaltis": detalhe["penaltis"],
        "jogo_unico": detalhe["jogo_unico"],
    }


def detalhe_do_confronto(fase: dict, indice: int) -> dict:
    """Devolve os jogos e os pênaltis do confronto `indice` da `fase` (E-023).

    Formato: `{"jogos", "penaltis", "jogo_unico"}`. Fase antiga (sem
    `"detalhes"`) vira `{"jogos": [], "penaltis": [gols_a, gols_b],
    "jogo_unico": True}`, porque os gols dela eram de pênalti; fase nova
    devolve o item de `"detalhes"` com `"jogo_unico": False`. Índice fora
    de `fase["confrontos"]` (inclusive negativo) levanta `IndexError`.
    Devolve listas novas: não altera nem expõe o dict recebido.
    """
    confrontos = fase["confrontos"]
    if not 0 <= indice < len(confrontos):
        raise IndexError(
            f"Confronto {indice} não existe na fase "
            f"(ela tem {len(confrontos)})."
        )

    detalhes = fase.get("detalhes")
    if detalhes is None:
        _, _, _, gols_a, gols_b = confrontos[indice]
        return {"jogos": [], "penaltis": [gols_a, gols_b], "jogo_unico": True}

    detalhe = detalhes[indice]
    penaltis = detalhe.get("penaltis")
    return {
        "jogos": [list(jogo) for jogo in detalhe["jogos"]],
        "penaltis": list(penaltis) if penaltis is not None else None,
        "jogo_unico": False,
    }


def pontos_na_temporada(
    fases: list[dict], id_time: int
) -> tuple[int, int, int]:
    """Campanha de `id_time` nas `fases`: `(pontos, saldo, gols_marcados)`.

    Conta cada JOGO (ida e volta separados): vitória 3, empate 1, derrota
    0, como mandante ou visitante. Pênaltis não dão ponto nem gol. Só fases
    com `"detalhes"` contam (as antigas não têm placar de partida). A tupla
    é comparável direto (`max`, `<`) para decidir o mando da final.
    """
    pontos = gols_marcados = gols_sofridos = 0
    for fase in fases:
        for detalhe in fase.get("detalhes") or []:
            for id_mandante, id_visitante, gols_m, gols_v in detalhe["jogos"]:
                if id_mandante == id_time:
                    gols_pro, gols_contra = gols_m, gols_v
                elif id_visitante == id_time:
                    gols_pro, gols_contra = gols_v, gols_m
                else:
                    continue
                if gols_pro > gols_contra:
                    pontos += PONTOS_VITORIA
                elif gols_pro == gols_contra:
                    pontos += PONTOS_EMPATE
                else:
                    pontos += PONTOS_DERROTA
                gols_marcados += gols_pro
                gols_sofridos += gols_contra
    return pontos, gols_marcados - gols_sofridos, gols_marcados


def temporada_completa(temporada: dict, total_times: int) -> bool:
    """Diz se a primeira fase registrada é mesmo a primeira do torneio.

    Com `total_times` times, a primeira fase tem `total_times // 2`
    confrontos (o ímpar avança direto). Menos que isso = fases perdidas ao
    retomar a carreira no meio (ID-014). Sem fases ou com até 1 time não há
    o que julgar → `True`.
    """
    fases = temporada.get("fases", [])
    if total_times <= 1 or not fases:
        return True
    return len(fases[0]["confrontos"]) == total_times // 2
