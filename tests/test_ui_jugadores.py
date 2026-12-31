"""Pantalla de Jugadores sin abrir ventanas (QT_QPA_PLATFORM=offscreen)."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from nido_aguila.servicios import ficha_medica
from nido_aguila.servicios import jugadores as svc
from nido_aguila.ui import jugadores as ui
from nido_aguila.ui.estilos import QSS


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def mensajes(monkeypatch):
    """Avisos y confirmaciones sin ventanas modales. respuestas[0] decide la siguiente confirmación."""
    vistos: list[str] = []
    respuestas: list[bool] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui, nombre, lambda _padre, texto: vistos.append(texto))

    def confirmar(_padre, texto):
        vistos.append(texto)
        return respuestas.pop(0) if respuestas else True

    monkeypatch.setattr(ui, "confirmar", confirmar)
    return vistos, respuestas


@pytest.fixture
def familia(con, cajero) -> dict[str, int]:
    t = svc.guardar_tutor(con, cajero, svc.Tutor(None, "Ana López", "8441234567", consentimiento_fecha="2026-11-01"))
    return {"tutor": t,
            "luis": svc.inscribir_jugador(con, cajero, t, "Luis López", date(2015, 3, 4)),
            "sofia": svc.inscribir_jugador(con, cajero, t, "Sofía López", date(2013, 8, 20))}


def seleccionar(tabla, nombre: str, col: int = 1) -> None:
    for i in range(tabla.rowCount()):
        item = tabla.item(i, col)
        if item and item.text() == nombre:
            tabla.setCurrentCell(i, col)
            return
    raise AssertionError(f"{nombre} no está en la tabla")


def textos(tabla, col: int) -> list[str]:
    return [tabla.item(i, col).text() for i in range(tabla.rowCount())]  # type: ignore[union-attr]


# --- Tutor ---------------------------------------------------------------------------

def test_nuevo_tutor(con, cajero, mensajes):
    d = ui.DialogoTutor(None, con, cajero)
    d.nombre.setText("José Peña")
    d.telefono.setText("123")
    d._intentar()
    assert "10 dígitos" in d.mensaje.text()
    d.telefono.setText("(818) 000-1234")
    d.em_nombre.setText("Rosa")
    d.em_telefono.setText("8180009999")
    d._intentar()
    assert d.result() == 1 and d.tutor_id is not None
    t = svc.obtener_tutor(con, d.tutor_id)
    assert (t.telefono, t.emergencia_nombre, t.consentimiento_fecha) == ("8180001234", "Rosa", None)


def test_tutor_con_telefono_repetido_pide_confirmacion(con, cajero, familia, mensajes):
    vistos, respuestas = mensajes
    d = ui.DialogoTutor(None, con, cajero)
    d.nombre.setText("Pedro López")
    d.telefono.setText("844 123 4567")
    respuestas.append(False)
    d._intentar()
    assert "Ana López" in vistos[-1] and d.result() == 0
    assert len(svc.listar_tutores(con)) == 1
    d._intentar()   # ahora sí confirma
    assert len(svc.listar_tutores(con)) == 2


def test_registrar_firma_del_aviso(con, cajero, mensajes):
    d = ui.DialogoTutor(None, con, cajero)
    assert not d.fecha_firma.isEnabled()
    d.nombre.setText("Ana")
    d.telefono.setText("8441234567")
    d.firmo.setChecked(True)
    d.fecha_firma.setText("01/12/2026")
    d._intentar()
    assert d.tutor_id is not None
    assert svc.obtener_tutor(con, d.tutor_id).consentimiento_fecha == "2026-12-01"


# --- Jugador -------------------------------------------------------------------------

def test_inscribir_muestra_la_categoria_que_toca(con, cajero, familia, mensajes):
    d = ui.DialogoJugador(None, con, cajero, tutor_id=familia["tutor"])
    assert d.numero.value() == 3
    assert d.tutor.tutor_id() == familia["tutor"]
    d.nacimiento.setText("04/03/2016")
    assert "categoría 2016" in d.que_toca.text()
    d.nacimiento.setText("01/01/2021")
    assert "No hay categoría para nacidos en 2021" in d.que_toca.text()


def test_inscribir_hermanos_seguidos(con, cajero, familia, mensajes):
    d = ui.DialogoJugador(None, con, cajero, tutor_id=familia["tutor"])
    d.nombre.setText("Mateo López")
    d.nacimiento.setText("10/10/2016")
    d._guardar_y_otro()
    assert "Mateo López con el número 3" in d.exito.text()
    assert d.nombre.text() == "" and d.nacimiento.vacia() and d.numero.value() == 4
    d.nombre.setText("Valeria López")
    d.nacimiento.setText("09/01/2014")
    d.categoria.setCurrentIndex(d.categoria.findText("Femenil"))
    d._intentar()
    assert d.result() == 1
    assert [h.nombre for h in svc.hijos_de(con, familia["tutor"])] == [
        "Sofía López", "Valeria López", "Luis López", "Mateo López"]
    valeria = svc.buscar_jugadores(con, "Valeria")[0]
    assert valeria.categoria == "Femenil"


def test_inscribir_sin_tutor_o_con_fecha_mala(con, cajero, familia, mensajes):
    d = ui.DialogoJugador(None, con, cajero)
    d.nombre.setText("Nuevo")
    d.nacimiento.setText("04/03/2015")
    d._intentar()
    assert "tutor" in d.mensaje.text()
    d.tutor.setEditText(d.tutor.itemText(0))
    d.nacimiento.setText("31/02/2015")
    d._intentar()
    assert "no existe" in d.mensaje.text() and d.result() == 0


def test_buscar_tutor_no_cambia_lo_escrito(con, cajero, app):
    """Con «lo», «Saúl López» quedaba «loúl López»."""
    saul = svc.guardar_tutor(con, cajero, svc.Tutor(None, "Saúl López", "8441112233"))
    svc.guardar_tutor(con, cajero, svc.Tutor(None, "Ana Peña", "8449998877"))
    s = ui.SelectorTutor(con)
    s.show()
    s.setFocus()
    for texto in ("lo", "LOPEZ", "saul l", "111"):
        linea = s.lineEdit()
        assert linea is not None
        linea.clear()
        QTest.keyClicks(linea, texto)
        assert s.currentText() == texto and s.tutor_id() is None
        c = s.completer()
        assert c is not None and c.completionCount() == 1 and c.currentCompletion().startswith("Saúl López")
        lista = c.popup()
        assert lista is not None
    lista.setCurrentIndex(lista.model().index(0, 0))
    QTest.keyClick(lista, Qt.Key.Key_Return)                # se elige de la lista
    assert s.currentText().startswith("Saúl López · ") and s.tutor_id() == saul


def test_editar_jugador(con, cajero, familia, mensajes):
    j = svc.obtener_jugador(con, familia["luis"])
    d = ui.DialogoJugador(None, con, cajero, j)
    assert d.categoria.currentText() == "2015" and d.nacimiento.text() == "04/03/2015"
    d.nombre.setText("Luis Ángel López")
    d._intentar()
    assert svc.obtener_jugador(con, familia["luis"]).nombre == "Luis Ángel López"


def test_baja_y_reingreso_desde_la_pantalla(con, cajero, familia, mensajes):
    fila = svc.buscar_jugadores(con, "Luis")[0]
    b = ui.DialogoBaja(None, con, cajero, fila)
    b._intentar()
    assert "motivo" in b.mensaje.text()
    b.motivo.setCurrentText("Lesión")
    b._intentar()
    assert svc.obtener_jugador(con, familia["luis"]).estatus == "baja"
    fila = svc.buscar_jugadores(con, "Luis", estatus="baja")[0]
    r = ui.DialogoReingreso(None, con, cajero, fila)
    r._intentar()
    assert svc.obtener_jugador(con, familia["luis"]).estatus == "activo"
    h = ui.DialogoHistorial(None, con, fila)
    assert textos(h.tabla, 0) == ["Alta", "Baja", "Reingreso"]


# --- Lista de jugadores --------------------------------------------------------------

def test_lista_filtra_y_cuenta(con, cajero, familia, mensajes):
    p = ui.PestanaJugadores(con, cajero, lambda: None)
    assert p.tabla.columnCount() == 8                     # el cajero no ve certificados
    assert p.tabla.isColumnHidden(6)                      # «Estado» sobra si solo se ven activos
    assert textos(p.tabla, 1) == ["Sofía López", "Luis López"] and p.contador.text() == "2 jugadores"
    p.buscar.setText("sofia")
    assert textos(p.tabla, 1) == ["Sofía López"] and p.contador.text() == "1 jugador"
    p.buscar.clear()
    p.categoria.setCurrentIndex(p.categoria.findText("2015"))
    assert textos(p.tabla, 1) == ["Luis López"]
    p.estado.setCurrentIndex(p.estado.findText("Todos"))
    assert not p.tabla.isColumnHidden(6)


def test_botones_sin_seleccion_avisan(con, cajero, familia, mensajes):
    vistos, _ = mensajes
    p = ui.PestanaJugadores(con, cajero, lambda: None)
    p._baja()
    assert vistos[-1] == "Primero elige un jugador de la lista."


def test_reingreso_de_un_activo_avisa(con, cajero, familia, mensajes):
    vistos, _ = mensajes
    p = ui.PestanaJugadores(con, cajero, lambda: None)
    seleccionar(p.tabla, "Luis López")
    p._reingreso()
    assert "está activo" in vistos[-1]


def test_admin_ve_alerta_de_certificado(con, admin, familia, mensajes):
    ficha_medica.guardar_ficha(con, admin, familia["luis"], ficha_medica.Ficha(
        certificado_fecha="2026-01-01", certificado_vence="2026-06-01"))
    p = ui.PestanaJugadores(con, admin, lambda: None)
    assert p.tabla.columnCount() == 9
    certificados = dict(zip(textos(p.tabla, 1), textos(p.tabla, 7)))
    assert certificados == {"Sofía López": "Sin certificado", "Luis López": "Vencido el 01/06/2026"}


# --- Ficha médica --------------------------------------------------------------------

def test_ficha_medica_desde_la_pantalla(con, admin, familia, mensajes):
    fila = svc.buscar_jugadores(con, "Luis")[0]
    d = ui.DialogoFicha(None, con, admin, fila)
    c = d.campos
    c.sangre.setCurrentIndex(c.sangre.findData("O+"))
    c.alergias.setText("Penicilina")
    c.cert_fecha.setText("15/08/2026")
    c._sugerir_vencimiento()
    assert c.cert_vence.text() == "15/08/2027"
    d._intentar()
    assert d.result() == 1
    f = ficha_medica.leer_ficha(con, admin, familia["luis"])
    assert (f.tipo_sangre, f.alergias, f.certificado_vence) == ("O+", "Penicilina", "2027-08-15")


def test_ficha_sin_consentimiento_queda_bloqueada(con, admin, cajero, mensajes):
    t = svc.guardar_tutor(con, cajero, svc.Tutor(None, "Pedro", "8440000000"))
    svc.inscribir_jugador(con, cajero, t, "Hijo", date(2015, 1, 1))
    d = ui.DialogoFicha(None, con, admin, svc.buscar_jugadores(con, "Hijo")[0])
    assert not d.boton_guardar.isEnabled() and not d.campos.alergias.isEnabled()


# --- Tutores -------------------------------------------------------------------------

def test_lista_de_tutores(con, cajero, familia, mensajes):
    p = ui.PestanaTutores(con, cajero, lambda: None)
    assert textos(p.tabla, 0) == ["Ana López"]
    assert textos(p.tabla, 2) == ["Luis López, Sofía López"] and textos(p.tabla, 4) == ["Firmado 01/11/2026"]


def test_imprimir_aviso_crea_pdf(con, cajero, familia, mensajes, monkeypatch, tmp_path):
    abiertos = []
    monkeypatch.setattr(ui, "abrir_archivo", abiertos.append)
    p = ui.PestanaTutores(con, cajero, lambda: None)
    seleccionar(p.tabla, "Ana López", col=0)
    p._aviso()
    assert len(abiertos) == 1
    ruta = abiertos[0]
    assert ruta.name == f"aviso_privacidad_{familia['tutor']}.pdf" and ruta.parent.parent == tmp_path
    assert ruta.read_bytes().startswith(b"%PDF")


def test_pagina_completa(con, admin, familia):
    p = ui.PaginaJugadores(con, admin)
    assert p.pestanas.count() == 2
    p.recargar()
    assert p.jugadores.tabla.rowCount() == 2 and p.tutores.tabla.rowCount() == 1


# --- Mensualidad y foto ----------------------------------------------------------------

@pytest.fixture
def foto(tmp_path) -> str:
    """Apaisada: la mitad izquierda roja y la derecha azul."""
    from PySide6.QtGui import QColor, QImage, QPainter
    imagen = QImage(3000, 1500, QImage.Format.Format_RGB32)
    imagen.fill(QColor("red"))
    p = QPainter(imagen)
    p.fillRect(1500, 0, 1500, 1500, QColor("blue"))
    p.end()
    ruta = str(tmp_path / "foto.png")
    assert imagen.save(ruta)
    return ruta


def _color(jpeg: bytes, x: int) -> str:
    from PySide6.QtGui import QImage
    imagen = QImage.fromData(jpeg)
    assert (imagen.width(), imagen.height()) == (400, 400)
    c = imagen.pixelColor(x, 200)
    return "rojo" if c.red() > 200 else "azul" if c.blue() > 200 else "otro"


def test_inscribir_con_foto_y_otra_mensualidad(con, admin, familia, mensajes, foto):
    from nido_aguila.servicios import ajustes
    especial = ajustes.guardar_concepto(con, admin, ajustes.Concepto(None, "Especial", "mensualidad", 40000, True))
    d = ui.DialogoJugador(None, con, admin, tutor_id=familia["tutor"])
    assert [d.mensualidad.itemText(i) for i in range(2)] == ["Mensualidad · $600.00", "Especial · $400.00"]
    d.nombre.setText("Mateo López")
    d.nacimiento.setText("10/10/2016")
    d.mensualidad.setCurrentIndex(1)
    d.foto.cargar(foto)
    d.foto.marco.mover(-1000, 0)                    # arrastrada a la izquierda: queda la mitad derecha
    d._guardar_y_otro()
    mateo = svc.buscar_jugadores(con, "Mateo")[0].jugador
    guardada = svc.leer_foto(con, admin, mateo.id)
    assert mateo.mensualidad_id == especial and guardada and len(guardada) < svc.MAX_FOTO
    assert _color(guardada, 20) == _color(guardada, 380) == "azul"
    assert d.foto.contenido() is None and d.mensualidad.currentData() is None       # el siguiente empieza vacío

    e = ui.DialogoJugador(None, con, admin, mateo)
    assert e.mensualidad.currentData() == especial and not e.foto.cambio
    e.nombre.setText("Mateo López Díaz")
    e._intentar()
    assert svc.leer_foto(con, admin, mateo.id) == guardada                 # no se vuelve a comprimir
    e = ui.DialogoJugador(None, con, admin, svc.obtener_jugador(con, mateo.id))
    e.foto.quitar.click()
    e._intentar()
    assert svc.leer_foto(con, admin, mateo.id) is None


def test_foto_acercar_no_se_sale_de_la_imagen(foto):
    from nido_aguila.ui.foto import CampoFoto
    c = CampoFoto()
    c.cargar(foto)
    c.barra.setValue(400)
    for paso in (5000, -5000):
        c.marco.mover(paso, paso)
        r = c.marco.recorte()
        assert r.left() >= 0 and r.top() >= 0 and r.right() <= 2000 and r.bottom() <= 1000 and r.width() == 250


def test_foto_exige_aviso_de_privacidad(con, cajero, familia, mensajes, foto):
    otro = svc.guardar_tutor(con, cajero, svc.Tutor(None, "José Peña", "8180001234"))
    d = ui.DialogoJugador(None, con, cajero, tutor_id=otro)
    assert not d.foto.elegir.isEnabled() and "aviso de privacidad" in d.foto.nota.text()
    assert not d.mensualidad.isEnabled()                                    # la cambia un administrador
    d.nombre.setText("Leo Peña")
    d.nacimiento.setText("10/10/2016")
    d.foto.cargar(foto)
    d._intentar()
    assert "aviso de privacidad" in d.mensaje.text() and not svc.buscar_jugadores(con, "Leo")


def test_archivo_que_no_es_foto(con, cajero, familia, tmp_path):
    from nido_aguila.servicios.errores import ErrorUsuario
    from nido_aguila.ui.foto import leer_imagen
    malo = tmp_path / "x.jpg"
    malo.write_text("hola")
    with pytest.raises(ErrorUsuario, match="No se pudo abrir la foto"):
        leer_imagen(str(malo))
    with pytest.raises(ErrorUsuario, match="foto no se pudo usar"):
        svc.inscribir_jugador(con, cajero, familia["tutor"], "Leo", date(2016, 1, 1), foto=b"<svg/>")
