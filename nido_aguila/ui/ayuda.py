"""Ventana de ayuda: temas a la izquierda y la guía paso a paso a la derecha.

Cada tema empieza con sus capturas (`recursos/ayuda/`, de `herramientas/capturas_ayuda.py`): los números rojos de
la imagen son los pasos de abajo. Un clic en la imagen la abre a tamaño completo.
No es modal: se puede dejar abierta junto al programa mientras se sigue la guía.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QImage, QPixmap, QTextDocument
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QScrollArea,
                               QTextBrowser, QVBoxLayout, QWidget)

from nido_aguila import recursos
from nido_aguila.paleta import MARINO, ROJO, TEXTO
from nido_aguila.servicios import ayuda
from nido_aguila.ui.comun import boton, etiqueta

_ESQUEMA = "figura"      # enlace de cada imagen: figura:<archivo>

_ESTILO = f"""
body, p, li {{ color: {TEXTO}; font-size: 11pt; line-height: 135%; }}
h2 {{ color: {MARINO}; font-size: 17pt; }}
h3 {{ color: {MARINO}; font-size: 12pt; margin-top: 16px; }}
li {{ margin-bottom: 6px; }}
.figura {{ color: {MARINO}; font-size: 12pt; font-weight: bold; margin-top: 14px; }}
.agrandar {{ color: #5b6478; font-size: 9pt; }}
.paso {{ color: {TEXTO}; font-size: 11pt; }}
"""


def ruta_figura(archivo: str) -> Path:
    return Path(recursos.ruta("ayuda")) / archivo


def html_figuras(figuras: tuple[ayuda.Figura, ...], tamanos: dict[str, tuple[int, int]]) -> str:
    """Cada captura con sus pasos numerados como en la imagen. La imagen es el recurso `imagen:<archivo>` del
    documento (`DialogoAyuda` la pone ya reducida al ancho del texto); `tamanos` da su ancho y alto en pantalla."""
    partes = []
    for f in figuras:
        ruta = ruta_figura(f.archivo)
        if not ruta.exists() or f.archivo not in tamanos:
            continue
        ancho, alto = tamanos[f.archivo]
        pasos = "".join(
            f'<tr><td width="30" align="center" valign="top" bgcolor="{ROJO}" style="color:white; font-weight:bold;">'
            f'{n}</td><td class="paso" style="padding-left:8px;">{escape(paso)}</td></tr>'
            for n, paso in enumerate(f.pasos, start=1))
        partes.append(
            f'<p class="figura">{escape(f.titulo)}</p>'
            f'<p style="line-height: 100%;"><a href="{_ESQUEMA}:{f.archivo}"><img src="imagen:{f.archivo}" width="{ancho}" height="{alto}"></a><br><span class="agrandar">Haz clic en la imagen para verla más grande.</span></p>'
            + (f'<table cellspacing="6" cellpadding="3">{pasos}</table>' if pasos else ""))
    return "".join(partes)


class DialogoImagen(QDialog):
    """Una captura de la ayuda a tamaño completo."""

    def __init__(self, padre: QWidget | None, ruta: Path, titulo: str) -> None:
        super().__init__(padre)
        self.setWindowTitle(titulo)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(8, 8, 8, 8)
        imagen = QLabel()
        imagen.setPixmap(QPixmap(str(ruta)))
        desplazar = QScrollArea()
        desplazar.setWidget(imagen)
        desplazar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caja.addWidget(desplazar, 1)
        cerrar = boton("Cerrar")
        cerrar.clicked.connect(self.close)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cerrar)
        caja.addLayout(fila)
        pantalla = self.screen().availableGeometry()
        tamano = imagen.sizeHint()
        self.resize(min(tamano.width() + 40, pantalla.width() - 40), min(tamano.height() + 80, pantalla.height() - 60))


class DialogoAyuda(QDialog):
    def __init__(self, padre: QWidget | None = None) -> None:
        super().__init__(padre)
        self.setWindowTitle("Ayuda — Nido Águila")
        pantalla = self.screen().availableGeometry()
        self.resize(min(1240, pantalla.width() - 60), min(820, pantalla.height() - 60))
        self._reducidas: dict[tuple[str, int, float], QImage] = {}
        self.tema_actual: ayuda.Tema | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 16)
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText("¿Qué quieres hacer?  Por ejemplo: abono, recargo, baja, recibo")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.textChanged.connect(self._filtrar)
        caja.addWidget(self.buscar)
        self.sin_resultados = etiqueta("No hay temas con esas palabras. Prueba con otra.", "contador")
        self.sin_resultados.hide()
        caja.addWidget(self.sin_resultados)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(14)
        self.temas = QListWidget()
        self.temas.setObjectName("temasAyuda")
        self.temas.setFixedWidth(250)
        self.temas.setWordWrap(True)
        self.temas.currentItemChanged.connect(lambda *_: self._mostrar())
        self.texto = QTextBrowser()
        self.texto.setObjectName("textoAyuda")
        self.texto.document().setDefaultStyleSheet(_ESTILO)
        self.texto.document().setDocumentMargin(18)
        self.texto.setOpenLinks(False)
        self.texto.anchorClicked.connect(self._abrir_figura)
        cuerpo.addWidget(self.temas)
        cuerpo.addWidget(self.texto, 1)
        caja.addLayout(cuerpo, 1)
        cerrar = boton("Cerrar")
        cerrar.setAutoDefault(False)
        cerrar.clicked.connect(self.close)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cerrar)
        caja.addLayout(fila)
        self._llenar(ayuda.TEMAS)

    def _llenar(self, temas: list[ayuda.Tema]) -> None:
        self.temas.clear()
        for t in temas:
            item = QListWidgetItem(t.titulo)
            item.setData(Qt.ItemDataRole.UserRole, t.clave)
            self.temas.addItem(item)
        self.sin_resultados.setVisible(not temas)
        if temas:
            self.temas.setCurrentRow(0)

    def _filtrar(self) -> None:
        self._llenar(ayuda.buscar(self.buscar.text()))

    def _mostrar(self) -> None:
        item = self.temas.currentItem()
        if item is None:
            return                      # sin resultados: se queda el último tema leído
        self.tema_actual = ayuda.tema(item.data(Qt.ItemDataRole.UserRole))
        self._pintar(arriba=True)

    def _pintar(self, arriba: bool = False) -> None:
        t = self.tema_actual
        if t is None:
            return
        barra = self.texto.verticalScrollBar()
        donde = 0 if arriba else barra.value()
        ancho = max(320, self.texto.viewport().width() - 2 * 18 - 8)
        documento = self.texto.document()
        tamanos: dict[str, tuple[int, int]] = {}
        for f in t.figuras:
            imagen = self._reducida(f.archivo, ancho)
            if imagen.isNull():
                continue
            documento.addResource(QTextDocument.ResourceType.ImageResource, QUrl(f"imagen:{f.archivo}"), imagen)
            tamano = imagen.deviceIndependentSize()
            tamanos[f.archivo] = (round(tamano.width()), round(tamano.height()))
        self.texto.setHtml(f"<h2>{t.titulo}</h2>{html_figuras(t.figuras, tamanos)}{t.html}")
        barra.setValue(donde)

    def _reducida(self, archivo: str, ancho: int) -> QImage:
        """La captura al ancho del texto, reducida con suavizado (y nítida en pantallas con escala)."""
        escala = self.devicePixelRatioF()
        clave = (archivo, ancho, escala)
        if clave not in self._reducidas:
            imagen = QImage(str(ruta_figura(archivo)))
            if not imagen.isNull() and imagen.width() > ancho * escala:
                imagen = imagen.scaledToWidth(round(ancho * escala), Qt.TransformationMode.SmoothTransformation)
            imagen.setDevicePixelRatio(max(escala, imagen.width() / ancho) if imagen.width() > 0 else escala)
            self._reducidas[clave] = imagen
        return self._reducidas[clave]

    def resizeEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        super().resizeEvent(evento)
        self._pintar()                  # las capturas toman el ancho nuevo

    def _abrir_figura(self, url: QUrl) -> None:
        texto = url.toString()
        if not texto.startswith(f"{_ESQUEMA}:"):
            return
        archivo = texto.removeprefix(f"{_ESQUEMA}:")
        figura = next((f for t in ayuda.TEMAS for f in t.figuras if f.archivo == archivo), None)
        if figura is not None:
            self.imagen = DialogoImagen(self, ruta_figura(archivo), figura.titulo)
            self.imagen.show()

    def ir(self, clave: str) -> None:
        """Muestra el tema de una sección del menú."""
        self.buscar.clear()
        buscada = ayuda.tema(clave).clave
        for i in range(self.temas.count()):
            item = self.temas.item(i)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == buscada:
                self.temas.setCurrentRow(i)
                return
