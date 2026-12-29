"""Singular y plural de los textos de la interfaz."""
import pytest

from nido_aguila.servicios.texto import cuenta, lista_con_mas, plural, plural_de


@pytest.mark.parametrize("singular, esperado", [
    ("recibo", "recibos"), ("familia", "familias"), ("mensualidad", "mensualidades"), ("jugador", "jugadores"),
    ("tutor", "tutores"), ("vez", "veces"), ("lunes", "lunes"), ("día", "días"),
])
def test_plural_de(singular, esperado):
    assert plural_de(singular) == esperado


@pytest.mark.parametrize("n, esperado", [(0, "0 mensualidades"), (1, "1 mensualidad"), (2, "2 mensualidades"),
                                         (200, "200 mensualidades")])
def test_cuenta(n, esperado):
    assert cuenta(n, "mensualidad") == esperado


def test_plural_irregular():
    assert cuenta(1, "jugador dado de baja", "jugadores dados de baja") == "1 jugador dado de baja"
    assert cuenta(3, "jugador dado de baja", "jugadores dados de baja") == "3 jugadores dados de baja"
    assert plural(1, "debe", "deben") == "debe"
    assert plural(2, "debe", "deben") == "deben"


def test_lista_con_mas():
    assert lista_con_mas([], 3) == ""
    assert lista_con_mas(["Ana"], 3) == "Ana"
    assert lista_con_mas(["Ana", "Luis"], 3) == "Ana y Luis"
    assert lista_con_mas(["Ana", "Luis", "Sofía", "Mateo", "Diego"], 3) == "Ana, Luis, Sofía y 2 más"
