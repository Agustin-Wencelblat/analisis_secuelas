"""Experimentos de simulación: replicaciones, sensibilidad a supuestos y potencia.

El notebook 00_simulacion solo llama a estas funciones y grafica.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .estimators import chain_diff_corr, decompose
from .model import ANIME, CINE, Params, simulate, simulate_chains, truth, with_

KEYS = ["naive", "delta", "eta", "rm", "delta_plus_eta", "rho"]


def run_reps(p: Params, n_reps: int = 200, seed0: int = 0, **kw) -> pd.DataFrame:
    """Una fila por replicación con verdad (true_*) y estimación (est_*)."""
    rows = []
    for s in range(seed0, seed0 + n_reps):
        sim = simulate(p, s)
        tr, est = truth(sim), decompose(sim, **kw)
        row = {f"true_{k}": tr[k] for k in KEYS}
        row.update({f"est_{k}": est[k] for k in KEYS if k in est})
        row["est_naive_within"] = est.get("naive_within", np.nan)
        row["n_pairs"] = est["n_pairs"]
        rows.append(row)
    return pd.DataFrame(rows)


def n_works_for(n_pairs: int, p: Params) -> int:
    return int(round(n_pairs / p.share_sequel))


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """Verdad media, estimación media, sesgo y DE entre replicaciones."""
    out = []
    for k in KEYS:
        if f"est_{k}" not in df:
            continue
        t, e = df[f"true_{k}"], df[f"est_{k}"]
        out.append({"estimando": k, "verdad": t.mean(), "estimacion": e.mean(),
                    "sesgo": (e - t).mean(), "de": e.std()})
    return pd.DataFrame(out).set_index("estimando")


SCENARIOS: dict[str, tuple[Params, dict]] = {
    "Base (A1–A6 se cumplen)": (CINE, {}),
    "μ global, sin condicionar en X": (CINE, {"use_x": False}),
    "A2: selección también sobre θ": (with_(CINE, gamma_theta=0.5), {}),
    "A3: la nota se movió desde la decisión": (with_(CINE, drift_sd=0.3), {}),
    "A4: δ crece con la nota de la original": (with_(CINE, kappa_delta=0.3), {}),
    "A4: siguen según la nota absoluta": (with_(CINE, continuation="absolute"), {}),
    "A6: escala con techo": (with_(CINE, mu=8.3, clip=(1.0, 10.0)), {}),
}


def sensitivity(n_reps: int = 50) -> pd.DataFrame:
    """Sesgo medio de cada estimador bajo cada violación (escala de 1 a 10).

    Se usan muestras grandes (~480 pares) para que la tabla muestre sesgo,
    no ruido.
    """
    rows = []
    for name, (p, kw) in SCENARIOS.items():
        df = run_reps(p, n_reps, **kw)
        rows.append({
            "escenario": name,
            "ingenua − δ": (df.est_naive - df.true_delta).mean(),
            "ρ̂ − ρ": (df.est_rho - df.true_rho).mean(),
            "(δ+η̄)̂ − (δ+η̄)": (df.est_delta_plus_eta - df.true_delta_plus_eta).mean(),
            "η̄̂ − η̄": (df.est_eta - df.true_eta).mean(),
            "δ̂ − δ": (df.est_delta - df.true_delta).mean(),
        })
    return pd.DataFrame(rows).set_index("escenario")


def power(n_pairs_grid=(50, 100, 150, 250, 400, 600), n_reps: int = 200) -> pd.DataFrame:
    """DE de las estimaciones principales según la cantidad de pares.

    Cine: delta + eta (cota superior de delta). Anime: delta (con datos por usuario).
    """
    rows = []
    for n in n_pairs_grid:
        for medio, p, key in [("cine", CINE, "delta_plus_eta"), ("anime", ANIME, "delta")]:
            df = run_reps(with_(p, n_works=n_works_for(n, p)), n_reps, seed0=10_000)
            rows.append({"medio": medio, "estimando": key, "n_pares": n,
                         "de": df[f"est_{key}"].std(),
                         "sesgo": (df[f"est_{key}"] - df[f"true_{key}"]).mean()})
    return pd.DataFrame(rows)


def chains_curve(ratios=(0.0, 0.25, 0.5, 1.0, 2.0, 4.0), sd_trans: float = 0.5,
                 n_chains: int = 300, n_reps: int = 100) -> pd.DataFrame:
    """Correlación de diferencias consecutivas según s_u^2 / s_e^2."""
    rows = []
    for r in ratios:
        sd_perm = sd_trans * np.sqrt(r)
        cs = [chain_diff_corr(simulate_chains(n_chains, 4, sd_perm=sd_perm,
                                              sd_trans=sd_trans, rng=s))["corr"]
              for s in range(n_reps)]
        rows.append({"ratio": r, "teorica": -1 / (r + 2), "media": np.mean(cs),
                     "de": np.std(cs)})
    return pd.DataFrame(rows)