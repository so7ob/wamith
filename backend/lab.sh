#!/usr/bin/env bash
# Provision an empty, disposable, socket-only PostgreSQL cluster.
set -euo pipefail
: "${WAMITH_LAB:?Set WAMITH_LAB to an unused absolute directory}"
[[ "$WAMITH_LAB" == /* && "$WAMITH_LAB" != / && $EUID -ne 0 ]]
[[ "$WAMITH_LAB" =~ ^/[A-Za-z0-9_./-]+$ ]]
umask 077
case "${1:-}" in
 init)
   mkdir -- "$WAMITH_LAB"
   cd "$WAMITH_LAB"
   mkdir socket
   initdb -U wamith -A trust -E UTF8 --locale=C -D cluster > init.log
   printf "listen_addresses = ''\nunix_socket_directories = '%s/socket'\nunix_socket_permissions = 0700\n" "$PWD" >>cluster/postgresql.conf
   pg_ctl -D cluster -l postgres.log -w start
   createdb -h "$PWD/socket" -U wamith wamith_lab
   cat /proc/sys/kernel/random/uuid > .wamith-lab
   ;;
 start|stop)
   cd "$WAMITH_LAB"
   test -s .wamith-lab
   pg_ctl -D cluster -l postgres.log -w "$1"
   ;;
 *) echo 'Use init, start or stop' >&2;exit 2;;
esac
