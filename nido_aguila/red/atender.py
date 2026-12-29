"""En la principal: el servidor que atiende a la segunda PC, encendido o apagado desde Ajustes (sin Qt)."""
from __future__ import annotations

import socket
from pathlib import Path

from nido_aguila.red.servidor import PUERTO, Servidor

_servidor: Servidor | None = None


def activo() -> Servidor | None:
    return _servidor


def iniciar(ruta_db: Path, host: str = "0.0.0.0", puerto: int = PUERTO) -> Servidor:
    """Lo enciende (si ya estaba encendido, regresa el mismo). OSError si el puerto está ocupado."""
    global _servidor
    if _servidor is None:
        _servidor = Servidor(ruta_db, host=host, puerto=puerto).iniciar()
    return _servidor


def detener() -> None:
    global _servidor
    if _servidor is not None:
        servidor, _servidor = _servidor, None
        servidor.detener()


def nombre_equipo() -> str:
    return socket.gethostname()


def direcciones() -> list[str]:
    """Las direcciones IPv4 de esta PC en la red local (las que se escriben en la segunda PC)."""
    encontradas: list[str] = []
    try:
        # Sin mandar nada: así se sabe qué tarjeta de red usa Windows para salir.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            encontradas.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        encontradas += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    vistas: list[str] = []
    for ip in encontradas:
        if ip not in vistas and not ip.startswith(("127.", "169.254.", "0.")):
            vistas.append(ip)
    return vistas
