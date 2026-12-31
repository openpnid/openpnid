"""0.16.52 (issue #19): a number of the control model written as a reference — the value and the delay of a threshold, the starting
output of a setpoint can name a parameter or a setpoint instead of repeating its number, with a simple sum or difference:

    MOIST_DB             the parameter MOIST_DB of the same object (a threshold of kind parameter, in that state, else in state *)
    SP - MOIST_DB        the setpoint of the same object in that state, less the parameter
    30010TIC001.SP + 2   the setpoint of another object in that state, plus 2
    30010CALC001.DB      a parameter of another object
    role.SP, TYPICAL.role.SP  (0.17.6, issue #55) in a row of a typical: the object with that role in the same instance
    60                   a number, as before

The file keeps what was written; the database keeps the text (value_ref, delay_ref, starting_output_ref) and the number it gives,
worked out at every Load of the control model, so a parameter changed at start-up moves every number that names it. A reference that
names nothing is reported by the Load and by the Check; the row keeps 0 (or no delay, no starting output) until it is corrected.
"""

from __future__ import annotations

import re

from .i18n import _

TERM = re.compile(r"\s*([+-])?\s*([0-9A-Za-z][0-9A-Za-z_-]*(?:\.[A-Za-z_][A-Za-z0-9_]*){1,2}|\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?(?![A-Za-z_.])|[A-Za-z_][A-Za-z0-9_]*)\s*")


class RefError(ValueError):
    pass


def is_ref(v) -> bool:
    """A value that is a reference (a text that is not a number)."""
    if v is None or isinstance(v, bool) or isinstance(v, (int, float)):
        return False
    s = str(v).strip().replace(",", ".")
    try:
        float(s)
        return False
    except ValueError:
        return bool(s)


def parse(text: str) -> list[tuple[int, str]]:
    """[(sign, term)]: a number or a name (NAME, SP, TAG.SP, TAG.NAME); RefError when it does not read."""
    s, out, i = str(text).strip(), [], 0
    if not s:
        raise RefError(_("an empty reference"))
    while i < len(s):
        m = TERM.match(s, i)
        if not m or m.end() == i:
            raise RefError(_("'{text}' does not read at '{rest}': a parameter, SP, TAG.SP, TAG.PARAMETER, role.SP (in a typical), a number, with + or -").format(text=s, rest=s[i:]))
        sign = -1 if m.group(1) == "-" else 1
        if out and not m.group(1):
            raise RefError(_("'{text}': + or - between the terms").format(text=s))
        out.append((sign, m.group(2)))
        i = m.end()
    return out


def resolve(db, sid: int, state_id: int, text: str) -> float:
    """The number a reference gives for object `sid` in plant state `state_id`; RefError naming what is not there."""
    star = db.scalar("SELECT id FROM plant_state WHERE code = '*'")
    total = 0.0
    for sign, term in parse(text):
        try:
            total += sign * float(term.replace(",", "."))
            continue
        except ValueError:
            pass
        owner, name = sid, term
        if "." in term:
            tag, name = term.rsplit(".", 1)
            owner = None if "." in tag else db.scalar("SELECT sub_equipment_id FROM v_tag WHERE tag15p = ?", (tag,))
            if owner is None:
                owner = _by_role(db, sid, tag)
        if name.upper() == "SP":
            v = db.scalar("SELECT value FROM setpoint WHERE sub_equipment_id = ? AND state_id = ?", (owner, state_id))
            if v is None:
                raise RefError(_("{who} has no setpoint in this state").format(who=db.tag(owner)))
        else:
            v = db.scalar("SELECT value FROM threshold WHERE sub_equipment_id = ? AND code = ? AND kind = 'parameter' AND state_id = ?", (owner, name, state_id))
            if v is None and star is not None:
                v = db.scalar("SELECT value FROM threshold WHERE sub_equipment_id = ? AND code = ? AND kind = 'parameter' AND state_id = ?", (owner, name, star))
            if v is None:
                raise RefError(_("{name} is not a parameter of {who} (a threshold of kind parameter, in this state or in *)").format(name=name, who=db.tag(owner)))
        total += sign * float(v)
    return total


def _by_role(db, sid: int, ref: str) -> int:
    """0.17.6 (issue #55): role or TYPICAL.role — the object with that role in the instance of the typical that `sid` belongs to."""
    typ, _sep, role = ref.rpartition(".")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", role):
        raise RefError(_("'{tag}' is not a tag").format(tag=ref))
    eq = db.rows("SELECT e.id, e.typical_code FROM sub_equipment se JOIN equipment e ON e.id = se.equipment_id WHERE se.id = ?", (sid,))
    if not eq or not eq[0]["typical_code"]:
        raise RefError(_("'{ref}' names a role: only a row of a typical can (here write the tag)").format(ref=ref))
    if typ and typ != eq[0]["typical_code"]:
        raise RefError(_("'{ref}': {who} is in the typical {code}, not {other}").format(ref=ref, who=db.tag(sid), code=eq[0]["typical_code"], other=typ))
    owner = db.scalar("SELECT id FROM sub_equipment WHERE equipment_id = ? AND role = ? AND status = 'active'", (eq[0]["id"], role))
    if owner is None:
        raise RefError(_("the typical {code} has no object with the role {role}").format(code=eq[0]["typical_code"], role=role))
    return owner


def resolve_all(db, write: bool = True) -> list[str]:
    """Works out every reference of the control model into its number (thresholds after the setpoints and parameters they name);
    returns the problems, one sentence each, for the Load (write) and the Check (write=False: nothing changes)."""
    problems = []
    for r in db.rows("SELECT sub_equipment_id AS sid, state_id, code, value_ref, delay_ref FROM threshold WHERE value_ref IS NOT NULL OR delay_ref IS NOT NULL "
                     "ORDER BY kind = 'threshold', code"):
        for col, ref in (("value", r["value_ref"]), ("delay_s", r["delay_ref"])):
            if not ref:
                continue
            try:
                v = resolve(db, r["sid"], r["state_id"], ref)
            except RefError as e:
                v = 0.0 if col == "value" else None
                problems.append(_("threshold {tag}/{state}/{code}: {col} '{ref}' — {error}").format(
                    tag=db.tag(r["sid"]), state=db.scalar("SELECT code FROM plant_state WHERE id = ?", (r["state_id"],)), code=r["code"], col=col, ref=ref, error=e))
            if write:
                db.con.execute(f"UPDATE threshold SET {col} = ? WHERE sub_equipment_id = ? AND state_id = ? AND code = ?", (v, r["sid"], r["state_id"], r["code"]))
    for r in db.rows("SELECT sub_equipment_id AS sid, state_id, starting_output_ref AS ref FROM setpoint WHERE starting_output_ref IS NOT NULL"):
        try:
            v = resolve(db, r["sid"], r["state_id"], r["ref"])
        except RefError as e:
            v = None
            problems.append(_("setpoint {tag}/{state}: starting_output '{ref}' — {error}").format(
                tag=db.tag(r["sid"]), state=db.scalar("SELECT code FROM plant_state WHERE id = ?", (r["state_id"],)), ref=r["ref"], error=e))
        if write:
            db.con.execute("UPDATE setpoint SET starting_output = ? WHERE sub_equipment_id = ? AND state_id = ?", (v, r["sid"], r["state_id"]))
    return problems
