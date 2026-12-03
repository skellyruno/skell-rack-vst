#!/usr/bin/env python3
"""Normalize JUCE-generated VST3 moduleinfo.json to strict JSON.

Only removes trailing commas outside string literals. Never changes the VST3
binary. Raises on malformed metadata and duplicate class IDs.
"""
import argparse
import json
import math
import re
from pathlib import Path


def unique_object(pairs):
    values = {}
    keys = set()
    for key, value in pairs:
        folded = key.casefold()
        if folded in keys:
            raise ValueError(f"Duplicate or case-colliding JSON key: {key!r}")
        keys.add(folded)
        values[key] = value
    return values


def reject_constant(value):
    raise ValueError(f"Non-finite JSON number: {value}")


def finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        reject_constant(value)
    return result


def strict_json(source):
    return json.loads(source, object_pairs_hook=unique_object,
                      parse_constant=reject_constant, parse_float=finite_float)


def validate_classes(data):
    classes = data.get("Classes") if isinstance(data, dict) else None
    if not isinstance(classes, list) or not classes:
        raise ValueError("VST3 moduleinfo must list at least one plugin class")
    ids = set()
    for entry in classes:
        cid = entry.get("CID") if isinstance(entry, dict) else None
        if not isinstance(cid, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", cid):
            raise ValueError("Invalid VST3 plugin class ID")
        if cid.casefold() in ids:
            raise ValueError("Duplicate plugin class IDs in VST3 moduleinfo")
        ids.add(cid.casefold())
    return len(ids)


def normalized_json(source: str) -> str:
    out = []
    quoted = False
    escaped = False
    for i, char in enumerate(source):
        if quoted:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
        if char == ",":
            j = i + 1
            while j < len(source) and source[j].isspace():
                j += 1
            previous = next((c for c in reversed(out) if not c.isspace()), "")
            if j < len(source) and source[j] in "}]" and previous and previous not in "[{,:":
                continue
        out.append(char)
    fixed = "".join(out)
    strict_json(fixed)
    return fixed


def self_test() -> None:
    samples = [
        ('{"value":[1, 2,],"text":"literal ,} ,] here",}',
         {"value": [1, 2], "text": "literal ,} ,] here"}),
        ('{"nested":{"ok":true,},"empty":[],"quote":"a\\\" ,}",}',
         {"nested":{"ok":True},"empty":[],"quote":'a" ,}'}),
        ('{"valid":[1,2],"next":true}', {"valid":[1,2],"next":True}),
    ]
    for src, expected in samples:
        actual = json.loads(normalized_json(src))
        if actual != expected:
            raise AssertionError(f"metadata scanner changed valid data: {actual}")
    rejected = [
        '{"x":1,"x":2}', '{"nested":{"Key":1,"key":2}}',
        '{"x":NaN}', '{"x":Infinity}', '{"x":-Infinity}', '{"x":1e999}',
        '{"x":[,]}', '{,}', '{"x":[1,,]}',
    ]
    for source in rejected:
        try:
            normalized_json(source)
        except ValueError:
            continue
        raise AssertionError(f"invalid metadata accepted: {source}")
    cid = "0123456789ABCDEF" * 2
    if validate_classes({"Classes": [{"CID": cid}]}) != 1:
        raise AssertionError("valid class ID was not counted")
    for classes in ([{"CID": cid}, {"CID": cid.lower()}], [{"CID": "short"}], [None]):
        try:
            validate_classes({"Classes": classes})
        except ValueError:
            continue
        raise AssertionError(f"invalid class inventory accepted: {classes}")
    print("PASS: strict JSON metadata normalization self-test")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("moduleinfo", type=Path, nargs="?")
    cli.add_argument("--self-test", action="store_true")
    args = cli.parse_args()
    if args.self_test:
        self_test()
    if args.moduleinfo is None:
        if args.self_test:
            return
        cli.error("VST3 moduleinfo.json path is required")
    original = args.moduleinfo.read_text(encoding="utf-8-sig")
    normalized = normalized_json(original)
    class_count = validate_classes(strict_json(normalized))
    if normalized != original:
        args.moduleinfo.write_text(normalized, encoding="utf-8", newline="\n")
        print(f"Fixed strict JSON in {args.moduleinfo}")
    else:
        print(f"PASS: metadata already valid strict JSON: {args.moduleinfo}")
    print(f"PASS: {class_count} unique VST3 plugin classes")


if __name__ == "__main__":
    main()
