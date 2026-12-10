"""Tests de la ingesta y la viabilidad de anime con una API de AniList falsa.

No usan la red: la API falsa responde las consultas del catálogo, de las
listas por obra y de las listas por usuario, y puede simular un error 429.
"""

import json

import numpy as np
import pandas as pd
import pytest

from src.config import AnimeRules as A
from src.ingest import anilist
from src.ingest.anilist import AniListClient, AniListError
from src.viability import anime


# --- API falsa ------------------------------------------------------------------

class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


class FakeAniList:
    """Responde según qué consulta recibe. `fail_429` hace fallar el primer pedido."""

    def __init__(self, media=None, lists=None, raters=None, fail_429=False, per_chunk=500,
                 max_results=5000):
        self.media = media or []
        self.lists = lists or {}        # user_id -> (scoreFormat, [(mediaId, score), ...]) o None si es privada
        self.raters = raters or {}      # media_id -> [user_id, ...]
        self.fail_429 = fail_429
        self.per_chunk = per_chunk
        self.max_results = max_results
        self.calls = 0

    def __call__(self, payload: bytes):
        self.calls += 1
        if self.fail_429:
            self.fail_429 = False
            return 429, {"Retry-After": "7"}, json.dumps({"errors": [{"message": "Too Many Requests.", "status": 429}]})
        req = json.loads(payload)
        q, v = req["query"], req["variables"]
        if "MediaListCollection" in q:
            entry = self.lists.get(v["userId"])
            if entry is None:
                return 404, {}, json.dumps({"data": None, "errors": [{"message": "Private User", "status": 404}]})
            fmt, items = entry
            start = (v["chunk"] - 1) * self.per_chunk
            chunk = items[start:start + self.per_chunk]
            data = {"MediaListCollection": {
                "hasNextChunk": start + self.per_chunk < len(items),
                "user": {"id": v["userId"], "mediaListOptions": {"scoreFormat": fmt}},
                "lists": [{"isCustomList": False, "entries": [
                    {"mediaId": m, "status": "COMPLETED", "score": s, "completedAt": {}, "updatedAt": 0}
                    for m, s in chunk]},
                    {"isCustomList": True, "entries": [
                        {"mediaId": 999999, "status": "COMPLETED", "score": 50}]}]}}
            return 200, {}, json.dumps({"data": data})
        if "mediaList(mediaId" in q:
            users = self.raters.get(v["mediaId"], [])
            return 200, {}, json.dumps({"data": {"Page": {"mediaList": [
                {"userId": u, "status": "COMPLETED", "score": 70} for u in users]}}})
        if "media(type: ANIME" in q:
            per, page = v["perPage"], v["page"]
            if page * per > self.max_results:
                return 400, {}, json.dumps({"data": None, "errors": [
                    {"message": "Page depth exceeds maximum allowed", "status": 400}]})

            def fuzzy(x):
                d = x["startDate"]
                return (d.get("year") or 0) * 10000 + (d.get("month") or 0) * 100 + (d.get("day") or 0)
            sel = [x for x in self.media if x["startDate"].get("year")
                   and v["from"] < fuzzy(x) < v["to"]]
            chunk = sel[(page - 1) * per: page * per]
            return 200, {}, json.dumps({"data": {"Page": {
                "pageInfo": {"hasNextPage": page * per < len(sel)}, "media": chunk}}})
        raise AssertionError("consulta inesperada")


def client_with(api, clock=None, cache_dir=None):
    clock = clock or FakeClock()
    return AniListClient(rpm=30, cache_dir=cache_dir, transport=api,
                         sleep=clock.sleep, clock=clock.clock), clock


# --- Cliente --------------------------------------------------------------------

def test_cliente_respeta_el_intervalo_entre_pedidos():
    api = FakeAniList(lists={1: ("POINT_10", [])})
    client, clock = client_with(api)
    for _ in range(3):
        client.query(anilist.USER_LIST_QUERY, {"userId": 1, "chunk": 1}, use_cache=False)
    assert client.n_requests == 3
    assert sum(clock.sleeps) == pytest.approx(2 * 60 / 30)


def test_cliente_espera_retry_after_ante_429():
    api = FakeAniList(lists={1: ("POINT_10", [])}, fail_429=True)
    client, clock = client_with(api)
    client.query(anilist.USER_LIST_QUERY, {"userId": 1, "chunk": 1})
    assert api.calls == 2 and 8 in clock.sleeps   # Retry-After 7 + 1


def test_cliente_usa_la_cache(tmp_path):
    api = FakeAniList(lists={1: ("POINT_10", [(5, 80)])})
    client, _ = client_with(api, cache_dir=tmp_path)
    a = client.query(anilist.USER_LIST_QUERY, {"userId": 1, "chunk": 1})
    b = client.query(anilist.USER_LIST_QUERY, {"userId": 1, "chunk": 1})
    assert a == b and api.calls == 1 and client.n_cached == 1


def test_cliente_lista_privada_es_error():
    client, _ = client_with(FakeAniList())
    with pytest.raises(AniListError) as e:
        client.query(anilist.USER_LIST_QUERY, {"userId": 7, "chunk": 1})
    assert e.value.status == 404


# --- Catálogo -------------------------------------------------------------------

def m(i, fmt="TV", year=2010, start=(2010, 1, 5), end=(2010, 3, 28), rel=(), pop=50_000,
      score=75, status="FINISHED", adult=False, title=None):
    return {
        "id": i, "idMal": i, "isAdult": adult, "format": fmt, "status": status,
        "episodes": 12, "duration": 24, "source": "MANGA", "genres": ["Action"],
        "title": {"romaji": title or f"Anime {i}", "english": None, "native": None},
        "seasonYear": year,
        "startDate": dict(zip(["year", "month", "day"], start)),
        "endDate": dict(zip(["year", "month", "day"], end)),
        "averageScore": score, "meanScore": score, "popularity": pop, "favourites": 10,
        "studios": {"nodes": [{"id": 1, "name": "Studio"}]},
        "relations": {"edges": [{"relationType": t, "node": {"id": j, "type": "ANIME", "format": None}}
                                for t, j in rel]},
    }


def test_descarga_del_catalogo_por_ventanas_y_arma_tablas(tmp_path):
    media = [m(i, year=2010 + i % 3, start=(2010 + i % 3, 1 + i % 12, 1)) for i in range(1, 8)]
    media.append(m(8, year=1955, start=(1955, None, None)))       # solo año, antes de 1960
    media.append(m(9, start=(None, None, None)))                  # sin fecha: queda afuera
    client, _ = client_with(FakeAniList(media=media))
    got = anilist.download_catalog(client, per_page=3, cache_dir=tmp_path, last_year=2013)
    assert [x["id"] for x in got] == list(range(1, 9))
    media_df, rel_df = anilist.catalog_to_frames(got)
    assert len(media_df) == 8 and media_df.popularidad.iloc[0] == 50_000
    # se puede retomar desde la caché
    client2, _ = client_with(FakeAniList(media=media))
    anilist.download_catalog(client2, per_page=3, cache_dir=tmp_path, last_year=2013)
    assert client2.n_requests == 0


def test_ventana_con_demasiados_resultados_se_parte(tmp_path, monkeypatch):
    monkeypatch.setattr(anilist, "MAX_RESULTS", 4)
    media = [m(i, year=2015, start=(2015, 1 + i % 12, 1 + i % 28)) for i in range(1, 31)]
    media.append(m(99, year=2015, start=(2015, None, None)))      # solo año: va en la primera mitad
    client, _ = client_with(FakeAniList(media=media, max_results=4))
    got = anilist.download_catalog(client, per_page=2, cache_dir=tmp_path, last_year=2015)
    assert sorted(x["id"] for x in got) == list(range(1, 31)) + [99]


def test_ventanas_y_particion():
    w = anilist._windows(1962)
    assert w[0] == (1900, 0, 1960, 0) and w[-1] == (1962, 0, 1963, 0)
    a, b = anilist._split((2020, 0, 2021, 0))
    assert a == (2020, 0, 2020, 7) and b == (2020, 7, 2021, 0)
    assert anilist._split(b) == [(2020, 7, 2020, 10), (2020, 10, 2021, 0)]


def frames(media):
    return anilist.catalog_to_frames(media)


# --- Pares ----------------------------------------------------------------------

def test_par_atravesando_una_pelicula():
    media = [
        m(1, start=(2010, 1, 5), end=(2010, 3, 28), rel=[("SEQUEL", 2)]),
        m(2, fmt="MOVIE", year=2011, start=(2011, 1, 1), end=(2011, 1, 1), rel=[("PREQUEL", 1), ("SEQUEL", 3)]),
        m(3, year=2012, start=(2012, 4, 1), end=(2012, 6, 20), rel=[("PREQUEL", 2)]),
    ]
    pairs, funnel = anime.build_pairs(*frames(media))
    assert list(zip(pairs.id_1, pairs.id_2)) == [(1, 3)]
    assert pairs.via_puente.iloc[0] and funnel["franquicias"] == 1
    assert pairs.brecha_meses.iloc[0] == pytest.approx(24 + 1 + (1 - 28) / 30)


def test_solo_prequel_tambien_vincula():
    media = [m(1), m(2, year=2012, start=(2012, 1, 1), end=(2012, 3, 1), rel=[("PREQUEL", 1)])]
    pairs, _ = anime.build_pairs(*frames(media))
    assert list(zip(pairs.id_1, pairs.id_2)) == [(1, 2)]


def test_segundo_cour_es_continuacion_programada():
    media = [m(1, start=(2015, 1, 8), end=(2015, 3, 26), rel=[("SEQUEL", 2)]),
             m(2, year=2015, start=(2015, 4, 9), end=(2015, 6, 25))]
    p = anime.apply_rules(anime.build_pairs(*frames(media))[0])
    assert p.programada.iloc[0] and not p.principal.iloc[0]


def test_reglas():
    media = [
        m(1, rel=[("SEQUEL", 2)]), m(2, year=2013, start=(2013, 1, 1), end=(2013, 3, 1)),
        m(3, rel=[("SEQUEL", 4)]), m(4, year=2013, start=(2013, 1, 1), end=(2013, 3, 1), pop=500),
        m(5, rel=[("SEQUEL", 6)]), m(6, year=2013, start=(2013, 1, 1), status="RELEASING"),
        m(7, year=1995, start=(1995, 1, 1), end=(1995, 3, 1), rel=[("SEQUEL", 8)]),
        m(8, year=1998, start=(1998, 1, 1), end=(1998, 3, 1)),
        m(9, rel=[("SEQUEL", 10)], adult=True), m(10, year=2013, start=(2013, 1, 1), end=(2013, 3, 1)),
        m(11, rel=[("SEQUEL", 12)]), m(12, year=2013, start=(2013, 1, 1), end=(2013, 3, 1), score=None),
    ]
    p = anime.apply_rules(anime.build_pairs(*frames(media))[0]).set_index("id_1")
    assert p.loc[1, "principal"]
    assert not p.loc[3, "ok_popularidad"] and not p.loc[5, "ok_estado"]
    assert not p.loc[7, "ok_anio"] and not p.loc[9, "ok_adulto"] and not p.loc[11, "ok_nota"]
    assert p.principal.sum() == 1


def test_tv_short_es_puente_no_parte():
    media = [m(1, rel=[("SEQUEL", 2)]),
             m(2, fmt="TV_SHORT", year=2011, start=(2011, 1, 1), end=(2011, 2, 1), rel=[("SEQUEL", 3)]),
             m(3, year=2012, start=(2012, 1, 1), end=(2012, 3, 1))]
    pairs, _ = anime.build_pairs(*frames(media))
    assert list(zip(pairs.id_1, pairs.id_2)) == [(1, 3)]


def test_ramificacion_elige_la_primera_y_marca():
    media = [m(1, rel=[("SEQUEL", 2), ("SEQUEL", 3)]),
             m(2, year=2013, start=(2013, 4, 1), end=(2013, 6, 1)),
             m(3, year=2012, start=(2012, 1, 1), end=(2012, 3, 1))]
    pairs, _ = anime.build_pairs(*frames(media))
    assert pairs.id_2.iloc[0] == 3 and pairs.ramificada.iloc[0]


def test_poblacion_de_referencia():
    media = [m(1, rel=[("SEQUEL", 2)]), m(2, year=2013, start=(2013, 1, 1), end=(2013, 3, 1)),
             m(3), m(4, fmt="MOVIE")]
    md, rel = frames(media)
    pairs = anime.apply_rules(anime.build_pairs(md, rel)[0])
    ref = anime.reference_population(md, pairs)
    assert set(ref.id) == {1, 3} and ref.set_index("id").loc[1, "tiene_secuela"]


# --- Usuarios -------------------------------------------------------------------

def test_lista_por_partes_y_sin_listas_personalizadas():
    items = [(i, 70) for i in range(1, 1201)]
    client, _ = client_with(FakeAniList(lists={5: ("POINT_100", items)}))
    u = anilist.fetch_user_list(client, 5)
    assert u["requests"] == 3 and len(u["entries"]) == 1200 and 999999 not in u["entries"]


def test_cobertura_y_extrapolacion():
    pairs = pd.DataFrame({"franquicia": [1, 2], "id_1": [10, 20], "titulo_1": ["A", "B"],
                          "id_2": [11, 21], "titulo_2": ["A2", "B2"], "principal": [True, True]})
    lists = [
        {"score_format": "POINT_10", "entries": {10: {"score": 70}, 11: {"score": 80}}, "requests": 1},
        {"score_format": "POINT_10", "entries": {10: {"score": 70}, 11: {"score": 0}}, "requests": 1},
        {"score_format": "POINT_3", "entries": {10: {"score": 70}, 11: {"score": 80}}, "requests": 2},
        {"score_format": "POINT_100", "entries": {20: {"score": 60}, 21: {"score": 65}}, "requests": 2},
    ]
    cov = anime.coverage(lists, pairs)
    assert cov.usuarios_ambas.tolist() == [1, 1]          # el de POINT_3 no cuenta; score 0 no cuenta
    ext = anime.extrapolate(lists, cov, rpm=30, hours=1)
    assert ext["pedidos_por_usuario"] == 1.5
    assert ext["usuarios_por_noche"] == pytest.approx(3600 / (1.5 * 2))   # 1200
    # 1 de 3 usuarios utilizables -> 1200 * 3/4 * 1/3 = 300 esperados por franquicia
    assert ext["esperados_por_franquicia"].tolist() == pytest.approx([300, 300])
    assert ext["franquicias_esperadas_sobre_minimo"] == 2


def test_prueba_de_usuarios_de_punta_a_punta(tmp_path, monkeypatch):
    media = []
    for k in range(12):
        a, b = 100 + 2 * k, 101 + 2 * k
        media += [m(a, rel=[("SEQUEL", b)], pop=60_000, title=f"Serie {k}"),
                  m(b, year=2013, start=(2013, 1, 1), end=(2013, 3, 1), pop=40_000)]
    md, rel = frames(media)
    pairs = anime.apply_rules(anime.build_pairs(md, rel)[0])
    raters = {100 + 2 * k: [1000 + k * 10 + j for j in range(6)] for k in range(12)}
    lists = {u: ("POINT_10", [(100, 70), (101, 75)]) for us in raters.values() for u in us}
    lists[1000] = None                                      # una lista privada
    client, _ = client_with(FakeAniList(media=media, lists=lists, raters=raters))
    got, stats = anime.run_users_test(pairs, client, n_users=20)
    assert len(got) == 20 and stats["fallidos"] <= 1
    cov = anime.coverage(got, pairs)
    ext = anime.extrapolate(got, cov)
    report = tmp_path / "rep.md"
    report.write_text("- ⏳ Listas de usuarios: pendiente.\n", encoding="utf-8")
    anime.write_users_report(got, stats, ext, cov, path=tmp_path / "u.md", main_report=report)
    assert "Listas de usuarios: ~" in report.read_text(encoding="utf-8")