# Runs as administrator while "keep watching with the lid closed" is on.
# $1 = flag file (the app removes it to stop), $2 = log file, $3 = the app's process
flag="$1"; log="$2"; app="$3"
note() { echo "$(date "+%Y-%m-%d %H:%M:%S")  app: $1" >> "$log"; }
lid_closed() { ioreg -r -k AppleClamshellState -d 4 | grep -q "\"AppleClamshellState\" = Yes"; }
place() {   # the router in use: tells this room from anywhere else
  gw=$(route -n get default 2>/dev/null | awk '/gateway:/{print $2}')
  [ -n "$gw" ] || return
  ping -c 1 -t 2 "$gw" >/dev/null 2>&1
  arp -n "$gw" 2>/dev/null | grep -oE "([0-9a-f]{1,2}:){5}[0-9a-f]{1,2}" | head -1
}
why="stopped"
back() {
  trap - EXIT; trap "" HUP INT TERM
  pmset -a disablesleep 0; r=$?
  note "OFF: $why (result $r)"
  rm -f "$flag"
  if lid_closed; then sleep 2; pmset sleepnow; fi
  exit 0
}
trap back EXIT HUP INT TERM
home=$(place)
pmset -a disablesleep 1 || { why="the Mac refused"; exit 1; }
note "ON"
away=0; tick=0
while :; do
  sleep 2
  [ -e "$flag" ] || { why="turned off in the app"; break; }
  kill -0 "$app" 2>/dev/null || { why="the app was closed"; break; }
  tick=$((tick+1)); [ "$tick" -ge 30 ] || continue
  tick=0
  power=$(pmset -g batt)
  level=$(echo "$power" | grep -oE "[0-9]+%" | head -1 | tr -d "%")
  here=$(place)
  if echo "$power" | grep -q "Battery Power"; then
    if [ -n "$home" ] && [ "$here" = "$home" ]; then away=0; else away=$((away+1)); fi
    if [ "$away" -ge 10 ]; then why="away from this Wi-Fi without the charger"; break; fi
    if [ "${level:-100}" -le 20 ]; then why="the battery was down to ${level}%"; break; fi
  else
    away=0; [ -n "$home" ] || home=$here
  fi
done
