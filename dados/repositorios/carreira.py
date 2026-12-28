"""Repositório da carreira: linha da `carreira`, `times` e `classificados`.

A tabela `times` guarda o "retrato" dos times da carreira (uma linha por
time, pelo id fixo do catálogo): o elenco inteiro do campeonato, com a
evolução de cada um, inclusive dos eliminados e entre temporadas (E-024).
Save antigo, ou gravado sem `elenco`, só tem o time escolhido e os
classificados da temporada em andamento. O esquema é o mesmo nos dois casos.
`gravar_carreira` regrava tudo a cada chamada (retrato completo) e
`ler_carreira` devolve objetos `Equipe`. O catálogo efetivo do adm NÃO é
aplicado aqui — isso é trabalho de quem chama (`persistencia.py`).

A linha da `carreira` também guarda os pesos do motor de partida
(`peso_forca`, `peso_financas`, `peso_torcida`, `peso_mando`, migração 003,
E-023), lidos e gravados como `partida.Pesos`.

Nenhuma função faz commit: a transação é de quem orquestra (`with conn:`).
"""

import json
import sqlite3

from equipe import Equipe
from partida import Pesos

_INSERIR_TIME = (
    "INSERT INTO times (id, nome, financas, fas, titulos, forca, cores) "
    "VALUES (?, ?, ?, ?, ?, ?, ?)"
)

# Time que vem em mais de um lugar vira uma linha só, e vale o último
# gravado: classificado > escolhido > elenco (o classificado é o objeto que
# ganha finanças/fãs nas partidas).
_INSERIR_OU_ATUALIZAR_TIME = (
    "INSERT INTO times (id, nome, financas, fas, titulos, forca, cores) "
    "VALUES (?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(id) DO UPDATE SET "
    "nome = excluded.nome, financas = excluded.financas, fas = excluded.fas, "
    "titulos = excluded.titulos, forca = excluded.forca, cores = excluded.cores"
)


_INSERIR_CARREIRA = (
    "INSERT INTO carreira (id, campeonato, temporada, time_escolhido_id, chaveamento_sorteado) "
    "VALUES (1, ?, ?, ?, ?)"
)

# Com pesos: grava também as 4 colunas da migração 003.
_INSERIR_CARREIRA_COM_PESOS = (
    "INSERT INTO carreira (id, campeonato, temporada, time_escolhido_id, chaveamento_sorteado, "
    "peso_forca, peso_financas, peso_torcida, peso_mando) "
    "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)"
)

_COLUNAS_DE_PESO = ("peso_forca", "peso_financas", "peso_torcida", "peso_mando")


def _conferir_ids(times):
    """Levanta ValueError se algum time não tiver id (antes de qualquer SQL)."""
    for time in times:
        if time.id is None:
            raise ValueError(f"Time sem id não pode ser salvo na carreira: {time.nome}")


def _time_para_linha(time):
    """Converte uma `Equipe` na tupla de parâmetros de `times`."""
    cores = json.dumps(time.cores) if time.cores is not None else None
    return (time.id, time.nome, time.financas, time.fas, time.titulos, time.forca, cores)


def _linha_para_time(linha):
    """Converte uma linha de `times` (sqlite3.Row) numa `Equipe` nova."""
    cores = json.loads(linha["cores"]) if linha["cores"] is not None else None
    return Equipe(
        linha["nome"],
        financas=linha["financas"],
        fas=linha["fas"],
        titulos=linha["titulos"],
        forca=linha["forca"],
        cores=cores,
        id=linha["id"],
    )


def gravar_carreira(
    conn: sqlite3.Connection,
    campeonato: str,
    temporada: int,
    time_escolhido: Equipe,
    classificados: list[Equipe] | None,
    pesos: Pesos | None = None,
    elenco: list[Equipe] | None = None,
) -> None:
    """Regrava a carreira inteira (retrato completo). Não faz commit.

    `classificados=None` = temporada nova, chaveamento ainda não sorteado.
    `pesos` = pesos do motor de partida da carreira, gravados nas 4 colunas
    `peso_*`. `None` não menciona essas colunas e o banco aplica o
    `DEFAULT` (5 = `Pesos()`); isso também permite gravar num banco ainda
    sem a migração 003 (testes de migração).
    `elenco` = todos os times do campeonato, gravados também em `times`;
    `None` grava só o escolhido e os classificados (e apaga os demais, se
    o save anterior os tinha). Time em mais de um lugar: vale classificado
    > escolhido > elenco. Time sem id → ValueError antes de qualquer SQL.
    """
    lista_classificados = list(classificados) if classificados is not None else []
    lista_elenco = list(elenco) if elenco is not None else []
    _conferir_ids([*lista_elenco, time_escolhido, *lista_classificados])

    # Ordem por causa das chaves estrangeiras: quem aponta para `times`
    # (classificados, carreira) sai antes.
    conn.execute("DELETE FROM classificados")
    conn.execute("DELETE FROM carreira")
    conn.execute("DELETE FROM times")

    conn.executemany(_INSERIR_TIME, [_time_para_linha(time) for time in lista_elenco])
    conn.execute(_INSERIR_OU_ATUALIZAR_TIME, _time_para_linha(time_escolhido))
    conn.executemany(
        _INSERIR_OU_ATUALIZAR_TIME,
        [_time_para_linha(time) for time in lista_classificados],
    )
    parametros = (campeonato, temporada, time_escolhido.id, 0 if classificados is None else 1)
    if pesos is None:
        conn.execute(_INSERIR_CARREIRA, parametros)
    else:
        conn.execute(
            _INSERIR_CARREIRA_COM_PESOS,
            (*parametros, pesos.forca, pesos.financas, pesos.torcida, pesos.mando),
        )
    conn.executemany(
        "INSERT INTO classificados (posicao, time_id) VALUES (?, ?)",
        [(posicao, time.id) for posicao, time in enumerate(lista_classificados, start=1)],
    )


def ler_carreira(conn: sqlite3.Connection) -> dict | None:
    """Lê a carreira gravada, ou None se não houver linha em `carreira`.

    Devolve {"campeonato", "temporada", "time_escolhido": Equipe,
    "classificados": list[Equipe] | None, "elenco": list[Equipe],
    "pesos": Pesos}. `elenco` são todas as linhas de `times`, por id. O
    escolhido, cada classificado e cada time do elenco são objetos `Equipe`
    separados (iguais por id quando for o mesmo time); quem unifica é
    `persistencia.carregar_jogo_salvo`. Banco ainda sem a migração 003 (sem as colunas
    `peso_*`) devolve `Pesos()`.
    """
    carreira = conn.execute(
        "SELECT campeonato, temporada, time_escolhido_id, chaveamento_sorteado "
        "FROM carreira WHERE id = 1"
    ).fetchone()
    if carreira is None:
        return None

    linha_escolhido = conn.execute(
        "SELECT id, nome, financas, fas, titulos, forca, cores "
        "FROM times WHERE id = ?",
        (carreira["time_escolhido_id"],),
    ).fetchone()

    classificados = None
    if carreira["chaveamento_sorteado"]:
        linhas = conn.execute(
            "SELECT times.id, times.nome, times.financas, times.fas, "
            "times.titulos, times.forca, times.cores "
            "FROM classificados JOIN times ON times.id = classificados.time_id "
            "ORDER BY classificados.posicao"
        ).fetchall()
        classificados = [_linha_para_time(linha) for linha in linhas]

    linhas_elenco = conn.execute(
        "SELECT id, nome, financas, fas, titulos, forca, cores FROM times ORDER BY id"
    ).fetchall()

    return {
        "campeonato": carreira["campeonato"],
        "temporada": carreira["temporada"],
        "time_escolhido": _linha_para_time(linha_escolhido),
        "classificados": classificados,
        "elenco": [_linha_para_time(linha) for linha in linhas_elenco],
        "pesos": _ler_pesos(conn),
    }


def _ler_pesos(conn: sqlite3.Connection) -> Pesos:
    """Lê os pesos da linha da carreira (que precisa existir).

    Banco numa versão anterior à 003 (só acontece antes de `migrar`, por
    exemplo nos testes de migração) não tem as colunas → `Pesos()`.
    """
    colunas = {linha["name"] for linha in conn.execute("PRAGMA table_info(carreira)")}
    if not colunas.issuperset(_COLUNAS_DE_PESO):
        return Pesos()
    linha = conn.execute(
        "SELECT peso_forca, peso_financas, peso_torcida, peso_mando FROM carreira WHERE id = 1"
    ).fetchone()
    return Pesos(
        forca=linha["peso_forca"],
        financas=linha["peso_financas"],
        torcida=linha["peso_torcida"],
        mando=linha["peso_mando"],
    )
