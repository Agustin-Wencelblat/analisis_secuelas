"""Codificación de reviews con un modelo de lenguaje local (fase 3).

Usa Ollama (https://ollama.com) en tu compu. Antes de correrlo:
    ollama pull qwen2.5:14b

Uso (desde la raíz del repo, con las reviews ya bajadas):
    python -m src.porque.codificar prueba            # 10 reviews: mide la velocidad y muestra un ejemplo
    python -m src.porque.codificar validacion        # arma la muestra para codificar a mano y la codifica con el modelo
    python -m src.porque.codificar kappa             # compara tu codificación con la del modelo
    python -m src.porque.codificar todo              # codifica todas las reviews de la muestra (horas; retoma si se corta)
    python -m src.porque.codificar todo --medio anime --limite 500

Opciones comunes: --modelo (por defecto qwen2.5:14b) y --url (por defecto http://localhost:11434).

Salidas:
    data/interim/codificacion/<modelo>_<version>.jsonl   una línea por review codificada (caché)
    data/interim/validacion_resenas.csv                  muestra para codificar a mano (no se sube)
    reports/validacion_resenas.md                        acuerdo entre tu codificación y la del modelo

El modelo no sabe si la obra es una secuela ni cómo se llama: ve solo el
texto de la review. El libro de códigos está en docs/prerregistro_fase3.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from src.config import DATA_INTERIM, DATA_PROCESSED, REPORTS, PorQueRules as R

CODIF_DIR = DATA_INTERIM / "codificacion"
VALIDACION_CSV = DATA_INTERIM / "validacion_resenas.csv"
VALIDACION_MD = REPORTS / "validacion_resenas.md"
VALIDACION_JSON = REPORTS / "validacion_resenas.json"

# Nombres internos (español) y los que ve el modelo (inglés)
DIMENSIONES = ["historia", "personajes", "novedad", "ritmo", "realizacion", "final"]
CAMPOS = DIMENSIONES + ["comparacion", "comercial", "general"]
A_INGLES = {"historia": "story", "personajes": "characters", "novedad": "novelty", "ritmo": "pacing",
            "realizacion": "craft", "final": "ending", "comparacion": "comparison",
            "comercial": "cash_grab", "general": "overall"}
COMPARACION = {"worse": "peor", "same": "igual", "better": "mejor", "none": "no"}

ESQUEMA = {
    "type": "object",
    "properties": {
        **{A_INGLES[d]: {"type": "integer", "enum": [-1, 0, 1]} for d in DIMENSIONES},
        "comparison": {"type": "string", "enum": list(COMPARACION)},
        "cash_grab": {"type": "boolean"},
        "overall": {"type": "integer", "enum": [-1, 0, 1]},
    },
    "required": [A_INGLES[c] for c in CAMPOS],
}

SISTEMA = """You are coding audience reviews for a research project. Read the review of {obra} and code what the reviewer says.

For each aspect answer -1 if the reviewer criticizes it, 1 if they praise it, and 0 if it is not mentioned or the opinion is mixed or neutral. Code only what the review says explicitly; do not infer.

Aspects:
- story: plot, script, writing, story development and coherence.
- characters: the characters, their development, and the acting or voice acting.
- novelty: originality, freshness and new ideas (praise) versus repetition, formula, cliches or "more of the same" (criticism).
- pacing: pace, length, filler, feeling rushed or dragging.
- craft: visuals, animation, special effects, cinematography, direction, music and production quality.
- ending: the ending, resolution or conclusion, including cliffhangers.

Other fields:
- comparison: if the reviewer compares this work with an earlier installment of the same franchise (a previous film or season), say whether they find this one "worse", "same" or "better"; otherwise "none". Comparisons with the source material (manga, novel, game) or with unrelated works do not count.
- cash_grab: true if the reviewer says the work exists mainly to make money, is unnecessary, or milks the franchise; otherwise false.
- overall: the reviewer's overall verdict: -1 negative, 0 mixed, 1 positive.

Answer with JSON only."""

OBRA = {"cine": "a film", "anime": "a season of an anime TV series"}


# ---------------------------------------------------------------------------
# Texto y respuestas
# ---------------------------------------------------------------------------

def recortar(texto: str, max_chars: int = R.MAX_CARACTERES) -> str:
    if len(texto) <= max_chars:
        return texto
    corte = texto.rfind(" ", 0, max_chars)
    return texto[: corte if corte > max_chars // 2 else max_chars] + " [...]"


def mensajes(texto: str, medio: str) -> list[dict]:
    return [{"role": "system", "content": SISTEMA.format(obra=OBRA[medio])},
            {"role": "user", "content": f"Review:\n<<<\n{recortar(texto)}\n>>>"}]


def normalizar(resp: dict) -> dict:
    """Respuesta del modelo (claves en inglés) -> códigos en español. Falla si algo no cumple el esquema."""
    out = {}
    for c in DIMENSIONES + ["general"]:
        v = resp[A_INGLES[c]]
        if isinstance(v, str):
            v = int(v.strip())
        if v not in (-1, 0, 1):
            raise ValueError(f"{c}={v!r}")
        out[c] = int(v)
    comp = str(resp["comparison"]).strip().lower()
    if comp not in COMPARACION:
        raise ValueError(f"comparison={comp!r}")
    out["comparacion"] = COMPARACION[comp]
    cg = resp["cash_grab"]
    if isinstance(cg, str):
        cg = cg.strip().lower() in ("true", "yes", "1")
    out["comercial"] = bool(cg)
    return out


# ---------------------------------------------------------------------------
# Cliente de Ollama
# ---------------------------------------------------------------------------

def _urllib_post(url: str, body: dict, timeout: int = 600) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Codificador:
    """Llama a Ollama con salida estructurada y guarda cada resultado en un .jsonl."""

    def __init__(self, modelo: str = R.MODELO, url: str = R.OLLAMA_URL, cache_dir: Path = CODIF_DIR,
                 post: Callable[[str, dict], dict] = _urllib_post, reintentos: int = 2):
        self.modelo, self.url, self.post, self.reintentos = modelo, url.rstrip("/"), post, reintentos
        nombre = re.sub(r"[^A-Za-z0-9._-]+", "-", modelo)
        self.cache = cache_dir / f"{nombre}_{R.VERSION_PROMPT}.jsonl"
        self.hechas = self._leer_cache()

    def _leer_cache(self) -> dict[str, dict]:
        hechas = {}
        if self.cache.exists():
            for linea in self.cache.read_text(encoding="utf-8").splitlines():
                if linea.strip():
                    r = json.loads(linea)
                    hechas[r["resena_id"]] = r
        return hechas

    def _guardar(self, fila: dict) -> None:
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        with self.cache.open("a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        self.hechas[fila["resena_id"]] = fila

    def codificar_una(self, resena_id: str, texto: str, medio: str) -> dict:
        if resena_id in self.hechas and "codigos" in self.hechas[resena_id]:
            return self.hechas[resena_id]
        body = {"model": self.modelo, "messages": mensajes(texto, medio), "format": ESQUEMA, "stream": False,
                "options": {"temperature": 0, "seed": 0, "num_ctx": 4096}}
        error = None
        t0 = time.time()
        for _ in range(self.reintentos + 1):
            try:
                resp = self.post(f"{self.url}/api/chat", body)
                codigos = normalizar(json.loads(resp["message"]["content"]))
                fila = {"resena_id": resena_id, "medio": medio, "codigos": codigos,
                        "segundos": round(time.time() - t0, 2)}
                self._guardar(fila)
                return fila
            except (ValueError, KeyError, TypeError) as e:     # respuesta que no cumple el esquema
                error = repr(e)
        fila = {"resena_id": resena_id, "medio": medio, "error": error}
        self._guardar(fila)
        return fila


def verificar_ollama(url: str, modelo: str, get: Callable[[str], dict] | None = None) -> str | None:
    """None si está todo bien; si no, un mensaje con qué hacer."""
    def _get(u):
        with urllib.request.urlopen(u, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    try:
        tags = (get or _get)(f"{url.rstrip('/')}/api/tags")
    except (urllib.error.URLError, OSError):
        return f"No pude conectarme a Ollama en {url}. Abrí Ollama (o corré `ollama serve`) y probá de nuevo."
    nombres = {m.get("name") for m in tags.get("models", [])} | {m.get("model") for m in tags.get("models", [])}
    if modelo not in nombres and f"{modelo}:latest" not in nombres:
        return f"Ollama no tiene el modelo {modelo}. Corré: ollama pull {modelo}"
    return None


# ---------------------------------------------------------------------------
# Qué se codifica
# ---------------------------------------------------------------------------

def etiquetas_cine(processed: Path = DATA_PROCESSED) -> dict[str, str]:
    """tconst -> 'secuela' u 'original' (una película que es secuela de otra cuenta como secuela)."""
    p = pd.read_parquet(processed / "cine_pares.parquet")
    p = p[p.grupo == "principal"]
    d = pd.read_parquet(processed / "cine_director.parquet")
    et = {t: "original" for t in set(p.tconst_1) | set(d.tconst_sig)}
    et.update({t: "secuela" for t in p.tconst_2})
    return et


def etiquetas_anime(processed: Path = DATA_PROCESSED) -> dict[int, str]:
    p = pd.read_parquet(processed / "anime_pares.parquet")
    p = p[p.grupo.isin(["principal", "programada"]) & ~(p.brecha_meses < 0)]
    et = {int(i): "original" for i in p.id_1}
    et.update({int(i): "secuela" for i in p.id_2})
    return et


def seleccion(medio: str, interim: Path = DATA_INTERIM) -> pd.DataFrame:
    """Reviews a codificar: las primeras N de cada obra en su orden al azar.

    Vienen ordenadas por `orden` y después por obra, así una corrida cortada a la
    mitad ya cubre muchas obras con varias reviews cada una."""
    if medio == "cine":
        df = pd.read_parquet(interim / "resenas_cine.parquet").rename(columns={"tconst": "obra"})
        n = R.RESENAS_CODIFICAR_CINE
    else:
        df = pd.read_parquet(interim / "resenas_anime.parquet").rename(columns={"id_media": "obra"})
        n = R.RESENAS_CODIFICAR_ANIME
    df = df[df.orden < n].copy()
    df["medio"] = medio
    return df.sort_values(["orden", "obra"]).reset_index(drop=True)[["medio", "obra", "resena_id", "orden", "texto"]]


def cargar_codigos(modelo: str = R.MODELO, cache_dir: Path = CODIF_DIR) -> pd.DataFrame:
    """Una fila por review codificada con éxito, con un campo por columna."""
    cod = Codificador(modelo=modelo, cache_dir=cache_dir, post=lambda *a: {})
    filas = [{"resena_id": k, "medio": v["medio"], **v["codigos"]} for k, v in cod.hechas.items() if "codigos" in v]
    return pd.DataFrame(filas, columns=["resena_id", "medio"] + CAMPOS)


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------

def muestra_validacion(sel: dict[str, pd.DataFrame], etiquetas: dict[str, dict], n_por_medio: int = R.VALIDACION_N_POR_MEDIO,
                       seed: int = R.SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    partes = []
    for medio in ["cine", "anime"]:
        df = sel[medio].copy()
        df["tipo"] = df.obra.map(etiquetas[medio])
        for tipo in ["original", "secuela"]:
            pool = df[df.tipo == tipo]
            k = min(n_por_medio // 2, len(pool))
            idx = rng.choice(len(pool), size=k, replace=False)
            partes.append(pool.iloc[np.sort(idx)])
    m = pd.concat(partes, ignore_index=True)
    m = m.iloc[rng.permutation(len(m))].reset_index(drop=True)      # que el orden no delate el tipo
    m["texto"] = m.texto.map(recortar)
    return m


def escribir_csv_validacion(m: pd.DataFrame, path: Path = VALIDACION_CSV) -> None:
    out = m[["resena_id", "medio", "texto"]].copy()
    for c in CAMPOS:
        out[c] = ""
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, sep=";", index=False, encoding="utf-8-sig")


def leer_csv_validacion(path: Path = VALIDACION_CSV) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            df = pd.read_csv(path, sep=None, engine="python", encoding=enc, dtype=str)
            break
        except UnicodeDecodeError:
            continue
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.fillna("")
    for c in DIMENSIONES + ["general"]:
        df[c] = pd.to_numeric(df[c].str.strip().str.replace("+", "", regex=False), errors="coerce")
    df["comparacion"] = df.comparacion.str.strip().str.lower().replace({"": np.nan})
    df["comercial"] = df.comercial.str.strip().str.lower().map(
        {"si": True, "sí": True, "s": True, "1": True, "true": True, "no": False, "n": False, "0": False, "false": False})
    return df


def kappa(a, b, categorias, ponderado: bool = False) -> float:
    """Kappa de Cohen; con `ponderado`, pesos lineales sobre el orden de `categorias`."""
    a, b = list(a), list(b)
    k = len(categorias)
    pos = {c: i for i, c in enumerate(categorias)}
    M = np.zeros((k, k))
    for x, y in zip(a, b):
        M[pos[x], pos[y]] += 1
    M /= M.sum()
    i, j = np.indices((k, k))
    W = np.abs(i - j) / (k - 1) if ponderado else (i != j).astype(float)
    esperado = np.outer(M.sum(1), M.sum(0))
    den = (W * esperado).sum()
    return float("nan") if den == 0 else float(1 - (W * M).sum() / den)


def acuerdo(manual: pd.DataFrame, modelo: pd.DataFrame) -> pd.DataFrame:
    m = manual.merge(modelo, on="resena_id", suffixes=("_m", "_llm"))
    filas = []
    for c in CAMPOS:
        if c in DIMENSIONES + ["general"]:
            cats, pond = [-1, 0, 1], True
        elif c == "comparacion":
            cats, pond = list(COMPARACION.values()), False
        else:
            cats, pond = [False, True], False
        ok = m[f"{c}_m"].notna() & m[f"{c}_llm"].notna()
        x = m.loc[ok, f"{c}_m"].map(lambda v: int(v) if pond else v)
        y = m.loc[ok, f"{c}_llm"].map(lambda v: int(v) if pond else v)
        filas.append({"campo": c, "n": int(ok.sum()), "acuerdo": float((x.to_numpy() == y.to_numpy()).mean()) if ok.any() else np.nan,
                      "kappa": kappa(x, y, cats, pond) if ok.any() else np.nan,
                      "ponderado": pond})
    t = pd.DataFrame(filas)
    t["usable"] = t.kappa >= R.KAPPA_MIN
    return t


def _num(x, nd=2) -> str:
    return "n/d" if x is None or np.isnan(x) else f"{x:.{nd}f}".replace(".", ",").replace("-", "−")


def reporte_validacion(t: pd.DataFrame, por_medio: dict[str, pd.DataFrame], corr_puntaje: dict | None,
                       modelo: str) -> str:
    def fila(r):
        return (f"| `{r.campo}` | {r.n} | {_num(100 * r.acuerdo, 0)} % | {_num(r.kappa)} | "
                f"{'sí' if r.usable else '**no**'} |")
    lineas = ["# Validación de la codificación de reviews", "",
              f"Modelo: `{modelo}`, prompt `{R.VERSION_PROMPT}`. Kappa de Cohen entre la codificación a mano (a ciegas) "
              f"y la del modelo; ponderado linealmente en los campos de −1 a +1. Un campo se usa si su kappa es al menos "
              f"{_num(R.KAPPA_MIN)} (prerregistrado). Un kappa n/d quiere decir que en la muestra casi no hay casos "
              f"distintos de 0 o de \"no\", así que el campo no se puede validar y no se usa.", "",
              "| Campo | Reviews | Acuerdo | Kappa | Se usa |", "| --- | ---: | ---: | ---: | --- |"]
    lineas += [fila(r) for r in t.itertuples()]
    for medio, tm in por_medio.items():
        lineas += ["", f"**Solo {medio}:** " + ", ".join(
            f"`{r.campo}` {_num(r.kappa)}" for r in tm.itertuples())]
    if corr_puntaje:
        lineas += ["", f"**Control externo (anime).** Correlación entre `general` y el puntaje que la review le pone a "
                       f"la obra: {_num(corr_puntaje['corr'])} ({corr_puntaje['n']} reviews codificadas)."]
    return "\n".join(lineas) + "\n"


# ---------------------------------------------------------------------------
# Línea de comandos
# ---------------------------------------------------------------------------

def _correr(cod: Codificador, df: pd.DataFrame, cada: int = 25) -> dict:
    pend = df[~df.resena_id.map(lambda r: r in cod.hechas)]
    print(f"{len(df)} reviews en la selección, {len(df) - len(pend)} ya codificadas, {len(pend)} pendientes.")
    t0, errores = time.time(), 0
    for i, r in enumerate(pend.itertuples(), 1):
        fila = cod.codificar_una(r.resena_id, r.texto, r.medio)
        errores += "error" in fila
        if i % cada == 0 or i == len(pend):
            seg = (time.time() - t0) / i
            print(f"  {i}/{len(pend)}  {seg:.1f} s por review, faltan ~{seg * (len(pend) - i) / 3600:.1f} h, "
                  f"{errores} errores", flush=True)
    return {"codificadas": len(pend) - errores, "errores": errores}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", nargs="?", default="todo", choices=["prueba", "validacion", "kappa", "todo"])
    ap.add_argument("--medio", choices=["cine", "anime", "ambos"], default="ambos")
    ap.add_argument("--limite", type=int, default=None)
    ap.add_argument("--n", type=int, default=10, help="reviews para la prueba")
    ap.add_argument("--modelo", default=R.MODELO)
    ap.add_argument("--url", default=R.OLLAMA_URL)
    args = ap.parse_args(argv)
    medios = ["cine", "anime"] if args.medio == "ambos" else [args.medio]

    if args.accion == "kappa":
        if not VALIDACION_CSV.exists():
            print("Primero corré: python -m src.porque.codificar validacion")
            return 1
        manual = leer_csv_validacion()
        faltan = manual[CAMPOS].isna().any(axis=1).sum()
        if faltan:
            print(f"Aviso: {faltan} filas tienen algún campo vacío o mal escrito; se ignoran en ese campo.")
        modelo = cargar_codigos(args.modelo)
        sin = set(manual.resena_id) - set(modelo.resena_id)
        if sin:
            print(f"El modelo todavía no codificó {len(sin)} reviews de la muestra: corré `validacion` de nuevo.")
            return 1
        t = acuerdo(manual, modelo)
        por_medio = {m: acuerdo(manual[manual.medio == m], modelo) for m in ["cine", "anime"]}
        corr = None
        if (DATA_INTERIM / "resenas_anime.parquet").exists():
            ra = pd.read_parquet(DATA_INTERIM / "resenas_anime.parquet")[["resena_id", "puntaje"]]
            x = modelo.merge(ra, on="resena_id").dropna(subset=["puntaje"])
            if len(x) >= 10:
                corr = {"corr": float(np.corrcoef(x.general, x.puntaje.astype(float))[0, 1]), "n": int(len(x))}
        md = reporte_validacion(t, por_medio, corr, args.modelo)
        VALIDACION_MD.parent.mkdir(parents=True, exist_ok=True)
        VALIDACION_MD.write_text(md, encoding="utf-8")
        VALIDACION_JSON.write_text(json.dumps({"modelo": args.modelo, "version": R.VERSION_PROMPT,
                                               "campos": t.to_dict("records"), "corr_puntaje": corr},
                                              indent=2, default=float), encoding="utf-8")
        print(md)
        return 0

    problema = verificar_ollama(args.url, args.modelo)
    if problema:
        print(problema)
        return 1
    cod = Codificador(modelo=args.modelo, url=args.url)
    sel = {m: seleccion(m) for m in ["cine", "anime"]
           if (DATA_INTERIM / f"resenas_{m}.parquet").exists()}
    if not sel:
        print("No encontré reviews: corré antes src.ingest.genome y src.ingest.anilist_resenas.")
        return 1

    if args.accion == "prueba":
        df = pd.concat([sel[m].head(args.n // len(sel) + 1) for m in sel]).head(args.n)
        res = _correr(Codificador(modelo=args.modelo, url=args.url, cache_dir=CODIF_DIR / "prueba"), df, cada=1)
        ej = df.iloc[0]
        print("\nEjemplo:", ej.texto[:300], "...")
        print(json.dumps(Codificador(modelo=args.modelo, cache_dir=CODIF_DIR / "prueba").hechas[ej.resena_id],
                         ensure_ascii=False, indent=1))
        total = sum(len(s) for s in sel.values())
        print(f"\nLa selección completa tiene {total} reviews.")
        return 0 if res["errores"] == 0 else 1

    if args.accion == "validacion":
        if not set(sel) == {"cine", "anime"}:
            print("La validación necesita reviews de los dos medios.")
            return 1
        if VALIDACION_CSV.exists():
            m = leer_csv_validacion()[["resena_id", "medio"]].merge(pd.concat(sel.values()), on=["resena_id", "medio"])
            print(f"Ya existe {VALIDACION_CSV}: no la piso (si querés rehacerla, borrala).")
        else:
            m = muestra_validacion(sel, {"cine": etiquetas_cine(), "anime": etiquetas_anime()})
            escribir_csv_validacion(m)
            print(f"Muestra para codificar a mano: {VALIDACION_CSV} ({len(m)} reviews).")
        _correr(cod, m, cada=10)
        print("\nCompletá las columnas del CSV a mano, sin mirar lo que dijo el modelo, y después corré:\n"
              "    python -m src.porque.codificar kappa")
        return 0

    df = pd.concat([sel[m] for m in medios if m in sel])
    df = df.sort_values(["orden", "medio", "obra"])
    if args.limite:
        df = df.head(args.limite)
    res = _correr(cod, df)
    print(f"Listo: {res['codificadas']} codificadas, {res['errores']} con error -> {cod.cache}")
    return 0


if __name__ == "__main__":
    sys.exit(main())