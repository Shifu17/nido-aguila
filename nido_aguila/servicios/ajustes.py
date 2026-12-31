"""Ajustes del club: datos generales, logos, categorías, descuento por hermanos y conceptos.

Todo lo que cambia se hace solo con sesión de administrador y queda en la bitácora.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from nido_aguila.datos.conexion import carpeta_datos, transaccion
from nido_aguila.red.remota import Remota, remota
from nido_aguila.recursos import CARPETA as RECURSOS
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.dinero import formato, porcentaje_texto
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.texto import cuenta, plural
from nido_aguila.servicios.tiempo import hoy
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

EXTENSIONES_LOGO = {".png", ".jpg", ".jpeg"}
MAX_LOGO_BYTES = 5 * 1024 * 1024
# Dos logos: el del club y el del club hermano. Clave en `ajustes` → imagen de fábrica (en recursos) y nombre.
LOGOS = {"logo": ("escudo.png", "logo del club"), "logo2": ("nazario.png", "logo del club hermano")}
TIPOS_CONCEPTO = {"mensualidad": "Mensualidad", "inscripcion": "Inscripción",
                  "uniforme": "Uniforme", "otro": "Otro"}


_GRUPO = re.compile(r"(?:https?://)?chat\.whatsapp\.com/(?:invite/)?([A-Za-z0-9_-]{10,40})/?(?:\?\S*)?")


def carpeta_de(con: sqlite3.Connection) -> Path:
    """Carpeta donde vive el archivo de la base abierta (ahí se guarda el logo).

    En la segunda PC es su propia carpeta de datos: ahí se guardan sus PDF, recibos y reportes."""
    if isinstance(con, Remota):
        return carpeta_datos()
    for fila in con.execute("PRAGMA database_list"):
        if fila["name"] == "main" and fila["file"]:
            return Path(fila["file"]).parent
    raise ErrorUsuario("La base de datos no está guardada en un archivo.")


# --- Datos generales -----------------------------------------------------------------

@dataclass(frozen=True)
class General:
    club_nombre: str
    dia_vencimiento: int
    dias_aviso: int
    logo: str | None  # nombre del archivo dentro de la carpeta de datos (None: el de fábrica)
    domicilio: str = ""   # aparece en el aviso de privacidad y en los recibos
    telefono: str = ""
    logo2: str | None = None  # el del club hermano
    grupo_whatsapp: str = ""  # enlace de invitación del grupo general


def _valores(con: sqlite3.Connection) -> dict[str, str]:
    return {f["clave"]: f["valor"] for f in con.execute("SELECT clave, valor FROM ajustes")}


@remota
def nombre_club(con: sqlite3.Connection) -> str:
    """Para la pantalla de entrada (en la segunda PC se pide antes de iniciar sesión: nada más que el nombre)."""
    return leer_general(con).club_nombre


@remota
def leer_general(con: sqlite3.Connection) -> General:
    v = _valores(con)
    return General(v.get("club_nombre", "Club"), int(v.get("dia_vencimiento", "10")),
                   int(v.get("dias_aviso", "3")), v.get("logo"), v.get("club_domicilio", ""),
                   v.get("club_telefono", ""), v.get("logo2"), v.get("grupo_whatsapp", ""))


def _poner(con: sqlite3.Connection, clave: str, valor: str) -> None:
    con.execute("INSERT INTO ajustes (clave, valor) VALUES (?,?) "
                "ON CONFLICT (clave) DO UPDATE SET valor=excluded.valor", (clave, valor))


def _validar_grupo(enlace: str) -> str:
    """El enlace de invitación del grupo, sin lo que WhatsApp agrega al compartirlo. Vacío = sin grupo."""
    enlace = enlace.strip()
    if not enlace:
        return ""
    m = _GRUPO.fullmatch(enlace)
    if m is None:
        raise ErrorUsuario("El enlace del grupo debe ser como https://chat.whatsapp.com/… En WhatsApp: abre el grupo, "
                           "toca su nombre y elige «Invitar mediante enlace».")
    return f"https://chat.whatsapp.com/{m.group(1)}"


@remota
def guardar_general(con: sqlite3.Connection, por: Sesion, club_nombre: str,
                    dia_vencimiento: int, dias_aviso: int,
                    domicilio: str | None = None, telefono: str | None = None,
                    grupo_whatsapp: str | None = None) -> None:
    """Domicilio, teléfono y grupo en None conservan lo que ya estaba guardado."""
    requiere_admin(por)
    club_nombre = " ".join(club_nombre.split())
    if not club_nombre:
        raise ErrorUsuario("Escribe el nombre del club.")
    if not 1 <= dia_vencimiento <= 28:
        raise ErrorUsuario("El día de vencimiento debe ser del 1 al 28 (así existe en todos los meses).")
    if not 0 <= dias_aviso <= 15:
        raise ErrorUsuario("Los días de aviso deben ser de 0 a 15.")
    grupo = None if grupo_whatsapp is None else _validar_grupo(grupo_whatsapp)
    recargos = leer_recargos(con)
    if recargos.activo and dia_vencimiento >= recargos.dia1:
        raise ErrorUsuario(f"El primer recargo empieza el día {recargos.dia1}: la mensualidad debe vencer antes. "
                           "Cambia primero los días de los recargos.")
    with transaccion(con):
        antes = leer_general(con)
        domicilio = antes.domicilio if domicilio is None else " ".join(domicilio.split())
        telefono = antes.telefono if telefono is None else " ".join(telefono.split())
        grupo = antes.grupo_whatsapp if grupo is None else grupo
        _poner(con, "grupo_whatsapp", grupo)
        _poner(con, "club_nombre", club_nombre)
        _poner(con, "dia_vencimiento", str(dia_vencimiento))
        _poner(con, "dias_aviso", str(dias_aviso))
        _poner(con, "club_domicilio", domicilio)
        _poner(con, "club_telefono", telefono)
        cambios = [f"{n}: {a} → {d}" for n, a, d in (
            ("nombre", antes.club_nombre, club_nombre),
            ("vencimiento", antes.dia_vencimiento, dia_vencimiento),
            ("aviso", antes.dias_aviso, dias_aviso),
            ("domicilio", antes.domicilio, domicilio),
            ("teléfono", antes.telefono, telefono)) if a != d]
        if antes.grupo_whatsapp != grupo:            # el enlace no se escribe: con él cualquiera entra al grupo
            cambios.append("enlace del grupo de WhatsApp")
        if cambios:
            registrar(con, por, "ajustes generales", "; ".join(cambios))


def _clave_logo(segundo: bool) -> str:
    return "logo2" if segundo else "logo"


def ruta_logo(con: sqlite3.Connection, segundo: bool = False) -> Path | None:
    """El logo que subió el club (None si no ha subido uno o si ya no está el archivo)."""
    if isinstance(con, Remota):
        return _logo_de_la_principal(con, segundo)
    nombre = _valores(con).get(_clave_logo(segundo))
    if not nombre:
        return None
    ruta = carpeta_de(con) / nombre
    return ruta if ruta.is_file() else None


@remota
def logo_archivo(con: sqlite3.Connection, segundo: bool = False) -> tuple[str, bytes] | None:
    """El logo que subió el club, con su nombre y contenido: la segunda PC lo pide para mostrarlo."""
    ruta = ruta_logo(con, segundo)
    return (ruta.name, ruta.read_bytes()) if ruta else None


def _logo_de_la_principal(con: Remota, segundo: bool) -> Path | None:
    """En la segunda PC: copia local del logo de la principal, pedida una vez por sesión del programa."""
    clave = _clave_logo(segundo)
    if clave not in con.archivos:
        archivo = logo_archivo(con, segundo)
        ruta = None
        if archivo is not None:
            nombre, contenido = archivo
            ruta = carpeta_datos() / "de-la-principal" / Path(nombre).name
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(contenido)
        con.archivos[clave] = ruta
    return con.archivos[clave]


def logo_de_fabrica(segundo: bool = False) -> Path:
    return RECURSOS / LOGOS[_clave_logo(segundo)][0]


def logo(con: sqlite3.Connection, segundo: bool = False) -> Path:
    """El logo que se muestra: el que subió el club o, si no hay, el que trae el programa."""
    return ruta_logo(con, segundo) or logo_de_fabrica(segundo)


def logos(con: sqlite3.Connection) -> list[Path]:
    """Los dos logos en orden (club y club hermano), para recibos, reportes y pantallas."""
    return [logo(con), logo(con, segundo=True)]


def guardar_logo(con: sqlite3.Connection, por: Sesion, origen: str | Path, segundo: bool = False) -> Path:
    """Copia la imagen elegida a la carpeta de datos (así no depende de dónde estaba). En la segunda PC la imagen
    viaja a la principal; regresa la copia local que se muestra."""
    requiere_admin(por)
    origen = Path(origen)
    extension = origen.suffix.lower()
    if extension not in EXTENSIONES_LOGO:
        raise ErrorUsuario("El logo debe ser una imagen PNG o JPG.")
    if not origen.is_file():
        raise ErrorUsuario("No se encontró la imagen.")
    if origen.stat().st_size > MAX_LOGO_BYTES:
        raise ErrorUsuario("La imagen pesa más de 5 MB; usa una más ligera.")
    if isinstance(con, Remota):
        guardar_logo_contenido(con, por, extension, origen.read_bytes(), segundo)
        con.archivos.pop(_clave_logo(segundo), None)        # se vuelve a pedir el nuevo
        return logo(con, segundo)
    destino = carpeta_de(con) / f"{_clave_logo(segundo)}{extension}"
    if origen.resolve() != destino.resolve():
        shutil.copyfile(origen, destino)
    _anotar_logo(con, por, destino.name, segundo)
    return destino


@remota
def guardar_logo_contenido(con: sqlite3.Connection, por: Sesion, extension: str, contenido: bytes,
                           segundo: bool = False) -> None:
    """Lo de `guardar_logo` con la imagen que mandó la segunda PC."""
    requiere_admin(por)
    extension = extension.lower()
    if extension not in EXTENSIONES_LOGO:
        raise ErrorUsuario("El logo debe ser una imagen PNG o JPG.")
    if len(contenido) > MAX_LOGO_BYTES:
        raise ErrorUsuario("La imagen pesa más de 5 MB; usa una más ligera.")
    destino = carpeta_de(con) / f"{_clave_logo(segundo)}{extension}"
    temporal = destino.with_name(destino.name + ".tmp")
    temporal.write_bytes(contenido)
    temporal.replace(destino)
    _anotar_logo(con, por, destino.name, segundo)


def _anotar_logo(con: sqlite3.Connection, por: Sesion, nombre: str, segundo: bool) -> None:
    clave = _clave_logo(segundo)
    with transaccion(con):
        _poner(con, clave, nombre)
        registrar(con, por, f"cambio de {LOGOS[clave][1]}")


# --- Dos computadoras (solo en la principal: sin @remota) ------------------------------

def leer_atender(con: sqlite3.Connection) -> bool:
    """Si esta computadora (la principal) deja que otra del club trabaje con sus datos."""
    return _valores(con).get("atender_otra_pc") == "1"


def guardar_atender(con: sqlite3.Connection, por: Sesion | None, activo: bool) -> None:
    sesion = requiere_admin(por)
    with transaccion(con):
        _poner(con, "atender_otra_pc", "1" if activo else "0")
        registrar(con, sesion, "otra computadora " + ("permitida" if activo else "ya no permitida"))


# --- Categorías ----------------------------------------------------------------------

@dataclass(frozen=True)
class Categoria:
    id: int | None
    nombre: str
    anio_desde: int | None
    anio_hasta: int | None
    orden: int = 0
    activa: bool = True

    @property
    def por_anio(self) -> bool:
        return self.anio_desde is not None


@remota
def listar_categorias(con: sqlite3.Connection, solo_activas: bool = False) -> list[Categoria]:
    sql = "SELECT * FROM categorias" + (" WHERE activa=1" if solo_activas else "") + " ORDER BY orden, nombre"
    return [Categoria(f["id"], f["nombre"], f["anio_desde"], f["anio_hasta"], f["orden"],
                      bool(f["activa"])) for f in con.execute(sql)]


def _validar_categoria(con: sqlite3.Connection, c: Categoria) -> Categoria:
    nombre = " ".join(c.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre de la categoría.")
    if (c.anio_desde is None) != (c.anio_hasta is None):
        raise ErrorUsuario("Escribe los dos años (desde y hasta) o ninguno.")
    if c.anio_desde is not None and c.anio_hasta is not None:
        actual = hoy().year
        if not (1990 <= c.anio_desde <= actual and 1990 <= c.anio_hasta <= actual):
            raise ErrorUsuario(f"Los años de nacimiento deben estar entre 1990 y {actual}.")
        if c.anio_desde > c.anio_hasta:
            raise ErrorUsuario("El año 'desde' no puede ser mayor que el año 'hasta'.")
    if c.activa and c.anio_desde is not None:
        for otra in listar_categorias(con, solo_activas=True):
            if otra.id == c.id or not otra.por_anio:
                continue
            assert otra.anio_desde is not None and otra.anio_hasta is not None
            assert c.anio_hasta is not None
            if c.anio_desde <= otra.anio_hasta and otra.anio_desde <= c.anio_hasta:
                raise ErrorUsuario(f"Esos años ya están en la categoría '{otra.nombre}'. "
                                   "Un año de nacimiento solo puede estar en una categoría.")
    return replace(c, nombre=nombre)


@remota
def guardar_categoria(con: sqlite3.Connection, por: Sesion, c: Categoria) -> int:
    """Crea (id=None) o modifica una categoría. Las categorías no se borran: se desactivan."""
    requiere_admin(por)
    with transaccion(con):
        c = _validar_categoria(con, c)
        valores = (c.nombre, c.anio_desde, c.anio_hasta, c.orden, int(c.activa))
        try:
            if c.id is None:
                nuevo = con.execute("INSERT INTO categorias (nombre, anio_desde, anio_hasta, orden, activa)"
                                    " VALUES (?,?,?,?,?)", valores).lastrowid
                assert nuevo is not None
                registrar(con, por, "alta de categoría", c.nombre)
                return nuevo
            antes = con.execute("SELECT * FROM categorias WHERE id=?", (c.id,)).fetchone()
            if antes is None:
                raise ErrorUsuario("La categoría no existe.")
            con.execute("UPDATE categorias SET nombre=?, anio_desde=?, anio_hasta=?, orden=?, activa=?"
                        " WHERE id=?", (*valores, c.id))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe una categoría llamada '{c.nombre}'.") from None
        if bool(antes["activa"]) != c.activa:
            registrar(con, por, "categoría activada" if c.activa else "categoría desactivada", c.nombre)
        return c.id


@remota
def categoria_para_anio(con: sqlite3.Connection, anio: int) -> Categoria | None:
    """Categoría activa que corresponde a un año de nacimiento (Femenil se elige a mano)."""
    for c in listar_categorias(con, solo_activas=True):
        if c.anio_desde is not None and c.anio_hasta is not None and c.anio_desde <= anio <= c.anio_hasta:
            return c
    return None


# --- Descuento por hermanos ----------------------------------------------------------

@remota
def leer_descuentos_hermanos(con: sqlite3.Connection) -> list[tuple[int, int]]:
    """[(número de hermanos, porcentaje en centésimas)], ordenado. La última fila vale para 'N o más'."""
    return [(f[0], f[1]) for f in con.execute("SELECT hermanos, porcentaje FROM descuentos_hermanos ORDER BY hermanos")]


@remota
def guardar_descuentos_hermanos(con: sqlite3.Connection, por: Sesion, filas: list[tuple[int, int]]) -> None:
    requiere_admin(por)
    vistos: set[int] = set()
    for hermanos, pct in filas:
        if hermanos < 2:
            raise ErrorUsuario("El descuento por hermanos empieza desde 2 hermanos.")
        if hermanos in vistos:
            raise ErrorUsuario(f"El número de hermanos {hermanos} está repetido.")
        if not 0 <= pct <= 10000:
            raise ErrorUsuario("El porcentaje debe estar entre 0% y 100%.")
        vistos.add(hermanos)
    filas = sorted(filas)
    with transaccion(con):
        antes = leer_descuentos_hermanos(con)
        con.execute("DELETE FROM descuentos_hermanos")
        con.executemany("INSERT INTO descuentos_hermanos (hermanos, porcentaje) VALUES (?,?)", filas)
        if antes != filas:
            texto = ", ".join(f"{h} hermanos: {porcentaje_texto(p)}" for h, p in filas) or "sin descuento"
            registrar(con, por, "cambio de descuento por hermanos", texto)


def descuento_por_hermanos(tabla: list[tuple[int, int]], hermanos_activos: int) -> int:
    """Porcentaje (centésimas) que toca con N hermanos activos. La fila más alta vale para 'N o más'."""
    pct = 0
    for hermanos, porcentaje in sorted(tabla):
        if hermanos <= hermanos_activos:
            pct = porcentaje
    return pct


# --- Conceptos de cobro --------------------------------------------------------------

@dataclass(frozen=True)
class Concepto:
    id: int | None
    nombre: str
    tipo: str
    precio: int         # centavos
    aplica_descuentos: bool
    activo: bool = True


@remota
def concepto_recargo_id(con: sqlite3.Connection) -> int:
    """El concepto de los recargos por pago tardío (lo crea la migración 7; no aparece en las listas)."""
    valor = _valores(con).get("concepto_recargo")
    if not valor:
        raise ErrorUsuario("Falta el concepto de recargos. Vuelve a instalar el programa.")
    return int(valor)


@remota
def listar_conceptos(con: sqlite3.Connection, solo_activos: bool = False) -> list[Concepto]:
    """Los conceptos que el club maneja en Ajustes (sin el de recargos, que sale de su propia sección)."""
    recargo = _valores(con).get("concepto_recargo", "0")
    sql = ("SELECT * FROM conceptos WHERE id<>" + str(int(recargo)) + (" AND activo=1" if solo_activos else "")
           + " ORDER BY CASE tipo WHEN 'mensualidad' THEN 0 WHEN 'inscripcion' THEN 1"
             " WHEN 'uniforme' THEN 2 ELSE 3 END, CASE tipo WHEN 'mensualidad' THEN id END, nombre")
    return [Concepto(f["id"], f["nombre"], f["tipo"], f["precio"], bool(f["aplica_descuentos"]), bool(f["activo"]))
            for f in con.execute(sql)]


@remota
def mensualidad_general_id(con: sqlite3.Connection) -> int:
    """La mensualidad de quien no tiene otra elegida: la primera, que no se puede desactivar."""
    return con.execute("SELECT MIN(id) FROM conceptos WHERE tipo='mensualidad'").fetchone()[0]


TIPOS_EDITABLES = ("mensualidad", "uniforme", "otro")


def tipo_editable(con: sqlite3.Connection, c: Concepto) -> bool:
    """La mensualidad general y la inscripción son fijas: con ellas se generan los cargos de todos."""
    return c.id is None or (c.tipo in TIPOS_EDITABLES and c.id != mensualidad_general_id(con))


def _cambiar_tipo(con: sqlite3.Connection, por: Sesion, antes: Concepto, tipo: str) -> None:
    """Dentro de la transacción de `guardar_concepto`. Los cargos ya hechos conservan su importe y su texto."""
    if antes.id == mensualidad_general_id(con):
        raise ErrorUsuario("El tipo de la mensualidad general no se cambia: la pagan los jugadores que no tienen otra.")
    if antes.id == concepto_recargo_id(con) or antes.tipo not in TIPOS_EDITABLES:
        raise ErrorUsuario("El tipo de ese concepto no se puede cambiar.")
    if tipo not in TIPOS_EDITABLES:
        raise ErrorUsuario("El tipo solo puede ser Mensualidad, Uniforme u Otro.")
    if antes.tipo == "mensualidad":
        _nadie_la_paga(con, antes.id)
        # Los dados de baja que la tenían: si regresan, se les elige otra.
        con.execute("UPDATE jugadores SET mensualidad_id=NULL WHERE mensualidad_id=?", (antes.id,))
    con.execute("UPDATE conceptos SET tipo=? WHERE id=?", (tipo, antes.id))
    registrar(con, por, "cambio de tipo de concepto",
              f"{antes.nombre}: {TIPOS_CONCEPTO[antes.tipo]} → {TIPOS_CONCEPTO[tipo]}")


def _nadie_la_paga(con: sqlite3.Connection, mensualidad_id: int | None) -> None:
    n = con.execute("SELECT COUNT(*) FROM jugadores WHERE mensualidad_id=? AND estatus='activo'",
                    (mensualidad_id,)).fetchone()[0]
    if n:
        raise ErrorUsuario(f"{plural(n, 'La paga', 'La pagan')} {cuenta(n, 'jugador')}: antes elígeles otra "
                           "mensualidad en «Jugadores», «Editar».")


@remota
def guardar_concepto(con: sqlite3.Connection, por: Sesion, c: Concepto) -> int:
    """Crea (id=None) o modifica un concepto. Inscripción solo hay una; mensualidades puede haber varias."""
    requiere_admin(por)
    nombre = " ".join(c.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre del concepto.")
    if c.precio < 0:
        raise ErrorUsuario("El precio no puede ser negativo.")
    with transaccion(con):
        if c.id is None:
            if c.tipo not in TIPOS_EDITABLES:
                raise ErrorUsuario("Solo se pueden agregar conceptos de tipo Mensualidad, Uniforme u Otro.")
            if c.tipo == "mensualidad" and c.precio <= 0:
                raise ErrorUsuario("Escribe de cuánto es la mensualidad.")
            try:
                nuevo = con.execute("INSERT INTO conceptos (nombre, tipo, precio, aplica_descuentos, activo)"
                                    " VALUES (?,?,?,?,?)",
                                    (nombre, c.tipo, c.precio, int(c.aplica_descuentos), int(c.activo))).lastrowid
            except sqlite3.IntegrityError:
                raise ErrorUsuario(f"Ya existe un concepto llamado '{nombre}'.") from None
            assert nuevo is not None
            registrar(con, por, "alta de concepto", f"{nombre}, {formato(c.precio)}")
            return nuevo
        antes = con.execute("SELECT * FROM conceptos WHERE id=?", (c.id,)).fetchone()
        if antes is None:
            raise ErrorUsuario("El concepto no existe.")
        if antes["tipo"] != c.tipo:
            _cambiar_tipo(con, por, Concepto(c.id, antes["nombre"], antes["tipo"], antes["precio"], False), c.tipo)
        elif antes["tipo"] == "mensualidad" and not c.activo:
            if c.id == mensualidad_general_id(con):
                raise ErrorUsuario("La mensualidad general no se puede desactivar.")
            _nadie_la_paga(con, c.id)
        if c.tipo == "mensualidad" and c.precio <= 0:
            raise ErrorUsuario("Escribe de cuánto es la mensualidad.")
        try:
            con.execute("UPDATE conceptos SET nombre=?, precio=?, aplica_descuentos=?, activo=? WHERE id=?",
                        (nombre, c.precio, int(c.aplica_descuentos), int(c.activo), c.id))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"Ya existe un concepto llamado '{nombre}'.") from None
        if antes["precio"] != c.precio:
            registrar(con, por, "cambio de precio", f"{nombre}: {formato(antes['precio'])} → {formato(c.precio)}")
        return c.id


# --- Recargos por pago tardío ----------------------------------------------------------

@dataclass(frozen=True)
class Recargos:
    """Del 1 al día de vencimiento se paga la cuota; desde `dia1`, `monto1` de recargo; desde `dia2`, otro `monto2`.

    Solo para mensualidades de `desde` ('AAAA-MM') en adelante. Montos en centavos.
    """
    activo: bool
    dia1: int
    monto1: int
    dia2: int
    monto2: int
    desde: str


@remota
def leer_recargos(con: sqlite3.Connection) -> Recargos:
    v = _valores(con)
    return Recargos(v.get("recargo_activo", "0") == "1", int(v.get("recargo_dia1", "6")),
                    int(v.get("recargo_monto1", "0")), int(v.get("recargo_dia2", "16")),
                    int(v.get("recargo_monto2", "0")), v.get("recargo_desde", "2027-01"))


@remota
def guardar_recargos(con: sqlite3.Connection, por: Sesion, r: Recargos) -> None:
    requiere_admin(por)
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", r.desde or ""):
        raise ErrorUsuario("El mes desde el que se cobran recargos no es válido.")
    if r.monto1 < 0 or r.monto2 < 0:
        raise ErrorUsuario("El recargo no puede ser negativo.")
    vence = leer_general(con).dia_vencimiento
    if not vence < r.dia1 <= 28:
        raise ErrorUsuario(f"El primer recargo debe empezar después del día de vencimiento (el {vence}) "
                           "y a más tardar el día 28.")
    if not r.dia1 < r.dia2 <= 28:
        raise ErrorUsuario("El segundo recargo debe empezar después del primero y a más tardar el día 28.")
    with transaccion(con):
        antes = leer_recargos(con)
        for clave, valor in (("recargo_activo", "1" if r.activo else "0"), ("recargo_dia1", str(r.dia1)),
                             ("recargo_monto1", str(r.monto1)), ("recargo_dia2", str(r.dia2)),
                             ("recargo_monto2", str(r.monto2)), ("recargo_desde", r.desde)):
            _poner(con, clave, valor)
        if antes != r:
            estado = "activos" if r.activo else "apagados"
            registrar(con, por, "cambio de recargos",
                      f"{estado}: día {r.dia1} {formato(r.monto1)}, día {r.dia2} {formato(r.monto2)}, "
                      f"desde {r.desde}")


def texto_recargos(r: Recargos, dia_vencimiento: int) -> str:
    """'Del 1 al 5: cuota normal. Del 6 al 15: $50.00 de recargo. Del 16 a fin de mes: otros $50.00.'"""
    if not r.activo:
        return "Sin recargos por pago tardío."
    partes = [f"Del 1 al {dia_vencimiento}: cuota normal."]
    if r.monto1:
        partes.append(f"Del {r.dia1} al {r.dia2 - 1}: {formato(r.monto1)} de recargo.")
    if r.monto2:
        partes.append(f"Del {r.dia2} a fin de mes: {'otros ' if r.monto1 else ''}{formato(r.monto2)}.")
    return " ".join(partes)


# --- Grupos de una categoría ----------------------------------------------------------

@dataclass(frozen=True)
class Grupo:
    id: int | None
    categoria_id: int
    nombre: str
    entrenador: str = ""
    horario: str = ""
    activo: bool = True
    categoria: str = ""      # nombre de la categoría (solo para mostrar)

    @property
    def nombre_completo(self) -> str:
        return f"{self.categoria} · {self.nombre}" if self.categoria else self.nombre


@remota
def listar_grupos(con: sqlite3.Connection, categoria_id: int | None = None,
                  solo_activos: bool = False) -> list[Grupo]:
    sql = ("SELECT g.*, c.nombre AS categoria FROM grupos g JOIN categorias c ON c.id=g.categoria_id WHERE 1=1"
           + (" AND g.categoria_id=?" if categoria_id is not None else "")
           + (" AND g.activo=1" if solo_activos else "") + " ORDER BY c.orden, c.nombre, g.nombre")
    filas = con.execute(sql, (categoria_id,) if categoria_id is not None else ())
    return [Grupo(f["id"], f["categoria_id"], f["nombre"], f["entrenador"] or "", f["horario"] or "",
                  bool(f["activo"]), f["categoria"]) for f in filas]


@remota
def guardar_grupo(con: sqlite3.Connection, por: Sesion, g: Grupo) -> int:
    """Crea (id=None) o modifica un grupo. No se borran: se desactivan."""
    requiere_admin(por)
    nombre = " ".join(g.nombre.split())
    if not nombre:
        raise ErrorUsuario("Escribe el nombre del grupo (por ejemplo «A» o «Tarde»).")
    entrenador, horario = " ".join(g.entrenador.split()), " ".join(g.horario.split())
    with transaccion(con):
        categoria = con.execute("SELECT nombre FROM categorias WHERE id=?", (g.categoria_id,)).fetchone()
        if categoria is None:
            raise ErrorUsuario("Elige la categoría del grupo.")
        try:
            if g.id is None:
                nuevo = con.execute("INSERT INTO grupos (categoria_id, nombre, entrenador, horario, activo)"
                                    " VALUES (?,?,?,?,?)",
                                    (g.categoria_id, nombre, entrenador or None, horario or None,
                                     int(g.activo))).lastrowid
                assert nuevo is not None
                registrar(con, por, "alta de grupo", f"{categoria[0]} · {nombre}")
                return nuevo
            antes = con.execute("SELECT * FROM grupos WHERE id=?", (g.id,)).fetchone()
            if antes is None:
                raise ErrorUsuario("El grupo no existe.")
            if antes["categoria_id"] != g.categoria_id:
                raise ErrorUsuario("Un grupo no se cambia de categoría: crea uno nuevo en la otra categoría.")
            con.execute("UPDATE grupos SET nombre=?, entrenador=?, horario=?, activo=? WHERE id=?",
                        (nombre, entrenador or None, horario or None, int(g.activo), g.id))
        except sqlite3.IntegrityError:
            raise ErrorUsuario(f"La categoría {categoria[0]} ya tiene un grupo llamado «{nombre}».") from None
        if bool(antes["activo"]) != g.activo:
            registrar(con, por, "grupo activado" if g.activo else "grupo desactivado", f"{categoria[0]} · {nombre}")
        elif antes["nombre"] != nombre:
            registrar(con, por, "cambio de grupo", f"{categoria[0]}: {antes['nombre']} → {nombre}")
        return g.id
