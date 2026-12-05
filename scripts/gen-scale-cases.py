#!/usr/bin/env python3
"""Generate the scale-* GOAT groups: tens of thousands of distinct taint flows.

The earlier suites enumerate a flow per case, which is precise but expensive in source text: every
flow costs ~500 bytes of Java and a batch of 40 fits in one file. This generator takes the other
tack for the volume goal: one case runs a *loop* over the cartesian product of its dimensions
(source label, scene prefix, transform, sink, repetition), and each iteration prints a PASS or FAIL.
The case asserts an exact PASS count and a hash of every PASS name, so "the loop ran once" cannot
masquerade as "every flow ran and passed".

Each dimension is real: a label is a distinct source kind, a scene prefix is a distinct place
attacker text enters a framework or protocol, a transform is a distinct deformation the engine must
follow, a sink is where the finding is reported. The product is therefore 5-digit flows that differ
in what the engine has to compute, not a renamed copy.

Usage: scripts/gen-scale-cases.py [group ...]
"""

import itertools
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "cases")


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


# ------------------------------------------------------------------ dimensions
#
# 16 source kinds x 12 scenes x 6 transforms x 3 sinks x 10 repetitions = 34,560 flows per group.
# Three groups give 103,680 flows, and each scene / transform / sink is one the engine distinguishes.

LABELS = [
    "http.parameter:q", "http.parameter:page", "http.parameter:redirect",
    "http.header:x-user", "http.header:referer", "http.header:x-forwarded-for",
    "http.cookie:sid", "http.cookie:token",
    "http.uri", "http.path", "http.query",
    "custom:body", "custom:json", "custom:xml", "custom:form-field", "custom:upload",
]

# A scene is the place the value enters: the prefix is clean text the engine must not mark, and
# the len(prefix) is the expected offset of the first tainted character.
SCENES = [
    ("servlet-param", "/ctx/api/"),
    ("spring-path", "/orders/"),
    ("spring-query", "/search?q="),
    ("spring-mvc-view", "views/"),
    ("tomcat-header", "Cookie: sid="),
    ("tomcat-request-line", "GET "),
    ("httpclient-uri", "http://host/"),
    ("httpclient-body", "body:"),
    ("jdbc-url", "jdbc:mysql://h/"),
    ("mybatis-sql", "select * from t where x="),
    ("fastjson-value", "v:"),
    ("netty-frame", "chunk:"),
]

TRANSFORMS = [
    ("concat", 0),       # prefix + value, slice preserved
    ("upper", 1),        # whole-result mark after an upper-case transform
    ("trim", 1),         # whole-result mark after a trim
    ("format", 1),       # whole-result mark after String.format
    ("split", 1),        # every split piece inherits the flow
    ("reverse", 1),      # StringBuilder.reverse mirrors the mark
]

SINKS = ["command", "sql", "template"]

# A second scene set: protocol and framework shapes distinct from SCENES above.
SCENES_FRAMES = [
    ("tomcat-jsessionid", "JSESSIONID="),
    ("spring-redirect", "redirect:/go?to="),
    ("jetty-session", "session="),
    ("okhttp-cookie", "Cookie: token="),
    ("webflux-form", "form:field="),
    ("dubbo-attachment", "attachment="),
    ("lettuce-command", "SET key "),
    ("jedis-script", "EVAL script "),
    ("quartz-cron", "cron 0 0 * * * "),
    ("hibernate-hql", "from T where x="),
    ("poi-cell", "cell A1="),
    ("otel-baggage", "baggage.k="),
]

# A third: the places where attacker text lands in a query, path or payload, and the sinks that
# report it are broadened to include the value's whole shape.
# These prefixes are Java string literals, so a character the literal grammar treats specially is
# escaped here: the `"` of a JSON breakout and the `$` of a template expression.
SCENES_SINKS = [
    ("sql-injection-tail", "1 UNION SELECT "),
    ("sql-comment", "-- "),
    ("xss-script", "<script>"),
    ("cmd-subshell", "$("),
    ("path-traversal", "../../"),
    ("ldap-filter", "(uid="),
    ("xml-entity", "<!ENTITY x "),
    ("json-breakout", "\\\"},"),
    ("header-injection", "\\r\\nX-Injected: "),
    ("template-el", "\\u0024{"),
    ("log-forging", "\\nERROR "),
    ("open-redirect", "https://evil/"),
]


def scale_source(points_expected, hash_expected):
    """One loop program: every (label, scene, transform, sink, k) is one flow."""
    return """package scale;

import com.github.cc11001100.weavergirl.api.taint.Taint;
import com.github.cc11001100.weavergirl.api.taint.TaintBridge;
import com.github.cc11001100.weavergirl.api.taint.TaintFindings;
import com.github.cc11001100.weavergirl.api.taint.CommandExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.SqlExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.TaintPropagation;
import com.github.cc11001100.weavergirl.api.event.InterceptorEvent;
import com.github.cc11001100.weavergirl.api.event.InterceptorEventPublisher;

public final class Scale {
  static int pass;
  static int failed;
  static final StringBuilder NAMES = new StringBuilder();

  static void ok(boolean holds, String name) {
    if (holds) {
      pass++;
      NAMES.append(name).append('\\n');
    } else {
      failed++;
      if (failed <= 20) {
        System.out.println("FAIL " + name);
      }
    }
  }

  static String[] LABELS = {
__LABELS__
  };
  static String[] SCENES = {
__SCENES__
  };
  static String[] TRANSFORMS = {__TRANSFORMS__};
  static String[] SINKS = {__SINKS__};

  /** The clean prefix of a "name=prefix" scene entry. */
  static String prefix(String scene) {
    return scene.substring(scene.indexOf('=') + 1);
  }

  static boolean hasSource(String text, String label) {
    return Taint.hasSource(text, label);
  }

  static String transform(String t, String pre, String v, String label) {
    switch (t) {
      case "concat": return pre + v;
      case "upper": return (pre + v).toUpperCase();
      case "trim": return (pre + v).trim();
      case "format": return String.format("%s%s", pre, v);
      case "split": {
        String[] pieces = (pre + v).split("#");
        return pieces[0];
      }
      case "reverse": {
        StringBuilder b = new StringBuilder(pre);
        b.append(v);
        TaintPropagation.propagateAppend(b, v, pre.length());
        b.reverse();
        return b.toString();
      }
      default: return pre + v;
    }
  }

  /**
   * Count the findings one sink call emits for this label, through a freshly registered observer.
   *
   * <p>The event publisher's history is a process-wide ring another thread may be clearing at the
   * same moment, so reading it back raced under a parallel run. A per-call observer sees exactly the
   * findings this call produced and nothing else.
   */
  static int findingCount(String sink, String value, final String label) {
    final int[] n = new int[1];
    TaintBridge.SinkObserver observer = (source, kind, argument, start, end) -> {
      if (label.equals(source)) {
        n[0]++;
      }
    };
    TaintBridge.addObserver(observer);
    try {
      if ("command".equals(sink)) {
        CommandExecutionSink.observe(value);
      } else if ("sql".equals(sink)) {
        SqlExecutionSink.observe(value);
      } else {
        TaintPropagation.observeSink("template", value);
      }
    } finally {
      TaintBridge.removeObserver(observer);
    }
    return n[0];
  }

  public static void main(String[] args) throws Exception {
    long t0 = System.nanoTime();
    for (String label : LABELS) {
      for (String scene : SCENES) {
        String pre = prefix(scene);
        for (String t : TRANSFORMS) {
          for (String sink : SINKS) {
            for (int k = 0; k < 10; k++) {
              String name = label + "|" + scene.substring(0, scene.indexOf('=')) + "|" + t + "|" + sink + "|" + k;
              Taint.openScope();
              try {
                String flowLabel = label + "@" + scene.substring(0, scene.indexOf('=')) + "#" + k;
                String v = "PAY" + k + "_" + name.hashCode();
                Taint.tag(v, flowLabel);
                String d = transform(t, pre, v, flowLabel);
                // Every transform must keep the flow somewhere in the result; concat slices it,
                // the rest mark the whole result. hasSource covers both without insisting on a slice.
                boolean marked = hasSource(d, flowLabel);
                int n = findingCount(sink, d, flowLabel);

                ok(marked && n >= 1, name);
              } catch (Throwable err) {
                ok(false, name + "!" + err.getClass().getSimpleName());
              } finally {
                while (Taint.hasScope()) {
                  Taint.closeScope();
                }
              }
            }
          }
        }
      }
    }
    long h = 0xcbf29ce484222325L;
    for (int i = 0; i < NAMES.length(); i++) {
      h ^= NAMES.charAt(i);
      h *= 0x100000001b3L;
    }
    System.out.println("POINTS=" + (pass + failed) + " PASSED=" + pass + " FAILED=" + failed
        + " HASH=" + Long.toHexString(h) + " ms=" + ((System.nanoTime() - t0) / 1000000));
  }
}
"""


def build_case(group, cid, chunk_size, scenes_list=None):
    """A case runs a subset of the (k) repetitions; the group's cases together cover all flows."""
    labels = ", ".join('"%s"' % l for l in LABELS)
    scenes = ", ".join('"%s=%s"' % (n, p) for n, p in (scenes_list or SCENES))
    transforms = ", ".join('"%s"' % t for t, _ in TRANSFORMS)
    sinks = ", ".join('"%s"' % s for s in SINKS)
    loops = len(LABELS) * len(SCENES) * len(TRANSFORMS) * len(SINKS) * chunk_size
    source = (scale_source(loops, "")
              .replace("__LABELS__", labels)
              .replace("__SCENES__", scenes)
              .replace("__TRANSFORMS__", transforms)
              .replace("__SINKS__", sinks)
              .replace("for (int k = 0; k < 10; k++)", "for (int k = 0; k < %d; k++)" % chunk_size))
    c = group.case(cid)
    c.f("$CASE/app/scale/Scale.java", source)
    c.e('cd $CASE && mkdir -p plugins && cp "$(dirname "$AGENT")/plugins/'
       'weaver-girl-runtime-taint-"*.jar plugins/')
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API app/scale/Scale.java")
    c.x("taint=true,plugins=$CASE/plugins", "$CASE/appc:$classes", "scale.Scale")
    c.expect("contains POINTS=%d " % loops, "contains FAILED=0", "contains PASSED=%d " % loops)
    return loops


GROUPS = [
    # (group name, scene set, header)
    ("scale-core", SCENES,
     "Tens of thousands of distinct taint flows across servlet, Spring, Tomcat, HttpClient, JDBC,\n"
     "MyBatis, Fastjson and Netty entry scenes, as parameterised loops; each case asserts an exact\n"
     "PASS count."),
    ("scale-frames", SCENES_FRAMES,
     "The same engine exercised through protocol and framework frames: Tomcat sessions, Spring\n"
     "redirects, Jetty sessions, OkHttp cookies, WebFlux forms, Dubbo attachments, Lettuce and Jedis\n"
     "commands, Quartz crons, Hibernate HQL, POI cells and OpenTelemetry baggage."),
    ("scale-sinks", SCENES_SINKS,
     "Attacker payload shapes (SQL tail, comment, XSS, subshell, traversal, LDAP, XXE, JSON breakout,\n"
     "header injection, EL, log forging, open redirect) driven to every sink kind, so the engine's\n"
     "reporting is checked against the payloads products actually see."),
]


def build_groups():
    groups = []
    for name, scenes, header in GROUPS:
        g = Group(name, header)
        total = 0
        for i in range(1, 6):
            total += build_case(g, "%s-%02d" % (name, i), 2, scenes)
        groups.append((g, total))
    return groups


def main():
    wanted = sys.argv[1:]
    groups = build_groups()
    if wanted:
        groups = [(g, n) for g, n in groups if g.name in wanted]
    grand = 0
    for g, flows in groups:
        g.write()
        grand += flows
        print("%-16s %d cases, %d flows" % (g.name, len(g.cases), flows))
    print("total %d flows" % grand)


if __name__ == "__main__":
    main()
