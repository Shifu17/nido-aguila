"""Dos computadoras (etapa 11, prueba de concepto): codec, servidor de la principal y conexión de la segunda."""
import json
import sqlite3
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from nido_aguila import __version__
from nido_aguila.red import codec
from nido_aguila.red import cliente
from nido_aguila.red.cliente import ConexionRemota, ErrorConexion, ErrorEquipo, ErrorSesion, Vinculo
from nido_aguila.red.remota import REGISTRO
from nido_aguila.red.servidor import Peticion, Servidor
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios import cobros, jugadores, reportes, tiempo, usuarios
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
                      "documentos.registrar_documento", "documentos.ruta_archivo", "carga.revisar",
                      "equipos.desvincular", "equipos.registrar_equipo"):
        assert prohibida not in REGISTRO


def test_el_servidor_conoce_todas_las_funciones_sin_las_pantallas():
    """La lista del servidor no puede depender de qué pantallas se importaron antes."""
    codigo = ("import nido_aguila.red.servidor, sys; from nido_aguila.red.remota import REGISTRO; "
              "print(len(REGISTRO)); sys.exit('PySide6' in sys.modules)")
    hecho = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, timeout=60)
    import nido_aguila.servicios.todas  # noqa: F401
    import nido_aguila.ui.ventana_principal  # noqa: F401
    assert hecho.returncode == 0, hecho.stderr
    assert int(hecho.stdout) == len(REGISTRO)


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
def servidor(con: sqlite3.Connection, tmp_path, monkeypatch):
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path / "segunda"))      # la carpeta de datos de la segunda PC
    s = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0).iniciar()
    yield s
    s.detener()


@pytest.fixture
def vinculo(servidor: Servidor, admin) -> Vinculo:
    """La segunda PC, emparejada con el código que generó un administrador en la principal."""
    return cliente.emparejar(f"127.0.0.1:{servidor.puerto}", servidor.nuevo_codigo(admin), "Caja 2")


def _remota(vinculo: Vinculo) -> ConexionRemota:
    return ConexionRemota.conectar(vinculo, limite=10)


def test_entrar_y_leer_igual_que_en_la_principal(con, vinculo, admin, familia):
    remota = _remota(vinculo)
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)                   # sin entrar no se obtiene nada
    with pytest.raises(ErrorUsuario, match="Usuario o contraseña"):
        usuarios.iniciar_sesion(remota, "oscar", "otra")
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    assert sesion == admin and remota.token
    assert jugadores.buscar_jugadores(remota, "luis") == jugadores.buscar_jugadores(con, "luis")
    assert cobros.adeudos_de_tutor(remota, familia["tutor"]) == cobros.adeudos_de_tutor(con, familia["tutor"])


def test_cobrar_desde_la_segunda_pc(con, vinculo, admin, familia):
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    pago = cobros.cobrar(remota, sesion, familia["tutor"], {familia["cargo"]: 50000}, "efectivo")
    recibo = cobros.obtener_recibo(con, pago)                # se guardó en la base de la principal
    assert recibo.folio == "0001/26" and recibo.total == 50000
    assert cobros.obtener_recibo(remota, pago) == recibo
    assert cg.obtener_cargo(con, familia["cargo"]).saldo == 100000000 - 50000
    with pytest.raises(ErrorUsuario, match="Elige la forma de pago"):   # los errores llegan con su mensaje
        cobros.cobrar(remota, sesion, familia["tutor"], {familia["cargo"]: 1}, "trueque")


def test_la_sesion_es_la_del_token_no_la_que_manda_la_otra_pc(con, vinculo, admin, cajero):
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "caja", "cajera1")
    falsa = usuarios.Sesion(admin.id, "oscar", "Oscar Elías", "admin")
    with pytest.raises(ErrorPermiso):
        reportes.ingresos(remota, falsa, date(2026, 12, 1), date(2026, 12, 31))
    with pytest.raises(ErrorPermiso):
        usuarios.crear_usuario(remota, falsa, "intruso", "Intruso", "admin", "secreta9")
    assert [u.usuario for u in usuarios.listar_usuarios(con)] == ["caja", "oscar"]


def test_solo_funciones_de_la_lista(vinculo, admin):
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    for nombre in ("respaldo.restaurar", "bitacora.registrar", "os.system", "usuarios._obtener"):
        with pytest.raises(ErrorPermiso, match="no se puede pedir"):
            remota.llamar(nombre, (), {})
    with pytest.raises(ErrorUsuario, match="computadora principal"):
        remota.execute("SELECT * FROM usuarios")             # la segunda PC no tiene base propia


def test_operacion_repetida_no_cobra_dos_veces(con, servidor, vinculo, admin, familia, tmp_path):
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    args = codec.codificar((admin, familia["tutor"], {familia["cargo"]: 100}, "efectivo"))
    p = Peticion("cobros.cobrar", args, codec.codificar({}), remota.token, "op-1", vinculo.secreto)
    primera, repetida = servidor.atender(p), servidor.atender(p)   # se cortó la red y la otra PC reintentó
    assert primera == repetida and "ok" in primera
    assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 1
    # Se reinicia la principal (las sesiones se pierden) y llega el reintento: tampoco se cobra otra vez.
    servidor.detener()
    otra = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0).iniciar()
    try:
        assert otra.atender(p) == primera
        assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 1
        consulta = Peticion("cobros.obtener_recibo", codec.codificar((1,)), codec.codificar({}), None, "op-2",
                            vinculo.secreto)
        assert otra.atender(consulta)["error"]["tipo"] == "ErrorSesion"   # hay que volver a entrar
    finally:
        otra.detener()
    servidor.iniciar = lambda: servidor        # el fixture lo vuelve a detener: que no truene
    servidor.detener = lambda: None


def test_versiones_distintas_no_entran(vinculo, admin, monkeypatch):
    monkeypatch.setattr(cliente, "__version__", "0.9.0")
    with pytest.raises(ErrorUsuario, match=f"principal tiene la {__version__} y esta la 0.9.0"):
        usuarios.iniciar_sesion(_remota(vinculo), "oscar", "secreta1")


def test_sin_la_principal_avisa_y_no_se_congela(monkeypatch):
    monkeypatch.setattr(cliente.time, "sleep", lambda _s: None)
    remota = ConexionRemota.conectar(Vinculo("127.0.0.1", 9, "0" * 64, "x"), limite=1)   # nadie escucha ahí
    with pytest.raises(ErrorConexion, match="no se guardó"):
        usuarios.iniciar_sesion(remota, "oscar", "secreta1")


def test_mismo_adeudo_desde_dos_cajas_nunca_se_paga_de_mas(con, vinculo, admin, familia):
    resultados: list[str] = []

    def caja() -> None:
        r = _remota(vinculo)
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
from nido_aguila.red.cliente import ConexionRemota, Vinculo
from nido_aguila.servicios import cobros, usuarios
huella, secreto = sys.argv[1:3]
puerto, tutor, cargo, veces = map(int, sys.argv[3:])
r = ConexionRemota.conectar(Vinculo("127.0.0.1", puerto, huella, secreto))
s = usuarios.iniciar_sesion(r, "oscar", "secreta1")
for _ in range(veces):
    cobros.cobrar(r, s, tutor, {cargo: 1}, "efectivo")
"""


def test_folios_consecutivos_con_dos_cajas_a_la_vez(con, servidor, vinculo, admin, familia, tmp_path):
    veces = 150
    otra_pc = subprocess.Popen([sys.executable, "-c", CLIENTE, vinculo.huella, vinculo.secreto, str(servidor.puerto), str(familia["tutor"]),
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

def test_pantallas_abren_desde_la_segunda_pc(con, vinculo, admin, familia, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from nido_aguila.ui.estilos import QSS
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(QSS)
    fallas: list[str] = []
    import nido_aguila.ui.comun as comun
    monkeypatch.setattr(comun.QMessageBox, "critical", lambda *a, **k: fallas.append(str(a[2])))
    monkeypatch.setattr(comun.QMessageBox, "warning", lambda *a, **k: fallas.append(str(a[2])))
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    v = VentanaPrincipal(remota, sesion)
    assert "respaldos" not in v.botones and "carga" in v.botones   # los respaldos se hacen en la principal
    assert not v.reloj_usb.isActive() and not v.reloj_respaldo.isActive()
    for clave in v.botones:
        v.ir(clave)
        app.processEvents()
    assert fallas == []
    assert v.cobro.cobrar.tabla_familias.rowCount() == 1             # los datos son los de la principal


def test_archivos_de_la_segunda_pc_se_quedan_en_ella(con, vinculo, admin, monkeypatch, tmp_path):
    from nido_aguila.servicios import ajustes
    propia = tmp_path / "segunda"
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG logo del club")
    ajustes.guardar_logo(con, admin, logo)
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    copia = ajustes.logos(remota)[0]                       # el logo viaja y se guarda una copia local
    assert copia.parent == propia / "de-la-principal" and copia.read_bytes() == logo.read_bytes()
    assert ajustes.carpeta_de(remota) == propia             # PDF y reportes de esta PC, en esta PC


# --- emparejar, cifrado y sesiones (parte 2) -------------------------------------------------------------------

def test_emparejar_exige_el_codigo_y_solo_sirve_una_vez(servidor, admin, cajero):
    direccion = f"127.0.0.1:{servidor.puerto}"
    with pytest.raises(ErrorPermiso):
        servidor.nuevo_codigo(cajero)                      # solo un administrador lo genera
    with pytest.raises(ErrorUsuario, match="No hay un código vigente"):
        cliente.emparejar(direccion, "ABCD-EFGH-JKLM")
    codigo = servidor.nuevo_codigo(admin)
    with pytest.raises(ErrorUsuario, match="no coincide"):
        cliente.emparejar(direccion, "ABCD-EFGH-JKLM")
    v = cliente.emparejar(direccion, codigo.lower().replace("-", " "), "Caja 2")   # como lo escriban
    assert v.huella == servidor.huella and cliente.leer_vinculo() == v
    with pytest.raises(ErrorUsuario, match="No hay un código vigente"):
        cliente.emparejar(direccion, codigo)               # ya se usó


def test_cinco_intentos_con_codigo_equivocado_lo_anulan(servidor, admin):
    direccion = f"127.0.0.1:{servidor.puerto}"
    codigo = servidor.nuevo_codigo(admin)
    for _ in range(4):
        with pytest.raises(ErrorUsuario, match="no coincide"):
            cliente.emparejar(direccion, "ABCD-EFGH-JKLM")
    with pytest.raises(ErrorUsuario, match="5 intentos"):
        cliente.emparejar(direccion, "ABCD-EFGH-JKLM")
    with pytest.raises(ErrorUsuario, match="No hay un código vigente"):
        cliente.emparejar(direccion, codigo)


def test_sin_emparejar_o_desvinculada_no_obtiene_nada(con, servidor, vinculo, admin):
    from nido_aguila.servicios import equipos
    ajena = ConexionRemota.conectar(Vinculo("127.0.0.1", servidor.puerto, servidor.huella, "inventado"), limite=5)
    with pytest.raises(ErrorEquipo, match="ya no está emparejada"):
        usuarios.iniciar_sesion(ajena, "oscar", "secreta1")
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    [equipo] = equipos.listar_equipos(con)
    assert equipo.nombre == "Caja 2" and equipo.activo and equipo.ultimo_uso
    equipos.desvincular(con, admin, equipo.id)
    with pytest.raises(ErrorEquipo):
        jugadores.buscar_jugadores(remota)
    assert "computadora desvinculada" in [f[0] for f in con.execute("SELECT accion FROM bitacora")]


def test_otra_computadora_haciendose_pasar_por_la_principal(con, vinculo, admin, tmp_path):
    """Si en esa dirección contesta otra PC (otro certificado), no se le manda nada: ni usuario ni contraseña."""
    impostora = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0, carpeta_red=tmp_path / "otra").iniciar()
    try:
        assert impostora.huella != vinculo.huella
        remota = ConexionRemota.conectar(Vinculo("127.0.0.1", impostora.puerto, vinculo.huella, vinculo.secreto))
        with pytest.raises(ErrorEquipo, match="no es la principal"):
            usuarios.iniciar_sesion(remota, "oscar", "secreta1")
        # Tampoco se puede emparejar «en medio»: la prueba del código va ligada al certificado que se ve.
        codigo = impostora.nuevo_codigo(admin)
        from nido_aguila.red import seguridad
        respuesta = impostora.emparejar("x", "n" * 32, seguridad.prueba(codigo, "segunda", vinculo.huella, "n" * 32))
        assert respuesta["error"]["mensaje"].startswith("El código no coincide")
    finally:
        impostora.detener()


def test_el_certificado_se_conserva_al_reiniciar(servidor, tmp_path):
    otra = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0)
    try:
        assert otra.huella == servidor.huella             # la segunda PC la sigue reconociendo
    finally:
        otra._http.server_close()
        otra._trabajo.shutdown()


def test_equivocarse_de_contrasena_no_hace_esperar(vinculo, admin):
    remota = _remota(vinculo)
    for _ in range(8):
        with pytest.raises(ErrorUsuario, match="Usuario o contraseña"):
            usuarios.iniciar_sesion(remota, "Oscar ", "adivina")
    with pytest.raises(ErrorUsuario, match="código de recuperación no son correctos"):
        usuarios.recuperar_clave(remota, "oscar", "AAAA-BBBB", "nueva123")
    assert usuarios.iniciar_sesion(remota, "oscar", "secreta1").usuario == "oscar"


def test_la_sesion_vence_se_cierra_y_respeta_al_usuario_desactivado(con, servidor, vinculo, admin, cajero,
                                                                    monkeypatch):
    import nido_aguila.red.servidor as srv
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "caja", "cajera1")
    jugadores.buscar_jugadores(remota)
    usuarios.cambiar_activo(con, admin, cajero.id, False)      # lo desactivan en la principal
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)
    assert remota.token is None

    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    remota.salir()                                              # cerrar sesión la termina también en la principal
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)

    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    ahora = datetime.now()
    monkeypatch.setattr(srv, "momento", lambda: ahora + srv.timedelta(hours=srv.HORAS_SESION, minutes=1))
    monkeypatch.setattr(cliente.tiempo, "ajustar_reloj", lambda _d: None)
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)                      # 8 horas sin usarla


def test_la_fecha_es_la_de_la_principal(vinculo, admin, monkeypatch):
    import nido_aguila.red.servidor as srv
    from nido_aguila.servicios import tiempo
    adelantada = datetime.now() + srv.timedelta(days=3)
    monkeypatch.setattr(srv, "momento", lambda: adelantada)
    try:
        usuarios.iniciar_sesion(_remota(vinculo), "oscar", "secreta1")
        assert tiempo.hoy() == adelantada.date()                # vencimientos y «hoy» de las pantallas
    finally:
        tiempo.ajustar_reloj(None)
    assert tiempo.hoy() == date.today()


# --- archivos por la conexión -----------------------------------------------------------------------------------

def test_documento_escaneado_desde_la_segunda_pc(con, servidor, vinculo, admin, familia, tmp_path):
    from nido_aguila.servicios import documentos
    con.execute("UPDATE tutores SET consentimiento_fecha='2026-12-01' WHERE id=?", (familia["tutor"],))
    tipo = documentos.listar_tipos(con)[0].id or 0
    escaneo = tmp_path / "acta.pdf"
    escaneo.write_bytes(b"%PDF-1.4 acta de nacimiento")
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    documentos.registrar_documento(remota, sesion, familia["jugador"], tipo, date(2026, 12, 2), escaneo)
    [guardado] = documentos.archivos(con)                      # quedó en la principal
    assert guardado.read_bytes() == escaneo.read_bytes() and guardado.parent == tmp_path / "documentos" / "jugadores"
    abierto = documentos.ruta_archivo(remota, sesion, familia["jugador"], tipo)
    assert abierto.read_bytes() == escaneo.read_bytes() and abierto.parent == documentos.carpeta_temporal()
    assert "consulta de documento" in [f[0] for f in con.execute("SELECT accion FROM bitacora")]
    documentos.vaciar_temporal()
    assert not abierto.exists()                                 # datos de menores: no se quedan en la segunda PC
    for extension, contenido in ((".exe", b"MZ"), (".pdf", b"x" * (documentos.MAX_BYTES + 1))):
        with pytest.raises(ErrorUsuario):                       # la principal revisa lo que llega
            documentos.guardar_documento(remota, sesion, familia["jugador"], tipo, None, (extension, contenido))


def test_foto_y_mensualidad_desde_la_segunda_pc(con, vinculo, admin, familia):
    from nido_aguila.servicios import ajustes
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    otra = ajustes.guardar_concepto(remota, sesion, ajustes.Concepto(None, "Especial", "mensualidad", 40000, True))
    tutor = jugadores.guardar_tutor(remota, sesion, jugadores.Tutor(None, "Eva Ríos", "8445556677",
                                                                    consentimiento_fecha="2026-01-01"))
    foto = b"\xff\xd8\xff" + bytes(range(256))
    nuevo = jugadores.inscribir_jugador(remota, sesion, tutor, "Iker Ríos", date(2015, 5, 5), mensualidad_id=otra,
                                        foto=foto)
    assert jugadores.leer_foto(remota, sesion, nuevo) == jugadores.leer_foto(con, admin, nuevo) == foto
    assert jugadores.obtener_jugador(remota, nuevo).mensualidad_id == otra


def test_logo_nuevo_desde_la_segunda_pc(con, vinculo, admin, tmp_path):
    from nido_aguila.servicios import ajustes
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    imagen = tmp_path / "escudo.png"
    imagen.write_bytes(b"\x89PNG escudo nuevo")
    mostrado = ajustes.guardar_logo(remota, sesion, imagen)
    assert mostrado.read_bytes() == imagen.read_bytes()
    principal = ajustes.ruta_logo(con)
    assert principal is not None and principal.parent == tmp_path and principal.read_bytes() == imagen.read_bytes()


def test_carga_masiva_desde_la_segunda_pc(con, vinculo, admin, tmp_path, monkeypatch):
    from openpyxl import load_workbook

    from nido_aguila.servicios import carga, respaldo
    monkeypatch.setattr(respaldo, "unidades_extraibles", lambda: [])
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    ruta = carga.crear_plantilla(remota, tmp_path / "plantilla.xlsx")   # con las categorías de la principal
    libro = load_workbook(ruta)
    hoja = libro["Jugadores"]
    claves = [c.clave for c in carga.COLUMNAS]
    for clave, valor in {"nombre": "Pedro Ruiz", "nacimiento": datetime(2015, 3, 4), "tutor": "Rosa Ruiz",
                         "telefono": "8441112233"}.items():
        hoja.cell(3, claves.index(clave) + 1).value = valor  # type: ignore[assignment]
    libro.save(ruta)
    revision = carga.revisar(remota, sesion, ruta)
    assert len(revision.con_estado(carga.NUEVO)) == 1 and con.execute("SELECT COUNT(*) FROM jugadores").fetchone()[0] == 0
    hecha = carga.cargar(remota, sesion, revision)
    assert len(hecha.con_estado(carga.NUEVO)) == 1
    assert [f[0] for f in con.execute("SELECT nombre FROM jugadores")] == ["Pedro Ruiz"]
    assert any(r.tipo == "manual" for r in respaldo.listar(con))   # el respaldo de antes, en la principal


# --- pantallas de la parte 3 --------------------------------------------------------------------------------------

def celda_vacia():
    from PySide6.QtWidgets import QTableWidgetItem
    return QTableWidgetItem("")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def sin_atender(monkeypatch):
    """`atender` en pruebas: solo en esta PC y en un puerto libre; se apaga al terminar."""
    from nido_aguila.red import atender
    original = atender.iniciar
    monkeypatch.setattr(atender, "_servidor", None)
    monkeypatch.setattr(atender, "iniciar", lambda ruta, host="", puerto=0: original(ruta, "127.0.0.1", 0))
    yield atender
    atender.detener()


def test_pestana_computadoras_en_la_principal(con, admin, qapp, sin_atender, tmp_path, monkeypatch):
    import re

    import nido_aguila.ui.red as ui_red
    from nido_aguila.servicios import ajustes, equipos
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path / "segunda"))
    monkeypatch.setattr(ui_red, "confirmar", lambda _p, _t: True)
    fallas: list[str] = []
    monkeypatch.setattr(ui_red, "error", lambda _p, t: fallas.append(t))
    p = ui_red.PestanaComputadoras(con, admin)
    assert not p.permitir.isChecked() and not p.generar.isEnabled()
    assert p.tabla.rowCount() == 0 and not p.desvincular.isEnabled()
    p.permitir.setChecked(True)                              # la enciende y lo recuerda para la próxima vez
    servidor = sin_atender.activo()
    assert servidor is not None and ajustes.leer_atender(con) and p.generar.isEnabled()
    assert "Huella" in p.estado.text()
    p.generar.click()
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", p.codigo.text()) and "antes de las" in p.vence.text()
    cliente.emparejar(f"127.0.0.1:{servidor.puerto}", p.codigo.text(), "Caja 2")
    p._mostrar_codigo()                                      # el reloj de la pestaña: el código ya se usó
    assert p.codigo.text() == "" and p.tabla.rowCount() == 1 and (p.tabla.item(0, 0) or celda_vacia()).text() == "Caja 2"
    p.tabla.selectRow(0)
    assert p.desvincular.isEnabled()
    p.desvincular.click()
    assert not equipos.listar_equipos(con)[0].activo and (p.tabla.item(0, 3) or celda_vacia()).text() == "Desvinculada"
    assert not p.desvincular.isEnabled()                     # ya no se puede desvincular otra vez
    p.permitir.setChecked(False)
    assert sin_atender.activo() is None and not ajustes.leer_atender(con) and fallas == []


def test_pestana_computadoras_en_la_segunda_pc(vinculo, admin, qapp, monkeypatch):
    import nido_aguila.ui.red as ui_red
    monkeypatch.setattr(ui_red, "confirmar", lambda _p, _t: True)
    monkeypatch.setattr(ui_red, "aviso", lambda _p, _t: None)
    monkeypatch.setattr(ui_red, "pedir_direccion", lambda _p, _a: f"localhost:{vinculo.puerto}")
    remota = _remota(vinculo)
    sesion = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    p = ui_red.PestanaComputadoras(remota, sesion)
    assert "127.0.0.1" in p.donde.text() and "Caja 2" in p.donde.text()
    p._cambiar_direccion()                                  # la principal cambió de dirección: misma huella
    assert cliente.leer_vinculo() == remota.vinculo and remota.vinculo.host == "localhost"
    assert jugadores.buscar_jugadores(remota) == []
    cambios: list[int] = []
    p.cambio_uso.connect(lambda: cambios.append(1))
    p.volver.click()
    assert cliente.leer_vinculo() is None and cambios == [1]


def test_la_entrada_de_la_segunda_pc_no_necesita_sesion(vinculo, admin, qapp):
    from nido_aguila.ui.login import DialogoLogin
    d = DialogoLogin(_remota(vinculo))                      # nombre del club y logos, antes de entrar
    d.usuario.setText("oscar")
    d.clave.setText("secreta1")
    d._entrar()
    assert d.sesion == admin


def test_la_segunda_pc_avisa_sin_conexion_y_regresa_a_la_entrada(con, servidor, vinculo, admin, familia, qapp,
                                                                monkeypatch):
    import nido_aguila.ui.comun as comun
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    monkeypatch.setattr(comun.QMessageBox, "warning", lambda *a, **k: None)
    remota = _remota(vinculo)
    v = VentanaPrincipal(remota, usuarios.iniciar_sesion(remota, "oscar", "secreta1"))
    v.show()
    assert v.vigila is not None and v.sin_conexion.isHidden()
    v.vigila.cambio.emit(False)
    qapp.processEvents()
    assert not v.sin_conexion.isHidden() and remota.sin_conexion          # no se reintenta en vano
    v.vigila.cambio.emit(True)
    qapp.processEvents()
    assert v.sin_conexion.isHidden() and not remota.sin_conexion
    servidor.cerrar_sesiones()                                  # por ejemplo, restauraron un respaldo allá
    with pytest.raises(ErrorSesion):
        jugadores.buscar_jugadores(remota)
    qapp.processEvents()
    assert v.cerrar_sesion_pedido and not v.isVisible()          # de vuelta a la entrada


def test_al_abrir_por_primera_vez_pregunta_como_se_usa(tmp_path, monkeypatch, qapp):
    import nido_aguila.main as main
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path / "nueva"))
    monkeypatch.delenv("NIDO_PRINCIPAL", raising=False)
    preguntas: list[int] = []
    monkeypatch.setattr(main.DialogoPrimeraVez, "exec", lambda self: preguntas.append(1) or 1)
    assert main._como_se_usa() is None and preguntas == [1]        # «Esta es la computadora principal»
    monkeypatch.setattr(main.DialogoPrimeraVez, "exec", lambda self: 0)
    assert main._como_se_usa() is False                            # cerró sin elegir
    v = Vinculo("192.168.1.20", 47615, "a" * 64, "s", "Caja 2")
    cliente.guardar_vinculo(v)
    assert main._como_se_usa() == v                                # ya conectada: no pregunta


def test_enlazar_desde_ajustes_una_pc_que_ya_era_principal(con, servidor, admin, qapp, sin_atender, monkeypatch):
    import nido_aguila.ui.red as ui_red
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    fallas: list[str] = []
    monkeypatch.setattr(ui_red, "error", lambda _p, t: fallas.append(t))
    monkeypatch.setattr(ui_red, "aviso", lambda _p, _t: None)
    monkeypatch.setattr(ui_red, "confirmar", lambda _p, _t: True)
    codigo = servidor.nuevo_codigo(admin)

    def llenar(self) -> int:
        self.direccion.setText(f"127.0.0.1:{servidor.puerto}")
        self.codigo.setText(codigo)
        self._intentar()
        return self.result()
    monkeypatch.setattr(ui_red.DialogoConectar, "exec", llenar)
    v = VentanaPrincipal(con, admin)
    c = v.ajustes.computadoras
    c.permitir.setChecked(True)
    c.enlazar.click()                                           # la que atiende a otra no se enlaza por error
    assert "atendiendo a otra" in fallas[0] and cliente.leer_vinculo() is None and not v.cambio_de_uso
    c.permitir.setChecked(False)
    c.enlazar.click()
    vinculo = cliente.leer_vinculo()
    assert vinculo is not None and vinculo.puerto == servidor.puerto and v.cambio_de_uso


def test_cambia_de_modo_sin_cerrar_el_programa(monkeypatch, qapp, tmp_path):
    """principal → enlazada → principal, y los datos de esta PC siguen ahí."""
    import nido_aguila.main as main
    from nido_aguila.datos.conexion import abrir, ruta_base
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path / "pc"))
    monkeypatch.delenv("NIDO_PRINCIPAL", raising=False)
    monkeypatch.setattr(main, "QApplication", lambda _a: qapp)
    monkeypatch.setattr(main, "_marcar_en_uso", lambda: None)
    monkeypatch.setattr(type(qapp), "exec", lambda *_a: 0)
    c = abrir()
    usuarios.crear_usuario(c, None, "eva", "Eva", "admin", "secreta1")
    c.close()
    pasos: list[str] = []

    def entrar(con):
        if len(pasos) == 2:
            assert abs(tiempo.momento() - datetime.now()) < timedelta(seconds=2)    # otra vez su propio reloj
            return None                                         # al volver, cierran en la entrada
        return usuarios.iniciar_sesion(con, "eva", "secreta1")

    class Ventana:
        cerrar_sesion_pedido, cambio_de_uso = False, True

        def __init__(self, _con, _sesion) -> None:
            pasos.append("principal")
            cliente.guardar_vinculo(Vinculo("127.0.0.1", 9, "a" * 64, "s"))     # «Enlazar a otra principal…»

        def showMaximized(self) -> None:  # noqa: N802
            pass

    def sin_principal(self) -> int:
        pasos.append("enlazada")
        tiempo.ajustar_reloj(datetime.now() + timedelta(days=400))      # la principal tenía otra fecha
        self.eleccion = self.PRINCIPAL
        return 1
    import nido_aguila.ui.red as ui_red
    monkeypatch.setattr(ui_red, "confirmar", lambda _p, _t: True)
    monkeypatch.setattr(cliente.time, "sleep", lambda _s: None)
    monkeypatch.setattr(main, "pedir_sesion", entrar)
    monkeypatch.setattr(main, "VentanaPrincipal", Ventana)
    monkeypatch.setattr(main.DialogoSinPrincipal, "exec", sin_principal)
    assert main.main() == 0
    assert pasos == ["principal", "enlazada"] and cliente.leer_vinculo() is None and ruta_base().exists()


def test_si_no_esta_la_principal_ofrece_otra_direccion(servidor, vinculo, admin, qapp, monkeypatch):
    import nido_aguila.main as main
    monkeypatch.setattr(cliente.time, "sleep", lambda _s: None)
    remota = ConexionRemota.conectar(Vinculo("127.0.0.1", 9, vinculo.huella, vinculo.secreto), limite=1)
    vistos: list[str] = []

    def sin_principal(self) -> int:
        vistos.append(self.windowTitle())
        self.eleccion = main.DialogoSinPrincipal.DIRECCION
        return 1
    monkeypatch.setattr(main.DialogoSinPrincipal, "exec", sin_principal)
    monkeypatch.setattr(main, "pedir_direccion", lambda _p, _a: f"127.0.0.1:{servidor.puerto}")
    monkeypatch.setattr(main, "pedir_sesion", lambda con: usuarios.iniciar_sesion(con, "oscar", "secreta1"))
    assert main._entrar_a_la_principal(remota) == admin and len(vistos) == 1
    assert remota.vinculo.puerto == servidor.puerto


# --- parte 4: datos que cambian en la otra computadora --------------------------------------------------------

def test_cobrar_en_la_segunda_pc_lo_que_ya_cobro_la_principal(con, vinculo, admin, familia, qapp, monkeypatch):
    import nido_aguila.ui.cobro as ui_cobro
    vistos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui_cobro, nombre, lambda _p, t: vistos.append(t))
    monkeypatch.setattr(ui_cobro, "confirmar", lambda _p, t: vistos.append(t) or True)
    monkeypatch.setattr(ui_cobro.PestanaCobrar, "mostrar_recibo", lambda _s, _pago: vistos.append("recibo"))
    remota = _remota(vinculo)
    p = ui_cobro.PestanaCobrar(remota, usuarios.iniciar_sesion(remota, "oscar", "secreta1"))
    p.tutor.setCurrentIndex(p.tutor.findData(familia["tutor"]))
    fila = next(i for i, c in enumerate(p.adeudos) if c.id == familia["mensualidad"])
    p._marca(fila).setCheckState(Qt.CheckState.Checked)
    cobros.cobrar(con, admin, familia["tutor"], {familia["mensualidad"]: 60000}, "efectivo")   # la principal
    p._cobrar()
    assert "cambió mientras lo revisabas" in vistos[-1] and "recibo" not in vistos
    assert familia["mensualidad"] not in [c.id for c in p.adeudos]
    assert con.execute("SELECT COUNT(*) FROM pagos").fetchone()[0] == 1


# --- parte 5: permiso del Firewall de Windows ---------------------------------------------------------------------

def test_regla_del_firewall_solo_para_el_programa_y_la_red_local(monkeypatch):
    from nido_aguila.red import firewall
    exe = r"C:\Users\Ana López\AppData\Local\Programs\NidoAguila\NidoAguila.exe"
    quitar, agregar = firewall.orden_regla(Path(exe)).split(" & ")
    assert "delete rule" in quitar and f'program="{exe}"' in quitar     # nunca las reglas de otros programas
    # Sin comillas, netsh corta el nombre y la ruta en el espacio y rechaza la regla.
    assert f'name="{firewall.NOMBRE_REGLA}"' in agregar and f'program="{exe}"' in agregar
    assert "dir=in" in agregar and "action=allow" in agregar and "protocol=TCP" in agregar
    assert "remoteip=localsubnet" in agregar and f"localport={firewall.PUERTO}" in agregar
    assert quitar.lower().startswith(r"/d /c c:\windows\system32\netsh.exe ") and "netsh.exe adv" in agregar   # sin PATH
    with pytest.raises(ValueError):
        firewall.orden_regla(Path(r"C:\%TEMP%\NidoAguila.exe"))
    assert firewall.hay_regla() and firewall.pedir_permiso()      # en desarrollo (python.exe) no se toca

    monkeypatch.setattr(firewall, "aplica", lambda: True)
    llamadas: list[list[str]] = []
    existe = {"si": False}

    def correr(orden, **_k):
        llamadas.append(orden)
        if orden[0] == "powershell":
            existe["si"] = "-Verb RunAs" in orden[-1]               # dijeron «Sí» en la ventana de Windows
        return subprocess.CompletedProcess(orden, 0 if orden[0] == "powershell" or existe["si"] else 1)
    monkeypatch.setattr(firewall.subprocess, "run", correr)
    assert not firewall.hay_regla()
    assert firewall.pedir_permiso() and firewall.hay_regla()
    assert "remoteip=localsubnet" in llamadas[1][-1]
    assert f"-ArgumentList '{firewall.orden_regla(firewall.programa())}'" in llamadas[1][-1]   # un texto, no una lista


def test_si_windows_no_da_el_permiso_la_pestana_lo_dice(con, admin, qapp, sin_atender, monkeypatch):
    import nido_aguila.ui.red as ui_red
    from nido_aguila.red import firewall
    fallas: list[str] = []
    monkeypatch.setattr(ui_red, "error", lambda _p, t: fallas.append(t))
    hay = {"regla": False}
    monkeypatch.setattr(firewall, "hay_regla", lambda: hay["regla"])
    monkeypatch.setattr(firewall, "pedir_permiso", lambda: hay["regla"])
    p = ui_red.PestanaComputadoras(con, admin)
    p.permitir.setChecked(True)
    assert "no dio el permiso" in fallas[-1] and sin_atender.activo() is not None
    assert not p.marco_permiso.isHidden()
    hay["regla"] = True                                          # ahora sí dijeron «Sí»
    p._dar_permiso()
    assert p.marco_permiso.isHidden() and len(fallas) == 1


# --- al día con lo que hace la otra computadora ------------------------------------------------------------------

def test_la_conexion_se_reutiliza_y_se_repone_sola(vinculo, servidor, admin, monkeypatch):
    abiertas: list[int] = []
    original = cliente._conectar
    monkeypatch.setattr(cliente, "_conectar", lambda *a: (abiertas.append(1), original(*a))[1])
    remota = _remota(vinculo)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    for _ in range(5):
        jugadores.buscar_jugadores(remota)
    assert len(abiertas) == 1
    servidor._http.cerrar_conexiones()                  # se cortó: la siguiente consulta abre otra sin avisar
    assert jugadores.buscar_jugadores(remota) == []
    assert len(abiertas) == 2
    remota.close()


def test_la_conexion_repuesta_revisa_otra_vez_la_huella(vinculo, servidor, admin, tmp_path):
    impostora = Servidor(tmp_path / "club.db", host="127.0.0.1", puerto=0, carpeta_red=tmp_path / "otra").iniciar()
    try:
        remota = _remota(vinculo)
        usuarios.iniciar_sesion(remota, "oscar", "secreta1")
        remota.cambiar_direccion(f"127.0.0.1:{impostora.puerto}")
        with pytest.raises(ErrorEquipo, match="no es la principal"):
            jugadores.buscar_jugadores(remota)
    finally:
        impostora.detener()


def test_apagado_el_servidor_no_sigue_atendiendo_por_la_conexion_abierta(vinculo, servidor, admin, monkeypatch):
    monkeypatch.setattr(cliente.time, "sleep", lambda _s: None)
    remota = ConexionRemota.conectar(vinculo, limite=2)
    usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    servidor.detener()
    with pytest.raises(ErrorConexion):
        jugadores.buscar_jugadores(remota)
    servidor.detener = lambda: None         # el fixture lo vuelve a detener: que no truene


def test_la_marca_cambia_solo_si_alguien_guarda(con, vinculo, admin, familia):
    canal = cliente.Canal()
    antes = cliente.leer_marca(canal, vinculo)
    assert antes is not None and cliente.leer_marca(canal, vinculo) == antes
    cobros.cobrar(con, admin, familia["tutor"], {familia["mensualidad"]: 100}, "efectivo")
    despues = cliente.leer_marca(canal, vinculo)
    assert despues != antes
    articulo = con.execute("INSERT INTO articulos (nombre, minimo, creado) VALUES ('Balón', 0, ?)", (AHORA,)).lastrowid
    con.execute("INSERT INTO prestamos (articulo_id, cantidad, a_quien, fecha, usuario_id) VALUES (?,1,'Profe',?,?)",
                (articulo, AHORA, admin.id))            # los préstamos no pasan por la bitácora
    assert cliente.leer_marca(canal, vinculo) != despues
    canal.cerrar()


def _esperar(qapp, listo, segundos: float = 10) -> None:
    import time
    limite = time.monotonic() + segundos
    while not listo() and time.monotonic() < limite:
        qapp.processEvents()
        time.sleep(0.01)
    assert listo()


def test_la_segunda_pc_ve_sola_lo_que_cobra_la_principal(con, vinculo, admin, familia, qapp):
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    remota = _remota(vinculo)
    v = VentanaPrincipal(remota, usuarios.iniciar_sesion(remota, "oscar", "secreta1"))
    v.show()
    v.ver_recibos()
    tabla = v.cobro.recibos.tabla
    cobros.cobrar(con, admin, familia["tutor"], {familia["otro"]: 100}, "efectivo")
    _esperar(qapp, lambda: tabla.rowCount() == 1)
    tabla.selectRow(0)
    cobros.cobrar(con, admin, familia["tutor"], {familia["otro"]: 100}, "efectivo")
    _esperar(qapp, lambda: tabla.rowCount() == 2)
    elegido = v.cobro.recibos._elegido()
    assert elegido is not None and elegido.folio.startswith("0001")     # sigue elegido el mismo recibo
    v.close()


def test_la_principal_ve_sola_lo_que_cobra_la_segunda_pc(con, servidor, vinculo, admin, familia, qapp, monkeypatch):
    from nido_aguila.red import atender
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    monkeypatch.setattr(atender, "_servidor", servidor)
    v = VentanaPrincipal(con, admin)
    v.show()
    v.ver_recibos()
    remota = _remota(vinculo)
    otra = usuarios.iniciar_sesion(remota, "oscar", "secreta1")
    cobros.cobrar(remota, otra, familia["tutor"], {familia["otro"]: 100}, "efectivo")
    _esperar(qapp, lambda: v.cobro.recibos.tabla.rowCount() == 1)
    v.close()


def test_al_ponerse_al_dia_no_se_pierde_un_cobro_a_medias(con, admin, familia, qapp):
    from nido_aguila.ui.ventana_principal import VentanaPrincipal
    v = VentanaPrincipal(con, admin)
    v.show()
    v.cobrar_a(familia["tutor"])
    cobrar = v.cobro.cobrar
    v._cambio_marca("a")
    cobrar._poner(0, 12300)
    escrito = cobrar.campo(0).text()
    v._cambio_marca("b")
    assert cobrar.campo(0).text() == escrito and cobrar.capturando()
    cobrar._poner(0, 0)
    cobros.cobrar(con, admin, familia["tutor"], {familia["mensualidad"]: 60000}, "efectivo")
    v._cambio_marca("c")
    assert familia["mensualidad"] not in [c.id for c in cobrar.adeudos]
    v.close()


def test_una_sola_falla_no_avisa_que_se_perdio_la_conexion(vinculo, qapp):
    from nido_aguila.ui.red import VigilaConexion
    vigila = VigilaConexion(_remota(vinculo))
    vigila._recibir(None)
    assert vigila.hay
    vigila._recibir(None)
    assert not vigila.hay
    vigila._recibir("1-0-0-0")
    assert vigila.hay
