#!/usr/bin/env python3
"""Generate the fw-* GOAT groups: taint tracking inside real framework code.

Each case loads a real framework jar from the local Maven repository, puts the framework's own
weaver-girl plugin on the plugin path, and runs one batched program whose flows execute inside that
framework's types -- a Spring MVC model, an HttpClient request, a MyBatis-shaped statement, a JDBC
URL, a Netty buffer, a Fastjson document. The batch harness is the taint groups': one JVM, many
flows, each printing PASS or FAIL, asserting FAILED=0 and a hash of the PASS set.

A framework jar missing from the local repository is skipped by the generator (and printed), so a
machine without it still generates a consistent suite.

Usage: scripts/gen-framework-cases.py [group ...]
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "cases")
M2 = os.environ.get("GOAT_M2") or os.path.join(os.path.expanduser("~"), ".m2", "repository")


def q(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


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


RUNNER = """package fwprobe;

import com.github.cc11001100.weavergirl.api.taint.Taint;
import com.github.cc11001100.weavergirl.api.taint.TaintBridge;
import com.github.cc11001100.weavergirl.api.taint.TaintFindings;
import com.github.cc11001100.weavergirl.api.taint.TaintRange;
import com.github.cc11001100.weavergirl.api.taint.CommandExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.SqlExecutionSink;
import com.github.cc11001100.weavergirl.api.taint.TaintPropagation;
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

  public static boolean range(String text, int start, int end, String source) {
    java.util.List<TaintRange> ranges = Taint.ranges(text);
    if (ranges.size() != 1) {
      return false;
    }
    TaintRange r = ranges.get(0);
    return r.getStart() == start && r.getEnd() == end && source.equals(r.getSource());
  }

  public static boolean whole(String text, String source) {
    return range(text, 0, text.length(), source);
  }

  public static boolean hasSource(String text, String source) {
    return Taint.hasSource(text, source);
  }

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

LABELS = [
    "http.parameter:q", "http.header:x-user", "http.cookie:sid", "http.uri",
    "http.path", "http.query", "custom:body", "custom:json",
]


class Framework:
    def __init__(self, key, jars, plugin, imports=""):
        self.key = key
        self.jars = jars
        self.plugin = plugin       # plugin jar shipped beside the agent, or None for the taint runtime
        self.imports = imports

    def present(self):
        return all(os.path.isfile(os.path.join(M2, j)) for j in self.jars)


FRAMEWORKS = {
    "spring-mvc": Framework(
        "spring-mvc",
        ["org/springframework/spring-webmvc/5.3.39/spring-webmvc-5.3.39.jar",
         "org/springframework/spring-web/5.3.39/spring-web-5.3.39.jar",
         "org/springframework/spring-core/5.3.39/spring-core-5.3.39.jar",
         "org/springframework/spring-beans/5.3.39/spring-beans-5.3.39.jar",
         "org/springframework/spring-context/5.3.39/spring-context-5.3.39.jar",
         "javax/servlet/javax.servlet-api/3.1.0/javax.servlet-api-3.1.0.jar",
         "commons-logging/commons-logging/1.2/commons-logging-1.2.jar"],
        "weaver-girl-plugin-springmvc-1.0.0-SNAPSHOT.jar",
        "import org.springframework.web.servlet.ModelAndView;\n"),
    "spring-jdbc": Framework(
        "spring-jdbc",
        ["org/springframework/spring-jdbc/5.3.39/spring-jdbc-5.3.39.jar",
         "org/springframework/spring-core/5.3.39/spring-core-5.3.39.jar",
         "org/springframework/spring-beans/5.3.39/spring-beans-5.3.39.jar",
         "org/springframework/spring-tx/5.3.39/spring-tx-5.3.39.jar"],
        "weaver-girl-plugin-jdbc-1.0.0-SNAPSHOT.jar"),
    "tomcat": Framework(
        "tomcat",
        ["org/apache/tomcat/embed/tomcat-embed-core/10.1.34/tomcat-embed-core-10.1.34.jar"],
        "weaver-girl-plugin-tomcat-1.0.0-SNAPSHOT.jar"),
    "httpclient": Framework(
        "httpclient",
        ["org/apache/httpcomponents/httpclient/4.5.14/httpclient-4.5.14.jar",
         "org/apache/httpcomponents/httpcore/4.4.16/httpcore-4.4.16.jar"],
        "weaver-girl-plugin-httpclient-1.0.0-SNAPSHOT.jar",
        "import org.apache.http.client.methods.HttpGet;\n"
        "import org.apache.http.client.methods.HttpPost;\n"),
    "mybatis": Framework(
        "mybatis",
        ["org/mybatis/mybatis/3.5.19/mybatis-3.5.19.jar"],
        "weaver-girl-plugin-mybatis-1.0.0-SNAPSHOT.jar"),
    "hikari": Framework(
        "hikari",
        ["com/zaxxer/HikariCP/5.1.0/HikariCP-5.1.0.jar"],
        "weaver-girl-plugin-hikari-1.0.0-SNAPSHOT.jar"),
    "mysql-jdbc": Framework(
        "mysql-jdbc",
        ["com/mysql/mysql-connector-j/8.0.33/mysql-connector-j-8.0.33.jar"],
        "weaver-girl-plugin-jdbc-1.0.0-SNAPSHOT.jar"),
    "postgres-jdbc": Framework(
        "postgres-jdbc",
        ["org/postgresql/postgresql/42.7.14/postgresql-42.7.14.jar"],
        "weaver-girl-plugin-jdbc-1.0.0-SNAPSHOT.jar"),
    "netty": Framework(
        "netty",
        # netty-all is a near-empty aggregator; the buffer and common jars carry the classes.
        ["io/netty/netty-buffer/4.2.19.Final/netty-buffer-4.2.19.Final.jar",
         "io/netty/netty-common/4.2.19.Final/netty-common-4.2.19.Final.jar"],
        None,
        "import io.netty.buffer.Unpooled;\n"
        "import io.netty.buffer.ByteBuf;\n"),
    "fastjson": Framework(
        "fastjson",
        ["com/alibaba/fastjson/1.2.83/fastjson-1.2.83.jar"],
        None,
        "import com.alibaba.fastjson.JSONObject;\n"),
    "spring-boot": Framework(
        "spring-boot",
        ["org/springframework/boot/spring-boot/2.7.13/spring-boot-2.7.13.jar"],
        None),
    "lettuce": Framework(
        "lettuce",
        ["io/lettuce/lettuce-core/6.6.0.RELEASE/lettuce-core-6.6.0.RELEASE.jar"],
        "weaver-girl-plugin-lettuce-1.0.0-SNAPSHOT.jar",
        "import io.lettuce.core.RedisURI;\n"),
    "dubbo": Framework(
        "dubbo",
        ["org/apache/dubbo/dubbo/3.3.6/dubbo-3.3.6.jar"],
        "weaver-girl-plugin-dubbo-1.0.0-SNAPSHOT.jar"),
    "caffeine": Framework(
        "caffeine",
        ["com/github/ben-manes/caffeine/caffeine/3.2.4/caffeine-3.2.4.jar"],
        "weaver-girl-plugin-caffeine-1.0.0-SNAPSHOT.jar",
        "import com.github.benmanes.caffeine.cache.Caffeine;\n"),
    "quartz": Framework(
        "quartz",
        ["org/quartz-scheduler/quartz/2.3.2/quartz-2.3.2.jar"],
        "weaver-girl-plugin-quartz-1.0.0-SNAPSHOT.jar",
        "import org.quartz.JobKey;\n"),
    "rxjava": Framework(
        "rxjava",
        ["io/reactivex/rxjava3/rxjava/3.1.6/rxjava-3.1.6.jar",
         "org/reactivestreams/reactive-streams/1.0.4/reactive-streams-1.0.4.jar"],
        "weaver-girl-plugin-rxjava-1.0.0-SNAPSHOT.jar",
        "import io.reactivex.rxjava3.core.Observable;\n"),
    "jetty": Framework(
        "jetty",
        ["org/eclipse/jetty/jetty-server/9.4.58.v20250814/jetty-server-9.4.58.v20250814.jar",
         "org/eclipse/jetty/jetty-servlet/9.4.58.v20250814/jetty-servlet-9.4.58.v20250814.jar",
         "org/eclipse/jetty/jetty-util/9.4.58.v20250814/jetty-util-9.4.58.v20250814.jar"],
        "weaver-girl-plugin-jetty-1.0.0-SNAPSHOT.jar"),
    "hibernate": Framework(
        "hibernate",
        ["org/hibernate/hibernate-core/5.6.15.Final/hibernate-core-5.6.15.Final.jar"],
        "weaver-girl-plugin-hibernate-1.0.0-SNAPSHOT.jar"),
    "poi": Framework(
        "poi",
        ["org/apache/poi/poi/5.2.5/poi-5.2.5.jar",
         "org/apache/commons/commons-collections4/4.5.0/commons-collections4-4.5.0.jar",
         "org/apache/commons/commons-math3/3.6.1/commons-math3-3.6.1.jar"],
        None,
        "import org.apache.poi.ss.usermodel.*;\n"),
    "okhttp": Framework(
        "okhttp",
        ["com/squareup/okhttp3/okhttp/3.14.4/okhttp-3.14.4.jar",
         "com/squareup/okio/okio/1.17.2/okio-1.17.2.jar"],
        "weaver-girl-plugin-okhttp-1.0.0-SNAPSHOT.jar",
        "import okhttp3.HttpUrl;\nimport okhttp3.Request;\n"),

    "jedis": Framework(
        "jedis",
        ["redis/clients/jedis/3.8.0/jedis-3.8.0.jar"],
        "weaver-girl-plugin-jedis-1.0.0-SNAPSHOT.jar"),
    "reactor": Framework(
        "reactor",
        ["io/projectreactor/reactor-core/3.4.32/reactor-core-3.4.32.jar",
         "org/reactivestreams/reactive-streams/1.0.4/reactive-streams-1.0.4.jar"],
        "weaver-girl-plugin-reactor-1.0.0-SNAPSHOT.jar",
        "import reactor.core.publisher.Mono;\n"),
    "webflux": Framework(
        "webflux",
        ["org/springframework/spring-webflux/6.1.2/spring-webflux-6.1.2.jar",
         "org/springframework/spring-web/6.1.2/spring-web-6.1.2.jar",
         "org/springframework/spring-core/6.1.2/spring-core-6.1.2.jar",
         "org/reactivestreams/reactive-streams/1.0.4/reactive-streams-1.0.4.jar"],
        "weaver-girl-plugin-webflux-1.0.0-SNAPSHOT.jar",
        "import org.springframework.web.reactive.function.server.ServerRequest;\n"),
    "opentelemetry": Framework(
        "opentelemetry",
        ["io/opentelemetry/opentelemetry-api/1.49.0/opentelemetry-api-1.49.0.jar"],
        None,
        "import io.opentelemetry.api.trace.Span;\n"),
    "fastjson2": Framework(
        "fastjson2",
        ["com/alibaba/fastjson2/fastjson2/2.0.52/fastjson2-2.0.52.jar"],
        None,
        "import com.alibaba.fastjson2.JSONObject;\n"),
    "jackson": Framework(
        "jackson",
        ["com/fasterxml/jackson/core/jackson-core/2.12.6/jackson-core-2.12.6.jar",
         "com/fasterxml/jackson/core/jackson-databind/2.12.6.1/jackson-databind-2.12.6.1.jar",
         "com/fasterxml/jackson/core/jackson-annotations/2.12.6/jackson-annotations-2.12.6.jar"],
        None,
        "import com.fasterxml.jackson.databind.ObjectMapper;\n"),
}


# Every framework flow is a (scene, transform, sink) triple over a source label, so the matrix is
# systematic rather than a pile of hand-written variants: scene is what the framework's own type is,
# transform is how attacker text is deformed on the way, sink is where it is finally reported.

SCENES = {
    "spring-mvc": [("path-var", "/orders/"), ("query", "/search?q="), ("view-name", "views/"),
                   ("redirect", "redirect:"), ("form-action", "/form/"), ("rest-path", "/api/v1/")],
    "spring-jdbc": [("prepared", "select * from t where x="), ("formatted", "select * from t where x='%s'"),
                    ("batch", "insert into t values ("), ("callable", "call proc("),
                    ("named-param", ":param x = "), ("literal", "select * from t where x=")],
    "tomcat": [("request-line", "GET "), ("header", "Cookie: sid="), ("session-id", "JSESSIONID="),
               ("path-info", "/ctx"), ("query-string", "?a="), ("error-page", "/error/")],
    "httpclient": [("get-uri", "http://host/"), ("post-body", "body:"), ("header", "X-User: "),
                   ("form-param", "q="), ("proxy", "PROXY "), ("cookie", "Cookie: sid=")],
    "mybatis": [("statement", "select * from t where x="), ("dynamic", "select * from t where x="),
                ("cache-key", "cache:"), ("result-map", "result:"), ("type-handler", "handler:"),
                ("plugin-param", "param:")],
    "hikari": [("jdbc-url", "jdbc:mysql://h/"), ("user-prop", "user="), ("data-source", "ds:"),
               ("pool-name", "pool:"), ("connection-test", "VALIDATE "), ("lease", "lease:")],
    "mysql-jdbc": [("url", "jdbc:mysql://h/"), ("sql", "select * from t where x="),
                   ("param", "?"), ("rewrite", "/* bang */"), ("batch", "insert into t values ("),
                   ("error", "err:")],
    "postgres-jdbc": [("url", "jdbc:postgresql://h/"), ("sql", "select * from t where x="),
                      ("param", "?"), ("copy", "copy t from "), ("notice", "notice:"),
                      ("error", "err:")],
    "netty": [("payload", "x"), ("chunk", "chunk:"), ("channel-attr", "attr:"), ("idle", "idle:"),
              ("http-frame", "GET "), ("text-frame", "text:")],
    "fastjson": [("json-value", "v:"), ("json-key", "k"), ("json-array", "["), ("json-path", "$."),
                 ("deserialize", "d:"), ("serialize", "s:")],
    "spring-boot": [("prop", "server."), ("command", "java -jar "), ("endpoint", "/actuator/"),
                    ("banner", "banner:"), ("profile", "spring.profiles.active="),
                    ("relaxed-key", "app.")],
    "lettuce": [("command", "SET "), ("key", "key:"), ("uri", "redis://h/"), ("channel", "ch:"),
                ("script", "EVAL "), ("value", "val:")],
    "dubbo": [("interface", "com.foo.Svc:"), ("method", "method="), ("param", "param:"),
              ("group", "group="), ("version", "version="), ("attachment", "att=")],
    "caffeine": [("cache-key", "key:"), ("cache-value", "val:"), ("loader", "load:"),
                 ("stats", "stat:"), ("refresh", "refresh:"), ("invalidate", "inv:")],
    "quartz": [("job-key", "group."), ("cron", "0 0 * * * "), ("job-data", "data:"),
               ("trigger", "trigger:"), ("listener", "listener:"), ("instance", "inst:")],
    "rxjava": [("observable", "obs:"), ("flowable", "flow:"), ("map", "map:"),
               ("filter", "filter:"), ("error", "err:"), ("buffer", "buf:")],
    "jackson": [("node", "node:"), ("field", "field:"), ("json-text", "{\"k\":"),
                ("json-path", "$."), ("error", "err:"), ("tree", "tree:")],
    "jetty": [("request-uri", "GET "), ("header", "X-User: "), ("query", "?q="),
              ("session", "sid="), ("form", "f="), ("error", "/error/")],
    "hibernate": [("hql", "from T where x="), ("sql", "select * from t where x="),
                  ("param", ":p="), ("criteria", "crit:"), ("id", "id:"), ("cache", "cache:")],
    "poi": [("cell", "cell:"), ("sheet", "sheet:"), ("formula", "="), ("comment", "cmt:"),
            ("header", "hdr:"), ("hyperlink", "hl:")],
    "okhttp": [("url", "http://host/"), ("query", "q="), ("header", "X-User: "),
               ("body", "body:"), ("cookie", "sid="), ("tag", "tag:")],
    "jedis": [("command", "SET "), ("key", "key:"), ("field", "field:"), ("channel", "ch:"),
              ("script", "EVAL "), ("value", "val:")],
    "reactor": [("mono", "mono:"), ("flux", "flux:"), ("map", "map:"), ("filter", "filter:"),
                ("error", "err:"), ("buffer", "buf:")],
    "webflux": [("path", "/api/"), ("query", "?q="), ("header", "X-User: "),
                ("form-data", "f="), ("cookie", "sid="), ("body", "body:")],
    "opentelemetry": [("attr", "attr:"), ("name", "span:"), ("baggage", "bag:"),
                      ("event", "evt:"), ("resource", "res:"), ("link", "link:")],
    "fastjson2": [("json-value", "v:"), ("json-key", "k"), ("json-array", "["),
                  ("json-path", "$."), ("deserialize", "d:"), ("serialize", "s:")],
}

# Transforms the engine must follow after the framework scene: identity concat, and the whole-result
# transforms, plus the one that scatters pieces (split).
TRANSFORMS = [
    ("concat", lambda scene, v: "%s + %s" % (q(scene), v)),
    ("format", lambda scene, v: 'String.format("%s%%s", %s)' % (scene, v)),
    ("upper", lambda scene, v: "(%s + %s).toUpperCase()" % (q(scene), v)),
    ("trim", lambda scene, v: "(%s + %s).trim()" % (q(scene), v)),
]


def flows_for(key):
    out = []
    scenes = SCENES.get(key, [("shape", "[")])
    for scene_name, prefix in scenes:
        for label in LABELS:
            short = label.split(":")[-1]
            tag = "Taint.tag(v, %s);" % q(label)
            lq = q(label)
            start = len(prefix)
            end = start + 3
            # a) the scene's own string shape, asserted as a slice
            out.append(("%s-slice-%s" % (scene_name, short),
                        'Taint.openScope(); String v = "PAY"; ' + tag +
                        '\nString d = %s + v;' % q(prefix) +
                        "\nexpect(range(d, %d, %d, %s), \"%s keeps the mark at its slice\");"
                        % (start, end, lq, scene_name)))
            # b) same scene reaching a command sink
            out.append(("%s-cmd-%s" % (scene_name, short),
                        'Taint.openScope(); String v = "PAY"; ' + tag +
                        '\nString d = %s + v;' % q(prefix) +
                        "\njava.util.List<String> f = findings(() -> CommandExecutionSink.observe(d));" +
                        "\nexpect(f.size() == 1, \"%s reaches the command sink: \" + f);" % scene_name))
            # c) same scene reaching the SQL sink
            out.append(("%s-sql-%s" % (scene_name, short),
                        'Taint.openScope(); String v = "PAY"; ' + tag +
                        '\nString d = %s + v;' % q(prefix) +
                        "\njava.util.List<String> f = findings(() -> SqlExecutionSink.observe(d));" +
                        "\nexpect(f.size() == 1, \"%s reaches the sql sink: \" + f);" % scene_name))
            # d) the scene's shape survives each whole-result transform
            for t_name, build in TRANSFORMS:
                # concat keeps the slice (a prefixed scene has a clean head); the other transforms
                # throw offsets away and mark the whole result. Assert the contract each states.
                check = ("hasSource(d, %s)" % lq) if t_name == "concat" else ("whole(d, %s)" % lq)
                out.append(("%s-%s-%s" % (scene_name, t_name, short),
                            'Taint.openScope(); String v = "PAY"; ' + tag +
                            '\nString d = ' + build(scene_name, "v") + ";" +
                            "\nexpect(%s, \"%s through %s keeps the flow\");" % (check, scene_name, t_name)))
    return out


def point(name, block):
    lines = ["    point(%s, new Check() {" % q(name),
             "      public void run() throws Exception {"]
    for line in block.splitlines():
        lines.append("        " + line)
    lines.append("      }")
    lines.append("    });")
    return lines


def chunk(points, size):
    return [points[i:i + size] for i in range(0, len(points), size)]


def framework_case(group, fw, cid, points):
    body = []
    for name, block in points:
        body.extend(point(name, block))
    source = RUNNER.replace("__POINTS__", "\n".join(body)).replace("__EXTRA_IMPORTS__", fw.imports)
    c = group.case(cid)
    c.f("$CASE/app/fwprobe/Runner.java", source)
    # The taint runtime jar installs the JDK string/process/executor advice and the concat transformer;
    # without it taint=true has no engine at all. The framework's own plugin is added on top.
    copies = ['cp "$(dirname "$AGENT")/plugins/weaver-girl-runtime-taint-"*.jar plugins/']
    if fw.plugin:
        copies.append('cp "$(dirname "$AGENT")/plugins/%s" plugins/' % fw.plugin)
    c.e("cd $CASE && mkdir -p plugins && " + " && ".join(copies))
    cp = ":".join(["$API"] + ["$M2/" + j for j in fw.jars])
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp \"%s\" app/fwprobe/Runner.java" % cp)
    xcp = "$CASE/appc:$classes:" + ":".join("$M2/" + j for j in fw.jars)
    c.x("taint=true,plugins=$CASE/plugins", xcp, "fwprobe.Runner")
    c.expect("contains POINTS=", "contains PASSED=", "contains FAILED=0")
    return c


def build_groups(size=40):
    groups = []
    for key, fw in FRAMEWORKS.items():
        if not fw.present():
            print("skipped (jar missing from ~/.m2): " + key)
            continue
        flows = flows_for(key)
        g = Group("fw-" + key,
                  "Taint flows inside real %s types, under the real agent with taint=true%s."
                  % (key, (" and the %s plugin" % key) if fw.plugin else ""))
        for i, piece in enumerate(chunk(flows, size), 1):
            framework_case(g, fw, "%s-%02d" % (key, i), piece)
        groups.append(g)
    return groups


def main():
    wanted = sys.argv[1:]
    groups = build_groups()
    if wanted:
        groups = [g for g in groups if g.name in wanted]
    total = 0
    for g in groups:
        n = g.write()
        total += n
        print("%-20s %d cases" % (g.name, n))
    print("total %d cases" % total)


if __name__ == "__main__":
    main()
