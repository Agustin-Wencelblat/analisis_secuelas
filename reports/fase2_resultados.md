# Fase 2: resultados

Generado el 2026-12-12 con `python -m src.analysis.run` (2000 réplicas de bootstrap por franquicia; intervalos al 95 %).

Especificación principal (prerregistrada): $`\mu(X)`$ con década, géneros y popularidad, estimada sobre la población de referencia.

## Descomposición

Ingenua $`= \delta + \bar\eta - \mathrm{RM}`$. Cine en puntos de IMDb (1-10); anime en puntos de AniList (0-100).

| | Cine | Anime |
|---|---|---|
| Diferencia ingenua | -0,53 [-0,59; -0,48] | +0,80 [+0,35; +1,23] |
| $`\hat\rho`$ | 0,891 [+0,822; +0,955] | 0,854 [+0,785; +0,920] |
| Regresión a la media, $`\mathrm{RM}`$ | +0,00 [-0,01; +0,01] | +0,38 [+0,20; +0,59] |
| $`\delta + \bar\eta`$ | -0,52 [-0,58; -0,47] | +1,19 [+0,72; +1,62] |
| Autoselección, $`\bar\eta`$ | no identificada | +2,17 [+1,99; +2,37] |
| Efecto de ser secuela, $`\delta`$ | $`\le`$ -0,52 (cota) | -0,98 [-1,48; -0,51] |
| … con $`\bar\eta`$ por tramos | | $`\bar\eta =`$ +2,20 [+2,03; +2,40]; $`\delta =`$ -1,01 [-1,49; -0,55] |
| Pares (franquicias) | 799 (579) | 364 (253) |

En desvíos estándar de la población de referencia (cine 1,16, anime 7,91): cine $`\delta \le`$ -0,45 DE; anime $`\delta =`$ -0,12 DE y $`\bar\eta =`$ +0,27 DE.

En anime, la descomposición usa los 364 pares con ≥ 30 usuarios que puntuaron las dos partes; con los 453 pares, $`\delta + \bar\eta =`$ +0,95 [+0,49; +1,39] y RM = +0,48.

## Dentro del usuario (anime)

- Pendiente de $`R_{u2}`$ sobre $`R_{u1}`$ entre los que siguieron: 0,809 [+0,788; +0,831]
- Comparación ingenua dentro del usuario (media de $`R_{u2} - R_{u1}`$ entre los que siguieron): -1,60 [-2,09; -1,16]
- Calibración: la media de $`R_{u2}`$ en la muestra correlaciona 0,984 con la nota publicada de la parte 2 (diferencia media +0,69).

| Variante de $`\bar\eta`$ | $`\bar\eta`$ | Pares |
|---|---|---|
| lineal (principal) | +2,17 [+1,99; +2,37] | 364 |
| con exigencia del usuario | +1,89 [+1,71; +2,09] | 364 |
| por tramos de 10 puntos (sin suponer linealidad) | +2,20 [+2,03; +2,40] | 364 |
| ≥ 100 que siguieron | +2,09 [+1,89; +2,32] | 262 |

## Sensibilidad: cine

| Variante | Ingenua | $`\hat\rho`$ | RM | $`\delta + \bar\eta`$ | Pares |
|---|---|---|---|---|---|
| Principal | -0,53 [-0,59; -0,48] | 0,891 [+0,822; +0,955] | +0,00 [-0,01; +0,01] | -0,52 [-0,58; -0,47] | 799 |
| mu sin popularidad | -0,53 [-0,59; -0,48] | 0,870 [+0,811; +0,928] | +0,07 [+0,04; +0,10] | -0,46 [-0,53; -0,40] | 799 |
| mu global | -0,53 [-0,59; -0,48] | 0,842 [+0,778; +0,905] | +0,03 [+0,02; +0,05] | -0,49 [-0,55; -0,44] | 799 |
| ≥ 10.000 votos | -0,56 [-0,65; -0,49] | 0,856 [+0,752; +0,955] | +0,01 [-0,01; +0,03] | -0,55 [-0,64; -0,47] | 493 |
| solo el primer par de cada saga | -0,62 [-0,69; -0,56] | 0,936 [+0,870; +1,002] | +0,00 [-0,00; +0,01] | -0,62 [-0,68; -0,55] | 568 |
| secuelas tardías (> 10 años) | -0,76 [-1,00; -0,52] | 0,152 [-0,066; +0,358] | +0,04 [-0,11; +0,19] | -0,72 [-0,91; -0,52] | 118 |

## Sensibilidad: anime

| Variante | Ingenua | $`\hat\rho`$ | RM | $`\delta + \bar\eta`$ | $`\bar\eta`$ | $`\delta`$ | Pares |
|---|---|---|---|---|---|---|---|
| Principal | +0,80 [+0,35; +1,23] | 0,854 [+0,785; +0,920] | +0,38 [+0,20; +0,59] | +1,19 [+0,72; +1,62] | +2,17 [+1,99; +2,37] | -0,98 [-1,48; -0,51] | 364 |
| mu sin popularidad | +0,80 [+0,35; +1,23] | 0,860 [+0,797; +0,913] | +0,90 [+0,55; +1,27] | +1,71 [+1,21; +2,21] | +2,17 [+1,99; +2,37] | -0,46 [-0,98; +0,04] | 364 |
| mu global | +0,80 [+0,35; +1,23] | 0,881 [+0,818; +0,932] | +0,86 [+0,47; +1,30] | +1,66 [+1,21; +2,14] | +2,17 [+1,99; +2,37] | -0,50 [-1,01; +0,01] | 364 |
| ≥ 10.000 usuarios | +0,79 [+0,31; +1,23] | 0,855 [+0,782; +0,926] | +0,37 [+0,19; +0,58] | +1,16 [+0,65; +1,61] | +2,15 [+1,95; +2,35] | -0,99 [-1,53; -0,51] | 344 |
| solo el primer par de cada franquicia | +1,40 [+0,85; +1,92] | 0,828 [+0,716; +0,924] | +0,09 [-0,01; +0,24] | +1,50 [+0,97; +1,99] | +2,76 [+2,58; +2,96] | -1,27 [-1,82; -0,76] | 237 |
| averageScore (ponderado) | +0,38 [-0,07; +0,80] | 0,831 [+0,763; +0,890] | +0,43 [+0,27; +0,64] | +0,81 [+0,36; +1,27] | — | — | 453 |

## Control: película siguiente del director (cine)

La siguiente película original del director de la parte 1 pasa por la misma selección por el éxito de la parte 1, pero no es secuela.

| | $`\hat\rho`$ | RM | Intercepto ($`\delta + \bar\eta`$ o equivalente) | Pares |
|---|---|---|---|---|
| Secuela | 0,911 [+0,823; +0,992] | +0,01 [-0,00; +0,02] | -0,56 [-0,62; -0,50] | 663 |
| Siguiente película original | 0,558 [+0,452; +0,665] | +0,03 [-0,00; +0,07] | -0,31 [-0,39; -0,22] | 663 |
| Secuela, $`\mu`$ sin popularidad | 0,893 [+0,818; +0,962] | +0,07 [+0,02; +0,11] | -0,50 [-0,57; -0,43] | 663 |
| Siguiente película original, $`\mu`$ sin popularidad | 0,630 [+0,536; +0,726] | +0,22 [+0,17; +0,29] | -0,11 [-0,23; -0,00] | 663 |

Secuela menos película siguiente del director: -0,23 [-0,33; -0,13] (663 pares).

## Control: continuaciones programadas (anime)

Sin selección por la recepción de la parte 1, $`\mathrm{RM} = 0`$ por diseño: la diferencia ingenua es $`\delta + \bar\eta`$.
Se excluyeron 22 pares en orden de la historia (la parte 2 se estrenó antes).

- Diferencia ingenua: +1,04 [+0,31; +1,79]
- $`\bar\eta`$ dentro del usuario: +1,92 [+1,54; +2,33]
- $`\delta`$: -0,88 [-1,62; -0,22] (112 pares)

## Heterogeneidad

**Cine**

| Grupo | Ingenua | $`\hat\rho`$ | RM | $`\delta + \bar\eta`$ | Pares |
|---|---|---|---|---|---|
| ≤ 2 años entre partes | -0,38 [-0,45; -0,31] | 0,977 [+0,911; +1,049] | +0,00 [-0,01; +0,00] | -0,38 [-0,45; -0,31] | 344 |
| ≥ 3 años entre partes | -0,64 [-0,73; -0,56] | 0,820 [+0,705; +0,923] | +0,01 [-0,01; +0,03] | -0,63 [-0,73; -0,55] | 455 |
| mismo director | -0,47 [-0,54; -0,40] | 0,958 [+0,868; +1,042] | +0,01 [-0,01; +0,02] | -0,46 [-0,53; -0,39] | 392 |
| otro director | -0,59 [-0,68; -0,50] | 0,814 [+0,709; +0,908] | -0,02 [-0,05; +0,00] | -0,60 [-0,70; -0,51] | 407 |
| terror | -0,57 [-0,69; -0,45] | 0,622 [+0,410; +0,857] | +0,06 [+0,00; +0,11] | -0,51 [-0,64; -0,39] | 172 |
| no terror | -0,52 [-0,58; -0,45] | 0,948 [+0,886; +1,009] | -0,00 [-0,01; +0,00] | -0,52 [-0,58; -0,45] | 627 |

**Anime**

| Grupo | Ingenua | $`\hat\rho`$ | RM | $`\delta + \bar\eta`$ | $`\bar\eta`$ | $`\delta`$ | Pares |
|---|---|---|---|---|---|---|---|
| ≤ 24 meses entre partes | +1,39 [+0,79; +1,88] | 0,825 [+0,746; +0,894] | +0,44 [+0,20; +0,72] | +1,82 [+1,27; +2,32] | +2,11 [+1,86; +2,40] | -0,28 [-0,86; +0,25] | 199 |
| > 24 meses entre partes | +0,10 [-0,68; +0,83] | 0,892 [+0,773; +1,018] | +0,30 [-0,05; +0,61] | +0,40 [-0,48; +1,19] | +2,20 [+1,96; +2,45] | -1,80 [-2,67; -0,97] | 165 |
| mismo estudio | +1,15 [+0,68; +1,63] | 0,867 [+0,773; +0,958] | +0,35 [+0,11; +0,63] | +1,51 [+1,01; +2,01] | +2,09 [+1,88; +2,32] | -0,58 [-1,10; -0,06] | 268 |
| cambio de estudio | -0,17 [-1,05; +0,73] | 0,830 [+0,697; +0,929] | +0,42 [+0,14; +0,80] | +0,25 [-0,64; +1,12] | +2,39 [+2,05; +2,73] | -2,13 [-3,02; -1,23] | 96 |
| con película u OVA en el medio | +0,53 [-0,25; +1,28] | 0,817 [+0,615; +1,026] | +0,60 [-0,08; +1,33] | +1,13 [+0,14; +2,07] | +2,18 [+1,82; +2,61] | -1,05 [-2,24; +0,10] | 64 |

## Supuesto A5: cadenas

Con calidad constante en la franquicia, $`\mathrm{Corr}(\Delta_t, \Delta_{t+1}) = -1/2`$.

- Cine: -0,231 (214 pares de diferencias consecutivas)
- Anime: -0,050 (130 pares de diferencias consecutivas)

## Contraste con las predicciones prerregistradas

| Predicción | Resultado |
|---|---|
| 1. En cine, ingenua < 0 y la explica sobre todo la RM | Ingenua -0,53 ✅, pero RM = +0,00 explica el 0% de la caída ❌ |
| 2. En anime, ingenua > 0 y la explica sobre todo $`\bar\eta`$ | Ingenua +0,80 ✅ y $`\bar\eta =`$ +2,17 es el término más grande ✅ |
| 3. $`\bar\eta`$ mayor en anime que en cine | No se puede contrastar: en cine $`\bar\eta`$ no está identificada (no hay notas por usuario ni de la crítica) |
| 4a. $`\mathrm{RM}_{\text{cine}} \approx 0{,}4`$ | +0,00 [-0,01; +0,01] ❌ (mucho menor: $`\hat\rho =`$ 0,89, no ~0,6) |
| 4b. $`\bar\eta_{\text{anime}} \approx 5`$ | +2,17 [+1,99; +2,37] ❌ (mismo signo, menos de la mitad) |
| 4c. $`\delta_{\text{cine}} \in [-0{,}3;\ 0{,}1]`$ | $`\delta \le`$ -0,52 ❌ (más negativo) |
| 4d. $`\delta_{\text{anime}} \in [-3;\ 1]`$ | -0,98 [-1,48; -0,51] ✅ |
