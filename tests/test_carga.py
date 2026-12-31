"""Carga masiva desde Excel: plantilla, revisión sin guardar y carga."""
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from PySide6.QtWidgets import QApplication

from nido_aguila.datos.conexion import transaccion
from nido_aguila.servicios import ajustes, carga, respaldo
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.ui import carga as ui_carga


def llenar(con, ruta: Path, *filas: dict[str, object]) -> Path:
    carga.crear_plantilla(con, ruta)
    libro = load_workbook(ruta)
    hoja = libro["Jugadores"]
    claves = [c.clave for c in carga.COLUMNAS]
    for i, fila in enumerate(filas, start=3):
        for clave, valor in fila.items():
            hoja.cell(i, claves.index(clave) + 1).value = valor  # type: ignore[assignment]
    libro.save(ruta)
    return ruta


def nino(nombre: str, nacimiento: object = datetime(2015, 3, 4), tutor: object = "Ana López",
         telefono: object = "8441234567", **mas: object) -> dict[str, object]:
    return {"nombre": nombre, "nacimiento": nacimiento, "tutor": tutor, "telefono": telefono, **mas}


def cuantos(con, que: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {que}").fetchone()[0]


def test_plantilla_trae_columnas_y_categorias(con, admin, tmp_path):
    libro = load_workbook(carga.crear_plantilla(con, tmp_path / "p.xlsx"))
    assert libro.sheetnames == ["Jugadores", "Listas", "Instrucciones"]
    assert libro["Jugadores"]["A2"].value == "Nombre del jugador *"
    assert libro["Listas"].sheet_state == "hidden"
    assert "2015" in [c.value for c in libro["Listas"]["A"]]
    with pytest.raises(ErrorUsuario, match="vacía"):
        carga.leer(tmp_path / "p.xlsx")


def test_revisar_no_guarda_y_cargar_si(con, admin, tmp_path):
    c2015 = next(c.id for c in ajustes.listar_categorias(con) if c.nombre == "2015")
    assert c2015 is not None
    ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, c2015, "A"))
    ruta = llenar(con, tmp_path / "p.xlsx",
                  nino("Luis López", curp="LORL150304HCLPMSA9", grupo="a", numero=2, alta="01/09/2026"),
                  nino("Sofía López", "20/08/2013", "ana lopez", 8441234567.0, correo="ana@correo.com",
                       em_nombre="Rosa", firma=datetime(2026, 11, 1)),
                  nino("Vale Peña", date(2011, 1, 9), "José Peña", "818 000 1234", categoria="femenil"))
    bitacora = cuantos(con, "bitacora")
    r = carga.revisar(con, admin, ruta)
    assert [(f.renglon, f.estado, f.categoria, f.numero) for f in r.filas] == [
        (3, "nuevo", "2015 · A", 2), (4, "nuevo", "2013", 3), (5, "nuevo", "Femenil", 4)]
    assert r.tutores_nuevos == 2
    assert (cuantos(con, "jugadores"), cuantos(con, "tutores"), cuantos(con, "bitacora")) == (0, 0, bitacora)

    hecho = carga.cargar(con, admin, r)
    assert len(hecho.con_estado(carga.NUEVO)) == 3 and cuantos(con, "tutores") == 2
    ana = j.listar_tutores(con, "Ana")[0]
    assert ana.hijos_activos == 2
    # Los datos del tutor se juntan aunque vengan en el renglón del segundo hijo.
    assert (ana.tutor.correo, ana.tutor.emergencia_nombre, ana.tutor.consentimiento_fecha) == (
        "ana@correo.com", "Rosa", "2026-11-01")
    luis = j.buscar_jugadores(con, "Luis")[0]
    assert (luis.jugador.numero, luis.jugador.fecha_alta, luis.grupo) == (2, "2026-09-01", "A")
    assert any(x.tipo == "manual" for x in respaldo.listar(con))
    # Subir el mismo archivo otra vez no repite a nadie.
    otra = carga.revisar(con, admin, ruta)
    assert {f.estado for f in otra.filas} == {"registrado"}
    with pytest.raises(ErrorUsuario, match="No hay jugadores nuevos"):
        carga.cargar(con, admin, otra)


def test_plantilla_trae_los_grupos_por_categoria(con, admin, tmp_path):
    ids = {c.nombre: c.id or 0 for c in ajustes.listar_categorias(con)}
    for categoria, grupo in (("2015", "A"), ("2015", "B"), ("2014", "A"), ("Femenil", "Tarde")):
        ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, ids[categoria], grupo, "Beto", "Lunes"))
    apagado = ajustes.guardar_grupo(con, admin, ajustes.Grupo(None, ids["2015"], "Viejo"))
    ajustes.guardar_grupo(con, admin, ajustes.Grupo(apagado, ids["2015"], "Viejo", activo=False))
    ruta = llenar(con, tmp_path / "p.xlsx",
                  nino("De La Lista", grupo="2015 · B"),
                  nino("Sin Punto", grupo="2015 a"),
                  nino("Como Antes", grupo="A"),
                  nino("Otro Año", grupo="2014 · A"),
                  nino("Vale Peña", grupo="Femenil · Tarde"),
                  nino("Año A Mano", categoria="2014", grupo="2014 · A"),
                  nino("No Coincide", categoria="2014", grupo="2015 · A"),
                  nino("Desactivado", grupo="2015 · Viejo"))
    libro = load_workbook(ruta)
    lista = [c.value for c in libro["Listas"]["B"] if c.value]
    assert sorted(lista[1:]) == ["2014 · A", "2015 · A", "2015 · B", "Femenil · Tarde"]
    assert ("2015 · B", "Beto · Lunes") in [f[:2] for f in libro["Instrucciones"].iter_rows(values_only=True)]
    r = carga.revisar(con, admin, ruta)
    assert [f.categoria for f in r.filas[:6]] == ["2015 · B", "2015 · A", "2015 · A", "2014 · A", "Femenil · Tarde",
                                                  "2014 · A"]
    assert [bool(f.mensaje) for f in r.filas[:6]] == [False, False, False, True, False, False]
    assert "nació en 2015" in r.filas[3].mensaje
    assert "es de la categoría 2015" in r.filas[6].mensaje and "no tiene un grupo" in r.filas[7].mensaje
    carga.cargar(con, admin, r)
    assert j.buscar_jugadores(con, "De La Lista")[0].grupo == "B"


def test_problemas_por_renglon_y_se_cargan_los_buenos(con, admin, tmp_path):
    ruta = llenar(con, tmp_path / "p.xlsx",
                  nino("Bien Uno"),
                  nino("Sin Tutor", tutor=None, telefono=None),
                  nino("Fecha Mala", "31/02/2015"),
                  nino("Tel Malo", tutor="Pedro", telefono="123"),
                  nino("Cat Mala", categoria="1999"),
                  nino("Grupo Malo", grupo="Z"),
                  nino("Curp Mala", curp="LORL140304HCLPMSA9"),
                  nino("bien uno"),
                  nino("Num Malo", numero="siete"),
                  nino("Solo Con Error", tutor="Tutor Huérfano", telefono="8449998877", curp="X"))
    r = carga.revisar(con, admin, ruta)
    assert r.filas[0].estado == "nuevo" and {f.estado for f in r.filas[1:]} == {"problema"}
    for fila, texto in zip(r.filas[1:], ("Falta: nombre del tutor", "no existe en el calendario", "10 dígitos",
                                        "No existe la categoría", "no tiene un grupo", "CURP dice", "ya está registrado",
                                        "número entero", "18 letras")):
        assert texto in fila.mensaje
    assert r.tutores_nuevos == 1
    carga.cargar(con, admin, r)
    assert cuantos(con, "jugadores") == 1
    assert [t.tutor.nombre for t in j.listar_tutores(con)] == ["Ana López"]     # no quedan tutores sin hijos


def test_usa_al_tutor_que_ya_existe_y_avisa_del_telefono_repetido(con, admin, tmp_path):
    ana = j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    ruta = llenar(con, tmp_path / "p.xlsx", nino("Luis López"), nino("Iker Ruiz", tutor="Raúl Ruiz"))
    r = carga.cargar(con, admin, carga.revisar(con, admin, ruta))
    assert r.tutores_nuevos == 1 and "también es de Ana López" in r.filas[1].mensaje
    assert [h.nombre for h in j.hijos_de(con, ana)] == ["Luis López"]


def test_numero_escrito_se_respeta_aunque_vaya_despues(con, admin, tmp_path):
    r = carga.revisar(con, admin, llenar(con, tmp_path / "p.xlsx", nino("Uno"), nino("Dos", numero="1")))
    assert [f.numero for f in r.filas] == [2, 1]


def test_archivos_que_no_son_la_plantilla(con, admin, tmp_path):
    malo = tmp_path / "x.xlsx"
    malo.write_text("no soy excel")
    with pytest.raises(ErrorUsuario, match="válido"):
        carga.revisar(con, admin, malo)
    with pytest.raises(ErrorUsuario, match="xlsx"):
        carga.revisar(con, admin, tmp_path / "x.csv")
    libro = Workbook()
    libro.save(tmp_path / "otro.xlsx")
    with pytest.raises(ErrorUsuario, match="Faltan: Nombre del jugador"):
        carga.revisar(con, admin, tmp_path / "otro.xlsx")


def test_solo_administradores(con, admin, cajero, tmp_path):
    ruta = llenar(con, tmp_path / "p.xlsx", nino("Luis López"))
    with pytest.raises(ErrorPermiso):
        carga.revisar(con, cajero, ruta)
    with pytest.raises(ErrorPermiso):
        carga.cargar(con, cajero, carga.revisar(con, admin, ruta))


def test_si_algo_falla_a_la_mitad_no_queda_nada(con, admin, tmp_path, monkeypatch):
    r = carga.revisar(con, admin, llenar(con, tmp_path / "p.xlsx", nino("Luis López"), nino("Iker López")))
    original = j.inscribir_jugador

    def falla(*args, **kw):
        if args[3] == "Iker López":
            raise RuntimeError("se fue la luz")
        return original(*args, **kw)

    monkeypatch.setattr(j, "inscribir_jugador", falla)
    with pytest.raises(RuntimeError):
        carga.cargar(con, admin, r)
    assert (cuantos(con, "jugadores"), cuantos(con, "tutores")) == (0, 0) and not con.in_transaction


def test_transaccion_dentro_de_otra(con):
    with transaccion(con):
        con.execute("INSERT INTO bitacora (fecha, accion) VALUES ('2026-01-01', 'afuera')")
        with pytest.raises(ValueError):
            with transaccion(con):
                con.execute("INSERT INTO bitacora (fecha, accion) VALUES ('2026-01-01', 'adentro')")
                raise ValueError
    assert [f[0] for f in con.execute("SELECT accion FROM bitacora WHERE accion IN ('afuera','adentro')")] == ["afuera"]


def test_pantalla(con, admin, tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    vistos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui_carga, nombre, lambda _p, t: vistos.append(t))
    monkeypatch.setattr(ui_carga, "confirmar", lambda _p, t: vistos.append(t) or True)
    abiertos: list[Path] = []
    monkeypatch.setattr(ui_carga, "abrir_archivo", abiertos.append)
    monkeypatch.setattr(ui_carga.QFileDialog, "getSaveFileName", lambda *_: (str(tmp_path / "nueva"), ""))
    p = ui_carga.PaginaCarga(con, admin)
    p._plantilla()
    assert abiertos == [tmp_path / "nueva.xlsx"] and abiertos[0].is_file()
    assert not p.cargar.isEnabled()
    p.revisar(abiertos[0])
    assert "vacía" in vistos[-1]
    p.revisar(llenar(con, tmp_path / "p.xlsx", nino("Luis López"), nino("Mal", "ayer")))
    assert p.cargar.text() == "Cargar 1 jugador" and p.tabla.rowCount() == 2
    p.solo_problemas.setChecked(True)
    assert p.tabla.rowCount() == 1
    p._cargar()
    assert "1 renglón tiene problemas" in vistos[-2] and "Se registró a 1 jugador" in vistos[-1]
    assert not p.cargar.isEnabled() and cuantos(con, "jugadores") == 1
