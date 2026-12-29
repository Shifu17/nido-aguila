"""`@remota`: las funciones de servicios que la segunda PC puede pedirle a la principal.

Una función marcada se comporta igual que siempre con una conexión SQLite. Si recibe una `Remota` (la conexión de
la segunda PC), no toca ninguna base: le pide a la principal que la ejecute y regresa su resultado. Solo las
funciones marcadas están en `REGISTRO`, la lista cerrada que acepta el servidor.

Este módulo no importa nada de servicios: servicios lo importa a él.
"""
from __future__ import annotations

import functools
import sqlite3
from pathlib import Path
from collections.abc import Callable
from typing import Any, NoReturn, ParamSpec, TypeVar, cast

P = ParamSpec("P")
R = TypeVar("R")

# «modulo.funcion» → la función original. Lo que no está aquí, el servidor no lo ejecuta.
REGISTRO: dict[str, Callable[..., Any]] = {}

MENSAJE_SOLO_PRINCIPAL = ("Esto solo se puede hacer en la computadora principal del club, la que guarda los datos.")


class Remota(sqlite3.Connection):
    """Conexión de la segunda PC. Es una conexión SQLite vacía en memoria solo para que los tipos de las pantallas
    no cambien: cualquier intento de usarla como base avisa en vez de leer o escribir datos locales."""

    # Copias locales de archivos de la principal (logos), pedidas una vez: clave → ruta en esta PC.
    archivos: dict[str, Path | None]

    def llamar(self, nombre: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        raise NotImplementedError

    def _solo_principal(self, *_args: Any, **_kwargs: Any) -> NoReturn:
        from nido_aguila.servicios.errores import ErrorUsuario
        raise ErrorUsuario(MENSAJE_SOLO_PRINCIPAL)

    execute = executemany = executescript = cursor = backup = _solo_principal  # type: ignore[assignment]


def es_remota(con: sqlite3.Connection) -> bool:
    """True en la segunda PC: los respaldos, la USB y los archivos del club son cosa de la principal."""
    return isinstance(con, Remota)


def nombre_de(f: Callable[..., Any]) -> str:
    """nido_aguila.servicios.cobros.cobrar → «cobros.cobrar»."""
    return f"{f.__module__.rsplit('.', 1)[-1]}.{f.__name__}"


def remota(f: Callable[P, R]) -> Callable[P, R]:
    nombre = nombre_de(f)
    if nombre in REGISTRO:
        raise RuntimeError(f"Dos funciones remotas con el mismo nombre: {nombre}")
    REGISTRO[nombre] = f

    @functools.wraps(f)
    def envoltura(*args: P.args, **kwargs: P.kwargs) -> R:
        con = args[0] if args else kwargs.get("con")
        if isinstance(con, Remota):
            resto = {k: v for k, v in kwargs.items() if k != "con"}
            return cast(R, con.llamar(nombre, tuple(args[1:]), resto))
        return f(*args, **kwargs)

    return envoltura
