#!/usr/bin/env bash
#
# Class-loader isolation GOAT (greatest-of-all-tests) for weaver-girl.
#
# Builds real colliding plugin products and runs them under the packaged agent, then asserts the
# isolation contract holds. This is the adversarial form of the unit tests: the unit suite proves a
# *single* plugin sees the right classes, but the real risk for a hook base is N products on one JVM
# whose class names and library FQNs collide — the "same FQN twice" a Maven build produces when a
# product repackages its plugin together with its dependencies.
#
# The agent under test is taken from $WEAVER_GIRL_AGENT, defaulting to a sibling checkout
# ../weaver-girl/weaver-girl-agent/target/weaver-girl-agent-<version>.jar. Point it at a release
# jar to test a distributed build, or build ../weaver-girl first.
#
# Usage:
#   scripts/run-range.sh                          # use the default sibling agent jar
#   WEAVER_GIRL_AGENT=/path/to/agent.jar scripts/run-range.sh
#   WEAVER_GIRL_API=/path/to/weaver-girl-api.jar scripts/run-range.sh
#   SKIP_BUILD=0 scripts/run-range.sh             # rebuild ../weaver-girl agent + api first
#
# Scenarios (docs/classloader-architecture.md in ../weaver-girl, "Stress range"):
#   1. two products ship clash.Marker with different bodies  — each sees its own copy
#   2. twenty products vendor sharedlib.Thing (v1..v20)       — all load, none shadows another
#   3. a product that does not export leaves another's vendor copy alone
#   4. a plugin bundling weavergirl.core.*                    — refused before any class loads
#   5. a plugin missing a third-party dependency              — the log names the class + fix
#   6. an explicit plugins=<dir> directory                    — each plugin loads once
#   7. lib/<plugin>/ supplies the dependency the build did not bundle
#
set -euo pipefail

RANGE_DIR=$(cd "$(dirname "$0")/.." && pwd)
SRC="$RANGE_DIR/fixtures/handle-source"
VERSION="1.0.0-SNAPSHOT"

AGENT_JAR="${WEAVER_GIRL_AGENT:-$RANGE_DIR/../weaver-girl/weaver-girl-agent/target/weaver-girl-agent-${VERSION}.jar}"
API_JAR="${WEAVER_GIRL_API:-$RANGE_DIR/../weaver-girl/weaver-girl-api/target/weaver-girl-api-${VERSION}.jar}"

if [ "${SKIP_BUILD:-1}" != "1" ]; then
  REPO=$(cd "$RANGE_DIR/../weaver-girl" && pwd)
  echo "== Building agent + api in $REPO =="
  ( cd "$REPO" && ./mvnw -B -o -q install -DskipTests \
      -Djacoco.skip=true -Dcheckstyle.skip=true -Dspotbugs.skip=true -Dmaven.javadoc.skip=true \
      -pl weaver-girl-agent,weaver-girl-api -am )
fi

[ -f "$AGENT_JAR" ] || { echo "FAIL: missing agent jar $AGENT_JAR (build ../weaver-girl or set WEAVER_GIRL_AGENT)" >&2; exit 1; }
[ -f "$API_JAR" ] || { echo "FAIL: missing api jar $API_JAR (set WEAVER_GIRL_API)" >&2; exit 1; }
echo "agent: $AGENT_JAR"
echo "api:   $API_JAR"

WORK="$RANGE_DIR/target/range"
rm -rf "$WORK"
mkdir -p "$WORK"

FAIL=0
fail() { echo "FAIL: $1" >&2; FAIL=1; }

compile() { # compile <outdir> <classpath-extra-or-empty> <sources...>
  local out=$1 extra=$2
  shift 2
  mkdir -p "$out"
  if [ -n "$extra" ]; then
    javac -d "$out" -cp "$API_JAR:$extra" "$@"
  else
    javac -d "$out" -cp "$API_JAR" "$@"
  fi
}

# Build a plugin jar from a staged directory: classes/, service file, optional metadata.
#  jar_plugin <out.jar> <classes-dir> <provider-fqcn> [properties]
jar_plugin() {
  local out=$1 classes=$2 provider=$3 props=${4:-}
  local stage
  stage=$(mktemp -d "$WORK/stage.XXXXXX")
  mkdir -p "$stage/META-INF/services"
  cp -r "$classes"/. "$stage/"
  echo "$provider" > "$stage/META-INF/services/com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin"
  if [ -n "$props" ]; then
    printf '%b' "$props" > "$stage/META-INF/weaver-girl-plugin.properties"
  fi
  ( cd "$stage" && jar cf "$out" . )
  rm -rf "$stage"
}

run_with_agent() { # run_with_agent <plugin-dir> <app-cp> <main-class> <log>
  local dir=$1 cp=$2 main=$3 log=$4
  java -javaagent:"$AGENT_JAR"=plugins="$dir" -cp "$cp" "$main" >"$log" 2>&1 || true
}

# ---------------------------------------------------------------------------
echo "== 0. the application the products observe =="
compile "$WORK/app-classes" "" \
  "$SRC/app/app/Target.java" "$SRC/app/app/App.java" \
  "$SRC/app/twin/Twin.java" "$SRC/app/twin/Drive.java"

# ---------------------------------------------------------------------------
echo "== 1. two products, each shipping a different clash.Marker =="
compile "$WORK/s1/classes-a" "" "$SRC/s1/a/clash/Marker.java" "$SRC/s1/a/p1/P.java"
compile "$WORK/s1/classes-b" "" "$SRC/s1/b/clash/Marker.java" "$SRC/s1/b/p1/P.java"
mkdir -p "$WORK/s1/plugins"
jar_plugin "$WORK/s1/plugins/weaver-girl-plugin-clash-a-1.0.0.jar" "$WORK/s1/classes-a" "p1.P" \
  "plugin.name=clash-a\nplugin.version=$VERSION\n"
jar_plugin "$WORK/s1/plugins/weaver-girl-plugin-clash-b-1.0.0.jar" "$WORK/s1/classes-b" "p1.P" \
  "plugin.name=clash-b\nplugin.version=$VERSION\n"
run_with_agent "$WORK/s1/plugins" "$WORK/app-classes" app.App "$WORK/s1.log"
grep -q "\[clash-a\] Marker=plugin-A" "$WORK/s1.log" || fail "scenario 1: A did not see its own Marker"
grep -q "\[clash-b\] Marker=plugin-B" "$WORK/s1.log" || fail "scenario 1: B did not see its own Marker"
grep -q "APP ping=1" "$WORK/s1.log" || fail "scenario 1: app did not run"

# ---------------------------------------------------------------------------
echo "== 2. twenty products, each vendoring sharedlib.Thing (v1..v20) =="
mkdir -p "$WORK/s2/plugins"
for i in $(seq 1 20); do
  d="$WORK/s2/p$i"
  mkdir -p "$d/sharedlib" "$d/p"
  sed "s/__N__/$i/g" "$SRC/s2/sharedlib/Thing.java.tmpl" > "$d/sharedlib/Thing.java"
  sed "s/__N__/$i/g" "$SRC/s2/p/P.java.tmpl" > "$d/p/P.java"
  compile "$WORK/s2/classes$i" "" "$d/sharedlib/Thing.java" "$d/p/P.java"
  jar_plugin "$WORK/s2/plugins/weaver-girl-plugin-p$i-1.0.0.jar" "$WORK/s2/classes$i" "p.P" \
    "plugin.name=p$i\nplugin.version=$VERSION\n"
done
run_with_agent "$WORK/s2/plugins" "$WORK/app-classes" app.App "$WORK/s2.log"
for i in $(seq 1 20); do
  grep -qE "^\[p${i}\] vendored=v${i}\$" "$WORK/s2.log" \
    || fail "scenario 2: p$i did not see its own Thing (v$i)"
done

# ---------------------------------------------------------------------------
echo "== 3. a product that does not export leaves another's vendor copy alone =="
compile "$WORK/s3/classes-a" "" "$SRC/s3/a/A.java"
compile "$WORK/s3/classes-b" "" "$SRC/s3/b/twin/Twin.java" "$SRC/s3/b/b/B.java"
mkdir -p "$WORK/s3/plugins"
jar_plugin "$WORK/s3/plugins/weaver-girl-plugin-x-a-1.0.0.jar" "$WORK/s3/classes-a" "a.A" \
  "plugin.name=x-a\nplugin.version=$VERSION\nplugin.depends=x-b\n"
jar_plugin "$WORK/s3/plugins/weaver-girl-plugin-x-b-1.0.0.jar" "$WORK/s3/classes-b" "b.B" \
  "plugin.name=x-b\nplugin.version=$VERSION\n"
run_with_agent "$WORK/s3/plugins" "$WORK/app-classes" twin.Drive "$WORK/s3.log"
grep -q "APP twin=APP value=99" "$WORK/s3.log" || fail "scenario 3: the app's own twin.Twin was not used"
grep -q "\[x-b\] private uses B-private" "$WORK/s3.log" || fail "scenario 3: B did not see its own vendored twin.Twin"
grep -q "loader=com.github.cc11001100.weavergirl.core.plugin.PluginClassLoader" "$WORK/s3.log" \
  || fail "scenario 3: the vendored copy did not resolve to the plugin loader"

# ---------------------------------------------------------------------------
echo "== 4. a plugin bundling weavergirl.core.* is refused =="
compile "$WORK/s4/classes" "" "$SRC/s4/p/Bad.java"
CK=$(mktemp -d "$WORK/stage.XXXXXX")
mkdir -p "$CK/META-INF/services"
cp -r "$WORK/s4/classes"/. "$CK/"
cp "$SRC/s4/p/Bad.java" "$CK/BadSourceNote.txt" 2>/dev/null || true
# Simulate the Maven repackaging mistake: the plugin jar also carries the agent's own core classes.
( cd "$CK" && unzip -o -q "$AGENT_JAR" \
    'com/github/cc11001100/weavergirl/core/InterceptorHolder.class' \
    'com/github/cc11001100/weavergirl/core/InterceptorHolder$DispatchView.class' \
    'com/github/cc11001100/weavergirl/core/status/AgentStatus.class' ) \
  || fail "scenario 4: could not extract the agent's core classes"
echo "p.Bad" > "$CK/META-INF/services/com.github.cc11001100.weavergirl.api.plugin.WeaverPlugin"
mkdir -p "$WORK/s4/plugins"
( cd "$CK" && jar cf "$WORK/s4/plugins/weaver-girl-plugin-bad-1.0.0.jar" . )
rm -rf "$CK"
run_with_agent "$WORK/s4/plugins" "$WORK/app-classes" app.App "$WORK/s4.log"
grep -q "bundles classes the agent already provides" "$WORK/s4.log" || fail "scenario 4: the core-bundling jar was not refused"
grep -q "APP ping=1" "$WORK/s4.log" || fail "scenario 4: the app was harmed by the refused jar"

# ---------------------------------------------------------------------------
echo "== 5. a plugin missing a third-party dependency names the class and the fix =="
compile "$WORK/s5/rogue-classes" "" "$SRC/s5/rogue/rogue/Dep.java"
compile "$WORK/s5/classes" "$WORK/s5/rogue-classes" "$SRC/s5/x/P.java"
mkdir -p "$WORK/s5/plugins"
jar_plugin "$WORK/s5/plugins/weaver-girl-plugin-needs-rogue-1.0.0.jar" "$WORK/s5/classes" "x.P" \
  "plugin.name=needs-rogue\nplugin.version=$VERSION\n"
run_with_agent "$WORK/s5/plugins" "$WORK/app-classes" app.App "$WORK/s5.log"
grep -q "missing dependency rogue.Dep" "$WORK/s5.log" || fail "scenario 5: the message did not name the class"
grep -q "lib/ directory" "$WORK/s5.log" || fail "scenario 5: the message did not name the fix"

# ---------------------------------------------------------------------------
echo "== 6. an explicit plugins= directory loads each plugin once =="
mkdir -p "$WORK/s6/plugins"
cp "$WORK/s1/plugins/weaver-girl-plugin-clash-a-1.0.0.jar" "$WORK/s6/plugins/"
cp "$WORK/s1/plugins/weaver-girl-plugin-clash-b-1.0.0.jar" "$WORK/s6/plugins/"
run_with_agent "$WORK/s6/plugins" "$WORK/app-classes" app.App "$WORK/s6.log"
loads_a=$(grep -c "Loading plugin: clash-a" "$WORK/s6.log")
loads_b=$(grep -c "Loading plugin: clash-b" "$WORK/s6.log")
[ "$loads_a" -eq 1 ] || fail "scenario 6: clash-a loaded $loads_a times (expected 1)"
[ "$loads_b" -eq 1 ] || fail "scenario 6: clash-b loaded $loads_b times (expected 1)"

# ---------------------------------------------------------------------------
echo "== 7. lib/<plugin>/ supplies the dependency the build did not bundle =="
mkdir -p "$WORK/s7/plugins/lib/weaver-girl-plugin-needs-rogue"
cp "$WORK/s5/plugins/weaver-girl-plugin-needs-rogue-1.0.0.jar" "$WORK/s7/plugins/"
( cd "$WORK/s5/rogue-classes" && jar cf "$WORK/s7/plugins/lib/weaver-girl-plugin-needs-rogue/rogue-dep.jar" . )
run_with_agent "$WORK/s7/plugins" "$WORK/app-classes" app.App "$WORK/s7.log"
grep -q "Loaded plugin JAR: weaver-girl-plugin-needs-rogue" "$WORK/s7.log" || fail "scenario 7: plugin jar missing"
grep -q "Plugin needs-rogue loaded successfully" "$WORK/s7.log" \
  || fail "scenario 7: lib/<plugin>/ did not resolve the dependency"
grep -q "rogue.Dep" "$WORK/s7.log" || fail "scenario 7: the plugin could not see the dependency at runtime"

# ---------------------------------------------------------------------------
echo ""
if [ "$FAIL" -ne 0 ]; then
  echo "ISOLATION RANGE FAILED (logs under $WORK)" >&2
  exit 1
fi
echo "isolation GOAT ok: every scenario held (logs under $WORK)"
