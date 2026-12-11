"""Tests de la descarga de puntajes de usuarios al azar, con una API de AniList falsa.

La API falsa responde `mediaList` filtrado por `userId_in` y `mediaId_in`,
pagina de a 50, no devuelve nada para IDs inexistentes ni listas privadas,
excluye las entradas pendientes y rechaza pasar de la página 100.
"""

import json
import random

import pytest

from src.ingest import anilist_usuarios as au
from src.ingest.anilist import AniListClient
from src.tests.test_anime import FakeClock


class FakeEntriesAPI:
    def __init__(self, lists: dict, private: set = frozenset(), max_results: int = 5000):
        self.lists = lists              # user_id -> [(mediaId, status, score)]
        self.private = private
        self.max_results = max_results
        self.calls = 0
        self.queries = []

    def __call__(self, payload: bytes):
        self.calls += 1
        req = json.loads(payload)
        q, v = req["query"], req["variables"]
        assert "mediaList(userId_in" in q, "consulta inesperada"
        self.queries.append(v)
        users = v["users"]
        media = set(v.get("media") or [])
        rows = []
        for u in users:
            if u in self.private or u not in self.lists:
                continue
            for mid, st, sc in self.lists[u]:
                if media and mid not in media:
                    continue
                if "status_not_in: [PLANNING]" in q and st == "PLANNING":
                    continue
                rows.append({"userId": u, "mediaId": mid, "status": st, "score": sc})
        if "perPage: 1" in q:
            return 200, {}, json.dumps({"data": {"Page": {"mediaList": rows[:1]}}})
        page = v["page"]
        if page * 50 > self.max_results:
            return 400, {}, json.dumps({"data": None, "errors": [
                {"message": "Page depth exceeds maximum allowed", "status": 400}]})
        chunk = rows[(page - 1) * 50: page * 50]
        return 200, {}, json.dumps({"data": {"Page": {
            "pageInfo": {"hasNextPage": page * 50 < len(rows)}, "mediaList": chunk}}})


def client_for(api):
    clock = FakeClock()
    return AniListClient(rpm=30, cache_dir=None, transport=api, sleep=clock.sleep, clock=clock.clock), clock


def make_lists(max_id=3000, density=0.3, seed=0, media=(1, 2, 3, 4)):
    rng = random.Random(seed)
    lists = {}
    for i in range(1, max_id + 1):
        if rng.random() < density:
            items = [(m, rng.choice(["COMPLETED", "DROPPED", "PLANNING"]), rng.choice([0, 60, 70, 80]))
                     for m in media if rng.random() < 0.5]
            items.append((999, "COMPLETED", 90))                   # obra que no es de ningún par
            lists[i] = items
    return lists


def test_entradas_de_un_lote_paginadas_y_filtradas():
    lists = {1: [(m, "COMPLETED", 70) for m in range(1, 121)] + [(500, "PLANNING", 0)],
             2: [(5, "DROPPED", 40)]}
    client, _ = client_for(FakeEntriesAPI(lists))
    entries, cost = au.fetch_batch(client, [1, 2, 3], media=list(range(1, 121)) + [5, 500])
    assert cost == 3                              # 121 entradas -> 3 páginas de 50
    assert len(entries) == 121 and all(e["mediaId"] != 500 for e in entries)


def test_lote_demasiado_grande_se_parte():
    lists = {u: [(m, "COMPLETED", 70) for m in range(1, 41)] for u in range(1, 11)}   # 400 entradas
    api = FakeEntriesAPI(lists, max_results=100)
    client, _ = client_for(api)
    au.MAX_RESULTS, old = 100, au.MAX_RESULTS
    try:
        entries, _ = au.fetch_batch(client, list(range(1, 11)), media=list(range(1, 41)))
    finally:
        au.MAX_RESULTS = old
    assert len(entries) == 400
    assert len({(e["userId"], e["mediaId"]) for e in entries}) == 400


def test_agrupar_y_detectar_escala_de_3_puntos():
    by_user = au.group_by_user([
        {"userId": 1, "mediaId": 10, "status": "COMPLETED", "score": 85},
        {"userId": 1, "mediaId": 11, "status": "DROPPED", "score": 0},
        {"userId": 2, "mediaId": 10, "status": "CURRENT", "score": 60}])
    assert by_user[1] == [[10, "F", 85], [11, "D", 0]] and by_user[2] == [[10, "C", 60]]
    assert au.probable_point3([[1, "F", 35], [2, "F", 60], [3, "F", 85], [4, "F", 0]])
    assert not au.probable_point3([[1, "F", 35], [2, "F", 60]])            # muy pocos para saber
    assert not au.probable_point3([[1, "F", 35], [2, "F", 60], [3, "F", 70]])


def test_estimacion_del_id_maximo_con_hueco():
    # Cuentas hasta 20.000 y entre 50.000 y 83.000; nada en el medio
    ids = [i for i in range(1, 20_001) if i % 3 == 0] + [i for i in range(50_000, 83_001) if i % 3 == 0]
    lists = {i: [(1, "COMPLETED", 70)] for i in ids}
    client, _ = client_for(FakeEntriesAPI(lists))
    est, grid = au.estimate_max_id(client, random.Random(0), step=10_000, limit=150_000)
    assert 83_000 <= est <= 83_000 + 3 * au.PROBE_WINDOW
    assert dict(grid)[30_000] is False and dict(grid)[60_000] is True


def test_estimacion_del_id_maximo_por_debajo_del_primer_tramo():
    lists = {i: [(1, "COMPLETED", 70)] for i in range(1, 30_001) if i % 3 == 0}
    client, _ = client_for(FakeEntriesAPI(lists))
    est, _ = au.estimate_max_id(client, random.Random(0), step=50_000, limit=100_000)
    assert 30_000 <= est <= 30_000 + 3 * au.PROBE_WINDOW


def test_descarga_y_reanudacion(tmp_path):
    lists = make_lists()
    private = {i for i in lists if i % 17 == 0}
    api = FakeEntriesAPI(lists, private=private)
    client, clock = client_for(api)
    media = [1, 2, 3, 4]
    res = au.run(client, media, hours=100, target=60, max_id=3000, state_dir=tmp_path, clock=clock.clock)
    assert res["usuarios"] >= 60
    saved = au.read_lists(tmp_path)
    assert all(u["id"] not in private for u in saved)
    assert all({m for m, _, _ in u["entradas"]} <= set(media) for u in saved)   # solo obras de pares
    assert all(st != "L" for u in saved for _, st, _ in u["entradas"])         # sin pendientes
    expected = {u: [m for m, st, _ in lists[u] if m in media and st != "PLANNING"] for u in lists}
    assert all(sorted(m for m, _, _ in u["entradas"]) == sorted(expected[u["id"]]) for u in saved)

    # Se retoma sin repetir IDs
    client2, clock2 = client_for(api)
    res2 = au.run(client2, media, hours=100, target=120, max_id=3000, state_dir=tmp_path, clock=clock2.clock)
    batches = au._read_jsonl(tmp_path / "lotes.jsonl")
    ids = [i for b in batches for i in b["ids"]]
    assert len(ids) == len(set(ids))
    assert res2["usuarios"] >= 120 and res2["nuevos"] == res2["usuarios"] - res["usuarios"]

    s = au.summarize(tmp_path)
    assert s["usuarios"] == res2["usuarios"] and s["ids_consultados"] == len(ids)
    assert s["pedidos"] == sum(b["pedidos"] for b in batches)
    text = au.write_report(s, 3000, rpm=28, path=tmp_path / "rep.md")
    assert f"**{s['usuarios']}**" in text and "por hora" in text


def test_respeta_el_limite_de_horas(tmp_path):
    client, clock = client_for(FakeEntriesAPI(make_lists()))
    res = au.run(client, [1, 2], hours=0, target=100, max_id=3000, state_dir=tmp_path, clock=clock.clock)
    assert res["usuarios"] == 0 and client.n_requests == 0


def test_lineas_duplicadas_y_cortadas(tmp_path):
    p = tmp_path / "listas.jsonl"
    p.write_text('{"id": 1, "ok": true, "entradas": [[1, "F", 60]]}\n'
                 '{"id": 1, "ok": true, "entradas": [[1, "F", 70]]}\n'
                 '{"id": 2, "o', encoding="utf-8")
    lists = au.read_lists(tmp_path)
    assert len(lists) == 1 and lists[0]["entradas"] == [[1, "F", 70]]