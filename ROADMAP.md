# Range roadmap: what the isolation GOAT should test next

This document is the coverage audit of the range as it stands, and the order in which to close the
gaps. It exists so "what is next" has an answer in the repository rather than in someone's head, and
so a future change that silently drops a capability is visible here.

The audit was run by searching every `cases/*.goat` for the API name each capability is reached
through. A capability is covered only when a case drives it on a live JVM under the packaged agent
and asserts what it observed.

## Covered today

| Area | Groups | What it pins |
|---|---|---|
| Loader policy | `loader`, `loader2`, `edge-loader`, `visibility`, `edge-visibility` | delegation order, parent-first set, prefix boundaries, capability markers, `lib/` precedence, sibling invisibility |
| Weaving | `weave`, `weave2`, `edge-weave` | before/after/onException, around and proceed, skip/suppress, priority, matchers (exact, pattern, subclass, interface, annotation), recursion, overloads, nested classes, throwing interceptors |
| Dependencies and exports | `deps`, `deps2`, `edge-deps` | `depends` vs `requires`, requirement chains, package vs class exports, two exporters, `lib/` resolution |
| Contract checks | `compat`, `compat2`, `edge-compat` | agent/api/minimum version boundaries, SHA-256 gate, duplicate versions |
| Failure containment | `failure`, `failure2`, `edge-failure` | a throwing hook at each lifecycle point with a surviving sibling, corrupt providers and jars |
| Resources | `resource`, `resource2`, `edge-resource` | child-first resources, `getResources`, unusual paths |
| Concurrency | `concurrency`, `concurrency2`, `edge-concurrency` | one interceptor under contention, two plugins, background threads |
| Taint engine | `taint-*`, `scale-*` | 113,654 flows: every propagation entry, source kind, sink, scope and hand-off, and the attacker payload shapes products see |
| Plugin API | `cap-plugin-api`, `cap-services` | typed config, event-transformer governance, call-site tracking, custom transformer, services, listeners, exporters |
| Packaging | `cap-packaging` | every shipped jar: no `module-info.class`, has SPI, does not bundle the API, carries its marker |
| Lifecycle | `cap-lifecycle` | hot add (known defect pinned), removal unloads and drops interceptors, disabled requirement suspends dependents |
| Real frameworks | `fw-*` (26) | taint flows inside Spring, Tomcat, Jetty, Hibernate, MyBatis, Netty, Dubbo, Redis clients, JSON libraries and more |

## Gaps, in priority order

### P1 — plugin capabilities (now covered by `cap-*` groups)

The table below was the audit; the groups named in the last column now drive each entry on a live
agent, so a regression is caught. The remaining P2/P3 items follow.

These are all public API on `PluginContext` / `AbstractPlugin` that no case drives. A product built
on the base uses them, so a regression in any of them is currently invisible to the range.

| Capability | Why it matters | How to test |
|---|---|---|
| `registerService` + `PluginServices.get` | the only plugin-to-plugin contract that does not go through `depends()`; services must be withdrawn on unload | producer plugin registers a `Clock` implementation, consumer reads it; unload the producer and assert the consumer no longer sees it |
| `registerEventListener` | observability extensions are withdrawn when a plugin goes inactive/unloaded | listener counts `iast-finding` events, then the plugin is disabled; assert no further delivery |
| `registerDataExporter` | the reporting path for a product's own findings | exporter collects events, `ExporterRegistry.exportEvent` reaches it once |
| `registerEventTransformer` | governance: a transformer can redact or drop an event before any listener sees it | transformer drops events whose source label starts with `custom:`, assert listener sees nothing and history is empty |
| `registerHealthCheck` | `/ready` and the health endpoint depend on it | a health check that reports DOWN flips the readiness response |
| `registerMetricSource` / `registerMetricProcessor` | product metrics reach `/metrics` | a source contributes one metric, the processor rewrites its name |
| `registerSpanSink` / `registerSpanProcessor` | tracing export | a sink receives the span a woven method opens |
| `registerResourceAttributes` / `registerTagEnricher` | span and finding enrichment | the attribute/enricher value appears on the exported span |
| `registerAlertChannel` / `registerAlertRule` | alerting | a rule fires a channel when a finding crosses a threshold |
| `registerSamplingStrategy` | sampling policy is a product decision | a strategy that samples 0 drops every finding |
| `getConfigBoolean/Int/Long/Enum` | typed config is what a real plugin reads; only `getConfig` is exercised | one case per type, asserting the typed value and the default |
| `getAllConfig` | the merged config a plugin can inspect | assert a `plugins.<name>.<key>` entry appears |
| `classPresent` | the documented gate before instrumenting a library | present and absent class names return true/false |

### P2 — join points and weaving escapes

| Capability | Status found while auditing | Next step |
|---|---|---|
| `interceptCatch` | a case was written and it did **not** fire under the packaged agent — the catch advice is bound to a synthetic accessor's name and a plain `try/catch` in application code names no field | pin that boundary as a documented known reach, and add a case that drives the advice through the shape it does match |
| `interceptField` | same finding as `interceptCatch`: the field advice matches by field-name substring in synthetic accessor names, which modern javac no longer emits for a private field read from a nested class | pin the boundary and add a case for the shape it does match |
| `isTypeInitializer` | no case yet; a static initializer hook is a distinct advice target | a plugin targeting `<clinit>` fires once on first touch |
| `isConstructor` | covered indirectly through the string/array constructor advice; not a plugin-authored constructor pointcut | a plugin-authored constructor pointcut fires once |
| `trackCallSite` | a probe fired (`getCallerClass()` returned `app.App`); no case ships | a case asserting caller class and method |
| `registerTransformer` | a probe registered and closed a transformer, `getInstrumentation()` non-null; no case ships | a case whose transformer rewrites one method and asserts the rewrite is observed |
| `IntroductionRegistry` (introduce an interface) | no case; `installIntroductionChain` is a separate, un-resettable transformer | a plugin introduces an interface onto a class loaded after install, and its method answers |

### P3 — deployment and lifecycle modes

| Capability | Why it matters |
|---|---|
| Live plugin add | `PluginDirectoryWatcher` loads a jar dropped after startup; a case should assert the new plugin's interceptor fires on the next call |
| Remove / replace a jar | `unloadMissingJars` unloads a plugin whose jar disappears, and a replacement takes over; assert `destroy()` ran and the old interceptor stopped |
| Requirement re-check on unload | a plugin that `requires()` an unloaded one is unloaded too; assert the chain drops |
| Disable / enable | a disabled plugin's interceptors are removed but the instance kept; a plugin requiring a disabled one is **suspended**, not unloaded, and enabling the requirement brings it back |
| `plugins=<dir>` shared-loader mode | the alternate deployment where plugins share the agent loader; the range only exercises the per-jar default |
| Scanned-once jar | a jar unchanged between scans is not loaded twice; a jar changed in content at the same path is reloaded |

### P4 — packaging invariants

| Invariant | Why it matters |
|---|---|
| No `module-info.class` in a capability jar | a multi-release descriptor makes the jar root's classes fall outside its module; a module-path launch then throws. Add a case that loads every shipped capability jar and asserts the descriptor is absent |
| Every plugin jar's shade excludes the API and annotations | a jar that bundles `api.*` is refused by `PluginVerifier`; the range has one such case, but not one per shipped jar |
| ByteBuddy stays on `AgentClassLoader` | `/stats` reports `byteBuddyClassLoader`; a case should read it once a diagnostics port is configured |

### P5 — observability endpoints

The `/health`, `/ready`, `/stats`, `/metrics` endpoints are served by the `diagnostics` capability
when `diagnosticsPort` is set. No case configures it. A case should start a plugin, configure a
port, and assert the endpoint reports the active plugin and transformation counters — this is the
same net the upstream cross-JDK smoke uses, restated here so the range owns it too.

## Implemented since the audit

The audit's P1, the covered part of P2, P3's requirement chain, P4 and P5 are now real cases:

| Group | Cases | Closes |
|---|---|---|
| `cap-services` | 3 | `registerService`/`PluginServices`, listeners, exporters |
| `cap-plugin-api` | 4 | typed config, event governance, call-site tracking, custom transformer |
| `cap-observability` | 7 | health checks, metric sources, tag enrichers, resource attributes, span sinks/processors, alert rules and channels, sampling strategies |
| `cap-config` | 4 | `classPresent`, typed defaults, namespaced property precedence, `getConfigEnum` |
| `cap-joins` | 3 | constructor pointcut, call-site tracking, introduction registrar |
| `cap-endpoints` | 4 | `/health`, `/ready`, `/stats`, and no endpoint without a port |
| `cap-requirements` | 4 | requires chain, depends tolerance, allowlist, disabled jar not opened |
| `cap-packaging` | 4 | every jar: no `module-info`, has SPI, no bundled API, has its marker |
| `cap-lifecycle` | 3 | hot add (defect pinned), removal unloads, disabled requirement suspends |

Still open: `interceptField`/`interceptCatch` on their matching shape, `isTypeInitializer`, the
`plugins=<dir>` shared-loader mode, and disable/enable round-tripping a suspended plugin.

## Findings the new cases produced

| Finding | Case that pins it | Status |
|---|---|---|
| A jar dropped after startup is loaded by `PluginDirectoryWatcher`, but the new interceptor does **not** reach a class that was already loaded: `app.Target` is never retransformed (`0 classes retransformed` in the reload log), so `LATE fired` never appears. The reload path's `planWouldGrow` treats a first-time definition as "no new bytecode needed", which is wrong when the class was woven before that definition existed. | `cap-lifecycle/jar-added-at-runtime-fires` (`@expect absent LATE fired`, flips to `contains` when fixed) | **Known defect**, recorded so a fix is visible and a silent regression is not |
| `interceptField` and `interceptCatch` do not fire on plain application code under the packaged agent: their advice is bound to a synthetic accessor whose name carries the field, and javac no longer emits one for a private field read from a nested class (nestmates on 11+). A case written for the obvious shape does not fire. | `ROADMAP` P2 | **Boundary**, needs a case that drives the shape the advice does match |
| `disabledPlugins` matches a jar's capability marker, not its plugin name; a jar without a marker is always selected. Pinned by the `cap-plugin-api` typed-config and the `edge-loader` capability cases. | `edge-loader` | Covered |

## Driver infrastructure added for the lifecycle cases

`scripts/goat.py` gained a `B <shell>` directive: like `E`, but detached (`start_new_session`) so it
outlives the step. Without it a case cannot change the plugin directory while `X` holds the JVM, and
the hot-add and hot-remove behaviours cannot be expressed at all — the shell that would drop or
delete the jar is killed when the `E` step returns.

## How to add these

Every gap above is one `.goat` block. Prefer the point-based form (`@case` + a few `F`/`C`/`J`/`X`
lines) for a single behaviour, and the batch form (`scripts/gen-taint-cases.py`'s runner) only for a
parameterised matrix. After adding a group, run `scripts/check-taint-cases.py` and extend its
required list so the new capability cannot silently disappear.
