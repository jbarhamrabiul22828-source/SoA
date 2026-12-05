# ADR-002: Observability stack

Status: accepted · Date: 2026-12-05

## Context

Logs are local files today, there is no dashboard and customers find incidents first. MaltaShop needs logs, metrics and traces linked by one correlation ID. The criteria are cost at MaltaShop's size, effort for two operations staff, use of open standards to avoid lock-in, and alerting to a phone.

## Decision

Instrument every service with OpenTelemetry and send all signals through an OpenTelemetry Collector to Grafana Cloud's managed Loki, Prometheus and Tempo, with Grafana alerting. Rejected alternatives: a self-hosted Elasticsearch, Logstash and Kibana stack, because it is heavy to run and covers logs better than metrics and traces; Datadog, which is excellent but priced per host, so the bill grows with every node the autoscaler adds; and plain CloudWatch, which would tie the telemetry to one cloud.

## Consequences

Little to operate, and the bill grows with data volume, so log levels and retention need watching. Because services emit OpenTelemetry rather than vendor formats, moving to self-hosted Grafana tools later is a configuration change.
