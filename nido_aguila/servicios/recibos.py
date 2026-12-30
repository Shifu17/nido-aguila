"""HTML del recibo de pago. La hoja carta lleva dos recibos iguales: "Original — Tutor" y "Copia — Administración".

La pantalla acomoda cada copia en media hoja (ui/documentos.py); aquí solo se arma el contenido. Con miniprinter, cada
copia es un ticket (`html_ticket`, que dibuja ui/tickets.py).
"""
from __future__ import annotations

from collections.abc import Sequence
from html import escape
from pathlib import Path

from nido_aguila import paleta

from nido_aguila.servicios.ajustes import General
from nido_aguila.servicios.cobros import Recibo
from nido_aguila.servicios.dinero import con_letra, formato
from nido_aguila.servicios.jugadores import telefono_texto
from nido_aguila.servicios.tiempo import fecha_corta

COPIAS = ("Original — Tutor", "Copia — Administración")
MARINO, AMARILLO, GRIS, ROJO = paleta.MARINO, paleta.AMARILLO, paleta.SUAVE, paleta.ROJO
LADO_LOGO = 54


def _logos_html(logos: Sequence[Path]) -> tuple[str, int]:
    """Los logos que existan, uno junto al otro, y el ancho que ocupan."""
    hay = [x for x in logos if x.exists()]
    html = "&nbsp;".join(f'<img src="{x.resolve().as_uri()}" width="{LADO_LOGO}" height="{LADO_LOGO}">' for x in hay)
    return html, (LADO_LOGO + 8) * len(hay)


def html_recibo(club: General, r: Recibo, copia: str, logos: Sequence[Path] = ()) -> str:
    datos_club = " · ".join(escape(x) for x in (club.domicilio, f"Tel. {club.telefono}" if club.telefono else "")
                            if x)
    imagen, ancho_logos = _logos_html(logos)
    hora = r.fecha[11:16]
    filas = "".join(
        f"<tr><td>{escape(linea.jugador)} <span style='color:{GRIS}'>#{linea.numero}</span></td>"
        f"<td>{escape(linea.descripcion)}</td>"
        f"<td align='right'>{formato(linea.monto)}</td>"
        f"<td align='right' style='color:{GRIS if linea.saldo == 0 else ROJO}'>{formato(linea.saldo)}</td></tr>"
        for linea in r.lineas)
    referencia = f" · Ref. {escape(r.referencia)}" if r.referencia else ""
    cancelado = ""
    if r.cancelado:
        cancelado = (f"<p style='color:{ROJO}; font-size:11pt; font-weight:bold; margin:4px 0;'>RECIBO CANCELADO"
                     f" el {fecha_corta(r.fecha_cancelacion)} por {escape(r.cancelado_por or '')}: "
                     f"{escape(r.motivo_cancelacion or '')}</p>")
    saldo = (f"<span style='color:{ROJO}'>Queda pendiente de estos conceptos: {formato(r.saldo)}</span>"
             if r.saldo else "Estos conceptos quedan pagados.")
    return f"""
<html><body style="font-family: 'Segoe UI', Arial; font-size: 9pt; color: #1b2533;">
<table width="100%" cellspacing="0" cellpadding="0">
<tr>
<td width="{ancho_logos}" valign="middle">{imagen}</td>
<td valign="middle">
  <span style="font-size: 13pt; font-weight: bold; color: {MARINO};">{escape(club.club_nombre)}</span><br>
  <span style="color: {GRIS};">{datos_club}</span>
</td>
<td align="right" valign="top">
  <span style="font-size: 12pt; font-weight: bold; color: {MARINO};">RECIBO DE PAGO</span><br>
  <span style="font-size: 12pt; font-weight: bold; color: {MARINO}; background-color: {AMARILLO};">&nbsp;Folio {r.folio}&nbsp;</span><br>
  <span>{fecha_corta(r.fecha)} {hora}</span>
</td>
</tr>
</table>
<p style="margin: 6px 0 2px 0;"><span style="color: {GRIS};">{escape(copia)}</span></p>
{cancelado}
<p style="margin: 2px 0 6px 0;">Recibimos de <b>{escape(r.tutor)}</b>
<span style="color: {GRIS};">· Tel. {telefono_texto(r.telefono)}</span></p>
<table width="100%" cellspacing="0" cellpadding="3" style="border-collapse: collapse;">
<tr style="background-color: #eef1f6; color: {MARINO};">
<th align="left">Jugador</th><th align="left">Concepto</th><th align="right">Pagado</th>
<th align="right">Saldo</th></tr>
{filas}
<tr><td colspan="2" align="right" style="border-top: 1px solid #c9d0db;"><b>Total</b></td>
<td align="right" style="border-top: 1px solid #c9d0db;"><b>{formato(r.total)}</b></td>
<td style="border-top: 1px solid #c9d0db;"></td></tr>
</table>
<p style="margin: 4px 0 2px 0;">Son: <b>{con_letra(r.total)}</b></p>
<p style="margin: 2px 0;">Forma de pago: {r.metodo_texto}{referencia} · Cobró: {escape(r.cobro)}</p>
<p style="margin: 2px 0;">{saldo}</p>
<br>
<table width="100%" cellspacing="0" cellpadding="0"><tr>
<td width="55%"></td>
<td align="center" style="border-top: 1px solid #1b2533; color: {GRIS};">Firma y sello de recibido</td>
</tr></table>
</body></html>"""


def htmls_recibo(club: General, r: Recibo, logos: Sequence[Path] = ()) -> list[str]:
    """Las dos copias de la hoja carta."""
    return [html_recibo(club, r, copia, logos) for copia in COPIAS]


# --- Ticket para la miniprinter --------------------------------------------------------------
# Medidas en puntos de la impresora (8 por mm) y todo en negro: el papel térmico no tiene grises.

def letra_ticket(puntos: int) -> int:
    """Alto de la letra normal: un poco más chica en papel de 58 mm."""
    return 26 if puntos >= 500 else 22


def _raya() -> str:
    return ("<table width='100%' cellspacing='0' cellpadding='0' style='border-collapse: collapse;'><tr>"
            "<td style='border-top: 2px solid #000000; font-size: 8px;'>&nbsp;</td></tr></table>")


def _dos_lados(izquierda: str, derecha: str) -> str:
    return (f"<table width='100%' cellspacing='0' cellpadding='0'><tr><td>{izquierda}</td>"
            f"<td align='right' valign='bottom' style='white-space: nowrap;'>{derecha}</td></tr></table>")


def _encabezado_ticket(club: General, puntos: int, logos: Sequence[Path]) -> str:
    lado = puntos // 5
    imagenes = "&nbsp;&nbsp;".join(f'<img src="{x.resolve().as_uri()}" width="{lado}" height="{lado}">'
                                   for x in logos if x.exists())
    datos = "<br>".join(escape(x) for x in (club.domicilio, f"Tel. {club.telefono}" if club.telefono else "") if x)
    grande = letra_ticket(puntos) + 8
    return (f"<div align='center'>{imagenes}</div>" if imagenes else "") + (
        f"<div align='center' style='font-size: {grande}px; font-weight: bold;'>{escape(club.club_nombre)}</div>"
        + (f"<div align='center'>{datos}</div>" if datos else ""))


def html_ticket(club: General, r: Recibo, copia: str, puntos: int, logos: Sequence[Path] = ()) -> str:
    """El mismo recibo, en una tira angosta."""
    grande = letra_ticket(puntos) + 8
    cancelado = ""
    if r.cancelado:
        cancelado = (f"<div align='center' style='font-size: {grande}px; font-weight: bold;'>*** RECIBO CANCELADO ***</div>"
                     f"<div align='center'>El {fecha_corta(r.fecha_cancelacion)} por {escape(r.cancelado_por or '')}: "
                     f"{escape(r.motivo_cancelacion or '')}</div>" + _raya())
    renglones = "".join(
        f"<div><b>{escape(linea.jugador)}</b> #{linea.numero}</div>"
        + _dos_lados(escape(linea.descripcion), formato(linea.monto))
        + (_dos_lados("Queda debiendo", formato(linea.saldo)) if linea.saldo else "")
        for linea in r.lineas)
    referencia = f"<div>Referencia: {escape(r.referencia)}</div>" if r.referencia else ""
    saldo = (f"<b>Queda pendiente de estos conceptos: {formato(r.saldo)}</b>" if r.saldo
             else "Estos conceptos quedan pagados.")
    total = f"<span style='font-size: {grande}px; font-weight: bold;'>"
    return (f"<html><body style='color: #000000;'>{_encabezado_ticket(club, puntos, logos)}{_raya()}"
            f"<div align='center' style='font-size: {grande}px; font-weight: bold;'>RECIBO DE PAGO {r.folio}</div>"
            f"<div align='center'>{fecha_corta(r.fecha)} {r.fecha[11:16]}</div>"
            f"<div align='center'>{escape(copia)}</div>{_raya()}{cancelado}"
            f"<div>Recibimos de <b>{escape(r.tutor)}</b></div><div>Tel. {telefono_texto(r.telefono)}</div>{_raya()}"
            f"{renglones}{_raya()}"
            f"{_dos_lados(total + 'TOTAL</span>', total + formato(r.total) + '</span>')}"
            f"<div>Son: {con_letra(r.total)}</div>{_raya()}"
            f"<div>Forma de pago: {r.metodo_texto}</div>{referencia}<div>Cobró: {escape(r.cobro)}</div>"
            f"<div>{saldo}</div><div style='font-size: 80px;'>&nbsp;</div>{_raya()}"
            "<div align='center'>Firma y sello de recibido</div></body></html>")


def htmls_ticket(club: General, r: Recibo, puntos: int, copias: int, logos: Sequence[Path] = ()) -> list[str]:
    """Un ticket por copia: primero el del tutor y luego el del club."""
    return [html_ticket(club, r, copia, puntos, logos) for copia in COPIAS[:copias]]


def html_ticket_prueba(club: General, puntos: int, logos: Sequence[Path] = ()) -> str:
    """Un marco de orilla a orilla: si le falta un lado, el papel es de otro ancho."""
    return ("<html><body style='color: #000000;'><table width='100%' cellspacing='0' cellpadding='12' "
            "style='border-collapse: collapse;'><tr><td style='border: 3px solid #000000;'>"
            f"{_encabezado_ticket(club, puntos, logos)}<div align='center'><b>Prueba de impresión</b></div>"
            "<div align='center'>ÁÉÍÓÚ áéíóú Ññ ¿? $1,234.50</div></td></tr></table></body></html>")
