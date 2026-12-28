import random

from estatisticas import pontos_na_temporada
from partida import Partida, Pesos, simular_partida
from penaltis import disputa_penaltis

NOMES_FASE = {
    1: "Final",
    2: "Semifinal",
    4: "Quartas de Final",
    8: "Oitavas de Final",
    16: "16-avos de Final",
    32: "32-avos de Final",
}


def nome_da_fase(num_confrontos):
    return NOMES_FASE.get(num_confrontos, f"Rodada de {num_confrontos * 2}")


def total_de_fases(total_times: int) -> int:
    """Conta quantas fases o mata-mata tem com `total_times` times.

    A cada fase sobra a metade arredondada para cima (o ímpar avança direto
    com bye): `n -> (n + 1) // 2`, até sobrar 1 time. Com 0 ou 1 time não há
    fase nenhuma.
    """
    fases = 0
    times = total_times
    while times > 1:
        times = (times + 1) // 2
        fases += 1
    return fases


def numero_da_fase(times_na_fase: int, total_times: int) -> tuple[int, int] | None:
    """Diz que fase é esta: `(N, M)` para mostrar "Fase N de M" (E-022).

    Calculado pelo número de times ainda vivos, não pelo histórico (funciona
    mesmo em save com histórico incompleto, ID-014). `M` é
    `total_de_fases(total_times)`; `N = M - total_de_fases(times_na_fase) + 1`.
    Devolve `None` quando não dá para dizer: `total_times < 2`,
    `times_na_fase < 2` ou `times_na_fase > total_times`.
    """
    if total_times < 2 or times_na_fase < 2 or times_na_fase > total_times:
        return None
    total = total_de_fases(total_times)
    return total - total_de_fases(times_na_fase) + 1, total


def sortear_classificados(times):
    """Embaralha `times` pra definir a ordem inicial do chaveamento de uma
    temporada nova. Não altera a lista recebida — retorna uma cópia.
    """
    classificados = list(times)
    random.shuffle(classificados)
    return classificados


def unificar_time_escolhido(time_escolhido, times):
    """Devolve uma lista NOVA igual a `times`, mas com o elemento de mesmo
    id do `time_escolhido` trocado pelo próprio objeto `time_escolhido`.

    Assim o time do jogador vira um objeto só: vitórias e títulos somados
    no chaveamento aparecem também na ficha (que lê `time_escolhido`). A
    busca é por `==` (igualdade de `Equipe` pelo id); a troca garante
    identidade (`is`). Não altera a lista recebida e mantém a ordem.

    `times=None` (temporada ainda não sorteada) → `None`; sem o time na
    lista → cópia igual.
    """
    if times is None:
        return None
    return [time_escolhido if time == time_escolhido else time for time in times]


def completar_elenco(salvos, base):
    """Devolve uma lista NOVA na ordem de `base`, trocando cada time pelo de
    mesmo id em `salvos` (o próprio objeto, com a evolução da carreira).

    Time ausente de `salvos` (save antigo, que não guardava os eliminados)
    entra com o objeto de `base`: para a carreira não alterar o elenco base,
    passe uma `base` só dela (recém-lida ou copiada). Time de `salvos` que
    não está em `base` fica de fora. Não altera as listas nem os times.
    """
    salvo_por_id = {time.id: time for time in salvos if time.id is not None}
    return [salvo_por_id.get(time.id, time) for time in base]


def _registrar_resultado(confronto):
    """Soma vitória/eliminação (finanças e fãs) de um confronto decidido."""
    time_a, time_b, vencedor = confronto[:3]
    perdedor = time_b if vencedor == time_a else time_a
    vencedor.registrar_vitoria()
    perdedor.registrar_eliminacao()


def _texto_do_jogo(rotulo, partida):
    """`Jogo de ida: A 2 x 1 B` (mandante primeiro)."""
    return (
        f"{rotulo}: {partida.mandante} {partida.gols_mandante} x "
        f"{partida.gols_visitante} {partida.visitante}"
    )


def _quer_sair(mensagem):
    """Pergunta ENTER/'sair' no meio do confronto do jogador; True = sair."""
    escolha = input(mensagem).strip().lower()
    if escolha == "sair":
        print("\nProgresso salvo! Use 'Carregar jogo' no menu para continuar depois.")
        return True
    return False


def _jogar_confronto_do_jogador(
    nome_fase, pendente, time_escolhido, pesos, bots, partidas, ao_gravar_fase_parcial
):
    """Joga (ou termina, se `partidas` já traz a ida/volta de um save) o
    confronto do jogador: ida, volta, agregado e, se empatar, pênaltis
    interativos. Só placar final, sem relógio.

    `pendente` = `(time_a, time_b)` na ordem de mando; `bots` = tuplas de 6
    dos outros confrontos da fase (já decididos), usadas para montar a fase
    parcial passada a `ao_gravar_fase_parcial` ao fim da ida e da volta
    empatada. Devolve a tupla de 6, ou `None` se o jogador digitou 'sair'
    entre os jogos (a fase parcial já foi gravada).
    """
    time_a, time_b = pendente
    partidas = list(partidas)

    def gravar():
        if ao_gravar_fase_parcial is not None:
            ao_gravar_fase_parcial(montar_fase_parcial(nome_fase, bots, pendente, partidas))

    print(f"\n=== {nome_fase} ===")
    print(f" {time_a}  x  {time_b}  (ida na casa de {time_a}, volta na casa de {time_b})")

    if partidas:
        print(_texto_do_jogo("Jogo de ida (já disputado)", partidas[0]))
    else:
        partidas.append(simular_partida(time_a, time_b, pesos))
        print(_texto_do_jogo("Jogo de ida", partidas[0]))
        gravar()

    volta_ja_salva = len(partidas) == 2
    if volta_ja_salva:
        print(_texto_do_jogo("Jogo de volta (já disputado)", partidas[1]))
    else:
        if _quer_sair("\nENTER para o jogo de volta, ou digite 'sair' para voltar ao menu: "):
            return None
        partidas.append(simular_partida(time_b, time_a, pesos))
        print(_texto_do_jogo("Jogo de volta", partidas[1]))

    ida, volta = partidas
    gols_a, gols_b = agregado_do_confronto(ida, volta)
    print(f"Agregado: {time_a} {gols_a} x {gols_b} {time_b}")

    penaltis = None
    if gols_a == gols_b:
        print("Agregado empatado: decisão nos pênaltis!")
        if not volta_ja_salva:
            gravar()
        if _quer_sair("ENTER para os pênaltis, ou digite 'sair' para voltar ao menu: "):
            return None
        if time_a == time_escolhido:
            _, pen_a, pen_b = disputa_penaltis(time_a, time_b, interativo=True)
        else:
            _, pen_b, pen_a = disputa_penaltis(time_b, time_a, interativo=True)
        penaltis = (pen_a, pen_b)

    return confronto_ida_e_volta(time_a, time_b, ida, volta, penaltis)


def gerar_rodadas(
    classificados,
    time_escolhido=None,
    campeonato="",
    pesos=None,
    fases_da_temporada=None,
    fase_parcial=None,
    ao_gravar_fase_parcial=None,
):
    """Gera as rodadas eliminatórias uma a uma (lazy), até sobrar um campeão.

    `classificados` já deve estar na ordem do chaveamento (embaralhada para um
    jogo novo, ou como estava salva para retomar um jogo em andamento), e seus
    itens são objetos `Equipe` — cada vitória/eliminação atualiza finanças e
    fãs da equipe envolvida.
    Cada rodada produzida é uma tupla (nome_fase, confrontos, proximos), em que
    `confrontos` é uma lista de tuplas de 6 (time_a, time_b, vencedor, gols_a,
    gols_b, detalhe) — ida e volta, E-023, gols = agregado — e `proximos` é
    a lista de times que avançam para a próxima fase (usada para salvar o
    progresso do jogo).

    Todo confronto tem 2 jogos (`simular_partida` com `pesos`; `None` =
    `Pesos()`); mando por `decidir_mando` (sorteio, ou campanha na final,
    calculada sobre `fases_da_temporada` — fases já jogadas antes — mais as
    fases geradas aqui). Os confrontos dos outros são simulados primeiro;
    depois o do jogador imprime ida, volta e agregado e só vai aos pênaltis
    interativos no empate.

    Jogo de ida salvo (E-023): `ao_gravar_fase_parcial(fase_parcial)` é
    chamado ao fim da ida e da volta empatada do jogador; `fase_parcial`
    (de um save) retoma a PRIMEIRA fase por `retomar_fase_parcial`, sem
    resimular os outros nem somar finanças/fãs de novo. Se o jogador
    digitar 'sair' entre os jogos, o generator termina sem produzir a fase.
    """
    classificados = list(classificados)
    pesos = pesos if pesos is not None else Pesos()
    fases_jogadas = list(fases_da_temporada or [])

    while len(classificados) > 1:
        eh_final = eh_fase_final(classificados)
        jogaveis = list(classificados)
        avanca_direto = _separar_bye(jogaveis)
        pares = [(jogaveis[i], jogaveis[i + 1]) for i in range(0, len(jogaveis), 2)]

        partidas_do_jogador = []
        if fase_parcial is not None:
            nome_fase, bots, pendente, _, partidas_do_jogador = retomar_fase_parcial(
                classificados, fase_parcial
            )
            fase_parcial = None  # só vale para a primeira fase
            por_par = {frozenset((c[0].id, c[1].id)): c for c in bots}
        else:
            nome_fase = nome_da_fase(len(jogaveis) // 2)
            if campeonato:
                nome_fase = f"{nome_fase} - {campeonato}"
            pendente = None
            bots = []
            por_par = {}
            for time_x, time_y in pares:
                if time_escolhido in (time_x, time_y):
                    pendente = decidir_mando(time_x, time_y, eh_final, fases_jogadas)
                    continue
                time_a, time_b = decidir_mando(time_x, time_y, eh_final, fases_jogadas)
                confronto = simular_confronto(time_a, time_b, pesos)
                _registrar_resultado(confronto)
                bots.append(confronto)
                por_par[frozenset((time_x.id, time_y.id))] = confronto

        confronto_jogador = None
        if pendente is not None:
            confronto_jogador = _jogar_confronto_do_jogador(
                nome_fase, pendente, time_escolhido, pesos, bots,
                partidas_do_jogador, ao_gravar_fase_parcial,
            )
            if confronto_jogador is None:
                return
            _registrar_resultado(confronto_jogador)

        # Confrontos e proximos na ordem do chaveamento (bye no fim).
        confrontos = []
        for time_x, time_y in pares:
            if time_escolhido in (time_x, time_y) and confronto_jogador is not None:
                confrontos.append(confronto_jogador)
            else:
                confrontos.append(por_par[frozenset((time_x.id, time_y.id))])
        proxima_fase = [confronto[2] for confronto in confrontos]
        if avanca_direto is not None:
            proxima_fase.append(avanca_direto)

        fases_jogadas.append(registro_da_fase(nome_fase, confrontos))
        yield nome_fase, confrontos, list(proxima_fase)
        classificados = proxima_fase


def placar_ida_e_volta(ida, volta, agregado, penaltis=None):
    """Placar de um confronto ida e volta (E-023), do ponto de vista de
    `time_a` (primeiro número = gols do `time_a`).

    `ida`, `volta` e `agregado` são pares `(gols_a, gols_b)`; `penaltis` é
    `(pen_a, pen_b)` ou `None`. Devolve `(jogos, resumo)`, por exemplo
    `("2x1 | 0x1", "agregado 2x2, pên. 4x3")` — sem pênaltis, o trecho
    "pên." some. Separado em dois para o nome do `time_b` ir no meio.
    """
    jogos = f"{ida[0]}x{ida[1]} | {volta[0]}x{volta[1]}"
    resumo = f"agregado {agregado[0]}x{agregado[1]}"
    if penaltis is not None:
        resumo += f", pên. {penaltis[0]}x{penaltis[1]}"
    return jogos, resumo


def exibir_rodada(nome_fase, confrontos):
    """Imprime os confrontos de uma fase.

    Tupla de 5 (jogo único/pênaltis, formato antigo): `A 4 x 3 B -> A`.
    Tupla de 6 (ida e volta, E-023): `A 2x1 | 0x1 B (agregado 2x2, pên.
    4x3) -> A`, com os placares do ponto de vista de `time_a`. As duas
    formas podem aparecer na mesma lista.
    """
    print(f"\n--- {nome_fase} ---")

    largura_a = max(len(confronto[0]) for confronto in confrontos)
    largura_b = max(len(confronto[1]) for confronto in confrontos)

    for confronto in confrontos:
        time_a, time_b, vencedor, gols_a, gols_b = confronto[:5]
        if len(confronto) == 5:
            print(f"{time_a:<{largura_a}} {gols_a} x {gols_b} {time_b:<{largura_b}} -> {vencedor}")
            continue

        detalhe = confronto[5]
        ida, volta = detalhe["jogos"]
        jogos, resumo = placar_ida_e_volta(
            (ida.gols_mandante, ida.gols_visitante),
            (volta.gols_visitante, volta.gols_mandante),
            (gols_a, gols_b),
            detalhe["penaltis"],
        )
        print(f"{time_a:<{largura_a}} {jogos} {time_b:<{largura_b}} ({resumo}) -> {vencedor}")


def _separar_bye(classificados):
    """Remove e retorna o último time de `classificados` quando o total for
    ímpar (ele avança direto para a próxima fase, sem jogar); se o total for
    par, não mexe na lista e retorna `None`.

    Lógica duplicada de propósito a partir do trecho equivalente dentro de
    `gerar_rodadas` (decisão do Caio: os dois caminhos ficam 100%
    independentes nesta fatia, sem risco de alterar o comportamento do
    terminal).
    """
    if len(classificados) % 2 != 0:
        avanca_direto = classificados[-1]
        del classificados[-1]
        return avanca_direto
    return None


def montar_confrontos_fase(
    classificados,
    time_escolhido=None,
    campeonato="",
    pesos=None,
    fases_da_temporada=None,
    rng=None,
):
    """Monta os confrontos de UMA fase a partir de `classificados` e resolve
    automaticamente (ida e volta, `simular_confronto`) todo confronto que
    não envolve `time_escolhido`.

    Diferente de `gerar_rodadas` (generator que percorre a temporada inteira
    e decide o confronto do jogador de forma interativa), esta função cuida
    só da fase atual e deixa o confronto do jogador em aberto — pensada para
    o fluxo web, em que esse confronto é resolvido aos poucos, entre
    requisições HTTP.

    Mesma regra de `gerar_rodadas` (E-023): mando de cada par por
    `decidir_mando` (sorteio; na final, campanha sobre
    `fases_da_temporada`), partidas com `pesos` (`None` = `Pesos()`) e
    `registrar_vitoria`/`registrar_eliminacao` para cada confronto
    resolvido. `rng` vai para o sorteio de mando e para as partidas.

    Retorna (nome_fase, confrontos_resolvidos, confronto_pendente,
    proximos_parciais):
    - `confrontos_resolvidos`: lista de tuplas de 6 (time_a, time_b,
      vencedor, gols_a, gols_b, detalhe) — mesmo formato de `gerar_rodadas`,
      gols = agregado — para cada par que não envolve `time_escolhido`.
    - `confronto_pendente`: tupla (time_a, time_b) do par que envolve
      `time_escolhido`, já na ordem de mando (`time_a` manda a ida), ainda
      sem jogo; `None` se essa fase não tiver o time do jogador.
    - `proximos_parciais`: times que já se sabe que avançam (vencedores dos
      confrontos resolvidos, mais o "bye" quando houver) — falta somar o
      vencedor de `confronto_pendente`, quando ele existir, para fechar a
      próxima fase.
    """
    pesos = pesos if pesos is not None else Pesos()
    eh_final = eh_fase_final(classificados)
    classificados = list(classificados)
    avanca_direto = _separar_bye(classificados)

    nome_fase = nome_da_fase(len(classificados) // 2)
    if campeonato:
        nome_fase = f"{nome_fase} - {campeonato}"

    confrontos_resolvidos = []
    confronto_pendente = None
    proximos_parciais = []

    for i in range(0, len(classificados), 2):
        time_x, time_y = classificados[i], classificados[i + 1]
        time_a, time_b = decidir_mando(time_x, time_y, eh_final, fases_da_temporada, rng)

        if time_escolhido in (time_x, time_y):
            confronto_pendente = (time_a, time_b)
            continue

        confronto = simular_confronto(time_a, time_b, pesos, rng)
        _registrar_resultado(confronto)

        confrontos_resolvidos.append(confronto)
        proximos_parciais.append(confronto[2])

    if avanca_direto is not None:
        proximos_parciais.append(avanca_direto)

    return nome_fase, confrontos_resolvidos, confronto_pendente, proximos_parciais


def adversario_na_proxima_fase(classificados, time_escolhido, campeonato=""):
    """Diz contra quem `time_escolhido` vai jogar na fase montada a partir
    de `classificados`, sem decidir nenhum confronto.

    Usa exatamente a mesma regra de `montar_confrontos_fase` (bye para o
    último quando o total é ímpar, via `_separar_bye`; depois pares
    consecutivos `[0, 1], [2, 3]...`) — nunca supõe a posição do time no
    chaveamento. A comparação é por `==` (igualdade de `Equipe` pelo id).
    Não altera a lista recebida.

    Retorna:
    - `None` se há menos de 2 times ou se `time_escolhido` não está em
      `classificados` (ex.: foi eliminado);
    - `(nome_fase, None)` se o time avança direto (bye);
    - `(nome_fase, adversario)` nos demais casos.
    """
    if len(classificados) < 2 or time_escolhido not in classificados:
        return None

    classificados = list(classificados)
    avanca_direto = _separar_bye(classificados)

    nome_fase = nome_da_fase(len(classificados) // 2)
    if campeonato:
        nome_fase = f"{nome_fase} - {campeonato}"

    if avanca_direto == time_escolhido:
        return nome_fase, None

    indice = classificados.index(time_escolhido)
    # Pares consecutivos: o parceiro do índice par é o seguinte, e o do
    # ímpar é o anterior.
    indice_adversario = indice + 1 if indice % 2 == 0 else indice - 1
    return nome_fase, classificados[indice_adversario]


def registro_da_fase(nome_fase, confrontos):
    """Monta o registro de uma fase para o histórico, identificando cada
    time pelo `id` (e não pelo objeto `Equipe` nem pelo nome).

    `confrontos` é a lista de tuplas (time_a, time_b, vencedor, gols_a,
    gols_b) produzida por `gerar_rodadas`/`montar_confrontos_fase`. Retorna
    `{"nome_fase": nome_fase, "confrontos": [[id_a, id_b, id_vencedor,
    gols_a, gols_b], ...]}` — com listas (não tuplas), que é o formato
    gravado no JSON. Não altera a lista recebida.

    Tuplas de 6 (ida e volta, E-023, com o `detalhe` no fim) geram também
    a chave `"detalhes"`, alinhada com `"confrontos"` (ids, sem os minutos
    dos gols). Com tuplas de 5 a fase sai igual a antes, sem a chave.
    Misturar tuplas de 5 e de 6 na mesma fase levanta `ValueError`; fase
    sem confrontos sai sem `"detalhes"`.
    """
    tamanhos = {len(confronto) for confronto in confrontos}
    if len(tamanhos) > 1:
        raise ValueError(
            "Uma fase não pode misturar confrontos de jogo único com "
            "confrontos de ida e volta."
        )

    registro = {
        "nome_fase": nome_fase,
        "confrontos": [
            [time_a.id, time_b.id, vencedor.id, gols_a, gols_b]
            for time_a, time_b, vencedor, gols_a, gols_b, *_ in confrontos
        ],
    }
    if tamanhos == {6}:
        registro["detalhes"] = [_detalhe_em_ids(confronto[5]) for confronto in confrontos]
    return registro


def _jogo_em_ids(partida):
    """`Partida` → `[id_mandante, id_visitante, gols_mandante,
    gols_visitante]` (formato de `"detalhes"`; os minutos dos gols não vão
    para o histórico)."""
    return [
        partida.mandante.id,
        partida.visitante.id,
        partida.gols_mandante,
        partida.gols_visitante,
    ]


def _detalhe_em_ids(detalhe):
    """Detalhe em memória (`{"jogos": [Partida, ...], "penaltis": (a, b) |
    None}`) → item de `"detalhes"`, com ids e listas."""
    penaltis = detalhe["penaltis"]
    return {
        "jogos": [_jogo_em_ids(partida) for partida in detalhe["jogos"]],
        "penaltis": list(penaltis) if penaltis is not None else None,
    }


def eh_fase_final(classificados):
    """A fase montada com `classificados` é a final de verdade: exatamente
    2 times vivos (com 3, o confronto único + bye ainda não é a final)."""
    return len(classificados) == 2


def decidir_mando(time_x, time_y, eh_final, fases_da_temporada, rng=None):
    """Decide o mando de um confronto: devolve `(time_a, time_b)`, com
    `time_a` mandante da ida e `time_b` da volta (E-023, decisão 3).

    - Fora da final: sorteio (`rng.random()`, ou o módulo `random` com
      `rng=None`).
    - Na final (`eh_final=True`): quem tem a melhor campanha nas
      `fases_da_temporada` já jogadas (`estatisticas.pontos_na_temporada`:
      pontos, depois saldo, depois gols marcados) manda a volta e vira
      `time_b`; empatando tudo, sorteio.
    """
    if eh_final:
        fases = fases_da_temporada or []
        campanha_x = pontos_na_temporada(fases, time_x.id)
        campanha_y = pontos_na_temporada(fases, time_y.id)
        if campanha_x > campanha_y:
            return time_y, time_x
        if campanha_y > campanha_x:
            return time_x, time_y

    sorteio = rng if rng is not None else random
    if sorteio.random() < 0.5:
        return time_x, time_y
    return time_y, time_x


def agregado_do_confronto(ida, volta):
    """Soma os 2 jogos em `(gols_a, gols_b)`, com `time_a` = mandante da
    ida e visitante da volta. Gol fora de casa vale igual aos outros."""
    return (
        ida.gols_mandante + volta.gols_visitante,
        ida.gols_visitante + volta.gols_mandante,
    )


def confronto_ida_e_volta(time_a, time_b, ida, volta, penaltis=None):
    """Monta a tupla de 6 `(time_a, time_b, vencedor, gols_a, gols_b,
    detalhe)` a partir dos 2 jogos já jogados (e dos pênaltis, se houve).

    `gols_a`/`gols_b` = agregado; `detalhe = {"jogos": [ida, volta],
    "penaltis": (pen_a, pen_b) | None}`. Com agregado diferente, vence
    quem fez mais gols (e `penaltis` precisa ser `None`); com agregado
    empatado, `penaltis` é obrigatório e decide (não pode empatar) —
    senão `ValueError`. Não chama `registrar_vitoria`/`registrar_eliminacao`.
    """
    gols_a, gols_b = agregado_do_confronto(ida, volta)
    if gols_a != gols_b:
        if penaltis is not None:
            raise ValueError("Confronto decidido no agregado não vai para os pênaltis.")
        vencedor = time_a if gols_a > gols_b else time_b
    else:
        if penaltis is None:
            raise ValueError("Agregado empatado precisa ser decidido nos pênaltis.")
        pen_a, pen_b = penaltis
        if pen_a == pen_b:
            raise ValueError("A disputa de pênaltis não pode terminar empatada.")
        vencedor = time_a if pen_a > pen_b else time_b
        penaltis = (pen_a, pen_b)
    detalhe = {"jogos": [ida, volta], "penaltis": penaltis}
    return time_a, time_b, vencedor, gols_a, gols_b, detalhe


def simular_confronto(time_a, time_b, pesos, rng=None):
    """Simula um confronto inteiro sem jogador humano (E-023, decisão 4).

    Ida com `time_a` em casa, volta com `time_b` em casa e, se o agregado
    empatar, `disputa_penaltis(interativo=False)` (gol fora não desempata).
    Devolve a tupla de 6 de `confronto_ida_e_volta`. O `rng` vai para as
    partidas (os pênaltis usam o módulo `random`, como sempre). Não chama
    `registrar_vitoria`/`registrar_eliminacao` — isso fica com quem monta
    a fase, como hoje.
    """
    ida = simular_partida(time_a, time_b, pesos, rng)
    volta = simular_partida(time_b, time_a, pesos, rng)
    penaltis = None
    gols_a, gols_b = agregado_do_confronto(ida, volta)
    if gols_a == gols_b:
        _, pen_a, pen_b = disputa_penaltis(time_a, time_b, interativo=False)
        penaltis = (pen_a, pen_b)
    return confronto_ida_e_volta(time_a, time_b, ida, volta, penaltis)


def jogar_proxima_partida(pendente, partidas_jogadas, pesos, rng=None):
    """Simula o PRÓXIMO jogo de um confronto ida e volta jogado aos poucos
    (o do jogador na web, E-023) e devolve a `Partida` nova.

    `pendente` = `(time_a, time_b)` na ordem de mando; `partidas_jogadas` =
    `[]` (falta a ida, `time_a` em casa) ou `[ida]` (falta a volta,
    `time_b` em casa). Com 2 ou mais jogos levanta `ValueError` — o
    confronto não tem 3º jogo. Não altera a lista recebida nem registra
    vitória/eliminação.
    """
    mandante, visitante = mando_do_proximo_jogo(pendente, partidas_jogadas)
    return simular_partida(mandante, visitante, pesos, rng)


def mando_do_proximo_jogo(pendente, partidas_jogadas):
    """`(mandante, visitante)` do PRÓXIMO jogo de um confronto ida e volta
    (E-023): `pendente` = `(time_a, time_b)` na ordem de mando;
    `partidas_jogadas` = `[]` → ida, `time_a` em casa; `[ida]` → volta,
    `time_b` em casa. Com 2 ou mais jogos levanta `ValueError` — o
    confronto não tem 3º jogo. Não altera os argumentos."""
    time_a, time_b = pendente
    if len(partidas_jogadas) == 0:
        return time_a, time_b
    if len(partidas_jogadas) == 1:
        return time_b, time_a
    raise ValueError("O confronto já teve a ida e a volta: não há outro jogo.")


def agregado_parcial(partidas_jogadas):
    """Agregado `(gols_a, gols_b)` dos jogos já disputados de um confronto
    (`[]`, `[ida]` ou `[ida, volta]`), com `time_a` = mandante da ida.
    Sem jogos → `(0, 0)`."""
    gols_a = gols_b = 0
    for indice, partida in enumerate(partidas_jogadas):
        if indice == 0:
            gols_a += partida.gols_mandante
            gols_b += partida.gols_visitante
        else:
            gols_a += partida.gols_visitante
            gols_b += partida.gols_mandante
    return gols_a, gols_b


def montar_fase_parcial(nome_fase, confrontos_resolvidos, pendente, partidas_do_jogador):
    """Monta, em ids, a fase parcial (jogo de ida do jogador salvo, E-023).

    - `confrontos_resolvidos`: tuplas de 6 dos bots já decididos na fase;
    - `pendente`: `(time_a, time_b)` do confronto do jogador, na ordem de
      mando (`time_a` manda a ida);
    - `partidas_do_jogador`: `[ida]` ou `[ida, volta]` (`Partida`), com
      `time_a` em casa na ida e `time_b` na volta.

    Devolve `{"nome_fase", "confrontos", "detalhes", "pendente": {"id_a",
    "id_b", "ida": [gols_a, gols_b], "volta": [gols_a, gols_b] | None}}` —
    gols do pendente sempre do ponto de vista de `time_a`/`time_b` (não de
    mandante/visitante). O bye não entra: ao retomar, ele sai de
    `classificados`. `ValueError` com 0 ou mais de 2 partidas ou com o
    mando trocado. Não altera os argumentos.
    """
    if not 1 <= len(partidas_do_jogador) <= 2:
        raise ValueError("A fase parcial precisa da ida (e, no máximo, da volta) do jogador.")

    time_a, time_b = pendente
    ida = partidas_do_jogador[0]
    if ida.mandante != time_a or ida.visitante != time_b:
        raise ValueError("No jogo de ida, o time_a do confronto precisa ser o mandante.")

    volta = None
    if len(partidas_do_jogador) == 2:
        partida_volta = partidas_do_jogador[1]
        if partida_volta.mandante != time_b or partida_volta.visitante != time_a:
            raise ValueError("No jogo de volta, o time_b do confronto precisa ser o mandante.")
        volta = [partida_volta.gols_visitante, partida_volta.gols_mandante]

    registro = registro_da_fase(nome_fase, list(confrontos_resolvidos))
    return {
        "nome_fase": nome_fase,
        "confrontos": registro["confrontos"],
        "detalhes": registro.get("detalhes", []),
        "pendente": {
            "id_a": time_a.id,
            "id_b": time_b.id,
            "ida": [ida.gols_mandante, ida.gols_visitante],
            "volta": volta,
        },
    }


def retomar_fase_parcial(classificados, fase_parcial):
    """Remonta a fase parcial salva (`montar_fase_parcial`) com as `Equipe`
    de `classificados` — a lista da fase em jogo, com o bye no fim em total
    ímpar —, sem simular nada e sem `registrar_vitoria`/
    `registrar_eliminacao` (os bots já somaram finanças/fãs no retrato
    salvo dos times).

    Devolve `(nome_fase, confrontos_resolvidos, confronto_pendente,
    proximos_parciais, partidas_do_jogador)`: os 4 primeiros no formato de
    `montar_confrontos_fase` (confrontos em tuplas de 6, proximos com o
    bye no fim) e `partidas_do_jogador` = `[ida]` ou `[ida, volta]`
    (`Partida` sem os minutos dos gols, que não são salvos). As `Equipe`
    são os próprios objetos de `classificados` (identidade `is`), achados
    pelo id; id que não está lá levanta `ValueError`. Não altera os
    argumentos.
    """
    classificados = list(classificados)
    avanca_direto = _separar_bye(classificados)
    por_id = {time.id: time for time in classificados}

    def achar(id_time):
        if id_time not in por_id:
            raise ValueError(f"O time de id {id_time} da fase parcial não está nos classificados.")
        return por_id[id_time]

    detalhes = fase_parcial.get("detalhes") or []
    confrontos_resolvidos = []
    proximos_parciais = []
    for indice, (id_a, id_b, id_vencedor, gols_a, gols_b) in enumerate(fase_parcial["confrontos"]):
        detalhe = detalhes[indice]
        jogos = [
            Partida(achar(id_mandante), achar(id_visitante), gols_m, gols_v)
            for id_mandante, id_visitante, gols_m, gols_v in detalhe["jogos"]
        ]
        penaltis = detalhe.get("penaltis")
        detalhe_em_memoria = {
            "jogos": jogos,
            "penaltis": tuple(penaltis) if penaltis is not None else None,
        }
        vencedor = achar(id_vencedor)
        confrontos_resolvidos.append(
            (achar(id_a), achar(id_b), vencedor, gols_a, gols_b, detalhe_em_memoria)
        )
        proximos_parciais.append(vencedor)

    if avanca_direto is not None:
        proximos_parciais.append(avanca_direto)

    pendente = fase_parcial["pendente"]
    time_a, time_b = achar(pendente["id_a"]), achar(pendente["id_b"])
    gols_ida_a, gols_ida_b = pendente["ida"]
    partidas_do_jogador = [Partida(time_a, time_b, gols_ida_a, gols_ida_b)]
    if pendente.get("volta") is not None:
        gols_volta_a, gols_volta_b = pendente["volta"]
        partidas_do_jogador.append(Partida(time_b, time_a, gols_volta_b, gols_volta_a))

    return (
        fase_parcial["nome_fase"],
        confrontos_resolvidos,
        (time_a, time_b),
        proximos_parciais,
        partidas_do_jogador,
    )


def montar_classificacao(fases):
    """Reconstrói, a partir das fases de uma temporada, em que rodada cada
    time foi eliminado (campeão e vice tratados à parte, na final).
    Retorna uma lista de (rótulo, [nomes]) da melhor para a pior colocação.
    """
    grupos = []

    for indice in range(len(fases) - 1, -1, -1):
        nome_fase = fases[indice]["nome_fase"].split(" - ")[0]
        confrontos = fases[indice]["confrontos"]

        if indice == len(fases) - 1:
            time_a, time_b, vencedor, _, _ = confrontos[0]
            perdedor = time_b if vencedor == time_a else time_a
            grupos.append(("Campeão", [vencedor]))
            grupos.append(("Vice-campeão", [perdedor]))
        else:
            eliminados = []
            for time_a, time_b, vencedor, _, _ in confrontos:
                eliminados.append(time_b if vencedor == time_a else time_a)
            grupos.append((nome_fase, eliminados))

    return grupos
