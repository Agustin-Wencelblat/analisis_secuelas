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
- ⏳ Tasa de error < 10%: pendiente. Completar `reports/validacion_anime.csv` y correr `python -m src.viability.anime validar`.
- ✅ Listas de usuarios: ~6.165 usuarios por noche; 249 franquicias con ≥ 100 usuarios esperados (mínimo: 20). Detalle en `reports/viabilidad_anime_usuarios.md`.

Las franquicias con más pares (revisar que no mezclen cosas distintas):

| Primera serie | Pares |
|---|---:|
| Xi Yangyang Yu Hui Tailang: Lan Yangyang Dang Dachu | 23 |
| Duel Masters | 14 |
| Zhuzhu Xia: Mohuan Zhu Luo Ji | 13 |
| Pocket Monsters | 11 |
| Oshiri Tantei | 11 |
| Cardfight!! Vanguard: overDress | 10 |
| Heibai Long Lang Zhuan | 10 |
| Cardfight!! Vanguard | 8 |
| Bakemonogatari | 7 |
| Gintama | 7 |
| Major S1 | 7 |
| Boku no Hero Academia | 7 |
| Dr. STONE | 6 |
| Natsume Yuujinchou | 6 |
| Nanatsu no Taizai | 6 |
