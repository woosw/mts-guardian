#!/usr/bin/env bash
# í´ëŸ¬ìŠ¤í„° ì•ˆì—ì„œ Kaniko(osscontainertools í¬í¬)ë¡œ ì´ë¯¸ì§€ë¥¼ ë¹Œë“œí•´ ë¡œì»¬ ë ˆì§€ìŠ¤íŠ¸ë¦¬ì— í‘¸ì‹œí•œë‹¤.
# docker ë°ëª¬Â·docker.sockÂ·privileged ì—†ìŒ (ADR 0006). ë¹Œë“œ ì»¨í…ìŠ¤íŠ¸ëŠ” tarë¡œ ë¬¶ì–´ stdinìœ¼ë¡œ ì „ë‹¬.
#
# ì‚¬ìš©ë²•: build-in-cluster.sh <context-dir> <image-name:tag> [dockerfile]
#   ì˜ˆ) build-in-cluster.sh serving/predictor mts-detector:incluster-$(date +%Y%m%d-%H%M%S)
# ë§ˆì§€ë§‰ ì¤„ì— í‘¸ì‹œëœ ì´ë¯¸ì§€(í˜¸ìŠ¤íŠ¸ì—ì„œ ì“°ëŠ” localhost:5001/... í˜•íƒœ)ë§Œ ì¶œë ¥í•œë‹¤.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

CTX_DIR="${1:?context dir}"; IMAGE="${2:?image-name:tag}"; DOCKERFILE="${3:-Dockerfile}"
KANIKO_IMAGE="${KANIKO_IMAGE:-ghcr.io/osscontainertools/kaniko:v1.29.2}"
REGISTRY_IN="${REGISTRY_IN:-kind-registry:5000}"      # íŒŒë“œ(í´ëŸ¬ìŠ¤í„° ì•ˆ)ì—ì„œ ë³´ëŠ” ì£¼ì†Œ
REGISTRY_HOST="${REGISTRY_HOST:-localhost:5001}"      # í˜¸ìŠ¤íŠ¸/ë…¸ë“œ containerdê°€ ë³´ëŠ” ì£¼ì†Œ
KCTX="${KCTX:-kind-mts-guardian}"
NS=build
POD="kaniko-$(date +%H%M%S)-$RANDOM"
K="kubectl --context $KCTX -n $NS"

cd "$(dirname "$0")/../.."          # ì €ìž¥ì†Œ ë£¨íŠ¸
[ -f "$CTX_DIR/$DOCKERFILE" ] || { echo "no $CTX_DIR/$DOCKERFILE" >&2; exit 1; }

$K get sa image-builder >/dev/null 2>&1 || kubectl --context "$KCTX" apply -f deploy/build/namespace.yaml >&2

# Kanikoì— í•„ìš”í•œ ìµœì†Œ ê¶Œí•œ: root + íŒŒì¼ ì†Œìœ ê¶Œ/ê¶Œí•œ ì²˜ë¦¬ìš© capabilityë§Œ. privileged ì•„ë‹˜.
OVERRIDES=$(cat <<EOF
{"spec":{"serviceAccountName":"image-builder","automountServiceAccountToken":false,
"securityContext":{"seccompProfile":{"type":"RuntimeDefault"}},
"containers":[{"name":"$POD","image":"$KANIKO_IMAGE","stdin":true,"stdinOnce":true,
"args":["--context=tar://stdin","--dockerfile=$DOCKERFILE","--destination=$REGISTRY_IN/$IMAGE",
"--insecure","--insecure-pull","--skip-tls-verify","--skip-tls-verify-pull","--verbosity=info"],
"resources":{"requests":{"cpu":"250m","memory":"512Mi"},"limits":{"cpu":"2","memory":"2Gi"}},
"securityContext":{"runAsUser":0,"allowPrivilegeEscalation":false,"privileged":false,
"capabilities":{"drop":["ALL"],"add":["CHOWN","DAC_OVERRIDE","FOWNER","FSETID","SETUID","SETGID","SETFCAP","MKNOD","KILL"]}}}]}}
EOF
)

echo "build $CTX_DIR -> $REGISTRY_IN/$IMAGE (pod $POD)" >&2
trap '$K delete pod "$POD" --ignore-not-found --wait=false >/dev/null 2>&1 || true' EXIT
tar -C "$CTX_DIR" --exclude=__pycache__ --exclude=.git -czf - . | \
  $K run "$POD" -i --restart=Never --image="$KANIKO_IMAGE" --overrides="$OVERRIDES" -q 2>&1 | tail -n "${TAIL:-15}" >&2

echo "$REGISTRY_HOST/$IMAGE"
