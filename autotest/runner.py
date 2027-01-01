"""Execution engine: dependency-aware sequential / parallel groups."""
from concurrent.futures import ThreadPoolExecutor
from .models import CaseResult, Assertion
from .assertions import evaluate, get_by_path
from .variable import PATTERN, VariableContext


def needs_sequential(case) -> bool:
    if case.extract:
        return True
    req = case.request
    if any(_variables(v) for v in (req.url, req.headers, req.params, req.body)):
        return True
    for a in case.assertions:
        if VariableContext.has_var(str(a.expected), a.path):
            return True
    if any(VariableContext.has_var(v) for v in case.variables.values()):
        return True
    return False


def _variables(obj):
    if isinstance(obj, dict):
        obj = list(obj.values())
    if isinstance(obj, (list, tuple)):
        return set().union(*(_variables(v) for v in obj))
    return {key.strip() for key in PATTERN.findall(obj)} if isinstance(obj, str) else set()


def _run_one(case, client, ctx):
    # CSV rows and YAML locals shadow the environment for one case only.
    local = ctx.child()
    for key, value in case.variables.items():
        local.set(key, ctx.render_obj(value))
    req = case.request
    pieces = [req.url, req.headers, req.params, req.body]
    missing = sorted(_variables(local.render_obj(pieces)) |
                     _variables([(local.render(a.path), local.render_obj(a.expected))
                                 for a in case.assertions]))

    def fail(message, status=0, ms=0, checks=None):
        # Do not let a stale value from a previous step satisfy a later dependency.
        for key in case.extract:
            ctx.set(key, None)
        return CaseResult(case.name, False, status, ms, checks or [], message)

    if missing:
        return fail("Blocked by unresolved variables: " + ", ".join(missing))
    response = client.execute(case, local)
    if response["error"]:
        return fail(response["error"], ms=response["ms"])
    status, ms = response["status"], response["ms"]
    assertions = [Assertion(a.type, local.render(a.path), a.op, local.render_obj(a.expected))
                  for a in case.assertions]
    checks = evaluate(status, response["text"], response["json"], ms, assertions,
                      orders=getattr(client, "orders", None))
    if not all(c.passed for c in checks):
        return fail("Assertion failed", status, ms, checks)
    extracted = {}
    for key, path in case.extract.items():
        try:
            extracted[key] = get_by_path(response["json"], path)
        except (KeyError, IndexError, TypeError, ValueError):
            return fail("Extraction failed: " + key, status, ms, checks)
        if extracted[key] is None:
            return fail("Empty extraction: " + key, status, ms, checks)
    for key, value in extracted.items():
        ctx.set(key, value)
    return CaseResult(case.name, True, status, ms, checks, "")


def run(cases, client, base_ctx, mode="sequential", threads=4):
    if mode == "sequential":
        return [_run_one(case, client, base_ctx) for case in cases]
    results = []
    sequential = [c for c in cases if needs_sequential(c)]
    parallel = [c for c in cases if not needs_sequential(c)]

    ctx = base_ctx
    for case in sequential:
        results.append(_run_one(case, client, ctx))

    if parallel:
        with ThreadPoolExecutor(max_workers=threads) as pool:
            futures = [pool.submit(_run_one, c, client, base_ctx.child()) for c in parallel]
            results.extend(f.result() for f in futures)
    return results
