"""La guía de ayuda: cada pantalla tiene su tema y nombra pestañas y botones que existen."""
import re

import pytest
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QTabWidget

from nido_aguila.servicios import ayuda
from nido_aguila.ui.ayuda import DialogoAyuda
from nido_aguila.ui.ventana_principal import VentanaPrincipal


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def test_cada_seccion_del_menu_tiene_su_tema(con, admin):
    v = VentanaPrincipal(con, admin)
    assert set(v.botones) <= {t.clave for t in ayuda.TEMAS}
    v.close()


def test_las_pestanas_que_nombra_la_ayuda_existen(con, admin):
    v = VentanaPrincipal(con, admin)
    pestanas = {t.tabText(i) for t in v.findChildren(QTabWidget) for i in range(t.count())}
    texto = " ".join(re.sub(r"\s+", " ", t.texto) for t in ayuda.TEMAS)
    nombradas = set(re.findall(r"[Pp]estaña «([^»]+)»", texto))
    ajustes = re.findall(r"«([^»]+)»:", ayuda.tema("ajustes").texto)
    assert nombradas and nombradas | set(ajustes) <= pestanas
    v.close()


def test_los_botones_de_cobrar_que_nombra_la_ayuda_existen(con, admin):
    v = VentanaPrincipal(con, admin)
    hay = {b.text() for b in v.findChildren(QPushButton)} | {c.text() for c in v.findChildren(QCheckBox)}
    assert {"Marcar todo", "Solo lo vencido", "Repartir", "Perdonar recargo", "Cancelar recibo", "Ver / reimprimir",
            "Abrir WhatsApp", "Copiar mensaje", "Ocultar a los ya avisados", "Inscribir jugador", "Dar de baja",
            "Reingreso", "Marcar entregado", "Adjuntar archivo…", "Abrir archivo", "Marcar como faltante",
            "Solo a los que les falta algo", "Nuevo pedido", "Entregar", "Agregar cargo", "Cancelar cargo",
            "Descargar plantilla…", "Elegir archivo…"} <= hay
    v.close()


def test_buscar_en_la_ayuda():
    assert [t.clave for t in ayuda.buscar("recargo pago")][0] == "recargos"
    assert ayuda.buscar("zzzz") == []
    assert len(ayuda.buscar("")) == len(ayuda.TEMAS)


def test_ventana_de_ayuda(con, admin):
    d = DialogoAyuda()
    d.ir("recargos")
    assert "Del 6 al 15" in d.texto.toPlainText()
    d.buscar.setText("zzzz")
    assert d.temas.count() == 0 and d.sin_resultados.isVisibleTo(d)
    v = VentanaPrincipal(con, admin)
    v.ir("avisos")
    v.mostrar_ayuda()
    assert v.ayuda is not None and "¿A quién avisar?" in v.ayuda.texto.toPlainText()
    v.close()
