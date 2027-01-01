# AutoTest Pro（Python 版）

一个**从 0 到 1 搭建**的接口自动化测试框架。核心目标：让接口用例用 YAML 描述，框架负责解析、变量关联、断言、执行与报告，测试结果全部来自真实 HTTP 调用。

> 说明：这是本人独立设计与实现的个人练习项目，未包装成企业生产平台。

## 技术栈

Python 3 · requests · PyYAML · pytest · 标准库 http.server（内置 Mock API）· ThreadPoolExecutor

## 核心能力

| 能力 | 说明 |
|---|---|
| YAML 用例 DSL | `request` / `assertions` / `extract` / `variables` / `dataSource` 五段式描述 |
| 变量上下文 | `${var}` 占位符替换，支持父子作用域；CSV 行和局部变量仅在当前用例生效，未解析的变量会阻止请求并报错 |
| 参数关联 | 上游用例 `extract` 的 token/orderId 自动注入下游用例 |
| 结构化断言 | status_code / json_path / body_contains / response_time，支持 eq/ne/gt/gte/lt/lte/contains/not_null |
| JSONPath 读取 | 自研轻量读取器，支持 `$.data.token`、`$.data[0].id` |
| 数据驱动 | CSV 按行展开，示例含 3 组虚构登录数据，空表报错 |
| 依赖感知调度 | 有 `${...}` 依赖或 `extract` 的用例走顺序组；无依赖用例才并发，避免上下文串味 |
| 双格式报告 | HTML + JSON，含每条断言的 expected / actual 与真实响应耗时 |
| 内置 Mock API | 标准库实现 login / orders / products / health，动态端口，零外部依赖 |
| 安全细节 | YAML 使用 `safe_load`；日志对 Authorization 头脱敏；HTTP 5s 超时 |

## 快速开始

```bash
pip install -r requirements.txt
python run_demo.py sequential      # 顺序执行
python run_demo.py parallel        # 并发执行
python -m pytest                   # 单元测试
```

运行结束后生成 `reports/report.html` 与 `reports/report.json`。

## 实测结果

本地一次顺序执行的真实输出（非编造）：

```
Total=8 Passed=8 Failed=0 PassRate=100.0% Duration=~60ms
```

## 设计要点

1. **为什么有依赖的用例必须顺序执行**：并发 worker 各自持有子上下文，若 login 在子上下文提取 token，create_order 在另一个子上下文里读不到。因此含 `${...}` 或 `extract` 的用例强制走顺序组，共享同一 VariableContext。
2. **失败如何传递**：渲染器保留未知占位符，执行器在发请求前检查并报告缺失变量名。上游断言或提取失败时清除该步输出，避免下游误用旧值。
3. **断言的 expected/actual 全量落报告**：失败时能直接看到期望值与实际响应，不需要复现。
4. **报告数字全部运行时测量**：响应耗时用 `time.perf_counter()`，不写死任何性能数据。

## 姊妹项目

TestHub（自动化测试管理平台）会调用本框架的 CLI 执行用例，解析 `report.json` 回填平台统计与质量门禁。

## 订单边界用例与数据库断言

内置模拟服务的金额规则为 1 到 10000 的整数。每次启动使用独立的 SQLite 内存库。
原有 8 条演示用例保持不变。以下命令在仓库根目录执行。

```bash
python -m autotest.design --draft examples/amounts.json --out reports/review-1
python -m autotest.cli --root reports/review-1 --out reports/run-1
```

第一步逐条显示候选值。输入 y 接受，回车跳过。选择新的输出目录可防止旧用例混入。
样例有 14 条候选，含重复、错误预期和额外字段各一条。其余 11 条覆盖上下界及相邻值、
区间内值、空值、字符串、布尔值和小数。全部接受时连同一条登录前置用例共 12 条。
生成结果限内置模拟服务。正例用 `type: db_order` 按响应中的订单号参数化查询，
比对订单号、金额和状态，同时用 JSONPath 检查金额是否符合输入。缺少记录或数据库时断言失败。
反例验证 HTTP 400 及错误消息。测试通过本地 HTTP 执行，存在变量依赖时仍按顺序执行。

可选命令 `python -m autotest.design --deepseek --out reports/review-2` 会在确认后发送一次
付费请求，仅发送固定的模拟订单规则。请在本地终端输入密钥。CI 用模拟响应验证适配器，无需密钥。
模型仅可返回金额和预期状态码，不能定义 URL、SQL 或请求头。只有规则校验和人工确认均通过的条目才导出。

## 订单幂等与并发回归

- `python perf/probe.py`：同时发出 20 个同键请求，核对 HTTP 结果和 SQLite 记录。相同键换金额返回 409。
- `python perf/bench.py --rounds 3`：通过 JMeter 在本地比较 1、10、30 线程下的独立订单写入，并对比连接复用开关。逐档统计成功 TPS、P95、P99 和错误率。
- [运行环境、用例及计算口径](perf/README.md)。只使用合成订单，无需外部服务。
