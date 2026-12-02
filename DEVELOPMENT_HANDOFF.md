# 地理空间工作流原型开发交接

更新日期：2026-12-02

## 从哪里接续

本地工作台已跑通创建任务、选择研究区、上传矢量、调用 DeepSeek 和保存需求版本。**下一步是用一个小案例跑通输入数据制备决策，并输出可展示的结构化工作流。** 研究问题与实验范围见 [科研交接](RESEARCH_HANDOFF.md)。

上次结束时 Web 后端和 PostgreSQL 容器均已停止，数据库卷保留。启动和停止见 [项目 README](README.md#启动和停止本地工作台)，界面与 API 见 [工作台说明](frontend/README.md)。

## 已实现与验证

| 模块 | 当前能力与入口 |
| --- | --- |
| 工作台 | Vue 3 + Vite + Leaflet，FastAPI 提供构建后的页面和 API。三栏分别是可折叠的任务列表、建模问题与需求卡、地图与数据资源。可显示 GeoJSON 或 Shapefile ZIP 的点、线、面。面矢量可从地图下方选作研究区，手绘保存后自动选中。Shapefile ZIP 需要匹配的 `.prj`。 |
| 任务与资源 | [Web 后端](geoworkflow/web.py)按任务保存原始问题、上传资源、研究区和需求版本。原文件存于 `outputs/web-uploads/`，PostgreSQL 保存记录及几何。资源访问已移至 [ResourceRepository](geoworkflow/storage/resource_repository.py)，使用 psycopg 和 SQL。 |
| 空间检索 | [迁移](geoworkflow/storage/spatial_schema.py)为新旧矢量生成覆盖几何和 GiST 索引，保留孔洞和图斑间空隙。`GET /api/tasks/{task_id}/resources/candidates` 默认用最新研究区，可指定同任务内的边界。返回 `full` 或 `partial`（含仅接触），排除不相交或无覆盖几何的资源。目前仅查询任务内已上传的矢量，结果可在 API 文档中查看。 |
| 意图理解 | [DataRequirement v0.2](config/structures/data_requirement.yaml)供根需求和模型输入子需求共用，支持 YAML/JSON。字段按语义、时空、来源等维度组织，领域与用途在 `semantics` 中，环境及数据要求可用开放文本。界面可编辑 JSON，每次保存生成新版本。单个需求暂对应一个目标，`ready_for_reasoning` 由目标描述和阻塞事项计算。 |
| LLM 与知识接口 | 已接入 `deepseek-flash`，配置来自 Git 忽略的 `config/llm.local.toml`。英文提示词保留用户原文，可通过 `IntentKnowledgeProvider` 注入领域知识、研究区证据与环境特征指引。知识检索和多轮澄清待开发，简单任务按需补充上下文。 |

已通过 16 项离线测试。实际联调验证了 PostgreSQL 保存与重开任务、点矢量上传、面 Shapefile 与手绘边界、真实 DeepSeek 解析和需求版本保存。PostGIS 样例验证了完整覆盖、部分覆盖、不相交、指定历史边界及任务隔离。用户已在浏览器打开工作台，在线底图及浏览器绘制尚未完整验收。LLM 独立冒烟可运行 `python -m diagnostics.intent_live_probe`，覆盖坡度、降水插值和模糊任务，结果写入 `outputs/intent-live/`。

空间结果目前是**几何关系**。全区栅格建模还要检查有效像元、NoData、计算所需缓冲区及多瓦片能否补齐覆盖。站点用于插值时，应评价空间分布和外推风险。栅格覆盖登记与此类适用性判断待实现。

结构化时显式提交研究区 ID，并在解析前提供已选区信息。保存需求时固定该版本的边界引用，换区只刷新候选。Edge、PostGIS 和真实 DeepSeek 联调验证了中文坡度任务、选 A 区生成需求、切换 B 区刷新候选、编辑后仍按 A 区导出，以及手绘保存后自动选中。已在关闭 Web 和数据库后校验导出的 `requirement.json` 与 `boundary.geojson`，边界 ID 与几何均对应 A 区。该测试跳过在线底图加载。构建和调试命令见 [工作台说明](frontend/README.md)。

## 开发环境

- PostgreSQL 17.12 + PostGIS 3.7 通过 [Compose](docker/compose.yaml)运行，监听本机 `127.0.0.1:5432`，数据库保存在持久化卷里。连接配置位于 Git 忽略的 `docker/.env`。Python 后端和 QGIS 留在 Windows 本地。
- 后续图实验可复用已检查的 `apache/age:release_PG17_1.7.0` 离线镜像，详见 [AGE 离线镜像记录](docker/README.md#age-离线镜像)。归档可恢复运行环境，项目图数据需要单独恢复。同库部署 AGE/PostGIS 待验证，pgvector 按检索需求引入。
- 本机 QGIS 4.0.3 安装在 `C:\Program Files\QGIS 4.0.3`，Python 3.12.13。设置 `QT_QPA_PLATFORM=minimal` 后，`bin\qgis_process-qgis.bat --skip-loading-plugins` 已列出 358 个算法，并用 `native:creategrid` 生成 GeoPackage。默认加载插件和独立 PyQGIS 初始化曾崩溃，优先排查 Processing、GDAL 及 `bin\python-qgis.bat`。诊断材料在 `diagnostics/`。

## 下一步与设计边界

1. **定义并验证一次制备决策。** 推理模块可先读 [手写需求](examples/intent/problem.json)。从有明确目标和少量资源的小案例开始，定义需求、候选、证据、待解决依赖与求解状态。已有数据和派生模型均可进入比较，先检查必要条件，再比较适配性和制备开销，适配相当时优先复用已有数据。
2. **把决策串成工作流。** 目标和中间结果均表达为数据需求，模型输入形成子需求，最终关联可访问数据或可执行的获取操作。建议使用有向无环图复用依赖并检测循环，允许证据不足、无可行方案和多个候选。父子依赖回填、搜索终止和回退机制待设计。
3. **展示并执行方案。** 同一结构化工作流用于流程图、节点详情和 QGIS Python 代码，保持节点与代码对应。生成方案与提交执行分别触发。运行记录应关联任务、所用方案版本及独立执行 ID，并保存状态、日志和输出。当前 `reasoning` 与 `execution` 仍只有接口。
4. **逐步补充知识。** 知识图谱负责模型、数据概念、输入角色等关系。以统一 ID 关联实际数据、算法实现、文档与案例。源材料包括 QGIS 算法元数据、对应版本文档、领域文献和真实数据元数据。抽取记录保留来源位置、适用版本、事实与推断及审核状态。先用少量模型和案例验证知识如何进入需求明确与候选判断，再决定检索和 Agent 编排。

工程规划可递归支持多步骤工作流。论文验证先聚焦由实际输入支撑的单模型派生候选。代码、界面、提示词及知识记录以英文为主，研发讨论和交接用中文。
