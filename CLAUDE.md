# Nido Águila — sistema de gestión del club

Programa de escritorio para Windows (Python 3.12 + PySide6 + SQLite) que se entrega al Club Nido Águila según la cotización del 24/11/2026. El plan, las decisiones con el club y el avance **por etapas** están en `PLAN.md`: léelo antes de empezar una etapa nueva. Se trabaja y se reporta por etapas completas, no por días.

## Comandos

```bash
.venv/Scripts/python -m pytest          # pruebas (sin abrir ventanas)
pyright                                  # tipos (lee [tool.pyright] de pyproject.toml)
.venv/Scripts/python -m nido_aguila      # abrir el programa
.venv/Scripts/python herramientas/capturas.py <carpeta>   # capturas PNG de cada pantalla con datos de prueba
.venv/Scripts/python herramientas/datos_prueba.py [carpeta] [--abrir] [--cantidad N]   # 10 (o 0, 1, 200…) jugadores ficticios en %LOCALAPPDATA%\NidoAguila-pruebas (nunca en los datos del club)
.venv/Scripts/python herramientas/construir.py          # pruebas + PyInstaller (carpeta) + Inno Setup → dist/NidoAguila-Setup-<v>.exe y .sha256
.venv/Scripts/python herramientas/publicar.py "notas"   # Release v<versión> en GitHub (requiere gh auth login, commit y push)
```

## Estructura

- `nido_aguila/datos/`: `conexion.py` (ruta de datos, `abrir()`, `transaccion()`) y `migraciones.py`.
- `nido_aguila/servicios/`: toda la lógica, **sin importar Qt**. Aquí van las reglas de dinero.
- `nido_aguila/ui/`: pantallas PySide6; solo muestran datos y llaman a servicios. `estilos.py` tiene el QSS con los colores de `nido_aguila/paleta.py` (sin Qt; también la usan recibos, PDF y Excel: marino `#0d1d3f`, amarillo `#fae800` y rojo del escudo de Nido Águila; azul y naranja de Deportivo Nazario como acentos); `comun.py` los diálogos `Formulario`, `CampoDinero`, la tabla `tabla()`/`Tabla` (ordenable al clic en el encabezado; `ordenable=False` en las que se editan o dependen de la posición del renglón; `poner_vacio()` para su estado vacío), `celda(estado=…)` (etiqueta de color con texto, colores en `paleta.COLOR_ESTADO`), `EstadoVacio`, `segun_seleccion()` (botones que actúan sobre un renglón: activos solo con uno elegido), `ajustar_columnas(…, estirar=col)` (esa columna de texto toma o cede el espacio para que montos y estado no se corten a 1366×768) e `icono()` (SVG de Lucide en `recursos/iconos/`, licencia ISC). Plurales con `servicios/texto.py` (`cuenta`, `plural`), nunca a mano.
- Servicios actuales: `usuarios`, `ajustes`, `jugadores` (tutores, hijos, bajas, búsqueda sin acentos), `ficha_medica`, `cargos` (becas, descuentos, generación de mensualidades, estado de cuenta, saldos iniciales), `cobros` (cobro con abonos, folio, recibos, cancelación), `recibos` (HTML de las dos copias del recibo), `resumen` (cifras y listas del inicio), `buscador` (caja de búsqueda de la barra lateral), `avisos` (WhatsApp: a quién le toca, plantillas con variables, enlace `wa.me` y registro en la tabla `avisos`), `uniformes` (pedido con talla → su cargo con `cargos.crear_cargo`, entrega, lista por talla), `inventario` (utilería: existencia = suma de movimientos, préstamos y devoluciones, mínimos), `reportes` (ingresos, morosos, becados, altas y bajas, corte de caja: `Reporte` con cifras y `Tabla`s de valores sin formato y tipo por columna; `exportar_excel` con openpyxl y `html_reporte` para el PDF), `respaldo` (respaldos automáticos, USB del club marcada, restaurar), `actualizador` (GitHub Releases, descarga con SHA-256, instalador silencioso), `privacidad` (HTML del aviso), `tiempo` (fechas `dd/mm/aaaa` ↔ ISO). `ui/documentos.py` convierte HTML en PDF carta y dibuja la hoja de recibos (media carta por copia) igual en PDF, impresora y vista previa.
- Servicios: cada función que cambia datos recibe la `Sesion` (`por`), valida, usa `transaccion()` y registra en `bitacora`. Los errores para el usuario son `ErrorUsuario` / `ErrorPermiso` (`servicios/errores.py`).
- Saltos entre pantallas (inicio y buscador → cobrar, estado de cuenta, jugadores, reportes, cobranza): métodos de `VentanaPrincipal` descritos por el protocolo `comun.Navegador` (si le agregas uno, agrégalo a los `NavFalso` de las pruebas).
- Menú: grupos Día a día, Administración y Sistema (solo administradores: carga masiva, respaldos y ajustes). La ayuda es un solo botón en la barra lateral (F1) que abre el tema de la pantalla abierta (`VentanaPrincipal.temas`); las páginas no llevan botón de ayuda propio.
- Logos: dos, juntos (club y club hermano). `ajustes.logos(con)` da el que subió el club o el de fábrica (`recursos/escudo.png`, `recursos/nazario.png`); úsalo en pantallas, recibos y reportes. `icono.png`/`icono.ico` salen del escudo.
- Un pedido de uniforme es un cargo más: lo pagado y el saldo salen de su cargo y cancelarlo cancela el cargo. `agregar_cargo` rechaza los conceptos de uniforme.
- Recargos (`cargos.aplicar_recargos`): cada recargo es un cargo ligado a su mensualidad en la tabla `recargos`; se ponen al cargar Inicio, Cobrar y Avisos. Perdonar = cancelar su cargo (no se vuelve a crear). Configuración en `ajustes.leer_recargos`; el concepto no sale en `listar_conceptos`.
- `servicios/documentos.py` + `ui/expedientes.py`: papeles de los jugadores (`ui/documentos.py` es PDF e impresión). El escaneo exige aviso de privacidad firmado. La CURP no se escribe en la bitácora.
- Carga masiva (`servicios/carga.py`, `ui/carga.py`, solo administradores): plantilla de Excel, `revisar` ensaya la carga en una transacción que se deshace y `cargar` la guarda. Las reglas son las de `jugadores`: no las repitas ahí. `transaccion()` dentro de otra es un SAVEPOINT.
- Ayuda: `servicios/ayuda.py`, un tema por sección del menú; al cambiar botones o pestañas, actualiza su tema (`tests/test_ayuda.py`).
- Contraseñas y códigos de recuperación se guardan solo con scrypt (`usuarios.hash_clave`): nunca se pueden mostrar. El diálogo del código es modal: en pruebas parchea `ui.login.mostrar_codigo`.
- Reportes: el corte de caja lo ve cualquiera (un cajero solo el suyo); los demás, solo administradores. Se guardan en la carpeta de datos, subcarpeta `reportes`. En pruebas parchea `ui.reportes.abrir_archivo`. El exe debe incluir openpyxl (no lo excluyas en PyInstaller).
- Versiones: `__version__` en `nido_aguila/__init__.py`. El actualizador solo ofrece Releases con `NidoAguila-Setup-<v>.exe` y su `.sha256`; súbela antes de publicar. Se actualiza solo: al abrir, `ui.respaldos.buscar_al_abrir` descarga antes del login (`DialogoBuscando`, hilo de `BuscadorActualizaciones`) y `main.instalar_pendiente` instala y reabre (una vez por instalador: marca `.intento`); con «Entrar sin esperar» o si la búsqueda tarda, instala al cerrar (`/ABRIR=no`, no reabre). En pruebas parchea `actualizador.carpeta_descargas` e `actualizador.instalar`. Al probar el instalador usa `NIDO_CARPETA` y `NIDO_SIN_ACTUALIZAR=1` (el instalador abre el programa al terminar).
- Antes de migrar una base existente, `abrir()` deja un respaldo `antes-de-actualizar`. La copia de la base es `conexion.copiar_base` (API de respaldo + integrity_check), no copiar el archivo.
- En pruebas de respaldos parchea `respaldo.unidades_extraibles` (USB falsa) y `respaldo._ahora`.
- Mensualidad única: es el precio del concepto `mensualidad` (migración 8); `categorias.cuota` ya no se usa. En 0, `proponer` da lista vacía y `generar` lo avisa (`cargos.falta_mensualidad`).
- `servicios/comunicados.py`: avisos al grupo general (se copia el texto y se abre `ajustes.General.grupo_whatsapp`) y cumpleaños, en la tabla `comunicados`. Sus plantillas están en `avisos` (`TIPOS_PLANTILLA`, `VARIABLES_DE`). Al grupo nunca van edad, categoría, tutor ni adeudos, y felicitar ahí exige aviso de privacidad firmado.
- WhatsApp no se manda solo: el programa abre `wa.me` con el texto (`documentos.abrir_enlace`) y anota el aviso. En pruebas parchea `ui.avisos.abrir_enlace` para no abrir el navegador.
- Dos computadoras (etapa 11, `nido_aguila/red/`): en la segunda PC `con` es una `ConexionRemota` y las funciones de servicios marcadas con `@remota` se ejecutan en la principal (`red/servidor.py`, TLS con certificado propio y emparejamiento por código en `red/seguridad.py`; PC emparejadas y respuestas ya dadas en `servicios/equipos.py`, migración 9). **Una función nueva de servicios que recibe `con` lleva `@remota`** si la segunda PC la necesita; no la lleves si toca archivos de la PC, respaldos o la USB (usa `red.remota.es_remota(con)` en las pantallas para ocultar eso). Si necesita un archivo de esta PC, sepárala: una función sin `@remota` que lee el archivo y una `@remota` que recibe `(extensión, bytes)` y vuelve a validar (ver `documentos.registrar_documento`/`guardar_documento`). Sus parámetros y lo que regresa deben ser tipos que entiende `red/codec.py` (dataclasses de servicios, fechas, rutas, bytes, listas…). En la segunda PC `tiempo.hoy()`/`ahora()` dan la hora de la principal. Por ahora se activa con `NIDO_SERVIDOR` en la principal y `NIDO_PRINCIPAL` (+ `NIDO_CODIGO` para emparejar) en la segunda: ver «Etapa 11» en `PLAN.md`. En pruebas, el fixture `vinculo` de `tests/test_red.py` empareja una segunda PC con un servidor de prueba.
- `tests/`: pytest. `conftest.py` aísla los datos con `NIDO_CARPETA` y da las fixtures `con` y `datos`.

## Reglas que no se rompen

- **Dinero en centavos (int)** y **porcentajes en centésimas (int, 1500 = 15%)**. Nunca `float`. Usa `servicios/dinero.py`.
- **El dinero no se borra ni se edita.** Pagos, cargos y aplicaciones se cancelan con motivo; hay triggers que lo impiden en la base. No los quites para "arreglar" algo.
- **Folio** `0001/26`: consecutivo por año, se asigna dentro de `transaccion()` (BEGIN IMMEDIATE).
- **Esquema**: nunca edites una migración ya publicada; agrega una nueva al final de `MIGRACIONES`. Una base de una versión más nueva no se abre.
- **Datos del club** en `%LOCALAPPDATA%\NidoAguila\club.db`. No borres ni escribas ahí durante el desarrollo: usa `NIDO_CARPETA`.
- **Ficha médica**: dato sensible de menores (LFPDPPP). Solo la ven administradores y cada consulta va a `bitacora`.
- Las reglas de descuento (hermanos: del 2.º hijo en adelante, paga completo el mayor de edad; beca + hermanos: se aplica solo el mayor) se guardan en el cargo al generarlo.
- Textos de la interfaz y mensajes de error en español, pensados para el personal del club.
- Saldo de un cargo = importe − descuento − `pagado_previo` (saldos iniciales, sin folio) − aplicaciones de pagos no cancelados. Usa `cargos.Cargo.saldo`, no lo recalcules en otra parte.
- Toda regla de dinero nueva lleva su prueba en `tests/`. Las pruebas de interfaz parchean los avisos modales (ver `tests/test_ui.py`). `conftest.py` destruye las ventanas después de cada prueba: sin eso Qt aborta al cerrar Python.
- Después de cambiar una pantalla, genera capturas y revísalas antes de darla por terminada. `capturas.py` necesita la plataforma normal de ventanas: con `QT_QPA_PLATFORM=offscreen` el texto sale como cuadros.
- Fechas en la interfaz como `dd/mm/aaaa` (`CampoFecha`); en la base, ISO `AAAA-MM-DD`. Teléfonos: 10 dígitos (`jugadores.normalizar_telefono`).
