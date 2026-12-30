"""Servidor de la PC principal: atiende a la segunda PC por la red local, cifrado (TLS).

Cada petición dice qué función de servicios quiere (solo las de `remota.REGISTRO`), con sus datos en JSON. Todas
se ejecutan en un solo hilo con su propia conexión SQLite, en el orden en que llegan, cada una dentro de
`transaccion()` (BEGIN IMMEDIATE): los cobros de esta PC y de la otra se ponen en fila y el folio nunca se repite.

- Solo atiende a PC emparejadas (`seguridad`, `servicios.equipos`): cada petición trae el secreto de su PC.
- Sesión: al entrar, la segunda PC recibe un token. Toda `Sesion` que mande se cambia por la de su token, armada
  en cada petición con los datos actuales del usuario: nunca se cree el usuario ni el rol que diga la otra PC, y si
  lo desactivan deja de servir. Vence tras 8 horas sin uso y se cierra al salir.
- Cinco intentos fallidos para entrar (o con el código de recuperación) bloquean ese usuario 10 minutos.
- Cada petición lleva un identificador de operación. Si cambió algo, la respuesta se guarda en la misma
  transacción: si se corta la red y la otra PC repite la petición, recibe la misma respuesta y no se cobra dos
  veces, aunque la principal se haya reiniciado.
- La versión del programa debe ser la misma en las dos PC. Cada respuesta trae la hora de la principal.
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import socket
import sqlite3
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import nido_aguila.servicios.todas  # noqa: F401  (importa los servicios para llenar REGISTRO)
from nido_aguila import __version__
from nido_aguila.datos.conexion import abrir, ruta_base, transaccion
from nido_aguila.red import seguridad
from nido_aguila.red.codec import ErrorCodec, codificar, decodificar
from nido_aguila.red.remota import REGISTRO
from nido_aguila.servicios import equipos
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.tiempo import momento
from nido_aguila.servicios.usuarios import Sesion, requiere_admin

PUERTO = 47615
RUTA_LLAMAR = "/llamar"
RUTA_EMPAREJAR = "/emparejar"
MAXIMO_CUERPO = 16 * 1024 * 1024            # un escaneo de 10 MB, en base64
SALIR = "red.salir"
MARCA = "red.marca"                       # ¿cambió algo? (`equipos.marca_cambios`); no necesita sesión
SEGUNDOS_OCIO = 120                       # una conexión abierta sin usarse se cierra
HORAS_SESION = 8
INTENTOS_ENTRAR = 5
MINUTOS_BLOQUEO = 10

# Lo único que se puede pedir sin haber entrado.
# La pantalla de entrada muestra el nombre del club y los logos (no son datos de nadie).
SIN_SESION = {"usuarios.iniciar_sesion", "usuarios.hay_usuarios", "usuarios.recuperar_clave", "ajustes.nombre_club",
              "ajustes.logo_archivo"}
# Hacen un respaldo (no se puede copiar la base con una transacción abierta): su respuesta se guarda después.
# Repetirla no duplica nada: los jugadores ya cargados salen como «ya registrado».
SIN_TRANSACCION = {"carga.cargar"}
# Con límite de intentos: el primer argumento es el nombre de usuario.
CON_INTENTOS = {"usuarios.iniciar_sesion", "usuarios.recuperar_clave"}

registro = logging.getLogger(__name__)


@dataclass
class Peticion:
    funcion: str
    args: Any
    kwargs: Any
    token: str | None
    op: str
    equipo: str = ""            # el secreto de la PC que pide


@dataclass
class _Token:
    usuario_id: int
    equipo_id: int
    ultimo: datetime


@dataclass
class _Codigo:
    texto: str
    expira: datetime
    aprobo: Sesion
    intentos: int = 0


@dataclass
class _Fallas:
    momentos: list[datetime] = field(default_factory=list)


def error(tipo: str, mensaje: str) -> dict[str, Any]:
    return {"error": {"tipo": tipo, "mensaje": mensaje}}


class _ServidorTLS(ThreadingHTTPServer):
    """El saludo TLS se hace en el hilo de cada conexión (uno lento no detiene a los demás)."""
    daemon_threads = True

    def __init__(self, direccion: tuple[str, int], manejador: type[BaseHTTPRequestHandler],
                 tls: ssl.SSLContext) -> None:
        self.tls = tls
        self._abiertas: set[socket.socket] = set()
        self._candado = threading.Lock()
        super().__init__(direccion, manejador)

    def handle_error(self, request: Any, client_address: Any) -> None:
        registro.debug("Se cortó la conexión con %s", client_address, exc_info=True)

    def cerrar_conexiones(self) -> None:
        """Las que siguen abiertas entre una petición y otra (al apagar el servidor)."""
        with self._candado:
            for s in self._abiertas:
                try:
                    socket.socket.shutdown(s, socket.SHUT_RDWR)     # sin pasar por TLS: la usa otro hilo
                except OSError:
                    pass

    def finish_request(self, request: Any, client_address: Any) -> None:
        assert isinstance(request, socket.socket)
        request.settimeout(30)
        try:
            cifrado = self.tls.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return
        with self._candado:
            self._abiertas.add(cifrado)
        try:
            self.RequestHandlerClass(cifrado, client_address, self)
        finally:
            with self._candado:
                self._abiertas.discard(cifrado)
            try:
                cifrado.close()
            except OSError:
                pass


class Servidor:
    def __init__(self, ruta_db: Path | str | None = None, host: str = "0.0.0.0", puerto: int = PUERTO,
                 carpeta_red: Path | None = None) -> None:
        self.ruta_db = Path(ruta_db) if ruta_db else ruta_base()
        crt, key, self.huella = seguridad.certificado(carpeta_red or self.ruta_db.parent / "red")
        self._tokens: dict[str, _Token] = {}
        self._fallas: dict[str, _Fallas] = {}
        self._codigo: _Codigo | None = None
        self._candado = threading.Lock()          # el código se genera desde la pantalla (otro hilo)
        self._con: sqlite3.Connection | None = None
        # Un solo hilo de trabajo: es el único que usa la conexión, y las peticiones se atienden en orden.
        self._trabajo = ThreadPoolExecutor(1, thread_name_prefix="nido-servidor", initializer=self._abrir)
        self._http = _ServidorTLS((host, puerto), self._manejador(), seguridad.contexto_servidor(crt, key))
        self._hilo = threading.Thread(target=self._http.serve_forever, name="nido-red", daemon=True)

    @property
    def puerto(self) -> int:
        return self._http.server_address[1]

    def iniciar(self) -> Servidor:
        self._trabajo.submit(self._limpiar).result()
        self._hilo.start()
        return self

    def detener(self) -> None:
        self._http.shutdown()
        self._http.server_close()
        self._trabajo.submit(self._cerrar).result()
        self._trabajo.shutdown()
        self._http.cerrar_conexiones()

    def cerrar_sesiones(self) -> None:
        """Después de restaurar un respaldo: la segunda PC tiene que volver a entrar."""
        self._trabajo.submit(self._tokens.clear).result()

    # --- emparejar (lo pide un administrador en la principal) -----------------------------------------------

    def nuevo_codigo(self, por: Sesion | None) -> str:
        """Código para emparejar una PC: vale 10 minutos y 5 intentos; uno nuevo anula el anterior."""
        aprobo = requiere_admin(por)
        texto = seguridad.nuevo_codigo()
        with self._candado:
            self._codigo = _Codigo(texto, momento() + timedelta(minutes=seguridad.MINUTOS_CODIGO), aprobo)
        return texto

    def codigo_vigente(self) -> str | None:
        with self._candado:
            c = self._codigo
            return c.texto if c and momento() <= c.expira else None

    def vence_codigo(self) -> datetime | None:
        with self._candado:
            c = self._codigo
            return c.expira if c and momento() <= c.expira else None

    def cancelar_codigo(self) -> None:
        with self._candado:
            self._codigo = None

    # --- en el hilo de trabajo -------------------------------------------------------------------------------

    def _abrir(self) -> None:
        self._con = abrir(self.ruta_db)

    def _cerrar(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    def _limpiar(self) -> None:
        assert self._con is not None
        equipos.limpiar_operaciones(self._con)

    def atender(self, p: Peticion) -> dict[str, Any]:
        """Atiende una petición en el hilo de trabajo y regresa la respuesta (también se usa en las pruebas)."""
        return self._trabajo.submit(self._atender, p).result()

    def emparejar(self, nombre: str, nonce: str, prueba: str) -> dict[str, Any]:
        return self._trabajo.submit(self._emparejar, nombre, nonce, prueba).result()

    def _emparejar(self, nombre: str, nonce: str, prueba: str) -> dict[str, Any]:
        assert self._con is not None
        with self._candado:
            c = self._codigo
            if c is None or momento() > c.expira:
                return error("ErrorUsuario", "No hay un código vigente. En la computadora principal, en «Ajustes», "
                                             "pestaña «Computadoras», genera uno nuevo.")
            if len(nonce) < 16 or not hmac.compare_digest(seguridad.prueba(c.texto, "segunda", self.huella, nonce),
                                                          prueba):
                c.intentos += 1
                if c.intentos >= seguridad.INTENTOS_CODIGO:
                    self._codigo = None
                    return error("ErrorUsuario", "El código no coincide y ya se usaron los 5 intentos. Genera uno "
                                                 "nuevo en la computadora principal.")
                return error("ErrorUsuario", "El código no coincide. Revisa que lo escribiste igual al que muestra "
                                             "la computadora principal.")
            self._codigo = None
        _, secreto = equipos.registrar_equipo(self._con, c.aprobo, nombre)
        return {"ok": {"secreto": secreto, "prueba": seguridad.prueba(c.texto, "principal", self.huella, nonce)}}

    def _sesion(self, token: str | None, equipo: equipos.Equipo) -> Sesion | None:
        """La sesión de ese token, con los datos actuales del usuario (None si no hay, venció o lo desactivaron)."""
        assert self._con is not None
        t = self._tokens.get(token or "")
        if t is None or t.equipo_id != equipo.id:
            return None
        if momento() - t.ultimo > timedelta(hours=HORAS_SESION):
            del self._tokens[token or ""]
            return None
        f = self._con.execute("SELECT id, usuario, nombre, rol, activo FROM usuarios WHERE id=?",
                              (t.usuario_id,)).fetchone()
        if f is None or not f["activo"]:
            del self._tokens[token or ""]
            return None
        t.ultimo = momento()
        return Sesion(f["id"], f["usuario"], f["nombre"], f["rol"])

    def _bloqueado(self, clave: str) -> bool:
        f = self._fallas.get(clave)
        if f is None:
            return False
        limite = momento() - timedelta(minutes=MINUTOS_BLOQUEO)
        f.momentos = [m for m in f.momentos if m > limite]
        return len(f.momentos) >= INTENTOS_ENTRAR

    def _atender(self, p: Peticion) -> dict[str, Any]:
        con = self._con
        assert con is not None
        equipo = equipos.por_secreto(con, p.equipo)
        if equipo is None:
            return error("ErrorEquipo", "Esta computadora ya no está emparejada con la principal. Emparéjala otra "
                                        "vez con un código nuevo.")
        equipos.anotar_uso(con, equipo)
        if p.funcion == MARCA:
            return {"ok": equipos.marca_cambios(con)}
        if p.funcion == SALIR:
            t = self._tokens.get(p.token or "")
            if t is not None and t.equipo_id == equipo.id:
                del self._tokens[p.token or ""]
            return {"ok": None}
        guardada = equipos.respuesta_guardada(con, equipo.id, p.op)
        if guardada is not None:            # la misma operación repetida: misma respuesta, no se hace otra vez
            return json.loads(guardada)
        funcion = REGISTRO.get(p.funcion)
        if funcion is None:
            return error("ErrorPermiso", "Esa acción no se puede pedir desde otra computadora.")
        sesion = self._sesion(p.token, equipo)
        if sesion is None and p.funcion not in SIN_SESION:
            return error("ErrorSesion", "Se cerró la sesión con la computadora principal. Vuelve a entrar.")

        def de_token() -> Sesion:
            if sesion is None:
                raise ErrorPermiso("Primero inicia sesión.")
            return sesion

        clave_fallas = ""
        try:
            args = decodificar(p.args, de_token)
            kwargs = decodificar(p.kwargs, de_token)
            if not isinstance(args, tuple) or not isinstance(kwargs, dict):
                raise ErrorCodec("Petición con formato desconocido")
            if p.funcion in CON_INTENTOS:
                # Por usuario: la contraseña y el código de recuperación cuentan juntos.
                clave_fallas = str(args[0] if args else "").strip().lower()
                if self._bloqueado(clave_fallas):
                    return error("ErrorUsuario", f"Demasiados intentos fallidos. Espera {MINUTOS_BLOQUEO} minutos y "
                                                 "vuelve a intentar.")
            if p.funcion in SIN_TRANSACCION:
                resultado = funcion(con, *args, **kwargs)
                respuesta: dict[str, Any] = {"ok": codificar(resultado)}
                with transaccion(con):
                    equipos.guardar_respuesta(con, equipo.id, p.op, json.dumps(respuesta, ensure_ascii=False))
            else:
                # La respuesta se guarda en la misma transacción que el cambio: o quedan los dos o ninguno.
                with transaccion(con):
                    antes = con.total_changes
                    resultado = funcion(con, *args, **kwargs)
                    respuesta = {"ok": codificar(resultado)}
                    if con.total_changes != antes and p.funcion != "usuarios.iniciar_sesion":
                        equipos.guardar_respuesta(con, equipo.id, p.op, json.dumps(respuesta, ensure_ascii=False))
        except ErrorPermiso as e:
            return error("ErrorPermiso", str(e))
        except ErrorUsuario as e:
            if clave_fallas:
                self._fallas.setdefault(clave_fallas, _Fallas()).momentos.append(momento())
            return error("ErrorUsuario", str(e))
        except ErrorCodec as e:
            return error("ErrorUsuario", f"La otra computadora mandó datos que no se entienden ({e}).")
        except ValueError as e:
            return error("ValueError", str(e))
        except Exception as e:  # noqa: BLE001 — cualquier otra falla se avisa y no tumba al servidor
            registro.exception("Falla al atender %s", p.funcion)
            return error("ErrorUsuario", f"La computadora principal no pudo hacerlo: {e}")
        if clave_fallas:
            self._fallas.pop(clave_fallas, None)
        if p.funcion == "usuarios.iniciar_sesion" and isinstance(resultado, Sesion):
            token = secrets.token_urlsafe(32)
            self._tokens[token] = _Token(resultado.id, equipo.id, momento())
            respuesta["token"] = token
        return respuesta

    # --- red -------------------------------------------------------------------------------------------------

    def _manejador(self) -> type[BaseHTTPRequestHandler]:
        servidor = self

        class Manejador(BaseHTTPRequestHandler):
            server_version = "NidoAguila"
            protocol_version = "HTTP/1.1"           # la conexión se queda abierta: saludar por TLS cada vez es lento
            timeout = SEGUNDOS_OCIO
            disable_nagle_algorithm = True

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (nombre de http.server)
                registro.debug(format, *args)

            def _responder(self, codigo: int, cuerpo: dict[str, Any]) -> None:
                cuerpo["ahora"] = momento().isoformat(timespec="seconds")
                datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_POST(self) -> None:  # noqa: N802 (nombre de http.server)
                if self.path not in (RUTA_LLAMAR, RUTA_EMPAREJAR):
                    self.close_connection = True
                    self._responder(404, error("ErrorUsuario", "Ruta desconocida"))
                    return
                try:
                    largo = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    largo = 0
                if not 0 < largo <= MAXIMO_CUERPO:
                    self.close_connection = True
                    self._responder(413, error("ErrorUsuario", "Petición demasiado grande"))
                    return
                datos = self.rfile.read(largo)      # se lee completa antes de contestar (si no, TLS corta la conexión)
                version = self.headers.get("X-Nido-Version", "")
                if version != __version__:
                    self._responder(200, error("ErrorVersion", _mensaje_version(version)))
                    return
                try:
                    cuerpo = json.loads(datos.decode("utf-8"))
                    if self.path == RUTA_EMPAREJAR:
                        respuesta = servidor.emparejar(str(cuerpo.get("nombre", "")), str(cuerpo["nonce"]),
                                                       str(cuerpo["prueba"]))
                    else:
                        p = Peticion(str(cuerpo["funcion"]), cuerpo.get("args", {"$t": "tuple", "v": []}),
                                     cuerpo.get("kwargs", {"$t": "dict", "v": []}), cuerpo.get("token"),
                                     str(cuerpo["op"])[:64], self.headers.get("X-Nido-Equipo", ""))
                        respuesta = servidor.atender(p)
                except (ValueError, KeyError, TypeError, AttributeError):
                    self._responder(400, error("ErrorUsuario", "Petición con formato desconocido"))
                    return
                self._responder(200, respuesta)

        return Manejador


def _mensaje_version(otra: str) -> str:
    if not otra:
        return "La otra computadora no tiene el programa Nido Águila."
    return (f"Las dos computadoras deben tener la misma versión de Nido Águila: la principal tiene la {__version__} "
            f"y esta la {otra}. Actualiza la que tenga la versión más vieja (se actualiza sola al abrirla con "
            "internet).")
