# MaltaShop place-order prototype

A small working version of the "place an order" flow from the MaltaShop case study
(Unit 5, Service-Oriented Architecture and Microservices Fundamentals). It is a prototype for an
assignment, not production software.

Three services each own their data and talk through RabbitMQ:

| Service | What it does | Data store | Port on your machine |
|---|---|---|---|
| order-service | `POST /orders`, keeps orders, starts and finishes the saga | PostgreSQL 16 (`orders-db`) | 8001 |
| payment-service | Authorises the payment with a fake provider when an order is placed | SQLite (`/data/payments.db`) | 8002 (health only) |
| notification-service | Writes the customer email for each order event | SQLite (`/data/notifications.db`) | 8003 |

RabbitMQ management UI: http://localhost:15672 (user `maltashop`, password `maltashop-dev-password`).

## How an order flows

```
client --POST /orders--> order-service --(order.placed)--> RabbitMQ
                                                           |--> payment-service --(payment.authorised | payment.failed)--> order-service
                                                           |--> notification-service ("we received your order")
order-service --(order.confirmed | order.cancelled)--> notification-service
```

This is a choreographed saga. The order starts as `PENDING_PAYMENT`. It becomes `CONFIRMED` when the
payment is authorised. If the payment fails, it becomes `CANCELLED`, which is the compensating action.
Every HTTP request and every message carries an `X-Correlation-ID`, and every log line is JSON that
includes it, so one order can be followed across all three services.

## Run it

You need Docker with the Compose plugin.

```bash
docker compose up --build
```

All five containers start: RabbitMQ, PostgreSQL and the three services. When `docker compose ps`
shows them all as `healthy`, open a second terminal and place an order:

```bash
curl -i -X POST http://localhost:8001/orders \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: demo-0001" \
  -H "X-Customer-ID: cust-1042" \
  -H "X-Correlation-ID: demo-corr-0001" \
  -d '{"customer_email": "maria.borg@example.com",
       "items": [{"sku": "KETTLE-2200", "quantity": 2}, {"sku": "USB-C-CABLE", "quantity": 1}]}'
```

Then check the result. Put the order ID from the response in place of `<order_id>`:

```bash
curl -H "X-Customer-ID: cust-1042" http://localhost:8001/orders/<order_id>     # status CONFIRMED
curl "http://localhost:8003/notifications?order_id=<order_id>"                   # two notifications
docker compose logs | grep demo-corr-0001                                         # same ID in all services
```

To see the compensation path, order something over EUR 2,000, for example
`{"sku": "LAPTOP-14-PRO", "quantity": 2}`. The fake provider declines it and the order ends `CANCELLED`.

Sending the same request again with the same `Idempotency-Key` returns the first order with
`200 OK`. No second order is created.

Products the prototype knows: `KETTLE-2200`, `USB-C-CABLE`, `AIRFRYER-5L`, `TV-55-4K`,
`LAPTOP-14-PRO`, `FRIDGE-NF-400`. Prices come from the server, never from the request.

Stop everything with `docker compose down`, or `docker compose down -v` to also delete the data.

## Environment variables

Compose has working defaults. To change them, copy `.env.example` to `.env`.

| Variable | Used by | Default | Meaning |
|---|---|---|---|
| `DATABASE_URL` | all services | set per service in compose | SQLAlchemy URL of the service's own database |
| `RABBITMQ_URL` | all services | `amqp://maltashop:...@rabbitmq:5672/` | Broker connection |
| `EVENT_EXCHANGE` | all services | `maltashop.events` | Topic exchange for domain events |
| `SERVICE_NAME` | all services | the service name | Written into every log line |
| `LOG_LEVEL` | all services | `INFO` | Python log level |
| `PAYMENT_DECLINE_ABOVE_CENTS` | payment-service | `200000` | Demo rule: the fake provider declines totals above this |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | orders-db | `orders` / `orders-dev-password` / `orders` | Order database |
| `RABBITMQ_DEFAULT_USER` / `RABBITMQ_DEFAULT_PASS` | rabbitmq | `maltashop` / `maltashop-dev-password` | Broker login |
| `ORDER_SERVICE_IMAGE` | compose | `soa-maltashop-order-service:dev` | Lets CI run the exact image it built |

The passwords are development defaults so that one `docker compose up` works. All ports are bound to
`127.0.0.1`. In production, only the API gateway is exposed and secrets come from a secret store.

## Tests

Each service has its own tests. For example, for the Order service:

```bash
cd services/order-service
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                 # unit, component and contract tests
```

`scripts/smoke-test.sh` runs against the started stack and checks both the confirm path and the
cancel path. The pipeline in `.github/workflows/order-service.yml` runs all of these on every push.

## Project layout

```
services/order-service/         FastAPI + PostgreSQL; REST API and saga state
services/payment-service/       consumer; fake payment provider
services/notification-service/  consumer; customer messages
contracts/                      OrderPlaced v1 JSON Schema and example (shared contract)
scripts/smoke-test.sh           end-to-end check used locally and in CI
docs/adr/                       architecture decision records
.github/workflows/              CI/CD pipeline for the order service
```

## Known limits

- The order is saved and then the event is published in two steps. If the service crashes between
  them, the event is lost. A transactional outbox would close this gap.
- If the payment service crashes after reserving a payment but before recording the result, the order
  stays `PENDING_PAYMENT`. Production needs a timeout job that reconciles with the provider.
- There is no API gateway. `X-Customer-ID` is trusted as if the gateway had set it after checking the
  customer's token. In production, the services are reachable only from inside the cluster, and the
  gateway removes any client-supplied identity header.
- There is no Inventory service. Stock reservation is part of the design in the report, not the code.
- Tables are created at start-up. A real service would use migrations (Alembic).
