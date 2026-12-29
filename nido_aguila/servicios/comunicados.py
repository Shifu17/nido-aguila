"""Mensajes que no son de cobranza: avisos al grupo general de WhatsApp y felicitaciones de cumpleaños.

WhatsApp no deja que un programa publique en un grupo: se copia el texto y se abre el grupo con su enlace de
invitación (Ajustes → General) para que la persona lo pegue y lo envíe. Lo que se abrió queda en `comunicados`.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from nido_aguila.datos.conexion import transaccion
from nido_aguila.red.remota import remota
from nido_aguila.servicios import avisos
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import ahora, de_iso, hoy
from nido_aguila.servicios.usuarios import Sesion

DIAS_PROXIMOS = 7       # cumpleaños que se anuncian por adelantado
DIAS_PASADOS = 3        # y los que todavía se pueden felicitar (fin de semana)
LARGO_MAXIMO = 3000

SIN_GRUPO = ("Todavía no está el enlace del grupo general. Un administrador lo pone en Ajustes → General, "
             "«Grupo de WhatsApp».")


@dataclass(frozen=True)
class Cumple:
    jugador_id: int
    jugador: str
    categoria: str
    tutor: str
    telefono: str
    fecha: date                 # el cumpleaños de este año
    edad: int                   # los años que cumple
    consentimiento: bool        # el tutor firmó el aviso de privacidad
    felicitado: str | None      # fecha y hora de la última felicitación de este cumpleaños


@dataclass(frozen=True)
class Comunicado:
    id: int
    fecha: str
    tipo: str
    mensaje: str
    usuario: str


def _en_anio(nacimiento: date, anio: int) -> date:
    """Su cumpleaños en ese año (los del 29 de febrero, el 28 cuando no es bisiesto)."""
    try:
        return nacimiento.replace(year=anio)
    except ValueError:
        return date(anio, 2, 28)


@remota
def cumpleanos(con: sqlite3.Connection, al: date | None = None, dias: int = DIAS_PROXIMOS,
               pasados: int = DIAS_PASADOS) -> list[Cumple]:
    """Jugadores activos que cumplen años de `pasados` días antes a `dias` días después, por fecha."""
    al = al or hoy()
    desde, hasta = al - timedelta(days=pasados), al + timedelta(days=dias)
    felicitados: dict[int, str] = {f[0]: f[1] for f in con.execute(
        "SELECT jugador_id, MAX(fecha) FROM comunicados WHERE tipo='cumpleanos' GROUP BY jugador_id")}
    lista = []
    for f in con.execute(
            "SELECT j.id, j.nombre, j.fecha_nac, c.nombre AS categoria, t.nombre AS tutor, t.telefono,"
            " t.consentimiento_fecha FROM jugadores j JOIN categorias c ON c.id=j.categoria_id"
            " JOIN tutores t ON t.id=j.tutor_id WHERE j.estatus='activo'"):
        nacimiento = de_iso(f["fecha_nac"])
        for anio in range(desde.year, hasta.year + 1):          # la ventana puede cruzar el fin de año
            fecha = _en_anio(nacimiento, anio)
            if not desde <= fecha <= hasta or anio <= nacimiento.year:
                continue
            ultimo = felicitados.get(f["id"])
            if ultimo and de_iso(ultimo) < fecha - timedelta(days=60):
                ultimo = None                                   # fue la del año pasado
            lista.append(Cumple(f["id"], f["nombre"], f["categoria"], f["tutor"], f["telefono"], fecha,
                                anio - nacimiento.year, f["consentimiento_fecha"] is not None, ultimo))
    return sorted(lista, key=lambda c: (c.fecha, c.jugador))


@remota
def felicitacion(con: sqlite3.Connection, c: Cumple, destino: str) -> str:
    """El mensaje de la plantilla «al tutor» o «al grupo». La del grupo no puede decir edad ni tutor."""
    tipo = f"cumple_{destino}"
    todos = {"nombre": c.jugador.split()[0], "jugador": c.jugador, "club": leer_general(con).club_nombre,
             "tutor": c.tutor, "edad": str(c.edad)}
    return avisos.rellenar(avisos.leer_plantillas(con)[tipo], {v: todos[v] for v in avisos.VARIABLES_DE[tipo]})


@remota
def enlace_grupo(con: sqlite3.Connection) -> str:
    grupo = leer_general(con).grupo_whatsapp
    if not grupo:
        raise ErrorUsuario(SIN_GRUPO)
    return grupo


def validar_mensaje(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        raise ErrorUsuario("Escribe el mensaje.")
    if len(texto) > LARGO_MAXIMO:
        raise ErrorUsuario(f"El mensaje es muy largo ({len(texto)} letras); el máximo es {LARGO_MAXIMO}.")
    return texto


def validar_felicitacion(c: Cumple, destino: str) -> None:
    if destino == "grupo" and not c.consentimiento:
        raise ErrorUsuario(f"{c.tutor} todavía no firma el aviso de privacidad: no se puede publicar el nombre de "
                           f"{c.jugador} en el grupo. Felicítalo con un mensaje al tutor.")


def _registrar(con: sqlite3.Connection, por: Sesion | None, tipo: str, destino: str, jugador_id: int | None,
               texto: str) -> int:
    if por is None:
        raise ErrorUsuario("Inicia sesión para enviar avisos.")
    with transaccion(con):
        return con.execute("INSERT INTO comunicados (fecha, tipo, destino, jugador_id, mensaje, usuario_id)"
                           " VALUES (?,?,?,?,?,?)",
                           (ahora(), tipo, destino, jugador_id, validar_mensaje(texto), por.id)).lastrowid or 0


@remota
def registrar_general(con: sqlite3.Connection, por: Sesion | None, texto: str) -> int:
    """Anota que se copió el mensaje y se abrió el grupo (si se envió de verdad no se puede saber)."""
    return _registrar(con, por, "general", "grupo", None, texto)


@remota
def registrar_felicitacion(con: sqlite3.Connection, por: Sesion | None, c: Cumple, destino: str, texto: str) -> int:
    validar_felicitacion(c, destino)
    return _registrar(con, por, "cumpleanos", destino, c.jugador_id, texto)


@remota
def al_grupo(con: sqlite3.Connection, limite: int = 200) -> list[Comunicado]:
    """Lo que se mandó al grupo, de lo más nuevo a lo más viejo."""
    return [Comunicado(f["id"], f["fecha"], f["tipo"], f["mensaje"], f["quien"]) for f in con.execute(
        "SELECT m.*, COALESCE(u.nombre, '') AS quien FROM comunicados m LEFT JOIN usuarios u ON u.id=m.usuario_id"
        " WHERE m.destino='grupo' ORDER BY m.fecha DESC, m.id DESC LIMIT ?", (limite,))]
