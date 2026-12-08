#!/bin/bash
# w36.sh: week 36's kit (AWS Emulator vs real AWS).
#   bash w36.sh venv          .venv with boto3 + certifi for the kit's Python (Python 3 from python.org)
#   bash w36.sh build         the AWS Emulator image from AWS's own Dockerfile (Apple silicon package), tag
#                             aws-emulator:emu36, and its version into probe/emulator-version.txt
#   bash w36.sh up            a fresh emulator container (in memory, nothing kept) on 127.0.0.1:9297, resource
#                             endpoints on 127.0.0.1:9298-9357, telemetry off; waits for its health check
#   bash w36.sh down          stops it (everything it held is gone)
#   bash w36.sh logs          the emulator's log (last 200 lines)
#   bash w36.sh probe emu     the emulator probe (creates nothing on AWS)
#   bash w36.sh probe deployer the emulator with a copy of emu-agent as the deployer (after: bash w36.sh up)
#   bash w36.sh probe real    as emu-agent on real AWS: guardrails, then our reference stack deployed, checked,
#                             deleted
#   bash w36.sh setup         the runs' Claude Code, the agents' aws/boto3/pytest, a real-AWS check, your Max sign-in
#   bash w36.sh runs [n]      the agent runs until each lane has n (runs 1 = the kit probe; default 3)
#   bash w36.sh trail         CloudTrail for finished runs (15 min after each ends), then the summary
#   bash w36.sh sweep         delete every emu36-* thing left on real AWS
#   bash w36.sh check <run> | redo <run> | usage | summary     (see emu36.py)
# Real AWS keys live only in ~/.config/coderlog/w36/ (never in ~/.aws, never printed).
cd "$(dirname "$0")" || exit 1
NAME=emu36
IMAGE=${W36_IMAGE:-aws-emulator:emu36}   # W36_IMAGE picks another build (e.g. with Lambda runtimes added)
PORT=9297
RANGE=9298-9357
PY=.venv/bin/python

need_docker() {
  if ! docker info >/dev/null 2>&1; then
    open -ga Docker 2>/dev/null || { command -v orb >/dev/null && orb start >/dev/null 2>&1; }
    for _ in $(seq 1 45); do docker info >/dev/null 2>&1 && return 0; sleep 2; done
    echo "Docker isn't running. Start Docker Desktop and try again." >&2; exit 1
  fi
}

case "$1" in
  venv)
    [ -x "$PY" ] || python3 -m venv .venv || exit 1
    "$PY" -m pip install -q --upgrade pip >/dev/null
    "$PY" -m pip install -q boto3 certifi && "$PY" -c "import boto3, certifi; print('venv ok, boto3', boto3.__version__)"
    ;;
  build)
    need_docker
    mkdir -p probe
    docker build --pull -t "$IMAGE" -f "emulator/${W36_DOCKERFILE:-Dockerfile}" emulator || exit 1
    {
      echo "built $(date -u +%Y-%m-%dT%H:%M:%SZ) as $IMAGE from emulator/${W36_DOCKERFILE:-Dockerfile}"
      docker run --rm --entrypoint rpm "$IMAGE" -q aws-emulator 2>&1
      docker image inspect "$IMAGE" --format 'image {{.Id}}'
    } | tee -a probe/emulator-version.txt
    ;;
  up)
    need_docker
    docker rm -f "$NAME" >/dev/null 2>&1
    mkdir -p "$HOME/.aws/emulator"
    rm -f "$HOME/.aws/emulator/$PORT/ca.pem"
    docker run -d --rm --name "$NAME" --memory=2g --memory-swap=2g \
      -p 127.0.0.1:$PORT:$PORT -p 127.0.0.1:$RANGE:$RANGE -e EMULATOR_LISTENER_PORT_RANGE=$RANGE \
      -e HOME="$HOME" -v "$HOME/.aws/emulator:$HOME/.aws/emulator" \
      "$IMAGE" -p $PORT --telemetry off >/dev/null || exit 1
    for _ in $(seq 1 60); do
      if [ -f "$HOME/.aws/emulator/$PORT/ca.pem" ] && \
         curl -s --cacert "$HOME/.aws/emulator/$PORT/ca.pem" "https://127.0.0.1:$PORT/__admin/health" >/dev/null; then
        echo "emulator up on https://127.0.0.1:$PORT ($(curl -s --cacert "$HOME/.aws/emulator/$PORT/ca.pem" \
          "https://127.0.0.1:$PORT/__admin/health" | head -c 200))"
        exit 0
      fi
      sleep 1
    done
    echo "emulator did not answer in 60 s; log:" >&2; docker logs --tail 60 "$NAME" >&2; exit 1
    ;;
  down)
    docker stop "$NAME" >/dev/null 2>&1 && echo "emulator stopped" || echo "emulator was not running"
    ;;
  logs)
    docker logs --tail 200 "$NAME" 2>&1
    ;;
  probe)
    [ -x "$PY" ] || { echo "run: bash w36.sh venv" >&2; exit 1; }
    shift
    if command -v caffeinate >/dev/null; then exec caffeinate -i "$PY" probe36.py "$@"; fi
    exec "$PY" probe36.py "$@"
    ;;
  setup|runs|trail|sweep|check|redo|usage|summary)
    [ -x "$PY" ] || { echo "run: bash w36.sh venv" >&2; exit 1; }
    [ "$1" = runs ] && need_docker
    if command -v caffeinate >/dev/null; then exec caffeinate -i "$PY" emu36.py "$@"; fi
    exec "$PY" emu36.py "$@"
    ;;
  *)
    sed -n '2,20p' "$0"; exit 1
    ;;
esac
