"""TOML loading for Python >= 3.9: stdlib `tomllib` (3.11+), else `tomli`, else a small built-in parser.

The fallback covers the subset agent-hq profiles use: [tables], [[arrays of tables]], dotted table headers and
dotted keys, basic and literal strings (single- and multi-line), integers, floats, booleans, arrays (also over several
lines, with comments) and inline tables. Dates are returned as plain strings.
"""
from __future__ import annotations

import re

try:  # pragma: no cover - depends on the interpreter
    import tomllib as _lib  # type: ignore
except ImportError:  # pragma: no cover
    try:
        import tomli as _lib  # type: ignore
    except ImportError:
        _lib = None


class TOMLDecodeError(ValueError):
    pass


def loads(text: str) -> dict:
    if _lib is not None:
        try:
            return _lib.loads(text)
        except _lib.TOMLDecodeError as e:
            raise TOMLDecodeError(str(e)) from e
    return _Parser(text).parse()


_BARE = re.compile(r"[A-Za-z0-9_-]+")
_NUM = re.compile(r"[+-]?[0-9A-Za-z_.:+-]+")
_ESC = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


class _Parser:
    def __init__(self, text: str):
        self.s = text.replace("\r\n", "\n")
        self.i = 0
        self.line = 1

    # -- low level -----------------------------------------------------------------------------------------------------
    def err(self, msg: str):
        raise TOMLDecodeError(f"{msg} (line {self.s.count(chr(10), 0, self.i) + 1})")

    def peek(self, n: int = 1) -> str:
        return self.s[self.i:self.i + n]

    def ws(self):
        while self.peek() in (" ", "\t") and self.peek():
            self.i += 1

    def comment(self):
        if self.peek() == "#":
            j = self.s.find("\n", self.i)
            self.i = len(self.s) if j < 0 else j

    def ws_nl(self):
        """Whitespace, newlines and comments (inside arrays)."""
        while True:
            self.ws()
            self.comment()
            if self.peek() == "\n":
                self.i += 1
            else:
                return

    def end_of_line(self):
        self.ws()
        self.comment()
        if self.peek() not in ("\n", ""):
            self.err(f"unexpected {self.peek()!r}")
        if self.peek():
            self.i += 1

    # -- document ------------------------------------------------------------------------------------------------------
    def parse(self) -> dict:
        root: dict = {}
        cur = root
        defined = set()
        while True:
            self.ws_nl()
            if not self.peek():
                return root
            if self.peek(2) == "[[":
                self.i += 2
                key = self.key()
                self.ws()
                if self.peek(2) != "]]":
                    self.err("expected ]]")
                self.i += 2
                parent = self.walk(root, key[:-1])
                arr = parent.setdefault(key[-1], [])
                if not isinstance(arr, list):
                    self.err(f"{'.'.join(key)} is not an array of tables")
                arr.append({})
                cur = arr[-1]
            elif self.peek() == "[":
                self.i += 1
                key = self.key()
                self.ws()
                if self.peek() != "]":
                    self.err("expected ]")
                self.i += 1
                if tuple(key) in defined:
                    self.err(f"table {'.'.join(key)} defined twice")
                defined.add(tuple(key))
                cur = self.walk(root, key)
            else:
                key = self.key()
                self.ws()
                if self.peek() != "=":
                    self.err("expected =")
                self.i += 1
                self.ws()
                val = self.value()
                tgt = self.walk(cur, key[:-1])
                if key[-1] in tgt:
                    self.err(f"key {'.'.join(key)} defined twice")
                tgt[key[-1]] = val
            self.end_of_line()

    def walk(self, d: dict, path: list) -> dict:
        for k in path:
            nxt = d.setdefault(k, {})
            if isinstance(nxt, list):
                if not nxt or not isinstance(nxt[-1], dict):
                    self.err(f"{k} is not a table")
                nxt = nxt[-1]
            if not isinstance(nxt, dict):
                self.err(f"{k} is not a table")
            d = nxt
        return d

    def key(self) -> list:
        parts = []
        while True:
            self.ws()
            c = self.peek()
            if c == '"':
                parts.append(self.basic())
            elif c == "'":
                parts.append(self.literal())
            else:
                m = _BARE.match(self.s, self.i)
                if not m:
                    self.err("expected a key")
                parts.append(m.group(0))
                self.i = m.end()
            self.ws()
            if self.peek() != ".":
                return parts
            self.i += 1

    # -- values --------------------------------------------------------------------------------------------------------
    def value(self):
        c = self.peek()
        if self.peek(3) == '"""':
            return self.multi('"""')
        if self.peek(3) == "'''":
            return self.multi("'''")
        if c == '"':
            return self.basic()
        if c == "'":
            return self.literal()
        if c == "[":
            return self.array()
        if c == "{":
            return self.inline_table()
        for word, val in (("true", True), ("false", False)):
            if self.s.startswith(word, self.i):
                self.i += len(word)
                return val
        m = _NUM.match(self.s, self.i)
        if not m:
            self.err("expected a value")
        raw = m.group(0)
        self.i = m.end()
        if self.peek() == " " and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):  # date-time with a space
            m2 = re.compile(r" \d{2}:\d{2}[0-9:.+Z-]*").match(self.s, self.i)
            if m2:
                raw += m2.group(0)
                self.i = m2.end()
        num = raw.replace("_", "")
        try:
            return int(num, 0) if num[:2].lower() in ("0x", "0o", "0b") else int(num)
        except ValueError:
            pass
        try:
            return float(num)
        except ValueError:
            return raw  # dates and times stay strings

    def basic(self) -> str:
        self.i += 1
        out = []
        while True:
            c = self.peek()
            if not c or c == "\n":
                self.err("unterminated string")
            self.i += 1
            if c == '"':
                return "".join(out)
            if c == "\\":
                out.append(self.escape())
            else:
                out.append(c)

    def escape(self) -> str:
        c = self.peek()
        self.i += 1
        if c in _ESC:
            return _ESC[c]
        if c in ("u", "U"):
            n = 4 if c == "u" else 8
            h = self.s[self.i:self.i + n]
            self.i += n
            return chr(int(h, 16))
        self.err(f"bad escape \\{c}")
        return ""

    def literal(self) -> str:
        j = self.s.find("'", self.i + 1)
        if j < 0 or "\n" in self.s[self.i:j]:
            self.err("unterminated string")
        val = self.s[self.i + 1:j]
        self.i = j + 1
        return val

    def multi(self, q: str) -> str:
        self.i += 3
        if self.peek() == "\n":
            self.i += 1
        j = self.s.find(q, self.i)
        if j < 0:
            self.err("unterminated string")
        raw = self.s[self.i:j]
        self.i = j + 3
        if q == "'''":
            return raw
        raw = re.sub(r"\\[ \t]*\n\s*", "", raw)  # line-ending backslash
        return re.sub(r"\\(u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|.)",
                      lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] in "uU" else _ESC.get(m.group(1), "\\" + m.group(1)),
                      raw)

    def array(self) -> list:
        self.i += 1
        out = []
        while True:
            self.ws_nl()
            if self.peek() == "]":
                self.i += 1
                return out
            out.append(self.value())
            self.ws_nl()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() != "]":
                self.err("expected , or ] in array")

    def inline_table(self) -> dict:
        self.i += 1
        out: dict = {}
        self.ws()
        if self.peek() == "}":
            self.i += 1
            return out
        while True:
            key = self.key()
            self.ws()
            if self.peek() != "=":
                self.err("expected = in inline table")
            self.i += 1
            self.ws()
            self.walk(out, key[:-1])[key[-1]] = self.value()
            self.ws()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() == "}":
                self.i += 1
                return out
            else:
                self.err("expected , or } in inline table")
