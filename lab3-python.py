# MPLT Lab 3 - 01 INTERPRETER: write evaluate() and run()      (35 min)   Python version
#
# The same lab as 01_minilang_interpreter.ts, in Python. Solve one of the two files, not both.
# You get the Lab 2 parser, extended with let (Lecture 6), and the type checker with T-Let (Lecture 4). Both work.
# Your job: the second operation on the same tree. check() answers "what type, for every run".
# evaluate() answers "what value, for this run". Then run() = parse, check, evaluate.
#
# Run it:  python3 01_minilang_interpreter.py       (Python 3.10 or newer: the code uses match)
# The tests at the bottom print one line per step. You are done when the last line is: DONE
#
#   Step 1  Literals, variables, arithmetic, comparison: E-Int, E-Str, E-Var, E-Add, E-Sub, E-Mul, E-Gt.
#           A wrong tag at run time is not a CheckError: it is Stuck (no rule applies). as_int and as_bool
#           are given and raise Stuck. Never let the host language decide: "3" * 2 is "33" in Python and
#           True + 1 is 2, because bool is a subclass of int. Both are Stuck in MiniLang.
#   Step 2  if: E-IfTrue and E-IfFalse. Exactly one branch is evaluated; the other stays in the tree untouched.
#   Step 3  let: E-Let. The initializer runs in the outer E, the body in a fresh copy {**env, name: v}.
#           E itself must not change.
#   Step 4  run(src): parse, then check, then evaluate. Each stage has its own exception class, and a failure
#           stops the pipeline: evaluate never starts for a rejected program.
#
# Rules: do not edit anything below the INSTRUCTOR ZONE line. No Any, no cast(), no "# type: ignore".

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable, Literal, NoReturn

# =====================================================================================
# STUDENT ZONE
# =====================================================================================

# ---------- Grammar (EBNF). Lab 2, plus let ----------
#   expr    = "let" IDENT "=" expr "in" expr
#           | "if" expr "then" expr "else" expr
#           | compare ;
#   compare = sum [ ">" sum ] ;
#   sum     = term { ("+" | "-") term } ;
#   term    = primary { "*" primary } ;
#   primary = INT | STRING | IDENT | "(" expr ")" ;
#
# Pipeline:  source text --tokenize--> list[Token] --parse--> Expr --check--> Type
#                                                                  \--evaluate--> Value      (today)


# ---------- AST: one class per kind. Together they are the algebraic data type Expr (Lecture 5) ----------
@dataclass(frozen=True)
class Int:
    value: int


@dataclass(frozen=True)
class Str:
    value: str


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Add:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Sub:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Mul:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Gt:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class If:
    cond: Expr
    then: Expr
    else_: Expr


@dataclass(frozen=True)
class Let:
    name: str
    value: Expr
    body: Expr


Expr = Int | Str | Var | Add | Sub | Mul | Gt | If | Let


# ---------- Lexer (Lab 2, plus "=" and the keywords let, in) ----------
@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    pos: int


class ParseError(Exception):
    pass


RULES: list[tuple[str, re.Pattern[str]]] = [
    ("ws", re.compile(r"\s+")),
    ("int", re.compile(r"[0-9]+")),
    ("ident", re.compile(r"[A-Za-z_]\w*")),
    ("str", re.compile(r'"[^"]*"')),
    ("+", re.compile(r"\+")),
    ("-", re.compile(r"-")),
    ("*", re.compile(r"\*")),
    (">", re.compile(r">")),
    ("=", re.compile(r"=")),
    ("(", re.compile(r"\(")),
    (")", re.compile(r"\)")),
]
KW = {"if", "then", "else", "let", "in"}


def tokenize(src: str) -> list[Token]:
    out: list[Token] = []
    pos = 0
    while pos < len(src):
        t = match_at(src, pos)
        if t.kind != "ws":
            out.append(t)
        pos += len(t.text)
    out.append(Token("eof", "", pos))
    return out


def match_at(src: str, pos: int) -> Token:
    for kind, rx in RULES:
        m = rx.match(src, pos)  # anchored at pos
        if m is None:
            continue
        text = m.group(0)
        k = text if kind == "ident" and text in KW else kind
        return Token(k, text, pos)
    raise ParseError(f"bad character '{src[pos]}' at {pos}")


# ---------- Parser (Lab 2 solution, plus let) ----------
class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.i = 0

    def peek(self) -> Token:
        return self.tokens[self.i]

    def next(self) -> Token:
        t = self.tokens[self.i]
        self.i += 1
        return t

    def expect(self, kind: str) -> Token:
        t = self.next()
        if t.kind != kind:
            raise ParseError(f"expected {kind} at {t.pos}")
        return t


def parse(src: str) -> Expr:
    p = Parser(tokenize(src))
    e = parse_expr(p)
    p.expect("eof")
    return e


# expr = "let" IDENT "=" expr "in" expr | "if" expr "then" expr "else" expr | compare ;
def parse_expr(p: Parser) -> Expr:
    if p.peek().kind == "let":
        p.next()
        name = p.expect("ident").text
        p.expect("=")
        value = parse_expr(p)
        p.expect("in")
        return Let(name, value, parse_expr(p))
    if p.peek().kind != "if":
        return parse_compare(p)
    p.next()
    cond = parse_expr(p)
    p.expect("then")
    then = parse_expr(p)
    p.expect("else")
    return If(cond, then, parse_expr(p))


# compare = sum [ ">" sum ] ;
def parse_compare(p: Parser) -> Expr:
    left = parse_sum(p)
    if p.peek().kind != ">":
        return left
    p.next()
    return Gt(left, parse_sum(p))


# sum = term { ("+" | "-") term } ;
def parse_sum(p: Parser) -> Expr:
    left = parse_term(p)
    while p.peek().kind in ("+", "-"):
        op = p.next().kind
        right = parse_term(p)
        left = Add(left, right) if op == "+" else Sub(left, right)
    return left


# term = primary { "*" primary } ;
def parse_term(p: Parser) -> Expr:
    left = parse_primary(p)
    while p.peek().kind == "*":
        p.next()
        left = Mul(left, parse_primary(p))
    return left


# primary = INT | STRING | IDENT | "(" expr ")" ;
def parse_primary(p: Parser) -> Expr:
    t = p.next()
    match t.kind:
        case "int":
            return Int(int(t.text))
        case "str":
            return Str(t.text[1:-1])
        case "ident":
            return Var(t.text)
        case "(":
            e = parse_expr(p)
            p.expect(")")
            return e
        case _:
            raise ParseError(f"unexpected {t.kind} at {t.pos}")


# ---------- Static semantics:  Γ ⊢ e : T   (Lab 1 and Lab 2 rules, plus T-Let) ----------
Type = Literal["int", "string", "bool"]
Env = dict[str, Type]  # Γ: name → type


class CheckError(Exception):
    pass


def assert_never(x: NoReturn) -> NoReturn:
    raise AssertionError(f"no case for: {x!r}")


def check(e: Expr, env: Env) -> Type:
    match e:
        case Int():  # T-Int
            return "int"
        case Str():  # T-Str
            return "string"
        case Var(name):  # T-Var
            t = env.get(name)
            if t is None:
                raise CheckError(f"unbound variable '{name}'")
            return t
        case Add(left, right):  # T-Add-Int and T-Add-Str
            l = check(left, env)
            r = check(right, env)
            if l == "int" and r == "int":
                return "int"
            if l == "string" and r == "string":
                return "string"
            raise CheckError(f"'+' needs int + int or string + string, got {l} + {r}")
        case Sub(left, right) | Mul(left, right):  # T-Sub and T-Mul
            l = check(left, env)
            r = check(right, env)
            op = "sub" if isinstance(e, Sub) else "mul"
            if l != "int" or r != "int":
                raise CheckError(f"'{op}' needs int, int, got {l}, {r}")
            return "int"
        case Gt(left, right):  # T-Gt
            l = check(left, env)
            r = check(right, env)
            if l != "int" or r != "int":
                raise CheckError(f"'>' needs int > int, got {l} > {r}")
            return "bool"
        case If(cond, then, else_):  # T-If: both branches, one common type
            c = check(cond, env)
            if c != "bool":
                raise CheckError(f"if condition must be bool, got {c}")
            t1 = check(then, env)
            t2 = check(else_, env)
            if t1 != t2:
                raise CheckError(f"if branches differ: then is {t1}, else is {t2}")
            return t1
        case Let(name, value, body):  # T-Let: initializer in Γ, body in Γ, x : T1
            t1 = check(value, env)
            return check(body, {**env, name: t1})
        case _:
            assert_never(e)


# ---------- Dynamic semantics:  E ⊢ e ⇓ v   (Lecture 6) ----------
Value = int | str | bool  # int, string, bool at run time
VEnv = dict[str, Value]  # E: name → value


class Stuck(Exception):  # no evaluation rule applies
    pass


# The tag of a value, in MiniLang's words. bool is tested first: in Python, bool is a subclass of int.
def tag(v: Value) -> Type:
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    return "string"


# Dynamic tag checks. They keep Python's own rules ("3" * 2, True + 1, if 1:) out of MiniLang.
def as_int(v: Value) -> int:
    if type(v) is not int:
        raise Stuck(f"expected int, got {tag(v)} {v!r}")
    return v


def as_bool(v: Value) -> bool:
    if type(v) is not bool:
        raise Stuck(f"expected bool, got {tag(v)} {v!r}")
    return v


# Marks a step you have not written yet. Replace every todo(...) with real code.
def todo(step: str) -> NoReturn:
    raise NotImplementedError(f"TODO {step}")


# One evaluation rule is one case. Two cases are given; the rest are yours.
def evaluate(e: Expr, env: VEnv) -> Value:
    match e:
        case Int(value):  # E-Int: a literal evaluates to itself
            return value
        case Str(value):  # E-Str
            return value
        case Var(name):  # E-Var: look the name up in E
            v = env.get(name)
            if v is None:
                raise Stuck(f"unbound variable '{name}'")
            return v
        case Add(left, right):  # E-Add: int + int, or string + string. Anything else: raise Stuck(...). Use type(x) is int, not isinstance
            l = evaluate(left, env)
            r = evaluate(right, env)
            if type(l) is int and type(r) is int:
                return l + r
            if type(l) is str and type(r) is str:
                return l + r
            raise Stuck(f"'+' needs int + int or string + string, got {tag(l)} + {tag(r)}")
        case Sub(left, right):  # E-Sub: as_int(...) - as_int(...)
            return as_int(evaluate(left, env)) - as_int(evaluate(right, env))
        case Mul(left, right):  # E-Mul
            return as_int(evaluate(left, env)) * as_int(evaluate(right, env))
        case Gt(left, right):  # E-Gt: the result is a bool
            return as_int(evaluate(left, env)) > as_int(evaluate(right, env))
        case If(cond, then, else_):  # E-IfTrue / E-IfFalse: evaluate the condition, then exactly one branch
            if as_bool(evaluate(cond, env)):
                return evaluate(then, env)
            return evaluate(else_, env)
        case Let(name, value, body):  # E-Let: initializer in env, body in a fresh copy of env
            v = evaluate(value, env)
            return evaluate(body, {**env, name: v})
        case _:
            assert_never(e)


# Step 4. The three stages, each with its own empty environment: {} for Γ, {} for E.
def run(src: str) -> Value:
    e = parse(src)
    check(e, {})
    return evaluate(e, {})


# =====================================================================================
# INSTRUCTOR ZONE: DO NOT EDIT BELOW THIS LINE. These tests decide when a step is done.
# =====================================================================================


# show() prints a tree with full parentheses, for example ((1 + 2) > 3).
def show(e: Expr) -> str:
    match e:
        case Int(v):
            return str(v)
        case Str(v):
            return json.dumps(v)
        case Var(n):
            return n
        case Add(l, r):
            return f"({show(l)} + {show(r)})"
        case Sub(l, r):
            return f"({show(l)} - {show(r)})"
        case Mul(l, r):
            return f"({show(l)} * {show(r)})"
        case Gt(l, r):
            return f"({show(l)} > {show(r)})"
        case If(c, t, f):
            return f"(if {show(c)} then {show(t)} else {show(f)})"
        case Let(n, v, b):
            return f"(let {n} = {show(v)} in {show(b)})"
        case _:
            assert_never(e)


# Names an outcome: the value (as JSON, so "Ada" keeps its quotes), or the class of the exception.
def describe(f: Callable[[], Value]) -> str:
    try:
        return json.dumps(f())
    except CheckError as err:
        return f"CheckError: {err}"
    except Stuck as err:
        return f"Stuck: {err}"
    except ParseError as err:
        return f"ParseError: {err}"
    except Exception as err:
        return f"Error: {err}"


def is_stuck(f: Callable[[], Value]) -> tuple[bool, str]:
    try:
        return False, "no error, value " + json.dumps(f())
    except Stuck as err:
        return True, f"Stuck: {err}"
    except CheckError as err:
        return False, f"CheckError: {err}"
    except Exception as err:
        return False, f"Error: {err}"


# ---------- Try it (edit freely) ----------
try_it = 'let age = 20 in let name = "Ada" in if age > 18 then name else "minor"'
print("tree:  ", show(parse(try_it)))
print("type:  ", describe(lambda: check(parse(try_it), {})))
print("value: ", describe(lambda: evaluate(parse(try_it), {})))
print()


@dataclass(frozen=True)
class Row:
    group: str
    src: str
    expect: str  # "value": evaluate gives want | "stuck": evaluate raises Stuck | "run": run gives want | "run_fails": run fails, message starts with want
    want: Value | None = None


# E for the evaluate tests. Lab 2 checked under Γ = { x: int, age: int, name: string };
# the same names now carry values instead of types.
RHO: VEnv = {"x": 10, "age": 20, "name": "Ada"}

TESTS: list[Row] = [
    # Step 1: literals, variables, arithmetic, comparison. Evaluated directly, no checker in front.
    Row("STEP 1", "42", "value", 42),
    Row("STEP 1", '"hi"', "value", "hi"),
    Row("STEP 1", "x", "value", 10),
    Row("STEP 1", "x + 5", "value", 15),
    Row("STEP 1", 'name + "!"', "value", "Ada!"),
    Row("STEP 1", "8 - 3 - 2", "value", 3),
    Row("STEP 1", "1 + 2 * 3", "value", 7),
    Row("STEP 1", "age > 18", "value", True),
    Row("STEP 1", "2 * 3 > 7", "value", False),
    Row("STEP 1", "y + 1", "stuck"),
    Row("STEP 1", "name + 1", "stuck"),  # Python would raise TypeError, which is not Stuck
    Row("STEP 1", '"3" * 2', "stuck"),  # Python would say "33"
    Row("STEP 1", "name > 1", "stuck"),
    Row("STEP 1", "1 - (2 > 1)", "stuck"),  # Python would say 0
    Row("STEP 1", "(1 > 0) + 1", "stuck"),  # Python would say 2: bool is a subclass of int
    # Step 2: if evaluates the condition and exactly one branch.
    Row("STEP 2", 'if age > 18 then name else "minor"', "value", "Ada"),
    Row("STEP 2", 'if age > 30 then name else "minor"', "value", "minor"),
    Row("STEP 2", 'if 2 > 1 then 1 else "a" * 2', "value", 1),  # the else branch has no rule, and is never visited
    Row("STEP 2", 'if 1 > 2 then "a" * 2 else 0', "value", 0),
    Row("STEP 2", 'if 1 > 2 then 1 else "a" * 2', "stuck"),  # now it is visited
    Row("STEP 2", "if 1 then 2 else 3", "stuck"),  # Python would say 2
    Row("STEP 2", 'if age > 18 then 1 else "one"', "value", 1),  # ill-typed, but the evaluator does not care
    # Step 3: let binds in a fresh copy of E. The outer E is unchanged.
    Row("STEP 3", "let y = 5 in y * 2", "value", 10),
    Row("STEP 3", "let y = 5 in y + x", "value", 15),
    Row("STEP 3", "let x = 1 in x", "value", 1),  # shadows x = 10
    Row("STEP 3", 'let x = 1 in let x = "s" in x + "!"', "value", "s!"),  # the newest binding wins
    Row("STEP 3", "let x = x * 2 in x", "value", 20),  # the initializer sees the OUTER x
    Row("STEP 3", "let x = 10 in (let x = x + 1 in x) + x", "value", 21),  # the trace from Lecture 6
    Row("STEP 3", "(let k = 2 in k) + k", "stuck"),  # k must not leak out of its let
    Row("STEP 3", "let k = 2 in (let k = k + 1 in k) + (let k = k * 10 in k)", "value", 23),
    Row("STEP 3", "let y = y in y", "stuck"),
    # Step 4: run = parse, check, evaluate. Empty environments. Each failure has its own class.
    Row("STEP 4", 'let age = 20 in let name = "Ada" in if age > 18 then name else "minor"', "run", "Ada"),
    Row("STEP 4", 'let age = 17 in let name = "Ada" in if age > 18 then name else "minor"', "run", "minor"),
    Row("STEP 4", "let x = 10 in (let x = x + 1 in x) + x", "run", 21),
    Row("STEP 4", "if 1 >", "run_fails", "ParseError: unexpected eof at 6"),  # a parse error stops everything
    Row("STEP 4", 'if 2 > 1 then 10 else "minor"', "run_fails", "CheckError: if branches differ"),  # would evaluate to 10; rejected anyway
    Row("STEP 4", '(if 2 > 1 then 10 else "minor") + 1', "run_fails", "CheckError: if branches differ"),  # never reaches evaluate
    Row("STEP 4", "x + 1", "run_fails", "CheckError: unbound variable 'x'"),  # run starts from {}: unbound is a CheckError here, not Stuck
    Row("STEP 4", '1 + "a"', "run_fails", "CheckError: '+' needs"),  # the checker gets there first
]


# Runs one row: (ok, expected, got). Every evaluate call gets its own copy of RHO.
def run_row(row: Row) -> tuple[bool, str, str]:
    if row.expect == "value":
        got = describe(lambda: evaluate(parse(row.src), dict(RHO)))
        want = json.dumps(row.want)
        return got == want, want, got
    if row.expect == "stuck":
        ok, got = is_stuck(lambda: evaluate(parse(row.src), dict(RHO)))
        return ok, "Stuck", got
    if row.expect == "run":
        got = describe(lambda: run(row.src))
        want = json.dumps(row.want)
        return got == want, want, got
    got = describe(lambda: run(row.src))
    prefix = str(row.want)
    return got.startswith(prefix), prefix + " ...", got


missing = 0
for g in ["STEP 1", "STEP 2", "STEP 3", "STEP 4"]:
    rows = [r for r in TESTS if r.group == g]
    results = [(r, run_row(r)) for r in rows]
    failing = [(r, res) for r, res in results if not res[0]]
    passed = len(rows) - len(failing)
    print(f"{'PASS' if not failing else 'FAIL'}  {g:<8} {passed}/{len(rows)}")
    missing += len(failing)
    for r, (_, expected, got) in failing[:3]:
        src = r.src if len(r.src) <= 44 else r.src[:41] + "..."
        print(f"      {json.dumps(src):<46} expected {expected}")
        print(f"      {'':<46} got      {got}")
    if len(failing) > 3:
        print(f"      ... and {len(failing) - 3} more")
print()
print("DONE" if missing == 0 else f"not yet ({missing} test(s) to go)")