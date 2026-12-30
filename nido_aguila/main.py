"""Arranque del programa: abre la base, pide la sesión y muestra la ventana principal."""
from __future__ import annotations

import os
import sqlite3
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from nido_aguila import __version__
from nido_aguila.datos.conexion import ErrorBase, abrir, ruta_base, transaccion
from nido_aguila.red import atender
from nido_aguila.red.cliente import (ConexionRemota, ErrorEquipo, Vinculo, emparejar, leer_vinculo,
                                      separar_direccion)
from nido_aguila.red.remota import es_remota
from nido_aguila.recursos import ruta
from nido_aguila.ui.estilos import QSS
from nido_aguila.servicios import actualizador, ajustes, documentos, respaldo, tiempo, usuarios
from nido_aguila.servicios.bitacora import registrar
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.login import pedir_sesion
from nido_aguila.ui.red import (DialogoConectar, DialogoPrimeraVez, DialogoSinPrincipal, pedir_direccion,
                                usar_como_principal)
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
    buscar = True
    while True:
        vinculo = _como_se_usa()
        if vinculo is False:
            return 0
        codigo = _segunda_pc(app, vinculo, buscar) if isinstance(vinculo, Vinculo) else _principal(app, buscar)
        if codigo is not None:
            return codigo
        buscar = False              # cambió entre principal y enlazada: se vuelve a entrar, ya del otro modo


def _principal(app: QApplication, buscar: bool = True) -> int | None:
    """La PC que guarda los datos. None: la enlazaron a otra principal desde «Ajustes» → «Computadoras»."""
    tiempo.ajustar_reloj(None)      # si venía de estar enlazada, ya no usa la hora de la otra (folios y recargos)
    try:
        con = abrir()
    except ErrorBase as e:
        QMessageBox.critical(None, "Nido Águila", str(e))
        return 1
    actualizar = actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR")
    if actualizar and buscar and buscar_al_abrir() and instalar_pendiente(con, abrir_despues=True):
        con.close()                 # se instala la versión nueva y el programa se reabre solo
        return 0
    _respaldo(con)
    _atender_segunda_pc(con)
    cambia = False
    try:
        # Al cerrar sesión se vuelve al login; al cerrar la ventana se sale del programa.
        while True:
            sesion = pedir_sesion(con)
            if sesion is None:
                return 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.showMaximized()
            app.exec()
            cambia = ventana.cambio_de_uso
            if cambia:
                return None
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        atender.detener()
        _respaldo(con, al_cerrar=True)
        if actualizar and not cambia:
            instalar_pendiente(con, abrir_despues=False)
        con.close()


def _como_se_usa() -> Vinculo | bool | None:
    """Vinculo: esta es la segunda PC. None: es la principal. False: cerraron sin elegir.

    La primera vez que se abre (sin datos ni vínculo) pregunta si esta es la principal o se conecta a ella.
    NIDO_PRINCIPAL=<ip>[:puerto] (y NIDO_CODIGO=<código> para emparejar) la usa como segunda PC sin preguntar."""
    principal = os.environ.get("NIDO_PRINCIPAL", "").strip()
    vinculo = leer_vinculo()
    if principal:
        codigo = os.environ.get("NIDO_CODIGO", "").strip()
        try:
            if codigo and (vinculo is None or (vinculo.host, vinculo.puerto) != separar_direccion(principal)):
                vinculo = emparejar(principal, codigo)
        except ErrorUsuario as e:
            QMessageBox.warning(None, "Nido Águila", str(e))
            return False
        if vinculo is None:
            QMessageBox.warning(None, "Nido Águila", "Esta computadora todavía no está conectada con la principal.")
            return False
        return vinculo
    if vinculo is not None:
        return vinculo
    if ruta_base().exists():
        return None
    eleccion = DialogoPrimeraVez()
    if not eleccion.exec():
        return False
    return eleccion.vinculo


def _atender_segunda_pc(con: sqlite3.Connection) -> None:
    """Si un administrador lo permitió en «Ajustes» → «Computadoras», esta PC (la principal) atiende a la otra.

    NIDO_SERVIDOR=1 lo enciende sin el ajuste; NIDO_SERVIDOR=127.0.0.1 atiende solo a esta misma PC (pruebas)."""
    valor = os.environ.get("NIDO_SERVIDOR", "").strip()
    if not valor and not ajustes.leer_atender(con):
        return
    try:
        atender.iniciar(ruta_base(), host="127.0.0.1" if valor == "127.0.0.1" else "0.0.0.0")
    except OSError as e:
        QMessageBox.warning(None, "Nido Águila", f"La otra computadora no podrá conectarse: no se pudo abrir la "
                                                 f"conexión ({e}). Cierra cualquier otra copia de Nido Águila y vuelve "
                                                 "a abrirlo.")


def _segunda_pc(app: QApplication, vinculo: Vinculo, buscar: bool = True) -> int | None:
    """Segunda PC: los datos son los de la principal. Aquí no hay base ni respaldos: eso pasa en la principal.
    None: dejó de estar enlazada y se va a usar como principal."""
    documentos.vaciar_temporal()
    con = ConexionRemota.conectar(vinculo)
    # Las dos PC deben tener la misma versión: la segunda también se actualiza sola al abrir.
    actualizar = actualizador.es_programa_instalado() and not os.environ.get("NIDO_SIN_ACTUALIZAR")
    if actualizar and buscar and buscar_al_abrir() and instalar_pendiente(con, abrir_despues=True):
        con.close()
        return 0
    cambia = False
    try:
        while True:
            sesion = _entrar_a_la_principal(con)
            if sesion is None:
                cambia = leer_vinculo() is None         # eligió «Usar como principal…»
                return None if cambia else 0
            ventana = VentanaPrincipal(con, sesion)
            ventana.setWindowTitle(f"{ventana.windowTitle()} — conectada a la computadora principal")
            ventana.showMaximized()
            app.exec()
            con.salir()
            cambia = ventana.cambio_de_uso
            if cambia:
                return None
            if not ventana.cerrar_sesion_pedido:
                return 0
    finally:
        if actualizar and not cambia:
            instalar_pendiente(con, abrir_despues=False)
        con.close()
        documentos.vaciar_temporal()


def _entrar_a_la_principal(con: ConexionRemota) -> usuarios.Sesion | None:
    """El login, con lo que puede pasar en la red: principal apagada, otra dirección o esta PC desvinculada.
    None: cerraron, o ya no hay vínculo porque eligieron usarla como principal."""
    while True:
        try:
            if not usuarios.hay_usuarios(con):
                QMessageBox.warning(None, "Nido Águila", "La computadora principal todavía no tiene usuarios. Crea "
                                                         "allá el primer administrador.")
                return None
            return pedir_sesion(con)
        except ErrorUsuario as e:
            dialogo = DialogoSinPrincipal(str(e), con.vinculo.host, desvinculada=isinstance(e, ErrorEquipo))
            if not dialogo.exec():
                return None
            eleccion = dialogo.eleccion
        if eleccion == DialogoSinPrincipal.DIRECCION:
            nueva = pedir_direccion(None, con.vinculo.host)
            if nueva:
                try:
                    con.cambiar_direccion(nueva)
                except ErrorUsuario as e:
                    QMessageBox.warning(None, "Nido Águila", str(e))
        elif eleccion == DialogoSinPrincipal.EMPAREJAR:
            d = DialogoConectar(None, con.vinculo.host)
            if not d.exec() or d.vinculo is None:
                return None
            con.vinculo = d.vinculo
        elif eleccion == DialogoSinPrincipal.PRINCIPAL and usar_como_principal(None):
            return None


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
