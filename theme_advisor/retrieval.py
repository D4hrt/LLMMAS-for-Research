"""論文を取得する(RAGの検索部)。追加依存なし(標準ライブラリのみ)。

主ソース: arXiv (CS/ML中心・abstract直取り)。失敗時は OpenAlex にフォールバック。
"""
from __future__ import annotations
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .schemas import Paper

_ATOM = "{http://www.w3.org/2005/Atom}"
_API = "https://export.arxiv.org/api/query"
# arXiv はスクレイピング判定を避けるため User-Agent と控えめなアクセスを要求する
_HEADERS = {"User-Agent": "theme-advisor/0.1 (research theme exploration; mailto:student@example.com)"}


def _fetch(url: str, retries: int = 3, extra_headers: dict | None = None) -> bytes | None:
    """429(レート制限)は指数バックオフで再試行。失敗時 None。"""
    headers = {**_HEADERS, **(extra_headers or {})}
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(3 * (attempt + 1))  # 3s, 6s, ...
                continue
            return None
        except Exception:
            return None
    return None


def search_arxiv(query: str, max_results: int = 5, sort: str = "relevance") -> list[Paper]:
    """query(英語キーワード)で arXiv を検索し Paper のリストを返す。

    ネットワーク失敗時は例外を投げず空リストを返す(パイプラインを止めないため)。
    sort: "relevance"(関連度) or "recent"(新しい順)。
    """
    sort_by = "submittedDate" if sort == "recent" else "relevance"
    params = urllib.parse.urlencode(
        {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": max_results,
            "sortBy": sort_by,
            "sortOrder": "descending",
        }
    )
    url = f"{_API}?{params}"
    raw = _fetch(url)
    if raw is None:
        return []

    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []

    papers: list[Paper] = []
    for entry in root.findall(f"{_ATOM}entry"):
        title = _text(entry.find(f"{_ATOM}title"))
        summary = _text(entry.find(f"{_ATOM}summary"))
        published = _text(entry.find(f"{_ATOM}published"))  # e.g. 2023-05-01T...
        year = int(published[:4]) if published[:4].isdigit() else None
        authors = [
            _text(a.find(f"{_ATOM}name"))
            for a in entry.findall(f"{_ATOM}author")
        ]
        url_id = _text(entry.find(f"{_ATOM}id"))  # https://arxiv.org/abs/xxxx
        arxiv_id = url_id.rsplit("/", 1)[-1]
        papers.append(
            Paper(
                title=" ".join(title.split()),
                authors=[a for a in authors if a][:6],
                year=year,
                url=url_id,
                arxiv_id=arxiv_id,
                abstract=" ".join(summary.split()),
            )
        )
    return papers


def _text(node) -> str:
    return (node.text or "").strip() if node is not None else ""


# ============================================================
# OpenAlex フォールバック
# ============================================================
_OPENALEX = "https://api.openalex.org/works"


def _reconstruct_abstract(inv: dict | None) -> str:
    """OpenAlex の abstract_inverted_index({語: [位置,...]}) を本文に復元。"""
    if not inv:
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inv.items():
        for i in idxs:
            positions.append((i, word))
    positions.sort()
    return " ".join(w for _, w in positions)


def search_openalex(query: str, max_results: int = 5) -> list[Paper]:
    params = urllib.parse.urlencode(
        {
            "search": query,
            "per_page": max_results,
            "select": "id,display_name,publication_year,authorships,abstract_inverted_index,primary_location,cited_by_count",
        }
    )
    raw = _fetch(f"{_OPENALEX}?{params}")
    if raw is None:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    papers: list[Paper] = []
    for w in data.get("results", []):
        loc = w.get("primary_location") or {}
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in w.get("authorships", [])
        ]
        papers.append(
            Paper(
                title=w.get("display_name") or "",
                authors=[a for a in authors if a][:6],
                year=w.get("publication_year"),
                url=loc.get("landing_page_url") or w.get("id", ""),
                arxiv_id=(w.get("id", "").rsplit("/", 1)[-1]),  # OpenAlex ID (Wxxxx)
                abstract=_reconstruct_abstract(w.get("abstract_inverted_index"))[:1500],
                citation_count=w.get("cited_by_count"),
            )
        )
    return papers


# ============================================================
# Semantic Scholar
# ============================================================
_S2 = "https://api.semanticscholar.org/graph/v1/paper/search"


def search_semantic_scholar(query: str, max_results: int = 5, api_key: str = "") -> list[Paper]:
    """Semantic Scholar で検索。api_key があれば x-api-key ヘッダに載せる(レート制限緩和)。"""
    params = urllib.parse.urlencode(
        {
            "query": query,
            "limit": max_results,
            "fields": "title,abstract,year,authors,url,externalIds,citationCount",
        }
    )
    headers = {"x-api-key": api_key} if api_key else None
    raw = _fetch(f"{_S2}?{params}", extra_headers=headers)
    if raw is None:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    papers: list[Paper] = []
    for w in data.get("data", []):
        ext = w.get("externalIds") or {}
        ident = ext.get("ArXiv") or ext.get("DOI") or w.get("paperId", "")
        papers.append(
            Paper(
                title=w.get("title") or "",
                authors=[a.get("name", "") for a in (w.get("authors") or [])][:6],
                year=w.get("year"),
                url=w.get("url") or "",
                arxiv_id=ident,
                abstract=(w.get("abstract") or "")[:1500],
                citation_count=w.get("citationCount"),
            )
        )
    return papers


def fetch_arxiv_by_id(arxiv_id: str) -> Paper | None:
    """arXiv ID から論文を直接引く(実在確認の権威的な照合に使う)。見つからなければ None。"""
    aid = arxiv_id.strip()
    if not aid:
        return None
    params = urllib.parse.urlencode({"id_list": aid, "max_results": 1})
    raw = _fetch(f"{_API}?{params}")
    if raw is None:
        return None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    entry = root.find(f"{_ATOM}entry")
    if entry is None:
        return None
    title = _text(entry.find(f"{_ATOM}title"))
    if not title:
        return None
    summary = _text(entry.find(f"{_ATOM}summary"))
    return Paper(
        title=" ".join(title.split()), arxiv_id=aid, abstract=" ".join(summary.split())
    )


def search(query: str, max_results: int = 5, source: str = "arxiv", s2_key: str = "") -> list[Paper]:
    """統一検索。source で主ソースを選択し、0件/失敗なら OpenAlex にフォールバック。

    source: "arxiv" or "semanticscholar"
    """
    if source == "semanticscholar":
        papers = search_semantic_scholar(query, max_results, s2_key)
    else:
        papers = search_arxiv(query, max_results)
    if not papers:  # フォールバック(キー不要で堅牢な OpenAlex)
        papers = search_openalex(query, max_results)
    return papers
