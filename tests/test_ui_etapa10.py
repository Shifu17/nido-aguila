"""Pantallas de la etapa 10: CURP, grupos, recargos, documentos y bajas con adeudo."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ajustes, avisos, cobros, documentos, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import ajustes as ui_ajustes
from nido_aguila.ui import avisos as ui_avisos
from nido_aguila.ui import cobro as ui_cobro
from nido_aguila.ui import expedientes as ui_exp
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui import jugadores as ui_jug
from nido_aguila.ui.ventana_principal import VentanaPrincipal

CURP_LUIS = "LORL150304HCLPMSA9"
HOY = date(2027, 1, 8)            # ya pasó el día 5: toca el primer recargo


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def mensajes(monkeypatch) -> list[str]:
    vistos: list[str] = []
    for modulo in (ui_ajustes, ui_avisos, ui_exp, ui_jug, ui_cobro, ui_inicio):
        for nombre in ("aviso", "error"):
            if hasattr(modulo, nombre):
                monkeypatch.setattr(modulo, nombre, lambda _p, t: vistos.append(t))
        if hasattr(modulo, "confirmar"):
            monkeypatch.setattr(modulo, "confirmar", lambda _p, t: vistos.append(t) or True)
    return vistos


@pytest.fixture
def club(con, admin, monkeypatch) -> dict[str, int]:
    """Luis debe la mensualidad de enero, generada el día 1; hoy es 8."""
    for modulo in (cg, j, resumen, avisos, ui_avisos, ui_inicio, ui_cobro):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(cg, "ahora", lambda: "2027-01-01 09:00:00")
    monkeypatch.setattr(cobros, "ahora", lambda: "2027-01-08 12:00:00")
    con.execute("UPDATE ajustes SET valor='5' WHERE clave='dia_vencimiento'")
    ajustes.guardar_recargos(con, admin, ajustes.Recargos(True, 6, 5000, 16, 5000, "2027-01"))
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567", consentimiento_fecha="2026-01-01"))
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=date(2026, 6, 1))
    cg.generar(con, admin, "mensualidad", "2027-01")
    return {"ana": ana, "luis": luis}


def categoria_id(con, nombre: str) -> int:
    return next(c.id for c in ajustes.listar_categorias(con) if c.nombre == nombre and c.id is not None)


def texto(tabla, fila: int, col: int) -> str:
    item = tabla.item(fila, col)
    return item.text() if item else ""


def test_inscribir_con_curp_y_grupo(con, admin):
    c2015 = categoria_id(con, "2015")
    grupo = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015, "A", "Ramiro"))
    ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, categoria_id(con, "2014"), "B"))
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    d = ui_jug.DialogoJugador(None, con, admin, tutor_id=ana)
    assert not d.grupo.isEnabled()                         # sin fecha todavía no se sabe la categoría
    d.nombre.setText("Luis López")
    d.nacimiento.setText("05/03/2015")
    assert [d.grupo.itemText(i) for i in range(d.grupo.count())] == ["Sin grupo", "A · Ramiro"]
    d.grupo.setCurrentIndex(1)
    d.curp.setText(CURP_LUIS.lower())
    d._intentar()
    assert "CURP dice" in d.mensaje.text()
    d.nacimiento.setText("04/03/2015")
    assert d.grupo.currentData() == grupo                  # corregir la fecha no pierde el grupo elegido
    d._intentar()
    f = j.buscar_jugadores(con, CURP_LUIS)[0]
    assert (f.jugador.curp, f.grupo) == (CURP_LUIS, "A")
    e = ui_jug.DialogoJugador(None, con, admin, f.jugador)
    assert e.curp.text() == CURP_LUIS and e.grupo.currentData() == grupo
    e._intentar()
    assert j.obtener_jugador(con, f.jugador.id).grupo_id == grupo
    p = ui_jug.PestanaJugadores(con, admin, lambda: None)
    assert p.grupo.isHidden() and texto(p.tabla, 0, 3) == "2015 · A"
    p.categoria.setCurrentIndex(p.categoria.findData(c2015))
    assert not p.grupo.isHidden()
    p.grupo.setCurrentIndex(p.grupo.findData(grupo))
    assert p.tabla.rowCount() == 1


def test_baja_y_reingreso_avisan_del_adeudo(con, admin, club):
    fila = j.buscar_jugadores(con, "Luis")[0]
    d = ui_jug.DialogoBaja(None, con, admin, fila)
    assert isinstance(d.adeudo, type(ui_jug.etiqueta(""))) and "Debe $600.00" in d.adeudo.text()
    d.motivo.setEditText("Cambio de domicilio")
    d.fecha.setText("08/01/2027")
    d._intentar()
    assert d.result() == 1
    r = ui_jug.DialogoReingreso(None, con, admin, j.buscar_jugadores(con, "Luis", estatus="baja")[0])
    assert isinstance(r.adeudo, type(ui_jug.etiqueta(""))) and "Debe $600.00" in r.adeudo.text()
    p = ui_jug.PestanaJugadores(con, admin, lambda: None)
    assert p.tabla.isColumnHidden(p.col_debe)
    p.estado.setCurrentIndex(p.estado.findData("baja"))
    assert not p.tabla.isColumnHidden(p.col_debe) and texto(p.tabla, 0, p.col_debe) == "$600.00"


def test_sin_adeudo_no_hay_alerta(con, admin, club):
    cargo = cg.cargos_de_jugador(con, club["luis"])[0]
    cobros.cobrar(con, admin, club["ana"], {cargo.id: cargo.saldo}, "efectivo")
    assert ui_jug.DialogoBaja(None, con, admin, j.buscar_jugadores(con, "Luis")[0]).adeudo is None


def test_inicio_pone_recargos_y_avisa_de_bajas(con, admin, club):
    v = VentanaPrincipal(con, admin)
    assert v.inicio.vencido.valor.text() == "$650.00"      # la mensualidad y su primer recargo
    assert v.inicio.aviso_bajas.isHidden()
    j.dar_de_baja(con, admin, club["luis"], "Cambio de club", HOY)
    v.inicio.cargar()
    assert v.inicio.aviso_bajas_texto.text() == ("1 jugador dado de baja todavía debe $650.00: Luis López ($650.00)")
    v.ver_bajas()
    assert v.jugadores.jugadores.tabla.rowCount() == 1
    v.avisar_a(club["ana"])
    assert v.paginas.currentWidget() is v.avisos
    v.close()


def test_perdonar_recargo_desde_cobrar(con, admin, cajero, club, monkeypatch):
    def cancelar(self) -> int:
        self.motivo.setText("Avisó a tiempo")
        self._intentar()
        return self.result()

    monkeypatch.setattr(ui_cobro.DialogoCancelarCargo, "exec", cancelar)
    p = ui_cobro.PestanaCobrar(con, admin)
    p.tutor.setCurrentIndex(p.tutor.findData(club["ana"]))
    assert p.adeudo.text() == "Debe $650.00" and not p.perdonar.isHidden()
    p._perdonar()
    assert p.adeudo.text() == "Debe $600.00" and p.perdonar.isHidden()      # y no se vuelve a poner
    otra = ui_cobro.PestanaCobrar(con, cajero)
    otra.tutor.setCurrentIndex(otra.tutor.findData(club["ana"]))
    assert otra.perdonar.isHidden()


def test_ajustes_grupos_recargos_y_documentos(con, admin, mensajes):
    con.execute("UPDATE ajustes SET valor='5' WHERE clave='dia_vencimiento'")
    p = ui_ajustes.PaginaAjustes(con, admin)
    d = ui_ajustes.DialogoGrupo(None, con, admin, None)
    d.categoria.setCurrentIndex(d.categoria.findText("2015"))
    d._intentar()
    assert "nombre del grupo" in d.mensaje.text()
    d.nombre.setText("A")
    d._intentar()
    p.grupos.cargar()
    assert texto(p.grupos.tabla, 0, 1) == "A" and texto(p.grupos.tabla, 0, 4) == "0"

    r = p.recargos
    r.activo.setChecked(True)
    r.dia1.setValue(4)
    r._guardar()
    assert "después del día de vencimiento" in mensajes[-1]
    r.dia1.setValue(6)
    r.monto1.setText("75")
    r._guardar()
    assert ajustes.leer_recargos(con).monto1 == 7500 and "Del 6 al 15: $75.00" in r.regla.text()
    r.desde.setCurrentIndex(0)                              # el mes pasado: pide confirmar
    r._guardar()
    assert any("atrasadas" in m for m in mensajes)

    t = ui_ajustes.DialogoTipoDocumento(None, con, admin, None)
    t.nombre.setText("Carta responsiva")
    t._intentar()
    p.documentos.cargar()
    assert p.documentos.tabla.rowCount() == 6


def test_pantalla_de_documentos(con, admin, club, tmp_path, monkeypatch, mensajes):
    p = ui_exp.PaginaDocumentos(con, admin)
    assert texto(p.tabla, 0, 2) == "0 de 5"
    p.tabla.selectRow(0)
    p.panel.tabla.selectRow(0)
    p.panel.fecha.setText("02/01/2026")
    p.panel._registrar(None)
    assert texto(p.tabla, 0, 2) == "1 de 5" and p.panel.fila is not None
    assert not p.panel.abrir.isEnabled() and p.panel.quitar.isEnabled()
    pdf = tmp_path / "acta.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    p.panel._registrar(str(pdf))
    abiertos: list = []
    monkeypatch.setattr(ui_exp, "abrir_archivo", abiertos.append)
    p.panel._abrir()
    assert abiertos == documentos.archivos(con)
    p.panel._quitar()
    assert "faltante" in mensajes[-1] and texto(p.tabla, 0, 2) == "0 de 5"


def test_los_nombres_se_muestran_como_texto_simple():
    assert ui_jug.etiqueta("<b>Luis</b>").textFormat() == Qt.TextFormat.PlainText
