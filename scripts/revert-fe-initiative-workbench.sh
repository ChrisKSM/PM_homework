#!/bin/sh
# FE pod — Initiative 워크벤치 패치 되돌리기 (patch-fe-initiative-workbench-from-github.sh 이전 상태)
#   App.tsx / Sidebar.tsx → base 커밋 버전 (현재 파일은 *.bak-initiative 로 백업)
#   워크벤치 신규 파일 삭제 · FE pod 에 잘못 받은 BE 파일 정리 · npm run build
#
#   curl -fsSL "https://raw.githubusercontent.com/ChrisKSM/PM_homework/cursor/initiative-workbench-724f/scripts/revert-fe-initiative-workbench.sh" | sh
#
set -e
cd /workspace/project 2>/dev/null || cd "$(dirname "$0")/.." || exit 1
BASE_REF="${BASE_REF:-558d303}"
BASE="https://raw.githubusercontent.com/ChrisKSM/PM_homework/${BASE_REF}"

if [ ! -f package.json ] || [ ! -d src/pages ]; then
  echo "ERROR: FE pod 아님 — package.json / src/pages 필요 (cwd=$(pwd))" >&2
  exit 1
fi

restore() {
  if [ -f "$1" ] && [ ! -f "$1.bak-initiative" ]; then
    cp "$1" "$1.bak-initiative"
  fi
  curl -fsSL -H "Cache-Control: no-cache" "${BASE}/$1" -o "$1"
  echo "  ~ $1 (base ${BASE_REF}, 백업 $1.bak-initiative)"
}

remove() {
  for f in "$@"; do
    if [ -e "$f" ]; then
      rm -rf "$f"
      echo "  - $f"
    fi
  done
}

echo "=== FE Initiative 워크벤치 되돌리기 → base ${BASE_REF} ==="
restore src/App.tsx
restore src/components/layout/Sidebar.tsx

remove \
  src/pages/InitiativeWorkbenchPage.tsx \
  src/data/initiativeTemplate.ts \
  src/data/initiativeOrg.ts \
  src/api/initiativeOrgApi.ts \
  src/api/initiativeCreateApi.ts \
  src/hooks/useInitiativeOrg.ts \
  src/utils/initiativeSprint.ts \
  src/utils/initiativeValidation.ts \
  src/utils/initiativeAutofill.ts \
  src/utils/initiativePayload.ts \
  src/components/initiative \
  scripts/patch-fe-initiative-workbench-from-github.sh

# BE 패치 스크립트를 FE pod 에서 실행했을 때 생길 수 있는 파일 (FE pod 에는 main.py 가 없음)
if [ ! -f main.py ]; then
  remove \
    services/initiative_org_service.py \
    services/initiative_create_service.py \
    routers/initiative_org.py \
    routers/initiative_create.py \
    tests/test_initiative_org.py \
    tests/test_initiative_create.py \
    scripts/patch-be-initiative-org-from-github.sh
  for d in services routers tests; do
    if [ -d "$d" ] && [ -z "$(ls -A "$d")" ]; then
      rmdir "$d"
      echo "  - $d/ (빈 폴더)"
    fi
  done
fi

if grep -rqs --include='*.ts' --include='*.tsx' "InitiativeWorkbenchPage\|components/initiative/" src; then
  echo "  WARN  src 에 워크벤치 참조가 남아 있음:" >&2
  grep -rn --include='*.ts' --include='*.tsx' "InitiativeWorkbenchPage\|components/initiative/" src >&2 || true
else
  echo "  OK  워크벤치 참조 없음 (route /initiative · 사이드바 '과제' 제거)"
fi

if [ "${RUN_BUILD:-1}" = "1" ] && command -v npm >/dev/null 2>&1; then
  echo ""
  echo "=== npm run build ==="
  npm run build
else
  echo "  build 생략 — npm run build"
fi
echo "=== Done — 되돌린 App.tsx/Sidebar.tsx 가 이상하면 *.bak-initiative 로 복구 가능 ==="
