"""Viabilidad de anime: pares de temporadas, reglas, reporte y prueba de listas de usuarios.

Uso (desde la raíz del repo, después de `python -m src.ingest.anilist`):
    python -m src.viability.anime              # pares + reporte + muestra para validar
    python -m src.viability.anime usuarios     # prueba de listas de usuarios (~5 min)
    python -m src.viability.anime validar      # resultado de la muestra ya completada
    python -m src.viability.anime --force      # regenera la muestra de validación

Salidas:
    data/interim/anime_pares.parquet        todos los pares, con banderas y si entran a la muestra
    data/interim/anime_referencia.parquet   población de referencia para mu(X)
    reports/viabilidad_anime.md             embudo, cobertura y criterio de viabilidad
    reports/validacion_anime.csv            30 pares al azar para revisar a mano
    reports/viabilidad_anime_usuarios.md    resultado de la prueba de usuarios

Cómo se arman los pares
-----------------------
1. Las relaciones SEQUEL y PREQUEL de AniList forman un grafo dirigido
   (de cada entrega a la siguiente).
2. Desde cada serie TV se recorre el grafo hacia adelante, atravesando
   películas, OVAs, ONAs y especiales, hasta la primera serie TV. Esa es la
   parte 2. Así, temporada 1 -> película -> temporada 2 da el par (1, 2).
3. Cada componente conexa del grafo es una franquicia (para agrupar errores).
4. Si la parte 2 empieza menos de 4 meses después de que termina la parte 1,
   el par es una "continuación programada" (por ejemplo, un segundo cour) y
   va a un grupo aparte, no a la muestra principal.

Como con el cine, el reporte no muestra diferencias de nota entre partes.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict, deque
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, REPORTS, AnimeRules as A
from src.ingest.anilist import (MEDIA_PATH, RELATIONS_PATH, AniListClient, AniListError,
                                fetch_user_list, sample_raters)
from src.viability.cine import _components, _fmt, _read_validation, _replace_line, wilson

PAIRS_PATH = DATA_INTERIM / "anime_pares.parquet"
REF_PATH = DATA_INTERIM / "anime_referencia.parquet"
REPORT_PATH = REPORTS / "viabilidad_anime.md"
USERS_REPORT_PATH = REPORTS / "viabilidad_anime_usuarios.md"
VALIDATION_PATH = REPORTS / "validacion_anime.csv"
VALIDATION_COLS = ["es_secuela", "orden_ok", "tipo_ok"]
ANILIST_URL = "https://anilist.co/anime/"


# ---------------------------------------------------------------------------
# Pares
# ---------------------------------------------------------------------------

def sequel_edges(relations: pd.DataFrame, ids: set[int]) -> set[tuple[int, int]]:
    """Aristas dirigidas a -> b (b es la entrega siguiente a a)."""
    r = relations[relations.de.isin(ids) & relations.a.isin(ids)]
    fwd = set(zip(r[r.tipo == "SEQUEL"].de, r[r.tipo == "SEQUEL"].a))
    bwd = set(zip(r[r.tipo == "PREQUEL"].a, r[r.tipo == "PREQUEL"].de))
    return {(int(a), int(b)) for a, b in fwd | bwd if a != b}


def _start(m) -> tuple:
    return (m.inicio_anio if pd.notna(m.inicio_anio) else 9999,
            m.inicio_mes if pd.notna(m.inicio_mes) else 12,
            m.inicio_dia if pd.notna(m.inicio_dia) else 28)


def months_between(end_y, end_m, end_d, start_y, start_m, start_d) -> float:
    """Meses entre el final de una entrega y el inicio de la siguiente."""
    if any(pd.isna(v) for v in (end_y, end_m, start_y, start_m)):
        return np.nan
    ed = 15 if pd.isna(end_d) else end_d
    sd = 15 if pd.isna(start_d) else start_d
    return float((start_y - end_y) * 12 + (start_m - end_m) + (sd - ed) / 30)


def build_pairs(media: pd.DataFrame, relations: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    mv = media.set_index("id")
    ids = set(mv.index)
    edges = sequel_edges(relations, ids)
    succ = defaultdict(set)
    for a, b in edges:
        succ[a].add(b)
    fmt = mv["formato"].to_dict()

    funnel = {"anime": len(mv), "relaciones_secuela": len(edges),
              "series_tv": int(mv.formato.isin(A.MAIN_FORMATS).sum())}

    comp = _components(ids, list(edges))
    rows = []
    for t in sorted(i for i in ids if fmt.get(i) in A.MAIN_FORMATS):
        # BFS hacia adelante atravesando formatos puente
        seen, frontier, depth, found = {t}, deque([(t, 0)]), {}, []
        while frontier:
            n, d = frontier.popleft()
            for m in succ[n]:
                if m in seen:
                    continue
                seen.add(m)
                if fmt.get(m) in A.MAIN_FORMATS:
                    found.append((d + 1, m))
                elif fmt.get(m) in A.BRIDGE_FORMATS:
                    frontier.append((m, d + 1))
        if not found:
            continue
        dmin = min(d for d, _ in found)
        nearest = [m for d, m in found if d == dmin]
        nxt = min(nearest, key=lambda i: _start(mv.loc[i]))
        m1, m2 = mv.loc[t], mv.loc[nxt]
        gap = months_between(m1.fin_anio, m1.fin_mes, m1.fin_dia,
                             m2.inicio_anio, m2.inicio_mes, m2.inicio_dia)
        rows.append({
            "franquicia": int(comp[t]),
            "id_1": int(t), "titulo_1": m1.titulo, "titulo_en_1": m1.titulo_en, "anio_1": m1.anio,
            "estado_1": m1.estado, "nota_1": m1.nota, "popularidad_1": m1.popularidad,
            "adulto_1": bool(m1.adulto), "estudio_1": m1.estudio, "generos_1": m1.generos,
            "id_2": int(nxt), "titulo_2": m2.titulo, "titulo_en_2": m2.titulo_en, "anio_2": m2.anio,
            "estado_2": m2.estado, "nota_2": m2.nota, "popularidad_2": m2.popularidad,
            "adulto_2": bool(m2.adulto), "estudio_2": m2.estudio, "generos_2": m2.generos,
            "brecha_meses": gap,
            "via_puente": dmin > 1,
            "ramificada": len(nearest) > 1,
            "reordenado": _start(m2) < _start(m1),
            "mismo_estudio": bool(m1.estudio) and m1.estudio == m2.estudio,
        })
    pairs = pd.DataFrame(rows)
    if len(pairs):
        sizes = pairs.groupby("franquicia").size()
        pairs["pares_franquicia"] = pairs.franquicia.map(sizes)
        pairs = pairs.sort_values(["franquicia", "anio_1", "id_1"], ignore_index=True)
    funnel["pares_tv"] = len(pairs)
    funnel["franquicias"] = int(pairs.franquicia.nunique()) if len(pairs) else 0
    return pairs, funnel


# ---------------------------------------------------------------------------
# Reglas
# ---------------------------------------------------------------------------

def apply_rules(pairs: pd.DataFrame, min_pop: int = A.MIN_POPULARITY) -> pd.DataFrame:
    p = pairs.copy()
    p["ok_estado"] = (p.estado_1 == "FINISHED") & (p.estado_2 == "FINISHED")
    p["ok_nota"] = p.nota_1.notna() & p.nota_2.notna()
    p["ok_adulto"] = ~(p.adulto_1 | p.adulto_2)
    p["ok_popularidad"] = (p.popularidad_1.fillna(0) >= min_pop) & (p.popularidad_2.fillna(0) >= min_pop)
    p["ok_anio"] = p.anio_1.between(A.YEAR_MIN, A.YEAR_MAX).fillna(False).astype(bool)
    base = p.ok_estado & p.ok_nota & p.ok_adulto & p.ok_popularidad & p.ok_anio
    p["programada"] = base & (p.brecha_meses < A.SCHEDULED_MONTHS).fillna(False).astype(bool)
    p["principal"] = base & ~p.programada
    return p


def reference_population(media: pd.DataFrame, pairs: pd.DataFrame,
                         min_pop: int = A.MIN_POPULARITY) -> pd.DataFrame:
    """Series TV comparables que no son secuela de otra serie TV."""
    m = media
    keep = (m.formato.isin(A.MAIN_FORMATS) & (m.estado == "FINISHED") & m.nota.notna()
            & ~m.adulto & (m.popularidad.fillna(0) >= min_pop)
            & m.anio.between(A.YEAR_MIN, A.YEAR_MAX).fillna(False).astype(bool)
            & ~m.id.isin(set(pairs.id_2)))
    out = m[keep].copy()
    out["tiene_secuela"] = out.id.isin(set(pairs.id_1))
    return out


# ---------------------------------------------------------------------------
# Reporte y validación
# ---------------------------------------------------------------------------

def _flags(r) -> str:
    f = [n for n in ("via_puente", "ramificada", "reordenado") if r[n]]
    if pd.isna(r.brecha_meses):
        f.append("sin_fechas")
    return ",".join(f)


def validation_sample(pairs: pd.DataFrame, n: int = A.VALIDATION_N, seed: int = 2026) -> pd.DataFrame:
    main = pairs[pairs.principal]
    s = main.sample(n=min(n, len(main)), random_state=seed).sort_values(["franquicia", "anio_1"])
    out = pd.DataFrame({
        "titulo_1": s.titulo_1, "titulo_en_1": s.titulo_en_1, "anio_1": s.anio_1,
        "url_1": ANILIST_URL + s.id_1.astype(str),
        "titulo_2": s.titulo_2, "titulo_en_2": s.titulo_en_2, "anio_2": s.anio_2,
        "url_2": ANILIST_URL + s.id_2.astype(str),
        "brecha_meses": s.brecha_meses.round(1),
        "banderas": s.apply(_flags, axis=1),
    })
    for c in VALIDATION_COLS:
        out[c] = ""
    out["comentario"] = ""
    return out


def write_report(pairs: pd.DataFrame, funnel: dict, ref: pd.DataFrame, n_sens: int,
                 path: Path = REPORT_PATH) -> str:
    p = pairs
    main = p[p.principal]
    n_main = len(main)
    fr = main.groupby("franquicia").size()
    steps = [
        (f"con nota en las dos partes y las dos terminadas", p.ok_estado & p.ok_nota),
        (f"… sin contenido adulto", p.ok_estado & p.ok_nota & p.ok_adulto),
        (f"… con ≥ {_fmt(A.MIN_POPULARITY)} usuarios en cada parte",
         p.ok_estado & p.ok_nota & p.ok_adulto & p.ok_popularidad),
        (f"… y parte 1 estrenada entre {A.YEAR_MIN} y {A.YEAR_MAX}",
         p.ok_estado & p.ok_nota & p.ok_adulto & p.ok_popularidad & p.ok_anio),
    ]
    gaps = main.brecha_meses.dropna()
    lines = [
        "# Viabilidad: anime (AniList)",
        "",
        f"Generado el {date.today().isoformat()} con `python -m src.viability.anime`.",
        "Este reporte cuenta datos; no muestra diferencias de nota entre partes.",
        "",
        "## Embudo",
        "",
        "| Paso | Cantidad |",
        "|---|---:|",
        f"| Anime en el catálogo | {_fmt(funnel['anime'])} |",
        f"| Series TV | {_fmt(funnel['series_tv'])} |",
        f"| Relaciones de secuela entre anime del catálogo | {_fmt(funnel['relaciones_secuela'])} |",
        f"| Pares TV → TV (atravesando películas, OVAs y especiales) | {_fmt(funnel['pares_tv'])} |",
    ]
    lines += [f"| {label} | {_fmt(int(mask.sum()))} |" for label, mask in steps]
    lines += [
        f"| Continuaciones programadas (< {A.SCHEDULED_MONTHS} meses entre partes, grupo aparte) "
        f"| {_fmt(int(p.programada.sum()))} |",
        f"| **Muestra principal** | **{_fmt(n_main)}** |",
        "",
        "## Muestra principal",
        "",
        f"- Pares: **{_fmt(n_main)}** en **{_fmt(len(fr))}** franquicias.",
        f"- Pares por franquicia: mediana {fr.median():.0f}, máximo {fr.max() if len(fr) else 0}.",
        (f"- Meses entre partes: mediana {gaps.median():.0f}, "
         f"percentil 90 {gaps.quantile(0.9):.0f}." if len(gaps) else "- Meses entre partes: —"),
        f"- Sensibilidad: con ≥ {_fmt(A.MIN_POPULARITY_SENS)} usuarios quedan **{_fmt(n_sens)}** pares.",
        "",
        "| Bandera | Pares | Qué significa |",
        "|---|---:|---|",
        f"| `via_puente` | {int(main.via_puente.sum())} | entre las dos temporadas hay una película, OVA o especial |",
        f"| `ramificada` | {int(main.ramificada.sum())} | hay más de una serie TV candidata a ser la siguiente |",
        f"| `reordenado` | {int(main.reordenado.sum())} | la parte 2 empezó antes que la parte 1 (precuela) |",
        f"| `sin_fechas` | {int(main.brecha_meses.isna().sum())} | faltan fechas: no se pudo aplicar la regla de 4 meses |",
        "",
        "## Población de referencia para $\\mu(X)$",
        "",
        f"- {_fmt(len(ref))} series TV que cumplen los mismos filtros y no son secuela de otra; "
        f"{_fmt(int(ref.tiene_secuela.sum()))} recibieron secuela.",
        "",
        "## Criterio de viabilidad",
        "",
        f"- {'✅' if n_main >= A.MIN_PAIRS else '❌'} ≥ {A.MIN_PAIRS} pares en la muestra principal: {_fmt(n_main)}.",
        f"- ⏳ Tasa de error < {A.VALIDATION_MAX_ERROR:.0%}: pendiente. "
        "Completar `reports/validacion_anime.csv` y correr `python -m src.viability.anime validar`.",
        "- ⏳ Listas de usuarios: pendiente. Correr `python -m src.viability.anime usuarios`.",
        "",
        "Las franquicias con más pares en la muestra principal (revisar que no mezclen cosas distintas):",
        "",
        "| Primera serie | Pares en la muestra | Pares en total |",
        "|---|---:|---:|",
    ]
    total = p.groupby("franquicia").size()
    big = (main.groupby("franquicia").agg(n=("id_1", "size"), primera=("titulo_1", "first"))
           .sort_values("n", ascending=False).head(15))
    lines += [f"| {r.primera} | {r.n} | {total[r.Index]} |" for r in big.itertuples()]
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def validate(path: Path = VALIDATION_PATH, report: Path = REPORT_PATH) -> dict:
    answers = _read_validation(path, VALIDATION_COLS)
    pending = (answers == "").any(axis=1)
    done = answers[~pending]
    errors, n = int((done == "n").any(axis=1).sum()), len(done)
    lo, hi = wilson(errors, n)
    res = {"revisados": n, "pendientes": int(pending.sum()), "errores": errors,
           "tasa": errors / n if n else float("nan"), "ic95": (lo, hi)}
    if n:
        ok = res["tasa"] < A.VALIDATION_MAX_ERROR
        _replace_line(report, "Tasa de error <",
                      f"- {'✅' if ok else '❌'} Tasa de error < {A.VALIDATION_MAX_ERROR:.0%}: "
                      f"{errors}/{n} = {res['tasa']:.0%} (IC 95 % de Wilson: {lo:.0%}–{hi:.0%}).")
    return res


# ---------------------------------------------------------------------------
# Prueba de listas de usuarios
# ---------------------------------------------------------------------------

def coverage(lists: list[dict], pairs: pd.DataFrame) -> pd.DataFrame:
    """Para cada par de la muestra principal: cuántos usuarios puntuaron las dos partes.

    Se excluyen usuarios con escala de 3 puntos (POINT_3), como fija el README.
    """
    usable = [u for u in lists if u["score_format"] != "POINT_3"]
    main = pairs[pairs.principal]
    counts = np.zeros(len(main), dtype=int)
    id1, id2 = main.id_1.to_numpy(), main.id_2.to_numpy()
    for u in usable:
        e = u["entries"]
        scored = {k for k, v in e.items() if (v.get("score") or 0) > 0}
        counts += np.array([(a in scored) and (b in scored) for a, b in zip(id1, id2)], dtype=int)
    out = main[["franquicia", "id_1", "titulo_1", "id_2", "titulo_2"]].copy()
    out["usuarios_ambas"] = counts
    return out


def extrapolate(lists: list[dict], cov: pd.DataFrame, rpm: int = A.REQUESTS_PER_MINUTE,
                hours: float = A.NIGHT_HOURS) -> dict:
    """Cuántos usuarios se bajan en una noche y cuántas franquicias llegan al mínimo.

    El cuello de botella es el límite de pedidos, así que el tiempo por usuario
    sale de los pedidos por usuario, no del reloj. Los usuarios que fallan
    (listas privadas) también consumen un pedido.
    """
    n_ok = len(lists)
    n_usable = sum(u["score_format"] != "POINT_3" for u in lists)
    req_per_user = np.mean([u["requests"] for u in lists]) if lists else np.nan
    users_night = hours * 3600 / (req_per_user * 60 / rpm) if lists else 0
    usable_share = n_usable / n_ok if n_ok else 0
    by_saga = cov.groupby("franquicia").usuarios_ambas.max()
    expected = by_saga / max(n_usable, 1) * users_night * usable_share
    return {
        "usuarios_bajados": n_ok,
        "usuarios_utilizables": n_usable,
        "pedidos_por_usuario": float(req_per_user),
        "usuarios_por_noche": float(users_night),
        "franquicias_con_algun_usuario": int((by_saga > 0).sum()),
        "franquicias_esperadas_sobre_minimo": int((expected >= A.MIN_USERS_PER_SAGA).sum()),
        "esperados_por_franquicia": expected.sort_values(ascending=False),
    }


def run_users_test(pairs: pd.DataFrame, client: AniListClient, n_users: int = A.USERS_TEST_N,
                   seed: int = 2026) -> tuple[list[dict], dict]:
    rng = random.Random(seed)
    main = pairs[pairs.principal & (pairs.popularidad_1 >= A.MIN_POPULARITY_SENS)]
    sources = main.drop_duplicates("franquicia").sample(
        n=min(A.USERS_SOURCE_WORKS, main.franquicia.nunique()), random_state=seed)
    print(f"1/2 Muestreando usuarios de {len(sources)} series (parte 1 de pares de la muestra)")
    candidates = []
    for r in sources.itertuples():
        try:
            candidates += sample_raters(client, r.id_1, r.popularidad_1, rng, max_pages=1)
        except AniListError as e:
            print(f"  {r.titulo_1}: no se pudo leer la lista de usuarios ({e})")
    candidates = list(dict.fromkeys(candidates))
    rng.shuffle(candidates)
    if not candidates:
        raise RuntimeError("No se pudo muestrear ningún usuario.")

    print(f"2/2 Bajando listas completas de hasta {n_users} usuarios")
    lists, failed, failed_requests = [], 0, 0
    for uid in candidates:
        if len(lists) >= n_users:
            break
        before = client.n_requests
        try:
            lists.append(fetch_user_list(client, uid))
        except AniListError:
            failed += 1
            failed_requests += client.n_requests - before
        if (len(lists) + failed) % 10 == 0:
            print(f"  {len(lists)} listas bajadas, {failed} privadas o con error")
    stats = {"fallidos": failed, "pedidos_fallidos": failed_requests,
             "pedidos_totales": client.n_requests, "desde_cache": client.n_cached}
    return lists, stats


def write_users_report(lists: list[dict], stats: dict, ext: dict, cov: pd.DataFrame,
                       path: Path = USERS_REPORT_PATH, main_report: Path = REPORT_PATH) -> str:
    formats = pd.Series([u["score_format"] for u in lists]).value_counts()
    entries = [len(u["entries"]) for u in lists]
    ok = ext["franquicias_esperadas_sobre_minimo"] >= A.MIN_SAGAS_WITH_USERS
    top = ext["esperados_por_franquicia"].head(15)
    names = cov.drop_duplicates("franquicia").set_index("franquicia").titulo_1
    lines = [
        "# Viabilidad: listas de usuarios de AniList",
        "",
        f"Generado el {date.today().isoformat()} con `python -m src.viability.anime usuarios`.",
        "",
        "## Prueba",
        "",
        f"- Listas bajadas: **{ext['usuarios_bajados']}** "
        f"({stats['fallidos']} usuarios con lista privada o error, descartados).",
        f"- Pedidos por usuario: **{ext['pedidos_por_usuario']:.2f}** "
        f"(mediana de entradas por lista: {np.median(entries):.0f}).",
        f"- Formatos de puntaje: " + ", ".join(f"{k} {v}" for k, v in formats.items()) + ".",
        f"- Utilizables (sin escala de 3 puntos): {ext['usuarios_utilizables']}.",
        "",
        "## Extrapolación",
        "",
        f"Con {A.REQUESTS_PER_MINUTE} pedidos por minuto, en una noche de {A.NIGHT_HOURS} horas "
        f"se bajan unos **{_fmt(int(ext['usuarios_por_noche']))} usuarios**.",
        "",
        f"Franquicias de la muestra principal donde algún usuario de la prueba puntuó las dos partes: "
        f"{ext['franquicias_con_algun_usuario']}.",
        f"Franquicias donde se esperan ≥ {A.MIN_USERS_PER_SAGA} usuarios con las dos partes puntuadas "
        f"tras una noche: **{ext['franquicias_esperadas_sobre_minimo']}**.",
        "",
        "Es una estimación ruidosa: sale de una prueba chica y de usuarios muestreados desde pocas "
        "series. En la descarga real se muestrean usuarios desde muchas franquicias.",
        "",
        "| Franquicia (primera serie) | Usuarios esperados |",
        "|---|---:|",
    ]
    lines += [f"| {names.get(f, f)} | {_fmt(int(v))} |" for f, v in top.items() if v > 0]
    text = "\n".join(lines) + "\n"
    path.write_text(text, encoding="utf-8")
    _replace_line(main_report, "Listas de usuarios",
                  f"- {'✅' if ok else '❌'} Listas de usuarios: ~{_fmt(int(ext['usuarios_por_noche']))} "
                  f"usuarios por noche; {ext['franquicias_esperadas_sobre_minimo']} franquicias con "
                  f"≥ {A.MIN_USERS_PER_SAGA} usuarios esperados (mínimo: {A.MIN_SAGAS_WITH_USERS}). "
                  f"Detalle en `reports/{path.name}`.")
    return text


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", nargs="?", default="pares", choices=["pares", "usuarios", "validar"])
    ap.add_argument("--force", action="store_true", help="sobrescribir la muestra de validación")
    ap.add_argument("--n", type=int, default=A.USERS_TEST_N, help="usuarios en la prueba")
    args = ap.parse_args(argv)

    if args.accion == "validar":
        r = validate()
        print(f"Revisados: {r['revisados']} (pendientes: {r['pendientes']})")
        if r["revisados"]:
            lo, hi = r["ic95"]
            print(f"  {r['errores']} errores -> {r['tasa']:.0%} (IC 95 %: {lo:.0%}–{hi:.0%})")
        return 0

    if args.accion == "usuarios":
        if not PAIRS_PATH.exists():
            print("Falta anime_pares.parquet. Corré primero: python -m src.viability.anime")
            return 1
        pairs = pd.read_parquet(PAIRS_PATH)
        client = AniListClient()
        lists, stats = run_users_test(pairs, client, n_users=args.n)
        cov = coverage(lists, pairs)
        ext = extrapolate(lists, cov)
        write_users_report(lists, stats, ext, cov)
        print(f"Usuarios por noche: ~{int(ext['usuarios_por_noche']):,}. "
              f"Franquicias con ≥ {A.MIN_USERS_PER_SAGA} usuarios esperados: "
              f"{ext['franquicias_esperadas_sobre_minimo']}.")
        print(f"Reporte: reports/{USERS_REPORT_PATH.name}")
        return 0

    for path, cmd in [(MEDIA_PATH, "python -m src.ingest.anilist"),
                      (RELATIONS_PATH, "python -m src.ingest.anilist")]:
        if not path.exists():
            print(f"Falta {path.name}. Corré primero: {cmd}")
            return 1
    media, relations = pd.read_parquet(MEDIA_PATH), pd.read_parquet(RELATIONS_PATH)
    pairs, funnel = build_pairs(media, relations)
    pairs = apply_rules(pairs)
    n_sens = int(apply_rules(pairs, A.MIN_POPULARITY_SENS).principal.sum())
    ref = reference_population(media, pairs)

    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(PAIRS_PATH, index=False)
    ref.to_parquet(REF_PATH, index=False)
    write_report(pairs, funnel, ref, n_sens)
    if VALIDATION_PATH.exists() and not args.force:
        print(f"{VALIDATION_PATH.name} ya existe; no se sobrescribe (usá --force).")
    else:
        validation_sample(pairs).to_csv(VALIDATION_PATH, index=False, encoding="utf-8-sig")

    n_main = int(pairs.principal.sum())
    print(f"Pares en la muestra principal: {n_main}  "
          f"({'alcanza' if n_main >= A.MIN_PAIRS else 'NO alcanza'} el mínimo de {A.MIN_PAIRS})")
    print(f"Reporte: reports/{REPORT_PATH.name}   Validación: reports/{VALIDATION_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())