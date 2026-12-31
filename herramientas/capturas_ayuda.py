r"""Capturas de la ayuda: cada pantalla con datos ficticios y un número rojo sobre cada paso.

Las figuras y sus pasos están en `nido_aguila/servicios/ayuda.py` (FIGURAS); aquí, qué señala cada número.
Se guardan en `nido_aguila/recursos/ayuda/`. Vuelve a correrlo al cambiar una pantalla o sus pasos.

Uso:  .venv\Scripts\python herramientas\capturas_ayuda.py
Necesita la plataforma normal de ventanas (con QT_QPA_PLATFORM=offscreen el texto sale como cuadros).
"""
from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

os.environ["NIDO_CARPETA"] = tempfile.mkdtemp(prefix="nido_ayuda_")
os.environ["NIDO_SIN_ACTUALIZAR"] = "1"
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "herramientas"))

from PySide6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QMessageBox, QTabBar, QTableWidget,  # noqa: E402
                               QWidget)

import datos_prueba  # noqa: E402
from nido_aguila.datos.conexion import abrir, carpeta_datos  # noqa: E402
from nido_aguila.paleta import ROJO, TARJETA  # noqa: E402
from nido_aguila.red import atender  # noqa: E402
from nido_aguila.servicios import ayuda, carga, equipos, respaldo, usuarios  # noqa: E402
from nido_aguila.ui.estilos import QSS  # noqa: E402
from nido_aguila.ui.ventana_principal import VentanaPrincipal  # noqa: E402

SALIDA = RAIZ / "nido_aguila" / "recursos" / "ayuda"
ANCHO, ALTO = 1366, 768


def _visible(w: QWidget, raiz: QWidget) -> bool:
    return w.isVisibleTo(raiz) and w.width() > 0


def _buscar(v: VentanaPrincipal, raiz: QWidget, selector: str) -> list[QWidget]:
    """p.<selector> (solo dentro de la página abierta) · b:Texto (botón cuyo texto empieza así) · t / t1 (tabla visible) · tabs (pestañas) · w:Clase (primer widget
    de esa clase) · n:nombre (todos los de ese objectName) · a:ruta.desde.la.ventana"""
    tipo, _, valor = selector.partition(":")
    if tipo == "b":
        botones = [b for b in raiz.findChildren(QAbstractButton) if _visible(b, raiz)]
        hallado = next((b for b in botones if b.text().startswith(valor)), None)
        assert hallado is not None, f"No hay botón «{valor}»: {[b.text() for b in botones]}"
        return [hallado]
    if tipo.startswith("t") and tipo != "tabs":
        return [[t for t in raiz.findChildren(QTableWidget) if _visible(t, raiz)][int(tipo[1:] or 0)]]
    if tipo == "tabs":
        return [next(t for t in raiz.findChildren(QTabBar) if _visible(t, raiz))]
    if tipo == "w":
        return [next(w for w in raiz.findChildren(QWidget) if type(w).__name__ == valor and _visible(w, raiz))]
    if tipo == "n":
        return [w for w in raiz.findChildren(QWidget, valor) if _visible(w, raiz)]
    if tipo == "a":
        obj: object = v
        for parte in valor.split("."):
            obj = getattr(obj, parte)
        assert isinstance(obj, QWidget)
        return [obj]
    raise ValueError(selector)



def _zona(v: VentanaPrincipal, raiz: QWidget, selectores: str) -> QRect:
    zona = QRect()
    for selector in selectores.split("|"):
        donde = raiz
        if selector.startswith("p."):            # solo dentro de la página, no en el menú lateral
            donde, selector = v.paginas.currentWidget(), selector[2:]
        for w in _buscar(v, donde, selector):
            zona = zona.united(QRect(w.mapTo(raiz, QPoint(0, 0)), w.size()))
    assert not zona.isEmpty(), selectores
    return zona


def marcar(v: VentanaPrincipal, raiz: QWidget, archivo: str, selectores: list[str]) -> None:
    for _ in range(4):
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
    zonas = [_zona(v, raiz, s) for s in selectores]
    imagen = raiz.grab()
    escala = imagen.devicePixelRatio()
    p = QPainter(imagen)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rojo = QColor(ROJO)
    for zona in zonas:
        p.setPen(QPen(rojo, 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(zona.adjusted(-3, -3, 3, 3), 8, 8)
    fuente = QFont("Segoe UI", 11)
    fuente.setBold(True)
    p.setFont(fuente)
    for numero, zona in enumerate(zonas, start=1):
        # En la esquina de arriba a la derecha: a la izquierda están los números de paso de las pantallas.
        centro = QPoint(min(raiz.width() - 16, zona.right() + 2), max(15, zona.top() - 2))
        p.setPen(QPen(QColor(TARJETA), 2))
        p.setBrush(rojo)
        p.drawEllipse(centro, 14, 14)
        p.setPen(QColor(TARJETA))
        p.drawText(QRect(centro.x() - 14, centro.y() - 14, 28, 28), Qt.AlignmentFlag.AlignCenter, str(numero))
    p.end()
    imagen.setDevicePixelRatio(escala)
    imagen.save(str(SALIDA / archivo))
    print(SALIDA / archivo)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    for nombre in ("information", "warning", "critical"):
        setattr(QMessageBox, nombre, staticmethod(lambda *_a, **_k: QMessageBox.StandardButton.Ok))
    datos_prueba.crear(carpeta_datos())
    con = abrir()
    admin = usuarios.iniciar_sesion(con, "oscar", "secreta1")
    # Nada de esta computadora en las capturas: nombre, direcciones y la otra PC son de ejemplo.
    atender.nombre_equipo = lambda: "CAJA-PRINCIPAL"
    atender.direcciones = lambda: ["192.168.1.20"]
    original = atender.iniciar
    atender.iniciar = lambda ruta, host="", puerto=0: original(ruta, "127.0.0.1", 0)
    equipos.registrar_equipo(con, admin, "Caja 2")

    v = VentanaPrincipal(con, admin)
    v.resize(ANCHO, ALTO)
    v.show()
    SALIDA.mkdir(parents=True, exist_ok=True)

    def pagina(clave: str, pestana: int | None = None) -> QWidget:
        v.ir(clave)
        p = v.paginas.currentWidget()
        if pestana is not None:
            p.pestanas.setCurrentIndex(pestana)  # type: ignore[attr-defined]
        QApplication.processEvents()
        return p

    def elegir(raiz: QWidget, n: int = 0, fila: int = 0) -> None:
        t = [t for t in raiz.findChildren(QTableWidget) if _visible(t, raiz)][n]
        if t.rowCount() > fila:
            t.selectRow(fila)
            t.setCurrentCell(fila, 0)

    def cobro_familia(p: QWidget) -> None:
        c = v.cobro.cobrar
        c.tutor.setCurrentIndex(c.tutor.findData(c.familias[0].tutor_id))
        QApplication.processEvents()
        c._marca(0).setCheckState(Qt.CheckState.Checked)
        if c.metodo.currentData() == "efectivo":
            c.recibido.setText("1000")

    def generar_mes(p: QWidget) -> None:
        g = v.cargos.generar
        for i in range(g.periodo.count()):
            g.periodo.setCurrentIndex(i)
            QApplication.processEvents()
            if not g.generar.text().startswith("Generar 0"):
                return

    def carga_revisada(p: QWidget) -> None:
        from openpyxl import load_workbook
        ruta = carga.crear_plantilla(con, Path(os.environ["NIDO_CARPETA"]) / "plantilla.xlsx")
        libro = load_workbook(ruta)
        hoja = libro[carga.HOJA]
        claves = [c.clave for c in carga.COLUMNAS]
        from datetime import datetime
        for fila, datos in enumerate(({"nombre": "Diego Herrera Ruiz", "nacimiento": datetime(2016, 5, 2),
                                       "tutor": "Paola Ruiz", "telefono": "8447771122"},
                                      {"nombre": "Emilia Herrera Ruiz", "nacimiento": datetime(2014, 1, 20),
                                       "tutor": "Paola Ruiz", "telefono": "8447771122"},
                                      {"nombre": "Tomás Vega", "nacimiento": datetime(2015, 9, 9), "tutor": "Raúl Vega",
                                       "telefono": "84412"}), start=3):
            for clave, valor in datos.items():
                hoja.cell(fila, claves.index(clave) + 1).value = valor  # type: ignore[assignment]
        libro.save(ruta)
        v.carga.revisar(ruta)

    def respaldos(p: QWidget) -> None:
        respaldo.automatico(con)
        respaldo.respaldar_manual(con, admin)
        v.respaldos.respaldos.cargar()
        elegir(p)

    def computadoras(p: QWidget) -> None:
        c = v.ajustes.computadoras
        c.permitir.setChecked(True)
        c.generar.click()
        elegir(p, 0)

    def impresora(_p: QWidget) -> None:
        i = v.ajustes.impresora
        i.usar.setChecked(True)
        i.impresora.clear()
        i._elegir("POS-80")

    # archivo → (sección del menú, pestaña, preparar, raíz: "ventana" o la página, qué señala cada paso)
    Preparar = Callable[[QWidget], None] | None
    planes: dict[str, tuple[str, int | None, Preparar, str, list[str]]] = {
        "inicio.png": ("inicio", None, None, "ventana",
                       ["b:Inicio|b:Ajustes", "n:pendientes", "n:indicador", "p.b:Nuevo jugador|p.b:Enviar avisos|p.b:Cobrar",
                        "b:Ayuda de esta pantalla"]),
        "cobro_1.png": ("cobro", 0, None, "pagina", ["a:cobro.cobrar.tutor", "a:cobro.cobrar.tabla_familias",
                                                     "b:Cobrar a esta familia"]),
        "cobro_2.png": ("cobro", 0, cobro_familia, "pagina",
                        ["a:cobro.cobrar.tabla", "a:cobro.cobrar.metodo|a:cobro.cobrar.recibido",
                         "a:cobro.cobrar.cobrar"]),
        "recargos.png": ("ajustes", 3, None, "pagina",
                         ["a:ajustes.recargos.activo",
                          "a:ajustes.recargos.dia1|a:ajustes.recargos.monto2|a:ajustes.recargos.desde",
                          "b:Guardar recargos"]),
        "avisos.png": ("avisos", 0, lambda p: elegir(p), "pagina",
                       ["b:Vence pronto|b:Ya venció", "t", "w:QPlainTextEdit", "b:Abrir WhatsApp"]),
        "jugadores.png": ("jugadores", 0, lambda p: elegir(p), "pagina",
                          ["w:QLineEdit", "b:Inscribir jugador", "t", "b:Reingreso|b:Dar de baja"]),
        "carga.png": ("carga", None, carga_revisada, "pagina",
                      ["b:Descargar plantilla", "b:Elegir archivo", "t", "b:Cargar"]),
        "documentos.png": ("documentos", None, lambda p: (elegir(p), elegir(p, 1)), "pagina",
                           ["w:QLineEdit|b:Solo a los que", "t", "t1|b:Marcar entregado|b:Marcar como faltante"]),
        "cargos.png": ("cargos", 0, generar_mes, "pagina", ["a:cargos.generar.periodo", "t", "a:cargos.generar.generar"]),
        "uniformes.png": ("uniformes", 0, lambda p: elegir(p), "pagina", ["b:Nuevo pedido", "t", "b:Entregar", "tabs"]),
        "utileria.png": ("utileria", 0, lambda p: elegir(p), "pagina", ["t", "b:Entrada|b:Prestar", "tabs"]),
        "reportes.png": ("reportes", None, lambda p: _buscar(v, p, "b:Ver reporte")[0].click(), "pagina",
                         ["w:QComboBox", "w:CampoFecha", "b:Ver reporte", "b:Guardar en Excel|b:Guardar PDF"]),
        "ajustes.png": ("ajustes", 0, None, "pagina", ["tabs", "b:Guardar cambios"]),
        "computadoras.png": ("ajustes", 8, computadoras, "pagina",
                             ["a:ajustes.computadoras.enlazar", "a:ajustes.computadoras.permitir", "a:ajustes.computadoras.estado",
                              "a:ajustes.computadoras.generar|a:ajustes.computadoras.codigo",
                              "b:Desvincular|a:ajustes.computadoras.tabla"]),
        "impresora.png": ("ajustes", 9, impresora, "pagina",
                          ["a:ajustes.impresora.usar",
                           "a:ajustes.impresora.impresora|a:ajustes.impresora.papel|a:ajustes.impresora.copias",
                           "a:ajustes.impresora.probar", "a:ajustes.impresora.guardar"]),
        "respaldos.png": ("respaldos", None, respaldos, "pagina",
                          ["t", "b:Respaldar ahora", "b:Elegir USB", "b:Restaurar…", "a:respaldos.respaldos.ver", "b:Guardar copia en",
                           "b:Restablecer"]),
    }
    figuras = {f.archivo: f for t in ayuda.TEMAS for f in t.figuras}
    assert set(figuras) == set(planes), set(figuras) ^ set(planes)
    for archivo, (clave, pestana, preparar, raiz, selectores) in planes.items():
        assert len(selectores) == len(figuras[archivo].pasos), archivo
        p = pagina(clave, pestana)
        if preparar is not None:
            preparar(p)
        marcar(v, v if raiz == "ventana" else p, archivo, selectores)
    atender.detener()
    v.close()
    con.close()


if __name__ == "__main__":
    main()
