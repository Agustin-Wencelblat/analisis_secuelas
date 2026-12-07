"""Estimadores. Son los mismos que después se corren sobre los datos reales:
solo usan lo que se observa (notas, selección, covariables, notas por
usuario), nunca las variables latentes de la simulación.
"""

from __future__ import annotations

import numpy as np


def naive(Y1: np.ndarray, Y2: np.ndarray, S: np.ndarray) -> float:
    """Diferencia ingenua E[Y2 - Y1 | S = 1]."""
    return float(np.mean(Y2[S] - Y1[S]))


def group_means(Y1: np.ndarray, X: np.ndarray | None) -> np.ndarray:
    """mu(X): media de Y1 entre TODAS las obras (con y sin secuela) de cada grupo."""
    if X is None:
        return np.full_like(Y1, Y1.mean())
    mu = np.empty_like(Y1)
    for g in np.unique(X):
        m = X == g
        mu[m] = Y1[m].mean()
    return mu


def pairs_regression(
    Y1: np.ndarray, Y2: np.ndarray, S: np.ndarray, X: np.ndarray | None = None
) -> dict[str, float]:
    """Regresión de pares (estrategia 1).

    Ajusta  Y2 - mu(X) = a + b (Y1 - mu(X))  entre las obras con secuela.
    Bajo A1–A6:  b = rho,  a = delta + eta,  y la caída por regresión a la
    media es  rm = (1 - b) * media(Y1 - mu(X) | S).  Por construcción,
    ingenua = a - rm.

    Devuelve también errores estándar HC1 de a y b.
    """
    mu = group_means(Y1, X)
    d1 = Y1[S] - mu[S]
    d2 = Y2[S] - mu[S]
    n = d1.size
    Z = np.column_stack([np.ones(n), d1])
    coef, *_ = np.linalg.lstsq(Z, d2, rcond=None)
    resid = d2 - Z @ coef
    bread = np.linalg.inv(Z.T @ Z)
    meat = (Z * resid[:, None] ** 2).T @ Z
    cov = bread @ meat @ bread * n / (n - 2)
    a, b = coef
    return {
        "rho": float(b),
        "delta_plus_eta": float(a),
        "rm": float((1 - b) * d1.mean()),
        "se_rho": float(np.sqrt(cov[1, 1])),
        "se_delta_plus_eta": float(np.sqrt(cov[0, 0])),
        "n_pairs": int(n),
    }


def within_user(R1: np.ndarray, R2: np.ndarray, cont: np.ndarray) -> dict[str, float]:
    """Comparación dentro del mismo usuario (estrategia 2), con corrección.

    R1, R2, cont: matrices (obras con secuela) x (usuarios de la parte 1).
    R2 vale NaN para quien no siguió.

    1. Entre los que siguieron, ajusta  R_u2 = alpha_i + b R_u1  con efectos
       fijos por obra. La selección es sobre el regresor R_u1, así que b no
       queda sesgada.
    2. La nota que le pondría a la parte 2 el usuario promedio de la parte 1
       es  alpha_i + b * media_todos(R_u1),  y la autoselección queda

           eta_i = b * ( media_siguen(R_u1) - media_todos(R_u1) ).

    El estimador "ingenuo dentro del usuario" (promedio de R_u2 - R_u1 entre
    los que siguieron) se devuelve para mostrar su sesgo: elimina eta pero
    agrega una regresión a la media a nivel usuario.
    """
    n_cont = cont.sum(axis=1)
    R1c = np.where(cont, R1, np.nan)
    m1c = np.nanmean(R1c, axis=1)
    m2c = np.nanmean(R2, axis=1)
    d1 = np.where(cont, R1 - m1c[:, None], 0.0)
    d2 = np.where(cont, R2 - m2c[:, None], 0.0)
    b = float((d1 * d2).sum() / (d1 * d1).sum())

    gap = m1c - R1.mean(axis=1)
    eta_i = b * gap
    naive_within = np.nanmean(R2 - R1c, axis=1)
    return {
        "eta": float(eta_i.mean()),
        "slope_user": b,
        "selection_gap": float(gap.mean()),
        "naive_within": float(naive_within.mean()),
        "retention": float((n_cont / cont.shape[1]).mean()),
    }


def decompose(sim, use_x: bool = True, user_level: bool = True) -> dict[str, float]:
    """Corre todos los estimadores sobre una simulación (o datos con la misma forma).

    sim necesita los atributos observables: Y1, Y2, S, X, R1, R2, cont.
    """
    X = sim.X if use_x else None
    out = {"naive": naive(sim.Y1, sim.Y2, sim.S)}
    out.update(pairs_regression(sim.Y1, sim.Y2, sim.S, X))
    if user_level:
        wu = within_user(sim.R1, sim.R2, sim.cont)
        out.update(wu)
        out["delta"] = out["delta_plus_eta"] - wu["eta"]
    return out


def chain_diff_corr(Y: np.ndarray) -> dict[str, float]:
    """Test de A5 en cadenas de 3+ entregas.

    Con theta constante, las diferencias consecutivas D_t = Y_{t+1} - Y_t
    cumplen Corr(D_t, D_{t+1}) = -1/2. Si además hay un componente que se
    acumula (paseo aleatorio con varianza s_u^2) y uno transitorio (s_e^2),

        Corr = -s_e^2 / (s_u^2 + 2 s_e^2)   =>   s_u^2 / s_e^2 = -1/Corr - 2.
    """
    D = np.diff(Y, axis=1)
    x = D[:, :-1].ravel()
    y = D[:, 1:].ravel()
    r = float(np.corrcoef(x, y)[0, 1])
    ratio = -1.0 / r - 2.0 if r < 0 else np.inf
    return {"corr": r, "perm_over_trans": float(ratio)}