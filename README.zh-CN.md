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

依赖 bash、JDK（agent 产出 Java 8 字节码，可运行于 8+）以及 `jar`/`javac`。日志落在
`target/goat/`。

## 场景

套件共 **284 个用例**，分 23 个组。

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

所有用例都跑在 `scripts/goat.py` 上（`F`/`C`/`J`/`X` 指令说明见其文件头），新增用例只需往
`.goat` 组里补一段 block。依赖 agent 构建结果（版本、字节码级别）的期望值在运行时计算；父优先包集
则按字面断言，因为它*本身就是*被测策略。

只跑某一组用 `GOAT_ONLY=loader`；并行跑多组用 `GOAT_JOBS=N`。

## 相关文档

- weaver-girl 加载器模型与「Stress range」一节（由 weaver-girl 自行命名）：`docs/classloader-architecture.md`
- 插件契约：weaver-girl 仓库的 `docs/plugin-developer-guide.md`

## 许可

[MIT](LICENSE)
