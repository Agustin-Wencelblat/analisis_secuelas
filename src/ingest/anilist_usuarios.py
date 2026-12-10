"""Descarga de listas de usuarios de AniList, muestreados al azar por ID.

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

1. Se estima el ID de usuario más alto (unos 40 pedidos, una sola vez).
2. Se consultan IDs al azar de a 50 por pedido (con alias de GraphQL): si la
   cuenta existe, cuántos anime tiene en la lista, su puntaje medio y su
   escala de puntaje.
3. Se baja la lista completa solo de las cuentas elegibles: al menos 10 anime,
   algún puntaje cargado y escala distinta de la de 3 puntos.
4. De cada lista se guardan solo las entradas de las obras que forman algún
   par (data/interim/anime_pares.parquet), más las estadísticas generales del
   usuario.

Todo se escribe línea por línea, así que se puede cortar con Ctrl+C y volver a
correr: retoma desde donde quedó, sin repetir usuarios.

Salidas (no versionadas, en data/raw/anilist/usuarios/):
    id_maximo.json      ID máximo estimado
    filtrados.jsonl     una línea por ID consultado
    listas.jsonl        una línea por usuario elegible (con sus entradas o el motivo del fallo)
Y el reporte reports/descarga_usuarios.md.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import DATA_INTERIM, DATA_RAW, REPORTS, UserRules as U
from src.ingest.anilist import AniListClient, AniListError, fetch_user_list

STATE_DIR = DATA_RAW / "anilist" / "usuarios"
MAXID_PATH = STATE_DIR / "id_maximo.json"
SCREENED_PATH = STATE_DIR / "filtrados.jsonl"
LISTS_PATH = STATE_DIR / "listas.jsonl"
REPORT_PATH = REPORTS / "descarga_usuarios.md"
PAIRS_PATH = DATA_INTERIM / "anime_pares.parquet"

PROBE_WINDOW = 5_000

STATUS_CODES = {"CURRENT": "C", "COMPLETED": "F", "DROPPED": "D", "PAUSED": "P",
                "PLANNING": "L", "REPEATING": "R"}


# ---------------------------------------------------------------------------
# Filtro de IDs
# ---------------------------------------------------------------------------

def screening_query(ids: list[int]) -> str:
    fields = ("id statistics { anime { count meanScore standardDeviation } } "
              "mediaListOptions { scoreFormat }")
    body = "\n".join(f"  u{i}: User(id: {i}) {{ {fields} }}" for i in ids)
    return "query {\n" + body + "\n}"


def screen(client: AniListClient, ids: list[int]) -> list[dict]:
    """Consulta un lote de IDs. Las cuentas que no existen vuelven como null."""
    data = client.query(screening_query(ids), use_cache=False, allow_partial=True)
    out = []
    for i in ids:
        u = data.get(f"u{i}")
        if not u:
            out.append({"id": i, "existe": False})
            continue
        st = ((u.get("statistics") or {}).get("anime") or {})
        out.append({
            "id": i, "existe": True,
            "anime": st.get("count") or 0,
            "media": st.get("meanScore") or 0,
            "de": st.get("standardDeviation") or 0,
            "formato": (u.get("mediaListOptions") or {}).get("scoreFormat"),
        })
    return out


def eligible(r: dict) -> bool:
    return (r.get("existe") and r.get("anime", 0) >= U.MIN_ANIME and r.get("media", 0) > 0
            and r.get("formato") != "POINT_3")


# ---------------------------------------------------------------------------
# ID máximo
# ---------------------------------------------------------------------------

def _window_has_users(client: AniListClient, lo: int, rng: random.Random, k: int = 100) -> bool:
    ids = rng.sample(range(lo, lo + PROBE_WINDOW), k)
    for j in range(0, k, U.SCREEN_BATCH):
        if any(r["existe"] for r in screen(client, ids[j:j + U.SCREEN_BATCH])):
            return True
    return False


def estimate_max_id(client: AniListClient, rng: random.Random, start: int = 1_000_000) -> int:
    """Busca el último tramo de 5.000 IDs donde todavía hay cuentas.

    Primero baja hasta encontrar un tramo con usuarios, después duplica hasta
    uno vacío, y busca el borde por bisección. Es aproximado: si se queda
    corto, solo quedan afuera las cuentas más nuevas.
    """
    lo = start
    while lo > PROBE_WINDOW and not _window_has_users(client, lo, rng):
        lo //= 2
    hi = lo * 2
    while _window_has_users(client, hi, rng):
        lo, hi = hi, hi * 2
    while hi - lo > PROBE_WINDOW:
        mid = (lo + hi) // 2
        if _window_has_users(client, mid, rng):
            lo = mid
        else:
            hi = mid
    return hi + PROBE_WINDOW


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


def compact_list(user: dict, keep: set[int]) -> list[list]:
    """Entradas de la lista que importan: [mediaId, estado, puntaje 0-100]."""
    return [[mid, STATUS_CODES.get(e.get("status"), "?"), e.get("score") or 0]
            for mid, e in user["entries"].items() if mid in keep]


# ---------------------------------------------------------------------------
# Descarga
# ---------------------------------------------------------------------------

def run(client: AniListClient, keep: set[int], hours: float, target: int, max_id: int,
        state_dir: Path = STATE_DIR, seed: int = U.SEED, clock=time.monotonic) -> dict:
    screened_path, lists_path = state_dir / "filtrados.jsonl", state_dir / "listas.jsonl"
    screened = {r["id"]: r for r in _read_jsonl(screened_path)}
    done = {r["id"] for r in _read_jsonl(lists_path)}
    n_ok = sum(1 for r in _read_jsonl(lists_path) if r.get("ok"))
    queue = [i for i, r in screened.items() if eligible(r) and i not in done]
    rng = random.Random(seed + len(screened))
    deadline = clock() + hours * 3600
    t0, start_ok, last_print = clock(), n_ok, n_ok

    try:
        while n_ok < target and clock() < deadline:
            if not queue:
                batch = []
                while len(batch) < U.SCREEN_BATCH:
                    i = rng.randint(1, max_id)
                    if i not in screened and i not in batch:
                        batch.append(i)
                rows = screen(client, batch)
                _append(screened_path, rows)
                for r in rows:
                    screened[r["id"]] = r
                queue += [r["id"] for r in rows if eligible(r)]
                continue
            uid = queue.pop(0)
            try:
                u = fetch_user_list(client, uid)
                row = {"id": uid, "ok": True, "formato": u["score_format"], "pedidos": u["requests"],
                       "n_entradas": len(u["entries"]), "entradas": compact_list(u, keep),
                       "fecha": datetime.now(timezone.utc).date().isoformat()}
                n_ok += 1
            except AniListError as e:
                row = {"id": uid, "ok": False, "error": f"{e.status}: {e.message}"[:200]}
            _append(lists_path, [row])
            if n_ok - last_print >= 100:
                last_print = n_ok
                elapsed = (clock() - t0) / 3600
                rate = (n_ok - start_ok) / elapsed if elapsed > 0 else 0
                print(f"  {n_ok:,} listas ({rate:,.0f} por hora, {client.n_requests:,} pedidos en esta corrida)")
    except KeyboardInterrupt:
        print("\nCortado a mano. Lo bajado quedó guardado; volvé a correrlo para seguir.")
    return {"listas_ok": n_ok, "nuevas": n_ok - start_ok, "horas": (clock() - t0) / 3600,
            "pedidos": client.n_requests}


# ---------------------------------------------------------------------------
# Reporte
# ---------------------------------------------------------------------------

def summarize(state_dir: Path = STATE_DIR) -> dict:
    screened = _read_jsonl(state_dir / "filtrados.jsonl")
    lists = _read_jsonl(state_dir / "listas.jsonl")
    n = len(screened)
    exist = sum(1 for r in screened if r.get("existe"))
    elig = sum(1 for r in screened if eligible(r))
    ok = [r for r in lists if r.get("ok")]
    failed = [r for r in lists if not r.get("ok")]
    fmts = pd.Series([r.get("formato") for r in ok]).value_counts().to_dict() if ok else {}
    return {
        "ids_consultados": n, "existen": exist, "elegibles": elig,
        "listas_ok": len(ok), "listas_fallidas": len(failed),
        "pedidos_por_lista": (sum(r.get("pedidos", 0) for r in ok) / len(ok)) if ok else float("nan"),
        "con_alguna_obra_de_pares": sum(1 for r in ok if r.get("entradas")),
        "formatos": fmts,
        "dias": sorted({r.get("fecha") for r in ok if r.get("fecha")}),
    }


def write_report(s: dict, max_id: int, path: Path = REPORT_PATH) -> str:
    def pct(a, b):
        return f"{a / b:.0%}" if b else "—"
    lines = [
        "# Descarga de listas de usuarios (AniList)",
        "",
        f"Actualizado el {date.today().isoformat()} con `python -m src.ingest.anilist_usuarios`.",
        "",
        f"- ID máximo estimado: {max_id:,}".replace(",", "."),
        f"- IDs consultados al azar: {s['ids_consultados']:,}".replace(",", "."),
        f"- Cuentas que existen: {s['existen']:,} ({pct(s['existen'], s['ids_consultados'])})".replace(",", "."),
        f"- Elegibles (≥ {U.MIN_ANIME} anime, con puntajes, escala distinta de 3 puntos): "
        f"{s['elegibles']:,} ({pct(s['elegibles'], s['existen'])} de las que existen)".replace(",", "."),
        f"- Listas bajadas: **{s['listas_ok']:,}**".replace(",", ".")
        + f" (fallidas, casi siempre privadas: {s['listas_fallidas']})",
        f"- Con al menos una obra de algún par: {s['con_alguna_obra_de_pares']:,}".replace(",", "."),
        f"- Pedidos por lista: {s['pedidos_por_lista']:.2f}",
        f"- Escalas de puntaje: " + ", ".join(f"{k} {v}" for k, v in s["formatos"].items()),
        f"- Días de descarga: {', '.join(s['dias']) if s['dias'] else '—'}",
        "",
        "El universo es el de las cuentas de AniList con al menos "
        f"{U.MIN_ANIME} anime y algún puntaje: los usuarios se eligen al azar por ID, "
        "no a partir de las listas de cada serie.",
    ]
    text = "\n".join(lines) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--horas", type=float, default=8.0, help="cuánto tiempo correr como máximo")
    ap.add_argument("--objetivo", type=int, default=U.TARGET_USERS, help="listas a bajar en total")
    ap.add_argument("--id-maximo", type=int, default=None, help="usar este ID máximo en vez de estimarlo")
    ap.add_argument("--resumen", action="store_true", help="solo rehacer el reporte")
    args = ap.parse_args(argv)

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if args.resumen:
        max_id = json.loads(MAXID_PATH.read_text())["id_maximo"] if MAXID_PATH.exists() else 0
        print(write_report(summarize(), max_id))
        return 0
    if not PAIRS_PATH.exists():
        print("Falta anime_pares.parquet. Corré primero: python -m src.viability.anime")
        return 1
    pairs = pd.read_parquet(PAIRS_PATH)
    keep = set(int(i) for i in pairs.id_1) | set(int(i) for i in pairs.id_2)

    client = AniListClient(cache_dir=None)   # las listas completas no se guardan crudas
    if args.id_maximo:
        max_id = args.id_maximo
    elif MAXID_PATH.exists():
        max_id = json.loads(MAXID_PATH.read_text())["id_maximo"]
    else:
        print("Estimando el ID máximo de usuario (una sola vez, ~2 minutos)...")
        max_id = estimate_max_id(client, random.Random(U.SEED))
        MAXID_PATH.write_text(json.dumps({"id_maximo": max_id,
                                          "fecha": date.today().isoformat()}))
    print(f"ID máximo: {max_id:,}. Objetivo: {args.objetivo:,} listas. "
          f"Corre hasta {args.horas:g} h; Ctrl+C para cortar y retomar después.")
    res = run(client, keep, args.horas, args.objetivo, max_id)
    write_report(summarize(), max_id)
    print(f"Listas bajadas en total: {res['listas_ok']:,} ({res['nuevas']:,} en esta corrida, "
          f"{res['horas']:.1f} h). Reporte: reports/{REPORT_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())