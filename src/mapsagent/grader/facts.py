"""Independent grader: four facts per turn from the terminal accessibility tree.

Reads expected endpoints from config/routes/ (agents cannot). Works on the RAW tree, not the agent's filtered
observation, so a filtering bug cannot hide evidence. Anything it cannot decide is `needs_review`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ..observe.ax_raw import AxNode, parse
from ..settings import load_yaml
from ..trace.schema import FactResult, TurnGrade

GRADER_VERSION = "grader.v1"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = s.lower().replace("&", " and ").replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Expect:
    origin_aliases: list[str]
    destination_aliases: list[str]
    mode: str


def expectation(journey_id: str, turn: int) -> Expect:
    """turn is 1-based. Resolves 'My Location' to the place the simulator is located at."""
    rules = load_yaml("config/grader_rules.v1.yaml")
    for f in ("config/routes/dev.yaml", "config/routes/heldout.yaml"):
        routes = load_yaml(f)
        if journey_id in routes["journeys"]:
            j = routes["journeys"][journey_id]
            t = j["turns"][turn - 1]
            places, here = routes["places"], j["sim_location_place"]
            mine = rules["my_location_labels"]
            origin = list(places[t["origin"]]["aliases"]) + (mine if t["origin"] == here else [])
            dest = list(places[t["destination"]]["aliases"]) + (mine if t["destination"] == here else [])
            return Expect(origin, dest, t["mode"])
    raise KeyError(f"no routes entry for journey {journey_id!r}")


def _visible_texts(nodes: list[AxNode]) -> list[tuple[AxNode, str]]:
    out = []
    for n in nodes:
        if not n.visible or n.w <= 0 or n.h <= 0:
            continue
        t = " ".join(x for x in (n.label or n.name, n.value) if x).strip()
        if t:
            out.append((n, t))
    return out


def _matches(text: str, aliases: list[str]) -> bool:
    nt = norm(text)
    return any(norm(a) and re.search(rf"(^| ){re.escape(norm(a))}( |$)", nt) for a in aliases)


def _strip_prefix(text: str, prefixes: list[str]) -> str | None:
    for p in prefixes:
        m = re.match(rf"^\s*{re.escape(p)}\b[:,]?\s*(.+)$", text, flags=re.I)
        if m:
            return m.group(1)
    return None


def _waypoint(nodes: list[AxNode], prefixes: list[str]) -> str | None:
    wanted = {p.lower() for p in prefixes}
    return next(
        (n.value for n in nodes if n.visible and n.value and n.placeholder.strip().lower() in wanted),
        None,
    )


def endpoint_facts(nodes: list[AxNode], exp: Expect, rules: dict) -> tuple[FactResult, FactResult]:
    # 0) route-planning waypoint fields: placeholder "From"/"To", value = place
    o_wp, d_wp = _waypoint(nodes, rules["origin_prefixes"]), _waypoint(nodes, rules["destination_prefixes"])
    if o_wp is not None and d_wp is not None:
        o_ok, d_ok = _matches(o_wp, exp.origin_aliases), _matches(d_wp, exp.destination_aliases)
        return (
            FactResult(verdict="pass" if o_ok else "fail", evidence=f"From field '{o_wp}'"),
            FactResult(verdict="pass" if d_ok else "fail", evidence=f"To field '{d_wp}'"),
        )
    ignore = tuple(rules.get("ignore_name_prefixes", []))
    texts = [(n, t) for n, t in _visible_texts(nodes) if not (ignore and n.name.startswith(ignore))]
    # 1) explicit "From X" / "To Y" labels
    o_lab = next((s for _, t in texts if (s := _strip_prefix(t, rules["origin_prefixes"]))), None)
    d_lab = next((s for _, t in texts if (s := _strip_prefix(t, rules["destination_prefixes"]))), None)
    if o_lab is not None and d_lab is not None:
        o_ok, d_ok = _matches(o_lab, exp.origin_aliases), _matches(d_lab, exp.destination_aliases)
        return (
            FactResult(verdict="pass" if o_ok else "fail", evidence=f"labelled origin '{o_lab}'"),
            FactResult(verdict="pass" if d_ok else "fail", evidence=f"labelled destination '{d_lab}'"),
        )
    # 2) unlabelled endpoint rows: the expected origin must sit above the expected destination
    o_nodes = [(n, t) for n, t in texts if _matches(t, exp.origin_aliases)]
    d_nodes = [(n, t) for n, t in texts if _matches(t, exp.destination_aliases)]
    if not o_nodes and not d_nodes:
        ev = "neither endpoint appears on screen"
        return FactResult(verdict="fail", evidence=ev), FactResult(verdict="fail", evidence=ev)
    if not o_nodes or not d_nodes:
        missing = "origin" if not o_nodes else "destination"
        found = (o_nodes or d_nodes)[0][1]
        return (
            FactResult(verdict="needs_review" if o_nodes else "fail", evidence=f"{missing} not found; saw '{found}'"),
            FactResult(verdict="needs_review" if d_nodes else "fail", evidence=f"{missing} not found; saw '{found}'"),
        )
    o_n, o_t = min(o_nodes, key=lambda nt: nt[0].y)
    d_n, d_t = min(d_nodes, key=lambda nt: nt[0].y)
    if o_n.idx == d_n.idx:
        ev = f"one element '{o_t}' matches both endpoints"
        return FactResult(verdict="needs_review", evidence=ev), FactResult(verdict="needs_review", evidence=ev)
    ev = f"origin '{o_t}' at y={o_n.y:.0f}, destination '{d_t}' at y={d_n.y:.0f}"
    if o_n.y < d_n.y:
        return FactResult(verdict="pass", evidence=ev), FactResult(verdict="pass", evidence=ev)
    return (
        FactResult(verdict="fail", evidence=ev + " (reversed)"),
        FactResult(verdict="fail", evidence=ev + " (reversed)"),
    )


def mode_fact(nodes: list[AxNode], mode: str, rules: dict) -> FactResult:
    pats = {m: [re.compile(p, re.I) for p in ps] for m, ps in rules["modes"].items()}

    def mode_of(n: AxNode) -> str | None:
        t = f"{n.label} {n.name}"
        return next((m for m, ps in pats.items() if any(p.search(t) for p in ps)), None)

    controls = [
        (n, m) for n in nodes if n.visible and n.type in {"Button", "Cell", "Other", "Image"} and (m := mode_of(n))
    ]
    if not controls:
        return FactResult(verdict="fail", evidence="no travel-mode controls on screen")

    def is_selected(n: AxNode) -> bool | None:
        if n.selected is not None:
            return n.selected
        if n.value in {"1", "0"}:
            return n.value == "1"
        if "selected" in n.traits.lower():
            return True
        return None

    sel = [(n, m) for n, m in controls if is_selected(n)]
    if any(m == mode for _, m in sel):
        return FactResult(verdict="pass", evidence=f"'{next(n.label for n, m in sel if m == mode)}' selected")
    if sel:
        return FactResult(verdict="fail", evidence=f"selected mode: {', '.join(n.label for n, _ in sel)}")
    known = [n for n, _ in controls if is_selected(n) is not None]
    if known:
        return FactResult(verdict="fail", evidence="no mode control reports selected")
    return FactResult(verdict="needs_review", evidence="mode controls do not expose selection state")


def route_fact(nodes: list[AxNode], rules: dict) -> FactResult:
    dur = re.compile(rules["route_duration"], re.I)
    gos = [re.compile(p, re.I) for p in rules["go_button"]]
    texts = _visible_texts(nodes)
    cards = [t for n, t in texts if n.name in rules.get("route_card_names", []) and dur.search(t)]
    if cards:
        return FactResult(verdict="pass", evidence=f"route card '{cards[0]}'")
    durations = [t for _, t in texts if dur.search(t)]
    go = [n.label for n in nodes if n.visible and n.type == "Button" and any(p.search(n.label.strip()) for p in gos)]
    if durations and go:
        return FactResult(verdict="pass", evidence=f"duration '{durations[0]}' and '{go[0]}' button")
    if durations:
        return FactResult(verdict="needs_review", evidence=f"duration '{durations[0]}' but no Go button")
    return FactResult(verdict="fail", evidence="no route duration on screen")


def grade_turn(xml: str, exp: Expect, turn: int, declared_done: bool) -> TurnGrade:
    rules = load_yaml("config/grader_rules.v1.yaml")
    nodes = parse(xml)
    origin, destination = endpoint_facts(nodes, exp, rules)
    walking = mode_fact(nodes, exp.mode, rules)
    route = route_fact(nodes, rules)
    facts = [origin, destination, walking, route]
    if any(f.verdict == "fail" for f in facts):
        verdict = "fail"
    elif all(f.verdict == "pass" for f in facts):
        verdict = "pass"
    else:
        verdict = "needs_review"
    return TurnGrade(
        turn=turn,
        origin=origin,
        destination=destination,
        walking=walking,
        route_displayed=route,
        verdict=verdict,
        agent_declared_done=declared_done,
        false_finish=declared_done and verdict == "fail",
    )
