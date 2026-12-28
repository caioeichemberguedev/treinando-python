"""Estado do "jogo em andamento" na versão web, guardado em memória.

Um único jogo em andamento por vez no servidor (ID-001), sem login nem
múltiplos jogadores. Desde o E-018, a carreira também é gravada em `saves/`
como no terminal: o `EstadoJogo` guarda o `nome_save` do arquivo e
`salvar_jogo_em_andamento` é o único ponto da web que grava (as rotas nunca
chamam `persistencia.salvar_jogo` direto). Se o servidor reiniciar, o jogo
em memória se perde, mas a carreira continua em `saves/` até a última
gravação.

Desde o E-015, se o arquivo da carreira estiver travado por outro programa
(`persistencia.SaveTravado`), a gravação falha sem derrubar a rota: o
retrato não gravado fica em `EstadoJogo.save_pendente`, todas as páginas
mostram um aviso e `POST /carreira/salvar` tenta gravar de novo.

Desde o E-023, o jogo também guarda os pesos do motor de partida da
carreira (`EstadoJogo.pesos`), que vão para o save em toda gravação, e a
fase pode ser gravada no meio (jogo de ida do jogador salvo): o retrato
ganha a `fase_parcial` (formato de `campeonato.montar_fase_parcial`).

Desde o E-024, toda gravação leva o elenco inteiro da carreira
(`EstadoJogo.times_do_campeonato`), com a evolução de cada time, inclusive
dos eliminados.
"""

from dataclasses import dataclass, field

import persistencia
from equipe import Equipe
from partida import Pesos


@dataclass
class EstadoJogo:
    """Um jogo em andamento: campeonato, time escolhido, temporada atual,
    ordem de classificados no chaveamento e fases já jogadas na temporada.

    `fase_atual` guarda a fase que está sendo exibida em `GET /fase` (nome,
    confrontos já resolvidos, o confronto pendente do jogador — se ainda não
    decidido — e os classificados que avançam dela), pra não
    recalcular/resortear os confrontos a cada requisição — só é recalculada
    quando `None` (fase nova) e é limpa quando o jogador avança pra próxima
    fase (`POST /fase/seguir`). `campeao` só é preenchido quando a
    temporada termina.

    `disputa_penaltis` guarda, entre requisições, o estado (formato de
    `penaltis.criar_disputa`) da disputa de pênaltis em andamento do
    confronto pendente do jogador — o mesmo papel que a variável local
    `estado` tinha dentro de `disputa_penaltis()` no terminal, só que
    persistido aqui porque cada cobrança é uma requisição HTTP separada.
    `None` quando não há disputa em andamento.

    `fases_da_temporada` guarda as fases já fechadas da temporada atual no
    MESMO formato de ids das fases do histórico (cada uma vem de
    `campeonato.registro_da_fase`: `{"nome_fase", "confrontos": [[id_a,
    id_b, id_vencedor, gols_a, gols_b], ...]}`) — nada de objetos `Equipe`,
    então pode ir direto para o histórico/save. Desde o E-014 elas também
    são gravadas no save enquanto a temporada está em andamento e voltam ao
    carregar, então retomar no meio não perde as fases já jogadas. Uma fase
    já fechada nunca é alterada (o `historico` compartilha os mesmos dicts).

    `historico` guarda as temporadas já concluídas desta carreira, no mesmo
    formato usado por `persistencia`/`menu.py`: uma lista de dicts
    `{"temporada", "campeao", "fases"}` que identifica os times pelo `id`
    (`campeao` é o id do campeão; cada fase vem de
    `campeonato.registro_da_fase`, com confrontos `[id_a, id_b, id_vencedor,
    gols_a, gols_b]`). Nome/escudo são resolvidos só na exibição. Vazio num
    jogo novo; copiado do save quando uma carreira existente é carregada.

    `times_do_campeonato` guarda o elenco completo do campeonato nesta
    carreira — os MESMOS objetos `Equipe` (por identidade) de
    `time_escolhido` e `classificados`, tanto num jogo novo quanto num
    carregado, então a evolução (finanças/fãs/títulos) ganha jogando aparece
    nele. Vai para o save em toda gravação (E-024) e é usado em `POST
    /campeao/continuar` para sortear a próxima temporada. Vazio só em estado
    montado à mão (testes): aí o save guarda apenas o escolhido e os
    classificados.

    `nome_save` é o nome do arquivo da carreira em `saves/` (sem extensão):
    gerado por `persistencia.gerar_nome_save()` num jogo novo, ou o do save
    carregado. `None` só em estado montado à mão (testes) — jogo só em
    memória, que `salvar_jogo_em_andamento` nunca grava.

    `save_pendente` é o retrato `(temporada, classificados,
    fases_da_temporada, fase_parcial)` da última gravação que falhou porque
    o save estava travado (E-015) — os argumentos de
    `salvar_jogo_em_andamento` com as fases do momento da falha (E-014) e a
    fase parcial (jogo de ida salvo, E-023; `None` se não havia), para
    tentar de novo depois (`salvar_jogo_em_andamento(jogo,
    *jogo.save_pendente)`). `None` quando a última gravação deu certo (ou
    nenhuma falhou). Cada save é um retrato completo da carreira, então basta
    guardar o mais recente: se outra gravação falhar, ele é substituído.

    `pesos` são os pesos do motor de partida da carreira (`partida.Pesos`,
    E-023): escolhidos no novo jogo (padrão equilibrado) ou vindos do save
    ao carregar, e gravados em toda chamada de `salvar_jogo_em_andamento`.

    `ultimo_retrato` é o retrato `(temporada, classificados,
    fases_da_temporada, fase_parcial)` da última gravação que DEU CERTO — os mesmos
    valores passados a `persistencia.salvar_jogo`, com cópias das listas e
    das `Equipe`s (valores congelados na hora da gravação, B-025). O
    `time_escolhido` e o elenco (`times_do_campeonato`) não entram no
    retrato: ao regravar, vale o do classificado; quem está fora dos
    classificados sai com o valor da memória, que ainda é o do retrato,
    porque só os classificados jogam até a próxima gravação. Quem mudar um
    time fora deles precisa gravar em seguida, na mesma operação.
    Serve para regravar o mesmo retrato com outros pesos (tela de
    configurações da carreira) sem montar um retrato inconsistente no meio
    da fase. `None` enquanto nada foi gravado.

    `resumo_investimento` é o que mudou na última virada de temporada
    (E-024): `{"jogador": Evolucao, "rivais": [Evolucao, ...], "saldo"}`,
    com os rivais que mais cresceram. O dashboard mostra até a primeira fase
    da temporada nova fechar. Só em memória: some ao recarregar a carreira.
    """

    campeonato: str
    time_escolhido: Equipe
    temporada: int
    classificados: list[Equipe]
    fases_da_temporada: list = field(default_factory=list)
    fase_atual: dict | None = None
    disputa_penaltis: dict | None = None
    campeao: Equipe | None = None
    historico: list = field(default_factory=list)
    times_do_campeonato: list[Equipe] = field(default_factory=list)
    nome_save: str | None = None
    save_pendente: tuple | None = None
    pesos: Pesos = field(default_factory=Pesos)
    ultimo_retrato: tuple | None = None
    resumo_investimento: dict | None = None


_jogo_atual: EstadoJogo | None = None


def iniciar_jogo(
    campeonato: str,
    time_escolhido: Equipe,
    temporada: int,
    classificados: list[Equipe],
    historico: list | None = None,
    times_do_campeonato: list[Equipe] | None = None,
    nome_save: str | None = None,
    fases_da_temporada: list | None = None,
    pesos: Pesos | None = None,
) -> EstadoJogo:
    """Cria um novo jogo em andamento, substituindo o anterior (se houver).

    `historico`, `times_do_campeonato` e `fases_da_temporada` (fases já
    fechadas da temporada atual, formato de ids do histórico — vêm do save
    ao carregar no meio da temporada, E-014) são copiados (nunca guardados
    por referência) — a lista em si nunca é a mesma recebida pelo chamador,
    embora os objetos `Equipe` dentro de `times_do_campeonato` continuem
    sendo os mesmos (por identidade) que os de `classificados`, de propósito.
    `nome_save` amarra o jogo ao arquivo da carreira em `saves/`.
    `pesos=None` usa os pesos padrão (`Pesos()`, equilibrado).
    """
    global _jogo_atual
    _jogo_atual = EstadoJogo(
        campeonato=campeonato,
        time_escolhido=time_escolhido,
        temporada=temporada,
        classificados=classificados,
        historico=list(historico) if historico is not None else [],
        fases_da_temporada=list(fases_da_temporada) if fases_da_temporada is not None else [],
        times_do_campeonato=list(times_do_campeonato) if times_do_campeonato is not None else [],
        nome_save=nome_save,
        pesos=pesos if pesos is not None else Pesos(),
    )
    return _jogo_atual


def obter_jogo() -> EstadoJogo | None:
    """Retorna o jogo em andamento atual, ou `None` se nenhum foi iniciado."""
    return _jogo_atual


def encerrar_jogo() -> None:
    """Encerra o jogo em andamento: depois disso,
    `obter_jogo()` devolve `None`. Não grava nada em `saves/`."""
    global _jogo_atual
    _jogo_atual = None


def salvar_jogo_em_andamento(
    jogo: EstadoJogo,
    temporada: int,
    classificados: list[Equipe] | None,
    fases_da_temporada: list | None = None,
    fase_parcial: dict | None = None,
) -> bool:
    """Grava a carreira de `jogo` em `saves/<jogo.nome_save>.db`.

    `temporada` e `classificados` vêm por parâmetro (e não de `jogo`) porque,
    com a fase decidida, o retrato gravado é o "depois" — a próxima
    temporada, ou os classificados que avançam —, enquanto o `jogo` ainda
    guarda os da tela atual, igual ao terminal. `classificados=None` =
    temporada nova, ainda não sorteada. Campeonato, time escolhido e
    histórico vêm do `jogo`, assim como os pesos (`jogo.pesos`, E-023) e o
    elenco (`jogo.times_do_campeonato`, E-024; vazio = não informado). O save
    é regravado inteiro: sem o elenco, os eliminados perderiam a evolução.

    Fases da temporada em andamento (E-014): com `classificados=None`
    (temporada nova / campeão coroado) grava `[]`; nos demais casos grava
    `fases_da_temporada` se informado (a nova tentativa do save pendente,
    com as fases do momento da falha) ou, por padrão,
    `jogo.fases_da_temporada` (inclusive a fase que acabou de fechar).

    `fase_parcial` (E-023): a fase em jogo gravada no meio, depois da ida
    (ou da volta empatada) do jogador, no formato de
    `campeonato.montar_fase_parcial` — nesse caso `classificados` é a lista
    da fase em jogo. `None` (padrão) apaga a fase parcial do save, como
    quando a fase fecha. Com `classificados=None` ela é sempre descartada
    (temporada nova não tem fase em jogo).

    Não faz nada se `jogo.nome_save` for `None` (jogo só em memória) e
    devolve `True` (não há o que ficar pendente).

    Se o save estiver travado (`persistencia.SaveTravado`, E-015), não
    levanta: guarda `(temporada, classificados, fases, fase_parcial)` em
    `jogo.save_pendente` (com cópias das listas e das `Equipe`s, para o
    retrato não mudar junto com a memória, B-025 — as fases fechadas em si
    nunca mudam) e devolve
    `False` — o jogo segue em memória e a página mostra o aviso.
    Gravou → limpa `jogo.save_pendente`, guarda o retrato gravado em
    `jogo.ultimo_retrato` e devolve `True`.
    """
    if jogo.nome_save is None:
        return True
    if classificados is None:
        fases = []
        fase_parcial = None
    elif fases_da_temporada is not None:
        fases = list(fases_da_temporada)
    else:
        fases = list(jogo.fases_da_temporada)
    try:
        persistencia.salvar_jogo(
            jogo.nome_save,
            jogo.campeonato,
            jogo.time_escolhido,
            temporada,
            classificados,
            jogo.historico,
            fases,
            pesos=jogo.pesos,
            fase_parcial=fase_parcial,
            elenco=jogo.times_do_campeonato or None,
        )
    except persistencia.SaveTravado:
        jogo.save_pendente = (temporada, _copia(classificados), fases, fase_parcial)
        return False
    jogo.save_pendente = None
    jogo.ultimo_retrato = (temporada, _copia(classificados), list(fases), fase_parcial)
    return True


def registrar_retrato_carregado(
    jogo: EstadoJogo,
    temporada: int,
    classificados: list[Equipe] | None,
    fases_da_temporada: list | None,
    fase_parcial: dict | None = None,
) -> None:
    """Guarda em `jogo.ultimo_retrato` o retrato que JÁ está no save (lido
    ao carregar a carreira), no mesmo formato de `salvar_jogo_em_andamento`
    (`classificados=None` → fases `[]` e sem fase parcial). Não grava
    nada: serve para a tela de configurações regravar esse retrato com
    outros pesos mesmo quando o carregamento não gravou (carregar no meio
    da temporada, E-018) — inclusive a fase parcial (jogo de ida salvo,
    E-023), que senão seria apagada do save."""
    if classificados is None:
        fases, fase_parcial = [], None
    else:
        fases = list(fases_da_temporada or [])
    jogo.ultimo_retrato = (temporada, _copia(classificados), fases, fase_parcial)


def _copia(classificados: list[Equipe] | None) -> list[Equipe] | None:
    """Lista nova com `Equipe`s novas de mesmos valores: congela o retrato.
    Copiar só a lista não basta: montar a fase soma finanças/fãs dos bots
    nas `Equipe`s da memória, e regravar o retrato levaria esse prêmio para
    o save, pago de novo ao carregar (B-025)."""
    if classificados is None:
        return None
    return [Equipe.from_dict(time.to_dict()) for time in classificados]
