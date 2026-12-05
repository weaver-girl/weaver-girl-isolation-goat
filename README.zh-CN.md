# weaver-girl-isolation-goat

[English](README.md) | **简体中文**

面向 [weaver-girl](https://github.com/weaver-girl/weaver-girl) 的对抗式类加载器 **GOAT**
（greatest-of-all-tests，最强测试集）。

命名借自 Test262 的 *goat* 概念：用一份极具特征、刻意刁难的输入去跑测试，结果一眼就能判读——
引擎策略正确，这份输入就被按预期处理；策略错误，整轮运行会肉眼可见地崩掉。这里的每个场景都是
一个故意制造冲突的真实产品，坏掉的加载器策略不可能通过；跑绿即为隔离契约确实成立。

weaver-girl 是面向 APM/IAST 产品的 Hook 底座：以 `-javaagent` 形式挂载进应用，每个产品都是
自带 `PluginClassLoader` 隔离的插件 jar。单元测试只能证明*单个*插件看得到正确的类；它覆盖不到
的，恰恰是 Hook 底座真实存在的风险：同一 JVM 上多个产品，其类名与依赖库 FQN 互相冲突——这正
是产品把自身插件与依赖一起 repackage 时，Maven 构建产出的那种「同一 FQN 出现两次」。

本仓库负责构造真实的冲突产品，在打包好的 agent 下运行，并在活的 JVM 上断言隔离契约。任何加载器
策略回退都会让对应场景判定失败。

## 运行

```bash
# 使用 ../weaver-girl 已构建的 agent + api jar
scripts/run-goat.sh

# 使用分发版 release jar
WEAVER_GIRL_AGENT=/path/to/weaver-girl-agent-1.0.0.jar \
WEAVER_GIRL_API=/path/to/weaver-girl-api-1.0.0.jar scripts/run-goat.sh

# 先重新构建 ../weaver-girl
SKIP_BUILD=0 scripts/run-goat.sh
```

依赖 bash、JDK（agent 产出 Java 8 字节码，可运行于 8+）以及 `jar`/`javac`，还需要 `fw-*` 组编译所依据的
框架 jar。这些取自本地 Maven 仓库（`~/.m2/repository`，用 `GOAT_M2` 覆盖）；构建 agent 会顺带填充，
缺失某个框架 jar 时生成器会跳过它，而不是让整轮失败。日志落在 `target/goat/`。

## 场景

共 **607 个用例**、69 个组。隔离套件 **284 个用例**分 23 个组；污点套件 **38 个纯字符串批次**；框架套件 **234 个批次**
在 26 个真实框架内运行；规模套件 **15 个循环用例**；能力套件 **36 个用例**覆盖底座的公开插件 API、
打包与生命周期契约——合计 **113654 条独立数据流**。其中污点、框架、规模、能力四类占 46 个组。
尚未覆盖的部分和新暴露的发现见 `ROADMAP.md`。

用例存放在 `cases/*.goat`，一个文件即一组。每个用例都是「在 agent 下启动一次应用 + 一组冲突产品」
的 JVM 进程；加载器策略一旦破坏，至少会打破一条 `@expect`。完整用例列表以文件内容为准，下表只
说明各组的结构形状。

| 组 | 用例数 | 验证点 |
|---|---|---|
| `loader` + `loader2` | 29 | 每类插件 jar 的委派顺序、同名/同版本冲突、重复 SPI、多插件单 jar、兄弟插件不可见 |
| `visibility` | 3 | 父优先包集、前缀边界（apiX vs api）、封包前缀可被插件自身定义、agent 私有类只经桥接可见 |
| `weave` + `weave2` | 21 | before/after/onException、多插件同一方法按 priority 触发、同名定义、vendored 库副本与 app 自有副本各自织入 |
| `deps` + `deps2` | 19 | exports 授予依赖方、仅导单类不外泄同包、depends 容忍缺失、requires 缺失即拒、requires 链塌陷、lib/ 私有与共享解析 |
| `compat` (+`compat2`) | 23 | min agent version / api version 拒绝、SHA-256 校验、非法版本仅告警、同名低版本被更高版本顶掉 |
| `failure` (+`failure2`) | 15 | provider 找不到、init 抛异常不拖垮兄弟、registerInterceptors 抛异常、静态初始化失败、缺 SPI 被拒 |
| `resource` + `resource2` | 12 | 插件自有资源 child-first、getResources 枚举自身路径 |
| `concurrency` + `concurrency2` | 6 | 单拦截器被多线程并发命中（800/200 次全部记到） |
| `edge-visibility` | 26 | 每一个父优先前缀、插件内部的 child-first 承诺、资源查找、插件自驱动的 ServiceLoader |
| `edge-loader` | 21 | 能力标记与 allowlist/denylist、由文件名推导的能力名、jar 的私有 `lib/` 目录、夹带 agent 自身类的 jar |
| `edge-weave` | 31 | 每一个 matcher 入口、通知组合、skip/proceed/suppress、优先级顺序、单次调用抛异常的拦截器、递归与嵌套类目标 |
| `edge-deps` | 16 | depends 与 requires 的区别、requires 链塌陷、包导出与单类导出、同一包的两个导出方、`lib/` 优先级 |
| `edge-compat` | 31 | 版本比较的每一个边界、校验和门禁、只告警的版本、同版本/旧版本/新版本重复的处理 |
| `edge-failure` | 15 | 生命周期每个点的失败与仍存活的兄弟插件、损坏的 provider 与 jar、抛异常的拦截器 |
| `edge-resource` | 11 | 自有优先与父回退的资源、目录条目、前导斜杠、properties 文件 |
| `edge-concurrency` | 5 | 单拦截器在 1/4/16 线程下、同一方法两个插件、init 期间的后台线程 |
| `taint-smoke` | 1 | 批次 runner 在真实 agent 上的自检：4 条核心流 + 一个命令 sink |
| `taint-shapes` | 16 | 每一个 JDK 字符串变换与 StringBuilder 变更、16 种 source 标签、6 种值形态，断言标记保留及其位置 |
| `taint-sinks` | 2 | 命令执行、SQL、通用 sink，覆盖所有 source 类型，外加集合与带标记对象、干净参数不出告警 |
| `taint-scope` | 4 | 嵌套 scope、跨线程快照、包装任务、单值/单来源/整组净化 |
| `taint-chains` | 4 | 两次与三次操作串联，标记必须经得起每一跳 |
| `taint-multi` | 3 | 一个值里的多个来源各自保留标签、sink 按来源逐个上报、同源重复折叠与 64 区间上限 |
| `taint-handoff` | 1 | 经 agent 挂钩的 JDK 执行器跨线程传递，以及产品自用边界的两种手动携带 |
| `taint-api` | 7 | 直接调用每一个公开传播入口，以及 scope 标识、`Taint.propagate`、`Taint.sink`、`sources()` |
| `fw-spring-mvc` | 9 | 值经过 Spring MVC 形态的污点流：路径变量、查询串、视图名、重定向、表单 action、REST 路径 |
| `fw-spring-jdbc` | 9 | prepared/formatted/batch/callable/命名参数 SQL 文本，走 JDBC 插件 |
| `fw-tomcat` | 9 | 请求行、头、会话 id、path info、查询串、错误页 |
| `fw-httpclient` | 9 | HttpClient 请求对象的 URI 与 body，外加头、表单参数、代理与 cookie |
| `fw-mybatis` | 9 | MyBatis 形态的语句、动态 SQL、缓存键、结果映射、类型处理器 |
| `fw-hikari` | 9 | JDBC URL、连接属性、池名、校验语句、租约 |
| `fw-mysql-jdbc` | 9 | MySQL Connector/J 的 URL、语句、参数、改写与批量插入 |
| `fw-postgres-jdbc` | 9 | PostgreSQL JDBC 的 URL、语句、参数、COPY 与错误路径 |
| `fw-netty` | 9 | 经 Netty 缓冲区的 payload、chunk、channel 属性、idle 事件、HTTP 与文本帧 |
| `fw-fastjson` | 9 | JSON 值、键、数组、路径、序列化与反序列化 |
| `fw-spring-boot` | 9 | relaxed 配置键、启动命令、actuator 端点、banner、profile |
| `fw-lettuce` | 9 | 经 Lettuce 的 Redis 命令、键、URI、pub/sub 频道、脚本与值 |
| `fw-dubbo` | 9 | 服务接口、方法名、参数、分组、版本与 attachment |
| `fw-caffeine` | 9 | 缓存键与值、loader 入参、统计、刷新与失效路径 |
| `fw-quartz` | 9 | job key、cron 表达式、job data、trigger、listener 与实例 id |
| `fw-rxjava` | 9 | 经 map、filter、error、buffer 各阶段的 Observable/Flowable 值 |
| `fw-jackson` | 9 | JSON 节点、字段值、文档文本、JSON 路径、错误与树视图 |
| `fw-jetty` | 9 | 经 Jetty 的请求 URI、头、查询串、会话、表单与错误页 |
| `fw-hibernate` | 9 | HQL、SQL、参数、criteria、id 与缓存键 |
| `fw-poi` | 9 | 电子表格单元格、sheet、公式、批注、页眉与超链接 |
| `fw-fastjson2` | 9 | JSON 值、键、数组、路径、序列化与反序列化 |
| `fw-okhttp` | 9 | 请求 URL、查询、头、body、cookie 与 tag |
| `fw-jedis` | 9 | Redis 命令、键、字段、频道、脚本与值 |
| `fw-reactor` | 9 | 经 map、filter、error、buffer 各阶段的 Mono/Flux 值 |
| `fw-webflux` | 9 | WebFlux 路径、查询、头、表单数据、cookie 与 body |
| `fw-opentelemetry` | 9 | span 属性、名称、baggage、事件、resource 与 link |
| `scale-core` | 5 | 34560 条 flow：servlet、Spring、Tomcat、HttpClient、JDBC、MyBatis、Fastjson、Netty 入口场景，按 source × scene × transform × sink 参数化循环 |
| `scale-frames` | 5 | 34560 条 flow：Tomcat 会话、Spring 重定向、Jetty 会话、OkHttp cookie、WebFlux 表单、Dubbo attachment、Lettuce 与 Jedis 命令、Quartz cron、Hibernate HQL、POI 单元格、OpenTelemetry baggage |
| `scale-sinks` | 5 | 34560 条 flow：真实攻击 payload 形态（SQL 尾注、注释、XSS、子 shell、目录穿越、LDAP、XXE、JSON 突破、头注入、EL、日志伪造、开放重定向）打到每一种 sink |
| `cap-services` | 3 | 经 context 发布的服务被依赖方读取、事件监听、数据导出 |
| `cap-plugin-api` | 4 | 类型化配置（`getConfigBoolean/Int/Long/Enum`、`getAllConfig`）、事件变换治理、call-site 追踪、自定义 transformer 逃逸口 |
| `cap-packaging` | 4 | 每一个随包分发的 capability jar：无 `module-info.class`、有 SPI 声明、不夹带 API、带能力标记 |
| `cap-lifecycle` | 3 | 运行中新增的 jar 被加载（记录已知缺陷）、删除 jar 卸载插件并移除拦截器、被禁用的依赖方进入挂起 |
| `cap-observability` | 7 | 健康检查、指标源、标签增强、资源属性、span sink/processor、告警规则与通道、采样策略都能到达引擎注册表 |
| `cap-config` | 4 | `classPresent`、带默认值的类型化配置、命名空间系统属性优先级、`getConfigEnum` 的成员校验 |
| `cap-joins` | 3 | 插件自建构造器 pointcut、call-site 追踪、introduction 注册器（注册与注销） |
| `cap-endpoints` | 4 | `/health`、`/ready`（仅在注册拦截器后 ready）、`/stats` 计数、未配端口则无端点 |
| `cap-requirements` | 4 | requires 链从缺失端塌陷、depends 容忍缺失、enabled allowlist、被禁用的能力 jar 完全不被打开 |

所有用例都跑在 `scripts/goat.py` 上（`F`/`C`/`J`/`X`/`B` 指令说明见其文件头；`B` 运行一条分离命令，
使用例能在 JVM 运行期间增删插件 jar，`X sysprops=` 负责传 `-D` 属性），新增用例只需往
`.goat` 组里补一段 block。依赖 agent 构建结果（版本、字节码级别）的期望值在运行时计算；父优先包集
则按字面断言，因为它*本身就是*被测策略。

污点组与框架组是「每个用例一次 JVM 启动」的例外：加载器在每次启动时都相同，变化的只是数据流，因此
每个 `taint-*` 用例在一个 JVM 内跑许多条相互独立的数据流，逐条打印 `PASS`/`FAIL`，并断言
`FAILED=0` 加上 PASS 集合的哈希。`scripts/gen-taint-cases.py` 从 flow 池生成这些用例；
`scripts/check-taint-cases.py`（CI 中运行）一旦发现生成结果不再点名某个公开传播入口、source 类型
或 sink 类型，就判定失败。

只跑某一组用 `GOAT_ONLY=loader`；并行跑多组用 `GOAT_JOBS=N`。

## 相关文档

- weaver-girl 加载器模型与「Stress range」一节（由 weaver-girl 自行命名）：`docs/classloader-architecture.md`
- 插件契约：weaver-girl 仓库的 `docs/plugin-developer-guide.md`
- 本仓库的覆盖盘点与迭代计划：[`ROADMAP.md`](ROADMAP.md)

## 许可

[MIT](LICENSE)
