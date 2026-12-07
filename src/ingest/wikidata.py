"""Baja de Wikidata los vínculos "sigue a" / "seguido por" entre películas.

Uso (desde la raíz del repo):
    python -m src.ingest.wikidata              # consulta tipada (rápida)
    python -m src.ingest.wikidata --sin-tipo   # sin restringir el tipo (más cobertura, puede tardar)
    python -m src.ingest.wikidata --force      # vuelve a consultar aunque haya caché

Salida:
    data/raw/wikidata/secuelas_cine.csv   una fila por vínculo: a -> b (b sigue a a)
    data/raw/wikidata/_consulta.json      la consulta usada y la fecha

Cada vínculo sale de P156 (followed by) en la película a o de P155
(follows) en la película b. Solo se guardan vínculos donde las dos tienen
ID de IMDb (P345); el tipo de título (película o no) lo decide IMDb después.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from src.config import DATA_RAW, USER_AGENT

ENDPOINT = "https://query.wikidata.org/sparql"
RAW_DIR = DATA_RAW / "wikidata"
OUT = RAW_DIR / "secuelas_cine.csv"

# Clases de Wikidata para la película de partida. La de llegada no se tipa:
# alcanza con que tenga ID de IMDb.
FILM_CLASSES = {
    "Q11424": "film",
    "Q24869": "feature film",
    "Q202866": "animated film",
    "Q29168811": "animated feature film",
    "Q226730": "silent film",
}

_BODY = """
  ?a wdt:P345 ?aImdb .
  { ?a wdt:P156 ?b . } UNION { ?b wdt:P155 ?a . }
  ?b wdt:P345 ?bImdb .
  OPTIONAL { ?a wdt:P179 ?serie . }
  FILTER(STRSTARTS(?aImdb, "tt") && STRSTARTS(?bImdb, "tt"))
"""


def build_query(typed: bool = True) -> str:
    type_clause = ""
    if typed:
        values = " ".join(f"wd:{q}" for q in FILM_CLASSES)
        type_clause = f"  VALUES ?tipo {{ {values} }}\n  ?a wdt:P31 ?tipo .\n"
    return ("SELECT DISTINCT ?a ?aImdb ?b ?bImdb ?serie WHERE {\n"
            + type_clause + _BODY + "}")


def run_query(query: str, timeout: int = 300, retries: int = 4) -> str:
    """Corre la consulta y devuelve el CSV crudo. Reintenta ante 429/5xx."""
    data = urllib.parse.urlencode({"query": query}).encode()
    headers = {"Accept": "text/csv", "User-Agent": USER_AGENT,
               "Content-Type": "application/x-www-form-urlencoded"}
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(ENDPOINT, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries:
                body = e.read().decode("utf-8", "replace")[:500]
                raise RuntimeError(f"Wikidata respondió {e.code}: {body}") from e
            wait = int(e.headers.get("Retry-After", 0) or 0) or 15 * attempt
            print(f"  Wikidata respondió {e.code}; reintento en {wait} s ({attempt}/{retries})")
            time.sleep(wait)
    raise RuntimeError("no se pudo completar la consulta")


def parse(raw_csv: str) -> list[dict[str, str]]:
    """Normaliza el CSV de Wikidata: QIDs sin la URL y una fila por vínculo."""
    def qid(uri: str) -> str:
        return uri.rsplit("/", 1)[-1] if uri else ""

    rows, seen = [], set()
    for r in csv.DictReader(io.StringIO(raw_csv)):
        key = (r["aImdb"], r["bImdb"])
        if key in seen or r["aImdb"] == r["bImdb"]:
            continue
        seen.add(key)
        rows.append({"a_qid": qid(r["a"]), "a_imdb": r["aImdb"],
                     "b_qid": qid(r["b"]), "b_imdb": r["bImdb"],
                     "serie_qid": qid(r.get("serie", ""))})
    return rows


def save(rows: list[dict[str, str]], out: Path = OUT) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["a_qid", "a_imdb", "b_qid", "b_imdb", "serie_qid"])
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-tipo", action="store_true",
                    help="no restringir el tipo de la película de partida")
    ap.add_argument("--force", action="store_true", help="consultar aunque exista el CSV")
    args = ap.parse_args(argv)

    if OUT.exists() and not args.force:
        print(f"Ya existe {OUT.name}; no se consulta (usá --force para renovarlo).")
        return
    query = build_query(typed=not args.sin_tipo)
    print("Consultando Wikidata (puede tardar hasta un par de minutos)...")
    t0 = time.time()
    try:
        raw = run_query(query)
    except (RuntimeError, TimeoutError, urllib.error.URLError) as e:
        print(f"Falló la consulta: {e}")
        if args.sin_tipo:
            print("La consulta sin tipo es pesada. Probá sin --sin-tipo.")
        return 1
    rows = parse(raw)
    save(rows)
    (RAW_DIR / "_consulta.json").write_text(json.dumps({
        "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modo": "sin tipo" if args.sin_tipo else "tipada",
        "consulta": query}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  {len(rows):,} vínculos en {time.time() - t0:.0f} s -> {OUT.name}")


if __name__ == "__main__":
    sys.exit(main())