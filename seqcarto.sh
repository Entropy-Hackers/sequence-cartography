#!/usr/bin/env bash
# Starts and stops the Sequence Cartography dev server (deploy/compose.dev.yaml).
#
#   ./seqcarto.sh start [--build]   start everything and wait until it answers
#   ./seqcarto.sh stop              stop everything (no data is touched)
#   ./seqcarto.sh restart [name]    restart everything, or one of: db redis api worker web werkstatt
#   ./seqcarto.sh status            what runs, what is in the database
#   ./seqcarto.sh logs [name]       follow the logs (Ctrl+C to leave)
#   ./seqcarto.sh backup            dump the database to data/seqcarto/backups
#   ./seqcarto.sh backup --auto     the same from cron: logs, and drops its own
#                                   dumps older than 30 days (never others)
#
# All data is in data/ on this machine, outside the containers. The app is
# reachable over Tailscale only: the ports are bound to 127.0.0.1, and
# `tailscale serve` (which survives reboots) passes port 4200 on.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

DATA=data/seqcarto
export DEV_UID DEV_GID
DEV_UID=$(id -u)
DEV_GID=$(id -g)
compose() { docker compose -f deploy/compose.dev.yaml "$@"; }
die() { echo "Fehler: $*" >&2; exit 1; }

check() {
  command -v docker >/dev/null || die "docker ist nicht installiert"
  docker info >/dev/null 2>&1 || die "Docker läuft nicht oder du darfst es nicht benutzen"
  [ -f deploy/.env.dev ] || die "deploy/.env.dev fehlt (DATABASE_URL=postgresql+psycopg2://...)"
  # never start on nothing: that would look like all projects were gone
  local d
  for d in "$DATA/postgres" "$DATA/redis" data/storage; do
    [ -d "$d" ] || die "Datenordner $d fehlt. Nichts gestartet."
  done
}

# The web port for the tailnet. Set once; tailscaled remembers it.
share() {
  command -v tailscale >/dev/null || { echo "Tailscale fehlt: nur auf diesem Rechner erreichbar"; return; }
  tailscale serve status --json 2>/dev/null | grep -q '"127.0.0.1:4200"' && return
  tailscale serve --bg --tcp 4200 tcp://127.0.0.1:4200 >/dev/null 2>&1 ||
    sudo -n tailscale serve --bg --tcp 4200 tcp://127.0.0.1:4200 >/dev/null 2>&1 ||
    echo "ACHTUNG: nicht im Tailscale-Netz freigegeben. Bitte einmal: sudo tailscale serve --bg --tcp 4200 tcp://127.0.0.1:4200"
}

start() {
  check
  echo "Starte Datenbank, Redis, API, Worker und Web ..."
  compose up -d --wait --wait-timeout 240 "$@" || {
    compose ps -a
    die "nicht alles ist hochgekommen -- siehe ./seqcarto.sh logs"
  }
  share
  status
}

status() {
  compose ps -a --format 'table {{.Service}}\t{{.Status}}'
  echo
  docker exec seqcarto-db-dev psql -U postgres -d seqcarto -At -c \
    "select 'Datenbank: ' || (select count(*) from projects) || ' Projekte, ' || (select count(*) from sequences) || ' Sequenzen, ' || (select count(*) from source_assets) || ' Quellen'" \
    2>/dev/null || echo "Datenbank: antwortet nicht"
  local code last ip
  code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:4200/api/healthz || true)
  [ "$code" = 200 ] && echo "Web und API: antworten" || echo "Web und API: antworten nicht (HTTP $code)"
  last=$(find "$DATA/backups" -name '*.dump' -printf '%T@ %Td.%Tm.%TY %TH:%TM  %f\n' 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2-)
  echo "Letzte Sicherung: ${last:-keine}"
  [ -n "$(find "$DATA/backups" -name '*.dump' -mtime -2 2>/dev/null)" ] || echo "ACHTUNG: seit zwei Tagen keine Sicherung -- siehe $DATA/backups/backup.log"
  ip=$(tailscale ip -4 2>/dev/null | head -1 || true)
  echo "Adresse: http://${ip:-localhost}:4200"
}

backup() {
  local auto="" out
  if [ "${1:-}" = --auto ]; then
    auto=auto-
    mkdir -p "$DATA/backups"
    exec >> "$DATA/backups/backup.log" 2>&1
    echo "--- $(date '+%F %T')"
  fi
  mkdir -p "$DATA/backups"
  chmod 700 "$DATA/backups"
  out="$DATA/backups/seqcarto-$auto$(date +%Y%m%d-%H%M%S).dump"
  (umask 077 && docker exec seqcarto-db-dev pg_dump -U postgres -d seqcarto -Fc > "$out.part") || { rm -f "$out.part"; die "Sicherung fehlgeschlagen"; }
  # a dump that can't be read back, or without the projects, is none
  docker exec -i seqcarto-db-dev pg_restore -l < "$out.part" | grep -q 'TABLE DATA public projects' || { rm -f "$out.part"; die "Sicherung ist nicht lesbar"; }
  mv "$out.part" "$out"
  echo "Gesichert: $out ($(du -h "$out" | cut -f1)). Nicht enthalten: die Mediendateien in data/storage."
  # only after a good one, only its own, and only by age
  [ -z "$auto" ] || find "$DATA/backups" -maxdepth 1 -name 'seqcarto-auto-*.dump' -mtime +30 -print -delete | sed 's/^/Gelöscht (älter als 30 Tage): /'
}

case "${1:-}" in
  start) shift; start "$@" ;;
  stop) compose stop ;;
  restart)
    if [ -n "${2:-}" ]; then check; compose restart "$2"; else compose stop; start; fi ;;
  status) status ;;
  logs) shift; compose logs -f --tail 100 "$@" ;;
  backup) backup "${2:-}" ;;
  *) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
