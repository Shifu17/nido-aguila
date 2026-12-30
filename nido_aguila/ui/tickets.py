"""Recibos en la miniprinter: dibuja el ticket en blanco y negro y la pestaña «Impresora» de Ajustes."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QImage, QPainter, QTextDocument, qGray
from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QWidget

from nido_aguila.servicios import ajustes, miniprinter, recibos
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.miniprinter import Miniprinter
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import aviso, barra, boton, caja_pestana, error, etiqueta


# --- Dibujo --------------------------------------------------------------------------------

def imagen_ticket(html: str, puntos: int) -> QImage:
    """El ticket a tamaño real de la impresora (un pixel es un punto), solo negro y blanco."""
    letra = QFont("Segoe UI")
    letra.setPixelSize(recibos.letra_ticket(puntos))
    letra.setWeight(QFont.Weight.DemiBold)      # el trazo normal sale tenue en papel térmico
    letra.setStyleStrategy(QFont.StyleStrategy.NoAntialias)     # sin grises: en papel térmico se ven sucios
    documento = QTextDocument()
    documento.setDocumentMargin(0)
    documento.setDefaultFont(letra)
    documento.setTextWidth(puntos)
    documento.setHtml(html)
    hoja = QImage(puntos, max(1, int(documento.size().height()) + 1), QImage.Format.Format_RGB32)
    hoja.fill(Qt.GlobalColor.white)
    pintor = QPainter(hoja)
    pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    documento.drawContents(pintor, QRectF(hoja.rect()))
    pintor.end()
    # Los logos son lo único con color: se pasan a puntos.
    return hoja.convertToFormat(QImage.Format.Format_Mono, Qt.ImageConversionFlag.DiffuseDither)


def puntos_de(imagen: QImage) -> bytes:
    """Los renglones de la imagen para `miniprinter.comandos`: un bit en 1 es negro."""
    if qGray(imagen.color(1)) > qGray(imagen.color(0)):
        imagen = imagen.copy()
        imagen.invertPixels()
    ancho, renglon = imagen.width() // 8, imagen.bytesPerLine()
    datos = bytes(imagen.constBits())
    return b"".join(datos[y * renglon:y * renglon + ancho] for y in range(imagen.height()))


def imprimir_tickets(m: Miniprinter, htmls: list[str], titulo: str) -> None:
    """Manda los tickets (uno por copia) a la miniprinter. Lanza ErrorUsuario si Windows no los acepta."""
    imagenes = [puntos_de(imagen_ticket(h, m.puntos)) for h in htmls]
    miniprinter.enviar(m.impresora, miniprinter.comandos(m.puntos, imagenes), titulo)


# --- Ajustes → Impresora -------------------------------------------------------------------

def impresoras() -> list[str]:
    return list(QPrinterInfo.availablePrinterNames())


class PestanaImpresora(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        caja.addWidget(etiqueta("Los recibos pueden salir en una miniprinter de tickets en vez de la hoja carta. Primero "
                                "instálala en Windows con su controlador. Esto se configura en cada computadora.",
                                "ayuda"))
        self.usar = QCheckBox("Imprimir los recibos en una impresora de tickets")
        caja.addWidget(self.usar)

        self.impresora = QComboBox()
        self.impresora.setMinimumWidth(360)
        self.papel = QComboBox()
        for mm in miniprinter.PUNTOS:
            self.papel.addItem(f"{mm} mm", mm)
        self.copias = QComboBox()
        self.copias.addItem("Dos: original para el club y copia para el tutor", 2)
        self.copias.addItem("Una: solo para el tutor", 1)
        self.buscar = boton("Buscar otra vez")
        self.buscar.setToolTip("Si acabas de conectar o instalar la impresora")
        self.buscar.clicked.connect(self.cargar_impresoras)
        forma = QFormLayout()
        forma.setSpacing(10)
        forma.addRow("Impresora", barra(self.impresora, self.buscar))
        forma.addRow("Ancho del papel", barra(self.papel))
        forma.addRow("Copias de cada recibo", barra(self.copias))
        caja.addLayout(forma)

        self.guardar = boton("Guardar impresora", "primario")
        self.guardar.clicked.connect(self._guardar)
        self.probar = boton("Imprimir prueba")
        self.probar.clicked.connect(self._probar)
        caja.addLayout(barra(self.guardar, self.probar))
        caja.addWidget(etiqueta("En la prueba debe verse el marco completo, con sus dos orillas, y el papel debe cortarse "
                                "solo. Si falta una orilla, cambia el ancho del papel.", "ayuda"))
        caja.addStretch(1)

        m = miniprinter.leer()
        self.cargar_impresoras()
        if m is not None:
            self._elegir(m.impresora)
            self.papel.setCurrentIndex(self.papel.findData(m.papel))
            self.copias.setCurrentIndex(self.copias.findData(m.copias))
        self.usar.setChecked(m is not None)
        self.usar.toggled.connect(self._activar)
        self._activar()

    def _elegir(self, nombre: str) -> None:
        if self.impresora.findText(nombre) < 0:      # la guardada, aunque ahora no esté conectada
            self.impresora.addItem(nombre)
        self.impresora.setCurrentText(nombre)

    def cargar_impresoras(self) -> None:
        elegida = self.impresora.currentText()
        self.impresora.clear()
        self.impresora.addItems(impresoras())
        self.impresora.setCurrentIndex(-1)           # que la elijan: la primera puede ser «Microsoft Print to PDF»
        self.impresora.setPlaceholderText("Elige la impresora de tickets" if self.impresora.count()
                                          else "Windows no tiene impresoras instaladas")
        if elegida:
            self._elegir(elegida)

    def _activar(self) -> None:
        for w in (self.impresora, self.buscar, self.papel, self.copias, self.probar):
            w.setEnabled(self.usar.isChecked())

    def leer(self) -> Miniprinter:
        return Miniprinter(self.impresora.currentText(), self.papel.currentData(), self.copias.currentData())

    def _guardar(self) -> None:
        usar = self.usar.isChecked()
        try:
            miniprinter.guardar(self.sesion, self.leer() if usar else None)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, "Listo: en esta computadora los recibos salen en la impresora de tickets." if usar else
              "Listo: en esta computadora los recibos salen en hoja carta.")

    def _probar(self) -> None:
        m = self.leer()
        if not m.impresora:
            error(self, "Elige la impresora de tickets.")
            return
        html = recibos.html_ticket_prueba(ajustes.leer_general(self.con), m.puntos, ajustes.logos(self.con))
        try:
            imprimir_tickets(m, [html], "Prueba de Nido Águila")
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, f"Se mandó la prueba a «{m.impresora}». Si no sale, revisa que esté prendida, con papel y que sea "
                    "la impresora correcta.")
