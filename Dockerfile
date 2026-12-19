# 専門家 AI（Claude Code / Codex）の CLI。どちらも単体で動くバイナリなので、それだけを最終のイメージに写す
FROM node:22-slim AS clis
ARG CLAUDE_CODE_VERSION=2.1.353
ARG CODEX_VERSION=0.179.0
RUN npm install -g --prefix /opt/clis --no-fund --no-audit \
      @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} @openai/codex@${CODEX_VERSION} \
 && mkdir -p /opt/bin \
 && cp "$(readlink -f /opt/clis/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe)" /opt/bin/claude \
 && cp "$(find /opt/clis/lib/node_modules/@openai -path '*/vendor/*/bin/codex' -type f | head -1)" /opt/bin/codex \
 && /opt/bin/claude --version && /opt/bin/codex --version

FROM python:3.12-slim
COPY --from=clis /opt/bin/ /usr/local/bin/
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# 専門家 AI の答えを待つ間（最大 150 秒）もリクエストを切らないよう、timeout はそれより長くする
CMD ["gunicorn", "-b", "0.0.0.0:8000", "--workers", "2", "--threads", "8", "--timeout", "200", "app:app"]
