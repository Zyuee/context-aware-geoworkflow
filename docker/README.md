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

将来可以单独运行 AGE 实例做实验。如果要在同一个数据库内使用 AGE，需要为同一 PostgreSQL
主版本准备包含 PostGIS 和 AGE 的镜像，再通过数据库迁移启用扩展。开发库的表结构宜由
可重复执行的迁移维护，需要保留的样例数据可另写导入脚本。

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

独立运行 AGE 实验时，可使用单独的数据卷和本机端口 `5433`，与当前 PostGIS 的 `5432` 并行。
