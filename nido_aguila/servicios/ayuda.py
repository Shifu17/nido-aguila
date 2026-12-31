"""Guía de ayuda del programa: un tema por pantalla, paso a paso (sin Qt: la muestra `ui/ayuda.py`).

Los nombres de botones y pestañas van entre «comillas» y deben ser los de la pantalla: al cambiar una
pantalla, revisa su tema. `test_ayuda.py` comprueba que cada sección del menú tenga su tema.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from nido_aguila.servicios.jugadores import normalizar


@dataclass(frozen=True)
class Figura:
    """Una captura de la pantalla (en `recursos/ayuda/`) con números que señalan cada paso.

    Las genera `herramientas/capturas_ayuda.py`, que dibuja el número de cada paso sobre lo que señala: al
    cambiar una pantalla o estos pasos, vuelve a generarlas."""
    archivo: str
    titulo: str
    pasos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Tema:
    clave: str        # la misma de la sección del menú, cuando es de una pantalla
    titulo: str
    html: str
    figuras: tuple[Figura, ...] = ()

    @property
    def texto(self) -> str:
        pasos = " ".join(f"{f.titulo} {' '.join(f.pasos)}" for f in self.figuras)
        return re.sub(r"<[^>]+>", " ", self.html) + " " + pasos


_SOLO_ADMIN = "<p><i>Solo para administradores.</i></p>"

TEMAS = [
    Tema("inicio", "Empezar: el trabajo de cada día", """
<p>El menú de la izquierda está en grupos: <b>Día a día</b> (lo que se usa a cada rato), <b>Administración</b>
y, para administradores, <b>Sistema</b> (carga masiva, respaldos y ajustes). En cualquier pantalla, <b>F1</b> o el
botón «Ayuda de esta pantalla» (abajo a la izquierda) abre el tema de esa pantalla.</p>
<p>En las listas, un clic en el título de una columna las ordena (otro clic, al revés).</p>
<h3>Lo de todos los días</h3>
<ol>
<li><b>Abre el programa</b> y revisa «Pendientes» en el Inicio: van del más urgente al menos (mensualidades por
generar, certificados, bajas que deben, respaldo a la USB, utilería baja, cumpleaños), cada uno con su botón.</li>
<li><b>Cobra</b> a quien llegue: botón amarillo «Cobrar» arriba del Inicio o en el menú.</li>
<li><b>Avisa</b> por WhatsApp a quien está por vencer o ya venció: botón «Avisos».</li>
<li>Al terminar, saca tu <b>corte de caja</b> en «Reportes».</li>
</ol>
<h3>Lo de cada mes</h3>
<ol>
<li>El día 1, en «Mensualidades», pestaña «Generar cargos», presiona «Generar».
Hasta generarlas no aparecen en los adeudos ni se pueden cobrar.</li>
<li>Unos días antes del vencimiento, manda los recordatorios en «Avisos».</li>
<li>Después del vencimiento, los recargos se ponen solos (tema «Recargos por pago tardío»).</li>
</ol>
<h3>Qué dice el Inicio</h3>
<ul>
<li>Cada cifra abre su detalle con un clic («Ver detalle»).</li>
<li><b>Cobrado hoy / del mes</b>: solo recibos vigentes (los cancelados no cuentan).</li>
<li><b>Por cobrar del mes</b>: lo que vence este mes y todavía se debe. Si faltan mensualidades por generar, lo
dice en naranja: esas todavía no cuentan.</li>
<li><b>Vencido</b>: lo que ya pasó de su fecha, de cualquier mes.</li>
<li><b>Adeudos</b>: elige «Vencidos» o «Próximos a vencer», una familia y presiona «Cobrar» o «WhatsApp». Doble
clic también abre el cobro.</li>
</ul>
"""),
    Tema("cobro", "Cobrar", """
<p>La pantalla va en tres pasos.</p>
<h3>1. ¿Quién paga?</h3>
<p>Escribe el nombre del tutor, de un hijo o el teléfono, y elígelo. También puedes elegirlo de la lista de
familias que deben (doble clic). Se cobra por <b>familia</b>: aparecen juntos los adeudos de todos sus hijos,
también de los que se dieron de baja.</p>
<h3>2. ¿Qué paga?</h3>
<ul>
<li>Marca la casilla de cada concepto que va a pagar, o usa «Marcar todo» o «Solo lo vencido».</li>
<li><b>Abono:</b> si paga solo una parte, cambia el importe en la columna «A pagar».</li>
<li><b>Entrega una cantidad cerrada</b> (por ejemplo $1,000): escríbela en «Entrega» y presiona «Repartir». Se
aplica primero a lo más antiguo.</li>
<li>En rojo está lo que ya venció.</li>
</ul>
<h3>3. ¿Cómo paga?</h3>
<ol>
<li>Elige efectivo, transferencia o depósito. En efectivo, escribe cuánto recibiste y te dice el <b>cambio</b>. En los
otros, anota la referencia.</li>
<li>Presiona el botón amarillo «Cobrar». El programa pide confirmar.</li>
<li>Se abre el recibo con dos copias en una hoja: «Imprimir…» y corta a la mitad. La de arriba es el
original del club; la de abajo, la copia del tutor. Con impresora de tickets: «Imprimir tickets», y salen cortados,
primero el original y luego la copia del tutor.</li>
</ol>
<h3>Me equivoqué al cobrar</h3>
<p>Un recibo no se borra. En la pestaña «Recibos» un administrador lo elige, presiona «Cancelar recibo» y escribe el
motivo. Lo que se había pagado vuelve a quedar pendiente y se cobra otra vez bien.</p>
<h3>Reimprimir un recibo</h3>
<p>Pestaña «Recibos»: búscalo por folio, tutor o jugador y presiona «Ver / reimprimir».</p>
"""),
    Tema("recargos", "Recargos por pago tardío", """
<h3>La regla</h3>
<ul>
<li><b>Del 1 al 5:</b> la mensualidad normal.</li>
<li><b>Del 6 al 15:</b> $50 de recargo.</li>
<li><b>Del 16 a fin de mes:</b> otros $50 (en total, $100).</li>
</ul>
<p>Los días y las cantidades se cambian en «Ajustes», pestaña «Recargos».</p>
<h3>Cómo funciona</h3>
<ul>
<li>El programa <b>los pone solo</b> al abrirse y al entrar a Cobrar. No hay que hacer nada.</li>
<li>El recargo aparece como un renglón aparte, junto a la mensualidad, y también sale en el aviso de WhatsApp.</li>
<li>Cuenta la <b>fecha del recibo</b>: quien pagó completo el día 5 no tiene recargo aunque el programa se abra el 8.</li>
<li>Un <b>abono no lo quita</b>: si todavía debe una parte de la mensualidad, hay recargo.</li>
<li>Una mensualidad tiene como máximo dos recargos; no siguen creciendo en los meses siguientes.</li>
<li>Con beca del 100% no hay recargo. Tampoco si la mensualidad se generó después de ese día.</li>
</ul>
<h3>Perdonar un recargo</h3>
<p>Un administrador: en «Cobrar», elige a la familia, haz clic en el renglón del recargo, presiona «Perdonar
recargo» y escribe el motivo. Queda cancelado y no se vuelve a poner.</p>
"""),
    Tema("avisos", "Avisos por WhatsApp", """
<p>La pestaña «Cobranza» avisa familia por familia; «Grupo general», a todas con un solo mensaje; «Cumpleaños» es para
felicitar.</p>
<h3>1. ¿A quién avisar?</h3>
<ul>
<li>«Vence pronto»: recordatorio amable a quien todavía está a tiempo.</li>
<li>«Ya venció»: aviso de adeudo, con los recargos incluidos.</li>
</ul>
<p>El número en cada botón dice cuántas familias faltan por avisar. Con «Ocultar a los ya avisados» se ven solo
las que faltan.</p>
<h3>2. Revisa el mensaje y envíalo</h3>
<ol>
<li>Elige una familia: a la derecha aparece su mensaje ya escrito. Puedes cambiarlo.</li>
<li>Presiona «Abrir WhatsApp». Se abre con el mensaje listo: <b>ahí presiona enviar</b>. El programa no puede
enviarlo solo.</li>
<li>La familia queda marcada como avisada y se pasa sola a la siguiente.</li>
</ol>
<p>Si WhatsApp no abre, usa «Copiar mensaje» y pégalo en el chat.</p>
<h3>Lo que ya se envió</h3>
<p>Pestaña «Cobranza enviada»: fecha, familia, mensaje y quién lo envió.</p>
<h3>Aviso para todos: el grupo general</h3>
<ol>
<li>Una sola vez, un administrador pega el enlace del grupo en «Ajustes», pestaña «General», «Grupo de WhatsApp». El enlace
sale en WhatsApp: abre el grupo, toca su nombre y elige «Invitar mediante enlace».</li>
<li>En la pestaña «Grupo general», escribe el mensaje y presiona «Copiar y abrir el grupo».</li>
<li>En el grupo, pégalo (<b>Ctrl+V</b>) y envíalo. WhatsApp no deja que el programa lo escriba solo.</li>
</ol>
<p>Lo leen todas las familias: no escribas ahí adeudos ni datos de alguien. «Usar otra vez» repite un mensaje anterior.</p>
<h3>Cumpleaños</h3>
<p>Pestaña «Cumpleaños»: quién cumple años estos días (también sale en el Inicio). Elige al jugador y si la felicitación va
«Al tutor» o «Al grupo general». La del grupo no dice la edad, y solo se puede si el tutor firmó el aviso de privacidad.</p>
<h3>Cambiar el texto de siempre</h3>
<p>Pestaña «Plantillas» (solo administradores). Lo que va entre llaves, como {tutor} o {total}, se cambia solo por el
dato de cada familia. {recargos} explica la regla de recargos.</p>
"""),
    Tema("jugadores", "Jugadores y tutores", """
<h3>Inscribir</h3>
<ol>
<li>«Inscribir jugador». Elige al tutor o presiona «Nuevo tutor…».</li>
<li>Escribe nombre, fecha de nacimiento y <b>CURP</b>. La CURP es opcional, pero si se escribe debe tener 18
caracteres, coincidir con la fecha de nacimiento y no estar repetida.</li>
<li>La categoría se asigna sola por el año de nacimiento; las que son a mano (Femenil) se eligen. Si la categoría
tiene <b>grupos</b>, elige el suyo.</li>
<li>Si paga otra mensualidad, elígela en «Mensualidad» (solo un administrador).</li>
<li><b>Foto</b> (opcional): «Elegir foto…», arrástrala dentro del círculo y acércala con la barra. El tutor debe haber
firmado el aviso de privacidad. Se cambia o se quita con «Editar».</li>
<li>Para varios hermanos usa «Guardar e inscribir a otro hermano».</li>
</ol>
<h3>Buscar</h3>
<p>Por nombre, número, tutor, teléfono o CURP; también por categoría y grupo.</p>
<h3>Dar de baja</h3>
<p>Elige al jugador y presiona «Dar de baja». Si <b>debe algo, el programa lo avisa</b> con el detalle antes de
guardar. La baja no borra la deuda: se sigue pudiendo cobrar y aparece en el Inicio.</p>
<h3>Reingreso</h3>
<p>Filtra por «Bajas» (ahí se ve cuánto debe cada uno), elige al jugador y presiona «Reingreso». Si dejó un adeudo, el
programa lo avisa. Conserva su número y su historial.</p>
<h3>Ficha médica</h3>
<p>Se captura al inscribir, a la derecha, o después con el botón «Ficha médica». Solo administradores, y solo si el tutor ya firmó el aviso de privacidad. Cada consulta queda registrada.</p>
<h3>Tutores y familias</h3>
<p>Ahí se corrigen teléfonos, RFC y domicilio (los dos opcionales), se registra la firma del aviso de privacidad y se imprime para firmarlo.</p>
"""),
    Tema("carga", "Carga masiva desde Excel", _SOLO_ADMIN + """
<p>Para registrar a muchos jugadores y a sus tutores de una vez, por ejemplo al empezar a usar el programa.</p>
<h3>1. La plantilla</h3>
<ol>
<li>Antes, revisa en «Ajustes» que estén las categorías y los grupos.</li>
<li>Presiona «Descargar plantilla…» y ábrela en Excel. Escribe un renglón por jugador, sin cambiar los títulos.</li>
<li>Es obligatorio: nombre y fecha de nacimiento del jugador, nombre y teléfono del tutor.</li>
<li><b>Hermanos:</b> un renglón para cada uno, con el mismo nombre y teléfono del tutor. Quedan en la misma familia.</li>
<li>Opcional: RFC y domicilio del tutor, y la <b>ficha médica</b> del jugador. La ficha solo se carga si el renglón trae la
fecha en que el tutor firmó el aviso de privacidad.</li>
<li>En «Grupo» sale la lista de los grupos del club con su categoría (2015 · A); al elegirlo no hace falta llenar la
categoría. Si agregas grupos en «Ajustes», descarga otra vez la plantilla.</li>
<li>Si dejas vacía la categoría, se asigna por año de nacimiento; si dejas vacío el número, toma el siguiente.</li>
</ol>
<h3>2. Revisar</h3>
<p>Guarda y cierra el Excel. Con «Elegir archivo…» se revisa cada renglón <b>sin guardar nada</b>: verde está listo,
naranja conviene revisarlo, gris ya estaba registrado y rojo tiene un problema.</p>
<h3>3. Cargar</h3>
<p>El botón amarillo registra a los que están listos. Corrige los rojos en el mismo archivo y súbelo otra vez: los que ya
quedaron no se repiten ni se cambian.</p>
<p>No carga adeudos: lo pagado antes se captura en «Mensualidades», pestaña «Saldos iniciales». El archivo lleva datos de
salud de menores: bórralo al terminar.</p>
"""),
    Tema("documentos", "Documentos de los jugadores", """
<p>Dice qué papeles entregó cada jugador (acta, CURP, comprobante de domicilio, INE del tutor, fotografía) y cuáles
faltan.</p>
<ol>
<li>Elige al jugador en la lista. Con «Solo a los que les falta algo» se ven los incompletos.</li>
<li>A la derecha, elige el documento y presiona «Marcar entregado» si solo recibiste el papel, o «Adjuntar archivo…»
si lo tienes escaneado (PDF, JPG o PNG de hasta 10 MB). Para guardar el escaneo, el tutor debe haber firmado el
aviso de privacidad.</li>
<li>«Abrir archivo» muestra el escaneo. Queda registrado quién lo consultó.</li>
<li>Si te equivocaste, «Marcar como faltante».</li>
</ol>
<p>El programa guarda su propia copia del archivo y también la lleva a la USB de respaldos. Qué documentos se piden se
cambia en «Ajustes», pestaña «Documentos».</p>
"""),
    Tema("cargos", "Mensualidades, cargos y becas", """
<h3>Generar las mensualidades del mes</h3>
<ol>
<li>Pestaña «Generar cargos»: elige el mes y revisa la lista. Ya trae becas y descuento por hermanos.</li>
<li>Presiona «Generar». Se puede repetir: solo crea las que faltan (por ejemplo, de un jugador nuevo).</li>
</ol>
<p>Genéralas el <b>día 1</b>: a una mensualidad que se genera tarde no se le cobra el recargo de los días que ya
pasaron.</p>
<h3>Jugadores que pagan otra mensualidad</h3>
<ol>
<li>En «Ajustes», pestaña «Conceptos», «Nueva mensualidad»: escribe su nombre y cuánto es. Puedes agregar las que necesites.</li>
<li>En «Jugadores», elige al jugador, «Editar», y en «Mensualidad» escoge la suya. También se puede al inscribirlo.</li>
</ol>
<p>Lo hace un administrador. Vale para lo que se genere después: lo ya generado no cambia. Si es solo un descuento por
unos meses, usa una beca.</p>
<h3>Estado de cuenta</h3>
<p>Todo lo de una familia: qué se le cobró, qué pagó y qué debe. «Agregar cargo» es para torneos, viajes o una
inscripción. Un administrador puede usar «Cancelar cargo», siempre con motivo.</p>
<h3>Descuentos</h3>
<p>Con varios hermanos activos, paga completo el mayor y los demás tienen descuento. Si alguien tiene
beca y descuento por hermanos, se aplica solo el mayor.</p>
<h3>Becas y saldos iniciales</h3>
<p>Solo administradores. «Becas»: porcentaje, motivo y meses. «Saldos iniciales»: lo que cada jugador ya había pagado
antes de usar el programa; se captura una sola vez.</p>
"""),
    Tema("uniformes", "Uniformes", """
<ol>
<li>«Nuevo pedido»: jugador, prenda, talla y número. Se crea su cargo y se cobra en «Cobrar», completo o en
abonos.</li>
<li>Pestaña «Por talla»: la lista para mandarle al proveedor.</li>
<li>Cuando se lo lleve, elige el pedido y presiona «Entregar». Si todavía debe, el programa lo avisa.</li>
</ol>
<p>Las prendas y sus precios se cambian en «Ajustes», pestaña «Conceptos».</p>
"""),
    Tema("utileria", "Utilería", """
<ul>
<li>Cada artículo tiene su existencia y un <b>mínimo</b>: si baja de ahí, el Inicio avisa.</li>
<li>Registra lo que entra, lo que se presta a los entrenadores y lo que devuelven. Si regresan menos piezas, las que
faltan se dan de baja.</li>
<li>Las altas de artículos, las bajas y los ajustes por conteo son de administradores.</li>
</ul>
"""),
    Tema("reportes", "Reportes y corte de caja", """
<ul>
<li><b>Corte de caja:</b> el efectivo que debes entregar, lo cobrado por forma de pago y cada folio. Un cajero ve solo
el suyo.</li>
<li><b>Ingresos, morosos, becas y altas y bajas:</b> solo administradores. Los recargos salen en Ingresos con su propio
renglón.</li>
<li>Se guardan en Excel o en PDF.</li>
</ul>
"""),
    Tema("ajustes", "Ajustes", _SOLO_ADMIN + """
<ul>
<li>«General»: datos del club, enlace del grupo de WhatsApp, día de vencimiento, días de aviso y logos.</li>
<li>«Categorías»: qué años de nacimiento van en cada una.</li>
<li>«Grupos»: una categoría puede tener varios (2015 A, 2015 B), cada uno con su entrenador y horario.</li>
<li>«Recargos»: días y cantidades por pago tardío, y desde qué mes se cobran.</li>
<li>«Hermanos»: el descuento según cuántos hijos activos tiene el tutor.</li>
<li>«Conceptos»: la <b>mensualidad</b> (cambiarla no altera lo ya generado), inscripción, uniformes, torneos y sus precios.
Si algunos pagan otra cantidad: «Nueva mensualidad». Si un concepto quedó con el tipo equivocado, se corrige con «Editar».</li>
<li>«Documentos»: los papeles que se le piden a cada jugador.</li>
<li>«Usuarios»: una cuenta por persona. El recibo y el corte dicen quién cobró.</li>
<li>«Computadoras»: para cobrar y capturar en otra computadora del club al mismo tiempo. En esta (la principal)
marca «Dejar que otra computadora del club trabaje con estos datos» y presiona «Generar código». En la otra, al
abrir Nido Águila por primera vez, elige «Conectar a la computadora principal» y escribe el nombre o la dirección que
aparece aquí y el código. La principal tiene que estar prendida y con el programa abierto mientras la otra trabaja.
Si una computadora ya no se usa, elígela y presiona «Desvincular…». Si la otra ya se había abierto como principal,
entra ahí a esta misma pestaña y presiona «Enlazar a otra principal…». Para regresarla: «Usar como principal…».</li>
<li>«Impresora»: para que los recibos salgan en una miniprinter de tickets. Instálala primero en Windows; aquí marca la
casilla, elígela, presiona «Imprimir prueba» y luego «Guardar impresora». Se hace en cada computadora que cobra.</li>
</ul>
<p>Casi nada se borra: se desactiva, para no perder el historial.</p>
"""),
    Tema("respaldos", "Respaldos y actualizaciones", """
<ul>
<li>Cada cobro y cada cambio se guarda en el momento. Además, el programa se respalda solo al abrir, cada hora (si hubo
cambios) y al cerrar.</li>
<li>Conecta la <b>USB del club</b> por lo menos una vez a la semana: la copia se hace sola. Guárdala en un lugar
seguro, porque lleva datos de menores.</li>
<li>También queda guardado <b>uno de cada mes</b>, que no se borra: en «Ver», elige «De cada mes». Se guardan en esta
computadora y en la USB del club, en la carpeta «Respaldos por mes».</li>
<li>Para llevarte un respaldo a otra carpeta o a otra memoria, elígelo de la lista y presiona «Guardar copia en…».</li>
<li>Para regresar a un respaldo, un administrador entra a «Respaldos» (en el grupo «Sistema» del menú) y presiona «Restaurar…».</li>
<li>Al abrir, el programa busca si hay una versión nueva, la instala y se vuelve a abrir solo. Si llevas prisa,
presiona «Entrar sin esperar»: se instala al cerrar el programa.</li>
<li>Desinstalar el programa no borra los usuarios ni los datos. Para empezar de cero, un administrador presiona
«Restablecer el sistema…», escribe BORRAR y su contraseña. El programa queda como recién instalado. Antes se guarda un
respaldo, por si hay que regresar.</li>
</ul>
"""),
    Tema("problemas", "Si algo pasa", """
<h3>El ticket no sale</h3>
<p>Revisa que la impresora de tickets esté prendida, con papel (la luz «PAPER OUT» apagada) y con la tapa bien cerrada.
Si estaba apagada, los tickets pendientes salen al prenderla: no los mandes otra vez. El cobro ya quedó guardado; se
reimprime en «Cobrar», pestaña «Recibos». Mientras tanto, usa «Imprimir en hoja…».</p>
<h3>Una familia no aparece al cobrar</h3>
<p>Revisa que esté registrada en «Jugadores», pestaña «Tutores y familias». Si aparece pero dice «Sin adeudos», quizá
falta generar la mensualidad del mes.</p>
<h3>Le salió un recargo a alguien que sí pagó a tiempo</h3>
<p>El recibo tiene fecha posterior, por ejemplo una transferencia que se registró después. Un administrador lo quita con
«Perdonar recargo», en «Cobrar».</p>
<h3>Cobré de más o a otra familia</h3>
<p>Un administrador cancela el recibo en «Cobrar», pestaña «Recibos», y se cobra de nuevo.</p>
<h3>Olvidé mi contraseña</h3>
<p>Cajeros: un administrador pone una nueva en «Ajustes», pestaña «Usuarios». Administradores: en la entrada,
«¿Olvidaste tu contraseña?» con el código de recuperación.</p>
<h3>La otra computadora dice «Sin conexión con la principal»</h3>
<p>Revisa que la computadora principal esté prendida y con Nido Águila abierto, y que las dos estén conectadas al mismo
módem. Mientras no haya conexión no se guarda nada. Si reiniciaron el módem, la principal pudo cambiar de dirección:
en la otra computadora usa «Cambiar la dirección…» y escribe la que aparece en la principal, en «Ajustes», pestaña
«Computadoras».</p>
<h3>No encuentro algo</h3>
<p>Usa la caja «Buscar» del menú (Ctrl+B): nombre, número, teléfono, CURP o folio.</p>
"""),
]


def tema(clave: str) -> Tema:
    """El tema de esa sección (el primero si no hay uno propio)."""
    return next((t for t in TEMAS if t.clave == clave), TEMAS[0])


def buscar(texto: str) -> list[Tema]:
    """Temas que contienen todas las palabras, sin importar acentos; primero los que las llevan en el título."""
    palabras = normalizar(texto).split()
    hallados = [t for t in TEMAS if all(p in normalizar(f"{t.titulo} {t.texto}") for p in palabras)]
    return sorted(hallados, key=lambda t: not all(p in normalizar(t.titulo) for p in palabras))


# --- Capturas de cada pantalla, con los pasos numerados ----------------------------------------------------------

FIGURAS: dict[str, tuple[Figura, ...]] = {
    "inicio": (Figura("inicio.png", "Así se ve el Inicio", (
        "El menú, en grupos: «Día a día», «Administración» y, para administradores, «Sistema».",
        "Pendientes, del más urgente al menos, cada uno con su botón para resolverlo.",
        "Las cifras del día y del mes. «Ver detalle» abre cada una.",
        "Lo de todos los días sin buscar en el menú: inscribir, avisar y cobrar.",
        "La ayuda de la pantalla en la que estás (también con F1).")),),
    "cobro": (
        Figura("cobro_1.png", "Paso 1: elige a la familia", (
            "Escribe el nombre del tutor, el de uno de sus hijos o el teléfono.",
            "Elige a la familia en la lista (doble clic también sirve).",
            "Presiona «Cobrar a esta familia».")),
        Figura("cobro_2.png", "Paso 2: marca lo que paga y cobra", (
            "Marca lo que se va a pagar. En «A pagar» puedes escribir menos para dejar un abono.",
            "Elige la forma de pago. En efectivo escribe lo que te dan y el programa calcula el cambio.",
            "Presiona el botón amarillo «Cobrar»: se guarda y sale el recibo para imprimir.")),
    ),
    "recargos": (Figura("recargos.png", "Ajustes, pestaña «Recargos» (solo administradores)", (
        "Marca la casilla para que el programa ponga los recargos solo.",
        "Desde qué día va cada recargo, cuánto es y desde qué mensualidad empieza. Abajo se lee cómo quedaría.",
        "Presiona «Guardar recargos».")),),
    "avisos": (Figura("avisos.png", "Avisos de cobranza", (
        "Elige a quién avisar: a los que «Vence pronto» o a los que «Ya venció».",
        "Elige a la familia en la lista.",
        "Revisa el mensaje. Puedes cambiarlo antes de mandarlo.",
        "«Abrir WhatsApp» abre el chat con el mensaje listo: tú presionas enviar.")),),
    "jugadores": (Figura("jugadores.png", "La lista de jugadores", (
        "Busca por nombre, número de jugador, tutor o teléfono.",
        "«Inscribir jugador» para dar de alta a uno nuevo.",
        "Elige un jugador para editarlo o ver sus documentos, su historial o su ficha médica.",
        "«Dar de baja» o «Reingreso», siempre con su motivo.")),),
    "carga": (Figura("carga.png", "Carga masiva", (
        "«Descargar plantilla…»: el Excel para llenar, un renglón por jugador.",
        "«Elegir archivo…»: la plantilla ya llena. Primero se revisa, sin guardar nada.",
        "La revisión: los renglones con problema dicen qué corregir en el Excel.",
        "«Cargar jugadores» guarda a los que no tienen problemas.")),),
    "documentos": (Figura("documentos.png", "Documentos de los jugadores", (
        "Busca al jugador. «Solo a los que les falta algo» deja solo a quien debe papeles.",
        "Elige al jugador en la lista.",
        "Sus documentos: elige uno y presiona «Marcar entregado» o «Adjuntar archivo…» para guardar el escaneo.")),),
    "cargos": (Figura("cargos.png", "Mensualidades, pestaña «Generar cargos»", (
        "Elige el mes.",
        "Revisa a quién se le va a generar y con qué descuento o beca.",
        "Presiona el botón amarillo: se crean las mensualidades de todos de una vez.")),),
    "uniformes": (Figura("uniformes.png", "Pedidos de uniforme", (
        "«Nuevo pedido»: jugador, prenda y talla. Se crea su cargo para cobrarlo.",
        "Los pedidos, con lo pagado y si ya se entregaron.",
        "Elige un pedido y presiona «Entregar» cuando se lo des.",
        "Pestaña «Por talla»: lo que hay que pedirle al proveedor.")),),
    "utileria": (Figura("utileria.png", "Utilería", (
        "Lo que tiene el club y cuánto hay de cada cosa.",
        "«Entrada» cuando llega material; «Prestar» cuando alguien se lo lleva.",
        "Pestaña «Préstamos»: lo prestado y su devolución.")),),
    "reportes": (Figura("reportes.png", "Reportes", (
        "Elige el reporte. El corte de caja lo puede sacar cualquiera.",
        "Elige las fechas.",
        "Presiona «Ver reporte».",
        "Guárdalo en Excel o en PDF para imprimirlo o mandarlo.")),),
    "ajustes": (
        Figura("ajustes.png", "Ajustes", (
            "Una pestaña por tema: datos del club, categorías, recargos, conceptos, usuarios…",
            "Después de cambiar algo, «Guardar cambios».")),
        Figura("computadoras.png", "Pestaña «Computadoras»: otra computadora al mismo tiempo", (
            "Si esta computadora es la principal o está enlazada. Aquí se cambia, cuando quieras.",
            "En la principal: marca la casilla para que otra computadora trabaje con estos datos.",
            "El nombre y la dirección que se escriben en la otra computadora.",
            "«Generar código» y escríbelo en la otra computadora. Sirve una vez y por 10 minutos.",
            "Las computadoras conectadas. Si una ya no se usa: elígela y «Desvincular…».")),
        Figura("impresora.png", "Pestaña «Impresora»: recibos en tickets", (
            "Marca la casilla para que los recibos de esta computadora salgan en la miniprinter.",
            "Elige la impresora, el ancho de su papel y cuántas copias salen.",
            "Presiona «Imprimir prueba». El marco debe salir completo y el papel cortarse solo.",
            "Si salió bien, presiona «Guardar impresora».")),
    ),
    "respaldos": (Figura("respaldos.png", "Respaldos", (
        "Los respaldos: se hacen solos al abrir, cada hora y al cerrar el programa.",
        "«Respaldar ahora» antes de hacer algo delicado.",
        "«Elegir USB…»: la USB del club. Cada vez que la conectes se copian solos.",
        "«Restaurar…»: regresa los datos a como estaban en el respaldo elegido.",
        "«Ver»: los recientes o el de cada mes.",
        "«Guardar copia en…»: lleva el respaldo elegido a otra carpeta o a una memoria.",
        "«Restablecer el sistema…»: borra todo y deja el programa como recién instalado.")),),
}

TEMAS = [Tema(t.clave, t.titulo, t.html, FIGURAS.get(t.clave, ())) for t in TEMAS]
