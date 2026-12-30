"""Interlock logic — text <-> structure (no database here).

The logic of an interlock is written in the model file as text, in a bubble notation, as drawn by hand:
an AND of groups, every group one term or an OR of terms in parentheses, every term optionally negated:

    NOT 30010LT001.LL AND 30010TT001.READY AND (30030PU001.on OR 30040PU001.on) AND NOT 30010LSH001

Deeper nesting is refused: the way out is another interlock used as a term (IL-xxx). Terms are references,
never values:

    30010TT001.HH            alarm HH of the probe              (ref_kind alarm,     code HH)
    30010LT001.EMPTY_DONE    threshold code of the probe        (ref_kind threshold, code EMPTY_DONE)
    30010LS001               a switch, true when activated      (ref_kind switch)
    30010PU001.on / .off     running / stopped state of an active object; aliases open/closed, running/stopped
                                                                (ref_kind onoff,     code on|off)
    state:RUN                the plant is in that state         (ref_kind state)
    IL-VAC-OK                another interlock's condition      (ref_kind interlock)
    EVAP_TRAIN.t_out.HH      TYPICAL.role instead of the tag, expanded on every instance

**The meaning: the logic is the condition that LETS THE TARGET RUN** (that lets it leave its safe state), never the cause that trips it.
A pump that stops on a low-low level or on the emergency stop is `NOT 30010LS002 AND NOT 30010HS001`; written `30010LS002 OR
30010HS001` it would run only in the emergency. Who thinks in causes gives them to from_trips(): it writes the condition.

Structure: list of groups; group = list of terms; term = Term(neg, ref, kind, obj, code).
"""

import re

from .i18n import _

ALARM_TYPES = ("LL", "L", "H", "HH")
ONOFF_ALIASES = {"on": "on", "running": "on", "open": "on", "off": "off", "stopped": "off", "closed": "off"}
TAG_RE = re.compile(r"^\d{5}[A-Z]{2,6}\d{3}$")
TYPICAL_ROLE_RE = re.compile(r"^[A-Z][A-Z0-9_]*\.[a-z][a-z0-9_]*$")
INTERLOCK_CODE_RE = re.compile(r"^IL-[A-Z0-9][A-Z0-9_-]*$")
TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")
KEYWORDS = {"AND", "OR", "NOT"}


class Term:
    __slots__ = ("neg", "ref", "kind", "obj", "code")

    def __init__(self, neg: bool, ref: str):
        self.neg, self.ref = neg, ref
        self.kind, self.obj, self.code = classify(ref)

    def text(self) -> str:
        return ("NOT " if self.neg else "") + self.ref

    def __repr__(self):
        return f"Term({self.text()!r}, {self.kind}, {self.obj}, {self.code})"


class LogicError(ValueError):
    pass


def classify(ref: str) -> tuple[str, str | None, str | None]:
    """Reference text -> (kind, object reference (tag or TYPICAL.role) or state / interlock code, code).
    kind: alarm | threshold | switch | onoff | state | interlock."""
    if ref.lower().startswith("state:"):
        code = ref.split(":", 1)[1]
        if not code:
            raise LogicError(_("'{ref}': state reference without a state code (state:RUN)").format(ref=ref))
        return "state", code, None
    if ref.startswith("IL-"):
        if not INTERLOCK_CODE_RE.match(ref):
            raise LogicError(_("'{ref}': interlock codes are IL- followed by uppercase letters, digits, _ or -").format(ref=ref))
        return "interlock", ref, None
    parts = ref.split(".")
    if TAG_RE.match(parts[0]):
        obj, rest = parts[0], parts[1:]
    elif len(parts) >= 2 and TYPICAL_ROLE_RE.match(parts[0] + "." + parts[1]):
        obj, rest = parts[0] + "." + parts[1], parts[2:]
    else:
        raise LogicError(_("'{ref}': not a 15P tag, a TYPICAL.role, state:CODE or IL-code").format(ref=ref))
    if not rest:
        return "switch", obj, None
    if len(rest) > 1:
        raise LogicError(_("'{ref}': too many parts (TAG.HH, TAG.CODE, TAG.on)").format(ref=ref))
    suffix = rest[0]
    if suffix in ALARM_TYPES:
        return "alarm", obj, suffix
    if suffix.lower() in ONOFF_ALIASES:
        return "onoff", obj, ONOFF_ALIASES[suffix.lower()]
    if re.match(r"^[A-Z][A-Z0-9_]*$", suffix):
        return "threshold", obj, suffix
    raise LogicError(_("'{ref}': suffix '{suffix}' is not an alarm type (LL L H HH), a threshold code (UPPERCASE) or on/off").format(ref=ref, suffix=suffix))


def parse(text: str) -> list[list[Term]]:
    """Logic text -> [[Term, ...] (ORed), ...] (ANDed). Raises LogicError with a readable message."""
    tokens = TOKEN_RE.findall(text or "")
    if not tokens:
        raise LogicError(_("empty logic"))
    groups: list[list[Term]] = []
    i = 0

    def term_at(j):
        neg = False
        if j < len(tokens) and tokens[j].upper() == "NOT":
            neg, j = True, j + 1
        if j >= len(tokens) or tokens[j] in ("(", ")") or tokens[j].upper() in KEYWORDS:
            raise LogicError(_("term expected at position {pos} of '{text}'").format(pos=j + 1, text=text))
        return Term(neg, tokens[j]), j + 1

    while True:
        if i < len(tokens) and tokens[i] == "(":
            j = i + 1
            group = []
            t, j = term_at(j)
            group.append(t)
            while j < len(tokens) and tokens[j].upper() == "OR":
                t, j = term_at(j + 1)
                group.append(t)
            if j < len(tokens) and tokens[j].upper() == "AND":
                raise LogicError(_("AND inside parentheses in '{text}': only OR is allowed in a group — deeper logic goes in another interlock used as a term").format(text=text))
            if j >= len(tokens) or tokens[j] != ")":
                raise LogicError(_("')' expected in '{text}'").format(text=text))
            i = j + 1
        else:
            t, i = term_at(i)
            group = [t]
            # a bare 'A OR B' with no AND at all is accepted as one group
            while i < len(tokens) and tokens[i].upper() == "OR":
                if groups:
                    raise LogicError(_("mixed AND / OR without parentheses in '{text}': write A AND (B OR C)").format(text=text))
                t, i = term_at(i + 1)
                group.append(t)
        groups.append(group)
        if i >= len(tokens):
            break
        if tokens[i].upper() == "AND":
            if len(group) > 1 and tokens[i - 1] != ")":
                raise LogicError(_("mixed AND / OR without parentheses in '{text}': write A AND (B OR C)").format(text=text))
            i += 1
            continue
        if tokens[i].upper() == "OR":
            raise LogicError(_("mixed AND / OR without parentheses in '{text}': write A AND (B OR C)").format(text=text))
        raise LogicError(_("unexpected '{token}' in '{text}'").format(token=tokens[i], text=text))
    seen = set()
    for g in groups:
        for t in g:
            if t.ref in seen:
                raise LogicError(_("'{ref}' appears twice in '{text}'").format(ref=t.ref, text=text))
            seen.add(t.ref)
    return groups


def text(groups: list[list[Term]]) -> str:
    """Structure -> canonical text."""
    parts = []
    for g in groups:
        s = " OR ".join(t.text() for t in g)
        parts.append(f"({s})" if len(g) > 1 else s)
    return " AND ".join(parts)


def refs(groups: list[list[Term]]) -> list[Term]:
    return [t for g in groups for t in g]


def evaluate(groups: list[list[Term]], values: dict[str, bool]) -> bool:
    """Truth value of the logic for given term values {ref: bool} (truth tables)."""
    return all(any(values[t.ref] != t.neg for t in g) for g in groups)


def from_trips(causes: list[list[Term]]) -> list[list[Term]]:
    """The causes that stop the target (any one of them does; the terms of a cause hold together) -> the condition that lets it run:
    not (A or (B and C)) = NOT A AND (NOT B OR NOT C)."""
    return [[Term(not t.neg, t.ref) for t in cause] for cause in causes]


def in_words(groups: list[list[Term]]) -> tuple[list[str], list[str]]:
    """(the conditions that must all hold for the target to leave its safe state, the causes any one of which brings it back)."""
    keep = [" OR ".join(t.text() for t in g) for g in groups]
    stop = [" AND ".join(Term(not t.neg, t.ref).text() for t in g) for g in groups]
    return keep, stop
