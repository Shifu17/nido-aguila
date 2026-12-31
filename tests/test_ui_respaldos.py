"""Pantalla de respaldos, aviso de la USB en el inicio, restaurar desde el primer arranque y actualizaciones."""
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from nido_aguila.datos.conexion import abrir
from nido_aguila.servicios import actualizador, respaldo
from nido_aguila.ui import inicio as ui_inicio
from nido_aguila.ui import login
from nido_aguila.ui import respaldos as ui_resp
from nido_aguila.ui.estilos import QSS
from nido_aguila.ui.ventana_principal import VentanaPrincipal


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    a.setStyleSheet(QSS)
    return a


@pytest.fixture
def mensajes(monkeypatch) -> list[str]:
    textos: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(ui_resp, nombre, lambda _p, t: textos.append(t))
    monkeypatch.setattr(ui_resp, "confirmar", lambda _p, t: textos.append(t) or True)
    return textos


@pytest.fixture
def usb(tmp_path, monkeypatch):
    raiz = tmp_path / "USB"
    raiz.mkdir()
    monkeypatch.setattr(respaldo, "unidades_extraibles", lambda: [raiz])
    return raiz


def test_respaldar_y_elegir_usb(con, admin, mensajes, usb, monkeypatch):
    p = ui_resp.PestanaRespaldos(con, admin)
    assert p.tabla.rowCount() == 0 and "ninguna todavía" in p.estado_usb.text()
    p._ahora()
    assert p.tabla.rowCount() == 1 and "Respaldo hecho" in mensajes[-1]
    monkeypatch.setattr(ui_resp.DialogoUsb, "exec", lambda self: True)
    p._usb()
    assert "se copiarán en" in mensajes[-1] and "conectada en" in p.estado_usb.text()
    assert len(list((usb / respaldo.CARPETA_USB).glob("club_*.db"))) == 1


def test_ver_por_mes_y_guardar_copia(con, admin, mensajes, tmp_path, monkeypatch):
    p = ui_resp.PestanaRespaldos(con, admin)
    p._ahora()
    p.ver.setCurrentIndex(1)
    tipo = p.tabla.item(0, 1)
    assert p.tabla.rowCount() == 1 and tipo is not None and tipo.text().endswith(str(datetime.now().year))
    assert not p.copia.isEnabled() and p._carpeta().name == respaldo.CARPETA_MESES
    p.tabla.selectRow(0)
    monkeypatch.setattr(ui_resp.QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    p.copia.click()
    assert "Copia guardada" in mensajes[-1] and len(list(tmp_path.glob("club_*_manual.db"))) == 1


def test_restaurar_desde_la_lista(con, admin, mensajes):
    restaurado: list[bool] = []
    p = ui_resp.PestanaRespaldos(con, admin, lambda: restaurado.append(True))
    p._restaurar()
    assert "Primero elige" in mensajes[-1]
    p._ahora()
    p.tabla.selectRow(0)
    p._restaurar()
    assert restaurado == [True] and "Vuelve a iniciar sesión" in mensajes[-1]
    assert any("¿Regresar todos los datos" in m for m in mensajes)


def test_ventana_vuelve_al_login_al_restaurar(con, admin, mensajes):
    v = VentanaPrincipal(con, admin)
    v.ir("respaldos")
    assert v.paginas.currentWidget() is v.respaldos
    v.respaldos.respaldos._ahora()
    v.respaldos.respaldos.tabla.selectRow(0)
    v.respaldos.respaldos._restaurar()
    assert v.cerrar_sesion_pedido


def test_aviso_de_usb_en_el_inicio(con, admin, cajero):
    class Nav:
        def ir(self, clave):
            self.clave = clave

        def cobrar_a(self, tutor_id): ...
        def estado_de_cuenta(self, tutor_id): ...
        def ver_jugador(self, texto): ...
        def avisar_a(self, tutor_id): ...
        def ver_bajas(self): ...
        def ver_cumpleanos(self): ...

        def ver_activos(self): ...

        def nuevo_jugador(self): ...

        def ver_reporte(self, clave, desde, hasta): ...

        def ver_recibos(self): ...

        def ver_cobranza(self, tipo): ...

    nav = Nav()
    p = ui_inicio.PaginaInicio(con, admin, nav)
    assert not p.aviso_respaldo.isHidden() and "USB de respaldos" in p.aviso_respaldo_texto.text()
    assert ui_inicio.PaginaInicio(con, cajero, nav).aviso_respaldo.isHidden()


def test_restaurar_en_el_primer_arranque(con, admin, tmp_path, monkeypatch):
    copia = respaldo.crear(con, "manual")
    nueva = abrir(tmp_path / "pc_nueva" / "club.db")
    try:
        d = login.DialogoPrimerAdmin(nueva)
        monkeypatch.setattr(login, "pedir_respaldo", lambda _p: tmp_path / "no_existe.db")
        d._restaurar()
        assert not d.restaurado and d.mensaje.text()
        monkeypatch.setattr(login, "pedir_respaldo", lambda _p: copia.ruta)
        d._restaurar()
        assert d.restaurado
        assert nueva.execute("SELECT usuario FROM usuarios").fetchone()[0] == "oscar"
    finally:
        nueva.close()


def test_dialogo_de_actualizacion(con, monkeypatch, mensajes):
    n = actualizador.Novedad("9.9.0", "Mejoras", actualizador.DESCARGAS + "x.exe", actualizador.DESCARGAS + "x.sha",
                             10)
    d = ui_resp.DialogoActualizacion(None, n)
    assert any("9.9.0" in e.text() for e in d.findChildren(QLabel))
    # Instalar: primero respalda; si la descarga falla, avisa y no cierra el programa
    def falla(*_a, **_k):
        raise actualizador.ErrorActualizacion("Se cortó la descarga.")
    monkeypatch.setattr(actualizador, "descargar", falla)
    assert not ui_resp.instalar_actualizacion(None, con, n)
    assert mensajes[-1] == "Se cortó la descarga."
    assert [r.tipo for r in respaldo.listar(con)] == ["antes-de-actualizar"]
    # Si todo sale bien, abre el instalador y pide cerrar
    abiertos: list = []
    monkeypatch.setattr(actualizador, "descargar", lambda *_a, **_k: Path("x.exe"))
    monkeypatch.setattr(actualizador, "instalar", abiertos.append)
    assert ui_resp.instalar_actualizacion(None, con, n) and abiertos


def test_buscar_actualizaciones_desde_ajustes(con, admin, mensajes, monkeypatch):
    p = ui_resp.PestanaRespaldos(con, admin)
    monkeypatch.setattr(actualizador, "buscar", lambda: None)
    p._buscar()
    assert "versión más reciente" in mensajes[-1]
    def sin_red():
        raise actualizador.ErrorActualizacion("No se pudo consultar si hay actualizaciones (¿hay internet?).")
    monkeypatch.setattr(actualizador, "buscar", sin_red)
    p._buscar()
    assert "internet" in mensajes[-1]


def test_fecha_en_la_lista(con, admin, monkeypatch, mensajes):
    monkeypatch.setattr(respaldo, "_ahora", lambda: datetime(2026, 12, 4, 19, 5, 0))
    respaldo.automatico(con)
    p = ui_resp.PestanaRespaldos(con, admin)
    fecha, tipo = p.tabla.item(0, 0), p.tabla.item(0, 1)
    assert fecha is not None and tipo is not None
    assert fecha.text() == "04/12/2026 19:05" and tipo.text() == "Automático"


# --- Actualización sola (main.instalar_pendiente) -----------------------------------------

@pytest.fixture
def descargas(monkeypatch, tmp_path) -> tuple[Path, list[tuple[Path, bool]]]:
    """Carpeta de descargas falsa y los instaladores que se abrieron (sin abrir nada de verdad)."""
    carpeta = tmp_path / "descargas"
    carpeta.mkdir()
    abiertos: list[tuple[Path, bool]] = []

    def instalar(ruta: Path, abrir_despues: bool = True) -> None:
        abiertos.append((ruta, abrir_despues))
        actualizador.instalador_abierto = ruta
    monkeypatch.setattr(actualizador, "carpeta_descargas", lambda: carpeta)
    monkeypatch.setattr(actualizador, "instalar", instalar)
    monkeypatch.setattr(actualizador, "instalador_abierto", None)
    return carpeta, abiertos


def test_sin_actualizacion_descargada_no_hace_nada(con, descargas):
    from nido_aguila.main import instalar_pendiente
    assert not instalar_pendiente(con, abrir_despues=False)
    assert descargas[1] == [] and respaldo.listar(con) == []


def test_al_cerrar_respalda_e_instala_sin_reabrir(con, descargas, monkeypatch):
    from nido_aguila.main import instalar_pendiente
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    assert instalar_pendiente(con, abrir_despues=False)
    assert abiertos == [(exe, False)]
    assert [r.tipo for r in respaldo.listar(con)] == ["antes-de-actualizar"]
    assert con.execute("SELECT accion FROM bitacora ORDER BY id DESC").fetchone()[0] == "actualización automática"
    # Ya se abrió uno en esta sesión: no se abre otro
    assert not instalar_pendiente(con, abrir_despues=False) and len(abiertos) == 1


def test_al_abrir_se_intenta_una_sola_vez(con, descargas, monkeypatch):
    from nido_aguila.main import instalar_pendiente
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    assert instalar_pendiente(con, abrir_despues=True)
    assert abiertos == [(exe, True)] and actualizador.marca_intento(exe).exists()
    # Si esa instalación falló, el programa se vuelve a abrir: no lo intenta otra vez al abrir...
    monkeypatch.setattr(actualizador, "instalador_abierto", None)
    assert not instalar_pendiente(con, abrir_despues=True) and len(abiertos) == 1
    # ...pero sí al cerrar, que no reabre el programa
    assert instalar_pendiente(con, abrir_despues=False) and abiertos[-1] == (exe, False)


def test_la_segunda_pc_se_actualiza_sin_respaldo_propio(descargas):
    """En la segunda PC no hay base: se instala igual (las dos PC deben tener la misma versión)."""
    from nido_aguila.main import instalar_pendiente
    from nido_aguila.red.cliente import ConexionRemota, Vinculo
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    remota = ConexionRemota.conectar(Vinculo("127.0.0.1", 9, "0" * 64, "x"), limite=1)
    assert instalar_pendiente(remota, abrir_despues=False) and abiertos == [(exe, False)]


def test_buscador_descarga_sin_avisar_y_sin_red_no_truena(monkeypatch, tmp_path):
    monkeypatch.setattr(actualizador, "descargar_si_hay", lambda c, **_k: c / "NidoAguila-Setup-9.9.0.exe")
    assert ui_resp.BuscadorActualizaciones(tmp_path).descargar() == tmp_path / "NidoAguila-Setup-9.9.0.exe"
    def sin_red(_c, **_k):
        raise actualizador.ErrorActualizacion("sin internet")
    monkeypatch.setattr(actualizador, "descargar_si_hay", sin_red)
    assert ui_resp.BuscadorActualizaciones(tmp_path).descargar() is None
    hilo = ui_resp.BuscadorActualizaciones(tmp_path).iniciar()
    hilo.join(5)
    assert not hilo.is_alive()


def test_al_abrir_espera_la_descarga_y_muestra_el_avance(monkeypatch, descargas):
    def baja(carpeta: Path, avance) -> Path:
        avance(35, 100)
        return carpeta / "NidoAguila-Setup-99.0.0.exe"
    monkeypatch.setattr(actualizador, "descargar_si_hay", baja)
    assert ui_resp.buscar_al_abrir()

    b = ui_resp.BuscadorActualizaciones()
    d = ui_resp.DialogoBuscando(b)
    d.revisar()
    assert "Buscando" in d.titulo.text() and d.barra.maximum() == 0
    b.llevamos, b.total = 35, 100
    d.limite = 0                                    # ya descargando, el límite de la búsqueda no cuenta
    d.revisar()
    assert "Descargando" in d.titulo.text() and d.barra.value() == 35 and d.reloj.isActive()
    b.terminado = True
    d.revisar()
    assert d.result() == d.DialogCode.Accepted


def test_al_abrir_no_se_queda_esperando_si_internet_no_responde(descargas):
    d = ui_resp.DialogoBuscando(ui_resp.BuscadorActualizaciones())
    d.limite = 0
    d.revisar()
    assert d.result() == d.DialogCode.Accepted and not d.reloj.isActive()


@pytest.mark.parametrize("espera", [True, False])
def test_arranque_instala_antes_del_login_salvo_que_no_quieran_esperar(monkeypatch, descargas, espera):
    from nido_aguila import main as m
    carpeta, abiertos = descargas
    exe = carpeta / "NidoAguila-Setup-99.0.0.exe"
    exe.write_bytes(b"x")
    logins: list[int] = []
    monkeypatch.delenv("NIDO_SIN_ACTUALIZAR", raising=False)
    monkeypatch.setattr(m, "QApplication", lambda _a: QApplication.instance())
    monkeypatch.setattr(m, "_marcar_en_uso", lambda: None)
    monkeypatch.setattr(m, "_como_se_usa", lambda: None)              # la principal
    monkeypatch.setattr(actualizador, "es_programa_instalado", lambda: True)
    monkeypatch.setattr(m, "buscar_al_abrir", lambda: espera)
    monkeypatch.setattr(m, "pedir_sesion", lambda _c: logins.append(1))
    assert m.main() == 0
    assert abiertos == [(exe, espera)]              # sin esperar: se instala al cerrar y no se reabre
    assert len(logins) == (0 if espera else 1)


def test_restablecer_pide_palabra_y_contrasena_y_vuelve_al_inicio(con, admin, mensajes, monkeypatch, tmp_path):
    from nido_aguila.red import atender
    from nido_aguila.servicios import usuarios
    d = ui_resp.DialogoRestablecer(None, con, admin)
    assert not d.boton_guardar.isEnabled()
    d.palabra.setText("borrar")
    assert not d.boton_guardar.isEnabled()
    d.clave.setText("mala")
    assert d.boton_guardar.isEnabled()
    d._intentar()
    assert "contraseña no es correcta" in d.mensaje.text() and usuarios.hay_usuarios(con)

    def llenar(self) -> int:
        self.palabra.setText("BORRAR")
        self.clave.setText("secreta1")
        self._intentar()
        return self.result()
    monkeypatch.setattr(ui_resp.DialogoRestablecer, "exec", llenar)
    # Con otra computadora atendida: se deja de atender y la base (abierta también ahí) queda limpia
    atender.iniciar(tmp_path / "club.db", "127.0.0.1", 0)
    try:
        v = VentanaPrincipal(con, admin)
        v.ir("respaldos")
        v.respaldos.respaldos._restablecer()
        assert v.cerrar_sesion_pedido and atender.activo() is None
    finally:
        atender.detener()
    assert not usuarios.hay_usuarios(con) and "recién instalado" in mensajes[-1]
