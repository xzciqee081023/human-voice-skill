# Why Splitting Our Monolith into Kafka Events Almost Broke Billing

Last November we moved order billing out of our Django monolith into three Kafka consumers. Everyone expected cleaner deploys. What we actually got was two weeks of duplicate invoices and a 3 a.m. pager storm.

Our first mistake was assuming Kafka would keep payment retries ordered across partitions. On paper, partitioning by `customer_id` looked safe. In practice, a flaky webhook triggered a consumer rebalance right between an authorization event and a refund event, so consumer #2 processed the refund before the charge even landed in Postgres.

Debugging that race took 14 hours because the logs were scattered across four pods without a shared correlation ID. We ended up adding an idempotency key table in Postgres and attaching `X-Request-ID` to every outgoing message header. Once that shipped in v2.4.1, duplicate charges dropped from 37 per day to zero.

Would I split billing out again? Probably not at 80 requests per second. A single background worker reading a Postgres `SELECT ... FOR UPDATE SKIP LOCKED` queue would have saved us three months of cluster tuning and one very angry finance team.
