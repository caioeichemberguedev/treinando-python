"""Rotas do fluxo de uma carreira: escolher campeonato/time, jogar fase a
fase e ver o campeão no final.

O confronto do jogador é resolvido passo a passo em `/fase/penaltis`
(uma cobrança por requisição, com escolha de canto pelo jogador) — os
demais confrontos da fase continuam resolvidos automaticamente
(`interativo=False`, dentro de `montar_confrontos_fase`).

Gravação da carreira (E-018), nos mesmos momentos do terminal e sempre via
`web.estado.salvar_jogo_em_andamento`: no novo jogo, quando a fase fica
decidida (`_fechar_fase` — a final já coroa o campeão e grava a próxima
temporada) e ao seguir para a próxima temporada. O "Seguir" da fase
decidida só navega até o dashboard da carreira (`/carreira`, E-019) — ou
até `/campeao` no fim da temporada — e não grava nada.
"""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from campeonato import montar_confrontos_fase, registro_da_fase, sortear_classificados, total_de_fases
from penaltis import CANTOS, cobranca_time_a, cobranca_time_b, criar_disputa
from equipe import Equipe
from estatisticas import confronto_da_final
from partida import PESO_MAXIMO, PESO_MINIMO, PESO_PADRAO, Pesos
from persistencia import carregar_equipes, gerar_nome_save
from web.estado import EstadoJogo, iniciar_jogo, obter_jogo, salvar_jogo_em_andamento
from web.rotas.carreira import progresso_da_fase
from web.templates_config import templates

router = APIRouter(tags=["jogo"])

CAMPOS_DE_PESO = (
    ("peso_forca", "forca", "Força", "Diferença de força entre os dois times."),
    ("peso_financas", "financas", "Finanças", "Bônus de qualidade para o time mais rico."),
    ("peso_torcida", "torcida", "Torcida", "A torcida empurra só o time da casa."),
    ("peso_mando", "mando", "Mando de campo", "Vantagem de jogar em casa."),
)
"""Pesos da partida no formulário do novo jogo (E-023): (nome do campo,
campo de `partida.Pesos`, rótulo, ajuda curta)."""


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
    """Contexto de `escolher_time.html`. `campos_peso` traz, para cada peso,
    o nome do campo, o rótulo, a ajuda, o valor a exibir (o digitado sem
    espaços, quando a tela volta com erro; em branco ou só espaços, o
    padrão) e `invalido` (marca `aria-invalid` no input). `id_escolhido`
    marca o time de novo."""
    valores = valores or {}
    campos_peso = []
    for nome_campo, _campo_pesos, rotulo, ajuda in CAMPOS_DE_PESO:
        texto = _texto_do_peso(valores.get(nome_campo))
        campos_peso.append({
            "nome": nome_campo,
            "rotulo": rotulo,
            "ajuda": ajuda,
            "valor": texto or PESO_PADRAO,
            "invalido": _ler_peso(texto) is None,
        })
    return {
        "campeonato": campeonato,
        "times": times,
        "erros": erros or [],
        "campos_peso": campos_peso,
        "peso_minimo": PESO_MINIMO,
        "peso_maximo": PESO_MAXIMO,
        "peso_padrao": PESO_PADRAO,
        "id_escolhido": id_escolhido,
    }


def _texto_do_peso(valor: str | None) -> str:
    """Texto do campo de peso sem espaços nas pontas (`None` vira "")."""
    return (valor or "").strip()


def _ler_peso(texto: str) -> int | None:
    """Converte o texto (já sem espaços) de um peso: em branco vale
    `PESO_PADRAO`; dígitos ASCII entre `PESO_MINIMO` e `PESO_MAXIMO` viram
    `int` ("²" passaria em `isdecimal()` sem ASCII, mas `int()` não
    converte); qualquer outra coisa é inválida (`None`)."""
    if not texto:
        return PESO_PADRAO
    if texto.isascii() and texto.isdecimal() and PESO_MINIMO <= int(texto) <= PESO_MAXIMO:
        return int(texto)
    return None


def _pesos_do_formulario(valores: dict[str, str | None]) -> tuple[Pesos | None, list[str]]:
    """Lê os 4 pesos digitados (`valores` = nome do campo → texto, ou `None`
    se o campo não veio no POST) e devolve `(Pesos, [])` ou `(None, erros)`.

    Campo ausente ou em branco vale o padrão (`PESO_PADRAO`), para posts
    sem os campos continuarem válidos (regra de cada campo em `_ler_peso`).
    """
    escolhidos = {}
    erros = []
    for nome_campo, campo_pesos, rotulo, _ajuda in CAMPOS_DE_PESO:
        peso = _ler_peso(_texto_do_peso(valores.get(nome_campo)))
        if peso is None:
            erros.append(f"{rotulo}: digite um número inteiro entre {PESO_MINIMO} e {PESO_MAXIMO}.")
        else:
            escolhidos[campo_pesos] = peso
    if erros:
        return None, erros
    return Pesos(**escolhidos), []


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
    pesos, erros = _pesos_do_formulario(valores)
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
    """Monta os confrontos da fase atual (a partir de `jogo.classificados`) e
    guarda o resultado em `jogo.fase_atual`, pra `GET /fase` só exibir sem
    recalcular a cada requisição.

    O confronto do jogador (`confronto_pendente`) fica guardado sem vencedor
    — quem resolve é o fluxo passo a passo de `/fase/penaltis`. Sem confronto
    pendente (jogador já eliminado), a fase já sai decidida e é fechada na
    hora (`_fechar_fase`).
    """
    nome_fase, confrontos, confronto_pendente, proximos = montar_confrontos_fase(
        jogo.classificados, jogo.time_escolhido, jogo.campeonato
    )

    jogo.fase_atual = {
        "nome_fase": nome_fase,
        "confrontos": confrontos,
        "confronto_pendente": confronto_pendente,
        "proximos": proximos,
    }

    if confronto_pendente is None:
        _fechar_fase(jogo)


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
    (`_retrato_apos_fase`).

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

    Se a fase ainda tiver o confronto do jogador pendente, redireciona pra
    `/fase/penaltis` em vez de exibir — essa tela só mostra fases já
    totalmente decididas.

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
        return RedirectResponse(url="/fase/penaltis", status_code=303)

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
    """Fecha a disputa de pênaltis em andamento: registra vitória/eliminação,
    soma o confronto decidido em `jogo.fase_atual` (mesmo formato usado
    pelos confrontos resolvidos automaticamente), limpa
    `jogo.disputa_penaltis` e fecha a fase (`_fechar_fase`), que agora está
    decidida.
    """
    disputa = jogo.disputa_penaltis
    estado_disputa = disputa["estado"]
    time_a_original = disputa["time_a_original"]
    time_b_original = disputa["time_b_original"]
    vencedor = estado_disputa["vencedor"]

    if disputa["jogador_e_time_a_original"]:
        gols_a, gols_b = estado_disputa["gols_a"], estado_disputa["gols_b"]
    else:
        gols_a, gols_b = estado_disputa["gols_b"], estado_disputa["gols_a"]

    perdedor = time_b_original if vencedor == time_a_original else time_a_original
    vencedor.registrar_vitoria()
    perdedor.registrar_eliminacao()

    jogo.fase_atual["confrontos"] = jogo.fase_atual["confrontos"] + [
        (time_a_original, time_b_original, vencedor, gols_a, gols_b)
    ]
    jogo.fase_atual["proximos"] = jogo.fase_atual["proximos"] + [vencedor]
    jogo.fase_atual["confronto_pendente"] = None
    jogo.disputa_penaltis = None
    _fechar_fase(jogo)


@router.get("/fase/penaltis")
def tela_penaltis(request: Request, aleatorio: bool = False):
    """Mostra o placar atual da disputa de pênaltis do confronto do jogador
    e pede a próxima decisão (canto do chute ou lado do goleiro), uma
    cobrança por vez.

    `?aleatorio=1` só deixa a opção "Aleatório" já marcada no formulário
    (usado depois de um clique sem escolha) — não altera estado nenhum.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.fase_atual is None:
        raise HTTPException(status_code=404, detail="Nenhuma fase em andamento.")

    confronto_pendente = jogo.fase_atual["confronto_pendente"]
    if confronto_pendente is None:
        return RedirectResponse(url="/fase", status_code=303)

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
            status_code=400, detail="Ainda falta decidir a disputa de pênaltis do seu time nesta fase."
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


@router.post("/campeao/continuar")
def continuar_para_proxima_temporada():
    """Segue direto para a próxima temporada da mesma carreira, sem passar
    pelo terminal: sorteia uma nova ordem de classificados a partir do
    roster completo do campeonato (`jogo.times_do_campeonato` — os mesmos
    objetos `Equipe` mutados ao longo da temporada anterior, não um elenco
    novo recarregado do arquivo), incrementa a temporada e zera a
    fase/campeão atuais — espelha o que `menu_pos_temporada` faz quando o
    jogador escolhe "Seguir para a próxima temporada" no terminal. Grava a
    nova temporada já sorteada no mesmo save e segue pro dashboard da
    carreira (`/carreira`), já na nova temporada.
    """
    jogo = obter_jogo()
    if jogo is None or jogo.campeao is None:
        raise HTTPException(status_code=404, detail="Nenhum campeão definido ainda.")

    times = jogo.times_do_campeonato

    jogo.temporada += 1
    jogo.classificados = sortear_classificados(times)
    jogo.fases_da_temporada = []
    jogo.fase_atual = None
    jogo.campeao = None
    salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados)

    return RedirectResponse(url="/carreira", status_code=303)
