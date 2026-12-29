"""Importa todos los servicios: así sus funciones `@remota` quedan en `red.remota.REGISTRO` (lo usa el servidor)."""
from nido_aguila.servicios import (ajustes, avisos, buscador, carga, cargos, cobros, comunicados, documentos,  # noqa: F401
                                   ficha_medica, inventario, jugadores, reportes, resumen, uniformes, usuarios)
