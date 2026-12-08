# syntax=docker/dockerfile:1

# イメージはタグとダイジェストで固定する。更新は Dependabot（.github/dependabot.yml）が PR にする
FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv

# OpenH264 と ffmpeg は runtime と同じイメージでビルドし、runtime に入っている zlib と libstdc++ に動的にリンクする
FROM public.ecr.aws/lambda/python:3.13.2026.12.06.14-x86_64@sha256:d21666a1361caa6a9f40355ccb0b23187cea6f8ac740257c407a37e074d9d128 AS toolchain

RUN dnf install -y diffutils findutils gawk gcc gcc-c++ make nasm pkgconf-pkg-config tar xz zlib-devel \
    && dnf clean all

# H.264 のエンコーダーは、Cisco の OpenH264（BSD-2-Clause）をソースからビルドして使う。
# ソースからビルドしたものは、Cisco が配るバイナリと違い、Cisco の H.264 の特許のライセンスの対象にならない。
FROM toolchain AS openh264

# OpenH264 2.7.0。版を変えるときは、タグと、そのタグのコミットの SHA をいっしょに変える。
# 取ってきたコミットが合わなければ、ビルドが失敗する
ADD --checksum=1bca62311e447fd9c39fc93de2c4b96cd5ce971c \
    https://github.com/cisco/openh264.git?tag=v2.7.0 /build/openh264

WORKDIR /build/openh264

RUN make -j"$(nproc)" OS=linux ARCH=x86_64 PREFIX=/opt/openh264 install-static

# ffmpeg は、公式のソースの tar を取ってきて、LGPL のライブラリと機能だけでビルドする（--enable-gpl と --enable-nonfree を付けない）。
# 手元のファイルだけを読み書きするので、ネットワークの機能は外す
FROM toolchain AS ffmpeg

WORKDIR /build

# ffmpeg 9.0.3。版を変えるときは、URL と、取ってきた tar の SHA-256 をいっしょに変える。
# チェックサムが合わなければ、ビルドが失敗する
ADD --checksum=sha256:ca9648b3add91f598ae8fecdddc18d8e58adc210efff22fd14a3ed39664aa7da \
    https://ffmpeg.org/releases/ffmpeg-9.0.3.tar.xz ffmpeg.tar.xz

RUN mkdir src && tar -xJf ffmpeg.tar.xz -C src --strip-components=1

COPY --from=openh264 /opt/openh264 /opt/openh264

WORKDIR /build/src

# 読む形式は mov（MP4、QuickTime）だけにする。書く形式は MP4 と、サムネイルの1コマを渡す PNG の標準出力にし、
# エンコーダーは OpenH264、ffmpeg の aac、png だけにする。
# 利用者が上げた動画を読むので、デコーダーも、スマートフォンとカメラの MP4 と QuickTime で使うものだけにする。
# lavfi の入力（テスト用の映像と音声）と、mov を書く機能は、テストで動画を作るために残す。
# lavfi の映像は wrapped_avframe の形で渡るので、そのデコーダーも入れる。
# OpenH264 は静的にリンクするので、実行するイメージには OpenH264 のライブラリを入れなくてよい
RUN PKG_CONFIG_PATH=/opt/openh264/lib/pkgconfig ./configure \
        --prefix=/opt/ffmpeg \
        --pkg-config-flags=--static \
        --disable-autodetect \
        --disable-debug \
        --disable-doc \
        --disable-ffplay \
        --disable-network \
        --disable-devices \
        --enable-indev=lavfi \
        --disable-demuxers \
        --enable-demuxer=mov \
        --disable-muxers \
        --enable-muxer=mp4 \
        --enable-muxer=mov \
        --enable-muxer=image2pipe \
        --disable-decoders \
        --enable-decoder=h264 \
        --enable-decoder=hevc \
        --enable-decoder=mpeg4 \
        --enable-decoder=prores \
        --enable-decoder=aac \
        --enable-decoder=alac \
        --enable-decoder=mp3 \
        --enable-decoder=pcm_s16le \
        --enable-decoder=pcm_s16be \
        --enable-decoder=pcm_s24le \
        --enable-decoder=pcm_f32le \
        --enable-decoder=wrapped_avframe \
        --disable-encoders \
        --enable-encoder=aac \
        --enable-encoder=png \
        --enable-libopenh264 \
        --enable-encoder=libopenh264 \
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

FROM public.ecr.aws/lambda/python:3.13.2026.12.06.14-x86_64@sha256:d21666a1361caa6a9f40355ccb0b23187cea6f8ac740257c407a37e074d9d128 AS base

# ffmpeg の層を、依存とコードの層より前に置く。コードだけを変えたときは、ffmpeg の層をキャッシュから使う
COPY --from=ffmpeg /opt/ffmpeg/bin/ffmpeg /opt/ffmpeg/bin/ffprobe /opt/ffmpeg/bin/
ENV FFMPEG_PATH=/opt/ffmpeg/bin/ffmpeg

# テストを、実際に使う ffmpeg で動かすイメージ（docker build --target test）。ECR には登録しない。
# Lambda の入口（RIE）を通さずに、docker run の引数のコマンドを動かす
FROM base AS test

RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv \
    uv sync --frozen --no-install-project --python /var/lang/bin/python3

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY pyproject.toml ./
COPY *.py ./
COPY tests/ tests/

# OpenH264 を持つ ffmpeg がないときに、テストを飛ばさずに失敗させる（tests/conftest.py）
ENV COMPRESS_VIDEO_REQUIRE_FFMPEG=1

USER 65534:65534

ENTRYPOINT []
CMD ["pytest", "-p", "no:cacheprovider"]

FROM base AS runtime

COPY --from=build /opt/packages ${LAMBDA_TASK_ROOT}
COPY handler.py compress.py frames.py webp.py ${LAMBDA_TASK_ROOT}/

# Lambda は USER にかかわらず、権限の小さい利用者で動かす。手元の RIE でも root で動かさない
USER 65534:65534

CMD ["handler.handler"]
