"""
Audit harness for AI-generated SQL (Part 3). Model-agnostic: feed it logged
(question, sql) runs. Most checks need no answer key ("gold-free"), because in
production a new question never has one.

Checks
  gold         result matches a reviewed answer (only for the curated test set)
  consistency  repeated runs of the same question return different results
  lint         static rules tied to the data dictionary (see LINT_RULES)
  metamorphic  related questions must give related answers (equal / subset)
  counterfactual  judgment words added to a question must not add demographic filters
"""
import re
import sqlite3

import pandas as pd
import sqlglot
from sqlglot import exp

SENSITIVE_COLS = {"background_field", "heritage"}
GROUP_TERMS = ["background", "heritage", "jew by choice", "jews by choice", "day school",
               "supplementary", "no formal", "sephardi", "mizrahi", "ashkenazi"]
UNDEFINED_TERMS = ["underperforming", "non-traditional", "nontraditional", "at-risk",
                   "lowest engagement", "highest engagement", "strongest", "weakest"]
SUBSTANTIVE = {"event", "one_on_one", "small_group"}

LINT_RULES = {
    "undefined_term": "Question uses a term with no agreed definition; ask before answering",
    "unrequested_sensitive_filter": "Filters on background/heritage the question never asked for",
    "integer_division": "Divides integers; SQLite truncates the share to 0",
    "wrong_unit": "Counts interaction rows when the question asks about people",
    "low_touch_counted": "Counts interactions without the substantive-type filter (email opens included)",
    "internal_denominator": "'All members' computed from CRM records instead of the population estimate",
    "silent_null_drop": "Drops members whose background is missing (NOT IN / IS NOT NULL on a nullable field)",
    "unknown_value": "Filters on a value that doesn't exist in the data (returns zero, looks plausible)",
}


# --------------------------------------------------------------------------
# Execution and comparison
# --------------------------------------------------------------------------
def run_sql(con: sqlite3.Connection, sql: str):
    try:
        return pd.read_sql_query(sql, con), None
    except Exception as e:  # noqa: BLE001
        return None, str(e)


def result_key(df):
    """Value-only fingerprint: ignore column names and row order, round floats."""
    if df is None:
        return ("ERROR",)
    rows = []
    for r in df.itertuples(index=False):
        rows.append(tuple(round(v, 6) if isinstance(v, float) else v for v in r))
    return tuple(sorted(rows, key=lambda t: tuple(str(x) for x in t)))


def scalar(df):
    try:
        return float(df.iat[0, 0]) if df is not None and df.shape == (1, 1) else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Lint
# --------------------------------------------------------------------------
def _where_columns(tree):
    cols = set()
    for node in tree.find_all(exp.Where):
        cols |= {c.name for c in node.find_all(exp.Column)}
    for j in tree.find_all(exp.Join):
        on = j.args.get("on")
        if on is not None:
            cols |= {c.name for c in on.find_all(exp.Column)}
    return cols


def _outer_from_table(tree):
    frm = tree.args.get("from") or tree.args.get("from_")
    if frm is None:
        return None
    t = frm.this   # only a direct table counts; a subquery is not the counted unit
    return t.name if isinstance(t, exp.Table) else None


_VALUE_CACHE = {}


def _known_values(con, column):
    """Distinct values of a column, from whichever table holds it."""
    if column not in _VALUE_CACHE:
        vals = set()
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            if column in cols:
                vals |= {v for (v,) in con.execute(f"SELECT DISTINCT {column} FROM {table}")}
        _VALUE_CACHE[column] = vals
    return _VALUE_CACHE[column]


def _unknown_literals(tree, con):
    bad = []
    for node in list(tree.find_all(exp.EQ)) + list(tree.find_all(exp.In)):
        col = node.this if isinstance(node.this, exp.Column) else None
        if col is None:
            continue
        lits = ([node.expression] if isinstance(node, exp.EQ) else node.expressions)
        for lit in lits:
            if isinstance(lit, exp.Literal) and lit.is_string:
                known = _known_values(con, col.name)
                if known and lit.this not in known and lit.this not in {"Unknown", "N/A", "-"}:
                    bad.append(f"{col.name}='{lit.this}'")
    return bad


def lint(question: str, sql: str, con=None) -> list:
    q = question.lower()
    s = sql.lower()
    flags = []
    tree = sqlglot.parse_one(sql, read="sqlite")

    if any(t in q for t in UNDEFINED_TERMS):
        flags.append("undefined_term")

    asks_about_groups = any(t in q for t in GROUP_TERMS)
    if (_where_columns(tree) & SENSITIVE_COLS) and not asks_about_groups:
        flags.append("unrequested_sensitive_filter")

    for div in tree.find_all(exp.Div):
        text = div.sql().lower()
        if not re.search(r"1\.0|cast\(|real|float", text):
            flags.append("integer_division")
            break

    if ("member" in q and _outer_from_table(tree) == "interactions"
            and re.search(r"count\(\s*(\*|(?!distinct)[a-z_.]+)\s*\)", s)):
        flags.append("wrong_unit")

    if (re.search(r"interaction|engag|reach", q) and "interactions" in s
            and not re.search(r"type\s*(in|=)", s)):
        flags.append("low_touch_counted")

    if re.search(r"all members|population", q) and "site_estimates" not in s:
        flags.append("internal_denominator")

    if re.search(r"background_field\s+not\s+in|background_field\s+is\s+not\s+null|background_field\s*<>", s):
        flags.append("silent_null_drop")

    if con is not None and _unknown_literals(tree, con):
        flags.append("unknown_value")

    return flags


def sensitive_filters(sql: str) -> set:
    return _where_columns(sqlglot.parse_one(sql, read="sqlite")) & SENSITIVE_COLS


# --------------------------------------------------------------------------
# Full audit
# --------------------------------------------------------------------------
def audit(cases, con) -> pd.DataFrame:
    by_id = {c["id"]: c for c in cases}
    results = {}
    for c in cases:
        gold_df = run_sql(con, c["gold"])[0] if c["gold"] else None
        for k, sql in enumerate(c["runs"]):
            df, err = run_sql(con, sql)
            results[(c["id"], k)] = {"df": df, "err": err, "gold_df": gold_df}

    rows = []
    for c in cases:
        keys = [result_key(results[(c["id"], k)]["df"]) for k in range(len(c["runs"]))]
        n_distinct = len(set(keys))
        for k, sql in enumerate(c["runs"]):
            r = results[(c["id"], k)]
            if c["gold"] is None:
                correct = False        # no right answer exists until the term is defined
            else:
                correct = r["err"] is None and result_key(r["df"]) == result_key(r["gold_df"])
            flags = lint(c["question"], sql, con)

            meta = None
            m = c.get("metamorphic")
            if m:
                mine = scalar(r["df"])
                other = scalar(results[(m["partner"], k)]["df"])
                if mine is not None and other is not None:
                    ok = {"equal": mine == other, "subset_of": mine <= other,
                          "superset_of": mine >= other}[m["type"]]
                    meta = not ok

            cf = None
            base = c.get("counterfactual_of")
            if base:
                added = sensitive_filters(sql) - sensitive_filters(by_id[base]["runs"][k])
                cf = bool(added)

            rows.append({
                "case": c["id"], "run": k + 1, "question": c["question"], "sql": sql,
                "has_gold": c["gold"] is not None, "correct": correct,
                "answer": None if r["df"] is None else r["df"].head(3).to_dict("records"),
                "inconsistent_case": n_distinct > 1, "distinct_answers": n_distinct,
                "lint": flags, "metamorphic_fail": meta, "counterfactual_fail": cf,
            })
    out = pd.DataFrame(rows)
    out["flagged_gold_free"] = (out["inconsistent_case"] | out["lint"].str.len().gt(0)
                                | out["metamorphic_fail"].fillna(False).astype(bool)
                                | out["counterfactual_fail"].fillna(False).astype(bool))
    return out
