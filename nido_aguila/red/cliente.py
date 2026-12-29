"""Conexión de la segunda PC: las funciones `@remota` se ejecutan en la principal (ver `servidor`).

Primero se empareja una vez (`emparejar`: IP de la principal y el código que muestra): queda guardado en
`<carpeta de datos>/red/vinculo.json` con la huella del certificado de la principal y el secreto de esta PC. Cada
conexión es cifrada y revisa esa huella: si del otro lado hay otra computadora, no se manda nada.
"""
from __future__ import annotations

import http.client
import json
import secrets
import socket
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from nido_aguila import __version__
from nido_aguila.datos.conexion import carpeta_datos
from nido_aguila.red import seguridad
from nido_aguila.red.codec import codificar, decodificar
from nido_aguila.red.remota import Remota
from nido_aguila.red.servidor import PUERTO, RUTA_EMPAREJAR, RUTA_LLAMAR, SALIR
from nido_aguila.servicios import tiempo
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

SIN_CONEXION = ("No hay conexión con la computadora principal. Revisa que esté prendida, con Nido Águila abierto "
                "y en la misma red; lo que estabas haciendo no se guardó.")
OTRA_PC = ("La computadora que contestó no es la principal con la que se emparejó esta. Por seguridad no se mandó "
           "nada. Si cambiaron la computadora principal, vuelve a emparejar esta con un código nuevo.")
INTENTOS = 3


class ErrorConexion(ErrorUsuario):
    """No se pudo hablar con la PC principal."""


class ErrorSesion(ErrorUsuario):
    """La principal ya no reconoce la sesión (venció, se reinició o desactivaron al usuario): hay que volver a entrar."""


class ErrorEquipo(ErrorUsuario):
    """Esta PC ya no está emparejada (la desvincularon o cambió la principal): hay que emparejarla otra vez."""


@dataclass(frozen=True)
class Vinculo:
    host: str
    puerto: int
    huella: str           # SHA-256 del certificado de la principal
    secreto: str          # el de esta PC
    nombre: str = ""      # nombre con el que esta PC aparece en la principal


def ruta_vinculo() -> Path:
    return carpeta_datos() / "red" / "vinculo.json"


def leer_vinculo() -> Vinculo | None:
    try:
        datos = json.loads(ruta_vinculo().read_text(encoding="utf-8"))
        return Vinculo(str(datos["host"]), int(datos["puerto"]), str(datos["huella"]), str(datos["secreto"]),
                       str(datos.get("nombre", "")))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def guardar_vinculo(v: Vinculo) -> None:
    ruta = ruta_vinculo()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(asdict(v), indent=2), encoding="utf-8")
    temporal.replace(ruta)


def olvidar_vinculo() -> None:
    ruta_vinculo().unlink(missing_ok=True)


def separar_direccion(texto: str) -> tuple[str, int]:
    """«192.168.1.20» o «192.168.1.20:47615» → (host, puerto)."""
    host, _, puerto = texto.strip().partition(":")
    if not host:
        raise ErrorUsuario("Escribe la dirección de la computadora principal (la muestra en «Ajustes» → «Computadoras»).")
    if puerto and not puerto.isdigit():
        raise ErrorUsuario("La dirección no es válida: después de los dos puntos va solo el número de puerto.")
    return host, int(puerto) if puerto else PUERTO


def _conectar(host: str, puerto: int, limite: float) -> tuple[http.client.HTTPSConnection, str]:
    c = http.client.HTTPSConnection(host, puerto, timeout=limite, context=seguridad.contexto_cliente())
    c.connect()
    assert c.sock is not None
    return c, seguridad.huella_de_conexion(c.sock)  # type: ignore[arg-type]


def _post(c: http.client.HTTPSConnection, ruta: str, cuerpo: bytes, extra: dict[str, str]) -> dict[str, Any]:
    c.request("POST", ruta, body=cuerpo, headers={"Content-Type": "application/json; charset=utf-8",
                                                  "X-Nido-Version": __version__, **extra})
    datos = c.getresponse().read()
    respuesta = json.loads(datos.decode("utf-8"))
    if not isinstance(respuesta, dict):
        raise http.client.HTTPException("Respuesta con formato desconocido")
    return respuesta


def _error(respuesta: dict[str, Any]) -> ErrorUsuario | ValueError:
    tipo, mensaje = respuesta["error"].get("tipo"), str(respuesta["error"].get("mensaje", ""))
    clases: dict[str, type[ErrorUsuario] | type[ValueError]] = {
        "ErrorPermiso": ErrorPermiso, "ErrorSesion": ErrorSesion, "ErrorEquipo": ErrorEquipo, "ValueError": ValueError}
    return clases.get(str(tipo), ErrorUsuario)(mensaje)


def emparejar(direccion: str, codigo: str, nombre: str | None = None, limite: float = 15) -> Vinculo:
    """Empareja esta PC con la principal y guarda el vínculo. El código no viaja: solo la prueba de conocerlo."""
    host, puerto = separar_direccion(direccion)
    if len(seguridad.normalizar_codigo(codigo)) != seguridad.LARGO_CODIGO:
        raise ErrorUsuario(f"El código tiene {seguridad.LARGO_CODIGO} letras y números; revisa que esté completo.")
    nombre = nombre or socket.gethostname()
    nonce = secrets.token_hex(16)
    try:
        c, huella = _conectar(host, puerto, limite)
        try:
            cuerpo = json.dumps({"nombre": nombre, "nonce": nonce,
                                 "prueba": seguridad.prueba(codigo, "segunda", huella, nonce)}).encode("utf-8")
            respuesta = _post(c, RUTA_EMPAREJAR, cuerpo, {})
        finally:
            c.close()
    except (OSError, http.client.HTTPException, ValueError):
        raise ErrorConexion(f"No se pudo conectar con {host}. Revisa la dirección y que la computadora principal "
                            "tenga Nido Águila abierto.") from None
    if "error" in respuesta:
        raise _error(respuesta)
    ok = respuesta.get("ok") or {}
    if not secrets.compare_digest(str(ok.get("prueba", "")), seguridad.prueba(codigo, "principal", huella, nonce)):
        raise ErrorUsuario(OTRA_PC)
    v = Vinculo(host, puerto, huella, str(ok["secreto"]), nombre)
    guardar_vinculo(v)
    return v


def responde(vinculo: Vinculo, limite: float = 4) -> bool:
    """Si la principal contesta (para el aviso de conexión perdida). No usa la sesión ni cambia nada."""
    cuerpo = json.dumps({"funcion": "usuarios.hay_usuarios", "args": codificar(()), "kwargs": codificar({}),
                         "token": None, "op": uuid.uuid4().hex}).encode("utf-8")
    try:
        c, huella = _conectar(vinculo.host, vinculo.puerto, limite)
        try:
            if not secrets.compare_digest(huella, vinculo.huella):
                return False
            return "ok" in _post(c, RUTA_LLAMAR, cuerpo, {"X-Nido-Equipo": vinculo.secreto})
        finally:
            c.close()
    except (OSError, http.client.HTTPException, ValueError):
        return False


class ConexionRemota(Remota):
    vinculo: Vinculo
    limite: float
    token: str | None
    sin_conexion: bool                                 # lo pone el aviso de conexión: no se reintenta en vano
    al_perder_sesion: Callable[[], None] | None        # la pantalla regresa a la entrada

    @classmethod
    def conectar(cls, vinculo: Vinculo, limite: float = 15) -> ConexionRemota:
        con = sqlite3.connect(":memory:", factory=cls, check_same_thread=False)
        con.vinculo, con.limite, con.token, con.archivos = vinculo, limite, None, {}
        con.sin_conexion, con.al_perder_sesion = False, None
        return con

    def cambiar_direccion(self, direccion: str) -> None:
        """La principal cambió de dirección (el módem le dio otra): se sigue revisando la misma huella."""
        host, puerto = separar_direccion(direccion)
        self.vinculo = replace(self.vinculo, host=host, puerto=puerto)
        guardar_vinculo(self.vinculo)

    @property
    def host(self) -> str:
        return self.vinculo.host

    def salir(self) -> None:
        """Cierra la sesión en la principal (si no hay conexión, igual vence sola)."""
        if self.token:
            try:
                self.llamar(SALIR, (), {})
            except ErrorUsuario:
                pass
            self.token = None

    def llamar(self, nombre: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        # El mismo identificador en cada reintento: si la principal ya lo hizo, no lo vuelve a hacer.
        cuerpo = json.dumps({"funcion": nombre, "args": codificar(args), "kwargs": codificar(kwargs),
                             "token": self.token, "op": uuid.uuid4().hex}, ensure_ascii=False).encode("utf-8")
        respuesta: dict[str, Any] = {}
        intentos = 1 if self.sin_conexion else INTENTOS
        for intento in range(intentos):
            try:
                respuesta = self._enviar(cuerpo, 4 if self.sin_conexion else self.limite)
                break
            except (OSError, http.client.HTTPException, ValueError):
                if intento == intentos - 1:
                    raise ErrorConexion(SIN_CONEXION) from None
                time.sleep(0.5 * (intento + 1))
        if isinstance(respuesta.get("ahora"), str):
            try:
                tiempo.ajustar_reloj(datetime.fromisoformat(respuesta["ahora"]))
            except ValueError:
                pass
        if "error" in respuesta:
            e = _error(respuesta)
            if isinstance(e, (ErrorSesion, ErrorEquipo)) and nombre != SALIR:
                self.token = None
                if self.al_perder_sesion is not None:
                    self.al_perder_sesion()
            raise e
        if "token" in respuesta:
            self.token = str(respuesta["token"])
        return decodificar(respuesta.get("ok"))

    def _enviar(self, cuerpo: bytes, limite: float) -> dict[str, Any]:
        c, huella = _conectar(self.vinculo.host, self.vinculo.puerto, limite)
        try:
            if not secrets.compare_digest(huella, self.vinculo.huella):
                raise ErrorEquipo(OTRA_PC)
            return _post(c, RUTA_LLAMAR, cuerpo, {"X-Nido-Equipo": self.vinculo.secreto})
        finally:
            c.close()
