"""Motor de partida (E-023): pesos da carreira e simulação de uma partida.

Módulo puro: sem I/O, sem web e sem acesso a banco.

Modelo: cada time tem uma média de gols esperada (λ) na partida. A cada
minuto (1-45 e 46-90, sem acréscimos) cada time marca com probabilidade
`λ / 90`. A diferença entre os dois λ vem da "vantagem" do mandante,
somada a partir de força, finanças, torcida e mando de campo (cada
parcela multiplicada pelo peso da carreira) e limitada a
`LIMITE_VANTAGEM`, para o favorito não vencer sempre.
"""

import math
import random
from dataclasses import dataclass, field, fields

MEDIA_GOLS_POR_TIME = 1.3
"""Gols esperados de cada time numa partida sem vantagem para ninguém."""

COEF_FORCA = 3.6
"""Peso da diferença de força, calibrado para investir compensar (E-024).

Com o valor antigo (1,2), gastar em força mal mudava os títulos, porque o
dinheiro guardado também ajuda (`COEF_FINANCAS`). Com 3,6, quem investe
todo ano ganha perto da chance justa (1 em 16) e quem nunca investe quase
não ganha. As metas estão em `tests/test_equilibrio_investimento.py`.
"""

COEF_FINANCAS = 0.5
COEF_TORCIDA = 0.3
COEF_MANDO = 0.3

LIMITE_VANTAGEM = 1.2
"""Teto (em módulo) da vantagem somada: impede o favorito sempre vencendo."""

MINUTOS_POR_TEMPO = 45
MINUTOS_DA_PARTIDA = 2 * MINUTOS_POR_TEMPO

MANDANTE = "mandante"
VISITANTE = "visitante"

PESO_MINIMO = 0
PESO_MAXIMO = 10
PESO_PADRAO = 5


@dataclass(frozen=True)
class Pesos:
    """Pesos de cada parâmetro no resultado das partidas de uma carreira.

    Cada peso é um inteiro de `PESO_MINIMO` (0 = parâmetro desligado) a
    `PESO_MAXIMO` (10 = efeito máximo). O padrão (`PESO_PADRAO` em todos)
    é o "equilibrado". Imutável: para mudar, crie um `Pesos` novo.
    """

    forca: int = PESO_PADRAO
    financas: int = PESO_PADRAO
    torcida: int = PESO_PADRAO
    mando: int = PESO_PADRAO

    def __post_init__(self):
        for campo in fields(self):
            valor = getattr(self, campo.name)
            # bool é subclasse de int em Python, então precisa ser barrado à parte.
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise ValueError(
                    f"O peso '{campo.name}' precisa ser um número inteiro "
                    f"(recebido: {valor!r})."
                )
            if not PESO_MINIMO <= valor <= PESO_MAXIMO:
                raise ValueError(
                    f"O peso '{campo.name}' precisa estar entre "
                    f"{PESO_MINIMO} e {PESO_MAXIMO} (recebido: {valor})."
                )


@dataclass
class Partida:
    """Resultado de uma partida simulada.

    `mandante`/`visitante` são `Equipe`s. `gols` lista cada gol como
    `(minuto, lado)`, com `lado` igual a `MANDANTE` ou `VISITANTE`, em
    ordem de minuto (no mesmo minuto, o do mandante vem antes).
    """

    mandante: object
    visitante: object
    gols_mandante: int = 0
    gols_visitante: int = 0
    gols: list[tuple[int, str]] = field(default_factory=list)


def _proporcao(valor, outro):
    """Fração `valor / (valor + outro)`, ou `None` se a soma não for positiva.

    Valores negativos contam como 0 (mantém a fração entre 0 e 1).
    """
    valor, outro = max(0, valor), max(0, outro)
    soma = valor + outro
    if soma <= 0:
        return None
    return valor / soma


def calcular_vantagem(mandante, visitante, pesos):
    """Vantagem do mandante (negativa = visitante favorito), já limitada.

    Força entra pela diferença (escala 0-100); finanças como proporção
    entre os dois times (bônus de qualidade relativo, de -1 a +1, sem
    depender da escala em R$); torcida só soma para o mandante; mando é
    um bônus fixo. Proporção com soma 0 (ex.: os dois sem torcida) não
    conta, então nunca divide por zero.
    """
    diferenca_forca = (mandante.forca - visitante.forca) / 100
    vantagem = pesos.forca / PESO_MAXIMO * COEF_FORCA * diferenca_forca

    fatia_financas = _proporcao(mandante.financas, visitante.financas)
    if fatia_financas is not None:
        vantagem += pesos.financas / PESO_MAXIMO * COEF_FINANCAS * (2 * fatia_financas - 1)

    fatia_torcida = _proporcao(mandante.fas, visitante.fas)
    if fatia_torcida is not None:
        vantagem += pesos.torcida / PESO_MAXIMO * COEF_TORCIDA * fatia_torcida

    vantagem += pesos.mando / PESO_MAXIMO * COEF_MANDO

    return max(-LIMITE_VANTAGEM, min(LIMITE_VANTAGEM, vantagem))


def gols_esperados(mandante, visitante, pesos):
    """Média de gols `(λ_mandante, λ_visitante)` da partida."""
    vantagem = calcular_vantagem(mandante, visitante, pesos)
    return (
        MEDIA_GOLS_POR_TIME * math.exp(vantagem / 2),
        MEDIA_GOLS_POR_TIME * math.exp(-vantagem / 2),
    )


def simular_partida(mandante, visitante, pesos, rng=None):
    """Simula uma partida de 2 tempos de 45 minutos e devolve a `Partida`.

    `rng` é um `random.Random` (resultado reproduzível com semente);
    `None` usa o módulo `random` (vale `random.seed`). A cada minuto
    sorteia primeiro o mandante e depois o visitante.
    """
    sorteio = rng if rng is not None else random
    lambda_mandante, lambda_visitante = gols_esperados(mandante, visitante, pesos)
    chance_mandante = lambda_mandante / MINUTOS_DA_PARTIDA
    chance_visitante = lambda_visitante / MINUTOS_DA_PARTIDA

    partida = Partida(mandante, visitante)
    for minuto in range(1, MINUTOS_DA_PARTIDA + 1):
        if sorteio.random() < chance_mandante:
            partida.gols_mandante += 1
            partida.gols.append((minuto, MANDANTE))
        if sorteio.random() < chance_visitante:
            partida.gols_visitante += 1
            partida.gols.append((minuto, VISITANTE))
    return partida
