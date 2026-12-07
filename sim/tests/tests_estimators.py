"""Tests de los estimadores contra parámetros conocidos.

Cada test promedia varias simulaciones para que la tolerancia mida sesgo y
no ruido. Correr desde la raíz del repo:  python -m pytest sim
"""

import numpy as np
import pytest

from sim.estimators import chain_diff_corr, decompose
from sim.model import ANIME, CINE, simulate, simulate_chains, truth, with_

N_REPS = 20


def replicate(p, n=N_REPS, **kw):
    """Lista de (verdad, estimación) para n simulaciones con semillas fijas."""
    out = []
    for seed in range(n):
        sim = simulate(p, seed)
        out.append((truth(sim), decompose(sim, **kw)))
    return out


def bias(reps, key, truth_key=None):
    truth_key = truth_key or key
    return float(np.mean([est[key] - tr[truth_key] for tr, est in reps]))


@pytest.fixture(scope="module")
def cine():
    return replicate(CINE)


@pytest.fixture(scope="module")
def anime():
    return replicate(ANIME)


# --- La descomposición es una identidad --------------------------------------

def test_identidad_en_la_verdad():
    t = truth(simulate(CINE, 0))
    assert t["naive"] == pytest.approx(t["delta"] + t["eta"] - t["rm"], abs=1e-10)


def test_identidad_en_las_estimaciones():
    e = decompose(simulate(ANIME, 0))
    assert e["naive"] == pytest.approx(e["delta_plus_eta"] - e["rm"], abs=1e-10)


# --- El ingenuo está sesgado como predice la teoría --------------------------

def test_ingenuo_sesgado_hacia_abajo_en_cine(cine):
    # domina la regresión a la media
    assert bias(cine, "naive", "delta") < -0.15


def test_ingenuo_sesgado_hacia_arriba_en_anime(anime):
    # domina la autoselección
    assert bias(anime, "naive", "delta") > 0.2


def test_autoseleccion_mayor_en_anime(cine, anime):
    eta_cine = np.mean([t["eta"] for t, _ in cine])
    eta_anime = np.mean([t["eta"] for t, _ in anime])
    assert eta_anime > 2 * eta_cine > 0


# --- Bajo A1–A6 los estimadores recuperan los parámetros ---------------------

@pytest.mark.parametrize("preset", ["cine", "anime"])
def test_pares_recupera_rho_y_delta_mas_eta(preset, request):
    reps = request.getfixturevalue(preset)
    assert abs(bias(reps, "rho")) < 0.03
    assert abs(bias(reps, "delta_plus_eta")) < 0.04
    assert abs(bias(reps, "rm")) < 0.04


@pytest.mark.parametrize("preset", ["cine", "anime"])
def test_dentro_del_usuario_recupera_eta_y_delta(preset, request):
    reps = request.getfixturevalue(preset)
    assert abs(bias(reps, "eta")) < 0.01
    assert abs(bias(reps, "delta")) < 0.04


def test_ingenuo_dentro_del_usuario_sesgado_hacia_abajo(anime):
    # elimina eta pero suma la regresión a la media de obra y de usuario
    assert bias(anime, "naive_within", "delta") < -0.3


# --- Violaciones: el sesgo aparece en la dirección esperada ------------------

def test_ignorar_X_sesga_delta_mas_eta_hacia_arriba():
    reps = replicate(CINE, use_x=False)
    assert bias(reps, "delta_plus_eta") > 0.07


def test_A2_seleccion_sobre_theta_sesga_hacia_arriba():
    reps = replicate(with_(CINE, gamma_theta=0.5))
    assert bias(reps, "delta_plus_eta") > 0.2
    assert bias(reps, "rho") < -0.1


def test_A3_deriva_de_la_nota_sesga_hacia_arriba():
    reps = replicate(with_(CINE, drift_sd=0.3))
    assert bias(reps, "delta_plus_eta") > 0.08


def test_A4_delta_heterogeneo_contamina_la_pendiente():
    reps = replicate(with_(CINE, kappa_delta=0.3))
    assert bias(reps, "rho") > 0.2
    assert bias(reps, "delta") < -0.2


def test_A4_continuacion_absoluta_no_rompe_eta_dentro_del_usuario():
    reps = replicate(with_(ANIME, continuation="absolute"))
    assert abs(bias(reps, "eta")) < 0.01


# --- A5: cadenas --------------------------------------------------------------

def test_cadenas_theta_constante_da_menos_un_medio():
    Y = simulate_chains(n_chains=20000, sd_perm=0.0, rng=0)
    assert chain_diff_corr(Y)["corr"] == pytest.approx(-0.5, abs=0.02)


def test_cadenas_con_deriva_recupera_la_razon_de_varianzas():
    Y = simulate_chains(n_chains=20000, sd_perm=0.5, sd_trans=0.5, rng=0)
    res = chain_diff_corr(Y)
    assert res["corr"] == pytest.approx(-1 / 3, abs=0.02)
    assert res["perm_over_trans"] == pytest.approx(1.0, abs=0.2)