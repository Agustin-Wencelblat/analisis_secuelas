"""Tests de la fase 3: ingesta de tags y reviews, codificación y análisis."""

import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from src.ingest import anilist_resenas, genome
from src.porque import analisis, codificar
from src.porque.codificar import CAMPOS, DIMENSIONES


# ---------------------------------------------------------------------------
# Tag Genome
# ---------------------------------------------------------------------------

def test_tconst_normaliza():
    assert genome.tconst("0114709") == "tt0114709"
    assert genome.tconst(114709) == "tt0114709"
    assert genome.tconst("tt10872600") == "tt10872600"
    assert genome.tconst(None) is None and genome.tconst("abc") is None


def _zip(tmp_path):
    meta = [{"item_id": 1, "imdbId": "0000001"}, {"item_id": 2, "imdbId": "0000002"},
            {"item_id": 3, "imdbId": "0000003"}]
    revs = [{"item_id": 1, "txt": f"review larga número {i} " * 20} for i in range(60)]
    revs += [{"item_id": 2, "txt": "corta"}, {"item_id": 2, "txt": "x" * 250}, {"item_id": 3, "txt": "y" * 300}]
    scores = "tag,item_id,score\npredictable,1,0.5\npredictable,2,0.7\noriginal,1,0.3\noriginal,3,0.1\n"
    path = tmp_path / "genome_2021.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("genome_2021/raw/metadata.json", "\n".join(json.dumps(m) for m in meta))
        z.writestr("genome_2021/raw/reviews.json", "\n".join(json.dumps(r) for r in revs))
        z.writestr("genome_2021/scores/glmer.csv", scores)
    return path


def test_genome_lee_zip_y_filtra(tmp_path):
    with zipfile.ZipFile(_zip(tmp_path)) as z:
        items = genome.leer_metadata(z, {"tt0000001", "tt0000002"})
        assert items == {1: "tt0000001", 2: "tt0000002"}
        tags = genome.leer_tags(z, items)
        assert set(tags.tconst) == {"tt0000001", "tt0000002"} and len(tags) == 3
        res = genome.muestrear_resenas(genome._json_lines(z, "raw/reviews.json"), items, k=40, min_chars=200)
    assert res.groupby("tconst").size().to_dict() == {"tt0000001": 40, "tt0000002": 1}
    p1 = res[res.tconst == "tt0000001"]
    assert sorted(p1.orden) == list(range(40)) and p1.resena_id.is_unique
    assert (p1.n_disponibles == 60).all()


def test_reservorio_es_uniforme():
    """Cada review tiene la misma chance de quedar en la muestra."""
    items = {1: "tt1"}
    cuenta = np.zeros(20)
    for s in range(400):
        lineas = ({"item_id": 1, "txt": f"{i:03d}" + "z" * 300} for i in range(20))
        r = genome.muestrear_resenas(lineas, items, k=5, min_chars=10, seed=s)
        for t in r.texto:
            cuenta[int(t[:3])] += 1
    assert cuenta.min() > 0.6 * cuenta.mean() and cuenta.max() < 1.4 * cuenta.mean()


# ---------------------------------------------------------------------------
# AniList
# ---------------------------------------------------------------------------

def test_limpiar_markdown_de_anilist():
    s = "~!spoiler!~ __negrita__ img220(https://x.png) [link](https://y) <br>texto https://z.com ~~~centro~~~"
    out = anilist_resenas.limpiar(s)
    assert out == "spoiler negrita link texto centro"


class _ClienteFalso:
    def __init__(self, paginas):
        self.paginas, self.llamadas = paginas, []

    def query(self, q, v):
        self.llamadas.append(v)
        return {"Page": self.paginas[v["page"] - 1]}


def test_bajar_resenas_pagina_hasta_el_final():
    pags = [{"pageInfo": {"hasNextPage": True}, "reviews": [{"id": 1}]},
            {"pageInfo": {"hasNextPage": False}, "reviews": [{"id": 2}]}]
    c = _ClienteFalso(pags)
    assert [r["id"] for r in anilist_resenas.bajar_resenas(c, 10)] == [1, 2]
    assert [v["page"] for v in c.llamadas] == [1, 2]
    c = _ClienteFalso(pags)
    assert len(anilist_resenas.bajar_resenas(c, 10, max_paginas=1)) == 1


def test_armar_tabla_anime_orden_estable():
    crudas = {7: [{"id": i, "body": "a" * 300, "score": 50 + i} for i in range(5)] + [{"id": 99, "body": "corta"}],
              8: []}
    t = anilist_resenas.armar_tabla(crudas)
    assert len(t) == 5 and sorted(t.orden) == list(range(5)) and (t.n_disponibles == 5).all()
    t2 = anilist_resenas.armar_tabla({7: crudas[7], 9: [{"id": 50, "body": "b" * 300}]})
    assert t.set_index("resena_id").orden.equals(t2[t2.id_media == 7].set_index("resena_id").orden)


# ---------------------------------------------------------------------------
# Codificación
# ---------------------------------------------------------------------------

RESP = {"story": -1, "characters": 0, "novelty": -1, "pacing": 1, "craft": 0, "ending": 0,
        "comparison": "worse", "cash_grab": True, "overall": -1}


def _post_falso(respuestas):
    llamadas = []

    def post(url, body):
        llamadas.append(body)
        r = respuestas[min(len(llamadas) - 1, len(respuestas) - 1)]
        return {"message": {"content": r if isinstance(r, str) else json.dumps(r)}}
    post.llamadas = llamadas
    return post


def test_normalizar_y_esquema():
    c = codificar.normalizar(RESP)
    assert c == {"historia": -1, "personajes": 0, "novedad": -1, "ritmo": 1, "realizacion": 0, "final": 0,
                 "general": -1, "comparacion": "peor", "comercial": True}
    with pytest.raises(ValueError):
        codificar.normalizar({**RESP, "story": 2})
    with pytest.raises(KeyError):
        codificar.normalizar({k: v for k, v in RESP.items() if k != "ending"})
    assert set(codificar.ESQUEMA["required"]) == set(RESP)


def test_codificador_cachea_y_retoma(tmp_path):
    post = _post_falso([RESP])
    cod = codificar.Codificador(modelo="m:1", cache_dir=tmp_path, post=post)
    cod.codificar_una("r1", "texto", "cine")
    cod.codificar_una("r1", "texto", "cine")
    assert len(post.llamadas) == 1
    body = post.llamadas[0]
    assert body["format"] == codificar.ESQUEMA and body["options"]["temperature"] == 0
    assert "a film" in body["messages"][0]["content"]
    cod2 = codificar.Codificador(modelo="m:1", cache_dir=tmp_path, post=_post_falso([RESP]))
    assert "r1" in cod2.hechas
    df = codificar.cargar_codigos("m:1", cache_dir=tmp_path)
    assert df.iloc[0].novedad == -1 and df.iloc[0].comparacion == "peor"


def test_codificador_reintenta_y_registra_error(tmp_path):
    post = _post_falso(["no es json", RESP])
    fila = codificar.Codificador(cache_dir=tmp_path, post=post).codificar_una("r1", "t", "anime")
    assert "codigos" in fila and len(post.llamadas) == 2
    post = _post_falso(["mal"] * 5)
    fila = codificar.Codificador(cache_dir=tmp_path / "b", post=post, reintentos=2).codificar_una("r2", "t", "anime")
    assert "error" in fila and len(post.llamadas) == 3
    assert codificar.cargar_codigos(cache_dir=tmp_path / "b").empty


def test_recortar_en_un_espacio():
    s = "palabra " * 1000
    r = codificar.recortar(s, 100)
    assert len(r) <= 106 and r.endswith(" [...]") and not r[:-6].endswith("pal")


def test_kappa():
    assert codificar.kappa([1, 0, -1, 1], [1, 0, -1, 1], [-1, 0, 1], True) == pytest.approx(1)
    # Ejemplo clásico: 20 de acuerdo en sí, 15 en no, 10 y 5 en desacuerdo -> kappa 0,4
    a = ["s"] * 20 + ["s"] * 5 + ["n"] * 10 + ["n"] * 15
    b = ["s"] * 20 + ["n"] * 5 + ["s"] * 10 + ["n"] * 15
    assert codificar.kappa(a, b, ["s", "n"]) == pytest.approx(0.4)
    assert np.isnan(codificar.kappa([0, 0], [0, 0], [-1, 0, 1], True))


def test_csv_de_validacion_ida_y_vuelta(tmp_path):
    m = pd.DataFrame({"resena_id": ["a", "b"], "medio": ["cine", "anime"], "texto": ["uno; con punto y coma", "dos"]})
    path = tmp_path / "v.csv"
    codificar.escribir_csv_validacion(m, path)
    df = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    for c in DIMENSIONES + ["general"]:
        df[c] = ["-1", "+1"]
    df["comparacion"], df["comercial"] = ["Peor", "no"], ["sí", "No"]
    df.to_csv(path, sep=";", index=False, encoding="cp1252")        # como lo guarda Excel en Windows
    leido = codificar.leer_csv_validacion(path)
    assert leido.historia.tolist() == [-1, 1] and leido.comparacion.tolist() == ["peor", "no"]
    assert leido.comercial.tolist() == [True, False]
    modelo = pd.DataFrame([{"resena_id": "a", "medio": "cine", **{c: -1 for c in DIMENSIONES + ["general"]},
                            "comparacion": "peor", "comercial": True},
                           {"resena_id": "b", "medio": "anime", **{c: 0 for c in DIMENSIONES + ["general"]},
                            "comparacion": "no", "comercial": False}])
    t = codificar.acuerdo(leido, modelo).set_index("campo")
    assert t.loc["comparacion", "acuerdo"] == 1 and t.loc["historia", "acuerdo"] == 0.5


def test_muestra_de_validacion_balanceada():
    sel = {m: pd.DataFrame({"obra": np.repeat(np.arange(20), 3), "resena_id": [f"{m}{i}" for i in range(60)],
                            "medio": m, "texto": "t"}) for m in ["cine", "anime"]}
    et = {m: {i: ("secuela" if i % 2 else "original") for i in range(20)} for m in ["cine", "anime"]}
    v = codificar.muestra_validacion(sel, et, n_por_medio=10, seed=1)
    assert len(v) == 20 and v.resena_id.is_unique
    v["tipo"] = [et[m][o] for m, o in zip(v.medio, v.obra)]
    assert (v.groupby(["medio", "tipo"]).size() == 5).all()


def test_verificar_ollama():
    assert codificar.verificar_ollama("u", "qwen2.5:14b", get=lambda u: {"models": [{"name": "qwen2.5:14b"}]}) is None
    assert "ollama pull" in codificar.verificar_ollama("u", "qwen2.5:14b", get=lambda u: {"models": []})

    def caido(u):
        raise OSError("connection refused")
    assert "No pude conectarme" in codificar.verificar_ollama("u", "m", get=caido)


# ---------------------------------------------------------------------------
# Análisis
# ---------------------------------------------------------------------------

def _resenas(obras, medio, efecto_novedad, rng, n=6):
    filas = []
    for obra, es_secuela in obras:
        for i in range(n):
            codes = {d: int(rng.choice([-1, 0, 1], p=[0.2, 0.6, 0.2])) for d in DIMENSIONES}
            if es_secuela and rng.random() < efecto_novedad:
                codes["novedad"] = -1
            codes.update(general=int(rng.choice([-1, 0, 1])), comercial=bool(es_secuela and rng.random() < 0.2),
                         comparacion=str(rng.choice(["peor", "peor", "mejor"]) if es_secuela and rng.random() < 0.5 else "no"))
            filas.append({"medio": medio, "obra": obra, "resena_id": f"{medio}-{obra}-{i}", **codes})
    return pd.DataFrame(filas)


def test_agregar_por_obra():
    rc = pd.DataFrame([{"medio": "cine", "obra": "x", "resena_id": str(i), **{d: v for d in DIMENSIONES},
                        "general": v, "comparacion": "peor" if v < 0 else "no", "comercial": False}
                       for i, v in enumerate([-1, -1, 1, 0])])
    a = analisis.agregar_por_obra(rc).iloc[0]
    assert a.c_novedad == 0.5 and a.e_novedad == 0.25 and a.n_novedad == pytest.approx(-0.25)
    assert a.k_peor == 2 and a.n_resenas == 4


def test_composicion_recupera_la_dimension_que_crece():
    rng = np.random.default_rng(0)
    p = pd.DataFrame({f"ds_c_{d}": rng.normal(0.02, 0.05, 300) for d in DIMENSIONES})
    p["ds_c_novedad"] = rng.normal(0.30, 0.05, 300)
    W = analisis.core.cluster_weights(np.arange(300), 200, 0)
    c = analisis.composicion(p, "s", DIMENSIONES, W)
    pr = c["proporcion"]
    assert max(pr, key=lambda k: pr[k]["media"]) == "novedad"
    assert sum(v["media"] for v in pr.values()) == pytest.approx(1)
    assert pr["novedad"]["ic"][0] > 0.5


def test_composicion_no_definida_sin_criticas_de_mas():
    rng = np.random.default_rng(2)
    p = pd.DataFrame({f"ds_c_{d}": rng.normal(0, 0.05, 200) for d in DIMENSIONES})
    W = analisis.core.cluster_weights(np.arange(200), 200, 0)
    c = analisis.composicion(p, "s", DIMENSIONES, W)
    assert "proporcion" not in c and "no está definida" in c["nota"]


def test_vinculo_reparte_la_caida():
    rng = np.random.default_rng(1)
    n = 400
    p = pd.DataFrame({"a": rng.normal(-0.2, 0.1, n), "b": rng.normal(0.0, 0.1, n)})
    y = -0.1 + 2.0 * p.a + rng.normal(0, 0.05, n)
    W = analisis.core.cluster_weights(np.arange(n), 200, 0)
    v = analisis.vinculo(p, y.to_numpy(), {"a": "a", "b": "b"}, W)
    assert v["coef"]["a"]["beta"] == pytest.approx(2.0 * p.a.std(ddof=0), rel=0.05)
    assert v["coef"]["a"]["contribucion"] == pytest.approx(2.0 * p.a.mean(), rel=0.05)
    assert abs(v["coef"]["b"]["contribucion"]) < 0.01
    assert v["constante"]["media"] + sum(c["contribucion"] for c in v["coef"].values()) == pytest.approx(y.mean())


def test_conceptos_usan_solo_tags_presentes():
    tags = pd.DataFrame({"tconst": ["a", "a", "b", "b"], "tag": ["Predictable", "original", "predictable", "original"],
                         "score": [0.4, 0.2, 0.6, 0.1]})
    con, usados = analisis.conceptos_por_pelicula(tags)
    assert usados["formula"] == ["predictable"] and usados["espectaculo"] == []
    assert "espectaculo" not in con and con.loc["b", "formula"] == 0.6


def _datos_sinteticos(rng):
    n = 220
    nota_1 = rng.normal(6.5, 0.8, n)
    cp = pd.DataFrame({"grupo": "principal", "franquicia": np.arange(n) // 2, "parte": 1,
                       "tconst_1": [f"tt{i:07d}" for i in range(n)], "tconst_2": [f"tt{i + 1000:07d}" for i in range(n)],
                       "nota_1": nota_1, "nota_2": nota_1 * 0.9 + 0.1 + rng.normal(0, 0.3, n),
                       "decada_1": 2000, "log_votos_1": 4.0, "votos_1": 5000, "votos_2": 5000, "gen_drama": True})
    ref = pd.DataFrame({"nota": rng.normal(6.3, 1, 500), "decada": rng.choice([1990, 2000], 500),
                        "log_votos": rng.normal(4, 0.5, 500), "gen_drama": rng.random(500) < 0.5})
    cd = pd.DataFrame({"tconst_1": cp.tconst_1, "tconst_2": cp.tconst_2,
                       "tconst_sig": [f"tt{i + 5000:07d}" for i in range(n)], "nota_sig": nota_1})
    m = 200
    na = rng.normal(72, 6, m)
    ap = pd.DataFrame({"grupo": "principal", "franquicia": np.arange(m) // 2, "parte": 1, "id_1": np.arange(m),
                       "id_2": np.arange(m) + 10_000, "nota_media_1": na, "nota_media_2": na + rng.normal(1, 3, m),
                       "decada_1": 2010, "log_popularidad_1": 4.5, "brecha_meses": 12,
                       "mismo_estudio": rng.random(m) < 0.7, "gen_action": True})
    aref = pd.DataFrame({"nota_media": rng.normal(68, 8, 400), "decada": 2010,
                         "log_popularidad": rng.normal(4, 0.5, 400), "gen_action": rng.random(400) < 0.5})
    users = []
    for i in range(m):
        r1 = rng.normal(na[i], 10, 40)
        users.append(pd.DataFrame({"usuario": np.arange(40), "id_1": i, "id_2": i + 10_000, "franquicia": i // 2,
                                   "r_1": r1, "r_2": r1 * 0.8 + 15 + rng.normal(0, 5, 40)}))
    d = {"cine_pares": cp, "cine_referencia": ref, "cine_director": cd, "anime_pares": ap,
         "anime_referencia": aref, "anime_usuarios": pd.concat(users, ignore_index=True)}
    obras_c = [(t, False) for t in cp.tconst_1] + [(t, True) for t in cp.tconst_2] + [(t, False) for t in cd.tconst_sig]
    obras_a = [(int(i), False) for i in ap.id_1] + [(int(i), True) for i in ap.id_2]
    rc = pd.concat([_resenas(obras_c, "cine", 0.5, rng), _resenas(obras_a, "anime", 0.4, rng)], ignore_index=True)
    tags = []
    for t, sec in obras_c:
        tags += [{"tconst": t, "tag": "sequel", "score": 0.6 if sec else 0.1},
                 {"tconst": t, "tag": "predictable", "score": 0.5 if sec else 0.3},
                 {"tconst": t, "tag": "original", "score": 0.2 if sec else 0.4}]
    return d, rc, pd.DataFrame(tags)


def test_analisis_completo_con_datos_sinteticos():
    rng = np.random.default_rng(3)
    d, rc, tags = _datos_sinteticos(rng)
    o = analisis.analizar(d, rc, tags, list(CAMPOS), B=100)
    P = o["predicciones"]
    assert P["P1"] and P["P2"] and P["P3"] and P["P5"]
    assert o["cine"]["control_director"]["n_pares"] == 220
    assert o["anime"]["comparacion"]["peor"]["media"] > 0.5
    assert {"cine", "anime", "cine_tags"} <= set(o["vinculo"])
    md = analisis.reporte(o, None)
    assert "Sin validación" in md and "| P3 |" in md
    json.dumps(analisis._jsonable(o))


def test_analisis_respeta_campos_no_usables():
    rng = np.random.default_rng(4)
    d, rc, tags = _datos_sinteticos(rng)
    usables = [c for c in CAMPOS if c not in ("novedad", "comparacion")]
    o = analisis.analizar(d, rc, None, usables, B=50)
    assert "novedad" not in o["cine"]["perfil"] and "comparacion" not in o["cine"]
    assert o["predicciones"].get("P3") is None and "P6" not in o["predicciones"]