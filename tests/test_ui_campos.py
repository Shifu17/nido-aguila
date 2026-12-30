"""Lo que se deja escribir en cada campo."""
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

from nido_aguila.ui import campos
from nido_aguila.ui.comun import CampoDinero


@pytest.fixture(autouse=True)
def app():
    a = QApplication.instance() or QApplication([])
    assert isinstance(a, QApplication)
    return a


def escribir(campo: QLineEdit, texto: str) -> str:
    campo.clear()
    for letra in texto:         # QTest.keyClicks aborta con «ñ» y acentos
        campo.insert(letra)
    return campo.text()


def pegar(campo: QLineEdit, texto: str) -> str:
    campo.clear()
    campo.insert(texto)
    return campo.text()


def test_telefono_solo_10_numeros():
    c = campos.telefono(QLineEdit())
    assert escribir(c, "84a4-12b3 456789") == "844 123 4567"
    assert pegar(c, "+52 1 (844) 123-4567") == pegar(c, "+52 844 123 4567") == "844 123 4567"
    c.setCursorPosition(4)                                  # corregir a la mitad: el cursor no brinca
    c.backspace()
    c.backspace()
    assert c.text() == "841 234 567" and c.cursorPosition() == 2
    QTest.keyClicks(c, "49")                                # el segundo ya no cabe
    assert c.text() == "844 123 4567" and c.cursorPosition() == 3


def test_curp_rfc_y_codigos():
    assert escribir(campos.curp(QLineEdit()), "loal150304hclpns09XYZ") == "LOAL150304HCLPNS09"
    assert escribir(campos.curp(QLineEdit()), "lo-ñ#1") == "LO1"
    assert escribir(campos.rfc(QLineEdit()), "ñoma800101ab1999") == "ÑOMA800101AB1"
    assert escribir(campos.codigo(QLineEdit(), 3), "abcdefghjklmn") == "ABCD-EFGH-JKLM"
    assert escribir(campos.usuario(QLineEdit()), "Ana López!" + "x" * 40) == ("analpez" + "x" * 40)[:30]


def test_importes_y_porcentajes():
    c = CampoDinero()
    assert c.text() == "$0.00"
    assert escribir(c, "-1a250.505") == "1250.50" and c.centavos() == 125050
    assert pegar(c, "$1,250.50") == "$1,250.50"
    assert escribir(c, "9" * 15) == "9" * 8
    p = campos.porcentaje(QLineEdit())
    assert escribir(p, "150") == "15" and escribir(p, "12.555%") == "12.55%" and escribir(p, "100") == "100"


def test_lo_guardado_mas_largo_no_se_corta():
    largo = "x" * 100
    c = campos.limitar(QLineEdit(largo), 80)
    assert c.text() == largo
    c.setText(largo + "y")
    assert c.text() == largo + "y"
    assert len(escribir(c, largo)) == 80
    t = campos.telefono(QLineEdit("844 410 2030 ext. 5"))
    assert t.text() == "844 410 2030 ext. 5"


def test_mensaje_largo():
    m = campos.limitar_mensaje(QPlainTextEdit(), 10)
    QTest.keyClicks(m, "0123456789abc")
    assert m.toPlainText() == "0123456789"
    m.moveCursor(m.textCursor().MoveOperation.Start)
    m.moveCursor(m.textCursor().MoveOperation.Right)
    m.insertPlainText("⚽⚽😀")                             # lo de más se quita donde se pegó, no del final
    assert m.toPlainText() == "0123456789"
    m.setPlainText("texto que puso el programa")
    assert m.toPlainText() == "texto que puso el programa"
