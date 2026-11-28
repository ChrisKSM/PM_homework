#!/bin/sh
# BE pod — Initiative 워크벤치 조직 프록시 (davis-db-api /rps/organization, /mongodb/team_organizations/{team})
#   GET /api/initiative/org/ping | /teams | /teams/{team}/parts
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

echo "=== BE Initiative 조직 프록시 @ ${REF} ==="
fetch backend/services/initiative_org_service.py services/initiative_org_service.py
fetch backend/routers/initiative_org.py routers/initiative_org.py
fetch backend/tests/test_initiative_org.py tests/test_initiative_org.py
fetch scripts/patch-be-initiative-org-from-github.sh scripts/patch-be-initiative-org-from-github.sh

if grep -q "initiative_org" main.py; then
  echo "  OK  main.py initiative_org (이미 등록)"
else
  python3 - <<'EOF'
block = """
try:
    from routers import initiative_org
    app.include_router(initiative_org.router)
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
EOF
  echo "  +   main.py include_router(initiative_org)"
fi

python3 -c "import sys; sys.path.insert(0, '.'); import routers.initiative_org" && echo "  OK  import routers.initiative_org"

echo ""
echo "Variables 에 VALID_API_KEY (또는 DAVIS_DB_API_KEY) 등록 — Davis InitiativePage 와 같은 키"
echo "  base URL 기본값: https://davis-db-api.apps.axstudio.lge.com (DAVIS_DB_API_BASE_URL 로 변경)"
echo "Next: sh scripts/restart-be-route-port.sh"
echo "      curl -s localhost:8000/api/initiative/org/ping   # configured:true 확인"
echo "      curl -s localhost:8000/api/initiative/org/teams | head -c 300"
echo "=== Done ==="
