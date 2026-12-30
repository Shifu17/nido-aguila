"""Miniprinter de tickets (térmica, ESC/POS) para los recibos: cuál es, cómo se le habla y cómo se le manda.

El ticket viaja como imagen (`GS v 0`), no como texto: así salen bien los acentos y los logos en cualquier marca, y
no depende de la tabla de caracteres de la impresora. Se manda en crudo por la cola de impresión de Windows, por eso
la impresora tiene que estar instalada en Windows (USB, red o Bluetooth, da igual).

La configuración es de cada computadora (`miniprinter.json` en la carpeta de datos), no de la base del club: con dos
computadoras, cada caja tiene su propia impresora. Por eso aquí nada recibe `con` ni lleva `@remota`.
"""
from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path

from nido_aguila.datos.conexion import carpeta_datos
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

# Papel (mm) → puntos que imprime el cabezal a 203 dpi (8 puntos por mm).
PUNTOS = {80: 576, 58: 384}
COPIAS = (1, 2)
FRANJA = 128           # renglones de puntos por comando: las impresoras sencillas tienen poca memoria

INICIAR = b"\x1b@"
AVANZAR = b"\x1bd\x02"             # dos renglones en blanco
CORTAR = b"\x1dV\x42\x00"          # avanza hasta la cuchilla y corta


@dataclass(frozen=True)
class Miniprinter:
    impresora: str       # el nombre con el que aparece en Windows
    papel: int = 80      # mm
    copias: int = 2      # 2: tutor y club; 1: solo tutor

    @property
    def puntos(self) -> int:
        return PUNTOS[self.papel]


def ruta_config() -> Path:
    return carpeta_datos() / "miniprinter.json"


def leer() -> Miniprinter | None:
    """La miniprinter de esta computadora, o None si los recibos salen en hoja carta."""
    try:
        d = json.loads(ruta_config().read_text(encoding="utf-8"))
        m = Miniprinter(str(d["impresora"]), int(d["papel"]), int(d["copias"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return m if m.impresora and m.papel in PUNTOS and m.copias in COPIAS else None


def guardar(por: Sesion, m: Miniprinter | None) -> None:
    """Con None, esta computadora vuelve a imprimir los recibos en hoja carta."""
    requiere_admin(por)
    if m is not None:
        if not m.impresora.strip():
            raise ErrorUsuario("Elige la impresora de tickets.")
        if m.papel not in PUNTOS or m.copias not in COPIAS:
            raise ErrorUsuario("Elige el ancho del papel y cuántas copias salen.")
    ruta = ruta_config()
    try:
        if m is None:
            ruta.unlink(missing_ok=True)
            return
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(asdict(m), ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(ruta)
    except OSError as e:
        raise ErrorUsuario(f"No se pudo guardar la impresora de tickets.\n\n{e}") from e


def comandos(puntos: int, imagenes: list[bytes]) -> bytes:
    """ESC/POS de uno o varios tickets, cada uno con su corte.

    Cada imagen son renglones de `puntos` / 8 bytes, sin relleno; un bit en 1 es un punto negro.
    """
    ancho = puntos // 8
    partes = [INICIAR]
    for datos in imagenes:
        if len(datos) % ancho:
            raise ValueError("La imagen no mide lo que el papel")
        for i in range(0, len(datos), ancho * FRANJA):
            franja = datos[i:i + ancho * FRANJA]
            alto = len(franja) // ancho
            partes.append(b"\x1dv0\x00" + ancho.to_bytes(2, "little") + alto.to_bytes(2, "little") + franja)
        partes += [AVANZAR, CORTAR]
    return b"".join(partes)


class _DocInfo(ctypes.Structure):
    _fields_ = [("nombre", wintypes.LPWSTR), ("salida", wintypes.LPWSTR), ("tipo", wintypes.LPWSTR)]


def enviar(impresora: str, datos: bytes, titulo: str = "Recibo") -> None:
    """Pone los comandos en la cola de Windows, sin que el controlador los cambie (tipo RAW).

    Que Windows los acepte no asegura que ya se imprimieron: con la impresora apagada quedan en la cola.
    """
    spool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    spool.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    spool.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(_DocInfo)]
    spool.StartDocPrinterW.restype = wintypes.DWORD
    spool.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    for f in (spool.StartPagePrinter, spool.EndPagePrinter, spool.EndDocPrinter, spool.AbortPrinter,
              spool.ClosePrinter):
        f.argtypes = [wintypes.HANDLE]

    def falla() -> ErrorUsuario:
        detalle = ctypes.FormatError(ctypes.get_last_error()).strip()
        return ErrorUsuario(f"No se pudo mandar el ticket a la impresora «{impresora}». Revisa que esté conectada, "
                            f"prendida y con papel.\n\nWindows dice: {detalle}")

    manija = wintypes.HANDLE()
    if not spool.OpenPrinterW(impresora, ctypes.byref(manija), None):
        raise falla()
    try:
        if not spool.StartDocPrinterW(manija, 1, ctypes.byref(_DocInfo(titulo, None, "RAW"))):
            raise falla()
        escritos = wintypes.DWORD()
        if (not spool.StartPagePrinter(manija)
                or not spool.WritePrinter(manija, datos, len(datos), ctypes.byref(escritos))
                or escritos.value != len(datos)):
            problema = falla()
            spool.AbortPrinter(manija)          # que no salga un ticket a medias
            raise problema
        spool.EndPagePrinter(manija)
        if not spool.EndDocPrinter(manija):
            raise falla()
    finally:
        spool.ClosePrinter(manija)
