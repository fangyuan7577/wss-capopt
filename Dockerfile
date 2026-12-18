# syntax=docker/dockerfile:1
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 系统依赖（highspy 为 wheel，无需编译器；如需 CBC 求解器可另装）
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src

# 默认安装核心 + 完整优化/可视化依赖
RUN pip install --upgrade pip \
    && pip install ".[full,viz]"

# 样例数据（可选）
COPY data ./data

EXPOSE 8501

# 默认启动看板
CMD ["streamlit", "run", "src/wss_capopt/viz/dashboard.py", "--server.address=0.0.0.0", "--server.port=8501"]
