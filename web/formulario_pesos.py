"""Formulário dos pesos da partida (E-023): validação e contexto de template
compartilhados pela tela de escolher o time (`web/rotas/jogo.py`, novo
jogo) e pela tela de configurações da carreira (`web/rotas/carreira.py`).

Fica num módulo à parte porque `web/rotas/jogo.py` já importa de
`web/rotas/carreira.py` — se `carreira.py` importasse de `jogo.py`, o
import seria circular.

Os campos chegam do POST como texto (`str | None`, `None` = campo não veio)
e só viram `partida.Pesos` aqui: em branco vale o padrão (`PESO_PADRAO`),
então posts antigos sem os campos continuam válidos.
"""

from partida import PESO_MAXIMO, PESO_MINIMO, PESO_PADRAO, Pesos

CAMPOS_DE_PESO = (
    ("peso_forca", "forca", "Força", "Diferença de força entre os dois times."),
    ("peso_financas", "financas", "Finanças", "Bônus de qualidade para o time mais rico."),
    ("peso_torcida", "torcida", "Torcida", "A torcida empurra só o time da casa."),
    ("peso_mando", "mando", "Mando de campo", "Vantagem de jogar em casa."),
)
"""Pesos da partida no formulário (E-023): (nome do campo, campo de
`partida.Pesos`, rótulo, ajuda curta)."""


def texto_do_peso(valor: str | None) -> str:
    """Texto do campo de peso sem espaços nas pontas (`None` vira "")."""
    return (valor or "").strip()


def ler_peso(texto: str) -> int | None:
    """Converte o texto (já sem espaços) de um peso: em branco vale
    `PESO_PADRAO`; dígitos ASCII entre `PESO_MINIMO` e `PESO_MAXIMO` viram
    `int` ("²" passaria em `isdecimal()` sem ASCII, mas `int()` não
    converte); qualquer outra coisa é inválida (`None`)."""
    if not texto:
        return PESO_PADRAO
    if texto.isascii() and texto.isdecimal() and PESO_MINIMO <= int(texto) <= PESO_MAXIMO:
        return int(texto)
    return None


def pesos_do_formulario(valores: dict[str, str | None]) -> tuple[Pesos | None, list[str]]:
    """Lê os 4 pesos digitados (`valores` = nome do campo → texto, ou `None`
    se o campo não veio no POST) e devolve `(Pesos, [])` ou `(None, erros)`.

    Campo ausente ou em branco vale o padrão (`PESO_PADRAO`), para posts
    sem os campos continuarem válidos (regra de cada campo em `ler_peso`).
    """
    escolhidos = {}
    erros = []
    for nome_campo, campo_pesos, rotulo, _ajuda in CAMPOS_DE_PESO:
        peso = ler_peso(texto_do_peso(valores.get(nome_campo)))
        if peso is None:
            erros.append(f"{rotulo}: digite um número inteiro entre {PESO_MINIMO} e {PESO_MAXIMO}.")
        else:
            escolhidos[campo_pesos] = peso
    if erros:
        return None, erros
    return Pesos(**escolhidos), []


def valores_dos_pesos(pesos: Pesos) -> dict[str, str]:
    """Os pesos atuais no formato do formulário (nome do campo → texto),
    para a tela abrir preenchida com eles."""
    return {nome_campo: str(getattr(pesos, campo_pesos)) for nome_campo, campo_pesos, _rotulo, _ajuda in CAMPOS_DE_PESO}


def contexto_dos_pesos(valores: dict[str, str | None] | None = None) -> dict:
    """Parte do contexto de template do card "Pesos da partida".

    `campos_peso` traz, para cada peso, o nome do campo, o rótulo, a ajuda,
    o valor a exibir (o digitado sem espaços; em branco, ausente ou só
    espaços, o padrão) e `invalido` (marca `aria-invalid` no input). Vem
    também `peso_minimo`, `peso_maximo` e `peso_padrao` para o texto de
    ajuda e os limites do `<input type="number">`.
    """
    valores = valores or {}
    campos_peso = []
    for nome_campo, _campo_pesos, rotulo, ajuda in CAMPOS_DE_PESO:
        texto = texto_do_peso(valores.get(nome_campo))
        campos_peso.append({
            "nome": nome_campo,
            "rotulo": rotulo,
            "ajuda": ajuda,
            "valor": texto or PESO_PADRAO,
            "invalido": ler_peso(texto) is None,
        })
    return {
        "campos_peso": campos_peso,
        "peso_minimo": PESO_MINIMO,
        "peso_maximo": PESO_MAXIMO,
        "peso_padrao": PESO_PADRAO,
    }
