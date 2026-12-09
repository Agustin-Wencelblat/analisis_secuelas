"""Tests de la ingesta y la viabilidad de cine con datos falsos chiquitos.

No usan la red: prueban la lectura de los TSV de IMDb, el parseo de la
respuesta de Wikidata y la lógica de pares y reglas.
"""

import gzip

import pandas as pd
import pytest

from src.config import CineRules as R
from src.ingest import imdb, wikidata
from src.viability import cine

# --- IMDb --------------------------------------------------------------------

BASICS = (
    "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\n"
    'tt1\tmovie\tEl "Padrino"\tEl "Padrino"\t0\t1972\t\\N\t175\tCrime,Drama\n'
    "tt2\tmovie\tSecuela sin año\tX\t0\t\\N\t\\N\t\\N\tDrama\n"
    "tt3\ttvSeries\tUna serie\tX\t0\t2000\t2005\t\\N\tDrama\n"
    "tt4\tmovie\tAdulta\tX\t1\t1990\t\\N\t90\tDrama\n"
    "tt5\tmovie\tSin votos\tX\t0\t1990\t\\N\t90\tDrama\n"
)
RATINGS = "tconst\taverageRating\tnumVotes\ntt1\t9.2\t2000000\ntt2\t7.0\t50\ntt3\t8.0\t900\ntt4\t6.0\t10\n"
CREW = "tconst\tdirectors\twriters\ntt1\tnm1\tnm2\n"


@pytest.fixture
def raw_imdb(tmp_path):
    for name, text in [("title.basics.tsv.gz", BASICS), ("title.ratings.tsv.gz", RATINGS),
                       ("title.crew.tsv.gz", CREW)]:
        with gzip.open(tmp_path / name, "wt", encoding="utf-8") as f:
            f.write(text)
    return tmp_path


def test_imdb_lee_tsv_con_comillas_y_nulos(raw_imdb, tmp_path):
    out = tmp_path / "movies.parquet"
    n = imdb.build_movies(raw_imdb, out)
    df = pd.read_parquet(out).set_index("tconst")
    assert n == 2                                   # tt1 y tt2: películas, no adultas, con nota
    assert df.loc["tt1", "title"] == 'El "Padrino"'  # las comillas no rompen la lectura
    assert df.loc["tt1", "votes"] == 2_000_000
    assert df.loc["tt1", "directors"] == "nm1"
    assert pd.isna(df.loc["tt2", "year"])           # \N -> nulo
    assert pd.isna(df.loc["tt2", "directors"])      # sin fila en crew


# --- Wikidata ----------------------------------------------------------------

def test_wikidata_parse_saca_urls_y_duplicados():
    raw = (
        "a,aImdb,b,bImdb,serie\n"
        "http://www.wikidata.org/entity/Q1,tt1,http://www.wikidata.org/entity/Q2,tt2,"
        "http://www.wikidata.org/entity/Q9\n"
        "http://www.wikidata.org/entity/Q1,tt1,http://www.wikidata.org/entity/Q2,tt2,\n"
        "http://www.wikidata.org/entity/Q3,tt3,http://www.wikidata.org/entity/Q3,tt3,\n"
    )
    rows = wikidata.parse(raw)
    assert rows == [{"a_qid": "Q1", "a_imdb": "tt1", "b_qid": "Q2", "b_imdb": "tt2", "serie_qid": "Q9"}]


def test_wikidata_consulta_tipada_y_sin_tipo():
    assert "VALUES ?tipo" in wikidata.build_query(typed=True)
    assert "VALUES ?tipo" not in wikidata.build_query(typed=False)
    assert "P156" in wikidata.build_query() and "P155" in wikidata.build_query()


# --- Pares y reglas ----------------------------------------------------------

def movie(t, title, year, votes=50_000, genres="Action", rating=7.0, directors="nm1"):
    return {"tconst": t, "title": title, "year": year, "votes": votes,
            "genres": genres, "rating": rating, "directors": directors, "runtime": 120}


@pytest.fixture
def star_wars():
    """Cadena en orden de la historia (I..VI) con estrenos 1999..2005 y 1977..1983."""
    sw = "Star Wars: Episode "
    movies = pd.DataFrame([
        movie("tt4", sw + "IV", 1977), movie("tt5", sw + "V", 1980), movie("tt6", sw + "VI", 1983),
        movie("tt1", sw + "I", 1999), movie("tt2", sw + "II", 2002), movie("tt3", sw + "III", 2005),
    ])
    edges = pd.DataFrame({"a_imdb": ["tt1", "tt2", "tt3", "tt4", "tt5"],
                          "b_imdb": ["tt2", "tt3", "tt4", "tt5", "tt6"],
                          "a_qid": "", "b_qid": "", "serie_qid": "Q1"})
    return movies, edges


def test_pares_siguen_el_orden_de_estreno(star_wars):
    pairs, funnel = cine.build_pairs(*star_wars)
    got = [(a.split()[-1], b.split()[-1]) for a, b in zip(pairs.titulo_1, pairs.titulo_2)]
    assert got == [("IV", "V"), ("V", "VI"), ("VI", "I"), ("I", "II"), ("II", "III")]
    assert funnel["sagas"] == 1
    assert pairs.franquicia.unique().tolist() == ["tt4"]
    # VI -> I no tiene vínculo directo en Wikidata: queda marcado para validar
    vi_i = pairs[pairs.titulo_1.str.endswith(" VI")].iloc[0]
    assert not vi_i.vinculo_directo
    # III -> IV está en Wikidata pero al revés del estreno
    assert pairs.reordenado.sum() == 0  # III e IV no quedan consecutivos por estreno


def test_reordenado_cuando_la_precuela_se_estrena_despues():
    movies = pd.DataFrame([movie("tt1", "Saga", 2000), movie("tt0", "Saga: El origen", 2005)])
    edges = pd.DataFrame({"a_imdb": ["tt0"], "b_imdb": ["tt1"],  # la historia: precuela -> original
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, _ = cine.build_pairs(movies, edges)
    assert list(zip(pairs.titulo_1, pairs.titulo_2)) == [("Saga", "Saga: El origen")]
    assert pairs.reordenado.iloc[0]


def test_mismo_anio_se_desempata_por_los_vinculos():
    movies = pd.DataFrame([movie("tt9", "Matrix Revolutions", 2003), movie("tt1", "Matrix Reloaded", 2003)])
    edges = pd.DataFrame({"a_imdb": ["tt1"], "b_imdb": ["tt9"], "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, _ = cine.build_pairs(movies, edges)
    assert pairs.titulo_1.iloc[0] == "Matrix Reloaded" and pairs.mismo_anio.iloc[0]


def test_vinculos_con_titulos_que_no_son_peliculas_se_descartan():
    movies = pd.DataFrame([movie("tt1", "Saw", 2004), movie("tt2", "Saw II", 2005)])
    edges = pd.DataFrame({"a_imdb": ["tt1", "tt2"], "b_imdb": ["tt2", "tt99"],
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, funnel = cine.build_pairs(movies, edges)
    assert funnel["vinculos_wikidata"] == 2 and funnel["vinculos_entre_peliculas"] == 1
    assert len(pairs) == 1


def test_ramificacion_se_marca():
    movies = pd.DataFrame([movie("tt1", "Cars", 2000), movie("tt2", "Cars 2", 2003), movie("tt3", "Cars 3", 2004)])
    edges = pd.DataFrame({"a_imdb": ["tt1", "tt1"], "b_imdb": ["tt2", "tt3"],
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, _ = cine.build_pairs(movies, edges)
    assert pairs.ramificada.all()


def test_reglas_por_par_no_por_pelicula():
    movies = pd.DataFrame([
        movie("tt1", "Saga A", 1990), movie("tt2", "Saga B", 1993, votes=100), movie("tt3", "Saga C", 1996),
        movie("tt4", "Saga D", 2010),                              # 14 años después: tardía
        movie("tt5", "Doc", 1995, genres="Documentary"), movie("tt6", "Doc 2", 1997),
        movie("tt7", "Vieja", 1960), movie("tt8", "Vieja 2", 1963),
    ])
    edges = pd.DataFrame({"a_imdb": ["tt1", "tt2", "tt3", "tt5", "tt7"],
                          "b_imdb": ["tt2", "tt3", "tt4", "tt6", "tt8"],
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, _ = cine.build_pairs(movies, edges)
    p = cine.apply_rules(pairs).set_index(["titulo_1", "titulo_2"])
    # A->B y B->C caen por los votos de B; A->C NO se forma (no se saltean eslabones)
    assert not p.loc[("Saga A", "Saga B"), "principal"] and not p.loc[("Saga B", "Saga C"), "principal"]
    assert ("Saga A", "Saga C") not in p.index
    assert p.loc[("Saga C", "Saga D"), "tardia"] and not p.loc[("Saga C", "Saga D"), "principal"]
    assert not p.loc[("Doc", "Doc 2"), "principal"]          # género excluido
    assert not p.loc[("Vieja", "Vieja 2"), "principal"]      # antes de YEAR_MIN


def test_poblacion_de_referencia_excluye_secuelas(star_wars):
    movies, edges = star_wars
    extra = pd.DataFrame([movie("tt100", "Película suelta", 1995)])
    movies = pd.concat([movies, extra], ignore_index=True)
    pairs = cine.apply_rules(cine.build_pairs(movies, edges)[0])
    ref = cine.reference_population(movies, pairs)
    assert set(ref.tconst) == {"tt4", "tt100"}   # la primera estrenada y la película suelta
    assert ref.set_index("tconst").loc["tt4", "tiene_secuela"]


# --- Validación --------------------------------------------------------------

def test_wilson():
    lo, hi = cine.wilson(3, 30)
    assert lo == pytest.approx(0.0346, abs=1e-3) and hi == pytest.approx(0.2562, abs=1e-3)
    assert cine.wilson(0, 0) == (0.0, 1.0)


def test_validar_acepta_csv_de_excel_con_punto_y_coma(tmp_path):
    path = tmp_path / "val.csv"
    report = tmp_path / "rep.md"
    report.write_text(f"- ⏳ Tasa de error < {R.VALIDATION_MAX_ERROR:.0%}: pendiente.\n",
                      encoding="utf-8")
    rows = ["franquicia;titulo_1;es_secuela;orden_ok;tipo_ok;comentario"]
    rows += ["tt1;Película;s;s;s;"] * 27 + ["tt2;Otra;n;s;s;remake"] * 2 + ["tt3;Más;;;;"]
    path.write_text("\n".join(rows), encoding="latin-1")
    res = cine.validate(path, report)
    assert res["revisados"] == 29 and res["pendientes"] == 1 and res["errores"] == 2
    assert "✅" in report.read_text(encoding="utf-8")


# --- Sagas por título ----------------------------------------------------------

def _chain(titles, prefix="tt"):
    movies = pd.DataFrame([movie(f"{prefix}{i}", t, 2000 + 2 * i) for i, t in enumerate(titles)])
    edges = pd.DataFrame({"a_imdb": movies.tconst[:-1].values, "b_imdb": movies.tconst[1:].values,
                          "a_qid": "", "b_qid": "", "serie_qid": ""})
    return cine.build_pairs(movies, edges)


def test_cadena_de_premio_no_genera_pares():
    pairs, funnel = _chain(["The Others", "Mondays in the Sun", "Take My Eyes",
                            "The Sea Inside", "The Secret Life of Words"])
    assert len(pairs) == 0 and funnel["sagas"] == 0
    assert len(funnel["descartados"]) == 4


def test_universo_compartido_se_separa_en_sagas():
    pairs, funnel = _chain(["Man of Steel", "Suicide Squad", "Batman v Superman: Dawn of Justice",
                            "Wonder Woman", "Justice League", "Aquaman", "Wonder Woman 1984",
                            "The Suicide Squad"])
    got = set(zip(pairs.titulo_1, pairs.titulo_2))
    assert ("Wonder Woman", "Wonder Woman 1984") in got
    assert ("Suicide Squad", "The Suicide Squad") in got
    assert ("Man of Steel", "Suicide Squad") not in got
    assert (pairs.sagas_en_universo > 1).all()


def test_titulos_distintos_por_contencion_y_superindices():
    pairs, _ = _chain(["First Blood", "Rambo: First Blood Part II", "Rambo III"])
    assert len(pairs) == 2
    pairs, _ = _chain(["Alien", "Aliens", "Alien³", "Alien: Resurrection"])
    assert len(pairs) == 3


def test_titulo_original_tambien_cuenta():
    movies = pd.DataFrame([movie("tt1", "The Secret in Their Eyes", 2009),
                           movie("tt2", "Another Title", 2012)])
    movies["original_title"] = ["Torrente", "Torrente 2"]
    edges = pd.DataFrame({"a_imdb": ["tt1"], "b_imdb": ["tt2"], "a_qid": "", "b_qid": "", "serie_qid": ""})
    pairs, _ = cine.build_pairs(movies, edges)
    assert len(pairs) == 1


def test_title_key():
    assert cine.title_key("The Godfather Part II") == ("godfather", frozenset({"godfather"}))
    assert cine.title_key("Aliens")[0] == "alien"
    assert cine.title_key("Ágüero: El Regreso")[0] == "aguero"
    assert cine.title_key(None) == ("", frozenset())
    assert cine.title_key("C.H.U.D.")[0] == "chud"
    assert cine.title_key("C.H.U.D. II: Bud the Chud")[0] == "chud"
    assert cine.title_key("S.W.A.T.")[0] == "swat"
    assert cine.title_key("Dr. No")[0] == "dr"            # "Dr." no es una sigla


def test_siglas_forman_saga():
    pairs, _ = _chain(["C.H.U.D.", "C.H.U.D. II: Bud the Chud"])
    assert len(pairs) == 1