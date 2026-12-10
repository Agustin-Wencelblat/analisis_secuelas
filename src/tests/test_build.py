"""Tests de las tablas finales de cine y anime (Fase 1)."""

import numpy as np
import pandas as pd
import pytest

from src.build import anime as build_anime
from src.build import cine as build_cine
from src.ingest import anilist
from src.tests.test_anime import frames, m
from src.tests.test_cine import movie
from src.viability import anime as via_anime
from src.viability import cine as via_cine


# --- Cine ---------------------------------------------------------------------------

@pytest.fixture
def cine_data():
    movies = pd.DataFrame([
        movie("tt1", "Saga", 1990, genres="Action,Sci-Fi", directors="nm1"),
        movie("tt2", "Saga 2", 1993, directors="nm1,nm9"),
        movie("tt3", "Saga 3", 2010, directors="nm2"),                 # 17 años: tardía
        movie("tt4", "Otra de nm1", 1992, directors="nm1"),            # siguiente del director
        movie("tt5", "Doc de nm1", 1991, genres="Documentary", directors="nm1"),
        movie("tt6", "Suelta", 1995, directors="nm7"),
    ])
    edges = pd.DataFrame({"a_imdb": ["tt1", "tt2"], "b_imdb": ["tt2", "tt3"],
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs = via_cine.apply_rules(via_cine.build_pairs(movies, edges)[0])
    ref = via_cine.reference_population(movies, pairs)
    return movies, pairs, ref


def test_cine_pares_con_covariables(cine_data):
    movies, pairs, _ = cine_data
    out = build_cine.build_pairs(pairs, movies)
    assert list(out.grupo) == ["principal", "tardia"]
    first = out.iloc[0]
    assert first.mismo_director and first.decada_1 == 1990 and first.gen_action and first.gen_sci_fi
    assert not first.gen_drama
    assert first.log_votos_1 == pytest.approx(np.log10(50_000))
    assert first.duracion_1 == 120


def test_cine_referencia(cine_data):
    _, _, ref = cine_data
    r = build_cine.build_reference(ref)
    assert {"tconst", "nota", "votos", "decada", "tiene_secuela", "gen_action"} <= set(r.columns)
    assert r.set_index("tconst").loc["tt1", "tiene_secuela"]


def test_cine_siguiente_pelicula_del_director(cine_data):
    movies, pairs, _ = cine_data
    out = build_cine.build_pairs(pairs, movies)
    d = build_cine.director_next(out[out.grupo == "principal"], movies, set(pairs.tconst_2))
    assert len(d) == 1
    row = d.iloc[0]
    # tt5 es documental y tt2 es secuela: la siguiente es tt4
    assert row.tconst_sig == "tt4" and row.brecha_sig == 2 and row.director == "nm1"


# --- Anime --------------------------------------------------------------------------

@pytest.fixture
def anime_data():
    media = [
        m(1, rel=[("SEQUEL", 2)], title="Serie A"),
        m(2, year=2013, start=(2013, 1, 1), end=(2013, 3, 1), rel=[("SEQUEL", 3)], title="Serie A 2"),
        m(3, year=2013, start=(2013, 4, 10), end=(2013, 6, 1), title="Serie A 2 parte 2"),   # programada
        m(4, title="Serie B", rel=[("SEQUEL", 5)]),
        m(5, year=2014, start=(2014, 1, 1), end=(2014, 3, 1)),
        m(6, title="Suelta"),
    ]
    md, rel = frames(media)
    pairs = via_anime.apply_rules(via_anime.build_pairs(md, rel)[0])
    ref = via_anime.reference_population(md, pairs)
    stats = pd.DataFrame([anilist.stats_to_row({"id": i, "stats": {
        "scoreDistribution": [{"score": 60, "amount": 10}, {"score": 80, "amount": 30}],
        "statusDistribution": [{"status": "COMPLETED", "amount": 100 - 10 * i},
                               {"status": "DROPPED", "amount": 5}]}}) for i in range(1, 7)])
    return md, pairs, ref, stats


def test_distribucion_de_puntajes():
    row = anilist.stats_to_row({"id": 9, "stats": {
        "scoreDistribution": [{"score": 60, "amount": 10}, {"score": 80, "amount": 30}],
        "statusDistribution": [{"status": "COMPLETED", "amount": 40}]}})
    assert row["n_puntajes"] == 40 and row["media_dist"] == pytest.approx(75)
    assert row["de_dist"] == pytest.approx(np.sqrt((10 * 225 + 30 * 25) / 40))
    assert row["estado_completed"] == 40 and row["dist_80"] == 30 and row["dist_10"] == 0


def test_anime_pares_con_covariables(anime_data):
    md, pairs, _, stats = anime_data
    out = build_anime.build_pairs(pairs, md, stats)
    assert set(out.grupo) == {"principal", "programada"}
    a = out.set_index("id_1")
    assert a.loc[2, "grupo"] == "programada" and a.loc[1, "grupo"] == "principal"
    assert a.loc[1, "parte"] == 1 and a.loc[2, "parte"] == 2
    assert a.loc[1, "media_dist_1"] == pytest.approx(75)
    assert a.loc[1, "retencion_completados"] == pytest.approx(80 / 90)
    assert a.loc[1, "gen_action"] and not a.loc[1, "gen_romance"]


def test_anime_sin_estadisticas_igual_arma_la_tabla(anime_data):
    md, pairs, _, _ = anime_data
    out = build_anime.build_pairs(pairs, md, None)
    assert out.media_dist_1.isna().all() and len(out) == 3


def test_anime_tabla_de_usuarios_y_resumen(anime_data, tmp_path):
    md, pairs, _, stats = anime_data
    out = build_anime.build_pairs(pairs, md, stats)
    lists = [
        {"id": 10, "ok": True, "formato": "POINT_10", "entradas": [[1, "F", 80], [2, "F", 70], [4, "F", 60]]},
        {"id": 11, "ok": True, "formato": "POINT_100", "entradas": [[1, "F", 60], [2, "L", 0]]},
        {"id": 12, "ok": True, "formato": "POINT_10", "entradas": [[1, "F", 0]]},      # sin puntaje: no cuenta
        {"id": 13, "ok": False, "error": "404: Private User"},
    ]
    users = build_anime.build_users(lists, out)
    # (10, 1->2), (10, 2->3 programado), (10, 4->5), (11, 1->2); el 12 no puntuó y el 13 es privado
    assert len(users) == 4
    u = users.set_index(["usuario", "id_1"])
    assert u.loc[(10, 1), "r_2"] == 70 and u.loc[(10, 1), "estado_2"] == "F"
    assert np.isnan(u.loc[(11, 1), "r_2"]) and u.loc[(11, 1), "estado_2"] == "L"
    assert np.isnan(u.loc[(10, 4), "r_2"]) and pd.isna(u.loc[(10, 4), "estado_2"])

    summary = build_anime.summarize_users(users, out)
    s = summary.set_index("id_1")
    assert s.loc[1, "n_puntuaron_1"] == 2 and s.loc[1, "n_siguieron"] == 1
    assert s.loc[1, "media_r1_muestra"] == 70
    assert s.loc[2, "n_puntuaron_1"] == 1 and s.loc[2, "n_siguieron"] == 0
    text = build_anime.write_report(summary, users, n_lists=3, path=tmp_path / "r.md")
    assert "Cobertura" in text and "no muestra diferencias" in text


def test_anime_referencia(anime_data):
    _, _, ref, stats = anime_data
    r = build_anime.build_reference(ref, stats)
    assert set(r.id) == {1, 4, 6} and "gen_action" in r.columns