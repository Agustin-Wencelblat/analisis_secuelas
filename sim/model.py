"""Modelo generativo para la simulación de "¿Las secuelas son peores?".

Dos niveles:

* Obras. La obra i tiene calidad persistente theta_i y una calidad propia de
  cada entrega:  q_i1 = theta_i + eps_i1,  q_i2 = theta_i + delta_i + eps_i2.
* Usuarios. Cada obra tiene M usuarios que puntúan la parte 1:
  R_u1 = q_i1 + a_u + e_u1, con a_u el gusto del usuario por la franquicia.
  Siguen con la parte 2 los que la disfrutaron (selección sobre R_u1), y
  esos puntúan R_u2 = q_i2 + a_u + e_u2.

La nota agregada de cada parte es el promedio de quienes la puntuaron. La
autoselección eta_i no se agrega a mano: aparece sola, porque la parte 2 la
puntúan usuarios con a_u alto.

Cada perilla de `Params` que viola un supuesto del README está marcada con
el supuesto que rompe (A2–A6). Con los valores por defecto se cumplen todos.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


@dataclass(frozen=True)
class Params:
    # Tamaños
    n_works: int = 4000          # obras originales (con y sin secuela)
    n_users: int = 300           # usuarios que puntúan la parte 1 de cada obra

    # Calidad (escala tipo IMDb, 1–10)
    mu: float = 6.5              # media de theta para X = 0
    beta_x: float = 0.6          # corrimiento de theta para X = 1 (p. ej., franquicia grande)
    p_x: float = 0.3             # proporción de obras con X = 1
    sd_theta: float = 0.7        # calidad persistente de la franquicia
    sd_eps: float = 0.5          # calidad propia de cada entrega
    delta: float = -0.1          # efecto de ser secuela

    # Usuarios
    sd_taste: float = 0.8        # gusto persistente del usuario por la franquicia (a_u)
    sd_noise: float = 1.0        # ruido de cada puntuación (e_ut)

    # Qué obras reciben secuela
    share_sequel: float = 0.12   # fracción de obras que recibe secuela
    sel_x: float = 0.5           # efecto directo de X en la selección (observable)
    sel_noise: float = 0.5       # ruido de la decisión, independiente de todo lo demás

    # Quiénes siguen con la parte 2
    continuation: str = "relative"   # "relative": según el gusto relativo a la obra
                                     # "absolute": según la nota absoluta (viola A4)
    cont_threshold: float = 0.0      # umbral, en desvíos de R_u1
    cont_noise: float = 0.5

    # Violaciones de supuestos
    gamma_theta: float = 0.0     # A2: la selección usa theta más allá de Y1
    drift_sd: float = 0.0        # A3: la Y1 observada se movió desde la decisión
    kappa_delta: float = 0.0     # A4: delta_i = delta + kappa * (q_i1 - mu(X))
    clip: tuple[float, float] | None = None  # A6: escala acotada (techo y piso)


# Presets ilustrativos (no calibrados con datos reales). El anime difiere en
# que una segunda temporada casi no se ve sin la primera: siguen menos
# usuarios y más seleccionados.
CINE = Params(cont_threshold=-1.0)
ANIME = Params(cont_threshold=0.6, sd_taste=1.0)


@dataclass
class Simulation:
    params: Params
    X: np.ndarray              # (N,) covariable binaria
    theta: np.ndarray          # (N,)
    q1: np.ndarray             # (N,) calidad de la parte 1
    q2: np.ndarray             # (N,) calidad de la parte 2 (para todas, haya o no secuela)
    delta_i: np.ndarray        # (N,)
    taste_mean: np.ndarray     # (N,) media de a_u entre todos los usuarios de la parte 1
    Y1_decision: np.ndarray    # (N,) nota de la parte 1 cuando se decidió la secuela
    Y1: np.ndarray             # (N,) nota de la parte 1 observada hoy
    Y2: np.ndarray             # (N,) nota de la parte 2 (NaN si no hay secuela)
    S: np.ndarray              # (N,) bool: recibió secuela
    # Datos por usuario, solo para las obras con secuela
    R1: np.ndarray             # (n_sel, M) nota de cada usuario a la parte 1
    R2: np.ndarray             # (n_sel, M) nota a la parte 2 (NaN si no siguió)
    cont: np.ndarray           # (n_sel, M) bool: siguió con la parte 2
    R2_cf: np.ndarray          # (n_sel, M) contrafactual: nota a la parte 2 si todos la vieran


def _clip(x: np.ndarray, clip: tuple[float, float] | None) -> np.ndarray:
    return x if clip is None else np.clip(x, *clip)


def simulate(p: Params, rng: np.random.Generator | int | None = None) -> Simulation:
    rng = np.random.default_rng(rng)
    N, M = p.n_works, p.n_users

    X = (rng.random(N) < p.p_x).astype(float)
    mu_x = p.mu + p.beta_x * X
    theta = mu_x + p.sd_theta * rng.standard_normal(N)
    q1 = theta + p.sd_eps * rng.standard_normal(N)
    delta_i = p.delta + p.kappa_delta * (q1 - mu_x)
    q2 = theta + delta_i + p.sd_eps * rng.standard_normal(N)

    # Usuarios de la parte 1 (todas las obras: hacen falta para Y1)
    a = p.sd_taste * rng.standard_normal((N, M))
    R1_all = _clip(q1[:, None] + a + p.sd_noise * rng.standard_normal((N, M)), p.clip)
    Y1_decision = R1_all.mean(axis=1)
    Y1 = Y1_decision + p.drift_sd * rng.standard_normal(N)

    # Selección de obras que reciben secuela
    sd_y1 = Y1_decision.std()
    index = (
        (Y1_decision - p.mu) / sd_y1
        + p.sel_x * X
        + p.gamma_theta * (theta - mu_x) / p.sd_theta
        + p.sel_noise * rng.standard_normal(N)
    )
    S = index > np.quantile(index, 1 - p.share_sequel)

    # Quiénes siguen con la parte 2 (solo obras con secuela)
    sel = np.flatnonzero(S)
    R1 = R1_all[sel]
    a_sel = a[sel]
    sd_r = np.sqrt(p.sd_taste**2 + p.sd_noise**2)
    if p.continuation == "relative":
        z = (R1 - q1[sel, None]) / sd_r
    elif p.continuation == "absolute":
        z = (R1 - p.mu) / sd_r
    else:
        raise ValueError(f"continuation desconocida: {p.continuation!r}")
    cont = z + p.cont_noise * rng.standard_normal(z.shape) > p.cont_threshold

    R2_full = _clip(q2[sel, None] + a_sel + p.sd_noise * rng.standard_normal(R1.shape), p.clip)
    R2 = np.where(cont, R2_full, np.nan)

    Y2 = np.full(N, np.nan)
    Y2[sel] = np.nanmean(R2, axis=1)

    return Simulation(
        params=p, X=X, theta=theta, q1=q1, q2=q2, delta_i=delta_i,
        taste_mean=a.mean(axis=1), Y1_decision=Y1_decision, Y1=Y1, Y2=Y2, S=S,
        R1=R1, R2=R2, cont=cont, R2_cf=R2_full,
    )


def truth(sim: Simulation) -> dict[str, float]:
    """Valores verdaderos de los estimandos en la muestra de obras con secuela.

    Se definen para que la identidad  ingenua = delta + eta - rm  valga
    exactamente en cada simulación:

    * Y2*  = nota de la parte 2 si la puntuaran todos los usuarios de la
             parte 1 (contrafactual sin autoselección).
    * eta  = media de (Y2 - Y2*): autoselección.
    * rm   = media de lo transitorio de la parte 1 menos lo de la parte 2,
             donde lo persistente es theta + gusto medio de los usuarios.
    * rho  = pendiente poblacional de lo persistente sobre Y1, dentro de X.
    """
    p = sim.params
    S = sim.S
    persistent = sim.theta + sim.taste_mean
    Y2_star = np.nanmean(sim.R2_cf, axis=1)

    trans1 = sim.Y1[S] - persistent[S]
    trans2 = Y2_star - sim.delta_i[S] - persistent[S]

    mu_x = p.mu + p.beta_x * sim.X
    d = sim.Y1 - mu_x
    rho = 0.0
    for g in (0.0, 1.0):
        m = sim.X == g
        dy = d[m] - d[m].mean()
        dp = persistent[m] - persistent[m].mean()
        rho += m.mean() * (dy @ dp) / (dy @ dy)

    eta = float(np.mean(sim.Y2[S] - Y2_star))
    delta = float(np.mean(sim.delta_i[S]))
    rm = float(np.mean(trans1) - np.mean(trans2))
    naive = float(np.mean(sim.Y2[S] - sim.Y1[S]))
    return {"naive": naive, "delta": delta, "eta": eta, "rm": rm,
            "delta_plus_eta": delta + eta, "rho": float(rho)}


# ---------------------------------------------------------------------------
# Cadenas (A5): calidad persistente que puede derivar entre entregas
# ---------------------------------------------------------------------------

def simulate_chains(
    n_chains: int = 2000,
    length: int = 4,
    sd_theta: float = 0.7,
    sd_perm: float = 0.0,
    sd_trans: float = 0.5,
    rng: np.random.Generator | int | None = None,
) -> np.ndarray:
    """Notas de cadenas de `length` entregas, sin selección.

    Y_t = theta_t + eps_t,  theta_t = theta_{t-1} + u_t,  u ~ N(0, sd_perm),
    eps ~ N(0, sd_trans). Con sd_perm = 0 vale A5 (theta constante).
    """
    rng = np.random.default_rng(rng)
    theta0 = sd_theta * rng.standard_normal((n_chains, 1))
    u = sd_perm * rng.standard_normal((n_chains, length))
    u[:, 0] = 0.0
    theta = theta0 + np.cumsum(u, axis=1)
    return theta + sd_trans * rng.standard_normal((n_chains, length))


def with_(p: Params, **kw) -> Params:
    """Atajo para variantes de un preset: with_(CINE, gamma_theta=0.5)."""
    return replace(p, **kw)