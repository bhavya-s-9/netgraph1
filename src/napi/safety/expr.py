"""Tiny safe-expression DSL for safety constraints.

Avoids `eval` while supporting the subset documented in
`05-safety_constraints.md`:

- comparisons:    `lhs op rhs` where op ∈ {==, !=, <, <=, >, >=, in, not in}
- logical:        `and`, `or`, `not`, parentheses
- atoms:          dotted paths, literals (str, int, float, bool, list, None),
                  function calls
- function calls: `name(arg1, arg2, ...)` resolved against the
                  caller-supplied `functions` map

Implementation: tokenise → shunting-yard to RPN → evaluate. Closed over
the supplied context dict; no module imports inside the expression.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Mapping
from typing import Any

def evaluate_expression(
    clause: str,
    context: dict[str, Any],
    *,
    functions: dict[str, Callable[..., Any]] | None = None,
) -> Any:
    """Evaluate `clause` against `context` + optional named functions.

    Implementation uses Python's `ast` module to parse the expression
    safely and walks the AST, rejecting any node that isn't on the
    allowlist below. No attribute access on Python objects (only on the
    context dict via dotted-path resolution).
    """
    fns = functions or {}
    try:
        tree = ast.parse(clause, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"bad expression: {clause!r}: {e}") from e
    return _eval_node(tree.body, context, fns)


_NODE_HANDLERS: dict[type[ast.AST], str] = {
    ast.Constant: "_h_constant",
    ast.Name: "_h_name",
    ast.Attribute: "_h_attr",
    ast.UnaryOp: "_h_unary",
    ast.BoolOp: "_h_bool",
    ast.Compare: "_h_compare",
    ast.Call: "_h_call",
    ast.List: "_h_list",
    ast.Tuple: "_h_list",
}


def _eval_node(
    node: ast.AST,
    ctx: dict[str, Any],
    fns: dict[str, Callable[..., Any]],
) -> Any:
    handler_name = _NODE_HANDLERS.get(type(node))
    if handler_name is None:
        raise ValueError(f"unsupported node: {type(node).__name__}")
    return globals()[handler_name](node, ctx, fns)


def _h_constant(node: ast.Constant, _ctx: dict[str, Any],
                _fns: dict[str, Callable[..., Any]]) -> Any:
    return node.value


def _h_name(node: ast.Name, ctx: dict[str, Any],
            _fns: dict[str, Callable[..., Any]]) -> Any:
    return _resolve(node.id, ctx)


def _h_attr(node: ast.Attribute, ctx: dict[str, Any],
            _fns: dict[str, Callable[..., Any]]) -> Any:
    return _resolve_attr(node, ctx)


def _h_unary(node: ast.UnaryOp, ctx: dict[str, Any],
             fns: dict[str, Callable[..., Any]]) -> Any:
    operand = _eval_node(node.operand, ctx, fns)
    if isinstance(node.op, ast.Not):
        return not operand
    if isinstance(node.op, ast.USub):
        return -operand
    raise ValueError(f"unsupported unary op: {ast.dump(node.op)}")


def _h_bool(node: ast.BoolOp, ctx: dict[str, Any],
            fns: dict[str, Callable[..., Any]]) -> Any:
    values = [_eval_node(v, ctx, fns) for v in node.values]
    if isinstance(node.op, ast.And):
        return all(values)
    if isinstance(node.op, ast.Or):
        return any(values)
    raise ValueError("unsupported bool op")


def _h_compare(node: ast.Compare, ctx: dict[str, Any],
               fns: dict[str, Callable[..., Any]]) -> bool:
    left = _eval_node(node.left, ctx, fns)
    result = True
    for op, comp in zip(node.ops, node.comparators, strict=False):
        right = _eval_node(comp, ctx, fns)
        result = result and _apply_op(left, op, right)
        left = right
    return result


def _h_call(node: ast.Call, ctx: dict[str, Any],
            fns: dict[str, Callable[..., Any]]) -> Any:
    if not isinstance(node.func, ast.Name):
        raise ValueError("only simple function calls allowed")
    fname = node.func.id
    if fname not in fns:
        raise ValueError(f"unknown function: {fname!r}")
    args = [_eval_node(a, ctx, fns) for a in node.args]
    kwargs = {
        kw.arg: _eval_node(kw.value, ctx, fns)
        for kw in node.keywords if kw.arg is not None
    }
    return fns[fname](*args, **kwargs)


def _h_list(node: ast.List | ast.Tuple, ctx: dict[str, Any],
            fns: dict[str, Callable[..., Any]]) -> list[Any]:
    return [_eval_node(e, ctx, fns) for e in node.elts]


_OP_TABLE: dict[type[ast.AST], Callable[[Any, Any], bool]] = {
    ast.Eq:    lambda a, b: bool(a == b),
    ast.NotEq: lambda a, b: bool(a != b),
    ast.Lt:    lambda a, b: bool(a < b),
    ast.LtE:   lambda a, b: bool(a <= b),
    ast.Gt:    lambda a, b: bool(a > b),
    ast.GtE:   lambda a, b: bool(a >= b),
    ast.In:    lambda a, b: bool(a in b),
    ast.NotIn: lambda a, b: bool(a not in b),
}


def _apply_op(left: Any, op: ast.AST, right: Any) -> bool:
    handler = _OP_TABLE.get(type(op))
    if handler is None:
        raise ValueError(f"unsupported compare op: {type(op).__name__}")
    return handler(left, right)


def _resolve(name: str, ctx: dict[str, Any]) -> Any:
    if name in ctx:
        return ctx[name]
    # YAML-style lowercase booleans + null (Python's True/False/None are
    # already ast.Constant; bare `true`/`false`/`null` parse as ast.Name).
    if name == "true":
        return True
    if name == "false":
        return False
    if name in ("null", "none"):
        return None
    raise ValueError(f"unresolved name: {name}")


def _resolve_attr(node: ast.Attribute, ctx: dict[str, Any]) -> Any:
    path: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        path.insert(0, cur.attr)
        cur = cur.value
    if not isinstance(cur, ast.Name):
        raise ValueError("attribute access requires a Name root")
    path.insert(0, cur.id)
    return _walk_path(path, ctx)


def _walk_path(path: list[str], ctx: dict[str, Any]) -> Any:
    """Walk a dotted path against the context.

    Restricted to Mapping containers ONLY. If an intermediate value is
    not a Mapping, the path resolves to None. Using `getattr` here would
    expose `__class__`, `__globals__`, etc. on any Python object that
    leaked into the context, defeating the AST-level sandbox.
    """
    obj: Any = ctx
    for piece in path:
        if not isinstance(obj, Mapping):
            return None
        obj = obj.get(piece)
        if obj is None:
            return None
    return obj



__all__ = ["evaluate_expression"]
