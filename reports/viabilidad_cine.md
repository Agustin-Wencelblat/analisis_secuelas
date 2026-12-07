# Viabilidad: cine (IMDb + Wikidata)

Generado el 2026-12-07 con `python -m src.viability.cine`.
Este reporte cuenta datos; no muestra diferencias de nota entre partes.

## Embudo

| Paso | Cantidad |
|---|---:|
| Vínculos de Wikidata con ID de IMDb en ambas puntas | 2.722 |
| … entre dos películas de IMDb con nota y año | 2.103 |
| Franquicias (componentes conexas) | 1.481 |
| Pares consecutivos por año de estreno | 2.087 |
| … con ≥ 1.000 votos en ambas partes | 1.382 |
| … y sin Documentary | 1.361 |
| … y parte 1 estrenada entre 1970 y 2020 | 1.203 |
| **… y ≤ 10 años entre partes: muestra principal** | **1.067** |
| Secuelas tardías (> 10 años, subgrupo aparte) | 136 |

## Muestra principal

- Pares: **1.067** en **740** franquicias.
- Pares por franquicia: mediana 1, máximo 11.
- Años entre partes: mediana 3, rango 0–10.
- Sensibilidad: con ≥ 10.000 votos quedan **626** pares.

Banderas para revisar (cuántos pares de la muestra principal las tienen):

| Bandera | Pares | Qué significa |
|---|---:|---|
| `reordenado` | 4 | Wikidata los vincula al revés del estreno (precuelas) |
| `sin_vinculo_directo` | 38 | consecutivos por estreno pero sin vínculo directo |
| `mismo_anio` | 69 | estrenadas el mismo año: el orden sale de los vínculos |
| `ramificada` | 118 | la franquicia tiene ramas (spin-offs o vínculos dobles) |
| `ciclo` | 22 | los vínculos forman un ciclo: probable error en Wikidata |

## Población de referencia para $\mu(X)$

- 31.667 películas que cumplen los mismos filtros y no son secuelas; 951 recibieron secuela.

## Criterio de viabilidad

- ✅ ≥ 150 pares en la muestra principal: 1.067.
- ⏳ Tasa de error de Wikidata < 10%: pendiente. Completar `reports/validacion_cine.csv` y correr `python -m src.viability.cine validar`.

Las franquicias más grandes (revisar que no mezclen cosas distintas):

| Primera película | Películas |
|---|---:|
| Star Wars: Episode IV - A New Hope | 12 |
| Halloween | 12 |
| X-Men | 12 |
| The Others | 9 |
| Volver | 9 |
| Man of Steel | 9 |
| Godzilla | 8 |
| From Russia with Love | 8 |
| A Nightmare on Elm Street | 8 |
| Clerks | 8 |
