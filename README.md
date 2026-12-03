# weaver-girl-isolation-goat

An adversarial class-loader **GOAT** (greatest-of-all-tests) for
[weaver-girl](https://github.com/weaver-girl/weaver-girl).

The name borrows Test262's *goat*: a test written against a distinctive, adversarial input so the
result is unmistakable — if the engine's policy is right, the input is handled one way; if it is
wrong, the run visibly breaks. Here each scenario is a deliberately colliding product that a broken
loader policy cannot pass, and a green run is evidence the contract actually held.

weaver-girl is a Hook base for APM/IAST products: an agent is attached (`-javaagent`) into an
application, and each product ships as a plugin jar with its own isolated `PluginClassLoader`. The
unit suite proves a *single* plugin sees the right classes. The risk it cannot cover is the one a
hook base actually has: many products on one JVM whose class names and library FQNs collide — exactly
the "same FQN twice" a Maven build produces when a product repackages its plugin together with its
dependencies.

This repository builds real colliding products and runs them under the packaged agent, asserting the
isolation contract on a live JVM. Each scenario fails the run if the loader policy regresses.

## Run it

```bash
# uses ../weaver-girl's built agent + api jars
scripts/run-goat.sh

# a distributed release jar
WEAVER_GIRL_AGENT=/path/to/weaver-girl-agent-1.0.0.jar \
WEAVER_GIRL_API=/path/to/weaver-girl-api-1.0.0.jar scripts/run-goat.sh

# rebuild ../weaver-girl first
SKIP_BUILD=0 scripts/run-goat.sh
```

Requires bash, a JDK (the agent targets Java 8 bytecode and runs on 8+), and `jar`/`javac`.
Logs land under `target/goat/`.

## Scenarios

| # | Fixture | What it proves |
|---|---|---|
| 1 | two products ship `clash.Marker` with different bodies | each interceptor sees **its own** copy (`plugin-A` vs `plugin-B`), no `ClassCastException` |
| 2 | twenty products vendor `sharedlib.Thing` (v1…v20) | all load; each sees its own version; no product shadows another |
| 3 | a product with a private `twin.Twin` | the app's own `twin.Twin` is used by the app; the vendor's copy resolves to the plugin loader; a non-exporting product does not leak into another |
| 4 | a plugin jar also bundling `weavergirl.core.*` | refused by `PluginVerifier` before any class loads, naming what to remove |
| 5 | a plugin whose third-party dependency is absent | the load failure names the missing class and the fix (`lib/` or bundle/relocate) |
| 6 | the plugin directory named explicitly | each plugin loads **once** (no double `init`) |
| 7 | the dependency supplied via `lib/<plugin>/` | the plugin loads and sees the dependency at runtime |

Fixtures are plain `.java` under `fixtures/handle-source/`; the script compiles and jars them into
`target/goat/`, so nothing generated is committed. The "twenty products" and "core-bundling" cases
synthesize their sources or pull classes from the agent jar at run time.

## Layout

```
fixtures/handle-source/   # the colliding product sources (plain Java, compiled by the script)
scripts/run-goat.sh       # builds, runs, asserts
evidence/                 # checked-in run transcripts (see below)
```

## Evidence

`evidence/` holds a transcript of a passing run (the agent jar's path and each scenario's key log
lines), so a reader can see the contract held without running the GOAT themselves. Regenerate it
after a loader change.

## Related

- weaver-girl loader model and the "Stress range" section (named by weaver-girl itself): `docs/classloader-architecture.md`
- the plugin contract: `docs/plugin-developer-guide.md` in weaver-girl
