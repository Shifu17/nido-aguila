"""Las PC emparejadas con la principal (etapa 11). Solo se usa en la principal: no lleva `@remota`.

Cada PC recibe un secreto al emparejarse; aquí solo se guarda su huella SHA-256 (es aleatorio y largo, así que
basta). Desvincular una PC le quita el acceso al instante; el registro se queda para saber quién estuvo conectado.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import ahora
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

DIAS_OPERACIONES = 30           # lo que ya hizo la segunda PC se recuerda este tiempo (para reintentos)


@dataclass(frozen=True)
class Equipo:
    id: int
    nombre: str
    creado: str
    ultimo_uso: str | None
    desvinculado: str | None

    @property
    def activo(self) -> bool:
        return self.desvinculado is None


def huella(secreto: str) -> str:
    return hashlib.sha256(secreto.encode("utf-8")).hexdigest()


def _equipo(f: sqlite3.Row) -> Equipo:
    return Equipo(f["id"], f["nombre"], f["creado"], f["ultimo_uso"], f["desvinculado"])


def registrar_equipo(con: sqlite3.Connection, aprobo: Sesion | None, nombre: str) -> tuple[int, str]:
    """Da de alta una PC que se emparejó con el código que generó `aprobo`. Regresa (id, secreto)."""
    nombre = " ".join(nombre.split())[:60] or "Segunda computadora"
    secreto = secrets.token_urlsafe(32)
    with transaccion(con):
        equipo_id = con.execute("INSERT INTO equipos (nombre, secreto_hash, creado) VALUES (?,?,?)",
                                (nombre, huella(secreto), ahora())).lastrowid
        assert equipo_id is not None
        registrar(con, aprobo, "computadora emparejada", nombre)
    return equipo_id, secreto


def por_secreto(con: sqlite3.Connection, secreto: str) -> Equipo | None:
    """La PC activa con ese secreto (None si no existe o ya se desvinculó)."""
    if not secreto:
        return None
    f = con.execute("SELECT * FROM equipos WHERE secreto_hash=? AND desvinculado IS NULL",
                    (huella(secreto),)).fetchone()
    return _equipo(f) if f else None


def anotar_uso(con: sqlite3.Connection, equipo: Equipo) -> None:
    """Cuándo trabajó por última vez (se anota a lo más una vez por minuto)."""
    if equipo.ultimo_uso and equipo.ultimo_uso[:16] == ahora()[:16]:
        return
    with transaccion(con):
        con.execute("UPDATE equipos SET ultimo_uso=? WHERE id=?", (ahora(), equipo.id))


def marca_cambios(con: sqlite3.Connection) -> str:
    """Cambia cada vez que alguien guarda algo, en cualquiera de las dos PC: así la otra sabe que debe volver a leer.

    Casi todo queda en la bitácora; los avisos y los préstamos se guardan sin ella y se miran aparte."""
    f = con.execute("SELECT (SELECT MAX(id) FROM bitacora), (SELECT MAX(id) FROM avisos),"
                    " (SELECT MAX(id) FROM prestamos), (SELECT MAX(id) FROM movimientos_inventario)").fetchone()
    return "-".join(str(x or 0) for x in f)


def listar_equipos(con: sqlite3.Connection) -> list[Equipo]:
    return [_equipo(f) for f in con.execute("SELECT * FROM equipos ORDER BY desvinculado IS NOT NULL, id DESC")]


def desvincular(con: sqlite3.Connection, por: Sesion | None, equipo_id: int) -> None:
    requiere_admin(por)
    f = con.execute("SELECT * FROM equipos WHERE id=?", (equipo_id,)).fetchone()
    if f is None:
        raise ErrorUsuario("Esa computadora no está emparejada.")
    if f["desvinculado"]:
        raise ErrorUsuario("Esa computadora ya estaba desvinculada.")
    with transaccion(con):
        con.execute("UPDATE equipos SET desvinculado=? WHERE id=?", (ahora(), equipo_id))
        registrar(con, por, "computadora desvinculada", f["nombre"])


def respuesta_guardada(con: sqlite3.Connection, equipo_id: int, op: str) -> str | None:
    f = con.execute("SELECT respuesta FROM operaciones_remotas WHERE equipo_id=? AND op=?", (equipo_id, op)).fetchone()
    return f[0] if f else None


def guardar_respuesta(con: sqlite3.Connection, equipo_id: int, op: str, respuesta: str) -> None:
    """Va dentro de la misma transacción que el cambio que hizo la operación."""
    con.execute("INSERT INTO operaciones_remotas (equipo_id, op, respuesta, creado) VALUES (?,?,?,?)",
                (equipo_id, op, respuesta, ahora()))


def limpiar_operaciones(con: sqlite3.Connection, al: datetime | None = None) -> None:
    limite = ((al or datetime.now()) - timedelta(days=DIAS_OPERACIONES)).strftime("%Y-%m-%d %H:%M:%S")
    with transaccion(con):
        con.execute("DELETE FROM operaciones_remotas WHERE creado < ?", (limite,))
