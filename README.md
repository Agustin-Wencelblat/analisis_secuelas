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

$$
Y_{i1} = \theta_i + \varepsilon_{i1}, \qquad
Y_{i2} = \theta_i + \delta + \varepsilon_{i2} + \eta_i, \qquad
S_i = \mathbf{1}\{\text{la obra recibe secuela}\}
$$

donde $\delta$ es el efecto de ser secuela, $\eta_i \geq 0$ la inflación por autoselección de quienes puntúan la segunda parte y $S_i$ depende de $Y_{i1}$ y de la popularidad. La diferencia observada se descompone como

$$
\mathbb{E}[Y_{i2} - Y_{i1} \mid S_i = 1]
= \delta
+ \underbrace{\mathbb{E}[\eta_i \mid S_i = 1]}_{\text{autoselección }(+)}
- \underbrace{\mathbb{E}[\varepsilon_{i1} \mid S_i = 1]}_{\text{regresión a la media }(-)}
$$

Con errores normales, $\mathbb{E}[\varepsilon_{i1} \mid Y_{i1}] = (1 - \rho)(Y_{i1} - \mu)$, con

$$
\rho = \frac{\sigma^2_\theta}{\sigma^2_\theta + \sigma^2_\varepsilon}.
$$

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
4. Magnitudes esperadas: <!-- TODO: completar antes de la Fase 1 --> $\mathrm{RM}_{\text{cine}} \approx$ [ ] puntos; $\bar\eta_{\text{anime}} \approx$ [ ] puntos; $|\delta| <$ [ ] puntos en ambos.

Si las predicciones no se cumplen, el resultado igual vale: la descomposición dice cuánto pesa cada sesgo.

## Plan de análisis

**Estrategias principales**

1. **Regresión de pares.** La selección actúa sobre el regresor $Y_1$, así que la regresión de $Y_2$ sobre $Y_1$ entre las obras con secuela no queda sesgada:
   $$\mathbb{E}[Y_{i2} \mid Y_{i1}, X_i, S_i = 1] = \mu(X_i) + \delta + \bar\eta + \rho\,\bigl(Y_{i1} - \mu(X_i)\bigr)$$
   La pendiente estima $\rho$ y la ordenada estima $\delta + \bar\eta$. La media $\mu(X_i)$ se condiciona a género, año y popularidad, y se estima con todas las obras, tengan secuela o no. Errores estándar agrupados por franquicia.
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

## Datos

| Fuente | Qué aporta | Límites |
|---|---|---|
| [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/) | Títulos, notas, votos, directores | Solo uso personal y no comercial; las notas son una foto actual, sin historia |
| [Wikidata](https://www.wikidata.org/wiki/Property:P156) (SPARQL) | Cadenas de secuelas en cine (P155/P156), cruzadas con IMDb (P345) | Cobertura irregular; se valida a mano |
| [AniList GraphQL API](https://docs.anilist.co/) | Relaciones secuela/precuela, notas, popularidad, estudio, listas públicas de usuarios | Límite de requests; todo se cachea y se descarga en lotes |

Los datos crudos no se suben al repo. Las listas de usuarios se usan solo de forma agregada y no se publican nombres de usuario.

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

## Cómo reproducir

<!-- TODO: completar cuando exista el pipeline -->

