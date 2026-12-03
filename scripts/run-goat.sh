#!/usr/bin/env bash
#
# Entry point for the class-loader isolation GOAT (greatest-of-all-tests).
#
# Builds nothing of its own: it runs the cases/ group files against the weaver-girl agent jar taken
# from $WEAVER_GIRL_AGENT (defaults to the sibling ../weaver-girl checkout) and the matching API jar.
#
# Usage:
#   scripts/run-goat.sh                          # sibling ../weaver-girl agent wins
#   WEAVER_GIRL_AGENT=/path/to/agent.jar scripts/run-goat.sh
#   WEAVER_GIRL_API=/path/to/weaver-girl-api.jar scripts/run-goat.sh
#   SKIP_BUILD=0 scripts/run-goat.sh             # rebuild ../weaver-girl agent + api first
#   GOAT_ONLY=loader scripts/run-goat.sh         # one group
#   GOAT_JOBS=4 scripts/run-goat.sh              # group-level parallelism
#
set -euo pipefail

GOAT_DIR=$(cd "$(dirname "$0")/.." && pwd)
VERSION="1.0.0-SNAPSHOT"

export WEAVER_GIRL_AGENT="${WEAVER_GIRL_AGENT:-$GOAT_DIR/../weaver-girl/weaver-girl-agent/target/weaver-girl-agent-${VERSION}.jar}"
export WEAVER_GIRL_API="${WEAVER_GIRL_API:-$GOAT_DIR/../weaver-girl/weaver-girl-api/target/weaver-girl-api-${VERSION}.jar}"

if [ "${SKIP_BUILD:-1}" != "1" ]; then
  REPO=$(cd "$GOAT_DIR/../weaver-girl" && pwd)
  echo "== Building agent + api in $REPO =="
  ( cd "$REPO" && ./mvnw -B -o -q install -DskipTests \
      -Djacoco.skip=true -Dcheckstyle.skip=true -Dspotbugs.skip=true -Dmaven.javadoc.skip=true \
      -pl weaver-girl-agent,weaver-girl-api -am )
fi

exec python3 "$GOAT_DIR/scripts/goat.py"
