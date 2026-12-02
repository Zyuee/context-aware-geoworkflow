# 地理空间工作流构建原型

当前已实现本地建模工作台，可管理任务、上传和显示矢量、选择研究区，并通过 DeepSeek 生成结构化数据需求。工作流推理与执行模块暂仅定义接口。

## 启动和停止本地工作台

打开 Docker Desktop，然后在项目根目录打开 PowerShell。首次运行 Web 工作台时安装依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

如果是新的开发环境，先按 [Docker 使用说明](docker/README.md) 创建 `docker/.env` 并设置数据库密码。随后依次启动数据库和 Web 服务：

```powershell
docker compose --env-file docker/.env -f docker/compose.yaml up -d --wait
.\.venv\Scripts\python.exe -m uvicorn geoworkflow.web:app --host 127.0.0.1 --port 8000
```

保持启动 Web 服务的终端打开，在浏览器访问 [建模工作台](http://127.0.0.1:8000/) 或 [API 文档](http://127.0.0.1:8000/docs)。FastAPI 同时提供构建后的 Vue 页面和后端接口。修改前端源码后，重新运行构建命令即可更新页面。

**停止后端**时，在运行 Uvicorn 的终端按 `Ctrl+C`。如果也要停止数据库，在项目根目录运行：

```powershell
docker compose --env-file docker/.env -f docker/compose.yaml stop
```

如果当前目录已经是 `docker/`，直接运行 `docker compose stop`。Compose 会读取当前目录中的 `compose.yaml` 和 `.env`。

数据库数据保存在持久化卷中。页面功能和空间查询接口见 [工作台说明](frontend/README.md)。

## 目录

```text
geoworkflow/
  contracts/    模块交接数据结构（目前为数据需求结构 v0.2）
  intent/       意图理解提示词、生成器接口、校验服务
  reasoning/    工作流推理接口，算法待讨论
  execution/    提交执行接口，通过外部 QGIS 环境执行
  resources/    数据、模型和知识访问预留位置
  storage/      PostgreSQL/PostGIS 资源管理和空间查询
frontend/       本地工作台页面和地图
docker/         本地数据库 Compose 配置
examples/intent/ 手写问题样例与自然语言输入
tests/          契约和意图服务的离线测试
diagnostics/    本机 QGIS 检查材料
```

## 环境与使用

业务环境为根目录 `.venv`，基于 Miniconda 的 Python 3.13 创建。QGIS 不安装到该环境，通过本地 QGIS 自带入口另行调用。若更换机器，可使用 Python 3.11 以上版本创建环境，执行 `python -m pip install -e .`。

该环境是以 Miniconda Python 为基础的 venv，不是命名的 Conda 环境。此次网络安装受限，依赖从本机 Miniconda 的同版本 Python 环境离线复制，已验证版本记录在 `requirements.txt`。正常联网环境可用 `python -m pip install -r requirements.txt` 安装这些版本。

在项目根目录运行，无需激活环境：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m geoworkflow validate examples/intent/problem.json
.\.venv\Scripts\python.exe -m geoworkflow prompt examples/intent/task.txt
.\.venv\Scripts\python.exe -m geoworkflow schema
```

`validate` 可供后续推理开发读取手写结构化问题；`prompt` 仅准备模型请求，不会调用模型。

意图理解通过 `IntentService(generator).understand(text)` 调用。生成器实现 `generate(instructions, user_text, schema)` 并返回 JSON 字符串。服务负责结构校验、来源一致性和用户原文完整保留检查；语义正确性仍需评估。服务商已指定 DeepSeek，agent 框架和联网适配器待实现，不会自动访问网络。

## LLM 配置

本机配置保存在 `config/llm.local.toml`，包含用户指定的 provider、base_url、model 与本地密钥。该文件已加入 Git 忽略规则。可提交的无密钥模板为 `config/llm.example.toml`。当前仅保存配置，尚未接入配置读取和网络调用，模型名称与服务可用性未验证。

## 部署方向

数据库采用 Docker 中的单一 PostgreSQL 实例，拟配置 AGE、PostGIS，按需加入 pgvector；具体版本与扩展共存仍待验证。Python 业务环境及 QGIS 保持本地运行。容器尚未配置或启动。

问题采用数据需求 v0.2，字段与 config/structures/data_requirement.yaml 对齐。未知属性保持缺省；ready_for_reasoning 是程序计算的结构就绪属性，不写入配置，也不表示数据已绑定或流程可执行。旧 v0.1 JSON 不兼容；样例已迁移。

详见 [开发交接](DEVELOPMENT_HANDOFF.md) 与 [科研交接](RESEARCH_HANDOFF.md)。

## Git 管理

项目使用本地 Git 管理源码、配置模板、样例、测试和交接文档。`.venv`、本地密钥配置、缓存及诊断生成物不纳入版本控制。尚未配置远程仓库。

修改后先用 `git status` 和 `git diff` 检查，再按功能提交。配置示例不填写密钥，实际密钥只保存在忽略的本地配置中。

## 2026-12-01：可编辑数据需求与知识接口

完整字段注释见 `config/structures/data_requirement.yaml`。初始需求与模型输入子需求共用
`DataRequirement`；领域和用途位于 semantics，requirements 和 geographic_environment
采用开放文本，限制、偏好和待明确事项位于 additional_information。
空白模板包含阻塞事项，可校验但尚不可进入推理。一个文件表达一个数据需求；多个独立目标的拆分尚未实现。
自由文本要求不再具有旧版逐条原文引用校验，结构校验不证明语义忠实性。

```powershell
.\.venv\Scripts\python.exe -m geoworkflow validate config/structures/data_requirement.yaml
.\.venv\Scripts\python.exe -m geoworkflow validate examples/intent/problem.json --output examples/intent/problem.yaml
```

也可调用 `geoworkflow.contracts.files.load_requirement` / `save_requirement`。
保存时重新序列化字段，不保留原 YAML 注释；讨论模板建议保留，结果另存为文件。

`IntentService(generator, knowledge_provider=None)` 支持可选的知识提供器。
实现 `IntentKnowledgeProvider.get_context(user_text=...)` 并返回 `KnowledgeContext`：
domain_knowledge 提供领域知识，study_area_evidence 提供研究区事实依据，
environment_guidance 提供任务相关特征的刻画指引；记录均含 reference 和 content。
服务将其注入生成请求；未提供知识时传入空上下文。
`prompt_bundle(text, context=...)` 也支持检查带知识的提示请求。

接口尚未实现知识检索或任务相关特征选择；地理环境没有固定指标。
提示词要求区分领域知识与研究区事实，无依据时保持空值，不根据地名编造特征。
实际知识内容的可靠性与模型是否遵循提示仍需后续评估。
本轮 12 项离线测试通过，真实模型尚未接入。

## 真实 LLM 接入与测试（2026-12-01）

已实现 `geoworkflow.intent.llm.DeepSeekGenerator`，读取本地 TOML 的 provider、
base_url、model 和 api_key。通过 HTTPS Chat Completions 和 JSON mode 调用，
将当前数据契约的 JSON Schema 放入提示，再由 Pydantic 校验。
接口参考：[DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/)。
不自动改用其他模型，不自动重试；超时、HTTP 错误及截断响应会报告失败。
密钥不写入日志，配置对象的 repr 隐藏密钥。

```powershell
.\.venv\Scripts\python.exe -m geoworkflow understand examples/intent/task.txt --output outputs/intent-result.yaml
.\.venv\Scripts\python.exe -m diagnostics.intent_live_probe
```

输出目录需已存在。当前本地配置中的 deepseek-flash 已真实调用成功。
坡度、2025 年降水克里金插值、模糊空间分析三项测试均通过结构及基本内容检查；
结果在 Git 忽略的 outputs/intent-live/ 中。人工查看确认单位、年份、
算法限制与速度偏好得到保留，未生成虚构资源 ID 或无依据地理环境。
这只是三个冒烟案例，不代表整体提取准确率；仍可见字段间重复和部分可精简的待明确事项。
16 项离线测试通过。此前章节中“尚未接入真实模型”为历史记录。

后续方向：简单任务保持精简上下文；第一模块加入地图绘制与边界上传，
将用户选定范围关联 spatial_extent.boundary_resource_id。
最终形成建模问题结构化 Agent，按需结合澄清、知识与区域输入能力；
当前仍是单轮 LLM 服务，没有实现地图界面、上传、空间文件校验或 Agent 编排。
