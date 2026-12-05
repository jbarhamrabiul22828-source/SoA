#!/usr/bin/env bash
# End-to-end check against a running stack (docker compose up -d first).
# 1. A normal order must end CONFIRMED and produce two notifications.
# 2. An order the fake provider declines must end CANCELLED (the saga's compensating action).
set -euo pipefail

ORDERS=${ORDERS_URL:-http://localhost:8001}
NOTIFY=${NOTIFY_URL:-http://localhost:8003}
CUSTOMER="cust-1042"

json() { python3 -c "import sys, json; print(json.load(sys.stdin)$1)"; }

wait_ready() {
  for _ in $(seq 1 30); do
    curl -fs "$1/health/ready" >/dev/null && return 0
    sleep 2
  done
  echo "FAIL: $1 not ready"; exit 1
}

wait_status() {  # order_id expected_status
  for _ in $(seq 1 20); do
    status=$(curl -fs -H "X-Customer-ID: $CUSTOMER" "$ORDERS/orders/$1" | json '["status"]')
    [ "$status" = "$2" ] && return 0
    sleep 1
  done
  echo "FAIL: order $1 is $status, expected $2"; exit 1
}

place_order() {  # idempotency_key sku quantity
  curl -fs -X POST "$ORDERS/orders" \
    -H "Content-Type: application/json" \
    -H "Idempotency-Key: $1" \
    -H "X-Customer-ID: $CUSTOMER" \
    -H "X-Correlation-ID: smoke-$1" \
    -d "{\"customer_email\": \"maria.borg@example.com\", \"items\": [{\"sku\": \"$2\", \"quantity\": $3}]}"
}

wait_ready "$ORDERS"
wait_ready "$NOTIFY"

run=$(date +%s)
order_id=$(place_order "ok-$run" "AIRFRYER-5L" 1 | json '["order_id"]')
wait_status "$order_id" CONFIRMED
count=$(curl -fs "$NOTIFY/notifications?order_id=$order_id" | json '.__len__()')
[ "$count" = "2" ] || { echo "FAIL: expected 2 notifications, got $count"; exit 1; }
echo "PASS: order $order_id confirmed, $count notifications sent"

order_id=$(place_order "big-$run" "LAPTOP-14-PRO" 2 | json '["order_id"]')
wait_status "$order_id" CANCELLED
echo "PASS: order $order_id cancelled after payment was declined (compensation)"
