#!/bin/sh
# BE pod — 잘못 실행한 patch-fe-initiative-workbench-from-github.sh 흔적만 제거
#   FE 패치가 받는 파일(src/…, scripts/patch-fe-…)만 지우고 BE 파일(main.py · routers · services …)은 건드리지 않음
#
#   curl -fsSL "https://raw.githubusercontent.com/ChrisKSM/PM_homework/cursor/initiative-workbench-724f/scripts/revert-fe-patch-on-be-pod.sh" | sh
#
set -e
cd /workspace/project 2>/dev/null || cd "$(dirname "$0")/.." || exit 1

if [ ! -f main.py ] || [ ! -d routers ]; then
  echo "ERROR: BE pod 아님 — main.py / routers/ 필요 (cwd=$(pwd))" >&2
  exit 1
fi
if [ -f package.json ]; then
  echo "ERROR: package.json 이 있음 — FE 파일이 함께 있는 pod 라 자동 삭제하지 않음 (cwd=$(pwd))" >&2
  exit 1
fi

echo "=== BE pod 에서 FE Initiative 패치 흔적 제거 ($(pwd)) ==="
removed=0
for f in \
  src/App.tsx \
  src/components/layout/Sidebar.tsx \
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
  src/components/initiative/InitiativeFieldShell.tsx \
  src/components/initiative/InitiativeOwnerPicker.tsx \
  src/components/initiative/InitiativeCreateForm.tsx \
  src/components/initiative/InitiativeAssistantPanel.tsx \
  src/components/initiative/InitiativeReviewGuide.tsx \
  src/components/initiative/InitiativeClonePanel.tsx \
  src/components/initiative/InitiativeCreateDialog.tsx \
  scripts/patch-fe-initiative-workbench-from-github.sh
do
  if [ -f "$f" ]; then
    rm -f "$f"
    echo "  - $f"
    removed=$((removed + 1))
  fi
done

# FE 패치가 만든 빈 폴더만 정리 (안에 다른 파일이 있으면 남김)
for d in src/components/initiative src/components/layout src/components \
         src/pages src/data src/api src/hooks src/utils src; do
  if [ -d "$d" ] && [ -z "$(ls -A "$d")" ]; then
    rmdir "$d"
    echo "  - $d/ (빈 폴더)"
  fi
done

if [ "$removed" -eq 0 ]; then
  echo "  OK  FE 패치 파일 없음 — FE 스크립트가 'FE pod 아님' 으로 중단돼 받은 파일이 없었음"
else
  echo "  OK  FE 패치 파일 ${removed}개 제거"
fi
[ -d src ] && echo "  NOTE  src/ 에 다른 파일이 남아 있음 — FE 패치와 무관해 그대로 둠: $(ls -A src | tr '\n' ' ')"
echo "=== Done — BE 파일 변경 없음 (재시작 불필요) ==="
