# Viabilidad: cine (IMDb + Wikidata)

Generado el 2026-12-08 con `python -m src.viability.cine`.
Este reporte cuenta datos; no muestra diferencias de nota entre partes.

## Embudo

| Paso | Cantidad |
|---|---:|
| Vínculos de Wikidata con ID de IMDb en ambas puntas | 2.722 |
| … entre dos películas de IMDb con nota y año | 2.103 |
| Universos (componentes conexas de los vínculos) | 1.481 |
| Pares consecutivos por estreno dentro de cada universo | 2.087 |
| Sagas (películas del mismo universo que comparten título) | 1.080 |
| Pares consecutivos por estreno dentro de cada saga | 1.463 |
| … con ≥ 1.000 votos en ambas partes | 1.017 |
| … y sin Documentary | 1.002 |
| … y parte 1 estrenada entre 1970 y 2020 | 917 |
| **… y ≤ 10 años entre partes: muestra principal** | **799** |
| Secuelas tardías (> 10 años, subgrupo aparte) | 118 |
| Descartados por no compartir título (y que cumplirían las demás reglas) | 283 |

## Muestra principal

- Pares: **799** en **579** sagas.
- Pares por saga: mediana 1, máximo 11.
- Años entre partes: mediana 3, rango 0–10.
- Sensibilidad: con ≥ 10.000 votos quedan **494** pares.

Banderas para revisar (cuántos pares de la muestra principal las tienen):

| Bandera | Pares | Qué significa |
|---|---:|---|
| `universo_compartido` | 17 | la saga es parte de un universo con otras sagas |
| `reordenado` | 2 | Wikidata los vincula al revés del estreno (precuelas) |
| `sin_vinculo_directo` | 22 | consecutivos en la saga pero sin vínculo directo |
| `mismo_anio` | 28 | estrenadas el mismo año: el orden sale de los vínculos |
| `ramificada` | 60 | la saga tiene ramas (vínculos dobles) |
| `ciclo` | 20 | los vínculos forman un ciclo: probable error en Wikidata |

## Población de referencia para $\mu(X)$

- 31.977 películas que cumplen los mismos filtros y no son secuelas; 746 recibieron secuela.

## Criterio de viabilidad

- ✅ ≥ 150 pares en la muestra principal: 799.
- ⏳ Tasa de error < 10%: pendiente. Completar `reports/validacion_cine.csv` y correr `python -m src.viability.cine validar`.
- ⏳ Secuelas reales entre los descartados: pendiente. Completar `reports/validacion_cine_descartados.csv` (informativo, no es criterio).

Las sagas más grandes (revisar que no mezclen cosas distintas):

| Primera película | Películas |
|---|---:|
| Halloween | 12 |
| Star Wars: Episode IV - A New Hope | 12 |
| X-Men | 11 |
| Star Trek: First Contact | 7 |
| Carry on Follow That Camel | 7 |
| Paranormal Activity | 7 |
| Carry on at Your Convenience | 6 |
| Mission: Impossible II | 6 |
| Superman | 6 |
| Fight, Zatoichi, Fight | 6 |
| The Crumbs | 6 |
| Rocky | 6 |
| Tora-san's Dream-Come-True | 6 |
| Asterix and Obelix vs. Caesar | 5 |
| Resident Evil | 5 |
