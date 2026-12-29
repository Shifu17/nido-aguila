"""Textos para el personal: singular y plural sin escribir «mensualidad{'es' if n != 1 else ''}» a mano."""
from __future__ import annotations

_VOCALES = "aeiouáéíóú"


def plural_de(palabra: str) -> str:
    """Plural de una palabra en español: «recibo» → «recibos», «mensualidad» → «mensualidades», «vez» → «veces».

    Para frases o palabras irregulares, pasa el plural a `plural()` o `cuenta()`.
    """
    if not palabra:
        return palabra
    final = palabra[-1].lower()
    if final in _VOCALES:
        return palabra + "s"
    if final == "z":
        return palabra[:-1] + "ces"
    if final == "s":                     # «análisis», «lunes»: no cambian
        return palabra
    return palabra + "es"


def plural(n: int, singular: str, plural: str | None = None) -> str:
    """La palabra que corresponde a `n`, sin el número: plural(2, "familia") → «familias»."""
    return singular if n == 1 else (plural or plural_de(singular))


def cuenta(n: int, singular: str, plural_: str | None = None) -> str:
    """El número con su palabra: cuenta(1, "mensualidad") → «1 mensualidad»; cuenta(3, ...) → «3 mensualidades»."""
    return f"{n} {plural(n, singular, plural_)}"


def lista_con_mas(nombres: list[str], maximo: int) -> str:
    """«Ana, Luis, Sofía y 2 más»: los primeros `maximo` y cuántos faltan."""
    if not nombres:
        return ""
    visibles = nombres[:maximo]
    resto = len(nombres) - len(visibles)
    if resto:
        return ", ".join(visibles) + f" y {resto} más"
    if len(visibles) == 1:
        return visibles[0]
    return ", ".join(visibles[:-1]) + " y " + visibles[-1]
