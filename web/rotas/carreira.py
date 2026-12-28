"""Dashboard da carreira em andamento (E-019): a "central do clube" entre
as fases.

`GET /carreira` só lê o estado em memória (`web/estado.py`) e mostra o
próximo jogo, a ficha do time, as estatísticas e o histórico da carreira
(calculados por `estatisticas.py`) e os botões para continuar ou voltar ao
menu — nunca muda o estado nem grava em `saves/` (a carreira já é gravada
quando cada fase fica decidida, desde o E-018).

`POST /carreira/salvar` (E-015) é a nova tentativa de gravação quando o save
estava travado: grava o retrato pendente (`EstadoJogo.save_pendente`) e
volta para o dashboard (PRG).

`GET/POST /carreira/configuracoes` (E-023-T12) mostram e trocam os pesos do
motor de partida da carreira. O POST regrava o MESMO retrato da última
gravação (`save_pendente`, se houver, senão `ultimo_retrato`) com os pesos
novos. Só os dois POSTs deste módulo gravam.

`GET /carreira/investimento` (E-024) mostra a etapa de investimento entre
temporadas. Só lê: quem aplica a compra, sorteia e grava é
`POST /campeao/continuar` (`web/rotas/jogo.py`).
"""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from campeonato import (
    adversario_na_proxima_fase,
    agregado_parcial,
    mando_do_proximo_jogo,
    numero_da_fase,
)
from estatisticas import (
    campanha_na_temporada,
    melhor_campanha,
    nome_fase_curto,
    resumo_da_carreira,
    temporada_completa,
)
from investimento import (
    COTA_POR_TEMPORADA,
    FORCA_MAXIMA,
    LIMITE_PACOTES_MARKETING,
    PRECO_PACOTE_MARKETING,
    RENDA_POR_TORCEDOR,
    TORCEDORES_POR_PACOTE,
    Compra,
    custo_da_compra,
    custo_do_ponto,
    dinheiro_disponivel,
    maximo_de_pacotes,
    maximo_de_pontos,
    renda_de_bilheteria,
)
from partida import Pesos
from web.estado import EstadoJogo, obter_jogo, salvar_jogo_em_andamento
from web.formulario_pesos import contexto_dos_pesos, pesos_do_formulario, valores_dos_pesos
from web.templates_config import templates

router = APIRouter(tags=["carreira"])

_SEM_CARREIRA = (
    "Nenhuma carreira em andamento. Continue uma em "
    '"Carreiras salvas" ou comece um novo jogo.'
)

_ROTULOS_DOS_JOGOS = ("Jogo de ida", "Jogo de volta")
"""Rótulo do próximo jogo do confronto, pelo número de jogos já disputados
(os mesmos de `web/rotas/jogo.ROTULOS_DOS_JOGOS`; importar de lá daria
import circular, porque `jogo.py` importa `progresso_da_fase` daqui)."""


def _temporada_em_andamento(jogo: EstadoJogo) -> dict:
    """Temporada atual no formato de ids do histórico (`"campeao": None`),
    com uma cópia das fases já jogadas (`jogo.fases_da_temporada`, que já
    estão no formato de ids). Desde o E-014 as fases voltam do save ao
    retomar no meio da temporada; só faltam em saves gravados no meio por
    uma versão antiga do jogo (ID-014) — aí a lista começa vazia."""
    return {
        "temporada": jogo.temporada,
        "campeao": None,
        "fases": list(jogo.fases_da_temporada),
    }


def _temporadas_da_carreira(jogo: EstadoJogo) -> list[dict]:
    """Todas as temporadas da carreira, no formato de ids do histórico: as
    concluídas (`jogo.historico`) e, se o campeão ainda não foi coroado, a
    temporada em andamento.

    Com o campeão coroado (antes de `/campeao/continuar`) a temporada atual
    já está no `historico` e ainda está em `fases_da_temporada` — por isso
    ela não entra de novo (os jogos não podem contar em dobro).
    """
    temporadas = list(jogo.historico)
    if jogo.campeao is None:
        temporadas.append(_temporada_em_andamento(jogo))
    return temporadas


def _rotulo_da_eliminacao(jogo: EstadoJogo) -> str | None:
    """Rótulo "Eliminado na <fase>" da temporada em andamento, vindo de
    `campanha_na_temporada`. `None` quando a derrota não está registrada
    (save antigo gravado no meio da temporada sem as fases, ID-014)."""
    campanha = campanha_na_temporada(_temporada_em_andamento(jogo), jogo.time_escolhido.id)
    if campanha["profundidade"] is None:
        return None
    return campanha["rotulo"]


def _linhas_do_historico(jogo: EstadoJogo, temporadas: list[dict]) -> list[dict]:
    """Uma linha por temporada para a tabela "Histórico da carreira":
    `campanha` (de `campanha_na_temporada`), `campeao` (id ou `None` na
    temporada em andamento) e `indice` (1-based, para o link de
    `tela_historico_jogos`; `None` na temporada em andamento, que ainda não
    está no `historico`)."""
    total_concluidas = len(jogo.historico)
    return [
        {
            "campanha": campanha_na_temporada(temporada, jogo.time_escolhido.id),
            "campeao": temporada.get("campeao"),
            "indice": posicao + 1 if posicao < total_concluidas else None,
        }
        for posicao, temporada in enumerate(temporadas)
    ]


def _estatisticas(jogo: EstadoJogo) -> dict:
    """Dados das seções "Estatísticas da carreira" e "Histórico da carreira"
    do dashboard: `resumo` (`resumo_da_carreira`), `melhor` (`melhor_campanha`,
    ou `None`), `linhas` da tabela e `incompleto` (alguma temporada sem as
    primeiras fases, ID-014; nunca com `times_do_campeonato` vazio)."""
    temporadas = _temporadas_da_carreira(jogo)
    linhas = _linhas_do_historico(jogo, temporadas)
    total_times = len(jogo.times_do_campeonato)
    incompleto = total_times > 0 and not all(
        temporada_completa(temporada, total_times) for temporada in temporadas
    )
    return {
        "resumo": resumo_da_carreira(temporadas, jogo.time_escolhido.id),
        "melhor": melhor_campanha([linha["campanha"] for linha in linhas]),
        "linhas": linhas,
        "incompleto": incompleto,
    }


def progresso_da_fase(jogo: EstadoJogo, times_na_fase: int) -> dict | None:
    """Progresso "Fase N de M" (E-022) para o template: `{"numero": N,
    "total": M}`, calculado pelo número de times da fase sobre o total do
    campeonato (`numero_da_fase`). `None` quando não dá para dizer — por
    exemplo, estado sem `times_do_campeonato` (o template não mostra o chip).

    Usado também por `web/rotas/jogo.py` (`tela_fase`).
    """
    resultado = numero_da_fase(times_na_fase, len(jogo.times_do_campeonato))
    if resultado is None:
        return None
    numero, total = resultado
    return {"numero": numero, "total": total}


def _ida_e_volta_do_jogador(jogo: EstadoJogo, fase_atual: dict) -> dict:
    """Etapa do confronto pendente do jogador (E-023), para o "Próximo
    jogo": só existe com a fase montada, porque o mando sai do sorteio da
    montagem (`confronto_pendente` já vem na ordem de mando).

    Devolve `{"rotulo", "em_casa", "ida", "agregado"}`:
    - 0 jogos → `"Jogo de ida"`, `em_casa` pelo mando, `ida`/`agregado` `None`;
    - 1 jogo → `"Jogo de volta"`, `em_casa` pelo mando e `ida` = `{"mandante",
      "visitante", "gols_mandante", "gols_visitante"}`;
    - 2 jogos (agregado empatado, aguardando a disputa) → `"Pênaltis"`,
      `em_casa` `None` e `agregado` = `{"gols_jogador", "gols_adversario"}`.

    O mando vem de `campeonato.mando_do_proximo_jogo` (mesma regra do jogo
    simulado). Só lê o estado.
    """
    pendente = fase_atual["confronto_pendente"]
    partidas = fase_atual.get("partidas_jogador", [])

    if len(partidas) >= 2:
        gols_a, gols_b = agregado_parcial(partidas)
        jogador_e_time_a = pendente[0] == jogo.time_escolhido
        return {
            "rotulo": "Pênaltis",
            "em_casa": None,
            "ida": None,
            "agregado": {
                "gols_jogador": gols_a if jogador_e_time_a else gols_b,
                "gols_adversario": gols_b if jogador_e_time_a else gols_a,
            },
        }

    mandante, _ = mando_do_proximo_jogo(pendente, partidas)
    ida = None
    if partidas:
        partida_ida = partidas[0]
        ida = {
            "mandante": partida_ida.mandante,
            "visitante": partida_ida.visitante,
            "gols_mandante": partida_ida.gols_mandante,
            "gols_visitante": partida_ida.gols_visitante,
        }
    return {
        "rotulo": _ROTULOS_DOS_JOGOS[len(partidas)],
        "em_casa": mandante == jogo.time_escolhido,
        "ida": ida,
        "agregado": None,
    }


def _proximo_jogo(jogo: EstadoJogo) -> dict:
    """Situação do bloco "Próximo jogo" do dashboard, como um dict para o
    template. `situacao` é uma de: `"encerrada"`, `"jogo"`, `"bye"` ou
    `"eliminado"`. Nas situações `"jogo"` e `"bye"` vem também
    `"progresso"` (`progresso_da_fase`, E-022): com o confronto pendente,
    sobre `jogo.classificados` (os times da fase em jogo); na previsão, sobre
    a mesma lista passada para `adversario_na_proxima_fase`.

    Ordem das verificações (decisão 8 do E-019):
    1. campeão coroado → temporada encerrada;
    2. fase com o confronto do jogador pendente → adversário do par
       pendente, com `"ida_e_volta"` (`_ida_e_volta_do_jogador`: ida ou
       volta, em casa ou fora, placar da ida ou "Pênaltis", E-023). Na
       previsão (fase ainda não montada) não há `"ida_e_volta"`: o mando
       só existe depois do sorteio da montagem;
    3. senão calcula com `adversario_na_proxima_fase` sobre a lista que vai
       ser jogada: os `proximos` da fase atual (decidida, mas sem ter
       seguido) ou `jogo.classificados` (fase ainda não montada). Na web o
       vencedor do confronto do jogador vai para o fim de `proximos`, então
       nunca se supõe a posição no chaveamento.
    """
    if jogo.campeao is not None:
        return {
            "situacao": "encerrada",
            "campeao": jogo.campeao,
            "jogador_foi_campeao": jogo.time_escolhido == jogo.campeao,
        }

    fase_atual = jogo.fase_atual
    if fase_atual is not None and fase_atual["confronto_pendente"] is not None:
        time_a, time_b = fase_atual["confronto_pendente"]
        adversario = time_b if time_a == jogo.time_escolhido else time_a
        return {
            "situacao": "jogo",
            "nome_fase": nome_fase_curto(fase_atual["nome_fase"]),
            "adversario": adversario,
            "progresso": progresso_da_fase(jogo, len(jogo.classificados)),
            "ida_e_volta": _ida_e_volta_do_jogador(jogo, fase_atual),
        }

    lista = fase_atual["proximos"] if fase_atual is not None else jogo.classificados
    previsao = adversario_na_proxima_fase(lista, jogo.time_escolhido, jogo.campeonato)
    if previsao is None:
        return {"situacao": "eliminado", "rotulo_eliminacao": _rotulo_da_eliminacao(jogo)}

    nome_fase, adversario = previsao
    nome_fase = nome_fase_curto(nome_fase)
    progresso = progresso_da_fase(jogo, len(lista))
    if adversario is None:
        return {"situacao": "bye", "nome_fase": nome_fase, "progresso": progresso}
    return {"situacao": "jogo", "nome_fase": nome_fase, "adversario": adversario, "progresso": progresso}


@router.get("/carreira")
def tela_carreira(request: Request):
    """Dashboard da carreira em andamento. Sem jogo → 404. Só leitura."""
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail=_SEM_CARREIRA)

    return templates.TemplateResponse(
        request,
        "carreira.html",
        {
            "campeonato": jogo.campeonato,
            "temporada": jogo.temporada,
            "time_escolhido": jogo.time_escolhido,
            "nome_save": jogo.nome_save,
            "proximo_jogo": _proximo_jogo(jogo),
            "estatisticas": _estatisticas(jogo),
            "resumo_investimento": _resumo_do_investimento(jogo),
        },
    )


def _resumo_do_investimento(jogo: EstadoJogo) -> dict | None:
    """`jogo.resumo_investimento` enquanto a temporada nova não tem fase
    fechada; depois disso, `None`."""
    return None if jogo.fases_da_temporada else jogo.resumo_investimento


def _avisos_do_investimento(pesos: Pesos) -> list[str]:
    """Avisos da etapa de investimento, conforme os pesos da carreira."""
    if pesos.financas > 0:
        avisos = ["Guardar uma reserva também ajuda nas partidas, mas pouco."]
    else:
        avisos = ["O peso das finanças é 0: o dinheiro guardado não muda as partidas."]
    if pesos.forca == 0:
        avisos.append("O peso da força é 0: reforços não mudam as partidas.")
    if pesos.torcida == 0:
        avisos.append(
            "O peso da torcida é 0: marketing não muda as partidas, mas continua rendendo bilheteria todo ano."
        )
    return avisos


def renderizar_investimento(
    request: Request,
    jogo: EstadoJogo,
    pontos_forca: str = "",
    pacotes_marketing: str = "",
    erros: list[str] | None = None,
    status_code: int = 200,
):
    """Renderiza `investimento.html`. Só lê o estado.

    Cada `<select>` traz só o que cabe no dinheiro disponível; a soma dos
    dois é conferida no POST. `pontos_forca` e `pacotes_marketing` são os
    textos recebidos, para a tela voltar com a mesma escolha quando há erro.

    Usado também por `web/rotas/jogo.py` (`POST /campeao/continuar`).
    """
    time = jogo.time_escolhido
    disponivel = dinheiro_disponivel(time)
    opcoes_de_forca = [
        {
            "valor": pontos,
            "forca": time.forca + pontos,
            "custo": custo_da_compra(time.forca, Compra(pontos_forca=pontos)),
            "selecionada": str(pontos) == pontos_forca,
        }
        for pontos in range(maximo_de_pontos(time.forca, disponivel) + 1)
    ]
    opcoes_de_marketing = [
        {
            "valor": pacotes,
            "torcedores": pacotes * TORCEDORES_POR_PACOTE,
            "custo": custo_da_compra(time.forca, Compra(pacotes_marketing=pacotes)),
            "selecionada": str(pacotes) == pacotes_marketing,
        }
        for pacotes in range(maximo_de_pacotes(disponivel) + 1)
    ]
    return templates.TemplateResponse(
        request,
        "investimento.html",
        {
            "campeonato": jogo.campeonato,
            "proxima_temporada": jogo.temporada + 1,
            "time_escolhido": time,
            "saldo": {
                "financas": time.financas,
                "cota": COTA_POR_TEMPORADA,
                "bilheteria": renda_de_bilheteria(time),
                "disponivel": disponivel,
            },
            "reforcos": {
                "opcoes": opcoes_de_forca,
                "forca_maxima": FORCA_MAXIMA,
                "preco_do_proximo": custo_do_ponto(time.forca + 1) if time.forca < FORCA_MAXIMA else None,
            },
            "marketing": {
                "opcoes": opcoes_de_marketing,
                "preco_do_pacote": PRECO_PACOTE_MARKETING,
                "torcedores_por_pacote": TORCEDORES_POR_PACOTE,
                "renda_por_pacote": TORCEDORES_POR_PACOTE * RENDA_POR_TORCEDOR,
                "limite": LIMITE_PACOTES_MARKETING,
            },
            "avisos": _avisos_do_investimento(jogo.pesos),
            "erros": erros or [],
        },
        status_code=status_code,
    )


@router.get("/carreira/investimento")
def tela_investimento(request: Request):
    """Etapa de investimento entre temporadas (E-024). Só leitura: cota,
    bilheteria e compras só valem em `POST /campeao/continuar`. Sem jogo →
    404; temporada ainda sem campeão → 303 para `/carreira`."""
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail=_SEM_CARREIRA)
    if jogo.campeao is None:
        return RedirectResponse(url="/carreira", status_code=303)
    return renderizar_investimento(request, jogo)


@router.post("/carreira/salvar")
def salvar_carreira_de_novo():
    """Tenta gravar de novo o retrato que ficou pendente por save travado
    (E-015). Sem jogo → 404; sem pendente → só volta para `/carreira`, sem
    gravar. Com pendente, chama `salvar_jogo_em_andamento` com ele: se der
    certo o aviso some; se falhar de novo continua pendente e o aviso fica.
    """
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail=_SEM_CARREIRA)
    if jogo.save_pendente is not None:
        salvar_jogo_em_andamento(jogo, *jogo.save_pendente)
    return RedirectResponse(url="/carreira", status_code=303)


def _tela_configuracoes(request: Request, jogo: EstadoJogo, valores: dict, erros=None, status_code=200):
    """Renderiza `carreira_configuracoes.html` com o card "Pesos da partida"
    preenchido com `valores` (nome do campo → texto)."""
    return templates.TemplateResponse(
        request,
        "carreira_configuracoes.html",
        {
            "time_escolhido": jogo.time_escolhido,
            "erros": erros or [],
            **contexto_dos_pesos(valores),
        },
        status_code=status_code,
    )


@router.get("/carreira/configuracoes")
def tela_configuracoes_carreira(request: Request):
    """Formulário com os pesos atuais da carreira (`jogo.pesos`). Sem jogo
    → 404. Só leitura."""
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail=_SEM_CARREIRA)
    return _tela_configuracoes(request, jogo, valores_dos_pesos(jogo.pesos))


@router.post("/carreira/configuracoes")
def salvar_configuracoes_carreira(
    request: Request,
    peso_forca: Annotated[str | None, Form()] = None,
    peso_financas: Annotated[str | None, Form()] = None,
    peso_torcida: Annotated[str | None, Form()] = None,
    peso_mando: Annotated[str | None, Form()] = None,
):
    """Troca os pesos da carreira. Sem jogo → 404; peso fora de 0..10 → a
    mesma tela com `.erros` e status 400, sem mudar nada.

    Válido: troca `jogo.pesos` (valem a partir da próxima partida simulada)
    e regrava o retrato da última gravação — o pendente, se o save estava
    travado, senão `jogo.ultimo_retrato` —, para o save guardar os pesos
    novos sem montar um retrato inconsistente no meio da fase. Sem retrato
    (nada gravado ainda) só troca em memória. Save travado de novo não dá
    500: `salvar_jogo_em_andamento` guarda o pendente e as páginas mostram
    o aviso. Sempre 303 para `/carreira` (PRG).
    """
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail=_SEM_CARREIRA)

    valores = {
        "peso_forca": peso_forca,
        "peso_financas": peso_financas,
        "peso_torcida": peso_torcida,
        "peso_mando": peso_mando,
    }
    pesos, erros = pesos_do_formulario(valores)
    if erros:
        return _tela_configuracoes(request, jogo, valores, erros, status_code=400)

    jogo.pesos = pesos
    retrato = jogo.save_pendente if jogo.save_pendente is not None else jogo.ultimo_retrato
    if retrato is not None:
        salvar_jogo_em_andamento(jogo, *retrato)
    return RedirectResponse(url="/carreira", status_code=303)
