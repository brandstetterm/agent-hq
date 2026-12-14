"""_toml.py — small TOML reader for Python < 3.11 (no tomllib, no tomli installed).

Supports the subset the agent-hq profile uses: comments, [tables], [[arrays of tables]], dotted table names
and dotted keys, basic and literal strings (single- and multi-line), integers, floats, booleans, arrays
(multi-line, trailing comma, comments) and inline tables. Dates/times are rejected with a clear error.

API mirrors tomllib: `loads(text) -> dict`, `TOMLDecodeError` (a ValueError).
"""
from __future__ import annotations

import re
from typing import Any

__all__ = ["loads", "TOMLDecodeError"]

BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")
NUMBER = re.compile(r"[+-]?(?:0|[1-9](?:_?\d)*)(?:\.\d(?:_?\d)*)?(?:[eE][+-]?\d(?:_?\d)*)?")
DATE_LIKE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}")
ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


class TOMLDecodeError(ValueError):
    pass


class _Parser:
    def __init__(self, text: str):
        self.s = text.replace("\r\n", "\n")
        self.i = 0
        self.root: dict[str, Any] = {}
        self.defined: set[tuple] = set()  # explicitly defined [table] paths

    # ------------------------------------------------------------ basics

    def err(self, msg: str) -> TOMLDecodeError:
        line = self.s.count("\n", 0, self.i) + 1
        return TOMLDecodeError(f"{msg} (line {line})")

    def peek(self, n: int = 1) -> str:
        return self.s[self.i:self.i + n]

    def eof(self) -> bool:
        return self.i >= len(self.s)

    def skip_ws(self) -> None:
        while not self.eof() and self.s[self.i] in " \t":
            self.i += 1

    def skip_comment(self) -> None:
        if self.peek() == "#":
            while not self.eof() and self.s[self.i] != "\n":
                self.i += 1

    def skip_blank(self) -> None:
        """Whitespace, newlines and comments (inside arrays and between statements)."""
        while not self.eof():
            self.skip_ws()
            self.skip_comment()
            if self.peek() == "\n":
                self.i += 1
            else:
                break

    def expect(self, tok: str) -> None:
        if self.peek(len(tok)) != tok:
            raise self.err(f"expected '{tok}'")
        self.i += len(tok)

    def end_of_line(self) -> None:
        self.skip_ws()
        self.skip_comment()
        if not self.eof() and self.peek() != "\n":
            raise self.err("unexpected text after value")

    # ------------------------------------------------------------ document

    def parse(self) -> dict[str, Any]:
        current = self.root
        while True:
            self.skip_blank()
            if self.eof():
                return self.root
            if self.peek(2) == "[[":
                self.i += 2
                self.skip_ws()
                path = self.parse_key()
                self.skip_ws()
                self.expect("]]")
                self.end_of_line()
                parent = self.descend(path[:-1])
                arr = parent.setdefault(path[-1], [])
                if not isinstance(arr, list):
                    raise self.err(f"'{'.'.join(path)}' is not an array of tables")
                current = {}
                arr.append(current)
            elif self.peek() == "[":
                self.i += 1
                self.skip_ws()
                path = self.parse_key()
                self.skip_ws()
                self.expect("]")
                self.end_of_line()
                if tuple(path) in self.defined:
                    raise self.err(f"table [{'.'.join(path)}] defined twice")
                self.defined.add(tuple(path))
                current = self.descend(path)
            else:
                keys = self.parse_key()
                self.skip_ws()
                self.expect("=")
                self.skip_ws()
                value = self.parse_value()
                self.end_of_line()
                self.assign(current, keys, value)

    def descend(self, path: list[str]) -> dict[str, Any]:
        node = self.root
        for k in path:
            nxt = node.setdefault(k, {})
            if isinstance(nxt, list):
                if not nxt or not isinstance(nxt[-1], dict):
                    raise self.err(f"'{k}' is not a table")
                nxt = nxt[-1]
            if not isinstance(nxt, dict):
                raise self.err(f"'{k}' is not a table")
            node = nxt
        return node

    def assign(self, table: dict[str, Any], keys: list[str], value: Any) -> None:
        for k in keys[:-1]:
            nxt = table.setdefault(k, {})
            if not isinstance(nxt, dict):
                raise self.err(f"'{k}' is not a table")
            table = nxt
        if keys[-1] in table:
            raise self.err(f"duplicate key '{'.'.join(keys)}'")
        table[keys[-1]] = value

    # ------------------------------------------------------------ keys

    def parse_key(self) -> list[str]:
        keys = [self.simple_key()]
        while True:
            self.skip_ws()
            if self.peek() != ".":
                return keys
            self.i += 1
            self.skip_ws()
            keys.append(self.simple_key())

    def simple_key(self) -> str:
        c = self.peek()
        if c == '"':
            return self.basic_string()
        if c == "'":
            return self.literal_string()
        m = BARE_KEY.match(self.s, self.i)
        if not m:
            raise self.err("expected a key")
        self.i = m.end()
        return m.group(0)

    # ------------------------------------------------------------ values

    def parse_value(self) -> Any:
        c = self.peek()
        if self.peek(3) == '"""':
            return self.multiline_basic()
        if self.peek(3) == "'''":
            return self.multiline_literal()
        if c == '"':
            return self.basic_string()
        if c == "'":
            return self.literal_string()
        if c == "[":
            return self.array()
        if c == "{":
            return self.inline_table()
        for word, val in (("true", True), ("false", False)):
            if self.s.startswith(word, self.i) and not BARE_KEY.match(self.s, self.i + len(word)):
                self.i += len(word)
                return val
        if DATE_LIKE.match(self.s, self.i):
            raise self.err("dates and times are not supported")
        m = NUMBER.match(self.s, self.i)
        if m and m.group(0) not in ("+", "-"):
            self.i = m.end()
            txt = m.group(0).replace("_", "")
            return float(txt) if any(ch in txt for ch in ".eE") else int(txt)
        raise self.err("invalid value")

    def escape(self) -> str:
        self.i += 1  # backslash
        c = self.peek()
        if c in ESCAPES:
            self.i += 1
            return ESCAPES[c]
        if c in ("u", "U"):
            n = 4 if c == "u" else 8
            hexd = self.s[self.i + 1:self.i + 1 + n]
            if not re.fullmatch(r"[0-9A-Fa-f]{%d}" % n, hexd):
                raise self.err("invalid unicode escape")
            self.i += 1 + n
            return chr(int(hexd, 16))
        raise self.err(f"invalid escape '\\{c}'")

    def basic_string(self) -> str:
        self.expect('"')
        out = []
        while True:
            if self.eof() or self.peek() == "\n":
                raise self.err("unterminated string")
            c = self.peek()
            if c == '"':
                self.i += 1
                return "".join(out)
            if c == "\\":
                out.append(self.escape())
            else:
                out.append(c)
                self.i += 1

    def literal_string(self) -> str:
        self.expect("'")
        end = self.s.find("'", self.i)
        nl = self.s.find("\n", self.i)
        if end == -1 or (nl != -1 and nl < end):
            raise self.err("unterminated string")
        val = self.s[self.i:end]
        self.i = end + 1
        return val

    def multiline_basic(self) -> str:
        self.expect('"""')
        if self.peek() == "\n":
            self.i += 1
        out = []
        while True:
            if self.eof():
                raise self.err("unterminated multi-line string")
            if self.peek(3) == '"""':
                q = 3
                while q < 5 and self.s[self.i + q:self.i + q + 1] == '"':
                    q += 1  # up to two extra quotes belong to the content
                out.append('"' * (q - 3))
                self.i += q
                return "".join(out)
            c = self.peek()
            if c == "\\":
                if re.match(r"\\[ \t]*\n", self.s[self.i:]):  # line-ending backslash
                    self.i += 1
                    while not self.eof() and self.s[self.i] in " \t\n":
                        self.i += 1
                    continue
                out.append(self.escape())
            else:
                out.append(c)
                self.i += 1

    def multiline_literal(self) -> str:
        self.expect("'''")
        if self.peek() == "\n":
            self.i += 1
        end = self.s.find("'''", self.i)
        if end == -1:
            raise self.err("unterminated multi-line string")
        while self.s[end + 3:end + 4] == "'":
            end += 1
        val = self.s[self.i:end]
        self.i = end + 3
        return val

    def array(self) -> list[Any]:
        self.expect("[")
        out = []
        while True:
            self.skip_blank()
            if self.peek() == "]":
                self.i += 1
                return out
            out.append(self.parse_value())
            self.skip_blank()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() == "]":
                self.i += 1
                return out
            else:
                raise self.err("expected ',' or ']' in array")

    def inline_table(self) -> dict[str, Any]:
        self.expect("{")
        out: dict[str, Any] = {}
        self.skip_ws()
        if self.peek() == "}":
            self.i += 1
            return out
        while True:
            self.skip_ws()
            keys = self.parse_key()
            self.skip_ws()
            self.expect("=")
            self.skip_ws()
            self.assign(out, keys, self.parse_value())
            self.skip_ws()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() == "}":
                self.i += 1
                return out
            else:
                raise self.err("expected ',' or '}' in inline table")


def loads(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        raise TypeError("loads() expects str")
    return _Parser(text).parse()
