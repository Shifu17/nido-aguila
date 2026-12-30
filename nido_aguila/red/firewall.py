"""Permiso del Firewall de Windows para que la segunda PC pueda entrar a la principal (sin Qt).

El instalador no pide permisos de administrador (así las actualizaciones se instalan solas), y abrir el Firewall sí
los pide. Por eso el permiso se da una sola vez, cuando un administrador del club activa «Dejar que otra computadora
del club trabaje con estos datos»: Windows muestra su ventana de «¿Permitir cambios?».

La regla deja entrar solo al programa instalado, solo por el puerto del servidor y solo desde la red local
(`localsubnet`); la conexión además va cifrada y exige emparejamiento.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path

from nido_aguila.red.servidor import PUERTO

NOMBRE_REGLA = "Nido Aguila - otra computadora"     # sin acentos: netsh y la consola no siempre los respetan
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def aplica() -> bool:
    """Solo en Windows y con el programa instalado (en desarrollo el ejecutable es python.exe)."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def programa() -> Path:
    return Path(sys.executable).resolve()


def _sistema() -> Path:
    """La carpeta System32, preguntada a Windows: lo que corre como administrador no se busca en el PATH."""
    ruta = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(ruta, len(ruta))
    return Path(ruta.value)


def orden_regla(exe: Path, puerto: int = PUERTO) -> str:
    """Lo que corre como administrador (argumentos de cmd.exe), con comillas: el nombre y la ruta llevan espacios.

    Primero quita las reglas que ya tenga el programa: si alguien canceló el aviso propio de Windows («¿Permitir que
    esta aplicación se comunique?»), quedó una que bloquea, y en el Firewall bloquear le gana a permitir.
    """
    if any(c in str(exe) for c in '%"\r\n'):       # entre comillas, lo único que cmd.exe todavía interpreta
        raise ValueError(f"No se puede dar permiso a un programa en esta carpeta: {exe}")
    netsh = _sistema() / "netsh.exe"
    return (f'/d /c {netsh} advfirewall firewall delete rule name=all dir=in program="{exe}"'
            f' & {netsh} advfirewall firewall add rule name="{NOMBRE_REGLA}" dir=in action=allow program="{exe}"'
            f' protocol=TCP localport={puerto} remoteip=localsubnet profile=any enable=yes')


def hay_regla() -> bool:
    """Si ya existe (ver reglas no pide administrador)."""
    if not aplica():
        return True
    try:
        r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={NOMBRE_REGLA}"],
                           capture_output=True, timeout=15, creationflags=_SIN_VENTANA)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def pedir_permiso() -> bool:
    """Abre la ventana de Windows «¿Permitir cambios?» para crear la regla. True si quedó creada."""
    if not aplica():
        return True
    # Un solo texto: con una lista, Start-Process junta los argumentos sin comillas y netsh rechaza la regla.
    try:
        argumentos = orden_regla(programa()).replace("'", "''")
    except ValueError:
        return False
    orden = (f"$p = Start-Process -FilePath '{_sistema() / 'cmd.exe'}' -ArgumentList '{argumentos}' -Verb RunAs -WindowStyle Hidden -Wait "
             "-PassThru; exit $p.ExitCode")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", orden], capture_output=True,
                       timeout=300, creationflags=_SIN_VENTANA)
    except (OSError, subprocess.SubprocessError):
        return False
    return hay_regla()       # si dijeron «No» en la ventana de Windows, la regla no existe
