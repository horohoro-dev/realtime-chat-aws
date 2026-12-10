# syntax=docker/dockerfile:1

# イメージはタグとダイジェストで固定する。更新は Dependabot（.github/dependabot.yml）が PR にする
FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv

# build と runtime は同じイメージにする。依存のネイティブのライブラリを、動かすのと同じ環境で入れる
FROM public.ecr.aws/lambda/python:3.13.2026.12.06.14-x86_64@sha256:d21666a1361caa6a9f40355ccb0b23187cea6f8ac740257c407a37e074d9d128 AS build

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /build

RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv export --frozen --no-dev --no-emit-project --output-file requirements.txt \
    && uv pip install --python /var/lang/bin/python3 --target /opt/packages --requirement requirements.txt

FROM public.ecr.aws/lambda/python:3.13.2026.12.06.14-x86_64@sha256:d21666a1361caa6a9f40355ccb0b23187cea6f8ac740257c407a37e074d9d128 AS runtime

COPY --from=build /opt/packages ${LAMBDA_TASK_ROOT}
COPY handler.py pages.py webp.py ${LAMBDA_TASK_ROOT}/

# Lambda は USER にかかわらず、権限の小さい利用者で動かす。手元の RIE でも root で動かさない
USER 65534:65534

CMD ["handler.handler"]
