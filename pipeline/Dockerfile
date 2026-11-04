FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg graphviz fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.12.19 \
    && uv export --frozen --no-dev --no-emit-project -o requirements.txt \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir awslambdaric==4.2.3

COPY src/video_guide ./video_guide
COPY spikes/render_handler.py ./
ENV PYTHONPATH=/app
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["render_handler.handler"]
