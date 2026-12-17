#!/usr/bin/env bash
# Caller setup for the shared main_pipeline.yml jobs (full tests and the backward smoke): the locked
# test environment on the interpreter the job provisioned.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

uv sync --frozen --group test
