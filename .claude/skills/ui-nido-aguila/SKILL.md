---
name: ui-nido-aguila
description: Reglas de diseño de la interfaz del sistema del Club Nido Águila (PySide6). Úsala al crear o cambiar cualquier pantalla, pestaña, diálogo, tabla, botón o texto de nido_aguila/ui/, para que todo se vea y se comporte igual.
---

# Interfaz de Nido Águila

Programa de escritorio que usa a diario personal administrativo sin formación técnica, en pantallas de **1366×768**. La meta es que cada pantalla se entienda sin explicación: una acción principal clara, estados que se leen sin depender del color y textos que dicen qué hacer.

Todo sale de `nido_aguila/paleta.py` (colores), `nido_aguila/ui/estilos.py` (QSS) y `nido_aguila/ui/comun.py` (componentes). **No pongas colores, tamaños ni estilos sueltos en una pantalla**: si falta algo, agrégalo ahí.

## Identidad (no se cambia)

- Colores del escudo de Nido Águila: marino `MARINO #0d1d3f` (barra lateral, títulos, cifras), amarillo `AMARILLO #fae800` (acción principal, opción del menú elegida) y rojo `ROJO #d0212e`. Deportivo Nazario como acento: `AZUL #0098e0` (barras de avance) y `NARANJA #c43d12`.
- Neutros: fondo `FONDO #f4f6f9`, tarjetas blancas con borde `BORDE #dde2ea`, texto `TEXTO #1b2533`, secundario `SUAVE #566173`, desactivado `DESHABILITADO #7d8796`.
- Los dos logos van juntos (`ajustes.logos(con)`), nunca uno solo.
- Letra: Segoe UI 10.5 pt. Título de página 18 pt negrita marino (`#titulo`), subtítulo de sección 11 pt (`#titulo2`), notas 9.5 pt en `SUAVE` (`#ayuda`). Cifras grandes 18 pt (`#cifra`) en marino, no de color: el rojo solo acompaña un estado con texto.
- Contraste mínimo 4.5:1 sobre blanco. Antes de usar un color nuevo para texto, mídelo (por eso `VERDE` es `#17784b` y no uno más claro).

## Espacio y forma

- Página: `encabezado(caja, titulo, subtitulo)` (márgenes 28/20). Pestaña: `caja_pestana(w)` (márgenes 20/18, separación 12).
- Tarjetas (`#tarjeta`, `#indicador`, `#pendientes`): radio 12, borde 1 px. Botones y campos: radio 8.
- Todo debe caber a 1366×768 sin cortar montos ni estados. Si una tabla no cabe, usa `ajustar_columnas(t, estirar=<columna de texto largo>)` y, si hace falta, `extra` más chico o `maximos`. El texto que se corta lleva su `ayuda` (tooltip) con el texto completo.

## Botones

- **Una sola acción principal por pantalla o pestaña**, en amarillo: `boton("Texto", "primario", "icono")`. Las demás son secundarias: `boton("Texto")`.
- Las acciones delicadas (dar de baja, cancelar, restaurar, marcar como faltante) van con `"peligro"` (texto rojo), separadas a la derecha cuando conviven con otras, y **siempre** con `confirmar()` o con un diálogo que pide motivo.
- Los botones que actúan sobre un renglón se registran con `segun_seleccion(tabla, *botones, cuando=...)`: quedan desactivados hasta que eligen un renglón válido. Llama a la función que devuelve al final de `cargar()`.
- Los textos de los botones son verbos concretos («Cobrar a esta familia», «Generar 3 cargos»), no «Aceptar» ni «Procesar».
- Iconos: solo SVG de Lucide en `nido_aguila/recursos/iconos/` (licencia ISC), con `icono()` o el tercer argumento de `boton()`. Para agregar uno, descarga el SVG de la misma versión de Lucide y revisa que no tenga `<script>` ni `href`.

## Tablas

- Siempre con `tabla([...])` de `comun.py`: se ordenan al hacer clic en el encabezado. Usa `ordenable=False` en las que se editan o dependen de la posición del renglón (cobrar, saldos iniciales, reportes con fila de total).
- Celdas con `celda()`: los montos (`$…`) se alinean solos a la derecha junto con su encabezado. Para que un texto se ordene por otro valor, pasa `orden=`.
- **Estados con color Y texto**, nunca solo color: `celda("Vencido", estado="vencido")` dibuja una etiqueta. Las claves y su color están en `paleta.COLOR_ESTADO` (verde: pagado, entregado, vigente, activo, bien; naranja: pendiente/por vencer, abonado, prestado; rojo: vencido, falta, baja, sin; gris: cancelado, inactivo). Lo que vence se llama **«Por vencer»**, nunca «Pendiente».
- **Estado vacío** en cada tabla: `t.poner_vacio(texto, detalle, accion, al_pulsar, icono_, color)`. Di qué pasa y qué hacer: «Todavía no hay jugadores inscritos.» + «Inscribir jugador». Distingue «no hay nada» de «nada coincide con la búsqueda» (ahí, ofrece limpiar filtros). Si todo está en orden, icono `circle-check` en `VERDE`.
- Búsqueda arriba a la izquierda (`QLineEdit` con `setClearButtonEnabled`), filtros a su lado y el contador (`etiqueta(..., "contador")`) a la derecha.

## Textos

- En español, para el personal del club: «familia», «tutor», «mensualidad», «recibo». Sin tecnicismos («registro», «ID», «error 23»).
- Plurales **siempre** con `servicios/texto.py`: `cuenta(n, "mensualidad")` → «1 mensualidad» / «3 mensualidades»; `plural(n, "Falta", "Faltan")` para el verbo. Nunca `'s' if n != 1`.
- Los mensajes de error dicen qué hacer: «Falta el precio de la mensualidad. Un administrador lo pone en «Ajustes», pestaña «Conceptos».», no «Dato inválido».
- Fechas `dd/mm/aaaa` (`CampoFecha`, `fecha_corta`), teléfonos con `telefono_texto`, dinero con `formato()`.

## Navegación y ayuda

- El menú tiene tres grupos: Día a día, Administración y Sistema (este último solo para administradores). Cada sección lleva su icono (`_seccion` en `ventana_principal.py`).
- La ayuda es **un solo botón** en la barra lateral (F1). Las páginas no llevan botón de ayuda propio. Si cambias botones o pestañas, actualiza su tema en `servicios/ayuda.py` (`tests/test_ayuda.py` lo revisa).
- Para saltar a otra pantalla usa los métodos de `comun.Navegador`. Si agregas uno, agrégalo también a los `NavFalso` de las pruebas.

## Antes de dar una pantalla por terminada

1. `.venv/Scripts/python -m pytest` y `pyright` sin errores. Los avisos modales se parchean en las pruebas.
2. Datos ficticios con `herramientas/datos_prueba.py <carpeta> --cantidad 0`, `1` y `200`, nunca los del club.
3. Capturas a 1366×768 con la plataforma normal de ventanas (no `offscreen`), con 0, 1 y 200 jugadores, como administrador y como cajero. Revísalas: nada cortado, una sola acción amarilla, estados con texto y estados vacíos útiles.
