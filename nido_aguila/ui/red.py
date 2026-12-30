"""Pantallas de las dos computadoras (etapa 11): elegir cómo se usa esta PC, conectarla con la principal,
avisar si se perdió la conexión y la pestaña «Computadoras» de Ajustes."""
from __future__ import annotations

import socket
import sqlite3
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QInputDialog, QLineEdit, QVBoxLayout,
                               QWidget)

from nido_aguila.datos.conexion import ruta_base
from nido_aguila.red import atender, cliente, firewall, seguridad
from nido_aguila.red.cliente import ConexionRemota, Vinculo
from nido_aguila.red.remota import es_remota
from nido_aguila.servicios import ajustes, equipos
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import fecha_corta
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui import campos
from nido_aguila.ui.comun import (Formulario, ajustar_columnas, aviso, barra, boton, caja_pestana, celda, confirmar,
                                  dato_seleccionado, error, etiqueta, segun_seleccion, tabla)

DONDE_CODIGO = "En la computadora principal, un administrador entra a «Ajustes», pestaña «Computadoras», y presiona «Generar código»."


CADA_MS = 2_000             # cada cuánto se revisa si la otra computadora cambió algo


def _cuando(texto: str | None) -> str:
    """'2026-12-29 15:08:12' → '29/12/2026 15:08'."""
    return f"{fecha_corta(texto)} {texto[11:16]}" if texto else "—"


# --- Al abrir por primera vez ---------------------------------------------------------------------------------

class DialogoPrimeraVez(QDialog):
    """Programa recién instalado: ¿aquí se guardan los datos o se conecta a la computadora que ya los tiene?"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Nido Águila")
        self.setFixedWidth(520)
        self.vinculo: Vinculo | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(32, 28, 32, 24)
        caja.setSpacing(10)
        caja.addWidget(etiqueta("¿Cómo se va a usar esta computadora?", "titulo"))
        caja.addWidget(etiqueta("Si el club tiene una sola computadora, es la principal.", "subtitulo"))
        caja.addSpacing(8)
        self.principal = boton("Esta es la computadora principal", "primario", "house")
        self.principal.clicked.connect(self.accept)
        caja.addWidget(self.principal)
        caja.addWidget(etiqueta("Aquí se guardan los datos del club, los respaldos y la USB.", "ayuda"))
        caja.addSpacing(10)
        self.conectar = boton("Conectar a la computadora principal", "", "send")
        self.conectar.clicked.connect(self._conectar)
        caja.addWidget(self.conectar)
        caja.addWidget(etiqueta("Otra computadora del club ya tiene Nido Águila con los datos. Las dos tienen que "
                                "estar en la misma red (el mismo módem). Vas a necesitar el código que da la "
                                "principal en «Ajustes», pestaña «Computadoras».", "ayuda"))

    def _conectar(self) -> None:
        d = DialogoConectar(self)
        if d.exec() and d.vinculo is not None:
            self.vinculo = d.vinculo
            self.accept()


class DialogoConectar(Formulario):
    """Empareja esta PC con la principal: su dirección y el código que muestra."""

    def __init__(self, padre: QWidget | None, direccion: str = "") -> None:
        super().__init__(padre, "Conectar a la computadora principal")
        self.setMinimumWidth(500)
        self.vinculo: Vinculo | None = None
        self.direccion = campos.limitar(QLineEdit(direccion), campos.TEXTO)
        self.direccion.setPlaceholderText("Por ejemplo 192.168.1.20 o CAJA-PRINCIPAL")
        self.codigo = campos.codigo(QLineEdit(), 3)
        self.codigo.setPlaceholderText("ABCD-EFGH-JKLM")
        self.nombre = campos.limitar(QLineEdit(socket.gethostname()), campos.CORTO)
        self.formulario.addRow(etiqueta(DONDE_CODIGO + " Ahí mismo aparecen su nombre y su dirección.", "ayuda"))
        self.formulario.addRow("Computadora principal", self.direccion)
        self.formulario.addRow("Código", self.codigo)
        self.formulario.addRow("Nombre de esta computadora", self.nombre)
        self.formulario.addRow(etiqueta("Con ese nombre aparece en la principal (por ejemplo «Caja 2»).", "ayuda"))
        self.boton_guardar.setText("Conectar")

    def guardar(self) -> None:
        self.vinculo = cliente.emparejar(self.direccion.text(), self.codigo.text(), self.nombre.text().strip() or None)


class DialogoSinPrincipal(QDialog):
    """La segunda PC no pudo hablar con la principal al abrir: reintentar, otra dirección o volver a emparejar."""
    REINTENTAR, DIRECCION, EMPAREJAR, PRINCIPAL = 1, 2, 3, 4

    def __init__(self, mensaje: str, host: str, desvinculada: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("Nido Águila")
        self.setFixedWidth(640)
        self.eleccion = 0
        caja = QVBoxLayout(self)
        caja.setContentsMargins(28, 24, 28, 20)
        caja.setSpacing(10)
        caja.addWidget(etiqueta("Esta computadora ya no está enlazada" if desvinculada else
                                "No hay conexión con la computadora principal", "titulo2"))
        caja.addWidget(etiqueta(mensaje, "advertencia"))
        if not desvinculada:
            caja.addWidget(etiqueta(f"Esta computadora la busca en «{host}». Si le cambiaron la dirección (por ejemplo, "
                                    "al reiniciar el módem), escribe la nueva: la ves en la principal, en «Ajustes», "
                                    "pestaña «Computadoras».", "ayuda"))
        reintentar = boton("Reintentar", "primario")
        direccion = boton("Cambiar la dirección…")
        emparejar = boton("Volver a emparejar…")
        principal = boton("Usar como principal…")
        principal.setToolTip("Deja de estar enlazada y trabaja con sus propios datos")
        salir = boton("Salir")
        for b, valor in ((reintentar, self.REINTENTAR), (direccion, self.DIRECCION), (emparejar, self.EMPAREJAR),
                         (principal, self.PRINCIPAL)):
            b.clicked.connect(lambda _=False, v=valor: self._elegir(v))
        salir.clicked.connect(self.reject)
        caja.addLayout(barra(reintentar, direccion, emparejar))
        caja.addLayout(barra(principal, salir))

    def _elegir(self, valor: int) -> None:
        self.eleccion = valor
        self.accept()


def pedir_direccion(padre: QWidget | None, actual: str) -> str | None:
    texto, ok = QInputDialog.getText(padre, "Dirección de la computadora principal",
                                     "La ves en la principal, en «Ajustes», pestaña «Computadoras»:", text=actual)
    return texto.strip() if ok and texto.strip() else None


def usar_como_principal(padre: QWidget | None) -> bool:
    """Deja de estar enlazada (previa confirmación). Los datos de la principal no se tocan; si esta PC tenía los suyos
    de antes, son los que se abren."""
    datos = ("Se abrirá con los datos que ya estaban guardados aquí." if ruta_base().exists() else
             "Empezará sin datos.")
    if not confirmar(padre, "¿Usar esta computadora como principal? Dejará de estar enlazada y ya no verá los datos de "
                            f"la otra, que se quedan allá. {datos}\n\nPara enlazarla otra vez hará falta un código "
                            "nuevo."):
        return False
    cliente.olvidar_vinculo()
    return True


# --- Aviso de conexión perdida ----------------------------------------------------------------------------------

class VigilaConexion(QObject):
    """En la segunda PC: cada 2 segundos pregunta a la principal, en otro hilo, si contesta y si cambió algo."""
    cambio = Signal(bool)           # si hay conexión
    marca = Signal(str)             # la marca de cambios de la principal
    _leida = Signal(object)         # del hilo a la pantalla: la marca, o None si no contestó

    def __init__(self, con: ConexionRemota, padre: QObject | None = None) -> None:
        super().__init__(padre)
        self.con = con
        self.hay = True
        self.canal = cliente.Canal()            # aparte del de las pantallas: no espera a que terminen
        self._revisando = False
        self._fallas = 0
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self.revisar)
        self._leida.connect(self._recibir)
        self.cambio.connect(self._anotar)

    def iniciar(self) -> None:
        self.reloj.start(CADA_MS)

    def revisar(self) -> None:
        if self._revisando:
            return
        self._revisando = True
        vinculo = self.con.vinculo

        def preguntar() -> None:
            marca = cliente.leer_marca(self.canal, vinculo)
            try:
                self._leida.emit(marca)
            except RuntimeError:
                pass                            # la ventana se cerró mientras contestaba

        threading.Thread(target=preguntar, daemon=True).start()

    def _recibir(self, marca: object) -> None:
        self._revisando = False
        if isinstance(marca, str):
            self._fallas = 0
            self.cambio.emit(True)
            self.marca.emit(marca)
            return
        self._fallas += 1
        if self._fallas >= 2:                   # una sola falla del WiFi no es perder la conexión
            self.cambio.emit(False)

    def _anotar(self, hay: bool) -> None:
        self.hay = hay
        self.con.sin_conexion = not hay


# --- Ajustes → Computadoras -------------------------------------------------------------------------------------

class PestanaComputadoras(QWidget):
    cambio_uso = Signal()           # pasó de principal a enlazada o al revés: hay que volver a entrar

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        if isinstance(con, ConexionRemota):
            self._de_la_segunda(caja, con)
            return
        self.enlazar = boton("Enlazar a otra principal…", "", "send")
        self.enlazar.setToolTip("Para que esta computadora trabaje con los datos de otra")
        self.enlazar.clicked.connect(self._enlazar)
        self._como_se_usa(caja, "Esta es la principal: aquí se guardan los datos del club.", self.enlazar)
        caja.addWidget(etiqueta("Otra computadora del club puede cobrar y capturar con estos mismos datos, al mismo "
                                "tiempo. Esta computadora tiene que estar prendida y con Nido Águila abierto "
                                "mientras la otra trabaja. Los respaldos y la USB se quedan aquí.", "ayuda"))
        self.permitir = QCheckBox("Dejar que otra computadora del club trabaje con estos datos")
        self.permitir.setChecked(atender.activo() is not None)
        self.permitir.toggled.connect(self._permitir)
        caja.addWidget(self.permitir)
        self.estado = etiqueta("", "ayuda")
        self.estado.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        caja.addWidget(self.estado)
        # Sin el permiso del Firewall de Windows la otra computadora no llega hasta aquí.
        self.firewall = etiqueta("Falta el permiso de Windows: la otra computadora no podrá conectarse.",
                                 "advertencia")
        self.dar_permiso = boton("Dar permiso en Windows…")
        self.dar_permiso.setToolTip("Windows pide la contraseña de un administrador de esta computadora (una sola vez)")
        self.dar_permiso.clicked.connect(self._dar_permiso)
        fila_permiso = QHBoxLayout()
        fila_permiso.addWidget(self.firewall, 1)
        fila_permiso.addWidget(self.dar_permiso)
        self.marco_permiso = QWidget()
        self.marco_permiso.setLayout(fila_permiso)
        fila_permiso.setContentsMargins(0, 0, 0, 0)
        self.marco_permiso.hide()
        caja.addWidget(self.marco_permiso)

        marco = QFrame()
        marco.setObjectName("tarjeta")
        dentro = QVBoxLayout(marco)
        dentro.setContentsMargins(16, 12, 16, 12)
        dentro.addWidget(etiqueta("Conectar una computadora", "titulo2"))
        dentro.addWidget(etiqueta("Genera un código y escríbelo en la otra computadora, en «Conectar a la computadora "
                                  "principal». Sirve una sola vez y por 10 minutos.", "ayuda"))
        self.generar = boton("Generar código", "primario", "key-round")
        self.generar.clicked.connect(self._generar)
        self.codigo = etiqueta("", "codigoEmparejar")
        self.codigo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.vence = etiqueta("", "ayuda")
        fila = QHBoxLayout()
        fila.addWidget(self.generar, 0, Qt.AlignmentFlag.AlignVCenter)
        fila.addSpacing(16)
        fila.addWidget(self.codigo)
        fila.addWidget(self.vence, 1)
        dentro.addLayout(fila)
        caja.addWidget(marco)

        caja.addWidget(etiqueta("Computadoras conectadas", "titulo2"))
        self.desvincular = boton("Desvincular…", "peligro", "user-x")
        self.desvincular.clicked.connect(self._desvincular)
        caja.addLayout(barra(self.desvincular))
        self.tabla = tabla(["Computadora", "Conectada desde", "Trabajó por última vez", "Estado"])
        caja.addWidget(self.tabla, 1)
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self._mostrar_codigo)
        self.cargar()

    def _como_se_usa(self, caja: QVBoxLayout, texto: str, cambiar: QWidget) -> None:
        """Lo primero de la pestaña: principal o enlazada, y el botón para cambiarlo."""
        marco = QFrame()
        marco.setObjectName("tarjeta")
        fila = QHBoxLayout(marco)
        fila.setContentsMargins(16, 10, 16, 10)
        fila.addWidget(etiqueta(texto, "titulo2"), 1)
        fila.addWidget(cambiar)
        caja.addWidget(marco)

    def _enlazar(self) -> None:
        if atender.activo() is not None:
            error(self, "Esta computadora está atendiendo a otra. Si de verdad quieres enlazarla a una principal, "
                        "primero quita la marca de «Dejar que otra computadora del club trabaje con estos datos».")
            return
        if not confirmar(self, "¿Enlazar esta computadora a otra principal? Trabajará con los datos de la otra. Los que "
                               "hay aquí no se borran, pero tampoco se juntan con los de allá: dejarán de verse "
                               "mientras esté enlazada.\n\nNo lo hagas en la computadora donde están los datos del "
                               "club."):
            return
        d = DialogoConectar(self)
        if d.exec() and d.vinculo is not None:
            aviso(self, "Listo: esta computadora quedó enlazada. Entra con tu usuario y contraseña de la principal.")
            self.cambio_uso.emit()

    def _de_la_segunda(self, caja: QVBoxLayout, con: ConexionRemota) -> None:
        v = con.vinculo
        self.volver = boton("Usar como principal…", "peligro", "house")
        self.volver.clicked.connect(self._usar_como_principal)
        self._como_se_usa(caja, "Esta computadora está enlazada a la principal.", self.volver)
        caja.addWidget(etiqueta("Esta computadora trabaja con los datos de la computadora principal: lo que se cobra o "
                                "captura aquí se guarda allá.", "ayuda"))
        self.donde = etiqueta("", "")
        self.donde.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        caja.addWidget(self.donde)
        self._mostrar_vinculo()
        direccion = boton("Cambiar la dirección…")
        direccion.clicked.connect(self._cambiar_direccion)
        caja.addLayout(barra(direccion))
        caja.addWidget(etiqueta(f"Huella de la principal: {seguridad.huella_texto(v.huella)}. Si te piden revisarla, "
                                "debe ser igual a la que muestra la principal en esta misma pestaña.", "ayuda"))
        caja.addStretch(1)

    def _mostrar_vinculo(self) -> None:
        assert isinstance(self.con, ConexionRemota)
        v = self.con.vinculo
        self.donde.setText(f"Computadora principal: {v.host}" + (f"    ·    Esta computadora: {v.nombre}" if v.nombre
                                                                  else ""))

    def _cambiar_direccion(self) -> None:
        assert isinstance(self.con, ConexionRemota)
        nueva = pedir_direccion(self, self.con.vinculo.host)
        if nueva:
            try:
                self.con.cambiar_direccion(nueva)
            except ErrorUsuario as e:
                error(self, str(e))
                return
            self._mostrar_vinculo()

    def _usar_como_principal(self) -> None:
        if usar_como_principal(self):
            self.cambio_uso.emit()

    # --- en la principal ---

    def cargar(self) -> None:
        servidor = atender.activo()
        if servidor is None:
            self.estado.setText("Ninguna otra computadora puede entrar ahora.")
        else:
            ips = ", ".join(atender.direcciones()) or "sin red"
            self.estado.setText(f"En la otra computadora escribe el nombre «{atender.nombre_equipo()}» o la "
                                f"dirección {ips}.\nHuella de esta computadora: "
                                f"{seguridad.huella_texto(servidor.huella)}")
        self.generar.setEnabled(servidor is not None)
        self.marco_permiso.setVisible(servidor is not None and not firewall.hay_regla())
        lista = equipos.listar_equipos(self.con)
        self.tabla.setRowCount(len(lista))
        for i, e in enumerate(lista):
            self.tabla.setItem(i, 0, celda(e.nombre, dato=e))
            self.tabla.setItem(i, 1, celda(_cuando(e.creado)))
            self.tabla.setItem(i, 2, celda(_cuando(e.ultimo_uso)))
            self.tabla.setItem(i, 3, celda("Conectada" if e.activo else "Desvinculada",
                                           estado="activo" if e.activo else "inactivo"))
        self.tabla.poner_vacio("Todavía no hay otra computadora conectada.",
                               "Marca la casilla de arriba, genera un código y escríbelo en la otra computadora.")
        ajustar_columnas(self.tabla, estirar=0)
        self._revisar = segun_seleccion(self.tabla, self.desvincular,
                                        cuando=lambda d: isinstance(d, equipos.Equipo) and d.activo)
        self._mostrar_codigo()

    def _dar_permiso(self) -> None:
        if not firewall.pedir_permiso():
            error(self, "Windows no dio el permiso. Vuelve a intentarlo y, en la ventana «¿Permitir cambios?», "
                        "presiona «Sí» (a veces pide la contraseña de un administrador de esta computadora).")
        self.cargar()

    def _permitir(self, activo: bool) -> None:
        try:
            if activo and not firewall.hay_regla() and not firewall.pedir_permiso():
                error(self, "Windows no dio el permiso para que la otra computadora se conecte. Puedes intentarlo "
                            "otra vez con «Dar permiso en Windows…».")
            if activo:
                atender.iniciar(_archivo_de(self.con))
            else:
                atender.detener()
            ajustes.guardar_atender(self.con, self.sesion, activo)
        except OSError as e:
            self.permitir.blockSignals(True)
            self.permitir.setChecked(False)
            self.permitir.blockSignals(False)
            error(self, f"No se pudo abrir la conexión para la otra computadora ({e}). Cierra cualquier otra copia "
                        "de Nido Águila abierta y vuelve a intentarlo.")
        except ErrorUsuario as e:
            error(self, str(e))
        self.cargar()

    def _generar(self) -> None:
        servidor = atender.activo()
        if servidor is None:
            return
        try:
            servidor.nuevo_codigo(self.sesion)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self._mostrar_codigo()

    def _mostrar_codigo(self) -> None:
        servidor = atender.activo()
        vigente = servidor.codigo_vigente() if servidor else None
        expira = servidor.vence_codigo() if servidor else None
        if vigente is None or expira is None:
            habia = self.reloj.isActive()
            self.codigo.setText("")
            self.vence.setText("")
            self.reloj.stop()
            if habia:
                self.cargar()               # el código se usó (aparece la computadora nueva) o se venció
            return
        self.codigo.setText(vigente)
        self.vence.setText(f"Escríbelo en la otra computadora antes de las {expira:%H:%M}.")
        if not self.reloj.isActive():
            self.reloj.start(3_000)

    def _desvincular(self) -> None:
        e = dato_seleccionado(self.tabla)
        if not isinstance(e, equipos.Equipo):
            return
        if confirmar(self, f"¿Desvincular «{e.nombre}»? Dejará de entrar en este momento. Para volver a usarla hará "
                           "falta un código nuevo."):
            try:
                equipos.desvincular(self.con, self.sesion, e.id)
            except ErrorUsuario as ex:
                error(self, str(ex))
            self.cargar()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        if not es_remota(self.con):
            self.cargar()
        super().showEvent(evento)


def _archivo_de(con: sqlite3.Connection) -> Path:
    for fila in con.execute("PRAGMA database_list"):
        if fila["name"] == "main" and fila["file"]:
            return Path(fila["file"])
    raise ErrorUsuario("La base de datos no está guardada en un archivo.")
