"""Descarga de puntajes de usuarios de AniList, muestreados al azar por ID.

Uso (desde la raíz del repo, después de `python -m src.viability.anime`):
    python -m src.ingest.anilist_usuarios --horas 0.25    # prueba corta (~15 min) para ver el rendimiento
    python -m src.ingest.anilist_usuarios --horas 8       # una noche; se puede repetir y retoma solo
    python -m src.ingest.anilist_usuarios --resumen       # solo rehace el reporte con lo ya bajado

Diseño del muestreo
-------------------
Los usuarios se eligen al azar entre todos los IDs de AniList, no a partir de
las listas de cada serie (AniList solo deja ver las primeras 5.000 entradas de
cada una, y esas sobrerrepresentan a usuarios muy activos). Así, para cada par,
quienes puntuaron la parte 1 dentro de la muestra son una muestra al azar de
todos los que la puntuaron, que es lo que necesita la corrección dentro del
usuario.

1. Se estima el ID de usuario más alto (unos 50 pedidos, una sola vez). El
   espacio de IDs tiene huecos grandes; los IDs del hueco se consultan igual,
   pero un lote que cae ahí cuesta un pedido y no devuelve nada, así que
   cada cuenta existente tiene la misma probabilidad de salir.
2. Se toman lotes de 50 IDs al azar y, con una sola consulta paginada
   (`mediaList` con `userId_in` y `mediaId_in`), se piden sus entradas de
   lista, pero solo de las obras que forman pares en la muestra principal o
   en las continuaciones programadas. Se excluyen las entradas "pendiente"
   (PLANNING), que no tienen puntaje.
3. Los IDs que no existen, las listas privadas y los usuarios sin ninguna de
   esas obras simplemente no devuelven entradas, sin costo extra.

AniList cuenta cada campo raíz de una consulta como un pedido, así que no se
pueden consultar usuarios de a muchos con alias; una consulta paginada de
`mediaList` sí cuenta como uno.

La escala de puntaje de cada usuario no viene en estas entradas. Los puntajes
llegan normalizados a 0-100; la escala de 3 caritas se normaliza a 35, 60 y
85, así que se marca como probable escala de 3 puntos a quien tiene ≥ 3
puntajes y todos en ese conjunto.

Todo se escribe por lote, así que se puede cortar con Ctrl+C y volver a
correr: retoma desde donde quedó, sin repetir IDs.

Salidas (no versionadas, en data/raw/anilist/usuarios/):
    id_maximo.json      ID máximo estimado
    lotes.jsonl         una línea por lote: IDs consultados, pedidos y entradas
    listas.jsonl        una línea por usuario con alguna entrada: sus entradas de obras de pares
Y el reporte reports/descarga_usuarios.md.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import DATA_INTERIM, DATA_RAW, REPORTS, UserRules as U
from src.ingest.anilist import AniListClient, AniListError

STATE_DIR = DATA_RAW / "anilist" / "usuarios"
MAXID_PATH = STATE_DIR / "id_maximo.json"
BATCHES_PATH = STATE_DIR / "lotes.jsonl"
LISTS_PATH = STATE_DIR / "listas.jsonl"
REPORT_PATH = REPORTS / "descarga_usuarios.md"
PAIRS_PATH = DATA_INTERIM / "anime_pares.parquet"

PROBE_WINDOW = 5_000
MAX_RESULTS = 5_000                  # AniList no deja pasar de 5.000 resultados por consulta
POINT_3_SCORES = {35, 60, 85}

STATUS_CODES = {"CURRENT": "C", "COMPLETED": "F", "DROPPED": "D", "PAUSED": "P",
                "PLANNING": "L", "REPEATING": "R"}

ENTRIES_QUERY = """
query ($users: [Int], $media: [Int], $page: Int) {
  Page(page: $page, perPage: 50) {
    pageInfo { hasNextPage }
    mediaList(userId_in: $users, mediaId_in: $media, type: ANIME, status_not_in: [PLANNING]) {
      userId mediaId status score(format: POINT_100)
    }
  }
}
"""

PROBE_QUERY = """
query ($users: [Int]) {
  Page(page: 1, perPage: 1) {
    mediaList(userId_in: $users, type: ANIME) { userId }
  }
}
"""


class _TooDeep(Exception):
    pass


# ---------------------------------------------------------------------------
# Entradas por lote de usuarios
# ---------------------------------------------------------------------------

def fetch_entries(client: AniListClient, users: list[int], media: list[int]) -> tuple[list[dict], int]:
    """Entradas de los usuarios para las obras dadas. Devuelve (entradas, pedidos)."""
    before, page, out, seen = client.n_requests, 1, [], set()
    while True:
        if page * 50 > MAX_RESULTS:
            raise _TooDeep()
        data = client.query(ENTRIES_QUERY, {"users": users, "media": media, "page": page}, use_cache=False)
        for e in data["Page"]["mediaList"]:
            key = (e["userId"], e["mediaId"])
            if key not in seen:
                seen.add(key)
                out.append(e)
        if not data["Page"]["pageInfo"]["hasNextPage"]:
            return out, client.n_requests - before
        page += 1


def fetch_batch(client: AniListClient, users: list[int], media: list[int]) -> tuple[list[dict], int]:
    """Como `fetch_entries`, pero si el lote pasa de 5.000 entradas lo parte en dos."""
    try:
        return fetch_entries(client, users, media)
    except _TooDeep:
        if len(users) == 1:
            raise RuntimeError(f"El usuario {users[0]} tiene más de {MAX_RESULTS} entradas de pares.")
        half = len(users) // 2
        a, ra = fetch_batch(client, users[:half], media)
        b, rb = fetch_batch(client, users[half:], media)
        return a + b, ra + rb


def probable_point3(entries: list[list]) -> bool:
    scores = [sc for _, _, sc in entries if sc]
    return len(scores) >= 3 and set(scores) <= POINT_3_SCORES


def group_by_user(entries: list[dict]) -> dict[int, list[list]]:
    by_user = defaultdict(list)
    for e in entries:
        by_user[e["userId"]].append([e["mediaId"], STATUS_CODES.get(e.get("status"), "?"),
                                     e.get("score") or 0])
    return by_user


# ---------------------------------------------------------------------------
# ID máximo
# ---------------------------------------------------------------------------

def _window_has_users(client: AniListClient, lo: int, rng: random.Random, k: int = 100) -> bool:
    ids = rng.sample(range(lo, lo + PROBE_WINDOW), k)
    data = client.query(PROBE_QUERY, {"users": ids}, use_cache=False, allow_partial=True)
    return bool(((data or {}).get("Page") or {}).get("mediaList"))


def estimate_max_id(client: AniListClient, rng: random.Random, step: int = 1_000_000,
                    limit: int = 30_000_000) -> tuple[int, list[tuple[int, bool]]]:
    """Estima el ID de usuario más alto. Devuelve (ID máximo, tramos sondeados).

    El espacio de IDs de AniList tiene huecos grandes (por ejemplo, no hay
    cuentas entre ~1 y ~5 millones), así que no alcanza con subir hasta el
    primer tramo vacío. Se sondea un tramo cada `step` IDs hasta `limit`, se
    toma el más alto con usuarios y se busca el borde por bisección entre ese
    y el siguiente. Si el último sondeado tiene usuarios, se sigue duplicando.
    """
    grid = [(x, _window_has_users(client, x, rng)) for x in range(step, limit + 1, step)]
    occupied = [x for x, ok in grid if ok]
    if not occupied:
        # Todo vacío desde `step`: el máximo está más abajo
        lo = step
        while lo > PROBE_WINDOW and not _window_has_users(client, lo, rng):
            lo //= 2
        hi = lo * 2
    else:
        lo = occupied[-1]
        hi = lo + step
        while _window_has_users(client, hi, rng):
            grid.append((hi, True))
            lo, hi = hi, hi * 2
    while hi - lo > PROBE_WINDOW:
        mid = (lo + hi) // 2
        if _window_has_users(client, mid, rng):
            lo = mid
        else:
            hi = mid
    return hi + PROBE_WINDOW, grid


# ---------------------------------------------------------------------------
# Estado en disco
# ---------------------------------------------------------------------------

def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass   # una línea cortada por un Ctrl+C a mitad de escritura
    return rows


def _append(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()


def read_lists(state_dir: Path = STATE_DIR) -> list[dict]:
    """Listas guardadas, sin duplicados (si un lote se repitió tras un corte, queda la última)."""
    by_id = {}
    for r in _read_jsonl(state_dir / "listas.jsonl"):
        by_id[r["id"]] = r
    return list(by_id.values())


# ---------------------------------------------------------------------------
# Descarga
# ---------------------------------------------------------------------------

def run(client: AniListClient, media: list[int], hours: float, target: int, max_id: int,
        state_dir: Path = STATE_DIR, seed: int = U.SEED, batch_size: int = U.USER_BATCH,
        clock=time.monotonic) -> dict:
    """Consulta lotes de IDs al azar hasta llegar al objetivo de usuarios con
    entradas o al límite de horas. El lote se registra en lotes.jsonl recién
    al final, así que un lote cortado a la mitad se repite entero."""
    batches_path, lists_path = state_dir / "lotes.jsonl", state_dir / "listas.jsonl"
    queried = {i for b in _read_jsonl(batches_path) for i in b["ids"]}
    n_users = len(read_lists(state_dir))
    rng = random.Random(seed + len(queried))
    deadline = clock() + hours * 3600
    t0, start_users, last_print = clock(), n_users, n_users

    try:
        while n_users < target and clock() < deadline:
            ids = []
            while len(ids) < batch_size:
                i = rng.randint(1, max_id)
                if i not in queried and i not in ids:
                    ids.append(i)
            try:
                entries, cost = fetch_batch(client, ids, media)
            except AniListError as e:
                print(f"  lote fallido ({e}); se reintenta con otros IDs")
                continue
            by_user = group_by_user(entries)
            today = datetime.now(timezone.utc).date().isoformat()
            _append(lists_path, [{"id": u, "ok": True, "entradas": es, "probable_3": probable_point3(es),
                                  "fecha": today} for u, es in by_user.items()])
            _append(batches_path, [{"ids": ids, "pedidos": cost, "entradas": len(entries),
                                    "usuarios": len(by_user), "fecha": today}])
            queried.update(ids)
            n_users += len(by_user)
            if n_users - last_print >= 200:
                last_print = n_users
                elapsed = (clock() - t0) / 3600
                rate = (n_users - start_users) / elapsed if elapsed > 0 else 0
                print(f"  {n_users:,} usuarios con entradas ({rate:,.0f} por hora; "
                      f"{len(queried):,} IDs consultados)")
    except KeyboardInterrupt:
        print("\nCortado a mano. Lo bajado quedó guardado; volvé a correrlo para seguir.")
    return {"usuarios": n_users, "nuevos": n_users - start_users, "horas": (clock() - t0) / 3600,
            "pedidos": client.n_requests}


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

def summarize(state_dir: Path = STATE_DIR) -> dict:
    batches = _read_jsonl(state_dir / "lotes.jsonl")
    lists = read_lists(state_dir)
    n_ids = sum(len(b["ids"]) for b in batches)
    requests = sum(b["pedidos"] for b in batches)
    n_entries = sum(len(u["entradas"]) for u in lists)
    scored = sum(1 for u in lists if any(sc for _, _, sc in u["entradas"]))
    return {
        "ids_consultados": n_ids, "lotes": len(batches), "pedidos": requests,
        "usuarios": len(lists), "usuarios_con_puntajes": scored,
        "probable_3": sum(1 for u in lists if u.get("probable_3")),
        "entradas": n_entries,
        "usuarios_por_pedido": len(lists) / requests if requests else float("nan"),
        "dias": sorted({b.get("fecha") for b in batches if b.get("fecha")}),
    }


def _occupied_text() -> str:
    if not MAXID_PATH.exists():
        return "—"
    info = json.loads(MAXID_PATH.read_text())
    occ = info.get("tramos_con_usuarios")
    if not occ:
        return "—"
    return ", ".join(f"{x / 1e6:g} M" for x in occ)


def write_report(s: dict, max_id: int, rpm: int, path: Path = REPORT_PATH) -> str:
    def f(n):
        return f"{n:,}".replace(",", ".")
    per_hour = s["usuarios_por_pedido"] * rpm * 60 if s["pedidos"] else float("nan")
    lines = [
        "# Descarga de puntajes de usuarios (AniList)",
        "",
        f"Actualizado el {date.today().isoformat()} con `python -m src.ingest.anilist_usuarios`.",
        "",
        f"- ID máximo estimado: {f(max_id)} (tramos de 1 M con usuarios: {_occupied_text()})",
        f"- IDs consultados al azar: {f(s['ids_consultados'])}, en {f(s['lotes'])} lotes y {f(s['pedidos'])} pedidos",
        f"- Usuarios con alguna entrada de obras de pares: **{f(s['usuarios'])}** "
        f"({s['usuarios'] / s['ids_consultados']:.1%} de los IDs consultados)" if s["ids_consultados"] else
        "- Usuarios con alguna entrada de obras de pares: 0",
        f"- … con algún puntaje: {f(s['usuarios_con_puntajes'])}; probable escala de 3 puntos (se excluyen): {s['probable_3']}",
        f"- Entradas guardadas: {f(s['entradas'])}",
        f"- Rendimiento: {s['usuarios_por_pedido']:.2f} usuarios por pedido, unos **{f(int(per_hour)) if per_hour == per_hour else '—'} por hora** "
        f"al límite de {rpm} pedidos por minuto",
        f"- Días de descarga: {', '.join(s['dias']) if s['dias'] else '—'}",
        "",
        "Los usuarios se eligen al azar por ID entre todas las cuentas de AniList; "
        "de cada uno se guardan solo las entradas de las obras que forman pares (sin las pendientes).",
    ]
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


# ---------------------------------------------------------------------------

def pair_media(pairs: pd.DataFrame) -> list[int]:
    """Obras de los pares de la muestra principal y de las continuaciones programadas."""
    p = pairs[pairs.principal | pairs.programada]
    return sorted(set(int(i) for i in p.id_1) | set(int(i) for i in p.id_2))


def main(argv: list[str] | None = None) -> int:
    from src.config import AnimeRules as A
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--horas", type=float, default=8.0, help="cuánto tiempo correr como máximo")
    ap.add_argument("--objetivo", type=int, default=U.TARGET_USERS, help="usuarios con entradas a juntar en total")
    ap.add_argument("--id-maximo", type=int, default=None, help="usar este ID máximo en vez de estimarlo")
    ap.add_argument("--resumen", action="store_true", help="solo rehacer el reporte")
    args = ap.parse_args(argv)

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if args.resumen:
        max_id = json.loads(MAXID_PATH.read_text())["id_maximo"] if MAXID_PATH.exists() else 0
        print(write_report(summarize(), max_id, A.REQUESTS_PER_MINUTE))
        return 0
    if not PAIRS_PATH.exists():
        print("Falta anime_pares.parquet. Corré primero: python -m src.viability.anime")
        return 1
    media = pair_media(pd.read_parquet(PAIRS_PATH))

    client = AniListClient(cache_dir=None)
    if args.id_maximo:
        max_id = args.id_maximo
    elif MAXID_PATH.exists():
        max_id = json.loads(MAXID_PATH.read_text())["id_maximo"]
    else:
        print("Estimando el ID máximo de usuario (una sola vez, ~2 minutos)...")
        max_id, grid = estimate_max_id(client, random.Random(U.SEED))
        MAXID_PATH.write_text(json.dumps({"id_maximo": max_id, "fecha": date.today().isoformat(),
                                          "tramos_con_usuarios": [x for x, ok in grid if ok],
                                          "tramos_vacios": [x for x, ok in grid if not ok]}))
    print(f"ID máximo: {max_id:,}. {len(media):,} obras de pares. Objetivo: {args.objetivo:,} usuarios. "
          f"Corre hasta {args.horas:g} h; Ctrl+C para cortar y retomar después.")
    res = run(client, media, args.horas, args.objetivo, max_id)
    write_report(summarize(), max_id, A.REQUESTS_PER_MINUTE)
    print(f"Usuarios con entradas en total: {res['usuarios']:,} ({res['nuevos']:,} en esta corrida, "
          f"{res['horas']:.2f} h). Reporte: reports/{REPORT_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())