"""Inicio: acciones rápidas, pendientes por urgencia, indicadores, adeudos, avance por categoría y certificados."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QProgressBar,
                               QScrollArea, QStackedWidget, QTableWidget, QVBoxLayout, QWidget)

from nido_aguila.paleta import AZUL_OSCURO, NARANJA, ROJO, SUAVE, VERDE
from nido_aguila.red.remota import es_remota
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import avisos, comunicados, ficha_medica, inventario, respaldo, resumen
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.jugadores import buscar_jugadores, telefono_texto
from nido_aguila.servicios.texto import cuenta, lista_con_mas, plural
from nido_aguila.servicios.tiempo import MESES, fecha_corta, hoy
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.avisos import DialogoAviso
from nido_aguila.ui.comun import (Navegador, Tabla, alinear_encabezados, aviso, boton, celda, dato_seleccionado,
                                  etiqueta, etiqueta_icono, pixmap_icono, tabla)

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
FILA = 34
MAX_FILAS = 6           # las listas del inicio muestran hasta 6 renglones; el resto, con la barra


def _tarjeta(nombre: str = "tarjeta") -> tuple[QFrame, QVBoxLayout]:
    t = QFrame()
    t.setObjectName(nombre)
    caja = QVBoxLayout(t)
    caja.setContentsMargins(18, 14, 18, 16)
    caja.setSpacing(10)
    return t, caja


# --- Pendientes ------------------------------------------------------------------------------------

URGENCIAS = {"alta": ("Urgente", "urgenciaAlta", ROJO, "circle-alert"),
             "media": ("Importante", "urgenciaMedia", NARANJA, "triangle-alert"),
             "baja": ("Para saber", "urgenciaBaja", AZUL_OSCURO, "info")}
_ORDEN_URGENCIA = {"alta": 0, "media": 1, "baja": 2}


class Pendiente(QFrame):
    """Un renglón de «Pendientes»: urgencia (color y palabra), qué pasa y el botón para resolverlo."""

    def __init__(self, orden: int, accion: str, al_pulsar: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("pendiente")
        self.orden = orden
        self.urgencia = "media"
        fila = QHBoxLayout(self)
        fila.setContentsMargins(4, 8, 0, 8)
        fila.setSpacing(12)
        self.icono = QLabel()
        self.icono.setFixedSize(20, 20)
        self.chip = etiqueta("", "urgenciaMedia")
        self.chip.setWordWrap(False)
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip.setFixedWidth(92)
        self.texto = etiqueta("")
        self.boton = boton(accion)
        self.boton.clicked.connect(al_pulsar)
        fila.addWidget(self.icono, 0, Qt.AlignmentFlag.AlignVCenter)
        fila.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        fila.addWidget(self.texto, 1)
        fila.addWidget(self.boton, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hide()                       # hasta que haya algo que decir

    def poner(self, texto: str, urgencia: str) -> None:
        palabra, nombre, color, icono = URGENCIAS[urgencia]
        self.urgencia = urgencia
        self.texto.setText(texto)
        self.chip.setText(palabra)
        self.chip.setObjectName(nombre)
        self.chip.style().unpolish(self.chip)
        self.chip.style().polish(self.chip)
        self.icono.setPixmap(pixmap_icono(icono, color, 20))
        self.setVisible(bool(texto))


# --- Indicadores -----------------------------------------------------------------------------------

class Cifra(QFrame):
    """Indicador: título, número grande y detalle. Si tiene destino, un clic abre su detalle ya filtrado."""

    def __init__(self, titulo: str, icono: str) -> None:
        super().__init__()
        self.setObjectName("indicador")
        self.al_pulsar: Callable[[], None] | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(16, 12, 16, 14)
        caja.setSpacing(2)
        arriba = QHBoxLayout()
        arriba.setSpacing(6)
        arriba.addWidget(etiqueta_icono(icono, SUAVE, 16))
        self.titulo = etiqueta(titulo, "indicadorTitulo")
        self.titulo.setWordWrap(False)
        arriba.addWidget(self.titulo, 1)
        caja.addLayout(arriba)
        self.valor = etiqueta("", "cifra")
        self.valor.setWordWrap(False)
        self.detalle = etiqueta("", "ayuda")
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.hide()
        for w in (self.valor, self.detalle, self.barra):
            caja.addWidget(w)
        caja.addStretch()
        self.flecha = etiqueta("Ver detalle", "indicadorVer")
        self.flecha.setWordWrap(False)
        self.flecha.hide()
        caja.addWidget(self.flecha)

    def destino(self, ayuda: str, al_pulsar: Callable[[], None] | None) -> None:
        self.al_pulsar = al_pulsar
        self.flecha.setVisible(al_pulsar is not None)
        self.setToolTip(ayuda if al_pulsar else "")
        self.setCursor(Qt.CursorShape.PointingHandCursor if al_pulsar else Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if al_pulsar else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(f"{self.titulo.text()}: {ayuda}")

    def poner(self, valor: str, detalle: str = "", rojo: bool = False, avance: int | None = None,
              aviso_detalle: bool = False) -> None:
        self.valor.setText(valor)
        self.valor.setObjectName("cifraRoja" if rojo else "cifra")
        self.detalle.setObjectName("detalleAviso" if aviso_detalle else "ayuda")
        for w in (self.valor, self.detalle):
            w.style().unpolish(w)
            w.style().polish(w)
        self.detalle.setText(detalle)
        self.barra.setVisible(avance is not None)
        self.barra.setValue(avance or 0)

    def mouseReleaseEvent(self, evento: QMouseEvent) -> None:  # noqa: N802 (nombre de Qt)
        if self.al_pulsar is not None and evento.button() == Qt.MouseButton.LeftButton:
            self.al_pulsar()
        super().mouseReleaseEvent(evento)

    def keyPressEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        if self.al_pulsar is not None and evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.al_pulsar()
            return
        super().keyPressEvent(evento)


def _barra_avance(porcentaje: int) -> QWidget:
    w = QWidget()
    fila = QHBoxLayout(w)
    fila.setContentsMargins(8, 0, 8, 0)
    barra = QProgressBar()
    barra.setTextVisible(False)
    barra.setValue(porcentaje)
    fila.addWidget(barra, 1)
    texto = etiqueta(f"{porcentaje}%", "contador")
    texto.setWordWrap(False)
    texto.setFixedWidth(40)
    texto.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    fila.addWidget(texto)
    return w


# --- Listas compactas --------------------------------------------------------------------------------

def _tabla_panel(columnas: list[str], estirar: tuple[int, ...] = (0,)) -> Tabla:
    """Tabla del inicio: alta según sus renglones (hasta MAX_FILAS) y, vacía, solo su mensaje."""
    t = tabla(columnas)
    t.verticalHeader().setDefaultSectionSize(FILA)
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    encabezado = t.horizontalHeader()
    encabezado.setStretchLastSection(False)
    for col in estirar:
        encabezado.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
    t.setProperty("estirar", list(estirar))
    return t


def _ajustar(t: QTableWidget) -> None:
    """Columnas fijas a su contenido; la tabla, tan alta como sus renglones; vacía, sin encabezado."""
    estirar = t.property("estirar") or []
    alinear_encabezados(t)
    for col in range(t.columnCount()):
        if col not in estirar:
            t.resizeColumnToContents(col)
            t.setColumnWidth(col, t.columnWidth(col) + 12)
    filas = t.rowCount()
    t.horizontalHeader().setVisible(filas > 0)
    if filas == 0:
        alto = t.vacio.sizeHint().height() + 4 if isinstance(t, Tabla) else 60
    else:
        visibles = filas if t.property("todas") else min(filas, MAX_FILAS)
        alto = t.horizontalHeader().sizeHint().height() + FILA * visibles + 4
    t.setFixedHeight(alto)


class PaginaInicio(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        self.setObjectName("pagina")
        # Si se queda abierto, se pone al día solo: la otra computadora pudo cobrar mientras tanto.
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self._al_dia)
        self.reloj.start(2 * 60 * 1000)
        externa = QVBoxLayout(self)
        externa.setContentsMargins(0, 0, 0, 0)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QFrame.Shape.NoFrame)
        contenido = QWidget()
        contenido.setObjectName("pagina")
        desplazable.setWidget(contenido)
        externa.addWidget(desplazable)
        caja = QVBoxLayout(contenido)
        caja.setContentsMargins(28, 22, 28, 28)
        caja.setSpacing(16)

        # 1. Saludo y acciones rápidas
        fila = QHBoxLayout()
        fila.setSpacing(8)
        saludo = QVBoxLayout()
        saludo.setSpacing(0)
        saludo.addWidget(etiqueta(f"Hola, {sesion.nombre.split()[0]}", "titulo"))
        self.fecha = etiqueta("", "subtitulo")
        self.fecha.setWordWrap(False)
        saludo.addWidget(self.fecha)
        fila.addLayout(saludo, 1)
        nuevo = boton("Nuevo jugador", "", "user-plus")
        nuevo.clicked.connect(lambda: self.nav.nuevo_jugador())
        enviar = boton("Enviar avisos", "", "send")
        enviar.setToolTip("Recordatorios y avisos de adeudo por WhatsApp")
        enviar.clicked.connect(lambda: self.nav.ir("avisos"))
        cobrar = boton("Cobrar", "primario", "hand-coins")
        cobrar.setToolTip("Cobrarle a una familia y entregar su recibo")
        cobrar.clicked.connect(lambda: self.nav.ir("cobro"))
        for b in (nuevo, enviar, cobrar):
            fila.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        caja.addLayout(fila)

        # 2. Pendientes, del más urgente al menos
        self.panel_pendientes, panel = _tarjeta("pendientes")
        panel.setSpacing(0)
        self.titulo_pendientes = etiqueta("Pendientes", "titulo2")
        self.titulo_pendientes.setContentsMargins(0, 0, 0, 4)
        panel.addWidget(self.titulo_pendientes)
        self.lista_pendientes = QVBoxLayout()
        self.lista_pendientes.setSpacing(0)
        panel.addLayout(self.lista_pendientes)
        self.filas_pendientes: list[Pendiente] = []

        def pendiente(accion: str, al_pulsar: Callable[[], None]) -> Pendiente:
            p = Pendiente(len(self.filas_pendientes), accion, al_pulsar)
            self.lista_pendientes.addWidget(p)
            self.filas_pendientes.append(p)
            return p

        self.aviso = pendiente("Generar mensualidades", lambda: self.nav.ir("cargos"))
        self.aviso_texto, self.generar = self.aviso.texto, self.aviso.boton
        self.aviso_certificados = pendiente("Ver certificados", self._ver_certificados)
        self.aviso_bajas = pendiente("Ver bajas", lambda: self.nav.ver_bajas())
        self.aviso_bajas_texto = self.aviso_bajas.texto
        self.aviso_respaldo = pendiente("Ir a respaldos", lambda: self.nav.ir("respaldos"))
        self.aviso_respaldo_texto = self.aviso_respaldo.texto
        self.aviso_utileria = pendiente("Ver utilería", lambda: self.nav.ir("utileria"))
        self.aviso_utileria_texto = self.aviso_utileria.texto
        self.aviso_cumple = pendiente("Ver cumpleaños", lambda: self.nav.ver_cumpleanos())
        self.aviso_cumple_texto = self.aviso_cumple.texto
        caja.addWidget(self.panel_pendientes)

        # 3. Indicadores: cada uno abre su detalle
        cifras = QHBoxLayout()
        cifras.setSpacing(12)
        self.hoy, self.mes = Cifra("Cobrado hoy", "banknote"), Cifra("Cobrado del mes", "wallet")
        self.pendiente, self.vencido = Cifra("Por cobrar del mes", "clock"), Cifra("Vencido", "circle-alert")
        self.activos = Cifra("Jugadores activos", "users")
        self.hoy.destino("Abre el corte de caja de hoy",
                         lambda: self.nav.ver_reporte("corte", hoy(), hoy()))
        if sesion.es_admin:
            self.mes.destino("Abre el reporte de ingresos del mes",
                             lambda: self.nav.ver_reporte("ingresos", hoy().replace(day=1), hoy()))
        else:
            self.mes.destino("Abre la lista de recibos", lambda: self.nav.ver_recibos())
        self.pendiente.destino("Abre los recordatorios de pago por WhatsApp",
                               lambda: self.nav.ver_cobranza("recordatorio"))
        self.vencido.destino("Abre los avisos de adeudo por WhatsApp", lambda: self.nav.ver_cobranza("adeudo"))
        self.activos.destino("Abre la lista de jugadores activos", lambda: self.nav.ver_activos())
        for c in (self.hoy, self.mes, self.pendiente, self.vencido, self.activos):
            cifras.addWidget(c, 1)
        caja.addLayout(cifras)

        rejilla = QGridLayout()
        rejilla.setSpacing(12)
        # 4. Adeudos: un solo panel con dos vistas
        t, panel = _tarjeta()
        encabezado = QHBoxLayout()
        encabezado.setSpacing(8)
        self.titulo_adeudos = etiqueta("Adeudos", "titulo2")
        encabezado.addWidget(self.titulo_adeudos, 1)
        self.whatsapp = boton("WhatsApp", "", "message-circle")
        self.whatsapp.setToolTip("Abre el aviso con el mensaje listo para la familia elegida")
        self.whatsapp.clicked.connect(lambda: self._whatsapp(self._tabla_adeudos(), self._tipo_adeudos()))
        self.cobrar_familia = boton("Cobrar", "", "hand-coins")
        self.cobrar_familia.setToolTip("Cobrarle a la familia elegida (también con doble clic)")
        self.cobrar_familia.clicked.connect(lambda: self._cobrar(self._tabla_adeudos()))
        encabezado.addWidget(self.whatsapp)
        encabezado.addWidget(self.cobrar_familia)
        panel.addLayout(encabezado)
        vistas = QHBoxLayout()
        vistas.setSpacing(6)
        self.ver_vencidos, self.ver_proximos = boton("Vencidos", "opcion"), boton("Próximos a vencer", "opcion")
        grupo = QButtonGroup(self)
        for b in (self.ver_vencidos, self.ver_proximos):
            b.setCheckable(True)
            grupo.addButton(b)
            vistas.addWidget(b)
        vistas.addStretch()
        panel.addLayout(vistas)
        self.ver_vencidos.setChecked(True)
        self.vistas_adeudos = QStackedWidget()
        self.adeudos = _tabla_panel(["Tutor", "Hijos", "Teléfono", "Debe", "Desde"], estirar=(0, 1))
        self.adeudos.doubleClicked.connect(lambda _i: self._cobrar(self.adeudos))
        self.adeudos.poner_vacio("Nadie tiene pagos vencidos.", icono_="circle-check", color=VERDE)
        self.proximos = _tabla_panel(["Tutor", "Hijos", "Teléfono", "Por pagar", "Vence"], estirar=(0, 1))
        self.proximos.doubleClicked.connect(lambda _i: self._cobrar(self.proximos))
        self.vistas_adeudos.addWidget(self.adeudos)
        self.vistas_adeudos.addWidget(self.proximos)
        self.ver_vencidos.toggled.connect(self._cambio_vista)
        panel.addWidget(self.vistas_adeudos)
        panel.addStretch()
        rejilla.addWidget(t, 0, 0, 1, 2)
        # 5. Avance de mensualidades por categoría
        t, panel = _tarjeta()
        self.titulo_avance = etiqueta("", "titulo2")
        panel.addWidget(self.titulo_avance)
        self.avance = _tabla_panel(["Categoría", "Pagados", "Cobrado", "Avance"], estirar=(3,))
        self.avance.setProperty("todas", True)          # todas las categorías a la vista, sin barra
        panel.addWidget(self.avance)
        panel.addStretch()
        avance_panel = t
        # 6. Certificados médicos: solo administradores (es información de la ficha médica)
        self.certificados: Tabla | None = None
        self.titulo_certificados = etiqueta("Certificados médicos", "titulo2")
        self.resumen_certificados = etiqueta("", "contador")
        if sesion.es_admin:
            t, panel = _tarjeta()
            encabezado = QHBoxLayout()
            titulos = QVBoxLayout()
            titulos.setSpacing(0)
            titulos.addWidget(self.titulo_certificados)
            titulos.addWidget(self.resumen_certificados)
            encabezado.addLayout(titulos, 1)
            ver = boton("Ver en Jugadores")
            ver.clicked.connect(self._ver_certificados)
            encabezado.addWidget(ver)
            panel.addLayout(encabezado)
            self.certificados = _tabla_panel(["Jugador", "Categoría", "Certificado"])
            self.certificados.poner_vacio("Todos los jugadores activos tienen su certificado vigente.",
                                          icono_="circle-check", color=VERDE)
            panel.addWidget(self.certificados)
            panel.addStretch()
            rejilla.addWidget(avance_panel, 1, 0)
            rejilla.addWidget(t, 1, 1)
        else:
            rejilla.addWidget(avance_panel, 1, 0, 1, 2)
        rejilla.setColumnStretch(0, 1)
        rejilla.setColumnStretch(1, 1)
        caja.addLayout(rejilla)
        caja.addStretch()
        self.cargar()

    # --- Carga ---------------------------------------------------------------------------------

    def _al_dia(self) -> None:
        if self.isVisible():
            try:
                self.cargar()
            except ErrorUsuario:
                pass                    # sin conexión con la principal: lo dice la barra lateral

    def al_dia(self) -> None:
        self.cargar()

    def cargar(self) -> None:
        al = hoy()
        cg.aplicar_recargos(self.con, self.sesion, al)       # antes de sumar: ya cuentan en lo vencido
        mes = MESES[al.month - 1]
        self.fecha.setText(f"{DIAS[al.weekday()].capitalize()} {al.day} de {mes} de {al.year}")
        t = resumen.tarjetas(self.con, al)
        sin_precio = cg.falta_mensualidad(self.con)
        self.generar.setVisible(not sin_precio)
        if sin_precio:
            self.aviso.poner(cg.SIN_MENSUALIDAD + " Hasta entonces no se pueden generar.", "alta")
        elif t.faltan_generar:
            self.aviso.poner(f"{plural(t.faltan_generar, 'Falta', 'Faltan')} {cuenta(t.faltan_generar, 'mensualidad')} "
                             f"de {mes} por generar: "
                             "hasta generarlas no aparecen en los adeudos ni se pueden cobrar.", "alta")
        else:
            self.aviso.poner("", "alta")
        texto_respaldo = respaldo.aviso_usb(self.con, al) if self.sesion.es_admin and not es_remota(self.con) else ""
        self.aviso_respaldo.poner(texto_respaldo, "media")
        self._cumpleanos(al)
        bajas = resumen.bajas_con_adeudo(self.con)
        n = len(bajas)
        self.aviso_bajas.poner(
            f"{cuenta(n, 'jugador dado de baja', 'jugadores dados de baja')} todavía {plural(n, 'debe', 'deben')} "
            f"{formato(sum(b.saldo for b in bajas))}: "
            + ", ".join(f"{b.jugador} ({formato(b.saldo)})" for b in bajas[:3]) + (" y más" if n > 3 else "")
            if bajas else "", "media")
        bajos = inventario.bajo_minimo(self.con)
        self.aviso_utileria.poner("Utilería por debajo del mínimo: " + ", ".join(
            f"{a.nombre} (hay {a.existencia} de {a.minimo})" for a in bajos[:4]) + (" y más" if len(bajos) > 4 else "")
            if bajos else "", "baja")

        recibos = lambda n: cuenta(n, "recibo")  # noqa: E731
        self.hoy.poner(formato(t.cobrado_hoy), recibos(t.recibos_hoy))
        self.mes.poner(formato(t.cobrado_mes), recibos(t.recibos_mes))
        if sin_precio or t.faltan_generar:
            faltan = ("Falta poner el precio de la mensualidad" if sin_precio else
                      f"Sin contar {cuenta(t.faltan_generar, 'mensualidad')} por generar")
            self.pendiente.poner(formato(t.pendiente_mes), faltan, avance=t.avance_mes if t.esperado_mes else None,
                                 aviso_detalle=True)
        else:
            self.pendiente.poner(formato(t.pendiente_mes),
                                 f"{t.avance_mes}% cobrado de {formato(t.esperado_mes)}" if t.esperado_mes
                                 else "No hay cargos que venzan este mes",
                                 avance=t.avance_mes if t.esperado_mes else None)
        self.vencido.poner(formato(t.vencido), cuenta(t.familias_vencidas, "familia") if t.vencido
                           else "Nadie tiene pagos vencidos", rojo=t.vencido > 0)
        self.activos.poner(str(t.jugadores_activos), plural(t.jugadores_activos, "inscrito"))

        self.titulo_avance.setText(f"Mensualidades de {mes} por categoría")
        avance = resumen.avance_por_categoria(self.con, cg.periodo_de(al))
        self.avance.setRowCount(len(avance))
        for i, a in enumerate(avance):
            self.avance.setItem(i, 0, celda(a.categoria))
            self.avance.setItem(i, 1, celda(f"{a.pagados} de {a.jugadores}", orden=a.pagados,
                                            ayuda="Jugadores que ya pagaron completa la mensualidad"))
            self.avance.setItem(i, 2, celda(f"{formato(a.abonado)} de {formato(a.neto)}", orden=a.abonado))
            self.avance.setItem(i, 3, celda("", orden=a.avance))
            self.avance.setCellWidget(i, 3, _barra_avance(a.avance))
        if t.jugadores_activos == 0:
            self.avance.poner_vacio("Todavía no hay jugadores inscritos.", "Inscríbelos en «Jugadores».",
                                    "Nuevo jugador", lambda: self.nav.nuevo_jugador(), "users")
        elif sin_precio or t.faltan_generar:
            self.avance.poner_vacio(f"Las mensualidades de {mes} todavía no se generan.", "",
                                    "Generar mensualidades", lambda: self.nav.ir("cargos"), "calendar-plus",
                                    NARANJA)
        else:
            self.avance.poner_vacio(f"No hay mensualidades de {mes}.")
        _ajustar(self.avance)

        self._familias(self.adeudos, resumen.adeudos_vencidos(self.con, al), ROJO)
        self._familias(self.proximos, resumen.proximos_vencimientos(self.con, al), NARANJA)
        dias = leer_general(self.con).dias_aviso
        cuando = "hoy o mañana" if dias == 1 else f"los próximos {dias} días"
        self.proximos.poner_vacio(f"Nada vence en {cuando}.", icono_="circle-check", color=VERDE)
        _ajustar(self.proximos)
        n_venc, n_prox = self.adeudos.rowCount(), self.proximos.rowCount()
        self.ver_vencidos.setText(f"Vencidos ({n_venc})")
        self.ver_proximos.setText(f"Próximos a vencer ({n_prox})")
        self.ver_proximos.setToolTip(f"Familias con pagos que vencen en {cuando}")
        self.titulo_adeudos.setText(f"Adeudos vencidos ({cuenta(n_venc, 'familia')})" if n_venc
                                    else "Adeudos vencidos: ninguno")
        self._cambio_vista()
        if self.certificados is not None:
            self._certificados(self.certificados)
        self._ordenar_pendientes()

    def _ordenar_pendientes(self) -> None:
        orden = sorted(self.filas_pendientes, key=lambda p: (_ORDEN_URGENCIA[p.urgencia], p.orden))
        visibles = [p for p in orden if not p.isHidden()]
        for p in orden:
            self.lista_pendientes.removeWidget(p)
            self.lista_pendientes.addWidget(p)
            p.setProperty("ultimo", bool(visibles) and p is visibles[-1])   # sin línea después del último
            p.style().unpolish(p)
            p.style().polish(p)
        self.panel_pendientes.setVisible(bool(visibles))
        urgentes = sum(1 for p in visibles if p.urgencia == "alta")
        self.titulo_pendientes.setText(
            f"Pendientes ({len(visibles)})" + (f" · {cuenta(urgentes, 'urgente')}" if urgentes else ""))

    def _cumpleanos(self, al: date) -> None:
        lista = comunicados.cumpleanos(self.con, al, pasados=0)
        de_hoy = [c.jugador for c in lista if c.fecha == al]
        proximos = [f"{c.jugador} ({c.fecha:%d/%m})" for c in lista if c.fecha > al]
        partes = []
        if de_hoy:
            partes.append(f"Hoy {plural(len(de_hoy), 'cumple', 'cumplen')} años: " + ", ".join(de_hoy) + ".")
        if proximos:
            partes.append("Próximos cumpleaños: " + ", ".join(proximos[:4])
                          + (f" y {len(proximos) - 4} más" if len(proximos) > 4 else "") + ".")
        self.aviso_cumple.poner(" ".join(partes), "baja")

    def _familias(self, t: QTableWidget, lista: list[resumen.AdeudoFamilia], color: str) -> None:
        t.setRowCount(len(lista))
        for i, a in enumerate(lista):
            t.setItem(i, 0, celda(" ".join(a.tutor.split()[:2]), dato=a, ayuda=a.tutor))   # nombre y apellido
            t.setItem(i, 1, celda(", ".join(h.split()[0] for h in a.hijos), ayuda="\n".join(a.hijos)))
            t.setItem(i, 2, celda(telefono_texto(a.telefono)))
            t.setItem(i, 3, celda(formato(a.saldo), derecha=True, color=color,
                                  ayuda=cuenta(a.cargos, "cargo")))
            t.setItem(i, 4, celda(fecha_corta(a.desde)))
        _ajustar(t)

    def _certificados(self, t: Tabla) -> None:
        vence = ficha_medica.vencimientos_certificado(self.con, self.sesion)
        prioridad = {"vencido": 0, "sin": 1, "por_vencer": 2}
        filas = []
        for f in buscar_jugadores(self.con):
            estado = ficha_medica.estado_certificado(vence.get(f.jugador.id))
            if estado.clave in prioridad:
                filas.append((prioridad[estado.clave], vence.get(f.jugador.id) or "", f, estado))
        filas.sort(key=lambda x: (x[0], x[1], x[2].jugador.nombre))
        t.setRowCount(len(filas))
        for i, (orden, fecha, f, estado) in enumerate(filas):
            t.setItem(i, 0, celda(f.jugador.nombre, dato=f))
            t.setItem(i, 1, celda(f.categoria))
            t.setItem(i, 2, celda(estado.texto, estado=estado.clave, orden=(orden, fecha)))
        _ajustar(t)
        conteo = {clave: sum(1 for x in filas if x[3].clave == clave) for clave in prioridad}
        partes = []
        if conteo["vencido"]:
            partes.append(cuenta(conteo["vencido"], "vencido"))
        if conteo["sin"]:
            partes.append(f"{conteo['sin']} sin certificado")
        if conteo["por_vencer"]:
            partes.append(f"{conteo['por_vencer']} por vencer")
        self.resumen_certificados.setText(" · ".join(partes))
        self.resumen_certificados.setVisible(bool(partes))
        if not partes:
            self.aviso_certificados.poner("", "media")
        else:
            nombres = [x[2].jugador.nombre for x in filas]
            quienes = f" ({lista_con_mas(nombres, 3)})" if len(nombres) <= 3 else ""
            self.aviso_certificados.poner(
                f"Certificados médicos: {', '.join(partes)}{quienes}.",
                "alta" if conteo["vencido"] else "media")

    # --- Acciones ------------------------------------------------------------------------------

    def _cambio_vista(self) -> None:
        self.vistas_adeudos.setCurrentWidget(self.adeudos if self.ver_vencidos.isChecked() else self.proximos)
        actual = self._tabla_adeudos()
        self.vistas_adeudos.setFixedHeight(actual.height())
        hay = actual.rowCount() > 0
        self.whatsapp.setEnabled(hay)
        self.cobrar_familia.setEnabled(hay)

    def _tabla_adeudos(self) -> QTableWidget:
        return self.adeudos if self.ver_vencidos.isChecked() else self.proximos

    def _tipo_adeudos(self) -> str:
        return "adeudo" if self.ver_vencidos.isChecked() else "recordatorio"

    def _ver_certificados(self) -> None:
        self.nav.ver_activos()

    def _familia(self, t: QTableWidget) -> resumen.AdeudoFamilia | None:
        a = dato_seleccionado(t)
        if not isinstance(a, resumen.AdeudoFamilia):
            aviso(self, "Primero elige una familia de la lista.")
            return None
        return a

    def _cobrar(self, t: QTableWidget) -> None:
        a = self._familia(t)
        if a:
            self.nav.cobrar_a(a.tutor_id)

    def _whatsapp(self, t: QTableWidget, tipo: str) -> None:
        a = self._familia(t)
        if a is None:
            return
        pendiente = avisos.aviso_de(self.con, tipo, a.tutor_id, hoy())
        if pendiente is not None:
            self.mostrar_aviso(pendiente)

    def mostrar_aviso(self, a: avisos.Aviso) -> None:
        DialogoAviso(self, self.con, self.sesion, a).exec()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar()
        super().showEvent(evento)

