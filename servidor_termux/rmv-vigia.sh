#!/data/data/com.termux/files/usr/bin/bash
# RMV Capital · vigía: revisa la API cada minuto y la levanta si se cae.
# - Local: https://127.0.0.1:5002/api/health → reinicia rmv-flask si falla 2 veces seguidas.
# - Público: relé fijo → reinicia rmv-tunel si falla 3 veces seguidas (y Flask está bien).
# - Una vez al día corre el respaldo cifrado.
H="$HOME"; L="$H/rmv_capital/logs"; B="$H/rmv_capital/bin"
R="https://rmv-api.rmv-201258.workers.dev"
mkdir -p "$L"
PID="$L/rmv-vigia.pid"
if [ -f "$PID" ] && [ "$(cat "$PID" 2>/dev/null)" != "$$" ] && kill -0 "$(cat "$PID")" 2>/dev/null \
   && tr '\0' ' ' < "/proc/$(cat "$PID")/cmdline" 2>/dev/null | grep -q rmv-vigia; then
  exit 0
fi
echo $$ > "$PID"
LOG="$L/rmv-vigia.log"
fl=0; ft=0
while true; do
  command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock >/dev/null 2>&1
  sv up rmv-flask >/dev/null 2>&1
  sv up rmv-tunel >/dev/null 2>&1
  c="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 15 https://127.0.0.1:5002/api/health 2>/dev/null)"
  if [ "$c" = "200" ]; then
    fl=0
  else
    fl=$((fl+1))
    echo "$(date '+%F %T') local HTTP $c (fallo $fl)" >> "$LOG"
    if [ "$fl" -ge 2 ]; then
      echo "$(date '+%F %T') reiniciando rmv-flask" >> "$LOG"
      sv restart rmv-flask >/dev/null 2>&1
      fl=0; sleep 30
    fi
  fi
  p="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$R/api/health" 2>/dev/null)"
  if [ "$p" = "200" ]; then
    ft=0
  else
    ft=$((ft+1))
    echo "$(date '+%F %T') publico HTTP $p (fallo $ft)" >> "$LOG"
    if [ "$ft" -ge 3 ]; then
      echo "$(date '+%F %T') reiniciando rmv-tunel" >> "$LOG"
      sv restart rmv-tunel >/dev/null 2>&1
      ft=0; sleep 45
    fi
  fi
  hoy="$(date '+%F')"
  if [ "$(cat "$L/rmv-respaldo.ultimo" 2>/dev/null)" != "$hoy" ] && [ -f "$B/rmv-respaldo.py" ]; then
    if python3 "$B/rmv-respaldo.py" >> "$L/rmv-respaldo.log" 2>&1; then
      echo "$hoy" > "$L/rmv-respaldo.ultimo"
    fi
  fi
  sz=$(wc -c < "$LOG" 2>/dev/null | tr -d ' ')
  [ "${sz:-0}" -gt 1048576 ] && mv -f "$LOG" "$LOG.1"
  sleep 60
done
