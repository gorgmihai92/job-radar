"""Minimal TOML writer for the files radar writes (facts.toml, config.toml). Python reads TOML
(tomllib) but cannot write it. Handles strings, numbers, booleans, lists, inline tables,
[tables] and [[arrays of tables]]; comments can be attached per key."""
import json
import re

_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


def key(k):
    return k if _BARE.match(k) else value(k)


def value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")  # JSON escapes are valid TOML; TOML also forbids DEL
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{key(k)} = {value(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"cannot write {type(v).__name__} to TOML")


def dumps(doc, comments=None, table_arrays=()):
    """doc: dict. Top-level scalars and lists first; then each dict as a [table] (its dict values become
    [table.sub] tables); then each key in table_arrays as [[array]] entries.
    Lists of dicts inside tables are written inline. comments: {"table.key": "text"} after that line."""
    comments = comments or {}
    out = []

    def line(path, k, v):
        c = comments.get(f"{path}.{k}" if path else k)
        out.append(f"{key(k)} = {value(v)}" + (f"   # {c}" if c else ""))

    for k, v in doc.items():
        if k not in table_arrays and not isinstance(v, dict):
            line("", k, v)
    for k, v in doc.items():
        if k in table_arrays or not isinstance(v, dict):
            continue
        plain = {sk: sv for sk, sv in v.items() if not isinstance(sv, dict)}
        if plain or all(not isinstance(sv, dict) for sv in v.values()):
            out.append(f"\n[{key(k)}]")
            for sk, sv in plain.items():
                line(k, sk, sv)
        for sk, sv in v.items():
            if isinstance(sv, dict):
                out.append(f"\n[{key(k)}.{key(sk)}]")
                for kk, vv in sv.items():
                    line(f"{k}.{sk}", kk, vv)
    for k in table_arrays:
        for item in doc.get(k, []):
            out.append(f"\n[[{key(k)}]]")
            for kk, vv in item.items():
                line(k, kk, vv)
    return "\n".join(out).lstrip("\n") + "\n"
