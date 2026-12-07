# syntax=docker/dockerfile:1

# イメージはタグとダイジェストで固定する。更新は Dependabot（.github/dependabot.yml）が PR にする
FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv

# ffmpeg は、公式のソースの tar を取ってきて、LGPL のライブラリと機能だけでビルドする（--enable-gpl と --enable-nonfree を付けない）。
# OpenSSL 3（Apache-2.0）を使うので --enable-version3 を付け、LGPL v3 のビルドになる。
# runtime と同じイメージでビルドし、runtime に入っている OpenSSL と zlib に動的にリンクする
FROM public.ecr.aws/lambda/python:3.13.2026.12.06.14-x86_64@sha256:d21666a1361caa6a9f40355ccb0b23187cea6f8ac740257c407a37e074d9d128 AS ffmpeg

RUN dnf install -y diffutils findutils gawk gcc make openssl-devel pkgconf-pkg-config tar xz zlib-devel \
    && dnf clean all

WORKDIR /build

# ffmpeg 9.0.3。版を変えるときは、URL と、取ってきた tar の SHA-256 をいっしょに変える。
# チェックサムが合わなければ、ビルドが失敗する
ADD --checksum=sha256:ca9648b3add91f598ae8fecdddc18d8e58adc210efff22fd14a3ed39664aa7da \
    https://ffmpeg.org/releases/ffmpeg-9.0.3.tar.xz ffmpeg.tar.xz

RUN mkdir src && tar -xJf ffmpeg.tar.xz -C src --strip-components=1

WORKDIR /build/src

# 読む形式は mov（MP4、QuickTime）だけ、書く形式は PNG の標準出力だけにする。
# 1コマを切り出すだけなので、アセンブラでの高速化（nasm が要る）は使わない
RUN ./configure \
        --prefix=/opt/ffmpeg \
        --disable-debug \
        --disable-doc \
        --disable-ffplay \
        --disable-ffprobe \
        --disable-x86asm \
        --disable-devices \
        --disable-demuxers \
        --enable-demuxer=mov \
        --disable-muxers \
        --enable-muxer=image2pipe \
        --disable-encoders \
        --enable-encoder=png \
        --enable-openssl \
        --enable-version3 \
        --enable-zlib \
    && make -j"$(nproc)" \
    && make install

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

# ffmpeg の層を、依存とコードの層より前に置く。コードだけを変えたときは、ffmpeg の層をキャッシュから使う
COPY --from=ffmpeg /opt/ffmpeg/bin/ffmpeg /opt/ffmpeg/bin/ffmpeg
ENV FFMPEG_PATH=/opt/ffmpeg/bin/ffmpeg

COPY --from=build /opt/packages ${LAMBDA_TASK_ROOT}
COPY handler.py frames.py webp.py ${LAMBDA_TASK_ROOT}/

# Lambda は USER にかかわらず、権限の小さい利用者で動かす。手元の RIE でも root で動かさない
USER 65534:65534

CMD ["handler.handler"]
