# 地理空间工作流原型开发交接

更新日期 2026-12-03

## 从哪里接续

建模问题初始化和第一版地形知识库已跑通。离线河网样例已能从 AGE 生成派生工作流草案和缺失输入清单。**接续先验证模型知识能否补全输入需求，再验证能否推断条件性的派生产物，最后加入实际可用数据串联两种策略。** 研究问题与实验范围见 [科研交接](RESEARCH_HANDOFF.md)。

本次交接时工作台已启用 AGE，[知识库页面](http://127.0.0.1:8000/#knowledge)可查看地形目录。工作台与知识库的启动命令见 [项目 README](README.md#启动和停止本地工作台)和 [AGE 启动说明](docker/README.md#启动-age-知识库)。

## 已实现与验证

| 模块 | 当前能力与入口 |
| --- | --- |
| 工作台 | Vue 3 + Vite + Leaflet，FastAPI 提供构建后的页面和 API。三栏分别是可折叠的任务列表、建模问题与需求卡、地图与数据资源。可显示 GeoJSON 或 Shapefile ZIP 的点、线、面。新上传或手绘的研究区先预览，再应用到任务。Shapefile ZIP 需要匹配的 `.prj`。 |
| 任务与资源 | [Web 后端](geoworkflow/web.py)按任务保存原始问题、上传资源、研究区和需求版本。原文件存于 `outputs/web-uploads/`，PostgreSQL 保存记录及几何。资源访问已移至 [ResourceRepository](geoworkflow/storage/resource_repository.py)，使用 psycopg 和 SQL。 |
| 空间检索 | [迁移](geoworkflow/storage/spatial_schema.py)为新旧矢量生成覆盖几何和 GiST 索引，保留孔洞和图斑间空隙。`GET /api/tasks/{task_id}/resources/candidates` 默认用已应用的研究区，可指定同任务内的边界。面资源返回 `full` 或 `partial`（含仅接触），点线资源返回 `intersects`。目前仅查询任务内已上传的矢量。 |
| 意图理解 | [DataRequirement v0.2](config/structures/data_requirement.yaml)供根需求和模型输入子需求共用，支持 YAML/JSON。字段按语义、时空、来源等维度组织，领域与用途在 `semantics` 中，环境及数据要求可用开放文本。界面可编辑 JSON，每次保存生成新版本。单个需求暂对应一个目标，`ready_for_reasoning` 由目标描述和阻塞事项计算。 |
| LLM 与知识接口 | 已接入 `deepseek-flash`，配置来自 Git 忽略的 `config/llm.local.toml`。英文提示词保留用户原文，可通过 `IntentKnowledgeProvider` 注入领域知识、研究区证据与环境特征指引。同任务的草稿澄清已支持。 |
| 知识库 | [地形知识目录](config/structures/terrain_knowledge.yaml)与[河网工具知识](examples/reasoning/river-network/knowledge.yaml)在后端启动时同步。AGE 保存数据概念、模型节点和输入输出关系，独立 PostgreSQL 知识库的普通表用稳定 ID 保存详情与来源。工作台顶部 **Knowledge library** 可搜索实体，点击节点或连线查看知识。 |

已通过 19 项离线测试。实际联调验证了 PostgreSQL 保存与重开任务、点矢量上传、面 Shapefile 与手绘边界、真实 DeepSeek 解析和需求版本保存。PostGIS 样例验证了完整覆盖、部分覆盖、不相交、指定历史边界及任务隔离。用户已在浏览器打开工作台。LLM 独立冒烟可运行 `python -m diagnostics.intent_live_probe`，覆盖坡度、降水插值和模糊任务，结果写入 `outputs/intent-live/`。

空间结果目前是**几何关系**。全区栅格建模还要检查有效像元、NoData、计算所需缓冲区及多瓦片能否补齐覆盖。站点用于插值时，应评价空间分布和外推风险。栅格覆盖登记与此类适用性判断待实现。

工作台按后端状态展示问题初始化或已确认、等待推理。初始化可在同一任务补充和纠正草稿，保留原始问题与补充历史。目标数据和当前研究区为确认必填项。一个任务有一个已应用的研究区，地图上的更换需显式提交，右侧仅显示已应用范围的本任务空间候选。确认绑定具体版本，修改需求或换区后产生新草稿，旧版本仍能按原范围导出。工作流状态和通知待推理模块接入。

结构化时显式提交研究区 ID，并在解析前提供已选区信息。保存需求时固定该版本的边界引用，换区只刷新候选。Edge、PostGIS 和真实 DeepSeek 联调验证了中文坡度任务、选 A 区生成需求、切换 B 区刷新候选、编辑后仍按 A 区导出，以及手绘保存后自动选中。已在关闭 Web 和数据库后校验导出的 `requirement.json` 与 `boundary.geojson`，边界 ID 与几何均对应 A 区。该测试跳过在线底图加载。构建和调试命令见 [工作台说明](frontend/README.md)。

## 开发环境

- PostgreSQL 17.12 + PostGIS 3.7 通过 [Compose](docker/compose.yaml)运行，监听本机 `127.0.0.1:5432`，数据库保存在持久化卷里。连接配置位于 Git 忽略的 `docker/.env`。Python 后端和 QGIS 留在 Windows 本地。
- 知识库使用独立的 AGE 1.7.0 容器和持久化卷，默认通过本机 `5433` 与 PostGIS 的 `5432` 并行运行。Compose 的 `knowledge` 配置启动容器，设置 `GEOWORKFLOW_KNOWLEDGE_BACKEND=age` 后启动后端。YAML 更新后重启后端即可同步。启动方式及离线镜像位置见 [Docker 说明](docker/README.md#启动-age-知识库)。
- 本机 QGIS 4.0.3 安装在 `C:\Program Files\QGIS 4.0.3`，Python 3.12.13。设置 `QT_QPA_PLATFORM=minimal` 后，`bin\qgis_process-qgis.bat --skip-loading-plugins` 已列出 358 个算法，并用 `native:creategrid` 生成 GeoPackage。默认加载插件和独立 PyQGIS 初始化曾崩溃，优先排查 Processing、GDAL 及 `bin\python-qgis.bat`。诊断材料在 `diagnostics/`。

## 工作流推理设计

系统以**求解一个待制备数据需求**为基本操作。初始化阶段已完成根需求的刻画，确认后直接交给策略判断模块。离线开发使用[静态河网需求](examples/reasoning/river-network/requirement.json)和[配套边界](examples/reasoning/river-network/boundary.geojson)，两者通过 `boundary_resource_id` 与 GeoJSON 要素 `id` 关联。目标是输出研究区内的河网线矢量。

| 模块 | 输入 | 输出与职责 |
| --- | --- | --- |
| **数据需求刻画模块** | 候选模型的输入角色、父需求、任务条件和相关知识 | 为每项必要输入形成可独立求解的 `DataRequirement`，记录父需求、模型与输入角色，区分必要条件、偏好和待查信息。例如河网模型的高程输入应有自己的计算范围，范围是否超出目标研究区要有依据。 |
| **数据制备策略判断模块** | 已刻画的需求、建模知识、可用资源及当前约束 | 同时比较已有数据匹配和模型派生，返回可行方案、候选及依据、未解决的输入依赖，或证据不足、无可行方案等结果。适配相当时优先复用已有数据。 |

策略判断找到一个可能产出目标的模型后，由需求刻画为其必要输入生成子需求，子需求再进入策略判断。只有在必要输入落实到可访问数据或可执行的制备方案后，才能把模型派生选为可行方案。某个输入无法满足时，回到上层需求尝试其他候选。已有数据若需要裁剪或转换，记录这些处理步骤。若根需求尚未明确的条件后来会改变决策，可定向补充需求或请求澄清。

首版输出一张能追溯数据来源、模型步骤和决策依据的工作流依赖图。建议按需求和上下文复用已解决的依赖，检测递归路径中的循环，并对展开设置边界。遇到同一关系时，要检查约束和适用上下文是否相容。候选的排序、搜索预算和回退规则留待样例验证时确定。

## 地形知识阶段成果

当前目录收录 33 个工具，包含 QGIS 4.4 栅格地形分析组 17 个、GDAL 的七种 DEM 分析模式及通视工具 8 个、选取的 GRASS GIS 工具 8 个（含原有河网提取）。图谱共有 82 个实体和 132 条输入输出关系。已验证重复同步、图关系和详情读取、从坡度反查四个模型，以及 Edge 中的搜索、输出条件和版本信息展示。

同一数据语义共用概念 ID，端口保留文档原始名称、表示方式、参数条件与来源。坡度的单位、坡向的角度约定、流向编码等在各自端口上表达。工具提供者和执行入口独立记录，因此 QGIS 原生工具和 GDAL 提供者的工具可共用 QGIS Processing 执行环境。推理时先检查必要条件和执行入口的可用性，再将延续上游执行环境作为排序偏好。

河网相关知识已入库 **8 种算法、27 条工具与算法的关联记录**，包含作用阶段、运行模式、调用参数、输出端口和出处。后端用 `GET /api/knowledge/algorithm-uses` 检索，已验证按 `algorithm_id=mfd`、`output_concept_id=river_network_lines` 及两项组合筛选。前端已验证算法搜索和端口条件展示。GRASS 的低坡度证据关联到 `r.watershed` 的具体实现与比较对象。完整上游集水区及缓冲条件关联到 `r.stream.extract` 的高程输入。

本机 QGIS 为 4.0.3。目录标记了本机注册或帮助核验、文档所需较新版本，以及 GRASS 在本机 Processing 未注册等状态。阶段验证限于知识表达、检索和展示，算法执行、适配判断与排序留到案例验证。

## 河网提取离线验证

启用 AGE 后，在项目根目录运行以下命令。脚本直接连接 AGE，输入是静态需求和边界，DEM 作为外部输入叶节点。

```powershell
.\.venv\Scripts\python.exe -m diagnostics.river_network_plan --output outputs/reasoning/river-network-plan.json
```

空资源清单生成三条候选草案。GRASS `r.stream.extract` 采用内部汇流计算模式。QGIS 4.4 有一条从 DEM 直接提取的路径，以及一条分别从 DEM 派生流向、Strahler 河流级序后再提取的路径。各方案最后裁剪到研究区。子需求沿用 `DataRequirement v0.2`，并保留输入端口、编码等属性和依据。

空清单下三条方案均标记缺少 DEM。用测试引用验证了绑定可清除数据阻塞，GRASS 阈值和本机执行入口检查仍保留。当前草案会带出高程输入的上游覆盖条件，DEM 子需求的 `spatial_extent` 仍是通用的范围待确认提示。

## 下一步验收顺序

继续使用同一份静态河网需求和研究区边界，先完成两项离线验证，再加入可用数据。

1. **用模型知识补全待制备数据需求。** 从候选工具和输入端口检索适用条件。例如 `r.stream.extract` 按流域计算时，DEM 子需求应明确覆盖指定出口的完整上游集水区及至少一个像元的缓冲。出口或流域边界缺失时，记录为待确认。河网的交付范围沿用用户指定的研究区。验收产物是带触发条件和证据的结构化 DEM 子需求。
2. **从语义层面推断模型可派生的候选数据。** 结合工具输出端口、算法模式、参数与输入条件描述产物。记录目标语义、表示方式、可预期的属性、成立条件及出处，并标注输入、参数和执行入口的落实状态。例如 `r.stream.extract` 的河网线候选应保留汇流累积阈值的依赖。验收产物是可追溯、带成立条件的派生候选描述。
3. **加入实际可用数据，串联两种策略。** 先用真实 DEM 核查派生路径的输入范围、有效覆盖和工具可用性，再加入已有河网产品，用同一份需求比较直接匹配与模型派生。验收产物是包含候选、决策依据及依赖的结构化策略结果与工作流。
