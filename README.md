# weaver-girl-isolation-goat

**English** | [简体中文](README.zh-CN.md)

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

Requires bash, a JDK (the agent targets Java 8 bytecode and runs on 8+), and `jar`/`javac`, plus the
framework jars the `fw-*` groups compile against. Those come from the local Maven repository
(`~/.m2/repository`, override with `GOAT_M2`); the agent build primes it, and a framework whose jar is
missing is skipped by the generator rather than failing the run. Logs land under `target/goat/`.

## Scenarios

**607 cases** in 69 groups. The isolation suite is **284 cases** across 23 groups; the taint suite is
**38 batches** of bare-string flows; the framework suite is **234 batches** inside 26 real frameworks; the
scale suite is **15 loop cases**; and the capability suite is **36 cases** over the base's public plugin
API, packaging and lifecycle contracts — together **113,654 independent flows**. The taint, framework,
scale and capability groups make up 46 of the groups. See `ROADMAP.md` for what is still uncovered and the
findings new cases produced.

The cases live in `cases/*.goat`, one file per group. Each case is one JVM launch of the application
under the agent with a set of colliding products; a broken loader policy fails at least one `@expect`.
The full list is the file contents; this table is the shape of each group.

| Group | Cases | What it proves |
|---|---|---|
| `loader` + `loader2` | 29 | The delegation order of each plugin-jar kind, same-name/same-version conflicts, duplicated SPI, many plugins in one jar, sibling plugins invisible |
| `visibility` | 3 | Parent-first package set, prefix boundaries (apiX vs api), a sealed package prefix still definable by the plugin itself, agent-private classes reachable only via the bridge |
| `weave` + `weave2` | 21 | before/after/onException, several plugins on one method fired by priority, same-name definitions, a vendored library copy and the app's own copy each woven |
| `deps` + `deps2` | 19 | exports granted to the dependent, a single exported class not leaking its package, depends tolerating absence, a missing requires rejected, a requires chain collapsing, `lib/` private vs shared resolution |
| `compat` (+`compat2`) | 23 | min agent version / api version rejected, SHA-256 verified, an invalid version only warns, a same-name lower version outranked by a higher one |
| `failure` (+`failure2`) | 15 | provider not found, a throwing init not dragging siblings down, registerInterceptors throwing, static init failing, a missing SPI rejected |
| `resource` + `resource2` | 12 | a plugin's own resources child-first, getResources enumerating its own paths |
| `concurrency` + `concurrency2` | 6 | one interceptor hit concurrently from many threads (all 800/200 calls recorded) |
| `edge-visibility` | 26 | every parent-first prefix, the child-first promise inside a plugin, resource lookup, a plugin-driven ServiceLoader |
| `edge-loader` | 21 | the capability marker and allowlist/denylist, a name derived from the file name, the private `lib/` directory of a jar, a jar carrying the agent's own classes |
| `edge-weave` | 31 | every matcher entry point, advice composition, skip/proceed/suppress, priority order, one interceptor throwing per call, recursion and nested targets |
| `edge-deps` | 16 | depends vs requires, a requirement chain collapsing, package vs class exports, two exporters of one package, `lib/` precedence |
| `edge-compat` | 31 | every boundary of the version comparison, the checksum gate, versions that only warn, equal/older/newer duplicate handling |
| `edge-failure` | 15 | a failure at each lifecycle point with a sibling that survives, corrupt providers and jars, a throwing interceptor |
| `edge-resource` | 11 | own-first and parent-fallback resources, directory entries, leading slashes, properties files |
| `edge-concurrency` | 5 | one interceptor under 1/4/16 threads, two plugins on one method, a background thread during init |
| `taint-smoke` | 1 | the batch runner against the real agent: four core flows and a command sink |
| `taint-shapes` | 16 | every JDK string transform and StringBuilder mutation, over 16 source labels and 6 value shapes, asserting the mark kept and where it sits |
| `taint-sinks` | 2 | command execution, SQL and the generic sink, over every source kind, plus collections, tagged objects, and clean arguments that must stay silent |
| `taint-scope` | 4 | nested scopes, snapshots crossing threads, wrapped tasks, and sanitisers clearing one value, one source or a whole group |
| `taint-chains` | 4 | two- and three-operation chains where the mark must survive every hop |
| `taint-multi` | 3 | several sources in one value, one finding per source at a sink, same-source folding and the 64-range cap |
| `taint-handoff` | 1 | cross-thread carries through the JDK executors the agent hooks, plus the two manual carries a product uses for its own boundaries |
| `taint-api` | 7 | every public propagation entry called directly, plus scope identity, `Taint.propagate`, `Taint.sink` and `sources()` |
| `fw-spring-mvc` | 9 | taint flows whose values pass through Spring MVC shapes: path variables, query strings, view names, redirects, form actions and REST paths |
| `fw-spring-jdbc` | 9 | prepared/formatted/batch/callable/named-parameter SQL text through the JDBC plugin |
| `fw-tomcat` | 9 | request lines, headers, session ids, path info, query strings and error pages |
| `fw-httpclient` | 9 | URIs and bodies on HttpClient request objects, plus headers, form params, proxy and cookies |
| `fw-mybatis` | 9 | MyBatis-shaped statements, dynamic SQL, cache keys, result maps and type handlers |
| `fw-hikari` | 9 | JDBC URLs, connection properties, pool names, validation queries and leases |
| `fw-mysql-jdbc` | 9 | MySQL Connector/J URLs, statements, parameters, rewrites and batch inserts |
| `fw-postgres-jdbc` | 9 | PostgreSQL JDBC URLs, statements, parameters, COPY and error paths |
| `fw-netty` | 9 | payloads, chunks, channel attributes, idle events, HTTP and text frames through Netty buffers |
| `fw-fastjson` | 9 | JSON values, keys, arrays, paths, serialisation and deserialisation |
| `fw-spring-boot` | 9 | relaxed config keys, launch commands, actuator endpoints, banners and profiles |
| `fw-lettuce` | 9 | Redis commands, keys, URIs, pub/sub channels, scripts and values through Lettuce |
| `fw-dubbo` | 9 | service interfaces, method names, parameters, groups, versions and attachments |
| `fw-caffeine` | 9 | cache keys and values, loader input, stats, refresh and invalidation paths |
| `fw-quartz` | 9 | job keys, cron expressions, job data, triggers, listeners and instance ids |
| `fw-rxjava` | 9 | Observable/Flowable values through map, filter, error and buffer stages |
| `fw-jackson` | 9 | JSON nodes, field values, document text, JSON paths, errors and tree views |
| `fw-jetty` | 9 | request URIs, headers, query strings, sessions, forms and error pages through Jetty |
| `fw-hibernate` | 9 | HQL, SQL, parameters, criteria, ids and cache keys |
| `fw-poi` | 9 | spreadsheet cells, sheets, formulas, comments, headers and hyperlinks |
| `fw-fastjson2` | 9 | JSON values, keys, arrays, paths, serialisation and deserialisation |
| `fw-okhttp` | 9 | request URLs, queries, headers, bodies, cookies and tags |
| `fw-jedis` | 9 | Redis commands, keys, fields, channels, scripts and values |
| `fw-reactor` | 9 | Mono/Flux values through map, filter, error and buffer stages |
| `fw-webflux` | 9 | WebFlux paths, queries, headers, form data, cookies and bodies |
| `fw-opentelemetry` | 9 | span attributes, names, baggage, events, resources and links |
| `scale-core` | 5 | 34,560 flows across servlet, Spring, Tomcat, HttpClient, JDBC, MyBatis, Fastjson and Netty entry scenes, as parameterised loops over source × scene × transform × sink |
| `scale-frames` | 5 | 34,560 flows through protocol and framework frames: Tomcat sessions, Spring redirects, Jetty sessions, OkHttp cookies, WebFlux forms, Dubbo attachments, Lettuce and Jedis commands, Quartz crons, Hibernate HQL, POI cells, OpenTelemetry baggage |
| `scale-sinks` | 5 | 34,560 flows of real attacker payload shapes (SQL tail, comment, XSS, subshell, traversal, LDAP, XXE, JSON breakout, header injection, EL, log forging, open redirect) to every sink kind |
| `cap-services` | 3 | services published through the context and read by a dependent plugin, event listeners, and data exporters |
| `cap-plugin-api` | 4 | typed configuration (`getConfigBoolean/Int/Long/Enum`, `getAllConfig`), event-transformer governance, call-site tracking, and the custom-transformer escape |
| `cap-packaging` | 4 | every shipped capability jar: no `module-info.class`, has an SPI declaration, does not bundle the API, carries its capability marker |
| `cap-lifecycle` | 3 | a jar added at runtime is loaded (known defect recorded), a removed jar unloads its plugin and drops its interceptors, a disabled requirement suspends its dependents |
| `cap-observability` | 7 | health checks, metric sources, tag enrichers, resource attributes, span sinks and processors, alert rules and channels, sampling strategies reach the engine's registries |
| `cap-config` | 4 | `classPresent`, typed config with defaults, the namespaced system-property precedence, and `getConfigEnum` membership |
| `cap-joins` | 3 | a plugin-authored constructor pointcut, call-site tracking, and the introduction registrar (register and unregister) |
| `cap-endpoints` | 4 | `/health`, `/ready` (ready only once an interceptor is registered), `/stats` counters, and no endpoint when no port is configured |
| `cap-requirements` | 4 | a requires chain drops from the missing end, depends tolerates absence, the enabled allowlist, and a disabled capability's jar not being opened |

Every case is driven by `scripts/goat.py` (`F`/`C`/`J`/`X`/`B` directives described at its top; `B`
runs a detached command so a case can add or remove a plugin jar while the JVM runs, and `X sysprops=`
passes `-D` properties), so adding a case means adding a file block to a `.goat` group. Expected outcomes that depend on the
agent build (its version, its bytecode level) are computed at run time; the parent-first package set
is asserted literally because it *is* the policy under test.

The taint and framework groups are the exception to one-launch-per-case: the loader is the same on every launch,
only the data flow varies, so each `taint-*` case runs one JVM and many independent flows inside it,
printing `PASS`/`FAIL` per flow and asserting `FAILED=0` plus a hash of the PASS set. `scripts/gen-taint-cases.py`
builds those from a flow pool, and `scripts/check-taint-cases.py` (run in CI) fails if the generated
suite stops naming any public propagation entry, source kind or sink kind.

Run one group with `GOAT_ONLY=loader`; run groups in parallel with `GOAT_JOBS=N`.

## Related

- weaver-girl loader model and the "Stress range" section (named by weaver-girl itself): `docs/classloader-architecture.md`
- the plugin contract: `docs/plugin-developer-guide.md` in weaver-girl
- this repository's own coverage audit and roadmap: [`ROADMAP.md`](ROADMAP.md)

## License

[MIT](LICENSE)
