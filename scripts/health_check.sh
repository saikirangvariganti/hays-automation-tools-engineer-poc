#!/usr/bin/env bash
# Node health check script — Prometheus-ready output
# Reports CPU, memory, disk, service status, and connectivity
# Run via cron or Ansible ad-hoc for fleet-wide health reporting

set -euo pipefail

HOSTNAME=$(hostname -f)
TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
EXIT_CODE=0

# Thresholds
CPU_WARN=80
MEM_WARN=85
DISK_WARN=80

declare -A RESULTS

# ── CPU check ────────────────────────────────────────────────────────────────
CPU_IDLE=$(top -bn1 | grep "Cpu(s)" | awk '{print $8}' | tr -d '%')
CPU_USED=$(echo "100 - $CPU_IDLE" | bc 2>/dev/null || echo "0")
if (( $(echo "$CPU_USED > $CPU_WARN" | bc -l) )); then
    RESULTS["cpu"]="WARN: ${CPU_USED}% (threshold: ${CPU_WARN}%)"
    EXIT_CODE=1
else
    RESULTS["cpu"]="OK: ${CPU_USED}%"
fi

# ── Memory check ─────────────────────────────────────────────────────────────
MEM_TOTAL=$(free -m | awk '/^Mem:/{print $2}')
MEM_USED=$(free -m | awk '/^Mem:/{print $3}')
MEM_PCT=$(echo "scale=1; $MEM_USED * 100 / $MEM_TOTAL" | bc)
if (( $(echo "$MEM_PCT > $MEM_WARN" | bc -l) )); then
    RESULTS["memory"]="WARN: ${MEM_PCT}% (${MEM_USED}MB/${MEM_TOTAL}MB)"
    EXIT_CODE=1
else
    RESULTS["memory"]="OK: ${MEM_PCT}% (${MEM_USED}MB/${MEM_TOTAL}MB)"
fi

# ── Disk check ────────────────────────────────────────────────────────────────
while IFS= read -r line; do
    USAGE=$(echo "$line" | awk '{print $5}' | tr -d '%')
    MOUNT=$(echo "$line" | awk '{print $6}')
    if (( USAGE > DISK_WARN )); then
        RESULTS["disk_${MOUNT//\//_}"]="WARN: ${USAGE}% on ${MOUNT}"
        EXIT_CODE=1
    else
        RESULTS["disk_${MOUNT//\//_}"]="OK: ${USAGE}% on ${MOUNT}"
    fi
done < <(df -h | awk 'NR>1 && $6 !~ /^(\/dev\/loop|tmpfs|udev)/ {print}')

# ── Service checks ────────────────────────────────────────────────────────────
SERVICES=("sshd" "auditd" "rsyslog" "chronyd")
for svc in "${SERVICES[@]}"; do
    if systemctl is-active --quiet "$svc" 2>/dev/null; then
        RESULTS["service_${svc}"]="OK: running"
    else
        RESULTS["service_${svc}"]="CRITICAL: not running"
        EXIT_CODE=2
    fi
done

# ── Connectivity check ────────────────────────────────────────────────────────
if ping -c 1 -W 2 8.8.8.8 &>/dev/null; then
    RESULTS["network"]="OK: external connectivity"
else
    RESULTS["network"]="WARN: no external connectivity"
    EXIT_CODE=1
fi

# ── Output ────────────────────────────────────────────────────────────────────
echo "# HELP node_health_check Node health check results"
echo "# TYPE node_health_check gauge"

STATUS_MAP=("OK" "WARN" "CRITICAL")
for key in "${!RESULTS[@]}"; do
    value="${RESULTS[$key]}"
    if [[ "$value" == CRITICAL* ]]; then
        metric=2
    elif [[ "$value" == WARN* ]]; then
        metric=1
    else
        metric=0
    fi
    echo "node_health_check{host=\"${HOSTNAME}\",check=\"${key}\"} ${metric}"
done

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "=== Health Check Summary: ${HOSTNAME} @ ${TIMESTAMP} ==="
for key in $(echo "${!RESULTS[@]}" | tr ' ' '\n' | sort); do
    printf "  %-40s %s\n" "${key}:" "${RESULTS[$key]}"
done

STATUS_LABELS=("HEALTHY" "WARNING" "CRITICAL")
echo ""
echo "Overall status: ${STATUS_LABELS[$EXIT_CODE]}"

exit $EXIT_CODE
