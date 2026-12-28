"""Regras do investimento entre temporadas (E-024).

Módulo puro: sem I/O, sem web e sem acesso a banco. Terminal e web usam as
mesmas funções.

Modelo: na virada de temporada todo time recebe uma cota fixa mais a
bilheteria (renda que cresce com a torcida) e pode gastar o que tem em
reforços (força, cada ponto mais caro que o anterior) e em marketing
(pacotes de torcedores). O jogador escolhe a compra dele; os rivais sorteiam
a deles. `virar_temporada` aplica tudo de uma vez.
"""

import random
from dataclasses import dataclass, fields

from equipe import Equipe

COTA_POR_TEMPORADA = 4_000_000
"""Dinheiro (R$) que todo time recebe na virada de temporada."""

FORCA_MAXIMA = 100

COEF_PRECO_FORCA = 3
"""O ponto que leva o time à força `m` custa `COEF_PRECO_FORCA * m ** 3`.

Era 2 antes da bilheteria: com a renda extra, os rivais chegavam quase todos
à força máxima em 10 temporadas.
"""

RENDA_POR_TORCEDOR = 10
"""Bilheteria: R$ que cada torcedor rende ao time em toda virada.

É o que faz misturar força e marketing render mais títulos que só força.
"""

PRECO_PACOTE_MARKETING = 1_000_000
TORCEDORES_POR_PACOTE = 60_000
LIMITE_PACOTES_MARKETING = 10
"""Máximo de pacotes de marketing por time em cada virada."""

RIVAL_GASTO_MINIMO = 0.05
RIVAL_GASTO_MAXIMO = 0.55
"""Faixa sorteada da parte do dinheiro disponível que um rival gasta.

A média (30%) dita o ritmo dos rivais; a largura faz eles evoluírem
diferente uns dos outros (com 15% a 45% ficavam parecidos demais).
"""

RIVAL_FATIA_FORCA_MINIMA = 0.5
RIVAL_FATIA_FORCA_MAXIMA = 0.9
"""Faixa sorteada da verba do rival que vai para força (o resto: marketing)."""


@dataclass(frozen=True)
class Compra:
    """O que um time compra numa virada de temporada.

    Os dois campos são inteiros a partir de 0; `Compra()` é "pular". Se a
    compra cabe no time (dinheiro e limites), quem diz é `erros_da_compra`.
    """

    pontos_forca: int = 0
    pacotes_marketing: int = 0

    def __post_init__(self) -> None:
        for campo in fields(self):
            valor = getattr(self, campo.name)
            # bool é subclasse de int em Python, então precisa ser barrado à parte.
            if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
                raise ValueError(
                    f"'{campo.name}' precisa ser um número inteiro a partir "
                    f"de 0 (recebido: {valor!r})."
                )


@dataclass(frozen=True)
class Evolucao:
    """O que mudou em um time na virada (`gasto` em R$, sem descontar cota e bilheteria)."""

    id_time: int
    forca_antes: int
    forca_depois: int
    torcida_antes: int
    torcida_depois: int
    gasto: int


def custo_do_ponto(nivel: int) -> int:
    """Preço (R$) do ponto que leva o time de `nivel - 1` para `nivel`."""
    if not 1 <= nivel <= FORCA_MAXIMA:
        raise ValueError(
            f"O nível de força precisa estar entre 1 e {FORCA_MAXIMA} (recebido: {nivel})."
        )
    return COEF_PRECO_FORCA * nivel ** 3


def custo_dos_reforcos(forca: int, pontos: int) -> int:
    """Preço (R$) de subir `pontos` a partir de `forca`.

    `ValueError` se passar de `FORCA_MAXIMA`.
    """
    return sum(custo_do_ponto(nivel) for nivel in range(forca + 1, forca + pontos + 1))


def custo_da_compra(forca: int, compra: Compra) -> int:
    """Preço total (R$) da compra para um time com essa `forca`."""
    return (
        custo_dos_reforcos(forca, compra.pontos_forca)
        + compra.pacotes_marketing * PRECO_PACOTE_MARKETING
    )


def maximo_de_pontos(forca: int, dinheiro: int) -> int:
    """Quantos pontos de força cabem no `dinheiro`, sem passar de `FORCA_MAXIMA`."""
    pontos = 0
    for nivel in range(forca + 1, FORCA_MAXIMA + 1):
        dinheiro -= custo_do_ponto(nivel)
        if dinheiro < 0:
            break
        pontos += 1
    return pontos


def maximo_de_pacotes(dinheiro: int) -> int:
    """Quantos pacotes de marketing cabem no `dinheiro`, até o limite da virada."""
    return min(LIMITE_PACOTES_MARKETING, max(0, dinheiro) // PRECO_PACOTE_MARKETING)


def renda_de_bilheteria(equipe: Equipe) -> int:
    """Quanto (R$) a torcida atual da equipe rende na virada (só leitura).

    Conta a torcida de antes das compras: marketing comprado agora só rende
    a partir da próxima virada.
    """
    return equipe.fas * RENDA_POR_TORCEDOR


def dinheiro_disponivel(equipe: Equipe) -> int:
    """Saldo da equipe já com a cota e a bilheteria da virada (só leitura)."""
    return equipe.financas + COTA_POR_TEMPORADA + renda_de_bilheteria(equipe)


def erros_da_compra(equipe: Equipe, compra: Compra) -> list[str]:
    """Motivos, prontos para exibir, de a equipe não poder fazer a compra.

    Lista vazia = compra válida. Se a força passar do máximo, o custo não é
    conferido (não existe preço acima de `FORCA_MAXIMA`).
    """
    erros = []
    passa_do_maximo = (
        compra.pontos_forca > 0
        and equipe.forca + compra.pontos_forca > FORCA_MAXIMA
    )
    if passa_do_maximo:
        erros.append(
            f"A força não pode passar de {FORCA_MAXIMA} (atual: {equipe.forca}, "
            f"reforços pedidos: {compra.pontos_forca})."
        )
    if compra.pacotes_marketing > LIMITE_PACOTES_MARKETING:
        erros.append(
            f"O limite de marketing é de {LIMITE_PACOTES_MARKETING} pacotes por "
            f"temporada (pedidos: {compra.pacotes_marketing})."
        )
    if not passa_do_maximo:
        custo = custo_da_compra(equipe.forca, compra)
        disponivel = dinheiro_disponivel(equipe)
        if custo > disponivel:
            erros.append(
                f"O investimento custa R$ {custo:,}, mas o time só tem "
                f"R$ {disponivel:,} disponíveis."
            )
    return erros


def decidir_compra_do_rival(equipe: Equipe, rng: random.Random | None = None) -> Compra:
    """Sorteia a compra de um rival.

    Primeiro sorteia a verba (parte do dinheiro disponível), depois a fatia
    dela que vai para força; o resto vai para marketing e a sobra de
    arredondamento fica guardada. Com a força no máximo, a verba vai toda
    para marketing. `rng=None` usa o módulo `random` (vale `random.seed`).
    """
    sorteio = rng if rng is not None else random
    parte = sorteio.uniform(RIVAL_GASTO_MINIMO, RIVAL_GASTO_MAXIMO)
    fatia_forca = sorteio.uniform(RIVAL_FATIA_FORCA_MINIMA, RIVAL_FATIA_FORCA_MAXIMA)
    if equipe.forca >= FORCA_MAXIMA:
        fatia_forca = 0

    verba = int(dinheiro_disponivel(equipe) * parte)
    verba_forca = int(verba * fatia_forca)
    return Compra(
        pontos_forca=maximo_de_pontos(equipe.forca, verba_forca),
        pacotes_marketing=maximo_de_pacotes(verba - verba_forca),
    )


def _aplicar_compra(equipe: Equipe, compra: Compra) -> Evolucao:
    """Paga cota e bilheteria, desconta a compra (já validada) e devolve o que mudou."""
    forca_antes, torcida_antes = equipe.forca, equipe.fas
    gasto = custo_da_compra(equipe.forca, compra)
    equipe.financas = dinheiro_disponivel(equipe) - gasto
    equipe.forca += compra.pontos_forca
    equipe.fas += compra.pacotes_marketing * TORCEDORES_POR_PACOTE
    return Evolucao(
        id_time=equipe.id,
        forca_antes=forca_antes,
        forca_depois=equipe.forca,
        torcida_antes=torcida_antes,
        torcida_depois=equipe.fas,
        gasto=gasto,
    )


def virar_temporada(
    times: list[Equipe],
    time_escolhido: Equipe,
    compra: Compra,
    rng: random.Random | None = None,
) -> list[Evolucao]:
    """Paga cota e bilheteria a todos e aplica a compra do jogador e as dos rivais.

    Altera as `Equipe`s de `times` e devolve uma `Evolucao` por time, na
    mesma ordem. Tudo é validado e decidido antes da primeira mudança, então
    um `ValueError` deixa todos os times como estavam. Ele acontece com
    compra inválida ou quando `time_escolhido` não é um dos objetos de
    `times`: uma cópia com o mesmo id ficaria desatualizada sem ninguém notar.
    """
    if not any(time is time_escolhido for time in times):
        raise ValueError("O time escolhido precisa ser um dos times da carreira.")
    erros = erros_da_compra(time_escolhido, compra)
    if erros:
        raise ValueError(" ".join(erros))

    compras = [
        compra if time is time_escolhido else decidir_compra_do_rival(time, rng)
        for time in times
    ]
    return [_aplicar_compra(time, escolha) for time, escolha in zip(times, compras)]


def rivais_que_mais_cresceram(
    evolucoes: list[Evolucao], id_jogador: int, quantos: int = 3
) -> list[Evolucao]:
    """Os `quantos` rivais que mais ganharam força (desempate: torcida, depois id)."""
    rivais = [evolucao for evolucao in evolucoes if evolucao.id_time != id_jogador]
    rivais.sort(
        key=lambda evolucao: (
            evolucao.forca_antes - evolucao.forca_depois,
            evolucao.torcida_antes - evolucao.torcida_depois,
            evolucao.id_time,
        )
    )
    return rivais[:quantos]
