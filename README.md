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

The cases live in `cases/*.goat`, one file per group. Each case is one JVM launch of the application
under the agent with a set of colliding products; a broken loader policy fails at least one `@expect`.
The full list is the file contents; this table is the shape of each group.

| Group | Cases | What it proves |
|---|---|---|
| `loader` + `loader2` | 29 | 每类插件 jar 的委派顺序、同名/同版本冲突、重复 SPI、多插件单 jar、兄弟插件不可见 |
| `visibility` | 3 | 父优先包集、前缀边界（apiX vs api）、封包前缀可被插件自身定义、agent 私有类只经桥接可见 |
| `weave` + `weave2` | 21 | before/after/onException、多插件同一方法按 priority 触发、同名定义、vendored 库副本与 app 自有副本各自织入 |
| `deps` + `deps2` | 19 | exports 授予依赖方、仅导单类不外泄同包、depends 容忍缺失、requires 缺失即拒、requires 链塌陷、lib/ 私有与共享解析 |
| `compat` (+`compat2`) | 23 | min agent version / api version 拒绝、SHA-256 校验、非法版本仅告警、同名低版本被更高版本顶掉 |
| `failure` (+`failure2`) | 15 | provider 找不到、init 抛异常不拖垮兄弟、registerInterceptors 抛异常、静态初始化失败、缺 SPI 被拒 |
| `resource` + `resource2` | 12 | 插件自有资源 child-first、getResources 枚举自身路径 |
| `concurrency` + `concurrency2` | 6 | 单拦截器被多线程并发命中（800/200 次全部记到） |

Every case is driven by `scripts/goat.py` (`F`/`C`/`J`/`X` directives described at its top), so
adding a case means adding a file block to a `.goat` group. Expected outcomes that depend on the
agent build (its version, its bytecode level) are computed at run time; the parent-first package set
is asserted literally because it *is* the policy under test.

Run one group with `GOAT_ONLY=loader`; run groups in parallel with `GOAT_JOBS=N`.

## Related

- weaver-girl loader model and the "Stress range" section (named by weaver-girl itself): `docs/classloader-architecture.md`
- the plugin contract: `docs/plugin-developer-guide.md` in weaver-girl
