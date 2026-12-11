# === Base Stage ==================================================================================

FROM python:3.12-slim AS base

ARG EXTRAS=""

RUN apt update && apt install curl libx11-6 libglu1-mesa-dev libxrender1 libgl1 libglx-mesa0 xvfb iputils-ping tk libicu-dev -y

RUN pip install --upgrade pip && pip install uv==0.13.4

WORKDIR /app

COPY ../../pyproject.toml ../../uv.lock /app/
COPY README.md /app/

RUN mkdir -p /app/src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}
RUN touch /app/src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}/__init__.py

# Comma-separated names (for example: hps,pim). Each name maps to the ansys-saf-sdk core-<name> extra.
RUN if [ -n "$EXTRAS" ]; then \
      set -- $(echo "$EXTRAS" | tr ',' ' '); \
      sdk_extras=""; \
      for extra in "$@"; do \
        if [ -n "$sdk_extras" ]; then sdk_extras="${sdk_extras},core-${extra}"; else sdk_extras="core-${extra}"; fi; \
      done; \
      if [ -n "$sdk_extras" ]; then uv add --no-sync "ansys-saf-sdk[${sdk_extras}]"; fi; \
      uv lock; \
    fi

RUN uv sync --frozen --no-default-groups

RUN rm -rf /root/.cache/pip/* /dist /var/lib/apt/lists/*

# Directory required by pyHPS
RUN mkdir -p /.ansys/hps
RUN chmod -R 777 /.ansys/hps

# === API Stage ===================================================================================

FROM base AS solution_api

COPY ../../src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}/ /app/src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}/

ENTRYPOINT uv run --no-sync python -m uvicorn ansys.saf.glow.api:app --host $GLOW_API_HOST --port $GLOW_API_PORT --root-path $GLOW_API_PATH_PREFIX --workers ${GLOW_API_NUMBER_OF_WORKERS:-8}

# === UI Stage ====================================================================================

FROM base AS solution_ui

RUN uv sync --frozen --no-default-groups --group ui
RUN uv pip install waitress

COPY ../../src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}/ /app/src/{{ cookiecutter.__solution_namespace_path }}/{{ cookiecutter.__solution_module_name }}/

ENTRYPOINT uv run --no-sync python -m waitress --host $GLOW_UI_HOST --port $GLOW_UI_PORT --url-prefix $GLOW_UI_PATH_PREFIX ansys.saf.glow.ui:app

# === App Stage (merges API and UI into one container) ==============================================

FROM {{ "solution_ui" if cookiecutter.__ui_framework != "none" else "solution_api" }} AS solution_app

RUN apt update && apt install supervisor tini -y && rm -rf /var/lib/apt/lists/*

ENV PATH="/app/.venv/bin:$PATH"

COPY deployments/supervisord.conf /etc/supervisor/conf.d/supervisord.conf
COPY deployments/healthcheck.sh /app/healthcheck.sh
RUN chmod +x /app/healthcheck.sh

ENTRYPOINT ["tini", "--", "/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
