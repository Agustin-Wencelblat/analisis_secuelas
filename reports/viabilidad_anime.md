# Viabilidad: anime (AniList)

Generado el 2026-12-10 con `python -m src.viability.anime`.
Este reporte cuenta datos; no muestra diferencias de nota entre partes.

## Embudo

| Paso | Cantidad |
|---|---:|
| Anime en el catálogo | 22.283 |
| Series TV | 4.997 |
| Relaciones de secuela entre anime del catálogo | 4.433 |
| Pares TV → TV (atravesando películas, OVAs y especiales) | 1.223 |
| con nota en las dos partes y las dos terminadas | 1.038 |
| … sin contenido adulto | 1.038 |
| … con ≥ 1.000 usuarios en cada parte | 935 |
| … y parte 1 estrenada entre 2000 y 2020 | 657 |
| Continuaciones programadas (< 4 meses entre partes, grupo aparte) | 204 |
| **Muestra principal** | **453** |

## Muestra principal

- Pares: **453** en **313** franquicias.
- Pares por franquicia: mediana 1, máximo 7.
- Meses entre partes: mediana 21, percentil 90 78.
- Sensibilidad: con ≥ 10.000 usuarios quedan **352** pares.

| Bandera | Pares | Qué significa |
|---|---:|---|
| `via_puente` | 77 | entre las dos temporadas hay una película, OVA o especial |
| `ramificada` | 2 | hay más de una serie TV candidata a ser la siguiente |
| `reordenado` | 0 | la parte 2 empezó antes que la parte 1 (precuela) |
| `sin_fechas` | 0 | faltan fechas: no se pudo aplicar la regla de 4 meses |

## Población de referencia para $\mu(X)$

- 1.823 series TV que cumplen los mismos filtros y no son secuela de otra; 436 recibieron secuela.

## Criterio de viabilidad

- ✅ ≥ 150 pares en la muestra principal: 453.
- ✅ Tasa de error < 10%: 2/30 = 7% (IC 95 % de Wilson: 2%–21%).
- ⏳ Listas de usuarios: pendiente. Correr `python -m src.viability.anime usuarios`.

Las franquicias con más pares en la muestra principal (revisar que no mezclen cosas distintas):

| Primera serie | Pares en la muestra | Pares en total |
|---|---:|---:|
| Major S1 | 7 | 7 |
| Gintama | 5 | 7 |
| Ikkitousen | 4 | 4 |
| Boku no Hero Academia | 4 | 7 |
| Nanatsu no Taizai | 4 | 6 |
| Haikyuu!! | 4 | 4 |
| Sword Art Online | 4 | 4 |
| Shingeki no Kyojin | 4 | 5 |
| Bakemonogatari | 4 | 7 |
| Senki Zesshou Symphogear | 4 | 4 |
| SHOW BY ROCK!! | 3 | 3 |
| Mahou Shoujo Lyrical Nanoha | 3 | 3 |
| BanG Dream! | 3 | 5 |
| Initial D FOURTH STAGE | 3 | 6 |
| Dungeon ni Deai wo Motomeru no wa Machigatteiru Darou ka | 3 | 4 |
