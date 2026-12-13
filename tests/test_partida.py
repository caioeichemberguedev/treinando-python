"""Testes do motor de partida (E-023): `Pesos` da carreira (T1)."""

from dataclasses import FrozenInstanceError

import pytest

from partida import PESO_MAXIMO, PESO_MINIMO, PESO_PADRAO, Pesos

CAMPOS = ("forca", "financas", "torcida", "mando")


def test_constantes_dos_pesos():
    assert (PESO_MINIMO, PESO_PADRAO, PESO_MAXIMO) == (0, 5, 10)


def test_pesos_padrao_sao_equilibrados():
    pesos = Pesos()

    for campo in CAMPOS:
        assert getattr(pesos, campo) == 5


@pytest.mark.parametrize("campo", CAMPOS)
@pytest.mark.parametrize("valor", [PESO_MINIMO, PESO_MAXIMO])
def test_aceita_os_limites(campo, valor):
    pesos = Pesos(**{campo: valor})

    assert getattr(pesos, campo) == valor


@pytest.mark.parametrize(
    "argumentos",
    [
        {"forca": 11},
        {"mando": -1},
        {"torcida": True},
        {"financas": "5"},
        {"forca": 5.0},
        {"mando": None},
        {"torcida": False},
    ],
)
def test_valor_invalido_levanta_value_error(argumentos):
    with pytest.raises(ValueError):
        Pesos(**argumentos)


def test_mensagem_de_erro_cita_o_campo_e_os_limites():
    with pytest.raises(ValueError, match="forca.*entre 0 e 10"):
        Pesos(forca=11)


def test_pesos_sao_imutaveis():
    pesos = Pesos()

    with pytest.raises(FrozenInstanceError):
        pesos.forca = 3


def test_pesos_iguais_sao_iguais():
    assert Pesos(forca=2, mando=8) == Pesos(forca=2, mando=8)
    assert Pesos() == Pesos(5, 5, 5, 5)
    assert Pesos(forca=2) != Pesos()


def test_pesos_iguais_tem_mesmo_hash():
    assert hash(Pesos(torcida=0)) == hash(Pesos(torcida=0))


@pytest.mark.parametrize("campo", CAMPOS)
def test_todos_os_campos_sao_imutaveis(campo):
    pesos = Pesos()

    with pytest.raises(FrozenInstanceError):
        setattr(pesos, campo, 1)


def test_mensagem_de_erro_de_tipo_cita_o_campo():
    with pytest.raises(ValueError, match="financas.*inteiro"):
        Pesos(financas="5")


@pytest.mark.parametrize("campo", CAMPOS)
@pytest.mark.parametrize("valor", [-100, 11, 1000])
def test_fora_da_faixa_em_qualquer_campo(campo, valor):
    with pytest.raises(ValueError):
        Pesos(**{campo: valor})


def test_campo_desconhecido_levanta_type_error():
    with pytest.raises(TypeError):
        Pesos(sorte=5)
