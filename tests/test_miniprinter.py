"""Recibos en la miniprinter: configuración por computadora, comandos ESC/POS, ticket y pantallas."""
import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from nido_aguila.servicios import ajustes, cobros, miniprinter, recibos
from nido_aguila.servicios.errores import ErrorPermiso, ErrorUsuario
from nido_aguila.servicios.miniprinter import Miniprinter
from nido_aguila.ui import cobro as ui_cobro
from nido_aguila.ui import tickets


@pytest.fixture(autouse=True)
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("NIDO_CARPETA", str(tmp_path))
    return QApplication.instance() or QApplication([])


@pytest.fixture
def enviados(monkeypatch):
    """Nada llega a una impresora de verdad."""
    lista: list[tuple[str, bytes, str]] = []
    monkeypatch.setattr(miniprinter, "enviar", lambda *a: lista.append(a))
    return lista


def test_configuracion_de_esta_computadora(admin, cajero):
    assert miniprinter.leer() is None
    m = Miniprinter("SICAR ñ", 58, 1)
    with pytest.raises(ErrorPermiso):
        miniprinter.guardar(cajero, m)
    with pytest.raises(ErrorUsuario, match="Elige la impresora"):
        miniprinter.guardar(admin, Miniprinter(" "))
    miniprinter.guardar(admin, m)
    assert miniprinter.leer() == m
    miniprinter.ruta_config().write_text('{"impresora": "x", "papel": 70, "copias": 2}', encoding="utf-8")
    assert miniprinter.leer() is None                      # un archivo dañado no impide cobrar
    miniprinter.guardar(admin, None)
    assert not miniprinter.ruta_config().exists()


def test_comandos_en_franjas_y_con_corte():
    datos = bytes(range(48)) * 130                          # 58 mm: 48 bytes por renglón
    c = miniprinter.comandos(384, [datos, datos[:48]])
    assert c.startswith(miniprinter.INICIAR + b"\x1dv0\x00\x30\x00\x80\x00" + datos[:48])
    assert b"\x1dv0\x00\x30\x00\x02\x00" in c               # los 2 renglones que sobran de 128
    assert c.endswith(b"\x1dv0\x00\x30\x00\x01\x00" + datos[:48] + miniprinter.AVANZAR + miniprinter.CORTAR)
    assert c.count(miniprinter.CORTAR) == 2
    with pytest.raises(ValueError):
        miniprinter.comandos(384, [b"123"])


def test_impresora_que_no_existe():
    with pytest.raises(ErrorUsuario, match="No se pudo mandar el ticket"):
        miniprinter.enviar("No existe esta impresora", b"x")


@pytest.mark.parametrize("puntos", [576, 384])
def test_ticket_dice_lo_mismo_que_el_recibo(con, admin, cajero, datos, puntos):
    cobros.cancelar_recibo(con, admin, datos["pago"], "Error <de> captura")
    pago = cobros.cobrar(con, cajero, datos["tutor"], {datos["cargo"]: 10000}, "transferencia", "SPEI 99")
    club = ajustes.leer_general(con)
    archivo, tutor = recibos.htmls_ticket(club, cobros.obtener_recibo(con, pago), puntos, 2, ajustes.logos(con))
    assert "Original — Administración" in archivo and "Copia — Tutor" in tutor
    for texto in ("0002/26", "Ana López", "Luis López", "$100.00 MXN", "SPEI 99", "María Caja",
                  "Queda pendiente de estos conceptos: $500.00", "escudo.png", "nazario.png"):
        assert texto in tutor
    for texto in ("CANCELADO", "Son:", "PESOS", "Firma"):
        assert texto not in tutor
    cancelado = recibos.htmls_ticket(club, cobros.obtener_recibo(con, datos["pago"]), puntos, 1)
    assert len(cancelado) == 1 and "Copia — Tutor" in cancelado[0]       # uno solo: el del tutor
    assert "RECIBO CANCELADO" in cancelado[0] and "Error &lt;de&gt; captura" in cancelado[0]

    imagen = tickets.imagen_ticket(tutor, puntos)
    puntos_negros = tickets.puntos_de(imagen)
    assert imagen.width() == puntos and len(puntos_negros) == puntos // 8 * imagen.height()
    assert 0 < sum(b.bit_count() for b in puntos_negros) < len(puntos_negros) * 8 * 0.35   # 1 es negro, no al revés


def test_dialogo_del_recibo_con_miniprinter(con, admin, datos, enviados, monkeypatch):
    miniprinter.guardar(admin, Miniprinter("POS-80"))
    d = ui_cobro.DialogoRecibo(None, con, admin, datos["pago"], nuevo=True)
    textos = [b.text() for b in d.findChildren(QPushButton)]
    assert "Imprimir tickets" in textos and "Imprimir en hoja…" in textos and "Imprimir…" not in textos
    d._imprimir_ticket()
    impresora, comandos, titulo = enviados[0]
    assert impresora == "POS-80" and titulo == "Recibo 0001/26" and comandos.count(miniprinter.CORTAR) == 2
    reimpresiones = "SELECT COUNT(*) FROM bitacora WHERE accion='reimpresión de recibo'"
    assert con.execute(reimpresiones).fetchone()[0] == 0
    otra = ui_cobro.DialogoRecibo(None, con, admin, datos["pago"])
    otra._imprimir_ticket()
    assert con.execute(reimpresiones).fetchone()[0] == 1

    def falla(*_a):
        raise ErrorUsuario("Sin papel")
    errores: list[str] = []
    monkeypatch.setattr(miniprinter, "enviar", falla)
    monkeypatch.setattr(ui_cobro, "error", lambda _p, texto: errores.append(texto))
    otra._imprimir_ticket()
    assert "El cobro sí quedó guardado" in errores[0]
    assert con.execute(reimpresiones).fetchone()[0] == 1      # lo que no salió no se anota


def test_pestana_impresora(con, admin, enviados, monkeypatch):
    mensajes: list[str] = []
    for nombre in ("aviso", "error"):
        monkeypatch.setattr(tickets, nombre, lambda _p, texto: mensajes.append(texto))
    monkeypatch.setattr(tickets, "impresoras", lambda: ["Microsoft Print to PDF", "POS-80"])
    p = tickets.PestanaImpresora(con, admin)
    assert not p.usar.isChecked() and not p.probar.isEnabled()
    p.usar.setChecked(True)
    p._probar()
    p._guardar()
    assert mensajes == ["Elige la impresora de tickets."] * 2 and miniprinter.leer() is None and not enviados
    p.impresora.setCurrentText("POS-80")
    p._probar()
    assert enviados[0][0] == "POS-80" and enviados[0][1].count(miniprinter.CORTAR) == 1
    p._guardar()
    assert miniprinter.leer() == Miniprinter("POS-80", 80, 2)
    monkeypatch.setattr(tickets, "impresoras", lambda: [])
    otra = tickets.PestanaImpresora(con, admin)               # desconectada: no se pierde la elegida
    assert otra.usar.isChecked() and otra.leer() == Miniprinter("POS-80", 80, 2)
    otra.usar.setChecked(False)
    otra._guardar()
    assert miniprinter.leer() is None
