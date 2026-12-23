"""CURP del jugador, grupos dentro de una categoría, documentos entregados y bajas con adeudo."""
from datetime import date

import pytest

from nido_aguila.servicios import ajustes, documentos, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

CURP_LUIS = "LORL150304HCLPMSA9"      # nacido el 04/03/2015
NACIMIENTO = date(2015, 3, 4)


@pytest.fixture
def ana(con, admin) -> int:
    return j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567",
                                               consentimiento_fecha="2026-01-01"))


def categoria(con, nombre: str) -> ajustes.Categoria:
    return next(c for c in ajustes.listar_categorias(con) if c.nombre == nombre)


# --- CURP ------------------------------------------------------------------------------

def test_curp_se_normaliza_y_valida():
    assert j.normalizar_curp(" lorl 150304-hclpmsa9 ", NACIMIENTO) == CURP_LUIS
    assert j.normalizar_curp("", NACIMIENTO) is None
    assert j.normalizar_curp("MAPE020101MDFRRNA5") == "MAPE020101MDFRRNA5"     # letra: nacida en 2000 o después
    for mala, mensaje in (("LORL150304HCLPMSA", "18"), ("1ORL150304HCLPMSA9", "forma"),
                          ("LORL151304HCLPMSA9", "no existe"), ("LORL150304ZCLPMSA9", "forma")):
        with pytest.raises(ErrorUsuario, match=mensaje):
            j.normalizar_curp(mala)


def test_curp_debe_coincidir_con_el_nacimiento():
    with pytest.raises(ErrorUsuario, match="04/03/2015"):
        j.normalizar_curp(CURP_LUIS, date(2015, 3, 5))


def test_inscribir_con_curp_y_buscar_por_ella(con, admin, ana):
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO, curp=CURP_LUIS.lower())
    assert j.obtener_jugador(con, luis).curp == CURP_LUIS
    assert [f.jugador.id for f in j.buscar_jugadores(con, "150304")] == [luis]
    with pytest.raises(ErrorUsuario, match="ya es de Luis López"):
        j.inscribir_jugador(con, admin, ana, "Otro Niño", NACIMIENTO, curp=CURP_LUIS)


def test_editar_conserva_o_cambia_la_curp(con, admin, ana):
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO, curp=CURP_LUIS)
    jug = j.obtener_jugador(con, luis)
    j.editar_jugador(con, admin, luis, ana, "Luis López R.", NACIMIENTO, jug.categoria_id, jug.numero)
    assert j.obtener_jugador(con, luis).curp == CURP_LUIS            # sin pasarla, no se pierde
    j.editar_jugador(con, admin, luis, ana, "Luis López R.", NACIMIENTO, jug.categoria_id, jug.numero, curp="")
    assert j.obtener_jugador(con, luis).curp is None
    with pytest.raises(ErrorUsuario, match="CURP dice"):
        j.editar_jugador(con, admin, luis, ana, "Luis", date(2015, 3, 5), jug.categoria_id, jug.numero,
                         curp=CURP_LUIS)


# --- Grupos ----------------------------------------------------------------------------

def test_una_categoria_con_varios_grupos(con, admin, cajero, ana):
    c2015 = categoria(con, "2015")
    assert c2015.id is not None
    a = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015.id, " A ", "Profe Juan", "Lun y mié 5 pm"))
    b = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015.id, "B"))
    assert [g.nombre_completo for g in ajustes.listar_grupos(con, c2015.id)] == ["2015 · A", "2015 · B"]
    with pytest.raises(ErrorUsuario, match="ya tiene un grupo"):
        ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015.id, "a"))
    with pytest.raises(ErrorPermiso):
        ajustes.guardar_grupo(con, cajero, ajustes.Grupo(None, c2015.id, "C"))
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO, grupo_id=a)
    mia = j.inscribir_jugador(con, admin, ana, "Mía López", date(2015, 9, 1), grupo_id=b)
    assert [f.grupo for f in j.buscar_jugadores(con)] == ["A", "B"]
    assert [f.jugador.id for f in j.buscar_jugadores(con, grupo_id=b)] == [mia]
    ajustes.guardar_grupo(con, admin, ajustes.Grupo(a, c2015.id, "A", activo=False))
    assert [g.nombre for g in ajustes.listar_grupos(con, c2015.id, solo_activos=True)] == ["B"]
    assert j.obtener_jugador(con, luis).grupo_id == a       # desactivar no le quita el grupo a nadie


def test_el_grupo_debe_ser_de_su_categoria(con, admin, ana):
    c2014 = categoria(con, "2014")
    assert c2014.id is not None
    otro = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2014.id, "A"))
    with pytest.raises(ErrorUsuario, match="es de la categoría 2014"):
        j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO, grupo_id=otro)


def test_cambiar_de_categoria_quita_el_grupo(con, admin, ana):
    c2015, femenil = categoria(con, "2015"), categoria(con, "Femenil")
    assert c2015.id is not None
    a = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015.id, "A"))
    sofi = j.inscribir_jugador(con, admin, ana, "Sofía López", NACIMIENTO, grupo_id=a)
    jug = j.obtener_jugador(con, sofi)
    j.editar_jugador(con, admin, sofi, ana, jug.nombre, NACIMIENTO, femenil.id, jug.numero)
    assert j.obtener_jugador(con, sofi).grupo_id is None


# --- Bajas y reingresos con adeudo ------------------------------------------------------------

def test_adeudo_de_jugador_y_bajas_con_adeudo(con, admin, ana, monkeypatch):
    monkeypatch.setattr(cg, "hoy", lambda: date(2026, 12, 4))
    monkeypatch.setattr(j, "hoy", lambda: date(2026, 12, 4))
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO, fecha_alta=date(2026, 11, 1))
    cg.generar(con, admin, "mensualidad", "2026-11")
    assert cg.total_saldo(cg.adeudo_de_jugador(con, luis)) == 60000
    assert resumen.bajas_con_adeudo(con) == []           # activo: no cuenta
    j.dar_de_baja(con, admin, luis, "Cambio de club")
    bajas = resumen.bajas_con_adeudo(con)
    assert [(b.jugador, b.saldo, b.fecha_baja) for b in bajas] == [("Luis López", 60000, "2026-12-04")]
    j.reingresar(con, admin, luis)
    assert resumen.bajas_con_adeudo(con) == []
    assert cg.total_saldo(cg.adeudo_de_jugador(con, luis)) == 60000     # reingresa con lo que debía


# --- Documentos ------------------------------------------------------------------------

def test_documentos_entregados_y_faltantes(con, admin, cajero, ana, tmp_path):
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO)
    acta, curp = [t.id for t in documentos.listar_tipos(con)][:2]
    assert acta is not None and curp is not None
    fila = documentos.resumen(con)[0]
    assert fila.faltan[:2] == ["Acta de nacimiento", "CURP"] and len(fila.faltan) == 5

    escaneo = tmp_path / "acta.pdf"
    escaneo.write_bytes(b"%PDF-1.4 acta")
    documentos.registrar_documento(con, cajero, luis, acta, date(2026, 12, 1), escaneo)
    documentos.registrar_documento(con, cajero, luis, curp)
    fila = documentos.resumen(con)[0]
    assert "Acta de nacimiento" not in fila.faltan and len(fila.faltan) == 3
    assert fila.entregados[acta].entregado == "2026-12-01"
    ruta = documentos.ruta_archivo(con, cajero, luis, acta)
    assert ruta.read_bytes() == b"%PDF-1.4 acta" and ruta.parent == documentos.carpeta(con)
    assert documentos.archivos(con) == [ruta]
    consultas = con.execute("SELECT COUNT(*) FROM bitacora WHERE accion='consulta de documento'").fetchone()[0]
    assert consultas == 1

    # Volver a registrarlo sin archivo conserva el escaneo.
    documentos.registrar_documento(con, cajero, luis, acta, date(2026, 12, 2))
    assert documentos.de_jugador(con, luis)[acta].archivo == ruta.name
    with pytest.raises(ErrorUsuario, match="no tiene archivo"):
        documentos.ruta_archivo(con, cajero, luis, curp)

    documentos.quitar_documento(con, cajero, luis, curp)
    assert "CURP" in documentos.resumen(con)[0].faltan
    assert ruta.is_file()                                  # el archivo no se borra
    assert documentos.resumen(con, solo_faltantes=True)


def test_documentos_validan_archivo_y_fecha(con, admin, ana, tmp_path):
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO)
    acta = documentos.listar_tipos(con)[0].id
    assert acta is not None
    otro = tmp_path / "acta.docx"
    otro.write_bytes(b"x")
    with pytest.raises(ErrorUsuario, match="PDF"):
        documentos.registrar_documento(con, admin, luis, acta, archivo=otro)
    with pytest.raises(ErrorUsuario, match="futura"):
        documentos.registrar_documento(con, admin, luis, acta, date(2099, 1, 1))
    with pytest.raises(ErrorUsuario):
        documentos.registrar_documento(con, None, luis, acta)


def test_tipos_de_documento(con, admin, cajero):
    nuevo = documentos.guardar_tipo(con, admin, documentos.TipoDocumento(None, "Carta responsiva"))
    assert documentos.listar_tipos(con)[-1].nombre == "Carta responsiva"
    with pytest.raises(ErrorUsuario, match="Ya existe"):
        documentos.guardar_tipo(con, admin, documentos.TipoDocumento(None, "carta responsiva"))
    with pytest.raises(ErrorPermiso):
        documentos.guardar_tipo(con, cajero, documentos.TipoDocumento(None, "Otro"))
    documentos.guardar_tipo(con, admin, documentos.TipoDocumento(nuevo, "Carta responsiva", 9, activo=False))
    assert "Carta responsiva" not in [t.nombre for t in documentos.listar_tipos(con, solo_activos=True)]


def test_escaneo_exige_el_aviso_firmado(con, admin, tmp_path):
    sin_firma = j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    mateo = j.inscribir_jugador(con, admin, sin_firma, "Mateo Peña", NACIMIENTO)
    acta = documentos.listar_tipos(con)[0].id
    assert acta is not None
    pdf = tmp_path / "acta.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(ErrorUsuario, match="aviso de privacidad"):
        documentos.registrar_documento(con, admin, mateo, acta, archivo=pdf)
    assert documentos.archivos(con) == []
    documentos.registrar_documento(con, admin, mateo, acta)          # sin escaneo sí se puede
    assert acta in documentos.de_jugador(con, mateo)


def test_la_bitacora_no_guarda_la_curp(con, admin, ana):
    luis = j.inscribir_jugador(con, admin, ana, "Luis López", NACIMIENTO)
    f = j.obtener_jugador(con, luis)
    j.editar_jugador(con, admin, luis, ana, f.nombre, NACIMIENTO, f.categoria_id, f.numero, CURP_LUIS)
    detalles = " ".join(str(x[0]) for x in con.execute("SELECT detalle FROM bitacora"))
    assert "cambio de CURP" in detalles and CURP_LUIS not in detalles
