#!/data/data/com.termux/files/usr/bin/bash
# RMV Capital · servicio runit rmv-vigia (primer plano). Revisa cada 60 s:
# - Local https://127.0.0.1:5002/api/health (-k): si falla -> sv restart rmv-flask.
# - Público https://rmv-api.rmv-201258.workers.dev/api/health: si da 503/000/otro error y lo local está bien -> sv restart rmv-tunel.
# Espera creciente (backoff) entre reinicios repetidos. Mantiene termux-wake-lock.
# Los mensajes salen por stdout/stderr y quedan en el log de runit del servicio.
H="$HOME"; L="$H/rmv_capital/logs"; B="$H/rmv_capital/bin"
R="https://rmv-api.rmv-201258.workers.dev"
mkdir -p "$L"
# Si el vigía anterior en segundo plano sigue vivo, se detiene para no duplicar reinicios.
PID="$L/rmv-vigia.pid"
if [ -f "$PID" ]; then
  viejo="$(cat "$PID" 2>/dev/null)"
  if [ -n "$viejo" ] && [ "$viejo" != "$$" ] && kill -0 "$viejo" 2>/dev/null \
     && tr '\0' ' ' < "/proc/$viejo/cmdline" 2>/dev/null | grep -q "rmv-vigia" \
     && ! tr '\0' ' ' < "/proc/$viejo/cmdline" 2>/dev/null | grep -q "rmv-vigia-servicio"; then
    kill "$viejo" 2>/dev/null && echo "$(date '+%F %T') vigia anterior en segundo plano detenido (pid $viejo)"
  fi
fi
echo "$(date '+%F %T') rmv-vigia (servicio) iniciado"
fallos_local=0; fallos_pub=0; espera_local=0; espera_tunel=0
while true; do
  command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock >/dev/null 2>&1
  c="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 15 https://127.0.0.1:5002/api/health 2>/dev/null)"
  if [ "$c" = "200" ]; then
    [ "$fallos_local" -gt 0 ] && echo "$(date '+%F %T') local recuperado"
    fallos_local=0; espera_local=0
  else
    fallos_local=$((fallos_local+1))
    echo "$(date '+%F %T') local HTTP ${c:-000} (fallo $fallos_local)"
    if [ "$espera_local" -gt 0 ]; then
      espera_local=$((espera_local-1))
      echo "$(date '+%F %T') esperando antes de otro reinicio de rmv-flask ($espera_local ciclos)"
    else
      echo "$(date '+%F %T') reiniciando rmv-flask"
      sv up rmv-flask >/dev/null 2>&1
      sv restart rmv-flask >/dev/null 2>&1
      # backoff: 0, 1, 3, 7 ciclos de 60 s, máximo ~8 min
      if [ "$prox_local" = "" ]; then prox_local=1; else prox_local=$(( prox_local * 2 + 1 )); fi
      [ "$prox_local" -gt 7 ] && prox_local=7
      espera_local=$prox_local
      sleep 20
    fi
  fi
  [ "$c" = "200" ] && prox_local=""

  if [ "$c" = "200" ]; then
    p="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$R/api/health" 2>/dev/null)"
    if [ "$p" = "200" ]; then
      [ "$fallos_pub" -gt 0 ] && echo "$(date '+%F %T') publico recuperado"
      fallos_pub=0; espera_tunel=0; prox_tunel=""
    else
      fallos_pub=$((fallos_pub+1))
      echo "$(date '+%F %T') publico HTTP ${p:-000} (fallo $fallos_pub)"
      if [ "$espera_tunel" -gt 0 ]; then
        espera_tunel=$((espera_tunel-1))
        echo "$(date '+%F %T') esperando antes de otro reinicio de rmv-tunel ($espera_tunel ciclos)"
      else
        echo "$(date '+%F %T') reiniciando rmv-tunel"
        sv up rmv-tunel >/dev/null 2>&1
        sv restart rmv-tunel >/dev/null 2>&1
        if [ "$prox_tunel" = "" ]; then prox_tunel=1; else prox_tunel=$(( prox_tunel * 2 + 1 )); fi
        [ "$prox_tunel" -gt 7 ] && prox_tunel=7
        espera_tunel=$prox_tunel
        sleep 30
      fi
    fi
  fi

  hoy="$(date '+%F')"
  if [ "$(cat "$L/rmv-respaldo.ultimo" 2>/dev/null)" != "$hoy" ] && [ -f "$B/rmv-respaldo.py" ]; then
    if python3 "$B/rmv-respaldo.py" >> "$L/rmv-respaldo.log" 2>&1; then
      echo "$hoy" > "$L/rmv-respaldo.ultimo"
      echo "$(date '+%F %T') respaldo diario hecho"
    fi
  fi
  sleep 60
done
