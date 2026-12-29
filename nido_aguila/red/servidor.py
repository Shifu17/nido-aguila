"""Servidor de la PC principal: atiende a la segunda PC por la red local.

Cada petición dice qué función de servicios quiere (solo las de `remota.REGISTRO`), con sus datos en JSON. Todas
se ejecutan en un solo hilo con su propia conexión SQLite, en el orden en que llegan; además `transaccion()` usa
BEGIN IMMEDIATE, así que los cobros de esta PC y de la otra se ponen en fila y el folio nunca se repite.

- Sesión: al entrar, la segunda PC recibe un token. Toda `Sesion` que mande se cambia por la de su token: nunca se
  cree el usuario ni el rol que diga la otra PC. Sin token válido solo se puede entrar.
- Cada petición lleva un identificador de operación: si se corta la red y la otra PC repite la petición, se
  regresa la respuesta anterior y no se cobra otra vez.
- La versión del programa debe ser la misma en las dos PC.

Prueba de concepto (parte 1 de la etapa 11): todavía sin cifrado ni emparejamiento; solo para la red del club.
"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import nido_aguila.servicios.todas  # noqa: F401  (importa los servicios para llenar REGISTRO)
from nido_aguila import __version__
from nido_aguila.datos.conexion import abrir
from nido_aguila.red.codec import ErrorCodec, codificar, decodificar
from nido_aguila.red.remota import REGISTRO
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion

PUERTO = 47615
RUTA = "/llamar"
MAXIMO_CUERPO = 5 * 1024 * 1024
RECORDAR_OPERACIONES = 2000

# Lo único que se puede pedir sin haber entrado.
SIN_SESION = {"usuarios.iniciar_sesion", "usuarios.hay_usuarios", "usuarios.recuperar_clave"}

registro = logging.getLogger(__name__)


@dataclass
class Peticion:
    funcion: str
    args: Any
    kwargs: Any
    token: str | None
    op: str


def error(tipo: str, mensaje: str) -> dict[str, Any]:
    return {"error": {"tipo": tipo, "mensaje": mensaje}}


class Servidor:
    def __init__(self, ruta_db: Path | str | None = None, host: str = "0.0.0.0", puerto: int = PUERTO) -> None:
        self.ruta_db = ruta_db
        self._sesiones: dict[str, Sesion] = {}
        # (token, operación) → respuesta: un reintento recibe la misma; nunca la de otra sesión.
        self._hechas: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
        self._con: sqlite3.Connection | None = None
        # Un solo hilo de trabajo: es el único que usa la conexión, y las peticiones se atienden en orden.
        self._trabajo = ThreadPoolExecutor(1, thread_name_prefix="nido-servidor", initializer=self._abrir)
        self._http = ThreadingHTTPServer((host, puerto), self._manejador())
        self._http.daemon_threads = True
        self._hilo = threading.Thread(target=self._http.serve_forever, name="nido-red", daemon=True)

    @property
    def puerto(self) -> int:
        return self._http.server_address[1]

    def iniciar(self) -> Servidor:
        self._hilo.start()
        return self

    def detener(self) -> None:
        self._http.shutdown()
        self._http.server_close()
        self._trabajo.submit(self._cerrar).result()
        self._trabajo.shutdown()

    # --- en el hilo de trabajo -------------------------------------------------------------------------------

    def _abrir(self) -> None:
        self._con = abrir(self.ruta_db)

    def _cerrar(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    def atender(self, p: Peticion) -> dict[str, Any]:
        """Atiende una petición en el hilo de trabajo y regresa la respuesta (también se usa en las pruebas)."""
        return self._trabajo.submit(self._atender, p).result()

    def _atender(self, p: Peticion) -> dict[str, Any]:
        clave = (p.token or "", p.op)
        if clave in self._hechas:           # la misma operación repetida: misma respuesta, no se hace otra vez
            return self._hechas[clave]
        respuesta = self._ejecutar(p)
        self._hechas[clave] = respuesta
        while len(self._hechas) > RECORDAR_OPERACIONES:
            self._hechas.popitem(last=False)
        return respuesta

    def _ejecutar(self, p: Peticion) -> dict[str, Any]:
        funcion = REGISTRO.get(p.funcion)
        if funcion is None:
            return error("ErrorPermiso", "Esa acción no se puede pedir desde otra computadora.")
        sesion = self._sesiones.get(p.token or "")
        if sesion is None and p.funcion not in SIN_SESION:
            return error("ErrorSesion", "Se cerró la sesión con la computadora principal. Vuelve a entrar.")

        def de_token() -> Sesion:
            if sesion is None:
                raise ErrorPermiso("Primero inicia sesión.")
            return sesion

        assert self._con is not None
        try:
            args = decodificar(p.args, de_token)
            kwargs = decodificar(p.kwargs, de_token)
            if not isinstance(args, tuple) or not isinstance(kwargs, dict):
                raise ErrorCodec("Petición con formato desconocido")
            resultado = funcion(self._con, *args, **kwargs)
            respuesta: dict[str, Any] = {"ok": codificar(resultado)}
        except ErrorPermiso as e:
            return error("ErrorPermiso", str(e))
        except ErrorUsuario as e:
            return error("ErrorUsuario", str(e))
        except ErrorCodec as e:
            return error("ErrorUsuario", f"La otra computadora mandó datos que no se entienden ({e}).")
        except ValueError as e:
            return error("ValueError", str(e))
        except Exception as e:  # noqa: BLE001 — cualquier otra falla se avisa y no tumba al servidor
            registro.exception("Falla al atender %s", p.funcion)
            return error("ErrorUsuario", f"La computadora principal no pudo hacerlo: {e}")
        if p.funcion == "usuarios.iniciar_sesion" and isinstance(resultado, Sesion):
            token = secrets.token_urlsafe(32)
            self._sesiones[token] = resultado
            respuesta["token"] = token
        return respuesta

    # --- red -------------------------------------------------------------------------------------------------

    def _manejador(self) -> type[BaseHTTPRequestHandler]:
        servidor = self

        class Manejador(BaseHTTPRequestHandler):
            server_version = "NidoAguila"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (nombre de http.server)
                registro.debug(format, *args)

            def _responder(self, codigo: int, cuerpo: dict[str, Any]) -> None:
                datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_POST(self) -> None:  # noqa: N802 (nombre de http.server)
                if self.path != RUTA:
                    self._responder(404, error("ErrorUsuario", "Ruta desconocida"))
                    return
                version = self.headers.get("X-Nido-Version", "")
                if version != __version__:
                    self._responder(200, error("ErrorVersion", _mensaje_version(version)))
                    return
                largo = int(self.headers.get("Content-Length") or 0)
                if not 0 < largo <= MAXIMO_CUERPO:
                    self._responder(413, error("ErrorUsuario", "Petición demasiado grande"))
                    return
                try:
                    cuerpo = json.loads(self.rfile.read(largo).decode("utf-8"))
                    p = Peticion(str(cuerpo["funcion"]), cuerpo.get("args", {"$t": "tuple", "v": []}),
                                 cuerpo.get("kwargs", {"$t": "dict", "v": []}), cuerpo.get("token"), str(cuerpo["op"]))
                except (ValueError, KeyError, TypeError):
                    self._responder(400, error("ErrorUsuario", "Petición con formato desconocido"))
                    return
                self._responder(200, servidor.atender(p))

        return Manejador


def _mensaje_version(otra: str) -> str:
    if not otra:
        return "La otra computadora no tiene el programa Nido Águila."
    return (f"Las dos computadoras deben tener la misma versión de Nido Águila: la principal tiene la {__version__} "
            f"y esta la {otra}. Actualiza la que tenga la versión más vieja (se actualiza sola al abrirla con "
            "internet).")
