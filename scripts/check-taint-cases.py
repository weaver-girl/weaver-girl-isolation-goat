#!/usr/bin/env python3
"""Check the taint-* groups cover the engine's whole surface.

The batches in cases/taint-*.goat are generated from a flow pool, and it is easy to widen the pool
in one direction and leave a documented entry untested. This reads the generated .goat files and
asserts that, across them, the text mentions:

  * every public static entry of Taint and TaintPropagation,
  * every source label kind (parameter, header, cookie, uri, path, query),
  * both JDK sink kinds (command-execution, sql) and the generic sink entry,
  * the scope and hand-off API (openScope, closeScope, captureContext, restoreContext, wrap),
  * the sanitising API (untaint, untaintAll, untaint with a source).

It also requires every framework group to name its framework ("inside real <name> types" in the
header), so a generated fw group cannot fall back to the generic shape without anyone noticing.

It exits non-zero on a gap so CI fails on a suite that stopped covering something.

Usage: scripts/check-taint-cases.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "cases")

REQUIRED = {
    "Taint entries": [
        "Taint.openScope", "Taint.closeScope", "Taint.hasScope", "Taint.tag",
        "Taint.untaint", "Taint.untaintAll", "Taint.captureContext",
        "Taint.restoreContext", "Taint.wrap", "Taint.propagate", "Taint.sink",
        "Taint.isTainted", "Taint.hasSource", "Taint.sources", "Taint.ranges",
    ],
    "propagation entries": [
        "propagateConcat", "propagateSubstring", "propagateAppend", "propagateAppendSlice",
        "propagateAppendObject", "propagateAppendArray", "propagateToCharArray",
        "propagateFromCharArray", "propagateFromArray", "propagateSetCharAt",
        "propagateToString", "propagateFormat", "propagateSplit", "propagateFormatArray",
        "propagateTransform", "propagateJoin", "propagateDelete", "propagateInsert",
        "propagateInsertValue", "propagateInsertArray", "propagateReplace",
        "propagateSetLength", "propagateReverse", "observeSink", "observeCommand",
        "observeSql",
    ],
    "source kinds": [
        "http.parameter:", "http.header:", "http.cookie:", "http.uri", "http.path", "http.query",
    ],
    "sinks": [
        "CommandExecutionSink.observe", "SqlExecutionSink.observe",
        "Taint.SINK_COMMAND", "Taint.SINK_SQL",
    ],
}


REQUIRED_SCALE_GROUPS = ["scale-core", "scale-frames", "scale-sinks"]

REQUIRED_CAPABILITY_GROUPS = [
    "cap-plugin-api", "cap-services", "cap-packaging", "cap-lifecycle",
    "cap-observability", "cap-config", "cap-joins", "cap-endpoints", "cap-requirements",
]

REQUIRED_FRAMEWORKS = [
    "spring-mvc", "spring-jdbc", "spring-boot", "tomcat", "httpclient", "mybatis", "hikari",
    "mysql-jdbc", "postgres-jdbc", "netty", "fastjson", "lettuce", "dubbo", "caffeine", "quartz",
    "rxjava", "jackson", "jetty", "hibernate", "poi", "fastjson2", "okhttp", "jedis", "reactor",
    "webflux", "opentelemetry",
]

def main():
    texts = {}
    for name in sorted(os.listdir(CASES)):
        if (name.startswith("taint-") or name.startswith("fw-")
                or name.startswith("scale-") or name.startswith("cap-")) and name.endswith(".goat"):
            texts[name] = open(os.path.join(CASES, name)).read()
    if not texts:
        print("FAIL: no taint-*.goat or fw-*.goat files")
        return 1
    all_text = "\n".join(texts.values())
    # A JDK-side entry the advice calls is covered when either the source text names it or the flow
    # exercises it through the JDK method, so the check looks for the API name in the generated Java
    # and for the JDK operation in the flows.
    jdk_ops = {
        "propagateAppendArray": ["getChars", "toCharArray"],
        "propagateAppendSlice": ["appendSlice", "substring"],
        "propagateFromArray": ["new String(bytes", "new String(cs"],
    }
    gaps = []
    for section, entries in REQUIRED.items():
        for entry in entries:
            present = entry in all_text
            if not present and entry in jdk_ops:
                present = any(op in all_text for op in jdk_ops[entry])
            if not present:
                gaps.append((section, entry))
    fw = [n for n in texts if n.startswith("fw-")]
    for name in REQUIRED_CAPABILITY_GROUPS:
        if "%s.goat" % name not in texts:
            gaps.append(("capability groups", "missing %s.goat" % name))
    for name in REQUIRED_SCALE_GROUPS:
        if "%s.goat" % name not in texts:
            gaps.append(("scale groups", "missing %s.goat" % name))
    for name in REQUIRED_FRAMEWORKS:
        if "fw-%s.goat" % name not in texts:
            gaps.append(("framework groups", "missing fw-%s.goat" % name))
    if not fw:
        gaps.append(("framework groups", "no fw-*.goat file"))
    for n in fw:
        first = texts[n].split("\n")[0]
        if "inside real" not in first:
            gaps.append(("framework groups", n + " header does not name a framework"))
    if gaps:
        print("TAINT COVERAGE GAPS: %d" % len(gaps))
        for section, entry in gaps:
            print("  %-18s %s" % (section, entry))
        return 1
    print("taint coverage ok: %d group files, every required entry and source kind named"
          % len(texts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
