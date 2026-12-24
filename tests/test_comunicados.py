"""Mensualidad única (migración), RFC y domicilio, ficha médica al registrar, grupo general y cumpleaños."""
from datetime import date, datetime
from urllib.parse import unquote

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from nido_aguila.datos.conexion import abrir, migrar, version
from nido_aguila.datos.migraciones import MIGRACIONES
from nido_aguila.servicios import ajustes, avisos, carga, comunicados, ficha_medica
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.privacidad import html_aviso
from nido_aguila.ui import avisos as ui_avisos
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui import jugadores as ui_jug
from tests.test_carga import llenar, nino
from tests.test_ui_inicio import NavFalso

HOY = date(2026, 12, 30)
GRUPO = "https://chat.whatsapp.com/AbCdEf123456"


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def equipo(con, admin, monkeypatch) -> dict[str, int]:
    for modulo in (comunicados, ui_avisos, ui_inicio):
        monkeypatch.setattr(modulo, "hoy", lambda: HOY)
    monkeypatch.setattr(comunicados, "ahora", lambda: "2026-12-30 10:00:00")
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567", consentimiento_fecha="2026-01-10"))
    jose = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    alta = date(2026, 1, 15)
    return {n: j.inscribir_jugador(con, admin, t, nombre, nac, fecha_alta=alta) for n, t, nombre, nac in (
        ("luis", ana, "Luis López", date(2015, 12, 30)), ("sofia", ana, "Sofía López", date(2013, 1, 2)),
        ("mateo", jose, "Mateo Peña", date(2015, 12, 29)), ("lejos", jose, "Diego Peña", date(2016, 6, 1)))}


# --- Migración 8 -----------------------------------------------------------------------------

@pytest.mark.parametrize("cuotas, con_jugador, espera", [
    ({}, False, 60000),
    ({"2015": 70000}, False, 0),                       # distintas y sin jugadores: no se adivina
    ({"2015": 70000}, True, 70000),                    # la única con jugadores activos
])
def test_la_migracion_toma_la_cuota_que_ya_se_cobraba(tmp_path, cuotas, con_jugador, espera):
    import sqlite3
    c = sqlite3.connect(tmp_path / "vieja.db", isolation_level=None)
    c.row_factory = sqlite3.Row
    migrar(c, [m for m in MIGRACIONES if m[0] <= 7])
    for nombre, cuota in cuotas.items():
        c.execute("UPDATE categorias SET cuota=? WHERE nombre=?", (cuota, nombre))
    if con_jugador:
        c.execute("INSERT INTO tutores (id, nombre, telefono, creado) VALUES (1, 'Ana', '8441234567', '2026-01-01')")
        c.execute("INSERT INTO jugadores (tutor_id, numero, nombre, fecha_nac, categoria_id, fecha_alta, creado) SELECT 1,"
                  " 1, 'Luis', '2015-03-04', id, '2026-01-01', '2026-01-01' FROM categorias WHERE nombre='2015'")
    c.close()
    nueva = abrir(tmp_path / "vieja.db")
    try:
        assert version(nueva) == MIGRACIONES[-1][0]
        assert nueva.execute("SELECT precio FROM conceptos WHERE tipo='mensualidad'").fetchone()[0] == espera
    finally:
        nueva.close()


# --- RFC y domicilio ---------------------------------------------------------------------------

def test_rfc_y_domicilio_del_tutor(con, admin):
    t = j.guardar_tutor(con, admin, j.Tutor(None, "Ana", "8441234567", rfc="loma-800229 ab1",
                                            domicilio="  Calle 5,  Centro "))
    guardado = j.obtener_tutor(con, t)
    assert (guardado.rfc, guardado.domicilio) == ("LOMA800229AB1", "Calle 5, Centro")
    assert j.normalizar_rfc("ABC010203XY9") == "ABC010203XY9" and j.normalizar_rfc(" ") is None
    for malo, texto in (("LOMA80", "13 letras"), ("LOMA801340AB1", "fecha"), ("1234800229AB1", "forma")):
        with pytest.raises(ErrorUsuario, match=texto):
            j.normalizar_rfc(malo)
    assert "LOMA" not in str([tuple(f) for f in con.execute("SELECT detalle FROM bitacora")])


def test_dialogo_tutor_guarda_rfc_y_domicilio(con, admin):
    d = ui_jug.DialogoTutor(None, con, admin)
    d.nombre.setText("Ana")
    d.telefono.setText("8441234567")
    d.rfc.setText("LOMA800101AB1")
    d.domicilio.setText("Calle 5")
    d._intentar()
    assert d.tutor_id is not None
    otro = ui_jug.DialogoTutor(None, con, admin, j.obtener_tutor(con, d.tutor_id))
    assert (otro.rfc.text(), otro.domicilio.text()) == ("LOMA800101AB1", "Calle 5")


# --- Ficha médica al registrar -------------------------------------------------------------------

def test_plantilla_carga_tutor_y_ficha(con, admin, tmp_path):
    r = carga.revisar(con, admin, llenar(
        con, tmp_path / "p.xlsx",
        nino("Luis López", rfc="LOMA800101AB1", domicilio="Calle 5", firma=datetime(2026, 1, 10), sangre="o +",
             alergias="Penicilina", servicio="IMSS", cert_fecha="10/01/2026", cert_vence="10/01/2027"),
        nino("Sin Firma", tutor="José", telefono="8180001234", alergias="Polen"),
        nino("Mala Sangre", tutor="Rosa", telefono="8180001235", firma="10/01/2026", sangre="Z+"),
        nino("Sin Ficha", tutor="Eva", telefono="8180001236")))
    assert [f.estado for f in r.filas] == ["nuevo", "problema", "problema", "nuevo"]
    assert "aviso de privacidad" in r.filas[1].mensaje and "tipo de sangre" in r.filas[2].mensaje
    assert con.execute("SELECT COUNT(*) FROM fichas_medicas").fetchone()[0] == 0          # revisar no guarda
    carga.cargar(con, admin, r)
    luis = j.buscar_jugadores(con, "Luis")[0].jugador
    ficha = ficha_medica.leer_ficha(con, admin, luis.id)
    assert (ficha.tipo_sangre, ficha.alergias, ficha.servicio_medico, ficha.certificado_vence) == (
        "O+", "Penicilina", "IMSS", "2027-01-10")
    tutor = j.obtener_tutor(con, luis.tutor_id)
    assert (tutor.rfc, tutor.domicilio) == ("LOMA800101AB1", "Calle 5")
    assert con.execute("SELECT COUNT(*) FROM fichas_medicas").fetchone()[0] == 1
    assert not j.listar_tutores(con, "José")                       # con el renglón rechazado no quedó su tutor


def test_inscribir_con_ficha(con, admin, cajero):
    firmo = j.guardar_tutor(con, admin, j.Tutor(None, "Ana", "8441234567", consentimiento_fecha="2026-01-10"))
    no_firmo = j.guardar_tutor(con, admin, j.Tutor(None, "José", "8180001234"))
    assert ui_jug.DialogoJugador(None, con, cajero, tutor_id=firmo).ficha is None        # solo administradores
    d = ui_jug.DialogoJugador(None, con, admin, tutor_id=no_firmo)
    assert d.ficha is not None and not d.ficha.alergias.isEnabled()
    d.tutor.cargar(firmo)
    assert d.ficha.alergias.isEnabled()
    d.nombre.setText("Luis")
    d.nacimiento.setText("04/03/2015")
    d.ficha.alergias.setText("Polen")
    d.ficha.cert_fecha.setText("10/01/2026")                       # falta cuándo vence
    d._intentar()
    assert "dos fechas" in d.mensaje.text() and not j.buscar_jugadores(con, "Luis")     # no quedó a medias
    d.ficha.cert_fecha.clear()
    d._guardar_y_otro()
    assert d.ficha.alergias.text() == ""                           # la del hermano empieza vacía
    luis = j.buscar_jugadores(con, "Luis")[0].jugador.id
    assert ficha_medica.leer_ficha(con, admin, luis).alergias == "Polen"


# --- Cumpleaños ------------------------------------------------------------------------------------

def test_cumpleanos_cruzan_el_anio(con, equipo):
    lista = comunicados.cumpleanos(con, HOY)
    assert [(c.jugador, c.fecha, c.edad) for c in lista] == [
        ("Mateo Peña", date(2026, 12, 29), 11), ("Luis López", HOY, 11), ("Sofía López", date(2027, 1, 2), 14)]


def test_cumpleanos_bisiesto_y_bajas(con, admin, equipo):
    con.execute("UPDATE jugadores SET fecha_nac='2016-02-29' WHERE id=?", (equipo["lejos"],))
    assert [c.fecha for c in comunicados.cumpleanos(con, date(2027, 2, 28))] == [date(2027, 2, 28)]
    assert [c.fecha for c in comunicados.cumpleanos(con, date(2028, 2, 28))] == [date(2028, 2, 29)]
    j.dar_de_baja(con, admin, equipo["luis"], "Lesión")
    assert "Luis López" not in [c.jugador for c in comunicados.cumpleanos(con, HOY)]


def test_felicitado_solo_cuenta_este_anio(con, admin, equipo):
    luis = next(c for c in comunicados.cumpleanos(con, HOY) if c.jugador == "Luis López")
    comunicados.registrar_felicitacion(con, admin, luis, "tutor", "¡Felicidades!")
    assert next(c for c in comunicados.cumpleanos(con, HOY) if c.jugador == "Luis López").felicitado
    otro_anio = comunicados.cumpleanos(con, date(2027, 12, 30))
    assert next(c for c in otro_anio if c.jugador == "Luis López").felicitado is None


def test_al_grupo_sin_datos_del_menor_y_con_consentimiento(con, admin, equipo):
    mateo, luis, _sofia = comunicados.cumpleanos(con, HOY)
    texto = comunicados.felicitacion(con, luis, "grupo")
    assert "Luis" in texto and "Ana" not in texto and "11" not in texto and "2015" not in texto
    with pytest.raises(ErrorUsuario, match="no existe|No existe"):
        avisos.guardar_plantilla(con, admin, "cumple_grupo", "{nombre} cumple {edad}")
    avisos.guardar_plantilla(con, admin, "cumple_tutor", "{nombre} cumple {edad}")
    assert comunicados.felicitacion(con, luis, "tutor") == "Luis cumple 11"
    with pytest.raises(ErrorUsuario, match="aviso de privacidad"):
        comunicados.registrar_felicitacion(con, admin, mateo, "grupo", "¡Felicidades!")
    comunicados.registrar_felicitacion(con, admin, mateo, "tutor", "¡Felicidades!")


# --- Pantallas -----------------------------------------------------------------------------------------

@pytest.fixture
def abiertos(monkeypatch) -> list[str]:
    urls: list[str] = []
    monkeypatch.setattr(ui_avisos, "abrir_enlace", lambda url: urls.append(url) or True)
    return urls


@pytest.fixture
def mensajes(monkeypatch) -> list[str]:
    textos: list[str] = []
    for nombre in ("error", "aviso"):
        monkeypatch.setattr(ui_avisos, nombre, lambda _p, t: textos.append(t))
    return textos


def test_grupo_general_copia_abre_y_registra(con, admin, cajero, abiertos, mensajes):
    p = ui_avisos.PestanaGrupo(con, cajero)
    p.texto.setPlainText("Junta el viernes")
    p._abrir()
    assert abiertos == [] and "Ajustes → General" in mensajes[-1] and p.tabla.rowCount() == 0
    ajustes.guardar_general(con, admin, "Club", 10, 3, grupo_whatsapp=GRUPO)
    p.cargar()
    assert p.falta.isHidden()
    p._abrir()
    assert abiertos == [GRUPO] and QGuiApplication.clipboard().text() == "Junta el viernes"
    assert [m.mensaje for m in comunicados.al_grupo(con)] == ["Junta el viernes"] and p.tabla.rowCount() == 1
    p.texto.clear()
    p._abrir()
    assert len(abiertos) == 1 and "Escribe el mensaje" in mensajes[-1]
    p.tabla.selectRow(0)
    p._usar()
    assert p.texto.toPlainText() == "Junta el viernes"


def test_pantalla_de_cumpleanos(con, admin, equipo, abiertos, mensajes):
    ajustes.guardar_general(con, admin, "Club", 10, 3, grupo_whatsapp=GRUPO)
    p = ui_avisos.PestanaCumpleanos(con, admin)
    assert p.elegido is not None and p.elegido.jugador == "Luis López"        # el de hoy
    p._abrir()
    assert abiertos[-1].startswith("https://wa.me/528441234567?text=") and "Luis" in unquote(abiertos[-1])
    p.destinos["grupo"].click()
    p._abrir()
    assert abiertos[-1] == GRUPO and "Luis" in QGuiApplication.clipboard().text()
    p.tabla.selectRow(0)                                                       # Mateo: su tutor no ha firmado
    assert not p.abrir.isEnabled() and "aviso de privacidad" in p.nota.text()


def test_inicio_anuncia_cumpleanos_y_mensualidad_sin_precio(con, admin, equipo):
    nav = NavFalso()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    assert not p.aviso_cumple.isHidden()
    assert p.aviso_cumple_texto.text() == "Hoy cumple años: Luis López. Próximos cumpleaños: Sofía López (02/01)."
    con.execute("UPDATE conceptos SET precio=0 WHERE tipo='mensualidad'")
    p.cargar()
    assert "no tiene precio" in p.aviso_texto.text() and p.generar.isHidden()


def test_aviso_de_privacidad_menciona_lo_nuevo(con):
    html = html_aviso(ajustes.leer_general(con), j.Tutor(1, "Ana", "8441234567"), [])
    for dato in ("RFC", "domicilio", "CURP", "cumpleaños", "grupo"):
        assert dato in html
