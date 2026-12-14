"""Repositório do histórico da carreira: temporadas → fases → confrontos.

O histórico em memória (terminal e web) tem o formato:

    [{"temporada": 2026, "campeao": 1,
      "fases": [{"nome_fase": "Final - Copa do Brasil",
                 "confrontos": [[id_a, id_b, id_vencedor, gols_a, gols_b]]}]}]

Aqui ele vira três tabelas ligadas por chave estrangeira.

As fases já jogadas da temporada em andamento (E-014, migração 002) usam o
mesmo formato de `historico[i]["fases"]` e ficam em duas tabelas à parte,
`fases_em_andamento` → `confrontos_em_andamento`
(`gravar_fases_em_andamento`/`ler_fases_em_andamento`).

Partidas de ida e volta (E-023, migração 003): fase nova tem também a chave
`"detalhes"`, alinhada com `"confrontos"` (mesmo tamanho e ordem):

    {"jogos": [[id_mandante, id_visitante, gols_mandante, gols_visitante],
               [...]],
     "penaltis": [pen_a, pen_b] | None}

Os jogos vão para `partidas`/`partidas_em_andamento` (ordem 1 = ida, 2 =
volta) e os pênaltis para `penaltis_a`/`penaltis_b` do confronto. Na
leitura, `"detalhes"` só é remontada para fases em que algum confronto tem
partidas: fase antiga (sem partidas) volta exatamente como antes, sem a
chave. Fora daqui ninguém lê `"detalhes"` direto — use
`estatisticas.detalhe_do_confronto`.

As funções não fazem commit: quem chama decide a transação (`with conn:`).
Todo SQL é constante do módulo; valores sempre por `?`.
"""

import sqlite3

# Fase antiga (sem "detalhes"): sem as colunas de pênaltis, que ficam NULL
# pelo default — o mesmo INSERT de antes da migração 003.
_INSERIR_CONFRONTO = (
    "INSERT INTO confrontos "
    "(fase_id, ordem, time_a_id, time_b_id, vencedor_id, gols_a, gols_b) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)"
)
_INSERIR_CONFRONTO_EM_ANDAMENTO = (
    "INSERT INTO confrontos_em_andamento "
    "(fase_id, ordem, time_a_id, time_b_id, vencedor_id, gols_a, gols_b) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)"
)
# Fase nova (com "detalhes"): o confronto leva também os pênaltis.
_INSERIR_CONFRONTO_COM_PENALTIS = (
    "INSERT INTO confrontos "
    "(fase_id, ordem, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERIR_CONFRONTO_EM_ANDAMENTO_COM_PENALTIS = (
    "INSERT INTO confrontos_em_andamento "
    "(fase_id, ordem, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_INSERIR_PARTIDA = (
    "INSERT INTO partidas "
    "(confronto_id, ordem, mandante_id, visitante_id, gols_mandante, "
    "gols_visitante) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)
_INSERIR_PARTIDA_EM_ANDAMENTO = (
    "INSERT INTO partidas_em_andamento "
    "(confronto_id, ordem, mandante_id, visitante_id, gols_mandante, "
    "gols_visitante) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)
# (confronto antigo, confronto com pênaltis, partida) de cada par de tabelas.
_SQL_HISTORICO = (
    _INSERIR_CONFRONTO, _INSERIR_CONFRONTO_COM_PENALTIS, _INSERIR_PARTIDA,
)
_SQL_EM_ANDAMENTO = (
    _INSERIR_CONFRONTO_EM_ANDAMENTO,
    _INSERIR_CONFRONTO_EM_ANDAMENTO_COM_PENALTIS,
    _INSERIR_PARTIDA_EM_ANDAMENTO,
)

_LER_CONFRONTOS = (
    "SELECT id, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b "
    "FROM confrontos WHERE fase_id = ? ORDER BY ordem"
)
_LER_CONFRONTOS_EM_ANDAMENTO = (
    "SELECT id, time_a_id, time_b_id, vencedor_id, gols_a, gols_b, "
    "penaltis_a, penaltis_b "
    "FROM confrontos_em_andamento WHERE fase_id = ? ORDER BY ordem"
)
_LER_PARTIDAS = (
    "SELECT p.confronto_id, p.mandante_id, p.visitante_id, "
    "p.gols_mandante, p.gols_visitante "
    "FROM partidas AS p JOIN confrontos AS c ON c.id = p.confronto_id "
    "WHERE c.fase_id = ? ORDER BY c.ordem, p.ordem"
)
_LER_PARTIDAS_EM_ANDAMENTO = (
    "SELECT p.confronto_id, p.mandante_id, p.visitante_id, "
    "p.gols_mandante, p.gols_visitante "
    "FROM partidas_em_andamento AS p "
    "JOIN confrontos_em_andamento AS c ON c.id = p.confronto_id "
    "WHERE c.fase_id = ? ORDER BY c.ordem, p.ordem"
)


def _inserir_confrontos(conn: sqlite3.Connection, sqls: tuple[str, str, str],
                        fase_id: int, fase: dict) -> None:
    """Insere os confrontos de uma fase com `ordem` 1..N e, se a fase tiver
    `"detalhes"`, os jogos de cada confronto (`ordem` 1 = ida, 2 = volta) e
    os pênaltis.

    `sqls` é sempre `_SQL_HISTORICO` ou `_SQL_EM_ANDAMENTO` (constantes
    deste módulo). Fase sem `"detalhes"` (formato antigo) fica com
    pênaltis NULL e sem partidas. `"detalhes"` com tamanho diferente de
    `"confrontos"` → `ValueError`, antes de gravar qualquer confronto da
    fase.
    """
    sql_confronto, sql_confronto_com_penaltis, sql_partida = sqls
    confrontos = fase["confrontos"]
    detalhes = fase.get("detalhes")

    if detalhes is None:
        conn.executemany(
            sql_confronto,
            [
                (fase_id, ordem_confronto, *confronto)
                for ordem_confronto, confronto in enumerate(confrontos, start=1)
            ],
        )
        return

    if len(detalhes) != len(confrontos):
        raise ValueError(
            "A fase {!r} tem {} confrontos e {} detalhes; precisam ter o "
            "mesmo tamanho.".format(fase["nome_fase"], len(confrontos), len(detalhes))
        )

    partidas = []
    for ordem_confronto, (confronto, detalhe) in enumerate(
        zip(confrontos, detalhes), start=1
    ):
        penaltis = detalhe.get("penaltis")
        penaltis_a, penaltis_b = penaltis if penaltis is not None else (None, None)
        # Um INSERT por confronto: o id dele (lastrowid) liga as partidas.
        cursor = conn.execute(
            sql_confronto_com_penaltis,
            (fase_id, ordem_confronto, *confronto, penaltis_a, penaltis_b),
        )
        partidas.extend(
            (cursor.lastrowid, ordem_jogo, *jogo)
            for ordem_jogo, jogo in enumerate(detalhe["jogos"], start=1)
        )
    conn.executemany(sql_partida, partidas)


def _ler_fase(conn: sqlite3.Connection, sql_confrontos: str,
              sql_partidas: str, fase_id: int, nome: str) -> dict:
    """Monta o dict de uma fase: `nome_fase`, `confrontos` e, só se algum
    confronto tiver partidas, `detalhes`.

    `sql_confrontos`/`sql_partidas` são sempre constantes `_LER_*` deste
    módulo.
    """
    linhas_confrontos = conn.execute(sql_confrontos, (fase_id,)).fetchall()
    fase = {
        "nome_fase": nome,
        "confrontos": [
            [linha["time_a_id"], linha["time_b_id"], linha["vencedor_id"],
             linha["gols_a"], linha["gols_b"]]
            for linha in linhas_confrontos
        ],
    }

    jogos_por_confronto: dict[int, list[list[int]]] = {}
    for linha in conn.execute(sql_partidas, (fase_id,)).fetchall():
        jogos_por_confronto.setdefault(linha["confronto_id"], []).append([
            linha["mandante_id"], linha["visitante_id"],
            linha["gols_mandante"], linha["gols_visitante"],
        ])
    if not jogos_por_confronto:
        # Fase antiga (jogo único): volta igual ao dict de antes, sem a chave.
        return fase

    fase["detalhes"] = [
        {
            "jogos": jogos_por_confronto.get(linha["id"], []),
            "penaltis": (
                None if linha["penaltis_a"] is None
                else [linha["penaltis_a"], linha["penaltis_b"]]
            ),
        }
        for linha in linhas_confrontos
    ]
    return fase


def gravar_historico(conn: sqlite3.Connection, historico: list[dict]) -> None:
    """Substitui o histórico gravado pelo `historico` recebido (retrato
    completo).

    Apaga todas as temporadas — o `ON DELETE CASCADE` leva junto as fases,
    os confrontos e as partidas — e reinsere tudo na ordem da lista. Fases e
    confrontos ganham `ordem` 1..N na ordem em que aparecem; fase com
    `"detalhes"` grava também os jogos e os pênaltis de cada confronto.
    """
    conn.execute("DELETE FROM temporadas")
    for temporada in historico:
        cursor = conn.execute(
            "INSERT INTO temporadas (ano, campeao_id) VALUES (?, ?)",
            (temporada["temporada"], temporada["campeao"]),
        )
        temporada_id = cursor.lastrowid
        for ordem_fase, fase in enumerate(temporada["fases"], start=1):
            cursor = conn.execute(
                "INSERT INTO fases (temporada_id, ordem, nome) VALUES (?, ?, ?)",
                (temporada_id, ordem_fase, fase["nome_fase"]),
            )
            _inserir_confrontos(conn, _SQL_HISTORICO, cursor.lastrowid, fase)


def ler_historico(conn: sqlite3.Connection) -> list[dict]:
    """Lê o histórico no mesmo formato da memória (confrontos como listas).

    Temporadas na ordem em que foram gravadas; fases e confrontos pela
    coluna `ordem`. Fase com partidas ganha `"detalhes"`; fase antiga volta
    sem a chave. Poucas consultas por fase: fácil de ler, e o volume é
    pequeno (~31 confrontos por temporada).
    """
    historico = []
    temporadas = conn.execute(
        "SELECT id, ano, campeao_id FROM temporadas ORDER BY id"
    ).fetchall()
    for linha_temporada in temporadas:
        linhas_fases = conn.execute(
            "SELECT id, nome FROM fases WHERE temporada_id = ? ORDER BY ordem",
            (linha_temporada["id"],),
        ).fetchall()
        fases = [
            _ler_fase(conn, _LER_CONFRONTOS, _LER_PARTIDAS,
                      linha_fase["id"], linha_fase["nome"])
            for linha_fase in linhas_fases
        ]
        historico.append({
            "temporada": linha_temporada["ano"],
            "campeao": linha_temporada["campeao_id"],
            "fases": fases,
        })
    return historico


def gravar_fases_em_andamento(conn: sqlite3.Connection, fases: list[dict]) -> None:
    """Substitui as fases gravadas da temporada em andamento por `fases`
    (retrato completo, mesmo formato de `historico[i]["fases"]`).

    Apaga todas as fases em andamento — o `ON DELETE CASCADE` leva junto os
    confrontos e as partidas — e reinsere na ordem da lista (`ordem` 1..N).
    Fase com `"detalhes"` grava também os jogos e os pênaltis. Lista vazia
    só apaga.
    """
    conn.execute("DELETE FROM fases_em_andamento")
    for ordem_fase, fase in enumerate(fases, start=1):
        cursor = conn.execute(
            "INSERT INTO fases_em_andamento (ordem, nome) VALUES (?, ?)",
            (ordem_fase, fase["nome_fase"]),
        )
        _inserir_confrontos(conn, _SQL_EM_ANDAMENTO, cursor.lastrowid, fase)


def ler_fases_em_andamento(conn: sqlite3.Connection) -> list[dict]:
    """Lê as fases da temporada em andamento pela `ordem`, no mesmo formato
    de `ler_historico()[i]["fases"]` (confrontos como listas; `"detalhes"`
    só nas fases com partidas). Sem fases gravadas → `[]`.
    """
    linhas_fases = conn.execute(
        "SELECT id, nome FROM fases_em_andamento ORDER BY ordem"
    ).fetchall()
    return [
        _ler_fase(conn, _LER_CONFRONTOS_EM_ANDAMENTO, _LER_PARTIDAS_EM_ANDAMENTO,
                  linha_fase["id"], linha_fase["nome"])
        for linha_fase in linhas_fases
    ]
