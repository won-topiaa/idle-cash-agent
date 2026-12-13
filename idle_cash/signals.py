"""Step 2 of the signal feature: let the user pick warning/entry indicators in conversation and save them.
Nothing here trades. A saved plan only decides WHEN the agent says "the timing you set has come"."""
from __future__ import annotations
import copy, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(HERE, "..", "data", "signals", "catalog.json")
OPS = {">", "<", ">=", "<=", "cross_above", "cross_below", "reversal"}
OP_KO = {">": "초과", "<": "미만", ">=": "이상", "<=": "이하"}
SUBSTITUTE = {"hy_oas": "baa10y"}
MAX_ITEMS = 8
MIN_YEARS = 20
THIS_YEAR = 2026


def load_catalog(path: str = CATALOG_PATH) -> dict:
    cat = json.load(open(path))
    cat["by_id"] = {i["id"]: i for i in cat["items"]}
    return cat


def _ns(state):
    s = state.data.setdefault("signals", {})
    s.setdefault("plan", None); s.setdefault("pending", None); s.setdefault("history", [])
    return s


def _start_year(it) -> int:
    m = re.search(r"(\d{4})", str(it.get("backtest_from") or it.get("start")))
    return int(m.group(1)) if m else THIS_YEAR


def josa(word: str, pair: str = "은는") -> str:
    """Korean particle after a word: 은/는, 이/가, 을/를, 과/와, 으로/로."""
    ch = word.rstrip(")")[-1] if word else "가"
    has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    if not ("가" <= ch <= "힣"):
        has = ch in "0136789LMNR"
    a, b = {"은는": ("은", "는"), "이가": ("이", "가"), "을를": ("을", "를"), "과와": ("과", "와"), "으로": ("으로", "로")}[pair]
    return word + (a if has else b)


ZERO_WORDS = {"ma_gap": ("평균 아래로 내려감", "평균 위로 올라옴"), "ma_cross": ("단기 평균이 장기 평균 아래로", "단기 평균이 장기 평균 위로"),
              "mom_12_1": ("마이너스로 바뀜", "플러스로 바뀜"), "yoy_pct": ("마이너스로 바뀜", "플러스로 바뀜")}


def rule_text(rule: dict | None, unit: str = "", kind: str | None = None) -> str | None:
    if not rule:
        return None
    op = rule["op"]
    if op == "reversal":
        return f"일단 {rule_text(rule['arm'], unit, kind)}, 그 뒤 {rule['within_days']}일 안에 {rule_text(rule['fire'], unit, kind)}"
    v = rule.get("value")
    if op in ("cross_above", "cross_below") and v == 0 and kind in ZERO_WORDS:
        return ZERO_WORDS[kind][0 if op == "cross_below" else 1]
    if v is not None and unit:
        v = f"{v}{unit}"
    if "pctile" in rule:
        v = f"과거 상위 {100 - rule['pctile']}% 선" if op in (">", ">=") else f"과거 하위 {rule['pctile']}% 선"
    if op == "cross_above":
        return f"{josa(str(v), '을를')} 아래에서 위로 넘음"
    if op == "cross_below":
        return f"{v} 아래로 내려감"
    return f"{v} {OP_KO[op]}"


def _check_rule(rule) -> str | None:
    if rule is None:
        return None
    if not isinstance(rule, dict) or rule.get("op") not in OPS:
        return "알 수 없는 조건"
    if rule["op"] == "reversal":
        if not isinstance(rule.get("within_days"), (int, float)) or rule["within_days"] <= 0:
            return "되돌림 조건에는 기간(일)이 필요함"
        return _check_rule(rule.get("arm")) or _check_rule(rule.get("fire"))
    if "pctile" in rule:
        return None if isinstance(rule["pctile"], (int, float)) and 0 < rule["pctile"] < 100 else "백분위는 0~100 사이"
    return None if isinstance(rule.get("value"), (int, float)) and not isinstance(rule.get("value"), bool) else "기준값은 숫자여야 함"


def _u(it):
    return {"%": "%", "%p": "%p", "배": "배", "%(4주)": "%"}.get(it["unit"], "%" if it["unit"].startswith("%") and "p" not in it["unit"] else
                                                               "%p" if it["unit"].startswith("%p") else "")


def rt(it, rule):
    return rule_text(rule, _u(it), it["transform"]["kind"])


def card(it: dict) -> dict:
    return {"id": it["id"], "group": it["group"], "name": it["name"], "why": it["why"],
            "grade": it["evidence"]["grade"], "warn": rt(it, it["warn"]), "entry": rt(it, it["entry"]),
            "unit": it["unit"], "from": _start_year(it), "backtest": it["backtest"],
            "latest": it.get("latest"), "note": it.get("note")}


def list_signals(cat: dict, group: str | None = None, preset: str | None = None, style: str | None = None) -> dict:
    items = cat["items"]
    if preset:
        ids = cat["presets"][preset]["items"]
        items = [cat["by_id"][i] for i in ids]
    if group:
        items = [i for i in items if i["group"] == group]
    suggested = next((k for k, p in cat["presets"].items() if style and p.get("for_style") == style), None)
    return {"groups": sorted({i["group"] for i in cat["items"]}),
            "presets": {k: {"name": p["name"], "why": p["why"], "items": p["items"]} for k, p in cat["presets"].items()},
            "suggested_preset": suggested, "items": [card(i) for i in items],
            "not_used": cat["not_used"], "grades": cat["evidence_grades"]}


def _now_status(it, rule):
    """Only what today's single value can tell. Crossings and reversals need history (step 3)."""
    lt = it.get("latest") or {}
    v = lt.get("value")
    if rule is None or v is None or it["transform"]["kind"] in ("change_pct", "change_diff", "yoy_pct",
                                                               "from_min_pct", "from_min_diff", "net_liquidity", "mom_12_1"):
        return None
    if lt.get("detail", "").endswith("수준값") or "수준값" in lt.get("detail", ""):
        return None
    op = rule["op"]
    if op in (">", "<", ">=", "<=") and "value" in rule:
        hit = {">": v > rule["value"], "<": v < rule["value"], ">=": v >= rule["value"], "<=": v <= rule["value"]}[op]
        return {"value": v, "date": lt.get("date"), "on": hit}
    if op in ("cross_above", "cross_below"):
        return {"value": v, "date": lt.get("date"), "side": "위" if v > rule["value"] else "아래", "on": None}
    if op == "reversal":
        a = rule["arm"]
        armed = {">": v > a["value"], "<": v < a["value"], ">=": v >= a["value"], "<=": v <= a["value"]}.get(a["op"])
        return {"value": v, "date": lt.get("date"), "armed_now": armed, "on": None}
    return None


def draft_plan(state, cat: dict, request: dict, profile: dict, today: str) -> dict:
    ns = _ns(state)
    req = request or {}
    errors, notes = [], []
    base = []
    if req.get("base") == "current" and ns["plan"]:
        base = copy.deepcopy(ns["plan"]["items"]); settings = {k: ns["plan"][k] for k in ("warn_k", "entry_k", "block_entry_on_warn")}
    elif req.get("preset"):
        if req["preset"] not in cat["presets"]:
            errors.append(f"모르는 묶음: {req['preset']}")
            p = {"items": [], "warn_k": 1, "entry_k": 1, "block_entry_on_warn": True}
        else:
            p = cat["presets"][req["preset"]]
        base = [{"id": i} for i in p["items"]]
        settings = {"warn_k": p["warn_k"], "entry_k": p["entry_k"], "block_entry_on_warn": p["block_entry_on_warn"]}
    else:
        settings = {"warn_k": 1, "entry_k": 1, "block_entry_on_warn": True}
    ids = [b["id"] for b in base]
    for i in req.get("add", []):
        if i not in ids:
            ids.append(i); base.append({"id": i})
    remove = set(req.get("remove", []))
    base = [b for b in base if b["id"] not in remove]
    for k in ("warn_k", "entry_k", "block_entry_on_warn"):
        if k in req:
            settings[k] = req[k]

    items = []
    for b in base:
        it = cat["by_id"].get(b["id"])
        if not it:
            errors.append(f"목록에 없는 지표: {b['id']}"); continue
        warn = copy.deepcopy(b.get("warn", it["warn"])) if "warn" in b else copy.deepcopy(it["warn"])
        entry = copy.deepcopy(b.get("entry", it["entry"])) if "entry" in b else copy.deepcopy(it["entry"])
        ov = (req.get("overrides") or {}).get(it["id"], {})
        if "warn" in ov: warn = ov["warn"]
        if "entry" in ov: entry = ov["entry"]
        use = (req.get("use") or {}).get(it["id"], b.get("use", "both"))
        if use == "warn": entry = None
        if use == "entry": warn = None
        for name, r in (("경고", warn), ("진입", entry)):
            e = _check_rule(r)
            if e: errors.append(f"{it['name']} {name} 조건: {e}")
        if warn is None and entry is None:
            notes.append(f"{josa(it['name'])} 경고·진입 조건이 둘 다 없어서 뺐어."); continue
        items.append({"id": it["id"], "name": it["name"], "family": it["family"], "warn": warn, "entry": entry,
                      "use": use, "changed": bool(ov)})

    n_warn = sum(1 for i in items if i["warn"]); n_entry = sum(1 for i in items if i["entry"])
    for k in ("warn_k", "entry_k"):
        if not isinstance(settings[k], int) or isinstance(settings[k], bool):
            errors.append(f"{'경고' if k == 'warn_k' else '진입'} 개수는 정수여야 해."); settings[k] = 1
    settings["block_entry_on_warn"] = bool(settings["block_entry_on_warn"])
    if n_entry == 0:
        errors.append("진입 조건이 하나도 없어. 진입 신호를 줄 지표를 하나 이상 골라줘.")
    if n_warn and not (1 <= settings["warn_k"] <= n_warn):
        errors.append(f"경고는 {n_warn}개 중 몇 개가 켜질 때 알릴지 1~{n_warn} 사이로 정해줘.")
    if n_entry and not (1 <= settings["entry_k"] <= n_entry):
        errors.append(f"진입은 {n_entry}개 중 몇 개가 켜질 때 알릴지 1~{n_entry} 사이로 정해줘.")

    fam = {}
    for i in items:
        fam.setdefault(i["family"], []).append(i["name"])
    for f, names in fam.items():
        if len(names) > 1:
            who = (f"{josa(names[0], '과와')} {josa(names[1])}" if len(names) == 2
                   else f"{', '.join(names[:-1])}, {josa(names[-1])}")
            notes.append(f"{who} 같은 자료에서 나와서 함께 켜지기 쉬워. 몇 개가 동시에 켜져야 한다는 조건이 그만큼 약해져.")
    not_bt = [cat["by_id"][i["id"]] for i in items if not cat["by_id"][i["id"]]["backtest"]]
    for it in not_bt:
        sub = SUBSTITUTE.get(it["id"])
        notes.append(f"{josa(it['name'])} 긴 과거 자료가 없어서 백테스트에서 빠져"
                     + (f". 대신 {josa(cat['by_id'][sub]['name'], '으로')} 시험해." if sub else ". 지금 값 알림에만 써."))
    bt_items = [cat["by_id"][i["id"]] for i in items if cat["by_id"][i["id"]]["backtest"]]
    window_from = max((_start_year(it) for it in bt_items), default=None)
    if window_from and THIS_YEAR - window_from < MIN_YEARS:
        short = [it["name"] for it in bt_items if _start_year(it) == window_from]
        notes.append(f"고른 지표가 다 있는 기간이 {window_from}년부터라 {THIS_YEAR - window_from}년뿐이야"
                     f"({', '.join(short)} 때문). 침체가 몇 번 안 들어 있어서 결과를 믿기 어려워.")
    if len(items) > MAX_ITEMS:
        notes.append(f"지표가 {len(items)}개야. {MAX_ITEMS}개를 넘으면 과거에만 맞는 조합이 나오기 쉬워.")
    rev = [cat["by_id"][i["id"]]["name"] for i in items if cat["by_id"][i["id"]]["revised"]]
    if rev:
        notes.append(f"{josa(', '.join(rev))} 나중에 고쳐진 값이라 백테스트가 실제보다 좋게 나올 수 있어.")
    weak = [cat["by_id"][i["id"]]["name"] for i in items if cat["by_id"][i["id"]]["evidence"]["grade"] == "C"]
    if weak:
        notes.append(f"{josa(', '.join(weak))} 학술 근거가 약한 실무 지표야.")

    default_name = (ns["plan"]["name"] if req.get("base") == "current" and ns["plan"]
                    else cat["presets"][req["preset"]]["name"] if req.get("preset") in cat["presets"] else "내 신호")
    plan = {"name": req.get("name") or default_name,
            "preset": req.get("preset"), "items": items, **settings,
            "backtest_from": window_from, "drafted": today}
    if errors:
        ns["pending"] = None  # a stale draft must never be saved by a later "yes"
        return {"decision": "invalid", "errors": errors, "notes": notes, "plan": plan, "status": []}
    status = []
    for i in items:
        it = cat["by_id"][i["id"]]
        status.append({"id": i["id"], "name": i["name"], "unit": it["unit"], "warn": rt(it, i["warn"]), "entry": rt(it, i["entry"]),
                       "warn_now": _now_status(it, i["warn"]), "entry_now": _now_status(it, i["entry"])})
    ns["pending"] = plan
    return {"decision": "draft", "notes": notes, "plan": plan, "status": status, "n_warn": n_warn, "n_entry": n_entry,
            "caution": cat["guards"]["caution"], "role": cat["guards"]["role"]}


def signal_answer(state, choice: str, today: str) -> dict:
    ns = _ns(state)
    if not ns["pending"]:
        return {"decision": "nothing_pending"}
    plan = ns["pending"]; ns["pending"] = None
    if choice == "approve":
        old = ns["plan"]
        n = sum(1 for h in ns["history"] if h.get("event") == "saved") + 1
        plan = {**plan, "saved": today, "save_no": n}  # save_no tells two saves on the same day apart
        ns["plan"] = plan
        ns["history"].append({"date": today, "event": "saved", "name": plan["name"], "ids": [i["id"] for i in plan["items"]]})
        return {"decision": "saved", "plan": plan, "replaced": old["name"] if old else None}
    ns["history"].append({"date": today, "event": "declined", "name": plan["name"]})
    return {"decision": "kept_old", "plan": ns["plan"]}


def get_plan(state) -> dict:
    ns = _ns(state)
    return {"plan": ns["plan"], "pending": ns["pending"]}
