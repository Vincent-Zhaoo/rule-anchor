#!/usr/bin/env bash
# Run a RuleAnchor Python script with an interpreter that actually works.
#
# usage: launcher.sh [--hook|--codex-hook|--client CLIENT] <script.py> [arguments...]
#
# Hooks and management commands share this launcher, so both pick the same
# interpreter. Being on PATH is not enough to call a candidate usable: Windows
# ships a Microsoft Store stub named python3.exe that exits 49 and prints
# nothing, so each candidate is probed by running it. The probe uses "-c import
# sys" rather than the real script, because the real script may have side
# effects that must not run twice.
#
# --hook prints the Claude JSON fallback when no interpreter works.
# --codex-hook uses stderr only because no configured budget can be read.
# --client selects the data directory for management commands.
# Outside Hook mode, missing Python is a management error with exit status 1.
set -u

hook=0
if [ "${1:-}" = "--client" ]; then
    case "${2:-}" in
        claude|codex)
            export RULE_ANCHOR_CLIENT="$2"
            shift 2
            ;;
        *)
            echo "error: --client requires claude or codex" >&2
            exit 2
            ;;
    esac
elif [ "${1:-}" = "--hook" ]; then
    hook=1
    export RULE_ANCHOR_CLIENT=claude
    shift
elif [ "${1:-}" = "--codex-hook" ]; then
    hook=2
    export RULE_ANCHOR_CLIENT=codex
    shift
fi

if [ $# -eq 0 ]; then
    echo "usage: launcher.sh [--hook|--codex-hook|--client CLIENT] <script.py> [arguments...]" >&2
    exit 2
fi

for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -X utf8 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
        if [ "$hook" = 2 ]; then
            # Python uses exit 2 for an unreadable/missing script; Codex would
            # interpret it as a blocked prompt. Preserve stderr, fail open.
            "$candidate" -X utf8 "$@"
            exit 0
        fi
        exec "$candidate" -X utf8 "$@"
    fi
done

if command -v py >/dev/null 2>&1 && py -3 -X utf8 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
    if [ "$hook" = 2 ]; then
        py -3 -X utf8 "$@"
        exit 0
    fi
    exec py -3 -X utf8 "$@"
fi

if [ "$hook" = 2 ]; then
    # Without Python we cannot read the user's budgets. Keep stdout empty so
    # the Codex adapter never emits unmeasured context with spilling disabled.
    echo "[rule-anchor] No working Python 3.8+ interpreter found (tried python3, python, py)." >&2
    exit 0
fi

if [ "$hook" = 1 ]; then
    printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"[rule-anchor] No working Python interpreter found (tried python3, python, py). Install Python 3.8 or later."}}'
    exit 0
fi

echo "error: no working Python interpreter found (tried python3, python, py)" >&2
exit 1
