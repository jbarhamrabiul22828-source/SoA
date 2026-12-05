# ADR-001: Message broker

Status: accepted · Date: 2026-12-05

## Context

Checkout must not depend on email, shipping or the AI model, which needs events in near real time. The criteria are operational effort for two operations staff, cost, team skills, the delivery guarantees the saga needs (durable, acknowledged, dead-lettering) and replay for the data team. Volume is modest: a few hundred orders per minute at a ten-times peak.

## Decision

Use managed RabbitMQ, with quorum queues for business events and a RabbitMQ stream for browsing events, which the model can replay. Rejected alternatives: Apache Kafka, with better replay and throughput but harder to run and far beyond MaltaShop's volume; the vendor's ESB, with a licence, lock-in and central routing logic; and direct HTTP calls, which would recreate the coupling behind the March outage.

## Consequences

Teams get simple, well-documented messaging that the prototype already uses. Long-term event history is weaker than Kafka's. If the data team later needs months of replay, events can be copied to a Kafka-compatible managed service, and that is accepted technical debt.
