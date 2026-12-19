# MyAgent 实验与离线评分

[第四阶段实验问题与处理记录](benchmark-retrospective.md) 包含正式结果、降级排查、已验证措施和后续缩小样本的方案。

在 backend 目录运行。默认使用模拟模型、内存 Langfuse 导出器、模拟高德会话与步行响应，经过 FastAPI 的 NDJSON 接口和实际 LangGraph 节点。离线数据只验证程序与计量，模拟延迟、Token、命中率不能用于推断线上效果。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m benchmarks.run performance --rounds 3
.\.venv\Scripts\python.exe -X utf8 -m benchmarks.run preference
```

默认各跑一轮。用 `--case beijing-culture-1d` 选择单条性能用例，重复传入可选多条。日期按上海当天加各用例偏移量生成，可用 `--date YYYY-MM-DD` 固定基准日。每次生成独立的 `backend/benchmark_results/<模式>-<实验>-<日期时间>-<随机后缀>`。其中 manifest.json 保存 Git HEAD、数据集副本、模型和分组配置，runs.jsonl 逐条记录结果、trace ID、阶段耗时、Token、MCP 分类与本地候选。summary.json 记录分组统计。使用已提交的干净实验代码做版本对照。中断后保留已写入记录，核对 runs 与 expected_runs 后再引用结果。

只有显式传入 `--live` 才会尝试连接真实模型、高德和 Cloud，使用本地配置并产生调用费用。Cloud 环境为 myagent-benchmark。实验进程为每条观测附加 experiment、case_id、variant、round、travel_days、run_id、mode。按 run_id 和 variant 过滤，调用明细按 trace ID 定位。离线 ID 仅在内存和账本中有效。Cloud 上传成功需要后续单独回读验证。本地统计取自 SDK 观测，独立于 Cloud 入库情况。

## 性能对照

每个性能批次在同一进程先用首条用例并行预热一次，单独标为 performance_warmup（round 0），只写 warmup.json。真实模式会额外产生一次规划费用，预热失败或降级立即停止。预热仅减少首次启动影响。正式三轮共 72 次，manifest.schedule 记录计划，每轮各 6 对串行先行和并行先行，runs.jsonl 的 position 为实际组内顺序。四类候选数取自游览、食宿节点返回值，另计最终入选景点数、文本搜索、周边搜索、详情、天气调用和推理 Token。工作量仅在本地汇总，比较时保留工作量不同的配对并单独分析。

同一用例、轮次组成一对，按用例和轮次轮换执行顺序。串行按游览、食宿、天气依次执行，并行沿用线上三路汇合。相同请求只改变调度方式。耗时从 TestClient 发出请求到读完最终事件，排除 SDK flush。首阶段时间来自生成器。完整要求返回指定城市与天数、每天有景点、景点均来自候选且全程无重复。错误和不完整请求保留在分母。降级与完整度单独统计。各组 P50 和最近秩 P95 仅统计完整结果，P95 仅作参考。配对降幅只用两侧都完整的配对，按两组 P50 差除以串行 P50 计算。

## 偏好消融与盲评

A 保留原始需求，只使用常规关键词及原有失败回退。C 使用完整扩写、住宅过滤、轮流取样与类别优先。B 回放同轮 C 的检索词和过滤前候选，按来源顺序去重截断，独立进行下游规划。B 与 C 的 snapshot_sha256 用于核对输入一致性。B 的游览检索成本已由 C 承担，B 的耗时、调用量不能直接与在线组比较。A 和 C 分别生成关键词。扩写未生效时检查 expansion_count。每日直线距离仅含同一天连续景点之间的距离，仅当两组每日景点数相同且至少一天多于 1 个景点时比较。

review.json 每条需求和 POI 只保留一条，打乱顺序并隐藏组别。评价参考只用于审核，按证据填写 relevance（2 明确相关、1 部分相关、0 不相关）、invalid（无效候选）、violation（违反负向偏好）。布尔字段填 true 或 false，证据不足保留 null。请只编辑这三个评分字段。离线模拟地点不能作为真实盲评材料。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m benchmarks.run score --folder 'benchmark_results/替换为运行目录名'
```

重算只读取本地文件。相关性 2 计为命中，Precision@6 固定除以 6，缺额视为未命中。Hit@6 和 plan_hit 分别衡量前六项和最终行程有无命中。类别数按前六个候选中的非空高德分类去重。无效率分母为实际返回的前六项数量。负向违反率仅统计有负向要求且有入选地点的行程。任一必需标注缺失时跳过该条对应指标，查看各指标的 n；没有有效样本的指标不显示。评分结果仅在本地生成。

## 第五阶段 · 工具治理与住宿、餐饮子 Agent

在 backend 目录离线运行下列命令。smoke 只执行北京和西安各一次，governance 执行六个固定用例，每例三组，顺序采用六种排列。两个入口均无额外预热。实验的首条记录可能受进程启动影响。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -X utf8 -m benchmarks.run smoke
.\.venv\Scripts\python.exe -X utf8 -m benchmarks.run governance
```

|组别|查询方式|策略|
|---|---|---|
|baseline|原食宿 Prompt 与单一食宿节点|保持搜索上限，关闭缓存、按需停止和频率重试。安全保护仍启用，详情并发上限 2|
|managed|同一食宿节点|详情缓存、按需停止、限频重试与更严格的详情并发控制|
|split|独立住宿、餐饮 Prompt 与分支|与 managed 共用治理策略。正常完整规划调用模型 6 次|

三组共用应用层请求预算与发起频率上限。真实实验才通过显式 `--live --budget N` 启用真实服务，N 为本次进程的总请求上限，包含 MCP 尝试、重试、Web 补充和步行路线。跨批次需扣除此前已用量。达到上限或收到明确权限/日额度拒绝时不再向高德发出新请求。结果只统计客户端调用，不能替代控制台计费。未指定预算时真实模式默认 650，离线模式 10000。额度保护可能提前结束批次，需核对 manifest 与 runs，不把中止结果视为完整对照。

完整规划在单进程内共用发起间隔和详情并发许可。默认每秒最多约 3 次发起、1 个在途详情请求，每趟最多 100 次。按实际配额调整 `AMAP_QPS`、`AMAP_DETAIL_CONCURRENCY`、`AMAP_REQUEST_BUDGET` 并重启；多进程部署不会跨进程共享计数。POI 详情缓存只存在于单趟规划内。食宿按有效且唯一的 POI 数补查，酒店、餐厅、早餐分别至少尝试满足 4、4、2 个的目标，多日需求会提高目标，仍受原始搜索上限和返回数量限制。酒店距离在后续排程检查，缺少附近住宿时另行补查。

只在本地实验目录写入 `<trace_id>.decision.json`，记录本次选择阶段的合成请求、四类候选、偏好扩写、天气和提示信息。按 runs.jsonl 的 decision_sha256 核对。诊断包含分类耗时、等待时间、上游时间、缓存复用及白名单错误码；分支时间可能重叠，不应直接相加。生产请求不落盘，Langfuse 不上传快照、原始输入输出和本地诊断。实验脚本只用于仓库的合成用例。

使用 `python -m benchmarks.governance_report benchmark_results/<governance批次目录>` 只读核对计划顺序、预算、工具计数与候选快照指纹。all_attempts 包括已落盘的全部尝试，matched 只比较同一用例同一轮三组行程都完整且未被本地预算截断的记录，non_degraded 进一步要求三组都未降级。汇总中的 amap、mcp、details、models、inputs、outputs 是各自组内总量。对中止批次先看 expected 和 recorded。
