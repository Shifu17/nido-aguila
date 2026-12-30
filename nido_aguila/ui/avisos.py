"""Avisos por WhatsApp: cobranza por familia, grupo general, cumpleaños, lo ya enviado y las plantillas."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QSizePolicy, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import avisos, comunicados
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios.ajustes import leer_general
from nido_aguila.servicios.dinero import formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import telefono_texto
from nido_aguila.servicios.texto import cuenta, plural
from nido_aguila.servicios.tiempo import de_iso, fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui import campos
from nido_aguila.ui.comun import (CampoFecha, Navegador, ajustar_columnas, aviso, barra, boton, caja_pestana, celda,
                                  confirmar, dato_seleccionado, encabezado, error, etiqueta, paso, tabla)
from nido_aguila.ui.documentos import abrir_enlace
from nido_aguila.ui.estilos import NARANJA, ROJO, SUAVE, VERDE


def _cuando(fecha_hora: str | None, al: date) -> str:
    """'Hoy 09:30', 'Ayer 18:00' o '02/12/2026'."""
    if not fecha_hora:
        return ""
    dia = de_iso(fecha_hora)
    if dia == al:
        return f"Hoy {fecha_hora[11:16]}"
    if dia == al - timedelta(days=1):
        return f"Ayer {fecha_hora[11:16]}"
    return fecha_corta(dia)


def _copiar(texto: str) -> None:
    portapapeles = QGuiApplication.clipboard()
    if portapapeles is not None:
        portapapeles.setText(texto)


class EditorMensaje(QWidget):
    """El mensaje de una familia, editable antes de enviarlo, con los botones para abrir WhatsApp o copiarlo."""

    enviado = Signal(object)          # el Aviso que se abrió en WhatsApp

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.aviso: avisos.Aviso | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(8)
        self.titulo = etiqueta("", "titulo2")
        self.para = etiqueta("", "contador")
        self.texto = campos.limitar_mensaje(QPlainTextEdit())
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setPlaceholderText("Elige una familia de la lista para ver su mensaje.")
        self.nota = etiqueta("Puedes cambiar el texto antes de enviarlo. WhatsApp se abre con el mensaje escrito: "
                             "revísalo ahí y presiona enviar.", "ayuda")
        self.abrir = boton("Abrir WhatsApp", "primario")
        self.copiar = boton("Copiar mensaje")
        self.original = boton("Texto original")
        self.original.setToolTip("Quita los cambios y vuelve al mensaje de la plantilla")
        self.abrir.clicked.connect(self._abrir)
        self.copiar.clicked.connect(self._copiar)
        self.original.clicked.connect(lambda: self.poner(self.aviso))
        for w in (self.titulo, self.para):
            caja.addWidget(w)
        caja.addWidget(self.texto, 1)
        caja.addWidget(self.nota)
        caja.addLayout(barra(self.abrir, self.copiar, self.original))
        self.poner(None)

    def poner(self, a: avisos.Aviso | None) -> None:
        self.aviso = a
        for b in (self.abrir, self.copiar, self.original):
            b.setEnabled(a is not None)
        self.texto.setReadOnly(a is None)
        if a is None:
            self.titulo.setText("Mensaje")
            self.para.setText("")
            self.texto.setPlainText("")
            return
        self.titulo.setText(f"{avisos.TIPOS[a.tipo]} para {a.tutor}")
        ultimo = f" · último aviso: {_cuando(a.ultimo, hoy())}" if a.ultimo else ""
        self.para.setText(f"WhatsApp {telefono_texto(a.telefono)} · {formato(a.total)}{ultimo}")
        self.texto.setPlainText(avisos.mensaje(self.con, a))

    def _abrir(self) -> None:
        a = self.aviso
        if a is None:
            return
        texto = self.texto.toPlainText().strip()
        try:
            if not texto:
                raise ErrorUsuario("El mensaje está vacío.")
            url = avisos.enlace(a.telefono, texto)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        if not abrir_enlace(url):
            error(self, "No se pudo abrir WhatsApp. Usa «Copiar mensaje» y pégalo en WhatsApp.")
            return
        avisos.registrar_aviso(self.con, self.sesion, a, texto)
        self.enviado.emit(a)

    def _copiar(self) -> None:
        _copiar(self.texto.toPlainText().strip())
        aviso(self, "Mensaje copiado. Pégalo en el chat del tutor en WhatsApp.")


class DialogoAviso(QDialog):
    """El aviso de una sola familia (se abre desde el inicio)."""

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, a: avisos.Aviso) -> None:
        super().__init__(padre)
        self.setWindowTitle("Aviso por WhatsApp")
        self.resize(560, 520)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(22, 20, 22, 18)
        self.editor = EditorMensaje(con, sesion)
        self.editor.poner(a)
        self.editor.enviado.connect(lambda _a: self.accept())
        caja.addWidget(self.editor, 1)
        cerrar = boton("Cerrar")
        cerrar.clicked.connect(self.reject)
        fila = QHBoxLayout()
        fila.addStretch()
        fila.addWidget(cerrar)
        caja.addLayout(fila)


# --- Por enviar ---------------------------------------------------------------------------------

class PestanaEnviar(QWidget):
    """Dos pasos: a quién avisar (vence pronto o ya venció) y revisar su mensaje para enviarlo."""

    BOTONES = {"recordatorio": "Vence pronto", "adeudo": "Ya venció"}

    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador | None = None) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        fila.setSpacing(8)
        titulo = paso(1, "¿A quién avisar?")
        titulo.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)   # los botones van junto
        fila.addWidget(titulo)
        fila.addSpacing(6)
        self.grupo = QButtonGroup(self)
        self.tipos = {tipo: boton(texto, "opcion") for tipo, texto in self.BOTONES.items()}
        for b in self.tipos.values():
            b.setCheckable(True)
            self.grupo.addButton(b)
            fila.addWidget(b)
        self.tipos["recordatorio"].setToolTip("Recordatorio a quien todavía está a tiempo de pagar")
        self.tipos["adeudo"].setToolTip("Aviso de adeudo a quien ya se le pasó la fecha")
        self.tipos["recordatorio"].setChecked(True)
        fila.addStretch()
        caja.addLayout(fila)
        fila = QHBoxLayout()
        self.dias = QSpinBox()
        self.dias.setRange(0, 31)
        self.dias.setSuffix(" días")
        self.dias.setValue(leer_general(con).dias_aviso)
        self.dias.setFixedWidth(100)
        self.dias.setToolTip("Cargos que vencen de hoy a estos días (en Ajustes se cambia el valor de siempre)")
        self.etiqueta_dias = etiqueta("Vencen en los próximos")
        self.etiqueta_dias.setWordWrap(False)
        self.ocultar = QCheckBox("Ocultar a los ya avisados")
        self.ocultar.setToolTip("Recordatorio: ya se avisó de este vencimiento. Adeudo: se avisó en los últimos "
                                f"{avisos.REPETIR_ADEUDO_DIAS} días.")
        self.grupo.buttonClicked.connect(lambda _b: self.cargar())
        self.dias.valueChanged.connect(self.cargar)
        self.ocultar.toggled.connect(self.cargar)
        for w in (self.etiqueta_dias, self.dias, self.ocultar):
            fila.addWidget(w)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        self.tabla = tabla(["Tutor", "Hijos", "Debe", "Vence", "Último aviso"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        cuerpo.addWidget(self.tabla, 3)
        self.editor = EditorMensaje(con, sesion)
        self.editor.enviado.connect(self._enviado)
        derecha = QVBoxLayout()
        derecha.setSpacing(8)
        fila = QHBoxLayout()
        fila.addWidget(paso(2, "Revisa el mensaje y envíalo"), 1)
        self.cobrar = boton("Cobrar")
        self.cobrar.setToolTip("Ir a cobrarle a esta familia")
        self.cobrar.clicked.connect(self._cobrar)
        self.cobrar.setVisible(nav is not None)
        fila.addWidget(self.cobrar)
        derecha.addLayout(fila)
        derecha.addWidget(self.editor, 1)
        cuerpo.addLayout(derecha, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def tipo_elegido(self) -> str:
        return next((t for t, b in self.tipos.items() if b.isChecked()), "recordatorio")

    def poner_tipo(self, tipo: str) -> None:
        self.tipos[tipo].setChecked(True)
        self.cargar()

    def elegir_familia(self, tutor_id: int) -> bool:
        """Busca a la familia primero en lo vencido y luego en lo que vence pronto. False si no está."""
        self.ocultar.setChecked(False)
        for tipo in ("adeudo", "recordatorio"):
            self.poner_tipo(tipo)
            for f in range(self.tabla.rowCount()):
                a = self._aviso(f)
                if a is not None and a.tutor_id == tutor_id:
                    self.tabla.selectRow(f)
                    return True
        return False

    def _cobrar(self) -> None:
        a = self.editor.aviso
        if self.nav is not None and a is not None:
            self.nav.cobrar_a(a.tutor_id)

    def cargar(self, *_args, elegir: int | None = None) -> None:
        tipo = self.tipo_elegido()
        recordatorio = tipo == "recordatorio"
        self.etiqueta_dias.setVisible(recordatorio)
        self.dias.setVisible(recordatorio)
        al = hoy()
        listas = {"recordatorio": avisos.pendientes(self.con, "recordatorio", al, self.dias.value()),
                  "adeudo": avisos.pendientes(self.con, "adeudo", al)}
        for t, b in self.tipos.items():        # el número: familias que faltan por avisar
            b.setText(f"{self.BOTONES[t]} ({sum(1 for a in listas[t] if not a.ya_avisado)})")
        lista = listas[tipo]
        por_avisar = [a for a in lista if not a.ya_avisado]
        mostrar = por_avisar if self.ocultar.isChecked() else lista
        color = NARANJA if recordatorio else ROJO
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(mostrar))
        for i, a in enumerate(mostrar):
            self.tabla.setItem(i, 0, celda(a.tutor, dato=a, ayuda=telefono_texto(a.telefono)))
            self.tabla.setItem(i, 1, celda(", ".join(h.split()[0] for h in a.hijos), ayuda="\n".join(a.hijos)))
            self.tabla.setItem(i, 2, celda(formato(a.total), derecha=True, color=color))
            self.tabla.setItem(i, 3, celda(fecha_corta(a.vence)))
            if a.ya_avisado:
                self.tabla.setItem(i, 4, celda(_cuando(a.ultimo, al) or "Avisado", estado="vigente"))
            else:
                self.tabla.setItem(i, 4, celda(_cuando(a.ultimo, al) or "—", color=SUAVE))
        ajustar_columnas(self.tabla, maximos={0: 260, 1: 200})
        if lista and not mostrar:
            self.tabla.poner_vacio("Ya se les avisó a todas las familias.",
                                   "Quita «Ocultar a los ya avisados» para ver la lista completa.",
                                   icono_="circle-check", color=VERDE)
        else:
            self.tabla.poner_vacio("Nadie tiene pagos por vencer en esos días." if recordatorio
                                   else "Nadie tiene pagos vencidos.", icono_="circle-check", color=VERDE)
        self.tabla.setCurrentCell(-1, -1)
        self.tabla.blockSignals(False)
        n = len(lista)
        if not n:
            self.resumen.setText("Nadie tiene pagos por vencer en esos días." if recordatorio
                                 else "Nadie tiene pagos vencidos.")
        else:
            faltan = len(por_avisar)
            self.resumen.setText(f"{cuenta(n, 'familia')} · {formato(sum(a.total for a in lista))} · "
                                 + (f"{plural(faltan, 'falta', 'faltan')} {faltan} por avisar" if faltan
                                    else "ya se les avisó a todas"))
        fila = self._fila_siguiente(elegir)
        if fila is not None:
            self.tabla.selectRow(fila)
        self._elegir()

    def _fila_siguiente(self, despues_de: int | None) -> int | None:
        """La primera familia sin aviso después de `despues_de` (o desde arriba)."""
        if despues_de is None:
            return None
        filas = range(self.tabla.rowCount())
        orden = [f for f in filas if f > despues_de] + [f for f in filas if f <= despues_de]
        for f in orden:
            a = self._aviso(f)
            if a is not None and not a.ya_avisado:
                return f
        return None

    def _aviso(self, fila: int) -> avisos.Aviso | None:
        item = self.tabla.item(fila, 0)
        a = item.data(Qt.ItemDataRole.UserRole) if item else None
        return a if isinstance(a, avisos.Aviso) else None

    def _elegir(self) -> None:
        a = dato_seleccionado(self.tabla)
        self.editor.poner(a if isinstance(a, avisos.Aviso) else None)
        self.cobrar.setEnabled(self.editor.aviso is not None)

    def _enviado(self, a: avisos.Aviso) -> None:
        # La familia queda marcada y se pasa sola a la siguiente que falta.
        fila = next((f for f in range(self.tabla.rowCount())
                     if (x := self._aviso(f)) is not None and x.tutor_id == a.tutor_id), -1)
        self.cargar(elegir=fila)

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        cg.aplicar_recargos(self.con, self.sesion)        # el aviso de adeudo ya los incluye
        self.cargar()
        super().showEvent(evento)


# --- Grupo general y cumpleaños --------------------------------------------------------------------

def _copiar_y_abrir_grupo(padre: QWidget, con: sqlite3.Connection, texto: str) -> bool:
    """WhatsApp no deja escribir en un grupo desde un enlace: se copia el mensaje y la persona lo pega."""
    enlace = comunicados.enlace_grupo(con)          # ErrorUsuario si no se ha puesto
    _copiar(texto)
    if not abrir_enlace(enlace):
        error(padre, "No se pudo abrir WhatsApp. El mensaje ya está copiado: abre el grupo y pégalo (Ctrl+V).")
        return False
    return True


class PestanaGrupo(QWidget):
    """Un solo mensaje para todas las familias, en el grupo general del club."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        self.falta = etiqueta(comunicados.SIN_GRUPO, "advertencia")
        caja.addWidget(self.falta)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        izquierda = QVBoxLayout()
        izquierda.setSpacing(8)
        izquierda.addWidget(etiqueta("Mensaje para todas las familias", "titulo2"))
        self.texto = campos.limitar_mensaje(QPlainTextEdit())
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setPlaceholderText("Escribe aquí el aviso: cambio de horario, partido, junta, suspensión…")
        izquierda.addWidget(self.texto, 1)
        izquierda.addWidget(etiqueta("Se copia el mensaje y se abre el grupo: ahí pégalo (Ctrl+V) y envíalo. Lo leen "
                                     "todos: no escribas adeudos ni datos de una familia.", "ayuda"))
        self.abrir, self.copiar = boton("Copiar y abrir el grupo", "primario"), boton("Solo copiar")
        self.abrir.clicked.connect(self._abrir)
        self.copiar.clicked.connect(self._solo_copiar)
        izquierda.addLayout(barra(self.abrir, self.copiar))
        cuerpo.addLayout(izquierda, 1)
        derecha = QVBoxLayout()
        derecha.setSpacing(8)
        derecha.addWidget(etiqueta("Enviados al grupo", "titulo2"))
        self.tabla = tabla(["Fecha", "Mensaje", "Envió"])
        derecha.addWidget(self.tabla, 1)
        self.usar = boton("Usar otra vez")
        self.usar.setToolTip("Copia el mensaje elegido al cuadro de la izquierda para cambiarlo y enviarlo")
        self.usar.clicked.connect(self._usar)
        derecha.addLayout(barra(self.usar))
        cuerpo.addLayout(derecha, 1)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def cargar(self) -> None:
        self.falta.setVisible(not leer_general(self.con).grupo_whatsapp)
        lista = comunicados.al_grupo(self.con)
        self.tabla.setRowCount(len(lista))
        for i, m in enumerate(lista):
            self.tabla.setItem(i, 0, celda(f"{fecha_corta(m.fecha)} {m.fecha[11:16]}", dato=m))
            self.tabla.setItem(i, 1, celda(" ".join(m.mensaje.split()), ayuda=m.mensaje))
            self.tabla.setItem(i, 2, celda(m.usuario))
        ajustar_columnas(self.tabla, extra=20, maximos={1: 230})
        self.tabla.poner_vacio("Todavía no se ha mandado nada al grupo.", icono_="message-circle")

    def _abrir(self) -> None:
        try:
            texto = comunicados.validar_mensaje(self.texto.toPlainText())
            if not _copiar_y_abrir_grupo(self, self.con, texto):
                return
            comunicados.registrar_general(self.con, self.sesion, texto)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()

    def _solo_copiar(self) -> None:
        try:
            _copiar(comunicados.validar_mensaje(self.texto.toPlainText()))
        except ErrorUsuario as e:
            error(self, str(e))
            return
        aviso(self, "Mensaje copiado. Pégalo en el grupo de WhatsApp.")

    def _usar(self) -> None:
        m = dato_seleccionado(self.tabla)
        if not isinstance(m, comunicados.Comunicado):
            aviso(self, "Primero elige un mensaje de la lista.")
            return
        if self.texto.toPlainText().strip() and not confirmar(self, "¿Reemplazar lo que ya escribiste?"):
            return
        self.texto.setPlainText(m.mensaje)
        self.texto.setFocus()


class PestanaCumpleanos(QWidget):
    """Quién cumple años estos días, con su felicitación para el tutor o para el grupo."""

    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.elegido: comunicados.Cumple | None = None
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.dias = QComboBox()
        for texto, dias in (("Próximos 7 días", 7), ("Próximos 30 días", 30)):
            self.dias.addItem(texto, dias)
        self.dias.currentIndexChanged.connect(self.cargar)
        self.resumen = etiqueta("", "contador")
        fila.addWidget(self.dias)
        fila.addWidget(self.resumen, 1)
        caja.addLayout(fila)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        self.tabla = tabla(["Cumple", "Jugador", "Años", "Tutor", "Felicitado"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        cuerpo.addWidget(self.tabla, 3)
        derecha = QVBoxLayout()
        derecha.setSpacing(8)
        self.titulo = etiqueta("Felicitación", "titulo2")
        derecha.addWidget(self.titulo)
        fila = QHBoxLayout()
        self.grupo_destino = QButtonGroup(self)
        self.destinos = {"tutor": boton("Al tutor", "opcion"), "grupo": boton("Al grupo general", "opcion")}
        for b in self.destinos.values():
            b.setCheckable(True)
            self.grupo_destino.addButton(b)
            fila.addWidget(b)
        fila.addStretch()
        self.destinos["tutor"].setChecked(True)
        self.grupo_destino.buttonClicked.connect(lambda _b: self._elegir())
        derecha.addLayout(fila)
        self.texto = campos.limitar_mensaje(QPlainTextEdit())
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setPlaceholderText("Elige a un jugador de la lista para ver su felicitación.")
        derecha.addWidget(self.texto, 1)
        self.nota = etiqueta("", "ayuda")
        derecha.addWidget(self.nota)
        self.abrir = boton("Abrir WhatsApp", "primario")
        self.abrir.clicked.connect(self._abrir)
        derecha.addLayout(barra(self.abrir))
        cuerpo.addLayout(derecha, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def destino(self) -> str:
        return "grupo" if self.destinos["grupo"].isChecked() else "tutor"

    def cargar(self, *_args) -> None:
        al = hoy()
        antes = self.elegido.jugador_id if self.elegido else None
        lista = comunicados.cumpleanos(self.con, al, self.dias.currentData())
        cuando = {al: "Hoy", al + timedelta(days=1): "Mañana", al - timedelta(days=1): "Ayer"}
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(lista))
        for i, c in enumerate(lista):
            es_hoy = NARANJA if c.fecha == al else ""
            self.tabla.setItem(i, 0, celda(cuando.get(c.fecha) or fecha_corta(c.fecha), dato=c, color=es_hoy))
            self.tabla.setItem(i, 1, celda(c.jugador, color=es_hoy, ayuda=f"Categoría {c.categoria}"))
            self.tabla.setItem(i, 2, celda(str(c.edad)))
            self.tabla.setItem(i, 3, celda(c.tutor, ayuda=telefono_texto(c.telefono)))
            if c.felicitado:
                self.tabla.setItem(i, 4, celda(_cuando(c.felicitado, al) or "Felicitado", estado="vigente"))
            else:
                self.tabla.setItem(i, 4, celda("—", color=SUAVE))
        ajustar_columnas(self.tabla, extra=20, maximos={1: 190, 3: 170})
        self.tabla.poner_vacio("No hay cumpleaños en esos días.", "Elige más días arriba para ver los que siguen.",
                               icono_="cake")
        fila = next((i for i, c in enumerate(lista) if c.jugador_id == antes), -1)
        if fila < 0:                                   # el primero de hoy que falta por felicitar
            fila = next((i for i, c in enumerate(lista) if c.fecha == al and not c.felicitado), -1)
        self.tabla.setCurrentCell(fila, 0 if fila >= 0 else -1)
        self.tabla.blockSignals(False)
        n_hoy = sum(1 for c in lista if c.fecha == al)
        self.resumen.setText("Nadie cumple años en esos días." if not lista else
                             f"{n_hoy} hoy · {sum(1 for c in lista if c.fecha > al)} por venir")
        self._elegir()

    def _elegir(self) -> None:
        c = dato_seleccionado(self.tabla)
        self.elegido = c if isinstance(c, comunicados.Cumple) else None
        c, destino = self.elegido, self.destino()
        self.texto.setReadOnly(c is None)
        self.abrir.setText("Abrir WhatsApp" if destino == "tutor" else "Copiar y abrir el grupo")
        problema = ""
        if c is not None:
            try:
                comunicados.validar_felicitacion(c, destino)
            except ErrorUsuario as e:
                problema = str(e)
        self.abrir.setEnabled(c is not None and not problema)
        self.titulo.setText(f"Felicitación para {c.jugador}" if c else "Felicitación")
        self.texto.setPlainText(comunicados.felicitacion(self.con, c, destino) if c and not problema else "")
        self.nota.setText(problema or (
            "WhatsApp se abre con el mensaje escrito para el tutor: revísalo y envíalo." if destino == "tutor" else
            "Se copia el mensaje y se abre el grupo: pégalo (Ctrl+V) y envíalo. Lo leen todas las familias: por eso no "
            "lleva la edad."))

    def _abrir(self) -> None:
        c, destino = self.elegido, self.destino()
        if c is None:
            return
        try:
            texto = comunicados.validar_mensaje(self.texto.toPlainText())
            comunicados.validar_felicitacion(c, destino)
            if destino == "grupo":
                if not _copiar_y_abrir_grupo(self, self.con, texto):
                    return
            elif not abrir_enlace(avisos.enlace(c.telefono, texto)):
                error(self, "No se pudo abrir WhatsApp.")
                return
            comunicados.registrar_felicitacion(self.con, self.sesion, c, destino, texto)
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.cargar()


# --- Enviados -----------------------------------------------------------------------------------

class PestanaEnviados(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.desde, self.hasta = CampoFecha(hoy() - timedelta(days=30)), CampoFecha(hoy())
        buscar = boton("Buscar")
        buscar.clicked.connect(self.cargar)
        for w in (etiqueta("Del"), self.desde, etiqueta("al"), self.hasta, buscar):
            fila.addWidget(w)
        fila.addStretch()
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        self.tabla = tabla(["Fecha", "Aviso", "Tutor", "Total", "Envió"])
        self.tabla.currentCellChanged.connect(lambda *_: self._elegir())
        cuerpo.addWidget(self.tabla, 3)
        derecha = QVBoxLayout()
        derecha.addWidget(etiqueta("Mensaje enviado", "titulo2"))
        self.texto = QPlainTextEdit()
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.setReadOnly(True)
        self.texto.setPlaceholderText("Elige un aviso para ver el mensaje.")
        derecha.addWidget(self.texto, 1)
        cuerpo.addLayout(derecha, 2)
        caja.addLayout(cuerpo, 1)
        self.cargar()

    def cargar(self) -> None:
        try:
            desde, hasta = self.desde.fecha("la fecha inicial"), self.hasta.fecha("la fecha final")
        except ValueError as e:
            error(self, str(e))
            return
        lista = avisos.historial(self.con, desde, hasta)
        self.tabla.setRowCount(len(lista))
        for i, a in enumerate(lista):
            self.tabla.setItem(i, 0, celda(f"{fecha_corta(a.fecha)} {a.fecha[11:16]}", dato=a))
            self.tabla.setItem(i, 1, celda(avisos.TIPOS[a.tipo],
                                            color=ROJO if a.tipo == "adeudo" else NARANJA))
            self.tabla.setItem(i, 2, celda(a.tutor, ayuda=f"WhatsApp {telefono_texto(a.telefono)}"))
            self.tabla.setItem(i, 3, celda(formato(a.total), derecha=True))
            self.tabla.setItem(i, 4, celda(a.usuario))
        ajustar_columnas(self.tabla, maximos={2: 240})
        self.resumen.setText(cuenta(len(lista), "aviso"))
        self.tabla.poner_vacio("No se mandaron avisos en esas fechas.", "Cambia las fechas de arriba.",
                               icono_="search")
        self.texto.setPlainText("")

    def _elegir(self) -> None:
        a = dato_seleccionado(self.tabla)
        self.texto.setPlainText(a.mensaje if isinstance(a, avisos.AvisoEnviado) else "")


# --- Plantillas ---------------------------------------------------------------------------------

class PestanaPlantillas(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        self.guardadas = avisos.leer_plantillas(con)
        self.tipo_actual = "recordatorio"
        caja = caja_pestana(self)
        fila = QHBoxLayout()
        self.tipo = QComboBox()
        for clave, texto in avisos.TIPOS_PLANTILLA.items():
            self.tipo.addItem(texto, clave)
        self.tipo.currentIndexChanged.connect(self._cambiar_tipo)
        fila.addWidget(etiqueta("Plantilla"))
        fila.addWidget(self.tipo)
        fila.addStretch()
        caja.addLayout(fila)

        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(16)
        izquierda = QVBoxLayout()
        izquierda.addWidget(etiqueta("Texto", "titulo2"))
        self.texto = campos.limitar_mensaje(QPlainTextEdit(), avisos.LARGO_MAXIMO)
        self.texto.setObjectName("mensajeWhatsApp")
        self.texto.textChanged.connect(self._vista)
        izquierda.addWidget(self.texto, 1)
        izquierda.addWidget(etiqueta("Variables (doble clic para agregarla donde está el cursor). "
                                     "*texto* sale en negritas en WhatsApp.", "ayuda"))
        self.variables = QListWidget()
        self.variables.setFixedHeight(26 * len(avisos.VARIABLES) + 16)
        self.variables.itemDoubleClicked.connect(lambda item: self._insertar(item.text().split()[0]))
        izquierda.addWidget(self.variables)
        cuerpo.addLayout(izquierda, 1)
        derecha = QVBoxLayout()
        derecha.addWidget(etiqueta("Así se verá (datos de ejemplo)", "titulo2"))
        self.vista = QPlainTextEdit()
        self.vista.setObjectName("mensajeWhatsApp")
        self.vista.setReadOnly(True)
        derecha.addWidget(self.vista, 1)
        cuerpo.addLayout(derecha, 1)
        caja.addLayout(cuerpo, 1)

        self.guardar = boton("Guardar plantilla", "primario")
        self.restaurar = boton("Volver al texto original")
        self.guardar.clicked.connect(self._guardar)
        self.restaurar.clicked.connect(lambda: self.texto.setPlainText(avisos.PLANTILLAS_BASE[self.tipo_actual]))
        self.estado = etiqueta("", "contador")
        fila = barra(self.guardar, self.restaurar)
        fila.addWidget(self.estado)
        caja.addLayout(fila)
        if not sesion.es_admin:
            self.texto.setReadOnly(True)
            self.variables.setEnabled(False)
            self.guardar.hide()
            self.restaurar.hide()
            self.estado.setText("Solo un administrador puede cambiar las plantillas.")
        self._poner()

    def _poner(self) -> None:
        self.variables.clear()
        for nombre, que in avisos.VARIABLES_DE[self.tipo_actual].items():
            item = QListWidgetItem(f"{{{nombre}}}  —  {que}")
            item.setSizeHint(QSize(0, 26))
            self.variables.addItem(item)
        self.texto.setPlainText(self.guardadas[self.tipo_actual])
        self._vista()

    def cambios_sin_guardar(self) -> bool:
        return self.texto.toPlainText().strip() != self.guardadas[self.tipo_actual]

    def _vista(self) -> None:
        self.vista.setPlainText(avisos.ejemplo(self.con, self.tipo_actual, self.texto.toPlainText()))
        if self.sesion.es_admin:
            self.estado.setText("Cambios sin guardar" if self.cambios_sin_guardar() else "")

    def _insertar(self, variable: str) -> None:
        self.texto.insertPlainText(variable)
        self.texto.setFocus()

    def _cambiar_tipo(self) -> None:
        nuevo = self.tipo.currentData()
        if nuevo == self.tipo_actual:
            return
        if self.cambios_sin_guardar() and not confirmar(self, "La plantilla tiene cambios sin guardar. "
                                                              "¿Descartarlos?"):
            self.tipo.blockSignals(True)
            self.tipo.setCurrentIndex(self.tipo.findData(self.tipo_actual))
            self.tipo.blockSignals(False)
            return
        self.tipo_actual = nuevo
        self._poner()

    def _guardar(self) -> None:
        try:
            texto = avisos.guardar_plantilla(self.con, self.sesion, self.tipo_actual, self.texto.toPlainText())
        except ErrorUsuario as e:
            error(self, str(e))
            return
        self.guardadas[self.tipo_actual] = texto
        self.texto.setPlainText(texto)
        self.estado.setText("Plantilla guardada.")


class PaginaAvisos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador | None = None) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Avisos por WhatsApp",
                   "Cobranza por familia, avisos al grupo general y felicitaciones de cumpleaños.")
        self.pestanas = QTabWidget()
        self.enviar = PestanaEnviar(con, sesion, nav)
        self.general = PestanaGrupo(con, sesion)
        self.cumpleanos = PestanaCumpleanos(con, sesion)
        self.enviados = PestanaEnviados(con, sesion)
        self.plantillas = PestanaPlantillas(con, sesion)
        self.pestanas.addTab(self.enviar, "Cobranza")
        self.pestanas.addTab(self.general, "Grupo general")
        self.pestanas.addTab(self.cumpleanos, "Cumpleaños")
        self.pestanas.addTab(self.enviados, "Cobranza enviada")
        self.pestanas.addTab(self.plantillas, "Plantillas")
        self.pestanas.currentChanged.connect(self._cambio_pestana)
        caja.addWidget(self.pestanas, 1)

    def _cambio_pestana(self, indice: int) -> None:
        w = self.pestanas.widget(indice)
        if w is self.enviados:
            self.enviados.cargar()
        elif w is self.enviar:
            self.enviar.cargar()
        elif w is self.general:
            self.general.cargar()
        elif w is self.cumpleanos:
            self.cumpleanos.cargar()

    def al_dia(self) -> None:
        """La otra computadora cambió algo. Un mensaje que ya se está cambiando a mano no se toca."""
        w = self.pestanas.currentWidget()
        if w is self.enviar and not self.enviar.editor.texto.document().isModified():
            cg.aplicar_recargos(self.enviar.con, self.enviar.sesion)
            self.enviar.cargar()
        elif w is self.general:
            self.general.cargar()
        elif w is self.cumpleanos and not self.cumpleanos.texto.document().isModified():
            self.cumpleanos.cargar()

    def mostrar(self, tipo: str) -> None:
        self.pestanas.setCurrentWidget(self.enviar)
        self.enviar.poner_tipo(tipo)

    def avisar_a(self, tutor_id: int) -> None:
        """Desde Cobrar: abre el mensaje de esa familia."""
        self.pestanas.setCurrentWidget(self.enviar)
        if not self.enviar.elegir_familia(tutor_id):
            aviso(self, "Esa familia no tiene pagos vencidos ni por vencer en los próximos días.")
