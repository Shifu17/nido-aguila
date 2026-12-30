"""Pantalla de Cobro: cobrar a un tutor lo de todos sus hijos (completo o en abonos) y consultar los recibos."""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QScrollArea, QStackedWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from nido_aguila.servicios import ajustes, cobros, miniprinter, recibos, resumen
from nido_aguila.servicios import cargos as cg
from nido_aguila.servicios.cargos import Cargo
from nido_aguila.servicios.dinero import a_centavos, formato
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.servicios.jugadores import normalizar, telefono_texto
from nido_aguila.servicios.texto import cuenta
from nido_aguila.servicios.tiempo import fecha_corta, hoy
from nido_aguila.servicios.usuarios import Sesion
from nido_aguila.ui import campos
from nido_aguila.ui.comun import (CampoDinero, CampoFecha, Formulario, Navegador, ajustar_columnas, aviso, barra,
                                  boton, caja_pestana, celda, confirmar, dato_seleccionado, encabezado, error,
                                  etiqueta, paso, tabla)
from nido_aguila.ui.cargos import DialogoCancelarCargo
from nido_aguila.ui.documentos import abrir_archivo, guardar_recibo_pdf, imprimir_recibo, vista_recibo
from nido_aguila.ui.estilos import NARANJA, ROJO, SUAVE, VERDE
from nido_aguila.ui.jugadores import SelectorTutor
from nido_aguila.ui.tickets import imagen_ticket, imprimir_tickets


def _leer_monto(texto: str) -> int:
    """Importe escrito por el usuario; vacío vale 0. Lanza ValueError si no es válido."""
    return a_centavos(texto) if texto.strip() else 0


# --- Recibo en pantalla ------------------------------------------------------------------

class DialogoRecibo(QDialog):
    """Vista previa del recibo, para imprimirlo o guardarlo en PDF.

    Es la hoja carta con las dos copias o, si esta computadora tiene miniprinter, los tickets; la hoja y el PDF siguen
    disponibles.
    """

    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion, pago_id: int,
                 nuevo: bool = False) -> None:
        super().__init__(padre)
        self.con, self.sesion, self.nuevo = con, sesion, nuevo
        self.recibo = cobros.obtener_recibo(con, pago_id)
        club, logos = ajustes.leer_general(con), ajustes.logos(con)
        self.htmls = recibos.htmls_recibo(club, self.recibo, logos)
        self.miniprinter = m = miniprinter.leer()
        self.tickets = recibos.htmls_ticket(club, self.recibo, m.puntos, m.copias, logos) if m else []
        self.setWindowTitle(f"Recibo {self.recibo.folio}")
        self.resize(860, 760)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(20, 18, 20, 16)
        if nuevo:
            if m is None:
                que_hacer = "Imprime la hoja: la parte de arriba es el original del club y la de abajo, la copia del tutor."
            elif m.copias == 2:
                que_hacer = "Salen dos tickets: el primero es el original del club y el segundo, la copia del tutor."
            else:
                que_hacer = "Imprime el ticket y entrégalo al tutor."
            caja.addWidget(etiqueta(f"Cobro registrado con el folio {self.recibo.folio}. {que_hacer}", "exito"))
        elif self.recibo.cancelado:
            caja.addWidget(etiqueta(f"Este recibo está cancelado: {self.recibo.motivo_cancelacion}", "error"))
        if m is None:
            vistas = [QPixmap.fromImage(vista_recibo(self.htmls, 780))]
        else:
            vistas = [QPixmap.fromImage(imagen_ticket(h, m.puntos)).scaledToWidth(
                round(m.papel * 4.3), Qt.TransformationMode.SmoothTransformation) for h in self.tickets]
        hoja = QWidget()
        hoja.setObjectName("fondoRecibo")
        hoja.setStyleSheet("#fondoRecibo { background: #e3e8ef; } #ticket { background: white; padding: 10px; }")
        hojas = QHBoxLayout(hoja)
        hojas.setContentsMargins(12, 12, 12, 12)
        hojas.setSpacing(12)
        hojas.addStretch()
        for pix in vistas:
            vista = QLabel()
            vista.setObjectName("hojaRecibo" if m is None else "ticket")
            vista.setPixmap(pix)
            hojas.addWidget(vista, alignment=Qt.AlignmentFlag.AlignTop)
        hojas.addStretch()
        desplazable = QScrollArea()
        desplazable.setStyleSheet("QScrollArea { border: 1px solid #dde2ea; }")
        desplazable.setWidget(hoja)
        desplazable.setWidgetResizable(True)
        caja.addWidget(desplazable, 1)
        imprimir = boton("Imprimir…", "primario") if m is None else boton("Imprimir en hoja…")
        pdf, cerrar = boton("Guardar PDF"), boton("Cerrar")
        imprimir.clicked.connect(self._imprimir)
        pdf.clicked.connect(self._pdf)
        cerrar.clicked.connect(self.accept)
        botones = [imprimir, pdf]
        if m is not None:
            ticket = boton("Imprimir ticket" if m.copias == 1 else "Imprimir tickets", "primario")
            ticket.clicked.connect(self._imprimir_ticket)
            ticket.setDefault(True)
            botones.insert(0, ticket)
        fila = barra(*botones)
        fila.addWidget(cerrar)
        caja.addLayout(fila)

    def _reimpresion(self) -> None:
        if not self.nuevo:
            cobros.registrar_reimpresion(self.con, self.sesion, self.recibo.id)

    def _imprimir(self) -> None:
        if imprimir_recibo(self, self.htmls):
            self._reimpresion()

    def _imprimir_ticket(self) -> None:
        assert self.miniprinter is not None
        try:
            imprimir_tickets(self.miniprinter, self.tickets, f"Recibo {self.recibo.folio}")
        except ErrorUsuario as e:
            error(self, f"{e}\n\nEl cobro sí quedó guardado: puedes imprimirlo en hoja o más tarde en «Recibos».")
            return
        self._reimpresion()

    def ruta_pdf(self) -> Path:
        return ajustes.carpeta_de(self.con) / "recibos" / f"recibo_{self.recibo.folio.replace('/', '-')}.pdf"

    def _pdf(self) -> None:
        try:
            ruta_pdf = guardar_recibo_pdf(self.htmls, self.ruta_pdf())
        except OSError as e:
            error(self, f"No se pudo guardar el PDF (¿está abierto en otro programa?).\n\n{e}")
            return
        self._reimpresion()
        abrir_archivo(ruta_pdf)


# --- Cobrar ------------------------------------------------------------------------------

class PestanaCobrar(QWidget):
    """Tres pasos: quién paga (la familia), qué paga (la tabla de adeudos) y cómo paga (el panel derecho)."""

    COL_PAGAR = 4

    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador | None = None) -> None:
        super().__init__()
        self.con, self.sesion, self.nav = con, sesion, nav
        self.adeudos: list[Cargo] = []
        self.familias: list[resumen.AdeudoFamilia] = []
        self._ocupado = False
        caja = caja_pestana(self)

        # Paso 1
        self.tutor = SelectorTutor(con)
        self.tutor.setMinimumWidth(420)
        self.otra = boton("Otra familia")
        self.otra.clicked.connect(self._otra_familia)
        self.adeudo = etiqueta("", "cifra")
        self.adeudo.setWordWrap(False)
        fila = QHBoxLayout()
        fila.setSpacing(12)
        fila.addWidget(paso(1, "¿Quién paga?"))
        fila.addWidget(self.tutor)
        fila.addWidget(self.otra)
        fila.addStretch()
        fila.addWidget(self.adeudo)
        caja.addLayout(fila)

        self.vista = QStackedWidget()
        self.vista.addWidget(self._pagina_familias())
        self.vista.addWidget(self._pagina_cobro())
        caja.addWidget(self.vista, 1)

        self.metodo.currentIndexChanged.connect(self._metodo)
        self.recibido.textChanged.connect(self._totales)
        # Elegir de la lista también cambia el texto: una sola señal evita cargar dos veces.
        self.tutor.editTextChanged.connect(lambda _t: self.cargar())
        self._metodo()
        self.recargar()

    def _pagina_familias(self) -> QWidget:
        """Mientras no se elige a nadie: las familias que deben, para elegir con doble clic."""
        w = QWidget()
        caja = QVBoxLayout(w)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(10)
        self.titulo_familias = etiqueta("", "titulo2")
        self.elegir = elegir = boton("Cobrar a esta familia", "primario")
        elegir.clicked.connect(self._elegir_familia)
        fila = QHBoxLayout()
        fila.addWidget(self.titulo_familias, 1)
        fila.addWidget(elegir)
        caja.addLayout(fila)
        self.tabla_familias = tabla(["Tutor", "Hijos", "Teléfono", "Debe", "Ya venció", "Desde"])
        self.tabla_familias.doubleClicked.connect(lambda _i: self._elegir_familia())
        self.tabla_familias.setToolTip("Doble clic para cobrarle a esa familia")
        caja.addWidget(self.tabla_familias, 1)
        return w

    def _pagina_cobro(self) -> QWidget:
        w = QWidget()
        cuerpo = QHBoxLayout(w)
        cuerpo.setContentsMargins(0, 0, 0, 0)
        cuerpo.setSpacing(18)

        # Paso 2
        izquierda = QVBoxLayout()
        izquierda.setSpacing(10)
        self.ver_cuenta, self.avisar = boton("Estado de cuenta"), boton("Avisar por WhatsApp")
        self.ver_cuenta.clicked.connect(lambda: self._saltar("cuenta"))
        self.avisar.clicked.connect(lambda: self._saltar("aviso"))
        fila = QHBoxLayout()
        fila.addWidget(paso(2, "¿Qué paga?"), 1)
        if self.nav is not None:
            fila.addWidget(self.ver_cuenta)
            fila.addWidget(self.avisar)
        izquierda.addLayout(fila)
        izquierda.addWidget(etiqueta("Marca lo que va a pagar. Para un abono, cambia el importe de «A pagar».", "ayuda"))
        todo, vencido, nada = boton("Marcar todo"), boton("Solo lo vencido"), boton("Quitar todo")
        todo.clicked.connect(lambda: self._marcar_todo(True))
        vencido.clicked.connect(self._marcar_vencido)
        nada.clicked.connect(lambda: self._marcar_todo(False))
        self.perdonar = boton("Perdonar recargo", "peligro")
        self.perdonar.setToolTip("Cancela con motivo el recargo elegido. Solo administradores.")
        self.perdonar.clicked.connect(self._perdonar)
        izquierda.addLayout(barra(todo, vencido, nada, self.perdonar))
        self.tabla = tabla(["Jugador", "Concepto", "Vence", "Saldo", "A pagar"], ordenable=False)  # se edita por renglón
        self.tabla.horizontalHeader().setStretchLastSection(False)
        self.tabla.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabla.verticalHeader().setDefaultSectionSize(42)
        self.tabla.itemChanged.connect(self._marcado)
        izquierda.addWidget(self.tabla, 1)
        self.monto_repartir = CampoDinero()
        self.monto_repartir.setText("")
        self.monto_repartir.setFixedWidth(120)
        repartir = boton("Repartir")
        repartir.setToolTip("Reparte esa cantidad empezando por lo más antiguo")
        repartir.clicked.connect(self._repartir)
        entrega = etiqueta("¿Trae una cantidad cerrada? Entrega", "ayuda")
        entrega.setWordWrap(False)
        izquierda.addLayout(barra(entrega, self.monto_repartir, repartir))
        cuerpo.addLayout(izquierda, 1)

        # Paso 3
        panel = QWidget()
        panel.setObjectName("tarjeta")
        panel.setFixedWidth(300)
        derecha = QVBoxLayout(panel)
        derecha.setContentsMargins(18, 16, 18, 18)
        derecha.setSpacing(8)
        derecha.addWidget(paso(3, "¿Cómo paga?"))
        self.metodo = QComboBox()
        for clave, texto in cobros.METODOS.items():
            self.metodo.addItem(texto, clave)
        self.referencia = campos.limitar(QLineEdit(), campos.CORTO)
        self.referencia.setPlaceholderText("Número de operación o banco")
        self.recibido = CampoDinero()
        self.recibido.setText("")
        self.cambio = etiqueta("", "titulo2")
        self.total = etiqueta("", "total")
        self.cobrar = boton("Cobrar", "cobrarGrande")
        self.cobrar.clicked.connect(self._cobrar)
        self.etiqueta_referencia, self.etiqueta_recibido = etiqueta("Referencia"), etiqueta("¿Cuánto recibiste?")
        for x in (etiqueta("Forma de pago"), self.metodo, self.etiqueta_referencia, self.referencia,
                  self.etiqueta_recibido, self.recibido, self.cambio):
            derecha.addWidget(x)
        derecha.addStretch()
        derecha.addWidget(self.total)
        derecha.addWidget(self.cobrar)
        cuerpo.addWidget(panel)
        return w

    # --- Familias ---

    def recargar(self) -> None:
        """Vuelve a leer todo (al entrar a la pantalla o después de un cobro)."""
        cg.aplicar_recargos(self.con, self.sesion)
        self.familias = resumen.familias_con_adeudo(self.con)
        self.cargar()

    def capturando(self) -> bool:
        """Si ya se marcó o escribió algo del cobro."""
        return (any(self._marca(i).checkState() == Qt.CheckState.Checked for i in range(len(self.adeudos)))
                or any(c.text().strip() for c in (self.monto_repartir, self.recibido, self.referencia)))

    def al_dia(self) -> None:
        """La otra computadora cambió algo. Un cobro a medias no se toca: al cobrar se revisa si cambió lo que debe."""
        if self.tutor.tutor_id() is not None and self.capturando():
            return
        if not self.tutor.currentText():
            self.tutor.blockSignals(True)           # pudo haber tutores nuevos
            self.tutor.cargar()
            self.tutor.blockSignals(False)
        self.recargar()

    def _cargar_familias(self) -> None:
        """Las que coinciden con lo escrito en la caja del tutor."""
        buscado = normalizar(self.tutor.currentText().strip())
        lista = [a for a in self.familias
                 if not buscado or any(buscado in normalizar(x) for x in (a.tutor, a.telefono, *a.hijos))]
        t = self.tabla_familias
        t.setRowCount(len(lista))
        for i, a in enumerate(lista):
            t.setItem(i, 0, celda(a.tutor, dato=a))
            t.setItem(i, 1, celda(", ".join(h.split()[0] for h in a.hijos), ayuda="\n".join(a.hijos)))
            t.setItem(i, 2, celda(telefono_texto(a.telefono)))
            t.setItem(i, 3, celda(formato(a.saldo), derecha=True))
            t.setItem(i, 4, celda(formato(a.vencido) if a.vencido else "—", derecha=True,
                                  color=ROJO if a.vencido else SUAVE))
            t.setItem(i, 5, celda(fecha_corta(a.desde)))
        ajustar_columnas(t, maximos={0: 300, 1: 260})
        n = len(lista)
        if buscado:
            t.poner_vacio("Ninguna familia con adeudo coincide con lo que escribiste.",
                          "Elige al tutor en la lista de arriba para cobrarle aunque no deba nada vencido.",
                          icono_="search")
        else:
            t.poner_vacio("Nadie debe nada.", "Cuando generes las mensualidades, aquí aparecen las familias.",
                          icono_="circle-check", color=VERDE)
        self.titulo_familias.setText(f"{cuenta(n, 'familia')} con adeudo · {formato(sum(a.saldo for a in lista))}"
                                     if n else "Familias con adeudo")
        self.elegir.setEnabled(n > 0)

    def _elegir_familia(self) -> None:
        a = dato_seleccionado(self.tabla_familias)
        if not isinstance(a, resumen.AdeudoFamilia):
            aviso(self, "Primero elige una familia de la lista.")
            return
        self.tutor.setCurrentIndex(self.tutor.findData(a.tutor_id))

    def _otra_familia(self) -> None:
        self.tutor.setCurrentIndex(-1)
        self.tutor.setEditText("")
        self.tutor.setFocus()

    def _saltar(self, a_donde: str) -> None:
        tutor_id = self.tutor.tutor_id()
        if self.nav is None or tutor_id is None:
            return
        if a_donde == "cuenta":
            self.nav.estado_de_cuenta(tutor_id)
        else:
            self.nav.avisar_a(tutor_id)

    # --- Tabla ---

    def cargar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        self.vista.setCurrentIndex(1 if tutor_id else 0)
        self.otra.setVisible(tutor_id is not None)
        if tutor_id is None:
            self._cargar_familias()
        self.adeudos = cobros.adeudos_de_tutor(self.con, tutor_id) if tutor_id else []
        self.perdonar.setVisible(self.sesion.es_admin and any(c.recargo for c in self.adeudos))
        self._ocupado = True
        self.tabla.setRowCount(0)          # quita los campos de la carga anterior
        self.tabla.setRowCount(len(self.adeudos))
        for i, c in enumerate(self.adeudos):
            vencido = c.estado() == "vencido"
            marca = celda(" ".join(c.jugador.split()[:2]), dato=c, ayuda=c.jugador)     # nombre y apellido
            marca.setFlags(marca.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            marca.setCheckState(Qt.CheckState.Unchecked)
            self.tabla.setItem(i, 0, marca)
            detalle = c.descripcion + (f"\nYa abonó {formato(c.abonado)}" if c.abonado else "")
            self.tabla.setItem(i, 1, celda(detalle, ayuda="\n".join(x for x in (detalle, c.motivo_descuento) if x),
                                           color=NARANJA if c.recargo else ""))
            self.tabla.setItem(i, 2, celda(("Venció " if vencido else "Vence ") + fecha_corta(c.vence),
                                           estado="vencido" if vencido else "pendiente",
                                           ayuda="Ya pasó su fecha de pago" if vencido else "Todavía está a tiempo"))
            self.tabla.setItem(i, 3, celda(formato(c.saldo), derecha=True, color=ROJO if vencido else ""))
            campo = CampoDinero()
            campo.setText("")
            campo.setAccessibleName(f"A pagar de {c.descripcion}, {c.jugador}")
            campo.textEdited.connect(lambda _t, fila=i: self._editado(fila))
            self.tabla.setCellWidget(i, self.COL_PAGAR, campo)
        self._ocupado = False
        ajustar_columnas(self.tabla, maximos={0: 230})
        self.tabla.setColumnWidth(self.COL_PAGAR, 130)
        if tutor_id:
            total = sum(c.saldo for c in self.adeudos)
            self.adeudo.setText(f"Debe {formato(total)}" if total else "Sin adeudos")
            self.tabla.poner_vacio("Esta familia no debe nada.",
                                   "Para cobrarle algo nuevo (uniforme, torneo…), agrégalo en su estado de cuenta.",
                                   "Estado de cuenta" if self.nav is not None else "",
                                   (lambda: self._saltar("cuenta")) if self.nav is not None else None,
                                   "circle-check", VERDE)
        else:
            self.adeudo.setText("")
        self.monto_repartir.setText("")
        self._totales()

    def campo(self, fila: int) -> QLineEdit:
        w = self.tabla.cellWidget(fila, self.COL_PAGAR)
        assert isinstance(w, QLineEdit)
        return w

    def _marca(self, fila: int) -> QTableWidgetItem:
        item = self.tabla.item(fila, 0)
        assert item is not None
        return item

    def _poner(self, fila: int, monto: int) -> None:
        self._ocupado = True
        self._marca(fila).setCheckState(Qt.CheckState.Checked if monto else Qt.CheckState.Unchecked)
        self.campo(fila).setText(formato(monto) if monto else "")
        self._ocupado = False

    def _marcado(self, item: QTableWidgetItem) -> None:
        if self._ocupado or item.column() != 0:
            return
        fila = item.row()
        marcado = item.checkState() == Qt.CheckState.Checked
        self._poner(fila, self.adeudos[fila].saldo if marcado else 0)
        self._totales()

    def _editado(self, fila: int) -> None:
        try:
            monto = _leer_monto(self.campo(fila).text())
        except ValueError:
            monto = 1          # se escribió algo: queda marcado y el error se avisa al cobrar
        self._ocupado = True
        self._marca(fila).setCheckState(Qt.CheckState.Checked if monto else Qt.CheckState.Unchecked)
        self._ocupado = False
        self._totales()

    def _marcar_todo(self, marcar: bool) -> None:
        for i, c in enumerate(self.adeudos):
            self._poner(i, c.saldo if marcar else 0)
        self._totales()

    def _marcar_vencido(self) -> None:
        for i, c in enumerate(self.adeudos):
            self._poner(i, c.saldo if c.estado() == "vencido" else 0)
        self._totales()

    def _perdonar(self) -> None:
        """Cancela con motivo el recargo elegido (si solo hay uno, no hace falta elegirlo)."""
        recargos = [c for c in self.adeudos if c.recargo]
        fila = self.tabla.currentRow()
        elegido = self.adeudos[fila] if 0 <= fila < len(self.adeudos) else None
        if elegido is None or not elegido.recargo:
            if len(recargos) != 1:
                aviso(self, "Primero haz clic en el renglón del recargo que se va a perdonar.")
                return
            elegido = recargos[0]
        if DialogoCancelarCargo(self, self.con, self.sesion, elegido).exec():
            self.recargar()

    def _repartir(self) -> None:
        try:
            monto = _leer_monto(self.monto_repartir.text())
        except ValueError as e:
            error(self, str(e))
            return
        if not monto:
            aviso(self, "Escribe cuánto entrega el tutor.")
            return
        reparto = cobros.repartir(self.adeudos, monto)
        for i, c in enumerate(self.adeudos):
            self._poner(i, reparto.get(c.id, 0))
        sobra = monto - sum(reparto.values())
        if self.metodo.currentData() == "efectivo":
            self.recibido.setText(formato(monto))
        self._totales()
        if sobra > 0:
            aviso(self, f"Lo que entrega es más de lo que debe: se marcó todo y sobran {formato(sobra)}.")

    # --- Pago ---

    def leer(self) -> dict[int, int]:
        """{cargo_id: centavos} de lo marcado. Lanza ErrorUsuario/ValueError con el problema."""
        abonos: dict[int, int] = {}
        for i, c in enumerate(self.adeudos):
            if self._marca(i).checkState() != Qt.CheckState.Checked:
                continue
            try:
                monto = _leer_monto(self.campo(i).text())
            except ValueError as e:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: {e}") from None
            if not 0 < monto <= c.saldo:
                raise ErrorUsuario(f"{c.jugador} — {c.descripcion}: escribe de $0.01 a {formato(c.saldo)}.")
            abonos[c.id] = monto
        return abonos

    def _suma(self) -> int | None:
        try:
            return sum(_leer_monto(self.campo(i).text()) for i in range(len(self.adeudos))
                       if self._marca(i).checkState() == Qt.CheckState.Checked)
        except ValueError:
            return None

    def _metodo(self) -> None:
        efectivo = self.metodo.currentData() == "efectivo"
        self.referencia.setEnabled(not efectivo)
        self.recibido.setEnabled(efectivo)
        for w in (self.etiqueta_referencia, self.referencia):
            w.setVisible(not efectivo)
        for w in (self.etiqueta_recibido, self.recibido, self.cambio):
            w.setVisible(efectivo)
        if efectivo:
            self.referencia.clear()
        else:
            self.recibido.setText("")
        self._totales()

    def _totales(self) -> None:
        total = self._suma()
        self.total.setText("Total: revisa los importes" if total is None else f"Total: {formato(total)}")
        self.cobrar.setText(f"Cobrar {formato(total)}" if total else "Cobrar")
        self.cobrar.setEnabled(bool(total))
        self.cambio.setText("")
        if total and self.recibido.isEnabled():
            try:
                recibido = _leer_monto(self.recibido.text())
            except ValueError:
                return
            if recibido >= total:
                self.cambio.setText(f"Cambio: {formato(recibido - total)}")
            elif recibido:
                self.cambio.setText(f"Faltan {formato(total - recibido)}")

    def _cobrar(self) -> None:
        tutor_id = self.tutor.tutor_id()
        if tutor_id is None:
            aviso(self, "Primero elige al tutor.")
            return
        try:
            abonos = self.leer()
            if not abonos:
                raise ErrorUsuario("Marca qué se va a pagar.")
            total = sum(abonos.values())
            cambio = 0
            if self.metodo.currentData() == "efectivo" and self.recibido.text().strip():
                recibido = _leer_monto(self.recibido.text())
                if recibido < total:
                    raise ErrorUsuario(f"Lo recibido ({formato(recibido)}) es menos que el total ({formato(total)}).")
                cambio = recibido - total
        except (ErrorUsuario, ValueError) as e:
            error(self, str(e))
            return
        if self._cambio_en_otra_caja(tutor_id):
            return
        tutor = self.tutor.currentText().split(" · ")[0]
        mensaje = (f"¿Registrar el cobro de {formato(total)} a {tutor}?\n\n"
                   f"{cuenta(len(abonos), 'concepto')} · {self.metodo.currentText()}")
        if cambio:
            mensaje += f"\nCambio: {formato(cambio)}"
        if not confirmar(self, mensaje):
            return
        try:
            pago_id = cobros.cobrar(self.con, self.sesion, tutor_id, abonos, self.metodo.currentData(),
                                    self.referencia.text())
        except ErrorUsuario as e:
            if not self._cambio_en_otra_caja(tutor_id):
                error(self, str(e))
                self.recargar()
            return
        self.referencia.clear()
        self.recibido.setText("")
        self.recargar()
        self.mostrar_recibo(pago_id)

    def _cambio_en_otra_caja(self, tutor_id: int) -> bool:
        """Si lo que debe la familia cambió desde que se mostró (por ejemplo, la cobraron en la otra computadora),
        lo dice, actualiza la lista y no cobra: la cajera revisa y vuelve a cobrar."""
        actuales = {c.id: c.saldo for c in cobros.adeudos_de_tutor(self.con, tutor_id)}
        if actuales == {c.id: c.saldo for c in self.adeudos}:
            return False
        aviso(self, "Lo que debe esta familia cambió mientras lo revisabas: alguien más registró un pago o un cargo "
                    "(por ejemplo, en la otra computadora). No se cobró nada. La lista ya está al día: revisa lo que "
                    "debe ahora y vuelve a cobrar.")
        self.recargar()
        return True

    def mostrar_recibo(self, pago_id: int) -> None:
        DialogoRecibo(self, self.con, self.sesion, pago_id, nuevo=True).exec()


# --- Recibos -----------------------------------------------------------------------------

class DialogoCancelarRecibo(Formulario):
    def __init__(self, padre: QWidget | None, con: sqlite3.Connection, sesion: Sesion,
                 recibo: cobros.Recibo) -> None:
        super().__init__(padre, f"Cancelar el recibo {recibo.folio}")
        self.con, self.sesion, self.recibo = con, sesion, recibo
        self.formulario.addRow("Recibo", etiqueta(f"{recibo.folio} · {fecha_corta(recibo.fecha)} · "
                                                  f"{formato(recibo.total)}"))
        self.formulario.addRow("Tutor", etiqueta(recibo.tutor))
        self.motivo = campos.limitar(QLineEdit(), campos.TEXTO)
        self.motivo.setPlaceholderText("Por ejemplo: se cobró dos veces, error en el importe")
        self.formulario.addRow("Motivo", self.motivo)
        self.formulario.addRow(etiqueta("Lo que se pagó con este recibo vuelve a quedar pendiente. El folio no se "
                                        "borra ni se vuelve a usar: queda marcado como cancelado.", "ayuda"))
        self.boton_guardar.setText("Cancelar recibo")
        self.boton_guardar.setObjectName("peligro")
        estilo = self.boton_guardar.style()
        estilo.unpolish(self.boton_guardar)      # el estilo ya se había aplicado con el nombre anterior
        estilo.polish(self.boton_guardar)
        cancelar = self.botones.button(QDialogButtonBox.StandardButton.Cancel)
        assert cancelar is not None
        cancelar.setText("Volver")

    def guardar(self) -> bool | None:
        cobros.cancelar_recibo(self.con, self.sesion, self.recibo.id, self.motivo.text())
        return None


class PestanaRecibos(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion) -> None:
        super().__init__()
        self.con, self.sesion = con, sesion
        caja = caja_pestana(self)
        self.buscar = campos.limitar(QLineEdit(), campos.NOMBRE)
        self.buscar.setPlaceholderText("Folio, tutor o jugador")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.setMinimumWidth(260)
        inicio = hoy().replace(day=1)
        self.desde, self.hasta = CampoFecha(inicio), CampoFecha(hoy())
        self.cancelados = QCheckBox("Mostrar cancelados")
        self.cancelados.setChecked(True)
        self.resumen = etiqueta("", "contador")
        self.resumen.setWordWrap(False)
        fila = QHBoxLayout()
        for w in (self.buscar, etiqueta("Del"), self.desde, etiqueta("al"), self.hasta, self.cancelados):
            fila.addWidget(w)
        fila.addStretch()
        fila.addWidget(self.resumen)
        caja.addLayout(fila)
        ver = boton("Ver / reimprimir", "primario")
        ver.clicked.connect(self._ver)
        botones: list[QWidget] = [ver]
        if sesion.es_admin:
            cancelar = boton("Cancelar recibo", "peligro")
            cancelar.clicked.connect(self._cancelar)
            botones.append(cancelar)
        caja.addLayout(barra(*botones))
        self.tabla = tabla(["Folio", "Fecha", "Tutor", "Jugadores", "Forma de pago", "Total", "Cobró", "Estado"])
        self.tabla.doubleClicked.connect(lambda _i: self._ver())
        caja.addWidget(self.tabla, 1)
        self.buscar.textChanged.connect(self.cargar)
        self.desde.textChanged.connect(self.cargar)
        self.hasta.textChanged.connect(self.cargar)
        self.cancelados.toggled.connect(self.cargar)
        self.cargar()

    def _fecha(self, campo: CampoFecha) -> date | None:
        """None si está vacía; lanza ValueError mientras se escribe una fecha incompleta."""
        return None if campo.vacia() else campo.fecha()

    def cargar(self) -> None:
        try:
            desde, hasta = self._fecha(self.desde), self._fecha(self.hasta)
        except ValueError:
            self.resumen.setText("Escribe las fechas completas (dd/mm/aaaa)")
            return
        lista = cobros.buscar_recibos(self.con, self.buscar.text(), desde, hasta,
                                      incluir_cancelados=self.cancelados.isChecked())
        self.tabla.setRowCount(len(lista))
        for i, r in enumerate(lista):
            gris = SUAVE if r.cancelado else ""
            self.tabla.setItem(i, 0, celda(r.folio, dato=r, color=gris))
            self.tabla.setItem(i, 1, celda(f"{fecha_corta(r.fecha)} {r.fecha[11:16]}", color=gris))
            self.tabla.setItem(i, 2, celda(r.tutor, color=gris))
            self.tabla.setItem(i, 3, celda(", ".join(n.split()[0] for n in r.jugadores), color=gris,
                                           ayuda="\n".join(r.jugadores)))
            metodo = r.metodo_texto + (f" · {r.referencia}" if r.referencia else "")
            self.tabla.setItem(i, 4, celda(metodo, color=gris))
            self.tabla.setItem(i, 5, celda(formato(r.total), derecha=True, color=gris))
            self.tabla.setItem(i, 6, celda(r.cobro, color=gris))
            if r.cancelado:
                self.tabla.setItem(i, 7, celda(f"Cancelado: {r.motivo_cancelacion}", estado="vencido",
                                               ayuda=f"{r.motivo_cancelacion}\nCanceló {r.cancelado_por} el "
                                                     f"{fecha_corta(r.fecha_cancelacion)}"))
            else:
                self.tabla.setItem(i, 7, celda("Vigente", estado="vigente"))
        ajustar_columnas(self.tabla, maximos={2: 220, 3: 200, 4: 220})
        vigentes = [r for r in lista if not r.cancelado]
        texto = f"{cuenta(len(vigentes), 'recibo')} · {formato(cobros.total_cobrado(lista))}"
        if len(lista) > len(vigentes):
            texto += f" · {cuenta(len(lista) - len(vigentes), 'cancelado')}"
        self.tabla.poner_vacio("No hay recibos con esos datos.",
                               "Cambia las fechas o borra lo que escribiste en la búsqueda.", icono_="search")
        self.resumen.setText(texto)

    def _elegido(self) -> cobros.Recibo | None:
        r = dato_seleccionado(self.tabla)
        if not isinstance(r, cobros.Recibo):
            aviso(self, "Primero elige un recibo de la lista.")
            return None
        return r

    def _ver(self) -> None:
        r = self._elegido()
        if r:
            DialogoRecibo(self, self.con, self.sesion, r.id).exec()

    def _cancelar(self) -> None:
        r = self._elegido()
        if r is None:
            return
        if r.cancelado:
            aviso(self, f"El recibo {r.folio} ya está cancelado.")
            return
        if DialogoCancelarRecibo(self, self.con, self.sesion, r).exec():
            self.cargar()
            aviso(self, f"Se canceló el recibo {r.folio}. Sus cargos vuelven a quedar pendientes.")


class PaginaCobro(QWidget):
    def __init__(self, con: sqlite3.Connection, sesion: Sesion, nav: Navegador | None = None) -> None:
        super().__init__()
        self.setObjectName("pagina")
        caja = QVBoxLayout(self)
        encabezado(caja, "Cobrar", "Elige a la familia, marca lo que paga y entrega su recibo.")
        self.pestanas = QTabWidget()
        self.cobrar = PestanaCobrar(con, sesion, nav)
        self.recibos = PestanaRecibos(con, sesion)
        self.pestanas.addTab(self.cobrar, "Cobrar")
        self.pestanas.addTab(self.recibos, "Recibos")
        self.pestanas.currentChanged.connect(self._cambio_pestana)
        caja.addWidget(self.pestanas, 1)

    def _cambio_pestana(self, indice: int) -> None:
        if self.pestanas.widget(indice) is self.recibos:
            self.recibos.cargar()
        else:
            self.cobrar.recargar()

    def al_dia(self) -> None:
        if self.pestanas.currentWidget() is self.recibos:
            self.recibos.cargar()
        else:
            self.cobrar.al_dia()

    def showEvent(self, evento) -> None:  # noqa: N802 (nombre de Qt)
        # Pudieron cambiar tutores o cargos en otras pantallas.
        self.cobrar.tutor.cargar(self.cobrar.tutor.tutor_id())
        self.cobrar.recargar()
        self.recibos.cargar()
        super().showEvent(evento)
