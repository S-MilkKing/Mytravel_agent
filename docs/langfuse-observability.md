# MyAgent Langfuse 实验

后端仅为 `POST /api/trip/verified` 的完整流式规划采集观测。每次请求使用独立 trace，涵盖 LangGraph 节点（四个检索子 Agent 和一个规划 Agent 使用 `agent` 类型）、实际模型调用、MCP 会话建立及工具调用、步行路段检查。生成器返回首个阶段和最终事件时分别记录耗时。流开始后的错误由 NDJSON 事件和 trace 状态反映。模型调用数以应用发起的调用为准。

观测字段由各埋点显式构造，包含阶段与操作名、时间、计数、模型、Token、版本和分类后的状态。旅行请求、提示词、模型回答、MCP 参数和原始异常不传入 SDK。Model usage 来自兼容网关响应；缓存和推理 Token 从各自合计中拆出，避免重复计数。缺失 usage 时保留未知状态。费用依 Langfuse 模型定价配置核对。

## 配置与回滚

在本地 `backend/.env` 填写测试项目的 `LANGFUSE_BASE_URL`、`LANGFUSE_PUBLIC_KEY` 和 `LANGFUSE_SECRET_KEY`。项目所在区域决定 Base URL。后端默认 `LANGFUSE_ENABLED=false`，可用进程环境变量临时覆盖。日常运行若开启，可配置 `LANGFUSE_ENVIRONMENT` 为运行环境名、`LANGFUSE_RELEASE` 为部署的提交 SHA。上报由 SDK 后台批处理；停止上报时恢复开关为 false 并重启后端。

## 验证

从 `backend` 目录执行本地回归。测试用真实 Langfuse SDK 写入内存，模型接口、高德工具和步行路线使用合成响应。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Cloud 冒烟只将合成请求的观测上传到测试项目，并从 Observations API 回读父子关系、观测类型、模型次数、Token、MCP 调用与耗时，并核对未发送原始输入输出。当前合成夹具预期每组 6 次模型调用，分别为 72 输入 Token、48 输出 Token。空偏好和软偏好预计分别有 11 次和 12 次 MCP 工具调用。相同地点在一次请求内复用成功详情。由于每新增一条试验检索词还会打开一个 MCP 会话，详情与会话耗时也可以在两条 trace 分别核对。这些数字来自合成响应。

```powershell
$env:LANGFUSE_ENABLED = 'true'
$env:LANGFUSE_ENVIRONMENT = 'myagent-cloud-test'
$env:LANGFUSE_RELEASE = git rev-parse --short HEAD
try {
    .\.venv\Scripts\python.exe -X utf8 -m tests.test_trip_observability --cloud
} finally {
    Remove-Item Env:LANGFUSE_ENABLED, Env:LANGFUSE_ENVIRONMENT, Env:LANGFUSE_RELEASE -ErrorAction SilentlyContinue
}
```

生产网关 usage、实际高德响应及可观测开销需另行实测。本地回归和 Cloud 合成冒烟均以合成数据验证观测与回读。
