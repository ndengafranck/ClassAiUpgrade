"""
Free web search for the AI to use, e.g. finding book/PDF links.

Uses DuckDuckGo via the `duckduckgo-search` package. No API key or signup
required, which is why it's the default here (Franck asked for a free
option that doesn't need a key, unlike Tavily/SerpAPI/etc).
"""
import logging

logger = logging.getLogger("classai.web_search")

try:
    from duckduckgo_search import DDGS
    _available = True
except Exception as e:
    DDGS = None
    _available = False
    logger.warning("duckduckgo_search not installed: %s", e)


def is_available() -> bool:
    return _available


def search_web(query: str, max_results: int = 5):
    """
    Returns a list of {title, url, snippet} dicts.
    Returns an empty list (never raises) if search isn't available or fails,
    so a search hiccup never crashes the chat.
    """
    if not _available:
        return []
    try:
        with DDGS() as ddgs:
            results = []
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("href", ""),
                    "snippet": r.get("body", ""),
                })
            return results
    except Exception as e:
        logger.error("Web search failed for query %r: %s", query, e)
        return []
