FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm

# Atkinson Hyperlegible draws every text on screen. DejaVu stays for the symbols it lacks.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg graphviz fontconfig fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY fonts/ /usr/share/fonts/truetype/atkinson-hyperlegible/
RUN fc-cache -f

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.12.19 \
    && uv export --frozen --no-dev --no-emit-project -o requirements.txt \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir awslambdaric==4.2.3

COPY src/video_guide ./video_guide
# The prompt loader looks two levels above the package: /app/video_guide reads /prompts.
COPY prompts/ /prompts/
# The catalog of settings is video/src/settings.json, outside this build context: the stack passes
# video/src/ as the build context named catalog. The catalog reader looks in /video/src.
COPY --from=catalog settings.json /video/src/settings.json
COPY spikes/render_handler.py ./
ENV PYTHONPATH=/app
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["render_handler.handler"]
