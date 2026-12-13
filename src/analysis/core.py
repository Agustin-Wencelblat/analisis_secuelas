"""Estimadores del análisis (Fase 2) sobre las tablas de data/processed.

Son las mismas ideas que `sim/estimators.py`, adaptadas a los datos reales:

* mu(X) se estima con una regresión lineal sobre la población de referencia
  (todas las obras comparables, tengan secuela o no), no con medias por grupo.
* Los intervalos salen de un bootstrap por franquicia: se remuestrean
  franquicias enteras, así que la dependencia entre pares de una misma saga
  queda contemplada.
* La corrección dentro del usuario se calcula con estadísticos suficientes por
  par, para que el bootstrap sea rápido aun con cientos de miles de filas.

Notación (ver README): Y1, Y2 notas agregadas; d_k = Y_k - mu(X); en la
regresión de pares d2 = a + b d1, con b = rho, a = delta + eta y
RM = (1 - b) * media(d1). Por construcción, ingenua = a - RM.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# mu(X)
# ---------------------------------------------------------------------------

@dataclass
class MuModel:
    num_cols: list[str]
    cat_cols: list[str]
    levels: dict
    coef: np.ndarray
    r2: float
    sd_y: float

    def design(self, df: pd.DataFrame, rename: dict | None = None) -> np.ndarray:
        d = df.rename(columns=rename or {})
        cols = [np.ones(len(d))]
        for c in self.num_cols:
            cols.append(d[c].astype(float).to_numpy())
        for c in self.cat_cols:
            v = d[c].to_numpy()
            for lev in self.levels[c][1:]:          # el primer nivel es la base
                cols.append((v == lev).astype(float))
        return np.column_stack(cols)

    def predict(self, df: pd.DataFrame, rename: dict | None = None) -> np.ndarray:
        return self.design(df, rename) @ self.coef


def fit_mu(ref: pd.DataFrame, y: str, num_cols: list[str], cat_cols: list[str] = ()) -> MuModel:
    """Regresión lineal de la nota sobre X en la población de referencia."""
    cat_cols = list(cat_cols)
    levels = {c: sorted(ref[c].dropna().unique().tolist()) for c in cat_cols}
    m = MuModel(list(num_cols), cat_cols, levels, np.zeros(1), 0.0, float(ref[y].std()))
    X = m.design(ref)
    yv = ref[y].astype(float).to_numpy()
    coef, *_ = np.linalg.lstsq(X, yv, rcond=None)
    resid = yv - X @ coef
    m.coef = coef
    m.r2 = 1 - resid.var() / yv.var()
    return m


# ---------------------------------------------------------------------------
# Bootstrap por franquicia
# ---------------------------------------------------------------------------

def cluster_weights(clusters: np.ndarray, B: int, seed: int) -> np.ndarray:
    """Matriz (B, n) de pesos: cuántas veces entra cada fila en cada réplica,
    remuestreando franquicias enteras con reposición."""
    rng = np.random.default_rng(seed)
    codes, uniq = pd.factorize(clusters)
    G = len(uniq)
    draws = rng.integers(0, G, size=(B, G))
    counts = np.zeros((B, G))
    np.add.at(counts, (np.repeat(np.arange(B), G), draws.ravel()), 1)
    return counts[:, codes]


def _ci(draws: np.ndarray) -> tuple[float, float]:
    lo, hi = np.nanpercentile(draws, [2.5, 97.5])
    return float(lo), float(hi)


# ---------------------------------------------------------------------------
# Regresión de pares
# ---------------------------------------------------------------------------

def _pairs_stats(d1: np.ndarray, d2: np.ndarray, w: np.ndarray) -> dict:
    """Regresión ponderada d2 = a + b d1. `w` puede ser (n,) o (B, n)."""
    sw = w.sum(-1)
    m1 = (w * d1).sum(-1) / sw
    m2 = (w * d2).sum(-1) / sw
    c11 = (w * d1 * d1).sum(-1) / sw - m1 ** 2
    c12 = (w * d1 * d2).sum(-1) / sw - m1 * m2
    b = c12 / c11
    a = m2 - b * m1
    rm = (1 - b) * m1
    return {"rho": b, "delta_plus_eta": a, "rm": rm, "naive": m2 - m1}


def pairs_regression(y1, y2, mu, clusters, B: int = 2000, seed: int = 0) -> dict:
    """Regresión de pares con intervalos por bootstrap de franquicias.

    Devuelve las estimaciones puntuales, los intervalos al 95 % y las
    réplicas (para combinarlas con otras estimaciones sobre las mismas
    franquicias)."""
    y1, y2, mu = (np.asarray(v, dtype=float) for v in (y1, y2, mu))
    d1, d2 = y1 - mu, y2 - mu
    point = _pairs_stats(d1, d2, np.ones_like(d1))
    W = cluster_weights(np.asarray(clusters), B, seed)
    boot = _pairs_stats(d1, d2, W)
    out = {k: float(v) for k, v in point.items()}
    out.update({f"ic_{k}": _ci(v) for k, v in boot.items()})
    out["n_pares"] = int(len(d1))
    out["n_franquicias"] = int(pd.Series(clusters).nunique())
    out["mean_d1"] = float(d1.mean())
    out["_boot"] = boot
    return out


# ---------------------------------------------------------------------------
# Corrección dentro del usuario
# ---------------------------------------------------------------------------

def user_pair_stats(users: pd.DataFrame, extra: list[str] = ()) -> pd.DataFrame:
    """Estadísticos suficientes por par.

    Para todos los que puntuaron la parte 1 (A) y para los que además
    puntuaron la parte 2 (C): tamaños, medias de los regresores (r_1 y los
    `extra`) y, dentro de C, sumas de productos cruzados centrados para la
    regresión con efectos fijos por par.
    """
    xs = ["r_1"] + list(extra)
    rows = []
    for pid, g in users.groupby("id_1", sort=False):
        X = g[xs].to_numpy(float)
        c = g.r_2.notna().to_numpy()
        Xc, yc = X[c], g.r_2.to_numpy(float)[c]
        row = {"id_1": pid, "n_A": len(g), "n_C": int(c.sum())}
        mA = X.mean(0)
        for j, x in enumerate(xs):
            row[f"mA_{x}"] = mA[j]
        if c.sum() >= 2:
            mC, my = Xc.mean(0), yc.mean()
            Xd, yd = Xc - mC, yc - my
            Sxx, Sxy = Xd.T @ Xd, Xd.T @ yd
            r1d = Xc[:, 0] - mC[0]
        else:
            mC, my = np.full(len(xs), np.nan), np.nan
            Sxx, Sxy = np.zeros((len(xs), len(xs))), np.zeros(len(xs))
            r1d = np.zeros(0)
        for j, x in enumerate(xs):
            row[f"mC_{x}"] = mC[j]
        row["mC_r_2"] = my
        row["mC_diff"] = float((yc - Xc[:, 0]).mean()) if c.sum() else np.nan
        row["Sxx"] = Sxx
        row["Sxy"] = Sxy
        rows.append(row)
    return pd.DataFrame(rows).set_index("id_1")


def _eta_from_stats(st: pd.DataFrame, w: np.ndarray, xs: list[str]) -> dict:
    """eta_p = b' (media_C(x) - media_A(x)), con b de la regresión con efectos
    fijos agrupada entre pares. `w` es (n_pares,) o (B, n_pares)."""
    k = len(xs)
    Sxx = np.stack(st.Sxx.to_numpy())                 # (n, k, k)
    Sxy = np.stack(st.Sxy.to_numpy())                 # (n, k)
    gap = np.column_stack([st[f"mC_{x}"] - st[f"mA_{x}"] for x in xs])   # (n, k)
    W = np.atleast_2d(w)
    SXX = np.einsum("bn,nij->bij", W, Sxx)
    SXY = np.einsum("bn,ni->bi", W, Sxy)
    b = np.linalg.solve(SXX, SXY[..., None])[..., 0]  # (B, k)
    eta_p = gap @ b.T                                  # (n, B)
    eta = (W * eta_p.T).sum(1) / W.sum(1)
    naive_within = (W * st.mC_diff.to_numpy()).sum(1) / W.sum(1)
    out = {"eta": eta, "b": b, "naive_within": naive_within, "eta_p": eta_p}
    if np.ndim(w) == 1:
        out = {k2: (v[0] if k2 != "eta_p" else v[:, 0]) for k2, v in out.items()}
    return out


def within_user(users: pd.DataFrame, pairs: pd.DataFrame, extra: list[str] = (),
                B: int = 2000, seed: int = 0, min_continuers: int = 30) -> dict:
    """Autoselección por par y promedio, con bootstrap por franquicia.

    `pairs` define qué pares entran (columna id_1) y su franquicia. Solo se
    usan los pares con al menos `min_continuers` usuarios que puntuaron las
    dos partes.
    """
    xs = ["r_1"] + list(extra)
    st = user_pair_stats(users[users.id_1.isin(pairs.id_1)], extra)
    st = st[st.n_C >= min_continuers]
    fr = pairs.set_index("id_1").loc[st.index, "franquicia"].to_numpy()
    point = _eta_from_stats(st, np.ones(len(st)), xs)
    W = cluster_weights(fr, B, seed)
    boot = _eta_from_stats(st, W, xs)
    per_pair = pd.DataFrame({"eta_p": point["eta_p"], "n_A": st.n_A, "n_C": st.n_C,
                             "gap_r1": st["mC_r_1"] - st["mA_r_1"],
                             "mC_r_2": st.mC_r_2}, index=st.index)
    return {"eta": float(point["eta"]), "ic_eta": _ci(boot["eta"]),
            "b": point["b"].tolist(), "ic_b_r1": _ci(boot["b"][:, 0]),
            "naive_within": float(point["naive_within"]), "ic_naive_within": _ci(boot["naive_within"]),
            "n_pares": int(len(st)), "por_par": per_pair, "_boot_eta": boot["eta"], "_W": W,
            "_ids": st.index.to_numpy()}


def within_user_reweighted(users: pd.DataFrame, ids, bins=(0, 50, 60, 70, 80, 90, 101),
                           b_within: float = 0.0) -> pd.Series:
    """Versión que no supone que E[r2 | r1] es lineal en todo el rango.

    Por par: en cada tramo de r1, la media de r2 entre los que siguieron,
    corregida dentro del tramo con una pendiente local `b_within` (porque
    también dentro del tramo siguen los de r1 más alto), y promediada con la
    distribución de r1 de todos los que puntuaron la parte 1.
    eta_p = media_C(r2) - ese promedio.

    Si un tramo tiene usuarios en A pero nadie siguió, se extrapola desde la
    media de los que siguieron con la misma pendiente."""
    u = users[users.id_1.isin(ids)].copy()
    u["tramo"] = pd.cut(u.r_1, bins=list(bins), right=False)
    if u.tramo.isna().any():
        raise ValueError(f"{int(u.tramo.isna().sum())} puntajes quedan fuera de los tramos {list(bins)}")
    out = {}
    for pid, g in u.groupby("id_1", sort=False):
        c = g[g.r_2.notna()]
        if len(c) < 2:
            continue
        pA = g.tramo.value_counts(normalize=True)
        mA = g.groupby("tramo", observed=True).r_1.mean()
        mC = c.groupby("tramo", observed=True).r_1.mean()
        yC = c.groupby("tramo", observed=True).r_2.mean()
        exp = 0.0
        for tramo, p in pA.items():
            if p == 0:
                continue
            if tramo in yC.index:
                exp += p * (yC[tramo] + b_within * (mA[tramo] - mC[tramo]))
            else:
                exp += p * (c.r_2.mean() + b_within * (mA[tramo] - c.r_1.mean()))
        out[pid] = c.r_2.mean() - exp
    return pd.Series(out, name="eta_p_reponderado")


# ---------------------------------------------------------------------------
# Cadenas (A5)
# ---------------------------------------------------------------------------

def chain_corr(pairs: pd.DataFrame, y1: str, y2: str, order: str = "parte") -> dict:
    """Correlación entre diferencias consecutivas Delta_t y Delta_{t+1} dentro
    de cada saga, usando pares consecutivos (parte t y t+1 de la misma saga)."""
    p = pairs.sort_values(["franquicia", order])
    d = (p[y2] - p[y1]).to_numpy()
    f = p.franquicia.to_numpy()
    o = p[order].to_numpy()
    same = (f[1:] == f[:-1]) & (o[1:] == o[:-1] + 1)
    x, y = d[:-1][same], d[1:][same]
    r = float(np.corrcoef(x, y)[0, 1]) if len(x) > 2 else float("nan")
    return {"corr": r, "n": int(len(x)),
            "perm_sobre_trans": float(-1 / r - 2) if r < 0 else float("inf")}