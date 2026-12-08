# MyTravel Agent · MyAgent 旅行手册

MyAgent 是一个 AI 旅行规划应用。输入目的地、日期和偏好后，可以查看每日景点、三餐候选、住宿、天气、步行路段和预算。行程支持单日调整、本地恢复和多格式导出。首页的「离线示例」可直接体验北京三日行程，无需启动后端。

## 功能

- **并行规划** · LangGraph 并行调度游览、食宿和天气 Agent。各分支通过独立的高德 MCP 连接查询，再由规划 Agent 汇总。后端根据候选 POI ID 回填地点资料，并向前端发送阶段进度。
- **查看与调整** · 地图显示首日景点编号与游览顺序。步行模式下可查看实际路段距离和用时。可以锁定景点、预览当天调整并保存。
- **预算** · 支持门票、住宿、餐饮和交通预留。后端校验预留合计是否超过用户设置的上限。未填写预算时，页面按单人、一间房展示粗估。
- **导出** · 支持完整行程或单日导出。JSON 方便程序读取，纯文本可直接发送，Markdown 可用于笔记或项目文档。还支持 PNG 和分页 PDF。单日导出可以附带标明范围的全程预算。

## 项目截图

### 规划首页

填写目的地、旅行日期、出行偏好和预算，也可以打开离线示例。

![MyAgent 行程规划首页](docs/screenshots/planner-home.png)

### 行程概览与地图

以广州行程为例，结果页并排展示出行建议、预算明细和首日景点地图。

![广州行程概览、预算明细和首日景点地图](docs/screenshots/trip-overview.png)

### 住宿、餐饮与天气

查看住宿建议、早中晚三餐的推荐与备选，以及出行期间的天气。

![住宿推荐、三餐候选和天气预报](docs/screenshots/trip-details.png)

## 本地运行

建议使用 Python 3.12、Node.js 22 或 24。后端需要可执行的 `uvx`、高德 Web 服务 Key，以及兼容 OpenAI 接口的模型配置。首次正式查询时，`uvx` 会下载高德 MCP 服务的固定版本依赖。

**后端 · 在项目根目录打开 PowerShell**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

首次运行时复制环境变量示例。已存在的 `.env` 可以直接沿用。将 `AMAP_API_KEY`、`LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL_ID` 填入 `backend/.env`。安装后可用以下命令启动：

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe run.py
```

**前端 · 另开一个 PowerShell，从项目根目录运行**

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

访问 [MyAgent 首页](http://localhost:5173)。前端默认访问本机的 8000 端口，完整端点可在 [Swagger UI](http://localhost:8000/docs) 查看。前端换端口时，把实际来源地址追加到后端的 `CORS_ORIGINS` 并重启后端。

显示高德底图时，在 `frontend/.env.local` 配置 `VITE_AMAP_WEB_JS_KEY` 和配套安全参数，再重启 Vite。部署环境使用 `VITE_AMAP_SERVICE_HOST` 指向安全代理。本地开发也可配置 `VITE_AMAP_SECURITY_JS_CODE`。前端变量会进入构建产物，正式部署应把安全密钥保留在代理服务端。缺少底图配置时，页面会展示首日点位示意。

## 上手演示

1. 在首页打开「离线示例」，查看北京三日行程和首日游览顺序。回放中的天气和路线对应采集当天。
2. 在结果页点「导出行程」，选择完整行程或某一天。试用 JSON、纯文本、Markdown 或 PNG／PDF。
3. 启动后端并配置凭据后，在首页生成一份步行行程。打开「调整这一天」，锁定想保留的景点，再预览并保存调整。

## 架构与目录

```mermaid
flowchart LR
  UI[Vue 前端] --> API[FastAPI 阶段事件流]
  API --> V[游览 Agent]
  API --> S[食宿 Agent]
  API --> W[天气 Agent]
  V --> P[规划 Agent]
  S --> P
  W --> P
  P --> H{住宿夜附近无合格酒店}
  H -- 是 --> M[高德 MCP 周边补查]
  H -- 否 --> R[POI 校验与步行路线计算]
  M --> R
  R --> UI
```

| 位置 | 职责 |
|---|---|
| `backend/app/agents/langgraph_trip_planner.py` | 并行查询、规划与行程组装 |
| `backend/app/agents/langgraph_prompts.py` | 新版子 Agent 角色提示、输入模板与输出格式 |
| `backend/app/services/graph_amap_mcp.py` | 高德 MCP 工具调用 |
| `backend/app/services/amap_web.py` | 高德 Web API 客户端，用于步行路线和补充 POI 详情 |
| `backend/app/services/poi_candidates.py` | POI 转换与食宿候选排序 |
| `backend/app/api/routes/verified_trip.py` | 阶段事件流、附近住宿和单日修改预览 |
| `frontend/src/views/` | 规划表单和行程结果页 |
| `frontend/src/components/trip/` | 首页开场、单日调整和导出组件 |
| `frontend/src/router/index.ts` | 首页与结果页的路由 |
| `frontend/src/services/tripExport.ts` | JSON、纯文本及 Markdown 序列化 |

自动住宿补查以当天首站为中心，仅在住宿夜的 5 公里内没有合格酒店时触发。最后一天仅在表单明确勾选需要住宿时参与自动补查。单次规划对同一个首站坐标最多补查一次，结果页还可手动搜索附近酒店。

主规划入口为 `POST /api/trip/verified`，返回 NDJSON 事件流。

## 接口

| 方法和路径 | 用途 |
|---|---|
| POST /api/trip/verified | 生成行程并返回 NDJSON 阶段事件 |
| POST /api/trip/hotel-retry | 查询首站附近住宿 |
| POST /api/trip/day-preview | 预览单日调整 |
| GET /api/poi/photo | 在配置 Unsplash 后补充地点照片 |
| GET /health | 检查后端是否启动 |

在前端目录运行 npm.cmd run build 可生成静态文件。线上部署需将后端地址配置到前端的环境变量，并在后端配置对应的 CORS 来源。

## 开源协议

项目原有说明标注为 CC BY-NC-SA 4.0。

## 🙏 致谢

- [HelloAgents](https://github.com/datawhalechina/Hello-Agents) - 智能体教程
- [HelloAgents框架](https://github.com/jjyaoao/HelloAgents) - 智能体框架
- [高德地图开放平台](https://lbs.amap.com/) - 地图服务
- [amap-mcp-server](https://github.com/sugarforever/amap-mcp-server) - 高德地图MCP服务器
