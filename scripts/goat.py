#!/usr/bin/env python3
"""Class-loader isolation GOAT (greatest-of-all-tests) driver for weaver-girl.

Runs a set of adversarial plugin products in a real JVM under the packaged agent and asserts the
isolation contract. Each case is a real drop-in jar that a broken loader policy cannot pass.

Case files live under cases/*.goat. One file = one group = one directory of products, one JVM launch
per case. Format (one directive per line):

    @case <id>                    start a case (directives before the first are group setup)
    @expect contains <text>       the case's combined stdout+stderr contains <text>
    @expect absent   <text>       ... must not contain it
    @expect count <n> <text>      ... contains it exactly n times
    @expect eq <a> = <b>          a and b are equal (both go through $ expansion)
    @expect exit <code>           the case's last X exited with <code>

    F <path>                      write a file; following lines starting with '|' are its content
    C <out> <src>...              javac --release 8 -d <out>, -cp $API ; a src starting with '+'
                                  adds a dependency directory to the classpath
    J <jar> <classes> <prov[,prov2]> [props]   jar the classes with an SPI declaration and optional
                                  plugin properties (use '|' content lines under J for props; props
                                  written here use \\n for newlines and $V for the agent version)
    X <agentArgs> <cp> <main>     java -javaagent:<agent>=<agentArgs> -cp <cp> <main>; the case log
                                  is the output of this one launch
    A <dir>                       copy the shared application classes into <dir>
    E <shell>                     run a shell command in the case dir (exotic jars, jar surgery)
    B <shell>                     like E but detached, so it outlives the step and can change the
                                  plugin directory while X holds the JVM (hot add / remove)

$WORK is the group build dir, $CASE the case dir, $SRC the fixtures dir, $API/$AGENT the jars,
$classes the shared app classes. Same names are exported as environment variables to E.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "fixtures", "handle-source")
WORK = os.path.join(ROOT, "target", "goat")
CASES = os.path.join(ROOT, "cases")

AGENT = os.environ.get("WEAVER_GIRL_AGENT") or os.path.join(
    ROOT, "..", "weaver-girl", "weaver-girl-agent", "target",
    "weaver-girl-agent-1.0.0-SNAPSHOT.jar")
API = os.environ.get("WEAVER_GIRL_API") or os.path.join(
    ROOT, "..", "weaver-girl", "weaver-girl-api", "target",
    "weaver-girl-api-1.0.0-SNAPSHOT.jar")

PASS = 0
FAILED = []


def fail(where, msg):
    FAILED.append(f"{where}: {msg}")


def read_agent_version():
    try:
        import zipfile
        with zipfile.ZipFile(AGENT) as z:
            mf = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
        m = re.search(r"Implementation-Version:\s*([^\r\n]+)", mf)
        return m.group(1).strip() if m else "1.0.0"
    except Exception:
        return "1.0.0"


AGENT_VERSION = read_agent_version()

# The local Maven repository holds the framework jars the framework cases compile against. A case
# depends on one to make a real framework class load, so the framework plugin under test sees it.
M2 = os.environ.get("GOAT_M2") or os.path.join(os.path.expanduser("~"), ".m2", "repository")


class Case:
    def __init__(self, group, name, build):
        self.group = group
        self.name = name
        self.build = build
        self.dir = os.path.join(build, re.sub(r"[/ ]", "_", name))
        self.plugins = os.path.join(self.dir, "plugins")
        self.log = os.path.join(self.dir, "case.log")
        self.raw = ""
        self.exit = None
        self.expects = []

    @property
    def where(self):
        return f"{self.group}/{self.name}"


def expand(s, case, build):
    return (s.replace("$CASE", case.dir if case else build)
             .replace("$BUILD", build)
             .replace("$WORK", build)
             .replace("$SRC", SRC)
             .replace("$API", API)
             .replace("$M2", M2)
             .replace("$AGENT", AGENT)
             .replace("$classes", os.path.join(WORK, "app-classes")))


# ---------------------------------------------------------------- body actions
def do_compile(where, case, build, out, srcs):
    out = expand(out, case, build)
    os.makedirs(out, exist_ok=True)
    cp = API
    args = []
    for s in srcs:
        s = expand(s, case, build)
        if s.startswith("+"):
            cp += ":" + s[1:]
        else:
            args.append(s)
    r = subprocess.run(["javac", "--release", "8", "-d", out, "-cp", cp] + args,
                       capture_output=True, text=True)
    if r.returncode != 0:
        fail(where, "compile failed:\n" + r.stderr[:1500])


def copy_tree(src, dst):
    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy(src, dst)


def _stage_dir(build):
    """Create a staging directory, recreating the build root if a saturated run removed it.

    A case's build root is inside the group's own directory, so two workers never share one; a
    transient removal can still come from a step of the same case that cleaned its own case
    directory. Recreating it here keeps a staging step from failing on a FileNotFoundError.
    """
    os.makedirs(build, exist_ok=True)
    for _ in range(3):
        try:
            return tempfile.mkdtemp(dir=build)
        except FileNotFoundError:
            os.makedirs(build, exist_ok=True)
    return tempfile.mkdtemp(dir=build)


def do_jar(where, case, build, jar, classes, providers, props=None, extra_files=None):
    jar = expand(jar, case, build)
    classes = expand(classes, case, build)
    stage = _stage_dir(build)
    try:
        if not os.path.isdir(classes):
            fail(where, "class directory %s does not exist" % classes)
            return
        for entry in os.listdir(classes):
            copy_tree(os.path.join(classes, entry), os.path.join(stage, entry))
        os.makedirs(os.path.join(stage, "META-INF", "services"), exist_ok=True)
        spi = ("META-INF/services/"
               "com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin")
        with open(os.path.join(stage, spi), "w") as f:
            for p in providers.split(","):
                if p.strip():
                    f.write(p.strip() + "\n")
        if props:
            props = props.replace("\\n", "\n").replace("$V", AGENT_VERSION)
            if not props.endswith("\n"):
                props += "\n"
            os.makedirs(os.path.join(stage, "META-INF"), exist_ok=True)
            with open(os.path.join(stage, "META-INF",
                                   "weaver-girl-plugin.properties"), "w") as f:
                f.write(props)
        for rel, content in (extra_files or []):
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst) or stage, exist_ok=True)
            with open(dst, "w") as f:
                f.write(content)
        os.makedirs(os.path.dirname(jar) or stage, exist_ok=True)
        r = subprocess.run(["jar", "cf", jar, "."], cwd=stage, capture_output=True, text=True)
        if r.returncode != 0:
            fail(where, "jar failed: " + r.stderr[:500])
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def do_run(where, case, agent_args, cp, main):
    case.exit = None
    agent_args = expand(agent_args, case, case.build)
    cp = expand(cp, case, case.build)
    # A leading `sysprops=` segment carries -D properties to the JVM; the rest is the agent string.
    jvm_props = []
    if agent_args.startswith("sysprops="):
        props, _, rest = agent_args[len("sysprops="):].partition(",")
        for prop in props.split(";"):
            if prop.strip():
                jvm_props.append("-D" + prop.strip())
        agent_args = rest
    try:
        r = subprocess.run(
            ["java"] + jvm_props + [f"-javaagent:{AGENT}={agent_args}", "-cp", cp, main],
            capture_output=True, text=True, timeout=120, cwd=case.dir)
        out, err, case.exit = r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        # A timed-out run hands back the raw pipe content, which is bytes even with text=True;
        # decoding here keeps the case log writable and the assertions reading real text.
        def text(value):
            if value is None:
                return ""
            return value.decode("utf-8", "replace") if isinstance(value, bytes) else value
        out, err, case.exit = text(e.stdout), text(e.stderr), "timeout"
    case.raw = out + err
    with open(case.log, "w") as f:
        f.write(case.raw)


def do_copy_app(where, build, target):
    target = expand(target, None, build)
    os.makedirs(target, exist_ok=True)
    copy_tree(os.path.join(WORK, "app-classes"), target)


def do_background(where, case, build, cmd):
    """Start a command detached so it keeps running after the E step returns."""
    env = dict(os.environ)
    env.update({
        "WORK": build, "CASE": case.dir if case else build, "BUILD": build, "SRC": SRC,
        "API": API, "AGENT": AGENT, "PLUGINS": case.plugins if case else build,
        "classes": os.path.join(WORK, "app-classes"), "V": AGENT_VERSION, "M2": M2,
    })
    subprocess.Popen(
        ["bash", "-c", cmd], cwd=case.dir if case else build, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)


def do_shell(where, case, build, cmd):
    env = dict(os.environ)
    env.update({
        "WORK": build, "CASE": case.dir if case else build, "BUILD": build, "SRC": SRC,
        "API": API, "AGENT": AGENT, "PLUGINS": case.plugins if case else build,
        "classes": os.path.join(WORK, "app-classes"), "V": AGENT_VERSION, "M2": M2,
    })
    r = subprocess.run(["bash", "-c", cmd], cwd=case.dir if case else build,
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        fail(where, f"shell step failed ({r.returncode}): {r.stderr[:400]}")


# ---------------------------------------------------------------- checks
def check(case):
    global PASS
    if not case.expects:
        fail(case.where, "no @expect")
        return
    for kind, a, b in case.expects:
        if kind == "contains":
            a = expand(a, case, case.build)
            ok, msg = a in case.raw, f"missing: {a}"
        elif kind == "absent":
            a = expand(a, case, case.build)
            ok, msg = a not in case.raw, f"unexpected: {a}"
        elif kind == "count":
            text = expand(b, case, case.build)
            got = case.raw.count(text)
            ok, msg = got == int(a), f"count {got} != {a} for: {text}"
        elif kind == "eq":
            x, y = expand(a, case, case.build), expand(b, case, case.build)
            # A right-hand or left-hand value may come from a command, so both sides go through the
            # shell. `$CASE`-relative commands are evaluated in the case directory.
            env = dict(os.environ, CASE=case.dir, WORK=case.build, LOG=case.log)
            try:
                x = subprocess.run(["bash", "-c", x], capture_output=True, text=True,
                                   cwd=case.dir, env=env).stdout.strip()
                y = subprocess.run(["bash", "-c", y], capture_output=True, text=True,
                                   cwd=case.dir, env=env).stdout.strip()
            except Exception as e:  # pragma: no cover - defensive
                ok, msg = False, f"eq eval failed: {e}"
                continue
            ok, msg = x == y, f"'{x}' != '{y}'"
        elif kind == "exit":
            ok, msg = str(case.exit) == str(a), f"exit {case.exit} != {a}"
        else:
            ok, msg = False, f"bad expectation {kind}"
        if ok:
            PASS += 1
        else:
            fail(case.where, msg)


# ---------------------------------------------------------------- runner
def run_group(path, only):
    group = os.path.basename(path)[:-5]
    if only and only != group:
        return 0
    build = os.path.join(WORK, group)
    shutil.rmtree(build, ignore_errors=True)
    os.makedirs(build, exist_ok=True)

    lines = open(path).read().splitlines()
    idx = 0
    st = {"case": None, "jar": None, "props": None}

    def where():
        c = st["case"]
        return c.where if c else f"{group}/<setup>"

    def flush_jar():
        if st["jar"] is not None:
            jar, classes, provs = st["jar"]
            do_jar(where(), st["case"], build, jar, classes, provs, st["props"])
            st["jar"] = None
            st["props"] = None

    def flush_case():
        flush_jar()
        if st["case"] is not None:
            check(st["case"])

    def block():
        """Consume following '|' lines, return their text with the leading '|' removed.

        Only the marker and the single separator space are dropped: everything after it is the
        file's content verbatim, so an indented line (Python, a shell here-document, a YAML list)
        keeps its indentation instead of being flattened to column 0.
        """
        nonlocal idx
        out = []
        j = idx
        while j < len(lines) and lines[j].startswith("|"):
            text = lines[j][1:]
            if text.startswith(" "):
                text = text[1:]
            out.append(text)
            j += 1
        idx = j
        return "\n".join(out)

    total = 0
    while idx < len(lines):
        line = lines[idx]
        idx += 1
        if line.strip() == "" or line.lstrip().startswith("#"):
            continue
        if line.startswith("@case "):
            flush_case()
            st["case"] = Case(group, line[6:].strip(), build)
            os.makedirs(st["case"].plugins, exist_ok=True)
            total += 1
            continue
        if line.startswith("@expect "):
            spec = line[8:]
            if spec.startswith("contains "):
                st["case"].expects.append(("contains", spec[9:], ""))
            elif spec.startswith("absent "):
                st["case"].expects.append(("absent", spec[7:], ""))
            elif spec.startswith("count "):
                n, _, text = spec[6:].partition(" ")
                st["case"].expects.append(("count", n, text))
            elif spec.startswith("eq "):
                left, _, right = spec[3:].partition(" = ")
                st["case"].expects.append(("eq", left.strip(), right.strip()))
            elif spec.startswith("exit "):
                st["case"].expects.append(("exit", spec[5:].strip(), ""))
            else:
                fail(where(), "bad @expect: " + spec)
            continue

        kind, _, rest = line.partition(" ")
        if kind == "F":
            flush_jar()
            dst = expand(rest.strip(), st["case"], build)
            os.makedirs(os.path.dirname(dst) or build, exist_ok=True)
            with open(dst, "w") as f:
                f.write(block() + "\n")
        elif kind == "C":
            flush_jar()
            fields = rest.split()
            do_compile(where(), st["case"], build, fields[0], fields[1:])
        elif kind == "J":
            flush_jar()
            parts = rest.split(None, 2)
            st["jar"] = (parts[0], parts[1], parts[2])
            st["props"] = None
        elif kind == "P":
            st["props"] = block()
        elif kind == "X":
            flush_jar()
            fields = rest.split(None, 2)
            do_run(where(), st["case"], fields[0], fields[1], fields[2])
        elif kind == "A":
            flush_jar()
            do_copy_app(where(), build, rest.strip())
        elif kind == "E":
            flush_jar()
            do_shell(where(), st["case"], build, rest)
        elif kind == "B":
            # A detached background command: it must outlive the E step and act while X holds the
            # JVM (a jar dropped or removed mid-run). The driver's own process group is not its
            # parent, so the shell's exit does not kill it.
            flush_jar()
            do_background(where(), st["case"], build, rest)
        else:
            fail(where(), "unrecognised line: " + line)
    flush_case()
    return total


def _group_worker(path):
    """Run one group in a worker process and return its (case count, assertion pass count, failures)."""
    global PASS, FAILED
    PASS, FAILED = 0, []
    n = run_group(path, os.environ.get("GOAT_ONLY", ""))
    return n, PASS, list(FAILED)


def main():
    if not os.path.isfile(AGENT):
        print("FAIL: missing agent jar " + AGENT, file=sys.stderr)
        sys.exit(1)
    if not os.path.isfile(API):
        print("FAIL: missing api jar " + API, file=sys.stderr)
        sys.exit(1)
    print("agent: " + AGENT)
    print("api:   " + API)
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)

    app = os.path.join(WORK, "app-classes")
    os.makedirs(app)
    core = [os.path.join(SRC, "app", "app", "Target.java"),
            os.path.join(SRC, "app", "app", "App.java"),
            os.path.join(SRC, "app", "app", "Boom.java"),
            os.path.join(SRC, "app", "app", "Order.java"),
            os.path.join(SRC, "app", "app", "OrderInvoker.java"),
            os.path.join(SRC, "app", "app", "Drive2.java"),
            os.path.join(SRC, "app", "twin", "Twin.java"),
            os.path.join(SRC, "app", "twin", "Drive.java")]
    subprocess.run(["javac", "--release", "8", "-d", app, "-cp", API] + core,
                   check=True, capture_output=True, text=True)
    extra = [os.path.join(dp, n)
             for dp, _, ns in os.walk(os.path.join(SRC, "app", "lib")) for n in ns
             if n.endswith(".java")]
    if extra:
        r = subprocess.run(["javac", "--release", "8", "-d", app, "-cp", API] + extra,
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("FAIL: app/lib compile failed\n" + r.stderr[:2000], file=sys.stderr)
            sys.exit(1)
    print("== 0. app compiled")

    only = os.environ.get("GOAT_ONLY", "")
    files = sorted(f for f in os.listdir(CASES) if f.endswith(".goat"))
    # Groups are independent build directories, each case its own JVM, so run groups in parallel.
    # The counters are accumulated per process through a shared queue of results.
    import concurrent.futures as cf
    jobs = int(os.environ.get("GOAT_JOBS", "0")) or min(8, (os.cpu_count() or 4))
    results = []
    with cf.ProcessPoolExecutor(max_workers=jobs) as pool:
        for n, passed, failures in pool.map(_group_worker, [os.path.join(CASES, f) for f in files]):
            results.append((n, passed, failures))
    total = sum(r[0] for r in results)
    PASS = sum(r[1] for r in results)
    FAILED = [m for r in results for m in r[2]]
    print(f"ran {len(files)} groups with {jobs} workers")

    print()
    if FAILED:
        print(f"ISOLATION GOAT FAILED: {len(FAILED)} assertion(s) failed (logs under {WORK})",
              file=sys.stderr)
        for m in FAILED:
            print("  FAIL " + m, file=sys.stderr)
        sys.exit(1)
    print(f"isolation GOAT ok: {total} cases, {PASS} assertions held (logs under {WORK})")


if __name__ == "__main__":
    main()
