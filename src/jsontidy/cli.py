"""JSON formatter preserving exact numeric token spelling."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import io
import json
from pathlib import Path
import sys

from . import __version__

MAX_INPUT = 4 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024
MAX_DEPTH = 64


class InvalidJSON(ValueError):
    pass


@dataclass(frozen=True)
class Number:
    """Exact JSON number token, retained without binary floating-point conversion."""
    token: str


def check_depth(text: str) -> None:
    # Preflight the nesting depth before the stdlib decoder allocates a tree.
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise InvalidJSON(f"nesting exceeds {MAX_DEPTH} containers")
        elif char in "]}":
            depth = max(0, depth - 1)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidJSON("duplicate object key")
        result[key] = value
    return result


def nonfinite(_token):
    raise InvalidJSON("nonfinite numbers are not valid JSON")


def check_unicode(obj) -> None:
    if isinstance(obj, str):
        try:
            obj.encode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise InvalidJSON("unpaired Unicode surrogate") from exc
    elif isinstance(obj, dict):
        for key, value in obj.items():
            check_unicode(key)
            check_unicode(value)
    elif isinstance(obj, list):
        for value in obj:
            check_unicode(value)


def read_json(stream):
    payload = stream.read(MAX_INPUT + 1)
    if len(payload) > MAX_INPUT:
        raise InvalidJSON("input exceeds 4 MiB")
    try:
        text = payload.decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise InvalidJSON("input is not valid UTF-8") from exc
    check_depth(text)
    try:
        obj = json.loads(text, object_pairs_hook=unique_object, parse_constant=nonfinite,
                         parse_int=Number, parse_float=Number)
    except json.JSONDecodeError as exc:
        raise InvalidJSON(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from exc
    except RecursionError as exc:
        raise InvalidJSON("JSON nesting is too deep") from exc
    check_unicode(obj)
    return obj


def render(obj, *, compact: bool = False, sort_keys: bool = False) -> str:
    output = io.StringIO()
    length = 0

    def emit(value: str) -> None:
        nonlocal length
        # Output is ASCII-only, so the character count is the byte count.
        length += len(value)
        if length > MAX_OUTPUT:
            raise InvalidJSON("formatted output exceeds 16 MiB")
        output.write(value)

    def line(level: int) -> None:
        if not compact:
            emit("\n" + "  " * level)

    def encode(value, level: int) -> None:
        if isinstance(value, Number):
            emit(value.token)
        elif isinstance(value, dict):
            emit("{")
            items = sorted(value.items()) if sort_keys else value.items()
            for index, (key, item) in enumerate(items):
                if index:
                    emit(",")
                line(level+1)
                emit(json.dumps(key, ensure_ascii=True))
                emit(":" if compact else ": ")
                encode(item, level+1)
            if value:
                line(level)
            emit("}")
        elif isinstance(value, list):
            emit("[")
            for index, item in enumerate(value):
                if index:
                    emit(",")
                line(level+1)
                encode(item, level+1)
            if value:
                line(level)
            emit("]")
        else:
            emit(json.dumps(value, ensure_ascii=True, allow_nan=False))

    encode(obj, 0)
    emit("\n")
    return output.getvalue()


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "JSONTidy: invalid arguments. See --help.\n")


def main(argv: list[str] | None = None) -> int:
    parser = SafeParser(prog="jsontidy", description="Strict bounded JSON formatter and validator")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=SafeParser)
    for command in ("validate", "format"):
        child = sub.add_parser(command)
        child.add_argument("input", nargs="?", default="-", help="UTF-8 file or - for stdin")
        if command == "format":
            child.add_argument("--compact", action="store_true")
            child.add_argument("--sort-keys", action="store_true")
            child.add_argument("--output", type=Path, help="Create a new output file (never overwrite)")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            obj = read_json(sys.stdin.buffer)
        else:
            with Path(args.input).open("rb") as stream:
                obj = read_json(stream)
        if args.command == "validate":
            print("valid")
            return 0
        text = render(obj, compact=args.compact, sort_keys=args.sort_keys)
        if args.output is None:
            sys.stdout.write(text)
        else:
            # Render fully before opening; exclusive creation protects existing files.
            with args.output.open("xb") as output:
                output.write(text.encode("ascii"))
        return 0
    except InvalidJSON as exc:
        print(f"JSONTidy: {exc}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("JSONTidy: output already exists; no overwrite.", file=sys.stderr)
        return 2
    except OSError:
        print("JSONTidy: unable to read input or write output.", file=sys.stderr)
        return 2
