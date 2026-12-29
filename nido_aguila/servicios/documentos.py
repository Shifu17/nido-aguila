"""Documentos de cada jugador: cuáles entregó (acta, CURP, comprobante…) y, si se escaneó, el archivo.

Los archivos se copian a la carpeta de datos, subcarpeta `documentos/jugadores` (así no dependen de dónde
estaban), con un nombre nuevo cada vez: nunca se sobrescribe uno. Se copian a la USB del club junto con
los respaldos. Abrir un archivo queda en la bitácora (son datos personales de menores).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from nido_aguila.datos.conexion import carpeta_datos, transaccion
from nido_aguila.red.remota import Remota, remota
from nido_aguila.servicios.ajustes import carpeta_de
from nido_aguila.servicios.ficha_medica import tiene_consentimiento
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import FilaJugador, buscar_jugadores, obtener_jugador
from nido_aguila.servicios.tiempo import ahora, fecha_corta, hoy, iso
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

EXTENSIONES = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BYTES = 10 * 1024 * 1024
SUBCARPETA = Path("documentos") / "jugadores"


@dataclass(frozen=True)
class TipoDocumento:
    id: int | None
    nombre: str
    orden: int = 0
    activo: bool = True


@dataclass(frozen=True)
class Documento:
    tipo_id: int
    tipo: str
    entregado: str           # 'AAAA-MM-DD'
    archivo: str | None      # nombre dentro de documentos/jugadores
    usuario: str | None


@dataclass(frozen=True)
class FilaDocumentos:
    """Un jugador con los documentos que entregó y los que le faltan."""
    fila: FilaJugador
    entregados: dict[int, Documento] = field(default_factory=dict)
    faltan: list[str] = field(default_factory=list)


def _requiere_sesion(por: Sesion | None) -> Sesion:
    if por is None:
        raise ErrorUsuario("Inicia sesión para hacer cambios.")
    return por


def carpeta(con: sqlite3.Connection) -> Path:
    return carpeta_de(con) / SUBCARPETA


# --- Tipos de documento ----------------------------------------------------------------

@remota
def listar_tipos(con: sqlite3.Connection, solo_activos: bool = False) -> list[TipoDocumento]:
    sql = "SELECT * FROM tipos_documento" + (" WHERE activo=1" if solo_activos else "") + " ORDER BY orden, nombre"
    return [TipoDocumento(f["id"], f["nombre"], f["orden"], bool(f["activo"])) for f in con.execute(sql)]


@remota
def guardar_tipo(con: sqlite3.Connection, por: Sesion | None, t: TipoDocumento) -> int:
    """Crea (id=None) o modifica un tipo de documento. No se borran: se desactivan. Solo administradores."""
    sesion = requiere_admin(por)
    nombre = " ".join(t.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre del documento.")
    with transaccion(con):
        try:
            if t.id is None:
                orden = t.orden or (con.execute("SELECT COALESCE(MAX(orden), 0) + 1 FROM tipos_documento")
                                    .fetchone()[0])
                nuevo = con.execute("INSERT INTO tipos_documento (nombre, orden, activo) VALUES (?,?,?)",
                                    (nombre, orden, int(t.activo))).lastrowid
                assert nuevo is not None
                registrar(con, sesion, "alta de tipo de documento", nombre)
                return nuevo
            if con.execute("SELECT 1 FROM tipos_documento WHERE id=?", (t.id,)).fetchone() is None:
                raise ErrorUsuario("El tipo de documento no existe.")
            con.execute("UPDATE tipos_documento SET nombre=?, orden=?, activo=? WHERE id=?",
                        (nombre, t.orden, int(t.activo), t.id))
            registrar(con, sesion, "cambio de tipo de documento", f"{nombre}{'' if t.activo else ' (desactivado)'}")
            return t.id
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe el documento «{nombre}».") from None


# --- Documentos de un jugador ----------------------------------------------------------

@remota
def de_jugador(con: sqlite3.Connection, jugador_id: int) -> dict[int, Documento]:
    """{tipo_id: Documento} de lo que entregó."""
    filas = con.execute("SELECT d.*, t.nombre AS tipo, u.nombre AS usuario FROM documentos d"
                        " JOIN tipos_documento t ON t.id=d.tipo_id LEFT JOIN usuarios u ON u.id=d.usuario_id"
                        " WHERE d.jugador_id=?", (jugador_id,))
    return {f["tipo_id"]: Documento(f["tipo_id"], f["tipo"], f["entregado"], f["archivo"], f["usuario"])
            for f in filas}


def leer_archivo(origen: str | Path, maximo: int = MAX_BYTES) -> tuple[str, bytes]:
    """La extensión y el contenido de un escaneo elegido en esta PC (se revisan también al guardarlo)."""
    origen = Path(origen)
    extension = origen.suffix.lower()
    if extension not in EXTENSIONES:
        raise ErrorUsuario("El archivo debe ser PDF o una imagen JPG o PNG.")
    if not origen.is_file():
        raise ErrorUsuario("No se encontró el archivo.")
    if origen.stat().st_size > maximo:
        raise ErrorUsuario("El archivo pesa más de 10 MB. Escanéalo con menos resolución o en blanco y negro.")
    return extension, origen.read_bytes()


def _guardar_archivo(con: sqlite3.Connection, numero: int, tipo_id: int, extension: str, contenido: bytes) -> str:
    extension = extension.lower()
    if extension not in EXTENSIONES:
        raise ErrorUsuario("El archivo debe ser PDF o una imagen JPG o PNG.")
    if len(contenido) > MAX_BYTES:
        raise ErrorUsuario("El archivo pesa más de 10 MB. Escanéalo con menos resolución o en blanco y negro.")
    destino_dir = carpeta(con)
    destino_dir.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre = f"jugador{numero}_doc{tipo_id}_{marca}{extension}"
    n = 1
    while (destino_dir / nombre).exists():
        n += 1
        nombre = f"jugador{numero}_doc{tipo_id}_{marca}_{n}{extension}"
    temporal = destino_dir / (nombre + ".tmp")
    temporal.write_bytes(contenido)
    temporal.replace(destino_dir / nombre)
    return nombre


def registrar_documento(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tipo_id: int,
                        entregado: date | None = None, archivo: str | Path | None = None) -> None:
    """Marca un documento como entregado. Con `archivo` (un escaneo de esta PC), guarda una copia: en la segunda PC
    el contenido viaja a la principal. Si ya había uno, el nuevo lo sustituye en la lista, pero el anterior no se
    borra de la carpeta. El escaneo exige que el tutor haya firmado el aviso de privacidad, como la ficha médica."""
    guardar_documento(con, por, jugador_id, tipo_id, entregado, leer_archivo(archivo) if archivo else None)


@remota
def guardar_documento(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tipo_id: int,
                      entregado: date | None = None, archivo: tuple[str, bytes] | None = None) -> None:
    """Lo de `registrar_documento`, con el escaneo como (extensión, contenido)."""
    sesion = _requiere_sesion(por)
    entregado = entregado or hoy()
    if entregado > hoy():
        raise ErrorUsuario("La fecha de entrega no puede ser futura.")
    j = obtener_jugador(con, jugador_id)
    tipo = con.execute("SELECT nombre FROM tipos_documento WHERE id=?", (tipo_id,)).fetchone()
    if tipo is None:
        raise ErrorUsuario("El tipo de documento no existe.")
    anterior = de_jugador(con, jugador_id).get(tipo_id)
    if archivo and not tiene_consentimiento(con, jugador_id):
        raise ErrorUsuario("Para guardar el escaneo, el tutor debe firmar antes el aviso de privacidad (se registra en "
                           "Jugadores, «Tutores y familias»). Sin la firma puedes usar «Marcar entregado».")
    nombre = _guardar_archivo(con, j.numero, tipo_id, *archivo) if archivo else None
    if nombre is None and anterior is not None:
        nombre = anterior.archivo
    with transaccion(con):
        con.execute("INSERT INTO documentos (jugador_id, tipo_id, entregado, archivo, registrado, usuario_id)"
                    " VALUES (?,?,?,?,?,?) ON CONFLICT (jugador_id, tipo_id) DO UPDATE SET"
                    " entregado=excluded.entregado, archivo=excluded.archivo, registrado=excluded.registrado,"
                    " usuario_id=excluded.usuario_id",
                    (jugador_id, tipo_id, iso(entregado), nombre, ahora(), sesion.id))
        registrar(con, sesion, "documento entregado",
                  f"#{j.numero} {j.nombre}: {tipo[0]}, {fecha_corta(entregado)}"
                  + (" (con archivo)" if archivo else ""))


@remota
def quitar_documento(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tipo_id: int) -> None:
    """Lo marca otra vez como faltante (por ejemplo, se registró por error). El archivo no se borra."""
    sesion = _requiere_sesion(por)
    j = obtener_jugador(con, jugador_id)
    doc = de_jugador(con, jugador_id).get(tipo_id)
    if doc is None:
        raise ErrorUsuario("Ese documento no estaba marcado como entregado.")
    with transaccion(con):
        con.execute("DELETE FROM documentos WHERE jugador_id=? AND tipo_id=?", (jugador_id, tipo_id))
        registrar(con, sesion, "documento marcado como faltante", f"#{j.numero} {j.nombre}: {doc.tipo}")


def ruta_archivo(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tipo_id: int) -> Path:
    """El archivo escaneado para abrirlo. La consulta queda en la bitácora.

    En la segunda PC se pide a la principal y se deja en una carpeta temporal de esta PC (`carpeta_temporal`),
    que se vacía al abrir y al cerrar el programa."""
    if isinstance(con, Remota):
        nombre, contenido = contenido_documento(con, por, jugador_id, tipo_id)
        destino = carpeta_temporal() / Path(nombre).name
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenido)
        return destino
    sesion = _requiere_sesion(por)
    j = obtener_jugador(con, jugador_id)
    doc = de_jugador(con, jugador_id).get(tipo_id)
    if doc is None or not doc.archivo:
        raise ErrorUsuario("Ese documento no tiene archivo escaneado.")
    ruta = carpeta(con) / Path(doc.archivo).name
    if not ruta.is_file():
        raise ErrorUsuario(f"No se encontró el archivo {doc.archivo} en la carpeta de documentos.")
    with transaccion(con):
        registrar(con, sesion, "consulta de documento", f"#{j.numero} {j.nombre}: {doc.tipo}")
    return ruta


@remota
def contenido_documento(con: sqlite3.Connection, por: Sesion | None, jugador_id: int, tipo_id: int) -> tuple[str, bytes]:
    """El escaneo (nombre y contenido) para la segunda PC. La consulta queda en la bitácora."""
    ruta = ruta_archivo(con, por, jugador_id, tipo_id)
    return ruta.name, ruta.read_bytes()


def carpeta_temporal() -> Path:
    """En la segunda PC: los escaneos que se abrieron (datos de menores: no se quedan en esta PC)."""
    return carpeta_datos() / "de-la-principal" / "documentos"


def vaciar_temporal() -> None:
    lugar = carpeta_temporal()
    if lugar.is_dir():
        for archivo in lugar.iterdir():
            try:
                archivo.unlink()
            except OSError:
                pass                # abierto en el visor: se borra la próxima vez


@remota
def resumen(con: sqlite3.Connection, texto: str = "", categoria_id: int | None = None,
            solo_faltantes: bool = False, grupo_id: int | None = None) -> list[FilaDocumentos]:
    """Jugadores activos con los documentos que entregaron y los que les faltan."""
    tipos = listar_tipos(con, solo_activos=True)
    todos: dict[int, dict[int, Documento]] = {}
    for f in con.execute("SELECT d.*, t.nombre AS tipo, u.nombre AS usuario FROM documentos d"
                         " JOIN tipos_documento t ON t.id=d.tipo_id LEFT JOIN usuarios u ON u.id=d.usuario_id"):
        todos.setdefault(f["jugador_id"], {})[f["tipo_id"]] = Documento(
            f["tipo_id"], f["tipo"], f["entregado"], f["archivo"], f["usuario"])
    resultado = []
    for fila in buscar_jugadores(con, texto, categoria_id, "activo", grupo_id):
        suyos = todos.get(fila.jugador.id, {})
        faltan = [t.nombre for t in tipos if t.id not in suyos]
        if solo_faltantes and not faltan:
            continue
        resultado.append(FilaDocumentos(fila, suyos, faltan))
    return resultado


def archivos(con: sqlite3.Connection) -> list[Path]:
    """Todos los archivos escaneados (para copiarlos a la USB)."""
    lugar = carpeta(con)
    if not lugar.is_dir():
        return []
    return sorted(r for r in lugar.iterdir() if r.is_file() and r.suffix.lower() in EXTENSIONES)
