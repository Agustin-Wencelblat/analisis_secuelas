"""Cliente de la API GraphQL de AniList y descarga del catálogo de anime.

Uso (desde la raíz del repo):
    python -m src.ingest.anilist                   # catálogo completo (unos 15-20 min la primera vez)
    python -m src.ingest.anilist --force           # vuelve a bajar todo, ignorando la caché
    python -m src.ingest.anilist --por-pagina 25   # si AniList se queja de la complejidad de la consulta

Salidas:
    data/cache/anilist/catalogo/pagina_XXXX.json   una respuesta por página (permite retomar)
    data/interim/anilist_media.parquet             una fila por anime
    data/interim/anilist_relaciones.parquet        una fila por relación (de -> a, tipo)
    data/raw/anilist/_descarga.json                fecha de la descarga

El límite de AniList es de 30 pedidos por minuto mientras la API esté
degradada (https://docs.anilist.co/guide/rate-limiting). El cliente espera
entre pedidos para no pasarse y, si igual recibe un 429, respeta Retry-After.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd

from src.config import DATA_INTERIM, DATA_RAW, ROOT, USER_AGENT, AnimeRules as A

API = "https://graphql.anilist.co"
CACHE_DIR = ROOT / "data" / "cache" / "anilist"
CATALOG_DIR = CACHE_DIR / "catalogo"
MEDIA_PATH = DATA_INTERIM / "anilist_media.parquet"
RELATIONS_PATH = DATA_INTERIM / "anilist_relaciones.parquet"
RAW_DIR = DATA_RAW / "anilist"


class AniListError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"AniList {status}: {message}")
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# Cliente
# ---------------------------------------------------------------------------

def _urllib_transport(payload: bytes) -> tuple[int, dict, str]:
    req = urllib.request.Request(API, data=payload, headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read().decode("utf-8", "replace")


class AniListClient:
    """Cliente con límite de pedidos, reintentos y caché opcional en disco.

    `transport`, `sleep` y `clock` se pueden reemplazar en los tests.
    """

    def __init__(self, rpm: int = A.REQUESTS_PER_MINUTE, cache_dir: Path | None = CACHE_DIR / "consultas",
                 transport: Callable[[bytes], tuple[int, dict, str]] = _urllib_transport,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, retries: int = 5):
        self.min_interval = 60.0 / rpm
        self.cache_dir = cache_dir
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self.retries = retries
        self._last = float("-inf")
        self.n_requests = 0      # pedidos reales a la API
        self.n_cached = 0        # respuestas servidas desde la caché

    def _cache_path(self, query: str, variables: dict) -> Path | None:
        if self.cache_dir is None:
            return None
        key = hashlib.sha1(json.dumps({"q": query, "v": variables}, sort_keys=True).encode()).hexdigest()
        return self.cache_dir / f"{key}.json"

    def query(self, query: str, variables: dict | None = None, use_cache: bool = True,
              cache_path: Path | None = None) -> dict:
        variables = variables or {}
        path = cache_path or self._cache_path(query, variables)
        if use_cache and path is not None and path.exists():
            self.n_cached += 1
            return json.loads(path.read_text(encoding="utf-8"))

        payload = json.dumps({"query": query, "variables": variables}).encode()
        for attempt in range(1, self.retries + 1):
            wait = self.min_interval - (self.clock() - self._last)
            if wait > 0:
                self.sleep(wait)
            self._last = self.clock()
            self.n_requests += 1
            status, headers, body = self.transport(payload)

            if status == 200:
                data = json.loads(body)
                if data.get("errors") and not data.get("data"):
                    err = data["errors"][0]
                    raise AniListError(err.get("status", 200), err.get("message", str(err)))
                result = data["data"]
                if path is not None:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(result), encoding="utf-8")
                return result
            if status == 429:
                wait = int(headers.get("Retry-After") or headers.get("retry-after") or 60) + 1
                print(f"    límite de AniList alcanzado; espero {wait} s")
                self.sleep(wait)
                continue
            if status in (500, 502, 503, 504) and attempt < self.retries:
                self.sleep(10 * attempt)
                continue
            try:
                err = json.loads(body)["errors"][0]
                raise AniListError(err.get("status", status), err.get("message", body[:200]))
            except (ValueError, KeyError, IndexError, TypeError):
                raise AniListError(status, body[:200])
        raise AniListError(429, "se agotaron los reintentos")


# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------

CATALOG_QUERY = """
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage }
    media(type: ANIME, sort: ID) {
      id idMal isAdult format status episodes duration source genres
      title { romaji english native }
      seasonYear
      startDate { year month day }
      endDate { year month day }
      averageScore meanScore popularity favourites
      studios(isMain: true) { nodes { id name } }
      relations { edges { relationType node { id type format } } }
    }
  }
}
"""


def download_catalog(client: AniListClient, per_page: int = 50, force: bool = False,
                     cache_dir: Path = CATALOG_DIR) -> list[dict]:
    """Baja todas las páginas del catálogo. Cada página se guarda en disco,
    así que si se corta se puede retomar corriendo de nuevo."""
    if force and cache_dir.exists():
        shutil.rmtree(cache_dir)
    media, page = [], 1
    t0 = time.monotonic()
    while True:
        path = cache_dir / f"pagina_{page:04d}_{per_page}.json"
        data = client.query(CATALOG_QUERY, {"page": page, "perPage": per_page}, cache_path=path)
        media += data["Page"]["media"]
        if page % 20 == 0:
            mins = (time.monotonic() - t0) / 60
            print(f"  página {page}: {len(media):,} anime ({mins:.1f} min)")
        if not data["Page"]["pageInfo"]["hasNextPage"]:
            break
        page += 1
    return media


def _date(d: dict | None) -> tuple:
    d = d or {}
    return d.get("year"), d.get("month"), d.get("day")


def catalog_to_frames(media: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, rels = [], []
    for m in media:
        sy, sm, sd = _date(m.get("startDate"))
        ey, em, ed = _date(m.get("endDate"))
        studios = (m.get("studios") or {}).get("nodes") or []
        title = m.get("title") or {}
        rows.append({
            "id": m["id"], "id_mal": m.get("idMal"), "adulto": bool(m.get("isAdult")),
            "formato": m.get("format"), "estado": m.get("status"),
            "episodios": m.get("episodes"), "duracion": m.get("duration"),
            "fuente": m.get("source"), "generos": ",".join(m.get("genres") or []),
            "titulo": title.get("romaji"), "titulo_en": title.get("english"),
            "titulo_nativo": title.get("native"),
            "anio": m.get("seasonYear") or sy,
            "inicio_anio": sy, "inicio_mes": sm, "inicio_dia": sd,
            "fin_anio": ey, "fin_mes": em, "fin_dia": ed,
            "nota": m.get("averageScore"), "nota_media": m.get("meanScore"),
            "popularidad": m.get("popularity"), "favoritos": m.get("favourites"),
            "estudio": "|".join(s["name"] for s in studios),
        })
        for e in ((m.get("relations") or {}).get("edges") or []):
            node = e.get("node") or {}
            if node.get("type") == "ANIME":
                rels.append({"de": m["id"], "a": node["id"], "tipo": e.get("relationType"),
                             "formato_a": node.get("format")})
    media_df = pd.DataFrame(rows)
    for c in ["id_mal", "episodios", "duracion", "anio", "inicio_anio", "inicio_mes", "inicio_dia",
              "fin_anio", "fin_mes", "fin_dia", "nota", "nota_media", "popularidad", "favoritos"]:
        media_df[c] = pd.to_numeric(media_df[c], errors="coerce").astype("Int64")
    rel_df = pd.DataFrame(rels, columns=["de", "a", "tipo", "formato_a"])
    return media_df, rel_df


# ---------------------------------------------------------------------------
# Usuarios
# ---------------------------------------------------------------------------

MEDIA_LIST_QUERY = """
query ($mediaId: Int, $page: Int) {
  Page(page: $page, perPage: 50) {
    mediaList(mediaId: $mediaId, type: ANIME) { userId status score(format: POINT_100) }
  }
}
"""

USER_LIST_QUERY = """
query ($userId: Int, $chunk: Int) {
  MediaListCollection(userId: $userId, type: ANIME, chunk: $chunk, perChunk: 500) {
    hasNextChunk
    user { id mediaListOptions { scoreFormat } }
    lists {
      isCustomList
      entries { mediaId status score(format: POINT_100) completedAt { year month day } updatedAt }
    }
  }
}
"""


def sample_raters(client: AniListClient, media_id: int, popularity: int, rng: random.Random,
                  max_pages: int = 3) -> list[int]:
    """IDs de usuarios que puntuaron una obra, tomados de páginas al azar de su lista."""
    n_pages = max(1, int(popularity) // 50)
    users = []
    for page in rng.sample(range(1, n_pages + 1), k=min(max_pages, n_pages)):
        data = client.query(MEDIA_LIST_QUERY, {"mediaId": int(media_id), "page": page})
        users += [e["userId"] for e in data["Page"]["mediaList"] if (e.get("score") or 0) > 0]
    return users


def fetch_user_list(client: AniListClient, user_id: int) -> dict:
    """Lista completa de un usuario. Devuelve formato de puntaje, entradas y pedidos usados."""
    entries, chunk, before = {}, 1, client.n_requests
    score_format = None
    while True:
        data = client.query(USER_LIST_QUERY, {"userId": int(user_id), "chunk": chunk})
        coll = data["MediaListCollection"]
        score_format = ((coll.get("user") or {}).get("mediaListOptions") or {}).get("scoreFormat")
        for lst in coll.get("lists") or []:
            if lst.get("isCustomList"):
                continue
            for e in lst.get("entries") or []:
                entries[e["mediaId"]] = {"status": e.get("status"), "score": e.get("score") or 0}
        if not coll.get("hasNextChunk"):
            break
        chunk += 1
    return {"user_id": int(user_id), "score_format": score_format, "entries": entries,
            "requests": client.n_requests - before}


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="ignorar la caché y bajar todo de nuevo")
    ap.add_argument("--por-pagina", type=int, default=50, help="anime por pedido (máx. 50)")
    args = ap.parse_args(argv)

    client = AniListClient()
    print(f"Bajando el catálogo de anime de AniList ({A.REQUESTS_PER_MINUTE} pedidos/min).")
    print("La primera vez tarda unos 15-20 minutos; si se corta, volvé a correrlo y retoma.")
    try:
        media = download_catalog(client, per_page=args.por_pagina, force=args.force)
    except AniListError as e:
        print(f"Falló: {e}")
        if "complex" in e.message.lower():
            print("Probá con menos anime por pedido: --por-pagina 25 (y --force).")
        return 1
    media_df, rel_df = catalog_to_frames(media)
    DATA_INTERIM.mkdir(parents=True, exist_ok=True)
    media_df.to_parquet(MEDIA_PATH, index=False)
    rel_df.to_parquet(RELATIONS_PATH, index=False)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / "_descarga.json").write_text(json.dumps({
        "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "anime": len(media_df), "relaciones": len(rel_df),
        "pedidos": client.n_requests, "desde_cache": client.n_cached}, indent=2))
    print(f"  {len(media_df):,} anime y {len(rel_df):,} relaciones "
          f"({client.n_requests} pedidos, {client.n_cached} desde la caché)")
    return 0


if __name__ == "__main__":
    sys.exit(main())