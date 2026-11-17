# The Render Lambda: Remotion with Chrome Headless Shell on the AWS Node base image (Amazon Linux 2023, x86_64).
# Built from the repository root, which .dockerignore narrows to the workspace manifests and video/.
FROM public.ecr.aws/lambda/nodejs:24

# Chrome Headless Shell's libraries on Amazon Linux 2023 (remotion.dev/docs/miscellaneous/linux-dependencies).
# Remotion downloads its own Amazon Linux build of the browser, which works with this glibc.
RUN dnf install -y mesa-libgbm libX11 libXrandr libdrm libXdamage libXfixes libxkbcommon dbus-libs \
        libXcomposite alsa-lib nss dbus pango cups-libs at-spi2-core atk at-spi2-atk \
    && dnf clean all

WORKDIR ${LAMBDA_TASK_ROOT}
RUN npm install --global pnpm@11.21.0
# Every workspace manifest, so the frozen lockfile installs only the video package.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY infra/package.json infra/
COPY web/package.json web/
COPY video/package.json video/
RUN pnpm install --frozen-lockfile --prod --filter video

COPY video/ video/
# From the task root, where Lambda also starts: Remotion keeps the browser under the nearest
# package.json's node_modules/.remotion, so the build and the render must agree on it.
RUN node video/lambda/build.mjs

# Chrome writes its profile under HOME, and only /tmp is writable on Lambda.
ENV HOME=/tmp
CMD ["video/lambda/render.handler"]
