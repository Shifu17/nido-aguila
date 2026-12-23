"""Carga masiva: descargar la plantilla de Excel, revisarla en pantalla y registrar a todos de una vez."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from nido_aguila.servicios import carga
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui.comun import (ajustar_columnas, aviso, barra, boton, celda, confirmar, encabezado, error,
                                  etiqueta, paso, tabla)
from nido_aguila.ui.documentos import abrir_archivo
from nido_aguila.ui.estilos import NARANJA, ROJO, SUAVE, VERDE


def _n(cuantos: int, uno: str, varios: str) -> str:
    return f"{cuantos} {uno if cuantos == 1 else varios}"


class PaginaCarga(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.revision: carga.Revision | None = None
        self.cargada = False
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Carga masiva", "Registra a muchos jugadores y a sus tutores de una vez, desde Excel.", "carga")
        caja.setSpacing(12)

        caja.addWidget(paso(1, "Descarga la plantilla y llénala en Excel"))
        plantilla = boton("Descargar plantilla…")
        plantilla.clicked.connect(self._plantilla)
        fila = QHBoxLayout()
        fila.setSpacing(14)
        fila.addWidget(plantilla)
        fila.addWidget(etiqueta("Un renglón por jugador, con los datos de su tutor a cargo. Los hermanos repiten el "
                                "nombre y el teléfono del tutor. Trae las instrucciones en otra hoja.", "ayuda"), 1)
        caja.addLayout(fila)

        caja.addWidget(paso(2, "Sube el archivo y revisa"))
        self.elegir = boton("Elegir archivo…")
        self.elegir.clicked.connect(self._elegir)
        self.resumen = etiqueta("Todavía no se guarda nada: primero se revisa cada renglón.", "contador")
        self.solo_problemas = QCheckBox("Solo los que tienen problemas")
        self.solo_problemas.toggled.connect(self._mostrar)
        fila = QHBoxLayout()
        fila.setSpacing(14)
        fila.addWidget(self.elegir)
        fila.addWidget(self.resumen, 1)
        fila.addWidget(self.solo_problemas)
        caja.addLayout(fila)
        self.tabla = tabla(["Renglón", "Jugador", "Nacimiento", "Categoría", "No.", "Tutor", "Resultado"])
        caja.addWidget(self.tabla, 1)

        caja.addWidget(paso(3, "Carga a los jugadores"))
        self.cargar = boton("Cargar jugadores", "primario")
        self.cargar.clicked.connect(self._cargar)
        self.nota = etiqueta("Antes de guardar se hace un respaldo.", "ayuda")
        self.nota.setWordWrap(False)
        caja.addLayout(barra(self.cargar, self.nota))
        self._mostrar()

    def _carpeta(self) -> str:
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)

    def _plantilla(self) -> None:
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar la plantilla", str(
            Path(self._carpeta()) / "Plantilla jugadores y tutores.xlsx"), "Excel (*.xlsx)")
        if not ruta:
            return
        try:
            creada = carga.crear_plantilla(self.con, Path(ruta).with_suffix(".xlsx"))
        except OSError as e:
            error(self, f"No se pudo guardar la plantilla (¿está abierta en Excel?).\n\n{e}")
            return
        abrir_archivo(creada)

    def _elegir(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Elige la plantilla llena", self._carpeta(), "Excel (*.xlsx)")
        if ruta:
            self.revisar(Path(ruta))

    def revisar(self, ruta: Path) -> None:
        self.revision, self.cargada = None, False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        problema = ""
        try:
            self.revision = carga.revisar(self.con, self.sesion, ruta)
        except ErrorUsuario as e:
            problema = str(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.solo_problemas.setChecked(False)
        self._mostrar()
        if problema:
            error(self, problema)

    def _mostrar(self) -> None:
        r = self.revision
        nuevos = len(r.con_estado(carga.NUEVO)) if r else 0
        self.cargar.setEnabled(nuevos > 0 and not self.cargada)
        self.cargar.setText(f"Cargar {_n(nuevos, 'jugador', 'jugadores')}" if nuevos and not self.cargada
                            else "Cargar jugadores")
        problemas = len(r.con_estado(carga.PROBLEMA)) if r else 0
        self.solo_problemas.setVisible(problemas > 0)
        if r is None:
            self.resumen.setText("Todavía no se guarda nada: primero se revisa cada renglón.")
            self.tabla.setRowCount(0)
            return
        ya = len(r.con_estado(carga.YA_ESTA))
        partes = [("Se cargaron " if self.cargada else "Listos: ") + _n(nuevos, "jugador", "jugadores")
                  + f" y {_n(r.tutores_nuevos, 'tutor nuevo', 'tutores nuevos')}"]
        if ya:
            partes.append(f"{ya} ya registrado{'s' if ya != 1 else ''}")
        if problemas:
            partes.append(f"{problemas} con problemas")
        self.resumen.setText(f"{r.archivo} · " + " · ".join(partes))
        filas = r.con_estado(carga.PROBLEMA) if self.solo_problemas.isChecked() else r.filas
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            if f.estado == carga.NUEVO:
                texto = f.mensaje or ("Cargado" if self.cargada else "Listo")
                color = NARANJA if f.mensaje else VERDE
            else:
                texto, color = f.mensaje, SUAVE if f.estado == carga.YA_ESTA else ROJO
            d = f.datos
            for col, valor in enumerate((str(f.renglon), d["nombre"], d["nacimiento"], f.categoria or d["categoria"],
                                         str(f.numero or d["numero"]), d["tutor"])):
                self.tabla.setItem(i, col, celda(valor))
            self.tabla.setItem(i, 6, celda(texto, color=color, ayuda=texto))
        ajustar_columnas(self.tabla, maximos={1: 230, 3: 130, 5: 210})

    def _cargar(self) -> None:
        r = self.revision
        if r is None or self.cargada:
            return
        problemas = len(r.con_estado(carga.PROBLEMA))
        pregunta = (f"¿Registrar {_n(len(r.con_estado(carga.NUEVO)), 'jugador', 'jugadores')} y "
                    f"{_n(r.tutores_nuevos, 'tutor nuevo', 'tutores nuevos')}?")
        if problemas:
            pregunta += (f"\n\n{_n(problemas, 'renglón tiene', 'renglones tienen')} problemas y no se cargará"
                         f"{'n' if problemas != 1 else ''}. Corrígelos en el archivo y súbelo otra vez: los que ya "
                         "quedaron no se repiten.")
        if not confirmar(self, pregunta):
            return
        try:
            self.revision = carga.cargar(self.con, self.sesion, r)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargada = True
        self._mostrar()
        aviso(self, f"Se registró a {_n(len(self.revision.con_estado(carga.NUEVO)), 'jugador', 'jugadores')}. "
                    "Si falta la mensualidad del mes, genérala en «Mensualidades».")
