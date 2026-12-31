"""Respaldos: automático, depuración, USB del club, avisos y restauración."""
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from nido_aguila.datos import conexion
from nido_aguila.datos.conexion import abrir, version
from nido_aguila.datos.migraciones import MIGRACIONES
from nido_aguila.servicios import jugadores as j
from nido_aguila.servicios import respaldo as r
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario


@pytest.fixture
def reloj(monkeypatch):
    """Hora controlada: reloj['t'] avanza a mano."""
    estado = {"t": datetime(2026, 12, 4, 9, 0, 0)}
    monkeypatch.setattr(r, "_ahora", lambda: estado["t"])
    return estado


@pytest.fixture
def usb(tmp_path, monkeypatch):
    """Una «unidad extraíble» falsa (carpeta) que se conecta y desconecta."""
    raiz = tmp_path / "USB"
    raiz.mkdir()
    conectadas = [raiz]
    monkeypatch.setattr(r, "unidades_extraibles", lambda: list(conectadas))
    return conectadas


def nombres(lista) -> list[str]:
    return [x.ruta.name for x in lista]


def test_crear_respaldo_es_una_copia_sana(con, admin, reloj):
    j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    nuevo = r.crear(con, "manual")
    assert nuevo.ruta.name == "club_2026-12-04_090000_manual.db" and nuevo.tipo_texto == "Manual"
    copia = sqlite3.connect(nuevo.ruta)
    assert copia.execute("SELECT nombre FROM tutores").fetchone()[0] == "Ana López"
    assert copia.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    copia.close()
    assert not list(nuevo.ruta.parent.glob("*.tmp"))
    assert r.crear(con, "manual").ruta.name == "club_2026-12-04_090001_manual.db"   # mismo segundo


def test_automatico_uno_por_dia_y_30_dias(con, reloj):
    assert r.automatico(con) is not None
    reloj["t"] += timedelta(hours=2)
    assert r.automatico(con) is None                       # al abrir: ya hay de hoy
    reloj["t"] += timedelta(hours=8)
    r.automatico(con, al_cerrar=True)                      # al cerrar: reemplaza el de la mañana
    assert nombres(r.listar(con)) == ["club_2026-12-04_190000_diario.db"]
    for _ in range(35):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    diarios = r.listar(con)
    assert len(diarios) == r.CONSERVAR_DIARIOS and diarios[0].fecha.date() == date(2027, 1, 8)


def test_otros_tipos_guardan_10(con, reloj):
    for _ in range(12):
        reloj["t"] += timedelta(minutes=1)
        r.crear(con, "manual")
    r.automatico(con)
    assert [x.tipo for x in r.listar(con)].count("manual") == r.CONSERVAR_OTROS
    assert [x.tipo for x in r.listar(con)].count("diario") == 1


def test_cada_hora_solo_si_hubo_cambios(con, admin, reloj):
    r.automatico(con)
    j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    reloj["t"] += timedelta(minutes=59)
    assert r.cada_hora(con) is None                        # todavía no pasa una hora
    reloj["t"] += timedelta(minutes=1)
    nuevo = r.cada_hora(con)
    assert nuevo is not None and nuevo.tipo_texto == "Cada hora"
    reloj["t"] += timedelta(hours=3)
    assert r.cada_hora(con) is None                        # nadie guardó nada
    for i in range(12):
        reloj["t"] += timedelta(hours=1)
        j.guardar_tutor(con, admin, j.Tutor(None, f"Tutor {i}", f"84412300{i:02}"))
        assert r.cada_hora(con) is not None
    tipos = [x.tipo for x in r.listar(con)]
    assert tipos.count("cada-hora") == r.CONSERVAR_OTROS and tipos.count("diario") == 1


def meses(base) -> dict[str, list[str]]:
    return {c.name: sorted(x.name for x in c.iterdir()) for c in sorted((base / r.CARPETA_MESES).iterdir())}


def test_uno_de_cada_mes_que_no_se_borra(con, admin, usb, reloj):
    destino = r.marcar_usb(con, admin, usb[0])
    for _ in range(100):                                   # del 4 de diciembre al 14 de marzo
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    esperado = {"2026-12 diciembre": ["club_2026-12-31_090000_diario.db"],
                "2027-01 enero": ["club_2027-01-31_090000_diario.db"],
                "2027-02 febrero": ["club_2027-02-28_090000_diario.db"],
                "2027-03 marzo": ["club_2027-03-14_090000_diario.db"]}
    assert meses(r.carpeta(con)) == esperado and meses(destino) == esperado
    assert [x.mes_texto for x in r.listar_meses(con)] == ["Marzo 2027", "Febrero 2027", "Enero 2027", "Diciembre 2026"]
    assert [x.tipo for x in r.listar(con)].count("diario") == r.CONSERVAR_DIARIOS      # los del mes no cuentan entre los recientes
    # Con la USB desconectada dos meses, al conectarla le llegan los que faltan y no pierde los suyos.
    usb_raiz = usb.pop()
    for _ in range(60):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    (r.listar_meses(con)[-1].ruta).unlink()                # diciembre ya solo está en la USB
    usb.append(usb_raiz)
    r.copiar_a_usb(con)
    assert list(meses(destino)) == ["2026-12 diciembre", "2027-01 enero", "2027-02 febrero", "2027-03 marzo",
                                    "2027-04 abril", "2027-05 mayo"]


def test_el_mes_conserva_lo_de_antes_de_restablecer(con, admin, reloj):
    previo = r.restablecer(con, admin, "secreta1")
    for _ in range(3):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    assert meses(r.carpeta(con)) == {"2026-12 diciembre": [previo.ruta.name, "club_2026-12-07_090000_diario.db"]}


def test_restaurar_uno_del_mes_desde_la_usb_trae_los_escaneos(con, admin, usb, reloj):
    from nido_aguila.servicios import documentos
    escaneo = documentos.carpeta(con) / "jugador1_doc1_20261204_090000.pdf"
    escaneo.parent.mkdir(parents=True)
    escaneo.write_bytes(b"%PDF")
    destino = r.marcar_usb(con, admin, usb[0])
    escaneo.unlink()
    r.restaurar(con, admin, next((destino / r.CARPETA_MESES).glob("*/*.db")))
    assert escaneo.exists()


def test_guardar_copia_donde_elija(con, admin, cajero, reloj, tmp_path):
    uno = r.crear(con, "manual")
    lugar = tmp_path / "memoria"
    with pytest.raises(ErrorUsuario, match="No se pudo guardar"):
        r.guardar_copia(con, admin, uno, lugar)            # la memoria ya no está
    lugar.mkdir()
    with pytest.raises(ErrorPermiso):
        r.guardar_copia(con, cajero, uno, lugar)
    copia = r.guardar_copia(con, admin, uno, lugar)
    assert r.revisar(copia) == MIGRACIONES[-1][0] and [x.name for x in lugar.iterdir()] == [uno.ruta.name]
    with pytest.raises(ErrorUsuario, match="ya está"):
        r.guardar_copia(con, admin, uno, lugar)


def test_respaldo_manual_solo_admin(con, admin, cajero, reloj):
    with pytest.raises(ErrorPermiso):
        r.respaldar_manual(con, cajero)
    r.respaldar_manual(con, admin)
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "respaldo manual"


def test_usb_del_club(con, admin, usb, reloj, tmp_path):
    assert "Todavía no hay USB" in r.aviso_usb(con, date(2026, 12, 4))
    r.automatico(con)                                      # sin USB marcada: no copia
    assert not (usb[0] / r.CARPETA_USB).exists()
    with pytest.raises(ErrorUsuario, match="ya no está conectada"):
        r.marcar_usb(con, admin, tmp_path / "otra")
    destino = r.marcar_usb(con, admin, usb[0])
    assert nombres(r._en(destino)) == ["club_2026-12-04_090000_diario.db"]
    assert "datos personales" in (destino / r.MARCA_USB).read_text(encoding="utf-8")
    assert r.aviso_usb(con, date(2026, 12, 4)) == ""
    # Desconectada varios días: los respaldos siguen localmente y el inicio avisa
    usb.clear()
    for _ in range(7):
        reloj["t"] += timedelta(days=1)
        r.automatico(con)
    assert "Hace 7 días" in r.aviso_usb(con, date(2026, 12, 11))
    # Al conectarla se copian los que faltan
    usb.append(tmp_path / "USB")
    assert r.copiar_a_usb(con) == destino
    assert len(r._en(destino)) == 8 and r.aviso_usb(con, date(2026, 12, 11)) == ""


def test_usb_cualquiera_no_recibe_datos(con, admin, usb, reloj, tmp_path):
    r.marcar_usb(con, admin, usb[0])
    ajena = tmp_path / "AJENA"
    (ajena / r.CARPETA_USB).mkdir(parents=True)
    (ajena / r.CARPETA_USB / r.MARCA_USB).write_text("otro-club", encoding="utf-8")
    usb[:] = [ajena]
    reloj["t"] += timedelta(days=1)
    r.automatico(con)
    assert r._en(ajena / r.CARPETA_USB) == [] and r.usb_conectada(con) is None


def test_marcar_usb_solo_admin(con, cajero, usb):
    with pytest.raises(ErrorPermiso):
        r.marcar_usb(con, cajero, usb[0])


def test_restaurar(con, admin, cajero, reloj):
    j.guardar_tutor(con, admin, j.Tutor(None, "Ana López", "8441234567"))
    copia = r.crear(con, "manual")
    j.guardar_tutor(con, admin, j.Tutor(None, "José Peña", "8180001234"))
    with pytest.raises(ErrorPermiso):
        r.restaurar(con, cajero, copia.ruta)
    reloj["t"] += timedelta(minutes=5)
    previo = r.restaurar(con, admin, copia.ruta)
    assert [f[0] for f in con.execute("SELECT nombre FROM tutores")] == ["Ana López"]
    assert previo is not None and previo.tipo == "antes-de-restaurar"
    assert sqlite3.connect(previo.ruta).execute("SELECT COUNT(*) FROM tutores").fetchone()[0] == 2
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "respaldo restaurado"


def test_restaurar_en_programa_recien_instalado(tmp_path, admin, con, reloj):
    """Sin usuarios (PC nueva) se puede restaurar sin sesión."""
    copia = r.crear(con, "manual")
    nueva = abrir(tmp_path / "nueva" / "club.db")
    try:
        assert r.restaurar(nueva, None, copia.ruta) is None
        assert nueva.execute("SELECT usuario FROM usuarios").fetchone()[0] == "oscar"
    finally:
        nueva.close()


def test_restaurar_respaldo_viejo_lo_actualiza(tmp_path, con, admin):
    vieja = tmp_path / "vieja.db"
    c = sqlite3.connect(vieja, isolation_level=None)
    conexion.migrar(c, MIGRACIONES[:3])
    c.execute("INSERT INTO usuarios (usuario, nombre, rol, clave_hash, creado) VALUES ('ana','Ana','admin','x','2026')")
    c.close()
    r.restaurar(con, admin, vieja)
    assert version(con) == MIGRACIONES[-1][0]


@pytest.mark.parametrize("contenido, mensaje", [(b"no soy una base", "no es un respaldo"),
                                                 (None, "no es un respaldo")])
def test_restaurar_rechaza_archivos_malos(con, admin, tmp_path, contenido, mensaje):
    ruta = tmp_path / "malo.db"
    if contenido is None:
        sqlite3.connect(ruta).execute("CREATE TABLE cosa (x)").connection.close()
    else:
        ruta.write_bytes(contenido * 100)
    with pytest.raises(ErrorUsuario, match=mensaje):
        r.restaurar(con, admin, ruta)
    assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1      # nada cambió


def test_restaurar_rechaza_version_mas_nueva(con, admin, tmp_path, reloj):
    copia = r.crear(con, "manual")
    c = sqlite3.connect(copia.ruta)
    c.execute("PRAGMA user_version = 999")
    c.close()
    with pytest.raises(ErrorUsuario, match="más nueva"):
        r.restaurar(con, admin, copia.ruta)


def test_respaldo_antes_de_actualizar_el_esquema(tmp_path):
    ruta = tmp_path / "club.db"
    c = sqlite3.connect(ruta, isolation_level=None)
    conexion.migrar(c, MIGRACIONES[:4])
    c.close()
    nueva = abrir(ruta)
    nueva.close()
    respaldos = list((tmp_path / "respaldos").glob("club_*_antes-de-actualizar.db"))
    assert len(respaldos) == 1
    assert sqlite3.connect(respaldos[0]).execute("PRAGMA user_version").fetchone()[0] == 4
    abrir(ruta).close()                                   # ya al día: no hace otro
    assert len(list((tmp_path / "respaldos").glob("*.db"))) == 1


# --- Restablecer --------------------------------------------------------------------------

def test_restablecer_deja_todo_como_recien_instalado(con, admin, datos, usb, tmp_path):
    from nido_aguila.servicios import documentos
    r.marcar_usb(con, admin, usb[0])
    escaneo = documentos.carpeta(con) / "jugador1_doc1_20261204_090000.pdf"
    escaneo.parent.mkdir(parents=True)
    escaneo.write_bytes(b"%PDF")
    previo = r.restablecer(con, admin, "secreta1")
    fabrica = abrir(tmp_path / "fabrica" / "club.db")
    tablas = [f[0] for f in fabrica.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for t in tablas:
        if t not in ("bitacora", "sqlite_sequence"):
            cuenta = f'SELECT COUNT(*) FROM "{t}"'
            assert con.execute(cuenta).fetchone()[0] == fabrica.execute(cuenta).fetchone()[0], t
    fabrica.close()
    assert version(con) == MIGRACIONES[-1][0]
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert [f[0] for f in con.execute("SELECT accion FROM bitacora")] == ["sistema restablecido"]
    assert not r.usb_configurada(con) and documentos.archivos(con) == []
    # Lo de antes se puede recuperar completo, sin sesión, con los escaneos
    assert previo.tipo == "antes-de-restablecer" and previo.ruta.exists()
    assert (usb[0] / r.CARPETA_USB / previo.ruta.name).exists()
    r.restaurar(con, None, previo.ruta)
    assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 1
    assert escaneo.exists()


def test_restablecer_exige_administrador_y_contrasena(con, admin, cajero):
    with pytest.raises(ErrorPermiso):
        r.restablecer(con, cajero, "cajera1")
    with pytest.raises(ErrorUsuario, match="contraseña no es correcta"):
        r.restablecer(con, admin, "otra")
    assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 2 and r.listar(con) == []


def test_sin_respaldo_no_se_restablece(con, admin, monkeypatch):
    def falla(*_a):
        raise conexion.ErrorBase("La copia salió dañada.")
    monkeypatch.setattr(r, "copiar_base", falla)
    with pytest.raises(ErrorUsuario, match="No se pudo hacer el respaldo"):
        r.restablecer(con, admin, "secreta1")
    assert con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1
