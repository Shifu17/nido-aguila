# Plan — Sistema de Gestión Club Nido Águila (versión nueva, desde cero)

Basado en la cotización del 24 de noviembre de 2026: 12 partes, **$4,500 MXN**, entrega en **3 semanas**, pagos 40% / 30% / 30%.
La demo anterior quedó guardada en la etiqueta de git `demo-final` (se puede consultar con `git show demo-final:app/db.py`).

## Decisiones tomadas

| Tema | Decisión |
| --- | --- |
| Tecnología | Python 3.12 + PySide6 (Qt Widgets) + SQLite local |
| Repositorio | **Público**: [`Shifu17/nido-aguila`](https://github.com/Shifu17/nido-aguila) (se llamaba `nido-aguila-demo`; renombrado el 9 dic 2026). Los instaladores y las actualizaciones salen de sus Releases; el actualizador consulta el repo por su número (1472405512) y acepta descargas con los dos nombres |
| Alcance | Las 12 partes ($4,500) |
| Usuarios | Usuario y contraseña con roles **Administrador** y **Cajero**. El recibo y el corte muestran quién cobró |
| Vencimiento | Día fijo de cada mes, configurable en Ajustes. Recordatorio X días antes (configurable) |
| Abonos | Sí. Un cargo puede pagarse en partes y el recibo muestra el saldo pendiente |
| Descuento por hermanos | Tabla configurable por número de hermanos activos (2 → X%, 3 → Y%, 4+ → Z%…). Se aplica **del 2.º hijo en adelante**; paga completo el **mayor de edad** (hasta el 23 dic 2026, el de cuota más alta) |
| Mensualidad | **Una sola para todo el club** (cambio del 23 dic 2026; antes, una cuota por categoría). Se cambia en Ajustes → Conceptos |
| Becas | Porcentaje por jugador (50%, 100%…), con motivo y vigencia |
| Beca + hermanos | Se aplica **solo el descuento mayor**, nunca se suman |
| Recibo | Hoja carta con **dos recibos iguales**: "Original — Administración" y "Copia — Tutor" (cambio del 30 dic 2026; antes el original era del tutor). El PDF es igual |
| Conceptos de cobro | Mensualidad, inscripción anual, uniforme y cargos extra, y otros conceptos configurables (torneos, viajes…) |
| Ficha médica | Básica (tipo de sangre, alergias, padecimientos, medicamentos, seguro/servicio médico, notas) + **certificado médico** con fecha de vencimiento y aviso. Solo la ven los administradores |
| Parte 11 | El club no lleva Excel: se cambia por **captura de saldos iniciales** (qué meses de 2026 ya pagó cada jugador). Mismo precio |
| Respaldo | Diario automático en carpeta local (se guardan 30), cada hora si hubo cambios (se guardan 10; desde el 30 dic 2026) + copia a USB cuando está conectada; aviso si lleva varios días sin USB |
| Actualizaciones | Se actualiza **solo, sin preguntar** (cambio del 8 dic 2026; antes preguntaba): al abrir, antes del inicio de sesión, revisa GitHub Releases, descarga con barra de avance, respalda, instala y se reabre (cambio del 23 dic 2026; antes, al cerrar). Con «Entrar sin esperar» se instala al cerrar. Desde Ajustes se puede instalar en el momento |

**Supuestos (se pueden cambiar):** número de jugador automático y editable; el respaldo y el aviso de privacidad se generan en PDF; la credencial con QR, la asistencia y el resto de opcionales quedan fuera.

## Paso 0 — Preparar la PC

En esta computadora **no están instalados** Python, `gh` ni Inno Setup.

1. Instalar **Python 3.12** (python.org, marcando "Add to PATH").
2. Instalar **GitHub CLI** (`winget install GitHub.cli`) y hacer `gh auth login`.
3. Instalar **Inno Setup 6** (para el instalador de la parte 12).
4. Configurar git: `git config --global user.name` y `user.email`.
5. ~~Crear repos nuevos~~: se usa el repo de la demo (decisión del 2 dic 2026).
6. Pedir al club (cotización, condiciones): categorías, cuotas, día de vencimiento, tabla de descuentos por hermanos, conceptos y precios, y logo. Si llegan tarde, la entrega se recorre.

## Arquitectura

```
nido_aguila/
  main.py                 arranque, login, revisión de actualizaciones
  datos/
    conexion.py           SQLite, PRAGMA foreign_keys, transacciones
    migraciones.py        lista ordenada de migraciones (versión en PRAGMA user_version)
  servicios/              toda la lógica, sin Qt (se prueba con pytest)
    usuarios.py           contraseñas con hashlib.scrypt, roles, bitácora
    jugadores.py          tutores, hijos, categorías por año, bajas/reingresos, ficha médica
    cargos.py             genera mensualidades, aplica becas y descuento por hermanos
    cobros.py             cobro con abonos, folio consecutivo, cancelación
    reportes.py           ingresos, morosos, becados, altas/bajas, corte de caja
    uniformes.py, inventario.py, avisos.py, respaldo.py, actualizador.py
  ui/                     pantallas PySide6 (solo llaman a servicios)
  recibos/                HTML del recibo doble → impresión y PDF
  recursos/               logo, íconos, aviso de privacidad
tests/                    pytest: servicios + pruebas de interfaz sin ventana
instalador/               NidoAguila.spec (PyInstaller) + nido_aguila.iss (Inno Setup)
```

Reglas de diseño (cambios respecto a la demo):

- **Dinero en centavos (INTEGER)**, nunca `REAL`, para que el corte cuadre al centavo.
- **Cargos y pagos separados**: `cargos` (lo que se debe: mensualidad de un mes, inscripción, uniforme…) y `pagos` + `aplicaciones` (cuánto de cada pago se aplicó a cada cargo). Así funcionan los abonos, el saldo pendiente, los morosos y el dashboard.
- El descuento se guarda **en el cargo** al generarlo (monto original, % aplicado y motivo), para que cambiar la tabla no altere lo ya cobrado.
- **Folio** `0001/26` consecutivo por año, asignado dentro de una transacción `BEGIN IMMEDIATE`, único, nunca se borra. Cancelar solo lo marca con motivo, usuario y fecha.
- **Migraciones versionadas** desde el inicio: las actualizaciones desde GitHub no pueden romper la base del club.
- Datos en `%LOCALAPPDATA%\NidoAguila` (la variable `NIDO_CARPETA` cambia la ruta para pruebas, como en la demo).
- **PyInstaller en modo carpeta** (`onedir`) + Inno Setup: abre más rápido y lo marcan menos los antivirus que un solo `.exe`.
- **Bitácora** de acciones sensibles: cancelaciones, cambios de cuotas, consultas de la ficha médica.

## Etapas

El trabajo va por etapas: cada una se entrega completa (con pruebas y capturas revisadas) antes de empezar la siguiente.

| Etapa | Partes | Qué incluye | Estado |
| --- | --- | --- | :-: |
| 1. Base y Ajustes | 1 | Esquema de la base con candados, migraciones, usuarios con contraseña (administrador y cajero), Ajustes: datos del club, logo, vencimiento, categorías y cuotas, descuento por hermanos, conceptos | ✅ |
| 2. Jugadores y tutores | 2 | Tutor con varios hijos, teléfonos y contacto de emergencia, número automático, categoría por año, bajas y reingresos con historial, ficha médica y certificado con alerta (solo administradores), aviso de privacidad en PDF y registro de la firma | ✅ |
| 3. Cargos y saldos iniciales | 3 y 11 | Genera mensualidades e inscripción con becas y descuento por hermanos (gana el mayor), cargos de otros conceptos, **captura de saldos iniciales** de 2026 | ✅ |
| 4. Cobro y recibos | 3 y 4 | Cobro por tutor con los adeudos de todos sus hijos, abonos, método de pago, folio `0001/26`, cancelación con motivo, recibo doble en hoja carta, PDF y reimpresión | ✅ |
| 5. Buscador e inicio | 5 y 6 | Buscador global (nombre, número, teléfono, folio) y dashboard: cobrado vs pendiente, avance por categoría, vencimientos, adeudos y certificados por vencer. **Revisión con el club → cobro del 30%** | ✅ (falta la revisión) |
| 6. Avisos por WhatsApp | 7 | Recordatorio antes del vencimiento y aviso de adeudo (abre `wa.me` con el mensaje listo), plantillas editables | ✅ |
| 7. Uniformes e inventario | 8 y 9 | Pedidos de uniforme con talla, abonos y entrega; utilería con existencias, préstamos y alerta de mínimos | ✅ |
| 8. Reportes | 10 | Ingresos, morosos, becados, altas y bajas y corte de caja por usuario, en Excel y PDF | ✅ |
| 9. Entrega | 12 | Respaldo diario a carpeta y USB, instalador (Inno Setup), actualizaciones desde GitHub, instalación en la PC del club y capacitación. **Cobro del 30% final** | 🔨 (falta instalar en el club y capacitar) |
| 10. Mejoras del club | — | CURP, grupos, recargos por pago tardío, documentos, bajas con adeudo, Cobrar y Avisos más claros, ayuda en pantalla | ✅ (versión 1.1.0) |
| 11. Dos computadoras | — | Una PC principal guarda los datos y la segunda trabaja con ellos por la red del club; las dos cobran y capturan a la vez. Ver «Etapa 11» | 🔨 Partes 1 a 4 hechas; falta instalación y prueba en dos PC reales |

Si el club decide cortar después de la etapa 6, lo hecho ya funciona solo: padrón, cobranza con recibos, inicio y avisos.

## Avance

- **Paso 0 (2 dic 2026):** instalados Python 3.12.10, GitHub CLI e Inno Setup 6; `.venv` con PySide6 6.12, openpyxl, pytest y PyInstaller. Pendiente: `gh auth login` (para publicar Releases).
- **Etapa 1 — Base y Ajustes (2 y 3 dic 2026):** esquema completo de la base (migración 1) con candados (triggers) para que pagos, cargos y aplicaciones no se borren ni se editen; migraciones con transacción; dinero en centavos y porcentajes en centésimas. Usuarios con contraseña (scrypt), roles administrador y cajero, primer administrador al abrir por primera vez, login, cerrar sesión y cambiar contraseña; siempre queda al menos un administrador activo. Ajustes (solo administradores): nombre, domicilio y teléfono del club, día de vencimiento, días de aviso, logo, categorías y cuotas (sin años encimados), tabla de descuento por hermanos ("N o más") y conceptos de cobro. Todo cambio queda en la bitácora.
- **Etapa 2 — Jugadores y tutores (4 dic 2026):** migración 2 (segundo teléfono del tutor). Tutores con dos teléfonos (se guardan los 10 dígitos aunque se escriban con espacios o +52), correo, contacto de emergencia y aviso de privacidad firmado; aviso si el teléfono ya es de otro tutor. Inscripción con número automático (editable, no se repite) y categoría según el año de nacimiento o elegida a mano (Femenil); botón para inscribir al siguiente hermano sin cerrar; fecha de alta anterior para quienes ya estaban en el club; no deja registrar dos veces al mismo niño. Bajas con motivo, reingresos (recalcula la categoría de la temporada) e historial. Búsqueda sin acentos por nombre, número, tutor o teléfono. Ficha médica y certificado (solo administradores, cada consulta en bitácora, bloqueada sin aviso firmado) con alerta de vencido / por vencer en la lista. Aviso de privacidad en PDF tamaño carta con los datos del club y los hijos, listo para firmar. El programa abre maximizado. 238 pruebas pasan y Pyright sin errores.
- **Etapa 3 — Cargos y saldos iniciales (4 dic 2026):** migración 3 (un cargo ya no se puede modificar en la base; la cancelación guarda quién y cuándo). Generación de mensualidades por mes e inscripciones por año con vista previa: solo crea los que faltan, desde el mes de alta, con el vencimiento configurado. Descuento por hermanos (paga completo el de cuota más alta; empate, el mayor) y becas por porcentaje con vigencia en meses: se aplica solo el mayor y queda guardado en el cargo. Cargos extra (uniforme, torneos, inscripción a mano), estado de cuenta por tutor con saldo y estado (pagado, pendiente, con abono, vencido, cancelado), cancelación con motivo solo para administradores (no si ya tiene recibo). Saldos iniciales: por jugador, cada mes del año como pagado, abonado, debido o no cobrado, con resumen antes de guardar. 285 pruebas pasan y Pyright sin errores.
- **Etapa 4 — Cobro y recibos (4 dic 2026):** nueva sección «Cobrar» en el menú. Se elige al tutor y aparecen los adeudos de todos sus hijos (también de los dados de baja), del más antiguo al más nuevo; se marca lo que se paga y, para un abono, se cambia el importe o se reparte lo que entrega el tutor. Forma de pago (efectivo con cálculo de cambio, transferencia o depósito con referencia). Folio `0001/26` consecutivo por año, asignado dentro de la transacción; nunca se reutiliza. Recibo en hoja carta con dos copias iguales (original para el tutor y copia para el club), cantidad con letra, quién cobró y el saldo que queda de cada concepto; si no cabe, se reduce para que quepa en media hoja. Vista previa, impresión y PDF. Recibos: búsqueda por folio, tutor o jugador y por fechas, total cobrado, reimpresión (queda en la bitácora) y cancelación con motivo solo para administradores: los cargos vuelven a deberse y el folio queda marcado. 317 pruebas pasan y Pyright sin errores.
- **Etapa 5 — Buscador e inicio (4 dic 2026):** caja «Buscar» en la barra lateral (Ctrl+B o Ctrl+F) que encuentra jugadores (también dados de baja), tutores y recibos por nombre sin acentos, número de jugador, teléfono o folio (`12`, `0012`, `12/26`); desde el resultado se va a cobrar a la familia, a su estado de cuenta, a la lista de jugadores o al recibo. Inicio: cobrado hoy y en el mes (solo recibos vigentes), lo que falta cobrar de lo que vence en el mes con su avance, lo vencido y cuántas familias, jugadores activos; aviso cuando faltan mensualidades del mes por generar; mensualidades del mes por categoría con barra de avance; adeudos vencidos y lo que vence en los próximos días (los días de aviso de Ajustes) por familia, con botón para cobrar; certificados médicos vencidos o por vencer (solo administradores). 331 pruebas pasan y Pyright sin errores. Pendiente: la revisión con el club.
- **Etapa 6 — Avisos por WhatsApp (4 dic 2026):** migración 4 (tabla `avisos`). Nueva sección «Avisos» en el menú. Por enviar: recordatorio de lo que vence en los próximos días (los de Ajustes, se pueden cambiar) y aviso de lo que ya venció, por familia, con total, vencimiento y cuándo se le avisó por última vez. El mensaje se arma con la plantilla (un renglón por concepto con su saldo y el total), se puede cambiar antes de enviarlo y «Abrir WhatsApp» abre `wa.me` con el texto escrito al número del tutor (se envía a mano: WhatsApp no deja mandar mensajes automáticos sin un servicio de pago); también se puede copiar. Cada aviso abierto queda anotado y la lista pasa sola a la siguiente familia; se puede ocultar a los ya avisados (recordatorio: de ese vencimiento; adeudo: en los últimos 7 días). Enviados: historial por fechas con el mensaje y quién lo envió. Plantillas: recordatorio y adeudo editables (solo administradores) con variables ({tutor}, {nombre}, {club}, {hijos}, {detalle}, {total}, {vence}, {telefono_club}) y vista previa con una familia de ejemplo. En el inicio, botón «WhatsApp» en adeudos vencidos y próximos vencimientos. La fila elegida de las tablas ya no muestra la raya azul de Windows 11. 356 pruebas pasan y Pyright sin errores.
- **Etapa 7 — Uniformes e inventario (4 dic 2026):** migración 5 (pedidos de uniforme, artículos, préstamos y movimientos de utilería, con candados para que los movimientos no se borren ni se editen y una entrega o devolución no se deshaga). Uniformes: las prendas son los conceptos de tipo Uniforme de Ajustes, con su precio; cada pedido (jugador, prenda, talla, piezas, número en la playera y notas) crea su cargo, que se cobra en Cobrar completo o en abonos, y al registrarlo ofrece cobrarlo de una vez. Lista por estado (por entregar, entregados, cancelados) con lo que debe cada uno; entrega con aviso si todavía debe; cancelación solo para administradores y si no tiene pagos (cancela su cargo). «Por talla»: piezas por entregar por prenda y talla, cuántas ya están pagadas, y la lista lista para copiar y mandarle al proveedor. Los uniformes ya no se agregan como cargo suelto. Utilería: artículos con mínimo y notas, existencia por movimientos (entrada, baja, ajuste por conteo), préstamos a entrenadores o categorías con fecha de devolución y aviso si ya debió devolverse, devolución incompleta (lo que falta se da de baja) e historial por artículo. Cualquier usuario registra entradas, préstamos y devoluciones; altas, bajas y ajustes, solo administradores. Aviso en Utilería y en el inicio cuando un artículo queda por debajo del mínimo. 395 pruebas pasan y Pyright sin errores.
- **Recuperar contraseña (4 dic 2026, pedido aparte):** migración 6. Cada usuario puede tener un código de recuperación (16 letras y números, guardado con scrypt como la contraseña). El primer administrador lo recibe al crear su cuenta; un administrador que no tiene recibe uno al entrar; se renueva desde «Código de recuperación» en la barra lateral. En el login, «¿Olvidaste tu contraseña?» pide usuario, código y contraseña nueva; el código sirve una vez y al usarlo se muestra otro. Los cajeros los sigue recuperando un administrador (Ajustes → Usuarios). Las contraseñas no se pueden consultar: solo se guarda su huella.
- **Etapa 8 — Reportes (4 dic 2026):** nueva sección «Reportes» en el menú (sin cambios en la base). Ingresos por fechas: total, por concepto, por forma de pago, por día y cada recibo (los cancelados aparecen con $0.00). Morosos a una fecha: por familia (lo que debe, desde cuándo y días de atraso, el que más debe primero) y cada cargo vencido. Becas y descuentos de un mes: becas vigentes y las mensualidades con descuento (beca o hermanos) con cuota, descuento y lo que se paga. Altas y bajas por fechas: cada movimiento con motivo y quién lo registró, y conteo por categoría. Corte de caja del día: efectivo a entregar, por forma de pago y por quién cobró, y cada folio con sus conceptos (también los cancelados, con motivo). Los administradores ven todos y el corte de cualquier usuario o de todos; un cajero solo ve su propio corte. Cada reporte se guarda en Excel (una hoja por tabla, con números, fechas y porcentajes de verdad para sumar y filtrar) o en PDF carta con el logo (horizontal si la tabla es ancha), en la carpeta de datos del club, subcarpeta `reportes`. El programa ya incluye openpyxl. 419 pruebas pasan y Pyright sin errores.
- **Etapa 9 — Entrega (4 dic 2026), parte de programa:** versión 1.0.0. Respaldos (`servicios/respaldo.py`): copia completa con la API de respaldo de SQLite revisada con `integrity_check` antes de darle nombre; automático al abrir (si no hay del día) y al cerrar (queda uno por día, 30 días), manual, antes de restaurar y antes de actualizar el esquema (10 de cada uno). USB: un administrador marca la USB del club en Ajustes → Respaldos (archivo con un identificador, para no copiar datos a una USB cualquiera); cada respaldo se copia ahí si está conectada y cada 2 minutos se revisa si la conectaron; el inicio avisa a los administradores si no hay USB o si pasan 7 días sin copiar. Restaurar desde la lista o desde un archivo (primero respalda lo actual y luego pide volver a iniciar sesión), también en la primera pantalla de una instalación nueva para pasar los datos a otra PC; rechaza archivos dañados, ajenos o de una versión más nueva y actualiza los viejos. Actualizaciones (`servicios/actualizador.py`): al abrir el programa instalado se consulta en segundo plano el último Release de GitHub; si hay versión nueva pregunta, respalda, descarga el instalador solo del repositorio del club, revisa su SHA-256 y lo ejecuta en silencio; el programa se cierra, se actualiza y se vuelve a abrir. Instalador (Inno Setup, `instalador/nido_aguila.iss`, PyInstaller en carpeta): por usuario y sin permisos de administrador, español, accesos directos, espera a que el programa se cierre antes de reemplazarlo, y ni actualizar ni desinstalar tocan los datos. Probado en esta PC con datos de prueba: instalar, actualizar con el programa abierto (se reabre solo) y desinstalar. `herramientas/construir.py` arma el instalador y su huella; `herramientas/publicar.py` lo sube a Releases. Guía rápida para la capacitación en `docs/GUIA.md`. 461 pruebas pasan y Pyright sin errores. La 1.0.0 ya está publicada en Releases (5 dic 2026). Pendiente: instalar en la PC del club con sus datos, capacitación y revisión legal del aviso de privacidad.

- **8 dic 2026:** el programa no abría porque `club.db` era de la demo anterior (misma carpeta, sin versión de esquema): se apartó como `club-demo-vieja.db` y ahora el programa la reconoce y explica qué hacer, sin tocarla. Logos en el aviso de privacidad. `herramientas/datos_prueba.py` crea 10 jugadores de ejemplo en `%LOCALAPPDATA%\NidoAguila-pruebas`. **Actualización sola**: descarga en segundo plano y se instala al cerrar el programa sin reabrirlo (`/ABRIR=no` en el instalador); si quedó descargada sin instalar, se instala al abrir y se reabre (una sola vez por instalador, para no ciclarse). La 1.0.0 todavía pregunta una vez; desde la versión que traiga este cambio ya no. 475 pruebas pasan y Pyright sin errores.

- **Etapa 10 — Mejoras pedidas por el club (23 dic 2026):** migración 7. Menú en dos grupos (día a día y administración); Cobrar en tres pasos (quién, qué y cómo paga) con la lista de familias que deben; Avisos en dos pasos con cuántas familias faltan. Ayuda en cada pantalla (botón o F1) con buscador. CURP del jugador: opcional, validada contra la fecha de nacimiento y sin repetir. Varios grupos por categoría, con entrenador y horario. Recargos automáticos por pago tardío (del 6 al 15, $50; del 16 a fin de mes, otros $50), desde la mensualidad del mes siguiente a la actualización; cada recargo es un cargo aparte que un administrador puede perdonar con motivo. El vencimiento pasa al día 5 si era posterior. Documentos de cada jugador, con escaneo (exige el aviso de privacidad firmado) y copia a la USB. Aviso del adeudo al dar de baja y al reingresar, y en el inicio las bajas que deben. Publicada como versión 1.1.0. 521 pruebas pasan y Pyright sin errores.

- **Carga masiva (23 dic 2026, pedido aparte):** sección nueva «Carga masiva» (solo administradores). Plantilla de Excel con un renglón por jugador y los datos de su tutor; los hermanos se juntan por nombre y teléfono del tutor. Se revisa renglón por renglón sin guardar nada, con las mismas reglas de la inscripción normal, y se cargan los que están bien, con respaldo previo. Subir el archivo otra vez no repite a nadie. Sin cambios en la base. Publicada como versión 1.2.0. 532 pruebas pasan y Pyright sin errores.

- **Versión 1.2.1 (23 dic 2026, pedido aparte):** la actualización se busca, descarga e instala al abrir, antes del inicio de sesión (ventana «Buscando actualizaciones…» con avance). «Entrar sin esperar», o si no hay respuesta en 10 segundos, deja entrar y se instala al cerrar.

- **Mejoras pedidas por el club (23 dic 2026, versión 1.3.0):** migración 8. Mensualidad única (toma la que ya se cobraba si era igual en todas las categorías; si no, pide escribirla). RFC y domicilio del tutor en su registro y en la plantilla de Excel. Ficha médica al inscribir y en la plantilla, solo con el aviso de privacidad firmado. Avisos al grupo general de WhatsApp (copia el texto y abre el grupo) y cumpleaños, al tutor o al grupo, con aviso en el Inicio. El aviso de privacidad menciona los datos y usos nuevos.

- **Rediseño de la interfaz (29 dic 2026, versión 1.4.0):** sin cambios en la base ni en la lógica de cobros y recibos. Menú en tres grupos (Día a día, Administración y Sistema, este último solo para administradores) con iconos Lucide; «Respaldos» pasa a su propia sección en Sistema. Una sola ayuda (F1) en la barra lateral, que abre el tema de la pantalla abierta. Inicio: acciones rápidas, pendientes ordenados por urgencia, indicadores que abren su detalle, un solo panel de adeudos (Vencidos | Próximos a vencer), avance por categoría y certificados (también los que no tienen certificado). En todas las tablas: se ordenan al clic en el encabezado, montos a la derecha, estado como etiqueta con color y texto, mensaje útil cuando están vacías, botones que se activan solo al elegir un renglón y columnas que no se cortan a 1366×768. «Pendiente» se llama «Por vencer» en pantallas, reportes y Excel. Plurales correctos en todos los textos. Reglas de diseño en `.claude/skills/ui-nido-aguila/SKILL.md`. Probado con 0, 1 y 200 jugadores ficticios (`datos_prueba.py --cantidad`). 590 pruebas pasan y Pyright sin errores.

- **Restablecer el sistema (29 dic 2026, versión 1.6.0, pedido aparte):** desinstalar no borra los datos, así que «Respaldos» tiene «Restablecer el sistema…» (solo administradores, en la principal): pide escribir BORRAR y la contraseña, guarda un respaldo y deja la base como recién instalada. Los respaldos y escaneos se conservan. Sin cambios en el esquema. Incluye la ayuda con capturas.

- **Recibos en miniprinter (29 dic 2026, versión 1.7.0, pedido aparte):** el club tiene una miniprinter térmica marca SICAR. «Ajustes» → «Impresora» (en cada computadora): elegirla, papel de 80 o 58 mm, una o dos copias y prueba. El recibo sale en tickets, con corte; la hoja carta y el PDF siguen. Se manda como imagen con comandos ESC/POS por la cola de Windows. Sin cambios en la base. Saul la probó y salió bien. Falta configurarla en la PC del club.

## Etapa 11 — Dos computadoras al mismo tiempo (planeada el 23 dic 2026; partes 1 a 4 hechas el 29 dic 2026)

Saul pidió empezarla el 29 dic 2026. Respuestas a las «Decisiones pendientes»: la principal basta con el programa abierto (sin servicio de Windows); si las dos PC están en la misma red y si la segunda ya tiene datos, todavía no se sabe (la prueba de concepto supone la misma red local).

**Objetivo:** dos PC en la misma red cobran y capturan a la vez, con una sola base, folios sin repetir y las mismas reglas de dinero.

**Decisión:** la PC principal guarda `club.db` y atiende a la segunda por la red; la segunda nunca abre el archivo. Descartado: `club.db` en carpeta compartida, Drive, OneDrive o Dropbox (WAL no funciona por red y se pueden perder cobros o dañar la base); nube (depende de internet y saca datos de menores a un tercero), salvo que las PC estén en lugares distintos.

### Cómo se haría

- **Punto de partida:** las pantallas no tienen SQL; llaman a unas 120 funciones de `servicios` pasándoles `con`. En la segunda PC, `con` sería una `ConexionRemota`: la función se ejecuta en la principal y regresa el resultado. Las pantallas casi no cambian y las reglas siguen en un solo lugar.
- **Servidor** dentro del programa de la principal, en otro hilo y con su propia conexión SQLite. Cada llamada usa su `transaccion()`; `BEGIN IMMEDIATE` pone en fila los cobros de las dos PC.
- **Lista cerrada de funciones** que se pueden llamar. Datos en JSON con tipos conocidos (nunca `pickle`); `ErrorUsuario` y `ErrorPermiso` llegan con su mismo mensaje.
- **Sesión:** la segunda PC recibe un token al entrar y el servidor arma la `Sesion` con él; nunca acepta el usuario ni el rol que mande la otra PC. Las consultas que hoy solo se ocultan en pantalla se revisan también en el servidor.
- **Conexión cifrada (TLS)** y emparejamiento: la principal muestra un código, se escribe una vez en la segunda y se guarda la huella del certificado. Un administrador puede desvincularla. Solo red local, sin abrir puertos del módem.
- **Cobros sin duplicar:** cada operación lleva un identificador único. Si se corta la red antes de la respuesta y se reintenta, el servidor devuelve el resultado anterior y no cobra otra vez.
- **Archivos:** documentos de jugadores y logos viajan por la conexión. PDF, impresión, escáner, Excel y WhatsApp se quedan en la PC que los usa.
- **Respaldos, USB y restaurar:** solo en la principal. Restaurar desconecta a la segunda y le pide volver a entrar.
- **Fecha y hora:** siempre las de la principal, para vencimientos, recargos y folios.
- **Versiones:** las dos deben ser iguales. Si no, la segunda no entra y explica cuál hay que actualizar. La principal es la única que migra la base.
- **Sin conexión:** la segunda avisa y no deja guardar; no trabaja con una copia propia. Las llamadas llevan límite de tiempo para no congelar la pantalla.

### Partes de la etapa

1. **Prueba de concepto:** `ConexionRemota` con login, lista de jugadores y un cobro, entre dos PC reales. Si no convence, se replantea aquí.
2. **Servidor completo:** todas las funciones, sesiones, permisos, cifrado, identificador de operación y archivos.
3. **Pantallas:** al instalar, «Esta es la PC principal» o «Conectar a la PC principal»; en Ajustes, código, PC conectada y desvincular; aviso de conexión perdida.
4. **Datos que cambian en la otra PC:** recargar al entrar a cada pantalla y avisar si un adeudo ya lo cobró la otra caja.
5. **Instalación y entrega:** permiso del Firewall de Windows (pide administrador; el instalador actual no lo usa), actualización de las dos PC, guía, ayuda y capacitación.

### Avance

- **Parte 1 — Prueba de concepto (29 dic 2026):** paquete `nido_aguila/red/`. `@remota` marca las 123 funciones de servicios que la segunda PC puede pedir (lista cerrada; fuera: respaldos, USB, carga masiva, bitácora y lo que copia archivos). El servidor (`red/servidor.py`, dentro del programa de la principal) las ejecuta en un solo hilo con su propia conexión; la sesión sale del token, nunca de lo que mande la otra PC; cada operación lleva identificador y un reintento recibe la misma respuesta; las dos PC deben tener la misma versión. Datos en JSON con tipos conocidos (`red/codec.py`, sin pickle). En la segunda PC `con` es una `ConexionRemota` (`red/cliente.py`): una conexión SQLite vacía que avisa si alguien intenta usarla como base. Los logos viajan y se guardan en una copia local; PDF, recibos y reportes se guardan en la PC que los hace. En la segunda PC no aparecen Respaldos ni Carga masiva. Para probar: en la principal `NIDO_SERVIDOR=1` (o `127.0.0.1` para no abrir la red) y en la segunda `NIDO_PRINCIPAL=<ip>`. Probado: dos procesos con 150 cobros cada uno dejan 300 folios seguidos y el total cuadra; cuatro cajas que cobran el mismo adeudo a la vez: cobra una y las otras reciben «debe $0.00»; un cajero que manda una sesión de administrador recibe «solo administradores»; el programa real como principal y otro proceso que cobra desde la pantalla Cobrar (folio, cajera y bitácora correctos, recibo con logos). 605 pruebas pasan y Pyright sin errores. **Falta probarlo en dos PC reales.**
- **Parte 2 — Servidor completo (29 dic 2026):** Saul aprobó agregar `cryptography` (solo para crear el certificado de la principal) y la migración 9 (tablas `equipos` y `operaciones_remotas`; ninguna tabla existente cambia).
  - **Cifrado y emparejamiento** (`red/seguridad.py`): la principal crea una vez su certificado (EC P-256, 20 años) en `<datos>/red/`. La conexión es TLS 1.2+ y la segunda PC no confía en autoridades: compara la huella SHA-256 que guardó al emparejarse (`<datos>/red/vinculo.json`). Para emparejar, un administrador genera en la principal un código de 12 caracteres (10 minutos, 5 intentos, un solo uso); el código no viaja: las dos partes prueban que lo conocen con HMAC sobre la huella del certificado que ven, así que nadie puede emparejarse «en medio». Cada PC recibe un secreto (en la base solo su SHA-256); un administrador puede desvincularla (`equipos.desvincular`) y desde ese momento no obtiene nada.
  - **Sesiones:** el token se arma en cada petición con los datos actuales del usuario (si lo desactivan, deja de servir), vence tras 8 horas sin uso y se cierra al salir. Equivocarse de contraseña no bloquea ni hace esperar (el bloqueo de 10 minutos tras cinco intentos se quitó el 30 dic 2026 a petición de Saul).
  - **Cobros sin duplicar aunque se reinicie la principal:** la respuesta de cada operación que cambió algo se guarda en `operaciones_remotas` en la misma transacción que el cambio (se borran a los 30 días). Excepción: la carga masiva hace un respaldo antes y no puede ir dentro de una transacción; repetirla no duplica nada.
  - **Fecha y hora de la principal:** cada respuesta trae su hora y la segunda PC ajusta `tiempo.hoy()`/`ahora()` (diferencias de 2 s o más).
  - **Archivos:** documentos escaneados (subir y abrir; en la segunda PC se abren desde una carpeta temporal que se vacía al abrir y cerrar el programa), logo nuevo y carga masiva funcionan desde la segunda PC; la principal vuelve a revisar tipo y tamaño de lo que llega. Respaldos y USB siguen solo en la principal.
  - **Actualización:** la segunda PC también se actualiza sola al abrir (sin respaldo propio: no tiene base).
  - **Permisos:** revisadas las 128 funciones de la lista: todo lo que la pantalla limita a administradores (ficha médica, reportes, ajustes, usuarios, carga) también lo revisa el servicio, así que vale igual llamando directo al servidor.
  - **Probado:** 617 pruebas pasan (27 de red) y Pyright sin errores. Además, el servidor con los datos de prueba y otro proceso como segunda PC: se emparejó con el código, la cajera entró y cobró desde la pantalla Cobrar (folio 0008/26, $600, bitácora con la PC emparejada) y al salir la sesión dejó de servir.
- **Parte 3 — Pantallas (29 dic 2026, `ui/red.py`):**
  - **Al abrir por primera vez** (sin datos ni vínculo): «Esta es la computadora principal» o «Conectar a la computadora principal» (dirección o nombre de la principal, código y nombre de esta PC). Ya no hacen falta `NIDO_SERVIDOR`/`NIDO_PRINCIPAL` (siguen para pruebas).
  - **Ajustes → Computadoras** en la principal: casilla «Dejar que otra computadora del club trabaje con estos datos» (se recuerda en `ajustes`, clave `atender_otra_pc`; enciende o apaga el servidor, `red/atender.py`), nombre, direcciones y huella de esta PC, «Generar código» (se ve grande, con la hora en que vence; al usarse aparece la PC en la lista) y la lista de computadoras con «Desvincular…». En la segunda PC: a qué principal está conectada, «Cambiar la dirección…» (misma huella: no pide código) y «Desconectar esta computadora…».
  - **Si al abrir no contesta la principal:** «Reintentar», «Cambiar la dirección…» (por si el módem le dio otra), «Volver a emparejar…» o «Salir». Si la desvincularon, pide emparejar otra vez.
  - **Con el programa abierto:** cada 15 s se revisa en otro hilo si la principal contesta; si no, aparece «Sin conexión con la principal» en rojo en la barra lateral y las llamadas no se reintentan en vano. Si la principal ya no reconoce la sesión (se reinició, venció, restauraron un respaldo o la desvincularon), la pantalla avisa y regresa a la entrada.
  - **Restaurar un respaldo** en la principal cierra las sesiones de la segunda PC.
  - La entrada de la segunda PC muestra el nombre del club y los logos sin sesión (`ajustes.nombre_club`, `ajustes.logo_archivo`); nada más se puede pedir sin entrar.
  - Ayuda de Ajustes con la pestaña nueva. Capturas revisadas a 1366×768. 624 pruebas pasan y Pyright sin errores.
- **Parte 4 — Datos que cambian en la otra computadora (29 dic 2026):** las pantallas ya volvían a leer sus datos al entrar a ellas (`showEvent`); se agregaron las listas de Ajustes (categorías, grupos, documentos, conceptos y usuarios; no los formularios, para no perder lo escrito) y el Inicio se pone al día solo cada 2 minutos mientras está a la vista. En Cobrar, antes de pedir confirmación se vuelve a leer lo que debe la familia: si cambió (la otra caja cobró, abonó o se generó un cargo), avisa «Lo que debe esta familia cambió mientras lo revisabas… No se cobró nada», actualiza la lista y no cobra; si cambia entre la confirmación y el cobro, la principal lo rechaza (nunca se paga de más) y sale el mismo aviso. Sin cambios en `cobros`. 627 pruebas pasan, incluida la de la segunda PC que intenta cobrar lo que ya cobró la principal.
- **Las dos computadoras al día (30 dic 2026):** antes una pantalla abierta no se enteraba de lo que guardaba la otra PC hasta volver a entrar en ella (el Inicio, cada 2 minutos). Ahora cada PC revisa cada 2 segundos la marca de cambios (`equipos.marca_cambios`) y, si cambió, recarga la pantalla abierta (`al_dia` de cada página) conservando el renglón elegido; espera si hay un diálogo abierto y no toca un cobro ni un mensaje a medias. La conexión con la principal se queda abierta (`cliente.Canal`) en vez de saludar por TLS en cada consulta: de 2.55 a 0.36 ms por consulta en una sola PC (falta medirlo por WiFi). El aviso «Sin conexión» sale tras dos fallas seguidas. Las dos PC necesitan la misma versión.
- **Parte 5 — Instalación y entrega (29 dic 2026):**
  - **Firewall de Windows** (`red/firewall.py`): el instalador sigue sin pedir administrador (para que las actualizaciones se instalen solas), así que la regla la pide el programa una sola vez, cuando un administrador marca «Dejar que otra computadora…» (ventana «¿Permitir cambios?» de Windows, con `netsh` vía `Start-Process -Verb RunAs`). La regla deja entrar solo a `NidoAguila.exe`, solo por TCP 47615 y solo desde la red local (`remoteip=localsubnet`, cualquier perfil de red). Si Windows no da el permiso, la pestaña lo dice y ofrece «Dar permiso en Windows…». En desarrollo (python.exe) no se toca el Firewall. Desinstalar no quita la regla (el desinstalador tampoco es administrador); no sirve sin el programa.
  - **PyInstaller:** comprobado que el programa armado incluye `cryptography` (con `_cffi_backend` y OpenSSL): el `.exe` con `NIDO_SERVIDOR=127.0.0.1` creó su certificado y atendió por TLS 1.3 con la huella correcta.
  - **Guía** (`docs/GUIA.md`, sección 8 «Dos computadoras al mismo tiempo», y «La primera vez») y ayuda («Ajustes» y «Si algo pasa»).
- **Corrección (29 dic 2026):** el permiso del Firewall nunca quedaba: `Start-Process` pasaba la regla sin comillas, `netsh` la rechazaba por los espacios del nombre y el programa decía «Windows no dio el permiso» aunque dijeran «Sí». Ahora va con comillas y antes quita las reglas que ya tenga el programa (una que bloquee le gana al permiso).
- **Principal o enlazada desde Ajustes (29 dic 2026, pedido por Saul):** «Computadoras» dice cómo se usa esta PC y permite cambiarlo («Enlazar a otra principal…» / «Usar como principal…») sin reinstalar; vuelve a la entrada en el nuevo modo. También se puede salir desde «No hay conexión con la computadora principal». Los datos locales se conservan. La pregunta de la primera vez sigue.
- **Pendiente:** (Saul probó la 1.7.1 con el permiso de Windows y las dos computadoras, y salió bien; publicada el 29 dic 2026.) Falta en el club: prueba en dos PC reales, por cable y por wifi, incluido apagar la principal con la segunda trabajando; capacitación. **Publicada como versión 1.5.0** el 29 dic 2026 (Release v1.5.0 con instalador y `.sha256`; antes se abrió el programa armado y atendió por TLS 1.3).

### Se acepta cuando

- Cientos de cobros simultáneos desde dos procesos dejan folios consecutivos, sin huecos ni duplicados, y el corte cuadra.
- Dos cajas que cobran el mismo adeudo a la vez: una cobra y la otra recibe un mensaje claro; nunca se paga de más.
- Cortar la red a medio cobro y reintentar deja un solo pago.
- Un cajero no puede obtener la ficha médica ni reportes de administrador llamando directo al servidor; sin token o sin emparejar no se obtiene nada.
- Las pruebas de `servicios` pasan igual con conexión local y remota.
- Con una sola PC el programa funciona como hoy y no abre ningún puerto.
- Probado en dos PC reales por cable y por wifi, incluido apagar la principal con la segunda trabajando.

### Decisiones pendientes

- ¿Las dos PC están en el mismo lugar y red? ¿Por cable o wifi? (Si no, cambiar a la opción de nube.)
- ¿Cuál será la principal? Tiene que estar encendida y con el programa abierto mientras trabaje la segunda. ¿Basta con eso o debe atender también con el programa cerrado? (Lo segundo necesita un servicio de Windows.)
- ¿Quién usa cada PC, y dónde están la impresora y el escáner?
- ¿La segunda PC ya tiene datos capturados? Dos bases no se juntan solas: hay que elegir una.
- Precio y fecha con el club: no está en las 12 partes de la cotización.

**Mientras tanto:** se cobra y captura en una sola PC.

## Pruebas y criterios de aceptación

- **Pruebas automáticas (pytest)** de las reglas de dinero: descuentos por hermanos (cuota más alta paga completo), beca vs hermanos (gana el mayor), abonos y saldos, folios sin huecos ni duplicados, la cancelación no borra nada y el corte cuadra con los folios.
- Pruebas de interfaz sin abrir ventanas (`QT_QPA_PLATFORM=offscreen`), como en la demo.
- Cada pantalla se prueba con datos de ejemplo antes de enseñarla al club.
- Antes de entregar: instalar en una PC limpia, actualizar de una versión a otra con datos reales de prueba, restaurar un respaldo.

## Plugins: cuál usar en cada momento

| Momento | Plugin / comando | Para qué |
| --- | --- | --- |
| Siempre | `pyright-lsp` | Detecta errores de tipos al editar. Necesita la `.venv` del proyecto y un `pyrightconfig.json` que la apunte |
| Siempre | `cc-safety-net` | Bloquea borrados y comandos de git destructivos, sobre todo cerca de `%LOCALAPPDATA%\NidoAguila` |
| Siempre | `security-guidance` | Revisa los cambios: contraseñas, ficha médica, rutas de archivos, actualizador |
| Etapa 1, después de la estructura | `/init` + `claude-code-setup` | Crea el `CLAUDE.md` con estas reglas y sugiere hooks (por ejemplo, correr pytest al cambiar `servicios/`) |
| Etapas 1, 3 y 4 | `feature-dev` | Diseño y revisión de lo más delicado: esquema de cargos/pagos, descuentos y cobro con abonos |
| Al usar librerías | `context7` | Documentación actual de PySide6, openpyxl, PyInstaller e Inno Setup |
| Antes de la etapa 3 | `engineering:testing-strategy` | Plan de pruebas de cobranza antes de programarla |
| Al terminar cada parte | `/code-review` | Revisión de los cambios antes del commit |
| Etapa 9, antes de instalar | `/security-review` + `engineering:deploy-checklist` | Revisión final y lista de entrega (instalador, respaldo, actualización, aviso de privacidad) |
| Al cerrar cada sesión | `/revise-claude-md` (`claude-md-management`) | Guarda en `CLAUDE.md` lo aprendido para la siguiente sesión |
| No usar | `data` | No sirve para una app de escritorio y llena el contexto; conviene desactivarlo mientras se trabaja aquí |
- **9 dic 2026 — versión 1.0.2:** el repositorio pasa a llamarse `nido-aguila` (sin «demo»). Antes de renombrarlo se publicó la 1.0.2, que busca actualizaciones por el número del repositorio y acepta descargas con el nombre viejo y el nuevo; las copias 1.0.0/1.0.1 solo conocen el nombre viejo. README para el cliente con capturas nuevas (escudos de los dos clubes), estado al día y novedades.

- **Otras mensualidades y foto (30 dic 2026, versión 1.7.5):** migración 10. En «Conceptos» se agregan mensualidades con otro precio y un administrador elige la de cada jugador al inscribirlo o editarlo; becas y hermanos se calculan sobre su precio y lo ya generado no cambia. Foto del jugador en un círculo (se acomoda y se acerca), con aviso de privacidad firmado; el aviso ya menciona la fotografía.
- **Tipo de concepto y respaldos por mes (31 dic 2026, versión 1.7.6):** botón «Nueva mensualidad» en «Conceptos»; el tipo de un concepto se puede cambiar después de creado (menos la mensualidad general y la inscripción). El último respaldo de cada mes se guarda sin borrarse en «Respaldos por mes», en la computadora y en la USB del club; cualquiera se puede copiar a otra carpeta o memoria.
- **Grupos en la plantilla (31 dic 2026, versión 1.7.5):** en la carga masiva, la lista de «Grupo» dice también la categoría («2015 · A») y al elegirlo se llena sola; las instrucciones traen la tabla de grupos con entrenador y horario. Las plantillas anteriores siguen sirviendo.
- **Entrar sin espera (30 dic 2026, versión 1.7.4):** en la computadora enlazada, cinco contraseñas equivocadas ya no bloquean al usuario 10 minutos. El código para enlazar conserva su límite de 5 intentos.
- **Recibos, respaldos y búsqueda (30 dic 2026, versión 1.7.3):** el original del recibo es del club y sale primero; la copia es del tutor (también en la hoja carta; con un solo ticket sale la del tutor). Respaldo cada hora con el programa abierto, solo si hubo cambios (se guardan 10). Al escribir en la caja de tutor o de jugador se abre una lista y lo escrito ya no se mezcla con el nombre. Los campos ya no dejan escribir de más (`ui/campos.py`): teléfono 10 números, CURP 18, RFC 13, importes y porcentajes solo con números, y largo máximo en los demás.
- **Restablecer el sistema (29 dic 2026,

- Categorías de la temporada y cuota de cada una.
- Día de vencimiento y con cuántos días de anticipación se avisa.
- Tabla de descuento por hermanos (2, 3, 4+).
- Precio de inscripción, uniformes (tallas) y otros conceptos.
- Logo en buena resolución.
- Lista de quién va a cobrar (usuarios).
- Lista inicial de utilería.
