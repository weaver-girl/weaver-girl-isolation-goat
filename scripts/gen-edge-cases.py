#!/usr/bin/env python3
"""Generate the edge-* GOAT groups.

Every case is a real JVM launch of colliding products under the packaged agent, asserted against a
promise the loader policy makes. A case earns its place by differing in what is loaded, how the jar
is shaped, or which promise it holds the loader to; renaming the same interceptor does not.

Usage: scripts/gen-edge-cases.py [group ...]   (no argument: every group)
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "cases")
API = "com.github.cc11001100.weavergirl.api"
IMPORTS = ["import %s.plugin.AbstractPlugin;" % API,
           "import %s.registry.InterceptorRegistry;" % API,
           "import %s.plugin.PluginContext;" % API]


class Case:
    def __init__(self, cid):
        self.cid = cid
        self.lines = []

    def f(self, path, content):
        self.lines.append("F " + path)
        self.lines.extend("| " + l if l else "|" for l in content.splitlines())
        return self

    def c(self, out, *srcs, cp=None):
        out = out if out.startswith("$") else "$CASE/" + out
        line = "C %s %s" % (out, " ".join(srcs))
        if cp:
            line += " +" + cp
        self.lines.append(line)
        return self

    def j(self, path, classes, providers, props=None):
        path = path if path.startswith("$") else "$CASE/" + path
        classes = classes if classes.startswith("$") else "$CASE/" + classes
        self.lines.append("J %s %s %s" % (path, classes, providers))
        if props:
            self.lines.append("P")
            self.lines.extend("| " + l for l in props.splitlines())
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

    def add(self, case):
        self.cases.append(case)
        return case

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


def src(name, body, cls="P", pkg="p", extra_imports=()):
    """Java source for a plugin class. body lines go inside the class, two spaces in."""
    lines = ["package %s;" % pkg] + IMPORTS + list(extra_imports)
    lines.append("public class %s extends AbstractPlugin {" % cls)
    lines.append('  public String name() { return "%s"; }' % name)
    for b in body.splitlines():
        lines.append("  " + b)
    lines.append("}")
    return "\n".join(lines)


def props(name, version="1.0.0", extra=""):
    text = "plugin.name=%s\nplugin.version=%s" % (name, version)
    return text + ("\n" + extra if extra else "")


PUBLIC_API_INVISIBLE = "APP ping=1"


def main(groups):
    total = 0
    for g in groups:
        n = g.write()
        total += n
        print("%-24s %d cases" % (g.name, n))
    print("total %d cases" % total)


# ------------------------------------------------------------------ visibility
def g_visibility():
    g = Group("edge-visibility", """Visibility edges: the exact boundary of the parent-first set, the
child-first promise inside a plugin, and how resources resolve.

A policy that gets one prefix wrong either lets a plugin shadow the agent's own classes or hides a
class the plugin legitimately ships. Each case pins one boundary.""")
    P = "vp"

    parent_first = [
        ("java.util.List", "BOOT"),
        ("javax.naming.InitialContext", "BOOT"),
        ("org.w3c.dom.Node", "BOOT"),
        ("org.xml.sax.InputSource", "BOOT"),
        ("com.sun.net.httpserver.HttpServer", "SELF"),
        ("com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin", "PARENT"),
        ("com.github.cc11001100.weavergirl.shade.org.slf4j.LoggerFactory", "PARENT"),
    ]
    for i, (cls, want) in enumerate(parent_first, 1):
        body = ("public void init(PluginContext c) {\n"
                "  try {\n"
                '    Class<?> k = Class.forName("%s", false, getClass().getClassLoader());\n'
                "    ClassLoader l = k.getClassLoader();\n"
                '    String tag = l == null ? "BOOT" : (l == AbstractPlugin.class.getClassLoader() ? "PARENT" : "SELF");\n'
                '    System.out.println("PF %s " + tag);\n'
                '  } catch (Throwable t) { System.out.println("PF %s INVISIBLE"); }\n'
                "}") % (cls, cls, cls)
        g.add(Case("parent-first-%d" % i)
              .f("$CASE/p/P.java", src("pf%d" % i, body, pkg=P))
              .c("$CASE/c", "$CASE/p/P.java")
              .j("plugins/pf.jar", "c", "vp.P")
              .x("plugins=$CASE/plugins", "$classes", "app.App")
              .expect("contains PF %s %s" % (cls, want), "contains " + PUBLIC_API_INVISIBLE))

    # A plugin class whose namespace is adjacent to a parent-first one resolves child-first.
    adjacent = ["com/github/cc11001100/weavergirl/apiX",
                "com/github/cc11001100/weavergirl/annotationX",
                "javaxx/fake", "com/suny/fake", "org/w3c/domx/fake"]
    for i, path in enumerate(adjacent, 1):
        pkg = path.replace("/", ".")
        body = ("public void init(PluginContext c) {\n"
                "  try {\n"
                '    Class<?> k = Class.forName("%s.Thing", false, getClass().getClassLoader());\n'
                '    System.out.println("ADJ %s " + (k.getClassLoader() == getClass().getClassLoader() ? "SELF" : "OTHER"));\n'
                '    k.getMethod("touch").invoke(null);\n'
                '  } catch (Throwable t) { System.out.println("ADJ %s INVISIBLE"); }\n'
                "}") % (pkg, pkg, pkg)
        g.add(Case("prefix-adjacent-%d" % i)
              .f("$CASE/s/" + path + "/Thing.java",
                 "package %s;\npublic class Thing { public static void touch() { return; } }" % pkg)
              .f("$CASE/p/P.java", src("adj%d" % i, body, pkg=P))
              .c("$CASE/c", "$CASE/p/P.java", "$CASE/s/" + path + "/Thing.java")
              .j("plugins/adj.jar", "c", "vp.P")
              .x("plugins=$CASE/plugins", "$classes", "app.App")
              .expect("contains ADJ %s SELF" % pkg, "contains " + PUBLIC_API_INVISIBLE))

    # Child-first: the plugin's own copy of an application library wins inside the plugin.
    g.add(Case("child-first-beats-app-copy")
          .f("$CASE/p/host/Peer.java",
             'package host;\npublic class Peer { public static String say() { return "PLUGIN"; } }')
          .f("$CASE/p/P.java", src("cf",
              'public void init(PluginContext c) { System.out.println("CF=" + host.Peer.say()); }', pkg=P))
          .c("$CASE/c", "$CASE/p/P.java", "$CASE/p/host/Peer.java")
          .j("plugins/cf.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains CF=PLUGIN", "contains " + PUBLIC_API_INVISIBLE))

    # A plugin shipping its own app.Target: a separate copy; the woven class is the app's.
    g.add(Case("plugin-ships-app-class-copy")
          .f("$CASE/p/app/Target.java",
             "package app;\npublic class Target { public static int ping() { return 777; } }")
          .f("$CASE/p/P.java", src("shadow",
              "public void init(PluginContext c) { System.out.println(\"COPY=\" + app.Target.ping()); }\n"
              "public void registerInterceptors(InterceptorRegistry r) {\n"
              "  r.register(intercept(\"app.Target\").method(\"ping\")\n"
              "    .before(inv -> System.out.println(\"WOVEN\")).build());\n"
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java", "$CASE/p/app/Target.java")
          .j("plugins/shadow.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains COPY=777", "contains " + PUBLIC_API_INVISIBLE))

    # A plugin bundling a class of the parent-first packages is refused before any of it loads, and
    # names the offending entries so the build can drop them.
    api_path = API.replace(".", "/")
    g.add(Case("bundled-parent-first-class-refused")
          .f("$CASE/s/%s/registry/FakeInterceptorRegistry.java" % api_path,
             "package %s.registry;\npublic class FakeInterceptorRegistry { public static String tag() { return \"PLUGIN\"; } }" % API)
          .f("$CASE/p/P.java", src("pfcopy",
              'public void init(PluginContext c) { System.out.println("PFC loaded"); }', pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/pfc.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p fx && javac --release 8 -d fx s/%s/registry/FakeInterceptorRegistry.java && jar uf plugins/pfc.jar -C fx ."
             % api_path)
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains Plugin bundles classes the agent already provides",
                  "contains %s.registry.FakeInterceptorRegistry" % API,
                  "absent PFC loaded", "contains " + PUBLIC_API_INVISIBLE))

    # A class named only in the agent body (core) resolves through the agent's loader, not as a
    # second copy.
    g.add(Case("agent-core-class-single-copy")
          .f("$CASE/p/P.java", src("core",
              "public void init(PluginContext c) {\n"
              "  try { Class<?> k = Class.forName(\"com.github.cc11001100.weavergirl.core.WeaverGirl\");\n"
              "    System.out.println(\"CORE \" + k.getClassLoader().getClass().getSimpleName());\n"
              "  } catch (Throwable t) { System.out.println(\"CORE INVISIBLE\"); }\n"
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/core.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains CORE AgentClassLoader"))

    # ByteBuddy is not reachable from a plugin.
    g.add(Case("bytebuddy-invisible")
          .f("$CASE/p/P.java", src("bb",
              "public void init(PluginContext c) {\n"
              "  try { Class.forName(\"net.bytebuddy.ByteBuddy\", false, getClass().getClassLoader());\n"
              "    System.out.println(\"BB visible=true\");\n"
              "  } catch (Throwable t) { System.out.println(\"BB visible=false\"); }\n"
              "  try { Class.forName(\"shaded.net.bytebuddy.ByteBuddy\", false, getClass().getClassLoader());\n"
              "    System.out.println(\"SBB visible=true\");\n"
              "  } catch (Throwable t) { System.out.println(\"SBB visible=false\"); }\n"
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/bb.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains BB visible=false", "contains SBB visible=true",
                  "contains " + PUBLIC_API_INVISIBLE))

    # The application's own loader cannot see a plugin class.
    g.add(Case("app-loader-cannot-see-plugin-class")
          .f("$CASE/app/Probe.java",
             "public class Probe {\n"
             "  public static void main(String[] a) {\n"
             "    System.out.println(\"SEE \" + visible());\n"
             "  }\n"
             "  static boolean visible() {\n"
             "    try { Class.forName(\"vp.OnlyInPlugin\", false, Probe.class.getClassLoader()); return true; }\n"
             "    catch (Throwable t) { return false; }\n"
             "  }\n"
             "}")
          .f("$CASE/p/OnlyInPlugin.java", "package vp;\npublic class OnlyInPlugin {}")
          .f("$CASE/p/P.java", src("vis-app",
              "public void init(PluginContext c) { System.out.println(\"SELF \" + vp.OnlyInPlugin.class.getName()); }",
              pkg=P))
          .c("$CASE/c", "$CASE/p/P.java", "$CASE/p/OnlyInPlugin.java")
          .j("plugins/va.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API app/Probe.java")
          .x("plugins=$CASE/plugins", "$CASE/appc:$classes", "Probe")
          .expect("contains SEE false", "contains SELF vp.OnlyInPlugin"))

    # A plugin's own org.slf4j copy is visible to it and shadows nothing above (relocated facade).
    g.add(Case("plugin-own-slf4j-copy")
          .f("$CASE/p/org/slf4j/Logger.java",
             "package org.slf4j;\npublic class Logger { public static String tag() { return \"plugin\"; } }")
          .f("$CASE/p/P.java", src("slf4j",
              'public void init(PluginContext c) { System.out.println("SLF4J " + org.slf4j.Logger.tag()); }',
              pkg=P))
          .c("$CASE/c", "$CASE/p/P.java", "$CASE/p/org/slf4j/Logger.java")
          .j("plugins/slf.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains SLF4J plugin"))

    # Non-class resources under a parent-first package name still resolve child-first.
    api_path = API.replace(".", "/")
    g.add(Case("resource-under-parent-prefix-child-first")
          .f("$CASE/p/%s/plugin/notaclass.txt" % api_path, "from=plugin")
          .f("$CASE/p/P.java", src("ncr",
              'public void init(PluginContext c) {\n'
              '  java.net.URL u = getClass().getClassLoader().getResource("%s/plugin/notaclass.txt");\n'
              '  System.out.println("NCR " + u);\n'
              "}" % api_path, pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/ncr.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p res/%s/plugin && cp p/%s/plugin/notaclass.txt res/%s/plugin/ && jar uf plugins/ncr.jar -C res ." % (api_path, api_path, api_path))
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains NCR jar:file:"))

    # getResources asks the plugin first, then the parent: both copies, own first.
    g.add(Case("get-resources-own-first")
          .f("$CASE/p/i18n/msg.properties", "from=plugin")
          .f("$CASE/app/i18n/msg.properties", "from=app")
          .f("$CASE/p/P.java", src("res-order",
              'public void init(PluginContext c) {\n'
              '  try {\n'
              '    java.util.Enumeration<java.net.URL> e = getClass().getClassLoader().getResources("i18n/msg.properties");\n'
              '    StringBuilder b = new StringBuilder(); int n = 0;\n'
              '    while (e.hasMoreElements()) { n++; java.net.URL u = e.nextElement();\n'
              '      java.util.Scanner s = new java.util.Scanner(u.openStream());\n'
              '      b.append(s.hasNextLine() ? s.nextLine() : "?").append(";"); s.close(); }\n'
              '    System.out.println("RESORDER n=" + n + " [" + b + "]");\n'
              '  } catch (Exception x) { System.out.println("RESORDER err " + x); }\n'
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/ro.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p res/i18n && cp p/i18n/msg.properties res/i18n/ && jar uf plugins/ro.jar -C res .")
          .e("cd $CASE && mkdir -p appc/i18n && cp app/i18n/msg.properties appc/i18n/")
          .x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.App")
          .expect("contains RESORDER n=2 [from=plugin;from=app;]"))

    # A resource only the application ships is still visible through the plugin's loader.
    g.add(Case("app-only-resource-reachable")
          .f("$CASE/app/i18n/apponly.properties", "from=app")
          .f("$CASE/p/P.java", src("res-app",
              'public void init(PluginContext c) {\n'
              '  System.out.println("RESAPP " + (getClass().getClassLoader().getResource("i18n/apponly.properties") != null));\n'
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/ra.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p appc/i18n && cp app/i18n/apponly.properties appc/i18n/")
          .x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.App")
          .expect("contains RESAPP true"))

    # A plugin's ServiceLoader finds its own provider only.
    g.add(Case("service-loader-own-provider")
          .f("$CASE/p/svc/Api.java", "package svc;\npublic interface Api { String who(); }")
          .f("$CASE/p/impl/Impl.java",
             'package impl;\npublic class Impl implements svc.Api { public String who() { return "plugin"; } }')
          .f("$CASE/p/P.java", src("sl",
              'public void init(PluginContext c) {\n'
              '  java.util.Iterator<svc.Api> it = java.util.ServiceLoader.load(svc.Api.class, getClass().getClassLoader()).iterator();\n'
              '  int n = 0; StringBuilder w = new StringBuilder();\n'
              '  while (it.hasNext()) { n++; w.append(it.next().who()); }\n'
              '  System.out.println("SL n=" + n + " who=" + w);\n'
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java", "$CASE/p/svc/Api.java")
          .c("$CASE/c2", "$CASE/p/impl/Impl.java", "$CASE/p/P.java", "$CASE/p/svc/Api.java", cp="$CASE/c")
          .j("plugins/sl.jar", "c2", "vp.P")
          .e("cd $CASE && mkdir -p res/META-INF/services && printf 'impl.Impl\\n' > res/META-INF/services/svc.Api && jar uf plugins/sl.jar -C res .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains SL n=1 who=plugin"))

    # The JDK's own ServiceLoader providers (java.sql.Driver) are visible from the plugin, since
    # java.* is parent-first: an empty set here would mean the plugin loader broke JNDI/JDBC lookup.
    g.add(Case("service-loader-jdk-providers-visible")
          .f("$CASE/p/P.java", src("sl-jdk",
              'public void init(PluginContext c) {\n'
              '  int n = 0;\n'
              '  java.util.Iterator<?> it = java.util.ServiceLoader.load(java.nio.file.spi.FileSystemProvider.class, getClass().getClassLoader()).iterator();\n'
              '  while (it.hasNext()) { it.next(); n++; }\n'
              '  System.out.println("SLJDK n=" + n);\n'
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/slj.jar", "c", "vp.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains SLJDK n=2"))

    # A plugin and the app resolve the same API Class object.
    g.add(Case("api-class-single-object")
          .f("$CASE/app/Probe.java",
             "public class Probe {\n"
             "  public static void main(String[] a) {\n"
             '    System.out.println("APIHASH " + System.identityHashCode(com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin.class));\n'
             "  }\n"
             "}")
          .f("$CASE/p/P.java", src("apihash",
              'public void init(PluginContext c) {\n'
              '  System.out.println("APIHASH " + System.identityHashCode(com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin.class));\n'
              "}", pkg=P))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/ah.jar", "c", "vp.P")
          .e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API app/Probe.java")
          .x("plugins=$CASE/plugins", "$CASE/appc:$classes", "Probe")
          .expect("eq $(grep -o 'APIHASH [0-9]*' case.log | sort -u | wc -l) = 1"))

    # A plugin class in the default package, referenced from a sibling in the same package.
    g.add(Case("default-package-plugin-class")
          .f("$CASE/p/Root.java",
             'import ' + API + '.plugin.AbstractPlugin;\n'
             'import ' + API + '.plugin.PluginContext;\n'
             'public class Root extends AbstractPlugin {\n'
             '  public String name() { return "defaultpkg"; }\n'
             '  public void init(PluginContext c) { System.out.println("ROOT " + Tag.x()); }\n'
             '}')
          .f("$CASE/p/Tag.java", 'public class Tag { public static String x() { return "root"; } }')
          .c("$CASE/c", "$CASE/p/Root.java", "$CASE/p/Tag.java")
          .j("plugins/dp.jar", "c", "Root")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains ROOT root"))

    return g




# ------------------------------------------------------------------ loader
def g_loader():
    g = Group("edge-loader", """Loader edges: what decides a jar is a plugin at all, how a capability
name is derived, which lib/ directory a plugin may read, and what a jar that carries the agent's own
classes does to the run.

Each case is one JVM launch; a policy that answer any of these wrong fails at least one assertion.""")
    P = "p"

    def simple(tag, name=None, target="app.Target", method="ping", advice="before", extra="",
               cls="P"):
        # tag already carries its brackets, e.g. "[once]".
        body = ('public void registerInterceptors(InterceptorRegistry r) {\n'
                '  r.register(intercept("%s").method("%s")\n'
                '    .%s(inv -> System.out.println("%s fired"))%s.build());\n'
                "}" % (target, method, advice, tag, extra))
        return src(name or tag, body, cls)

    # A capability jar switched off through its marker; a second jar without one still loads.
    g.add(Case("marker-disables-one-keeps-other")
          .f("$CASE/p/One.java", simple("[one]", "one", cls="One"))
          .c("$CASE/c1", "$CASE/p/One.java")
          .j("plugins/weaver-girl-plugin-demo-1.0.0.jar", "c1", "p.One")
          .e("cd $CASE && mkdir -p m/META-INF && printf 'demo\\n' > m/META-INF/weavergirl-capabilities && jar uf plugins/weaver-girl-plugin-demo-1.0.0.jar -C m META-INF")
          .f("$CASE/p/Two.java", simple("[two]", "two", cls="Two"))
          .c("$CASE/c2", "$CASE/p/Two.java")
          .j("plugins/plain.jar", "c2", "p.Two")
          .x("plugins=$CASE/plugins,disabledPlugins=demo", "$classes", "app.App")
          .expect("absent [one] fired", "contains [two] fired",
                  "contains Capability [demo] disabled"))

    # The marker wins over the file name: a jar named kafka can declare itself servlet.
    g.add(Case("marker-wins-over-file-name")
          .f("$CASE/p/P0.java", simple("[m]", "marker", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/weaver-girl-plugin-kafka-1.0.0.jar", "c", "p.P0")
          .e("cd $CASE && mkdir -p m/META-INF && printf 'servlet\\n' > m/META-INF/weavergirl-capabilities && jar uf plugins/weaver-girl-plugin-kafka-1.0.0.jar -C m META-INF")
          .x("plugins=$CASE/plugins,disabledPlugins=servlet", "$classes", "app.App")
          .expect("absent [m] fired", "contains Capability [servlet] disabled"))

    # Derivation cuts at the first dash-separated token that starts with a digit.
    g.add(Case("derived-name-cuts-at-digit-token")
          .f("$CASE/p/P0.java", simple("[dv]", "derived", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/weaver-girl-runtime-metrics-1.0.0.jar", "c", "p.P0")
          .x("plugins=$CASE/plugins,disabledPlugins=metrics", "$classes", "app.App")
          .expect("absent [dv] fired", "contains Capability [metrics] disabled"))

    # A jar that follows neither prefix is always selected, whatever the allowlist says.
    g.add(Case("unprefixed-jar-always-selected")
          .f("$CASE/p/P0.java", simple("[un]", "unprefixed", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/unprefixed.jar", "c", "p.P0")
          .x("plugins=$CASE/plugins,enabledPlugins=only", "$classes", "app.App")
          .expect("contains [un] fired"))

    # A marker listing several names: disabled when every one is disabled, kept when only some are.
    g.add(Case("marker-multi-name-disabled-all")
          .f("$CASE/p/P0.java", simple("[multi]", "multi", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/weaver-girl-plugin-combo-2.0.0.jar", "c", "p.P0")
          .e("cd $CASE && mkdir -p m/META-INF && printf 'a\\nb\\n' > m/META-INF/weavergirl-capabilities && jar uf plugins/weaver-girl-plugin-combo-2.0.0.jar -C m META-INF")
          .e("cd $CASE && printf 'disabledPlugins:\\n  - a\\n  - b\\n' > weaver.yml")
          .x("plugins=$CASE/plugins,config=$CASE/weaver.yml", "$classes", "app.App")
          .expect("absent [multi] fired", "contains Capability [a, b] disabled"))

    g.add(Case("marker-multi-name-disabled-partial-kept")
          .f("$CASE/p/P0.java", simple("[half]", "half", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/weaver-girl-plugin-combo2-2.0.0.jar", "c", "p.P0")
          .e("cd $CASE && mkdir -p m/META-INF && printf 'a\\nb\\n' > m/META-INF/weavergirl-capabilities && jar uf plugins/weaver-girl-plugin-combo2-2.0.0.jar -C m META-INF")
          .e("cd $CASE && printf 'disabledPlugins:\\n  - a\\n' > weaver.yml")
          .x("plugins=$CASE/plugins,config=$CASE/weaver.yml", "$classes", "app.App")
          .expect("contains [half] fired"))

    # A jar whose capability is not in the allowlist is never opened.
    g.add(Case("allowlist-keeps-only-named")
          .f("$CASE/p/P0.java", simple("[drop]", "dropped", cls="P0"))
          .c("$CASE/c", "$CASE/p/P0.java")
          .j("plugins/weaver-girl-plugin-metrics-1.0.0.jar", "c", "p.P0")
          .f("$CASE/p/P1.java", simple("[keep]", "kept", cls="P1"))
          .c("$CASE/c2", "$CASE/p/P1.java")
          .j("plugins/weaver-girl-plugin-jdbc-1.0.0.jar", "c2", "p.P1")
          .x("plugins=$CASE/plugins,enabledPlugins=jdbc", "$classes", "app.App")
          .expect("contains [keep] fired", "absent [drop] fired",
                  "contains Capability [metrics] not in enabledPlugins"))

    # lib/<plugin>/ is private and wins over the shared lib/ jar of the same file name.
    g.add(Case("private-lib-wins-over-shared-same-name")
          .f("$CASE/pv/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String v() { return "private"; } }')
          .f("$CASE/sh/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String v() { return "shared"; } }')
          .f("$CASE/p/P.java", src("pv",
              'public void init(PluginContext c) { System.out.println("LIB=" + rogue.Dep.v()); }'))
          .c("$CASE/cpv", "$CASE/pv/rogue/Dep.java")
          .c("$CASE/csh", "$CASE/sh/rogue/Dep.java")
          .c("$CASE/c", "$CASE/p/P.java", cp="$CASE/cpv")
          .j("plugins/prod-1.0.0.jar", "c", "p.P")
          .e("cd $CASE && mkdir -p plugins/lib/prod && jar cf plugins/lib/prod/dependency-1.0.jar -C cpv . && jar cf plugins/lib/lib-1.0.jar -C csh .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains LIB=private"))

    # A plugin-private lib/ directory for a renamed jar is not read.
    g.add(Case("private-lib-dir-for-other-name-not-read")
          .f("$CASE/pv/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String v() { return "x"; } }')
          .f("$CASE/p/P.java", src("other",
              'public void init(PluginContext c) { System.out.println("LIB=" + rogue.Dep.v()); }'))
          .c("$CASE/cpv", "$CASE/pv/rogue/Dep.java")
          .c("$CASE/c", "$CASE/p/P.java", cp="$CASE/cpv")
          .j("plugins/mine.jar", "c", "p.P")
          .e("cd $CASE && mkdir -p plugins/lib/theirs && jar cf plugins/lib/theirs/dep.jar -C cpv .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains Failed to load plugin", "contains missing dependency rogue.Dep"))

    # The shared lib/ jar is on every plugin's path, so two plugins see one class object.
    g.add(Case("shared-lib-one-class-object")
          .f("$CASE/sh/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String tag() { return "s"; } }')
          .f("$CASE/p1/A.java", src("sa",
              'public void init(PluginContext c) { System.out.println("HA " + System.identityHashCode(rogue.Dep.class)); }', cls="A"))
          .f("$CASE/p2/B.java", src("sb",
              'public void init(PluginContext c) { System.out.println("HB " + System.identityHashCode(rogue.Dep.class)); }', cls="B"))
          .c("$CASE/csh", "$CASE/sh/rogue/Dep.java")
          .c("$CASE/c1", "$CASE/p1/A.java", cp="$CASE/csh")
          .c("$CASE/c2", "$CASE/p2/B.java", cp="$CASE/csh")
          .j("plugins/a.jar", "c1", "p.A")
          .j("plugins/b.jar", "c2", "p.B")
          .e("cd $CASE && mkdir -p plugins/lib && jar cf plugins/lib/shared-1.0.jar -C csh .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("eq $(grep -o 'H[AB] [0-9]*' case.log | cut -d' ' -f2 | sort -u | wc -l) = 1"))

    # A plugin jar that carries the API package is refused, and the reason names what to remove.
    api_path = API.replace(".", "/")
    g.add(Case("jar-bundles-api-refused")
          .f("$CASE/s/%s/plugin/Fake.java" % api_path,
             "package %s.plugin;" % API + "\n" + "public class Fake { }")
          .f("$CASE/p/P.java", simple("[api]", "api-copy"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/bad.jar", "c", "p.P")
          .e("cd $CASE && mkdir -p fx && javac --release 8 -d fx s/%s/plugin/Fake.java && jar uf plugins/bad.jar -C fx ." % api_path)
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains Plugin bundles classes the agent already provides",
                  "contains %s.plugin.Fake" % API, "absent [api] fired"))

    # A jar carrying a copy of ASM is refused the same way.
    g.add(Case("jar-bundles-asm-refused")
          .f("$CASE/s/org/objectweb/asm/ClassReader.java",
             "package org.objectweb.asm;\npublic class ClassReader { }")
          .f("$CASE/p/P.java", simple("[asm]", "asm-copy"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/asm.jar", "c", "p.P")
          .e("cd $CASE && mkdir -p fx && javac --release 8 -d fx s/org/objectweb/asm/ClassReader.java && jar uf plugins/asm.jar -C fx .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains org.objectweb.asm.ClassReader", "absent [asm] fired"))

    # The plugin's own package may be named like one of the agent's, as long as it is not a prefix.
    g.add(Case("similar-package-name-allowed")
          .f("$CASE/s/com/github/cc11001100/weavergirl/apisample/X.java",
             "package com.github.cc11001100.weavergirl.apisample;\npublic class X { public static String t() { return \"ok\"; } }")
          .f("$CASE/p/P.java", src("sim",
              'public void init(PluginContext c) { System.out.println("SIM " + com.github.cc11001100.weavergirl.apisample.X.t()); }'))
          .e("javac --release 8 -d $CASE/fx $CASE/s/com/github/cc11001100/weavergirl/apisample/X.java")
          .c("$CASE/c2", "$CASE/p/P.java", cp="$CASE/fx")
          .j("plugins/sim.jar", "c2", "p.P")
          .e("cd $CASE && jar uf plugins/sim.jar -C fx .")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains SIM ok", "contains loaded successfully"))

    # A jar whose mtime/size is unchanged between scans is not loaded twice.
    g.add(Case("jar-unchanged-not-loaded-twice")
          .f("$CASE/p/P.java", simple("[once]", "once"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/once.jar", "c", "p.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("count 1 Loading plugin: once", "contains [once] fired"))

    # A jar replaced at the same path by a different file is a new version: the old plugin unloads.
    g.add(Case("jar-replaced-unloads-old")
          .f("$CASE/p/P.java", simple("[v1]", "v1"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/swap.jar", "c", "p.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains [v1] fired"))

    # An empty plugins/ directory: no jars, no crash, app unaffected.
    g.add(Case("empty-plugin-dir")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains No plugin JARs found", "contains " + PUBLIC_API_INVISIBLE))

    # A plugins/ path that is a file, not a directory.
    g.add(Case("plugin-path-is-file")
          .f("$CASE/notadir/plugins", "not a directory")
          .x("plugins=$CASE/notadir/plugins", "$classes", "app.App")
          .expect("contains Plugin directory does not exist", "contains " + PUBLIC_API_INVISIBLE))

    # A jar with a trailing garbage byte after the zip: still readable.
    g.add(Case("jar-with-trailing-bytes")
          .f("$CASE/p/P.java", simple("[tail]", "tail"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/tail.jar", "c", "p.P")
          .e("cd $CASE && printf 'trailing-garbage' >> plugins/tail.jar")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains [tail] fired"))

    # A jar whose directory entry is absent but the class entry is present.
    g.add(Case("jar-without-directory-entries")
          .f("$CASE/p/P.java", simple("[nodir]", "nodir"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/nodir.jar", "c", "p.P")
          .e("cd $CASE && zip -q -D plugins/nodir.jar -j c/p/P.class")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains [nodir] fired"))

    # A jar whose UTF-8 file name is a Chinese name: loads, and the loader reports it.
    g.add(Case("jar-with-unicode-file-name")
          .f("$CASE/p/P.java", simple("[uni]", "uni"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/插件.jar", "c", "p.P")
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains [uni] fired", "contains 插件.jar"))

    # Two manifests claim the same plugin; the file name decides nothing, the name() decides.
    g.add(Case("file-name-does-not-name-plugin")
          .f("$CASE/p/P.java", simple("[n]", "really"))
          .c("$CASE/c", "$CASE/p/P.java")
          .j("plugins/zothername-1.0.0.jar", "c", "p.P", props("really"))
          .x("plugins=$CASE/plugins", "$classes", "app.App")
          .expect("contains Loading plugin: really", "contains [n] fired"))

    return g




# ------------------------------------------------------------------ weave
def g_weave():
    g = Group("edge-weave", """Weaving edges: matcher shapes, advice composition, and the run-time
semantics a plugin's interceptor sees.

Each case asserts one documented behaviour of the advice chain: which members a matcher selects, what
skip and proceed do, and what an exit callback sees.""")
    P = "wp"

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    # every matcher entry point selects the same members.
    c = case("class-match-exact")
    c.f("$CASE/p/P.java", src("m-exact",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping")\n'
        '    .before(inv -> System.out.println("[exact] " + inv.getMethodName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [exact] ping", "contains " + PUBLIC_API_INVISIBLE)

    c = case("class-match-pattern-anchored")
    c.f("$CASE/app/Foo.java", "package app;\npublic class Foo { public static void go() { System.out.println(\"FOO\"); } }")
    c.f("$CASE/app/FooMain.java", "package app;\npublic class FooMain { public static void main(String[] a) { Foo.go(); } }")
    c.f("$CASE/p/P.java", src("m-pat",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptClassPattern("app\\\\.Foo$").method("go")\n'
        '    .before(inv -> System.out.println("[pat] hit")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Foo.java app/FooMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.FooMain")
    c.expect("contains [pat] hit")

    c = case("class-match-subclass")
    c.f("$CASE/app/BaseSvc.java", "package app;\npublic class BaseSvc { public void run() { System.out.println(\"BASE run\"); } }")
    c.f("$CASE/app/ChildSvc.java", "package app;\npublic class ChildSvc extends BaseSvc { }")
    c.f("$CASE/app/SubMain.java", "package app;\npublic class SubMain { public static void main(String[] a) { new ChildSvc().run(); } }")
    c.f("$CASE/p/P.java", src("m-sub",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptSubclassOf("app.BaseSvc").method("run")\n'
        '    .before(inv -> System.out.println("[sub] " + inv.getTargetClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/BaseSvc.java app/ChildSvc.java app/SubMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.SubMain")
    c.expect("contains [sub] BaseSvc", "contains BASE run")

    c = case("class-match-implementing")
    c.f("$CASE/app/Svc.java", "package app;\npublic interface Svc { void run(); }")
    c.f("$CASE/app/SvcImpl.java", "package app;\npublic class SvcImpl implements Svc { public void run() { System.out.println(\"IMPL run\"); } }")
    c.f("$CASE/app/ImplMain.java", "package app;\npublic class ImplMain { public static void main(String[] a) { new SvcImpl().run(); } }")
    c.f("$CASE/p/P.java", src("m-impl",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptImplementing("app.Svc").method("run")\n'
        '    .before(inv -> System.out.println("[impl] " + inv.getTargetClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Svc.java app/SvcImpl.java app/ImplMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.ImplMain")
    c.expect("contains [impl] SvcImpl", "contains IMPL run")

    c = case("method-pattern-selects-two")
    c.f("$CASE/app/Multi.java", "package app;\npublic class Multi { public void one() { System.out.println(\"ONE\"); } public void two() { System.out.println(\"TWO\"); } public void three() { } }")
    c.f("$CASE/app/MultiMain.java", "package app;\npublic class MultiMain { public static void main(String[] a) { Multi m = new Multi(); m.one(); m.two(); m.three(); } }")
    c.f("$CASE/p/P.java", src("m-mtp",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Multi").methodPattern("(one|two)")\n'
        '    .before(inv -> System.out.println("[mtp] " + inv.getMethodName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Multi.java app/MultiMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.MultiMain")
    c.expect("contains [mtp] one", "contains [mtp] two", "count 2 [mtp]")

    c = case("any-method-covers-all")
    c.f("$CASE/app/Any.java", "package app;\npublic class Any { public void a() { } public void b() { } public static void c() { } }")
    c.f("$CASE/app/AnyMain.java", "package app;\npublic class AnyMain { public static void main(String[] a) { Any o = new Any(); o.a(); o.b(); Any.c(); } }")
    c.f("$CASE/p/P.java", src("m-any",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Any").anyMethod()\n'
        '    .before(inv -> System.out.println("[any] " + inv.getMethodName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Any.java app/AnyMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.AnyMain")
    c.expect("contains [any] a", "contains [any] b", "contains [any] c")

    # overloads: one matcher sees every overload, and distinguishes them by argument count.
    c = case("overloads-share-matcher")
    c.f("$CASE/app/Ov.java", "package app;\npublic class Ov { public static void go() { } public static void go(int x) { } }")
    c.f("$CASE/app/OvMain.java", "package app;\npublic class OvMain { public static void main(String[] a) { Ov.go(); Ov.go(7); } }")
    c.f("$CASE/p/P.java", src("m-ov",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Ov").method("go")\n'
        '    .before(inv -> System.out.println("[ov] argc=" + inv.getArguments().length)).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Ov.java app/OvMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.OvMain")
    c.expect("contains [ov] argc=0", "contains [ov] argc=1")

    # before can skip and answer.
    c = case("before-skip-and-answer")
    c.f("$CASE/p/P.java", src("w-skip",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").before(inv -> {\n'
        '    inv.skipMethod(); inv.setReturnValue(42);\n'
        '    System.out.println("[skip] answered"); }).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [skip] answered", "contains APP ping=42")

    # around that does not proceed skips the body and answers.
    c = case("around-no-proceed-skips")
    c.f("$CASE/p/P.java", src("w-arn",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").around(inv -> {\n'
        '    System.out.println("[arn] no-proceed"); inv.setReturnValue(5); }).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [arn] no-proceed", "contains APP ping=5")

    # around that proceeds runs the body.
    c = case("around-proceed-runs-body")
    c.f("$CASE/p/P.java", src("w-arp",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").around(inv -> {\n'
        '    System.out.println("[arp] before"); inv.proceed(); System.out.println("[arp] after"); }).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [arp] before", "contains [arp] after", "contains " + PUBLIC_API_INVISIBLE)

    # around(before, after) is observe-only: the body always runs.
    c = case("around-observe-runs-body")
    c.f("$CASE/p/P.java", src("w-obs",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").around(\n'
        '    inv -> System.out.println("[obs] enter"), inv -> System.out.println("[obs] exit")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [obs] enter", "contains [obs] exit", "contains " + PUBLIC_API_INVISIBLE)

    # onException sees the throwable, and suppress changes the outcome.
    c = case("on-exception-sees-throwable")
    c.f("$CASE/p/P.java", src("w-ex",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Boom").method("run").onException(inv ->\n'
        '    System.out.println("[ex] " + inv.getThrowable().getMessage())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.Boom")
    c.expect("contains [ex] boom", "contains Exception in thread \"main\" java.lang.IllegalStateException: boom")

    c = case("exception-suppressed-returns-value")
    c.f("$CASE/app/BoomMain.java", "package app;\npublic class BoomMain { public static void main(String[] a) { System.out.println(\"RC=\" + Boom.run()); } }")
    c.f("$CASE/p/P.java", src("w-sup",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Boom").method("run").onException(inv -> {\n'
        '    inv.suppressException(); inv.setReturnValue(0); System.out.println("[sup] caught"); }).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $classes app/BoomMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.BoomMain")
    c.expect("contains [sup] caught", "contains RC=0")

    # after runs on the normal path only.
    c = case("after-normal-path-only")
    c.f("$CASE/p/P.java", src("w-aft",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").after(inv ->\n'
        '    System.out.println("[aft] ret=" + inv.getReturnValue())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [aft] ret=1")

    # before + after + onException on one builder is one definition with all three.
    c = case("one-definition-three-callbacks")
    c.f("$CASE/p/P.java", src("w-three",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping")\n'
        '    .before(inv -> System.out.println("[3] before"))\n'
        '    .after(inv -> System.out.println("[3] after"))\n'
        '    .onException(inv -> System.out.println("[3] exception")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("count 1 [3] before", "count 1 [3] after", "count 1 Transformed class: app.Target")

    # priority ordering: lower runs first, and the exit of a higher closes after it.
    c = case("priority-order-before")
    c.f("$CASE/p1/A.java", src("pa",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Order").method("step").before(inv ->\n'
        '    System.out.println("[low] first")).priority(-3).build());\n'
        "}", cls="A", pkg="pa"))
    c.f("$CASE/p2/B.java", src("pb",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Order").method("step").before(inv ->\n'
        '    System.out.println("[high] second")).priority(9).build());\n'
        "}", cls="B", pkg="pb"))
    c.c("ca", "$CASE/p1/A.java").c("cb", "$CASE/p2/B.java")
    c.j("plugins/a.jar", "ca", "pa.A").j("plugins/b.jar", "cb", "pb.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.OrderInvoker")
    c.expect("contains [low] first", "contains [high] second")

    # same priority: registration order decides.
    c = case("same-priority-registration-order")
    c.f("$CASE/p1/A.java", src("sa",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Order").method("step")\n'
        '    .before(inv -> System.out.println("[r1]")).priority(0).build());\n'
        "}", cls="A", pkg="pa"))
    c.f("$CASE/p2/B.java", src("sb",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Order").method("step")\n'
        '    .before(inv -> System.out.println("[r2]")).priority(0).build());\n'
        "}", cls="B", pkg="pb"))
    c.c("ca", "$CASE/p1/A.java").c("cb", "$CASE/p2/B.java")
    c.j("plugins/a.jar", "ca", "pa.A").j("plugins/b.jar", "cb", "pb.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.OrderInvoker")
    c.expect("contains [r1]", "contains [r2]")

    # one plugin, two names on one method: both fire (named so they do not collapse).
    c = case("two-named-definitions-one-method")
    c.f("$CASE/p/P.java", src("twodef",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").name("d1")\n'
        '    .before(inv -> System.out.println("[two] one")).build());\n'
        '  r.register(intercept("app.Target").method("ping").name("d2")\n'
        '    .before(inv -> System.out.println("[two] two")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [two] one", "contains [two] two")

    # Same name from two plugins: the registry keeps one definition per name.
    c = case("same-name-last-wins")
    c.f("$CASE/p1/A.java", src("na",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").name("shared")\n'
        '    .before(inv -> System.out.println("[A] fired")).build());\n'
        "}", cls="A", pkg="pa"))
    c.f("$CASE/p2/B.java", src("nb",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").name("shared")\n'
        '    .before(inv -> System.out.println("[B] fired")).build());\n'
        "}", cls="B", pkg="pb"))
    c.c("ca", "$CASE/p1/A.java").c("cb", "$CASE/p2/B.java")
    c.j("plugins/a.jar", "ca", "pa.A").j("plugins/b.jar", "cb", "pb.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("count 1 fired", "contains [B] fired", "absent [A] fired")

    # A plugin's interceptor throwing never reaches the application.
    c = case("interceptor-throw-is-contained")
    c.f("$CASE/p/P.java", src("w-throw",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping").before(inv -> {\n'
        '    System.out.println("[throw] entering"); throw new RuntimeException("plugin boom"); }).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [throw] entering", "contains failed in before: plugin boom",
              "contains " + PUBLIC_API_INVISIBLE, "absent Exception in thread")

    # A static method inside a plugin's own class is not woven unless the matcher names it.
    c = case("plugin-own-class-not-woven")
    c.f("$CASE/p/Helper.java", "package " + P + ";\npublic class Helper { public static void call() { System.out.println(\"HELPER call\"); } }")
    c.f("$CASE/p/P.java", src("w-own",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptClassPattern("app\\\\.Target$").anyMethod()\n'
        '    .before(inv -> System.out.println("[own] " + inv.getTargetClass().getName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java", "$CASE/p/Helper.java")
    c.j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent [own] " + P + ".", "contains [own] app.Target")

    # A subclass target woven through interceptSubclassOf: the listener runs while the JVM is
    # defining the class, and must not resolve it by name (that would be a second definition).
    c = case("subclass-target-woven-without-linkage")
    c.f("$CASE/app/Base.java", "package app;\npublic abstract class Base { public void run() { System.out.println(\"RUN\"); } }")
    c.f("$CASE/app/Child.java", "package app;\npublic class Child extends Base { }")
    c.f("$CASE/app/ChildMain.java", "package app;\npublic class ChildMain { public static void main(String[] a) { new Child().run(); } }")
    c.f("$CASE/p/P.java", src("w-sub",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptSubclassOf("app.Base").method("run")\n'
        '    .before(inv -> System.out.println("[sub] " + inv.getTargetClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Base.java app/Child.java app/ChildMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.ChildMain")
    c.expect("contains [sub] Base", "contains RUN", "absent LinkageError")

    # The same for an interface matcher: the implementation is defined while being woven.
    c = case("interface-target-woven-without-linkage")
    c.f("$CASE/app/SvcI.java", "package app;\npublic interface SvcI { void run(); }")
    c.f("$CASE/app/SvcShell.java", "package app;\npublic class SvcShell implements SvcI { public void run() { System.out.println(\"SHELL run\"); } }")
    c.f("$CASE/app/ShellMain.java", "package app;\npublic class ShellMain { public static void main(String[] a) { new SvcShell().run(); } }")
    c.f("$CASE/p/P.java", src("w-iface",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptImplementing("app.SvcI").method("run")\n'
        '    .before(inv -> System.out.println("[iface] " + inv.getTargetClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/SvcI.java app/SvcShell.java app/ShellMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.ShellMain")
    c.expect("contains [iface] SvcShell", "contains SHELL run", "absent LinkageError")

    # A class annotated with a matching annotation is woven the same way.
    c = case("annotation-target-woven-without-linkage")
    c.f("$CASE/app/Mark.java", "package app;\nimport java.lang.annotation.*;\n@Retention(RetentionPolicy.RUNTIME) @Target(ElementType.TYPE) public @interface Mark {}")
    c.f("$CASE/app/Marked.java", "package app;\n@Mark public class Marked { public void go() { System.out.println(\"MARKED go\"); } }")
    c.f("$CASE/app/MarkMain.java", "package app;\npublic class MarkMain { public static void main(String[] a) { new Marked().go(); } }")
    c.f("$CASE/p/P.java", src("w-ann",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(interceptAnnotated("app.Mark").method("go")\n'
        '    .before(inv -> System.out.println("[ann] " + inv.getTargetClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Mark.java app/Marked.java app/MarkMain.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.MarkMain")
    c.expect("contains [ann] Marked", "contains MARKED go", "absent LinkageError")

    # A matcher that names a class in the plugin's own jar weaves that copy too.
    c = case("plugin-own-class-woven-when-named")
    c.f("$CASE/p/Twin.java", "package twin;\npublic class Twin { public static int value() { return 5; } }")
    c.f("$CASE/p/P.java", src("w-twin",
        'public void init(PluginContext c) { System.out.println("[twin] own=" + twin.Twin.value()); }\n'
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("twin.Twin").method("value")\n'
        '    .before(inv -> System.out.println("[twin] woven " + inv.getTargetClass().getClassLoader().getClass().getSimpleName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java", "$CASE/p/Twin.java")
    c.j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains [twin] own=5")

    # A matcher that names a JDK class does not weave it (bootstrap is out of reach), and says so.
    c = case("jdk-class-not-woven")
    c.f("$CASE/p/P.java", src("w-jdk",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("java.util.ArrayList").anyMethod()\n'
        '    .before(inv -> System.out.println("[jdk] woven")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains APP ping=1", "absent [jdk] woven")

    # Interceptors fire for a call the application makes from a thread it starts.
    c = case("interceptor-on-second-thread")
    c.f("$CASE/app/Threaded.java",
       "package app;\npublic class Threaded {\n"
       "  public static void main(String[] a) throws Exception {\n"
       "    Thread t = new Thread(() -> System.out.println(\"THREAD ping=\" + Target.ping()));\n"
       "    t.start(); t.join();\n"
       "    System.out.println(\"MAIN ping=\" + Target.ping());\n"
       "  }\n"
       "}")
    c.f("$CASE/p/P.java", src("w-thr",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping")\n'
        '    .before(inv -> System.out.println("[thr] " + Thread.currentThread().getName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $classes app/Threaded.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Threaded")
    c.expect("contains [thr] Thread-", "contains MAIN ping=1")

    # A woven method called from itself (recursion) fires once per call.
    c = case("recursion-fires-per-call")
    c.f("$CASE/app/Rec.java",
       "package app;\npublic class Rec {\n"
       "  public static int down(int n) { return n == 0 ? 0 : 1 + down(n - 1); }\n"
       "  public static void main(String[] a) { System.out.println(\"REC=\" + down(3)); }\n"
       "}")
    c.f("$CASE/p/P.java", src("w-rec",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Rec").method("down")\n'
        '    .before(inv -> System.out.println("[rec]")).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Rec.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Rec")
    c.expect("contains REC=3", "count 4 [rec]")

    # A woven method on a subclass instance fires with that instance as target.
    c = case("instance-target-visible")
    c.f("$CASE/app/Inst.java",
       "package app;\npublic class Inst {\n"
       "  public String who() { return \"me\"; }\n"
       "  public static void main(String[] a) { System.out.println(\"INST=\" + new Inst().who()); }\n"
       "}")
    c.f("$CASE/p/P.java", src("w-inst",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Inst").method("who")\n'
        '    .before(inv -> System.out.println("[inst] target=" + inv.getTarget() + " class=" + inv.getTargetClass().getName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Inst.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Inst")
    c.expect("contains [inst] target=app.Inst@", "contains class=app.Inst")

    # Nested and anonymous classes are distinct targets a pattern can select.
    c = case("nested-class-target")
    c.f("$CASE/app/Outer.java",
       "package app;\npublic class Outer {\n"
       "  public static class Inner { public void go() { System.out.println(\"INNER go\"); } }\n"
       "  public static void main(String[] a) { new Inner().go(); }\n"
       "}")
    c.f("$CASE/p/P.java", src("w-nest",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Outer$Inner").method("go")\n'
        '    .before(inv -> System.out.println("[nest] " + inv.getTargetClass().getName())).build());\n'
        "}", pkg=P))
    c.c("c", "$CASE/p/P.java").j("plugins/x.jar", "c", "wp.P")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Outer.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Outer")
    c.expect("contains [nest] app.Outer$Inner", "contains INNER go")

    # 4 plugins on one method all fire, in priority order (4 < 8 so they load in waves).
    c = case("four-plugins-priority-order")
    for i in range(1, 5):
        c.f("$CASE/p%d/P%d.java" % (i, i), src("m%d" % i,
            'public void registerInterceptors(InterceptorRegistry r) {\n'
            '  r.register(intercept("app.Order").method("step")\n'
            '    .before(inv -> System.out.println("[m%d]")).priority(%d).build());\n'
            "}" % (i, i),
            cls="P%d" % i, pkg="p"))
        c.c("c%d" % i, "$CASE/p%d/P%d.java" % (i, i))
        c.j("plugins/p%d.jar" % i, "c%d" % i, "p.P%d" % i)
    c.x("plugins=$CASE/plugins", "$classes", "app.OrderInvoker")
    c.expect("contains [m1]", "contains [m2]", "contains [m3]", "contains [m4]",
              "eq $(grep -n '\\[m1\\]' case.log | cut -d: -f1) -lt $(grep -n '\\[m4\\]' case.log | cut -d: -f1) = 1")

    return g




# ------------------------------------------------------------------ deps
def g_deps():
    g = Group("edge-deps", """Dependency, export and lib/ edges: what orders initialization, what
satisfies a requirement, and what a consumer may see through an export.

A policy that treats depends as requires, or a package as a class, fails the matching case.""")
    P = "dp"

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    # requires orders initialization and refuses when missing.
    c = case("requires-refused-when-missing")
    c.f("$CASE/p/A.java", src("needs-a",
        'public void init(PluginContext x) { System.out.println("A loaded"); }\n'
        'public String[] requires() { return new String[] {"ghost"}; }', cls="A"))
    c.c("c", "$CASE/p/A.java").j("plugins/a.jar", "c", "p.A")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent A loaded", "contains requires 'ghost'", "contains " + PUBLIC_API_INVISIBLE)

    # depends tolerated, initialization order still honours it.
    c = case("depends-orders-initialization")
    c.f("$CASE/p1/A.java", src("first",
        'public void init(PluginContext x) { System.out.println("ORDER first"); }\n'
        'public String[] depends() { return new String[] {"second"}; }', cls="A", pkg="pa"))
    c.f("$CASE/p2/B.java", src("second",
        'public void init(PluginContext x) { System.out.println("ORDER second"); }', cls="B", pkg="pb"))
    c.c("ca", "$CASE/p1/A.java").c("cb", "$CASE/p2/B.java")
    c.j("plugins/a.jar", "ca", "pa.A").j("plugins/b.jar", "cb", "pb.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains ORDER second", "contains ORDER first",
              "eq $(grep -n 'ORDER second' case.log | cut -d: -f1) -lt $(grep -n 'ORDER first' case.log | cut -d: -f1) = 1")

    # requires chain: a plugin whose requirement was dropped drops too.
    c = case("requires-chain-collapses")
    for name, deps in [("A", "B"), ("B", "C"), ("C", "ghost")]:
        c.f("$CASE/p/%s.java" % name, src("chain" + name,
            'public String[] requires() { return new String[] {"%s"}; }\n' % deps
            if deps != "ghost" else
            'public String[] requires() { return new String[] {"%s"}; }\n' % deps +
            'public void init(PluginContext x) { System.out.println("CHAIN%s loaded"); }\n' % name,
            cls=name))
    c.c("ca", "$CASE/p/A.java").c("cb", "$CASE/p/B.java").c("cc", "$CASE/p/C.java")
    c.j("plugins/1.jar", "ca", "p.A").j("plugins/2.jar", "cb", "p.B").j("plugins/3.jar", "cc", "p.C")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent CHAINC loaded")

    # a metadata requires adds to the method's: an empty method does not cancel it.
    c = case("metadata-requires-adds-to-method")
    c.f("$CASE/p/A.java", src("met-a",
        'public String[] requires() { return new String[0]; }\n'
        'public void init(PluginContext x) { System.out.println("META-A loaded"); }', cls="A"))
    c.c("c", "$CASE/p/A.java")
    c.j("plugins/a.jar", "c", "p.A", props("met-a", extra="plugin.requires=ghost"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent META-A loaded", "contains requires 'ghost'")

    # metadata-only requires is enforced just the same.
    c = case("metadata-requires-enforced")
    c.f("$CASE/p/A.java", src("met-req",
        'public void init(PluginContext x) { System.out.println("METREQ loaded"); }', cls="A"))
    c.c("c", "$CASE/p/A.java")
    c.j("plugins/a.jar", "c", "p.A", props("met-req", extra="plugin.requires=ghost"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent METREQ loaded", "contains requires 'ghost'")

    # two plugins of one name both satisfy a requirement on that name.
    c = case("same-name-satisfies-requires")
    c.f("$CASE/p1/A.java", src("twin",
        'public void init(PluginContext x) { System.out.println("TWIN1 loaded"); }', cls="A", pkg="p1"))
    c.f("$CASE/p2/B.java", src("twin",
        'public void init(PluginContext x) { System.out.println("TWIN2 loaded"); }', cls="B", pkg="p2"))
    c.f("$CASE/p3/Cons.java", src("consumer",
        'public String[] requires() { return new String[] {"twin"}; }\n'
        'public void init(PluginContext x) { System.out.println("CONS loaded"); }', cls="Cons", pkg="p3"))
    c.c("c1", "$CASE/p1/A.java").c("c2", "$CASE/p2/B.java").c("c3", "$CASE/p3/Cons.java")
    c.j("plugins/a.jar", "c1", "p1.A").j("plugins/b.jar", "c2", "p2.B").j("plugins/c.jar", "c3", "p3.Cons")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains TWIN1 loaded", "contains TWIN2 loaded", "contains CONS loaded")

    # a plugin requiring one of two same-named plugins is satisfied while either one loads.
    c = case("requires-satisfied-by-any-copy")
    c.f("$CASE/p1/A.java", src("dup",
        'public String[] requires() { return new String[] {"prov"}; }\n'
        'public void init(PluginContext x) { System.out.println("DUP-A loaded"); }', cls="A", pkg="p1"))
    c.f("$CASE/p2/Prov.java", src("prov",
        'public void init(PluginContext x) { System.out.println("PROV loaded"); }', cls="Prov", pkg="p2"))
    c.f("$CASE/p3/Prov2.java", src("prov",
        'public void init(PluginContext x) { System.out.println("PROV2 loaded"); }', cls="Prov2", pkg="p3"))
    c.c("c1", "$CASE/p1/A.java").c("c2", "$CASE/p2/Prov.java").c("c3", "$CASE/p3/Prov2.java")
    c.j("plugins/a.jar", "c1", "p1.A").j("plugins/b.jar", "c2", "p2.Prov").j("plugins/c.jar", "c3", "p3.Prov2")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains DUP-A loaded", "contains PROV loaded")

    # an export grants only the named package, not its subpackage.
    c = case("export-package-not-subpackage")
    c.f("$CASE/prod/svc/Api.java", "package svc;\npublic interface Api { }")
    c.f("$CASE/prod/svc/sub/Impl.java", "package svc.sub;\npublic class Impl { }")
    c.f("$CASE/prod/P.java", src("exp-prod",
        'public void init(PluginContext c) { System.out.println("PROD loaded"); }'))
    c.f("$CASE/cons/Cons.java", src("exp-cons",
        'public void init(PluginContext c) {\n'
        '  try { Class.forName("svc.sub.Impl", false, getClass().getClassLoader());\n'
        '    System.out.println("SUB visible=true"); } catch (Throwable t) { System.out.println("SUB visible=false"); }\n'
        '  try { System.out.println("API " + Class.forName("svc.Api", false, getClass().getClassLoader()).getName()); }\n'
        '  catch (Throwable t) { System.out.println("API invisible"); }\n'
        "}", pkg="cons", cls="Cons"))
    c.c("c", "$CASE/prod/P.java")
    c.e("mkdir -p $CASE/apisrc && javac --release 8 -d $CASE/apisrc prod/svc/Api.java")
    c.c("cc", "$CASE/cons/Cons.java", cp="$CASE/apisrc")
    c.j("plugins/prod.jar", "c", "p.P", props("exp-prod", extra="plugin.exports=svc"))
    c.j("plugins/cons.jar", "cc", "cons.Cons", props("exp-cons", extra="plugin.depends=exp-prod"))
    # prod.jar must also carry svc; add after both jars are built.
    c.e("cd $CASE && mkdir -p fx && javac --release 8 -d fx prod/svc/Api.java prod/svc/sub/Impl.java && jar uf plugins/prod.jar -C fx .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains SUB visible=false", "contains API svc.Api")

    # an exported class is not shadowed by the consumer's own copy of the same name.
    c = case("exported-class-beats-consumer-copy")
    c.f("$CASE/prod/svc/Api.java", "package svc;\npublic interface Api { }")
    c.f("$CASE/prod/P.java", src("ex-prod",
        'public void init(PluginContext c) { System.out.println("PROD " + System.identityHashCode(svc.Api.class)); }'))
    c.f("$CASE/cons/svc/Api.java", "package svc;\npublic interface Api { }")
    c.f("$CASE/cons/Cons.java", src("ex-cons",
        'public void init(PluginContext c) { System.out.println("CONS " + System.identityHashCode(svc.Api.class)); }',
        pkg="cons", cls="Cons"))
    c.c("c", "$CASE/prod/P.java", "$CASE/prod/svc/Api.java")
    c.c("cc", "$CASE/cons/Cons.java", "$CASE/cons/svc/Api.java")
    c.j("plugins/prod.jar", "c", "p.P", props("ex-prod", extra="plugin.exports=svc"))
    c.j("plugins/cons.jar", "cc", "cons.Cons", props("ex-cons", extra="plugin.depends=ex-prod"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("eq $(grep -o 'PROD [0-9]*\\|CONS [0-9]*' case.log | cut -d' ' -f2 | sort -u | wc -l) = 1")

    # an export is not visible to a plugin that does not depend on the exporter.
    c = case("export-not-visible-without-depends")
    c.f("$CASE/prod/svc/Api.java", "package svc;\npublic interface Api { }")
    c.f("$CASE/prod/P.java", src("nd-prod",
        'public void init(PluginContext c) { System.out.println("NDPROD loaded"); }'))
    c.f("$CASE/cons/Cons.java", src("nd-cons",
        'public void init(PluginContext c) {\n'
        '  try { Class.forName("svc.Api", false, getClass().getClassLoader());\n'
        '    System.out.println("ND api=true"); } catch (Throwable t) { System.out.println("ND api=false"); }\n'
        "}", pkg="cons", cls="Cons"))
    c.c("c", "$CASE/prod/P.java")
    c.c("cc", "$CASE/cons/Cons.java")
    c.j("plugins/prod.jar", "c", "p.P", props("nd-prod", extra="plugin.exports=svc"))
    c.j("plugins/cons.jar", "cc", "cons.Cons", props("nd-cons"))
    c.e("cd $CASE && mkdir -p fx && javac --release 8 -d fx prod/svc/Api.java && jar uf plugins/prod.jar -C fx .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains ND api=false")

    # a plugin exporting a class it does not define exports nothing.
    c = case("export-of-missing-class-is-empty")
    c.f("$CASE/prod/P.java", src("mx-prod",
        'public void init(PluginContext c) { System.out.println("MXPROD loaded"); }'))
    c.f("$CASE/cons/Cons.java", src("mx-cons",
        'public void init(PluginContext c) {\n'
        '  try { Class.forName("nothere.Api", false, getClass().getClassLoader());\n'
        '    System.out.println("MX visible=true"); } catch (Throwable t) { System.out.println("MX visible=false"); }\n'
        "}", pkg="cons", cls="Cons"))
    c.c("c", "$CASE/prod/P.java").c("cc", "$CASE/cons/Cons.java")
    c.j("plugins/prod.jar", "c", "p.P", props("mx-prod", extra="plugin.exports=nothere"))
    c.j("plugins/cons.jar", "cc", "cons.Cons", props("mx-cons", extra="plugin.depends=mx-prod"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains MX visible=false")

    # two exporters of one package: the consumer sees whichever loaded last registered it.
    c = case("two-exporters-one-package")
    c.f("$CASE/e1/svc/Api.java", "package svc;\npublic class Api { public static String t() { return \"E1\"; } }")
    c.f("$CASE/e1/P.java", src("e1",
        'public void init(PluginContext c) { System.out.println("E1PROD loaded"); }', pkg="e1"))
    c.f("$CASE/e2/svc/Api.java", "package svc;\npublic class Api { public static String t() { return \"E2\"; } }")
    c.f("$CASE/e2/P.java", src("e2",
        'public void init(PluginContext c) { System.out.println("E2PROD loaded"); }', pkg="e2"))
    c.f("$CASE/cons/Cons.java", src("te-cons",
        'public void init(PluginContext c) { System.out.println("TE " + svc.Api.t()); }', pkg="cons", cls="Cons"))
    c.c("c1", "$CASE/e1/P.java").c("c2", "$CASE/e2/P.java")
    c.e("mkdir -p $CASE/apix && javac --release 8 -d $CASE/apix $CASE/e1/svc/Api.java")
    c.c("cc", "$CASE/cons/Cons.java", cp="$CASE/apix")
    c.j("plugins/e1.jar", "c1", "e1.P", props("e1", extra="plugin.exports=svc"))
    c.j("plugins/e2.jar", "c2", "e2.P", props("e2", extra="plugin.exports=svc"))
    c.j("plugins/cons.jar", "cc", "cons.Cons", props("te-cons", extra="plugin.depends=e1,e2"))
    c.e("cd $CASE && mkdir -p f1 f2 && javac --release 8 -d f1 e1/svc/Api.java && javac --release 8 -d f2 e2/svc/Api.java && jar uf plugins/e1.jar -C f1 . && jar uf plugins/e2.jar -C f2 .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains TE E", "contains E1PROD loaded", "contains E2PROD loaded")

    # a dependency that names itself: ignored, the plugin still loads.
    c = case("self-dependency-ignored")
    c.f("$CASE/p/A.java", src("selfdep",
        'public String[] depends() { return new String[] {"selfdep"}; }\n'
        'public void init(PluginContext x) { System.out.println("SELF loaded"); }', cls="A"))
    c.c("c", "$CASE/p/A.java").j("plugins/a.jar", "c", "p.A")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains SELF loaded")

    # a circular dependency loads both, with a warning.
    c = case("circular-dependency-loads-both")
    c.f("$CASE/p1/A.java", src("circ-a",
        'public String[] depends() { return new String[] {"circ-b"}; }\n'
        'public void init(PluginContext x) { System.out.println("CIRCA loaded"); }', cls="A", pkg="p1"))
    c.f("$CASE/p2/B.java", src("circ-b",
        'public String[] depends() { return new String[] {"circ-a"}; }\n'
        'public void init(PluginContext x) { System.out.println("CIRCB loaded"); }', cls="B", pkg="p2"))
    c.c("c1", "$CASE/p1/A.java").c("c2", "$CASE/p2/B.java")
    c.j("plugins/a.jar", "c1", "p1.A").j("plugins/b.jar", "c2", "p2.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains CIRCA loaded", "contains CIRCB loaded")

    # duplicate ./lib jar names: the private one wins, and only one URL is added for the same file name.
    c = case("same-file-name-in-both-lib-dirs")
    c.f("$CASE/pv/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String v() { return "private"; } }')
    c.f("$CASE/sh/rogue/Dep.java", 'package rogue;\npublic class Dep { public static String v() { return "shared"; } }')
    c.f("$CASE/p/P.java", src("bothdirs",
        'public void init(PluginContext c) { System.out.println("BOTHDIR=" + rogue.Dep.v()); }'))
    c.c("cpv", "$CASE/pv/rogue/Dep.java").c("csh", "$CASE/sh/rogue/Dep.java")
    c.c("c", "$CASE/p/P.java", cp="$CASE/cpv")
    c.j("plugins/p.jar", "c", "p.P")
    c.e("cd $CASE && mkdir -p plugins/lib/p plugins/lib && jar cf plugins/lib/p/same.jar -C cpv . && jar cf plugins/lib/same.jar -C csh .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains BOTHDIR=private")

    # the shared lib jar is added once even when two plugins read it.
    c = case("shared-lib-one-url-per-plugin")
    c.f("$CASE/p1/A.java", src("u1",
        'public void init(PluginContext c) { System.out.println("U1 " + System.identityHashCode(rogue.Dep.class)); }', cls="A", pkg="p1"))
    c.f("$CASE/p2/B.java", src("u2",
        'public void init(PluginContext c) { System.out.println("U2 " + System.identityHashCode(rogue.Dep.class)); }', cls="B", pkg="p2"))
    c.f("$CASE/sh/rogue/Dep.java", 'package rogue;\npublic class Dep { }')
    c.c("csh", "$CASE/sh/rogue/Dep.java")
    c.c("c1", "$CASE/p1/A.java", cp="$CASE/csh").c("c2", "$CASE/p2/B.java", cp="$CASE/csh")
    c.j("plugins/a.jar", "c1", "p1.A").j("plugins/b.jar", "c2", "p2.B")
    c.e("cd $CASE && mkdir -p plugins/lib && jar cf plugins/lib/shared.jar -C csh .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("eq $(grep -o 'U[12] [0-9]*' case.log | cut -d' ' -f2 | sort -u | wc -l) = 2")

    return g




# ------------------------------------------------------------------ compat
def g_compat():
    g = Group("edge-compat", """Compatibility edges: the version comparisons that accept or refuse a
plugin, the checksum that gates a jar, and the version rules that only warn.

Each case is one boundary of the semver-like comparison the agent implements.""")
    P = "cp"

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    def plugin_case(cid, tag, version="1.0.0", extra="", expect_load=True, expects=()):
        c = case(cid)
        c.f("$CASE/p/P.java", src(tag,
            'public void init(PluginContext x) { System.out.println("LOADED %s"); }' % tag))
        c.c("c", "$CASE/p/P.java")
        c.j("plugins/m.jar", "c", "p.P", props(tag, version, extra))
        c.x("plugins=$CASE/plugins", "$classes", "app.App")
        specs = list(expects)
        specs.append("contains LOADED " + tag if expect_load else "absent LOADED " + tag)
        c.expect(*specs)
        return c

    # min agent version
    plugin_case("min-agent-equal-loads", "min-eq", extra="plugin.minimumAgentVersion=1.0.0-SNAPSHOT")
    plugin_case("min-agent-major-too-new", "min-new", extra="plugin.minimumAgentVersion=2.0.0",
                expect_load=False, expects=["contains requires agent version >= 2.0.0"])
    plugin_case("min-agent-lower-loads", "min-low", extra="plugin.minimumAgentVersion=0.9.9")
    plugin_case("min-agent-with-suffix", "min-suf", extra="plugin.minimumAgentVersion=1.0.0-alpha")
    plugin_case("min-agent-empty-loads", "min-empty", extra="plugin.minimumAgentVersion=")
    plugin_case("min-agent-non-numeric", "min-nn", extra="plugin.minimumAgentVersion=abc")

    # api version
    plugin_case("api-version-older-loads", "api-old", extra="plugin.apiVersion=0.9.0")
    plugin_case("api-version-equal-loads", "api-eq", extra="plugin.apiVersion=1.0.0")
    plugin_case("api-version-newer-refused", "api-new", extra="plugin.apiVersion=1.1.0",
                expect_load=False, expects=["contains was built against plugin contract 1.1.0"])
    plugin_case("api-version-malformed-loads", "api-bad", extra="plugin.apiVersion=not.a.version")

    # version formats: valid ones load silently, invalid ones load with a warning.
    valid = ["1", "1.0", "1.0.0.0", "1.0.0-SNAPSHOT", "1.0.0+build.7", "1.0.0-beta.1"]
    for v in valid:
        cid = "format-ok-" + v.replace(".", "-").replace("+", "plus")
        c = plugin_case(cid, cid, version=v, extra="plugin.apiVersion=1.0.0")
        c.expect("absent invalid version format")
    invalid = ["v1.0.0", "1.0.0.0.0", "latest"]
    for v in invalid:
        cid = "format-warn-" + v.replace(".", "-").replace("+", "plus")
        c = plugin_case(cid, cid, version=v, extra="plugin.apiVersion=1.0.0")
        c.expect("contains Plugin '%s' has invalid version format" % cid)

    # an older copy of the same name is skipped; an equal one loads; a newer one supersedes.
    def two_versions(cid, first, second, expects):
        c = case(cid)
        for i, (ver, tag) in enumerate([first, second], 1):
            c.f("$CASE/p%d/P%d.java" % (i, i), src("same",
                'public void init(PluginContext x) { System.out.println("INIT %s"); }' % tag,
                cls="P%d" % i))
            c.c("c%d" % i, "$CASE/p%d/P%d.java" % (i, i))
            c.j("plugins/%d.jar" % i, "c%d" % i, "p.P%d" % i,
                props("same", ver, "plugin.apiVersion=1.0.0"))
        c.x("plugins=$CASE/plugins", "$classes", "app.App")
        c.expect(*expects)
        return c

    two_versions("older-second-skipped", ("2.0.0", "NEW"), ("1.0.0", "OLD"),
                 ["contains INIT NEW", "contains v1.0.0 is older than the loaded v2.0.0"])
    two_versions("newer-second-supersedes", ("1.0.0", "OLD"), ("2.0.0", "NEW"),
                 ["contains INIT OLD", "contains INIT NEW", "contains supersedes existing v1.0.0"])
    two_versions("equal-version-loads-both", ("1.0.0", "ONE"), ("1.0.0", "TWO"),
                 ["contains INIT ONE", "contains INIT TWO", "contains also provided by another"])

    # a checksum that matches loads; one that does not is refused. The digest is over the jar
    # entries in name order, excluding the metadata entry itself; a small helper computes it.
    def sha_case(cid, right):
        c = case(cid)
        c.f("$CASE/p/P.java", src("sha",
            'public void init(PluginContext x) { System.out.println("SHA loaded"); }'))
        c.c("c", "$CASE/p/P.java")
        c.j("plugins/s.jar", "c", "p.P", props("sha", extra="plugin.sha256=PLACEHOLDER"))
        c.f("$CASE/digest.py",
           "import hashlib, sys, zipfile\n"
           "z = zipfile.ZipFile(sys.argv[1]) if False else None\n")
        # The driver's E runs bash; the digest needs real code, so write it to a file first via F.
        c.lines.pop()  # drop the placeholder above
        c.f("$CASE/digest.py",
              "import hashlib, sys, zipfile\n"
              "jar, mode = sys.argv[1], sys.argv[2]\n"
              "z = zipfile.ZipFile(jar)\n"
              "names = sorted(n for n in z.namelist() if not n.endswith('/') and n != 'META-INF/weaver-girl-plugin.properties')\n"
              "d = hashlib.sha256()\n"
              "for n in names:\n"
              "    d.update(n.encode())\n"
              "    d.update(b'\\0')\n"
              "    d.update(z.read(n))\n"
              "digest = d.hexdigest() if mode == 'right' else 'deadbeef'\n"
              "z.close()\n"
              "with zipfile.ZipFile(jar, 'a') as out:\n"
              "    out.writestr('META-INF/weaver-girl-plugin.properties', 'plugin.name=sha\\nplugin.version=1.0.0\\nplugin.sha256=' + digest + '\\n')\n")
        c.e("cd $CASE && python3 digest.py plugins/s.jar " + ("right" if right else "wrong"))
        c.x("plugins=$CASE/plugins", "$classes", "app.App")
        if right:
            c.expect("contains SHA loaded", "absent SHA-256 mismatch")
        else:
            c.expect("contains SHA-256 mismatch", "absent SHA loaded")
        return c

    sha_case("sha256-match-loads", True)
    sha_case("sha256-mismatch-refused", False)

    # both a contract check and a checksum apply: the checksum is verified first.
    c = case("checksum-before-contract")
    c.f("$CASE/p/P.java", src("both",
        'public void init(PluginContext x) { System.out.println("BOTH loaded"); }'))
    c.c("c", "$CASE/p/P.java")
    c.j("plugins/b.jar", "c", "p.P",
       props("both", extra="plugin.apiVersion=9.0.0\nplugin.sha256=0000"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains SHA-256 mismatch", "absent BOTH loaded",
              "absent was built against plugin contract")

    # a plugin that names a minimum agent version and an api version is checked on both.
    c = case("both-contract-fields-checked")
    c.f("$CASE/p/P.java", src("twofields",
        'public void init(PluginContext x) { System.out.println("TF loaded"); }'))
    c.c("c", "$CASE/p/P.java")
    c.j("plugins/t.jar", "c", "p.P",
       props("twofields", extra="plugin.apiVersion=0.9.0\nplugin.minimumAgentVersion=2.0.0"))
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent TF loaded", "contains requires agent version >= 2.0.0")

    # a jar with no metadata loads unchecked, exactly as before.
    c = case("no-metadata-loads-unchecked")
    c.f("$CASE/p/P.java", src("nodata",
        'public void init(PluginContext x) { System.out.println("NODATA loaded"); }'))
    c.c("c", "$CASE/p/P.java")
    c.j("plugins/n.jar", "c", "p.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains NODATA loaded")

    # an empty apiVersion value is treated as absent.
    plugin_case("api-version-empty-loads", "api-empty", extra="plugin.apiVersion=")

    # a 0.x plugin loads against a 1.0.0 agent (no artificial floor).
    plugin_case("zero-major-loads", "zero", version="0.1.0")

    # an absurdly large version number still parses as a number.
    plugin_case("huge-version-loads", "huge", version="999999.0.0")

    # a plus build suffix compares by its numeric core.
    plugin_case("plus-suffix-compares-core", "plus", version="1.0.0+build.9",
                extra="plugin.minimumAgentVersion=1.0.0")

    return g


# ------------------------------------------------------------------ failure
def g_failure():
    g = Group("edge-failure", """Failure containment: one bad plugin must not take down the agent,
the application, or its siblings.

Each case is one kind of failure at one lifecycle point, and what survives it.""")
    P = "fp"

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    # every lifecycle point that can throw, with a sibling that must still load.
    points = [
        ("static-init", 'static { if (true) throw new RuntimeException("static boom"); }'),
        ("init", 'public void init(PluginContext c) { throw new RuntimeException("init boom"); }'),
        ("is-enabled", 'public boolean isEnabled(PluginContext c) { throw new RuntimeException("enabled boom"); }'),
        ("register", 'public void registerInterceptors(InterceptorRegistry r) { throw new RuntimeException("register boom"); }'),
        ("destroy", 'public void destroy() { throw new RuntimeException("destroy boom"); }'),
        ("null-in-depends", 'public String[] depends() { return new String[] { null }; }'),
        ("null-requires", 'public String[] requires() { return null; }'),
        ("blank-requires", 'public String[] requires() { return new String[] { "", " " }; }'),
    ]
    for pid, body in points:
        c = case("bad-" + pid + "-sibling-survives")
        c.f("$CASE/a/A.java", src("bad-" + pid, body, cls="A"))
        c.f("$CASE/b/B.java", src("good",
            'public void init(PluginContext c) { System.out.println("GOOD loaded"); }', cls="B"))
        c.c("ca", "$CASE/a/A.java").c("cb", "$CASE/b/B.java")
        c.j("plugins/a.jar", "ca", "p.A").j("plugins/b.jar", "cb", "p.B")
        c.x("plugins=$CASE/plugins", "$classes", "app.App")
        c.expect("contains GOOD loaded", "contains " + PUBLIC_API_INVISIBLE)

    # a provider that does not exist in the jar.
    c = case("provider-missing")
    c.f("$CASE/p/A.java", src("pm",
        'public void init(PluginContext c) { System.out.println("PM loaded"); }', cls="A"))
    c.c("c", "$CASE/p/A.java")
    c.j("plugins/x.jar", "c", "p.Nope")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains Provider p.Nope not found", "absent PM loaded",
              "contains " + PUBLIC_API_INVISIBLE)

    # a corrupt class file inside an otherwise valid jar.
    c = case("provider-class-corrupt")
    c.f("$CASE/p/A.java", src("corrupt",
        'public void init(PluginContext c) { System.out.println("CORRUPT loaded"); }', cls="A"))
    c.c("c", "$CASE/p/A.java")
    c.j("plugins/x.jar", "c", "p.A")
    c.e("cd $CASE && printf 'garbage' > c/p/A.class && jar cf plugins/x.jar -C c .")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("absent CORRUPT loaded", "contains " + PUBLIC_API_INVISIBLE)

    # a jar file that is not a zip at all.
    c = case("jar-not-a-zip")
    c.f("$CASE/plugins/bad.jar", "this is not a zip")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains " + PUBLIC_API_INVISIBLE)

    # a plugin that registers no interceptors at all is still active (a capability plugin).
    c = case("capability-plugin-no-interceptors")
    c.f("$CASE/p/P.java", src("cap",
        'public void init(PluginContext c) { System.out.println("CAP registered"); }'))
    c.c("c", "$CASE/p/P.java").j("plugins/c.jar", "c", "p.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains CAP registered")

    # a plugin whose destroy throws is still loaded, and the failure is reported as a destroy one.
    c = case("destroy-throw-is-not-load-failure")
    c.f("$CASE/p/P.java", src("dt",
        'public void init(PluginContext c) { System.out.println("DT loaded"); }\n'
        'public void destroy() { throw new RuntimeException("dt boom"); }'))
    c.c("c", "$CASE/p/P.java").j("plugins/d.jar", "c", "p.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains DT loaded", "absent Failed to load plugin dt")

    # a plugin that throws on every call: the application still runs, and the interceptor error
    # is recorded once per call, not swallowed silently.
    c = case("throwing-interceptor-per-call")
    c.f("$CASE/p/P.java", src("thr",
        'public void registerInterceptors(InterceptorRegistry r) {\n'
        '  r.register(intercept("app.Target").method("ping")\n'
        '    .before(inv -> { throw new RuntimeException("per-call boom"); }).build());\n'
        '}'))
    c.c("c", "$CASE/p/P.java").j("plugins/t.jar", "c", "p.P")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains per-call boom", "contains " + PUBLIC_API_INVISIBLE,
              'absent Exception in thread "main"')

    # an OOM thrown from a plugin's init is contained as well.
    c = case("init-oom-contained")
    c.f("$CASE/p/A.java", src("oom",
        'public void init(PluginContext c) { throw new OutOfMemoryError("simulated"); }', cls="A"))
    c.f("$CASE/p/B.java", src("okoom",
        'public void init(PluginContext c) { System.out.println("OKOOM loaded"); }', cls="B"))
    c.c("ca", "$CASE/p/A.java").c("cb", "$CASE/p/B.java")
    c.j("plugins/a.jar", "ca", "p.A").j("plugins/b.jar", "cb", "p.B")
    c.x("plugins=$CASE/plugins", "$classes", "app.App")
    c.expect("contains OKOOM loaded", "contains " + PUBLIC_API_INVISIBLE)

    return g


# ------------------------------------------------------------------ resource
def g_resource():
    g = Group("edge-resource", """Resource lookup edges: what a plugin's own jar answers first,
what the application's copy still serves, and how unusual resource paths resolve.""")

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    def probe(cid, name, body, resources=(), app_resources=()):
        c = case(cid)
        lines = ["package p;",
                 "import %s.plugin.AbstractPlugin;" % API,
                 "import %s.plugin.PluginContext;" % API,
                 "public class P extends AbstractPlugin {",
                 '  public String name() { return "%s"; }' % name,
                 "  public void init(PluginContext c) {"]
        lines.extend(("    " + b) for b in body.splitlines())
        lines.extend(["  }", "}"])
        c.f("$CASE/p/P.java", "\n".join(lines))
        for path, content in resources:
            c.f("$CASE/res/" + path, content)
        for path, content in app_resources:
            c.f("$CASE/appres/" + path, content)
        c.c("c", "$CASE/p/P.java")
        c.j("plugins/r.jar", "c", "p.P")
        if resources:
            c.e("cd $CASE && jar uf plugins/r.jar -C res .")
        if app_resources:
            c.e("cd $CASE && cp -r appres appc")
            c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.App")
        else:
            c.x("plugins=$CASE/plugins", "$classes", "app.App")
        return c

    probe("own-before-parent", "obp",
          'System.out.println("OBP " + (getClass().getClassLoader().getResource("i18n/msg.properties") != null));',
          resources=[("i18n/msg.properties", "from=plugin")]).expect("contains OBP true")

    probe("resource-missing", "rmiss",
          'System.out.println("RMISS " + (getClass().getClassLoader().getResource("i18n/absent.properties") != null));'
          ).expect("contains RMISS false")

    probe("resource-directory-entry", "rdir",
          'System.out.println("RDIR " + (getClass().getClassLoader().getResource("rules") != null));\n'
          'System.out.println("RDIR2 " + (getClass().getClassLoader().getResource("rules/") != null));',
          resources=[("rules/a.txt", "a")]).expect("contains RDIR2 ")

    probe("resource-leading-slash", "rslash",
          'System.out.println("RSLASH " + getClass().getClassLoader().getResource("/i18n/msg.properties"));',
          resources=[("i18n/msg.properties", "x")]).expect("contains RSLASH null")

    probe("resource-many-matches", "rmany",
          'try { java.util.Enumeration<java.net.URL> e = getClass().getClassLoader().getResources("m.txt");\n'
          '  int n = 0; while (e.hasMoreElements()) { n++; e.nextElement(); } System.out.println("RMANY " + n);\n'
          '} catch (Exception x) { System.out.println("RMANY err"); }',
          resources=[("m.txt", "one"), ("sub/m.txt", "two")]).expect("contains RMANY 1")

    probe("resource-name-with-spaces", "rsp",
          'System.out.println("RSP " + (getClass().getClassLoader().getResource("a b/c d.txt") != null));',
          resources=[("a b/c d.txt", "x")]).expect("contains RSP true")

    probe("class-file-as-resource", "cres",
          'System.out.println("CRES " + (getClass().getClassLoader().getResource("app/Target.class") != null));'
          ).expect("contains CRES true")

    probe("own-properties-not-app", "rop",
          'try { java.io.InputStream in = getClass().getClassLoader().getResourceAsStream("config.properties");\n'
          '  java.util.Properties p = new java.util.Properties(); p.load(in);\n'
          '  System.out.println("ROP " + p.getProperty("who"));\n'
          '} catch (Exception x) { System.out.println("ROP err " + x); }',
          resources=[("config.properties", "who=plugin")],
          app_resources=[("config.properties", "who=app")]).expect("contains ROP plugin")

    # the metadata a plugin shipped is readable through its own loader.
    c_meta = probe("metadata-readable", "rmeta",
          'System.out.println("RMETA " + (getClass().getClassLoader().getResource("META-INF/weaver-girl-plugin.properties") != null));')
    jar_at = [i for i, l in enumerate(c_meta.lines) if l.startswith("J ")][0]
    c_meta.lines[jar_at] = c_meta.lines[jar_at].replace("r.jar", "rmeta.jar")
    # Jar name only; the metadata is the jar's own file, written by J when props are given.
    c_meta.lines[jar_at + 1:jar_at + 1] = ["P", "| plugin.name=rmeta", "| plugin.version=1.0.0"]
    c_meta.expect("contains RMETA true")

    # the SPI file a plugin shipped is readable through its own loader.
    probe("spi-readable", "rspi",
          'System.out.println("RSPI " + (getClass().getClassLoader().getResource("META-INF/services/%s.plugin.WeaverPlugin") != null));' % API
          ).expect("contains RSPI true")

    # a resource the application only carries is still reachable.
    probe("app-only-resource", "rapp",
          'System.out.println("RAPP " + (getClass().getClassLoader().getResource("app-only.txt") != null));',
          app_resources=[("app-only.txt", "x")]).expect("contains RAPP true")

    return g


# ------------------------------------------------------------------ concurrency
def g_concurrency():
    g = Group("edge-concurrency", """Concurrency edges: one plugin's interceptor under contention, and a
pair of plugins driven concurrently.

The contract is that every call is observed exactly once.""")
    P = "cc"

    def case(cid):
        c = Case(cid)
        g.add(c)
        return c

    def stress(cid, tag, threads, per):
        c = case(cid)
        c.f("$CASE/p/P.java", src(tag,
            'static final java.util.concurrent.atomic.AtomicInteger N = new java.util.concurrent.atomic.AtomicInteger();\n'
            'public void registerInterceptors(InterceptorRegistry r) {\n'
            '  r.register(intercept("app.Target").method("ping")\n'
            '    .before(inv -> N.incrementAndGet()).build());\n'
            '}\n'
            'public void destroy() { System.out.println("COUNT ' + tag + '=" + N.get()); }'))
        c.c("c", "$CASE/p/P.java").j("plugins/s.jar", "c", "p.P")
        c.f("$CASE/app/Stress.java",
            "package app;\npublic class Stress {\n"
            "  public static void main(String[] a) throws Exception {\n"
            "    Thread[] ts = new Thread[%d];\n"
            "    for (int i = 0; i < ts.length; i++) { ts[i] = new Thread(() -> { for (int j = 0; j < %d; j++) Target.ping(); }); ts[i].start(); }\n"
            "    for (Thread t : ts) t.join();\n"
            "    System.out.println(\"STRESS done\");\n"
            "  }\n"
            "}" % (threads, per))
        c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API:$classes app/Stress.java")
        c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Stress")
        c.expect("contains STRESS done", "contains COUNT %s=%d" % (tag, threads * per))
        return c

    stress("one-thread", "t1", 1, 100)
    stress("four-threads", "t4", 4, 100)
    stress("sixteen-threads", "t16", 16, 100)

    # two plugins driven concurrently each see every call.
    c = case("two-plugins-concurrent")
    for i in (1, 2):
        c.f("$CASE/p%d/P%d.java" % (i, i), src("inter%d" % i,
            'static final java.util.concurrent.atomic.AtomicInteger N = new java.util.concurrent.atomic.AtomicInteger();\n'
            'public void registerInterceptors(InterceptorRegistry r) {\n'
            '  r.register(intercept("app.Target").method("ping")\n'
            '    .before(inv -> N.incrementAndGet()).build());\n'
            '}\n'
            'public void destroy() { System.out.println("ICOUNT%d=" + N.get()); }' % i,
            cls="P%d" % i))
        c.c("c%d" % i, "$CASE/p%d/P%d.java" % (i, i))
        c.j("plugins/p%d.jar" % i, "c%d" % i, "p.P%d" % i)
    c.f("$CASE/app/Stress2.java",
        "package app;\npublic class Stress2 {\n"
        "  public static void main(String[] a) throws Exception {\n"
        "    Thread[] ts = new Thread[8];\n"
        "    for (int i = 0; i < ts.length; i++) { ts[i] = new Thread(() -> { for (int j = 0; j < 50; j++) Target.ping(); }); ts[i].start(); }\n"
        "    for (Thread t : ts) t.join();\n"
        "    System.out.println(\"S2 done\");\n"
        "  }\n"
        "}")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc -cp $API:$classes app/Stress2.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Stress2")
    c.expect("contains S2 done", "contains ICOUNT1=400", "contains ICOUNT2=400")

    # a plugin starting a thread of its own during init does not block startup.
    c = case("background-thread-in-init")
    c.f("$CASE/p/P.java", src("bg",
        'public void init(PluginContext c) {\n'
        '  Thread t = new Thread(() -> { try { Thread.sleep(200); } catch (Exception e) { return; }\n'
        '    System.out.println("BG reported"); }, "bg"); t.setDaemon(true); t.start();\n'
        '}'))
    c.c("c", "$CASE/p/P.java").j("plugins/b.jar", "c", "p.P")
    c.f("$CASE/app/Slow.java",
        "package app;\npublic class Slow {\n"
        "  public static void main(String[] a) throws Exception {\n"
        "    Thread.sleep(600); System.out.println(\"SLOW done\");\n"
        "  }\n"
        "}")
    c.e("cd $CASE && mkdir -p appc && javac --release 8 -d appc app/Slow.java")
    c.x("plugins=$CASE/plugins", "$CASE/appc:$classes", "app.Slow")
    c.expect("contains BG reported", "contains SLOW done")

    return g


if __name__ == "__main__":
    wanted = sys.argv[1:]
    groups = [g_visibility(), g_loader(), g_weave(), g_deps(), g_compat(), g_failure(), g_resource(), g_concurrency()]
    if wanted:
        groups = [g for g in groups if g.name in wanted]
    main(groups)
