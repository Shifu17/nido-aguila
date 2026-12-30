"""Piezas de interfaz que se repiten: mensajes, encabezados y campos de dinero."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from functools import cache
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QByteArray, QModelIndex, QPersistentModelIndex, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFocusEvent, QFont, QFontMetrics, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from nido_aguila.paleta import COLOR_ESTADO, MARINO, SUAVE
from nido_aguila.recursos import CARPETA
from nido_aguila.servicios.dinero import a_centavos, formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import normalizar
from nido_aguila.servicios.tiempo import leer_fecha
from nido_aguila.ui import campos


class Navegador(Protocol):
    """Lo que la ventana principal ofrece para saltar de una pantalla a otra (inicio y buscador)."""

    def ir(self, clave: str) -> None: ...

    def cobrar_a(self, tutor_id: int) -> None: ...

    def estado_de_cuenta(self, tutor_id: int) -> None: ...

    def ver_jugador(self, texto: str) -> None: ...

    def avisar_a(self, tutor_id: int) -> None: ...

    def ver_bajas(self) -> None: ...

    def ver_cumpleanos(self) -> None: ...

    def ver_activos(self) -> None: ...

    def nuevo_jugador(self) -> None: ...

    def ver_reporte(self, clave: str, desde: date, hasta: date) -> None: ...

    def ver_recibos(self) -> None: ...

    def ver_cobranza(self, tipo: str) -> None: ...


def error(padre: QWidget | None, mensaje: str) -> None:
    QMessageBox.warning(padre, "Nido Águila", mensaje)


def aviso(padre: QWidget | None, mensaje: str) -> None:
    QMessageBox.information(padre, "Nido Águila", mensaje)


def confirmar(padre: QWidget | None, mensaje: str) -> bool:
    return QMessageBox.question(padre, "Nido Águila", mensaje) == QMessageBox.StandardButton.Yes


def etiqueta(texto: str, nombre: str = "") -> QLabel:
    e = QLabel()
    e.setTextFormat(Qt.TextFormat.PlainText)     # un nombre con «<b>» se ve tal cual, no como formato
    e.setText(texto)
    if nombre:
        e.setObjectName(nombre)
    e.setWordWrap(True)
    return e


def boton(texto: str, nombre: str = "", icono_: str = "") -> QPushButton:
    """Botón. `nombre` da el estilo: «primario» (amarillo, uno por pantalla), «peligro» o ninguno (secundario)."""
    b = QPushButton(texto)
    if nombre:
        b.setObjectName(nombre)
    if icono_:
        b.setIcon(icono(icono_, MARINO))
        b.setIconSize(QSize(16, 16))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


# --- Iconos (Lucide, licencia ISC: recursos/iconos/LICENSE-lucide.txt) ---------------------------

@cache
def _svg(nombre: str) -> str:
    return (CARPETA / "iconos" / f"{nombre}.svg").read_text(encoding="utf-8")


def pixmap_icono(nombre: str, color: str, lado: int = 18) -> QPixmap:
    """El icono en el color pedido (los SVG usan «currentColor», que Qt no conoce)."""
    escala = 2.0                                   # nítido también en pantallas con escala de 150 o 200 %
    pix = QPixmap(int(lado * escala), int(lado * escala))
    pix.fill(Qt.GlobalColor.transparent)
    render = QSvgRenderer(QByteArray(_svg(nombre).replace("currentColor", color).encode("utf-8")))
    pintor = QPainter(pix)
    render.render(pintor)
    pintor.end()
    pix.setDevicePixelRatio(escala)
    return pix


def icono(nombre: str, color: str = MARINO, color_activo: str = "") -> QIcon:
    """QIcon de un SVG; con `color_activo`, otro color cuando el botón está marcado (menú lateral)."""
    i = QIcon()
    i.addPixmap(pixmap_icono(nombre, color), QIcon.Mode.Normal, QIcon.State.Off)
    i.addPixmap(pixmap_icono(nombre, color_activo or color), QIcon.Mode.Normal, QIcon.State.On)
    return i


def etiqueta_icono(nombre: str, color: str = MARINO, lado: int = 18) -> QLabel:
    e = QLabel()
    e.setPixmap(pixmap_icono(nombre, color, lado))
    e.setFixedSize(lado, lado)
    return e


def imagen(ruta: str, lado: int) -> QLabel:
    e = QLabel()
    pix = QPixmap(ruta)
    if not pix.isNull():
        e.setPixmap(pix.scaled(lado, lado, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation))
    e.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return e


def fila_logos(rutas: Sequence[Path], lado: int, separacion: int = 14) -> QWidget:
    """Los logos del club y del club hermano, uno junto al otro y centrados."""
    fila = QWidget()
    fila.setObjectName("filaLogos")
    caja = QHBoxLayout(fila)
    caja.setContentsMargins(0, 0, 0, 0)
    caja.setSpacing(separacion)
    caja.addStretch()
    for ruta in rutas:
        caja.addWidget(imagen(str(ruta), lado))
    caja.addStretch()
    return fila


ROL_BUSCAR = Qt.ItemDataRole.UserRole + 50       # el texto del renglón sin acentos ni mayúsculas


class Sugerencias(QCompleter):
    """Lista que se abre al escribir en un combo, con los renglones que tienen ese texto en cualquier parte.

    Lo escrito no cambia hasta que se elige uno: completar dentro del renglón solo sirve por el principio
    (con «lo», «Saúl López» quedaba «loúl López»). El combo se llena con `agregar_sugerencia`."""

    def __init__(self, combo: QComboBox) -> None:
        super().__init__(combo.model(), combo)
        self.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setFilterMode(Qt.MatchFlag.MatchContains)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setCompletionRole(ROL_BUSCAR)
        self.setMaxVisibleItems(10)

    def splitPath(self, texto: str) -> list[str]:  # noqa: N802 (nombre de Qt)
        return [normalizar(texto.strip())]

    def pathFromIndex(self, indice: QModelIndex | QPersistentModelIndex) -> str:  # noqa: N802 (nombre de Qt)
        return str(indice.data(Qt.ItemDataRole.DisplayRole) or "")


def agregar_sugerencia(combo: QComboBox, texto: str, dato: object) -> None:
    combo.addItem(texto, dato)
    combo.setItemData(combo.count() - 1, normalizar(texto), ROL_BUSCAR)


class CampoDinero(QLineEdit):
    """Campo de pesos: muestra '$600.00' y entrega centavos."""

    def __init__(self, centavos: int = 0) -> None:
        super().__init__(formato(centavos))
        campos.dinero(self)
        self.setPlaceholderText("$0.00")
        self.setAlignment(Qt.AlignmentFlag.AlignRight)

    def focusInEvent(self, evento: QFocusEvent) -> None:  # noqa: N802 (nombre de Qt)
        """Al entrar con un clic queda todo seleccionado: se escribe el importe nuevo sin borrar el «$0.00»."""
        super().focusInEvent(evento)
        if evento.reason() == Qt.FocusReason.MouseFocusReason:
            QTimer.singleShot(0, self, self.selectAll)      # después de que el clic ponga el cursor

    def centavos(self) -> int:
        """Lanza ValueError con un mensaje para el usuario si el importe no es válido."""
        return a_centavos(self.text())


class CampoFecha(QLineEdit):
    """Fecha que se escribe como dd/mm/aaaa (más rápido que un calendario para fechas de nacimiento)."""

    def __init__(self, valor: date | None = None) -> None:
        super().__init__()
        self.setInputMask("00/00/0000;_")
        self.setFixedWidth(130)
        if valor:
            self.poner(valor)

    def poner(self, valor: date | None) -> None:
        self.setText(valor.strftime("%d/%m/%Y") if valor else "")

    def vacia(self) -> bool:
        return not any(c.isdigit() for c in self.text())

    def fecha(self, que: str = "la fecha") -> date:
        """Lanza ValueError con un mensaje para el usuario si la fecha no es válida."""
        return leer_fecha(self.text(), que)


class Formulario(QDialog):
    """Diálogo con campos en columna y botones Guardar/Cancelar.

    La subclase implementa guardar(): si lanza un error con mensaje, se muestra y el diálogo sigue abierto;
    si devuelve False (por ejemplo, la persona no confirmó), el diálogo también sigue abierto.
    """

    def __init__(self, padre: QWidget | None, titulo: str) -> None:
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(420)
        self.formulario = QFormLayout()
        self.formulario.setSpacing(10)
        self.mensaje = etiqueta("", "error")
        self.mensaje.hide()
        self.botones = botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                                  | QDialogButtonBox.StandardButton.Cancel)
        self.boton_guardar = botones.button(QDialogButtonBox.StandardButton.Save)
        self.boton_guardar.setText("Guardar")
        self.boton_guardar.setObjectName("primario")
        botones.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botones.accepted.connect(self._intentar)
        botones.rejected.connect(self.reject)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 20, 20, 16)
        caja.addLayout(self.formulario)
        caja.addWidget(self.mensaje)
        caja.addWidget(botones)

    def guardar(self) -> bool | None:
        raise NotImplementedError

    def _intentar(self) -> None:
        try:
            listo = self.guardar()
        except (ErrorUsuario, ValueError) as e:
            self.mensaje.setText(str(e))
            self.mensaje.show()
            return
        if listo is not False:
            self.accept()

    def seccion(self, titulo: str) -> None:
        """Subtítulo dentro del formulario (separa grupos de campos)."""
        e = etiqueta(titulo, "titulo2")
        e.setContentsMargins(0, 8, 0, 0)
        self.formulario.addRow(e)


# --- Tablas -------------------------------------------------------------------------------------

ROL_ORDEN = Qt.ItemDataRole.UserRole + 1     # valor para ordenar, si el texto no basta
ROL_ESTADO = Qt.ItemDataRole.UserRole + 2    # clave del estado: la celda se dibuja como etiqueta de color
_DINERO = re.compile(r"^-?\$[\d,]+\.\d{2}$")
_FECHA = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_ENTERO = re.compile(r"^-?\d+$")


def clave_orden(texto: str) -> tuple[int, object]:
    """Cómo se ordena el texto de una celda: vacíos primero, luego montos y números, fechas y al final texto.

    «$1,620.00» se ordena como 162000, «05/11/2026» como 2026-11-05 y «José» junto a «Jose».
    """
    t = texto.strip()
    if not t or t in ("—", "-"):
        return (0, 0)
    if _DINERO.match(t):
        return (1, int(re.sub(r"[$,.]", "", t)))
    if _ENTERO.match(t):
        return (1, int(t) * 100)
    fecha = _FECHA.search(t)
    if fecha:
        return (2, f"{fecha[3]}{fecha[2]}{fecha[1]}")
    return (3, normalizar(t))


class Celda(QTableWidgetItem):
    """Celda que se ordena por su valor (montos, fechas, números), no por las letras."""

    def __lt__(self, otra: QTableWidgetItem) -> bool:
        a, b = self.data(ROL_ORDEN), otra.data(ROL_ORDEN)
        if a is not None and b is not None:
            return a < b
        return clave_orden(self.text()) < clave_orden(otra.text())


def celda(texto: str, derecha: bool = False, dato: object = None, color: str = "",
          ayuda: str = "", orden: object = None, estado: str = "") -> QTableWidgetItem:
    """Celda de solo lectura. Un monto («$1,620.00») se alinea a la derecha solo.

    estado: clave de `paleta.COLOR_ESTADO` («pagado», «vencido»…): la celda se ve como etiqueta de color con
    su texto. orden: valor para ordenar cuando el texto no sirve (por ejemplo, «Vence en 12 días»).
    """
    c = Celda(texto)
    if ayuda:
        c.setToolTip(ayuda)
    c.setFlags(c.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if derecha or _DINERO.match(texto.strip()):
        c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if dato is not None:
        c.setData(Qt.ItemDataRole.UserRole, dato)
    if orden is not None:
        c.setData(ROL_ORDEN, orden)
    if estado:
        c.setData(ROL_ESTADO, estado)
        color = color or COLOR_ESTADO.get(estado, SUAVE)
    if color:
        c.setForeground(QColor(color))
    return c


class DelegadoTabla(QStyledItemDelegate):
    """Dibuja las celdas con estado como una etiqueta redondeada: color de fondo suave y el texto del estado."""

    RELLENO = 10            # margen interno horizontal de la etiqueta

    def _fuente(self, base: QFont) -> QFont:
        f = QFont(base)
        f.setPointSizeF(max(8.5, base.pointSizeF() - 1))
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def paint(self, pintor: QPainter, opcion: QStyleOptionViewItem,
              indice: QModelIndex | QPersistentModelIndex) -> None:
        clave = indice.data(ROL_ESTADO)
        if not clave:
            super().paint(pintor, opcion, indice)
            return
        op = QStyleOptionViewItem(opcion)
        self.initStyleOption(op, indice)
        texto, op.text = op.text, ""
        estilo = op.widget.style() if op.widget else QApplication.style()
        estilo.drawControl(QStyle.ControlElement.CE_ItemViewItem, op, pintor, op.widget)   # fondo y selección
        brocha = indice.data(Qt.ItemDataRole.ForegroundRole)
        color = QColor(brocha.color() if brocha is not None else COLOR_ESTADO.get(clave, SUAVE))
        fuente = self._fuente(op.font)
        medida = QFontMetrics(fuente)
        alto = medida.height() + 6
        ancho = min(medida.horizontalAdvance(texto) + 2 * self.RELLENO, op.rect.width() - 8)
        caja = QRect(op.rect.x() + 4, op.rect.center().y() - alto // 2 + 1, max(ancho, 0), alto)
        pintor.save()
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        fondo = QColor(color)
        fondo.setAlpha(28)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(fondo)
        pintor.drawRoundedRect(caja, alto / 2, alto / 2)
        pintor.setPen(color)
        pintor.setFont(fuente)
        recortado = medida.elidedText(texto, Qt.TextElideMode.ElideRight, caja.width() - 2 * self.RELLENO + 2)
        pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, recortado)
        pintor.restore()

    def sizeHint(self, opcion: QStyleOptionViewItem,  # noqa: N802 (nombre de Qt)
                 indice: QModelIndex | QPersistentModelIndex) -> QSize:
        tam = super().sizeHint(opcion, indice)
        if indice.data(ROL_ESTADO):
            medida = QFontMetrics(self._fuente(opcion.font))
            tam.setWidth(medida.horizontalAdvance(str(indice.data())) + 2 * self.RELLENO + 12)
        return tam


class EstadoVacio(QFrame):
    """Mensaje compacto cuando no hay nada que mostrar: icono, qué pasa y, si aplica, qué hacer."""

    def __init__(self, padre: QWidget | None = None) -> None:
        super().__init__(padre)
        self.setObjectName("estadoVacio")
        fila = QHBoxLayout(self)
        fila.setContentsMargins(16, 12, 16, 12)
        fila.setSpacing(12)
        self.icono = QLabel()
        self.icono.setFixedSize(22, 22)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.texto = etiqueta("", "vacioTexto")
        self.detalle = etiqueta("", "vacioDetalle")
        textos.addWidget(self.texto)
        textos.addWidget(self.detalle)
        self.accion = boton("")
        self.accion.hide()
        self._al_pulsar: Callable[[], None] | None = None
        self.accion.clicked.connect(self._pulsar)
        fila.addWidget(self.icono, 0, Qt.AlignmentFlag.AlignTop)
        fila.addLayout(textos, 1)
        fila.addWidget(self.accion, 0, Qt.AlignmentFlag.AlignVCenter)

    def poner(self, texto: str, detalle: str = "", accion: str = "", al_pulsar: Callable[[], None] | None = None,
              icono_: str = "inbox", color: str = SUAVE) -> None:
        self.texto.setText(texto)
        self.detalle.setText(detalle)
        self.detalle.setVisible(bool(detalle))
        self.icono.setPixmap(pixmap_icono(icono_, color, 22))
        self._al_pulsar = al_pulsar
        self.accion.setText(accion)
        self.accion.setVisible(bool(accion and al_pulsar))

    def _pulsar(self) -> None:
        if self._al_pulsar is not None:
            self._al_pulsar()


class Tabla(QTableWidget):
    """Tabla de solo lectura: se ordena al hacer clic en el encabezado y, vacía, muestra un mensaje con su acción.

    El orden se apaga mientras el código llena las filas (setRowCount → setItem) y se vuelve a aplicar al terminar,
    así las pantallas llenan la tabla como siempre.
    """

    def __init__(self, columnas: list[str], ordenable: bool = True) -> None:
        super().__init__(0, len(columnas))
        self.ordenable = ordenable
        self.setHorizontalHeaderLabels(columnas)
        self.setItemDelegate(DelegadoTabla(self))
        encabezado = self.horizontalHeader()
        encabezado.setHighlightSections(False)        # sin negritas en la columna de la celda elegida
        if ordenable:
            encabezado.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)    # sin ordenar hasta que lo pidan
            encabezado.setSortIndicatorShown(True)
            encabezado.setSectionsClickable(True)
            encabezado.setToolTip("Clic en un encabezado para ordenar")
            self.setSortingEnabled(True)
        self.vacio = EstadoVacio(self.viewport())
        self.vacio.setObjectName("vacioTabla")
        self.vacio.hide()
        self._con_vacio = False

    def setRowCount(self, filas: int) -> None:  # noqa: N802 (nombre de Qt)
        if self.ordenable and self.isSortingEnabled():
            self.setSortingEnabled(False)
            QTimer.singleShot(0, self, self._reordenar)
        super().setRowCount(filas)
        self._revisar_vacio()

    def _reordenar(self) -> None:
        self.setSortingEnabled(True)            # vuelve a ordenar por la columna elegida, si hay una
        alinear_encabezados(self)

    def poner_vacio(self, texto: str, detalle: str = "", accion: str = "",
                    al_pulsar: Callable[[], None] | None = None, icono_: str = "inbox", color: str = SUAVE) -> None:
        """Lo que se ve cuando la tabla no tiene filas (se puede cambiar antes de cada carga)."""
        self.vacio.poner(texto, detalle, accion, al_pulsar, icono_, color)
        self._con_vacio = True
        self._revisar_vacio()

    def _revisar_vacio(self) -> None:
        visible = self._con_vacio and self.rowCount() == 0
        self.vacio.setVisible(visible)
        if visible:
            self._colocar_vacio()

    def _colocar_vacio(self) -> None:
        area = self.viewport().rect()
        alto = min(self.vacio.sizeHint().height(), area.height())
        self.vacio.setGeometry(area.x(), area.y(), area.width(), max(alto, 0))

    def resizeEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        super().resizeEvent(evento)
        if self.vacio.isVisible():
            self._colocar_vacio()


def tabla(columnas: list[str], ordenable: bool = True) -> Tabla:
    """Tabla de lista. ordenable=False para tablas que se editan o cuyo orden importa (cobro, saldos iniciales)."""
    t = Tabla(columnas, ordenable)
    t.verticalHeader().hide()
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    t.setAlternatingRowColors(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    t.horizontalHeader().setMinimumSectionSize(50)
    t.setShowGrid(False)
    return t


def alinear_encabezados(t: QTableWidget) -> None:
    """El encabezado de una columna de montos, a la derecha como sus celdas."""
    derecha = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    izquierda = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    for col in range(t.columnCount()):
        encabezado = t.horizontalHeaderItem(col)
        if encabezado is None:
            continue
        celdas = [t.item(f, col) for f in range(t.rowCount())]
        llenas = [c for c in celdas if c is not None and c.text().strip()]
        a_la_derecha = bool(llenas) and all(c.textAlignment() & Qt.AlignmentFlag.AlignRight for c in llenas)
        encabezado.setTextAlignment(derecha if a_la_derecha else izquierda)


def dato_seleccionado(t: QTableWidget) -> object | None:
    fila = t.currentRow()
    if fila < 0:
        return None
    item = t.item(fila, 0)
    return item.data(Qt.ItemDataRole.UserRole) if item else None


def _clave_renglon(t: QTableWidget, fila: int) -> object:
    """De quién es ese renglón, para volver a encontrarlo después de recargar la tabla."""
    item = t.item(fila, 0)
    dato = item.data(Qt.ItemDataRole.UserRole) if item else None
    ids = (getattr(dato, "id", None), getattr(getattr(dato, "jugador", None), "id", None),
           getattr(dato, "jugador_id", None), getattr(dato, "tutor_id", None))
    propio = next((x for x in ids if x is not None), None)
    if propio is not None:
        return type(dato).__name__, getattr(dato, "tipo", None), propio
    return tuple(c.text() if (c := t.item(fila, col)) else "" for col in range(t.columnCount()))


@contextmanager
def conservar_tablas(pagina: QWidget) -> Iterator[None]:
    """Al recargar una pantalla sola, cada tabla se queda con el mismo renglón elegido y en el mismo lugar.

    Sin esto la selección se queda en el número de renglón: si llegó uno nuevo arriba, «Cancelar» actuaría sobre otro.
    """
    antes = [(t, _clave_renglon(t, t.currentRow()) if t.currentRow() >= 0 else None, t.verticalScrollBar().value())
             for t in pagina.findChildren(Tabla)]
    try:
        yield
    finally:
        for t, clave, lugar in antes:
            if clave is not None:
                fila = next((f for f in range(t.rowCount()) if _clave_renglon(t, f) == clave), -1)
                if fila != t.currentRow():
                    t.clearSelection()
                    t.setCurrentCell(fila, 0 if fila >= 0 else -1)
            t.verticalScrollBar().setValue(lugar)
            QTimer.singleShot(0, t, lambda t=t, lugar=lugar: t.verticalScrollBar().setValue(lugar))  # ya ordenada


def segun_seleccion(t: QTableWidget, *botones: QPushButton,
                    cuando: Callable[[object], bool] | None = None) -> Callable[[], None]:
    """Los botones que actúan sobre un renglón, activos solo con uno elegido (y si `cuando(dato)` lo permite).

    Devuelve la función que los revisa, por si la pantalla cambia algo más que la selección.
    """
    ayudas = {b: b.toolTip() for b in botones}

    def revisar() -> None:
        dato = dato_seleccionado(t) if t.selectionModel().hasSelection() else None
        for b in botones:
            activo = dato is not None and (cuando is None or cuando(dato))
            b.setEnabled(activo)
            b.setToolTip(ayudas[b] if activo or dato is not None else "Primero elige un renglón de la lista")

    t.itemSelectionChanged.connect(revisar)
    revisar()
    return revisar


def ajustar_columnas(t: QTableWidget, extra: int = 28, maximos: dict[int, int] | None = None,
                     estirar: int | None = None) -> None:
    """Ancho según el contenido, más el margen interno que agrega el estilo.

    maximos limita columnas de texto largo ({columna: ancho}); lo que no cabe termina en '…'.
    estirar: la columna de texto que toma el espacio libre y, si falta, se encoge (con '…'): así las demás, como
    los montos y el estado, siempre se ven completas en una pantalla de 1366×768.
    """
    alinear_encabezados(t)
    encabezado = t.horizontalHeader()
    if estirar is not None:
        encabezado.setStretchLastSection(False)
        for col in range(t.columnCount()):
            encabezado.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
    t.resizeColumnsToContents()
    ultima = t.columnCount() if estirar is not None else t.columnCount() - 1
    for col in range(ultima):
        ancho = t.columnWidth(col) + extra
        if maximos and col in maximos:
            ancho = min(ancho, maximos[col])
        t.setColumnWidth(col, ancho)
    if estirar is not None:
        encabezado.setSectionResizeMode(estirar, QHeaderView.ResizeMode.Stretch)


def barra(*widgets: QWidget) -> QHBoxLayout:
    """Fila de botones alineada a la izquierda."""
    fila = QHBoxLayout()
    for w in widgets:
        fila.addWidget(w)
    fila.addStretch()
    return fila


def caja_pestana(w: QWidget) -> QVBoxLayout:
    """Márgenes de una pestaña dentro de una página."""
    caja = QVBoxLayout(w)
    caja.setContentsMargins(20, 18, 20, 18)
    caja.setSpacing(12)
    return caja


def encabezado(caja: QVBoxLayout, titulo: str, subtitulo: str) -> None:
    """Título de una página y una línea que dice para qué sirve (la ayuda está en la barra lateral, F1)."""
    caja.setContentsMargins(28, 20, 28, 20)
    caja.addWidget(etiqueta(titulo, "titulo"))
    caja.addWidget(etiqueta(subtitulo, "subtitulo"))


def paso(numero: int, texto: str) -> QWidget:
    """Título de un paso: el número en un círculo y qué se hace."""
    w = QWidget()
    fila = QHBoxLayout(w)
    fila.setContentsMargins(0, 0, 0, 0)
    fila.setSpacing(10)
    n = etiqueta(str(numero), "pasoNumero")
    n.setFixedSize(26, 26)
    n.setAlignment(Qt.AlignmentFlag.AlignCenter)
    t = etiqueta(texto, "titulo2")
    t.setWordWrap(False)
    fila.addWidget(n)
    fila.addWidget(t)
    fila.addStretch()
    return w
