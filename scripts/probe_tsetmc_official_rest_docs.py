#!/usr/bin/env python3
"""Read-only discovery probe for TSETMC's newly announced official REST docs.

No credentials, account access, mutations, or trading actions are used.
Only standard-library DNS/TCP/HTTPS requests are performed.
"""
from __future__ import annotations

import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

HOST = "api.tsetmc.com"
BASE = f"https://{HOST}"
CANDIDATE_DOC_PATHS = ("/docs/", "/openapi.json", "/swagger.json", "/swagger/v1/swagger.json")


class SpecLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for key in ("href", "src"):
            value = values.get(key)
            if value and any(token in value.lower() for token in ("openapi", "swagger", "api-docs")):
                self.links.append(value)
        if tag == "script":
            text = values.get("data-url")
            if text:
                self.links.append(text)


def probe_tcp():
    try:
        addresses = sorted({item[4][0] for item in socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)})
    except OSError as exc:
        return {"dns": "FAILED", "error": type(exc).__name__ + ": " + str(exc)[:180]}
    results = []
    for address in addresses[:8]:
        try:
            with socket.create_connection((address, 443), timeout=5):
                results.append({"ip": address, "tcp_443": "CONNECTED"})
        except OSError as exc:
            results.append({"ip": address, "tcp_443": "FAILED", "error": type(exc).__name__})
    return {"dns": "OK", "addresses": results}


def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "AyyarSmartTrader-ReadOnly-DocsProbe/1.0",
        "Accept": "text/html,application/json,*/*",
    })
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read(2_000_000)
            return {"status": response.status, "content_type": response.headers.get("Content-Type", ""),
                    "url": response.geturl(), "body": body}
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "content_type": exc.headers.get("Content-Type", ""),
                "url": exc.geturl(), "body": exc.read(200_000)}
    except Exception as exc:
        return {"error": type(exc).__name__ + ": " + str(exc)[:180]}


def main():
    report = {"host": HOST, "tcp_probe": probe_tcp(), "docs": [], "openapi": None}
    spec_urls = []
    for path in CANDIDATE_DOC_PATHS:
        result = fetch(BASE + path)
        entry = {key: value for key, value in result.items() if key != "body"}
        report["docs"].append({"path": path, **entry})
        body = result.get("body", b"")
        ctype = result.get("content_type", "").lower()
        if path == "/docs/" and body and "html" in ctype:
            parser = SpecLinks()
            parser.feed(body.decode("utf-8", "replace"))
            for link in parser.links:
                spec_urls.append(urllib.parse.urljoin(result.get("url", BASE + path), link))
            text = body.decode("utf-8", "replace")
            for match in re.findall(r"""["'](https?://[^"']+(?:openapi|swagger)[^"']*|/[^"']*(?:openapi|swagger)[^"']*)["']""", text, re.I):
                spec_urls.append(urllib.parse.urljoin(result.get("url", BASE + path), match))
        if body and ("json" in ctype or body.lstrip().startswith((b"{", b"["))):
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict) and isinstance(parsed.get("paths"), dict):
                    report["openapi"] = {"source_path": path, "openapi_version": parsed.get("openapi"),
                                         "swagger_version": parsed.get("swagger"),
                                         "title": parsed.get("info", {}).get("title"),
                                         "version": parsed.get("info", {}).get("version"),
                                         "path_count": len(parsed["paths"]),
                                         "relevant_paths": [p for p in parsed["paths"] if re.search(
                                             r"instrument|symbol|quote|price|candle|chart|trade|market|fund|auth",
                                             p, re.I)]}
            except (ValueError, AttributeError):
                pass
    for url in dict.fromkeys(spec_urls):
        if not url.startswith(BASE + "/"):
            continue
        result = fetch(url)
        body = result.get("body", b"")
        try:
            parsed = json.loads(body)
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("paths"), dict):
            report["openapi"] = {"source_url": url, "openapi_version": parsed.get("openapi"),
                                 "swagger_version": parsed.get("swagger"),
                                 "title": parsed.get("info", {}).get("title"),
                                 "version": parsed.get("info", {}).get("version"),
                                 "path_count": len(parsed["paths"]),
                                 "relevant_paths": [p for p in parsed["paths"] if re.search(
                                     r"instrument|symbol|quote|price|candle|chart|trade|market|fund|auth",
                                     p, re.I)]}
            break
    print("TSETMC_OFFICIAL_REST_DISCOVERY=" + json.dumps(report, ensure_ascii=False, sort_keys=True))
    if report["openapi"]:
        print("OFFICIAL_OPENAPI_SCHEMA_FOUND")
    else:
        print("OFFICIAL_OPENAPI_SCHEMA_NOT_FOUND")
    # Discovery is diagnostic: absence/inaccessibility is reported, not masked.
    # Do not fail CI solely because TSETMC is unreachable from a hosted runner.


if __name__ == "__main__":
    main()
