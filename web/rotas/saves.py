"""Rotas de carreiras salvas: listar, carregar (continuar) e excluir uma
carreira específica.

Espelha `escolher_save`/`carregar_jogo`/exclusão do terminal (`menu.py`).
Carregar uma carreira copia os dados salvos para `web/estado.py` junto com o
`nome_save`, então a carreira continua sendo gravada no MESMO arquivo de
`saves/` enquanto se joga pela web (E-018). Carregar em si só grava quando
precisa sortear a primeira temporada (sem histórico); entre temporadas volta
para a temporada encerrada, sem gravar (E-024).
Excluir uma carreira é uma ação destrutiva, então passa por uma tela de
confirmação antes do POST que efetivamente remove, do mesmo jeito que
`web/rotas/equipes.py` já faz para restaurar o elenco padrão.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from campeonato import completar_elenco, sortear_classificados
from equipe import Equipe
from persistencia import carregar_equipes, carregar_jogo_salvo, excluir_jogo_salvo, listar_saves
from web.estado import iniciar_jogo, registrar_retrato_carregado, salvar_jogo_em_andamento
from web.rotas.jogo import fase_atual_retomada
from web.templates_config import templates

router = APIRouter(tags=["saves"])


def _dados_do_save_existente(nome_save: str) -> dict:
    dados = carregar_jogo_salvo(nome_save)
    if dados is None:
        raise HTTPException(status_code=404, detail="Carreira salva não encontrada.")
    return dados


def _campeao_da_ultima_temporada(historico: list[dict], times: list[Equipe]) -> Equipe | None:
    """O campeão da última temporada do histórico, como o objeto de `times`.
    `None` sem histórico ou com o campeão fora de `times`."""
    if not historico:
        return None
    id_campeao = historico[-1]["campeao"]
    return next((time for time in times if time.id == id_campeao), None)


@router.get("/saves")
def tela_saves(request: Request):
    """Lista as carreiras salvas, com time/campeonato/temporada de cada uma
    (mesmos detalhes exibidos por `menu.escolher_save`).
    """
    saves = [{"nome": nome, **carregar_jogo_salvo(nome)} for nome in listar_saves()]
    return templates.TemplateResponse(request, "saves.html", {"saves": saves})


@router.post("/saves/{nome_save}/carregar")
def carregar_save(nome_save: str):
    """Carrega uma carreira salva para dentro do estado em memória e segue
    para o dashboard da carreira (`/carreira`, E-019), de onde "Jogar
    próxima fase" leva à fase atual.

    O jogo em memória guarda o `nome_save` da URL, então as próximas
    gravações da web vão para o mesmo arquivo em `saves/`.

    No meio da temporada (`classificados` preenchidos): não grava nada, e as
    fases já jogadas voltam do save para `jogo.fases_da_temporada` (E-014).

    Entre temporadas (`classificados` `None` com histórico, E-024): volta
    para a temporada encerrada, como estava depois da final — temporada,
    fases e campeão da última do histórico —, sem sortear nem gravar. A
    temporada nova só começa em `POST /campeao/continuar`.

    `classificados` `None` sem histórico (ou com o campeão fora do elenco):
    sorteia a partir do elenco da carreira e grava no mesmo arquivo.

    Os pesos da partida (E-023) também vão para o jogo em memória. O retrato
    lido do save vira `jogo.ultimo_retrato` (`registrar_retrato_carregado`,
    sem gravar), para `/carreira/configuracoes` regravá-lo com outros pesos.

    Jogo de ida salvo (E-023, `dados["fase_parcial"]`, gravado pela web ou
    pelo terminal): a fase em jogo é remontada em `jogo.fase_atual`
    (`fase_atual_retomada`) com os confrontos dos bots como estavam — sem
    resimular nem somar finanças/fãs de novo — e a ida (e a volta, se
    houver) do jogador; "Jogar próxima fase" cai na volta em
    `/fase/partida`, ou nos pênaltis. A fase parcial também entra no
    `ultimo_retrato`, para a tela de configurações não apagá-la. Fase
    parcial inconsistente com os classificados (id que não está lá) = save
    inválido: 404, sem trocar o jogo em memória.

    `times_do_campeonato` é o elenco da carreira: os times do save, com a
    evolução de cada um, completados pelo elenco base quando faltam (save
    antigo, `completar_elenco`). O escolhido, os classificados e o campeão
    são os mesmos objetos dele, então a evolução dos rivais também continua.
    """
    dados = _dados_do_save_existente(nome_save)

    campeonato = dados["campeonato"]
    # `carregar_equipes()` relê o arquivo: a base usada aqui é só da carreira.
    times = completar_elenco(dados["elenco"], carregar_equipes().get(campeonato, []))
    historico = dados["historico"]
    temporada = dados["temporada"]
    fases_da_temporada = dados["fases_da_temporada"]
    classificados = dados["classificados"]
    campeao = _campeao_da_ultima_temporada(historico, times) if classificados is None else None
    sorteou = classificados is None and campeao is None
    if campeao is not None:
        temporada = historico[-1]["temporada"]
        fases_da_temporada = historico[-1]["fases"]
        classificados = [campeao]
    elif sorteou:
        if len(times) < 2:
            raise HTTPException(
                status_code=400,
                detail="Esse campeonato não tem equipes suficientes para a nova temporada.",
            )
        classificados = sortear_classificados(times)

    # Monta a fase retomada ANTES de mexer no jogo em memória: fase parcial
    # inconsistente = save inválido (404), sem deixar nada meio carregado.
    fase_parcial = dados["fase_parcial"]
    fase_atual = None
    if fase_parcial is not None and dados["classificados"] is not None:
        try:
            fase_atual = fase_atual_retomada(classificados, fase_parcial)
        except ValueError:
            raise HTTPException(status_code=404, detail="Carreira salva não encontrada ou inválida.") from None

    jogo = iniciar_jogo(
        campeonato,
        dados["time_escolhido"],
        temporada,
        classificados,
        historico=historico,
        times_do_campeonato=times,
        nome_save=nome_save,
        fases_da_temporada=fases_da_temporada,
        pesos=dados["pesos"],
    )
    # O retrato lido do save (antes do sorteio, e já da temporada seguinte se
    # a última acabou) vira o `ultimo_retrato`: é o que está no disco, para
    # `/carreira/configuracoes` poder regravá-lo.
    registrar_retrato_carregado(
        jogo, dados["temporada"], dados["classificados"], dados["fases_da_temporada"], fase_parcial
    )
    jogo.fase_atual = fase_atual
    jogo.campeao = campeao
    if sorteou:
        salvar_jogo_em_andamento(jogo, jogo.temporada, jogo.classificados)

    return RedirectResponse(url="/carreira", status_code=303)


@router.get("/saves/{nome_save}/excluir")
def confirmar_exclusao_save(request: Request, nome_save: str):
    """Tela de confirmação exibida antes de excluir uma carreira de verdade —
    ação destrutiva, espelhando a confirmação "s/n" que o terminal pede.
    """
    _dados_do_save_existente(nome_save)
    return templates.TemplateResponse(request, "saves_confirmar_exclusao.html", {"nome_save": nome_save})


@router.post("/saves/{nome_save}/excluir")
def excluir_save(nome_save: str):
    """Exclui a carreira definitivamente — chamado só a partir da tela de
    confirmação (`confirmar_exclusao_save`).
    """
    if not excluir_jogo_salvo(nome_save):
        raise HTTPException(status_code=404, detail="Carreira salva não encontrada.")
    return RedirectResponse(url="/saves", status_code=303)
