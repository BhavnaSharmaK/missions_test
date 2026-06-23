# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#
#   Global Defaults
#
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
# For the list of packages already included, check rockylinux/rockylinux:9-minimal
# Image documentation: https://github.com/shipt/base-images/tree/main/dockerfiles/rockylinux
ARG EXTRA_SYS_PACKAGES=""

ARG PROJECT_NAME=espresso-ai  # TODO-ESPRESSO: Update with your project/repo name
ARG PY_ROOT_MODULE=app

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#
#   Base Layer
#
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

FROM pkg.harness.io/p7nidaektwegp3qiqixe1a/devops/rockylinux:nonroot AS base

# In case additional packages are needed
# Uncomment the following line 👇🏽 and add them to EXTRA_SYS_PACKAGES 👆🏽

# USER root
# ARG EXTRA_SYS_PACKAGES

# # System deps
# RUN microdnf -y --setopt=install_weak_deps=0 update && \
#     microdnf -y --setopt=install_weak_deps=0 install ${EXTRA_SYS_PACKAGES} && \
#     microdnf clean all && \
#     rm -rf /var/cache/dnf /var/log/dnf.* /var/log/hawkey.log
# USER nonroot

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#
#   Builder Layer
#
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

FROM base AS builder
USER root

ARG PROJECT_NAME
ARG PY_ROOT_MODULE
ARG UV_INDEX_SHIPT_HARNESS_USERNAME
ARG UV_INDEX_SHIPT_HARNESS_PASSWORD

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN curl https://mise.run | sh

# Environment essentials
ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PROJECT_HOME=/opt/${PROJECT_NAME} \
    VIRTUAL_ENV=/opt/${PROJECT_NAME}/.venv \
    PATH="/root/.local/bin:/opt/${PROJECT_NAME}/.venv/bin:$PATH" \
    UV_LINK_MODE=copy \
    UV_CONCURRENT_DOWNLOADS=5 \
    MISE_INSTALLS_DIR=/opt

WORKDIR ${PROJECT_HOME}

# No source code here
COPY mise.toml pyproject.toml uv.lock log_config.json ./

RUN mise trust && mise install

RUN mise run setup:venv

# Copy source after deps to preserve caching
COPY ${PY_ROOT_MODULE} ${PY_ROOT_MODULE}/
USER nonroot

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#
#   Runtime Layer (prod)
#
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

FROM base AS prod
USER root
ARG PROJECT_NAME
ARG PY_ROOT_MODULE

# Minimal env in runtime
ENV PROJECT_HOME=/opt/${PROJECT_NAME} \
    VIRTUAL_ENV=/opt/${PROJECT_NAME}/.venv \
    PATH="/opt/${PROJECT_NAME}/.venv/bin:$PATH" \
    PROMETHEUS_MULTIPROC_DIR=/tmp

WORKDIR ${PROJECT_HOME}

# Copy python and venv from base
COPY --from=builder /opt/python /opt/python/
COPY --from=builder --chown=nonroot:nonroot ${VIRTUAL_ENV} ${VIRTUAL_ENV}/

# Copy only what's needed at runtime
COPY --from=builder --chown=nonroot:nonroot "${PROJECT_HOME}/${PY_ROOT_MODULE}" ${PY_ROOT_MODULE}/
# Copy over pyproject.toml - used to retrieve app name / version
COPY --from=builder ${PROJECT_HOME}/pyproject.toml ${PROJECT_HOME}/uv.lock ${PROJECT_HOME}/log_config.json ./

# Copy python majorversion from .tools that was read in builder
# symlink it to python agnostic site and set that to PYTHONPATH
COPY --from=builder /py_version /py_version
RUN PY_VER_MAJOR="$(cat /py_version)" && \
    echo "Using Python ${PY_VER_MAJOR}" && \
    ln -sf "/opt/${PROJECT_NAME}/.venv/lib/python${PY_VER_MAJOR}/site-packages" \
    "/opt/${PROJECT_NAME}/.venv/lib/site-packages"
ENV PYTHONPATH=/opt/${PROJECT_NAME}/.venv/lib/site-packages

# If you need a volume mount, uncomment the following line
# RUN mkdir -p /path-to-volume-mount && chown nonroot:nonroot /path-to-volume-mount

USER nonroot

# Run as FastAPI:  uvicorn app.agent.google.serve.fastapi_app:app --host 0.0.0.0 --port 8000
# Run as A2A:      uvicorn app.agent.google.serve.a2a_app:app --host 0.0.0.0 --port 8000
# Run as ADK Web:  uvicorn app.agent.google.serve.web_app:app --host 0.0.0.0 --port 8000
#   Caveat: ADK Web UI is experimental and uses an in-memory session store.
#   Do not ship to staging or production without swapping in a backed
#   session store and a real frontend (see README "Production Notes").
# CMD/ENTRYPOINT is intentionally omitted; the deployment chooses via infraspec.yaml.
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
