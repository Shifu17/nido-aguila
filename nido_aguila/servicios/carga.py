"""Carga masiva de jugadores y tutores desde una plantilla de Excel (sin Qt).

Un renglón por jugador; los hermanos repiten el nombre y el teléfono de su tutor y así quedan en la misma
familia. `revisar` hace la carga completa dentro de una transacción y la deshace: los problemas que muestra
son exactamente los de `jugadores.guardar_tutor`, `inscribir_jugador` y `ficha_medica.guardar_ficha`, sin repetir aquí ninguna regla.
"""
from __future__ import annotations

import sqlite3
import zipfile
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

from nido_aguila.datos.conexion import transaccion
from nido_aguila.red.remota import remota
from nido_aguila.paleta import AMARILLO, AMARILLO_CLARO, BORDE, MARINO, SUAVE, sin_gato
from nido_aguila.servicios import jugadores as jug
from nido_aguila.servicios import ficha_medica, respaldo
from nido_aguila.servicios.ajustes import Grupo, leer_general, listar_categorias, listar_grupos
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import hoy, iso, leer_fecha
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

MAX_BYTES = 5 * 1024 * 1024
MAX_FILAS = 2000
FILAS_PLANTILLA = 500
HOJA = "Jugadores"


@dataclass(frozen=True)
class Columna:
    clave: str
    titulo: str
    ancho: int
    ayuda: str
    obligatoria: bool = False
    fecha: bool = False


DEL_JUGADOR = [
    Columna("nombre", "Nombre del jugador", 32, "Nombre y apellidos.", obligatoria=True),
    Columna("nacimiento", "Fecha de nacimiento", 20, "Día/mes/año, por ejemplo 04/03/2015.", True, True),
    Columna("curp", "CURP", 24, "Opcional. 18 letras y números; debe coincidir con la fecha de nacimiento."),
    Columna("categoria", "Categoría", 16, "Vacía: se asigna sola por el año de nacimiento. Femenil se elige a mano."),
    Columna("grupo", "Grupo", 24, "Opcional. Elígelo de la lista: dice su categoría y su nombre. Si dejas vacía la "
            "categoría, se usa la del grupo."),
    Columna("numero", "Número de jugador", 18, "Vacío: el programa asigna el siguiente."),
    Columna("alta", "Fecha de alta", 16, "Cuándo entró al club. Vacía: hoy.", fecha=True),
]
DEL_TUTOR = [
    Columna("tutor", "Nombre del tutor", 32, "Para hermanos, escribe igual el nombre y el teléfono en cada renglón.",
            obligatoria=True),
    Columna("telefono", "Teléfono del tutor", 18, "10 dígitos. Ahí llegan los avisos por WhatsApp.", obligatoria=True),
    Columna("telefono2", "Otro teléfono", 18, "Opcional."),
    Columna("correo", "Correo", 28, "Opcional."),
    Columna("rfc", "RFC del tutor", 18, "Opcional. 13 letras y números (12 si es de una empresa)."),
    Columna("domicilio", "Domicilio del tutor", 40, "Opcional. Calle, número, colonia y ciudad."),
    Columna("em_nombre", "Emergencia: nombre", 28, "Opcional. A quién llamar si no contesta el tutor."),
    Columna("em_parentesco", "Emergencia: parentesco", 22, "Opcional. Abuela, tío…"),
    Columna("em_telefono", "Emergencia: teléfono", 20, "Opcional. 10 dígitos."),
    Columna("firma", "Firmó aviso de privacidad", 24,
            "Fecha en que lo firmó. Déjala vacía si todavía no lo firma en papel.", fecha=True),
]
DE_LA_FICHA = [
    Columna("sangre", "Tipo de sangre", 14, "Opcional. De la lista: O+, O-, A+… La ficha médica solo se carga si "
            "el tutor ya firmó el aviso de privacidad."),
    Columna("alergias", "Alergias", 28, "Opcional. Medicamentos, alimentos, picaduras…"),
    Columna("padecimientos", "Padecimientos", 28, "Opcional. Asma, diabetes, lesiones…"),
    Columna("medicamentos", "Medicamentos", 28, "Opcional. Los que toma de forma regular."),
    Columna("servicio", "Servicio médico", 24, "Opcional. IMSS, ISSSTE, seguro…"),
    Columna("notas_medicas", "Notas médicas", 28, "Opcional."),
    Columna("cert_fecha", "Fecha del certificado médico", 20, "Opcional. Cuándo se expidió.", fecha=True),
    Columna("cert_vence", "Vence el certificado médico", 20, "Obligatoria si escribes la fecha del certificado.",
            fecha=True),
]
COLUMNAS = DEL_JUGADOR + DEL_TUTOR + DE_LA_FICHA

NUEVO, YA_ESTA, PROBLEMA = "nuevo", "registrado", "problema"


@dataclass(frozen=True)
class Fila:
    """Un renglón del archivo y qué pasa (o pasó) con él."""
    renglon: int                       # el de Excel, para encontrarlo
    datos: dict[str, str]              # lo escrito, como texto
    fechas: dict[str, date] = field(default_factory=dict)
    estado: str = NUEVO
    mensaje: str = ""
    categoria: str = ""
    numero: int | None = None


@dataclass(frozen=True)
class Revision:
    archivo: str
    filas: list[Fila]
    tutores_nuevos: int = 0

    def con_estado(self, estado: str) -> list[Fila]:
        return [f for f in self.filas if f.estado == estado]


# --- Plantilla -------------------------------------------------------------------------

def crear_plantilla(con: sqlite3.Connection, ruta: Path) -> Path:
    """El Excel vacío, con las categorías y los grupos del club en listas desplegables."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    hoja.title = HOJA
    linea = Side(style="thin", color=sin_gato(BORDE))
    inicio = 1
    for titulo, columnas in (("JUGADOR", DEL_JUGADOR), ("TUTOR A CARGO", DEL_TUTOR),
                             ("FICHA MÉDICA (confidencial)", DE_LA_FICHA)):
        c = hoja.cell(1, inicio, titulo)
        c.font = Font(bold=True, size=12, color=sin_gato(MARINO))
        for j in range(inicio, inicio + len(columnas)):
            hoja.cell(1, j).fill = PatternFill("solid", fgColor=sin_gato(AMARILLO))
        inicio += len(columnas)
    ultima = FILAS_PLANTILLA + 2
    for j, col in enumerate(COLUMNAS, start=1):
        letra = get_column_letter(j)
        c = hoja.cell(2, j, col.titulo + (" *" if col.obligatoria else ""))
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=sin_gato(MARINO))
        c.alignment = Alignment(vertical="center", wrap_text=True)
        hoja.column_dimensions[letra].width = col.ancho
        for i in range(3, ultima + 1):
            celda = hoja.cell(i, j)
            # Texto: así Excel no cambia teléfonos ni categorías por números; las fechas sí son fechas.
            celda.number_format = "dd/mm/yyyy" if col.fecha else "@"
            celda.border = Border(bottom=linea, right=linea)
            if col.obligatoria:
                celda.fill = PatternFill("solid", fgColor=sin_gato(AMARILLO_CLARO))
    hoja.row_dimensions[1].height = 22
    hoja.row_dimensions[2].height = 34
    hoja.freeze_panes = "B3"

    # Ayuda al pararse en una celda y listas desplegables. No impiden escribir: el programa revisa al cargar.
    listas = libro.create_sheet("Listas")
    grupos = _grupos_activos(con)
    opciones = {"categoria": [c.nombre for c in listar_categorias(con, solo_activas=True)],
                "grupo": [_nombre_completo(g) for g in grupos],
                "sangre": ficha_medica.TIPOS_SANGRE, "servicio": ficha_medica.SERVICIOS_MEDICOS}
    for j, (clave, valores) in enumerate(opciones.items(), start=1):
        listas.cell(1, j, clave)
        for i, v in enumerate(valores, start=2):
            celda = listas.cell(i, j, v)
            celda.data_type, celda.number_format = "s", "@"       # «=algo» no debe volverse fórmula
    listas.sheet_state = "hidden"
    for j, col in enumerate(COLUMNAS, start=1):
        letra = get_column_letter(j)
        valores = opciones.get(col.clave)
        if valores:
            fuente = get_column_letter(list(opciones).index(col.clave) + 1)
            dv = DataValidation(type="list", formula1=f"Listas!${fuente}$2:${fuente}${len(valores) + 1}",
                                allow_blank=True, showErrorMessage=False)
        else:
            dv = DataValidation(allow_blank=True)
        dv.promptTitle, dv.prompt, dv.showInputMessage = col.titulo[:32], col.ayuda, True
        dv.add(f"{letra}3:{letra}{ultima}")
        hoja.add_data_validation(dv)

    guia = libro.create_sheet("Instrucciones")
    guia.column_dimensions["A"].width = 30
    guia.column_dimensions["B"].width = 95
    guia["A1"] = f"Carga masiva — {leer_general(con).club_nombre}"
    guia["A1"].data_type = "s"
    guia["A1"].font = Font(bold=True, size=14, color=sin_gato(MARINO))
    pasos = ["1. Llena la hoja «Jugadores»: un renglón por jugador, desde el renglón 3. No cambies los títulos.",
             "2. Hermanos: un renglón para cada uno, con el mismo nombre y teléfono del tutor.",
             "3. Guarda el archivo, ciérralo y súbelo en el programa: «Carga masiva», «Elegir archivo…».",
             "4. El programa revisa todo antes de guardar y dice qué renglones hay que corregir."]
    for i, texto in enumerate(pasos, start=3):
        guia.cell(i, 1, texto)
    fila = len(pasos) + 4
    for j, texto in enumerate(("Columna", "Cómo se llena"), start=1):
        c = guia.cell(fila, j, texto)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=sin_gato(MARINO))
    for i, col in enumerate(COLUMNAS, start=fila + 1):
        guia.cell(i, 1, col.titulo).font = Font(bold=col.obligatoria)
        guia.cell(i, 2, ("Obligatoria. " if col.obligatoria else "") + col.ayuda)
    fila += len(COLUMNAS) + 2
    if grupos:
        for j, texto in enumerate(("Grupos del club", "Entrenador y horario"), start=1):
            c = guia.cell(fila, j, texto)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=sin_gato(MARINO))
        for fila, g in enumerate(grupos, start=fila + 1):
            for j, texto in enumerate((_nombre_completo(g), " · ".join(x for x in (g.entrenador, g.horario) if x)), start=1):
                c = guia.cell(fila, j, texto)
                c.data_type, c.number_format = "s", "@"
        fila += 2
    guia.cell(fila, 1, "Este archivo lleva datos personales y de salud de menores: bórralo cuando "
              "termines la carga y no lo mandes por correo ni WhatsApp.").font = Font(italic=True, color=sin_gato(SUAVE))
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    return ruta


# --- Leer el archivo -------------------------------------------------------------------

def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)                       # 8441234567.0 → 8441234567
    return " ".join(str(valor).split())


def _clave_titulo(valor: object) -> str:
    return jug.normalizar(_texto(valor).rstrip("* "))


def leer(ruta: Path) -> list[Fila]:
    """Los renglones con algo escrito. Las fechas mal escritas y lo obligatorio que falte ya van como problema."""
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    if ruta.suffix.lower() != ".xlsx":
        raise ErrorUsuario("Elige la plantilla de Excel (.xlsx) que descargaste del programa.")
    try:
        if ruta.stat().st_size > MAX_BYTES:
            raise ErrorUsuario("El archivo es demasiado grande para ser la plantilla (más de 5 MB).")
        libro = load_workbook(ruta, data_only=True)
    except PermissionError:
        raise ErrorUsuario("No se pudo abrir el archivo. Ciérralo en Excel y vuelve a intentarlo.") from None
    except (OSError, InvalidFileException, zipfile.BadZipFile, KeyError, ValueError) as e:
        raise ErrorUsuario("No se pudo leer el archivo: no parece un Excel válido.") from e
    try:
        hoja = libro[HOJA] if HOJA in libro.sheetnames else libro.worksheets[0]
        titulos = {_clave_titulo(c.titulo): c for c in COLUMNAS}
        posiciones: dict[int, Columna] = {}
        encabezado = 0
        for i, valores in enumerate(hoja.iter_rows(min_row=1, max_row=10, values_only=True), start=1):
            hallados = {j: titulos[_clave_titulo(v)] for j, v in enumerate(valores) if _clave_titulo(v) in titulos}
            if len(hallados) > len(posiciones):
                posiciones, encabezado = hallados, i
        faltan = [c.titulo for c in COLUMNAS if c.obligatoria and c not in posiciones.values()]
        if faltan:
            raise ErrorUsuario("El archivo no tiene las columnas de la plantilla. Faltan: " + ", ".join(faltan) + ".")
        filas: list[Fila] = []
        for i, valores in enumerate(hoja.iter_rows(min_row=encabezado + 1, values_only=True), start=encabezado + 1):
            if not any(_texto(valores[j]) for j in posiciones):
                continue
            if len(filas) >= MAX_FILAS:
                raise ErrorUsuario(f"El archivo tiene más de {MAX_FILAS} jugadores: divídelo en varios.")
            filas.append(_leer_fila(i, {c.clave: valores[j] for j, c in posiciones.items()}))
    finally:
        libro.close()
    if not filas:
        raise ErrorUsuario("La plantilla está vacía: escribe a los jugadores desde el renglón 3.")
    return filas


def _leer_fila(renglon: int, valores: dict[str, object]) -> Fila:
    datos: dict[str, str] = {}
    fechas: dict[str, date] = {}
    problemas: list[str] = []
    for c in COLUMNAS:
        valor = valores.get(c.clave)
        datos[c.clave] = _texto(valor)
        if not datos[c.clave]:
            if c.obligatoria:
                problemas.append(f"Falta: {c.titulo.lower()}.")
        elif c.fecha:
            try:
                fechas[c.clave] = valor.date() if isinstance(valor, datetime) else (
                    valor if isinstance(valor, date) else leer_fecha(datos[c.clave], c.titulo.lower()))
                datos[c.clave] = fechas[c.clave].strftime("%d/%m/%Y")
            except ValueError as e:
                problemas.append(str(e))
    if datos["numero"] and not datos["numero"].isdecimal():
        problemas.append("El número de jugador debe ser un número entero.")
    return Fila(renglon, datos, fechas, PROBLEMA if problemas else NUEVO, " ".join(problemas))


# --- Revisar y cargar ------------------------------------------------------------------

class _Deshacer(Exception):
    """Termina el ensayo: la transacción se deshace completa."""


def revisar(con: sqlite3.Connection, por: Sesion | None, ruta: Path) -> Revision:
    """Qué pasaría al cargar el archivo. No guarda nada. El Excel se lee en esta PC; la revisión se hace donde está
    la base (en la segunda PC, en la principal)."""
    requiere_admin(por)
    return revisar_filas(con, por, ruta.name, leer(ruta))


@remota
def revisar_filas(con: sqlite3.Connection, por: Sesion | None, archivo: str, filas: list[Fila]) -> Revision:
    sesion = requiere_admin(por)
    if len(filas) > MAX_FILAS:
        raise ErrorUsuario(f"El archivo tiene más de {MAX_FILAS} jugadores: divídelo en varios.")
    resultado: Revision | None = None
    try:
        with transaccion(con):
            resultado = _procesar(con, sesion, archivo, filas)
            raise _Deshacer
    except _Deshacer:
        pass
    assert resultado is not None
    return resultado


@remota
def cargar(con: sqlite3.Connection, por: Sesion | None, revision: Revision) -> Revision:
    """Guarda los jugadores sin problemas (todos o ninguno, si algo falla) y antes hace un respaldo.

    Los datos pudieron cambiar desde la revisión: todo se vuelve a comprobar y se devuelve lo que pasó."""
    sesion = requiere_admin(por)
    if len(revision.filas) > MAX_FILAS:
        raise ErrorUsuario(f"El archivo tiene más de {MAX_FILAS} jugadores: divídelo en varios.")
    pendientes = [replace(f, estado=NUEVO, mensaje="") if f.estado == NUEVO else f for f in revision.filas]
    if not any(f.estado == NUEVO for f in pendientes):
        raise ErrorUsuario("No hay jugadores nuevos por cargar.")
    respaldo.crear(con, "manual")
    with transaccion(con):
        resultado = _procesar(con, sesion, revision.archivo, pendientes)
        registrar(con, sesion, "carga masiva", f"{revision.archivo}: {len(resultado.con_estado(NUEVO))} jugadores y "
                                               f"{resultado.tutores_nuevos} tutores nuevos")
    return resultado


def _familia(f: Fila) -> tuple[str, str]:
    return jug.normalizar(f.datos["tutor"]), jug.normalizar_telefono(f.datos["telefono"]) or ""


def _procesar(con: sqlite3.Connection, sesion: Sesion, archivo: str, filas: list[Fila]) -> Revision:
    ya = {(jug.normalizar(f["nombre"]), f["fecha_nac"]): f["numero"]
          for f in con.execute("SELECT nombre, fecha_nac, numero FROM jugadores")}
    # Los datos del tutor pueden venir en el renglón de cualquiera de sus hijos: se juntan.
    familias: dict[tuple[str, str], dict[str, str]] = {}
    for f in filas:
        if f.estado == NUEVO:
            try:
                juntos = familias.setdefault(_familia(f), {})
            except ErrorUsuario:
                continue                         # teléfono mal escrito: se dice al procesar el renglón
            for c in DEL_TUTOR:
                valor = iso(f.fechas[c.clave]) if c.clave in f.fechas else f.datos[c.clave]
                if valor:
                    juntos.setdefault(c.clave, valor)
    antes = con.execute("SELECT COUNT(*) FROM tutores").fetchone()[0]
    hechas: dict[int, Fila] = {}
    # Primero los que traen número: así no se lo gana uno automático.
    for f in sorted(filas, key=lambda x: (not x.datos["numero"], x.renglon)):
        if f.estado == NUEVO:
            numero = ya.get((jug.normalizar(f.datos["nombre"]), iso(f.fechas["nacimiento"])))
            if numero is not None:
                f = replace(f, estado=YA_ESTA, numero=numero, mensaje=f"Ya está registrado con el número {numero}: "
                                                                      "no se cambia.")
            else:
                try:
                    with transaccion(con):       # si falla el jugador, tampoco queda su tutor
                        f = _inscribir(con, sesion, f, familias)
                except (ErrorUsuario, ValueError) as e:
                    f = replace(f, estado=PROBLEMA, mensaje=str(e))
        hechas[f.renglon] = f
    nuevos = con.execute("SELECT COUNT(*) FROM tutores").fetchone()[0] - antes
    return Revision(archivo, [hechas[f.renglon] for f in filas], nuevos)


def _inscribir(con: sqlite3.Connection, sesion: Sesion, f: Fila,
               familias: dict[tuple[str, str], dict[str, str]]) -> Fila:
    d = f.datos
    jug.normalizar_telefono(d["telefono"], "El teléfono del tutor")
    clave = _familia(f)
    con_ese_telefono = jug.tutores_con_telefono(con, clave[1])
    tutor = next((t for t in con_ese_telefono if jug.normalizar(t.nombre) == clave[0]), None)
    nota = ""
    if tutor is not None and tutor.id is not None:
        tutor_id = tutor.id
    else:
        t = familias[clave]
        tutor_id = jug.guardar_tutor(con, sesion, jug.Tutor(
            None, t["tutor"], t["telefono"], t.get("telefono2"), t.get("correo"), t.get("em_nombre"),
            t.get("em_parentesco"), t.get("em_telefono"), t.get("firma"),
            rfc=t.get("rfc"), domicilio=t.get("domicilio")))
        if con_ese_telefono:
            nota = (f"Revisa: ese teléfono también es de {con_ese_telefono[0].nombre}. "
                    f"Se registrará a {t['tutor']} como otro tutor.")
    categoria_id = _categoria(con, d["categoria"])
    grupo = _grupo_con_categoria(con, d["grupo"])
    if grupo is not None:
        if categoria_id is not None and categoria_id != grupo.categoria_id:
            raise ErrorUsuario(f"El grupo «{d['grupo']}» es de la categoría {grupo.categoria}, pero el renglón dice "
                               f"{d['categoria']}. Corrige uno de los dos.")
        if categoria_id is None:
            nota = " ".join(x for x in (nota, _otra_categoria(con, f.fechas["nacimiento"], grupo)) if x)
        categoria_id = grupo.categoria_id
    nacimiento = f.fechas["nacimiento"]
    categoria = jug.categoria_que_toca(con, nacimiento, categoria_id)
    assert categoria.id is not None
    grupo = grupo or _grupo(con, categoria.id, categoria.nombre, d["grupo"])
    jugador = jug.obtener_jugador(con, jug.inscribir_jugador(
        con, sesion, tutor_id, d["nombre"], nacimiento, categoria_id, int(d["numero"]) if d["numero"] else None,
        f.fechas.get("alta") or hoy(), d["curp"], grupo.id if grupo else None))
    ficha = _ficha(f)
    if not ficha.vacia:
        if not ficha_medica.tiene_consentimiento(con, jugador.id):
            raise ErrorUsuario("Trae ficha médica, pero su tutor no ha firmado el aviso de privacidad. "
                               + ("Regístralo en «Jugadores», «Tutores y familias»" if tutor is not None
                                  else "Escribe la fecha en «Firmó aviso de privacidad»")
                               + ", o deja vacías las columnas de la ficha.")
        ficha_medica.guardar_ficha(con, sesion, jugador.id, ficha)
    return replace(f, estado=NUEVO, mensaje=nota, numero=jugador.numero,
                   categoria=categoria.nombre + (f" · {grupo.nombre}" if grupo else ""))


def _ficha(f: Fila) -> ficha_medica.Ficha:
    d = f.datos
    return ficha_medica.Ficha(
        d["sangre"].upper().replace(" ", ""), d["alergias"], d["padecimientos"], d["medicamentos"], d["servicio"],
        d["notas_medicas"], iso(f.fechas["cert_fecha"]) if "cert_fecha" in f.fechas else None,
        iso(f.fechas["cert_vence"]) if "cert_vence" in f.fechas else None)


def _categoria(con: sqlite3.Connection, nombre: str) -> int | None:
    if not nombre:
        return None
    for c in listar_categorias(con, solo_activas=True):
        if jug.normalizar(c.nombre) == jug.normalizar(nombre):
            return c.id
    raise ErrorUsuario(f"No existe la categoría «{nombre}». Déjala vacía para asignarla por año de nacimiento.")


def _grupos_activos(con: sqlite3.Connection) -> list[Grupo]:
    """Los grupos que se pueden usar, en el orden de sus categorías."""
    activas = {c.id for c in listar_categorias(con, solo_activas=True)}
    return [g for g in listar_grupos(con, solo_activos=True) if g.categoria_id in activas]


def _nombre_completo(g: Grupo) -> str:
    return f"{g.categoria} · {g.nombre}"


def _sin_punto(texto: str) -> str:
    return " ".join(jug.normalizar(texto).replace("·", " ").split())


def _grupo_con_categoria(con: sqlite3.Connection, texto: str) -> Grupo | None:
    """El grupo elegido de la lista («2015 · A», o escrito «2015 A»). None si no trae la categoría."""
    if not texto:
        return None
    return next((g for g in _grupos_activos(con) if _sin_punto(_nombre_completo(g)) == _sin_punto(texto)), None)


def _otra_categoria(con: sqlite3.Connection, nacimiento: date, grupo: Grupo) -> str:
    """Aviso si se eligió un grupo de otro año. En las que no van por año (Femenil) no hay nada que comparar."""
    suya = next(c for c in listar_categorias(con) if c.id == grupo.categoria_id)
    if not suya.por_anio or (suya.anio_desde or 0) <= nacimiento.year <= (suya.anio_hasta or 0):
        return ""
    return f"Revisa: nació en {nacimiento.year} y su grupo es de la categoría {suya.nombre}."


def _grupo(con: sqlite3.Connection, categoria_id: int, categoria: str, nombre: str) -> Grupo | None:
    if not nombre:
        return None
    for g in listar_grupos(con, categoria_id, solo_activos=True):
        if jug.normalizar(g.nombre) == jug.normalizar(nombre):
            return g
    raise ErrorUsuario(f"La categoría {categoria} no tiene un grupo «{nombre}». Agrégalo en Ajustes, «Grupos».")
