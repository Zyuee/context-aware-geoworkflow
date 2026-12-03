# 本地建模工作台

前端使用 Vue 3、Vite 和 Leaflet。FastAPI 提供构建后的网页和 API，数据库仍由 Docker Compose 启动。

## 启动

在项目根目录的 PowerShell 中执行。首次使用先按 [数据库说明](../docker/README.md) 创建 `docker/.env`。

```powershell
docker compose --env-file docker/.env -f docker/compose.yaml up -d --wait
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt
npm --prefix frontend ci
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn geoworkflow.web:app --host 127.0.0.1 --port 8000
```

访问 <http://127.0.0.1:8000>。修改前端时，可以在另一个终端运行 `npm --prefix frontend run dev`。打开 Vite 给出的地址，`/api` 会代理到本地 FastAPI。普通试用只需运行已构建的网页和后端。解析使用 `config/llm.local.toml`，在线底图来自 OpenStreetMap。

顶部 **Knowledge library** 打开只读知识库。可以按数据名称、工具名称或提供者搜索，也可以点击节点和连线查看端口、参数、执行入口及来源。目录合并了[河网知识](../examples/reasoning/river-network/knowledge.yaml)和[地形知识](../config/structures/terrain_knowledge.yaml)。页面顶部标识当前从 AGE 或 YAML 读取。使用 AGE 时修改 YAML 后重启后端同步。使用 YAML 预览时重新进入页面即可查看修改。

## 本阶段使用方式

- 在中间填写任务名和问题后创建任务。任务名可省略，系统会分配简短名称。左侧只显示任务名称，可切换任务或折叠列表。打开任务后可用 **Rename** 改名。
- 右侧用 **Upload data** 登记 GeoJSON 或包含 Shapefile 和 `.prj` 的 ZIP。资源名称默认取文件名，去掉扩展名。候选面数据可通过 **Use as area** 提议作为研究区，也可以上传边界或手绘。
- 一个任务只有一个当前研究区。新边界先预览，可填写范围名称，再通过 **Update study area** 应用。右侧只列该范围内的本任务空间候选，点和线标记为相交，面可标记完整或部分覆盖。点击候选可在地图上定位。
- **Structure question** 生成第一版草稿。没有目标数据或研究区时，页面显示已有内容和缺项。在同一任务提交补充说明会更新现有草稿，原始问题和补充历史保留。重复说明不新增版本。
- 补齐必填项并解决阻塞问题后可点击 **Confirm requirement**，任务进入等待推理。如果之后修改草稿或应用新研究区，需重新确认新版本，早期确认版本保留。工作流推理留待后续接入。
- 结果卡按目标名称显示，点击标题可展开详情。离线调试可通过 API `GET /api/tasks/{task_id}/requirements/{version}/export` 导出指定版本。解压后有 `requirement.json`，如果该版本使用了研究区，还会有 `boundary.geojson`。GeoJSON 要素的 `id` 与需求中的 `spatial_extent.boundary_resource_id` 对应。

离线校验时，从项目根目录运行 `.\.venv\Scripts\python.exe -m geoworkflow validate <解压目录>/requirement.json`，即可读取结构化输入。边界可直接从配套 GeoJSON 读取。需求中其他资源 ID 仍是索引，完整资源文件需要另准备。工作流推理、代码生成和执行留待后续接入。
