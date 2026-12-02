"""Informatica expression language → DuckDB SQL.

Three stages, no regex substitution:
  tokenize()  text → tokens
  Parser      tokens → AST (recursive descent, Informatica operator precedence)
  Translator  AST → SQL text, with type inference for the few places where
              the translation depends on the type (TRUNC, TO_CHAR, booleans).

Anything not implemented raises ``Unsupported``. The caller turns that into a
NULL column with an UNSUPPORTED marker; nothing is passed through silently.
See docs/05_expression_semantics.md for the per-function decisions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .model import Field
from .review import kind as datatype_kind
from .safety import has_jinja


class Unsupported(Exception):
    """An expression (or part of one) the converter does not translate."""


# ───────────────────────────── tokenizer ─────────────────────────────

@dataclass(frozen=True)
class Token:
    kind: str       # NUM, STR, ID, PARAM, OP, LP, RP, COMMA, STAR, EOF
    value: str
    pos: int


_DIGITS = "0123456789"
# ASCII only: a Unicode digit or letter must never reach the SQL text.
_NUMBER = re.compile(r"[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?|[0-9]+\.", re.ASCII)
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_$#]*", re.ASCII)
MAX_EXPRESSION_CHARS = 20_000      # input expression text
MAX_SQL_CHARS = 200_000            # one translated port, after inlining variables
MAX_DEPTH = 50                     # nesting levels (the sample uses 4); checked before Python's recursion limit

_OPERATORS = ["<>", "!=", "^=", "<=", ">=", "||", "=", "<", ">", "+", "-", "/", "%"]


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
        elif text.startswith("--", i) or text.startswith("//", i):     # comment to end of line
            while i < n and text[i] not in "\r\n":
                i += 1
        elif ch == "'":
            j, buf = i + 1, []
            while True:
                if j >= n:
                    raise Unsupported(f"unterminated string literal at {i}")
                if text[j] == "'":
                    if j + 1 < n and text[j + 1] == "'":           # '' is an escaped quote
                        buf.append("'")
                        j += 2
                        continue
                    break
                buf.append(text[j])
                j += 1
            tokens.append(Token("STR", "".join(buf), i))
            i = j + 1
        elif ch in _DIGITS or (ch == "." and i + 1 < n and text[i + 1] in _DIGITS):
            m = _NUMBER.match(text, i)
            tokens.append(Token("NUM", m.group(), i))
            i = m.end()
        elif text.startswith("$$", i):
            m = re.compile(r"\$\$[A-Za-z0-9_]+", re.ASCII).match(text, i)
            if m is None:
                raise Unsupported(f"malformed parameter at {i}")
            tokens.append(Token("PARAM", m.group(), i))
            i = m.end()
        elif ch.isascii() and (ch.isalpha() or ch == "_"):
            m = _WORD.match(text, i)
            tokens.append(Token("ID", m.group(), i))
            i = m.end()
        elif ch == "(":
            tokens.append(Token("LP", ch, i)); i += 1
        elif ch == ")":
            tokens.append(Token("RP", ch, i)); i += 1
        elif ch == ",":
            tokens.append(Token("COMMA", ch, i)); i += 1
        elif ch == "*":
            tokens.append(Token("STAR", ch, i)); i += 1
        else:
            op = next((o for o in _OPERATORS if text.startswith(o, i)), None)
            if op is None:
                raise Unsupported(f"unexpected character {ch!r} at {i}")
            tokens.append(Token("OP", op, i))
            i += len(op)
    tokens.append(Token("EOF", "", n))
    return tokens


# ───────────────────────────── AST ─────────────────────────────

@dataclass(frozen=True)
class Num:
    text: str

@dataclass(frozen=True)
class Str:
    value: str

@dataclass(frozen=True)
class Null:
    pass

@dataclass(frozen=True)
class Bool:
    value: bool

@dataclass(frozen=True)
class Ref:
    name: str

@dataclass(frozen=True)
class Param:
    name: str

@dataclass(frozen=True)
class Star:
    pass

@dataclass(frozen=True)
class Call:
    name: str           # upper case
    args: tuple

@dataclass(frozen=True)
class Unary:
    op: str             # "-", "+", "NOT"
    operand: object

@dataclass(frozen=True)
class Binary:
    op: str
    left: object
    right: object


# ───────────────────────────── parser ─────────────────────────────
# Informatica precedence, loosest first:
#   OR < AND < NOT < (= <> != ^=) < (< <= > >=) < || < (+ -) < (* / %) < unary +/-

class Parser:
    def __init__(self, text: str):
        self.text = text
        self.tokens = tokenize(text)
        self.i = 0
        self.depth = 0

    def peek(self) -> Token:
        return self.tokens[self.i]

    def take(self) -> Token:
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def expect(self, kind: str) -> Token:
        tok = self.take()
        if tok.kind != kind:
            raise Unsupported(f"expected {kind} at {tok.pos}, found {tok.value!r} in {self.text!r}")
        return tok

    def is_word(self, word: str) -> bool:
        t = self.peek()
        return t.kind == "ID" and t.value.upper() == word

    def parse(self):
        node = self.or_()
        if self.peek().kind != "EOF":
            raise Unsupported(f"unexpected {self.peek().value!r} at {self.peek().pos} in {self.text!r}")
        return node

    def or_(self):
        node = self.and_()
        while self.is_word("OR"):
            self.take()
            node = Binary("OR", node, self.and_())
        return node

    def and_(self):
        node = self.not_()
        while self.is_word("AND"):
            self.take()
            node = Binary("AND", node, self.not_())
        return node

    def not_(self):
        if self.is_word("NOT"):
            self.take()
            return Unary("NOT", self.not_())
        return self.equality()

    def _binary_level(self, ops, nxt):
        node = nxt()
        while self.peek().kind == "OP" and self.peek().value in ops:
            op = self.take().value
            node = Binary(op, node, nxt())
        return node

    def equality(self):
        return self._binary_level(("=", "<>", "!=", "^="), self.relational)

    def relational(self):
        return self._binary_level(("<", "<=", ">", ">="), self.concat)

    def concat(self):
        return self._binary_level(("||",), self.additive)

    def additive(self):
        return self._binary_level(("+", "-"), self.multiplicative)

    def multiplicative(self):
        node = self.unary()
        while (self.peek().kind == "OP" and self.peek().value in ("/", "%")) or self.peek().kind == "STAR":
            op = self.take().value
            node = Binary(op, node, self.unary())
        return node

    def unary(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise Unsupported(f"expression nested more than {MAX_DEPTH} levels")
        try:
            return self._unary()
        finally:
            self.depth -= 1

    def _unary(self):
        t = self.peek()
        if t.kind == "OP" and t.value in ("-", "+"):
            self.take()
            return Unary(t.value, self.unary())
        return self.primary()

    def primary(self):
        t = self.take()
        if t.kind == "NUM":
            return Num(t.value)
        if t.kind == "STR":
            return Str(t.value)
        if t.kind == "PARAM":
            return Param(t.value)
        if t.kind == "LP":
            node = self.or_()
            self.expect("RP")
            return node
        if t.kind == "ID":
            word = t.value.upper()
            if self.peek().kind == "LP":
                self.take()
                args = []
                if self.peek().kind == "STAR":
                    self.take()
                    args.append(Star())
                elif self.peek().kind != "RP":
                    args.append(self.or_())
                    while self.peek().kind == "COMMA":
                        self.take()
                        args.append(self.or_())
                self.expect("RP")
                return Call(word, tuple(args))
            if word == "NULL":
                return Null()
            if word in ("TRUE", "FALSE"):
                return Bool(word == "TRUE")
            return Ref(t.value)
        raise Unsupported(f"unexpected {t.value!r} at {t.pos} in {self.text!r}")


def parse_expression(text: str):
    if len(text) > MAX_EXPRESSION_CHARS:
        raise Unsupported(f"expression longer than {MAX_EXPRESSION_CHARS} characters")
    try:
        return Parser(text).parse()
    except RecursionError:
        raise Unsupported("expression nested too deeply") from None


def references(node) -> set[str]:
    """Upper-cased port names referenced anywhere in the AST."""
    if isinstance(node, Ref):
        return {node.name.upper()}
    if isinstance(node, Call):
        return set().union(*(references(a) for a in node.args)) if node.args else set()
    if isinstance(node, Unary):
        return references(node.operand)
    if isinstance(node, Binary):
        return references(node.left) | references(node.right)
    return set()


# ───────────────────────────── date masks ─────────────────────────────

_MASK_TOKENS = [("YYYY", "%Y"), ("HH24", "%H"), ("HH12", "%I"), ("MONTH", "%B"), ("MON", "%b"),
                ("YY", "%y"), ("RR", "%y"), ("MM", "%m"), ("DD", "%d"), ("HH", "%I"), ("MI", "%M"),
                ("SS", "%S"), ("DAY", "%A"), ("DY", "%a"), ("AM", "%p"), ("PM", "%p")]


def convert_date_mask(mask: str) -> str:
    """Informatica date format string → strftime/strptime format."""
    out, i, upper = [], 0, mask.upper()
    while i < len(mask):
        for token, fmt in _MASK_TOKENS:
            if upper.startswith(token, i):
                out.append(fmt)
                i += len(token)
                break
        else:
            ch = mask[i]
            if ch.isalpha():
                raise Unsupported(f"date format element at {mask[i:]!r} in mask {mask!r}")
            out.append("%%" if ch == "%" else ch)
            i += 1
    return "".join(out)


_TRUNC_UNITS = {"": "day", "DD": "day", "DDD": "day", "J": "day", "MM": "month", "MON": "month",
                "MONTH": "month", "YY": "year", "YYY": "year", "YYYY": "year", "Y": "year",
                "HH": "hour", "HH12": "hour", "HH24": "hour", "MI": "minute"}

_DATE_DIFF_SECONDS = {"DD": 86400, "DDD": 86400, "HH": 3600, "HH12": 3600, "HH24": 3600,
                      "MI": 60, "SS": 1}


def _sql_string(value: str) -> str:
    # dbt renders Jinja even inside SQL string literals, so a literal holding
    # Jinja delimiters could execute code at compile time: refuse it.
    if has_jinja(value):
        raise Unsupported("string literal contains Jinja delimiters ({{, {%, {#)")
    return "'" + value.replace("'", "''") + "'"


# ───────────────────────────── translator ─────────────────────────────

_AGGREGATES = {"SUM", "MAX", "MIN", "COUNT", "AVG"}
_STRING_1ARG = {"UPPER": "upper", "LOWER": "lower", "LTRIM": "ltrim", "RTRIM": "rtrim"}


class Translator:
    """Translate one AST to SQL.

    ref        port name (as written in the XML) → SQL for its value
    types      upper port name → Informatica/Oracle datatype
    params     $$NAME → SQL for the parameter value
    variables  upper variable-port name → AST of its expression (inlined)
    """

    def __init__(self, ref: Callable[[str], str] = lambda n: n.lower(),
                 types: dict[str, str] | None = None,
                 params: dict[str, str] | None = None,
                 variables: dict[str, object] | None = None,
                 allow_aggregates: bool = False):
        self.ref = ref
        self.types = {k.upper(): v for k, v in (types or {}).items()}
        self.params = {k.upper(): v for k, v in (params or {}).items()}
        self.param_types: dict[str, str] = {}
        self.param_errors: dict[str, str] = {}     # $$NAME → why it cannot be used
        self.variables = {k.upper(): v for k, v in (variables or {}).items()}
        self.allow_aggregates = allow_aggregates

    # --- type inference: "bool", "number", "text", "date", "null", "unknown" ---
    def kind(self, node) -> str:
        if isinstance(node, Num):
            return "number"
        if isinstance(node, Str):
            return "text"
        if isinstance(node, Null):
            return "null"
        if isinstance(node, Bool):
            return "bool"
        if isinstance(node, Param):
            return _kind_of(self.param_types.get(node.name.upper(), ""))
        if isinstance(node, Ref):
            name = node.name.upper()
            if name in self.variables:
                return self.kind(self.variables[name])
            return _kind_of(self.types.get(name, ""))
        if isinstance(node, Unary):
            return "bool" if node.op == "NOT" else "number"
        if isinstance(node, Binary):
            if node.op in ("AND", "OR", "=", "<>", "!=", "^=", "<", "<=", ">", ">="):
                return "bool"
            return "text" if node.op == "||" else "number"
        if isinstance(node, Call):
            f, a = node.name, node.args
            if f == "IIF":
                kinds = [self.kind(x) for x in a[1:]]
                return next((k for k in kinds if k != "null"), "null")
            if f == "ISNULL":
                return "bool"
            if f in ("SUM", "COUNT", "AVG", "DATE_DIFF"):
                return "number"
            if f in ("MAX", "MIN", "TRUNC"):
                return self.kind(a[0]) if a else "unknown"
            if f in _STRING_1ARG or f == "TO_CHAR":
                return "text"
            if f == "TO_DATE":
                return "date"
        return "unknown"

    # --- contexts ---
    def value(self, node) -> str:
        """SQL for a node used as a value (port output, function argument, arithmetic)."""
        sql = self.sql(node)
        if self.kind(node) == "bool":           # Informatica TRUE/FALSE are the integers 1/0
            return f"CAST({sql} AS INTEGER)"
        return sql

    def condition(self, node) -> str:
        """SQL for a node used as a condition (IIF, AND/OR/NOT, Filter, Router)."""
        k = self.kind(node)
        sql = self.sql(node)
        if k in ("bool", "null"):
            return sql
        if k == "number":                       # non-zero is TRUE, NULL stays NULL
            return f"({sql} <> 0)"
        raise Unsupported(f"a {k} value used as a condition")

    # --- nodes ---
    def sql(self, node) -> str:
        if isinstance(node, Num):
            return node.text
        if isinstance(node, Str):
            return _sql_string(node.value)
        if isinstance(node, Null):
            return "NULL"
        if isinstance(node, Bool):
            return "TRUE" if node.value else "FALSE"
        if isinstance(node, Param):
            name = node.name.upper()
            if name in self.param_errors:
                raise Unsupported(self.param_errors[name])
            if name not in self.params:
                raise Unsupported(f"mapping parameter {node.name} has no value")
            return self.params[name]
        if isinstance(node, Ref):
            name = node.name.upper()
            if name in self.variables:
                inlined = self.variables[name]
                if isinstance(inlined, Unsupported):
                    raise inlined
                out = f"({self.sql(inlined)})"      # value()/condition() wrap by kind
                if len(out) > MAX_SQL_CHARS:        # inlining can grow exponentially (v2 = v1 + v1 …)
                    raise Unsupported(f"expression larger than {MAX_SQL_CHARS} characters after inlining variables")
                return out
            if name not in self.types:
                raise Unsupported(f"unknown port {node.name}")
            return self.ref(node.name)
        if isinstance(node, Star):
            raise Unsupported("* outside COUNT(*)")
        if isinstance(node, Unary):
            if node.op == "NOT":
                return f"(NOT {self.condition(node.operand)})"
            return f"({node.op}{self.value(node.operand)})"
        if isinstance(node, Binary):
            return self.binary(node)
        if isinstance(node, Call):
            return self.call(node)
        raise Unsupported(f"node {node!r}")

    def binary(self, node: Binary) -> str:
        op = node.op
        if op in ("AND", "OR"):
            return f"({self.condition(node.left)} {op} {self.condition(node.right)})"
        if op == "||":
            # Informatica: NULL acts as '' unless both sides are NULL.
            a, b = self.value(node.left), self.value(node.right)
            return f"(CASE WHEN {a} IS NULL AND {b} IS NULL THEN NULL ELSE concat({a}, {b}) END)"
        sql_op = {"!=": "<>", "^=": "<>"}.get(op, op)
        return f"({self.value(node.left)} {sql_op} {self.value(node.right)})"

    def call(self, node: Call) -> str:
        f, args = node.name, node.args
        n = len(args)

        def need(*counts):
            if n not in counts:
                raise Unsupported(f"{f} with {n} argument(s)")

        if f == "IIF":
            need(2, 3)
            then_kind = self.kind(args[1])
            if n == 3:
                otherwise = self.value(args[2])
            elif then_kind in ("number", "bool"):
                otherwise = "0"                 # Informatica's default false value per type
            elif then_kind == "text":
                otherwise = "''"
            elif then_kind == "date":
                otherwise = "NULL"
            else:
                raise Unsupported("IIF with 2 arguments and an unknown result type")
            return f"(CASE WHEN {self.condition(args[0])} THEN {self.value(args[1])} ELSE {otherwise} END)"

        if f == "ISNULL":
            need(1)
            return f"({self.value(args[0])} IS NULL)"

        if f in _AGGREGATES:
            if not self.allow_aggregates:
                raise Unsupported(f"aggregate {f} outside an Aggregator")
            need(1)
            if isinstance(args[0], Star):
                if f != "COUNT":
                    raise Unsupported(f"{f}(*)")
                return "count(*)"
            return f"{f.lower()}({self.value(args[0])})"

        if f in _STRING_1ARG:
            need(1)
            return f"{_STRING_1ARG[f]}({self.value(args[0])})"

        if f == "TRUNC":
            need(1, 2)
            k = self.kind(args[0])
            if k == "date":
                unit = ""
                if n == 2:
                    if not isinstance(args[1], Str):
                        raise Unsupported("TRUNC with a non-literal format")
                    unit = args[1].value.upper()
                if unit not in _TRUNC_UNITS:
                    raise Unsupported(f"TRUNC format {unit!r}")
                return f"date_trunc('{_TRUNC_UNITS[unit]}', {self.value(args[0])})"
            if k == "number" and n == 1:
                return f"trunc({self.value(args[0])})"
            raise Unsupported(f"TRUNC of a {k} value with {n} argument(s)")

        if f == "TO_CHAR":
            need(1, 2)
            k = self.kind(args[0])
            if k == "date":
                mask = "MM/DD/YYYY HH24:MI:SS"
                if n == 2:
                    if not isinstance(args[1], Str):
                        raise Unsupported("TO_CHAR with a non-literal format")
                    mask = args[1].value
                return (f"strftime(CAST({self.value(args[0])} AS TIMESTAMP), "
                        f"{_sql_string(convert_date_mask(mask))})")
            if k == "number" and n == 1:
                return f"CAST({self.value(args[0])} AS VARCHAR)"
            raise Unsupported(f"TO_CHAR of a {k} value with {n} argument(s)")

        if f == "TO_DATE":
            need(1, 2)
            mask = "MM/DD/YYYY HH24:MI:SS"
            if n == 2:
                if not isinstance(args[1], Str):
                    raise Unsupported("TO_DATE with a non-literal format")
                mask = args[1].value
            return f"strptime({self.value(args[0])}, {_sql_string(convert_date_mask(mask))})"

        if f == "DATE_DIFF":
            need(3)
            if not isinstance(args[2], Str) or args[2].value.upper() not in _DATE_DIFF_SECONDS:
                raise Unsupported(f"DATE_DIFF unit {getattr(args[2], 'value', args[2])!r}")
            seconds = _DATE_DIFF_SECONDS[args[2].value.upper()]
            # Informatica returns d1 - d2 as a (possibly fractional) number of units.
            return (f"(date_diff('millisecond', CAST({self.value(args[1])} AS TIMESTAMP), "
                    f"CAST({self.value(args[0])} AS TIMESTAMP)) / {seconds * 1000}.0)")

        raise Unsupported(f"function {f}")


def _kind_of(datatype: str) -> str:
    k = datatype_kind(datatype)
    return {"date-time": "date"}.get(k, k)


def translate(text: str, **kwargs) -> str:
    """Translate one expression string to SQL (value context)."""
    t = Translator(**kwargs)
    return t.value(parse_expression(text))


def translate_condition(text: str, **kwargs) -> str:
    """Translate one expression string to SQL used as a condition."""
    t = Translator(**kwargs)
    return t.condition(parse_expression(text))


# ───────────────────────── parameters ─────────────────────────

def parameter_default(param: Field) -> tuple[str, str, str]:
    """$$NAME → (dbt var name, kind, default). The default is declared once under
    `vars:` in dbt_project.yml; values are validated because they end up in Jinja/YAML."""
    var = param.name.lstrip("$").lower()
    if not re.fullmatch(r"[a-z0-9_]+", var, re.ASCII):
        raise Unsupported(f"parameter name {param.name!r}")
    k = _kind_of(param.datatype)
    default = param.default.strip()
    if k == "date":
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(?: (\d{1,2}):(\d{2}):(\d{2}))?", default)
        if not m:
            raise Unsupported(f"parameter {param.name} default {default!r}")
        mo, d, y, hh, mi, ss = m.groups()
        return var, k, f"{y}-{int(mo):02d}-{int(d):02d} {int(hh or 0):02d}:{mi or '00'}:{ss or '00'}"
    if k == "number":
        if not re.fullmatch(r"-?\d+(\.\d+)?", default):
            raise Unsupported(f"parameter {param.name} default {default!r}")
        return var, k, default
    if not re.fullmatch(r"[A-Za-z0-9_ .:/-]*", default):
        raise Unsupported(f"parameter {param.name} default {default!r} (only letters, digits and _ .:/- are allowed)")
    return var, k, default


def parameter_sql(param: Field) -> str:
    """$$NAME → SQL reading the dbt var; the cast follows the datatype."""
    var, k, _ = parameter_default(param)
    if k == "date":
        return f"CAST('{{{{ var(\"{var}\") }}}}' AS TIMESTAMP)"
    if k == "number":
        return f"CAST('{{{{ var(\"{var}\") }}}}' AS DOUBLE)"
    return f"'{{{{ var(\"{var}\") }}}}'"


# ───────────────────────── ports of one transformation ─────────────────────────

@dataclass
class PortSQL:
    name: str
    sql: str | None           # None when unsupported
    reason: str = ""          # why it is unsupported


def translate_ports(fields: list[Field], ref: Callable[[str], str] = lambda n: n.lower(),
                    params: dict[str, str] | None = None,
                    param_types: dict[str, str] | None = None,
                    allow_aggregates: bool = False,
                    param_errors: dict[str, str] | None = None) -> dict[str, PortSQL]:
    """Translate the expression ports of one Expression/Aggregator.

    PowerCenter evaluates input ports, then variable ports in display order,
    then output ports. A variable that reads itself or a later variable reads
    the PREVIOUS row's value (cross-row state): that is reported as
    unsupported here. Earlier variables are inlined into later expressions.
    Returns one PortSQL per output port that has an expression (pure OUTPUT
    ports, not pass-through INPUT/OUTPUT ports).
    """
    types = {f.name.upper(): f.datatype for f in fields}
    variables: dict[str, object] = {}         # name → AST, or the Unsupported error
    var_names = [f.name.upper() for f in fields if f.is_variable]
    written = {f.name.upper(): f.name for f in fields}

    def make() -> Translator:
        t = Translator(ref, types, params, variables, allow_aggregates)
        t.param_types = {k.upper(): v for k, v in (param_types or {}).items()}
        t.param_errors = {k.upper(): v for k, v in (param_errors or {}).items()}
        return t

    for f in fields:
        if not f.is_variable:
            continue
        name = f.name.upper()
        try:
            ast = parse_expression(f.expression)
            later = (references(ast) & set(var_names)) - set(variables)
            if later:
                raise Unsupported(f"variable port {f.name} reads {', '.join(sorted(written[v] for v in later))} "
                                  "before it is set in this row (value from the previous row)")
            make().value(ast)                 # surface translation errors at the variable itself
            variables[name] = ast
        except Unsupported as e:
            variables[name] = e

    out: dict[str, PortSQL] = {}
    for f in fields:
        if not f.is_output or f.is_input or f.is_variable or not f.expression:
            continue
        try:
            out[f.name] = PortSQL(f.name, make().value(parse_expression(f.expression)))
        except Unsupported as e:
            out[f.name] = PortSQL(f.name, None, str(e))
    return out
