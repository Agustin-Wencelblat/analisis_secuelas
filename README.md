# ¿Las secuelas son peores?

[![tests](https://github.com/Agustin-Wencelblat/analisis_secuelas/actions/workflows/tests.yml/badge.svg)](https://github.com/Agustin-Wencelblat/analisis_secuelas/actions/workflows/tests.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)

**Sí, y no es un artefacto estadístico.** Una vez descontadas la regresión a la media y la autoselección de quienes puntúan, la secuela queda por debajo de la original tanto en cine como en anime. Lo que sí resultó ser un artefacto es la creencia opuesta del anime, que las temporadas siguientes son mejores: la secuela sale mejor solo porque la puntúan los que disfrutaron la primera.

Datos de IMDb, Wikidata y AniList: 799 pares de películas y 453 pares de temporadas de anime, más los puntajes individuales de 17.742 usuarios de AniList elegidos al azar. Las predicciones se [escribieron y commitearon antes de bajar los datos](#predicciones-y-resultados).

![Descomposición de la diferencia de nota entre la secuela y la original, en cine y en anime](docs/figuras/descomposicion.png)

## Resumen

La diferencia de nota entre una obra y su secuela se descompone en tres términos (ver [El modelo](#el-modelo)):

```math
\underbrace{\mathbb{E}[Y_{i2} - Y_{i1} \mid S_i = 1]}_{\text{diferencia ingenua}}
= \underbrace{\delta}_{\text{efecto de ser secuela}}
+ \underbrace{\bar\eta}_{\text{autoselección}}
- \underbrace{\mathrm{RM}}_{\text{regresión a la media}}
```

| | Cine (IMDb, 1-10) | Anime (AniList, 0-100) |
|---|---|---|
| Diferencia ingenua | −0,53 [−0,59; −0,48] | +0,80 [+0,35; +1,23] |
| Persistencia entre entregas, $`\hat\rho`$ | 0,89 [0,82; 0,96] | 0,85 [0,79; 0,92] |
| Regresión a la media, $`\mathrm{RM}`$ | 0,00 [−0,01; +0,01] | +0,38 [+0,20; +0,59] |
| Autoselección, $`\bar\eta`$ | no identificada | +2,17 [+1,99; +2,37] |
| **Efecto de ser secuela, $`\delta`$** | **≤ −0,52** (cota superior) | **−0,98 [−1,48; −0,51]** |
| Pares (franquicias) | 799 (579) | 364 (253) |

Intervalos al 95 % por bootstrap de franquicias. En anime, la descomposición usa los 364 pares con al menos 30 usuarios que puntuaron las dos partes.

- **Cine:** la secuela cae medio punto de IMDb y casi nada de eso es regresión a la media. La calidad se hereda mucho entre entregas ($`\hat\rho \approx 0{,}89`$), así que la original no tenía "suerte" que perder. Como $`\bar\eta \ge 0`$, el efecto de ser secuela es de al menos medio punto hacia abajo, unos 0,45 desvíos estándar de las notas de IMDb.
- **Anime:** la secuela sale +0,8 puntos por encima, pero la autoselección suma +2,2. Descontada, la secuela es peor: alrededor de 1 punto sobre 100, unos 0,12 desvíos estándar. Este resultado depende algo de cómo se modela la nota esperable de cada obra: en dos especificaciones alternativas, $`\delta`$ da −0,5 y su intervalo toca el cero. El control con continuaciones programadas, que no depende de esa decisión, da −0,88 [−1,62; −0,22].
- **La regresión a la media importa mucho menos de lo esperado.** Donde la persistencia es menor, como en la película siguiente del director de la original, sí aparece (ver [Controles](#controles)).

## Las dos trampas

La comparación directa entre una obra y su secuela tiene dos sesgos que tiran en direcciones opuestas:

1. **Regresión a la media (−).** Solo reciben secuela las obras a las que les fue muy bien, y parte de ese éxito es propio de esa entrega y no se hereda. Aunque hacer una secuela no cambiara nada, la segunda parte puntuaría peor en promedio.
2. **Autoselección de quienes puntúan (+).** La segunda parte la miran sobre todo quienes disfrutaron la primera, así que su nota sale inflada respecto de lo que opinaría cualquier espectador de la primera.

La hipótesis de partida era que un mismo modelo explicaba dos creencias populares que se contradicen: en cine dominaría la regresión a la media ("las secuelas son peores") y en anime la autoselección ("las temporadas tardías son las mejores"). La segunda mitad se confirmó; la primera, no.

## Predicciones y resultados

Las predicciones se escribieron en el README del commit [`1f8efda`](https://github.com/Agustin-Wencelblat/analisis_secuelas/blob/1f8efda/README.md#predicciones) (7 de diciembre de 2026, 03:15). Los primeros datos se bajaron en [`d7449cd`](https://github.com/Agustin-Wencelblat/analisis_secuelas/commit/d7449cd), a las 16:03 de ese mismo día.

| Predicción | Resultado |
|---|---|
| 1. En cine, la diferencia ingenua es negativa y la explica sobre todo la regresión a la media | Negativa ✅, pero la regresión a la media no explica casi nada ❌ |
| 2. En anime, la diferencia ingenua es positiva y la explica sobre todo la autoselección | ✅ y ✅ |
| 3. La autoselección es mayor en anime que en cine | No se puede contrastar: en cine no hay notas por usuario |
| 4a. $`\mathrm{RM}_{\text{cine}} \approx 0{,}4`$ | 0,00 ❌ (la persistencia resultó ~0,89, no ~0,6) |
| 4b. $`\bar\eta_{\text{anime}} \approx 5`$ | 2,17 ❌ (mismo signo, menos de la mitad) |
| 4c. $`\delta_{\text{cine}} \in [-0{,}3;\ 0{,}1]`$ | $`\le -0{,}52`$ ❌ (más negativo) |
| 4d. $`\delta_{\text{anime}} \in [-3;\ 1]`$ | −0,98 ✅ |

## Controles

**La película siguiente del director (cine).** La siguiente película original del director de la parte 1 pasa por la misma selección por el éxito de la parte 1, pero no es secuela. Es una prueba de que el método detecta la regresión a la media cuando existe: esa película hereda menos de la original ($`\hat\rho = 0{,}63`$) y su caída se explica casi entera por regresión a la media. La secuela hereda mucho más, y su caída no.

![Control con la película siguiente del director](docs/figuras/control_director.png)

En esta comparación, la nota esperable de cada película, $`\mu(X)`$, se estima sin la popularidad; ver [Desvíos del plan](#desvíos-del-plan). La secuela queda 0,23 puntos [0,13; 0,33] por debajo de la película siguiente del director.

**Las continuaciones programadas (anime).** Cuando la parte 2 empieza menos de 4 meses después de que termina la 1 (por ejemplo, un segundo cour), no hubo selección por la recepción de la parte 1 y la regresión a la media es cero por diseño. En esos 112 pares, $`\delta = -0{,}88`$ [−1,62; −0,22], casi igual que en la muestra principal, por un camino independiente.

**Sensibilidad.** El detalle está en [`reports/fase2_resultados.md`](reports/fase2_resultados.md). En cine, $`\delta + \bar\eta`$ queda entre −0,46 y −0,62 en todas las variantes: tres especificaciones de $`\mu(X)`$, ≥ 10.000 votos y solo el primer par de cada saga. En anime, $`\bar\eta`$ queda entre 1,9 y 2,2 en todas las variantes: lineal, por tramos sin suponer linealidad, controlando la exigencia de cada usuario y con ≥ 100 usuarios que siguieron.

**Heterogeneidad.** En los dos medios, la secuela empeora más cuando pasa más tiempo entre partes. En anime, además, el cambio de estudio es donde más cae ($`\delta \approx -2{,}1`$).

![Heterogeneidad del efecto](docs/figuras/heterogeneidad.png)

**¿La calidad de una franquicia es constante?** Si lo fuera, las diferencias consecutivas en una cadena tendrían correlación $`-1/2`$. Las observadas son −0,23 en cine y −0,05 en anime: la calidad deriva de una entrega a otra, y buena parte de lo que cambia es permanente. Eso explica por qué la regresión a la media es tan chica.

## Fase 3: ¿por qué? (en curso)

Las fases anteriores muestran que las secuelas son peores; esta busca **qué cambia en cómo se habla de ellas**. El plan completo, con las predicciones, está en [`docs/prerregistro_fase3.md`](docs/prerregistro_fase3.md) y se commiteó antes de bajar los datos.

- **Cine:** relevancia de tags del [MovieLens Tag Genome 2021](https://grouplens.org/datasets/movielens/tag-genome-2021/) (por ejemplo, `predictable` u `original`) y una muestra de las reviews de IMDb que distribuye GroupLens con ese dataset.
- **Anime:** reviews de AniList.
- **Codificación:** un modelo de lenguaje local (Ollama, `qwen2.5:14b`) codifica cada review en seis dimensiones (historia, personajes, novedad, ritmo, realización y final) y anota si compara con la entrega anterior. No sabe si la obra es una secuela. Solo se usan los campos que coinciden con una codificación a mano a ciegas (kappa de al menos 0,60).
- **Contraste:** en cine, lo que cambia en la secuela se compara con lo que cambia en la siguiente película original del mismo director, como en el control de la fase 2.

Las reviews dicen la razón que da quien escribe, no la causa: el resultado son atribuciones, no efectos.

## El modelo

Para la franquicia $`i`$, sea $`\theta_i`$ su calidad persistente (lo que comparten las dos partes) y $`\varepsilon_{it}`$ lo propio de la entrega $`t`$:

```math
Y_{i1} = \theta_i + \varepsilon_{i1}, \qquad
Y_{i2} = \theta_i + \delta + \varepsilon_{i2} + \eta_i, \qquad
S_i = \mathbf{1}\{\text{la obra recibe secuela}\}
```

donde $`\delta`$ es el efecto de ser secuela, $`\eta_i \ge 0`$ la inflación por autoselección y $`S_i`$ depende de $`Y_{i1}`$ y de la popularidad. La regresión a la media es $`\mathrm{RM} = \mathbb{E}[\varepsilon_{i1} \mid S_i = 1]`$, y su tamaño depende de la persistencia

```math
\rho = \frac{\sigma^2_\theta}{\sigma^2_\theta + \sigma^2_\varepsilon}.
```

La descomposición depende del modelo: $`\delta`$ es lo que queda una vez descontados los dos sesgos que se miden, no el efecto causal de hacer una secuela.

### Cómo se estima cada término

**Regresión de pares (cine y anime).** La selección actúa sobre el regresor $`Y_1`$, así que la regresión de $`Y_2`$ sobre $`Y_1`$ entre las obras con secuela no queda sesgada:

```math
\mathbb{E}[Y_{i2} \mid Y_{i1}, X_i, S_i = 1] = \mu(X_i) + \delta + \bar\eta + \rho\,\bigl(Y_{i1} - \mu(X_i)\bigr)
```

La pendiente estima $`\rho`$, la ordenada estima $`\delta + \bar\eta`$ y $`\mathrm{RM} = (1 - \hat\rho)\,\bar d_1`$, donde $`\bar d_1`$ es el promedio de $`Y_1 - \mu(X)`$ entre las originales con secuela. La nota esperable $`\mu(X)`$ se estima con una regresión sobre toda la población de referencia (las obras comparables, tengan secuela o no), con década, géneros y popularidad.

**Comparación dentro del usuario (anime).** Para cada par, entre los usuarios que puntuaron las dos partes se ajusta $`R_{u2} = \alpha_i + b\,R_{u1}`$ con efectos fijos por par. La selección es sobre el regresor $`R_{u1}`$, así que $`b`$ no queda sesgada, y la autoselección es

```math
\eta_i = b\,\bigl(\bar R_{1}^{\,\text{siguieron}} - \bar R_{1}^{\,\text{todos}}\bigr).
```

Comparar directamente a cada usuario consigo mismo daría −1,60: elimina la autoselección pero suma una regresión a la media a nivel usuario, porque siguen los que puntuaron alto la parte 1.

**En cine no hay notas por usuario**, así que $`\bar\eta`$ no está identificada y $`\delta + \bar\eta`$ es una cota superior de $`\delta`$.

Los intervalos salen de un bootstrap que remuestrea franquicias enteras (2.000 réplicas), así que la dependencia entre pares de una misma saga queda contemplada.

### Supuestos

La descomposición es una identidad; estimar cada término requiere estos supuestos. La simulación en `sim/` corre cada estimador con cada supuesto violado a propósito y mide el sesgo ([`notebooks/00_simulacion.ipynb`](notebooks/00_simulacion.ipynb)).

- **A1. Lo propio de la secuela no es predecible al decidirla:** $`\mathbb{E}[\varepsilon_{i2} \mid S_i = 1] = 0`$. Los efectos sistemáticos, como más presupuesto para la secuela de un éxito, quedan dentro de $`\delta`$.
- **A2. Selección sobre observables:** a igual $`Y_{i1}`$ y $`X_i`$, la decisión de hacer la secuela no depende de la calidad. Si falla (por ejemplo, por ventas que predicen la calidad más allá de la nota), la secuela sale mejor de lo esperado: el sesgo va hacia $`\delta > 0`$, en contra de lo que se encontró. En la simulación es el supuesto que más pesa.
- **A3. La nota observada es la nota con la que se decidió.** Las fuentes dan una foto actual. Si la nota se movió desde la decisión, la selección es sobre una versión ruidosa del regresor; en la simulación, eso también sesga hacia $`\delta > 0`$.
- **A4. $`\delta`$ y $`\eta`$ no dependen de $`Y_{i1}`$.** Si fallan, la pendiente de la regresión de pares no es exactamente $`\rho`$. La comparación dentro del usuario estima $`\bar\eta`$ sin pasar por esa pendiente.
- **A5. Calidad persistente constante en la franquicia.** Es testeable en cadenas de tres o más entregas, y no se cumple: la calidad deriva (ver [Controles](#controles)). Con pares, no cambia la estimación.
- **A6. Relación lineal.** La versión por tramos de $`\bar\eta`$, que no la supone, da lo mismo (2,20 contra 2,17).

## Datos

| Fuente | Qué aporta | Límites |
|---|---|---|
| [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/) | Títulos, notas, votos, directores | Solo uso personal y no comercial; las notas son una foto actual |
| [Wikidata](https://www.wikidata.org/wiki/Property:P156) (SPARQL) | Cadenas de secuelas en cine (P155/P156), cruzadas con IMDb (P345) | Cobertura irregular; se valida a mano |
| [AniList GraphQL API](https://docs.anilist.co/) | Relaciones de secuela, notas, popularidad, estudio, listas públicas de usuarios | 30 pedidos por minuto; todo se descarga en lotes |

Los datos no se suben al repo: se regeneran con los scripts. Las listas de usuarios se usan solo de forma agregada; no se publican nombres ni IDs.

### Reglas de inclusión

Fijadas antes de contar pares; cada umbral tiene una sensibilidad con un valor alternativo.

**Cine.** Dos películas consecutivas por **fecha de estreno** dentro de una saga: películas del mismo universo de Wikidata que comparten título (ver [Desvíos del plan](#desvíos-del-plan)). Las dos tienen `titleType = movie` en IMDb y ≥ 1.000 votos (sensibilidad: ≥ 10.000), sin documentales, con la parte 1 estrenada entre 1970 y 2020. Muestra principal: ≤ 10 años entre partes; las secuelas tardías se analizan aparte.

**Anime.** Dos series TV unidas por una relación de secuela en AniList, atravesando películas, OVAs y especiales intermedios, ordenadas por fecha de estreno. Las dos tienen que estar terminadas, con nota, sin contenido adulto y con ≥ 1.000 usuarios (sensibilidad: ≥ 10.000), y la parte 1 tiene que haber empezado entre 2000 y 2020. Si la parte 2 empieza menos de 4 meses después de que termina la 1, el par es una continuación programada y va aparte.

**Qué cuenta como secuela.** Cualquier entrega oficial presentada como continuación de la misma franquicia, continúe o no la historia: incluye las secuelas "solo de nombre", como *Open Water 2*. No cuentan los remakes, reboots, crossovers, spin-offs centrados en otro personaje ni los montajes del director.

**Población de referencia.** Las obras que cumplen los mismos filtros y no son secuelas: 31.978 películas (~2 % recibió secuela) y 1.823 series TV (~24 %).

### Validación manual

Se revisaron a mano 30 pares al azar de cada medio. La primera pasada la hizo un modelo de lenguaje con búsqueda web, comentando cada fila y marcando las dudosas; el autor revisó todas las filas. Las muestras están en `reports/`.

| | Error en la muestra principal | Secuelas reales entre los pares descartados |
|---|---|---|
| Cine | 2/30 = 7 % (IC 95 %: 2–21 %) | 10/30 = 33 % (IC 95 %: 19–51 %) |
| Anime | 2/30 = 7 % (IC 95 %: 2–21 %) | — |

### Muestra de usuarios de AniList

Los usuarios se eligen **al azar por ID** entre todas las cuentas, no a partir de las listas de cada serie. AniList solo deja ver las primeras 5.000 entradas de cada lista, y esas sobrerrepresentan a usuarios muy activos. De cada lote de 50 IDs al azar se piden, en una sola consulta paginada, sus entradas de las obras que forman pares (sin las pendientes). Así, para cada par, quienes puntuaron la parte 1 en la muestra son una muestra al azar de todos los que la puntuaron.

Se consultaron 126.600 IDs. 30.000 cuentas tenían entradas de obras de pares, y 18.587 tenían algún puntaje. Se excluyeron 343 por probable escala de 3 caritas (≥ 3 puntajes, todos en {35, 60, 85}). De los 453 pares de anime, 411 tienen ≥ 30 usuarios que puntuaron la parte 1, y 364 tienen ≥ 30 que puntuaron las dos partes.

**Representatividad.** La media de la parte 1 en la muestra correlaciona 0,986 con la de la distribución completa que publica AniList, con una diferencia media de −0,73 puntos sobre 100.

## Reproducir

Probado con Python 3.14. Los tests corren en GitHub Actions con Python 3.12 y 3.14 en cada push.

```bash
pip install -r requirements.txt
pytest                                             # 98 tests

# Cine (~5 min)
python -m src.ingest.imdb
python -m src.ingest.wikidata
python -m src.viability.cine
python -m src.build.cine

# Anime (~25 min, más la descarga de usuarios: ~2 noches)
python -m src.ingest.anilist
python -m src.viability.anime
python -m src.ingest.anilist estadisticas
python -m src.ingest.anilist_usuarios --horas 8 --objetivo 30000   # repetir hasta llegar al objetivo
python -m src.build.anime

# Análisis (~1 min)
python -m src.analysis.run                         # reports/fase2_resultados.md
jupyter notebook notebooks/01_analisis.ipynb

# Fase 3: ¿por qué? (bajar a mano data/raw/genome_2021.zip, 1,8 GB, y tener Ollama con qwen2.5:14b)
python -m src.ingest.genome                        # tags y reviews de cine (~10 min)
python -m src.ingest.anilist_resenas               # reviews de anime (~45 min)
python -m src.porque.cobertura                     # reports/viabilidad_resenas.md
python -m src.porque.codificar prueba              # velocidad del modelo
python -m src.porque.codificar validacion          # muestra para codificar a mano
python -m src.porque.codificar kappa               # reports/validacion_resenas.md
python -m src.porque.codificar todo                # todas las reviews (horas; retoma si se corta)
python -m src.porque.analisis                      # reports/fase3_porque.md
```

El diccionario de las tablas finales (`data/processed/`) está en [`docs/datos.md`](docs/datos.md).

## Estructura

```
├── .github/workflows/         tests en cada push
├── docs/
│   ├── datos.md               diccionario de las tablas finales
│   ├── prerregistro_fase3.md  plan y predicciones de la fase 3
│   └── figuras/
├── sim/                       modelo generativo, estimadores y sus tests
├── src/
│   ├── config.py              rutas y reglas de inclusión
│   ├── ingest/                IMDb, Wikidata, AniList (catálogo, usuarios y reviews), Tag Genome
│   ├── viability/             armado de pares, reglas y reportes de viabilidad
│   ├── build/                 tablas finales con covariables
│   ├── analysis/              estimadores sobre datos reales y análisis completo
│   ├── porque/                fase 3: cobertura, codificación de reviews y análisis
│   └── tests/
├── notebooks/
│   ├── 00_simulacion.ipynb    validación de los estimadores con datos sintéticos
│   └── 01_analisis.ipynb      resultados
├── reports/                   viabilidad, validación manual, descarga y resultados
├── data/                      no versionado: raw, cache, interim, processed
├── pyproject.toml             metadatos, dependencias y configuración de pytest
└── LICENSE                    MIT
```

El proyecto tuvo tres fases: **viabilidad** (¿hay datos suficientes y bien armados?), **datos** (tablas finales y muestra de usuarios) y **análisis**. Cada fase tiene su reporte en `reports/`. La fase 3 (¿por qué?) repite el mismo esquema con tags y reviews.

## Limitaciones

- **En cine, $`\bar\eta`$ no está identificada.** Sin notas por usuario ni de la crítica, solo se puede dar una cota superior de $`\delta`$.
- **Secuelas con títulos distintos.** La regla del título pierde secuelas cuyos títulos no se parecen: James Bond, *Seed of Chucky* → *Curse of Chucky*. Según la validación, alrededor de un tercio de los pares descartados eran secuelas: unas 90, frente a las ~740 de la muestra. La pérdida no es al azar: afecta sobre todo a sagas con títulos propios en cada entrega.
- **Vínculos faltantes en Wikidata.** Algunas sagas empiezan tarde (Star Trek arranca en *First Contact*) y, si una entrega queda en otra saga (*Red Dragon* en la de Hannibal Lecter), el par que la rodea saltea una parte.
- **Las notas son una foto actual (A3).** La nota de IMDb es un promedio ponderado que se mide hoy, no cuando se decidió la secuela, y la popularidad también se mide después del estreno.
- **Hueco en los IDs de AniList.** Hay cuentas hasta ~1 millón y desde entre 5 y 7 millones, pero no en el medio. El sorteo es uniforme sobre todo el rango, así que cada cuenta existente tiene la misma probabilidad de entrar.
- **Representatividad de la muestra.** La diferencia de −0,73 puntos con la distribución completa es estadísticamente distinta de cero pero chica y casi constante entre pares, así que se cancela en las comparaciones dentro de la muestra.

## Desvíos del plan

- **2026-12-07 — Pares de cine dentro de sagas, no de universos.** En Wikidata, "sigue a / seguido por" (P155/P156) también encadena películas que no son secuelas: el orden de un premio (las ganadoras del Goya) y los universos compartidos ordenados por estreno (DC, Star Wars con sus spin-offs). Los pares ahora se arman dentro de sagas: películas del mismo universo que comparten título. La regla se decidió sin mirar las notas. Su costo se mide validando a mano una muestra de los pares descartados (por ejemplo, pierde la saga de James Bond).
- **2026-12-08 — Definición amplia de secuela.** La convención original pedía continuidad narrativa o el mismo protagonista. Con esa definición, el error de la muestra principal fue 8/30 = 27 % (IC 95 %: 14–44 %); 6 de los 8 "errores" eran secuelas oficiales con personajes nuevos. Se adoptó la definición amplia (cualquier entrega oficial presentada como continuación) porque los tres mecanismos del proyecto (selección por el éxito de la original, regresión a la media y autoselección del público) actúan igual en esas secuelas. Con la definición amplia, el error es 2/30 = 7 % (IC 95 %: 2–21 %). La decisión se tomó después de ver la validación, pero sin mirar las notas. Se reportan las dos tasas.
- **2026-12-08 — Siglas en la regla del título.** "C.H.U.D." se partía en letras sueltas y no formaba saga con "C.H.U.D. II". Ahora las siglas con puntos se leen como una palabra.
- **2026-12-10 — Catálogo de AniList por ventanas de fecha.** AniList no permite más de 5.000 resultados por consulta, así que el catálogo se baja por año de estreno. Quedan afuera los anime sin fecha de inicio (anuncios sin estrenar).
- **2026-12-10 — Descarga de usuarios por lotes de entradas.** AniList cuenta cada alias de una consulta como un pedido, así que no se pueden filtrar usuarios de a muchos. En lugar de bajar listas completas, se piden las entradas de 50 usuarios al azar por consulta, solo de las obras de pares. Cuentan como puntuaciones de la parte 1 todas las entradas con puntaje salvo las pendientes (el plan decía solo terminadas o abandonadas), y la escala de 3 puntos se detecta por los valores de los puntajes en vez de por el formato.
- **2026-12-11 — Estrategias que no se pudieron hacer.** La diferencia entre la nota del público y la de la crítica (no hay datos de crítica abiertos y comparables) y las mitades de temporada (no se bajaron notas por episodio). En cine, $`\bar\eta`$ no está identificada y se reporta $`\delta + \bar\eta`$ como cota superior de $`\delta`$, como estaba previsto.
- **2026-12-11 — Pares de anime en orden de la historia.** 22 continuaciones programadas tenían la parte 2 estrenada antes que la 1 (precuelas enlazadas en orden de la historia). Se excluyen, como en cine.
- **2026-12-11 — $`\mu(X)`$ con popularidad.** La especificación prerregistrada condiciona en la popularidad, que se mide después del estreno y absorbe parte de la suerte de la original: con ella, la regresión a la media se anula por construcción. Se reportan también $`\mu(X)`$ sin popularidad y global. En cine las conclusiones no cambian. En anime, $`\delta`$ pasa de −0,98 a −0,46 y −0,50, con intervalos que tocan el cero.
- **2026-12-11 — Variantes de $`\bar\eta`$ no prerregistradas.** Por tramos de 10 puntos (sin suponer linealidad) y controlando la exigencia de cada usuario. Las dos dan valores cercanos a la principal (2,20 y 1,89, contra 2,17).
- **2026-12-11 — Intervalos por bootstrap.** El plan decía errores estándar agrupados por franquicia; se usó un bootstrap que remuestrea franquicias enteras, que contempla la misma dependencia y da intervalos directos para los términos derivados ($`\mathrm{RM}`$, $`\delta`$).

## Licencia

El código está bajo licencia [MIT](LICENSE). La licencia no cubre los datos: los de IMDb son solo para uso personal y no comercial, y los de AniList se usan agregados, sin nombres ni IDs de usuarios. Por eso `data/` no está en el repo y se regenera con los scripts de [Reproducir](#reproducir).