"""Ventana principal: barra lateral con las secciones y el área de trabajo."""
from __future__ import annotations

import sqlite3
from datetime import date

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QMainWindow, QMenu, QPushButton,
                               QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from nido_aguila import __version__
from nido_aguila.paleta import AMARILLO, MARINO, MENU_GRUPO, MENU_TEXTO
from nido_aguila.recursos import ruta
from nido_aguila.red import atender
from nido_aguila.red.cliente import ConexionRemota
from nido_aguila.red.remota import es_remota
from nido_aguila.servicios import ajustes, equipos, respaldo, usuarios
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui import campos
from nido_aguila.ui.ajustes import DialogoClave, PaginaAjustes
from nido_aguila.ui.avisos import PaginaAvisos
from nido_aguila.ui.ayuda import DialogoAyuda
from nido_aguila.ui.busqueda import PaginaBusqueda
from nido_aguila.ui.carga import PaginaCarga
from nido_aguila.ui.cargos import PaginaCargos
from nido_aguila.ui.cobro import PaginaCobro
from nido_aguila.ui.comun import boton, confirmar, conservar_tablas, error, etiqueta, fila_logos, icono
from nido_aguila.ui.expedientes import PaginaDocumentos
from nido_aguila.ui.inicio import PaginaInicio
from nido_aguila.ui.jugadores import PaginaJugadores
from nido_aguila.ui.login import mostrar_codigo
from nido_aguila.ui.red import CADA_MS, VigilaConexion
from nido_aguila.ui.reportes import PaginaReportes
from nido_aguila.ui.respaldos import PaginaRespaldos
from nido_aguila.ui.uniformes import PaginaUniformes
from nido_aguila.ui.utileria import PaginaUtileria


class VentanaPrincipal(QMainWindow):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.cerrar_sesion_pedido = False
        self.cambio_de_uso = False      # pasó de principal a enlazada (o al revés): `main` vuelve a empezar
        club = ajustes.leer_general(con).club_nombre
        self.setWindowTitle(f"{club} — Nido Águila {__version__}")
        self.setWindowIcon(QIcon(ruta("icono.png")))
        self.resize(1180, 760)

        self.paginas = QStackedWidget()
        self.grupo = QButtonGroup(self)
        self.grupo.setExclusive(True)
        self.botones: dict[str, QPushButton] = {}
        self.temas: dict[QWidget, str] = {}          # página → tema de la ayuda (F1)

        lateral = QWidget()
        lateral.setObjectName("barraLateral")
        lateral.setFixedWidth(236)
        menu = QVBoxLayout(lateral)
        menu.setContentsMargins(14, 12, 14, 12)
        menu.setSpacing(1)
        menu.addWidget(fila_logos(ajustes.logos(con), 46, 12))
        nombre = etiqueta(club, "nombreClub")
        nombre.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nombre.setWordWrap(True)
        menu.addWidget(nombre)
        franja = QWidget()
        franja.setObjectName("franjaEscudo")
        franja.setFixedHeight(6)
        menu.addWidget(franja)
        menu.addSpacing(8)
        self.buscador = campos.limitar(QLineEdit(), campos.NOMBRE)
        self.buscador.setObjectName("buscadorGlobal")
        self.buscador.setPlaceholderText("Buscar…  (Ctrl+B)")
        self.buscador.addAction(icono("search", MENU_GRUPO), QLineEdit.ActionPosition.LeadingPosition)
        self.buscador.setClearButtonEnabled(True)
        self.buscador.setToolTip("Nombre, número de jugador, teléfono o folio")
        self.buscador.textChanged.connect(self._buscar)
        self.buscador.returnPressed.connect(lambda: self._buscar(self.buscador.text()))
        menu.addWidget(self.buscador)
        for tecla in ("Ctrl+B", "Ctrl+F"):
            atajo = QShortcut(QKeySequence(tecla), self)
            atajo.activated.connect(self._enfocar_buscador)

        self.inicio = PaginaInicio(con, sesion, self)
        self.cobro = PaginaCobro(con, sesion, self)
        self.jugadores = PaginaJugadores(con, sesion)
        self.documentos = PaginaDocumentos(con, sesion)
        self.cargos = PaginaCargos(con, sesion)
        self.uniformes = PaginaUniformes(con, sesion, self)
        self.utileria = PaginaUtileria(con, sesion)
        self.avisos = PaginaAvisos(con, sesion, self)
        self.reportes = PaginaReportes(con, sesion)
        self.busqueda = PaginaBusqueda(con, sesion, self)
        self._grupo_menu(menu, "Día a día")
        self._seccion(menu, "inicio", "Inicio", self.inicio, "house")
        self._seccion(menu, "cobro", "Cobrar", self.cobro, "hand-coins")
        self._seccion(menu, "jugadores", "Jugadores", self.jugadores, "users")
        self._seccion(menu, "avisos", "Avisos por WhatsApp", self.avisos, "message-circle")
        self._grupo_menu(menu, "Administración")
        self._seccion(menu, "cargos", "Mensualidades", self.cargos, "calendar-check")
        self._seccion(menu, "uniformes", "Uniformes", self.uniformes, "shirt")
        self._seccion(menu, "utileria", "Utilería", self.utileria, "package")
        self._seccion(menu, "documentos", "Documentos", self.documentos, "folder-open")
        self._seccion(menu, "reportes", "Reportes", self.reportes, "chart-column")
        self.paginas.addWidget(self.busqueda)
        self.temas[self.busqueda] = "inicio"
        if sesion.es_admin:                          # carga, respaldos y ajustes: solo administradores
            self._grupo_menu(menu, "Sistema")
            self.carga = PaginaCarga(con, sesion)
            self._seccion(menu, "carga", "Carga masiva", self.carga, "file-spreadsheet")
            if not es_remota(con):                   # en la segunda PC: los respaldos se hacen en la principal
                self.respaldos = PaginaRespaldos(con, sesion, self._despues_de_restaurar,
                                                 self._despues_de_restablecer)
                self._seccion(menu, "respaldos", "Respaldos", self.respaldos, "hard-drive")
            self.ajustes = PaginaAjustes(con, sesion)
            self.ajustes.computadoras.cambio_uso.connect(self._cambiar_de_uso)
            self._seccion(menu, "ajustes", "Ajustes", self.ajustes, "settings")
        menu.addStretch()

        # En la segunda PC: aviso si se pierde la conexión con la principal (en la barra: no mueve la pantalla).
        self.sin_conexion = etiqueta("Sin conexión con la principal", "avisoSinConexion")
        self.sin_conexion.setToolTip("Revisa que la computadora principal esté prendida y con Nido Águila abierto. "
                                     "Nada se guarda hasta que vuelva la conexión.")
        self.sin_conexion.hide()
        menu.addWidget(self.sin_conexion)
        menu.addSpacing(8)
        self.ayuda: DialogoAyuda | None = None
        ayuda = boton("Ayuda de esta pantalla", "botonAyuda")
        ayuda.setIcon(icono("circle-help", AMARILLO))
        ayuda.setIconSize(QSize(18, 18))
        ayuda.setToolTip("Guía paso a paso de la pantalla en la que estás (F1)")
        ayuda.clicked.connect(lambda: self.mostrar_ayuda())
        menu.addWidget(ayuda)
        menu.addSpacing(8)
        menu.addWidget(self._bloque_usuario())
        QShortcut(QKeySequence("F1"), self).activated.connect(lambda: self.mostrar_ayuda())

        centro = QWidget()
        fila = QHBoxLayout(centro)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        fila.addWidget(lateral)
        fila.addWidget(self.paginas, 1)
        self.setCentralWidget(centro)
        self.ir("inicio")
        # Si conectan la USB del club con el programa abierto, se le copian los respaldos que falten.
        self.reloj_usb = QTimer(self)
        self.reloj_usb.timeout.connect(self._copiar_a_usb)
        if not es_remota(con):
            self.reloj_usb.start(2 * 60 * 1000)
        # Respaldo de cada hora: se revisa cada 5 minutos si ya toca.
        self._falla_respaldo_avisada = False
        self.reloj_respaldo = QTimer(self)
        self.reloj_respaldo.timeout.connect(self._respaldo_cada_hora)
        if not es_remota(con):
            self.reloj_respaldo.start(5 * 60 * 1000)
        # Lo que cambia en la otra computadora se ve aquí solo, en un par de segundos.
        self._marca = ""
        self._falta_al_dia = False
        self.reloj_cambios = QTimer(self)
        self.reloj_cambios.timeout.connect(self._revisar_cambios)
        if not es_remota(con):
            self.reloj_cambios.start(CADA_MS)
        self.vigila: VigilaConexion | None = None
        self._sesion_perdida_avisada = False
        if isinstance(con, ConexionRemota):
            con.al_perder_sesion = self._sesion_perdida
            self.vigila = VigilaConexion(con, self)
            self.vigila.cambio.connect(lambda hay: self.sin_conexion.setVisible(not hay))
            self.vigila.marca.connect(self._cambio_marca)
            self.vigila.iniciar()

    def _grupo_menu(self, menu: QVBoxLayout, texto: str) -> None:
        if self.botones:
            menu.addSpacing(6)
        menu.addWidget(etiqueta(texto.upper(), "grupoMenu"))

    def _bloque_usuario(self) -> QWidget:
        """Quién tiene la sesión abierta, con «Mi cuenta» y «Cerrar sesión» a la mano."""
        bloque = QFrame()
        bloque.setObjectName("bloqueUsuario")
        fila = QHBoxLayout(bloque)
        fila.setContentsMargins(10, 8, 4, 8)
        fila.setSpacing(8)
        iniciales = "".join(p[0] for p in self.sesion.nombre.split()[:2]).upper() or "?"
        avatar = etiqueta(iniciales, "avatar")
        avatar.setWordWrap(False)
        avatar.setFixedSize(34, 34)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        self.nombre_usuario = etiqueta(self.sesion.nombre, "usuarioNombre")
        self.rol_usuario = etiqueta(usuarios.ROLES[self.sesion.rol], "usuarioRol")
        for e in (self.nombre_usuario, self.rol_usuario):    # una línea; si no cabe, termina en «…»
            e.setWordWrap(False)
            e.setToolTip(self.sesion.nombre)
            e.setMinimumWidth(10)
            e.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        textos.addWidget(self.nombre_usuario)
        textos.addWidget(self.rol_usuario)
        cuenta = QToolButton()
        cuenta.setObjectName("botonCuenta")
        cuenta.setIcon(icono("key-round", MENU_TEXTO))
        cuenta.setToolTip("Mi cuenta: cambiar mi contraseña o crear un código de recuperación")
        cuenta.setAccessibleName("Mi cuenta")
        cuenta.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cuenta.setCursor(Qt.CursorShape.PointingHandCursor)
        opciones = QMenu(cuenta)
        opciones.addAction("Cambiar mi contraseña", self._mi_clave)
        opciones.addAction("Código de recuperación nuevo", self._codigo)
        cuenta.setMenu(opciones)
        self.boton_cuenta = cuenta
        salir = QToolButton()
        salir.setObjectName("botonCuenta")
        salir.setIcon(icono("log-out", MENU_TEXTO))
        salir.setToolTip("Cerrar sesión")
        salir.setAccessibleName("Cerrar sesión")
        salir.setCursor(Qt.CursorShape.PointingHandCursor)
        salir.clicked.connect(self._cerrar_sesion)
        fila.addWidget(avatar)
        fila.addLayout(textos, 1)
        fila.addWidget(cuenta)
        fila.addWidget(salir)
        return bloque

    def _seccion(self, menu: QVBoxLayout, clave: str, texto: str, pagina: QWidget, nombre_icono: str) -> None:
        b = boton(texto)
        b.setIcon(icono(nombre_icono, MENU_TEXTO, MARINO))
        b.setIconSize(QSize(18, 18))
        b.setCheckable(True)
        indice = self.paginas.addWidget(pagina)
        b.clicked.connect(lambda: self.paginas.setCurrentIndex(indice))
        self.grupo.addButton(b)
        self.botones[clave] = b
        self.temas[pagina] = clave
        menu.addWidget(b)

    def ir(self, clave: str) -> None:
        self.botones[clave].click()

    # --- Buscador y saltos entre pantallas (los usan el inicio y el buscador) ---

    def _enfocar_buscador(self) -> None:
        self.buscador.setFocus()
        self.buscador.selectAll()

    def _buscar(self, texto: str) -> None:
        if not texto.strip():
            return
        self.busqueda.buscar(texto)
        if self.paginas.currentWidget() is not self.busqueda:
            self.grupo.setExclusive(False)        # ningún botón del menú queda marcado
            for b in self.grupo.buttons():
                b.setChecked(False)
            self.grupo.setExclusive(True)
            self.paginas.setCurrentWidget(self.busqueda)

    def cobrar_a(self, tutor_id: int) -> None:
        self.ir("cobro")
        self.cobro.pestanas.setCurrentWidget(self.cobro.cobrar)
        selector = self.cobro.cobrar.tutor
        selector.setCurrentIndex(selector.findData(tutor_id))

    def estado_de_cuenta(self, tutor_id: int) -> None:
        self.ir("cargos")
        self.cargos.pestanas.setCurrentWidget(self.cargos.cuenta)
        selector = self.cargos.cuenta.tutor
        selector.setCurrentIndex(selector.findData(tutor_id))

    def ver_jugador(self, texto: str) -> None:
        self.ir("jugadores")
        pestana = self.jugadores.jugadores
        self.jugadores.pestanas.setCurrentWidget(pestana)
        pestana.estado.setCurrentIndex(pestana.estado.findData(None))
        pestana.buscar.setText(texto)

    def avisar_a(self, tutor_id: int) -> None:
        self.ir("avisos")
        self.avisos.avisar_a(tutor_id)

    def ver_cumpleanos(self) -> None:
        self.ir("avisos")
        self.avisos.pestanas.setCurrentWidget(self.avisos.cumpleanos)

    def ver_bajas(self) -> None:
        self.ir("jugadores")
        pestana = self.jugadores.jugadores
        self.jugadores.pestanas.setCurrentWidget(pestana)
        pestana.buscar.clear()
        pestana.categoria.setCurrentIndex(0)
        pestana.estado.setCurrentIndex(pestana.estado.findData("baja"))

    def ver_activos(self) -> None:
        self.ir("jugadores")
        pestana = self.jugadores.jugadores
        self.jugadores.pestanas.setCurrentWidget(pestana)
        pestana.buscar.clear()
        pestana.categoria.setCurrentIndex(0)
        pestana.estado.setCurrentIndex(pestana.estado.findData("activo"))

    def nuevo_jugador(self) -> None:
        self.ver_activos()
        self.jugadores.jugadores.inscribir()

    def ver_reporte(self, clave: str, desde: date, hasta: date) -> None:
        self.ir("reportes")
        self.reportes.abrir(clave, desde, hasta)

    def ver_recibos(self) -> None:
        self.ir("cobro")
        self.cobro.pestanas.setCurrentWidget(self.cobro.recibos)

    def ver_cobranza(self, tipo: str) -> None:
        self.ir("avisos")
        self.avisos.mostrar(tipo)

    # --- Ayuda ---

    def mostrar_ayuda(self, clave: str | None = None) -> None:
        """Abre la guía (sin bloquear el programa) en el tema indicado o en el de la pantalla actual."""
        if clave is None:
            actual = self.paginas.currentWidget()
            clave = self.temas.get(actual, "problemas") if actual is not None else "problemas"
        if self.ayuda is None:
            self.ayuda = DialogoAyuda(self)
        self.ayuda.ir(clave)
        self.ayuda.show()
        self.ayuda.raise_()
        self.ayuda.activateWindow()

    def _mi_clave(self) -> None:
        DialogoClave(self, self.con, self.sesion, self.sesion.id, self.sesion.nombre).exec()

    def _codigo(self) -> None:
        if confirmar(self, "¿Crear un código de recuperación nuevo? El que tenías deja de servir."):
            mostrar_codigo(self, usuarios.generar_codigo_recuperacion(self.con, self.sesion),
                           "Tu código de recuperación nuevo")

    def _despues_de_restaurar(self) -> None:
        """Los datos cambiaron por completo (otros usuarios, otros cobros): se vuelve al login, aquí y en la otra
        computadora."""
        servidor = atender.activo()
        if servidor is not None:
            servidor.cerrar_sesiones()
        self.cerrar_sesion_pedido = True
        self.close()

    def _despues_de_restablecer(self) -> None:
        """Sistema como recién instalado: ya no atiende a otra computadora y se vuelve a crear el administrador."""
        atender.detener()
        self._despues_de_restaurar()

    def _sesion_perdida(self) -> None:
        """En la segunda PC: la principal ya no reconoce la sesión (se reinició, venció o desvincularon esta PC).
        El mensaje lo muestra la pantalla que lo pidió; aquí solo se regresa a la entrada."""
        if not self._sesion_perdida_avisada:
            self._sesion_perdida_avisada = True
            QTimer.singleShot(0, self._cerrar_por_sesion)

    def _cerrar_por_sesion(self) -> None:
        self.cerrar_sesion_pedido = True
        self.close()

    def _cambiar_de_uso(self) -> None:
        self.cambio_de_uso = True
        self.close()

    def _revisar_cambios(self) -> None:
        """En la principal, mientras atiende a otra computadora: ¿guardó algo?"""
        if atender.activo() is None:
            return
        try:
            marca = equipos.marca_cambios(self.con)
        except sqlite3.Error:
            return                          # base ocupada: se revisa en la siguiente vuelta
        self._cambio_marca(marca)

    def _cambio_marca(self, marca: str) -> None:
        if marca != self._marca:
            self._marca, self._falta_al_dia = marca, True
        # Con un diálogo o una lista abiertos se espera: no se cambia nada debajo de lo que se está haciendo.
        if (not self._falta_al_dia or not self.isVisible() or QApplication.activeModalWidget() is not None
                or QApplication.activePopupWidget() is not None):
            return
        self._falta_al_dia = False
        pagina = self.paginas.currentWidget()
        al_dia = getattr(pagina, "al_dia", None)
        if pagina is None or al_dia is None:
            return
        try:
            with conservar_tablas(pagina):
                al_dia()
        except ErrorUsuario:
            self._falta_al_dia = True       # sin conexión: se intenta cuando vuelva

    def _copiar_a_usb(self) -> None:
        respaldo.copiar_a_usb(self.con)

    def _respaldo_cada_hora(self) -> None:
        try:
            respaldo.cada_hora(self.con)
        except (ErrorUsuario, sqlite3.Error) as e:
            if not self._falla_respaldo_avisada:        # una sola vez: se sigue intentando sin interrumpir
                self._falla_respaldo_avisada = True
                error(self, f"{e}\n\nRevisa el espacio en disco. Tus datos no se tocaron.")

    def _cerrar_sesion(self) -> None:
        self.cerrar_sesion_pedido = True
        self.close()
