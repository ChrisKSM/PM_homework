#!/bin/sh
# BE pod — Initiative 워크벤치: 조직 프록시 + TVPLAT Initiative 생성
#   GET  /api/initiative/org/ping | /teams | /teams/{team}/parts   (davis-db-api /rps/organization, /mongodb/team_organizations)
#   GET  /api/initiative/create/meta        (TV Jira createmeta — TVJIRA_API_TOKEN)
#   POST /api/initiative/create/preflight   (허용 필드 · 허용값 · 필수 필드 · Scope of Change field id)
#   POST /api/initiative/create             (AD 계정 → davis-db-api POST /jira/issue, davis key 없으면 TV Jira Basic)
#   X-API-Key: settings.davis_db_api_key → Variables DAVIS_DB_API_KEY / VALID_API_KEY / REACT_APP_VALID_API_KEY
#
#   curl -fsSL "https://raw.githubusercontent.com/ChrisKSM/PM_homework/cursor/initiative-workbench-724f/scripts/patch-be-initiative-org-from-github.sh" | sh
#
set -e
cd /workspace/project 2>/dev/null || exit 1
REF="${REF:-cursor/initiative-workbench-724f}"
BASE="https://raw.githubusercontent.com/ChrisKSM/PM_homework/${REF}"

if [ ! -f main.py ] || [ ! -d routers ]; then
  echo "ERROR: BE pod 아님 — main.py / routers 필요 (cwd=$(pwd))" >&2
  exit 1
fi

fetch() {
  mkdir -p "$(dirname "$2")"
  curl -fsSL -H "Cache-Control: no-cache" "$BASE/$1" -o "$2"
  echo "  + $2"
}

register_router() {
  if grep -q "routers import $1" main.py; then
    echo "  OK  main.py $1 (이미 등록)"
    return
  fi
  ROUTER="$1" python3 - <<'PY'
import os
name = os.environ["ROUTER"]
block = f"""
try:
    from routers import {name}
    app.include_router({name}.router)
except ImportError:
    pass
"""
src = open("main.py", encoding="utf-8").read()
marker = '\nif __name__ == "__main__":'
if marker in src:
    src = src.replace(marker, "\n" + block + marker, 1)
else:
    src = src.rstrip("\n") + "\n\n" + block
open("main.py", "w", encoding="utf-8").write(src)
PY
  echo "  +   main.py include_router($1)"
}

echo "=== BE Initiative 조직 · 생성 @ ${REF} ==="
fetch backend/services/initiative_org_service.py services/initiative_org_service.py
fetch backend/services/initiative_create_service.py services/initiative_create_service.py
fetch backend/routers/initiative_org.py routers/initiative_org.py
fetch backend/routers/initiative_create.py routers/initiative_create.py
fetch backend/tests/test_initiative_org.py tests/test_initiative_org.py
fetch backend/tests/test_initiative_create.py tests/test_initiative_create.py
fetch scripts/patch-be-initiative-org-from-github.sh scripts/patch-be-initiative-org-from-github.sh

register_router initiative_org
register_router initiative_create

python3 -c "import sys; sys.path.insert(0, '.'); import routers.initiative_org, routers.initiative_create" \
  && echo "  OK  import routers.initiative_org / initiative_create"

echo ""
echo "Variables 에 VALID_API_KEY (또는 DAVIS_DB_API_KEY) 등록 — Davis InitiativePage 와 같은 키"
echo "  base URL 기본값: https://davis-db-api.apps.axstudio.lge.com (DAVIS_DB_API_BASE_URL 로 변경)"
echo "Initiative 생성: TVJIRA_API_TOKEN 이 있으면 createmeta 사전 검증 (없어도 생성은 동작)"
echo "  생성 기본 = BE TVJIRA_API_TOKEN (끄려면 INITIATIVE_CREATE_TOKEN_MODE=false → AD ID/비밀번호만)"
echo "Next: sh scripts/restart-be-route-port.sh"
echo "      curl -s localhost:8000/api/initiative/org/ping           # configured:true"
echo "      curl -s localhost:8000/api/initiative/create/meta | head -c 300   # meta.available:true"
echo "=== Done ==="
