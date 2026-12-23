"""Executes single calls inside a TestGenEval container.

The projects need old Python versions, so this file only uses the standard library and
old syntax. It reads one JSON command per line and answers with one JSON line; the
agent itself stays outside the container.
"""

import ast
import builtins
import contextlib
import gc
import importlib
import io
import itertools
import json
import os
import re
import signal
import sys
import time
import types

from stub import Stub

MAX_TEXT = 20000
CALL_SECONDS = 2
IMPORT_SECONDS = 120
ADDRESS = re.compile(r" at 0x[0-9A-Fa-f]+")
DJANGO_APPS = (
    "admin auth contenttypes sessions messages staticfiles sites flatpages redirects "
    "humanize sitemaps syndication admindocs"
)


class LimitExceeded(BaseException):
    """The traced code ran for too many steps or too long."""


class Tracer:
    """Old-Python counterpart of ``rltest.core.tracer.CoverageTracer``."""

    def __init__(self, filename, maps, step_limit):
        self.filename = filename
        self.owner = {int(k): v for k, v in maps["owner"].items()}
        self.body_start = {int(k): v for k, v in maps["body_start"].items()}
        self.loops = set(maps["loops"])
        self.step_limit = step_limit
        self.reset(None)

    def reset(self, step_limit):
        self.steps = 0
        self.limit = step_limit
        self.lines = set()
        self.branches = set()
        self.previous = {}

    def on_call(self, frame, _event, _arg):
        if frame.f_code.co_filename != self.filename:
            return None
        self.previous[id(frame)] = None
        return self.on_event

    def on_event(self, frame, event, arg):
        key = id(frame)
        previous = self.previous.get(key)
        if event == "line":
            self.steps += 1
            if self.limit and self.steps > self.limit:
                raise LimitExceeded()
            self.on_line(key, previous, self.owner.get(frame.f_lineno))
        elif event == "exception":
            if not (arg[0] is StopIteration and previous in self.loops):
                self.previous[key] = None
        elif event == "return":
            self.record(self.previous.pop(key, None), None)
        return self.on_event

    def on_line(self, key, previous, line):
        if line is None:
            return
        if line != previous:
            self.record(previous, line)
        self.lines.add(line)
        self.previous[key] = line

    def record(self, source, destination):
        if source in self.body_start:
            self.branches.add((source, destination == self.body_start[source]))

    def goals(self):
        return {"lines": sorted(self.lines), "branches": sorted(self.branches)}


class Guard:
    """Interrupts code that runs longer than allowed; repeats if it is swallowed."""

    def __init__(self):
        self.active = False
        signal.signal(signal.SIGALRM, self.interrupt)

    def interrupt(self, _signal, _frame):
        if self.active:
            raise LimitExceeded()

    @contextlib.contextmanager
    def limit(self, seconds, tracer):
        self.active = True
        signal.setitimer(signal.ITIMER_REAL, seconds, 1)
        sys.settrace(tracer.on_call)
        try:
            yield
        finally:
            self.active = False
            sys.settrace(None)
            signal.setitimer(signal.ITIMER_REAL, 0)


@contextlib.contextmanager
def quiet():
    original = builtins.input
    builtins.input = lambda *args: "1"
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            yield buffer
    finally:
        builtins.input = original


class Worker:
    """Holds the imported module and answers the commands of the agent."""

    def __init__(self, setup):
        self.main_process = os.getpid()
        self.guard = Guard()
        self.path = setup["path"]
        self.tracer = Tracer(self.path, setup["maps"], setup["step_limit"])
        self.patched = []
        with quiet(), self.guard.limit(IMPORT_SECONDS, self.tracer):
            if setup["module"].split(".")[0] == "django":
                configure_django()
            self.module = importlib.import_module(setup["module"])
        self.import_goals = self.tracer.goals()
        self.functions = {}
        for item in gc.get_objects():
            if type(item) is types.FunctionType and item.__code__.co_filename == self.path:
                key = (item.__code__.co_name, item.__code__.co_firstlineno)
                self.functions.setdefault(key, []).append(item)

    def call(self, command):
        names = {"Stub": Stub, "inf": float("inf"), "nan": float("nan")}
        arguments = eval(command["args"], names)  # text produced by the agent
        before = repr(arguments)
        self.tracer.reset(self.tracer.step_limit)
        with quiet() as output:
            try:
                with self.guard.limit(CALL_SECONDS, self.tracer):
                    result = self.invoke(command, arguments)
                    if isinstance(result, types.GeneratorType):
                        result = list(itertools.islice(result, 100))
                    sys.settrace(None)
                    outcome = describe(result, arguments, before)
            except (LimitExceeded, MemoryError):
                outcome = {"kind": "limit"}
            except BaseException as error:
                outcome = {"kind": "raise", "value": type(error).__name__}
        if os.getpid() != self.main_process:
            os._exit(0)  # the tested function forked
        if len(output.getvalue()) > MAX_TEXT:
            outcome = {"kind": "limit"}
        if outcome["kind"] != "limit":
            outcome["stdout"] = output.getvalue()
        return {"outcome": outcome, "goals": self.tracer.goals()}

    def invoke(self, command, arguments):
        if not command["owner"]:
            return getattr(self.module, command["name"])(*arguments)
        if command["on_class"]:
            return getattr(getattr(self.module, command["owner"]), command["name"])(*arguments)
        split = command["split"]
        instance = getattr(self.module, command["owner"])(*arguments[:split])
        return getattr(instance, command["name"])(*arguments[split:])

    def mutate(self, command):
        """Swap the code of one function; the module is not imported again."""
        self.restore({})
        key = (command["name"], command["line"])
        try:
            code = find_code(compile(command["source"], self.path, "exec"), key)
            for function in self.functions.get(key, []):
                original = function.__code__
                function.__code__ = code
                self.patched.append((function, original))
        except (SyntaxError, ValueError, TypeError):
            self.restore({})
        return {"applied": bool(self.patched)}

    def restore(self, _command):
        for function, code in self.patched:
            function.__code__ = code
        self.patched = []
        return {}

    def suite(self, command):
        """Run every test of a generated file; coverage includes the import."""
        install_pytest_shim()
        namespace = {"__name__": "generated_tests"}
        exec(compile(command["code"], "generated_tests.py", "exec"), namespace)
        lines = set(self.import_goals["lines"])
        branches = set(self.import_goals["branches"])
        passed, seconds, errors = 0, 0.0, []
        tests = [name for name in namespace if name.startswith("test_")]
        for name in tests:
            self.tracer.reset(self.tracer.step_limit)
            start = time.time()
            with quiet() as output:
                try:
                    with self.guard.limit(CALL_SECONDS, self.tracer):
                        namespace[name](Capture(output))
                    passed += 1
                except BaseException as error:
                    text = str(error)[:200]
                    errors.append(f"{name}: {type(error).__name__}: {text}")
            seconds += time.time() - start
            lines |= self.tracer.lines
            branches |= self.tracer.branches
        return {
            "tests": len(tests),
            "passed": passed,
            "seconds": seconds,
            "errors": errors[:10],
            "lines": sorted(lines),
            "branches": sorted(branches),
        }


class Capture:
    """The part of pytest's ``capsys`` that generated tests use."""

    def __init__(self, buffer):
        self.buffer = buffer

    def readouterr(self):
        return types.SimpleNamespace(out=self.buffer.getvalue(), err="")


def install_pytest_shim():
    """Generated tests only need ``raises`` and ``fixture``; some images lack pytest."""

    @contextlib.contextmanager
    def raises(expected):
        try:
            yield
        except expected:
            return
        raise AssertionError(f"did not raise {expected}")

    shim = types.ModuleType("pytest")
    shim.raises = raises
    shim.fixture = lambda **options: lambda function: function
    sys.modules["pytest"] = shim


def find_code(code, key):
    for constant in code.co_consts:
        if isinstance(constant, types.CodeType):
            if (constant.co_name, constant.co_firstlineno) == key:
                return constant
            found = find_code(constant, key)
            if found:
                return found
    return None


def describe(result, arguments, before):
    after, text = repr(arguments), repr(result)
    if len(text) + len(after) > MAX_TEXT:
        return {"kind": "limit"}
    try:
        restored = ast.literal_eval(text)
        literal = type(restored) is type(result) and bool(restored == result)
    except Exception:
        literal = False
    return {
        "kind": "return",
        "value": ADDRESS.sub("", text),
        "literal": literal,
        "changed_args": after if after != before else "",
    }


def configure_django():
    """Minimal settings with an in-memory database."""
    from django.conf import settings

    urls = types.ModuleType("urls")
    urls.urlpatterns = []
    sys.modules["urls"] = urls
    database = {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    settings.configure(
        INSTALLED_APPS=["django.contrib." + name for name in DJANGO_APPS.split()],
        DATABASES={"default": database},
        SECRET_KEY="test",
        SITE_ID=1,
        STATIC_URL="/static/",
        ROOT_URLCONF="urls",
        USE_TZ=False,
    )
    import django

    django.setup()


def main():
    source, target = os.dup(0), os.dup(1)
    null = os.open(os.devnull, os.O_RDWR)
    for number in (0, 1, 2):  # tested code must not touch the protocol streams
        os.dup2(null, number)
    reader = os.fdopen(source, "r", encoding="utf-8")
    writer = os.fdopen(target, "w", encoding="utf-8")

    def answer(message):
        writer.write(json.dumps(message) + "\n")
        writer.flush()

    setup = json.loads(reader.readline())
    sys.path[:0] = setup["search_paths"]
    try:
        worker = Worker(setup)
    except BaseException as error:
        answer({"error": f"{type(error).__name__}: {str(error)[:300]}"})
        return
    answer({"goals": worker.import_goals})
    operations = {
        "call": worker.call,
        "mutate": worker.mutate,
        "restore": worker.restore,
        "suite": worker.suite,
    }
    for line in reader:
        command = json.loads(line)
        answer(operations[command["op"]](command))


if __name__ == "__main__":
    main()
    os._exit(0)  # do not wait for threads left behind by tested code
