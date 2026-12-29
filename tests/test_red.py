"""Dos computadoras (etapa 11, prueba de concepto): codec, servidor de la principal y conexión de la segunda."""
import json
import sqlite3
import subprocess
import sys
import threading
from datetime import date, datetime
from pathlib import Path

import pytest

from nido_aguila import __version__
from nido_aguila.red import codec
from nido_aguila.red.cliente import ConexionRemota, ErrorConexion, ErrorSesion
from nido_aguila.red.remota import REGISTRO
from nido_aguila.red.servidor import Peticion, Servidor
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import cobros, jugadores, reportes, usuarios
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario

RAIZ = Path(__file__).resolve().parent.parent
AHORA = "2026-12-02 10:00:00"


# --- codec ----------------------------------------------------------------------------------------------------

def _ida_y_vuelta(valor):
    return codec.decodificar(json.loads(json.dumps(codec.codificar(valor))))


def test_codec_conserva_tipos():
    valor = {1: (date(2026, 12, 5), datetime(2026, 12, 5, 9, 30)), "ruta": Path("a/b.pdf"), "b": b"\x00\xff",
             "lista": [1, "dos", None, True], "conjunto": {3, 4}}
    assert _ida_y_vuelta(valor) == valor


def test_codec_arma_dataclasses_de_servicios():
    s = usuarios.Sesion(1, "oscar", "Oscar", "admin")
    assert _ida_y_vuelta([s]) == [s]


def test_codec_rechaza_clases_ajenas_y_campos_de_otra_version():
    with pytest.raises(codec.ErrorCodec):
        codec.codificar(object())
    for nombre in ("os.system", "subprocess.Popen", "usuarios.hash_clave", "../x.Y", "cobros.Recibo.mro"):
        with pytest.raises(codec.ErrorCodec):
            codec.decodificar({"$t": "dc", "c": nombre, "v": {}})
    with pytest.raises(codec.ErrorCodec, match="otra versión"):
        codec.decodificar({"$t": "dc", "c": "usuarios.Sesion", "v": {"id": 1}})
    with pytest.raises(codec.ErrorCodec):
        codec.decodificar({"$t": "pickle", "v": "..."})


def test_lista_cerrada_sin_respaldos_ni_archivos():
    import nido_aguila.servicios.todas  # noqa: F401
    assert "cobros.cobrar" in REGISTRO and "jugadores.buscar_jugadores" in REGISTRO
    for prohibida in ("respaldo.restaurar", "respaldo.crear", "bitacora.registrar", "ajustes.guardar_logo",
                      "documentos.registrar_documento", "carga.cargar"):
        assert prohibida not in REGISTRO


# --- servidor y conexión remota --------------------------------------------------------------------------------

@pytest.fixture
def familia(con: sqlite3.Connection) -> dict[str, int]:
    """Un tutor con un hijo y dos cargos grandes (para cobrar muchas veces un centavo)."""
    ids: dict[str, int] = {}
    ids["tutor"] = con.execute("INSERT INTO tutores (nombre, telefono, creado) VALUES ('Ana López','8440000000',?)",
                               (AHORA,)).lastrowid or 0
    categoria = con.execute("SELECT id FROM categorias WHERE nombre='2015'").fetchone()[0]
    ids["jugador"] = con.execute(
        "INSERT INTO jugadores (tutor_id, numero, nombre, fecha_nac, categoria_id, fecha_alta, creado)"
        " VALUES (?,1,'Luis López','2015-03-04',?,'2026-12-02',?)", (ids["tutor"], categoria, AHORA)).lastrowid or 0
    concepto = con.execute("SELECT id FROM conceptos WHERE tipo='mensualidad'").fetchone()[0]
    for clave, periodo, importe in (("cargo", "2026-11", 100000000), ("otro", "2026-12", 100000000),
                                    ("mensualidad", "2026-10", 60000)):
        ids[clave] = con.execute(
            "INSERT INTO cargos (jugador_id, concepto_id, periodo, descripcion, importe, creado)"
            " VALUES (?,?,?,'Mensualidad',?,?)", (ids["jugador"], concepto, periodo, importe, AHORA)).lastrowid or 0
    return ids


@pytest.fixture
def servidor(con: sqlite3.Connection, tmp_path):
    s = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0).iniciar()
    yield s
    s.detener()


def _remota(servidor: Servidor) -> ConexionRemota:
    return ConexionRemota.conectar("127.0.0.1", servidor.puerto, limite=10)


def test_entrar_y_leer_igual_que_en_la_principal(con, servidor, admin, familia):
    remota = _remota(servidor)
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)                   # sin entrar no se obtiene nada
    with pytest.raises(ErrorUsuario, match="Usuario o contraseña"):
        usuarios.iniciar_sesion(remota, "oscar", "otra")
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    assert sesion == admin and remota.token
    assert jugadores.buscar_jugadores(remota, "luis") == jugadores.buscar_jugadores(con, "luis")
    assert cobros.adeudos_de_tutor(remota, familia["tutor"]) == cobros.adeudos_de_tutor(con, familia["tutor"])


def test_cobrar_desde_la_segunda_pc(con, servidor, admin, familia):
    remota = _remota(servidor)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    pago = cobros.cobrar(remota, sesion, familia["tutor"], {familia["cargo"]: 50000}, "efectivo")
    recibo = cobros.obtener_recibo(con, pago)                # se guardó en la base de la principal
    assert recibo.folio == "0001/26" and recibo.total == 50000
    assert cobros.obtener_recibo(remota, pago) == recibo
    assert cg.obtener_cargo(con, familia["cargo"]).saldo == 100000000 - 50000
    with pytest.raises(ErrorUsuario, match="Elige la forma de pago"):   # los errores llegan con su mensaje
        cobros.cobrar(remota, sesion, familia["tutor"], {familia["cargo"]: 1}, "trueque")


def test_la_sesion_es_la_del_token_no_la_que_manda_la_otra_pc(con, servidor, admin, cajero):
    remota = _remota(servidor)
    usuarios.iniciar_sesion(remota, "caja", "cajera1")
    falsa = usuarios.Sesion(admin.id, "oscar", "Oscar Elías", "admin")
    with pytest.raises(ErrorPermiso):
        reportes.ingresos(remota, falsa, date(2026, 12, 1), date(2026, 12, 31))
    with pytest.raises(ErrorPermiso):
        usuarios.crear_usuario(remota, falsa, "intruso", "Intruso", "admin", "secreta9")
    assert [u.usuario for u in usuarios.listar_usuarios(con)] == ["caja", "oscar"]


def test_solo_funciones_de_la_lista(servidor, admin):
    remota = _remota(servidor)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    for nombre in ("respaldo.restaurar", "bitacora.registrar", "os.system", "usuarios._obtener"):
        with pytest.raises(ErrorPermiso, match="no se puede pedir"):
            remota.llamar(nombre, (), {})
    with pytest.raises(ErrorUsuario, match="computadora principal"):
        remota.execute("SELECT * FROM usuarios")             # la segunda PC no tiene base propia


def test_operacion_repetida_no_cobra_dos_veces(con, servidor, admin, familia):
    remota = _remota(servidor)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    args = codec.codificar((admin, familia["tutor"], {familia["cargo"]: 100}, "efectivo"))
    p = Peticion("cobros.cobrar", args, codec.codificar({}), remota.token, "op-1")
    primera, repetida = servidor.atender(p), servidor.atender(p)   # se cortó la red y la otra PC reintentó
    assert primera == repetida and "ok" in primera
    assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 1
    ajena = servidor.atender(Peticion("cobros.cobrar", args, codec.codificar({}), None, "op-1"))
    assert "ok" not in ajena and ajena["error"]["tipo"] == "ErrorSesion"   # otra sesión no ve esa respuesta


def test_versiones_distintas_no_entran(servidor, admin, monkeypatch):
    import nido_aguila.red.cliente as cliente
    monkeypatch.setattr(cliente, "__version__", "0.9.0")
    with pytest.raises(ErrorUsuario, match=f"principal tiene la {__version__} y esta la 0.9.0"):
        usuarios.iniciar_sesion(_remota(servidor), "oscar", "secreta1")


def test_sin_la_principal_avisa_y_no_se_congela(monkeypatch):
    import nido_aguila.red.cliente as cliente
    monkeypatch.setattr(cliente.time, "sleep", lambda _s: None)
    remota = ConexionRemota.conectar("127.0.0.1", 9, limite=1)      # nadie escucha en ese puerto
    with pytest.raises(ErrorConexion, match="no se guardó"):
        usuarios.iniciar_sesion(remota, "oscar", "secreta1")


def test_mismo_adeudo_desde_dos_cajas_nunca_se_paga_de_mas(con, servidor, admin, familia):
    resultados: list[str] = []

    def caja() -> None:
        r = _remota(servidor)
        s = usuarios.iniciar_sesion(r, "oscar", "secreta1")
        try:
            cobros.cobrar(r, s, familia["tutor"], {familia["mensualidad"]: 60000}, "efectivo")
            resultados.append("cobró")
        except ErrorUsuario as e:
            resultados.append(str(e))

    hilos = [threading.Thread(target=caja) for _ in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert resultados.count("cobró") == 1
    assert all("debe $0.00" in r for r in resultados if r != "cobró")
    assert cg.obtener_cargo(con, familia["mensualidad"]).saldo == 0


CLIENTE = """
import sys
from nido_aguila.red.cliente import ConexionRemota
from nido_aguila.servicios import cobros, usuarios
puerto, tutor, cargo, veces = map(int, sys.argv[1:])
r = ConexionRemota.conectar("127.0.0.1", puerto)
s = usuarios.iniciar_sesion(r, "oscar", "secreta1")
for _ in range(veces):
    cobros.cobrar(r, s, tutor, {cargo: 1}, "efectivo")
"""


def test_folios_consecutivos_con_dos_cajas_a_la_vez(con, servidor, admin, familia, tmp_path):
    veces = 150
    otra_pc = subprocess.Popen([sys.executable, "-c", CLIENTE, str(servidor.puerto), str(familia["tutor"]),
                                str(familia["cargo"]), str(veces)], cwd=RAIZ, stderr=subprocess.PIPE, text=True)
    local = sqlite3.connect(tmp_path / "club.db", isolation_level=None, timeout=10)   # la caja de la principal
    local.row_factory = sqlite3.Row
    local.execute("PRAGMA foreign_keys = ON")
    for _ in range(veces):
        cobros.cobrar(local, admin, familia["tutor"], {familia["otro"]: 1}, "efectivo")
    _, errores = otra_pc.communicate(timeout=120)
    local.close()
    assert otra_pc.returncode == 0, errores
    folios = [f[0] for f in con.execute("SELECT consecutivo FROM pagos ORDER BY consecutivo")]
    assert folios == list(range(1, 2 * veces + 1))           # sin huecos ni repetidos
    cobrado = con.execute("SELECT SUM(total) FROM pagos").fetchone()[0]
    assert cobrado == 2 * veces
    assert cg.obtener_cargo(con, familia["cargo"]).saldo == 100000000 - veces


# --- pantallas en la segunda PC ---------------------------------------------------------------------------------

def test_pantallas_abren_desde_la_segunda_pc(con, servidor, admin, familia, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from nido_aguila.ui.estilos import QSS
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(QSS)
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path / "segunda"))
    fallas: list[str] = []
    import nido_aguila.ui.comun as comun
    monkeypatch.setattr(comun.QMessageBox, "critical", lambda *a, **k: fallas.append(str(a[2])))
    monkeypatch.setattr(comun.QMessageBox, "warning", lambda *a, **k: fallas.append(str(a[2])))
    remota = _remota(servidor)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    v = VentanaPrincipal(remota, sesion)
    assert "respaldos" not in v.botones and "carga" not in v.botones   # se hacen en la principal
    assert not v.reloj_usb.isActive()
    for clave in v.botones:
        v.ir(clave)
        app.processEvents()
    assert fallas == []
    assert v.cobro.cobrar.tabla_familias.rowCount() == 1             # los datos son los de la principal


def test_archivos_de_la_segunda_pc_se_quedan_en_ella(con, servidor, admin, monkeypatch, tmp_path):
    from nido_aguila.servicios import ajustes
    propia = tmp_path / "segunda"
    monkeypatch.setenv("NIDO_CARPETA", str(propia))
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG logo del club")
    ajustes.guardar_logo(con, admin, logo)
    remota = _remota(servidor)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    copia = ajustes.logos(remota)[0]                       # el logo viaja y se guarda una copia local
    assert copia.parent == propia / "de-la-principal" and copia.read_bytes() == logo.read_bytes()
    assert ajustes.carpeta_de(remota) == propia             # PDF y reportes de esta PC, en esta PC
