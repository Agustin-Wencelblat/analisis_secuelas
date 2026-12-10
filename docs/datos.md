# Diccionario de datos

Tablas finales de la Fase 1, en `data/processed/` (no versionadas: se regeneran con los scripts).
Las notas de IMDb van de 1 a 10; las de AniList, de 0 a 100.

## Cine

### `cine_pares.parquet`

Una fila por par de películas consecutivas de una saga (`python -m src.build.cine`).

| Columna | Descripción |
|---|---|
| `grupo` | `principal` (≤ 10 años entre partes) o `tardia` (> 10 años; subgrupo aparte) |
| `franquicia` | ID de la saga: el `tconst` de su primera película. Agrupar errores estándar por esta columna |
| `universo` | ID del universo de Wikidata al que pertenece la saga |
| `parte` | Posición del par dentro de la saga (1 = partes 1 y 2) |
| `n_franquicia` | Películas en la saga |
| `tconst_k`, `titulo_k`, `anio_k` | ID de IMDb, título y año de la parte *k* (1 o 2) |
| `nota_k` | Nota de IMDb de la parte *k*: $Y_{ik}$ |
| `votos_k`, `log_votos_k` | Votos en IMDb y su logaritmo en base 10 |
| `duracion_k` | Duración en minutos |
| `generos_k` | Géneros de IMDb (hasta 3, separados por comas) |
| `directores_k` | IDs de IMDb de los directores |
| `decada_1` | Década de estreno de la parte 1 |
| `brecha_anios` | Años entre partes |
| `mismo_director` | Si las dos partes comparten algún director |
| `mismo_anio`, `vinculo_directo`, `reordenado`, `ramificada`, `ciclo`, `sagas_en_universo` | Banderas del armado de pares (ver `src/viability/cine.py`) |
| `serie_qid` | Serie de Wikidata (P179), si está cargada |
| `gen_*` | Una columna booleana por género frecuente de la parte 1 |

### `cine_referencia.parquet`

Películas que cumplen los mismos filtros (votos, años, género) y no son secuelas. Es la población para estimar $\mu(X)$ y el modelo de selección.
Columnas: `tconst`, `titulo`, `anio`, `decada`, `nota`, `votos`, `log_votos`, `duracion`, `generos`, `directores`, `tiene_secuela` y `gen_*`.

### `cine_director.parquet`

Para cada par de la muestra principal, la primera película posterior del director de la parte 1 que no es secuela de nada (con ≥ 1.000 votos y sin documentales). Es el control de la estrategia "siguiente obra original del director".

| Columna | Descripción |
|---|---|
| `tconst_1`, `tconst_2` | El par |
| `director` | Director en común (si la parte 1 tiene varios, el que hizo antes otra película) |
| `tconst_sig`, `titulo_sig`, `anio_sig`, `nota_sig`, `votos_sig` | La película siguiente |
| `brecha_sig` | Años entre la parte 1 y esa película |

## Anime

### `anime_pares.parquet`

Una fila por par de temporadas TV consecutivas (`python -m src.build.anime`).

| Columna | Descripción |
|---|---|
| `grupo` | `principal` o `programada` (la parte 2 empezó < 4 meses después del final de la 1) |
| `franquicia` | ID de la franquicia (componente conexa de las relaciones de secuela) |
| `parte` | Posición del par dentro de la franquicia |
| `id_k`, `titulo_k`, `titulo_en_k`, `anio_k` | ID de AniList, títulos y año de la parte *k* |
| `nota_k` | `averageScore` de AniList (ponderado, 0-100) |
| `nota_media_k` | `meanScore` de AniList (media simple de los puntajes, 0-100): $Y_{ik}$ |
| `popularidad_k`, `log_popularidad_k` | Usuarios con la obra en su lista, y su logaritmo |
| `episodios_k`, `fuente_k`, `estudio_k`, `generos_k` | Datos de la obra |
| `decada_1` | Década de la parte 1 |
| `brecha_meses` | Meses entre el final de la parte 1 y el inicio de la 2 |
| `mismo_estudio`, `via_puente`, `ramificada`, `reordenado` | Banderas (ver `src/viability/anime.py`) |
| `n_puntajes_k`, `media_dist_k`, `de_dist_k` | Distribución completa de puntajes de AniList: cantidad, media y desvío (agrupada de a 10 puntos, aproximada) |
| `estado_completed_k`, `estado_dropped_k`, … | Cuántos usuarios tienen la obra en cada estado |
| `retencion_completados` | `estado_completed_2 / estado_completed_1` (descriptiva; es endógena) |
| `gen_*` | Una columna booleana por género frecuente de la parte 1 |

### `anime_referencia.parquet`

Series TV que cumplen los mismos filtros y no son secuela de otra serie TV.
Columnas: `id`, `titulo`, `titulo_en`, `anio`, `decada`, `nota`, `nota_media`, `popularidad`, `log_popularidad`, `episodios`, `fuente`, `estudio`, `generos`, `tiene_secuela` y `gen_*`.

### `anime_usuarios.parquet`

Una fila por (usuario, par) para cada usuario de la muestra que puntuó la parte 1. Los usuarios se eligen al azar por ID entre todas las cuentas de AniList; se excluyen los que probablemente usan la escala de 3 caritas (ver `src/ingest/anilist_usuarios.py`).

| Columna | Descripción |
|---|---|
| `usuario` | ID de usuario de AniList |
| `franquicia`, `grupo`, `id_1`, `id_2` | El par |
| `r_1` | Puntaje del usuario a la parte 1 (0-100): $R_{u1}$ |
| `estado_1` | Estado de la parte 1 en su lista: `F` terminada, `D` abandonada, `C` viendo, `P` en pausa, `R` repitiendo |
| `r_2` | Puntaje a la parte 2 (0-100), o vacío si no la puntuó: $R_{u2}$ |
| `estado_2` | Estado de la parte 2, o vacío si no la tiene en la lista (o solo como pendiente: esas entradas no se descargan) |

### `anime_usuarios_resumen.parquet`

Por par: `n_puntuaron_1` (usuarios de la muestra que puntuaron la parte 1), `n_siguieron` (de esos, cuántos puntuaron la 2), `media_r1_muestra` y `media_dist_1` para comparar la muestra con la distribución completa.