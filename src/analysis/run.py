"""Análisis completo de la Fase 2.

Uso (desde la raíz del repo, con las tablas de data/processed):
    python -m src.analysis.run            # todo: ~2 minutos
    python -m src.analysis.run --B 500    # menos réplicas de bootstrap, para probar rápido

Salidas:
    reports/fase2_resultados.md     tablas de resultados y contraste con las predicciones
    reports/fase2_resultados.json   los mismos números, para el notebook

Especificación principal (la prerregistrada): mu(X) con década, géneros y
popularidad (log de votos en cine, log de usuarios en anime), estimada sobre
la población de referencia. Intervalos al 95 % por bootstrap de franquicias.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import core
from src.config import DATA_PROCESSED, REPORTS

REPORT_MD = REPORTS / "fase2_resultados.md"
REPORT_JSON = REPORTS / "fase2_resultados.json"

CINE_RENAME = {"decada_1": "decada", "log_votos_1": "log_votos"}
ANIME_RENAME = {"decada_1": "decada", "log_popularidad_1": "log_popularidad"}


# ---------------------------------------------------------------------------
# Carga
# ---------------------------------------------------------------------------

def load(path: Path = DATA_PROCESSED) -> dict:
    d = {n: pd.read_parquet(path / f"{n}.parquet") for n in
         ["cine_pares", "cine_referencia", "cine_director", "anime_pares", "anime_referencia",
          "anime_usuarios"]}
    a = d["anime_pares"]
    # Pares en orden de la historia y no de estreno (la parte 2 se estrenó antes que la 1):
    # quedan afuera, como en cine.
    d["anime_pares"] = a[~(a.brecha_meses < 0)].copy()
    d["anime_reordenados_excluidos"] = int((a.brecha_meses < 0).sum())
    return d


def mu_specs(medio: str, ref: pd.DataFrame) -> dict[str, core.MuModel]:
    gens = [c for c in ref.columns if c.startswith("gen_")]
    if medio == "cine":
        y, pop = "nota", "log_votos"
    else:
        y, pop = "nota_media", "log_popularidad"
    return {
        "principal": core.fit_mu(ref, y, [pop] + gens, ["decada"]),
        "sin_popularidad": core.fit_mu(ref, y, gens, ["decada"]),
        "global": core.fit_mu(ref, y, [], []),
    }


def _clean(r: dict) -> dict:
    return {k: v for k, v in r.items() if not k.startswith("_") and k != "por_par"}


# ---------------------------------------------------------------------------
# Cine
# ---------------------------------------------------------------------------

def cine(d: dict, B: int, seed: int = 0) -> dict:
    p, ref = d["cine_pares"], d["cine_referencia"]
    mus = mu_specs("cine", ref)
    main = p[p.grupo == "principal"]
    out = {"sd_referencia": float(ref.nota.std()), "r2_mu": mus["principal"].r2}

    def pr(df, spec="principal", y2=None):
        mu = mus[spec].predict(df, CINE_RENAME)
        return core.pairs_regression(df.nota_1, df[y2 or "nota_2"], mu, df.franquicia, B=B, seed=seed)

    out["principal"] = pr(main)
    out["sensibilidad"] = {
        "mu sin popularidad": pr(main, "sin_popularidad"),
        "mu global": pr(main, "global"),
        "≥ 10.000 votos": pr(main[(main.votos_1 >= 10_000) & (main.votos_2 >= 10_000)]),
        "solo el primer par de cada saga": pr(main[main.parte == 1]),
        "secuelas tardías (> 10 años)": pr(p[p.grupo == "tardia"]),
    }

    # Control: película siguiente del director de la parte 1 (no es secuela)
    dr = d["cine_director"].merge(main[["tconst_1", "tconst_2", "franquicia", "nota_1", "nota_2",
                                        "decada_1", "log_votos_1"] + [c for c in main if c.startswith("gen_")]],
                                  on=["tconst_1", "tconst_2"])
    mu = mus["principal"].predict(dr, CINE_RENAME)
    mu_np = mus["sin_popularidad"].predict(dr, CINE_RENAME)
    out["director"] = {
        "secuela": core.pairs_regression(dr.nota_1, dr.nota_2, mu, dr.franquicia, B=B, seed=seed),
        "siguiente_original": core.pairs_regression(dr.nota_1, dr.nota_sig, mu, dr.franquicia, B=B, seed=seed),
        "secuela_sin_pop": core.pairs_regression(dr.nota_1, dr.nota_2, mu_np, dr.franquicia, B=B, seed=seed),
        "siguiente_original_sin_pop": core.pairs_regression(dr.nota_1, dr.nota_sig, mu_np, dr.franquicia, B=B, seed=seed),
    }
    W = core.cluster_weights(dr.franquicia.to_numpy(), B, seed)
    diff = (dr.nota_2 - dr.nota_sig).to_numpy()
    boot = (W * diff).sum(1) / W.sum(1)
    out["director"]["secuela_menos_original"] = {"media": float(diff.mean()), "ic": core._ci(boot),
                                                 "n_pares": int(len(dr))}

    # Heterogeneidad
    out["heterogeneidad"] = {
        "≤ 2 años entre partes": pr(main[main.brecha_anios <= 2]),
        "≥ 3 años entre partes": pr(main[main.brecha_anios >= 3]),
        "mismo director": pr(main[main.mismo_director]),
        "otro director": pr(main[~main.mismo_director]),
        "terror": pr(main[main.gen_horror]),
        "no terror": pr(main[~main.gen_horror]),
    }
    out["cadenas"] = core.chain_corr(main, "nota_1", "nota_2")
    return out


# ---------------------------------------------------------------------------
# Anime
# ---------------------------------------------------------------------------

def _leniency(users: pd.DataFrame) -> pd.Series:
    """Exigencia del usuario: su r_1 medio en los demás pares (deja afuera el par actual)."""
    g = users.groupby("usuario").r_1
    tot, cnt = g.transform("sum"), g.transform("count")
    loo = (tot - users.r_1) / (cnt - 1)
    return loo.fillna(users.r_1.mean())


def decompose_anime(pairs: pd.DataFrame, users: pd.DataFrame, mu_model: core.MuModel, B: int,
                    seed: int = 0, min_continuers: int = 30, extra=()) -> dict:
    """Descomposición conjunta sobre los mismos pares y las mismas réplicas:
    delta = (delta + eta) de la regresión de pares - eta dentro del usuario."""
    wu = core.within_user(users, pairs, extra=extra, B=B, seed=seed, min_continuers=min_continuers)
    sub = pairs.set_index("id_1").loc[wu["_ids"]].reset_index()
    mu = mu_model.predict(sub, ANIME_RENAME)
    d1 = sub.nota_media_1.to_numpy(float) - mu
    d2 = sub.nota_media_2.to_numpy(float) - mu
    point = core._pairs_stats(d1, d2, np.ones_like(d1))
    boot = core._pairs_stats(d1, d2, wu["_W"])
    delta_boot = boot["delta_plus_eta"] - wu["_boot_eta"]
    out = {k: float(v) for k, v in point.items()}
    out.update({f"ic_{k}": core._ci(v) for k, v in boot.items()})
    out["eta"], out["ic_eta"] = wu["eta"], wu["ic_eta"]
    out["delta"] = out["delta_plus_eta"] - wu["eta"]
    out["ic_delta"] = core._ci(delta_boot)
    out["b_usuario"], out["ic_b_usuario"] = wu["b"][0], wu["ic_b_r1"]
    out["naive_within"], out["ic_naive_within"] = wu["naive_within"], wu["ic_naive_within"]
    out["n_pares"], out["n_franquicias"] = len(sub), int(sub.franquicia.nunique())
    out["_wu"] = wu
    return out


def anime(d: dict, B: int, seed: int = 0) -> dict:
    p, ref, users = d["anime_pares"], d["anime_referencia"], d["anime_usuarios"].copy()
    users["exigencia"] = _leniency(users)
    mus = mu_specs("anime", ref)
    main = p[p.grupo == "principal"]
    prog = p[p.grupo == "programada"]
    out = {"sd_referencia": float(ref.nota_media.std()), "r2_mu": mus["principal"].r2,
           "reordenados_excluidos": d["anime_reordenados_excluidos"]}

    def pr(df, spec="principal", y1="nota_media_1", y2="nota_media_2"):
        mu = mus[spec].predict(df, ANIME_RENAME)
        return core.pairs_regression(df[y1], df[y2], mu, df.franquicia, B=B, seed=seed)

    out["pares_todos"] = pr(main)
    dec = decompose_anime(main, users, mus["principal"], B, seed)
    wu = dec.pop("_wu")
    out["principal"] = dec

    # Calibración: media de r_2 entre los que siguieron (muestra) vs nota publicada de la parte 2
    pp = wu["por_par"].join(main.set_index("id_1")[["nota_media_2"]])
    out["calibracion_r2"] = {"corr": float(np.corrcoef(pp.mC_r_2, pp.nota_media_2)[0, 1]),
                             "dif_media": float((pp.mC_r_2 - pp.nota_media_2).mean())}

    # Sensibilidad de la autoselección
    rw = core.within_user_reweighted(users, wu["_ids"], bins=list(range(0, 101, 10)) + [101],
                                     b_within=wu["b"][0])
    rw = rw.reindex(wu["_ids"]).to_numpy()
    W = wu["_W"]
    rw_boot = (W * rw).sum(1) / W.sum(1)
    sub = main.set_index("id_1").loc[wu["_ids"]].reset_index()
    mu_sub = mus["principal"].predict(sub, ANIME_RENAME)
    dpe_boot = core._pairs_stats(sub.nota_media_1.to_numpy(float) - mu_sub,
                                 sub.nota_media_2.to_numpy(float) - mu_sub, W)["delta_plus_eta"]
    out["por_tramos"] = {"eta": float(rw.mean()), "ic_eta": core._ci(rw_boot),
                         "delta": float(dec["delta_plus_eta"] - rw.mean()),
                         "ic_delta": core._ci(dpe_boot - rw_boot)}
    out["eta_sensibilidad"] = {
        "lineal (principal)": {"eta": wu["eta"], "ic": wu["ic_eta"]},
        "con exigencia del usuario": _clean(core.within_user(users, main, extra=["exigencia"], B=B, seed=seed)),
        "por tramos de 10 puntos (sin suponer linealidad)": {"eta": out["por_tramos"]["eta"],
                                                             "ic": out["por_tramos"]["ic_eta"]},
        "≥ 100 que siguieron": _clean(core.within_user(users, main, B=B, seed=seed, min_continuers=100)),
    }
    out["sensibilidad"] = {
        "mu sin popularidad": _clean(decompose_anime(main, users, mus["sin_popularidad"], B, seed)),
        "mu global": _clean(decompose_anime(main, users, mus["global"], B, seed)),
        "≥ 10.000 usuarios": _clean(decompose_anime(
            main[(main.popularidad_1 >= 10_000) & (main.popularidad_2 >= 10_000)], users, mus["principal"], B, seed)),
        "solo el primer par de cada franquicia": _clean(decompose_anime(main[main.parte == 1], users,
                                                                        mus["principal"], B, seed)),
        "averageScore (ponderado)": _clean(pr(main, y1="nota_1", y2="nota_2")),
    }

    # Continuaciones programadas: no hay selección por la recepción de la parte 1, así que
    # RM = 0 por diseño y la diferencia ingenua es delta + eta.
    wp = core.within_user(users, prog, B=B, seed=seed, min_continuers=30)
    sub = prog.set_index("id_1").loc[wp["_ids"]].reset_index()
    naive = (sub.nota_media_2 - sub.nota_media_1).to_numpy(float)
    naive_boot = (wp["_W"] * naive).sum(1) / wp["_W"].sum(1)
    out["programadas"] = {
        "naive": float(naive.mean()), "ic_naive": core._ci(naive_boot),
        "eta": wp["eta"], "ic_eta": wp["ic_eta"],
        "delta": float(naive.mean() - wp["eta"]), "ic_delta": core._ci(naive_boot - wp["_boot_eta"]),
        "n_pares": int(len(sub)),
    }

    out["heterogeneidad"] = {
        "≤ 24 meses entre partes": _clean(decompose_anime(main[main.brecha_meses <= 24], users, mus["principal"], B, seed)),
        "> 24 meses entre partes": _clean(decompose_anime(main[main.brecha_meses > 24], users, mus["principal"], B, seed)),
        "mismo estudio": _clean(decompose_anime(main[main.mismo_estudio], users, mus["principal"], B, seed)),
        "cambio de estudio": _clean(decompose_anime(main[~main.mismo_estudio], users, mus["principal"], B, seed)),
        "con película u OVA en el medio": _clean(decompose_anime(main[main.via_puente], users, mus["principal"], B, seed)),
    }
    out["cadenas"] = core.chain_corr(main, "nota_media_1", "nota_media_2")
    out["_por_par"] = wu["por_par"].join(main.set_index("id_1")[["titulo_1", "franquicia"]])
    return out


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

def _f(x, nd=2, sign=True):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    s = f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"
    return s.replace(".", ",")


def _ic(ic, nd=2):
    return "—" if ic is None else f"[{_f(ic[0], nd)}; {_f(ic[1], nd)}]"


def _row(name, r, keys):
    cells = []
    for k in keys:
        cells.append(f"{_f(r.get(k), 3 if k == 'rho' else 2, k != 'rho')} {_ic(r.get('ic_' + k), 3 if k == 'rho' else 2)}"
                     if k in r else "—")
    return f"| {name} | " + " | ".join(cells) + f" | {r.get('n_pares', '—')} |"


def write_report(res: dict, path: Path = REPORT_MD) -> str:
    c, a = res["cine"], res["anime"]
    sdc, sda = c["sd_referencia"], a["sd_referencia"]
    cp, ap = c["principal"], a["principal"]
    L = [
        "# Fase 2: resultados",
        "",
        f"Generado el {date.today().isoformat()} con `python -m src.analysis.run` "
        f"({res['B']} réplicas de bootstrap por franquicia; intervalos al 95 %).",
        "",
        "Especificación principal (prerregistrada): $`\\mu(X)`$ con década, géneros y popularidad, "
        "estimada sobre la población de referencia.",
        "",
        "## Descomposición",
        "",
        "Ingenua $`= \\delta + \\bar\\eta - \\mathrm{RM}`$. Cine en puntos de IMDb (1-10); anime en puntos de AniList (0-100).",
        "",
        "| | Cine | Anime |",
        "|---|---|---|",
        f"| Diferencia ingenua | {_f(cp['naive'])} {_ic(cp['ic_naive'])} | {_f(ap['naive'])} {_ic(ap['ic_naive'])} |",
        f"| $`\\hat\\rho`$ | {_f(cp['rho'], 3, False)} {_ic(cp['ic_rho'], 3)} | {_f(ap['rho'], 3, False)} {_ic(ap['ic_rho'], 3)} |",
        f"| Regresión a la media, $`\\mathrm{{RM}}`$ | {_f(cp['rm'])} {_ic(cp['ic_rm'])} | {_f(ap['rm'])} {_ic(ap['ic_rm'])} |",
        f"| $`\\delta + \\bar\\eta`$ | {_f(cp['delta_plus_eta'])} {_ic(cp['ic_delta_plus_eta'])} | {_f(ap['delta_plus_eta'])} {_ic(ap['ic_delta_plus_eta'])} |",
        f"| Autoselección, $`\\bar\\eta`$ | no identificada | {_f(ap['eta'])} {_ic(ap['ic_eta'])} |",
        f"| Efecto de ser secuela, $`\\delta`$ | $`\\le`$ {_f(cp['delta_plus_eta'])} (cota) | {_f(ap['delta'])} {_ic(ap['ic_delta'])} |",
        f"| … con $`\\bar\\eta`$ por tramos | | $`\\bar\\eta =`$ {_f(a['por_tramos']['eta'])} {_ic(a['por_tramos']['ic_eta'])}; "
        f"$`\\delta =`$ {_f(a['por_tramos']['delta'])} {_ic(a['por_tramos']['ic_delta'])} |",
        f"| Pares (franquicias) | {cp['n_pares']} ({cp['n_franquicias']}) | {ap['n_pares']} ({ap['n_franquicias']}) |",
        "",
        f"En desvíos estándar de la población de referencia (cine {_f(sdc, 2, False)}, anime {_f(sda, 2, False)}): "
        f"cine $`\\delta \\le`$ {_f(cp['delta_plus_eta'] / sdc)} DE; anime $`\\delta =`$ {_f(ap['delta'] / sda)} DE "
        f"y $`\\bar\\eta =`$ {_f(ap['eta'] / sda)} DE.",
        "",
        "En anime, la descomposición usa los "
        f"{ap['n_pares']} pares con ≥ 30 usuarios que puntuaron las dos partes; con los "
        f"{a['pares_todos']['n_pares']} pares, $`\\delta + \\bar\\eta =`$ {_f(a['pares_todos']['delta_plus_eta'])} "
        f"{_ic(a['pares_todos']['ic_delta_plus_eta'])} y RM = {_f(a['pares_todos']['rm'])}.",
        "",
        "## Dentro del usuario (anime)",
        "",
        f"- Pendiente de $`R_{{u2}}`$ sobre $`R_{{u1}}`$ entre los que siguieron: {_f(ap['b_usuario'], 3, False)} {_ic(ap['ic_b_usuario'], 3)}",
        f"- Comparación ingenua dentro del usuario (media de $`R_{{u2}} - R_{{u1}}`$ entre los que siguieron): "
        f"{_f(ap['naive_within'])} {_ic(ap['ic_naive_within'])}",
        f"- Calibración: la media de $`R_{{u2}}`$ en la muestra correlaciona {_f(a['calibracion_r2']['corr'], 3, False)} "
        f"con la nota publicada de la parte 2 (diferencia media {_f(a['calibracion_r2']['dif_media'])}).",
        "",
        "| Variante de $`\\bar\\eta`$ | $`\\bar\\eta`$ | Pares |",
        "|---|---|---|",
    ]
    for k, v in a["eta_sensibilidad"].items():
        ic = v.get("ic") if "ic" in v else v.get("ic_eta")
        L.append(f"| {k} | {_f(v['eta'])} {_ic(ic)} | {v.get('n_pares', ap['n_pares'])} |")

    keys = ["naive", "rho", "rm", "delta_plus_eta"]
    L += ["", "## Sensibilidad: cine", "",
          "| Variante | Ingenua | $`\\hat\\rho`$ | RM | $`\\delta + \\bar\\eta`$ | Pares |", "|---|---|---|---|---|---|",
          _row("Principal", cp, keys)]
    L += [_row(k, v, keys) for k, v in c["sensibilidad"].items()]
    keys_a = ["naive", "rho", "rm", "delta_plus_eta", "eta", "delta"]
    L += ["", "## Sensibilidad: anime", "",
          "| Variante | Ingenua | $`\\hat\\rho`$ | RM | $`\\delta + \\bar\\eta`$ | $`\\bar\\eta`$ | $`\\delta`$ | Pares |",
          "|---|---|---|---|---|---|---|---|", _row("Principal", ap, keys_a)]
    L += [_row(k, v, keys_a) for k, v in a["sensibilidad"].items()]

    dr = c["director"]
    L += ["", "## Control: película siguiente del director (cine)", "",
          "La siguiente película original del director de la parte 1 pasa por la misma selección por el éxito "
          "de la parte 1, pero no es secuela.", "",
          "| | $`\\hat\\rho`$ | RM | Intercepto ($`\\delta + \\bar\\eta`$ o equivalente) | Pares |", "|---|---|---|---|---|",
          _row("Secuela", dr["secuela"], ["rho", "rm", "delta_plus_eta"]),
          _row("Siguiente película original", dr["siguiente_original"], ["rho", "rm", "delta_plus_eta"]),
          _row("Secuela, $`\\mu`$ sin popularidad", dr["secuela_sin_pop"], ["rho", "rm", "delta_plus_eta"]),
          _row("Siguiente película original, $`\\mu`$ sin popularidad", dr["siguiente_original_sin_pop"], ["rho", "rm", "delta_plus_eta"]),
          "",
          f"Secuela menos película siguiente del director: {_f(dr['secuela_menos_original']['media'])} "
          f"{_ic(dr['secuela_menos_original']['ic'])} ({dr['secuela_menos_original']['n_pares']} pares)."]

    pg = a["programadas"]
    L += ["", "## Control: continuaciones programadas (anime)", "",
          "Sin selección por la recepción de la parte 1, $`\\mathrm{RM} = 0`$ por diseño: la diferencia ingenua es $`\\delta + \\bar\\eta`$.",
          f"Se excluyeron {a['reordenados_excluidos']} pares en orden de la historia (la parte 2 se estrenó antes).", "",
          f"- Diferencia ingenua: {_f(pg['naive'])} {_ic(pg['ic_naive'])}",
          f"- $`\\bar\\eta`$ dentro del usuario: {_f(pg['eta'])} {_ic(pg['ic_eta'])}",
          f"- $`\\delta`$: {_f(pg['delta'])} {_ic(pg['ic_delta'])} ({pg['n_pares']} pares)"]

    L += ["", "## Heterogeneidad", "", "**Cine**", "",
          "| Grupo | Ingenua | $`\\hat\\rho`$ | RM | $`\\delta + \\bar\\eta`$ | Pares |", "|---|---|---|---|---|---|"]
    L += [_row(k, v, keys) for k, v in c["heterogeneidad"].items()]
    L += ["", "**Anime**", "",
          "| Grupo | Ingenua | $`\\hat\\rho`$ | RM | $`\\delta + \\bar\\eta`$ | $`\\bar\\eta`$ | $`\\delta`$ | Pares |",
          "|---|---|---|---|---|---|---|---|"]
    L += [_row(k, v, keys_a) for k, v in a["heterogeneidad"].items()]

    cc, ca = c["cadenas"], a["cadenas"]
    L += ["", "## Supuesto A5: cadenas", "",
          "Con calidad constante en la franquicia, $`\\mathrm{Corr}(\\Delta_t, \\Delta_{t+1}) = -1/2`$.", "",
          f"- Cine: {_f(cc['corr'], 3)} ({cc['n']} pares de diferencias consecutivas)",
          f"- Anime: {_f(ca['corr'], 3)} ({ca['n']} pares de diferencias consecutivas)"]

    pr = res["predicciones"]
    L += ["", "## Contraste con las predicciones prerregistradas", "",
          "| Predicción | Resultado |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in pr.items()]
    text = "\n".join(L) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


def predictions(c: dict, a: dict) -> dict:
    cp, ap = c["principal"], a["principal"]
    rm_share_c = cp["rm"] / abs(cp["naive"])
    return {
        "1. En cine, ingenua < 0 y la explica sobre todo la RM":
            f"Ingenua {_f(cp['naive'])} ✅, pero RM = {_f(cp['rm'])} explica el {rm_share_c:.0%} de la caída ❌",
        "2. En anime, ingenua > 0 y la explica sobre todo $`\\bar\\eta`$":
            f"Ingenua {_f(ap['naive'])} ✅ y $`\\bar\\eta =`$ {_f(ap['eta'])} es el término más grande ✅",
        "3. $`\\bar\\eta`$ mayor en anime que en cine":
            "No se puede contrastar: en cine $`\\bar\\eta`$ no está identificada (no hay notas por usuario ni de la crítica)",
        "4a. $`\\mathrm{RM}_{\\text{cine}} \\approx 0{,}4`$":
            f"{_f(cp['rm'])} {_ic(cp['ic_rm'])} ❌ (mucho menor: $`\\hat\\rho =`$ {_f(cp['rho'], 2, False)}, no ~0,6)",
        "4b. $`\\bar\\eta_{\\text{anime}} \\approx 5`$":
            f"{_f(ap['eta'])} {_ic(ap['ic_eta'])} ❌ (mismo signo, menos de la mitad)",
        "4c. $`\\delta_{\\text{cine}} \\in [-0{,}3;\\ 0{,}1]`$":
            f"$`\\delta \\le`$ {_f(cp['delta_plus_eta'])} ❌ (más negativo)",
        "4d. $`\\delta_{\\text{anime}} \\in [-3;\\ 1]`$":
            f"{_f(ap['delta'])} {_ic(ap['ic_delta'])} ✅",
    }


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items() if not k.startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, pd.DataFrame):
        return None
    return o


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--B", type=int, default=2000, help="réplicas de bootstrap")
    args = ap.parse_args(argv)
    d = load()
    res = {"B": args.B}
    print("Cine...")
    res["cine"] = cine(d, args.B)
    print("Anime...")
    res["anime"] = anime(d, args.B)
    res["predicciones"] = predictions(res["cine"], res["anime"])
    write_report(res)
    REPORT_JSON.write_text(json.dumps(_jsonable(res), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Reporte: reports/{REPORT_MD.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())