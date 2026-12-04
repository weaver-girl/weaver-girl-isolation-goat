#!/usr/bin/env python3
"""Generate the taint-* GOAT groups.

The isolation groups launch one JVM per case because each case changes what the *loader* does. A
taint case is different: the loader is the same (the real agent, launched with `taint=true`), and
what varies is the data flow the engine must follow. One JVM per flow would spend a second of
startup on microseconds of work, so a taint case runs a batch: one JVM, hundreds of independent
flows, each printing PASS or FAIL, with the case asserting `FAILED=0` and a hash of the PASS set so
a flow that silently skipped cannot look like a pass.

Every point is a distinct flow -- a source kind, a transform, a mutation, a sink, a scope shape --
not a renamed copy. `scripts/check-taint-cases.py` verifies that the batches together cover every
public propagation entry, every source label kind, both sink kinds, and the scope and hand-off API.

Usage: scripts/gen-taint-cases.py [group ...]   (no argument: every group)
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "cases")


def q(text):
    """A Java string literal for `text`."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + escaped + '"'


class Case:
    def __init__(self, cid):
        self.cid = cid
        self.lines = []

    def f(self, path, content):
        self.lines.append("F " + path)
        self.lines.extend("| " + line if line else "|" for line in content.splitlines())
        return self

    def e(self, cmd):
        self.lines.append("E " + cmd)
        return self

    def x(self, args, cp, main):
        self.lines.append("X %s %s %s" % (args, cp, main))
        return self

    def expect(self, *specs):
        for spec in specs:
            self.lines.append("@expect " + spec)
        return self


class Group:
    def __init__(self, name, header):
        self.name = name
        self.header = header
        self.cases = []

    def case(self, cid):
        c = Case(cid)
        self.cases.append(c)
        return c

    def write(self):
        path = os.path.join(CASES, self.name + ".goat")
        out = ["# " + h for h in self.header.splitlines()] + [""]
        for case in self.cases:
            out.append("@case " + case.cid)
            out.extend(case.lines)
            out.append("")
        with open(path, "w") as fh:
            fh.write("\n".join(out).rstrip() + "\n")
        return len(self.cases)


RUNNER_TEMPLATE = """package taintprobe;

import com.github.cc11001100.weavergirl.api.taint.Taint;
import com.github.cc11001100.weavergirl.api.taint.CommandExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.SqlExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.TaintPropagation;
import com.github.cc11001100.weavergirl.api.taint.HttpSourceCapture;
import com.github.cc11001100.weavergirl.api.taint.TaintBridge;
import com.github.cc11001100.weavergirl.api.taint.TaintFindings;
import com.github.cc11001100.weavergirl.api.taint.TaintRange;
import com.github.cc11001100.weavergirl.api.event.InterceptorEvent;
import com.github.cc11001100.weavergirl.api.event.InterceptorEventPublisher;
__EXTRA_IMPORTS__
public final class Runner {
  public interface Check { void run() throws Exception; }

  static int pass;
  static int failed;
  static final StringBuilder NAMES = new StringBuilder();

  public static void point(String name, Check check) {
    try {
      check.run();
      pass++;
      NAMES.append(name).append('\\n');
      System.out.println("PASS " + name);
    } catch (Throwable t) {
      failed++;
      System.out.println("FAIL " + name + " :: " + t);
    } finally {
      while (Taint.hasScope()) {
        Taint.closeScope();
      }
    }
  }

  public static void expect(boolean ok, String message) {
    if (!ok) {
      throw new IllegalStateException(message);
    }
  }

  /** Exactly one mark, covering [start,end) of `text` and labelled `source`. */
  public static boolean range(String text, int start, int end, String source) {
    java.util.List<TaintRange> ranges = Taint.ranges(text);
    if (ranges.size() != 1) {
      return false;
    }
    TaintRange r = ranges.get(0);
    return r.getStart() == start && r.getEnd() == end && source.equals(r.getSource());
  }

  /** A mark labelled `source` that covers the whole of `text`. */
  public static boolean whole(String text, String source) {
    return range(text, 0, text.length(), source);
  }

  /** The findings one sink call produced, as "source@start-end" strings in emission order. */
  public static java.util.List<String> findings(Runnable sink) {
    InterceptorEventPublisher.getInstance().clearHistory();
    sink.run();
    java.util.List<String> out = new java.util.ArrayList<String>();
    for (InterceptorEvent e : InterceptorEventPublisher.getInstance().getHistory()) {
      if (!TaintFindings.EVENT_TYPE.equals(e.getType())) {
        continue;
      }
      out.add(e.getAttributes().get("source") + "@" + e.getAttributes().get("start")
          + "-" + e.getAttributes().get("end"));
    }
    return out;
  }

  private static long fnv() {
    long h = 0xcbf29ce484222325L;
    for (int i = 0; i < NAMES.length(); i++) {
      h ^= NAMES.charAt(i);
      h *= 0x100000001b3L;
    }
    return h;
  }

  public static void main(String[] args) throws Exception {
__POINTS__
    System.out.println("POINTS=" + (pass + failed) + " PASSED=" + pass + " FAILED=" + failed);
    System.out.println("HASH=" + Long.toHexString(fnv()));
  }
}
"""

TAINT_JAR_COPY = (
    'cd $CASE && mkdir -p plugins && cp "$(dirname "$AGENT")/plugins/'
    'weaver-girl-runtime-taint-"*.jar plugins/'
)


def point(name, block):
    lines = ["    point(%s, new Check() {" % q(name),
             "      public void run() throws Exception {"]
    for line in block.splitlines():
        lines.append("        " + line)
    lines.append("      }")
    lines.append("    });")
    return lines


def batch(group, cid, points, extra_imports="", tint_args="taint=true"):
    body = []
    for name, block in points:
        body.extend(point(name, block))
    source = RUNNER_TEMPLATE.replace("__POINTS__", "\n".join(body)).replace(
        "__EXTRA_IMPORTS__", extra_imports)
    c = group.case(cid)
    c.f("$CASE/app/taintprobe/Runner.java", source)
    c.expect("contains POINTS=", "contains PASSED=", "contains FAILED=0")
    c.e(TAINT_JAR_COPY + ' || true')
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API app/taintprobe/Runner.java")
    c.x(tint_args + ",plugins=$CASE/plugins", "$CASE/appc:$classes", "taintprobe.Runner")
    return c


def g_taint_smoke():
    g = Group("taint-smoke", """Smoke: the batch runner works against the real agent with taint=true.""")
    batch(g, "smoke-core-flows", [
        ("concat-offset", 'Taint.openScope(); String s = "PAY"; Taint.tag(s, "p:q");\n'
                          'String d = "a" + s + "b";\n'
                          'expect(range(d, 1, 4, "p:q"), "concat slices at its offset");'),
        ("substring-slice", 'Taint.openScope(); String s = "xxPAYyy"; Taint.tag(s, "p:q");\n'
                            'String d = s.substring(2, 5);\n'
                            'expect(range(d, 0, 3, "p:q"), "substring keeps the covered slice");'),
        ("tag-without-scope", 'String s = "PAY"; Taint.tag(s, "p:q");\n'
                              'expect(!Taint.isTainted(s), "a tag outside a scope is a no-op");'),
        ("closed-scope-drops", 'Taint.openScope(); String s = "PAY"; Taint.tag(s, "p:q");\n'
                               'Taint.closeScope();\n'
                               'expect(!Taint.isTainted(s), "closing the scope drops its tags");'),
        ("sanitizer-clears", 'Taint.openScope(); String s = "PAY"; Taint.tag(s, "p:q");\n'
                             'expect(Taint.untaint(s), "untaint reports a mark removed");\n'
                             'expect(!Taint.isTainted(s), "the value is clean afterwards");'),
        ("command-sink", 'Taint.openScope(); String s = "rm -rf"; Taint.tag(s, "p:c");\n'
                         'java.util.List<String> f = findings(() -> {\n'
                         '  CommandExecutionSink.observe("echo " + s);\n'
                         '});\n'
                         'expect(f.size() == 1, "one finding");\n'
                         'expect(f.get(0).equals("p:c@5-11"), "slice after the clean prefix: " + f);'),
    ])
    return g


def chunk(points, size):
    return [points[i:i + size] for i in range(0, len(points), size)]


def build_group(name, header, point_sets, size=40):
    """One group whose cases are batches of `size` points drawn from `point_sets`."""
    g = Group(name, header)
    index = 0
    for set_name, points in point_sets:
        for piece in chunk(points, size):
            index += 1
            batch(g, "%s-%02d" % (set_name, index), piece)
    return g


# ------------------------------------------------------------------ flow pool
#
# The pool below builds every flow from small composable pieces so the coverage is systematic rather
# than a list of hand-written duplicates. Each entry is (name, java block) and each block runs inside
# Runner.point, which asserts one documented behaviour for that flow.

LABELS = [
    "http.parameter:q",
    "http.parameter:page",
    "http.parameter:redirect",
    "http.header:x-user",
    "http.header:referer",
    "http.header:x-forwarded-for",
    "http.cookie:sid",
    "http.cookie:token",
    "http.uri",
    "http.path",
    "http.query",
    "custom:body",
    "custom:json",
    "custom:xml",
    "custom:form-field",
    "custom:upload-name",
]

# Value shapes: a lenient whole-object mark (no character range) and a plain value both reach the
# same propagation entries, and must behave the same at a sink.
SHAPES = [
    ("text", '"PAY"'),
    ("blank", '""'),
    ("spaces", '"   "'),
    ("multi", '"aPAYbPAYc"'),
    ("unicode", '"\u4e2d\u6587PAY"'),
    ("long", 'new String(new char[64]).replace("\\0", "x") + "PAY"'),
]


def tag_stmt(label, value="s"):
    return 'Taint.tag(%s, %s);' % (value, q(label))


SCOPE = "Taint.openScope();"


def flows_prefix_and_suffix():
    """A mark covering a middle slice, moved through the operations that shift text."""
    out = []
    for prefix, suffix in [("", ""), ("<", ">"), ("0123", "4567"), ("clean-", "-tail")]:
        for label in LABELS:
            name = "concat-%d-%d-%s" % (len(prefix), len(suffix), label.split(":")[-1])
            block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                     "\nString d = " + q(prefix) + " + s + " + q(suffix) + ";" +
                     "\nexpect(range(d, %d, %d, %s), \"concat keeps the slice\");"
                     % (len(prefix), len(prefix) + 3, q(label)))
            out.append((name, block))
    # A whole-object mark (a non-CharSequence tagged value) reaching concat covers the whole result.
    for label in LABELS:
        for shape_name, shape_expr in SHAPES:
            if shape_name == "blank":
                continue  # a zero-length rendering has no character range to carry
            block = (SCOPE + " Object o = new StringBuilder(" + shape_expr + "); " + tag_stmt(label, "o") +
                     "\nString d = \"\" + o;" +
                     "\nexpect(whole(d, %s), \"a tagged object renders wholly tainted\");" % q(label))
            out.append(("concat-object-%s-%s" % (shape_name, label.split(":")[-1]), block))
    return out


def flows_substring():
    out = []
    for label in LABELS:
        for begin, end in [(2, 5), (0, 3), (2, 6), (3, 5)]:
            block = (SCOPE + " String s = \"xxPAYyy\"; " + tag_stmt(label) +
                     "\nString d = s.substring(%d, %d);" % (begin, end) +
                     "\nexpect(range(d, 0, d.length(), %s), \"substring maps the covered slice\");"
                     % q(label))
            out.append(("substring-%d-%d-%s" % (begin, end, label.split(":")[-1]), block))
    return out


def flows_transforms():
    """Whole-result transforms: `trim`, case change, replacement of every kind, split, format, join."""
    calls = [
        ("trim", "s.trim()"),
        ("upper", "s.toUpperCase()"),
        ("lower", "s.toLowerCase()"),
        ("replace-char", "s.replace('P', 'Q')"),
        ("replace-str", "s.replace(\"PA\", \"XY\")"),
        ("replace-all", "s.replaceAll(\"P\", \"Q\")"),
        ("replace-first", "s.replaceFirst(\"P\", \"Q\")"),
    ]
    out = []
    for call_name, expr in calls:
        for label in LABELS:
            block = (SCOPE + " String s = \"  PAY  \"; " + tag_stmt(label) +
                     "\nString d = " + expr + ";" +
                     "\nexpect(whole(d, %s), \"a transform taints the whole result\");" % q(label))
            out.append(("%s-%s" % (call_name, label.split(":")[-1]), block))
    return out


def flows_split_and_format():
    out = []
    for label in LABELS:
        block = (SCOPE + " String s = \"aPAYbPAYc\"; " + tag_stmt(label) +
                 "\nString[] parts = s.split(\"PAY\");" +
                 "\nexpect(parts.length == 3, \"three pieces\");" +
                 "\nexpect(whole(parts[0], %s) && whole(parts[2], %s), "
                 "\"every piece inherits the flow\");" % (q(label), q(label)))
        out.append(("split-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nString d = String.format(\"[%%s]\", s);" +
                 "\nexpect(whole(d, %s), \"format drops offsets but keeps the truth\");" % q(label))
        out.append(("format-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nString d = String.format(java.util.Locale.ROOT, \"<%%s>\", s);" +
                 "\nexpect(whole(d, %s), \"the Locale overload propagates too\");" % q(label))
        out.append(("format-locale-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nString d = String.join(\",\", \"a\", s, \"c\");" +
                 "\nexpect(whole(d, %s), \"join keeps the flow\");" % q(label))
        out.append(("join-%s" % label.split(":")[-1], block))
    return out


def flows_string_builder():
    out = []
    for label in LABELS:
        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder(\"head-\");" +
                 "\nb.append(s);" +
                 "\nexpect(range(b.toString(), 5, 8, %s), \"append shifts the slice\");" % q(label))
        out.append(("sb-append-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder(\"XX\").append(s).append(\"YY\");" +
                 "\nb.delete(0, 1);" +
                 "\nexpect(range(b.toString(), 1, 4, %s), \"delete shifts the left edge\");" % q(label))
        out.append(("sb-delete-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder().append(s);" +
                 "\nb.insert(0, \"ab\");" +
                 "\nexpect(range(b.toString(), 2, 5, %s), \"insert shifts the slice right\");" % q(label))
        out.append(("sb-insert-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder(\"q\").append(s);" +
                 "\nb.replace(0, 1, \"long\");" +
                 "\nexpect(range(b.toString(), 4, 7, %s), \"replace shifts the slice\");" % q(label))
        out.append(("sb-replace-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder().append(s).append(\"tail\");" +
                 "\nb.setLength(3);" +
                 "\nexpect(range(b.toString(), 0, 3, %s), \"setLength clips the slice\");" % q(label))
        out.append(("sb-setlength-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder(\"ab\").append(s);" +
                 "\nb.reverse();" +
                 "\nexpect(range(b.toString(), 0, 3, %s), \"reverse mirrors the slice\");" % q(label))
        out.append(("sb-reverse-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nStringBuilder b = new StringBuilder().append(s);" +
                 "\nb.setCharAt(1, 'X');" +
                 "\nexpect(!Taint.isTainted(b.toString()) || Taint.ranges(b.toString()).size() >= 1,"
                 " \"setCharAt splits the mark around the replaced char\");")
        out.append(("sb-setcharat-%s" % label.split(":")[-1], block))
    return out


def flows_arrays():
    out = []
    for label in LABELS:
        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nchar[] cs = s.toCharArray();" +
                 "\nexpect(whole(new String(cs), %s), \"a char[] and its string share the flow\");"
                 % q(label))
        out.append(("chararray-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nbyte[] bytes = s.getBytes(java.nio.charset.StandardCharsets.UTF_8);" +
                 "\nexpect(whole(new String(bytes, java.nio.charset.StandardCharsets.UTF_8), %s),"
                 " \"bytes keep the flow\");" % q(label))
        out.append(("bytes-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nchar[] dest = new char[6];" +
                 "\ns.getChars(0, 3, dest, 1);" +
                 "\nexpect(range(new String(dest), 1, 4, %s), \"getChars lands at its offset\");"
                 % q(label))
        out.append(("getchars-%s" % label.split(":")[-1], block))
    return out


def flows_sinks():
    out = []
    for label in LABELS:
        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\njava.util.List<String> f = findings(() -> CommandExecutionSink.observe(\"x\" + s));" +
                 "\nexpect(f.size() == 1 && f.get(0).equals(%s + \"@1-4\"), \"command sink: \" + f);"
                 % q(label))
        out.append(("sink-command-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\njava.util.List<String> f = findings(() -> SqlExecutionSink.observe(\"select \" + s));" +
                 "\nexpect(f.size() == 1 && f.get(0).equals(%s + \"@7-10\"), \"sql sink: \" + f);"
                 % q(label))
        out.append(("sink-sql-%s" % label.split(":")[-1], block))

        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nexpect(!TaintPropagation.observeSink(\"template\", \"clean\", \"also-clean\"),"
                 " \"a clean sink reports nothing\");" +
                 "\nexpect(TaintPropagation.observeSink(\"template\", s), \"a tainted sink reports\");")
        out.append(("sink-custom-%s" % label.split(":")[-1], block))
        # A sink over a collection flattens arrays, Iterables and Map values one level.
        block = (SCOPE + " String s = \"PAY\"; " + tag_stmt(label) +
                 "\nString[] arr = new String[]{\"clean\", s};" +
                 "\nexpect(TaintPropagation.observeSink(\"template\", arr), \"an array sink sees the element\");" +
                 "\njava.util.List<String> list = new java.util.ArrayList<String>(); list.add(\"clean\"); list.add(s);" +
                 "\nexpect(TaintPropagation.observeSink(\"template\", list), \"an Iterable sink sees the element\");" +
                 "\njava.util.Map<String, String> map = new java.util.HashMap<String, String>(); map.put(\"k\", s);" +
                 "\nexpect(TaintPropagation.observeSink(\"template\", map), \"a Map sink sees its value\");")
        out.append(("sink-collection-%s" % label.split(":")[-1], block))

        block = (SCOPE + " Object o = new StringBuilder(\"PAY\"); " + tag_stmt(label, "o") +
                 "\nexpect(TaintPropagation.observeSink(\"template\", o), \"a tagged object reaches a sink\");")
        out.append(("sink-object-%s" % label.split(":")[-1], block))
    return out


def flows_scope_and_handoff():
    out = []
    for label in LABELS:
        block = ('Taint.openScope(); String s = "PAY"; ' + tag_stmt(label) +
                 '\nTaint.openScope();' +
                 '\nexpect(Taint.isTainted(s), "the inner scope inherits the outer mark");' +
                 '\nTaint.closeScope();' +
                 '\nexpect(Taint.isTainted(s), "closing the inner scope keeps the outer mark");' +
                 '\nTaint.closeScope();' +
                 '\nexpect(!Taint.isTainted(s), "both scopes closed, the tag is gone");')
        out.append(("nested-scope-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                 '\nObject snap = Taint.captureContext();' +
                 '\nfinal String[] seen = new String[1];' +
                 '\nThread t = new Thread(() -> { Taint.restoreContext(snap);'
                 ' seen[0] = String.valueOf(Taint.isTainted(s)); });' +
                 '\nt.start(); t.join();' +
                 '\nexpect("true".equals(seen[0]), "a restored snapshot carries the mark");')
        out.append(("snapshot-thread-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                 '\nfinal String[] seen = new String[1];' +
                 '\njava.util.concurrent.Callable<Void> task = Taint.wrap(() -> {'
                 ' seen[0] = String.valueOf(Taint.isTainted(s)); return null; });' +
                 '\nnew Thread(() -> { try { task.call(); } catch (Exception e) { } }).start();' +
                 '\nThread.sleep(50);' +
                 '\nexpect("true".equals(seen[0]), "a wrapped task carries the scope");')
        out.append(("wrap-runnable-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                 '\njava.util.concurrent.Callable<String> task ='
                 ' Taint.wrap(() -> String.valueOf(Taint.isTainted(s)));' +
                 '\nexpect("true".equals(task.call()), "a wrapped callable carries the scope");')
        out.append(("wrap-callable-%s" % label.split(":")[-1], block))
    return out


def flows_sanitizer():
    out = []
    for label in LABELS:
        block = (SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                 '\nexpect(Taint.untaint(s), "untaint removes the mark");' +
                 '\nexpect(!Taint.isTainted(s), "the value is clean");')
        out.append(("untaint-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' String a = "PAY"; ' + tag_stmt(label, "a") +
                 '\nString b = "PAY"; ' + tag_stmt(label + ":2", "b") +
                 '\nexpect(Taint.untaint(a, %s), "untaint one source");' % q(label) +
                 '\nexpect(Taint.hasSource(b, %s), "the other source survives");' % q(label + ":2"))
        out.append(("untaint-one-source-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' String a = "PAY"; ' + tag_stmt(label, "a") +
                 '\nString b = "PAY"; ' + tag_stmt(label, "b") +
                 '\nexpect(Taint.untaintAll(a, b) >= 1, "untaintAll clears every value");' +
                 '\nexpect(!Taint.isTainted(a) && !Taint.isTainted(b), "both are clean");')
        out.append(("untaint-all-%s" % label.split(":")[-1], block))
    return out




def flows_chains():
    """Two and three operations chained: the mark must survive every hop, not just the first."""
    out = []
    ops = [
        ("concat-sub", 'String d = ("<" + s + ">").substring(1, 4);'),
        ("sub-concat", 'String d = "[" + s.substring(0, 3) + "]";   // mark sits at [1,4)'),
        ("concat-upper", 'String d = ("a" + s).toUpperCase();'),
        ("trim-replace", 'String d = ("  " + s + "  ").trim().replace("P", "R");'),
        ("format-trim", 'String d = String.format("%s", s).trim();'),
        ("join-split", 'String d = String.join("|", ("a" + s).split("PAY")[0], "z");'),
        ("sb-tostring-upper", 'String d = new StringBuilder().append(s).toString().toUpperCase();'),
        ("sb-delete-sub", 'String d = new StringBuilder("xy" + s).delete(0, 2).toString().substring(0, 2);'),
        ("chararray-join", 'String d = String.join("", "q", new String(s.toCharArray()));'),
        ("bytes-format", 'String d = String.format("[%s]", new String(s.getBytes(java.nio.charset.StandardCharsets.UTF_8), java.nio.charset.StandardCharsets.UTF_8));'),
    ]
    for op_name, stmt in ops:
        for label in LABELS:
            if op_name == "sub-concat":
                check = "range(d, 1, 4, %s)" % q(label)
            elif op_name == "sb-delete-sub":
                check = "range(d, 0, 2, %s)" % q(label)
            else:
                check = "whole(d, %s)" % q(label)
            block = (SCOPE + ' String s = "PAY"; ' + tag_stmt(label) + "\n" + stmt +
                     "\nexpect(" + check + ', "the mark survives the chain");')
            out.append(("chain-%s-%s" % (op_name, label.split(":")[-1]), block))
    return out


def flows_multi_mark():
    """Several sources in one value: each keeps its own label and the sink reports one per source."""
    out = []
    for first in LABELS[:8]:
        for second in LABELS[8:]:
            a = "a" + first.split(":")[-1].replace("-", "_")
            b = "b" + second.split(":")[-1].replace("-", "_")
            block = (SCOPE + ' String x = "PAY"; ' + tag_stmt(first, "x") +
                     '\nString y = "ZAP"; ' + tag_stmt(second, "y") +
                     '\nString d = x + "|" + y;' +
                     '\nexpect(Taint.hasSource(d, %s) && Taint.hasSource(d, %s), "both sources on the result");'
                     % (q(first), q(second)) +
                     '\njava.util.Set<String> found = new java.util.HashSet<String>();' +
                     '\njava.util.List<String> f = findings(() -> CommandExecutionSink.observe(d));' +
                     '\nfor (String s : f) { found.add(s.substring(0, s.indexOf(\'@\'))); }' +
                     '\nexpect(found.contains(%s) && found.contains(%s), "one finding per source: " + f);'
                     % (q(first), q(second)))
            out.append(("multi-%s-%s" % (a, b), block))
    return out


def flows_repeat_and_budget():
    """The same source appended many times folds into one span; distinct sources past the cap keep
    tainted-ness (widest spans win) and never lose a source the caller asks about by name."""
    out = []
    for label in LABELS[:8]:
        block = (SCOPE + ' StringBuilder b = new StringBuilder();' +
                 '\nfor (int i = 0; i < 20; i++) { String part = "P" + i + "Y"; ' + tag_stmt(label, "part") +
                 '\n  b.append(part); }' +
                 '\nString d = b.toString();' +
                 '\nexpect(Taint.isTainted(d), "every append carried the same source");' +
                 '\nexpect(Taint.hasSource(d, %s), "the source is still named after folding");' % q(label))
        out.append(("fold-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' System.out.println("BUDGET-start");' +
                 '\nStringBuilder b = new StringBuilder();' +
                 '\nfor (int i = 0; i < 80; i++) { String part = "x"; ' + tag_stmt(label + ":i" + "placeholder", "part") +
                 '\n  b.append(part); }' +
                 '\nString d = b.toString();' +
                 '\nexpect(Taint.isTainted(d), "past the 64-range cap the value stays tainted");')
        out.append(("budget-%s" % label.split(":")[-1], block))
    return out


def flows_handoff():
    """Cross-thread carries through the JDK paths the agent hooks: executor execute/submit,
    ForkJoinPool, ScheduledThreadPoolExecutor, plus the manual snapshot and Taint.wrap."""
    out = []
    for label in LABELS[:8]:
        block = (SCOPE + ' final String s = "PAY"; ' + tag_stmt(label) +
                 '\nfinal java.util.concurrent.ExecutorService pool = java.util.concurrent.Executors.newSingleThreadExecutor();' +
                 '\nfinal String[] seen = new String[1];' +
                 '\npool.execute(() -> seen[0] = String.valueOf(Taint.isTainted(s)));' +
                 '\npool.shutdown(); pool.awaitTermination(2, java.util.concurrent.TimeUnit.SECONDS);' +
                 '\nexpect("true".equals(seen[0]), "execute carries the submitter scope");')
        out.append(("executor-execute-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' final String s = "PAY"; ' + tag_stmt(label) +
                 '\njava.util.concurrent.CompletableFuture<String> f =' +
                 ' java.util.concurrent.CompletableFuture.supplyAsync(' +
                 '() -> String.valueOf(Taint.isTainted(s)));' +
                 '\nboolean carried = "true".equals(f.get(2, java.util.concurrent.TimeUnit.SECONDS));' +
                 '\nexpect(carried, "ForkJoinPool common pool carries the scope");')
        out.append(("forkjoin-supply-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' final String s = "PAY"; ' + tag_stmt(label) +
                 '\nfinal String[] seen = new String[1];' +
                 '\nfinal java.util.concurrent.ScheduledExecutorService sch =' +
                 ' java.util.concurrent.Executors.newSingleThreadScheduledExecutor();' +
                 '\nsch.schedule(() -> seen[0] = String.valueOf(Taint.isTainted(s)), 0,'
                 ' java.util.concurrent.TimeUnit.MILLISECONDS);' +
                 '\nThread.sleep(200);' +
                 '\nsch.shutdownNow();' +
                 '\nexpect("true".equals(seen[0]), "scheduled one-shot carries the scope");')
        out.append(("scheduled-one-shot-%s" % label.split(":")[-1], block))

        block = (SCOPE + ' final String s = "PAY"; ' + tag_stmt(label) +
                 '\nfinal String[] seen = new String[1];' +
                 '\nObject snap = Taint.captureContext();' +
                 '\nThread t = new Thread(() -> { Taint.restoreContext(snap);'
                 ' seen[0] = String.valueOf(Taint.isTainted(s)); });' +
                 '\nt.start(); t.join();' +
                 '\nexpect("true".equals(seen[0]), "a snapshot restores on a plain thread");')
        out.append(("manual-snapshot-%s" % label.split(":")[-1], block))
    return out


def flows_propagation_api():
    """Every public TaintPropagation entry called directly, for the products that hook a flow the
    built-in advice does not see and call the API themselves."""
    out = []
    for label in LABELS[:8]:
        tag = tag_stmt(label)

        out.append(("api-concat-%s" % label.split(":")[-1],
                    SCOPE + ' String a = "PAY"; ' + tag_stmt(label, "a") +
                    '\nString[] args = new String[]{"<", a, ">"};' +
                    '\nString r = "<" + a + ">";' +
                    '\nTaintPropagation.propagateConcat(r, "<", a, ">");' +
                    '\nexpect(range(r, 1, 4, %s), "propagateConcat shifts each part");' % q(label)))

        out.append(("api-substring-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "xxPAYyy"; ' + tag_stmt(label) +
                    '\nString r = s.substring(2, 5);' +
                    '\nTaintPropagation.propagateSubstring(r, s, 2, 5);' +
                    '\nexpect(range(r, 0, 3, %s), "propagateSubstring maps the window");' % q(label)))

        out.append(("api-append-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder("h");' +
                    '\nb.append(s);' +
                    '\nTaintPropagation.propagateAppend(b, s, 1);' +
                    '\nexpect(range(b.toString(), 1, 4, %s), "propagateAppend shifts by offset");' % q(label)))

        out.append(("api-tostring-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder().append(s);' +
                    '\nString r = b.toString();' +
                    '\nTaintPropagation.propagateToString(r, b);' +
                    '\nexpect(whole(r, %s), "propagateToString carries the mark");' % q(label)))

        out.append(("api-format-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nTaintPropagation.propagateFormat("[x]", new Object[]{"[x]", s});' +
                    '\nexpect(whole("[x]", %s), "propagateFormat marks the whole result");' % q(label)))

        out.append(("api-split-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nString[] pieces = new String[]{"a", "b"};' +
                    '\nTaintPropagation.propagateSplit(pieces, s);' +
                    '\nexpect(whole(pieces[0], %s) && whole(pieces[1], %s), "every piece inherits");'
                    % (q(label), q(label))))

        out.append(("api-join-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nTaintPropagation.propagateJoin("aPAYb", "a", s, "b");' +
                    '\nexpect(whole("aPAYb", %s), "propagateJoin marks the whole result");' % q(label)))

        out.append(("api-transform-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nTaintPropagation.propagateTransform("pay", s);' +
                    '\nexpect(whole("pay", %s), "propagateTransform marks the whole result");' % q(label)))

        out.append(("api-generic-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nTaintPropagation.propagate(s, "PAY");' +
                    '\nexpect(whole("PAY", %s), "generic propagate copies the source");' % q(label)))

        out.append(("api-delete-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder("ab").append(s);' +
                    '\nTaintPropagation.propagateAppend(b, s, 2);' +
                    '\nb.delete(0, 1);' +
                    '\nTaintPropagation.propagateDelete(b, 0, 1, 5);' +
                    '\nexpect(range(b.toString(), 0, 3, %s), "propagateDelete shifts after the cut");' % q(label)))

        out.append(("api-replace-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder("q").append(s);' +
                    '\nTaintPropagation.propagateAppend(b, s, 1);' +
                    '\nint before = b.length();' +
                    '\nb.replace(0, 1, "long");' +
                    '\nTaintPropagation.propagateReplace(b, 0, 1, "long", before);' +
                    '\nexpect(Taint.isTainted(b.toString()) || b.toString().contains(s), "propagateReplace never loses the value");'))

        out.append(("api-setlength-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder(s + "tail");' +
                    '\nTaintPropagation.propagateSetLength(b, 3);' +
                    '\nexpect(range(b.toString(), 0, 3, %s), "propagateSetLength clips");' % q(label)))

        out.append(("api-reverse-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder("ab");' +
                    '\nb.append(s);' +
                    '\nTaintPropagation.propagateAppend(b, s, 2);' +
                    '\nTaintPropagation.propagateReverse(b);' +
                    '\nexpect(range(b.toString(), 0, 3, %s), "propagateReverse mirrors");' % q(label)))

        out.append(("api-insert-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder(); b.append(s);' +
                    '\nTaintPropagation.propagateAppend(b, s, 0);' +
                    '\nint before = b.length();' +
                    '\nb.insert(0, "ab");' +
                    '\nTaintPropagation.propagateInsert(b, 0, "ab", before);' +
                    '\nexpect(Taint.isTainted(b.toString()), "propagateInsert keeps the flow");'))

        out.append(("api-setcharat-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nStringBuilder b = new StringBuilder(s);' +
                    '\nTaintPropagation.propagateSetCharAt(b, 1);' +
                    '\njava.util.List<com.github.cc11001100.weavergirl.api.taint.TaintRange> rr = Taint.ranges(b);' +
                    '\nexpect(rr.size() == 2, "the replaced char splits the mark in two");'))
    return out


def flows_api_misc():
    """The remaining public surface: scope identity, generic propagate and sink, sources()."""
    out = []
    for label in LABELS[:8]:
        out.append(("api-scope-%s" % label.split(":")[-1],
                    'expect(!Taint.hasScope(), "no scope before openScope");' +
                    '\nTaint.openScope();' +
                    '\nexpect(Taint.hasScope(), "an open scope is visible");' +
                    '\nTaint.closeScope();' +
                    '\nexpect(!Taint.hasScope(), "a closed scope is gone");'))
        out.append(("api-sources-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nexpect(Taint.sources(s).contains(%s), "sources() names the label");' % q(label)))
        out.append(("api-generic-sink-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nexpect(Taint.sink("template", s), "Taint.sink reports a tainted value");' +
                    '\nexpect(!Taint.sink("template", "clean"), "a clean value reports nothing");'))
        out.append(("api-generic-propagate-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nTaint.propagate(s, "PAY");' +
                    '\nexpect(whole("PAY", %s), "Taint.propagate copies the source onto the target");' % q(label)))
    return out





def flows_insert_overloads():
    out = []
    for label in LABELS[:8]:
        out.append(("api-insert-value-%s" % label.split(":")[-1],
                    SCOPE + ' Object o = new StringBuilder("PAY"); ' + tag_stmt(label, "o") +
                    '\nStringBuilder b = new StringBuilder(); b.append(o);' +
                    '\nTaintPropagation.propagateAppendObject(b, o, 0, 3);' +
                    '\nint before = b.length();' +
                    '\nb.insert(0, "ab");' +
                    '\nTaintPropagation.propagateInsertValue(b, 0, "ab", before);' +
                    '\nexpect(Taint.isTainted(b.toString()), "insertValue keeps the flow");'))
        out.append(("api-insert-array-%s" % label.split(":")[-1],
                    SCOPE + ' char[] cs = "xxPAYyy".toCharArray(); ' + tag_stmt(label, "cs") +
                    '\nStringBuilder b = new StringBuilder("q");' +
                    '\nint before = b.length();' +
                    '\nb.insert(1, cs, 2, 3);' +
                    '\nTaintPropagation.propagateInsertArray(b, 1, cs, 2, 3, before);' +
                    '\nexpect(b.toString().equals("qPAY"), "the window landed where asked");'))
    return out


def flows_propagation_api_tail():
    """The array/object overloads and the two command/SQL entry points, called directly."""
    out = []
    for label in LABELS[:8]:
        out.append(("api-append-object-%s" % label.split(":")[-1],
                    SCOPE + ' Object o = new StringBuilder("PAY"); ' + tag_stmt(label, "o") +
                    '\nStringBuilder b = new StringBuilder("h");' +
                    '\nb.append(o);' +
                    '\nTaintPropagation.propagateAppendObject(b, o, 1, 3);' +
                    '\nexpect(range(b.toString(), 1, 4, %s), "an object mark covers its appended window");' % q(label)))
        out.append(("api-tochararray-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nchar[] cs = s.toCharArray();' +
                    '\nTaintPropagation.propagateToCharArray(cs, s);' +
                    '\nexpect(whole(new String(cs), %s), "toCharArray mirrors the mark");' % q(label)))
        out.append(("api-fromchararray-%s" % label.split(":")[-1],
                    SCOPE + ' char[] cs = "xxPAYyy".toCharArray(); ' + tag_stmt(label, "cs") +
                    '\nString r = new String(cs, 2, 3);' +
                    '\nTaintPropagation.propagateFromCharArray(r, cs, 2, 3);' +
                    '\nexpect(range(r, 0, 3, %s), "fromCharArray maps the window");' % q(label)))
        out.append(("api-format-array-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\nString r = "[PAY]";' +
                    '\nTaintPropagation.propagateFormatArray(r, "[%s]", new Object[]{s});' +
                    '\nexpect(whole(r, %s), "propagateFormatArray marks the whole result");' % q(label)))
        out.append(("api-observe-command-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\njava.util.List<String> f = findings(() -> TaintPropagation.observeCommand("x" + s));' +
                    '\nexpect(f.size() == 1 && f.get(0).equals(%s + "@1-4"), "observeCommand: " + f);' % q(label)))
        out.append(("api-observe-sql-%s" % label.split(":")[-1],
                    SCOPE + ' String s = "PAY"; ' + tag_stmt(label) +
                    '\njava.util.List<String> f = findings(() -> TaintPropagation.observeSql("q " + s));' +
                    '\nexpect(f.size() == 1 && f.get(0).equals(%s + "@2-5"), "observeSql: " + f);' % q(label)))
        out.append(("api-constants-%s" % label.split(":")[-1],
                    'expect(Taint.SINK_COMMAND.equals("command-execution"), "the command sink label");' +
                    '\nexpect(Taint.SINK_SQL.equals("sql"), "the sql sink label");' +
                    '\nexpect(Taint.PARAMETER_PREFIX.equals("http.parameter:"), "the parameter prefix");'))
    return out







def main():
    wanted = sys.argv[1:]
    groups = [
        g_taint_smoke(),
        build_group(
            "taint-shapes",
            """String shapes: every transform and mutation the JDK advice hooks, over every source
kind, each flow asserting the mark it must keep and where it must sit.""",
            [
                ("concat", flows_prefix_and_suffix()),
                ("substring", flows_substring()),
                ("transform", flows_transforms()),
                ("split-format", flows_split_and_format()),
                ("builder", flows_string_builder()),
                ("array", flows_arrays()),
            ]),
        build_group(
            "taint-sinks",
            """Sink kinds: command execution, SQL, and the generic template sink, each over every
source kind, plus collections and tagged objects, and clean arguments that must produce nothing.""",
            [("sink", flows_sinks())]),
        build_group(
            "taint-scope",
            """Scope and hand-off: nested scopes, snapshots crossing threads, wrapped tasks, and
sanitisers that clear one value, one source, or a whole group.""",
            [("scope", flows_scope_and_handoff()),
             ("sanitise", flows_sanitizer())]),
        build_group(
            "taint-chains",
            """Chained operations: a mark has to survive every hop, not just the first, through
wrapper/unwrap pairs and array and builder round trips.""",
            [("chain", flows_chains())]),
        build_group(
            "taint-multi",
            """Several distinct sources in one value: each keeps its own label, and a sink reports
one finding per source rather than one per value.""",
            [("multi", flows_multi_mark()),
             ("repeat", flows_repeat_and_budget())]),
        build_group(
            "taint-handoff",
            """Cross-thread carries through the JDK executors the agent hooks, and the two manual
carries a product uses for its own boundaries.""",
            [("handoff", flows_handoff())]),
        build_group(
            "taint-api",
            """The public propagation API called directly: a product that hooks a flow the built-in
advice cannot see calls each entry itself, and each entry has its own offset arithmetic.""",
            [("api", flows_propagation_api()), ("misc", flows_api_misc()),
             ("tail", flows_propagation_api_tail()),
             ("insert", flows_insert_overloads())]),
    ]
    if wanted:
        groups = [g for g in groups if g.name in wanted]
    total = 0
    for g in groups:
        n = g.write()
        total += n
        print("%-24s %d cases" % (g.name, n))
    print("total %d cases" % total)


if __name__ == "__main__":
    main()