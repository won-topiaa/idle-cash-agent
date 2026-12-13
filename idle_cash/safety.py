"""Only verified addresses reach the user.

A proposal says where to put money, so a wrong link is the costliest mistake this agent could make: look-alike
pages (for example a copy of Kamino on sites.google.com, or Uniswap on a github.io page) turn up in web search
results. So the agent never takes a link from a page or a search. Links come only from data/official_sites.json,
whose addresses were checked by hand, and that file is pinned by SHA-256: if it changes without the pin being
updated, every link is withheld and a warning is shown. filter_links removes any other link from text.
"""
import hashlib, json, os, re
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITES_PATH = os.path.join(HERE, "data", "official_sites.json")
SITES_SHA256 = "2d3475cb172c9fce1f881f790eeb9cee87c41ffe2a6923839529f1617ce4e057"
REMOVED = "[확인 안 된 링크 지움]"
WARN = "공식 주소 목록(data/official_sites.json)이 확인한 버전과 달라서 링크를 모두 숨겼어요."

_cache: dict = {}


def load_sites(path: str = SITES_PATH, pin: str = SITES_SHA256) -> dict:
    """{'ok': bool, 'warning': str|None, 'official': {...}, 'aliases': {...}, 'reference': [...]}"""
    key = (path, pin)
    if key in _cache:
        return _cache[key]
    try:
        raw = open(path, "rb").read()
    except OSError:
        out = {"ok": False, "warning": WARN, "official": {}, "aliases": {}, "reference": []}
    else:
        if hashlib.sha256(raw).hexdigest() != pin:
            out = {"ok": False, "warning": WARN, "official": {}, "aliases": {}, "reference": []}
        else:
            d = json.loads(raw)
            out = {"ok": True, "warning": None, "official": d["official"], "aliases": d["aliases"],
                   "reference": d["reference"]}
    _cache[key] = out
    return out


def official_site(*names, sites: dict | None = None) -> dict | None:
    """Official site for a protocol named by a pool project, coin option id or name, venue id or stock token.
    Returns {'name','url','checked','source'}, {'warning'} when the list is not trusted, or None if unknown."""
    s = sites or load_sites()
    if not s["ok"]:
        return {"warning": s["warning"]}
    for n in names:
        if not n:
            continue
        text = str(n)
        if re.fullmatch(r"[A-Z]{1,6}x", text):  # xStocks tokens: SPYx, NVDAx ...
            key = "xstocks"
        else:
            toks = [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]
            key = next((s["aliases"][t] for t in toks[:1] if t in s["aliases"]), None) \
                or next((s["aliases"][t] for t in toks if t in s["aliases"]), None)
        if key:
            o = s["official"][key]
            return {"name": o["name"], "url": o["url"], "checked": o["checked"], "source": o["source"]}
    return None


def _allowed_domains(s: dict) -> list[str]:
    doms = [d for o in s["official"].values() for d in o["domains"]]
    return doms + list(s["reference"])


def host_allowed(host: str, sites: dict | None = None) -> bool:
    s = sites or load_sites()
    if not s["ok"]:
        return False
    h = (host or "").lower().rstrip(".")
    if not h or any(c in h for c in "@%\\"):
        return False
    return any(h == d or h.endswith("." + d) for d in _allowed_domains(s))


_URL = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'()\[\]{}]+")


def filter_links(text: str, sites: dict | None = None) -> str:
    """Replace every link whose host is not on the verified list. Markdown link text stays, the address goes."""
    if not text:
        return text
    s = sites or load_sites()

    def fix(m):
        url = m.group(0).rstrip(".,;:!?")
        tail = m.group(0)[len(url):]
        full = url if url.lower().startswith("http") else "https://" + url
        try:
            parts = urlsplit(full)
            host = "" if "@" in parts.netloc else (parts.hostname or "")
        except ValueError:
            host = ""
        return (url if host_allowed(host, s) else REMOVED) + tail

    out = _URL.sub(fix, text)
    if not s["ok"] and out != text:
        out += "\n" + s["warning"]
    return out


def attach_site(res: dict) -> dict:
    """Add the verified official site of the proposed protocol as res['official_site'] (or a warning)."""
    if not isinstance(res, dict) or res.get("decision") not in ("propose", "warn", "alert"):
        return res
    d = res.get("details") if isinstance(res.get("details"), dict) else {}
    names = []
    for src in (d.get("to"), res.get("pick")):
        if isinstance(src, dict):
            names += [src.get("project"), src.get("option"), src.get("name")]
    names += [x.get("token") for x in (res.get("plan") or []) if isinstance(x, dict)]
    site = official_site(*names) if any(names) else None
    if site:
        res["official_site"] = site
    return res
