# ¿Las secuelas son peores?

Cuando una película o un anime recibe una segunda parte, ¿es cierto que la calidad baja de verdad, o la caída que vemos es un efecto de cómo se eligen las obras que reciben secuela y de quiénes las puntúan?

En este proyecto vamos a analizar este fenomeno, separando la diferencia de nota entre una obra y su secuela en tres partes: el efecto real de ser secuela, la **regresión a la media** y la **autoselección de la audiencia**. Usa datos de IMDb, Wikidata y AniList.

---

## La idea

Dos sesgos contaminan la comparación ingenua entre una obra y su secuela, y tiran en direcciones opuestas:

1. **Regresión a la media (−).** Solo reciben secuela las obras a las que les fue muy bien, y parte de ese éxito es propio de esa entrega y no se hereda. Aunque hacer una secuela no cambiara nada, la segunda parte puntuaría peor en promedio.
2. **Autoselección de quienes puntúan (+).** La segunda parte la miran sobre todo quienes disfrutaron la primera, así que su nota sale inflada respecto de lo que opinaría un espectador cualquiera.

Si en el cine domina el primer sesgo y en el anime el segundo, un mismo modelo explica dos creencias populares que se contradicen: "las secuelas son peores" y "las temporadas tardías son las mejores".

## Modelo

Para la franquicia $i$, sea $\theta_i$ su calidad persistente (lo que comparten las dos partes) y $\varepsilon_{it}$ lo propio de la entrega $t$:

```math
Y_{i1} = \theta_i + \varepsilon_{i1}, \qquad
Y_{i2} = \theta_i + \delta + \varepsilon_{i2} + \eta_i, \qquad
S_i = \mathbf{1}\{\text{la obra recibe secuela}\}
```

donde $\delta$ es el efecto de ser secuela, $\eta_i \geq 0$ la inflación por autoselección de quienes puntúan la segunda parte y $S_i$ depende de $Y_{i1}$ y de la popularidad. La diferencia observada se descompone como

```math
\mathbb{E}[Y_{i2} - Y_{i1} \mid S_i = 1]
= \delta
+ \underbrace{\mathbb{E}[\eta_i \mid S_i = 1]}_{\text{autoselección }(+)}
- \underbrace{\mathbb{E}[\varepsilon_{i1} \mid S_i = 1]}_{\text{regresión a la media }(-)}
```

Con errores normales, $\mathbb{E}[\varepsilon_{i1} \mid Y_{i1}] = (1 - \rho)(Y_{i1} - \mu)$, con

```math
\rho = \frac{\sigma^2_\theta}{\sigma^2_\theta + \sigma^2_\varepsilon}.
```

Algo importante para notar es que la descomposición depende del modelo: $\delta$ es lo que queda una vez descontados los dos sesgos que se miden, no el efecto causal de hacer una secuela. Las implicancias testeables del modelo (la pendiente $\rho - 1$, la correlación de diferencias en cadenas y el tamaño de $\eta$ según qué tanto depende la secuela de la original) se verifican con los datos.

## Supuestos

La descomposición es una identidad, pero estimar cada término requiere los supuestos de abajo. Para cada uno se indica qué pasa si falla y cómo se pone a prueba; la simulación en `sim/` corre cada estimador con cada supuesto violado a propósito y reporta el sesgo resultante.

**A1. Lo propio de la secuela no es predecible al decidirla.**
$\mathbb{E}[\varepsilon_{i2} \mid S_i = 1] = 0$. Los efectos sistemáticos (por ejemplo, más presupuesto para la secuela de un éxito) quedan absorbidos en $\delta$.

**A2. Selección sobre observables.**
$S_i \perp (\theta_i, \varepsilon_{i2}, \eta_i) \mid Y_{i1}, X_i$, donde $X_i$ incluye género, año y popularidad. Bajo A2, seleccionar por el regresor no sesga la regresión:
$\mathbb{E}[Y_{i2} \mid Y_{i1}, X_i, S_i = 1] = \mathbb{E}[Y_{i2} \mid Y_{i1}, X_i]$.
*Si falla* (por ejemplo, ventas o material original disponible que predicen $\theta_i$ más allá de $Y_{i1}$), la secuela sale mejor de lo esperado y el sesgo va hacia $\delta > 0$. *Control:* análisis de sensibilidad a selección sobre no observables.

**A3. La nota observada es la nota con la que se decidió.**
Las fuentes dan una foto actual, no la nota del momento de la decisión. Si $Y_{i1}^{\text{hoy}} \neq Y_{i1}^{\text{entonces}}$, la selección es sobre una versión ruidosa del regresor y A2 deja de valer exactamente. *Control:* simular el sesgo en función de cuánto se movió la nota; controlar por la edad de la obra al momento de medir.

**A4. El efecto de ser secuela y la autoselección no dependen de $Y_{i1}$.**
En general, la pendiente de la regresión de pares es

```math
\rho + \frac{\mathrm{Cov}(\delta_i + \eta_i,\, Y_{i1})}{\mathrm{Var}(Y_{i1})},
```

que solo coincide con $\rho$ bajo A4. Es plausible que falle: una original mejor retiene más público (menor $\eta_i$) y recibe más presupuesto (mayor $\delta_i$). *Control:* la comparación dentro del mismo usuario estima $\eta$ sin pasar por la pendiente.
**A5. Calidad persistente constante dentro de la franquicia.**
$\theta_i$ no cambia entre entregas. Con pares da igual; en cadenas de tres o más es testeable: si vale, las diferencias consecutivas $\Delta_t = Y_{t+1} - Y_t$ cumplen $\mathrm{Corr}(\Delta_t, \Delta_{t+1}) = -\tfrac{1}{2}$. Si la calidad deriva ($\theta_t = \theta_{t-1} + u_t$), la correlación queda en $(-\tfrac{1}{2}, 0)$ y su valor indica qué parte de los shocks es permanente.

**A6. Relación lineal.**
$\mathbb{E}[Y_{i2} \mid Y_{i1}, X_i]$ es lineal en $Y_{i1}$. No hace falta normalidad; la forma cerrada con errores normales es solo para motivar. *Control:* revisar los residuos cerca del techo de la escala y probar una especificación flexible (splines).

### Qué se identifica en cada caso

| | Bajo A1–A6 | Sin datos por usuario |
|---|---|---|
| **Anime** | $\rho$, $\bar\eta$ y $\delta$ por separado | — |
| **Cine** | $\rho$ y $\delta + \bar\eta$ | Como $\eta \geq 0$, $\delta + \bar\eta$ es una **cota superior** de $\delta$ |

En cine, $\delta$ se reporta como cota salvo que la comparación entre la nota del público y la de la crítica sea creíble; en ese caso pasa de chequeo de robustez a estimación principal.

## Estimandos

| Símbolo | Qué es |
|---|---|
| $\Delta_{\text{ingenua}}$ | $\mathbb{E}[Y_{i2} - Y_{i1} \mid S_i = 1]$: la comparación directa |
| $\rho$ | Fracción de la varianza de la nota que persiste entre entregas de una franquicia |
| $\mathrm{RM}$ | $\mathbb{E}[\varepsilon_{i1} \mid S_i = 1]$: la caída esperada solo por regresión a la media |
| $\bar\eta$ | $\mathbb{E}[\eta_i \mid S_i = 1]$: la inflación por autoselección |
| $\delta$ | El efecto de ser secuela, una vez descontados los dos sesgos |

Todos se reportan por separado para **cine** y **anime**, con intervalos de confianza y en puntos de la escala de cada fuente (IMDb 1–10, AniList 0–100), además de en desvíos estándar para poder compararlos.

## Predicciones

Escritas antes de ver los datos:

1. En cine, $\Delta_{\text{ingenua}} < 0$, y la mayor parte se explica por $\mathrm{RM}$.
2. En anime, $\Delta_{\text{ingenua}} > 0$, y la mayor parte se explica por $\bar\eta$.
3. $\bar\eta$ es mayor en anime que en cine, porque una segunda temporada casi no se puede ver sin haber visto la primera.
4. Magnitudes esperadas:
   - $`\mathrm{RM}_{\text{cine}} \approx 0{,}4`$ puntos (escala IMDb, 1–10);
   - $`\bar\eta_{\text{anime}} \approx 5`$ puntos (escala AniList, 0–100);
   - $`\delta \in [-0{,}3;\ 0{,}1]`$ en cine (escala IMDb) y $`\delta \in [-3;\ 1]`$ en anime (escala AniList).

Si las predicciones no se cumplen, el resultado igual vale: la descomposición dice cuánto pesa cada sesgo.

## Plan de análisis

**Estrategias principales**

1. **Regresión de pares.** La selección actúa sobre el regresor $Y_1$, así que la regresión de $Y_2$ sobre $Y_1$ entre las obras con secuela no queda sesgada:

   ```math
   \mathbb{E}[Y_{i2} \mid Y_{i1}, X_i, S_i = 1] = \mu(X_i) + \delta + \bar\eta + \rho\,\bigl(Y_{i1} - \mu(X_i)\bigr)
   ```

   La pendiente estima $\rho$ (bajo A4) y la ordenada estima $\delta + \bar\eta$. En anime, la estrategia 2 separa los dos términos; en cine, $\delta + \bar\eta$ se reporta como cota superior de $\delta$. La media $\mu(X_i)$ se condiciona a género, año y popularidad, y se estima con todas las obras, tengan secuela o no. Errores estándar agrupados por franquicia.
2. **Comparación dentro del mismo usuario (anime).** Con las listas públicas de AniList, se comparan las notas de cada usuario que puntuó las dos partes. Esto elimina el cambio de composición del público, pero introduce una regresión a la media a nivel usuario (sigue quien puntuó alto la primera parte). Se corrige con el mismo truco de la regresión de pares, evaluando en la media de *todos* los que puntuaron la parte 1. La diferencia $\bar Y_1^{\text{siguen}} - \bar Y_1^{\text{todos}}$ da una medida directa de la autoselección.

**Estrategias de robustez** (si alcanza el tiempo)

3. Secuelas encargadas antes del estreno de la original (filmadas juntas, producciones *back-to-back*, anime de dos cours anunciados desde el inicio): sin selección por la recepción, $\mathrm{RM} \approx 0$.
4. Siguiente obra **original** del mismo director o estudio después del éxito: pasa por la misma selección pero no es secuela.
5. Diferencia entre la nota del público y la de la crítica en cine, $(\Delta Y^{\text{público}}) - (\Delta Y^{\text{crítica}})$, para aislar $\bar\eta$.
6. Mitades de una misma temporada como cota superior de $\rho$.

**Heterogeneidad:** cambio de estudio, tiempo entre partes y material original terminado o en curso.

## Validación con simulación

Antes de tocar datos reales, cada estimador se prueba sobre datos simulados con el modelo de arriba y parámetros conocidos ($\delta$, $\rho$, $\eta$). Los tests en `sim/` comprueban que:

- el estimador ingenuo está sesgado en la dirección y magnitud que predice la teoría;
- la regresión de pares recupera $\rho$ y $\delta + \bar\eta$;
- la comparación dentro del usuario, con la corrección, recupera $\bar\eta$.

La simulación también fija cuántos pares hacen falta para cada estimación.

## Criterio de viabilidad (Fase 0)

El proyecto sigue a la Fase 1 si se cumple esto, **sin importar qué muestre el resultado preliminar**:

- [ ] ≥ 150 pares de cine y ≥ 150 de anime (temporadas TV de la línea principal) después de limpiar
- [ ] tasa de error de las cadenas de Wikidata < 10 % en una muestra validada a mano
- [ ] una noche de descarga de AniList alcanza para juntar varios miles de usuarios con las dos partes puntuadas en ≥ 20 franquicias
- [ ] la simulación muestra que con esos tamaños los intervalos son útiles

Si algo falla, se ajusta el alcance (por ejemplo, solo cine o solo anime) y se anota en *Desvíos del plan*.

## Fase 1: datos

Las tablas finales están en `data/processed/` y se regeneran con los scripts (no se versionan). El diccionario de cada columna está en [docs/datos.md](docs/datos.md).

| Tabla | Contenido |
|---|---|
| `cine_pares` | Pares de películas consecutivas de una saga, con covariables |
| `cine_referencia` | Películas comparables que no son secuelas: población para estimar $`\mu(X)`$ |
| `cine_director` | Control: primera película posterior del director de la parte 1 que no es secuela |
| `anime_pares` | Pares de temporadas TV consecutivas, con covariables y distribución completa de puntajes de AniList |
| `anime_referencia` | Series TV comparables que no son secuela de otra |
| `anime_usuarios` | Una fila por (usuario, par) para cada usuario de la muestra que puntuó la parte 1 |
| `anime_usuarios_resumen` | Por par: usuarios que puntuaron la parte 1, cuántos siguieron y comparación con la distribución completa |

### Cómo reproducir

```bash
# Cine
python -m src.ingest.imdb
python -m src.ingest.wikidata
python -m src.viability.cine
python -m src.build.cine

# Anime
python -m src.ingest.anilist                          # catálogo (~25 min)
python -m src.viability.anime
python -m src.ingest.anilist estadisticas             # distribuciones de puntaje por obra
python -m src.ingest.anilist_usuarios --horas 8 --objetivo 30000   # repetir hasta llegar al objetivo
python -m src.build.anime
```

### Variable de resultado

- **Cine:** la nota de IMDb (1-10).
- **Anime:** `meanScore` de AniList (media simple de los puntajes, 0-100). `averageScore`, que está ponderado, se usa como sensibilidad.

### Muestra de usuarios de AniList

Los usuarios se eligen al azar por ID entre todas las cuentas, no a partir de las listas de cada serie: AniList solo deja ver las primeras 5.000 entradas de cada una, y esas sobrerrepresentan a usuarios muy activos (en la prueba de viabilidad, la mediana fue de 564 anime por lista).

De cada lote de 50 IDs al azar se piden, en una sola consulta paginada, sus entradas de las obras que forman pares (sin las pendientes). Los IDs que no existen y las listas privadas no devuelven nada. Así, para cada par, quienes puntuaron la parte 1 en la muestra son una muestra al azar de todos los que la puntuaron, que es lo que necesita la corrección dentro del usuario.

Se excluyen los usuarios que probablemente usan la escala de 3 caritas: ≥ 3 puntajes, todos en {35, 60, 85}, que es como AniList normaliza esa escala a 0-100.

### Resultado

**Cine.** 799 pares en la muestra principal y 118 secuelas tardías. La población de referencia tiene 31.978 películas, de las cuales ~2 % recibió

## Datos

| Fuente | Qué aporta | Límites |
|---|---|---|
| [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/) | Títulos, notas, votos, directores | Solo uso personal y no comercial; las notas son una foto actual, sin historia |
| [Wikidata](https://www.wikidata.org/wiki/Property:P156) (SPARQL) | Cadenas de secuelas en cine (P155/P156), cruzadas con IMDb (P345) | Cobertura irregular; se valida a mano |
| [AniList GraphQL API](https://docs.anilist.co/) | Relaciones secuela/precuela, notas, popularidad, estudio, listas públicas de usuarios | Límite de requests; todo se cachea y se descarga en lotes |

Los datos crudos no se suben al repo. Las listas de usuarios se usan solo de forma agregada y no se publican nombres de usuario.

### Reglas de inclusión

Fijadas antes de contar pares. Cada umbral se acompaña de un análisis de sensibilidad con un valor alternativo.

**Cine (IMDb + Wikidata)**

- **Par:** dos películas consecutivas de una cadena de Wikidata (P155/P156), ordenadas por **fecha de estreno**, no por cronología de la historia. Las precuelas cuentan como la parte siguiente.
- **Tipo:** `titleType = movie` en IMDb para las dos partes. Se excluyen cortos, películas para TV, documentales y especiales.
- **Fuera de la muestra principal:** remakes, reboots y spinoffs (no están unidos por P155/P156 dentro de la misma cadena).
- **Votos mínimos:** ≥ 1.000 votos en cada parte. Sensibilidad: ≥ 10.000.
- **Antigüedad:** la original se estrenó entre 1970 y 2020, para que haya habido tiempo de decidir una secuela.
- **Tiempo entre partes:** ≤ 10 años en la muestra principal. Las secuelas tardías (*legacy sequels*) se analizan como subgrupo, porque la decisión se tomó con información muy distinta.
- **Población de referencia para $\mu(X)$:** todas las películas que cumplen los mismos filtros de tipo, votos y año y que no son secuelas (primeras partes y obras únicas).
**Validación manual — qué cuenta como secuela.** Una película es secuela de otra si es una entrega oficial presentada como continuación de la misma franquicia, continúe o no la historia. Incluye las secuelas "solo de nombre", con personajes nuevos (*Open Water 2*, *47 Meters Down: Uncaged*). No cuentan los remakes, reboots, crossovers, spin-offs centrados en otro personaje ni los montajes del director. La continuidad narrativa se registra aparte y se usa como variable de heterogeneidad.

**Cómo se validó.** La primera pasada la hizo un modelo de lenguaje con búsqueda web, comentando cada fila y marcando los casos dudosos. El autor revisó todas las filas. Las muestras completas están en `reports/`.

**Anime (AniList)**

- **Par:** dos entradas unidas por una relación `SEQUEL`, las dos con `format = TV`. Se excluyen películas, OVAs, ONAs, especiales, recaps y `TV_SHORT`. Sensibilidad: incluir ONA.
- **Estado:** las dos partes con `status = FINISHED` y `averageScore` no nulo.
- **Popularidad mínima:** ≥ 1.000 usuarios en cada parte. Sensibilidad: ≥ 10.000.
- **Antigüedad:** la original empezó entre 2000 y 2020.
- **Continuaciones programadas:** si la parte siguiente empieza menos de 4 meses después de que termina la anterior (por ejemplo, un segundo cour), el par sale de la muestra principal y pasa a la estrategia de secuelas encargadas antes del estreno.
- **Población de referencia:** todos los anime TV que cumplen los mismos filtros y no son secuela de otra entrada TV.
- **Contenido adulto:** se excluyen las obras marcadas como adultas en AniList.

**Usuarios (AniList)**

- **Puntajes:** se normalizan con `score(format: POINT_100)`. El valor 0 significa "sin puntaje" y se excluye.
- **Formato:** se excluyen usuarios con escala de 3 puntos (`POINT_3`), demasiado gruesa.
- **Quiénes cuentan para la parte 1:** todos los que la puntuaron, con estado `COMPLETED` o `DROPPED`.
- **Quiénes cuentan para la parte 2:** los que puntuaron las dos partes.

**Validación**

- Se revisan a mano 30 pares por medio, elegidos al azar. Se cuenta como error un par que no es secuela, un orden equivocado o un tipo mal clasificado.
- Se reportan la tasa de error y su intervalo.

**Dependencia entre pares**

- Todos los pares de una cadena entran en la muestra; los errores estándar se agrupan por franquicia.

## Estructura

```
secuelas/
├── README.md
├── sim/                  # modelo, estimadores y tests contra parámetros conocidos
├── src/
│   └── ingest/           # imdb.py, wikidata.py, anilist.py (con caché)
├── data/
│   ├── raw/              # no versionado
│   └── cache/            # no versionado
└── notebooks/
    ├── 00_simulacion.ipynb
    └── 01_viabilidad.ipynb
```

## Fase 1: datos

Las tablas finales están en `data/processed/` (diccionario en [docs/datos.md](docs/datos.md)).

**Muestra de usuarios de AniList.** Los usuarios se eligen al azar por ID entre todas las cuentas, no a partir de las listas de cada serie: AniList solo deja ver las primeras 5.000 entradas de cada una, y esas sobrerrepresentan a usuarios muy activos (en la prueba de viabilidad, la mediana fue de 564 anime por lista). De cada lote de 50 IDs se piden, en una sola consulta paginada, sus entradas de las obras que forman pares (sin las pendientes). Así, para cada par, quienes puntuaron la parte 1 en la muestra son una muestra al azar de todos los que la puntuaron. Se excluyen los usuarios que probablemente usan la escala de 3 caritas (≥ 3 puntajes, todos en {35, 60, 85}). La representatividad se controla comparando la media de la parte 1 en la muestra con la distribución completa de puntajes que publica AniList.

**Variable de resultado.** En cine, la nota de IMDb (1-10). En anime, `meanScore` de AniList (media simple de los puntajes, 0-100); `averageScore` está ponderado y se usa como sensibilidad.

## Desvíos del plan

- **2026-12-07 — Pares de cine dentro de sagas, no de universos.** En Wikidata, "sigue a / seguido por" (P155/P156) también encadena películas que no son secuelas: el orden de un premio (las ganadoras del Goya) y los universos compartidos ordenados por estreno (DC, Star Wars con sus spin-offs). Los pares ahora se arman dentro de sagas: películas del mismo universo que comparten título. La regla se decidió sin mirar las notas. Su costo se mide validando a mano una muestra de los pares descartados (por ejemplo, pierde la saga de James Bond).
- **2026-12-08 — Definición amplia de secuela.** La convención original pedía continuidad narrativa o el mismo protagonista. Con esa definición, el error de la muestra principal fue 8/30 = 27 % (IC 95 %: 14–44 %); 6 de los 8 "errores" eran secuelas oficiales con personajes nuevos. Se adoptó la definición amplia (cualquier entrega oficial presentada como continuación) porque los tres mecanismos del proyecto (selección por el éxito de la original, regresión a la media y autoselección del público) actúan igual en esas secuelas. Con la definición amplia, el error es 2/30 = 7 % (IC 95 %: 2–21 %). La decisión se tomó después de ver la validación, pero sin mirar las notas. Se reportan las dos tasas.
- **2026-12-08 — Siglas en la regla del título.** "C.H.U.D." se partía en letras sueltas y no formaba saga con "C.H.U.D. II". Ahora las siglas con puntos se leen como una palabra.
- **2026-12-10 — Catálogo de AniList por ventanas de fecha.** AniList no permite más de 5.000 resultados por consulta, así que el catálogo se baja por año de estreno. Quedan afuera los anime sin fecha de inicio (anuncios sin estrenar).
- **2026-12-10 — Descarga de usuarios por lotes de entradas.** AniList cuenta cada alias de una consulta como un pedido, así que no se pueden filtrar usuarios de a muchos. En lugar de bajar listas completas, se piden las entradas de 50 usuarios al azar por consulta, solo de las obras de pares. La escala de 3 puntos, que el README excluía por formato, ahora se detecta por los valores de los puntajes.
- **2026-12-11 — Estrategias que no se pudieron hacer.** La diferencia entre la nota del público y la de la crítica (no hay datos de crítica abiertos y comparables) y las mitades de temporada (no se bajaron notas por episodio). En cine, $`\bar\eta`$ no está identificada y se reporta $`\delta + \bar\eta`$ como cota superior de $`\delta`$, como estaba previsto.
- **2026-12-11 — Pares de anime en orden de la historia.** 22 continuaciones programadas tenían la parte 2 estrenada antes que la 1 (precuelas enlazadas en orden de la historia). Se excluyen, como en cine.
- **2026-12-11 — $`\mu(X)`$ con popularidad.** La especificación prerregistrada condiciona en la popularidad, que se mide después del estreno y absorbe parte de la suerte de la original: con ella, la regresión a la media se anula por construcción. Se reportan también $`\mu(X)`$ sin popularidad y global; las conclusiones no cambian.
- **2026-12-11 — Variantes de $`\bar\eta`$ no prerregistradas.** Por tramos de 10 puntos (sin suponer linealidad) y controlando la exigencia de cada usuario. Las dos dan valores cercanos a la principal (2,20 y 1,89, contra 2,17).

## Limitaciones conocidas

- **Secuelas con títulos distintos.** La regla del título pierde secuelas cuyos títulos no se parecen: James Bond, *Seed of Chucky* → *Curse of Chucky*, *A Street Cat Named Bob* → *A Christmas Gift from Bob*. Según la validación, alrededor de un tercio de los pares descartados eran secuelas (10/30; IC 95 %: 19–51 %), unas 90 frente a las ~740 de la muestra. La pérdida no es al azar: afecta sobre todo a sagas con títulos propios en cada entrega.
- **Vínculos faltantes en Wikidata.** Algunas sagas empiezan tarde (Star Trek arranca en *First Contact*, Mission: Impossible en la segunda) porque faltan vínculos con las primeras películas.
- **Una entrega en otra saga altera el orden.** Si la regla deja una entrega en otra saga (*Red Dragon* en la de Hannibal Lecter), el par que la rodea saltea una parte.
- **Usuarios muy activos en la prueba.** La prueba de listas tomó usuarios de las primeras 100 páginas de series populares (límite de AniList); la mediana de entradas por lista fue 564. El diseño del muestreo para la Fase 1 tiene que tenerlo en cuenta.

## Cómo reproducir

pip install -r requirements.txt
python -m pytest sim            # estimadores contra parámetros conocidos
jupyter notebook notebooks/00_simulacion.ipynb

