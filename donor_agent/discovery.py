from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from donor_agent.config import DEFAULT_SEARCH_QUERIES, Settings
from donor_agent.models import Opportunity

GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"
TAVILY_SEARCH_URL = "https://api.tavily.com/search"


class DiscoveryError(RuntimeError):
    """Raised when opportunity discovery fails in a user-actionable way."""


def discover_opportunities(settings: Settings, max_results_per_query: int = 6) -> list[Opportunity]:
    provider = settings.search_provider

    if provider not in {"auto", "tavily", "google"}:
        raise DiscoveryError("SEARCH_PROVIDER must be one of: auto, tavily, google")

    if provider == "tavily":
        return _discover_tavily(settings, max_results_per_query)

    if provider == "google":
        return _discover_google(settings, max_results_per_query)

    # auto mode: Tavily first, Google fallback
    if settings.tavily_api_key:
        try:
            return _discover_tavily(settings, max_results_per_query)
        except DiscoveryError:
            if not (settings.google_api_key and settings.google_cse_cx):
                raise

    if settings.google_api_key and settings.google_cse_cx:
        return _discover_google(settings, max_results_per_query)

    raise DiscoveryError(
        "No search provider configured. Set TAVILY_API_KEY (recommended), "
        "or set GOOGLE_API_KEY + GOOGLE_CSE_CX."
    )


def _discover_tavily(settings: Settings, max_results_per_query: int) -> list[Opportunity]:
    if not settings.tavily_api_key:
        raise DiscoveryError("TAVILY_API_KEY is required when SEARCH_PROVIDER=tavily")

    all_results: list[Opportunity] = []
    seen_urls: set[str] = set()
    errors: list[str] = []
    filtered_out = 0

    for query in DEFAULT_SEARCH_QUERIES:
        body = {
            "query": query,
            "search_depth": "basic",
            "max_results": max_results_per_query,
            "include_answer": False,
            "include_images": False,
            "topic": "general",
        }
        headers = {
            "Authorization": f"Bearer {settings.tavily_api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(TAVILY_SEARCH_URL, json=body, headers=headers, timeout=45)
            if response.status_code >= 400:
                detail = _extract_tavily_error(response)
                errors.append(f"HTTP {response.status_code} for query '{query[:60]}...': {detail}")
                continue

            payload = response.json()
        except requests.RequestException as exc:
            errors.append(f"Network/API error for query '{query[:60]}...': {exc}")
            continue

        for item in payload.get("results", []):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            if not url or url in seen_urls:
                continue

            title = str(item.get("title", "")).strip()
            snippet = str(item.get("content", "")).strip()
            source = _extract_source(url)
            if not _source_allowed(source, settings):
                filtered_out += 1
                continue

            seen_urls.add(url)

            all_results.append(
                Opportunity(
                    title=title,
                    url=url,
                    source=source,
                    snippet=snippet,
                    query=query,
                    discovered_at=datetime.now(timezone.utc),
                )
            )

    if not all_results:
        if filtered_out > 0 and not errors:
            raise DiscoveryError(
                "Tavily discovery returned no opportunities after source allowlist/blocklist filters. "
                "Adjust SOURCE_ALLOWLIST_DOMAINS or SOURCE_BLOCKLIST_DOMAINS."
            )
        if errors:
            raise DiscoveryError(
                "Tavily discovery returned no opportunities. Last API errors:\n- "
                + "\n- ".join(errors[:3])
            )
        raise DiscoveryError("Tavily discovery returned no opportunities.")

    return all_results


def _discover_google(settings: Settings, max_results_per_query: int) -> list[Opportunity]:
    if not settings.google_api_key or not settings.google_cse_cx:
        raise DiscoveryError("GOOGLE_API_KEY and GOOGLE_CSE_CX are required when SEARCH_PROVIDER=google")

    all_results: list[Opportunity] = []
    seen_urls: set[str] = set()
    errors: list[str] = []
    filtered_out = 0

    for query in DEFAULT_SEARCH_QUERIES:
        params = {
            "key": settings.google_api_key,
            "cx": settings.google_cse_cx,
            "q": query,
            "num": max_results_per_query,
        }

        try:
            response = requests.get(GOOGLE_CSE_URL, params=params, timeout=45)
            if response.status_code >= 400:
                detail = _extract_google_error(response)
                errors.append(f"HTTP {response.status_code} for query '{query[:60]}...': {detail}")

                if response.status_code == 403:
                    raise DiscoveryError(_build_google_forbidden_help(detail))

                continue

            payload = response.json()
        except requests.RequestException as exc:
            errors.append(f"Network/API error for query '{query[:60]}...': {exc}")
            continue

        for item in payload.get("items", []):
            url = (item.get("link") or "").strip()
            if not url or url in seen_urls:
                continue

            title = (item.get("title") or "").strip()
            snippet = (item.get("snippet") or "").strip()
            source = _extract_source(url)
            if not _source_allowed(source, settings):
                filtered_out += 1
                continue

            seen_urls.add(url)

            all_results.append(
                Opportunity(
                    title=title,
                    url=url,
                    source=source,
                    snippet=snippet,
                    query=query,
                    discovered_at=datetime.now(timezone.utc),
                )
            )

    if not all_results:
        if filtered_out > 0 and not errors:
            raise DiscoveryError(
                "Google discovery returned no opportunities after source allowlist/blocklist filters. "
                "Adjust SOURCE_ALLOWLIST_DOMAINS or SOURCE_BLOCKLIST_DOMAINS."
            )
        if errors:
            raise DiscoveryError(
                "Google discovery returned no opportunities. Last API errors:\n- "
                + "\n- ".join(errors[:3])
            )
        raise DiscoveryError("Google discovery returned no opportunities.")

    return all_results


def _extract_source(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc.lower().replace("www.", "")


def _source_allowed(source: str, settings: Settings) -> bool:
    allowlist = settings.source_allowlist_domains
    blocklist = settings.source_blocklist_domains

    if blocklist and _matches_any_domain(source, blocklist):
        return False

    if allowlist:
        return _matches_any_domain(source, allowlist)

    return True


def _matches_any_domain(source: str, domains: tuple[str, ...]) -> bool:
    return any(_domain_matches(source, d) for d in domains)


def _domain_matches(source: str, domain: str) -> bool:
    if source == domain:
        return True
    return source.endswith(f".{domain}")


def _extract_google_error(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:240] or "Unknown API error"

    err = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(err, dict):
        return response.text[:240] or "Unknown API error"

    message = str(err.get("message", "")).strip()
    errors = err.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        reason = str(first.get("reason", "")).strip()
        if reason and message:
            return f"{reason}: {message}"
        if reason:
            return reason

    return message or "Unknown API error"


def _extract_tavily_error(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:240] or "Unknown API error"

    if isinstance(payload, dict):
        for key in ("error", "message", "detail"):
            value = payload.get(key)
            if value:
                return str(value)

    return "Unknown API error"


def _build_google_forbidden_help(detail: str) -> str:
    return (
        "Google Custom Search returned 403 Forbidden.\n"
        f"API detail: {detail}\n\n"
        "Custom Search JSON API may be unavailable for new projects.\n"
        "Recommended: use Tavily by setting TAVILY_API_KEY and SEARCH_PROVIDER=tavily in .env."
    )
