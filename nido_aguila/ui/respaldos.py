"""Respaldos (sección «Respaldos» del menú, solo administradores) y actualizaciones del programa."""
from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit,
                               QProgressBar, QProgressDialog, QVBoxLayout, QWidget)

from nido_aguila import __version__
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.tiempo import fecha_corta
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (Formulario, ajustar_columnas, segun_seleccion, aviso, barra, boton, caja_pestana, celda, confirmar,
                                  dato_seleccionado, encabezado, error, etiqueta, tabla)
from nido_aguila.ui.documentos import abrir_archivo


def _tamano(n: int) -> str:
    return f"{n / 1024:,.0f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:,.1f} MB"


def _cuando(r: respaldo.Respaldo) -> str:
    return f"{fecha_corta(r.fecha.date())} {r.fecha:%H:%M}"


def pedir_archivo(padre: QWidget | None) -> Path | None:
    archivo, _ = QFileDialog.getOpenFileName(padre, "Elige el respaldo", "", "Respaldo de Nido Águila (*.db)")
    return Path(archivo) if archivo else None


class DialogoUsb(QDialog):
    """Elegir cuál de las USB conectadas será la de respaldos."""

    def __init__(self, padre: QWidget | None, unidades: list[Path]) -> None:
        super().__init__(padre)
        self.setWindowTitle("USB de respaldos")
        self.setMinimumWidth(460)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(24, 20, 24, 20)
        caja.setSpacing(12)
        caja.addWidget(etiqueta("Elige la USB del club para los respaldos", "titulo2"))
        caja.addWidget(etiqueta("Se crea en ella la carpeta «NidoAguila respaldos». Cada vez que esté conectada "
                                "se copian ahí los respaldos. Guárdala en un lugar seguro: lleva datos "
                                "personales de jugadores y tutores.", "subtitulo"))
        self.unidad = QComboBox()
        for u in unidades:
            self.unidad.addItem(str(u), u)
        caja.addWidget(self.unidad)
        cancelar, usar = boton("Cancelar"), boton("Usar esta USB", "primario")
        cancelar.clicked.connect(self.reject)
        usar.clicked.connect(self.accept)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cancelar)
        fila.addWidget(usar)
        caja.addLayout(fila)

    def elegida(self) -> Path:
        return Path(self.unidad.currentData())


PALABRA_RESTABLECER = "BORRAR"


class DialogoRestablecer(Formulario):
    """Confirmar que se borra todo: hay que escribir una palabra y la contraseña (no basta un clic)."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__(padre, "Restablecer el sistema")
        self.con, self.sesion = con, sesion
        self.previo: respaldo.Respaldo | None = None
        self.setMinimumWidth(520)
        self.formulario.addRow(etiqueta("Se borra todo y el programa queda como recién instalado", "titulo2"))
        self.formulario.addRow(etiqueta(
            "Se quitan los usuarios, jugadores, tutores, cobros, recibos y ajustes, y los folios vuelven a empezar. "
            "Si otra computadora está conectada a esta, habrá que conectarla de nuevo.", "subtitulo"))
        self.formulario.addRow(etiqueta(
            "Antes se guarda un respaldo de cómo está todo ahora. Los respaldos, los documentos escaneados y los "
            "PDF o Excel ya guardados no se borran de esta computadora.", "ayuda"))
        self.palabra, self.clave = QLineEdit(), QLineEdit()
        self.palabra.setPlaceholderText(PALABRA_RESTABLECER)
        self.clave.setEchoMode(QLineEdit.EchoMode.Password)
        self.formulario.addRow(f"Escribe {PALABRA_RESTABLECER}", self.palabra)
        self.formulario.addRow(f"Contraseña de {sesion.usuario}", self.clave)
        self.boton_guardar.setText("Borrar todo y empezar de cero")
        self.boton_guardar.setObjectName("peligro")
        estilo = self.boton_guardar.style()
        estilo.unpolish(self.boton_guardar)      # el estilo ya se había aplicado con el nombre anterior
        estilo.polish(self.boton_guardar)
        self.boton_guardar.setEnabled(False)
        self.palabra.textChanged.connect(self._revisar)
        self.clave.textChanged.connect(self._revisar)

    def _revisar(self) -> None:
        self.boton_guardar.setEnabled(self.palabra.text().strip().upper() == PALABRA_RESTABLECER
                                      and bool(self.clave.text()))

    def guardar(self) -> bool | None:
        if self.palabra.text().strip().upper() != PALABRA_RESTABLECER:
            raise ErrorUsuario(f"Para continuar, escribe {PALABRA_RESTABLECER}.")
        self.previo = respaldo.restablecer(self.con, self.sesion, self.clave.text())
        return None


class PestanaRespaldos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion,
                 al_restaurar: Callable[[], None] | None = None,
                 al_restablecer: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.con, self.sesion, self.al_restaurar = con, sesion, al_restaurar
        self.al_restablecer = al_restablecer
        caja = caja_pestana(self)
        caja.addWidget(etiqueta(
            "El programa se respalda solo al abrirlo (si no hay respaldo del día), cada hora si hubo cambios y al "
            f"cerrarlo; se guardan los últimos {respaldo.CONSERVAR_DIARIOS} días y los últimos "
            f"{respaldo.CONSERVAR_OTROS} de cada hora. Si la USB del club está conectada, todo también "
            "se copia ahí. Además se guarda uno de cada mes, que no se borra: están en «De cada mes».", "ayuda"))
        self.estado_usb = etiqueta("")
        caja.addWidget(self.estado_usb)
        ahora, usb, restaurar = boton("Respaldar ahora", "primario"), boton("Elegir USB…"), boton("Restaurar…", "peligro")
        desde_archivo, abrir = boton("Restaurar desde un archivo…", "peligro"), boton("Abrir carpeta")
        ahora.clicked.connect(self._ahora)
        usb.clicked.connect(self._usb)
        restaurar.clicked.connect(self._restaurar)
        desde_archivo.clicked.connect(self._desde_archivo)
        abrir.clicked.connect(lambda: abrir_archivo(self._carpeta()))
        self.copia = boton("Guardar copia en…")
        self.copia.setToolTip("Guarda el respaldo elegido en otra carpeta de esta computadora o en una memoria")
        self.copia.clicked.connect(self._guardar_copia)
        self.ver = QComboBox()
        self.ver.addItem("Recientes", False)
        self.ver.addItem("De cada mes", True)
        self.ver.currentIndexChanged.connect(self.cargar)
        restaurar.setToolTip("Regresa los datos a como estaban en el respaldo elegido de la lista")
        caja.addLayout(barra(ahora, usb, abrir, restaurar, desde_archivo))
        caja.addLayout(barra(etiqueta("Ver:"), self.ver, self.copia))
        self.tabla = tabla(["Fecha", "Tipo", "Tamaño", "Archivo"])
        self.tabla.doubleClicked.connect(self._restaurar)
        self.tabla.poner_vacio("Todavía no hay respaldos.", "Se crean solos al abrir, cada hora y al cerrar el programa.",
                               "Respaldar ahora", self._ahora, "hard-drive")
        caja.addWidget(self.tabla, 1)
        self._revisar = segun_seleccion(self.tabla, restaurar, self.copia)

        caja.addWidget(etiqueta("Versión del programa", "titulo2"))
        self.version = etiqueta(f"Nido Águila {__version__}. Al abrir, el programa busca en internet si hay "
                                "una versión nueva y la instala antes del inicio de sesión.", "ayuda")
        caja.addWidget(self.version)
        buscar = boton("Buscar actualizaciones")
        buscar.clicked.connect(self._buscar)
        caja.addLayout(barra(buscar))

        caja.addWidget(etiqueta("Empezar desde cero", "titulo2"))
        caja.addWidget(etiqueta("Desinstalar el programa no borra los usuarios ni los datos. Para dejarlo como recién "
                                "instalado, restablécelo aquí; antes se guarda un respaldo.", "ayuda"))
        restablecer = boton("Restablecer el sistema…", "peligro")
        restablecer.clicked.connect(self._restablecer)
        caja.addLayout(barra(restablecer))
        self.cargar()

    def _carpeta(self) -> Path:
        c = respaldo.carpeta_meses(self.con) if self.ver.currentData() else respaldo.carpeta(self.con)
        c.mkdir(parents=True, exist_ok=True)
        return c

    def cargar(self) -> None:
        por_mes = bool(self.ver.currentData())
        lista = respaldo.listar_meses(self.con) if por_mes else respaldo.listar(self.con)
        self.tabla.setRowCount(len(lista))
        for i, r in enumerate(lista):
            self.tabla.setItem(i, 0, celda(_cuando(r), dato=r))
            self.tabla.setItem(i, 1, celda(
                r.mes_texto + (f" · {r.tipo_texto.lower()}" if r.tipo == "antes-de-restablecer" else "") if por_mes
                else r.tipo_texto))
            self.tabla.setItem(i, 2, celda(_tamano(r.tamano), True))
            self.tabla.setItem(i, 3, celda(r.ruta.name))
        ajustar_columnas(self.tabla)
        self._revisar()
        conectada = respaldo.usb_conectada(self.con)
        ultima = respaldo.ultima_copia_usb(self.con)
        if not respaldo.usb_configurada(self.con):
            texto = "USB de respaldos: ninguna todavía. Conecta una USB y pulsa «Elegir USB…»."
        else:
            texto = ("USB de respaldos: conectada en " + str(conectada.parent) if conectada
                     else "USB de respaldos: no está conectada")
            texto += (f" · última copia el {fecha_corta(ultima.date())} a las {ultima:%H:%M}" if ultima
                      else " · todavía sin copias")
        self.estado_usb.setText(texto)

    def _ahora(self) -> None:
        try:
            r = respaldo.respaldar_manual(self.con, self.sesion)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        copiado = " y en la USB" if respaldo.usb_conectada(self.con) else ""
        aviso(self, f"Respaldo hecho ({r.ruta.name}). Quedó en la carpeta de respaldos{copiado}.")

    def _guardar_copia(self) -> None:
        r = dato_seleccionado(self.tabla)
        if not isinstance(r, respaldo.Respaldo):
            return
        lugar = QFileDialog.getExistingDirectory(self, "Elige la carpeta o la memoria")
        if not lugar:
            return
        try:
            destino = respaldo.guardar_copia(self.con, self.sesion, r, Path(lugar))
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, f"Copia guardada en:\n{destino}\n\nLleva datos personales de jugadores y tutores: guárdala en un "
                    "lugar seguro. Los documentos escaneados no van en esta copia; esos solo se copian a la USB del club.")

    def _usb(self) -> None:
        unidades = respaldo.unidades_extraibles()
        if not unidades:
            aviso(self, "No veo ninguna USB conectada. Conéctala, espera unos segundos e inténtalo de nuevo.")
            return
        d = DialogoUsb(self, unidades)
        if not d.exec():
            return
        try:
            destino = respaldo.marcar_usb(self.con, self.sesion, d.elegida())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()
        aviso(self, f"Listo: los respaldos se copiarán en {destino} cada vez que la USB esté conectada.")

    def _restaurar(self) -> None:
        r = dato_seleccionado(self.tabla)
        if not isinstance(r, respaldo.Respaldo):
            aviso(self, "Primero elige un respaldo de la lista.")
            return
        self._restaurar_archivo(r.ruta, f"del {_cuando(r)}")

    def _desde_archivo(self) -> None:
        ruta = pedir_archivo(self)
        if ruta:
            self._restaurar_archivo(ruta, f"«{ruta.name}»")

    def _restaurar_archivo(self, ruta: Path, cual: str) -> None:
        if not confirmar(self, f"¿Regresar todos los datos al respaldo {cual}?\n\nLo que se capturó después de "
                               "ese respaldo deja de verse. Antes se guarda un respaldo de cómo están ahora, por "
                               "si hay que deshacerlo. Después hay que volver a iniciar sesión."):
            return
        try:
            respaldo.restaurar(self.con, self.sesion, ruta)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, "Datos restaurados. Vuelve a iniciar sesión.")
        if self.al_restaurar:
            self.al_restaurar()

    def _restablecer(self) -> None:
        d = DialogoRestablecer(self, self.con, self.sesion)
        if not d.exec() or d.previo is None:
            return
        aviso(self, "Listo: el programa quedó como recién instalado. Ahora crea la cuenta del administrador.\n\n"
                    f"Lo que había quedó en el respaldo {d.previo.ruta.name}. Para recuperarlo, en esa pantalla "
                    "pulsa «¿Ya tenías datos? Restaurar un respaldo» y búscalo en:\n"
                    f"{d.previo.ruta.parent}")
        if self.al_restablecer:
            self.al_restablecer()

    def _buscar(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            novedad = actualizador.buscar()
        except actualizador.ErrorActualizacion as e:
            error(self, str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if novedad is None:
            aviso(self, f"Ya tienes la versión más reciente ({__version__}).")
            return
        ofrecer_actualizacion(self, self.con, novedad)


# --- Actualizaciones -------------------------------------------------------------------------------

class DialogoActualizacion(QDialog):
    def __init__(self, padre: QWidget | None, novedad: actualizador.Novedad) -> None:
        super().__init__(padre)
        self.setWindowTitle("Actualización disponible")
        self.setMinimumWidth(520)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(26, 22, 26, 20)
        caja.setSpacing(12)
        caja.addWidget(etiqueta(f"Hay una versión nueva: {novedad.version}", "titulo2"))
        caja.addWidget(etiqueta(f"Tienes la {__version__}. Antes de instalar se hace un respaldo de los datos; el "
                                "programa se cierra, se actualiza y se vuelve a abrir solo (tarda un minuto).",
                                "subtitulo"))
        if novedad.notas.strip():
            notas = QPlainTextEdit(novedad.notas.strip())
            notas.setReadOnly(True)
            notas.setMaximumHeight(110)
            caja.addWidget(notas)
        despues, instalar = boton("Ahora no"), boton("Instalar ahora", "primario")
        despues.clicked.connect(self.reject)
        instalar.clicked.connect(self.accept)
        instalar.setDefault(True)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(despues)
        fila.addWidget(instalar)
        caja.addLayout(fila)


def instalar_actualizacion(padre: QWidget | None, con: sqlite3.Connection, novedad: actualizador.Novedad) -> bool:
    """Respaldo, descarga con barra de avance, y abre el instalador. True si hay que cerrar el programa."""
    try:
        respaldo.crear(con, "antes-de-actualizar")
    except ErrorUsuario as e:
        error(padre, f"{e}\n\nNo se instaló la actualización.")
        return False
    barra_avance = QProgressDialog("Descargando la actualización…", "Cancelar", 0, 100, padre)
    barra_avance.setWindowTitle("Actualización")
    barra_avance.setWindowModality(Qt.WindowModality.WindowModal)
    barra_avance.setMinimumDuration(0)
    barra_avance.setValue(0)

    class Cancelado(Exception):
        pass

    def avance(llevamos: int, total: int) -> None:
        if total:
            barra_avance.setValue(min(99, llevamos * 100 // total))
        QApplication.processEvents()
        if barra_avance.wasCanceled():
            raise Cancelado

    try:
        ruta = actualizador.descargar(novedad, actualizador.carpeta_descargas(), avance)
        actualizador.instalar(ruta)
    except Cancelado:
        return False
    except actualizador.ErrorActualizacion as e:
        error(padre, str(e))
        return False
    finally:
        barra_avance.close()
    return True


def ofrecer_actualizacion(padre: QWidget | None, con: sqlite3.Connection, novedad: actualizador.Novedad) -> None:
    if DialogoActualizacion(padre, novedad).exec() and instalar_actualizacion(padre, con, novedad):
        app = QApplication.instance()
        if app is not None:
            app.quit()


class BuscadorActualizaciones:
    """Busca y descarga la versión nueva en otro hilo, sin preguntar ni trabar el programa.

    El instalador queda en `actualizador.carpeta_descargas()` y main.py lo instala. `DialogoBuscando`
    consulta `llevamos`, `total` y `terminado` para mostrar el avance."""

    def __init__(self, carpeta: Path | None = None) -> None:
        self.carpeta = carpeta or actualizador.carpeta_descargas()
        self.llevamos = self.total = 0
        self.terminado = False

    def iniciar(self) -> threading.Thread:
        hilo = threading.Thread(target=self.descargar, daemon=True)
        hilo.start()
        return hilo

    def descargar(self) -> Path | None:
        try:
            return actualizador.descargar_si_hay(self.carpeta, avance=self._avance)
        except (actualizador.ErrorActualizacion, OSError):
            return None                             # sin internet o sin espacio: se revisa la próxima vez
        finally:
            self.terminado = True

    def _avance(self, llevamos: int, total: int) -> None:
        self.llevamos, self.total = llevamos, total


ESPERA_BUSQUEDA = 10        # segundos: si para entonces no empezó la descarga, se entra sin esperar más


class DialogoBuscando(QDialog):
    """Al abrir el programa, antes del inicio de sesión: busca la versión nueva y muestra la descarga.

    Se cierra solo. Rechazado = el usuario prefirió entrar; la descarga sigue y se instala al cerrar."""

    def __init__(self, buscador: BuscadorActualizaciones) -> None:
        super().__init__()
        self.buscador = buscador
        self.limite = time.monotonic() + ESPERA_BUSQUEDA
        self.setWindowTitle("Nido Águila")
        self.setFixedWidth(440)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(28, 24, 28, 20)
        caja.setSpacing(12)
        self.titulo = etiqueta("Buscando actualizaciones…", "titulo2")
        self.detalle = etiqueta(f"Tienes la versión {__version__}.", "subtitulo")
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setRange(0, 0)                   # sin medida todavía: solo se mueve
        entrar = boton("Entrar sin esperar")
        entrar.setToolTip("La actualización se instala al cerrar el programa")
        entrar.setAutoDefault(False)
        entrar.clicked.connect(self.reject)
        caja.addWidget(self.titulo)
        caja.addWidget(self.detalle)
        caja.addWidget(self.barra)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(entrar)
        caja.addLayout(fila)
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self.revisar)
        self.reloj.start(100)

    def revisar(self) -> None:
        b = self.buscador
        if b.terminado or (not b.llevamos and time.monotonic() > self.limite):
            self.reloj.stop()
            self.accept()
        elif b.llevamos:
            self.titulo.setText("Descargando la versión nueva…")
            self.detalle.setText("Al terminar se instala y el programa se vuelve a abrir solo.")
            if b.total:
                self.barra.setRange(0, 100)
                self.barra.setValue(min(100, b.llevamos * 100 // b.total))


def buscar_al_abrir() -> bool:
    """Busca y descarga la versión nueva mostrando el avance. False si el usuario prefirió no esperar."""
    buscador = BuscadorActualizaciones()
    buscador.iniciar()
    return bool(DialogoBuscando(buscador).exec())


class PaginaRespaldos(QWidget):
    """Sección «Respaldos» del menú (solo administradores)."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion,
                 al_restaurar: Callable[[], None] | None = None,
                 al_restablecer: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Respaldos", "Copias de los datos en esta computadora y en la USB del club.")
        self.respaldos = PestanaRespaldos(con, sesion, al_restaurar, al_restablecer)
        marco = QFrame()
        marco.setObjectName("tarjeta")
        dentro = QVBoxLayout(marco)
        dentro.setContentsMargins(0, 0, 0, 0)
        dentro.addWidget(self.respaldos)
        caja.addWidget(marco, 1)

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.respaldos.cargar()
        super().showEvent(evento)
