"""Tests de la descarga de usuarios al azar, con una API de AniList falsa.

La API falsa entiende la consulta con alias (un `User(id: N)` por usuario),
responde 404 con datos parciales cuando alguna cuenta no existe, como hace
AniList, y tiene usuarios con lista privada.
"""

import json
import random
import re

import pytest

from src.config import UserRules as U
from src.ingest import anilist_usuarios as au
from src.ingest.anilist import AniListClient
from src.tests.test_anime import FakeClock


class FakeUsersAPI:
    def __init__(self, users: dict, private: set = frozenset(), lists: dict | None = None):
        self.users = users          # id -> dict(count, mean, fmt)
        self.private = private
        self.lists = lists or {}    # id -> [(mediaId, status, score)]
        self.calls = 0

    def __call__(self, payload: bytes):
        self.calls += 1
        req = json.loads(payload)
        q, v = req["query"], req["variables"]
        if "MediaListCollection" in q:
            uid = v["userId"]
            if uid in self.private or uid not in self.users:
                return 404, {}, json.dumps({"data": None, "errors": [{"message": "Private User", "status": 404}]})
            items = self.lists.get(uid, [(1, "COMPLETED", 70)])
            data = {"MediaListCollection": {
                "hasNextChunk": False,
                "user": {"id": uid, "mediaListOptions": {"scoreFormat": self.users[uid]["fmt"]}},
                "lists": [{"isCustomList": False, "entries": [
                    {"mediaId": m, "status": st, "score": sc} for m, st, sc in items]}]}}
            return 200, {}, json.dumps({"data": data})
        ids = [int(x) for x in re.findall(r"User\(id: (\d+)\)", q)]
        assert ids, "consulta inesperada"
        data, missing = {}, False
        for i in ids:
            u = self.users.get(i)
            if u is None:
                data[f"u{i}"] = None
                missing = True
            else:
                data[f"u{i}"] = {"id": i, "statistics": {"anime": {
                    "count": u["count"], "meanScore": u["mean"], "standardDeviation": 10}},
                    "mediaListOptions": {"scoreFormat": u["fmt"]}}
        body = {"data": data}
        if missing:
            body["errors"] = [{"message": "Not Found.", "status": 404}]
        return (404 if missing else 200), {}, json.dumps(body)


def make_users(max_id=2000, density=0.4, seed=0):
    rng = random.Random(seed)
    users = {}
    for i in range(1, max_id + 1):
        if rng.random() < density:
            r = rng.random()
            users[i] = {"count": 0 if r < 0.2 else rng.randint(1, 400),
                        "mean": 0 if r < 0.3 else 70,
                        "fmt": "POINT_3" if r > 0.95 else "POINT_10"}
    return users


def client_for(api):
    clock = FakeClock()
    return AniListClient(rpm=30, cache_dir=None, transport=api, sleep=clock.sleep, clock=clock.clock), clock


def test_filtro_con_alias_y_cuentas_inexistentes():
    api = FakeUsersAPI({5: {"count": 50, "mean": 70, "fmt": "POINT_10"}})
    client, _ = client_for(api)
    rows = au.screen(client, [5, 6])
    assert api.calls == 1
    assert rows[0] == {"id": 5, "existe": True, "anime": 50, "media": 70, "de": 10, "formato": "POINT_10"}
    assert rows[1] == {"id": 6, "existe": False}


def test_elegibilidad():
    base = {"existe": True, "anime": 50, "media": 70, "formato": "POINT_10"}
    assert au.eligible(base)
    assert not au.eligible({**base, "anime": U.MIN_ANIME - 1})
    assert not au.eligible({**base, "media": 0})                 # nunca puso un puntaje
    assert not au.eligible({**base, "formato": "POINT_3"})
    assert not au.eligible({"existe": False})


def test_estimacion_del_id_maximo():
    users = {i: {"count": 50, "mean": 70, "fmt": "POINT_10"} for i in range(1, 60_001) if i % 3 == 0}
    client, _ = client_for(FakeUsersAPI(users))
    est = au.estimate_max_id(client, random.Random(0), start=8_000)
    assert 60_000 <= est <= 60_000 + 3 * au.PROBE_WINDOW


def test_descarga_y_reanudacion(tmp_path):
    users = make_users()
    private = {i for i in users if i % 17 == 0}
    lists = {i: [(1, "COMPLETED", 80), (2, "DROPPED", 40), (999, "COMPLETED", 90)] for i in users}
    api = FakeUsersAPI(users, private=private, lists=lists)
    client, clock = client_for(api)
    res = au.run(client, keep={1, 2}, hours=100, target=30, max_id=2000, state_dir=tmp_path,
                 clock=clock.clock)
    assert res["listas_ok"] == 30
    rows = au._read_jsonl(tmp_path / "listas.jsonl")
    ok = [r for r in rows if r["ok"]]
    assert len(ok) == 30
    assert all(sorted(m for m, _, _ in r["entradas"]) == [1, 2] for r in ok)   # solo obras de pares
    assert ok[0]["entradas"][1][1] in ("F", "D")
    assert all(not r["ok"] for r in rows if r["id"] in private)

    # Se retoma sin repetir usuarios
    client2, clock2 = client_for(api)
    res2 = au.run(client2, keep={1, 2}, hours=100, target=45, max_id=2000, state_dir=tmp_path,
                  clock=clock2.clock)
    rows = au._read_jsonl(tmp_path / "listas.jsonl")
    ids = [r["id"] for r in rows]
    assert res2["listas_ok"] == 45 and res2["nuevas"] == 15
    assert len(ids) == len(set(ids))
    screened = au._read_jsonl(tmp_path / "filtrados.jsonl")
    assert len({r["id"] for r in screened}) == len(screened)

    s = au.summarize(tmp_path)
    assert s["listas_ok"] == 45 and s["existen"] <= s["ids_consultados"]
    text = au.write_report(s, 2000, path=tmp_path / "rep.md")
    assert "Listas bajadas: **45**" in text


def test_respeta_el_limite_de_horas(tmp_path):
    client, clock = client_for(FakeUsersAPI(make_users()))
    res = au.run(client, keep={1}, hours=0, target=100, max_id=2000, state_dir=tmp_path, clock=clock.clock)
    assert res["listas_ok"] == 0 and client.n_requests == 0


def test_linea_cortada_no_rompe_la_lectura(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_text('{"id": 1, "ok": true}\n{"id": 2, "o', encoding="utf-8")
    assert au._read_jsonl(p) == [{"id": 1, "ok": True}]