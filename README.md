# MyTravel Agent · MyAgent 旅行手册

MyAgent 是一个 AI 旅行规划应用。输入目的地、日期和偏好后，可以查看每日景点、三餐候选、住宿、天气、步行路段和预算。行程支持单日调整、本地恢复和多格式导出。首页的「离线示例」可直接体验北京三日行程，无需启动后端。

本分支包含尚未发布的住宿与餐饮子 Agent、共享高德调用控制和可选 Langfuse 观测。参见[实验说明](docs/benchmarks.md)、[问题记录](docs/benchmark-retrospective.md)和[观测配置](docs/langfuse-observability.md)。

## 版本沿革

| 版本 | 更新 |
| --- | --- |
| **v2.1.1**（当前版本） | 新增景点软性偏好。保留「额外要求」原话，扩写最多两个偏好搜索词，通过高德 MCP 召回并保留不同类型的候选。规划 Agent 结合路线和天气选景，并在出行建议中说明取舍。 |
| **v2.1.0** | 将高德 MCP 查询注册为 LangChain `AmapToolkit`，按节点职责分配工具。游览和食宿使用 `search_pois`，天气使用 `forecast`，住宿补查使用 `search_nearby`。 |
| **v2.0.0** | 引入 LangGraph 多智能体工作流。游览、食宿和天气并行查询高德 MCP，由规划节点汇总行程。 |

## 核心能力

| 能力 | 怎么实现 |
|---|---|
| 🏛️ 景点搜索 | 游览 Agent 保留「额外要求」原话，将软性偏好扩写为最多两个搜索词，通过高德 MCP 召回并按来源和分类保留多样候选。规划 Agent 结合地点资料和动线，在出行建议里说明取舍。 |
| 🏨 住宿推荐 | 从同城候选中筛选距当天首站 5 公里内的酒店。住宿夜没有合格候选时，使用 `maps_around_search` 自动补查，也支持手动重查。 |
| 🍽️ 三餐安排 | 按早餐、午餐和晚餐分组展示推荐与备选，结合当天路线位置及可取得的营业时段筛选。 |
| 🌦️ 天气查询 | 通过 `maps_weather` 获取高德预报，并按出行日期匹配。天气 Agent 根据已有预报提示户外活动受影响的时段。 |
| 🗺️ 地图与步行路线 | 首日地图展示编号景点和游览顺序。选择步行时，通过高德 Web 服务计算相邻景点的实际距离和用时。 |
| 📊 预算明细 | 展示门票、住宿、餐饮和交通四项。填写预算时校验分项预留合计。未填写时展示单人、一间房的粗估。 |
| 📝 单日修改 | 锁定要保留的景点，搜索替代候选并预览变化，确认后只保存当天的调整。 |
| 📥 导出与回放 | 完整行程或单日可导出为 JSON、纯文本、Markdown、PNG 和 PDF。离线示例支持浏览和导出。 |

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

## 系统架构

```mermaid
flowchart TD
  UI["Vue 规划表单"] --> API["FastAPI · POST /api/trip/verified"]
  API --> G["LangGraph · 并行调度"]
  G --> V["游览 Agent"]
  G --> S["住宿 Agent"]
  G --> D["餐饮 Agent"]
  G --> W["天气 Agent"]
  V --- MV["独立 MCP 查询 · 景点"]
  S --- MS["酒店检索"]
  D --- MD["正餐和早餐检索"]
  W --- MW["独立 MCP 查询 · 天气"]
  V --> P["规划 Agent · 选择候选并编排"]
  S --> P
  D --> P
  W --> P
  P --> H{"住宿夜缺少合格酒店？"}
  H -- 是 --> M["高德 MCP · 首站周边补查"]
  H -- 否 --> A["组装结构化行程"]
  M --> A
  A --> R["步行模式补充实际路段"]
  R --> N["NDJSON · 阶段事件与最终行程"]
  N --> B["Vue 结果页 · 地图、修改、导出"]
```

1. **并行查询，统一汇合。** 四个检索子 Agent 并行执行，各查询自行管理 MCP stdio 连接，完整规划共用进程内访问控制。规划 Agent 汇合四路结果后，根据天气、位置与用户偏好选择候选编号。
2. **保留地点来源。** 后端检查候选编号，再根据工具结果填入景点、住宿和餐饮详情。模型负责安排景点顺序和撰写建议，地点资料由程序组装。
3. **有缺口时补查一次。** 住宿夜缺少 5 公里内的合格酒店时，按当天首站坐标查询周边酒店。同一首站在该次规划中最多补查一次，最后一天需要在表单里勾选住宿才参与自动补查。

[LangGraph 编排](backend/app/agents/langgraph_trip_planner.py) · [Agent 提示词](backend/app/agents/langgraph_prompts.py) · [高德 MCP 适配器](backend/app/services/graph_amap_mcp.py)

### 节点工具分配

高德 MCP 查询通过 LangChain 的 `BaseToolkit` 和 `StructuredTool` 注册。节点从 Toolkit 取得分配给自己的工具，以结构化参数调用。规划与组装节点直接消费查询结果。

| 工作流节点 | 使用的工具 |
|---|---|
| 游览 `visits` | `search_pois`，查城市景点 |
| 住宿 `hotel` | `search_pois`，查酒店 |
| 餐饮 `dining` | `search_pois`，查餐厅和早餐 |
| 天气 `weather` | `forecast`，查城市预报 |
| 住宿补查 `hotel_backfill` | `search_nearby`，查当天首站附近住宿 |

[工具注册与分配](backend/app/services/amap_toolkit.py) · [高德 MCP 适配器](backend/app/services/graph_amap_mcp.py)

## 技术栈

版本来自后端依赖清单和前端锁文件。

| 层级 | 技术与版本 | 用途 |
|---|---|---|
| Agent 编排 | LangGraph 1.2.14、LangChain Core 1.7.3 | 并行节点、条件补查和模型消息 |
| 模型接入 | langchain-openai 1.7.0 | 通过兼容 OpenAI 的接口调用模型，服务地址和模型 ID 可配置 |
| 后端 API | FastAPI 0.146.0、Uvicorn 0.54.0 | API 路由和 NDJSON 阶段事件流 |
| 配置与数据 | Pydantic 2.11.10、pydantic-settings 2.16.0 | 环境变量解析、请求校验和行程数据模型 |
| 地图工具 | MCP SDK 1.16.0、amap-mcp-server 0.1.11 | stdio 地点与天气查询。步行路线和 POI 补充字段由高德 Web 服务提供 |
| 前端 | Vue 3.5.22、TypeScript 5.9.3、Vite 6.3.6、Ant Design Vue 4.2.6 | 表单、行程结果、交互和前端构建 |
| 地图与导出 | 高德 JS API 2.0、html2canvas 1.4.1、jsPDF 3.0.3 | 高德底图，以及 PNG 和分页 PDF。文本格式由前端直接序列化 |
| 本地运行 | Python 3.12、Node.js 22 或 24、uvx | 后端环境、前端构建和 MCP 子进程启动 |

## 项目目录

```text
Mytravel_agent/
├── backend/
│   ├── run.py                          # 后端启动入口
│   ├── requirements.txt                # 后端依赖
│   ├── .env.example                    # 高德 Web 服务与模型配置示例
│   └── app/
│       ├── config.py                   # 配置读取
│       ├── agents/
│       │   ├── langgraph_trip_planner.py # 并行编排、规划和住宿补查
│       │   └── langgraph_prompts.py      # 子 Agent 提示词与输入模板
│       ├── api/
│       │   ├── main.py                 # FastAPI 应用和路由注册
│       │   └── routes/
│       │       ├── verified_trip.py    # 行程流、住宿重查和单日预览
│       │       └── poi.py              # 景点图片回退
│       ├── models/schemas.py            # 请求和行程数据模型
│       └── services/                   # MCP、POI 处理、地图和步行路线
├── frontend/
│   ├── .env.example                    # API 地址和高德 JS API 配置示例
│   ├── public/demo-trip.json            # 离线行程示例
│   └── src/
│       ├── views/                      # 规划首页与结果页
│       ├── components/trip/             # 开场、单日调整和导出组件
│       ├── router/index.ts             # 页面路由
│       └── services/                   # API、行程缓存和导出序列化
├── docs/screenshots/                   # README 展示截图
└── README.md
```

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
