"""Arranque del programa: abre la base, pide la sesión y muestra la ventana principal."""
from __future__ import annotations

import os
import sqlite3
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila import __version__
from nido_aguila.datos.conexion import ErrorBase, abrir, ruta_base, transaccion
from nido_aguila.red.cliente import ConexionRemota, emparejar, leer_vinculo, separar_direccion
from nido_aguila.red.remota import es_remota
from nido_aguila.red.servidor import Servidor
from nido_aguila.recursos import ruta
from nido_aguila.ui.estilos import QSS
from nido_aguila.servicios import actualizador, documentos, respaldo
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.login import pedir_sesion
from nido_aguila.ui.respaldos import buscar_al_abrir
from nido_aguila.ui.ventana_principal import VentanaPrincipal


# El instalador espera a que no exista esta marca (programa abierto) antes de reemplazar los archivos.
MARCA_EN_USO = "NidoAguilaEnUso"


def _marcar_en_uso() -> object | None:
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes.windll.kernel32.CreateMutexW(None, False, MARCA_EN_USO)


def main() -> int:
    marca = _marcar_en_uso()  # noqa: F841 (vive mientras el programa esté abierto)
    app = QApplication(sys.argv)
    app.setApplicationName("Nido Águila")
    app.setWindowIcon(QIcon(ruta("icono.png")))
    app.setStyleSheet(QSS)
    principal = os.environ.get("NIDO_PRINCIPAL", "").strip()
    if principal:
        return _segunda_pc(app, principal)
    try:
        con = abrir()
    except ErrorBase as e:
        QMessageBox.critical(None, "Nido Águila", str(e))
        return 1
    actualizar = actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR")
    if actualizar and buscar_al_abrir() and instalar_pendiente(con, abrir_despues=True):
        con.close()                 # se instala la versión nueva y el programa se reabre solo
        return 0
    _respaldo(con)
    servidor = _atender_segunda_pc()
    try:
        # Al cerrar sesión se vuelve al login; al cerrar la ventana se sale del programa.
        while True:
            sesion = pedir_sesion(con)
            if sesion is None:
                return 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.showMaximized()
            app.exec()
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        if servidor is not None:
            servidor.detener()
        _respaldo(con, al_cerrar=True)
        if actualizar:
            instalar_pendiente(con, abrir_despues=False)
        con.close()


def _atender_segunda_pc() -> Servidor | None:
    """Etapa 11, prueba de concepto: con NIDO_SERVIDOR=1 esta PC (la principal) atiende a la segunda.

    NIDO_SERVIDOR=127.0.0.1 atiende solo a esta misma PC (pruebas, sin abrir la red)."""
    valor = os.environ.get("NIDO_SERVIDOR", "").strip()
    if not valor:
        return None
    try:
        return Servidor(ruta_base(), host="127.0.0.1" if valor == "127.0.0.1" else "0.0.0.0").iniciar()
    except OSError as e:
        QMessageBox.warning(None, "Nido Águila", f"No se pudo atender a la segunda computadora: {e}")
        return None


def _segunda_pc(app: QApplication, principal: str) -> int:
    """Etapa 11: con NIDO_PRINCIPAL los datos son los de la principal con la que se emparejó esta PC.

    Aquí no hay base ni respaldos: eso pasa en la principal. Para emparejarla: NIDO_PRINCIPAL=<ip>[:puerto] y
    NIDO_CODIGO=<el código que muestra la principal> (las pantallas para hacerlo son la parte 3)."""
    vinculo = leer_vinculo()
    codigo = os.environ.get("NIDO_CODIGO", "").strip()
    try:
        if codigo and (vinculo is None or (vinculo.host, vinculo.puerto) != separar_direccion(principal)):
            vinculo = emparejar(principal, codigo)
    except ErrorUsuario as e:
        QMessageBox.warning(None, "Nido Águila", str(e))
        return 1
    if vinculo is None:
        QMessageBox.warning(None, "Nido Águila", "Esta computadora todavía no está emparejada con la principal.")
        return 1
    documentos.vaciar_temporal()
    con = ConexionRemota.conectar(vinculo)
    # Las dos PC deben tener la misma versión: la segunda también se actualiza sola al abrir.
    actualizar = actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR")
    if actualizar and buscar_al_abrir() and instalar_pendiente(con, abrir_despues=True):
        con.close()
        return 0
    try:
        while True:
            sesion = pedir_sesion(con)
            if sesion is None:
                return 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.setWindowTitle(f"{ventana.windowTitle()} — conectada a la PC principal ({vinculo.host})")
            ventana.showMaximized()
            app.exec()
            con.salir()
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        if actualizar:
            instalar_pendiente(con, abrir_despues=False)
        con.close()
        documentos.vaciar_temporal()


def instalar_pendiente(con: sqlite3.Connection, abrir_despues: bool) -> bool:
    """Si hay un instalador nuevo ya descargado y revisado, respalda y lo abre. True si se abrió.

    Sin respaldo no se actualiza (se intenta la próxima vez); en la segunda PC no hay base que respaldar. Nunca impide abrir ni cerrar el programa.
    Al abrir se intenta una sola vez por instalador: si esa instalación falló, el programa se reabriría
    y volvería a intentarlo sin fin; entonces se espera al cierre, que no reabre el programa."""
    if actualizador.instalador_abierto is not None:
        return False                # ya se abrió uno en esta sesión (por ejemplo, desde Ajustes)
    hay = actualizador.pendiente(actualizador.carpeta_descargas())
    if hay is None:
        return False
    version, instalador = hay
    intento = actualizador.marca_intento(instalador)
    if abrir_despues and intento.exists():
        return False
    remota = es_remota(con)
    try:
        if not remota:
            respaldo.crear(con, "antes-de-actualizar")
        if abrir_despues:
            intento.touch()
        actualizador.instalar(instalador, abrir_despues)
    except (ErrorUsuario, actualizador.ErrorActualizacion, OSError):
        return False
    if remota:
        return True
    try:
        with transaccion(con):
            registrar(con, None, "actualización automática", f"{__version__} → {version}")
    except sqlite3.Error:
        pass                        # la bitácora no detiene la actualización ya iniciada
    return True


def _respaldo(con: sqlite3.Connection, al_cerrar: bool = False) -> None:
    """El respaldo automático nunca impide abrir ni cerrar el programa: si falla, solo avisa."""
    try:
        respaldo.automatico(con, al_cerrar)
    except ErrorUsuario as e:
        QMessageBox.warning(None, "Nido Águila", f"{e}\n\nRevisa el espacio en disco. Tus datos no se tocaron.")


if __name__ == "__main__":
    sys.exit(main())
