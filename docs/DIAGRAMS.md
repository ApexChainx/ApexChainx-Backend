# ApexChainx Architecture Diagrams

This document contains Mermaid diagrams illustrating the architecture, key data flows, and subsystem interactions of the ApexChainx backend.

---

## 1. System Overview

High-level view of the three-repo monorepo and how traffic flows through the system.

```mermaid
graph TD
    User([👤 User])
    FE[apexchainx-fe\nFrontend UI]
    BE[apexchainx-be\nBackend API ← this repo]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Celery[Celery Workers]
    SorobanAdapter[Soroban Adapter]
    Contract[apexchainx-contracts\nSoroban Smart Contracts]
    Stellar[Stellar Network]

    User -->|HTTP/S| FE
    FE -->|REST API| BE
    BE -->|SQLAlchemy ORM| DB
    BE -->|Cache / Rate limit| Redis
    BE -->|Enqueue tasks| Celery
    Celery -->|Read/Write| DB
    Celery -->|Pub/Sub| Redis
    BE -->|SLA settlement| SorobanAdapter
    SorobanAdapter -->|XDR invoke| Contract
    Contract -->|On-chain tx| Stellar
    Stellar -->|Tx result| SorobanAdapter
    SorobanAdapter -->|Settlement result| BE
    BE -->|Response| FE
    FE -->|UI update| User
```

> The frontend **never** calls contracts directly. All Soroban interactions are brokered exclusively through the backend.

---

## 2. Request Routing and Middleware Stack

Order in which an inbound request passes through the layers registered in `app/main.py`
(the last `add_middleware` call is outermost; the payload guard wraps the whole app).

```mermaid
graph LR
    Request([Inbound Request]) --> PayloadSize[PayloadSizeMiddleware]
    PayloadSize --> ETag[ETagMiddleware]
    ETag --> APIVersion[ApiVersionMiddleware]
    APIVersion --> SecurityHeaders[SecurityHeadersMiddleware]
    SecurityHeaders --> CORS[CORS]
    CORS --> Idempotency[IdempotencyMiddleware]
    Idempotency --> Correlation[CorrelationMiddleware]
    Correlation --> ContentType[ContentTypeMiddleware]
    ContentType --> Router[api_router under /api/v1]
```

Routers included by `app/api/v1/router.py`: admin, api-keys, block-poller, auth, audit, event-listener,
indexer, jobs, metrics, oauth, outages, sla, sla disputes, payments, webhooks and wallets.

---

## 3. Outage and SLA Lifecycle

```mermaid
sequenceDiagram
    participant Client
    participant API as outages router
    participant DB as PostgreSQL
    participant SLA as SLAContractAdapter

    Client->>API: POST /api/v1/outages/ (create)
    API->>DB: Insert outage
    Client->>API: POST /api/v1/outages/{id}/resolve (mttr_minutes)
    API->>DB: Advisory lock, mark resolved
    API->>SLA: calculate_sla(severity, mttr_minutes)
    SLA-->>API: status met or violated
    API->>DB: Store SLA result
    API->>DB: Create pending payment (reward or penalty)
    opt status is violated
        API->>API: trigger sla.violation webhooks
    end
    API-->>Client: {outage, sla, payment}
```

A repeat resolve with the same `mttr_minutes` returns the stored result without new side effects.

---

## 4. SLA Computation Sub-diagram

```mermaid
flowchart TD
    Start([severity + mttr_minutes]) --> Load[Load thresholds\napp/services/sla/config.py]
    Load --> Compare{mttr > threshold?}
    Compare -->|yes| Penalty[violated: penalty = overtime x penalty_per_minute]
    Compare -->|no| Reward[met: reward = reward_base x multiplier]
    Penalty --> Store[Store result, create pending payment]
    Reward --> Store
```

---

## 5. Webhook Delivery Sub-diagram

Signed, versioned webhook delivery with retry logic and circuit-breaker protection.

```mermaid
sequenceDiagram
    participant API as FastAPI BE
    participant Celery as Celery Worker
    participant Signing as Webhook Signing\nService
    participant Breaker as Circuit Breaker
    participant Consumer as Webhook Consumer

    API->>Celery: Enqueue dispatch_webhook_delivery\n(delivery_id)
    Celery->>Signing: sign_payload(event, secret, version)
    Signing-->>Celery: X-Webhook-Signature + X-Webhook-Signature-Version

    loop Retry (up to max_retries)
        Celery->>Breaker: check circuit state
        alt Circuit OPEN
            Breaker-->>Celery: reject (backoff)
        else Circuit CLOSED / HALF-OPEN
            Celery->>Consumer: POST event + signature headers
            alt 2xx response
                Consumer-->>Celery: success
                Celery->>Breaker: record success
            else 4xx / 5xx / timeout
                Consumer-->>Celery: failure
                Celery->>Breaker: record failure
                Celery->>Celery: exponential backoff
            end
        end
    end
```

---

## 6. Authentication and Token Flow

JWT-based authentication with token families and refresh token rotation.

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI BE
    participant AuthStore as Auth Store
    participant TokenFamilyRepo as Token Family\nRepository
    participant RateLimit as Rate Limiter\n(Redis)

    Client->>API: POST /api/v1/auth/login
    API->>RateLimit: Check login rate limit
    RateLimit-->>API: allowed / blocked
    API->>AuthStore: verify credentials
    AuthStore-->>API: user record
    API->>TokenFamilyRepo: Create token family
    API-->>Client: access_token + refresh_token

    Client->>API: POST /api/v1/auth/refresh
    API->>TokenFamilyRepo: Validate refresh token family
    alt family valid + token not revoked
        TokenFamilyRepo-->>API: OK
        API-->>Client: new access_token + rotated refresh_token
    else token reuse detected
        TokenFamilyRepo-->>API: REUSE DETECTED → revoke family
        API-->>Client: 401 Unauthorized
    end
```

---

## 7. Component Dependency Map

Static dependency map between the major application layers.

```mermaid
graph BT
    Routes[API Route Handlers\napp/api/v1/endpoints/]
    Services[Domain Services\napp/services/]
    Repos[Repositories\napp/repositories/]
    Models[ORM Models\napp/models/orm/]
    DB[(PostgreSQL\nvia SQLAlchemy)]
    Cache[(Redis\ncache + rate limit)]
    Tasks[Celery Tasks\napp/tasks/]
    Config[Settings\napp/core/config.py]

    Routes --> Services
    Routes --> Repos
    Services --> Repos
    Services --> Cache
    Repos --> Models
    Models --> DB
    Tasks --> Services
    Tasks --> Repos
    Config --> Services
    Config --> Routes
```

---

*Diagrams render natively in GitHub Markdown. Use [mermaid.live](https://mermaid.live) for local preview.*
