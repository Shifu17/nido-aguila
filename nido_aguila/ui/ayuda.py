"""Ventana de ayuda: temas a la izquierda y la guía paso a paso a la derecha.

No es modal: se puede dejar abierta junto al programa mientras se sigue la guía.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

from nido_aguila.paleta import MARINO, TEXTO
from nido_aguila.servicios import ayuda
from nido_aguila.ui.comun import boton, etiqueta

_ESTILO = f"""
body, p, li {{ color: {TEXTO}; font-size: 11pt; line-height: 135%; }}
h2 {{ color: {MARINO}; font-size: 17pt; }}
h3 {{ color: {MARINO}; font-size: 12pt; margin-top: 16px; }}
li {{ margin-bottom: 6px; }}
"""


class DialogoAyuda(QDialog):
    def __init__(self, padre: QWidget | None = None) -> None:
        super().__init__(padre)
        self.setWindowTitle("Ayuda — Nido Águila")
        self.resize(900, 640)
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
        self.temas.setFixedWidth(270)
        self.temas.setWordWrap(True)
        self.temas.currentItemChanged.connect(lambda *_: self._mostrar())
        self.texto = QTextBrowser()
        self.texto.setObjectName("textoAyuda")
        self.texto.document().setDefaultStyleSheet(_ESTILO)
        self.texto.document().setDocumentMargin(18)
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
        t = ayuda.tema(item.data(Qt.ItemDataRole.UserRole))
        self.texto.setHtml(f"<h2>{t.titulo}</h2>{t.html}")

    def ir(self, clave: str) -> None:
        """Muestra el tema de una sección del menú."""
        self.buscar.clear()
        buscada = ayuda.tema(clave).clave
        for i in range(self.temas.count()):
            item = self.temas.item(i)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == buscada:
                self.temas.setCurrentRow(i)
                return
