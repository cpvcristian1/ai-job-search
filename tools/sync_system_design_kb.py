#!/usr/bin/env python3
"""
Sync public System Design topic metadata from perixtar/Tech-OA-Interview-Questions
(formats/system-design.md) and enrich it locally into data/system-design-kb.json.

Never scrapes fastprep.io or third-party sites; only uses the public Markdown
index to derive taxonomy, company tags, and structured original System Design cards.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SOURCE_URL = (
    "https://raw.githubusercontent.com/perixtar/"
    "Tech-OA-Interview-Questions/master/formats/system-design.md"
)

ARCHETYPES = [
    {
        "domain": "rate-limiting-infra",
        "patterns": [
            "rate limit", "limiter", "throttle", "quota", "api gateway",
            "load balancer", "proxy", "firewall", "ddos"
        ],
        "components": [
            "API Gateway / Edge Envoy",
            "Token Bucket / Sliding Window in Redis (Lua atomic)",
            "Config control plane + gossip/pub-sub sync",
            "Async metrics & telemetry pipeline"
        ],
        "requirements": [
            "Sub-5 ms overhead per request at edge",
            "Configurable rules per tenant, IP, endpoint, and tier",
            "Graceful fail-open vs fail-closed policy on store outage"
        ],
        "bottlenecks": [
            "Hot keys on Redis shards for high-traffic tenants",
            "Clock skew across distributed nodes in sliding-window counters",
            "Network round-trip latency on every inbound API call"
        ],
        "tradeoffs": [
            "Local in-memory approximation + periodic sync vs strict centralized Redis consistency",
            "Token bucket (allows bursts) vs leaky bucket (smooth egress)"
        ],
        "clarifying_questions": [
            "Is strict global accuracy required or is slight over-admission during partition acceptable?",
            "Should limits apply per user, IP, API key, or tenant tier?",
            "Expected peak QPS and p99 latency budget for the check?"
        ],
    },
    {
        "domain": "storage-cache",
        "patterns": [
            "url shorten", "tinyurl", "pastebin", "key-value", "kv store",
            "cache", "lru", "blob", "object storage", "s3", "file storage",
            "dropbox", "google drive", "distributed lock", "unique id", "id generator"
        ],
        "components": [
            "Stateless API tier with consistent-hashing router",
            "Partitioned KV / metadata DB + object blob store",
            "Write-through / read-through distributed cache (Redis/Memcached)",
            "Async replication, compaction, and GC workers"
        ],
        "requirements": [
            "High read/write throughput with predictable p99 latency",
            "Durability, replication factor >= 3, and TTL/expiration support",
            "Collision-free ID/key generation and hot-key protection"
        ],
        "bottlenecks": [
            "Hot-partition skew on viral keys or celebrity read bursts",
            "Cache stampede / thundering herd on key expiry",
            "Cross-region replication lag vs stale reads"
        ],
        "tradeoffs": [
            "Strong consistency (quorum/Raft) vs low-latency eventual consistency",
            "Base62 counter/KGS vs Snowflake-style decentralized 64-bit IDs"
        ],
        "clarifying_questions": [
            "Read-to-write ratio and average payload/object size?",
            "Required durability SLA and whether read-after-write consistency is mandatory?",
            "Retention policy, custom aliases, or analytics requirements?"
        ],
    },
    {
        "domain": "messaging-streaming",
        "patterns": [
            "chat", "whatsapp", "slack", "discord", "messaging", "notification",
            "alert", "kafka", "pub/sub", "pubsub", "event", "queue", "webhook",
            "log aggregation", "telemetry", "metrics"
        ],
        "components": [
            "WebSocket / SSE / gRPC connection gateways",
            "Partitioned append-only broker (Kafka/Pulsar) with consumer groups",
            "Presence & session registry (Redis) + device push relays (APNs/FCM)",
            "Idempotent delivery workers + Dead-Letter Queue (DLQ)"
        ],
        "requirements": [
            "At-least-once delivery with client-side deduplication (idempotency keys)",
            "Per-conversation or per-partition ordering guarantees",
            "Backpressure handling, retries with exponential backoff, and DLQ"
        ],
        "bottlenecks": [
            "Fan-out amplification in large groups or broadcast topics",
            "Consumer lag spikes during downstream outages",
            "Sticky connection state across millions of idle mobile sockets"
        ],
        "tradeoffs": [
            "At-least-once + idempotent consumers vs expensive distributed exactly-once",
            "Long-polling / SSE vs stateful bidirectional WebSockets"
        ],
        "clarifying_questions": [
            "Ordering scope: global, per-channel, or per-sender?",
            "Max group size / fan-out factor and message retention window?",
            "Delivery semantics needed: best-effort, at-least-once, or strict FIFO?"
        ],
    },
    {
        "domain": "search-ranking",
        "patterns": [
            "search", "autocomplete", "typeahead", "crawler", "web crawler",
            "index", "leaderboard", "ranking", "top k", "trending", "recommendation"
        ],
        "components": [
            "Query parser + prefix Trie / inverted index / vector HNSW shards",
            "Scatter-gather aggregator with early termination & query cache",
            "Async ingestion / crawler frontier + deduplication bloom filter",
            "Near-real-time segment builder + offline ML re-ranker"
        ],
        "requirements": [
            "Low-latency top-K retrieval (<100 ms for typeahead, <300 ms search)",
            "Freshness SLA for newly ingested or updated items",
            "Typo tolerance, prefix matching, and personalized/popular ranking"
        ],
        "bottlenecks": [
            "Tail latency amplification across scatter-gather index shards",
            "Write-amplification during frequent Trie or inverted-index rebuilds",
            "Hot queries and crawler politeness / URL frontier contention"
        ],
        "tradeoffs": [
            "Precomputed top-K Trie nodes vs dynamic runtime merging",
            "Freshness (small frequent segments) vs query speed (compacted segments)"
        ],
        "clarifying_questions": [
            "Corpus size, query QPS, and acceptable staleness for new items?",
            "Exact keyword match, prefix autocomplete, or semantic/hybrid ranking?",
            "Personalization vs global popularity?"
        ],
    },
    {
        "domain": "realtime-collab",
        "patterns": [
            "collaborat", "google docs", "figma", "whiteboard", "typing race",
            "multiplayer", "game", "matchmaking", "auction", "bidding",
            "calendar", "booking", "reservation", "ticketmaster", "seat"
        ],
        "components": [
            "Authoritative room/shard coordinator (stateful WebSocket servers)",
            "CRDT / OT state engine or optimistic concurrency DB locks",
            "Snapshot store + append-only operation log for replay",
            "Heartbeat, anti-cheat / server-side validation, and clock sync"
        ],
        "requirements": [
            "Conflict-free concurrent state convergence across participants",
            "Low end-to-end state broadcast (<100 ms in-region)",
            "Fairness / no double-booking under high contention bursts"
        ],
        "bottlenecks": [
            "Single-room/hot-event lock contention (e.g., concert ticket drop)",
            "State divergence under packet loss or client clock drift",
            "Memory pressure from keeping active room logs hot"
        ],
        "tradeoffs": [
            "CRDTs (peer-friendly, larger metadata) vs OT (central server, simpler history)",
            "Virtual waiting room + Redis inventory holds vs pessimistic SQL row locks"
        ],
        "clarifying_questions": [
            "Peak concurrent users per room/event and fairness guarantees?",
            "Can state tolerate eventual convergence (CRDT) or does it require strict serialization?",
            "Offline editing / reconnect reconciliation needed?"
        ],
    },
    {
        "domain": "payments-ledger",
        "patterns": [
            "payment", "stripe", "paypal", "wallet", "ledger", "billing",
            "coupon", "promo", "checkout", "escrow", "bank", "transfer",
            "fraud", "stock", "trading", "order book", "ad click", "ad billing"
        ],
        "components": [
            "Idempotent Payment / Order API with client idempotency keys",
            "Double-entry append-only ledger DB (ACID / Serializable)",
            "Transactional Outbox + CDC (Debezium/Kafka) to PSP gateways",
            "Async reconciliation engine, audit trail, and fraud scoring"
        ],
        "requirements": [
            "Zero double-charges and strict monetary conservation (double-entry)",
            "Full auditability (immutable ledger entries, never in-place UPDATEs)",
            "Graceful recovery from external PSP timeouts or webhook retries"
        ],
        "bottlenecks": [
            "Serializable transaction contention on popular merchant/house accounts",
            "Slow synchronous third-party payment gateway calls holding DB locks",
            "Out-of-order PSP webhooks vs synchronous client polling"
        ],
        "tradeoffs": [
            "Two-phase ledger (pending -> settled) vs synchronous single-step commit",
            "Sharded account balances / sub-ledgers vs single global hot account row"
        ],
        "clarifying_questions": [
            "Multi-currency / FX conversion and settlement latency requirements?",
            "Strict ACID ledger per transaction vs batch reconciliation?",
            "Expected TPS during peak events (e.g., flash sale / coupon drop)?"
        ],
    },
    {
        "domain": "media-cdn",
        "patterns": [
            "video", "youtube", "netflix", "tiktok", "spotify", "audio",
            "streaming", "live", "cdn", "image", "photo", "instagram",
            "transcod", "desktop client", "resource loader"
        ],
        "components": [
            "Chunked multipart upload service + presigned object URLs",
            "DAG transcoding pipeline (HLS/DASH ABR bitrates & thumbnails)",
            "Multi-tier CDN (edge PoPs + origin shield) with signed URLs",
            "Metadata & playback telemetry pipeline (QoE, buffering)"
        ],
        "requirements": [
            "Adaptive bitrate streaming (ABR) for heterogeneous client networks",
            "Low startup latency (<1 s) via edge caching and pre-fetching",
            "Resumable chunked uploads and checksum verification"
        ],
        "bottlenecks": [
            "Origin bandwidth spikes on cache misses (mitigated by origin shield)",
            "CPU/GPU transcoding backlog on long 4K uploads or live spikes",
            "Storage cost explosion across multiple codecs/resolutions"
        ],
        "tradeoffs": [
            "Eager pre-transcoding all rungs vs lazy on-demand transcoding for long tail",
            "LL-HLS / WebRTC for ultra-low-latency live vs standard HLS for scale"
        ],
        "clarifying_questions": [
            "Live streaming (<3 s latency) or VOD (Video on Demand)?",
            "Average file size, target resolutions, and global vs regional audience?",
            "DRM, private signed URLs, or public content?"
        ],
    },
    {
        "domain": "geo-dispatch",
        "patterns": [
            "uber", "lyft", "doordash", "delivery", "ride", "driver", "courier",
            "proximity", "yelp", "maps", "location", "geofenc", "fleet", "tracking"
        ],
        "components": [
            "High-frequency location ingestion gateway (UDP/gRPC/WebSocket)",
            "Spatial index in memory (H3 / S2 cells or Quadtree) partitioned by region",
            "Dispatch & matching service (ETA matrix + bipartite assignment)",
            "Trip state machine (event-sourced) + time-series archive"
        ],
        "requirements": [
            "Handle frequent location pings (every 3–5 s per active mover)",
            "Sub-second nearest-K / radius lookup within city cells",
            "Atomic offer/accept locking so two riders don't claim one driver"
        ],
        "bottlenecks": [
            "Write amplification if updating persistent SQL DB on every GPS ping",
            "Cross-cell boundary queries and uneven density (airports/downtown)",
            "Stale driver locations causing failed dispatch matches"
        ],
        "tradeoffs": [
            "H3 / S2 hexagonal cells (uniform neighbors) vs Geohash (prefix strings)",
            "Ephemeral in-memory spatial state + TTL vs durable DB writes on every ping"
        ],
        "clarifying_questions": [
            "Active moving entities count and GPS update frequency?",
            "Matching criteria: straight-line distance or real road-network ETA?",
            "Historical location playback / compliance retention required?"
        ],
    },
    {
        "domain": "feed-social",
        "patterns": [
            "news feed", "feed", "timeline", "twitter", "facebook", "reddit",
            "forum", "comment", "follow", "social", "like", "upvote", "post"
        ],
        "components": [
            "Post write service + media attachment pipeline",
            "Hybrid Fan-out workers (fan-out-on-write for normal, on-read for celebs)",
            "Per-user timeline cache (Redis sorted sets) + ranking service",
            "Social graph store + async engagement counter aggregator"
        ],
        "requirements": [
            "Fast timeline reads (<150 ms) with cursor-based pagination",
            "Graceful handling of celebrity accounts (millions of followers)",
            "Eventual consistency on like/view counters without DB row locks"
        ],
        "bottlenecks": [
            "Fan-out-on-write storms from high-follower accounts",
            "Hot-row contention on viral post like/comment counters",
            "Duplicate posts or stale deletes in precomputed timelines"
        ],
        "tradeoffs": [
            "Push (fan-out-on-write) vs Pull (fan-out-on-read) vs Hybrid threshold",
            "Sharded Redis write-behind counters vs exact synchronous SQL increments"
        ],
        "clarifying_questions": [
            "Chronological feed or ML-ranked personalized feed?",
            "Max follower skew and read-to-write ratio?",
            "Nested comment trees or flat paginated replies?"
        ],
    },
    {
        "domain": "orchestration-workflows",
        "patterns": [
            "scheduler", "job", "cron", "workflow", "orchestrat", "dag",
            "temporal", "task queue", "ci/cd", "deploy", "feature flag",
            "config", "experiment", "a/b test", "code execution", "sandbox"
        ],
        "components": [
            "Workflow / DAG control plane + persistent state store",
            "Time-wheel / partitioned delay queue + worker lease manager",
            "Sandboxed execution workers (containers/microVMs) with heartbeats",
            "Fencing tokens, retry policies, and step history log"
        ],
        "requirements": [
            "Durable execution surviving worker crashes and restarts",
            "Heartbeat + lease expiration to detect zombie tasks safely",
            "Idempotent step execution and bounded concurrency per tenant"
        ],
        "bottlenecks": [
            "DB polling storms on large delayed-job tables",
            "Noisy-neighbor starvation across shared worker pools",
            "Duplicate execution during network partitions (split-brain leases)"
        ],
        "tradeoffs": [
            "Pull-based worker leasing vs push-based dispatch",
            "Timer wheel / Redis ZSET buckets vs periodic SQL range scans"
        ],
        "clarifying_questions": [
            "Scale of concurrent workflows, step duration, and timer precision?",
            "Are steps idempotent or do we need saga/compensation support?",
            "Multi-tenant isolation requirements (untrusted code vs internal jobs)?"
        ],
    },
    {
        "domain": "ml-ai-infra",
        "patterns": [
            "llm", "inference", "rag", "vector", "embedding", "model serving",
            "feature store", "ml ", "ai ", "training", "gpu", "eval", "agent"
        ],
        "components": [
            "Token-aware API gateway + semantic/KV prompt cache",
            "Dynamic batching / PagedAttention GPU inference router",
            "Hybrid retrieval layer (BM25 + HNSW vector index) + reranker",
            "Async eval, guardrail, and token-accounting pipeline"
        ],
        "requirements": [
            "Low Time-To-First-Token (TTFT) with SSE token streaming",
            "High GPU utilization via continuous batching and prefix caching",
            "Tenant rate limiting by tokens-per-minute (TPM), not just RPM"
        ],
        "bottlenecks": [
            "GPU VRAM exhaustion from long-context KV caches",
            "Head-of-line blocking when mixing short and very long prompts",
            "Embedding freshness lag and vector index memory footprint"
        ],
        "tradeoffs": [
            "Quantized smaller models (low latency/cost) vs flagship models (reasoning)",
            "Prefill/decode disaggregation vs unified inference replicas"
        ],
        "clarifying_questions": [
            "Target TTFT, total latency SLA, and expected context window size?",
            "Token budget / cost ceiling and whether streaming is required?",
            "Corpus update rate and multi-tenant data isolation?"
        ],
    },
]

DEFAULT_ARCHETYPE = {
    "domain": "general-distributed",
    "components": [
        "API Gateway / L7 Load Balancer with auth & rate limiting",
        "Stateless application services partitioned by domain entity",
        "Primary persistent store (sharded SQL/NoSQL) + distributed cache",
        "Async event bus (Kafka/SQS) for decoupled background workflows"
    ],
    "requirements": [
        "Clear functional APIs, data model, and read/write scaling targets",
        "High availability (multi-AZ), graceful degradation, and observability",
        "Idempotency on mutating endpoints and explicit consistency boundaries"
    ],
    "bottlenecks": [
        "Single-writer database saturation and hot-key skew",
        "Synchronous cascading failures under downstream latency spikes",
        "Unbounded queues or missing backpressure"
    ],
    "tradeoffs": [
        "SQL (ACID, joins) vs NoSQL (horizontal write scale, flexible schema)",
        "Synchronous strong consistency vs async eventual consistency"
    ],
    "clarifying_questions": [
        "Core 2–3 user flows and out-of-scope features for the 45-min design?",
        "Expected DAU, peak QPS, read/write ratio, and data retention?",
        "Latency SLOs and consistency vs availability priority (CAP)?"
    ],
}

ES_TRANSLATIONS = {
    "rate-limiting-infra": {
        "components": [
            "API Gateway / Edge Envoy",
            "Token Bucket / Sliding Window en Redis (script Lua atómico)",
            "Plano de control de reglas + sincronización por pub-sub/gossip",
            "Pipeline asíncrono de métricas y telemetría"
        ],
        "requirements": [
            "Sobrecoste <5 ms por petición en el borde",
            "Reglas configurables por tenant, IP, endpoint y plan",
            "Política clara de fail-open frente a fail-closed si cae la caché"
        ],
        "bottlenecks": [
            "Claves calientes (hot keys) en shards de Redis para clientes con mucho tráfico",
            "Desfase de reloj entre nodos en ventanas deslizantes distribuidas",
            "Latencia de red síncrona en cada petición entrante"
        ],
        "tradeoffs": [
            "Aproximación local en memoria con sync periódico frente a Redis centralizado estricto",
            "Token bucket (permite ráfagas) frente a leaky bucket (salida uniforme)"
        ],
        "clarifying_questions": [
            "¿Hace falta precisión global estricta o se tolera cierto exceso durante particiones?",
            "¿El límite aplica por usuario, IP, API key o nivel de tenant?",
            "¿QPS pico esperado y presupuesto de latencia p99?"
        ],
    },
    "storage-cache": {
        "components": [
            "Capa API stateless con router por consistent hashing",
            "Base de metadatos/KV particionada + almacenamiento de objetos (blobs)",
            "Caché distribuida write-through / read-through (Redis/Memcached)",
            "Workers asíncronos de replicación, compactación y TTL/GC"
        ],
        "requirements": [
            "Alto throughput de lectura/escritura con p99 predecible",
            "Durabilidad con factor de replicación >= 3 y soporte de expiración/TTL",
            "Generación de IDs sin colisiones y protección ante claves calientes"
        ],
        "bottlenecks": [
            "Desbalanceo de particiones por claves virales o picos de lectura",
            "Cache stampede / thundering herd al expirar claves populares",
            "Retardo de replicación multirregión frente a lecturas obsoletas"
        ],
        "tradeoffs": [
            "Consistencia fuerte (quórum/Raft) frente a consistencia eventual de baja latencia",
            "Contador Base62/KGS frente a IDs descentralizados tipo Snowflake de 64 bits"
        ],
        "clarifying_questions": [
            "¿Ratio lectura/escritura y tamaño medio de cada objeto o registro?",
            "¿SLA de durabilidad y si es obligatoria la consistencia read-after-write?",
            "¿Política de retención, alias personalizados o analítica de accesos?"
        ],
    },
    "messaging-streaming": {
        "components": [
            "Gateways de conexión WebSocket / SSE / gRPC",
            "Broker particionado append-only (Kafka/Pulsar) con consumer groups",
            "Registro de presencia/sesiones (Redis) + push relays (APNs/FCM)",
            "Workers de entrega idempotentes + Dead-Letter Queue (DLQ)"
        ],
        "requirements": [
            "Entrega at-least-once con deduplicación en cliente (claves de idempotencia)",
            "Garantías de orden por conversación o partición",
            "Control de backpressure, reintentos con backoff exponencial y DLQ"
        ],
        "bottlenecks": [
            "Amplificación de fan-out en grupos grandes o canales broadcast",
            "Acumulación de lag en consumidores cuando caen servicios downstream",
            "Estado de millones de sockets móviles inactivos"
        ],
        "tradeoffs": [
            "At-least-once + consumidores idempotentes frente a exactly-once distribuido costoso",
            "Long-polling / SSE frente a WebSockets bidireccionales con estado"
        ],
        "clarifying_questions": [
            "¿Alcance del orden: global, por canal o por remitente?",
            "¿Tamaño máximo de grupo / factor de fan-out y ventana de retención?",
            "¿Semántica de entrega requerida: best-effort, at-least-once o FIFO estricto?"
        ],
    },
    "search-ranking": {
        "components": [
            "Parser de consulta + Trie de prefijos / índice invertido / shards HNSW",
            "Agregador scatter-gather con terminación temprana y caché de queries",
            "Ingesta asíncrona / crawler frontier + bloom filter de deduplicación",
            "Constructor de segmentos casi en tiempo real + re-ranker ML offline"
        ],
        "requirements": [
            "Recuperación top-K en baja latencia (<100 ms autocompletado, <300 ms búsqueda)",
            "Frescura acotada para elementos recién creados o actualizados",
            "Tolerancia a erratas, búsqueda por prefijo y ranking por popularidad/personalización"
        ],
        "bottlenecks": [
            "Amplificación de latencia de cola entre múltiples shards scatter-gather",
            "Amplificación de escritura al reconstruir Tries o índices invertidos frecuentes",
            "Consultas calientes y contención en la frontera de rastreo"
        ],
        "tradeoffs": [
            "Nodos Trie top-K precalculados frente a fusión dinámica en tiempo de consulta",
            "Frescura (segmentos pequeños) frente a velocidad de consulta (segmentos compactados)"
        ],
        "clarifying_questions": [
            "¿Tamaño del corpus, QPS de búsqueda y frescura máxima aceptable?",
            "¿Coincidencia exacta, autocompletado por prefijo o búsqueda semántica híbrida?",
            "¿Ranking personalizado por usuario o popularidad global?"
        ],
    },
    "realtime-collab": {
        "components": [
            "Coordinador autoritativo de sala/shard (servidores WebSocket con estado)",
            "Motor CRDT / OT o bloqueos optimistas en base de datos",
            "Almacén de snapshots + log append-only de operaciones para replay",
            "Heartbeats, validación en servidor y sincronización de relojes"
        ],
        "requirements": [
            "Convergencia sin conflictos entre ediciones concurrentes",
            "Difusión de estado en baja latencia (<100 ms intrarregión)",
            "Equidad y cero doble reserva bajo ráfagas de alta contención"
        ],
        "bottlenecks": [
            "Contención de bloqueo en una sola sala o evento viral (venta de entradas)",
            "Divergencia de estado ante pérdida de paquetes o deriva de reloj",
            "Consumo de memoria manteniendo logs calientes de salas activas"
        ],
        "tradeoffs": [
            "CRDTs (tolerantes a offline, mayor metadato) frente a OT (servidor central)",
            "Sala de espera virtual + reservas temporales en Redis frente a bloqueos SQL pesimistas"
        ],
        "clarifying_questions": [
            "¿Usuarios concurrentes pico por sala/evento y garantías de equidad?",
            "¿Tolera convergencia eventual (CRDT) o exige serialización estricta?",
            "¿Se necesita edición offline y reconciliación al reconectar?"
        ],
    },
    "payments-ledger": {
        "components": [
            "API de pagos idempotente con claves de idempotencia del cliente",
            "Ledger append-only de doble entrada (ACID / Serializable)",
            "Transactional Outbox + CDC (Debezium/Kafka) hacia pasarelas PSP",
            "Motor asíncrono de conciliación, auditoría y detección de fraude"
        ],
        "requirements": [
            "Cero cobros duplicados y conservación monetaria estricta (doble partida)",
            "Trazabilidad completa (asientos inmutables, nunca UPDATE in-place)",
            "Recuperación segura ante timeouts de PSP o webhooks duplicados/desordenados"
        ],
        "bottlenecks": [
            "Contención en transacciones serializables sobre cuentas muy activas",
            "Llamadas síncronas lentas a pasarelas externas reteniendo locks de BD",
            "Webhooks fuera de orden frente a polling del cliente"
        ],
        "tradeoffs": [
            "Ledger en dos fases (pendiente -> liquidado) frente a commit síncrono único",
            "Sub-cuentas particionadas frente a una fila global caliente para saldos"
        ],
        "clarifying_questions": [
            "¿Multidivisa / conversión FX y SLA de liquidación?",
            "¿Libro mayor ACID estricto por operación o conciliación por lotes?",
            "¿TPS pico esperado en eventos flash (cupones o campañas)?"
        ],
    },
    "media-cdn": {
        "components": [
            "Servicio de subida multiparte resumible + URLs prefirmadas a object storage",
            "Pipeline DAG de transcodificación (HLS/DASH ABR y miniaturas)",
            "CDN multicapa (PoPs en borde + origin shield) con URLs firmadas",
            "Pipeline de telemetría QoE (buffering, bitrate, errores)"
        ],
        "requirements": [
            "Streaming adaptativo (ABR) según el ancho de banda del cliente",
            "Arranque rápido (<1 s) mediante caché en borde y prefetch",
            "Subidas reanudables por fragmentos con verificación de checksum"
        ],
        "bottlenecks": [
            "Picos hacia el origen en fallos de caché (mitigados con origin shield)",
            "Cola de transcodificación CPU/GPU en subidas 4K o eventos en directo",
            "Explosión de almacenamiento por múltiples códecs y resoluciones"
        ],
        "tradeoffs": [
            "Pre-transcodificar todos los perfiles frente a transcodificación bajo demanda",
            "LL-HLS / WebRTC para directo ultrarrápido frente a HLS estándar a gran escala"
        ],
        "clarifying_questions": [
            "¿Directo en vivo (<3 s de latencia) o vídeo bajo demanda (VOD)?",
            "¿Tamaño medio, resoluciones objetivo y audiencia global o regional?",
            "¿Requiere DRM, URLs privadas firmadas o contenido público?"
        ],
    },
    "geo-dispatch": {
        "components": [
            "Gateway de ingesta de ubicaciones de alta frecuencia (UDP/gRPC/WebSocket)",
            "Índice espacial en memoria (celdas H3 / S2 o Quadtree) particionado por región",
            "Servicio de despacho y emparejamiento (matriz de ETA + asignación)",
            "Máquina de estados del viaje (event-sourced) + archivo de series temporales"
        ],
        "requirements": [
            "Soportar pings GPS frecuentes (cada 3–5 s por entidad activa)",
            "Búsqueda subsegundo de K más cercanos dentro de celdas urbanas",
            "Bloqueo atómico de asignación para no emparejar un conductor con dos viajes"
        ],
        "bottlenecks": [
            "Amplificación de escritura si se persiste cada ping GPS en SQL",
            "Consultas en bordes de celda y alta densidad en aeropuertos/centro",
            "Posiciones desactualizadas que provocan rechazos en el emparejamiento"
        ],
        "tradeoffs": [
            "Celdas hexagonales H3 / S2 (vecinos uniformes) frente a Geohash",
            "Estado espacial efímero en memoria + TTL frente a persistencia síncrona en disco"
        ],
        "clarifying_questions": [
            "¿Número de entidades activas simultáneas y frecuencia de actualización GPS?",
            "¿Emparejamiento por distancia lineal o ETA real sobre grafo vial?",
            "¿Se requiere histórico de trayectos para auditoría o replay?"
        ],
    },
    "feed-social": {
        "components": [
            "Servicio de publicación + pipeline asíncrono de adjuntos multimedia",
            "Workers de fan-out híbrido (push para normales, pull para celebridades)",
            "Caché de timeline por usuario (Redis Sorted Sets) + servicio de ranking",
            "Grafo social + agregador asíncrono de contadores de interacción"
        ],
        "requirements": [
            "Lectura rápida del timeline (<150 ms) con paginación por cursor",
            "Manejo seguro de cuentas con millones de seguidores (celebridades)",
            "Consistencia eventual en contadores de likes/vistas sin locks de fila"
        ],
        "bottlenecks": [
            "Tormentas de fan-out-on-write al publicar cuentas masivas",
            "Contención en filas calientes de contadores de posts virales",
            "Publicaciones duplicadas o borrados tardíos en timelines precalculados"
        ],
        "tradeoffs": [
            "Push (fan-out-on-write) frente a Pull (fan-out-on-read) frente a umbral híbrido",
            "Contadores write-behind en Redis shardado frente a incrementos SQL síncronos"
        ],
        "clarifying_questions": [
            "¿Feed cronológico estricto o rankeado con ML?",
            "¿Asimetría máxima de seguidores y ratio lectura/escritura?",
            "¿Árboles de comentarios anidados o lista plana paginada?"
        ],
    },
    "orchestration-workflows": {
        "components": [
            "Plano de control de workflows/DAG + almacén persistente de estado",
            "Rueda temporal / cola de retardos particionada + gestor de leases",
            "Workers aislados (contenedores/microVMs) con heartbeats periódicos",
            "Fencing tokens, políticas de reintento e historial inmutable de pasos"
        ],
        "requirements": [
            "Ejecución durable que sobreviva a caídas y reinicios de workers",
            "Detección segura de tareas zombi mediante heartbeats y expiración de lease",
            "Ejecución idempotente por paso y concurrencia acotada por tenant"
        ],
        "bottlenecks": [
            "Tormentas de polling en tablas grandes de jobs diferidos",
            "Vecinos ruidosos saturando pools compartidos de ejecución",
            "Ejecución duplicada durante particiones de red (split-brain en leases)"
        ],
        "tradeoffs": [
            "Leasing basado en pull por workers frente a despacho push central",
            "Timer wheel / ZSETs en Redis frente a escaneos periódicos por rango en SQL"
        ],
        "clarifying_questions": [
            "¿Escala de workflows concurrentes, duración media y precisión del temporizador?",
            "¿Los pasos son idempotentes o requieren compensaciones tipo Saga?",
            "¿Nivel de aislamiento requerido (código externo no confiable vs jobs internos)?"
        ],
    },
    "ml-ai-infra": {
        "components": [
            "API Gateway consciente de tokens + caché semántica / de prefijos KV",
            "Router de inferencia GPU con batching continuo y PagedAttention",
            "Capa de recuperación híbrida (BM25 + índice vectorial HNSW) + reranker",
            "Pipeline asíncrono de evaluación, guardrails y contabilidad de tokens"
        ],
        "requirements": [
            "Bajo Time-To-First-Token (TTFT) con streaming SSE token a token",
            "Alta utilización de GPU mediante batching dinámico y prefix caching",
            "Rate limiting por tokens por minuto (TPM) además de peticiones por minuto"
        ],
        "bottlenecks": [
            "Agotamiento de VRAM en GPU por cachés KV de contextos largos",
            "Bloqueo head-of-line al mezclar prompts cortos con contextos extensos",
            "Desfase de frescura en embeddings y huella en RAM del índice vectorial"
        ],
        "tradeoffs": [
            "Modelos cuantizados pequeños (baja latencia/coste) frente a modelos grandes",
            "Desagregación prefill/decode frente a réplicas unificadas"
        ],
        "clarifying_questions": [
            "¿TTFT objetivo, latencia total máxima y ventana de contexto esperada?",
            "¿Presupuesto de tokens por petición y obligatoriedad de streaming?",
            "¿Tasa de actualización del corpus y aislamiento entre tenants?"
        ],
    },
    "general-distributed": {
        "components": [
            "API Gateway / Load Balancer L7 con autenticación y rate limiting",
            "Servicios stateless particionados por entidad de dominio",
            "Almacén persistente principal (SQL/NoSQL shardado) + caché distribuida",
            "Bus de eventos asíncrono (Kafka/SQS) para flujos desacoplados"
        ],
        "requirements": [
            "APIs funcionales claras, modelo de datos y objetivos de escala",
            "Alta disponibilidad (multi-AZ), degradación elegante y observabilidad",
            "Idempotencia en escrituras y fronteras explícitas de consistencia"
        ],
        "bottlenecks": [
            "Saturación de un único nodo escritor y sesgo por claves calientes",
            "Fallos en cascada por llamadas síncronas ante picos de latencia",
            "Colas sin cota o ausencia de backpressure"
        ],
        "tradeoffs": [
            "SQL (ACID, joins) frente a NoSQL (escala horizontal de escritura)",
            "Consistencia fuerte síncrona frente a consistencia eventual asíncrona"
        ],
        "clarifying_questions": [
            "¿Cuáles son los 2–3 flujos principales y qué queda fuera de alcance?",
            "¿DAU esperado, QPS pico, ratio lectura/escritura y retención?",
            "¿SLOs de latencia y prioridad entre consistencia y disponibilidad (CAP)?"
        ],
    },
}

ROW_RE = re.compile(
    r"^\|\s*\*\*(?P<companies>[^*]+?)\*\*\s*\|\s*\[(?P<title>[^\]]+)\]\([^)]+\)\s*\|\s*[^|]*\|\s*(?P<updated>[^|]+?)\s*\|$"
)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:80] or "system-design-topic"


def classify_archetype(title: str) -> dict:
    lower = title.lower()
    for arch in ARCHETYPES:
        if any(pat in lower for pat in arch["patterns"]):
            return arch
    return DEFAULT_ARCHETYPE


def extract_keywords(title: str, domain: str, companies: list[str]) -> list[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", f"{title} {domain}".lower())
    stop = {"design", "and", "for", "with", "the", "system", "service", "platform", "build"}
    seen: list[str] = []
    for tok in tokens:
        if tok not in stop and tok not in seen:
            seen.append(tok)
    for c in companies[:5]:
        cl = c.lower()
        if cl not in seen:
            seen.append(cl)
    return seen[:16]


def clean_updated(raw: str) -> str:
    # Strip leading freshness emoji (e.g. fire/new) while keeping readable date
    return re.sub(r"^[^\w]+", "", raw).strip()


def parse_markdown_table(markdown_text: str) -> list[dict]:
    entries: list[dict] = []
    seen_ids: dict[str, int] = {}

    for line in markdown_text.splitlines():
        line = line.strip()
        m = ROW_RE.match(line)
        if not m:
            continue
        companies = [c.strip() for c in m.group("companies").split("/") if c.strip()]
        title = m.group("title").strip()
        updated = clean_updated(m.group("updated"))
        arch = classify_archetype(title)

        base_id = slugify(title)
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        entry_id = base_id if count == 1 else f"{base_id}-{count}"

        entries.append(
            {
                "id": entry_id,
                "title": title,
                "companies": companies,
                "updated": updated,
                "domain": arch["domain"],
                "keywords": extract_keywords(title, arch["domain"], companies),
                "clarifying_questions": arch["clarifying_questions"],
                "requirements": arch["requirements"],
                "components": arch["components"],
                "bottlenecks": arch["bottlenecks"],
                "tradeoffs": arch["tradeoffs"],
                "es": ES_TRANSLATIONS.get(arch["domain"], ES_TRANSLATIONS["general-distributed"]),
            }
        )
    return entries


def fetch_source(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "TIO-InterviewAssistant-KB-Sync/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync System Design KB JSON from GitHub markdown.")
    parser.add_argument("--input", type=Path, help="Optional local system-design.md file")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "system-design-kb.json",
        help="Output JSON path",
    )
    args = parser.parse_args()

    if args.input:
        md_text = args.input.read_text(encoding="utf-8")
        source_ref = str(args.input)
    else:
        md_text = fetch_source(SOURCE_URL)
        source_ref = SOURCE_URL

    entries = parse_markdown_table(md_text)
    if len(entries) < 50:
        print(f"ERROR: Parsed only {len(entries)} entries from {source_ref}", file=sys.stderr)
        return 1

    payload = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": source_ref,
        "count": len(entries),
        "entries": entries,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    size_kb = args.output.stat().st_size / 1024
    print(f"Synced {len(entries)} System Design entries -> {args.output} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
