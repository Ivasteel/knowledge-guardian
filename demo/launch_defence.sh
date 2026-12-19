#!/usr/bin/env bash
# Запуск демонстрації для захисту без терміналу (викликають файли Knowledge_Guardian_*.command у теці застосунку).
#   demo/launch_defence.sh [recorded|live|stop]
# recorded (типово) - без живих моделей: для підготовленого синтетичного запису показується записаний вихід моделей,
#   і інтерфейс прямо це позначає; live - живі локальні моделі; stop - зупинити запущену цим скриптом демонстрацію.
# Скрипт нічого не скидає: база demo/state_defence/ створюється лише тоді, коли її ще немає (як у ./run_demo.sh --defence).
# Застосунок слухає лише localhost; права адміністратора і мережеві ключі не потрібні.
# KG_PORT - бажаний порт (типово 8501); KG_NO_BROWSER=1 - не відкривати браузер (для перевірок).
set -uo pipefail
KG_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-recorded}"
STATE_FILE="${TMPDIR:-/tmp}/knowledge_guardian_defence_demo.state"   # pid і порт демонстрації, запущеної цим скриптом
LOG="${TMPDIR:-/tmp}/knowledge_guardian_defence_demo.log"

health() { curl -fsS --max-time 2 "http://localhost:$1/_stcore/health" 2>/dev/null | grep -q ok; }
busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
open_ui() {
  local url="http://localhost:$1/?page=demo&user=mgr_b"
  echo "Knowledge Guardian: $url"
  [ "${KG_NO_BROWSER:-0}" = 1 ] || open "$url"
}

if [ "$MODE" = stop ]; then
  if [ -f "$STATE_FILE" ]; then
    read -r PID PORT _ < "$STATE_FILE"
    if kill -0 "$PID" 2>/dev/null; then kill "$PID" && echo "Демонстрацію зупинено (порт $PORT)."; else echo "Процес уже завершено."; fi
    rm -f "$STATE_FILE"
  else
    echo "Демонстрацію, запущену цим скриптом, не знайдено."
  fi
  exit 0
fi
case "$MODE" in recorded) LIVE=0 ;; live) LIVE=1 ;; *) echo "Невідомий режим: $MODE (recorded|live|stop)"; exit 2 ;; esac

# 1. демонстрацію вже запущено цим скриптом - лише відкрити браузер
if [ -f "$STATE_FILE" ]; then
  read -r PID PORT OLDMODE < "$STATE_FILE"
  if kill -0 "$PID" 2>/dev/null && health "$PORT"; then
    [ "$OLDMODE" = "$MODE" ] || echo "Увага: уже працює режим \"$OLDMODE\". Щоб змінити режим, спершу зупиніть демонстрацію."
    open_ui "$PORT"; exit 0
  fi
  rm -f "$STATE_FILE"
fi
# 2. вільний порт: зайнятий іншою програмою порт не використовується
PORT="${KG_PORT:-8501}"
for _ in 1 2 3 4 5 6 7 8 9 10; do busy "$PORT" || break; PORT=$((PORT + 1)); done
if busy "$PORT"; then echo "Немає вільного порту (перевірено від ${KG_PORT:-8501} до $PORT)."; exit 1; fi
# 3. запуск у фоні (вікно Terminal можна закрити) і очікування готовності
echo "Запуск демонстрації для захисту ($([ $LIVE = 1 ] && echo 'живі локальні моделі' || echo 'записаний вихід моделей, без живих моделей')), порт $PORT..."
cd "$KG_DIR" || exit 1
KG_LIVE_MODELS=$LIVE KG_PORT=$PORT nohup ./run_demo.sh --defence > "$LOG" 2>&1 &
PID=$!
echo "$PID $PORT $MODE" > "$STATE_FILE"
for _ in $(seq 1 120); do
  health "$PORT" && { open_ui "$PORT"; exit 0; }
  kill -0 "$PID" 2>/dev/null || break
  sleep 1
done
echo "Застосунок не запустився. Журнал запуску: $LOG"
rm -f "$STATE_FILE"
exit 1
