# 本地开发数据库

在项目根目录打开 PowerShell，进入 `docker` 后运行：

```powershell
cd docker
if (-not (Test-Path .env)) { Copy-Item .env.example .env; notepad .env }
docker compose up -d --wait
docker compose ps
```

仅首次启动时复制示例并设置 `POSTGRES_PASSWORD`。本地 `.env` 由 Git 忽略。
若刚安装 Docker Desktop 后当前终端找不到 `docker`，请重新打开 PowerShell。
后端连接 `127.0.0.1:5432`，默认库名和用户均为 `geoworkflow`。
如果端口被占用，在 `.env` 中修改 `POSTGRES_PORT`。
用户、库名和密码由镜像在数据卷首次初始化时使用，已有库的凭据需要通过 SQL 修改。

```powershell
docker compose exec db psql -U geoworkflow -d geoworkflow -c "SELECT PostGIS_Version();"
docker compose logs --tail 50 db
docker compose stop
```

再次运行 `docker compose up -d --wait` 即可继续开发。普通 `docker compose down`
会移除容器并保留数据库卷。容器内存上限为 768 MiB，Docker Desktop 和 WSL 的内存另外计算。

使用下文的 `knowledge` 配置可以同时运行 PostGIS 和 AGE。

[PostGIS 镜像说明](https://hub.docker.com/r/postgis/postgis) · [Compose 服务配置](https://docs.docker.com/reference/compose-file/services/)

## AGE 离线镜像

图查询开发时可复用本机已有的 Docker 镜像归档。归档位于仓库外，大小约 468 MiB（490,868,736 字节）。

- 路径 `E:\CASM\项目\莫干山攻坚\data\age.tar`
- 镜像标签 `apache/age:release_PG17_1.7.0`
- 镜像包含 PostgreSQL 17 和 Apache AGE 1.7.0。已检查归档的 20 个镜像层，其中只有 AGE 扩展初始化脚本，没有项目图数据。需要恢复旧图时，应另找原 PostgreSQL 数据卷或数据库备份。

需要时在 PowerShell 导入，无需重新构建镜像：

```powershell
docker load -i 'E:\CASM\项目\莫干山攻坚\data\age.tar'
```

## 启动 AGE 知识库

在项目根目录执行以下命令。知识库使用独立数据卷和本机端口 `5433`，工作台 PostGIS 使用 `5432`。

```powershell
docker compose --env-file docker/.env -f docker/compose.yaml --profile knowledge up -d --wait db knowledge
$env:GEOWORKFLOW_KNOWLEDGE_BACKEND = 'age'
.\.venv\Scripts\python.exe -m uvicorn geoworkflow.web:app --host 127.0.0.1 --port 8000
```

后端启动时同步 YAML 目录。AGE 保存模型、数据及端口关系，PostgreSQL 保存以同一 ID 关联的详细知识与来源。修改 YAML 后重启后端即可同步。仅使用工作台和 YAML 预览时，可以省略 `knowledge` 配置和环境变量。

停止知识库可在项目根目录执行 `docker compose --env-file docker/.env -f docker/compose.yaml --profile knowledge stop knowledge`。

## AGE 知识检索小实验

在项目根目录运行以下 PowerShell 命令。先按上一节导入离线镜像。实验使用一次性容器和独立数据库，所有表与图样例均在事务结束时回滚。

```powershell
docker run --rm -d --name geoworkflow-age-spike --network none --memory 512m -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=gis_spike apache/age:release_PG17_1.7.0
docker exec geoworkflow-age-spike pg_isready -h 127.0.0.1 -U postgres -d gis_spike
Get-Content -Raw -Encoding UTF8 docker/age-knowledge-spike.sql | docker exec -i geoworkflow-age-spike psql -X -U postgres -d gis_spike -v ON_ERROR_STOP=1
docker stop geoworkflow-age-spike
```

等就绪检查返回 `accepting connections` 后，再执行 SQL。脚本验证从河网线反查模型和输入角色，并用稳定 ID 读取对应的知识、结构化条件与来源。同一条兼容性规则关联模型及两个输入关系。实验数据取自河网知识样例的一个子集，知识表的字段可继续调整。

同一容器也可运行 `docker/age-terrain-spike.sql`。该脚本用坡度和坡向的原生/GDAL 工具验证共享数据概念，并检查输出变体：要求百分比坡度时可筛出 `gdal:slope`，要求以东为零、逆时针的坡向时可筛出 `gdal:aspect`，两项均需要按记录配置参数。脚本完成后回滚。
