"""Rotas de leitura do histórico da carreira em andamento.

Espelha as telas de histórico do terminal (`menu.exibir_historico_jogos`,
`menu.exibir_classificacao`, `menu.exibir_campeoes`), lendo
`jogo.historico` do estado em memória (`web/estado.py`). Todas as rotas
daqui dependem de um jogo em andamento e retornam 404 sem ele.
"""

from collections import Counter

from fastapi import APIRouter, HTTPException, Request

from campeonato import montar_classificacao, placar_ida_e_volta
from estatisticas import detalhe_do_confronto
from web.estado import EstadoJogo, obter_jogo
from web.templates_config import templates

router = APIRouter(tags=["historico"])


def _jogo_em_andamento() -> EstadoJogo:
    """Retorna o jogo em andamento ou levanta 404 — compartilhado por todas
    as rotas de histórico."""
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(
            status_code=404,
            detail="Nenhum jogo em andamento. Comece um novo jogo.",
        )
    return jogo


def _temporada_do_historico(historico: list, indice: int) -> dict:
    """Retorna a temporada de número `indice` (1-based, igual aos menus do
    terminal) ou levanta 404 se ele estiver fora do intervalo."""
    if not 1 <= indice <= len(historico):
        raise HTTPException(
            status_code=404, detail="Temporada não encontrada."
        )
    return historico[indice - 1]


def _contar_titulos(historico: list) -> list[tuple[int, int]]:
    """Conta os títulos de cada time pelo id, do maior para o menor (empates
    mantêm a ordem de primeira conquista, igual a `exibir_campeoes`).

    O histórico guarda `campeao` como id do time; o template resolve o nome
    com `nome_time`.
    """
    contagem = Counter(info["campeao"] for info in historico)
    return sorted(contagem.items(), key=lambda item: -item[1])


def _gols_do_time(jogo: list, id_time: int) -> int:
    """Gols de `id_time` num jogo `[id_mandante, id_visitante,
    gols_mandante, gols_visitante]` do detalhe do confronto."""
    id_mandante, _, gols_mandante, gols_visitante = jogo
    return gols_mandante if id_mandante == id_time else gols_visitante


def _confronto_para_exibir(fase: dict, indice: int) -> dict:
    """Monta a linha da tabela de jogos para o confronto `indice` da `fase`.

    Os detalhes vêm SEMPRE de `estatisticas.detalhe_do_confronto` (E-023).
    Jogo único (fase antiga): `placar` = pênaltis "4 x 3" e `resumo` =
    `None`. Ida e volta: `placar` = "2x1 | 0x1" e `resumo` = "agregado 2x2,
    pên. 4x3", do ponto de vista do `time_a` e com o mesmo texto do
    terminal (`campeonato.placar_ida_e_volta`).
    """
    id_a, id_b, id_vencedor, gols_a, gols_b = fase["confrontos"][indice]
    detalhe = detalhe_do_confronto(fase, indice)
    linha = {"time_a": id_a, "time_b": id_b, "vencedor": id_vencedor}
    if detalhe["jogo_unico"]:
        pen_a, pen_b = detalhe["penaltis"]
        linha["placar"] = f"{pen_a} x {pen_b}"
        linha["resumo"] = None
        return linha

    ida, volta = detalhe["jogos"]
    linha["placar"], linha["resumo"] = placar_ida_e_volta(
        (_gols_do_time(ida, id_a), _gols_do_time(ida, id_b)),
        (_gols_do_time(volta, id_a), _gols_do_time(volta, id_b)),
        (gols_a, gols_b),
        detalhe["penaltis"],
    )
    return linha


def _fases_para_exibir(fases: list[dict]) -> list[dict]:
    """Prepara as fases para `historico_jogos.html`: nome, se é jogo único
    (formato antigo, gols = pênaltis) e as linhas já normalizadas.

    `"detalhes"` é da fase inteira, então uma fase é toda antiga ou toda
    ida e volta. Não altera `fases`.
    """
    return [
        {
            "nome_fase": fase["nome_fase"],
            "jogo_unico": fase.get("detalhes") is None,
            "confrontos": [
                _confronto_para_exibir(fase, indice)
                for indice in range(len(fase["confrontos"]))
            ],
        }
        for fase in fases
    ]


@router.get("/historico")
def tela_historico(request: Request):
    """Lista as temporadas concluídas (número e campeão de cada uma), igual
    ao topo de `exibir_historico_jogos` no terminal."""
    jogo = _jogo_em_andamento()
    return templates.TemplateResponse(
        request, "historico.html", {"historico": jogo.historico}
    )


@router.get("/historico/{indice}/jogos")
def tela_historico_jogos(request: Request, indice: int):
    """Mostra, fase a fase, os confrontos de uma temporada concluída (igual
    `exibir_historico_jogos`): ida, volta, agregado e pênaltis nas fases
    novas; placar dos pênaltis com a legenda "Jogo único (pênaltis)" nas
    antigas (E-023)."""
    jogo = _jogo_em_andamento()
    temporada_info = _temporada_do_historico(jogo.historico, indice)
    return templates.TemplateResponse(
        request,
        "historico_jogos.html",
        {
            "temporada": temporada_info["temporada"],
            "campeao": temporada_info["campeao"],
            "fases": _fases_para_exibir(temporada_info["fases"]),
        },
    )


@router.get("/historico/{indice}/classificacao")
def tela_historico_classificacao(request: Request, indice: int):
    """Mostra a classificação final de uma temporada concluída, reconstruída
    por `campeonato.montar_classificacao` (igual `exibir_classificacao`)."""
    jogo = _jogo_em_andamento()
    temporada_info = _temporada_do_historico(jogo.historico, indice)
    # Os grupos levam os ids do histórico; o template resolve o nome.
    grupos = montar_classificacao(temporada_info["fases"])
    return templates.TemplateResponse(
        request,
        "classificacao.html",
        {"temporada": temporada_info["temporada"], "grupos": grupos},
    )


@router.get("/campeoes")
def tela_campeoes(request: Request):
    """Mostra o campeão de cada temporada e a contagem de títulos por time
    (igual `exibir_campeoes`)."""
    jogo = _jogo_em_andamento()
    return templates.TemplateResponse(
        request,
        "campeoes.html",
        {
            "historico": jogo.historico,
            "titulos_por_time": _contar_titulos(jogo.historico),
        },
    )
