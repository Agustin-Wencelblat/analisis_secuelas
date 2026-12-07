"""Rutas y reglas de inclusión del proyecto.

Las reglas son las del README (sección "Reglas de inclusión"). Si cambiás un
umbral acá, cambialo también allá y anotalo en "Desvíos del plan".
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DATA_RAW = ROOT / "data" / "raw"
DATA_INTERIM = ROOT / "data" / "interim"
REPORTS = ROOT / "reports"

# Identificación ante las APIs públicas (Wikidata pide un User-Agent con contacto).
USER_AGENT = (
    "analisis-secuelas/0.1 "
    "(https://github.com/Agustin-Wencelblat; proyecto personal, no comercial)"
)


class CineRules:
    MIN_VOTES = 1_000           # votos mínimos en cada parte
    MIN_VOTES_SENS = 10_000     # umbral alternativo para sensibilidad
    YEAR_MIN = 1970             # año de estreno de la parte 1
    YEAR_MAX = 2020
    MAX_GAP = 10                # años entre partes en la muestra principal
    EXCLUDE_GENRES = {"Documentary"}
    MIN_PAIRS = 150             # criterio de viabilidad
    VALIDATION_N = 30           # pares a validar a mano
    VALIDATION_MAX_ERROR = 0.10