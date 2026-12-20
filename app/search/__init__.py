"""Ricerca offerte: scoperta pagine, lettura negozi, filtro, punteggio.

Pensato per consumare poco: nessun browser, richieste HTTP in parallelo
con impronta di Chrome (curl_cffi) e parser HTML in C (lexbor).

Qui sotto ci sono le funzioni usate dal resto dell'app; il flusso parte da engine.search().
"""
from .common import HEADERS, TIMEOUT, clean_shop, clean_text
from .discounts import is_confirmed
from .engine import recheck, search
from .matching import extra_words, is_accessory, query_key, relevant, same_product, short_query
from .price_history import amazon_history, find_tracciaprezzo
from .ranking import cheapest_reliable
from .shop_codes import SOURCES, read_source, site_name, source_paused, web_search_url
from .shops import idealo_search, is_idealo_product
from .web import new_session, web_search_ex

__all__ = [
    "HEADERS", "SOURCES", "TIMEOUT", "amazon_history", "cheapest_reliable", "clean_shop", "clean_text", "extra_words",
    "find_tracciaprezzo", "idealo_search", "is_accessory", "is_confirmed", "is_idealo_product", "new_session", "query_key",
    "read_source", "recheck", "relevant", "same_product", "search", "short_query", "site_name",
    "source_paused", "web_search_ex", "web_search_url",
]
