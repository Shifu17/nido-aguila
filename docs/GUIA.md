# Guía rápida — Nido Águila

Para el personal del club. Cada sección es lo que se hace en el día a día. Dentro del programa, el botón **Ayuda de esta pantalla** (abajo en la barra lateral, o la tecla **F1**) explica paso a paso la pantalla en la que estás, con una imagen de la pantalla y números rojos que señalan dónde está cada cosa (un clic en la imagen la agranda).

El menú tiene tres grupos: **Día a día** (Inicio, Cobrar, Jugadores, Avisos por WhatsApp), **Administración** (Mensualidades, Uniformes, Utilería, Documentos, Reportes) y **Sistema** (Carga masiva, Respaldos y Ajustes; solo administradores). En las tablas, un clic en el encabezado ordena la lista; los botones que trabajan sobre un renglón se activan al elegirlo.

## 1. Instalar

1. Descarga **`NidoAguila-Setup-<versión>.exe`** de la [página de descargas](https://github.com/Shifu17/nido-aguila/releases/latest).
2. Ábrelo. Si Windows dice «Windows protegió su PC», pulsa **Más información → Ejecutar de todas formas** (el instalador no está firmado, pero es el del club).
3. Queda un acceso directo «Nido Águila» en el menú Inicio (y en el escritorio si lo marcaste).

No pide permisos de administrador. Los datos del club se guardan aparte (`%LOCALAPPDATA%\NidoAguila`): **desinstalar o actualizar el programa nunca los borra.**

## 2. La primera vez

- El programa pregunta **cómo se va a usar esta computadora**. Si el club tiene una sola, elige **«Esta es la computadora principal»**. Para una segunda computadora, ve a la sección 8.
- Luego pide crear la cuenta del **administrador**. Al crearla muestra un **código de recuperación**: anótalo en papel y guárdalo. Sirve para poner una contraseña nueva si se olvida.
- Si el club ya tenía datos en otra computadora, en esa misma pantalla pulsa **«¿Ya tenías datos? Restaurar un respaldo»** y elige el respaldo (en la USB: carpeta `NidoAguila respaldos`).
- En **Ajustes** el administrador captura los datos del club, el logo, las categorías, la mensualidad (en **Ajustes → Conceptos**; si algunos jugadores pagan otra cantidad, ahí mismo **Nueva mensualidad**, las que hagan falta, y se elige en los datos de cada jugador), el enlace del grupo de WhatsApp, el descuento por hermanos, los conceptos de cobro (inscripción, uniformes con su precio…) y los usuarios de quienes cobran.
- Para registrar a todos los jugadores de una vez: **Carga masiva**. Descarga la plantilla de Excel, llena un renglón por jugador con los datos de su tutor (también RFC, domicilio y ficha médica, opcionales), súbela y revisa antes de guardar. La columna «Grupo» trae la lista de los grupos configurados con su categoría (2015 · A). La ficha médica solo se carga si el tutor ya firmó el aviso de privacidad. Borra el archivo al terminar: lleva datos de salud de menores.
- En **Respaldos** (grupo Sistema) conecta la USB del club y pulsa **Elegir USB…**.

## 3. Cada mes

1. **Mensualidades → Generar cargos**, el **día 1**: genera las mensualidades del mes (el inicio avisa si faltan). Aplica solas las becas y el descuento por hermanos. A una mensualidad generada tarde no se le cobra el recargo de los días que ya pasaron.
2. **Avisos**: unos días antes del vencimiento, «Vence pronto»; después, «Ya venció». Cada familia tiene su mensaje listo; **Abrir WhatsApp** lo abre con el texto escrito y solo falta enviarlo.
   - **Grupo general**: un solo mensaje para todas las familias. El programa lo copia y abre el grupo; ahí se pega (Ctrl+V) y se envía.
   - **Cumpleaños**: quién cumple años estos días, para felicitarlo con un mensaje al tutor o en el grupo.

3. **Recargos**: se ponen solos. Del 1 al 5, la mensualidad normal; del 6 al 15, $50; del 16 a fin de mes, otros $50. Se cambian en **Ajustes → Recargos** y un administrador puede perdonar uno en Cobrar, con motivo.

## 4. Cobrar

1. **Cobrar** → escribe el nombre del tutor, de un hijo o el teléfono.
2. Marca lo que paga (puede ser de varios hijos y meses). Para un abono, cambia el importe.
3. Elige la forma de pago (en efectivo calcula el cambio) y pulsa **Cobrar**.
4. Se abre el recibo con dos copias en una hoja: **Imprimir** y corta por la mitad (arriba, el original para el club; abajo, la copia para el tutor).

Un recibo equivocado no se borra: un administrador lo **cancela con motivo** en Cobrar → Recibos y el folio queda marcado.

**Recibos en tickets (miniprinter).** En cada computadora que cobra, una sola vez:

1. Conecta y prende la impresora, e instala su controlador en Windows. Tiene que aparecer en «Impresoras y escáneres».
2. Un administrador entra a **Ajustes → Impresora**, marca **«Imprimir los recibos en una impresora de tickets»** y la elige. El papel normal es de 80 mm.
3. Pulsa **Imprimir prueba**: el marco debe salir completo y el papel cortarse solo. Si falta una orilla, cambia el ancho del papel.
4. Pulsa **Guardar impresora**.

Desde entonces, al cobrar, **Imprimir tickets** saca primero el original para el club y luego la copia para el tutor. La hoja carta y el PDF siguen ahí.

## 5. Al cerrar el día

**Reportes → Corte de caja**: el efectivo a entregar, lo cobrado por forma de pago y cada folio. Cada cajero ve el suyo. Se puede guardar en PDF o Excel.

## 6. Uniformes y utilería

- **Uniformes → Nuevo pedido**: jugador, prenda, talla y número. Se cobra en Cobrar como cualquier cargo, completo o en abonos; al entregarlo, **Entregar**. «Por talla» da la lista para el proveedor.
- **Utilería**: entradas, préstamos a entrenadores y devoluciones. El inicio avisa cuando algo queda por debajo del mínimo.

**Documentos**: qué papeles entregó cada jugador y cuáles le faltan; se puede guardar el escaneo si el tutor ya firmó el aviso de privacidad.

**Bajas y reingresos**: si el jugador debe algo, el programa lo avisa. La deuda no se borra: aparece en el inicio y se puede cobrar.

## 7. Respaldos

- El programa **se respalda solo** al abrirlo, cada hora si hubo cambios y al cerrarlo (se guardan uno por día de los últimos 30 días y los últimos 10 de cada hora).
- Si la **USB del club** está conectada, el respaldo se copia ahí también. Conéctala por lo menos una vez a la semana: el inicio avisa si pasan 7 días sin copiar.
- También queda **uno de cada mes**, que no se borra: en esta computadora y en la USB del club, carpeta `Respaldos por mes`. En la pantalla: **Ver → De cada mes**.
- Para guardar un respaldo en otra carpeta o en otra memoria: elígelo de la lista y **Guardar copia en…**.
- **Guarda la USB en un lugar seguro**: lleva datos personales y médicos de los jugadores.
- Para regresar a un respaldo: **Respaldos → Restaurar…** (antes guarda cómo estaban los datos, por si hay que deshacerlo).
- Para **empezar de cero** (desinstalar no borra los usuarios ni los datos): **Respaldos → Restablecer el sistema…**, escribe `BORRAR` y tu contraseña. El programa queda como recién instalado y pide crear el administrador. Antes guarda un respaldo; los respaldos y los documentos escaneados no se borran de la computadora.

## 8. Dos computadoras al mismo tiempo

Dos computadoras pueden cobrar y capturar a la vez con los mismos datos. Una es la **principal**: ahí se guardan los datos, los respaldos y la USB. La otra trabaja con los datos de la principal.

- Tienen que estar **en la misma red** (el mismo módem, por cable o wifi).
- La principal tiene que estar **prendida y con Nido Águila abierto** mientras la otra trabaja.

**Para conectarlas (una sola vez):**

1. En la **principal**, un administrador entra a **Ajustes → Computadoras** y marca **«Dejar que otra computadora del club trabaje con estos datos»**. Windows pregunta «¿Permitir cambios?»: pulsa **Sí** (puede pedir la contraseña de un administrador de la computadora).
2. Ahí mismo pulsa **Generar código**. Aparece un código como `K7QM-3XPA-WZ9D`, junto con el nombre y la dirección de la principal. El código sirve una sola vez y por 10 minutos.
3. En la **otra computadora**, instala el programa. Al abrirlo, elige **«Conectar a la computadora principal»** y escribe el nombre o la dirección de la principal, el código y un nombre para esta computadora (por ejemplo «Caja 2»).
4. Cada quien entra con su propio usuario y contraseña.

**Si la otra computadora ya se había abierto como principal**, no hace falta reinstalar: ahí entra a **Ajustes → Computadoras → Enlazar a otra principal…** y escribe la dirección y el código. Los datos que tenía no se borran, pero tampoco se juntan con los de la principal. Para regresarla: **Usar como principal…**, en la misma pestaña.

**Día a día:**

- Lo que se cobra en cualquiera de las dos sale con folios seguidos, en un solo corte de caja.
- Si las dos cajas atienden a la misma familia, la segunda en cobrar ve **«Lo que debe esta familia cambió…»**: no se cobra dos veces. Revisa lo que debe ahora y vuelve a cobrar.
- Si en la otra computadora aparece **«Sin conexión con la principal»** (en rojo, en la barra lateral), revisa que la principal esté prendida y con el programa abierto. Mientras tanto no se guarda nada.
- Los respaldos y la USB solo se manejan en la principal.
- Si una computadora ya no se va a usar, en la principal: **Ajustes → Computadoras**, elígela y pulsa **Desvincular…**.

## 9. Actualizaciones

El programa se actualiza solo, sin preguntar: **al abrirlo** busca si hay una versión nueva, la descarga, hace un respaldo, la instala y se vuelve a abrir solo, antes del inicio de sesión. Si hay prisa, **Entrar sin esperar** deja entrar de una vez y la instala al cerrar el programa. Sin internet, abre normal. También, en **Respaldos → Buscar actualizaciones** se instala en ese momento.

## 10. Si algo pasa

| Problema | Qué hacer |
| --- | --- |
| Olvidé mi contraseña (administrador) | En la entrada: **¿Olvidaste tu contraseña?** con tu código de recuperación |
| Olvidé mi contraseña (cajero) | Un administrador pone una nueva en **Ajustes → Usuarios** |
| Se descompuso la computadora | Instala el programa en otra, y en la primera pantalla **Restaurar un respaldo** desde la USB |
| Al abrir dice «El archivo de datos no es de este programa» | Es la base de la demo anterior. Desinstala la demo, y en `%LOCALAPPDATA%\NidoAguila` cámbiale el nombre a `club.db` (y a `club.db-wal` / `club.db-shm` si están) por `club-demo-vieja.db`. Al abrir, el programa empieza con datos nuevos |
| La otra computadora dice «No hay conexión con la computadora principal» al abrir | Revisa que la principal esté prendida y con Nido Águila abierto. Si reiniciaron el módem, la principal pudo cambiar de dirección: pulsa **Cambiar la dirección…** y escribe la que aparece en la principal, en **Ajustes → Computadoras** |
| El ticket no sale | Revisa que la impresora esté prendida, con papel y con la tapa bien cerrada. Si estaba apagada, los pendientes salen al prenderla. El cobro ya quedó guardado: se reimprime en **Cobrar → Recibos**, o usa **Imprimir en hoja…** |
| Se cobró algo mal | Un administrador cancela el recibo con motivo y se vuelve a cobrar bien |
| Un padre pide su aviso de privacidad | **Jugadores → Tutores y familias → Imprimir aviso de privacidad** (PDF para firmar) |
