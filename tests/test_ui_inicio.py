"""Inicio, buscador de la barra lateral y saltos entre pantallas (sin abrir ventanas)."""
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ajustes, cobros, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.ui import busqueda as ui_busqueda
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.ventana_principal import VentanaPrincipal

HOY = date(2026, 12, 4)      # antes del día 10: diciembre todavía no vence


@pytest.fixture(autouse=True)
def fecha_fija(monkeypatch):
    for modulo in (cg, j, resumen, ui_inicio):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(cobros, "ahora", lambda: "2026-12-04 10:00:00")


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def familia(con, admin) -> dict[str, int]:
    ajustes.guardar_descuentos_hermanos(con, admin, [(2, 1000)])
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    alta = date(HOY.year, 1, 15)
    ids = {"ana": ana, "jose": jose,
           "luis": j.inscribir_jugador(con, admin, ana, "Luis López", date(2015, 3, 4), fecha_alta=alta),
           "sofia": j.inscribir_jugador(con, admin, ana, "Sofía López", date(2013, 8, 20), fecha_alta=alta),
           "mateo": j.inscribir_jugador(con, admin, jose, "Mateo Peña", date(2015, 1, 2), fecha_alta=alta)}
    return ids


class NavFalso:
    def __init__(self) -> None:
        self.llamadas: list[tuple[str, object]] = []

    def ir(self, clave: str) -> None:
        self.llamadas.append(("ir", clave))

    def cobrar_a(self, tutor_id: int) -> None:
        self.llamadas.append(("cobrar", tutor_id))

    def estado_de_cuenta(self, tutor_id: int) -> None:
        self.llamadas.append(("cuenta", tutor_id))

    def ver_jugador(self, texto: str) -> None:
        self.llamadas.append(("jugador", texto))

    def avisar_a(self, tutor_id: int) -> None:
        self.llamadas.append(("avisar", tutor_id))

    def ver_bajas(self) -> None:
        self.llamadas.append(("bajas", None))

    def ver_cumpleanos(self) -> None:
        self.llamadas.append(("cumpleanos", None))

    def ver_activos(self) -> None:
        self.llamadas.append(("activos", None))

    def nuevo_jugador(self) -> None:
        self.llamadas.append(("nuevo_jugador", None))

    def ver_reporte(self, clave: str, desde: date, hasta: date) -> None:
        self.llamadas.append(("reporte", (clave, desde, hasta)))

    def ver_recibos(self) -> None:
        self.llamadas.append(("recibos", None))

    def ver_cobranza(self, tipo: str) -> None:
        self.llamadas.append(("cobranza", tipo))


def test_inicio_avisa_que_faltan_mensualidades(con, admin, familia):
    nav = NavFalso()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    assert p.aviso.isVisibleTo(p) and "Faltan 3 mensualidades" in p.aviso_texto.text()
    assert p.activos.valor.text() == "3"
    cg.generar(con, admin, "mensualidad", cg.periodo_de(HOY))
    p.cargar()
    assert not p.aviso.isVisibleTo(p)
    assert p.pendiente.valor.text() == "$1,740.00" and p.avance.rowCount() == 2


def test_inicio_cobrado_y_adeudos(con, admin, familia, monkeypatch):
    anterior = cg.sumar_meses(cg.periodo_de(HOY), -1)
    cg.generar(con, admin, "mensualidad", anterior)
    cg.generar(con, admin, "mensualidad", cg.periodo_de(HOY))
    luis = next(c for c in cg.cargos_de_jugador(con, familia["luis"]) if c.periodo == anterior)
    cobros.cobrar(con, admin, familia["ana"], {luis.id: 54000}, "efectivo")
    nav = NavFalso()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    assert p.hoy.valor.text() == "$540.00" and p.hoy.detalle.text() == "1 recibo"
    assert p.vencido.valor.text() == "$1,200.00" and p.vencido.detalle.text() == "2 familias"
    assert p.vencido.valor.objectName() == "cifraRoja"
    assert p.adeudos.rowCount() == 2 and p.titulo_adeudos.text() == "Adeudos vencidos (2 familias)"
    avisos: list[str] = []
    monkeypatch.setattr(ui_inicio, "aviso", lambda _p, t: avisos.append(t))
    p.adeudos.setCurrentCell(-1, -1)
    p._cobrar(p.adeudos)
    assert avisos and not nav.llamadas
    p.adeudos.selectRow(0)
    p._cobrar(p.adeudos)
    assert nav.llamadas[-1][0] == "cobrar"


def test_certificados_solo_para_administradores(con, admin, cajero, familia):
    assert ui_inicio.PaginaInicio(con, admin, NavFalso()).certificados is not None
    assert "3 sin certificado" in ui_inicio.PaginaInicio(con, admin, NavFalso()).resumen_certificados.text()
    assert ui_inicio.PaginaInicio(con, cajero, NavFalso()).certificados is None


def test_pagina_de_busqueda(con, admin, familia, monkeypatch):
    nav = NavFalso()
    p = ui_busqueda.PaginaBusqueda(con, admin, nav)
    p.buscar("pena")
    assert [p.tabla.item(i, 1).text() for i in range(p.tabla.rowCount())] == ["Mateo Peña", "José Peña"]  # type: ignore[union-attr]
    p.tabla.selectRow(0)
    p._abrir()
    p._cuenta()
    p._jugador()
    assert nav.llamadas == [("cobrar", familia["jose"]), ("cuenta", familia["jose"]), ("jugador", "Mateo Peña")]
    avisos: list[str] = []
    monkeypatch.setattr(ui_busqueda, "aviso", lambda _p, t: avisos.append(t))
    p._recibo()
    assert "Elige un recibo" in avisos[-1]
    p.buscar("zzz")
    assert "No se encontró nada" in p.resumen.text()


def test_buscador_de_la_ventana_y_saltos(con, admin, familia):
    cg.generar(con, admin, "mensualidad", cg.periodo_de(HOY))
    v = VentanaPrincipal(con, admin)
    v.buscador.setText("sofia")
    assert v.paginas.currentWidget() is v.busqueda
    assert not any(b.isChecked() for b in v.botones.values())
    assert v.busqueda.tabla.rowCount() == 2
    v.buscador.setText("#2")                          # Sofía: un solo resultado, se usa sin elegirlo
    assert v.busqueda.tabla.rowCount() == 1
    v.busqueda._cobrar()
    assert v.paginas.currentWidget() is v.cobro and v.cobro.cobrar.tutor.tutor_id() == familia["ana"]
    assert v.cobro.cobrar.tabla.rowCount() == 2
    v.estado_de_cuenta(familia["jose"])
    assert v.paginas.currentWidget() is v.cargos and v.cargos.cuenta.tutor.tutor_id() == familia["jose"]
    assert v.cargos.pestanas.currentWidget() is v.cargos.cuenta
    j.dar_de_baja(con, admin, familia["mateo"], "Cambio de ciudad", HOY)
    v.ver_jugador("Mateo")
    pestana = v.jugadores.jugadores
    assert pestana.tabla.rowCount() == 1 and pestana.estado.currentData() is None
    v.ir("inicio")
    assert v.botones["inicio"].isChecked()
    v.close()


# --- Inicio rediseñado ----------------------------------------------------------------------------

def test_certificados_muestra_a_los_que_no_tienen(con, admin, familia):
    """Antes el título decía «3 sin certificado» con la tabla vacía: ahora salen en la lista."""
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert p.certificados is not None and p.certificados.rowCount() == 3
    assert {p.certificados.item(i, 2).text() for i in range(3)} == {"Sin certificado"}  # type: ignore[union-attr]
    assert not p.certificados.vacio.isVisibleTo(p.certificados)
    assert not p.aviso_certificados.isHidden() and "3 sin certificado" in p.aviso_certificados.texto.text()


def test_por_cobrar_avisa_las_mensualidades_sin_generar(con, admin, familia):
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert p.pendiente.detalle.text() == "Sin contar 3 mensualidades por generar"
    assert p.pendiente.detalle.objectName() == "detalleAviso"
    cg.generar(con, admin, "mensualidad", cg.periodo_de(HOY))
    p.cargar()
    assert "cobrado" in p.pendiente.detalle.text() and p.pendiente.detalle.objectName() == "ayuda"


def test_pendientes_del_mas_urgente_al_menos(con, admin, familia):
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    visibles = [f for f in p.filas_pendientes if not f.isHidden()]
    en_pantalla = sorted(visibles, key=lambda f: p.lista_pendientes.indexOf(f))
    assert en_pantalla[0] is p.aviso and p.aviso.chip.text() == "Urgente"     # mensualidades por generar
    urgencias = [f.urgencia for f in en_pantalla]
    assert urgencias == sorted(urgencias, key=lambda u: ui_inicio._ORDEN_URGENCIA[u])
    assert p.titulo_pendientes.text().startswith(f"Pendientes ({len(visibles)})")


def test_el_cajero_no_ve_pendientes_que_no_le_tocan(con, cajero, familia):
    p = ui_inicio.PaginaInicio(con, cajero, NavFalso())
    assert p.aviso_certificados.isHidden() and p.aviso_respaldo.isHidden()     # ficha médica y respaldos: admin
    visibles = [f for f in p.filas_pendientes if not f.isHidden()]
    assert all(f.texto.text() for f in visibles)                               # ningún renglón vacío
    assert p.titulo_pendientes.text().startswith(f"Pendientes ({len(visibles)})")


def test_indicadores_abren_su_detalle(con, admin, cajero, familia):
    nav = NavFalso()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    for cifra in (p.hoy, p.mes, p.pendiente, p.vencido, p.activos):
        assert cifra.al_pulsar is not None
        cifra.al_pulsar()
    assert [n for n, _ in nav.llamadas] == ["reporte", "reporte", "cobranza", "cobranza", "activos"]
    assert nav.llamadas[0][1] == ("corte", HOY, HOY)
    assert nav.llamadas[1][1] == ("ingresos", HOY.replace(day=1), HOY)
    assert nav.llamadas[2][1] == "recordatorio" and nav.llamadas[3][1] == "adeudo"
    nav = NavFalso()
    p = ui_inicio.PaginaInicio(con, cajero, nav)                       # el cajero no ve el reporte de ingresos
    assert p.mes.al_pulsar is not None
    p.mes.al_pulsar()
    assert nav.llamadas == [("recibos", None)]


def test_adeudos_en_un_solo_panel(con, admin, familia):
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert p.vistas_adeudos.currentWidget() is p.adeudos
    assert p.ver_vencidos.text() == "Vencidos (0)" and not p.whatsapp.isEnabled()
    p.ver_proximos.setChecked(True)
    assert p.vistas_adeudos.currentWidget() is p.proximos and p._tipo_adeudos() == "recordatorio"


def test_inicio_sin_jugadores(con, admin):
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert p.activos.valor.text() == "0" and p.activos.detalle.text() == "inscritos"
    assert p.avance.vacio.isVisibleTo(p.avance) and "no hay jugadores" in p.avance.vacio.texto.text()
    assert p.adeudos.vacio.isVisibleTo(p.adeudos)
    assert p.adeudos.height() < 120                                    # compacto, no media pantalla
    assert p.certificados is not None and p.certificados.vacio.isVisibleTo(p.certificados)


def test_un_jugador_en_singular(con, admin):
    tutor = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    j.inscribir_jugador(con, admin, tutor, "Luis López", date(2015, 3, 4), fecha_alta=date(HOY.year, 1, 15))
    p = ui_inicio.PaginaInicio(con, admin, NavFalso())
    assert p.activos.detalle.text() == "inscrito"
    assert "Falta 1 mensualidad de" in p.aviso_texto.text()
    assert p.pendiente.detalle.text() == "Sin contar 1 mensualidad por generar"
