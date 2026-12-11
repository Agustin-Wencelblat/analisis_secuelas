# Fase 1: anime

Generado el 2026-12-11 con `python -m src.build.anime`.
Este reporte describe la cobertura de la muestra de usuarios; no muestra diferencias de nota entre partes.

- Usuarios usados (sin la probable escala de 3 puntos): 29.657
- Filas usuario-par: 469.602

## Cobertura de la muestra principal

| Usuarios que puntuaron la parte 1 | Pares | … de los cuales siguieron ≥ 30 |
|---|---:|---:|
| ≥ 1 | 453 | 364 |
| ≥ 30 | 411 | 364 |
| ≥ 100 | 345 | 333 |
| ≥ 300 | 225 | 224 |
| ≥ 1000 | 118 | 118 |

## Representatividad

Para los 411 pares con ≥ 30 usuarios en la muestra, la media de la parte 1 en la muestra se compara con la media de la distribución completa que publica AniList (agrupada de a 10 puntos, así que es aproximada):

- Correlación entre las dos: 0.986
- Diferencia media (muestra − distribución): -0.73 puntos (DE 1.23, en escala 0-100)

Una diferencia media cercana a 0 indica que la muestra de usuarios no está sesgada hacia usuarios más generosos o más exigentes que el resto de AniList.
