"""Motor de partida (E-023): pesos da carreira e, depois, a simulação.

Módulo puro: sem I/O, sem web e sem acesso a banco.
"""

from dataclasses import dataclass, fields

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
