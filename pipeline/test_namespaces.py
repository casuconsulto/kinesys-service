"""Regression tests for @handle/ namespace handling (bacchus-nauer
phase 1 consolidation, spec section 12.1).

The parser stores the actual handle in a use's "namespace"
(use "@oz/the slam" -> namespace "oz"), but three service sites
tested the literal string "handle", so a qualified use silently
resolved as if unqualified. Intended semantics, per the code's own
messages and the DSL spec:

- POST /dsl/validate (_validate_dsl): @handle/ is a warning, not an
  error -- resolution is deferred to render time.
- POST /jobs/{id}/render pre-check: @handle/ is a 400 -- there is no
  registry in this service, so it can never resolve at render.
- pipeline/render_plan.Resolver: @handle/ raises RenderPlanError.
- @system/ is validated against the built-in library at parse time.
- an unqualified name resolves workspace-first: a workspace/playground
  strategy shadows a system strategy of the same name.

Run from ~/workspace/kinesys-service/pipeline:
    python -m unittest test_namespaces -v

server.py needs fastapi/pydantic, which the VM python does not have;
when they are missing this module stubs just enough of them to import
server and call its plain functions. On the box (real fastapi) the
stubs are not installed and the same tests run against the real thing.
"""
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _install_stubs_if_needed():
    try:
        import fastapi  # noqa: F401
        import pydantic  # noqa: F401
        return
    except ImportError:
        pass

    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    class _App:
        def __init__(self, *a, **kw):
            pass

        def _decorator(self, *a, **kw):
            return lambda fn: fn

        get = post = middleware = on_event = _decorator

    class _UploadFile:
        pass

    class _Request:
        pass

    def _default(default=None, *a, **kw):
        return default

    fastapi = types.ModuleType("fastapi")
    fastapi.FastAPI = _App
    fastapi.File = _default
    fastapi.Form = _default
    fastapi.HTTPException = HTTPException
    fastapi.Request = _Request
    fastapi.UploadFile = _UploadFile
    responses = types.ModuleType("fastapi.responses")
    for name in ("FileResponse", "HTMLResponse", "Response",
                 "StreamingResponse"):
        setattr(responses, name, type(name, (), {}))
    fastapi.responses = responses
    sys.modules["fastapi"] = fastapi
    sys.modules["fastapi.responses"] = responses

    class BaseModel:
        def __init__(self, **kw):
            for key, value in kw.items():
                setattr(self, key, value)

    pydantic = types.ModuleType("pydantic")
    pydantic.BaseModel = BaseModel
    sys.modules["pydantic"] = pydantic


_install_stubs_if_needed()

import render_plan as rp  # noqa: E402
import server  # noqa: E402

HANDLE_PLAYBOOK = (
    'playbook "p" for song demo_song {\n'
    '  section intro, lines 1..4 {\n'
    '    use "@oz/the slam"\n'
    '  }\n'
    '}\n'
)
SYSTEM_PLAYBOOK = HANDLE_PLAYBOOK.replace("@oz/the slam",
                                          "@system/line fade")
UNKNOWN_SYSTEM_PLAYBOOK = HANDLE_PLAYBOOK.replace(
    "@oz/the slam", "@system/no-such-strategy")


def _strategy(name, version=1):
    return {"kind": "strategy", "name": name, "version": version,
            "layout": {"name": "line"}, "moves": [], "uses": []}


class TestResolverNamespaces(unittest.TestCase):
    def test_handle_use_is_an_error_not_unqualified(self):
        # even when a workspace strategy of the same bare name exists,
        # the qualified use must not silently resolve to it
        resolver = rp.Resolver(None, {"the slam": _strategy("the slam")})
        with self.assertRaises(rp.RenderPlanError) as ctx:
            resolver.resolve({"strategy": "the slam", "namespace": "oz"})
        self.assertIn('"@oz/the slam"', str(ctx.exception))
        self.assertIn("no registry", str(ctx.exception))

    def test_system_use_resolves(self):
        resolver = rp.Resolver(None, {})
        strat = resolver.resolve({"strategy": "line fade",
                                  "namespace": "system"})
        self.assertEqual(strat["kind"], "strategy")

    def test_unknown_system_use_is_an_error(self):
        resolver = rp.Resolver(None, {})
        with self.assertRaises(rp.RenderPlanError) as ctx:
            resolver.resolve({"strategy": "no-such-strategy",
                              "namespace": "system"})
        self.assertIn('unknown system strategy "no-such-strategy"',
                      str(ctx.exception))

    def test_unqualified_workspace_shadows_system(self):
        mine = _strategy("line fade", version=99)
        resolver = rp.Resolver(None, {"line fade": mine})
        self.assertIs(resolver.resolve({"strategy": "line fade"}), mine)

    def test_unqualified_falls_back_to_system(self):
        resolver = rp.Resolver(None, {})
        strat = resolver.resolve({"strategy": "line fade"})
        self.assertNotEqual(strat.get("version"), 99)


class TestValidateNamespaces(unittest.TestCase):
    def test_handle_use_warns_deferred(self):
        result = server._validate_dsl(HANDLE_PLAYBOOK)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn('"@oz/the slam"', result["warnings"][0])
        self.assertIn("deferred to render time", result["warnings"][0])

    def test_system_use_no_warning(self):
        result = server._validate_dsl(SYSTEM_PLAYBOOK)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["warnings"], [])

    def test_unknown_system_use_fails_at_parse(self):
        result = server._validate_dsl(UNKNOWN_SYSTEM_PLAYBOOK)
        self.assertFalse(result["valid"])
        self.assertIn('unknown system strategy "no-such-strategy"',
                      result["errors"][0])


class TestRenderPrecheckNamespaces(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_jobs = server.JOBS_DIR
        server.JOBS_DIR = self._tmp.name
        os.makedirs(os.path.join(self._tmp.name, "job1"))
        self._old_read = server.worker.read_status
        self._old_enqueue = server.worker.enqueue_render
        self._old_write = server.worker._write_status
        self._old_log = server.worker._log
        server.worker.read_status = lambda job_id: {
            "status": "ready_to_render"}
        self.enqueued = []
        server.worker.enqueue_render = self.enqueued.append
        server.worker._write_status = lambda job_id, st: None
        server.worker._log = lambda job_id, msg: None

    def tearDown(self):
        server.JOBS_DIR = self._old_jobs
        server.worker.read_status = self._old_read
        server.worker.enqueue_render = self._old_enqueue
        server.worker._write_status = self._old_write
        server.worker._log = self._old_log
        self._tmp.cleanup()

    def test_handle_use_400s_before_queueing(self):
        # a playground strategy with the same bare name exists: the
        # qualified use must still 400, not silently resolve to it
        slam = server.RenderStrategy(
            name="the slam",
            dsl='strategy "the slam" version 1 {\n'
                '  layout: center-stack\n  target: word\n'
                '  scale: 1.4 -> 1.0, 0.35s fixed, ease-out-back\n}\n')
        body = server.RenderBody(playbook_dsl=HANDLE_PLAYBOOK,
                                 strategies=[slam], width=None,
                                 height=None, fps=None)
        with self.assertRaises(server.HTTPException) as ctx:
            server.render_job("job1", body)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn('"@oz/the slam"',
                      ctx.exception.detail["errors"][0])
        self.assertIn("no registry", ctx.exception.detail["errors"][0])
        self.assertEqual(self.enqueued, [])

    def test_system_use_queues(self):
        body = server.RenderBody(playbook_dsl=SYSTEM_PLAYBOOK,
                                 strategies=[], width=None,
                                 height=None, fps=None)
        out = server.render_job("job1", body)
        self.assertEqual(out["status"], "rendering")
        self.assertEqual(len(self.enqueued), 1)


if __name__ == "__main__":
    unittest.main()
