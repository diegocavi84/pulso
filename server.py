#!/usr/bin/env python3
"""Pulso — un lector de noticias ligero, sin dependencias externas.

El servidor recoge titulares de fuentes RSS de referencia, los normaliza
y los sirve en JSON para la interfaz web. También obtiene datos de mercado
de APIs gratuitas (CNBC, CoinGecko y ExchangeRate-API, con Yahoo Finance
como respaldo de los índices).

Uso:
    python3 server.py
    PORT=8080 python3 server.py
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import html
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

FEED_TTL = 10 * 60          # segundos
VIEW_TTL = 10 * 60
MARKET_TTL = 5 * 60
FEED_TIMEOUT = 14
MAX_WORKERS = 8

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 Pulso/1.0"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/rss+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.6",
}

MEDIA_NS = "http://search.yahoo.com/mrss/"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
DC_NS = "http://purl.org/dc/elements/1.1/"
DCTERMS_NS = "http://purl.org/dc/terms/"
ATOM_NS = "http://www.w3.org/2005/Atom"
RSS1_NS = "http://purl.org/rss/1.0/"

# Google News a veces devuelve el dominio del medio como nombre de la fuente.
# Este mapa lo traduce a una marca legible y, de paso, unifica variantes.
SOURCE_ALIASES = {
    "univision.com": "Univision",
    "cnnespanol.cnn.com": "CNN en Español",
    "telemundo.com": "Telemundo",
    "elpais.com.uy": "El País Uruguay",
    "rurales.elpais.com.uy": "Rurales | El País",
    "elobservador.com.uy": "El Observador",
    "montevideo.com.uy": "Montevideo Portal",
    "lostiempos.com": "Los Tiempos",
    "eldeber.com.bo": "El Deber",
    "opinion.com.bo": "Opinión",
    "abc.com.py": "ABC Color",
    "ultimahora.com": "Última Hora",
    "hoy.com.py": "Hoy",
    "nacion.com": "La Nación",
    "crhoy.com": "CR Hoy",
    "teletica.com": "Teletica",
    "prensa.com": "La Prensa",
    "laestrella.com.pa": "La Estrella de Panamá",
    "telemetro.com": "Telemetro",
    "eleconomista.com.mx": "El Economista",
    "cincodias.elpais.com": "Cinco Días",
    "expansion.mx": "Expansión",
    "bloomberglinea.com": "Bloomberg Línea",
}


# ---------------------------------------------------------------------------
# Fuentes
# ---------------------------------------------------------------------------

def feed(name: str, url: str, home: str = "", google: bool = False) -> dict:
    return {"name": name, "url": url, "home": home or url, "google": google}


def google_news(gl: str, query: str, days: int = 3) -> dict:
    params = {
        "q": f"{query} when:{days}d",
        "hl": "es-419",
        "gl": gl,
        "ceid": f"{gl}:es-419",
    }
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)
    return feed("Google News", url, "https://news.google.com/", google=True)


SECTIONS = {
    "internacional": {
        "title": "Internacional",
        "kicker": "Mundo",
        "limit": 7,
        "feeds": [
            feed("BBC Mundo", "https://feeds.bbci.co.uk/mundo/rss.xml", "https://www.bbc.com/mundo"),
            feed(
                "El País",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada",
                "https://elpais.com/internacional/",
            ),
            feed("France 24", "https://www.france24.com/es/rss", "https://www.france24.com/es/"),
        ],
    },
    "politica": {
        "title": "Política",
        "kicker": "Poder",
        "limit": 7,
        "feeds": [
            feed(
                "La Nación",
                "https://www.lanacion.com.ar/arc/outboundfeeds/rss/category/politica/?outputType=xml",
                "https://www.lanacion.com.ar/politica/",
            ),
            feed("Clarín", "https://www.clarin.com/rss/politica/", "https://www.clarin.com/politica/"),
            feed("El Tiempo", "https://www.eltiempo.com/rss/politica.xml", "https://www.eltiempo.com/politica/"),
            feed(
                "El País",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
                "https://elpais.com/espana/",
            ),
        ],
    },
    "deportes": {
        "title": "Deportes",
        "kicker": "Cancha",
        "limit": 7,
        "feeds": [
            feed(
                "El País",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/deportes/portada",
                "https://elpais.com/deportes/",
            ),
            feed("France 24", "https://www.france24.com/es/deportes/rss", "https://www.france24.com/es/deportes/"),
            feed(
                "La Nación",
                "https://www.lanacion.com.ar/arc/outboundfeeds/rss/category/deportes/?outputType=xml",
                "https://www.lanacion.com.ar/deportes/",
            ),
            feed("Clarín", "https://www.clarin.com/rss/deportes/", "https://www.clarin.com/deportes/"),
            feed("Olé", "https://www.ole.com.ar/rss/ultimas-noticias/", "https://www.ole.com.ar/"),
        ],
    },
    "economia": {
        "title": "Economía",
        "kicker": "Negocios",
        "limit": 7,
        "feeds": [
            feed(
                "El País",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/economia/portada",
                "https://elpais.com/economia/",
            ),
            feed("France 24", "https://www.france24.com/es/economia/rss", "https://www.france24.com/es/economia/"),
            feed("Expansión", "https://e00-expansion.uecdn.es/rss/economia.xml", "https://www.expansion.com/economia/"),
            feed(
                "Cinco Días",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/section/economia/portada",
                "https://cincodias.elpais.com/",
            ),
        ],
    },
    "finanzas": {
        "title": "Finanzas",
        "kicker": "Mercados",
        "limit": 7,
        "feeds": [
            feed("Investing.com", "https://es.investing.com/rss/news_25.rss", "https://es.investing.com/news/"),
            feed("Investing.com", "https://es.investing.com/rss/news_14.rss", "https://es.investing.com/news/"),
            feed("Investing.com", "https://es.investing.com/rss/news_285.rss", "https://es.investing.com/news/"),
            feed("Expansión", "https://e00-expansion.uecdn.es/rss/mercados.xml", "https://www.expansion.com/mercados/"),
            google_news(
                "MX",
                "site:eleconomista.com.mx OR site:cincodias.elpais.com OR site:expansion.mx OR site:bloomberglinea.com",
                3,
            ),
        ],
    },
}

COUNTRIES = {
    "mx": {
        "name": "México",
        "flag": "🇲🇽",
        "limit": 10,
        "feeds": [
            feed("El Universal", "https://www.eluniversal.com.mx/arc/outboundfeeds/rss/", "https://www.eluniversal.com.mx/"),
        ],
    },
    "ar": {
        "name": "Argentina",
        "flag": "🇦🇷",
        "limit": 10,
        "feeds": [
            feed("Clarín", "https://www.clarin.com/rss/lo-ultimo/", "https://www.clarin.com/"),
            feed("La Nación", "https://www.lanacion.com.ar/arc/outboundfeeds/rss/?outputType=xml", "https://www.lanacion.com.ar/"),
        ],
    },
    "co": {
        "name": "Colombia",
        "flag": "🇨🇴",
        "limit": 10,
        "feeds": [
            feed("El Tiempo", "https://www.eltiempo.com/rss/colombia.xml", "https://www.eltiempo.com/"),
        ],
    },
    "cl": {
        "name": "Chile",
        "flag": "🇨🇱",
        "limit": 10,
        "feeds": [
            feed("La Tercera", "https://www.latercera.com/rss/", "https://www.latercera.com/"),
        ],
    },
    "es": {
        "name": "España",
        "flag": "🇪🇸",
        "limit": 10,
        "feeds": [
            feed(
                "El País",
                "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/espana/portada",
                "https://elpais.com/espana/",
            ),
        ],
    },
    "us": {
        "name": "Estados Unidos",
        "flag": "🇺🇸",
        "limit": 10,
        "feeds": [
            google_news(
                "US",
                "site:univision.com OR site:cnnespanol.cnn.com OR site:telemundo.com",
                3,
            ),
        ],
    },
    "pe": {
        "name": "Perú",
        "flag": "🇵🇪",
        "limit": 10,
        "feeds": [
            feed("El Comercio", "https://elcomercio.pe/arcio/rss/", "https://elcomercio.pe/"),
        ],
    },
    "ve": {
        "name": "Venezuela",
        "flag": "🇻🇪",
        "limit": 10,
        "feeds": [
            feed("TalCual", "https://talcualdigital.com/feed/", "https://talcualdigital.com/"),
        ],
    },
    "ec": {
        "name": "Ecuador",
        "flag": "🇪🇨",
        "limit": 10,
        "feeds": [
            feed("El Universo", "https://www.eluniverso.com/arc/outboundfeeds/rss/?outputType=xml", "https://www.eluniverso.com/"),
            feed("El Comercio", "https://www.elcomercio.com/feed/", "https://www.elcomercio.com/"),
        ],
    },
    "uy": {
        "name": "Uruguay",
        "flag": "🇺🇾",
        "limit": 10,
        "feeds": [
            google_news(
                "UY",
                "site:elpais.com.uy OR site:elobservador.com.uy OR site:montevideo.com.uy",
                3,
            ),
        ],
    },
    "bo": {
        "name": "Bolivia",
        "flag": "🇧🇴",
        "limit": 10,
        "feeds": [
            google_news(
                "BO",
                "site:lostiempos.com OR site:eldeber.com.bo OR site:opinion.com.bo",
                3,
            ),
        ],
    },
    "py": {
        "name": "Paraguay",
        "flag": "🇵🇾",
        "limit": 10,
        "feeds": [
            google_news(
                "PY",
                "site:abc.com.py OR site:ultimahora.com OR site:hoy.com.py",
                3,
            ),
        ],
    },
    "cr": {
        "name": "Costa Rica",
        "flag": "🇨🇷",
        "limit": 10,
        "feeds": [
            google_news(
                "CR",
                "site:nacion.com OR site:crhoy.com OR site:teletica.com",
                3,
            ),
        ],
    },
    "pa": {
        "name": "Panamá",
        "flag": "🇵🇦",
        "limit": 10,
        "feeds": [
            google_news(
                "PA",
                "site:prensa.com OR site:laestrella.com.pa OR site:telemetro.com",
                3,
            ),
        ],
    },
    "do": {
        "name": "Rep. Dominicana",
        "flag": "🇩🇴",
        "limit": 10,
        "feeds": [
            feed("Diario Libre", "https://www.diariolibre.com/rss/portada.xml", "https://www.diariolibre.com/"),
        ],
    },
    "gt": {
        "name": "Guatemala",
        "flag": "🇬🇹",
        "limit": 10,
        "feeds": [
            feed("Prensa Libre", "https://www.prensalibre.com/feed/", "https://www.prensalibre.com/"),
        ],
    },
}

INDEXES = [
    ("S&P 500", ".SPX"),
    ("Nasdaq", ".IXIC"),
    ("IBEX 35", ".IBEX"),
]

CRYPTOS = [
    ("Bitcoin", "bitcoin"),
    ("Ethereum", "ethereum"),
]

FX_PAIRS = [
    ("EUR/USD", "EUR", 4),
    ("USD/MXN", "MXN", 2),
    ("USD/COP", "COP", 2),
    ("USD/CLP", "CLP", 2),
    ("USD/ARS", "ARS", 2),
    ("USD/BRL", "BRL", 2),
]

# Yahoo se usa solo como respaldo cuando CNBC no devuelve un índice.
YAHOO_SYMBOLS = {
    ".SPX": "^GSPC",
    ".IXIC": "^IXIC",
    ".IBEX": "^IBEX",
}


# ---------------------------------------------------------------------------
# Caché
# ---------------------------------------------------------------------------

_cache_lock = threading.Lock()
_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}
_feed_cache: dict[str, tuple[float, list]] = {}
_view_cache: dict[str, tuple[float, dict]] = {}
_market_cache: dict[str, tuple[float, dict]] = {}


def _lock_for(store_name: str, key: str) -> threading.Lock:
    name = f"{store_name}:{key}"
    with _locks_guard:
        lock = _locks.get(name)
        if lock is None:
            lock = threading.Lock()
            _locks[name] = lock
        return lock


def _cached(store: dict, store_name: str, key: str, ttl: int, bypass: bool, builder):
    now = time.time()
    if not bypass:
        with _cache_lock:
            entry = store.get(key)
            if entry and now - entry[0] < ttl:
                return entry[1]

    lock = _lock_for(store_name, key)
    with lock:
        now = time.time()
        if not bypass:
            with _cache_lock:
                entry = store.get(key)
                if entry and now - entry[0] < ttl:
                    return entry[1]
        value = builder()
        with _cache_lock:
            store[key] = (time.time(), value)
        return value


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return iso(now_utc())


def fetch_bytes(url: str, timeout: int = FEED_TIMEOUT) -> bytes:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return response.read()


def fetch_json(url: str, timeout: int = FEED_TIMEOUT):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return json.loads(response.read().decode("utf-8", "replace"))


def strip_html(value: str) -> str:
    if not value:
        return ""
    value = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    value = html.unescape(value)
    value = value.replace("\xa0", " ")
    return re.sub(r"\s+", " ", value).strip()


def normalize_source(value: str, source_url: str = "") -> str:
    """Limpia el nombre de una fuente de Google News.

    Prioriza el dominio de ``source_url`` para reconocer variantes como
    ``abc.com.py`` o ``www.abc.com.py`` y devolver una marca legible.
    """
    source = strip_html(value or "").strip()
    source = re.sub(r"^www\.", "", source, flags=re.IGNORECASE).strip()

    host = urllib.parse.urlparse(source_url).netloc.casefold()
    host = re.sub(r"^www\.", "", host).strip(".")

    for key in (host, source.casefold().strip(" .")):
        alias = SOURCE_ALIASES.get(key)
        if alias:
            return alias
    return source


def clean_title(value: str) -> str:
    return strip_html(value).strip(" \t\r\n-–—|·")


def normalize_key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-z0-9]+", "", value.casefold())
    return value[:100]


def parse_date(value: str) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError, OverflowError):
        pass

    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def safe_url(value: str, base: str = "") -> str:
    if not value:
        return ""
    value = html.unescape(value.strip())
    if base:
        value = urllib.parse.urljoin(base, value)
    if value.startswith("//"):
        value = "https:" + value
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https"):
        return ""
    return value


def item_text(item: ET.Element, path: str) -> str:
    node = item.find(path)
    if node is None:
        return ""
    return "".join(node.itertext()).strip()


def first_text(item: ET.Element, paths: tuple[str, ...]) -> str:
    for path in paths:
        value = item_text(item, path)
        if value:
            return value
    return ""


def extract_image(item: ET.Element, link: str, raw_html: str) -> str:
    candidates: list[tuple[int, str]] = []

    for path in (f"{{{MEDIA_NS}}}content", f"{{{MEDIA_NS}}}thumbnail"):
        for node in item.findall(path):
            medium = (node.get("medium") or "").lower()
            mime = (node.get("type") or "").lower()
            if medium and medium != "image":
                continue
            if mime and not mime.startswith("image"):
                continue
            url = node.get("url") or ""
            if not safe_url(url):
                continue
            width = 0
            try:
                width = int(node.get("width") or 0)
            except ValueError:
                pass
            candidates.append((width, url))

    enclosure = item.find("enclosure")
    if enclosure is not None:
        mime = (enclosure.get("type") or "").lower()
        url = enclosure.get("url") or ""
        if (not mime or mime.startswith("image")) and safe_url(url):
            candidates.append((0, url))

    if candidates:
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        image = safe_url(candidates[0][1], link)
        if image:
            if "ichef.bbci.co.uk" in image:
                image = image.replace("/ws/240/", "/ws/800/")
            return image

    if raw_html:
        for pattern in (
            r'<img[^>]+src=["\']([^"\']+)["\']',
            r'<img[^>]+data-src=["\']([^"\']+)["\']',
        ):
            match = re.search(pattern, raw_html, re.IGNORECASE)
            if match:
                image = safe_url(match.group(1), link)
                if image:
                    return image
    return ""


def clean_summary(raw: str, title: str, source: str) -> str:
    text = strip_html(raw)
    if not text:
        return ""

    title_cf = title.casefold().strip()
    text_cf = text.casefold().strip()
    if title_cf and text_cf.startswith(title_cf):
        text = text[len(title):].strip(" -–—:;,.")
    if source and text.casefold().strip() == source.casefold().strip():
        return ""
    if source and text.casefold().startswith(source.casefold()):
        text = text[len(source):].strip(" -–—:;,.")
    text = re.sub(r"\s*The post .*? appeared first on .*?\.?\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*(Leer más|Read more|Sigue leyendo)\s*\.?$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()

    if not text or text.casefold() == title.casefold() or len(text) < 24:
        return ""
    if len(text) > 280:
        cut = text[:280].rsplit(" ", 1)[0].rstrip(",.;:¡!¿?")
        text = cut + "…"
    return text


# ---------------------------------------------------------------------------
# Parser de feeds
# ---------------------------------------------------------------------------

def parse_feed(raw: bytes, feed_cfg: dict) -> list[dict]:
    root = ET.fromstring(raw)
    items = root.findall(".//item")
    if not items:
        items = root.findall(f".//{{{RSS1_NS}}}item")
    if not items:
        items = root.findall(f".//{{{ATOM_NS}}}entry")

    parsed: list[dict] = []
    for item in items:
        title = clean_title(item_text(item, "title"))
        if not title:
            title = clean_title(item_text(item, f"{{{ATOM_NS}}}title"))
        if not title:
            continue

        if feed_cfg.get("google"):
            source_el = item.find("source")
            source = strip_html("".join(source_el.itertext())) if source_el is not None else ""
            source_url = safe_url(source_el.get("url", ""), feed_cfg["home"]) if source_el is not None else feed_cfg["home"]
            source = normalize_source(source, source_url) or feed_cfg["name"]
        else:
            source = feed_cfg["name"]
            source_url = feed_cfg["home"]

        if feed_cfg.get("google") and " - " in title:
            title = title.rsplit(" - ", 1)[0].strip()
        if not title:
            continue

        link = item_text(item, "link")
        if not link:
            link = item_text(item, f"{{{ATOM_NS}}}link")
        if not link:
            link_el = item.find(f"{{{ATOM_NS}}}link")
            if link_el is not None:
                link = link_el.get("href", "")
        link = safe_url(link, feed_cfg["home"])

        raw_summary = first_text(
            item,
            (
                "description",
                f"{{{DCTERMS_NS}}}alternative",
                f"{{{CONTENT_NS}}}encoded",
                f"{{{ATOM_NS}}}summary",
                f"{{{ATOM_NS}}}content",
                f"{{{MEDIA_NS}}}description",
            ),
        )
        summary = clean_summary(raw_summary, title, source)

        image = extract_image(item, link, raw_summary)

        published = parse_date(
            first_text(
                item,
                (
                    "pubDate",
                    f"{{{DC_NS}}}date",
                    f"{{{ATOM_NS}}}published",
                    f"{{{ATOM_NS}}}updated",
                    "date",
                ),
            )
        )
        if published is None:
            published = now_utc()
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)

        article = {
            "id": hashlib.sha1((link or title).encode("utf-8", "ignore")).hexdigest()[:14],
            "title": title,
            "summary": summary,
            "link": link,
            "image": image,
            "source": source,
            "sourceUrl": source_url,
            "published": iso(published),
            "_ts": published.timestamp(),
        }
        parsed.append(article)

    return parsed


def load_feed(feed_cfg: dict, bypass: bool = False) -> list[dict]:
    key = feed_cfg["url"]

    def build() -> list[dict]:
        raw = fetch_bytes(key)
        articles = parse_feed(raw, feed_cfg)
        if not articles:
            raise ValueError("feed sin artículos")
        return articles

    try:
        return _cached(_feed_cache, "feed", key, FEED_TTL, bypass, build)
    except Exception as exc:  # una fuente caída no debe tumbar la sección
        print(f"[feed] {feed_cfg['name']}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return []


def choose_articles(articles: list[dict], limit: int, per_source: int = 2) -> list[dict]:
    """Ordena por fecha y reparte el espacio entre fuentes.

    La primera pasada limita los artículos por medio para que una sola
    fuente no monopolice la sección. Si aun así falta material, se relaja
    el límite en pasadas sucesivas.
    """
    articles = sorted(articles, key=lambda item: item.get("_ts", 0), reverse=True)
    selected: list[dict] = []
    seen_titles: set[str] = set()
    seen_links: set[str] = set()
    source_counts: dict[str, int] = {}

    for cap in (per_source, per_source * 2, None):
        for article in articles:
            if len(selected) >= limit:
                break
            title_key = normalize_key(article.get("title", ""))
            if not title_key or title_key in seen_titles:
                continue
            link = article.get("link", "")
            if link and link in seen_links:
                continue
            source = article.get("source", "")
            if cap is not None and source_counts.get(source, 0) >= cap:
                continue

            seen_titles.add(title_key)
            if link:
                seen_links.add(link)
            source_counts[source] = source_counts.get(source, 0) + 1

            clean = {key: value for key, value in article.items() if key != "_ts"}
            selected.append(clean)
        if len(selected) >= limit:
            break

    return selected


def collect_articles(feeds: list[dict], limit: int, bypass: bool = False,
                     section: str | None = None, country: str | None = None,
                     per_source: int = 2) -> list[dict]:
    if not feeds:
        return []

    articles: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(feeds))) as pool:
        futures = [pool.submit(load_feed, feed_cfg, bypass) for feed_cfg in feeds]
        for future in concurrent.futures.as_completed(futures):
            try:
                articles.extend(future.result())
            except Exception as exc:
                print(f"[collect] {exc}", file=sys.stderr)

    if section:
        for article in articles:
            article["section"] = section
    if country:
        for article in articles:
            article["country"] = country

    return choose_articles(articles, limit, per_source=per_source)


# ---------------------------------------------------------------------------
# Vistas
# ---------------------------------------------------------------------------

def build_section(slug: str, bypass: bool = False) -> dict:
    config = SECTIONS[slug]

    def builder() -> dict:
        articles = collect_articles(config["feeds"], config["limit"], bypass=bypass, section=slug)
        return {
            "section": slug,
            "title": config["title"],
            "kicker": config["kicker"],
            "articles": articles,
            "sources": sorted({article["source"] for article in articles}),
            "generatedAt": now_iso(),
        }

    return _cached(_view_cache, "section", slug, VIEW_TTL, bypass, builder)


def build_country(code: str, bypass: bool = False) -> dict:
    config = COUNTRIES[code]

    def builder() -> dict:
        articles = collect_articles(config["feeds"], config["limit"], bypass=bypass, country=code)
        return {
            "country": code,
            "name": config["name"],
            "flag": config["flag"],
            "articles": articles,
            "sources": sorted({article["source"] for article in articles}),
            "generatedAt": now_iso(),
        }

    return _cached(_view_cache, "country", code, VIEW_TTL, bypass, builder)


# ---------------------------------------------------------------------------
# Mercados
# ---------------------------------------------------------------------------

def parse_quote_number(value: str) -> float | None:
    if not value:
        return None
    cleaned = str(value).replace(",", "").replace("%", "").replace("+", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def yahoo_index_quote(symbol: str) -> dict:
    """Cotización de respaldo vía Yahoo Finance para un índice concreto."""
    yahoo_symbol = YAHOO_SYMBOLS.get(symbol, symbol)
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(yahoo_symbol)
        + "?interval=1d&range=1d"
    )
    data = fetch_json(url, timeout=12)
    meta = ((data.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
    price = meta.get("regularMarketPrice")
    previous = meta.get("previousClose") or meta.get("chartPreviousClose")
    if price is None:
        raise ValueError("Yahoo no devolvió precio")
    change = ((price - previous) / previous * 100) if previous else None
    return {
        "symbol": symbol,
        "last": f"{float(price):.2f}",
        "change_pct": f"{change:+.2f}%" if change is not None else "",
    }


def index_quotes() -> dict:
    symbols = "|".join(symbol for _, symbol in INDEXES)
    params = {
        "symbols": symbols,
        "requestMethod": "itv",
        "noform": "1",
        "partnerId": "2",
        "fund": "1",
        "exthrs": "1",
        "output": "json",
        "events": "1",
    }
    url = "https://quote.cnbc.com/quote-html-webservice/quote.htm?" + urllib.parse.urlencode(params)
    quotes: dict = {}
    try:
        data = fetch_json(url, timeout=12)
        rows = (data.get("ITVQuoteResult") or {}).get("ITVQuote") or []
        quotes = {row.get("symbol"): row for row in rows if row.get("symbol")}
    except Exception as exc:
        print(f"[markets] lote de índices: {exc}", file=sys.stderr)

    # Si el lote devuelve menos símbolos de los pedidos, se reintenta uno a uno.
    for _, symbol in INDEXES:
        if quotes.get(symbol, {}).get("last"):
            continue
        try:
            single = {
                "symbols": symbol,
                "requestMethod": "itv",
                "noform": "1",
                "partnerId": "2",
                "fund": "1",
                "exthrs": "1",
                "output": "json",
                "events": "1",
            }
            single_url = "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?" + urllib.parse.urlencode(single)
            payload = fetch_json(single_url, timeout=10)
            row = ((payload.get("FormattedQuoteResult") or {}).get("FormattedQuote") or [{}])[0]
            if row.get("symbol") and row.get("last"):
                quotes[symbol] = row
        except Exception as exc:
            print(f"[markets] CNBC {symbol}: {exc}", file=sys.stderr)

        if not quotes.get(symbol, {}).get("last"):
            try:
                quotes[symbol] = yahoo_index_quote(symbol)
            except Exception as exc:
                print(f"[markets] Yahoo {symbol}: {exc}", file=sys.stderr)

    return quotes


def crypto_quotes() -> dict:
    url = (
        "https://api.coingecko.com/api/v3/simple/price"
        "?ids=bitcoin,ethereum&vs_currencies=usd&include_24hr_change=true"
    )
    return fetch_json(url, timeout=12)


def fx_quotes() -> dict:
    try:
        data = fetch_json("https://open.er-api.com/v6/latest/USD", timeout=12)
        if data.get("rates"):
            return data
    except Exception as exc:
        print(f"[markets] fx primario: {exc}", file=sys.stderr)

    data = fetch_json("https://api.frankfurter.app/latest?from=USD&to=EUR,MXN,BRL", timeout=12)
    return data


def build_markets(bypass: bool = False) -> dict:
    def builder() -> dict:
        items: list[dict] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            index_future = pool.submit(index_quotes)
            crypto_future = pool.submit(crypto_quotes)
            fx_future = pool.submit(fx_quotes)

            try:
                quotes = index_future.result()
                for label, symbol in INDEXES:
                    quote = quotes.get(symbol) or {}
                    value = parse_quote_number(quote.get("last", ""))
                    change_pct = parse_quote_number(quote.get("change_pct", ""))
                    if value is not None:
                        items.append({
                            "label": label,
                            "value": round(value, 2),
                            "changePct": round(change_pct, 2) if change_pct is not None else None,
                            "kind": "index",
                            "decimals": 2,
                        })
            except Exception as exc:
                print(f"[markets] indices: {exc}", file=sys.stderr)

            try:
                crypto = crypto_future.result()
                for label, coin_id in CRYPTOS:
                    data = crypto.get(coin_id) or {}
                    value = data.get("usd")
                    if value is not None:
                        items.append({
                            "label": label,
                            "value": float(value),
                            "changePct": round(float(data.get("usd_24h_change", 0)), 2),
                            "kind": "crypto",
                            "decimals": 0 if value >= 100 else 2,
                        })
            except Exception as exc:
                print(f"[markets] crypto: {exc}", file=sys.stderr)

            try:
                fx = fx_future.result()
                rates = fx.get("rates") or {}
                for label, currency, decimals in FX_PAIRS:
                    if currency == "EUR":
                        rate = rates.get("EUR")
                        value = (1 / rate) if rate else None
                    else:
                        value = rates.get(currency)
                    if value is not None:
                        items.append({
                            "label": label,
                            "value": float(value),
                            "changePct": None,
                            "kind": "fx",
                            "decimals": decimals,
                        })
            except Exception as exc:
                print(f"[markets] fx: {exc}", file=sys.stderr)

        return {
            "items": items,
            "generatedAt": now_iso(),
            "sources": ["CNBC", "Yahoo Finance", "CoinGecko", "ExchangeRate-API"],
        }

    return _cached(_market_cache, "markets", "latest", MARKET_TTL, bypass, builder)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "Pulso/1.0"

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        bypass = query.get("refresh", ["0"])[0] in ("1", "true", "yes")

        if path.startswith("/api/"):
            self.handle_api(path, bypass)
            return

        self.serve_static(path)

    def do_HEAD(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.send_response(405)
            self.end_headers()
            return
        self.serve_static(parsed.path, head_only=True)

    def handle_api(self, path: str, bypass: bool) -> None:
        parts = [part for part in path.strip("/").split("/") if part]

        try:
            if parts == ["api", "health"]:
                self.send_json({"ok": True, "time": now_iso()})
                return

            if parts == ["api", "meta"]:
                self.send_json(self.meta_payload())
                return

            if parts == ["api", "markets"]:
                self.send_json(build_markets(bypass=bypass))
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "section":
                slug = parts[2].lower()
                if slug not in SECTIONS:
                    self.send_json({"error": "Sección no encontrada"}, status=404)
                    return
                self.send_json(build_section(slug, bypass=bypass))
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "country":
                code = parts[2].lower()
                if code not in COUNTRIES:
                    self.send_json({"error": "País no encontrado"}, status=404)
                    return
                self.send_json(build_country(code, bypass=bypass))
                return

            self.send_json({"error": "Ruta no encontrada"}, status=404)
        except Exception as exc:
            traceback.print_exc()
            self.send_json({"error": "Error interno", "detail": str(exc)}, status=500)

    def meta_payload(self) -> dict:
        return {
            "sections": [
                {"slug": slug, "title": config["title"], "kicker": config["kicker"]}
                for slug, config in SECTIONS.items()
            ],
            "countries": [
                {"code": code, "name": config["name"], "flag": config["flag"]}
                for code, config in COUNTRIES.items()
            ],
            "sources": sorted({feed_cfg["name"] for config in [*SECTIONS.values(), *COUNTRIES.values()] for feed_cfg in config["feeds"]}),
            "ttl": VIEW_TTL,
            "generatedAt": now_iso(),
        }

    def serve_static(self, path: str, head_only: bool = False) -> None:
        relative = urllib.parse.unquote(path).lstrip("/") or "index.html"
        if relative.endswith("/"):
            relative += "index.html"

        candidate = (WEB_DIR / relative).resolve()
        try:
            candidate.relative_to(WEB_DIR)
        except ValueError:
            self.send_error(404, "Archivo no encontrado")
            return

        if candidate.is_dir():
            candidate = candidate / "index.html"

        if not candidate.is_file():
            self.send_error(404, "Archivo no encontrado")
            return

        content_type = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        if candidate.suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        elif candidate.suffix in (".html", ".css", ".svg"):
            content_type = f"{content_type}; charset=utf-8"

        data = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def send_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[http] {self.address_string()} — {fmt % args}")


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"Pulso escuchando en http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando Pulso.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
