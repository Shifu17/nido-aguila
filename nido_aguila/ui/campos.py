"""Lo que se deja escribir en cada campo: largo máximo, solo números, CURP, importes…

Lo que no cabe o no va, simplemente no entra. Las reglas completas siguen en los servicios. Un dato guardado antes que
ya sea más largo se muestra entero: nunca se corta (por eso no se usa `setMaxLength`, que sí lo cortaría).
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeVar

from PySide6.QtCore import QObject
from PySide6.QtGui import QTextCursor, QValidator
from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit

from nido_aguila.servicios.dinero import MAXIMO_CENTAVOS

NOMBRE = 80
CORTO = 40
TEXTO = 200
NOTA = 300
MENSAJE = 3000

_Campo = TypeVar("_Campo", QLineEdit, QComboBox)


class _Filtro(QValidator):
    """`revisar(texto, cursor)` regresa el texto y el cursor como deben quedar, o None si no se acepta."""

    def __init__(self, padre: QObject, revisar: Callable[[str, int], tuple[str, int] | None]) -> None:
        super().__init__(padre)
        self._revisar = revisar

    def validate(self, texto: str, cursor: int) -> object:
        nuevo = self._revisar(texto, cursor)
        if nuevo is None:
            return QValidator.State.Invalid, texto, cursor
        return QValidator.State.Acceptable, *nuevo      # si falta algo, lo dice el servicio al guardar


def _poner(campo: _Campo, revisar: Callable[[str, int], tuple[str, int] | None]) -> _Campo:
    campo.setValidator(_Filtro(campo, revisar))
    return campo


def limitar(campo: _Campo, largo: int) -> _Campo:
    """No deja escribir más de `largo` letras."""
    return _poner(campo, lambda t, c: (t, c) if len(t) <= largo else None)


def _agrupar(texto: str, grupos: tuple[int, ...], separador: str) -> str:
    partes, i = [], 0
    for n in grupos:
        if i < len(texto):
            partes.append(texto[i:i + n])
        i += n
    return separador.join(partes)


def _clave(campo: QLineEdit, permitido: str, grupos: tuple[int, ...], separador: str = "",
           arreglar: Callable[[str], str] = lambda x: x) -> QLineEdit:
    """Clave de largo fijo, en mayúsculas y agrupada sola. Se puede pegar con espacios, guiones o paréntesis."""
    def limpiar(texto: str) -> str:
        return re.sub(r"[\s().+-]", "", texto).upper()

    def revisar(texto: str, cursor: int) -> tuple[str, int] | None:
        todo = limpiar(texto)
        limpio = arreglar(todo)
        if len(limpio) > sum(grupos) or not re.fullmatch(f"[{permitido}]*", limpio):
            return None
        antes = max(0, len(limpiar(texto[:cursor])) - (len(todo) - len(limpio)))
        return _agrupar(limpio, grupos, separador), len(_agrupar(limpio[:antes], grupos, separador))
    return _poner(campo, revisar)


def _sin_lada(digitos: str) -> str:
    """Quita el +52 (o +521) de un número pegado desde WhatsApp."""
    if len(digitos) == 13 and digitos.startswith("521"):
        return digitos[3:]
    return digitos[2:] if len(digitos) == 12 and digitos.startswith("52") else digitos


def telefono(campo: QLineEdit) -> QLineEdit:
    """Solo 10 números, que se van separando solos: 844 123 4567."""
    return _clave(campo, "0-9", (3, 3, 4), " ", _sin_lada)


def curp(campo: QLineEdit) -> QLineEdit:
    return _clave(campo, "A-Z0-9", (18,))


def rfc(campo: QLineEdit) -> QLineEdit:
    return _clave(campo, "A-ZÑ&0-9", (13,))


def codigo(campo: QLineEdit, grupos: int) -> QLineEdit:
    """Código que da el programa, en grupos de 4: ABCD-EFGH-JKLM."""
    return _clave(campo, "A-Z0-9", (4,) * grupos, "-")


def usuario(campo: QLineEdit) -> QLineEdit:
    """Nombre de usuario nuevo: minúsculas, números, punto y guiones; hasta 30."""
    return _poner(campo, lambda t, c: (t.lower(), c) if re.fullmatch(r"[a-z0-9._-]{0,30}", t.lower()) else None)


def dinero(campo: QLineEdit) -> QLineEdit:
    """Importe: números, comas y hasta dos decimales."""
    def revisar(texto: str, cursor: int) -> tuple[str, int] | None:
        m = re.fullmatch(r"\s*\$?\s*([0-9][0-9,]*|)(?:\.[0-9]{0,2})?\s*", texto)
        if m is None or int(m.group(1).replace(",", "") or 0) * 100 > MAXIMO_CENTAVOS:
            return None
        return (texto, cursor) if len(texto) <= 20 else None
    return _poner(campo, revisar)


def porcentaje(campo: QLineEdit) -> QLineEdit:
    """De 0 a 100, con hasta dos decimales."""
    def revisar(texto: str, cursor: int) -> tuple[str, int] | None:
        m = re.fullmatch(r"\s*([0-9]{0,3})(?:\.([0-9]{0,2}))?\s?%?\s*", texto)
        if m is None or int(m.group(1) or 0) * 100 + int((m.group(2) or "").ljust(2, "0")) > 10000:
            return None
        return texto, cursor
    return _poner(campo, revisar)


def limitar_mensaje(campo: QPlainTextEdit, largo: int = MENSAJE) -> QPlainTextEdit:
    """Quita lo que se acaba de escribir o pegar de más, donde está el cursor (no el final del mensaje)."""
    def revisar() -> None:
        cursor = campo.textCursor()
        # Con el cursor al principio el texto lo puso el programa, no la persona: no se corta.
        if len(campo.toPlainText()) <= largo or cursor.position() == 0:
            return
        while len(campo.toPlainText()) - len(cursor.selectedText()) > largo and cursor.movePosition(
                QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor):
            pass
        cursor.removeSelectedText()
    campo.textChanged.connect(revisar)
    return campo
