# MVP Production Deployment - Implementation Phases

**Goal**: Deploy a working legal AI agent to AWS as quickly as possible
**Strategy**: Minimum viable features, maximum user value
**Timeline**: 6-8 weeks (2 developers)

------

## Phase 1: Data Persistence Foundation (Week 1)

**Goal**: Make data survive restarts

### Tasks

1. Create minimal database tables (6 tables only):
   - `users` - Basic user accounts
   - `sessions` - Conversation sessions
   - `messages` - Chat history
   - `documents` - Generated legal documents
   - `consultation_summaries` - Memory summaries
   - `token_usage_log` - Cost tracking
2. Write SQLAlchemy models for these 6 tables
3. Initialize Alembic and create first migration
4. Replace asyncpg raw SQL with SQLAlchemy queries in existing code
5. Add PostgreSQL checkpointer to LangGraph (replace MemorySaver)

### Acceptance Criteria

-  Database schema created and migrations run successfully
-  Sessions survive backend restarts
-  Message history persists in PostgreSQL
-  LangGraph checkpoints restore correctly after restart

### Skip for MVP

- ~~11-table comprehensive schema~~
- ~~Audit logs~~
- ~~API keys table~~
- ~~User profiles/preferences tables~~

------

## Phase 2: REST API Activation (Week 1-2)

**Goal**: Enable frontend to communicate with backend

### Tasks

1. Uncomment and fix `routes.py`
2. Implement 5 core endpoints:
   - `POST /api/v1/sessions` - Create new session
   - `POST /api/v1/sessions/{id}/messages` - Send message
   - `GET /api/v1/sessions/{id}` - Get session state
   - `POST /api/v1/sessions/{id}/confirm` - Generic confirm endpoint
   - `GET /api/v1/sessions` - List user sessions
3. Use existing `GraphExecutor` class (currently commented out)
4. Add basic error handling (try-except with HTTP status codes)
5. Enable CORS for frontend origin

### Acceptance Criteria

-  Can create session via API
-  Can send messages and receive responses
-  Can confirm actions (case/statute/document)
-  Can retrieve session history
-  Postman/curl tests pass for all endpoints

### Skip for MVP

- ~~Complex exception hierarchy~~
- ~~Request ID middleware~~
- ~~API documentation generation~~

------

## Phase 3: WebSocket Real-Time Push (Week 2)

**Goal**: Show progress to users in real-time

### Tasks

1. Implement WebSocket connection handler in `websocket.py`
2. Add push notifications in 4 key nodes:
   - `intake_node` - When asking follow-up questions
   - `scoring_node` - When score is ready
   - `human_confirm_node` - When waiting for confirmation
   - `document_generation_node` - When document is ready
3. Send 3 event types:
   - `phase_change` - When moving to next node
   - `awaiting_confirm` - When HITL required
   - `message` - Agent responses
4. Implement basic reconnection (client-side retry 3 times)

### Acceptance Criteria

-  WebSocket connects successfully
-  Frontend receives phase change events
-  Frontend receives HITL confirmation requests
-  Reconnects automatically on disconnect
-  Can demo full session with live updates

### Skip for MVP

- ~~Complex reconnection strategies~~
- ~~WebSocket session management~~
- ~~Heartbeat/ping-pong~~

------

## Phase 4: Frontend MVP (Week 3-4)

**Goal**: Usable web interface for legal consultations

### Tasks

1. Install UI library (Element Plus - quick setup)
2. Core Components:
   - `ChatView.vue` - Main container
   - `MessageList.vue` - Show messages (use `marked` for markdown)
   - `MessageInput.vue` - Text input + send button
   - `ConfirmDialog.vue` - Single reusable dialog for all confirmations
3. Implement 2 Pinia stores:
   - `sessionStore` - Current session state + messages
   - `authStore` - Login state (JWT token)
4. WebSocket integration:
   - Connect on session start
   - Handle 3 event types from Phase 3
   - Update store on events
5. Simple login page (username + password)
6. Basic routing (Home → Chat → Login)

### Acceptance Criteria

-  Can login with username/password
-  Can start a new consultation
-  Can see messages in real-time
-  Can see AI responses as they arrive
-  Can confirm case/statute/document
-  Can view generated document
-  Works on desktop browser (Chrome/Firefox)

### Skip for MVP

- ~~Flow visualization~~
- ~~History session list~~
- ~~Document editor~~
- ~~Mobile responsive~~
- ~~Dark mode~~
- ~~Satisfaction rating~~

------

## Phase 5: Essential Security (Week 4)

**Goal**: Minimum security for public deployment

### Tasks

1. Fix JWT implementation:
   - Keep existing HS256 (don't change to RS256)
   - Add proper expiration handling (1 hour)
2. Add Rate Limiting (use `slowapi` library):
   - 100 requests/hour per IP for API
   - 10 sessions/hour per user
3. Fix SQL injection risks:
   - Review all query construction
   - Ensure parameterized queries everywhere
4. Add security headers middleware:
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - Basic CSP
5. Implement log sanitization:
   - Filter passwords from logs
   - Filter API keys from logs

### Acceptance Criteria

-  Rate limiting blocks excessive requests
-  No SQL injection vulnerabilities (manual review)
-  Security headers present in responses
-  Sensitive data not in logs

### Skip for MVP

- ~~Refresh token rotation~~
- ~~CSRF protection (SameSite cookies sufficient)~~
- ~~Advanced CSP~~
- ~~Audit logs~~

------

## Phase 6: Basic Observability (Week 5)

**Goal**: Debug production issues

### Tasks

1. Structured JSON logging:
   - Add `python-json-logger` library
   - Configure all loggers to output JSON
   - Include: timestamp, level, session_id, user_id
2. CloudWatch integration:
   - Configure ECS to send logs to CloudWatch
   - Create log group for backend
   - Create log group for frontend (Nginx)
3. Simple health checks:
   - `/health` - Check app is running
   - `/health/db` - Check PostgreSQL connection
   - `/health/redis` - Check Redis connection
   - `/health/milvus` - Check Milvus connection
4. Basic Grafana dashboard (self-hosted):
   - Request count
   - Error rate
   - Average response time
   - Active sessions

### Acceptance Criteria

-  Logs visible in CloudWatch
-  Can search logs by session_id
-  Health checks return proper status
-  Grafana dashboard shows basic metrics
-  Can identify failing requests in logs

### Skip for MVP

- ~~ELK/OpenSearch stack~~
- ~~LangFuse LLM tracing~~
- ~~Advanced dashboards~~
- ~~Alerting rules~~

------

## Phase 7: AWS Deployment (Week 5-6)

**Goal**: System running on AWS

### Tasks

1. Create AWS resources (manual for MVP):
   - VPC with 2 public, 2 private subnets
   - RDS PostgreSQL (db.t3.micro for dev, db.t3.small for prod)
   - ElastiCache Redis (cache.t3.micro)
   - Single EC2 for Milvus (t3.large with EBS)
   - ECS Cluster (Fargate)
   - ALB with HTTPS (ACM certificate)
2. Containerization:
   - Optimize Dockerfile (multi-stage build)
   - Push to ECR
   - Create ECS Task Definitions
   - Create ECS Services (backend: 2 tasks, frontend: 2 tasks)
3. Environment configuration:
   - Move secrets to Secrets Manager
   - Configure environment variables in ECS
   - Update CORS origins to production domain
4. DNS & SSL:
   - Route53 DNS record
   - ACM certificate for HTTPS

### Acceptance Criteria

-  Backend accessible via HTTPS
-  Frontend loads via HTTPS
-  Database connections work from ECS
-  Redis connections work from ECS
-  Milvus connections work from ECS
-  Can complete full session end-to-end on AWS
-  Auto-scaling configured (min: 2, max: 4)

### Skip for MVP

- ~~Multi-AZ RDS~~
- ~~Redis clustering~~
- ~~Terraform/CloudFormation~~
- ~~CI/CD pipeline~~
- ~~Blue-green deployment~~

------

## Phase 8: Integration Testing & Bug Fixes (Week 6)

**Goal**: Ensure MVP works reliably

### Tasks

1. End-to-end test scenarios:
   - Happy path: Complete consultation with confirmations
   - Error path: Invalid inputs, timeouts
   - Concurrency: 5 simultaneous users
2. Performance baseline:
   - Measure end-to-end latency
   - Ensure < 3 minutes for full consultation
3. Fix critical bugs discovered during testing
4. Load test (simple):
   - Use `locust` for 10 concurrent users
   - Identify bottlenecks
   - Fix obvious issues

### Acceptance Criteria

-  10 successful end-to-end tests in a row
-  System handles 5 concurrent users
-  No data loss under normal conditions
-  Average consultation time < 3 minutes
-  No critical bugs remaining

------

## Phase 9: Production Hardening (Week 7)

**Goal**: Make it stable enough for real users

### Tasks

1. Implement retry logic:
   - LLM API calls retry 3 times with exponential backoff
   - Database operations retry on connection failure
2. Add timeouts:
   - Each Graph node timeout after 60 seconds
   - LLM API calls timeout after 45 seconds
   - Fallback to error message on timeout
3. Graceful degradation:
   - If Milvus fails, skip statute/case retrieval (log warning)
   - If Redis fails, continue without cache (slower but functional)
4. Basic backup strategy:
   - RDS automated backups (7-day retention)
   - Manual snapshot before major changes
5. Monitoring dashboards:
   - Add error rate alerts (CloudWatch)
   - Add latency alerts (> 5 seconds = warning)

### Acceptance Criteria

-  System survives Milvus temporary outage
-  System survives Redis temporary outage
-  LLM timeout doesn't crash the session
-  Alerts fire on high error rates
-  Can restore from RDS backup

------

## Phase 10: Documentation & Launch (Week 7-8)

**Goal**: Handoff to users/operators

### Tasks

1. User documentation:
   - How to start a consultation (with screenshots)
   - How to use confirmation dialogs
   - FAQ (5-10 common questions)
2. Operator runbook:
   - How to check if system is healthy
   - How to restart services
   - How to view logs in CloudWatch
   - How to scale up/down ECS tasks
3. Deployment checklist:
   - Pre-launch verification steps
   - Rollback procedure
4. Soft launch:
   - Invite 5-10 internal users
   - Gather feedback
   - Fix critical usability issues
5. Go-live

### Acceptance Criteria

-  User documentation available
-  Operator runbook tested
-  5 internal users successfully used system
-  Critical feedback addressed
-  System ready for external users

------

## Deferred to Post-MVP

### Can Wait 1-2 Months

- Celery async workers
- Refresh token rotation
- CSRF protection
- Flow visualization
- Mobile responsive design
- History session list
- Admin dashboard
- Comprehensive test coverage

### Can Wait 3+ Months

- Multi-tenant support
- SSO integration
- Advanced caching strategies
- LangFuse tracing
- Prometheus + custom metrics
- Multiple document types
- Document templates
- Query decomposition
- Pattern learning (long-term memory)

------

## Summary

**Total Time**: 7-8 weeks
**Critical Path**: Phase 1 → 2 → 3 → 4 → 7 → 8
**Parallel Work**: Phase 5 & 6 can happen alongside Phase 4

**Team Allocation**:

- **Developer 1**: Backend (Phases 1, 2, 3, 5, 7, 9)
- **Developer 2**: Frontend (Phase 4, 6, 7, 8, 10)

**MVP Feature Set**:

- ✅ Users can login
- ✅ Complete legal consultations with AI
- ✅ Confirm case/statute/document
- ✅ View generated legal documents
- ✅ Sessions persist across restarts
- ✅ Real-time progress updates
- ✅ Running securely on AWS with HTTPS
- ✅ Basic monitoring and logs

**MVP Non-Features** (explicitly excluded):

- ❌ Flow visualization
- ❌ Session history list
- ❌ Mobile support
- ❌ Document editing
- ❌ Advanced caching
- ❌ Async task queue
- ❌ Comprehensive observability