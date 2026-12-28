"""Rotas do fluxo de uma carreira: escolher campeonato/time, jogar fase a
fase e ver o campeão no final.

O confronto do jogador é em ida e volta (E-023): `/fase/partida` mostra o
próximo jogo (ou o último jogado) e `POST /fase/partida/jogar` simula um
jogo por requisição; só no empate do agregado ele vai para
`/fase/penaltis` (uma cobrança por requisição, com escolha de canto pelo
jogador). Os demais confrontos da fase são resolvidos automaticamente
(ida e volta + pênaltis automáticos, dentro de `montar_confrontos_fase`).

Gravação da carreira (E-018), nos mesmos momentos do terminal e sempre via
`web.estado.salvar_jogo_em_andamento`: no novo jogo, quando a fase fica
decidida (`_fechar_fase` — a final já coroa o campeão e grava a próxima
temporada) e ao virar a temporada (`POST /campeao/continuar`, que também
aplica os investimentos, E-024). No meio da fase (E-023),
o fim da ida do jogador e a volta com o agregado empatado gravam a fase
parcial (`_gravar_fase_parcial`); fechar a fase grava sem ela (apaga a
gravada), e carregar um save com fase parcial continua dali
(`fase_atual_retomada`, usado por `web/rotas/saves.py`). O "Seguir" da fase
decidida só navega até o dashboard da carreira (`/carreira`, E-019) — ou
até `/campeao` no fim da temporada — e não grava nada.
"""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from campeonato import (
    agregado_parcial,
    confronto_ida_e_volta,
    jogar_proxima_partida,
    mando_do_proximo_jogo,
    montar_confrontos_fase,
    montar_fase_parcial,
    registro_da_fase,
    retomar_fase_parcial,
    sortear_classificados,
    total_de_fases,
)
from penaltis import CANTOS, cobranca_time_a, cobranca_time_b, criar_disputa
from equipe import Equipe
from estatisticas import confronto_da_final, nome_fase_curto
from investimento import Compra, erros_da_compra, rivais_que_mais_cresceram, virar_temporada
from partida import MANDANTE
from persistencia import carregar_equipes, gerar_nome_save
from web.estado import EstadoJogo, iniciar_jogo, obter_jogo, salvar_jogo_em_andamento
from web.formulario_pesos import contexto_dos_pesos, pesos_do_formulario
from web.rotas.carreira import progresso_da_fase, renderizar_investimento
from web.templates_config import templates

router = APIRouter(tags=["jogo"])


@router.get("/novo-jogo")
def tela_novo_jogo(request: Request):
    """Primeira tela do fluxo de novo jogo: escolher o campeonato.

    Cada campeonato vai com o resumo do card (E-022-T11): quantos times tem
    e quantas fases o mata-mata terá (`campeonato.total_de_fases`).
    """
    equipes = carregar_equipes()
    campeonatos = [
        {"nome": nome, "total_times": len(times), "total_fases": total_de_fases(len(times))}
        for nome, times in equipes.items()
    ]
    return templates.TemplateResponse(request, "novo_jogo.html", {"campeonatos": campeonatos})


@router.post("/novo-jogo")
def escolher_campeonato(request: Request, campeonato: Annotated[str, Form()]):
    """Recebe o campeonato escolhido e mostra os times disponíveis nele."""
    equipes = carregar_equipes()
    times = equipes.get(campeonato)
    if times is None:
        raise HTTPException(status_code=404, detail="Campeonato não encontrado.")

    return templates.TemplateResponse(request, "escolher_time.html", _contexto_escolher_time(campeonato, times))


def _contexto_escolher_time(campeonato, times, erros=None, valores=None, id_escolhido=None):
    """Contexto de `escolher_time.html`: os times, os erros e o card "Pesos
    da partida" (`web.formulario_pesos.contexto_dos_pesos`: o valor
    digitado sem espaços quando a tela volta com erro; em branco ou só
    espaços, o padrão). `id_escolhido` marca o time de novo."""
    return {
        "campeonato": campeonato,
        "times": times,
        "erros": erros or [],
        **contexto_dos_pesos(valores),
        "id_escolhido": id_escolhido,
    }


@router.post("/novo-jogo/time")
def escolher_time(
    request: Request,
    campeonato: Annotated[str, Form()],
    time: Annotated[int, Form()],
    peso_forca: Annotated[str | None, Form()] = None,
    peso_financas: Annotated[str | None, Form()] = None,
    peso_torcida: Annotated[str | None, Form()] = None,
    peso_mando: Annotated[str | None, Form()] = None,
):
    """Recebe o time escolhido (pelo `id`, não pelo nome) e os pesos da
    partida (E-023, opcionais, padrão 5), inicializa o jogo em memória
    (temporada 2026, classificados embaralhados), cria o save da carreira
    (`gerar_nome_save()`, como o `menu.novo_jogo`) e segue pra fase atual.
    Id fora do campeonato → 404; valor não numérico no time → 422
    (validação do próprio FastAPI); peso fora de 0..10 → a mesma tela com
    `.erros` e status 400, sem criar jogo nem save.
    """
    equipes = carregar_equipes()
    times = equipes.get(campeonato)
    if times is None:
        raise HTTPException(status_code=404, detail="Campeonato não encontrado.")

    time_escolhido = next((equipe for equipe in times if equipe.id == time), None)
    if time_escolhido is None:
        raise HTTPException(status_code=404, detail="Time não encontrado nesse campeonato.")

    valores = {
        "peso_forca": peso_forca,
        "peso_financas": peso_financas,
        "peso_torcida": peso_torcida,
        "peso_mando": peso_mando,
    }
    pesos, erros = pesos_do_formulario(valores)
    if erros:
        contexto = _contexto_escolher_time(campeonato, times, erros, valores, time)
        return templates.TemplateResponse(request, "escolher_time.html", contexto, status_code=400)

    classificados = sortear_classificados(times)
    jogo = iniciar_jogo(
        campeonato,
        time_escolhido,
        2026,
        classificados,
        times_do_campeonato=times,
        nome_save=gerar_nome_save(),
        pesos=pesos,
    )
    salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados)

    return RedirectResponse(url="/fase", status_code=303)


def _resolver_fase_atual(jogo: EstadoJogo) -> None:
    """Monta os confrontos da fase atual (a partir de `jogo.classificados`,
    com os pesos da carreira e a campanha das fases já jogadas, E-023) e
    guarda o resultado em `jogo.fase_atual`, pra `GET /fase` só exibir sem
    recalcular a cada requisição.

    O confronto do jogador (`confronto_pendente`, já na ordem de mando) fica
    guardado sem jogo — quem resolve é o fluxo de `/fase/partida` (ida e
    volta, guardadas em `partidas_jogador`) e, no empate do agregado,
    `/fase/penaltis`. Sem confronto pendente (jogador já eliminado), a fase
    já sai decidida e é fechada na hora (`_fechar_fase`).
    """
    nome_fase, confrontos, confronto_pendente, proximos = montar_confrontos_fase(
        jogo.classificados,
        jogo.time_escolhido,
        jogo.campeonato,
        pesos=jogo.pesos,
        fases_da_temporada=jogo.fases_da_temporada,
    )

    jogo.fase_atual = {
        "nome_fase": nome_fase,
        "confrontos": confrontos,
        "confronto_pendente": confronto_pendente,
        "proximos": proximos,
        "partidas_jogador": [],
    }

    if confronto_pendente is None:
        _fechar_fase(jogo)


def fase_atual_retomada(classificados: list[Equipe], fase_parcial: dict) -> dict:
    """Monta o `jogo.fase_atual` (mesmo formato de `_resolver_fase_atual`)
    a partir da fase parcial de um save (jogo de ida salvo, E-023 — gravada
    pela web ou pelo terminal), via `campeonato.retomar_fase_parcial` sobre
    `classificados` (a lista da fase em jogo). Função pura: não mexe em
    estado nem grava; fase parcial inconsistente com `classificados` (id
    que não está lá) levanta `ValueError`, antes de qualquer mudança.

    Os confrontos dos bots voltam como estavam (nada é resimulado nem
    `registrar_vitoria`/`registrar_eliminacao` de novo) e
    `partidas_jogador` volta com a ida (e a volta, se já jogada, sem os
    minutos dos gols): `/fase` leva então à volta em `/fase/partida`, ou aos
    pênaltis se a volta empatou o agregado.
    """
    nome_fase, confrontos, confronto_pendente, proximos, partidas = retomar_fase_parcial(
        classificados, fase_parcial
    )
    return {
        "nome_fase": nome_fase,
        "confrontos": confrontos,
        "confronto_pendente": confronto_pendente,
        "proximos": proximos,
        "partidas_jogador": partidas,
        # Os primeiros N jogos vieram do save, sem os minutos dos gols.
        "partidas_retomadas": len(partidas),
    }


def _retrato_apos_fase(jogo: EstadoJogo) -> tuple[int, list[Equipe] | None]:
    """`(temporada, classificados)` do "depois" da fase decidida — o que o
    save guarda: `(temporada + 1, None)` se a temporada acabou (campeão
    definido), senão `(temporada, proximos)` da fase atual.
    """
    if jogo.campeao is not None:
        return jogo.temporada + 1, None
    return jogo.temporada, jogo.fase_atual["proximos"]


def _fechar_fase(jogo: EstadoJogo) -> None:
    """Fecha a fase atual no instante em que fica decidida (uma vez por
    fase), como o terminal faz antes do prompt "ENTER / sair": acrescenta a
    fase em `fases_da_temporada` já no formato de ids do histórico (via
    `registro_da_fase`); se sobrou 1 classificado, coroa o campeão e soma a
    temporada ao `historico` (cópia de `fases_da_temporada` + `campeao.id`,
    sem converter de novo); e grava o retrato do "depois"
    (`_retrato_apos_fase`), sem fase parcial — o que apaga a do jogo de ida
    salvo, se houver (E-023).

    Não mexe em `jogo.classificados` nem em `jogo.fase_atual`: a tela da fase
    continua mostrando o resultado até o "Seguir".

    Com o campeão da temporada já coroado, não faz nada — proteção para
    nunca contar o título nem somar a temporada ao histórico duas vezes.
    """
    if jogo.campeao is not None:
        return

    jogo.fases_da_temporada.append(
        registro_da_fase(jogo.fase_atual["nome_fase"], jogo.fase_atual["confrontos"])
    )
    proximos = jogo.fase_atual["proximos"]

    if len(proximos) == 1:
        campeao = proximos[0]
        campeao.sagrar_campea()
        jogo.campeao = campeao
        jogo.historico.append(
            {"temporada": jogo.temporada, "campeao": campeao.id, "fases": list(jogo.fases_da_temporada)}
        )

    temporada, classificados = _retrato_apos_fase(jogo)
    salvar_jogo_em_andamento(jogo, temporada, classificados)


def _separar_confronto_do_jogador(jogo: EstadoJogo, confrontos: list[tuple]) -> tuple[tuple | None, list[tuple]]:
    """Separa o confronto do jogador dos demais da fase (decisão 6 do
    E-022), para o template não precisar procurar o time: devolve
    `(confronto_jogador, outros_confrontos)`. `confronto_jogador` é `None`
    se o time já foi eliminado; `outros_confrontos` mantém a ordem.
    """
    confronto_jogador = None
    outros_confrontos = []
    for confronto in confrontos:
        time_a, time_b = confronto[0], confronto[1]
        if confronto_jogador is None and jogo.time_escolhido in (time_a, time_b):
            confronto_jogador = confronto
        else:
            outros_confrontos.append(confronto)
    return confronto_jogador, outros_confrontos


def _final_da_temporada(jogo: EstadoJogo) -> dict | None:
    """Placar da final da temporada atual (decisão 5 do E-022), no formato
    de `confronto_da_final`. `None` se o histórico está vazio ou a última
    temporada dele não é a atual."""
    if not jogo.historico or jogo.historico[-1]["temporada"] != jogo.temporada:
        return None
    return confronto_da_final(jogo.historico[-1])


@router.get("/fase")
def tela_fase(request: Request):
    """Mostra a fase atual da temporada: nome da fase e confrontos já
    decididos. Calcula a fase na primeira visita; visitas seguintes (sem
    passar por `POST /fase/seguir`) reexibem o mesmo resultado já guardado.

    Se a fase ainda tiver o confronto do jogador pendente, redireciona em
    vez de exibir — essa tela só mostra fases já totalmente decididas: pra
    `/fase/penaltis` se a ida e a volta já foram jogadas (agregado
    empatado), senão pra `/fase/partida` (E-023).

    Com a temporada encerrada (campeão coroado e "Seguir" já clicado),
    redireciona pra `/campeao`: não há próxima fase a montar (ex.: botão
    voltar do navegador depois da final).
    """
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail="Nenhum jogo em andamento. Comece um novo jogo.")

    if jogo.fase_atual is None and jogo.campeao is not None:
        return RedirectResponse(url="/campeao", status_code=303)

    if jogo.fase_atual is None:
        _resolver_fase_atual(jogo)

    if jogo.fase_atual["confronto_pendente"] is not None:
        destino = "/fase/penaltis" if _aguardando_penaltis(jogo.fase_atual) else "/fase/partida"
        return RedirectResponse(url=destino, status_code=303)

    confrontos = jogo.fase_atual["confrontos"]
    confronto_jogador, outros_confrontos = _separar_confronto_do_jogador(jogo, confrontos)

    return templates.TemplateResponse(
        request,
        "fase.html",
        {
            "campeonato": jogo.campeonato,
            "temporada": jogo.temporada,
            "time_escolhido": jogo.time_escolhido,
            "nome_fase": jogo.fase_atual["nome_fase"],
            "confrontos": confrontos,
            "confronto_jogador": confronto_jogador,
            "outros_confrontos": outros_confrontos,
            "progresso": progresso_da_fase(jogo, len(jogo.classificados)),
            "nome_save": jogo.nome_save,
        },
    )


ROTULOS_DOS_JOGOS = ("Jogo de ida", "Jogo de volta")
"""Rótulo de cada jogo do confronto, pela posição em `partidas_jogador`."""


def _partidas_do_jogador(fase_atual: dict) -> list:
    """Jogos do confronto do jogador já disputados na fase (`[]`, `[ida]`
    ou `[ida, volta]`, `partida.Partida` com os minutos dos gols)."""
    return fase_atual.get("partidas_jogador", [])


def _aguardando_penaltis(fase_atual: dict) -> bool:
    """O confronto do jogador já teve a ida e a volta e continua pendente —
    só acontece com o agregado empatado (o decidido fecha na hora)."""
    return fase_atual["confronto_pendente"] is not None and len(_partidas_do_jogador(fase_atual)) == 2


def _concluir_confronto_do_jogador(jogo: EstadoJogo, confronto: tuple) -> None:
    """Fecha o confronto do jogador já decidido (tupla de 6 de
    `confronto_ida_e_volta`): registra vitória/eliminação, soma o confronto
    e o vencedor em `jogo.fase_atual` (o do jogador vai para o fim, como
    sempre na web), limpa o pendente e a disputa de pênaltis e fecha a fase
    (`_fechar_fase`, que grava)."""
    time_a, time_b, vencedor = confronto[:3]
    perdedor = time_b if vencedor == time_a else time_a
    vencedor.registrar_vitoria()
    perdedor.registrar_eliminacao()

    jogo.fase_atual["confrontos"] = jogo.fase_atual["confrontos"] + [confronto]
    jogo.fase_atual["proximos"] = jogo.fase_atual["proximos"] + [vencedor]
    jogo.fase_atual["confronto_pendente"] = None
    jogo.disputa_penaltis = None
    _fechar_fase(jogo)


def _times_do_confronto_do_jogador(fase_atual: dict) -> tuple | None:
    """`(time_a, time_b)` do confronto do jogador na ordem de mando: o
    pendente ou, depois de decidido, o mandante/visitante da ida. `None` se
    o jogador não jogou nesta fase."""
    if fase_atual["confronto_pendente"] is not None:
        return fase_atual["confronto_pendente"]
    partidas = _partidas_do_jogador(fase_atual)
    if not partidas:
        return None
    return partidas[0].mandante, partidas[0].visitante


def _partida_para_exibir(partida, indice: int, retomada: bool = False) -> dict:
    """Dados de uma `Partida` já jogada para `partida.html`: rótulo, times,
    placar e a lista de gols em ordem de minuto, cada um com o time que
    marcou (o template não decide de quem é o gol). `retomada=True` = jogo
    que veio de um save (E-023-T21), sem os minutos dos gols: o template não
    carrega o relógio ao vivo, nem num 0 x 0."""
    return {
        "rotulo": ROTULOS_DOS_JOGOS[indice],
        "retomada": retomada,
        "mandante": partida.mandante,
        "visitante": partida.visitante,
        "gols_mandante": partida.gols_mandante,
        "gols_visitante": partida.gols_visitante,
        "gols": [
            {
                "minuto": minuto,
                "lado": lado,
                "time": partida.mandante if lado == MANDANTE else partida.visitante,
            }
            for minuto, lado in partida.gols
        ],
    }


def _proxima_acao(jogo: EstadoJogo, time_a, time_b) -> dict:
    """O que o jogador faz depois do que a tela mostra:
    - `{"tipo": "jogar", "rotulo", "botao", "mandante", "visitante",
      "em_casa"}` — falta a ida ou a volta;
    - `{"tipo": "penaltis"}` — ida e volta jogadas, agregado empatado;
    - `{"tipo": "seguir"}` — confronto decidido (a fase já foi fechada).
    """
    fase_atual = jogo.fase_atual
    if fase_atual["confronto_pendente"] is None:
        return {"tipo": "seguir"}
    partidas = _partidas_do_jogador(fase_atual)
    jogados = len(partidas)
    if jogados == 2:
        return {"tipo": "penaltis"}
    mandante, visitante = mando_do_proximo_jogo((time_a, time_b), partidas)
    rotulo = ROTULOS_DOS_JOGOS[jogados]
    return {
        "tipo": "jogar",
        "rotulo": rotulo,
        "botao": f"Começar {rotulo[0].lower()}{rotulo[1:]}",
        "mandante": mandante,
        "visitante": visitante,
        "em_casa": mandante == jogo.time_escolhido,
    }


def _contexto_partida(jogo: EstadoJogo, time_a, time_b) -> dict:
    """Contexto de `partida.html` (E-023): o último jogo disputado do
    confronto do jogador (`partida`, ou `None` antes da ida), o agregado
    parcial/final (`None` antes da ida), os jogos já disputados (`jogos`),
    os pênaltis do confronto já decidido (`None` se não houve) e a próxima
    ação."""
    fase_atual = jogo.fase_atual
    partidas = _partidas_do_jogador(fase_atual)

    partida = None
    if partidas:
        indice = len(partidas) - 1
        retomada = indice < fase_atual.get("partidas_retomadas", 0)
        partida = _partida_para_exibir(partidas[indice], indice, retomada)
    agregado = None
    if partidas:
        gols_a, gols_b = agregado_parcial(partidas)
        agregado = {"gols_a": gols_a, "gols_b": gols_b, "completo": len(partidas) == 2}

    penaltis = None
    confronto_jogador, _ = _separar_confronto_do_jogador(jogo, fase_atual["confrontos"])
    if confronto_jogador is not None and len(confronto_jogador) == 6:
        penaltis = confronto_jogador[5]["penaltis"]

    return {
        "campeonato": jogo.campeonato,
        "temporada": jogo.temporada,
        "time_escolhido": jogo.time_escolhido,
        "nome_fase": nome_fase_curto(fase_atual["nome_fase"]),
        "progresso": progresso_da_fase(jogo, len(jogo.classificados)),
        "time_a": time_a,
        "time_b": time_b,
        "partida": partida,
        "agregado": agregado,
        # Jogos já disputados (`Partida`s, ida primeiro), para a lista
        # "Ida"/"Volta" do card do agregado (E-023-T18).
        "jogos": list(partidas),
        "penaltis": penaltis,
        "proxima_acao": _proxima_acao(jogo, time_a, time_b),
    }


@router.get("/fase/partida")
def tela_partida(request: Request):
    """Tela do confronto do jogador em ida e volta (E-023). Só leitura:
    nunca simula nem grava — recarregar reexibe o mesmo jogo, com os mesmos
    gols.

    Antes da ida mostra o card do jogo e o botão "Começar jogo de ida";
    depois de cada jogo mostra o placar, os gols (`<ol class="gols-partida">`
    com `data-minuto`/`data-lado`, contrato da decisão 8 para o
    `partida.js` da T16) e a próxima ação: "Começar jogo de volta", "Ir
    para os pênaltis" (agregado empatado) ou "Ver a fase" (`/fase`).

    Sem jogo → 404; fase ainda não montada (ou temporada encerrada) →
    `/fase`, que monta/redireciona; fase sem o jogador → `/fase`.
    """
    jogo = obter_jogo()
    if jogo is None:
        raise HTTPException(status_code=404, detail="Nenhum jogo em andamento. Comece um novo jogo.")
    if jogo.fase_atual is None:
        return RedirectResponse(url="/fase", status_code=303)

    times = _times_do_confronto_do_jogador(jogo.fase_atual)
    if times is None:
        return RedirectResponse(url="/fase", status_code=303)

    return templates.TemplateResponse(request, "partida.html", _contexto_partida(jogo, *times))


@router.post("/fase/partida/jogar")
def jogar_partida():
    """Simula o PRÓXIMO jogo do confronto do jogador (ida com `time_a` em
    casa, depois volta com `time_b` em casa, com `jogo.pesos`), guarda a
    `Partida` em `fase_atual["partidas_jogador"]` e volta pra
    `GET /fase/partida` (PRG).

    Depois da volta: agregado decidido → o confronto é fechado na hora
    (vitória/eliminação, tupla de 6 e `_fechar_fase`, que grava a fase com
    os `"detalhes"`); agregado empatado → fica pendente, à espera dos
    pênaltis (`/fase/penaltis`). Gol fora não desempata.

    Depois da ida e da volta empatada, grava a fase parcial
    (`_gravar_fase_parcial`): sair e carregar continua na volta ou nos
    pênaltis (a disputa em si não é gravada, recomeça do zero).

    Sem jogo ou fase → 404; sem confronto do jogador pendente ou com a ida
    e a volta já jogadas → 400, sem mudar nada.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.fase_atual is None:
        raise HTTPException(status_code=404, detail="Nenhuma fase em andamento.")

    fase_atual = jogo.fase_atual
    pendente = fase_atual["confronto_pendente"]
    partidas = _partidas_do_jogador(fase_atual)
    if pendente is None or len(partidas) >= 2:
        raise HTTPException(status_code=400, detail="Não há jogo do seu time para disputar agora.")

    partidas = partidas + [jogar_proxima_partida(pendente, partidas, jogo.pesos)]
    fase_atual["partidas_jogador"] = partidas

    gols_a, gols_b = agregado_parcial(partidas)
    if len(partidas) == 2 and gols_a != gols_b:
        ida, volta = partidas
        time_a, time_b = pendente
        _concluir_confronto_do_jogador(jogo, confronto_ida_e_volta(time_a, time_b, ida, volta))
    else:
        # Fim da ida, ou volta com o agregado empatado: a fase fica parcial.
        _gravar_fase_parcial(jogo)

    return RedirectResponse(url="/fase/partida", status_code=303)


def _gravar_fase_parcial(jogo: EstadoJogo) -> None:
    """Grava a fase em jogo no meio (jogo de ida salvo, E-023): os
    classificados da fase atual, as fases já fechadas e a fase parcial
    (`montar_fase_parcial`: bots já decididos + ida, e a volta se já foi
    jogada). Carregar esse save continua na volta (ou nos pênaltis) sem
    resimular os bots. Save travado vira `save_pendente`, como sempre."""
    fase_atual = jogo.fase_atual
    fase_parcial = montar_fase_parcial(
        fase_atual["nome_fase"],
        fase_atual["confrontos"],
        fase_atual["confronto_pendente"],
        _partidas_do_jogador(fase_atual),
    )
    salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados, fase_parcial=fase_parcial)


def _turno_atual(estado_disputa: dict) -> str:
    """Indica de quem é a vez de cobrar: "a" (jogador chuta) ou "b"
    (adversário chuta, jogador escolhe o lado do goleiro).

    Mesma alternância usada dentro do laço de `disputa_penaltis`: `time_a`
    sempre cobra primeiro em cada rodada, então as sequências só ficam do
    mesmo tamanho quando é a vez de `time_a` cobrar de novo.
    """
    if len(estado_disputa["sequencia_a"]) == len(estado_disputa["sequencia_b"]):
        return "a"
    return "b"


def _iniciar_disputa_penaltis(jogo: EstadoJogo, confronto_pendente: tuple) -> None:
    """Cria a disputa de pênaltis do confronto pendente, sempre guardando o
    time do jogador como "time_a" do estado (`criar_disputa`) — é essa
    posição que faz `cobranca_time_a` representar o chute do jogador e
    `cobranca_time_b` representar a escolha do goleiro dele, igual ao que
    `disputa_penaltis(interativo=True)` já fazia no terminal (que também
    sempre chamava com o time do jogador em primeiro, invertendo os
    argumentos quando ele era o segundo do confronto).
    """
    time_a_original, time_b_original = confronto_pendente
    jogador_e_time_a_original = jogo.time_escolhido == time_a_original
    jogador, adversario = (
        (time_a_original, time_b_original) if jogador_e_time_a_original else (time_b_original, time_a_original)
    )

    jogo.disputa_penaltis = {
        "estado": criar_disputa(jogador, adversario),
        "time_a_original": time_a_original,
        "time_b_original": time_b_original,
        "jogador_e_time_a_original": jogador_e_time_a_original,
        "adversario": adversario,
    }


def _concluir_disputa_penaltis(jogo: EstadoJogo) -> None:
    """Fecha a disputa de pênaltis em andamento (empate no agregado,
    E-023): monta a tupla de 6 com a ida, a volta e os pênaltis
    (`confronto_ida_e_volta`, pênaltis do ponto de vista do `time_a` do
    confronto) e fecha o confronto (`_concluir_confronto_do_jogador`:
    vitória/eliminação, soma na fase, limpa a disputa e `_fechar_fase`).
    """
    disputa = jogo.disputa_penaltis
    estado_disputa = disputa["estado"]
    time_a_original = disputa["time_a_original"]
    time_b_original = disputa["time_b_original"]

    if disputa["jogador_e_time_a_original"]:
        penaltis = (estado_disputa["gols_a"], estado_disputa["gols_b"])
    else:
        penaltis = (estado_disputa["gols_b"], estado_disputa["gols_a"])

    ida, volta = _partidas_do_jogador(jogo.fase_atual)
    confronto = confronto_ida_e_volta(time_a_original, time_b_original, ida, volta, penaltis)
    _concluir_confronto_do_jogador(jogo, confronto)


@router.get("/fase/penaltis")
def tela_penaltis(request: Request, aleatorio: bool = False):
    """Mostra o placar atual da disputa de pênaltis do confronto do jogador
    e pede a próxima decisão (canto do chute ou lado do goleiro), uma
    cobrança por vez.

    `?aleatorio=1` só deixa a opção "Aleatório" já marcada no formulário
    (usado depois de um clique sem escolha) — não altera estado nenhum.

    Só existe no empate do agregado (E-023): com a ida ou a volta ainda por
    jogar, redireciona pra `/fase/partida`; sem confronto pendente, pra
    `/fase`.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.fase_atual is None:
        raise HTTPException(status_code=404, detail="Nenhuma fase em andamento.")

    confronto_pendente = jogo.fase_atual["confronto_pendente"]
    if confronto_pendente is None:
        return RedirectResponse(url="/fase", status_code=303)
    if not _aguardando_penaltis(jogo.fase_atual):
        return RedirectResponse(url="/fase/partida", status_code=303)

    if jogo.disputa_penaltis is None:
        _iniciar_disputa_penaltis(jogo, confronto_pendente)

    estado_disputa = jogo.disputa_penaltis["estado"]

    return templates.TemplateResponse(
        request,
        "penaltis.html",
        {
            "campeonato": jogo.campeonato,
            "temporada": jogo.temporada,
            "time_escolhido": jogo.time_escolhido,
            "adversario": jogo.disputa_penaltis["adversario"],
            "gols_jogador": estado_disputa["gols_a"],
            "gols_adversario": estado_disputa["gols_b"],
            "sequencia_jogador": estado_disputa["sequencia_a"],
            "sequencia_adversario": estado_disputa["sequencia_b"],
            "vez_do_jogador_chutar": _turno_atual(estado_disputa) == "a",
            "cantos": CANTOS,
            "aleatorio_marcado": aleatorio,
        },
    )


@router.post("/fase/penaltis")
def cobrar_penalti(canto: Annotated[str | None, Form()] = None):
    """Aplica UMA cobrança da disputa de pênaltis em andamento (chute do
    jogador ou lado do goleiro dele, conforme a vez) e redireciona de volta
    pra `GET /fase/penaltis` — até a disputa terminar, quando o confronto é
    fechado e o redirecionamento volta pra `GET /fase`.

    Valores de `canto`:
    - ausente (nenhum radio marcado) ou vazio (`""`): não aplica cobrança;
      volta pra tela com "Aleatório" já marcado (`?aleatorio=1`).
    - `"aleatorio"`: sorteia (mesmo comportamento de "nulo" no terminal).
    - `"1"`/`"2"`/`"3"`: canto escolhido.
    - qualquer outro valor: 400.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.fase_atual is None or jogo.disputa_penaltis is None:
        raise HTTPException(status_code=404, detail="Nenhuma disputa de pênaltis em andamento.")

    if canto is None:
        return RedirectResponse(url="/fase/penaltis?aleatorio=1", status_code=303)

    if canto == "aleatorio":
        canto_escolhido = None
    elif canto in {"1", "2", "3"}:
        canto_escolhido = int(canto)
    else:
        raise HTTPException(status_code=400, detail="Canto inválido.")

    estado_disputa = jogo.disputa_penaltis["estado"]
    if _turno_atual(estado_disputa) == "a":
        cobranca_time_a(estado_disputa, canto=canto_escolhido)
    else:
        cobranca_time_b(estado_disputa, canto=canto_escolhido)

    if not estado_disputa["terminada"]:
        return RedirectResponse(url="/fase/penaltis", status_code=303)

    _concluir_disputa_penaltis(jogo)
    return RedirectResponse(url="/fase", status_code=303)


@router.post("/fase/seguir")
def seguir_fase():
    """"Seguir" da fase decidida — só navega: a fase já foi fechada e
    gravada quando ficou decidida (`_fechar_fase`). Passa os classificados
    da fase para a próxima e segue pra `GET /campeao` se a temporada acabou
    (campeão definido), senão pro dashboard da carreira (`GET /carreira`),
    de onde "Jogar próxima fase" volta pra `GET /fase`.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.fase_atual is None:
        raise HTTPException(status_code=404, detail="Nenhuma fase em andamento pra avançar.")

    if jogo.fase_atual["confronto_pendente"] is not None:
        raise HTTPException(
            status_code=400, detail="Ainda falta decidir o confronto do seu time nesta fase."
        )

    jogo.classificados = jogo.fase_atual["proximos"]
    jogo.fase_atual = None

    if jogo.campeao is not None:
        return RedirectResponse(url="/campeao", status_code=303)

    return RedirectResponse(url="/carreira", status_code=303)


@router.get("/campeao")
def tela_campeao(request: Request):
    """Mostra o campeão da temporada, indicando se foi o time do jogador."""
    jogo = obter_jogo()
    if jogo is None or jogo.campeao is None:
        raise HTTPException(status_code=404, detail="Nenhum campeão definido ainda.")

    return templates.TemplateResponse(
        request,
        "campeao.html",
        {
            "campeonato": jogo.campeonato,
            "temporada": jogo.temporada,
            "campeao": jogo.campeao,
            "jogador_foi_campeao": jogo.time_escolhido == jogo.campeao,
            "final": _final_da_temporada(jogo),
        },
    )


MAXIMO_DE_DIGITOS = 6
"""Tamanho máximo do número no formulário de investimento: bem acima de
qualquer compra possível, e evita converter textos gigantes."""


def _ler_quantidade(texto: str) -> int | None:
    """Converte uma quantidade do formulário (já sem espaços): em branco
    vale 0; `None` se não for um inteiro a partir de 0. Só dígitos ASCII:
    "²" passa em `isdigit()`, mas `int()` não converte."""
    if not texto:
        return 0
    if texto.isascii() and texto.isdecimal() and len(texto) <= MAXIMO_DE_DIGITOS:
        return int(texto)
    return None


def _ler_compra(jogo: EstadoJogo, pontos_forca: str, pacotes_marketing: str) -> tuple[Compra | None, list[str]]:
    """`(Compra, [])` com a compra do jogador já validada, ou `(None, erros)`."""
    pontos = _ler_quantidade(pontos_forca)
    pacotes = _ler_quantidade(pacotes_marketing)
    erros = []
    if pontos is None:
        erros.append("Reforços: escolha uma das opções da lista.")
    if pacotes is None:
        erros.append("Marketing: escolha uma das opções da lista.")
    if erros:
        return None, erros
    compra = Compra(pontos_forca=pontos, pacotes_marketing=pacotes)
    erros = erros_da_compra(jogo.time_escolhido, compra)
    return (None, erros) if erros else (compra, [])


@router.post("/campeao/continuar")
def continuar_para_proxima_temporada(
    request: Request,
    pontos_forca: Annotated[str, Form()] = "",
    pacotes_marketing: Annotated[str, Form()] = "",
):
    """Vira a temporada da carreira (E-024): paga cota e bilheteria a todos,
    aplica a compra do jogador e as dos rivais, sorteia o chaveamento e
    grava uma vez só a temporada nova. Segue para o dashboard (`/carreira`).

    Campos ausentes ou em branco valem 0; sem nenhum, é "pular". Compra
    inválida → a tela de investimento com `.erros` e status 400, sem mudar
    nada. Sem campeão (inclusive ao repetir o POST) → 404.

    Tudo é feito sobre `jogo.times_do_campeonato`, os mesmos objetos
    `Equipe` da temporada que acabou. Com o save travado a virada vale em
    memória e o retrato pendente já é o da temporada nova: tentar de novo só
    grava, não investe outra vez.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.campeao is None:
        raise HTTPException(status_code=404, detail="Nenhum campeão definido ainda.")

    pontos_forca, pacotes_marketing = pontos_forca.strip(), pacotes_marketing.strip()
    compra, erros = _ler_compra(jogo, pontos_forca, pacotes_marketing)
    if compra is None:
        return renderizar_investimento(
            request, jogo, pontos_forca, pacotes_marketing, erros, status_code=400
        )

    times = jogo.times_do_campeonato
    id_jogador = jogo.time_escolhido.id
    evolucoes = virar_temporada(times, jogo.time_escolhido, compra)
    jogo.resumo_investimento = {
        "jogador": next(evolucao for evolucao in evolucoes if evolucao.id_time == id_jogador),
        "rivais": rivais_que_mais_cresceram(evolucoes, id_jogador),
        "saldo": jogo.time_escolhido.financas,
    }

    jogo.temporada += 1
    jogo.classificados = sortear_classificados(times)
    jogo.fases_da_temporada = []
    jogo.fase_atual = None
    jogo.campeao = None
    salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados)

    return RedirectResponse(url="/carreira", status_code=303)
