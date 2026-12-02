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

## 本阶段使用方式

- 在中间填写任务名和问题后创建任务。任务名可省略，系统会分配简短名称。左侧只显示任务名称，可切换任务或折叠列表。打开任务后可用 **Rename** 改名。
- 右侧上传 GeoJSON 或包含 Shapefile 和匹配 `.prj` 的 ZIP。普通点、线、面可以显示，面矢量可从研究区下拉框选用。手绘并保存时会立即选中该边界。
- 选区后，PostGIS 查询当前任务已上传的空间候选，显示完整或部分几何覆盖。点击资源可在地图定位。查询 API 支持显式传入本任务的边界 ID。
- 点击 **Structure question** 将当前选择提交给后端。结果卡可编辑并保存新版本。换区会刷新候选，并提示已保存版本仍使用原边界。
- 结果卡按目标名称显示，点击标题可展开详情。离线调试可通过 API `GET /api/tasks/{task_id}/requirements/{version}/export` 导出指定版本。解压后有 `requirement.json`，如果该版本使用了研究区，还会有 `boundary.geojson`。GeoJSON 要素的 `id` 与需求中的 `spatial_extent.boundary_resource_id` 对应。

离线校验时，从项目根目录运行 `.\.venv\Scripts\python.exe -m geoworkflow validate <解压目录>/requirement.json`，即可读取结构化输入。边界可直接从配套 GeoJSON 读取。需求中其他资源 ID 仍是索引，完整资源文件需要另准备。工作流推理、代码生成和执行留待后续接入。
