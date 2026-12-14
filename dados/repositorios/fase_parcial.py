"""Repositório da fase parcial: a fase em jogo salva no meio (E-023).

Quando o jogador termina o jogo de ida (ou a volta empatada, com os
pênaltis ainda por bater), o save guarda a fase em jogo para que, ao
carregar, a carreira continue de onde parou sem resimular os bots. Formato
em memória:

    {"nome_fase": "Quartas de final - Copa do Brasil",
     "confrontos": [[id_a, id_b, id_vencedor, gols_a, gols_b], ...],
     "detalhes": [{"jogos": [[id_mandante, id_visitante, gols_mandante,
                              gols_visitante], [...]],
                   "penaltis": [pen_a, pen_b] | None}, ...],
     "pendente": {"id_a": 1, "id_b": 2,
                  "ida": [gols_a, gols_b],
                  "volta": [gols_a, gols_b] | None}}

`confrontos`/`detalhes` são só os confrontos dos bots já decididos (como
numa fase nova do histórico: `detalhes` alinhada com `confrontos`, gols =
agregado). `pendente` é o confronto do jogador: `id_a` manda a ida e
`volta=None` = volta ainda não jogada. O bye não é gravado aqui: ele sai
dos `classificados` da carreira (o último em total ímpar).

Tabelas (migração 003): `fase_parcial` (linha única, `id = 1`),
`confrontos_fase_parcial` e `partidas_fase_parcial` (cascata). Ids de time
sem FK, como no resto do histórico: a identidade vem do catálogo.

As funções não fazem commit: quem chama decide a transação (`with conn:`).
Todo SQL é constante do módulo; valores sempre por `?`.
"""

import sqlite3

_APAGAR_FASE_PARCIAL = "DELETE FROM fase_parcial"
# O ON DELETE CASCADE leva junto as partidas_fase_parcial.
_APAGAR_CONFRONTOS = "DELETE FROM confrontos_fase_parcial"
_INSERIR_FASE_PARCIAL = (
    "INSERT INTO fase_parcial "
    "(id, nome, time_a_id, time_b_id, gols_ida_a, gols_ida_b, "
    "gols_volta_a, gols_volta_b) "
    "VALUES (1, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERIR_CONFRONTO = (
    "INSERT INTO confrontos_fase_parcial "
    "(ordem, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERIR_PARTIDA = (
    "INSERT INTO partidas_fase_parcial "
    "(confronto_id, ordem, mandante_id, visitante_id, gols_mandante, "
    "gols_visitante) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)

_LER_FASE_PARCIAL = (
    "SELECT nome, time_a_id, time_b_id, gols_ida_a, gols_ida_b, "
    "gols_volta_a, gols_volta_b "
    "FROM fase_parcial WHERE id = 1"
)
_LER_CONFRONTOS = (
    "SELECT id, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b "
    "FROM confrontos_fase_parcial ORDER BY ordem"
)
_LER_PARTIDAS = (
    "SELECT p.confronto_id, p.mandante_id, p.visitante_id, "
    "p.gols_mandante, p.gols_visitante "
    "FROM partidas_fase_parcial AS p "
    "JOIN confrontos_fase_parcial AS c ON c.id = p.confronto_id "
    "ORDER BY c.ordem, p.ordem"
)


def gravar_fase_parcial(conn: sqlite3.Connection, fase_parcial: dict | None) -> None:
    """Substitui a fase parcial gravada por `fase_parcial` (formato do
    módulo). `None` só apaga a anterior.

    `"detalhes"` com tamanho diferente de `"confrontos"` → `ValueError`
    antes de gravar qualquer linha nova (a fase anterior já foi apagada
    dentro da transação de quem chamou; o rollback dela a devolve).
    Valores inválidos (gols negativos, volta com um gol só, mesmo time dos
    dois lados...) caem nos `CHECK` da migração 003 como
    `sqlite3.IntegrityError`.
    """
    conn.execute(_APAGAR_FASE_PARCIAL)
    conn.execute(_APAGAR_CONFRONTOS)
    if fase_parcial is None:
        return

    confrontos = fase_parcial["confrontos"]
    detalhes = fase_parcial["detalhes"]
    if len(detalhes) != len(confrontos):
        raise ValueError(
            "A fase parcial {!r} tem {} confrontos e {} detalhes; precisam "
            "ter o mesmo tamanho.".format(
                fase_parcial["nome_fase"], len(confrontos), len(detalhes)
            )
        )

    pendente = fase_parcial["pendente"]
    gols_ida_a, gols_ida_b = pendente["ida"]
    volta = pendente["volta"]
    gols_volta_a, gols_volta_b = volta if volta is not None else (None, None)
    conn.execute(
        _INSERIR_FASE_PARCIAL,
        (fase_parcial["nome_fase"], pendente["id_a"], pendente["id_b"],
         gols_ida_a, gols_ida_b, gols_volta_a, gols_volta_b),
    )

    partidas = []
    for ordem_confronto, (confronto, detalhe) in enumerate(
        zip(confrontos, detalhes), start=1
    ):
        penaltis = detalhe["penaltis"]
        penaltis_a, penaltis_b = penaltis if penaltis is not None else (None, None)
        # Um INSERT por confronto: o id dele (lastrowid) liga as partidas.
        cursor = conn.execute(
            _INSERIR_CONFRONTO,
            (ordem_confronto, *confronto, penaltis_a, penaltis_b),
        )
        partidas.extend(
            (cursor.lastrowid, ordem_jogo, *jogo)
            for ordem_jogo, jogo in enumerate(detalhe["jogos"], start=1)
        )
    conn.executemany(_INSERIR_PARTIDA, partidas)


def ler_fase_parcial(conn: sqlite3.Connection) -> dict | None:
    """Lê a fase parcial no formato do módulo (listas, não tuplas), ou
    `None` se não houver nenhuma gravada. `"detalhes"` vem sempre,
    alinhada com `"confrontos"` (`[]` quando não há bots decididos).
    """
    linha = conn.execute(_LER_FASE_PARCIAL).fetchone()
    if linha is None:
        return None

    linhas_confrontos = conn.execute(_LER_CONFRONTOS).fetchall()
    jogos_por_confronto: dict[int, list[list[int]]] = {}
    for linha_partida in conn.execute(_LER_PARTIDAS).fetchall():
        jogos_por_confronto.setdefault(linha_partida["confronto_id"], []).append([
            linha_partida["mandante_id"], linha_partida["visitante_id"],
            linha_partida["gols_mandante"], linha_partida["gols_visitante"],
        ])

    volta = (
        None if linha["gols_volta_a"] is None
        else [linha["gols_volta_a"], linha["gols_volta_b"]]
    )
    return {
        "nome_fase": linha["nome"],
        "confrontos": [
            [confronto["time_a_id"], confronto["time_b_id"],
             confronto["vencedor_id"], confronto["gols_a"], confronto["gols_b"]]
            for confronto in linhas_confrontos
        ],
        "detalhes": [
            {
                "jogos": jogos_por_confronto.get(confronto["id"], []),
                "penaltis": (
                    None if confronto["penaltis_a"] is None
                    else [confronto["penaltis_a"], confronto["penaltis_b"]]
                ),
            }
            for confronto in linhas_confrontos
        ],
        "pendente": {
            "id_a": linha["time_a_id"],
            "id_b": linha["time_b_id"],
            "ida": [linha["gols_ida_a"], linha["gols_ida_b"]],
            "volta": volta,
        },
    }
