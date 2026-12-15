# Fase 3: ¿por qué las secuelas son peores? Prerregistro

Despues de haber determinado que las secuelas son peores durante las fases 1 y 2, resulta logico preguntarse por qué es que esto ocurre. La idea de esta parte "bonus" es exactamente esto, hacer un analisis (usando NLP) sobre reviews de distintas obras para determinar los motivos detras de la baja de nota. Las fases 1 y 2 mostraron que ser secuela baja la nota: al menos 0,52 puntos en cine y 0,98 sobre 100 en anime, una vez descontadas la regresión a la media y la autoselección. Esta fase busca **qué cambia en cómo se habla de una secuela** y **qué de eso va junto con las caídas más grandes**.

## Qué se puede concluir y qué no

Una review dice la razón que da quien la escribe, no la causa de la nota. Este análisis describe atribuciones: de qué se queja la gente cuando una secuela le gusta menos. No prueba que cambiar esa dimensión hubiera evitado la caída.

Tres límites conocidos de antemano:

- **Efecto halo.** Una obra que gusta menos recibe más críticas en todas las dimensiones a la vez. Por eso el análisis principal compara la **composición** de las críticas, no su nivel, y contrasta con un grupo de comparación.
- **Comparación con la anterior.** Las reviews de una secuela comparan con la primera parte casi por definición. Esa comparación se codifica aparte y no se mezcla con las dimensiones.
- **Quién escribe.** Los que escriben reviews no son los que puntúan, y en la secuela escriben sobre todo los que siguieron. Esa autoselección no se puede corregir en el texto.

## Fuentes

| Medio | Fuente | Qué se usa |
| --- | --- | --- |
| Cine | [MovieLens Tag Genome 2021](https://grouplens.org/datasets/movielens/tag-genome-2021/) (GroupLens) | Relevancia de tags por película (`scores/glmer.csv`) y reviews de IMDb (`raw/reviews.json`), enlazadas por el ID de IMDb de `raw/metadata.json` |
| Anime | API de AniList | Reviews de usuarios (`Page.reviews(mediaId)`) con texto y puntaje |

Los datos quedan en `data/` y no se publican. El repo solo tiene agregados.

## Muestra

- **Cine:** las películas de los pares de la muestra principal y las películas de control (la siguiente película original del mismo director, 663 pares). Por película se guardan hasta 40 reviews elegidas al azar (semilla 2027) y se codifican las 10 primeras de ese orden con al menos 200 caracteres.
- **Anime:** las temporadas de los pares principales y programados, sin los pares reordenados. Se bajan hasta 200 reviews por temporada y se codifican hasta 20, elegidas al azar, con al menos 200 caracteres.
- Una obra entra al análisis de reviews si tiene **al menos 3 reviews codificadas**. Un par entra si las dos partes cumplen.
- El análisis del vínculo con la caída (sección C) se hace en un medio solo si hay **al menos 150 pares**. Si no, se reporta solo la parte descriptiva.

## Libro de códigos

Cada review se codifica con un modelo de lenguaje local (Ollama, `qwen2.5:14b`, temperatura 0), con salida en un esquema JSON fijo. El modelo no sabe si la obra es una secuela.

| Campo | Valores | Qué cubre |
| --- | --- | --- |
| `historia` | −1, 0, +1 | Trama, guion, desarrollo y coherencia de la historia |
| `personajes` | −1, 0, +1 | Personajes, su desarrollo y las actuaciones o voces |
| `novedad` | −1, 0, +1 | Originalidad frente a repetición, fórmula o "más de lo mismo" |
| `ritmo` | −1, 0, +1 | Ritmo, duración, relleno, apuro o lentitud |
| `realizacion` | −1, 0, +1 | Imagen, animación, efectos, fotografía, dirección, música, producción |
| `final` | −1, 0, +1 | Final, desenlace o cierre |
| `comparacion` | peor, igual, mejor, no | Si compara con una entrega anterior de la misma franquicia, y en qué sentido |
| `comercial` | sí, no | Si dice que la obra existe para sacar plata, que sobra o que exprime la franquicia |
| `general` | −1, 0, +1 | Veredicto general de la review |

−1 es una crítica, +1 un elogio y 0 que no se menciona o que la opinión es mixta.

**Validación.** Antes de codificar todo, se codifican a mano y a ciegas 60 reviews (30 por medio, mitad originales y mitad secuelas). Para cada campo se calcula el kappa de Cohen entre la codificación manual y la del modelo (ponderado linealmente en los campos de −1 a +1). **Un campo se usa solo si su kappa es al menos 0,60**; si no, se reporta como no confiable. En anime hay además un control externo: la correlación entre `general` y el puntaje que la propia review le pone a la obra.

## Medidas

**Por obra y dimensión** $`k`$: la proporción de reviews que critican ($`c_k`$), la que elogia ($`e_k`$) y el balance $`n_k = e_k - c_k`$.

**Por par:** el cambio de la secuela respecto de la original, $`\Delta n_k = n_k^{(2)} - n_k^{(1)}`$, y lo mismo con $`c_k`$.

**Tags de cine:** cada concepto es el promedio de la relevancia (0 a 1) de los tags de su lista que existan en el Tag Genome:

| Concepto | Tags |
| --- | --- |
| `franquicia` (control) | franchise, sequel, sequels, series |
| `formula` | predictable, cliche, formulaic, unoriginal |
| `original` | original |
| `espectaculo` | cgi, special effects, big budget, action packed, explosions |
| `guion_flojo` | plot holes, bad plot, bad script, stupid, silly |
| `actuacion` | good acting, great acting |
| `lento` | slow, boring, too long |

La relevancia del Tag Genome se calcula en parte con los ratings de las películas, así que los conceptos que valoran (como `formula` o `guion_flojo`) arrastran parte de la nota. Por eso el contraste con el grupo de control es el resultado principal y no el cambio en bruto.

## Análisis

Intervalos al 95 % por bootstrap de franquicias (2.000 réplicas), como en la fase 2.

**A. Qué cambia en los tags (cine).** Para cada concepto, el cambio medio de la original a la secuela y de la original a la siguiente película original del mismo director, sobre los mismos pares. El resultado es la diferencia entre los dos: lo que cambia en la secuela por encima de lo que cambia el director de una película a otra.

**B. Qué cambia en las reviews (cine y anime).**

1. *Perfil.* $`\overline{\Delta n_k}`$ por dimensión.
2. *Composición de las críticas de más.* De las críticas que la secuela recibe por encima de la original, qué parte va a cada dimensión: $`\overline{\Delta c_k} / \sum_j \overline{\Delta c_j}`$. En cine se compara con la misma composición para la siguiente película original del director. Esto no depende del nivel de las críticas, así que el halo pesa menos. La composición solo se calcula si la secuela recibe claramente más críticas que la original, es decir, si el intervalo del total no incluye el 0; si no, se reporta como no definida.
3. *Comparación explícita.* Entre las reviews de secuelas que comparan con la entrega anterior, proporción que dice que es peor, igual o mejor. La proporción de reviews de obras que no son secuela de nada que "comparan" se reporta como tasa de falsos positivos.
4. *Motivo comercial.* Proporción de reviews con `comercial = sí`, en secuelas y en originales.
5. *Cambio de estudio (anime).* Diferencia en $`\overline{\Delta c}`$ de `realizacion` entre los pares con y sin cambio de estudio.

**C. Qué va junto con la caída.** Para cada par, la parte de la caída que no explica la calidad heredada, con los $`\hat\rho`$ y $`\mu(X)`$ principales de la fase 2:

```math
y_i = d_{i2} - \hat\rho\, d_{i1}
```

En anime se le resta además la autoselección del par, $`\hat\eta_i`$, en los pares con al menos 30 usuarios que siguieron. Se ajusta

```math
y_i = \alpha + \sum_k \beta_k\, \Delta n_{ik} + u_i
```

con las seis dimensiones estandarizadas. La parte de la caída media que acompaña a cada dimensión es $`\beta_k\, \overline{\Delta n_k} / \bar y`$. Por el halo, los $`\beta_k`$ se leen como asociación, y la pregunta es cuál pesa más, no si son distintos de cero. En cine se repite con los conceptos del Tag Genome.

## Predicciones

| # | Predicción | Se cumple si |
| --- | --- | --- |
| P1 | **Control.** El concepto `franquicia` sube en las secuelas y no en la siguiente película del director | La diferencia es positiva y su intervalo no incluye el 0 |
| P2 | **Novedad, en tags.** En las secuelas sube `formula` y baja `original` más que en la siguiente película del director | Las dos diferencias tienen el signo predicho y su intervalo no incluye el 0 |
| P3 | **Novedad, en reviews.** `novedad` es la dimensión con el $`\overline{\Delta n_k}`$ más negativo, en cine y en anime | Es la más negativa de las seis en cada medio |
| P4 | **Composición.** `novedad` e `historia` juntas se llevan más de la mitad de las críticas de más de las secuelas | Su proporción conjunta supera 0,5 en cada medio |
| P5 | **Novedad, específica de las secuelas (cine).** En la composición de las críticas de más, `novedad` pesa más en las secuelas que en la siguiente película del director | La diferencia es positiva y su intervalo no incluye el 0 |
| P6 | **Comparación explícita.** Entre las reviews de secuelas que comparan, "peor" supera a "mejor" en los dos medios, y la proporción de "peor" es menor en anime que en cine | Las tres desigualdades se cumplen |
| P7 | **Cambio de estudio (anime).** Las críticas a `realizacion` suben más cuando cambia el estudio | La diferencia es positiva y su intervalo no incluye el 0 |
| P8 | **Vínculo con la caída.** En la sección C, `novedad` tiene el coeficiente estandarizado más grande de las seis dimensiones | Exploratoria: se reporta, pero no cuenta como prueba |

Si P1 falla, la medida de tags no sirve y la sección A se reporta como no concluyente.

## Desvíos del plan

Cualquier cambio respecto de este documento se anota acá, con fecha y motivo, antes de mirar los resultados que afecta.