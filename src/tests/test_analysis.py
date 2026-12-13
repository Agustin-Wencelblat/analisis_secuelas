"""Los estimadores del análisis recuperan los parámetros de la simulación.

Cada simulación de `sim/model.py` se convierte al formato de las tablas de
data/processed (pares, referencia, usuarios) y se corre el mismo código que
sobre los datos reales.
"""

import numpy as np
import pandas as pd
import pytest

from sim.model import ANIME, CINE, simulate, simulate_chains, truth, with_
from src.analysis import core


def as_tables(sim):
    sel = np.flatnonzero(sim.S)
    ref = pd.DataFrame({"y": sim.Y1, "x": sim.X})
    pairs = pd.DataFrame({"id_1": sel, "franquicia": sel, "x": sim.X[sel],
                          "y1": sim.Y1[sel], "y2": sim.Y2[sel]})
    n, M = sim.R1.shape
    users = pd.DataFrame({
        "id_1": np.repeat(sel, M),
        "usuario": np.tile(np.arange(M), n),
        "r_1": sim.R1.ravel(),
        "r_2": sim.R2.ravel(),
    })
    return ref, pairs, users


def run(sim, B=200):
    ref, pairs, users = as_tables(sim)
    mu = core.fit_mu(ref, "y", [], ["x"]).predict(pairs)
    pr = core.pairs_regression(pairs.y1, pairs.y2, mu, pairs.franquicia, B=B, seed=1)
    wu = core.within_user(users, pairs, B=B, seed=1, min_continuers=10)
    return pr, wu, users, pairs


@pytest.mark.parametrize("preset", [CINE, ANIME], ids=["cine", "anime"])
def test_recupera_los_parametros(preset):
    errs = {"rho": [], "dpe": [], "eta": [], "delta": []}
    for seed in range(6):
        sim = simulate(preset, seed)
        t = truth(sim)
        pr, wu, _, _ = run(sim)
        errs["rho"].append(pr["rho"] - t["rho"])
        errs["dpe"].append(pr["delta_plus_eta"] - t["delta_plus_eta"])
        errs["eta"].append(wu["eta"] - t["eta"])
        errs["delta"].append(pr["delta_plus_eta"] - wu["eta"] - t["delta"])
    assert abs(np.mean(errs["rho"])) < 0.04
    assert abs(np.mean(errs["dpe"])) < 0.05
    assert abs(np.mean(errs["eta"])) < 0.02
    assert abs(np.mean(errs["delta"])) < 0.05


def test_identidad_e_intervalos():
    pr, wu, _, _ = run(simulate(CINE, 0))
    assert pr["naive"] == pytest.approx(pr["delta_plus_eta"] - pr["rm"], abs=1e-10)
    lo, hi = pr["ic_rho"]
    assert lo < pr["rho"] < hi
    lo, hi = wu["ic_eta"]
    assert lo < wu["eta"] < hi


def test_mu_lineal_coincide_con_medias_por_grupo():
    sim = simulate(CINE, 0)
    ref, pairs, _ = as_tables(sim)
    m = core.fit_mu(ref, "y", [], ["x"])
    mu = m.predict(pairs)
    expected = np.where(pairs.x == 1, ref.y[ref.x == 1].mean(), ref.y[ref.x == 0].mean())
    assert np.allclose(mu, expected)


def test_bootstrap_por_franquicia_remuestrea_grupos_enteros():
    clusters = np.array(["a", "a", "b", "c", "c", "c"])
    W = core.cluster_weights(clusters, B=50, seed=0)
    assert W.shape == (50, 6)
    assert np.all(W[:, 0] == W[:, 1]) and np.all(W[:, 3] == W[:, 5])   # mismo peso dentro de la franquicia
    assert np.all(W[:, [0, 2, 3]].sum(1) == 3)                          # se sortean 3 franquicias


def test_version_reponderada_coincide_con_la_lineal():
    sim = simulate(ANIME, 3)
    pr, wu, users, pairs = run(sim)
    rw = core.within_user_reweighted(users, wu["_ids"], bins=np.linspace(-10, 20, 16),
                                     b_within=wu["b"][0])
    assert rw.mean() == pytest.approx(wu["eta"], abs=0.05)


def test_covariable_de_usuario_no_rompe_el_estimador():
    sim = simulate(ANIME, 4)
    t = truth(sim)
    ref, pairs, users = as_tables(sim)
    users["ruido"] = np.random.default_rng(0).normal(size=len(users))
    wu = core.within_user(users, pairs, extra=["ruido"], B=100, min_continuers=10)
    assert wu["eta"] == pytest.approx(t["eta"], abs=0.03)


def test_cadenas():
    Y = simulate_chains(n_chains=3000, length=4, sd_perm=0.0, rng=0)
    rows = [{"franquicia": i, "parte": t + 1, "y1": Y[i, t], "y2": Y[i, t + 1]}
            for i in range(Y.shape[0]) for t in range(3)]
    res = core.chain_corr(pd.DataFrame(rows), "y1", "y2")
    assert res["corr"] == pytest.approx(-0.5, abs=0.03)


def test_reponderada_falla_si_un_puntaje_queda_fuera_de_los_tramos():
    users = pd.DataFrame({"id_1": [1, 1, 1], "r_1": [50.0, 90.0, 100.0], "r_2": [60.0, np.nan, 95.0]})
    with pytest.raises(ValueError):
        core.within_user_reweighted(users, [1], bins=range(0, 102, 10))   # 100 queda afuera
    core.within_user_reweighted(users, [1], bins=list(range(0, 101, 10)) + [101])