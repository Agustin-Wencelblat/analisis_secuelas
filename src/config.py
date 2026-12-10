"""Rutas y reglas de inclusión del proyecto.

Las reglas son las del README (sección "Reglas de inclusión"). Si cambiás un
umbral acá, cambialo también allá y anotalo en "Desvíos del plan".
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DATA_RAW = ROOT / "data" / "raw"
DATA_INTERIM = ROOT / "data" / "interim"
DATA_PROCESSED = ROOT / "data" / "processed"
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


class AnimeRules:
    MIN_POPULARITY = 1_000          # usuarios con la obra en su lista, en cada parte
    MIN_POPULARITY_SENS = 10_000    # umbral alternativo para sensibilidad
    YEAR_MIN = 2000                 # año de estreno de la parte 1
    YEAR_MAX = 2020
    SCHEDULED_MONTHS = 4            # si la parte 2 empieza antes: continuación programada
    MAIN_FORMATS = {"TV"}
    # Formatos que se atraviesan para llegar a la siguiente temporada TV
    BRIDGE_FORMATS = {"MOVIE", "OVA", "ONA", "SPECIAL", "TV_SHORT", "MUSIC"}
    MIN_PAIRS = 150
    VALIDATION_N = 30
    VALIDATION_MAX_ERROR = 0.10
    # Prueba de listas de usuarios
    REQUESTS_PER_MINUTE = 28        # el límite actual de AniList es 30; dejamos margen
    USERS_TEST_N = 50
    USERS_SOURCE_WORKS = 10         # obras (parte 1) de donde se muestrean usuarios
    NIGHT_HOURS = 8
    MIN_USERS_PER_SAGA = 100        # usuarios esperados con las dos partes puntuadas
    MIN_SAGAS_WITH_USERS = 20


class UserRules:
    """Descarga de listas de usuarios de AniList (Fase 1)."""
    SCREEN_BATCH = 50        # IDs que se consultan juntos en un pedido (con alias)
    MIN_ANIME = 10           # entradas mínimas en la lista para bajarla
    TARGET_USERS = 20_000    # usuarios con lista bajada al que se apunta
    SEED = 2026