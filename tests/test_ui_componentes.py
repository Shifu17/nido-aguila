"""Piezas compartidas de la interfaz: tabla ordenable, estado vacío, etiquetas de estado, menú y ayuda (F1)."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

from nido_aguila.paleta import COLOR_ESTADO
from nido_aguila.servicios import cargos as cg
from nido_aguila.ui.comun import ROL_ESTADO, celda, clave_orden, icono, tabla
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.ventana_principal import VentanaPrincipal


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


def _llenar(t, filas):
    t.setRowCount(len(filas))
    for i, fila in enumerate(filas):
        for j, texto in enumerate(fila):
            t.setItem(i, j, celda(texto, dato=fila if j == 0 else None))


def _item(t, fila, col):
    item = t.item(fila, col)
    assert item is not None
    return item


def _columna(t, col):
    return [_item(t, i, col).text() for i in range(t.rowCount())]


# --- Orden ---------------------------------------------------------------------------------------

def test_clave_de_orden_entiende_montos_fechas_numeros_y_acentos():
    assert clave_orden("$1,620.00") > clave_orden("$200.00")          # como número, no como letras
    assert clave_orden("$13,000.00") > clave_orden("$1,620.00")
    assert clave_orden("05/11/2026") > clave_orden("29/12/2025")
    assert clave_orden("Vencido el 01/11/2026") < clave_orden("Vencido el 02/11/2026")
    assert clave_orden("10") > clave_orden("9")
    assert clave_orden("Álvaro") < clave_orden("ana") < clave_orden("Zoe")
    assert clave_orden("—") < clave_orden("$0.00")                     # vacíos primero


def test_la_tabla_no_cambia_el_orden_hasta_que_lo_piden(app):
    t = tabla(["Nombre", "Debe"])
    _llenar(t, [("Zoe", "$1,620.00"), ("Álvaro", "$200.00"), ("ana", "$13,000.00")])
    app.processEvents()
    assert _columna(t, 0) == ["Zoe", "Álvaro", "ana"]                  # el orden del servicio
    t.sortItems(1, Qt.SortOrder.DescendingOrder)
    assert _columna(t, 1) == ["$13,000.00", "$1,620.00", "$200.00"]
    t.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
    assert _columna(t, 0) == ["Álvaro", "ana", "Zoe"]


def test_al_volver_a_llenar_se_conserva_el_orden_elegido(app):
    t = tabla(["Nombre", "Debe"])
    _llenar(t, [("Beto", "$5.00"), ("Ana", "$9.00")])
    t.horizontalHeader().setSortIndicator(1, Qt.SortOrder.DescendingOrder)
    _llenar(t, [("Luis", "$5.00"), ("Sofía", "$50.00"), ("Mateo", "$7.00")])
    assert _columna(t, 0) == ["Luis", "Sofía", "Mateo"]                # mientras se llena, sin reordenar
    app.processEvents()
    assert _columna(t, 0) == ["Sofía", "Mateo", "Luis"]
    assert _item(t, 0, 0).data(Qt.ItemDataRole.UserRole) == ("Sofía", "$50.00")   # el dato viaja con su fila


def test_tabla_no_ordenable_para_las_que_se_editan(app):
    t = tabla(["Cargo", "A pagar"], ordenable=False)
    assert not t.isSortingEnabled()
    _llenar(t, [("B", "$1.00"), ("A", "$2.00")])
    app.processEvents()
    assert _columna(t, 0) == ["B", "A"]


def test_montos_a_la_derecha_con_su_encabezado(app):
    t = tabla(["Tutor", "Debe"])
    _llenar(t, [("Ana", "$1,620.00")])
    assert _item(t, 0, 1).textAlignment() & Qt.AlignmentFlag.AlignRight
    assert not _item(t, 0, 0).textAlignment() & Qt.AlignmentFlag.AlignRight
    app.processEvents()
    encabezado = t.horizontalHeaderItem(1)
    assert encabezado is not None and encabezado.textAlignment() & Qt.AlignmentFlag.AlignRight


def test_estado_vacio_con_su_accion(app):
    t = tabla(["Tutor", "Debe"])
    pulsado = []
    t.poner_vacio("Nadie debe.", "Todo al corriente.", "Cobrar", lambda: pulsado.append(True))
    assert t.vacio.isVisibleTo(t) and t.vacio.texto.text() == "Nadie debe."
    t.vacio.accion.click()
    assert pulsado == [True]
    _llenar(t, [("Ana", "$5.00")])
    assert not t.vacio.isVisibleTo(t)
    t.setRowCount(0)
    assert t.vacio.isVisibleTo(t)


def test_sin_mensaje_no_se_ve_estado_vacio(app):
    t = tabla(["Tutor"])
    t.setRowCount(0)
    assert not t.vacio.isVisibleTo(t)


def test_celda_de_estado_lleva_color_y_texto():
    c = celda("Por vencer", estado="pendiente")
    assert c.data(ROL_ESTADO) == "pendiente" and c.text() == "Por vencer"
    assert c.foreground().color().name() == COLOR_ESTADO["pendiente"]


def test_el_estado_pendiente_se_llama_por_vencer():
    assert cg.ESTADOS["pendiente"] == "Por vencer"
    assert cg.ESTADOS["vencido"] == "Vencido" and cg.ESTADOS["pagado"] == "Pagado"


def test_iconos_del_menu_existen():
    for nombre in ("house", "hand-coins", "users", "message-circle", "calendar-check", "shirt", "package",
                   "folder-open", "chart-column", "file-spreadsheet", "hard-drive", "settings", "circle-help"):
        assert not icono(nombre).isNull(), nombre


# --- Menú y ayuda ---------------------------------------------------------------------------------

def test_menu_por_grupos_y_rol(con, admin, cajero):
    v = VentanaPrincipal(con, admin)
    grupos = [e.text() for e in v.findChildren(type(v.nombre_usuario)) if e.objectName() == "grupoMenu"]
    assert grupos == ["DÍA A DÍA", "ADMINISTRACIÓN", "SISTEMA"]
    assert all(not b.icon().isNull() for b in v.botones.values())
    assert v.nombre_usuario.text() == "Oscar Elías" and v.rol_usuario.text() == "Administrador"
    v.close()
    v = VentanaPrincipal(con, cajero)
    grupos = [e.text() for e in v.findChildren(type(v.nombre_usuario)) if e.objectName() == "grupoMenu"]
    assert grupos == ["DÍA A DÍA", "ADMINISTRACIÓN"]                  # carga, respaldos y ajustes: solo admin
    assert {"carga", "respaldos", "ajustes"}.isdisjoint(v.botones)
    v.close()


def test_una_sola_ayuda_y_sigue_a_la_pantalla(con, admin):
    v = VentanaPrincipal(con, admin)
    ayudas = [b for b in v.findChildren(QPushButton) if "Ayuda" in b.text()]
    assert len(ayudas) == 1 and ayudas[0].objectName() == "botonAyuda"
    v.ir("respaldos")
    v.mostrar_ayuda()
    assert v.ayuda is not None and v.ayuda.temas.currentItem().data(Qt.ItemDataRole.UserRole) == "respaldos"
    v.buscador.setText("zzz")                                          # el buscador: ayuda del inicio
    v.mostrar_ayuda()
    assert v.ayuda.temas.currentItem().data(Qt.ItemDataRole.UserRole) == "inicio"
    v.close()


def test_las_tablas_que_se_editan_no_se_ordenan(con, admin):
    v = VentanaPrincipal(con, admin)
    assert not v.cobro.cobrar.tabla.ordenable                          # cada renglón es un adeudo por posición
    assert not v.cobro.cobrar.tabla.isSortingEnabled()
    assert v.cobro.cobrar.tabla_familias.ordenable and v.jugadores.jugadores.tabla.ordenable
    v.close()


def test_botones_de_un_renglon_se_activan_al_elegirlo(app):
    from nido_aguila.ui.comun import boton, segun_seleccion
    t = tabla(["Nombre", "Estado"])
    _llenar(t, [("Ana", "activo"), ("Luis", "baja")])
    editar, baja = boton("Editar"), boton("Dar de baja", "peligro")
    segun_seleccion(t, editar)
    segun_seleccion(t, baja, cuando=lambda fila: isinstance(fila, tuple) and fila[1] == "activo")
    assert not editar.isEnabled() and not baja.isEnabled()
    assert editar.toolTip() == "Primero elige un renglón de la lista"
    t.selectRow(0)
    assert editar.isEnabled() and baja.isEnabled()
    t.selectRow(1)                                 # ya está de baja: no se puede dar de baja otra vez
    assert editar.isEnabled() and not baja.isEnabled()
    t.clearSelection()
    assert not editar.isEnabled()


def test_columna_que_se_estira_deja_ver_las_demas_completas(app):
    from PySide6.QtWidgets import QHeaderView

    from nido_aguila.ui.comun import ajustar_columnas
    t = tabla(["Jugador", "Concepto", "Estado"])
    t.resize(500, 300)
    _llenar(t, [("Ana", "Mensualidad de diciembre con un texto muy largo " * 4, "Ya generado")])
    ajustar_columnas(t, estirar=1)
    encabezado = t.horizontalHeader()
    assert encabezado.sectionResizeMode(1) == QHeaderView.ResizeMode.Stretch
    assert encabezado.sectionResizeMode(2) == QHeaderView.ResizeMode.Interactive
    assert not encabezado.stretchLastSection()


def test_jugadores_dar_de_baja_solo_a_los_activos(con, admin, datos):
    from nido_aguila.servicios import jugadores as svc
    from nido_aguila.ui.jugadores import PestanaJugadores
    p = PestanaJugadores(con, admin, lambda: None)
    baja = next(b for b in p.findChildren(QPushButton) if b.text() == "Dar de baja")
    reingreso = next(b for b in p.findChildren(QPushButton) if b.text() == "Reingreso")
    assert not baja.isEnabled() and not reingreso.isEnabled()
    fila = next(i for i in range(p.tabla.rowCount())
                if isinstance(d := _item(p.tabla, i, 0).data(Qt.ItemDataRole.UserRole), svc.FilaJugador)
                and d.jugador.estatus == "activo")
    p.tabla.selectRow(fila)
    assert baja.isEnabled() and not reingreso.isEnabled()


def test_jugadores_sin_coincidencias_ofrece_limpiar_filtros(con, admin, datos):
    from nido_aguila.ui.jugadores import PestanaJugadores
    p = PestanaJugadores(con, admin, lambda: None)
    p.buscar.setText("zzzz nadie")
    assert p.tabla.rowCount() == 0
    assert p.tabla.vacio.texto.text() == "Ningún jugador coincide con la búsqueda."
    p.tabla.vacio.accion.click()
    assert p.buscar.text() == "" and p.tabla.rowCount() > 0
