#!/bin/bash
# One update pass, run every minute by batman-update.timer: take new commits from GitHub, check that the
# portal still starts, and compile a changed EA into MT5. Log: journalctl -u batman-update
# It never attaches the EA to a chart and never turns Algo Trading on.
set -uo pipefail
BASE="$HOME/batman"; APP="$BASE/app"; PY="$APP/portal/.venv/bin/python"
EA="$APP/mt5/Experts/BatmanGold.mq5"

# A backtest closes MT5 and reopens it afterwards. Restarting the portal halfway would leave MT5 closed.
curl -fs -m 5 http://127.0.0.1:8050/healthz | grep -q '"busy":true' && exit 0

check_portal() {
    "$PY" -m pip install -q --disable-pip-version-check -r "$APP/portal/requirements.txt" &&
        (cd "$APP/portal" && "$PY" -c 'import server')
}

update_code() {
    local branch old new
    branch=$(cat "$BASE/branch")
    git -C "$APP" fetch -q origin "+refs/heads/$branch:refs/remotes/origin/$branch" || return
    old=$(git -C "$APP" rev-parse HEAD); new=$(git -C "$APP" rev-parse "origin/$branch")
    [ "$old" = "$new" ] && return
    [ "$(cat "$BASE/bad-commit" 2>/dev/null)" = "$new" ] && return
    git -C "$APP" reset -q --hard "$new" || return
    if check_portal; then
        echo "Code updated to ${new:0:7}"
        sudo systemctl restart batman-portal
        exit 0            # this may still be the old update.sh: the next pass does the rest with the new one
    else
        echo "$new" > "$BASE/bad-commit"
        git -C "$APP" reset -q --hard "$old"
        echo "Commit ${new:0:7} does not start: back to ${old:0:7}"
    fi
}

# compile <folder with BatmanGold.mq5>: true when the log says 0 errors.
# MetaEditor's exit code does not say whether it worked.
compile() {
    local log
    (cd "$1" && rm -f BatmanGold.log &&
        timeout 180 wine "$MT5/MetaEditor64.exe" "/compile:BatmanGold.mq5" "/include:$(winepath -w "$BASE/build/MQL5")" /log) >/dev/null 2>&1
    log=$(iconv -f utf-16 -t utf-8 "$1/BatmanGold.log" 2>&1 | tr -d '\r' | grep -E 'error|Result|cannot' | tail -5)
    echo "MetaEditor: ${log:-no log}"
    grep -Eq 'Result:? *0 errors' <<<"$log"
}

update_ea() {
    local trade mql key
    MT5="$WINEPREFIX/drive_c/Program Files/MetaTrader 5"
    # MT5's data folder: beside the program, or under AppData. It is complete once Trade.mqh is there.
    trade=$(find "$WINEPREFIX/drive_c" -path '*/MQL5/Include/Trade/Trade.mqh' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    [ -n "$trade" ] || return
    mql="${trade%/Include/Trade/Trade.mqh}"
    key="$(cat "$EA" "$APP/deploy/linux/update.sh" | sha256sum) $mql"
    [ "$(cat "$BASE/ea-state" 2>/dev/null)" = "$key" ] && return
    # Compile a copy first, so an EA that does not compile never touches the one in MT5
    mkdir -p "$BASE/build" "$mql/Experts"
    ln -sfn "$mql" "$BASE/build/MQL5"     # MetaEditor cuts an include path from Wine at its first space
    cp "$EA" "$BASE/build/"
    if compile "$BASE/build" && cp "$EA" "$mql/Experts/" && compile "$mql/Experts"; then
        echo "BatmanGold EA compiled into $mql/Experts"
    else
        echo "BatmanGold EA NOT updated"
    fi
    echo "$key" > "$BASE/ea-state"        # a failure is not retried until the EA or this script changes
}

update_code
update_ea
exit 0
