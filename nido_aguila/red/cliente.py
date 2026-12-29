"""Conexión de la segunda PC: las funciones `@remota` se ejecutan en la principal (ver `servidor`)."""
from __future__ import annotations

import http.client
import json
import sqlite3
import time
import uuid
from typing import Any

from nido_aguila import __version__
from nido_aguila.red.codec import codificar, decodificar
from nido_aguila.red.remota import Remota
from nido_aguila.red.servidor import PUERTO, RUTA
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

SIN_CONEXION = ("No hay conexión con la computadora principal. Revisa que esté prendida, con Nido Águila abierto "
                "y en la misma red; lo que estabas haciendo no se guardó.")
INTENTOS = 3


class ErrorConexion(ErrorUsuario):
    """No se pudo hablar con la PC principal."""


class ErrorSesion(ErrorUsuario):
    """La principal ya no reconoce la sesión (por ejemplo, se reinició): hay que volver a entrar."""


class ConexionRemota(Remota):
    host: str
    puerto: int
    limite: float
    token: str | None

    @classmethod
    def conectar(cls, host: str, puerto: int = PUERTO, limite: float = 20) -> ConexionRemota:
        con = sqlite3.connect(":memory:", factory=cls, check_same_thread=False)
        con.host, con.puerto, con.limite, con.token, con.archivos = host, puerto, limite, None, {}
        return con

    def llamar(self, nombre: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        # El mismo identificador en cada reintento: si la principal ya lo hizo, no lo vuelve a hacer.
        cuerpo = json.dumps({"funcion": nombre, "args": codificar(args), "kwargs": codificar(kwargs),
                             "token": self.token, "op": uuid.uuid4().hex}, ensure_ascii=False).encode("utf-8")
        for intento in range(INTENTOS):
            try:
                respuesta = self._enviar(cuerpo)
                break
            except (OSError, http.client.HTTPException):
                if intento == INTENTOS - 1:
                    raise ErrorConexion(SIN_CONEXION) from None
                time.sleep(0.5 * (intento + 1))
        else:  # pragma: no cover (el ciclo siempre termina con break o con raise)
            raise ErrorConexion(SIN_CONEXION)
        if "error" in respuesta:
            tipo, mensaje = respuesta["error"].get("tipo"), str(respuesta["error"].get("mensaje", ""))
            if tipo == "ErrorPermiso":
                raise ErrorPermiso(mensaje)
            if tipo == "ErrorSesion":
                self.token = None
                raise ErrorSesion(mensaje)
            if tipo == "ValueError":
                raise ValueError(mensaje)
            raise ErrorUsuario(mensaje)
        if "token" in respuesta:
            self.token = str(respuesta["token"])
        return decodificar(respuesta.get("ok"))

    def _enviar(self, cuerpo: bytes) -> dict[str, Any]:
        c = http.client.HTTPConnection(self.host, self.puerto, timeout=self.limite)
        try:
            c.request("POST", RUTA, body=cuerpo, headers={"Content-Type": "application/json; charset=utf-8",
                                                         "X-Nido-Version": __version__})
            r = c.getresponse()
            datos = r.read()
        finally:
            c.close()
        respuesta = json.loads(datos.decode("utf-8"))
        if not isinstance(respuesta, dict):
            raise http.client.HTTPException("Respuesta con formato desconocido")
        return respuesta
