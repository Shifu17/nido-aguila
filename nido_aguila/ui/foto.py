"""Foto del jugador dentro de un círculo: se elige un archivo, se acomoda arrastrando y se acerca con la barra."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import QFileDialog, QSlider, QVBoxLayout, QWidget

from nido_aguila import paleta
from nido_aguila.servicios.errores import ErrorUsuario
from nido_aguila.ui.comun import boton, error, etiqueta, pixmap_icono

DIAMETRO = 150
LADO = 400                      # píxeles de la foto guardada
MAYOR = 2000                    # al leerla: las de celular son mucho más grandes de lo que se necesita
ACERCAR = 400                   # tope de la barra, en %


def leer_imagen(ruta: str) -> QImage:
    lector = QImageReader(ruta)
    lector.setDecideFormatFromContent(True)
    lector.setAutoTransform(True)                   # las del celular vienen giradas
    medida = lector.size()
    if medida.isValid() and max(medida.width(), medida.height()) > MAYOR:
        lector.setScaledSize(medida.scaled(QSize(MAYOR, MAYOR), Qt.AspectRatioMode.KeepAspectRatio))
    imagen = lector.read()
    if imagen.isNull():
        raise ErrorUsuario("No se pudo abrir la foto. Elige una imagen JPG o PNG (las del iPhone en HEIC se tienen que "
                           "guardar antes como JPG).")
    return imagen


class MarcoFoto(QWidget):
    """El círculo. Lo que se ve dentro es lo que se guarda (en cuadrado)."""
    acercado = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(DIAMETRO, DIAMETRO)
        self.imagen: QImage | None = None
        self.editable = False
        self._acercar = 100
        self._centro = QPointF()                    # punto de la imagen que queda en el centro del círculo
        self._desde: QPointF | None = None

    def poner(self, imagen: QImage | None, editable: bool) -> None:
        self.imagen, self.editable, self._acercar = imagen, editable and imagen is not None, 100
        if imagen is not None:
            self._centro = QPointF(imagen.width() / 2, imagen.height() / 2)
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.editable else Qt.CursorShape.ArrowCursor)
        self.update()

    def recorte(self) -> QRectF:
        """El cuadrado de la imagen que se ve, siempre dentro de ella."""
        assert self.imagen is not None
        ancho, alto = self.imagen.width(), self.imagen.height()
        lado = min(ancho, alto) * 100 / self._acercar
        x = min(max(self._centro.x() - lado / 2, 0), ancho - lado)
        y = min(max(self._centro.y() - lado / 2, 0), alto - lado)
        self._centro = QPointF(x + lado / 2, y + lado / 2)
        return QRectF(x, y, lado, lado)

    def acercar(self, porcentaje: int) -> None:
        self._acercar = min(max(porcentaje, 100), ACERCAR)
        self.update()

    def mover(self, dx: float, dy: float) -> None:
        """Arrastrar la foto esa cantidad de píxeles de pantalla."""
        if self.imagen is not None and self.editable:
            escala = self.recorte().width() / DIAMETRO
            self._centro -= QPointF(dx * escala, dy * escala)
            self.recorte()                          # la regresa si se salió
            self.update()

    def dibujar(self, p: QPainter, destino: QRectF) -> None:
        assert self.imagen is not None
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        recorte = self.recorte()
        # Se reduce por pasos suaves: de golpe, una foto grande sale con dientes.
        parte = self.imagen.copy(recorte.toAlignedRect().intersected(self.imagen.rect()))
        lado = max(1, round(destino.width() * p.device().devicePixelRatioF()))
        p.drawImage(destino, parte.scaled(lado, lado, Qt.AspectRatioMode.IgnoreAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))

    def paintEvent(self, evento: QPaintEvent) -> None:  # noqa: N802 (nombre de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        borde = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        circulo = QPainterPath()
        circulo.addEllipse(borde)
        p.fillPath(circulo, QColor(paleta.FONDO))
        if self.imagen is not None:
            p.save()
            p.setClipPath(circulo)
            self.dibujar(p, QRectF(self.rect()))
            p.restore()
        else:
            lado = 48
            p.drawPixmap(QPointF((DIAMETRO - lado) / 2, (DIAMETRO - lado) / 2),
                         pixmap_icono("user-plus", paleta.SUAVE, lado))
        p.setPen(QPen(QColor(paleta.MARINO if self.imagen is not None else paleta.BORDE), 3))
        p.drawEllipse(borde)
        p.end()

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if self.editable and evento.button() == Qt.MouseButton.LeftButton:
            self._desde = evento.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if self._desde is not None:
            paso = evento.position() - self._desde
            self._desde = evento.position()
            self.mover(paso.x(), paso.y())

    def mouseReleaseEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if self._desde is not None:
            self._desde = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, evento: QWheelEvent) -> None:  # noqa: N802
        if self.editable:
            self.acercado.emit(self._acercar + (15 if evento.angleDelta().y() > 0 else -15))
            evento.accept()

    def jpeg(self) -> bytes:
        cuadro = QImage(LADO, LADO, QImage.Format.Format_RGB32)
        cuadro.fill(QColor("white"))                # un PNG transparente queda sobre blanco
        p = QPainter(cuadro)
        self.dibujar(p, QRectF(cuadro.rect()))
        p.end()
        salida = QBuffer()
        salida.open(QIODevice.OpenModeFlag.WriteOnly)
        cuadro.save(salida, "JPEG", 85)             # type: ignore[call-overload]
        return bytes(salida.data().data())


class CampoFoto(QWidget):
    """El círculo con sus botones. `cambio`: si hay que guardar algo; `contenido()`: el JPEG o None sin foto."""

    def __init__(self, guardada: bytes | None = None) -> None:
        super().__init__()
        self.setFixedWidth(DIAMETRO + 20)
        self.marco = MarcoFoto()
        self.barra = QSlider(Qt.Orientation.Horizontal)
        self.barra.setRange(100, ACERCAR)
        self.barra.setToolTip("Acercar o alejar la foto")
        self.barra.setAccessibleName("Acercar la foto")
        self.barra.valueChanged.connect(self.marco.acercar)
        self.marco.acercado.connect(self.barra.setValue)
        self.elegir, self.quitar = boton("Elegir foto…"), boton("Quitar foto")
        self.elegir.clicked.connect(self._elegir)
        self.quitar.clicked.connect(self._quitar)
        self.nota = etiqueta("", "ayuda")
        self.nota.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(8)
        caja.addWidget(self.marco, 0, Qt.AlignmentFlag.AlignHCenter)
        for w in (self.barra, self.elegir, self.quitar, self.nota):
            caja.addWidget(w)
        self._permitida, self._porque = True, ""
        self.poner(guardada)

    def poner(self, guardada: bytes | None) -> None:
        """La que ya está guardada (o ninguna)."""
        imagen = QImage.fromData(guardada) if guardada else None
        self.marco.poner(imagen, False)
        self.cambio = False
        self._actualizar()

    def cargar(self, ruta: str) -> None:
        self.marco.poner(leer_imagen(ruta), True)
        self.barra.setValue(100)
        self.cambio = True
        self._actualizar()

    def permitir(self, si: bool, porque: str) -> None:
        self._permitida, self._porque = si, porque
        self._actualizar()

    def contenido(self) -> bytes | None:
        return self.marco.jpeg() if self.marco.imagen is not None else None

    def _actualizar(self) -> None:
        self.elegir.setEnabled(self._permitida)
        self.quitar.setVisible(self.marco.imagen is not None)
        self.barra.setVisible(self.marco.editable)
        self.nota.setText(self._porque if not self._permitida else
                          "Arrástrala para acomodarla." if self.marco.editable else "")
        self.nota.setVisible(bool(self.nota.text()))

    def _elegir(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Elige la foto del jugador", "", "Fotos (*.jpg *.jpeg *.png *.webp)")
        if ruta:
            try:
                self.cargar(ruta)
            except ErrorUsuario as e:
                error(self, str(e))

    def _quitar(self) -> None:
        self.marco.poner(None, False)
        self.cambio = True
        self._actualizar()
