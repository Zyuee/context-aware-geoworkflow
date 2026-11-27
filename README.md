# 地理空间工作流构建原型

当前按模块逐步开发，首先实现自然语言问题结构化的契约与服务边界。尚未接入真实大模型，不包含规则模拟的意图理解。推理与执行模块暂仅定义边界。

## 目录

```text
geoworkflow/
  contracts/    模块交接数据结构（目前为问题结构 v0.1）
  intent/       意图理解提示词、生成器接口、校验服务
  reasoning/    工作流推理接口，算法待讨论
  execution/    提交执行接口，通过外部 QGIS 环境执行
  resources/    数据、模型和知识访问预留位置
  storage/      PostgreSQL/PostGIS 持久化预留位置
frontend/       前端预留位置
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

意图理解通过 `IntentService(generator).understand(text)` 调用。生成器实现 `generate(instructions, user_text, schema)` 并返回 JSON 字符串。服务负责结构校验、状态一致性和用户原文引用检查；语义正确性仍需评估。服务商已指定 DeepSeek，agent 框架和联网适配器待实现，不会自动访问网络。

## LLM 配置

本机配置保存在 `config/llm.local.toml`，包含用户指定的 provider、base_url、model 与本地密钥。该文件已加入 Git 忽略规则。可提交的无密钥模板为 `config/llm.example.toml`。当前仅保存配置，尚未接入配置读取和网络调用，模型名称与服务可用性未验证。

## 部署方向

数据库采用 Docker 中的单一 PostgreSQL 实例，拟配置 AGE、PostGIS，按需加入 pgvector；具体版本与扩展共存仍待验证。Python 业务环境及 QGIS 保持本地运行。容器尚未配置或启动。

问题包含目标数据、任务条件、来源说明和澄清项。未知属性保持缺省；`ready_for_reasoning` 仅表示可交给推理，并不表示数据已绑定或流程可执行。字段为初始草案，可随讨论调整。

详见 [开发交接](DEVELOPMENT_HANDOFF.md) 与 [科研交接](RESEARCH_HANDOFF.md)。

## Git 管理

项目使用本地 Git 管理源码、配置模板、样例、测试和交接文档。`.venv`、本地密钥配置、缓存及诊断生成物不纳入版本控制。尚未配置远程仓库。

修改后先用 `git status` 和 `git diff` 检查，再按功能提交。配置示例不填写密钥，实际密钥只保存在忽略的本地配置中。
