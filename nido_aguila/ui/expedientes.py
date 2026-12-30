"""Pantalla de Documentos: qué papeles entregó cada jugador, cuáles faltan y sus escaneos.

(`ui/documentos.py` es otra cosa: convierte HTML en PDF e imprime.)
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout,
                               QWidget)

from nido_aguila.servicios import documentos
from nido_aguila.servicios.ajustes import listar_categorias
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import FilaJugador
from nido_aguila.servicios.texto import cuenta
from nido_aguila.servicios.tiempo import fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui import campos
from nido_aguila.ui.comun import (CampoFecha, ajustar_columnas, barra, boton, celda, confirmar,
                                  dato_seleccionado, encabezado, error, etiqueta, paso, tabla)
from nido_aguila.ui.documentos import abrir_archivo
from nido_aguila.ui.estilos import ROJO, SUAVE, VERDE


class PanelDocumentos(QWidget):
    """Los documentos de un jugador, con los botones para registrarlos."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion, al_cambiar: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.con, self.sesion, self.al_cambiar = con, sesion, al_cambiar
        self.fila: FilaJugador | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(10)
        self.nombre = etiqueta("", "contador")
        caja.addWidget(self.nombre)
        self.tabla = tabla(["Documento", "Estado", "Archivo"])
        self.tabla.doubleClicked.connect(lambda _i: self._doble_clic())
        self.tabla.currentCellChanged.connect(lambda *_: self._botones())
        caja.addWidget(self.tabla, 1)
        self.fecha = CampoFecha(hoy())
        fila = QHBoxLayout()
        fila.addWidget(etiqueta("Fecha de entrega"))
        fila.addWidget(self.fecha)
        fila.addStretch()
        caja.addLayout(fila)
        self.entregado, self.adjuntar = boton("Marcar entregado", "primario"), boton("Adjuntar archivo…")
        self.abrir, self.quitar = boton("Abrir archivo"), boton("Marcar como faltante", "peligro")
        self.adjuntar.setToolTip("PDF, JPG o PNG de hasta 10 MB. El programa guarda su propia copia.")
        self.entregado.clicked.connect(lambda: self._registrar(None))
        self.adjuntar.clicked.connect(self._adjuntar)
        self.abrir.clicked.connect(self._abrir)
        self.quitar.clicked.connect(self._quitar)
        caja.addLayout(barra(self.entregado, self.adjuntar))
        caja.addLayout(barra(self.abrir, self.quitar))
        self.poner(None)

    def poner(self, fila: FilaJugador | None) -> None:
        self.fila = fila
        self.cargar()

    def cargar(self) -> None:
        elegido = self.tabla.currentRow()
        if self.fila is None:
            self.nombre.setText("")
            self.tabla.poner_vacio("Elige un jugador de la lista.", "Aquí aparecen sus documentos.",
                                   icono_="folder-open")
            self.tabla.setRowCount(0)
            self._botones()
            return
        j = self.fila.jugador
        self.nombre.setText(f"#{j.numero} {j.nombre} · {self.fila.categoria}")
        suyos = documentos.de_jugador(self.con, j.id)
        # Un tipo desactivado se sigue viendo si el jugador ya lo había entregado.
        tipos = [t for t in documentos.listar_tipos(self.con) if t.activo or t.id in suyos]
        self.tabla.setRowCount(len(tipos))
        for i, t in enumerate(tipos):
            d = suyos.get(t.id or 0)
            self.tabla.setItem(i, 0, celda(t.nombre, dato=t))
            if d is None:
                self.tabla.setItem(i, 1, celda("Falta", estado="falta"))
            else:
                self.tabla.setItem(i, 1, celda(f"Entregado {fecha_corta(d.entregado)}", estado="entregado",
                                               ayuda=f"Lo registró {d.usuario}" if d.usuario else ""))
            self.tabla.setItem(i, 2, celda("Escaneado" if d and d.archivo else "—",
                                           color="" if d and d.archivo else SUAVE))
        ajustar_columnas(self.tabla)
        self.tabla.poner_vacio("No hay documentos que pedir.",
                               "Un administrador los da de alta en «Ajustes», pestaña «Documentos».", icono_="inbox")
        if 0 <= elegido < len(tipos):
            self.tabla.selectRow(elegido)
        self._botones()

    def _tipo(self) -> documentos.TipoDocumento | None:
        t = dato_seleccionado(self.tabla)
        return t if isinstance(t, documentos.TipoDocumento) else None

    def _documento(self) -> documentos.Documento | None:
        t = self._tipo()
        if self.fila is None or t is None or t.id is None:
            return None
        return documentos.de_jugador(self.con, self.fila.jugador.id).get(t.id)

    def _botones(self) -> None:
        elegido, d = self._tipo() is not None and self.fila is not None, self._documento()
        self.entregado.setEnabled(elegido)
        self.adjuntar.setEnabled(elegido)
        self.abrir.setEnabled(d is not None and d.archivo is not None)
        self.quitar.setEnabled(d is not None)

    def _listo(self) -> None:
        self.cargar()
        if self.al_cambiar:
            self.al_cambiar()

    def _registrar(self, archivo: str | None) -> None:
        t = self._tipo()
        if self.fila is None or t is None or t.id is None:
            return
        try:
            documentos.registrar_documento(self.con, self.sesion, self.fila.jugador.id, t.id,
                                           self.fecha.fecha("la fecha de entrega"), archivo)
        except (ErrorUsuario, ValueError) as e:
            error(self, str(e))
            return
        except OSError as e:
            error(self, f"No se pudo copiar el archivo: {e}")
            return
        self._listo()

    def _adjuntar(self) -> None:
        archivo, _ = QFileDialog.getOpenFileName(self, "Elige el documento escaneado", "",
                                                 "Documentos (*.pdf *.jpg *.jpeg *.png)")
        if archivo:
            self._registrar(archivo)

    def _abrir(self) -> None:
        t = self._tipo()
        if self.fila is None or t is None or t.id is None:
            return
        try:
            ruta = documentos.ruta_archivo(self.con, self.sesion, self.fila.jugador.id, t.id)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        abrir_archivo(ruta)

    def _doble_clic(self) -> None:
        d = self._documento()
        if d is not None and d.archivo:
            self._abrir()

    def _quitar(self) -> None:
        d = self._documento()
        if self.fila is None or d is None:
            return
        if not confirmar(self, f"¿Marcar «{d.tipo}» como faltante para {self.fila.jugador.nombre}?"):
            return
        try:
            documentos.quitar_documento(self.con, self.sesion, self.fila.jugador.id, d.tipo_id)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self._listo()


class DialogoDocumentos(QDialog):
    """Los documentos de un jugador, desde la pantalla de Jugadores."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, fila: FilaJugador) -> None:
        super().__init__(padre)
        self.setWindowTitle(f"Documentos de {fila.jugador.nombre}")
        self.resize(560, 460)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 16)
        self.panel = PanelDocumentos(con, sesion)
        self.panel.poner(fila)
        caja.addWidget(self.panel, 1)
        cerrar = boton("Cerrar")
        cerrar.clicked.connect(self.accept)
        fila_cerrar = QHBoxLayout()
        fila_cerrar.addStretch()
        fila_cerrar.addWidget(cerrar)
        caja.addLayout(fila_cerrar)


class PaginaDocumentos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Documentos", "Qué papeles entregó cada jugador y cuáles le faltan.")
        caja.setSpacing(12)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(18)
        izquierda = QVBoxLayout()
        izquierda.setSpacing(10)
        izquierda.addWidget(paso(1, "Elige al jugador"))
        self.buscar = campos.limitar(QLineEdit(), campos.NOMBRE)
        self.buscar.setPlaceholderText("Nombre, número, tutor, teléfono o CURP")
        self.buscar.setClearButtonEnabled(True)
        self.categoria = QComboBox()
        self.faltantes = QCheckBox("Solo a los que les falta algo")
        self.contador = etiqueta("", "contador")
        self.contador.setWordWrap(False)
        filtros = QHBoxLayout()
        filtros.addWidget(self.buscar, 1)
        filtros.addWidget(self.categoria)
        filtros.addWidget(self.faltantes)
        izquierda.addLayout(filtros)
        self.tabla = tabla(["Jugador", "Categoría", "Entregados", "Le falta"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        izquierda.addWidget(self.tabla, 1)
        izquierda.addWidget(self.contador)
        cuerpo.addLayout(izquierda, 3)
        derecha = QVBoxLayout()
        derecha.setSpacing(10)
        derecha.addWidget(paso(2, "Registra sus documentos"))
        self.panel = PanelDocumentos(con, sesion, self.cargar)
        derecha.addWidget(self.panel, 1)
        cuerpo.addLayout(derecha, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar_categorias()
        self.buscar.textChanged.connect(self.cargar)
        self.categoria.currentIndexChanged.connect(self.cargar)
        self.faltantes.toggled.connect(self.cargar)
        self.cargar()

    def cargar_categorias(self) -> None:
        elegida = self.categoria.currentData()
        self.categoria.blockSignals(True)
        self.categoria.clear()
        self.categoria.addItem("Todas las categorías", None)
        for c in listar_categorias(self.con, solo_activas=True):
            self.categoria.addItem(c.nombre, c.id)
        self.categoria.setCurrentIndex(max(0, self.categoria.findData(elegida)))
        self.categoria.blockSignals(False)

    def cargar(self, *_args) -> None:
        antes = self.panel.fila.jugador.id if self.panel.fila else None
        lista = documentos.resumen(self.con, self.buscar.text(), self.categoria.currentData(),
                                   self.faltantes.isChecked())
        activos = len(documentos.listar_tipos(self.con, solo_activos=True))
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(lista))
        elegida = -1
        for i, d in enumerate(lista):
            f = d.fila
            if f.jugador.id == antes:
                elegida = i
            self.tabla.setItem(i, 0, celda(f.jugador.nombre, dato=f, ayuda=f"#{f.jugador.numero} · tutor {f.tutor}"))
            self.tabla.setItem(i, 1, celda(f.categoria + (f" · {f.grupo}" if f.grupo else "")))
            self.tabla.setItem(i, 2, celda(f"{activos - len(d.faltan)} de {activos}"))
            faltan = ", ".join(d.faltan)
            if faltan:
                self.tabla.setItem(i, 3, celda(faltan, color=ROJO, ayuda=faltan, orden=len(d.faltan)))
            else:
                self.tabla.setItem(i, 3, celda("Completo", estado="entregado", orden=0))
        ajustar_columnas(self.tabla, maximos={0: 240}, estirar=3)
        if self.buscar.text().strip() or self.categoria.currentData() is not None or self.faltantes.isChecked():
            self.tabla.poner_vacio("Ningún jugador coincide.", "Prueba con otra búsqueda o quita los filtros.",
                                   icono_="search")
        else:
            self.tabla.poner_vacio("Todavía no hay jugadores inscritos.", icono_="users")
        self.tabla.setCurrentCell(elegida, 0 if elegida >= 0 else -1)
        self.tabla.blockSignals(False)
        incompletos = sum(1 for d in lista if d.faltan)
        n = len(lista)
        self.contador.setText(f"{cuenta(n, 'jugador')} · {incompletos} con documentos pendientes")
        if elegida < 0:
            self.panel.poner(None)

    def _elegir(self) -> None:
        f = dato_seleccionado(self.tabla)
        self.panel.poner(f if isinstance(f, FilaJugador) else None)

    def al_dia(self) -> None:
        self.cargar()
        self.panel.cargar()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        self.cargar_categorias()
        self.cargar()
        self.panel.cargar()
        super().showEvent(evento)
