# QuantLab

QuantLab 是面向美股和 ETF 的个人量化交易平台，采用本地 Monorepo 开发模式。

## 开发路线

Research → Backtest → Paper Trading → Live Trading

实盘交易默认关闭；本项目初始化阶段不包含策略、回测引擎、券商适配器或业务数据库表。

## 项目结构

```text
backend/       FastAPI 应用与业务 API
quant_core/    与 Web/API/券商无关的量化核心逻辑
frontend/      React + TypeScript 前端
tests/         单元测试与集成测试
docs/          技术文档
scripts/       Windows PowerShell 开发脚本
configs/       非敏感配置模板
storage/       本地数据文件（不纳入 Git）
```

## 开发环境

- Windows 10+
- Python 3.12+
- PowerShell
- Docker Desktop（WSL2 后端）
- Git

## 初始化虚拟环境

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

如需使用本地环境变量，复制 `.env.example` 为 `.env`；`.env` 不应提交到 Git。

## 质量检查

```powershell
pytest
ruff check .
mypy quant_core backend
```

当前初始化阶段没有业务测试，因此上述命令是否可运行取决于本地依赖是否已经安装。

## 安全边界

- 不在仓库中保存真实 API 密钥、密码或账户信息。
- 不开启实盘交易，不自动提交真实订单。
- 所有数据库 schema 变更必须通过 Alembic。
- 所有时间戳统一使用 UTC；美股交易时段使用 `America/New_York`。

更多约束见 [AGENTS.md](AGENTS.md)。
