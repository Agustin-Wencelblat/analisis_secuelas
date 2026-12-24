"""Análisis de la fase 3: qué cambia en cómo se habla de una secuela.

Uso (desde la raíz del repo, con tags y reviews codificadas):
    python -m src.porque.analisis
    python -m src.porque.analisis --B 500              # menos réplicas, para probar rápido
    python -m src.porque.analisis --sin-validacion     # usa todos los campos aunque no haya kappa (solo pruebas)

Salidas:
    reports/fase3_porque.md      resultados y contraste con las predicciones
    reports/fase3_porque.json    los mismos números, para el notebook

El plan está en docs/prerregistro_fase3.md. Intervalos al 95 % por bootstrap
de franquicias, como en la fase 2.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import core, run
from src.config import DATA_INTERIM, DATA_PROCESSED, REPORTS, PorQueRules as R
from src.porque.codificar import (CAMPOS, DIMENSIONES, VALIDACION_JSON, cargar_codigos)

REPORT_MD = REPORTS / "fase3_porque.md"
REPORT_JSON = REPORTS / "fase3_porque.json"

CONCEPTOS = {
    "franquicia": ["franchise", "sequel", "sequels", "series"],
    "formula": ["predictable", "cliche", "formulaic", "unoriginal"],
    "original": ["original"],
    "espectaculo": ["cgi", "special effects", "big budget", "action packed", "explosions"],
    "guion_flojo": ["plot holes", "bad plot", "bad script", "stupid", "silly"],
    "actuacion": ["good acting", "great acting"],
    "lento": ["slow", "boring", "too long"],
}
NOMBRE = {"historia": "historia", "personajes": "personajes", "novedad": "novedad", "ritmo": "ritmo",
          "realizacion": "realización", "final": "final"}


# ---------------------------------------------------------------------------
# Utilidades de bootstrap
# ---------------------------------------------------------------------------

def wmean(x: np.ndarray, W: np.ndarray) -> np.ndarray:
    return (W * x).sum(-1) / W.sum(-1)


def est(x, W) -> dict:
    """Media con intervalo por bootstrap (W: réplicas x filas)."""
    x = np.asarray(x, float)
    return {"media": float(x.mean()), "ic": core._ci(wmean(x, W)), "n": int(len(x))}


def ols_boot(y: np.ndarray, X: np.ndarray, W: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coeficientes puntuales y réplicas (B, k) de una regresión con constante."""
    Xc = np.column_stack([np.ones(len(y)), X])
    beta = np.linalg.lstsq(Xc, y, rcond=None)[0]
    reps = np.empty((W.shape[0], Xc.shape[1]))
    for b in range(W.shape[0]):
        sw = np.sqrt(W[b])
        reps[b] = np.linalg.lstsq(Xc * sw[:, None], y * sw, rcond=None)[0]
    return beta, reps


# ---------------------------------------------------------------------------
# Carga y agregación
# ---------------------------------------------------------------------------

def campos_usables(modelo: str, sin_validacion: bool = False) -> tuple[list[str], dict | None]:
    if sin_validacion or not VALIDACION_JSON.exists():
        return list(CAMPOS), None
    v = json.loads(VALIDACION_JSON.read_text(encoding="utf-8"))
    return [c["campo"] for c in v["campos"] if c["usable"]], v


def resenas_codificadas(modelo: str, interim: Path = DATA_INTERIM) -> pd.DataFrame:
    cod = cargar_codigos(modelo)
    partes = []
    if (interim / "resenas_cine.parquet").exists():
        rc = pd.read_parquet(interim / "resenas_cine.parquet", columns=["tconst", "resena_id", "orden"])
        rc = rc[rc.orden < R.RESENAS_CODIFICAR_CINE].rename(columns={"tconst": "obra"})
        rc["medio"] = "cine"
        partes.append(rc)
    if (interim / "resenas_anime.parquet").exists():
        ra = pd.read_parquet(interim / "resenas_anime.parquet", columns=["id_media", "resena_id", "orden", "puntaje"])
        ra = ra[ra.orden < R.RESENAS_CODIFICAR_ANIME].rename(columns={"id_media": "obra"})
        ra["obra"] = ra.obra.astype(int)
        ra["medio"] = "anime"
        partes.append(ra)
    res = pd.concat(partes, ignore_index=True)
    return res.merge(cod.drop(columns="medio"), on="resena_id")


def agregar_por_obra(rc: pd.DataFrame) -> pd.DataFrame:
    """Una fila por (medio, obra): proporción de críticas (c_), elogios (e_) y balance (n_) por dimensión."""
    g = rc.assign(**{f"c_{d}": rc[d] == -1 for d in DIMENSIONES},
                  **{f"e_{d}": rc[d] == 1 for d in DIMENSIONES},
                  **{f"comp_{v}": rc.comparacion == v for v in ["peor", "igual", "mejor", "no"]})
    cols = ([f"c_{d}" for d in DIMENSIONES] + [f"e_{d}" for d in DIMENSIONES] +
            [f"comp_{v}" for v in ["peor", "igual", "mejor", "no"]] + ["comercial", "general"])
    a = g.groupby(["medio", "obra"])[cols].mean().astype(float)
    a["n_resenas"] = g.groupby(["medio", "obra"]).size()
    cnt = g.groupby(["medio", "obra"])[[f"comp_{v}" for v in ["peor", "igual", "mejor"]]].sum()
    for v in ["peor", "igual", "mejor"]:
        a[f"k_{v}"] = cnt[f"comp_{v}"]
    for d in DIMENSIONES:
        a[f"n_{d}"] = a[f"e_{d}"] - a[f"c_{d}"]
    return a.reset_index()


def conceptos_por_pelicula(tags: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    presentes = set(tags.tag.str.lower())
    usados = {k: [t for t in v if t in presentes] for k, v in CONCEPTOS.items()}
    t = tags.assign(tag=tags.tag.str.lower()).pivot_table(index="tconst", columns="tag", values="score")
    out = pd.DataFrame(index=t.index)
    for k, ts in usados.items():
        if ts:
            out[k] = t[ts].mean(axis=1)
    return out, usados


def pares_con(agg: pd.DataFrame, medio: str, pares: pd.DataFrame, a: str, b: str, sufijo: str) -> pd.DataFrame:
    """Une a cada par las medidas de sus obras `a` y `b` y calcula b - a."""
    m = agg[(agg.medio == medio) & (agg.n_resenas >= R.MIN_RESENAS_OBRA)].drop(columns="medio").set_index("obra")
    p = pares.copy()
    p = p[p[a].isin(m.index) & p[b].isin(m.index)].copy()
    cols = [c for c in m.columns if c.startswith(("c_", "e_", "n_"))] + ["comercial", "general"]
    A, Bm = m.loc[p[a], cols].to_numpy(), m.loc[p[b], cols].to_numpy()
    for j, c in enumerate(cols):
        p[f"d{sufijo}_{c}"] = Bm[:, j] - A[:, j]
    return p


# ---------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------

def seccion_tags(cp: pd.DataFrame, cd: pd.DataFrame, tags: pd.DataFrame, B: int, seed: int) -> dict:
    con, usados = conceptos_por_pelicula(tags)
    ks = list(con.columns)
    out = {"tags_usados": usados, "secuela": {}, "contraste": {}}
    p = cp[cp.tconst_1.isin(con.index) & cp.tconst_2.isin(con.index)]
    W = core.cluster_weights(p.franquicia.to_numpy(), B, seed)
    for k in ks:
        out["secuela"][k] = est(con.loc[p.tconst_2, k].to_numpy() - con.loc[p.tconst_1, k].to_numpy(), W)
    d = cd[cd.tconst_1.isin(con.index) & cd.tconst_2.isin(con.index) & cd.tconst_sig.isin(con.index)]
    out["n_pares"], out["n_pares_director"] = int(len(p)), int(len(d))
    if len(d):
        Wd = core.cluster_weights(d.franquicia.to_numpy(), B, seed)
        for k in ks:
            ds = con.loc[d.tconst_2, k].to_numpy() - con.loc[d.tconst_1, k].to_numpy()
            dg = con.loc[d.tconst_sig, k].to_numpy() - con.loc[d.tconst_1, k].to_numpy()
            out["contraste"][k] = {"secuela": float(ds.mean()), "siguiente_original": float(dg.mean()),
                                   **est(ds - dg, Wd)}
    out["_con"] = con
    return out


def perfil(p: pd.DataFrame, sufijo: str, dims: list[str], W: np.ndarray) -> dict:
    return {d: est(p[f"d{sufijo}_n_{d}"], W) for d in dims}


def composicion(p: pd.DataFrame, sufijo: str, dims: list[str], W: np.ndarray) -> dict:
    """Qué parte de las críticas de más va a cada dimensión (sobre las dimensiones usables)."""
    X = np.column_stack([p[f"d{sufijo}_c_{d}"].to_numpy(float) for d in dims])     # (n, k)
    pt = X.mean(0)
    reps = (W @ X) / W.sum(1, keepdims=True)                                         # (B, k)
    tot, tot_b = pt.sum(), reps.sum(1, keepdims=True)
    out = {"total_criticas_de_mas": float(tot), "ic_total": core._ci(tot_b[:, 0])}
    if out["ic_total"][0] <= 0:
        out["nota"] = ("La secuela no recibe claramente más críticas que la original (el intervalo del total incluye "
                       "el 0), así que la composición no está definida")
        return out
    share_b = reps / tot_b
    out["proporcion"] = {d: {"media": float(pt[j] / tot), "ic": core._ci(share_b[:, j])} for j, d in enumerate(dims)}
    out["_boot"] = share_b
    return out


def comparacion_explicita(p: pd.DataFrame, agg: pd.DataFrame, medio: str, obra2: str, W: np.ndarray) -> dict:
    m = agg[agg.medio == medio].set_index("obra")
    k = m.loc[p[obra2], ["k_peor", "k_igual", "k_mejor"]].to_numpy(float)              # conteos por par
    n = m.loc[p[obra2], "n_resenas"].to_numpy(float)
    comparan = k.sum(1)
    out = {"resenas_secuela": int(n.sum()), "comparan": int(comparan.sum()),
           "prop_comparan": float(comparan.sum() / n.sum()) if n.sum() else np.nan}
    if comparan.sum() == 0:
        return out
    tot_b = W @ comparan
    for j, v in enumerate(["peor", "igual", "mejor"]):
        out[v] = {"media": float(k[:, j].sum() / comparan.sum()), "ic": core._ci((W @ k[:, j]) / tot_b)}
    out["_boot_peor"] = (W @ k[:, 0]) / tot_b
    out["_boot_peor_menos_mejor"] = (W @ (k[:, 0] - k[:, 2])) / tot_b
    out["peor_menos_mejor"] = {"media": out["peor"]["media"] - out["mejor"]["media"],
                               "ic": core._ci(out["_boot_peor_menos_mejor"])}
    return out


def vinculo(p: pd.DataFrame, y: np.ndarray, cols: dict[str, str], W: np.ndarray) -> dict:
    """y = a + sum b_k x_k, con x_k = cambio / desvío (sin centrar), para repartir la caída media."""
    nombres = list(cols)
    X = np.column_stack([p[c].to_numpy(float) for c in cols.values()])
    sd = X.std(0)
    sd[sd == 0] = 1
    Xs = X / sd
    beta, reps = ols_boot(y, Xs, W)
    ybar = float(y.mean())
    res = y - np.column_stack([np.ones(len(y)), Xs]) @ beta
    out = {"n_pares": int(len(y)), "y_media": ybar, "r2": float(1 - res.var() / y.var()),
           "constante": {"media": float(beta[0]), "ic": core._ci(reps[:, 0])}, "coef": {}}
    mx = Xs.mean(0)
    for j, k in enumerate(nombres):
        contrib = beta[j + 1] * mx[j]
        contrib_b = reps[:, j + 1] * ((W @ Xs[:, j]) / W.sum(1))
        out["coef"][k] = {"beta": float(beta[j + 1]), "ic": core._ci(reps[:, j + 1]),
                          "contribucion": float(contrib), "ic_contribucion": core._ci(contrib_b),
                          "parte_de_la_caida": float(contrib / ybar) if ybar else np.nan}
    return out


# ---------------------------------------------------------------------------
# Análisis completo
# ---------------------------------------------------------------------------

def analizar(d: dict, rc: pd.DataFrame, tags: pd.DataFrame | None, usables: list[str], B: int,
             seed: int = 0) -> dict:
    dims = [x for x in DIMENSIONES if x in usables]
    agg = agregar_por_obra(rc)
    out = {"dimensiones": dims, "campos_usables": usables,
           "resenas": {m: int((rc.medio == m).sum()) for m in ["cine", "anime"]}}

    cp = d["cine_pares"]
    cp = cp[cp.grupo == "principal"]
    cd = d["cine_director"].merge(cp[["tconst_1", "tconst_2", "franquicia"]], on=["tconst_1", "tconst_2"])
    ap = d["anime_pares"]
    am = ap[ap.grupo == "principal"].copy()
    am["id_1"], am["id_2"] = am.id_1.astype(int), am.id_2.astype(int)

    # A. Tags
    if tags is not None and len(tags):
        out["tags"] = seccion_tags(cp, cd, tags, B, seed)

    # B. Reviews
    out["cine"], out["anime"] = {}, {}
    pc = pares_con(agg, "cine", cp, "tconst_1", "tconst_2", "s")
    if len(pc):
        Wc = core.cluster_weights(pc.franquicia.to_numpy(), B, seed)
        c = out["cine"]
        c["n_pares"], c["n_franquicias"] = int(len(pc)), int(pc.franquicia.nunique())
        c["perfil"] = perfil(pc, "s", dims, Wc)
        c["general"] = est(pc["ds_general"], Wc)
        c["composicion"] = composicion(pc, "s", dims, Wc)
        if "comparacion" in usables:
            c["comparacion"] = comparacion_explicita(pc, agg, "cine", "tconst_2", Wc)
            c["comparacion_en_originales"] = float(agg[(agg.medio == "cine") & agg.obra.isin(set(cp.tconst_1) - set(cp.tconst_2))]
                                                   [["comp_peor", "comp_igual", "comp_mejor"]].sum(axis=1).mean())
        if "comercial" in usables:
            c["comercial"] = est(pc["ds_comercial"], Wc)
        # Control: siguiente película original del director
        pdr = pares_con(agg, "cine", cd, "tconst_1", "tconst_2", "s")
        pdr = pares_con(agg, "cine", pdr, "tconst_1", "tconst_sig", "g")
        if len(pdr):
            Wd = core.cluster_weights(pdr.franquicia.to_numpy(), B, seed)
            comp_s = composicion(pdr, "s", dims, Wd)
            comp_g = composicion(pdr, "g", dims, Wd)
            ctrl = {"n_pares": int(len(pdr)),
                    "perfil_secuela": perfil(pdr, "s", dims, Wd), "perfil_siguiente": perfil(pdr, "g", dims, Wd),
                    "general_secuela": est(pdr["ds_general"], Wd), "general_siguiente": est(pdr["dg_general"], Wd),
                    "composicion_secuela": comp_s, "composicion_siguiente": comp_g}
            ctrl["perfil_diferencia"] = {x: est(pdr[f"ds_n_{x}"] - pdr[f"dg_n_{x}"], Wd) for x in dims}
            if "_boot" in comp_s and "_boot" in comp_g:
                ctrl["composicion_diferencia"] = {
                    x: {"media": comp_s["proporcion"][x]["media"] - comp_g["proporcion"][x]["media"],
                        "ic": core._ci(comp_s["_boot"][:, j] - comp_g["_boot"][:, j])} for j, x in enumerate(dims)}
            c["control_director"] = ctrl

    if "puntaje" in rc and "general" in usables:
        x = rc[(rc.medio == "anime")].dropna(subset=["puntaje"])
        if len(x) >= 10:
            out["control_puntaje"] = {"corr": float(np.corrcoef(x.general, x.puntaje.astype(float))[0, 1]),
                                      "n": int(len(x))}

    pa = pares_con(agg, "anime", am, "id_1", "id_2", "s")
    if len(pa):
        Wa = core.cluster_weights(pa.franquicia.to_numpy(), B, seed)
        a = out["anime"]
        a["n_pares"], a["n_franquicias"] = int(len(pa)), int(pa.franquicia.nunique())
        a["perfil"] = perfil(pa, "s", dims, Wa)
        a["general"] = est(pa["ds_general"], Wa)
        a["composicion"] = composicion(pa, "s", dims, Wa)
        if "comparacion" in usables:
            a["comparacion"] = comparacion_explicita(pa, agg, "anime", "id_2", Wa)
            a["comparacion_en_originales"] = float(agg[(agg.medio == "anime") & agg.obra.isin(set(ap.id_1.astype(int)) - set(ap.id_2.astype(int)))]
                                                   [["comp_peor", "comp_igual", "comp_mejor"]].sum(axis=1).mean())
        if "comercial" in usables:
            a["comercial"] = est(pa["ds_comercial"], Wa)
        if "realizacion" in dims:
            x = pa["ds_c_realizacion"].to_numpy(float)
            cambio = ~pa.mismo_estudio.to_numpy(bool)
            if cambio.any() and (~cambio).any():
                Wc1, Wc0 = Wa * cambio, Wa * ~cambio
                boot = wmean(x, Wc1) - wmean(x, Wc0)
                a["cambio_estudio"] = {"cambio": float(x[cambio].mean()), "mismo": float(x[~cambio].mean()),
                                       "diferencia": float(x[cambio].mean() - x[~cambio].mean()),
                                       "ic": core._ci(boot), "n_cambio": int(cambio.sum()),
                                       "n_mismo": int((~cambio).sum())}

    # C. Vínculo con la caída
    out["vinculo"] = {}
    mus_c = run.mu_specs("cine", d["cine_referencia"])
    mu_all = mus_c["principal"].predict(cp, run.CINE_RENAME)
    rho_c = core._pairs_stats(cp.nota_1.to_numpy(float) - mu_all, cp.nota_2.to_numpy(float) - mu_all,
                              np.ones(len(cp)))["rho"]
    if len(pc) >= R.MIN_PARES and dims:
        mu = mus_c["principal"].predict(pc, run.CINE_RENAME)
        y = (pc.nota_2.to_numpy(float) - mu) - rho_c * (pc.nota_1.to_numpy(float) - mu)
        out["vinculo"]["cine"] = vinculo(pc, y, {x: f"ds_n_{x}" for x in dims}, Wc)
        out["vinculo"]["cine"]["rho"] = float(rho_c)
    if tags is not None and "tags" in out:
        con = out["tags"]["_con"]
        pt = cp[cp.tconst_1.isin(con.index) & cp.tconst_2.isin(con.index)].copy()
        ks = [k for k in con.columns if k != "franquicia"]
        if len(pt) >= R.MIN_PARES and ks:
            for k in ks:
                pt[f"dt_{k}"] = con.loc[pt.tconst_2, k].to_numpy() - con.loc[pt.tconst_1, k].to_numpy()
            mu = mus_c["principal"].predict(pt, run.CINE_RENAME)
            y = (pt.nota_2.to_numpy(float) - mu) - rho_c * (pt.nota_1.to_numpy(float) - mu)
            Wt = core.cluster_weights(pt.franquicia.to_numpy(), B, seed)
            out["vinculo"]["cine_tags"] = vinculo(pt, y, {k: f"dt_{k}" for k in ks}, Wt)

    if len(pa) and dims:
        mus_a = run.mu_specs("anime", d["anime_referencia"])
        wu = core.within_user(d["anime_usuarios"], am, B=10, seed=seed, min_continuers=30)
        eta = wu["por_par"].eta_p
        sub = am.set_index("id_1").loc[wu["_ids"]].reset_index()
        mu = mus_a["principal"].predict(sub, run.ANIME_RENAME)
        rho_a = core._pairs_stats(sub.nota_media_1.to_numpy(float) - mu, sub.nota_media_2.to_numpy(float) - mu,
                                  np.ones(len(sub)))["rho"]
        q = pa[pa.id_1.isin(eta.index)].copy()
        if len(q) >= R.MIN_PARES:
            mu = mus_a["principal"].predict(q, run.ANIME_RENAME)
            y = ((q.nota_media_2.to_numpy(float) - mu) - rho_a * (q.nota_media_1.to_numpy(float) - mu)
                 - eta.loc[q.id_1].to_numpy(float))
            Wq = core.cluster_weights(q.franquicia.to_numpy(), B, seed)
            out["vinculo"]["anime"] = vinculo(q, y, {x: f"ds_n_{x}" for x in dims}, Wq)
            out["vinculo"]["anime"]["rho"] = float(rho_a)
        else:
            out["vinculo"]["anime"] = {"n_pares": int(len(q)), "nota": f"menos de {R.MIN_PARES} pares"}
    if "cine" not in out["vinculo"] and len(pc):
        out["vinculo"]["cine"] = {"n_pares": int(len(pc)), "nota": f"menos de {R.MIN_PARES} pares"}

    out["predicciones"] = predicciones(out)
    return out


# ---------------------------------------------------------------------------
# Predicciones
# ---------------------------------------------------------------------------

def _excluye_cero(ic, signo: int) -> bool:
    return (ic[0] > 0) if signo > 0 else (ic[1] < 0)


def predicciones(o: dict) -> dict:
    P = {}
    t = o.get("tags", {}).get("contraste", {})
    if "franquicia" in t:
        P["P1"] = _excluye_cero(t["franquicia"]["ic"], 1)
    if "formula" in t and "original" in t:
        P["P2"] = _excluye_cero(t["formula"]["ic"], 1) and _excluye_cero(t["original"]["ic"], -1)
    if "novedad" in o["dimensiones"]:
        res = []
        for m in ["cine", "anime"]:
            pf = o[m].get("perfil")
            if pf:
                res.append(min(pf, key=lambda k: pf[k]["media"]) == "novedad")
        P["P3"] = all(res) if res else None
    if {"novedad", "historia"} <= set(o["dimensiones"]):
        res = []
        for m in ["cine", "anime"]:
            pr = o[m].get("composicion", {}).get("proporcion")
            if pr:
                res.append(pr["novedad"]["media"] + pr["historia"]["media"] > 0.5)
        P["P4"] = all(res) if res else None
        cd = o["cine"].get("control_director", {}).get("composicion_diferencia", {})
        if "novedad" in cd:
            P["P5"] = _excluye_cero(cd["novedad"]["ic"], 1)
    cc, ca = o["cine"].get("comparacion", {}), o["anime"].get("comparacion", {})
    if "peor" in cc and "peor" in ca:
        P["P6"] = (cc["peor"]["media"] > cc["mejor"]["media"] and ca["peor"]["media"] > ca["mejor"]["media"]
                   and ca["peor"]["media"] < cc["peor"]["media"])
    if "cambio_estudio" in o["anime"]:
        P["P7"] = _excluye_cero(o["anime"]["cambio_estudio"]["ic"], 1)
    res = []
    for m in ["cine", "anime"]:
        v = o["vinculo"].get(m, {}).get("coef")
        if v and "novedad" in v:
            res.append(max(v, key=lambda k: v[k]["beta"]) == "novedad")
    if res:
        P["P8"] = all(res)
    return P


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

def _f(x, nd=2, signo=True):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/d"
    s = f"{x:+.{nd}f}" if signo else f"{x:.{nd}f}"
    return s.replace(".", ",").replace("-", "−")


def _ic(ic, nd=2):
    return f"[{_f(ic[0], nd)}; {_f(ic[1], nd)}]"


def _pct(x):
    return "n/d" if x is None or np.isnan(x) else f"{100 * x:.0f} %".replace("-", "−")


def _icpct(ic):
    return f"[{_pct(ic[0])}; {_pct(ic[1])}]"


def reporte(o: dict, validacion: dict | None) -> str:
    L = ["# Fase 3: ¿por qué las secuelas son peores? Resultados", "",
         f"Generado el {date.today().isoformat()} con `python -m src.porque.analisis`. Plan: "
         "[`docs/prerregistro_fase3.md`](../docs/prerregistro_fase3.md). Intervalos al 95 % por bootstrap de franquicias.", ""]
    if validacion is None:
        L += ["> **Sin validación:** no hay `reports/validacion_resenas.json`, así que se usaron todos los campos. "
              "Estos números no cuentan como resultado.", ""]
    else:
        fuera = [c["campo"] for c in validacion["campos"] if not c["usable"]]
        L += [f"Reviews codificadas con `{validacion['modelo']}`. Campos descartados por kappa menor a "
              f"{_f(R.KAPPA_MIN, 2, False)}: {', '.join(f'`{c}`' for c in fuera) if fuera else 'ninguno'}.", ""]
    L += [f"Reviews codificadas en el análisis: {o['resenas']['cine']} de cine y {o['resenas']['anime']} de anime.", ""]
    if "control_puntaje" in o:
        L += [f"Control externo: en anime, el veredicto `general` que asigna el modelo correlaciona "
              f"{_f(o['control_puntaje']['corr'], 2, False)} con el puntaje que la propia review le pone a la obra "
              f"({o['control_puntaje']['n']} reviews).", ""]
    dims = o["dimensiones"]

    if "tags" in o:
        t = o["tags"]
        L += ["## A. Tags del Tag Genome (cine)", "",
              f"{t['n_pares']} pares con tags; {t['n_pares_director']} con control por director. Cambio medio de la "
              "relevancia (0 a 1) de la original a la secuela y de la original a la siguiente película original del "
              "mismo director.", "",
              "| Concepto | Tags | Secuela | Siguiente original | Diferencia | IC 95 % |",
              "| --- | --- | ---: | ---: | ---: | --- |"]
        for k, v in t["contraste"].items():
            L.append(f"| `{k}` | {', '.join(t['tags_usados'][k])} | {_f(v['secuela'], 3)} | "
                     f"{_f(v['siguiente_original'], 3)} | {_f(v['media'], 3)} | {_ic(v['ic'], 3)} |")
        L.append("")

    for m, titulo in [("cine", "B. Reviews de cine"), ("anime", "B. Reviews de anime")]:
        x = o[m]
        if not x:
            continue
        L += [f"## {titulo}", "", f"{x['n_pares']} pares ({x['n_franquicias']} franquicias) con al menos "
              f"{R.MIN_RESENAS_OBRA} reviews codificadas en cada parte.", "",
              f"**Veredicto general.** Cambio en el balance de reviews positivas menos negativas: "
              f"{_f(x['general']['media'])} {_ic(x['general']['ic'])}. Es el tamaño del halo.", "",
              "**Perfil y composición.** Cambio del balance (elogios menos críticas) por dimensión, y qué parte de "
              "las críticas de más se lleva cada una (una parte negativa quiere decir que esa dimensión recibe menos "
              "críticas en la secuela).", "",
              "| Dimensión | Δ balance | IC 95 % | Parte de las críticas de más | IC 95 % |",
              "| --- | ---: | --- | ---: | --- |"]
        comp = x["composicion"].get("proporcion", {})
        for k in dims:
            pf = x["perfil"][k]
            cm = comp.get(k)
            L.append(f"| {NOMBRE[k]} | {_f(pf['media'])} | {_ic(pf['ic'])} | "
                     f"{_pct(cm['media']) if cm else 'n/d'} | {_icpct(cm['ic']) if cm else ''} |")
        if "nota" in x["composicion"]:
            L.append(f"\n{x['composicion']['nota']}.")
        L.append("")
        if "comparacion" in x and "peor" in x["comparacion"]:
            cc = x["comparacion"]
            L += [f"**Comparación con la entrega anterior.** {_pct(cc['prop_comparan'])} de las reviews de secuelas "
                  f"comparan ({cc['comparan']} de {cc['resenas_secuela']}); en las originales lo hace "
                  f"{_pct(x['comparacion_en_originales'])} (falsos positivos). Entre las que comparan: peor "
                  f"{_pct(cc['peor']['media'])}, igual {_pct(cc['igual']['media'])}, mejor {_pct(cc['mejor']['media'])}.", ""]
        if "comercial" in x:
            L += [f"**Motivo comercial.** Cambio en la proporción de reviews que lo mencionan: "
                  f"{_f(x['comercial']['media'] * 100, 1)} puntos porcentuales {_ic([v * 100 for v in x['comercial']['ic']], 1)}.", ""]
        if m == "anime" and "cambio_estudio" in x:
            ce = x["cambio_estudio"]
            L += [f"**Cambio de estudio.** Cambio en la proporción de críticas a la realización: "
                  f"{_f(ce['cambio'])} con cambio de estudio ({ce['n_cambio']} pares) y {_f(ce['mismo'])} sin cambio "
                  f"({ce['n_mismo']}); diferencia {_f(ce['diferencia'])} {_ic(ce['ic'])}.", ""]
        if m == "cine" and "control_director" in x:
            c = x["control_director"]
            L += [f"**Control: siguiente película original del director** ({c['n_pares']} pares). Veredicto general: "
                  f"{_f(c['general_secuela']['media'])} en la secuela y {_f(c['general_siguiente']['media'])} en la "
                  "siguiente original.", "",
                  "| Dimensión | Δ balance secuela − siguiente | IC 95 % | Parte de las críticas de más: secuela − siguiente | IC 95 % |",
                  "| --- | ---: | --- | ---: | --- |"]
            cdif = c.get("composicion_diferencia", {})
            for k in dims:
                pdif = c["perfil_diferencia"][k]
                cd_ = cdif.get(k)
                L.append(f"| {NOMBRE[k]} | {_f(pdif['media'])} | {_ic(pdif['ic'])} | "
                         f"{_f(cd_['media'] * 100, 0) + ' pp' if cd_ else 'n/d'} | "
                         f"{_ic([v * 100 for v in cd_['ic']], 0) if cd_ else ''} |")
            L.append("")

    if o["vinculo"]:
        L += ["## C. Qué va junto con la caída", "",
              "Regresión de la parte de la caída que no explica la calidad heredada (en anime, también sin la "
              "autoselección) sobre los cambios de cada dimensión, divididos por su desvío. Por el halo, se lee como "
              "asociación.", ""]
        for m, v in o["vinculo"].items():
            if "coef" not in v:
                L += [f"**{m}:** {v.get('nota', '')} ({v['n_pares']}).", ""]
                continue
            L += [f"**{m}** ({v['n_pares']} pares, R² = {_f(v['r2'], 2, False)}, caída media {_f(v['y_media'])}, "
                  f"constante {_f(v['constante']['media'])} {_ic(v['constante']['ic'])})", "",
                  "| Variable | Coeficiente | IC 95 % | Caída que acompaña | Parte de la caída media |",
                  "| --- | ---: | --- | ---: | ---: |"]
            for k, c in sorted(v["coef"].items(), key=lambda kv: -kv[1]["beta"]):
                L.append(f"| {NOMBRE.get(k, k)} | {_f(c['beta'])} | {_ic(c['ic'])} | {_f(c['contribucion'])} | "
                         f"{_pct(c['parte_de_la_caida'])} |")
            L.append("")

    texto = {"P1": "Control: `franquicia` sube en las secuelas y no en la siguiente película del director",
             "P2": "Tags: sube `formula` y baja `original` más que en la siguiente película del director",
             "P3": "`novedad` es la dimensión que más empeora, en cine y en anime",
             "P4": "`novedad` e `historia` se llevan más de la mitad de las críticas de más",
             "P5": "`novedad` pesa más en las críticas de más de las secuelas que en las de la siguiente película",
             "P6": "Entre las que comparan, peor > mejor en los dos medios, y menos 'peor' en anime",
             "P7": "Las críticas a la realización suben más con cambio de estudio",
             "P8": "`novedad` tiene el coeficiente más grande en la sección C (exploratoria)"}
    L += ["## Predicciones", "", "| # | Predicción | Resultado |", "| --- | --- | --- |"]
    for k, tx in texto.items():
        v = o["predicciones"].get(k)
        L.append(f"| {k} | {tx} | {'no evaluable' if v is None else ('se cumplió' if v else 'no se cumplió')} |")
    return "\n".join(L) + "\n"


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items() if not str(k).startswith("_")}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating, np.integer, np.bool_)):
        return x.item()
    return x


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--B", type=int, default=2000)
    ap.add_argument("--modelo", default=R.MODELO)
    ap.add_argument("--sin-validacion", action="store_true")
    args = ap.parse_args(argv)

    usables, val = campos_usables(args.modelo, args.sin_validacion)
    if val is None and not args.sin_validacion:
        print("Falta la validación (reports/validacion_resenas.json). Corré `python -m src.porque.codificar kappa`, "
              "o usá --sin-validacion para una prueba.")
        return 1
    d = run.load(DATA_PROCESSED)
    rc = resenas_codificadas(args.modelo)
    if rc.empty:
        print("No hay reviews codificadas: corré `python -m src.porque.codificar todo`.")
        return 1
    tp = DATA_INTERIM / "genome_tags.parquet"
    tags = pd.read_parquet(tp) if tp.exists() else None
    o = analizar(d, rc, tags, usables, args.B)
    md = reporte(o, val)
    REPORTS.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(md, encoding="utf-8")
    REPORT_JSON.write_text(json.dumps(_jsonable(o), indent=2, ensure_ascii=False), encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())