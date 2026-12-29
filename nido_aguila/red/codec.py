"""Lo que viaja entre las dos PC, en JSON con tipos conocidos (nunca pickle: no ejecuta nada al leerlo).

Números, textos, booleanos y listas van tal cual. Lo demás va como objeto con su tipo en «$t»: tupla, diccionario
(sus llaves pueden ser números), fecha, fecha y hora, ruta, bytes, conjunto y los dataclasses de
`nido_aguila.servicios` (Cargo, Jugador, Recibo…). Al leer solo se arman esas clases; cualquier otra cosa es error.
"""
from __future__ import annotations

import base64
import dataclasses
import importlib
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path, PurePath
from typing import Any

PAQUETE = "nido_aguila.servicios"


class ErrorCodec(ValueError):
    """Un dato que no se puede mandar o que llegó con un tipo desconocido."""


def codificar(valor: Any) -> Any:
    if valor is None or isinstance(valor, (bool, int, str)):
        return valor
    if isinstance(valor, float):
        return valor
    if isinstance(valor, list):
        return [codificar(v) for v in valor]
    if isinstance(valor, tuple):
        return {"$t": "tuple", "v": [codificar(v) for v in valor]}
    if isinstance(valor, dict):
        return {"$t": "dict", "v": [[codificar(k), codificar(v)] for k, v in valor.items()]}
    if isinstance(valor, datetime):
        return {"$t": "datetime", "v": valor.isoformat()}
    if isinstance(valor, date):
        return {"$t": "date", "v": valor.isoformat()}
    if isinstance(valor, PurePath):
        return {"$t": "path", "v": str(valor)}
    if isinstance(valor, bytes):
        return {"$t": "bytes", "v": base64.b64encode(valor).decode("ascii")}
    if isinstance(valor, (set, frozenset)):
        return {"$t": "set", "v": [codificar(v) for v in valor]}
    if dataclasses.is_dataclass(valor) and not isinstance(valor, type):
        clase = type(valor)
        if not clase.__module__.startswith(PAQUETE + "."):
            raise ErrorCodec(f"No se puede mandar un {clase.__qualname__}")
        return {"$t": "dc", "c": f"{clase.__module__.rsplit('.', 1)[-1]}.{clase.__qualname__}",
                "v": {c.name: codificar(getattr(valor, c.name)) for c in dataclasses.fields(valor)}}
    raise ErrorCodec(f"No se puede mandar un valor de tipo {type(valor).__name__}")


_NOMBRE = re.compile(r"^[a-z_]+\.[A-Za-z_][A-Za-z0-9_]*$")


def _clase(nombre: str) -> type:
    if not _NOMBRE.match(nombre):
        raise ErrorCodec(f"Tipo desconocido: {nombre!r}")
    modulo, clase = nombre.split(".")
    try:
        m = importlib.import_module(f"{PAQUETE}.{modulo}")
    except ImportError:
        raise ErrorCodec(f"Tipo desconocido: {nombre!r}") from None
    c = getattr(m, clase, None)
    if not (isinstance(c, type) and dataclasses.is_dataclass(c) and c.__module__ == m.__name__):
        raise ErrorCodec(f"Tipo desconocido: {nombre!r}")
    return c


def decodificar(dato: Any, sesion: Callable[[], Any] | None = None) -> Any:
    """`sesion`: en el servidor, toda Sesion que llegue se cambia por la del token (nunca se cree la que manden)."""
    if dato is None or isinstance(dato, (bool, int, float, str)):
        return dato
    if isinstance(dato, list):
        return [decodificar(v, sesion) for v in dato]
    if not isinstance(dato, dict):
        raise ErrorCodec("Dato con formato desconocido")
    tipo, v = dato.get("$t"), dato.get("v")
    if tipo == "tuple" and isinstance(v, list):
        return tuple(decodificar(x, sesion) for x in v)
    if tipo == "dict" and isinstance(v, list):
        return {decodificar(k, sesion): decodificar(x, sesion) for k, x in v}
    if tipo == "datetime" and isinstance(v, str):
        return datetime.fromisoformat(v)
    if tipo == "date" and isinstance(v, str):
        return date.fromisoformat(v)
    if tipo == "path" and isinstance(v, str):
        return Path(v)
    if tipo == "bytes" and isinstance(v, str):
        return base64.b64decode(v.encode("ascii"), validate=True)
    if tipo == "set" and isinstance(v, list):
        return {decodificar(x, sesion) for x in v}
    if tipo == "dc" and isinstance(v, dict) and isinstance(dato.get("c"), str):
        nombre: str = dato["c"]
        if nombre == "usuarios.Sesion" and sesion is not None:
            return sesion()
        clase = _clase(nombre)
        campos = {c.name for c in dataclasses.fields(clase)}
        if set(v) != campos:
            raise ErrorCodec(f"Campos que no coinciden en {nombre}: la otra PC tiene otra versión del programa")
        obj = object.__new__(clase)
        for campo, x in v.items():
            object.__setattr__(obj, campo, decodificar(x, sesion))
        return obj
    raise ErrorCodec("Dato con formato desconocido")
