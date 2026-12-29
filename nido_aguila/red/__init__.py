"""Dos computadoras con una sola base (etapa 11).

La PC principal guarda club.db y atiende a la segunda por la red local (`servidor`). En la segunda, `con` es una
`ConexionRemota` (`cliente`): cada función de servicios marcada con `@remota` se ejecuta en la principal, con su
propia conexión y sus reglas, y el resultado regresa en JSON (`codec`, nunca pickle). Sin Qt.
"""
