# Design Document: Phase 4 Frontend MVP

## Document Information

**Feature**: Phase 4 Frontend MVP - Legal AI Consultation Web Interface  
**Design Type**: Requirements-First  
**Created**: Phase 4 Design Phase  
**Status**: Design Complete  
**Technology Stack**: Vue 3 + TypeScript + Pinia + Vue Router + Element Plus + Vite

---

## Overview

### Purpose

This design document specifies the technical architecture and implementation details for the Phase 4 Frontend MVP, which builds a usable web interface enabling users to interact with the legal AI consultation system through real-time chat, WebSocket updates, and human-in-the-loop confirmations.

### Scope

**In Scope:**
- Vue 3 single-page application with Composition API and TypeScript
- Real-time chat interface with WebSocket integration
- Session management and state persistence
- JWT authentication and user login
- **Guest user support** (anonymous sessions without authentication)
- HITL confirmation dialogs (4 types: human_confirm, statute_confirm, case_confirm, document_confirm)
- Markdown rendering for AI responses
- Streaming text display with typing animations
- Desktop browser support (Chrome, Firefox, Edge, Safari)

**Out of Scope (Deferred to Post-MVP):**
- Flow visualization
- Session history list
- Document editing
- Mobile responsive design
- Dark mode
- Satisfaction ratings
- Advanced authentication (SSO, MFA)
- Internationalization

### Key Design Decisions

1. **State Management**: Pinia stores (Session Store + Auth Store) provide centralized reactive state
2. **UI Framework**: Element Plus for rapid development with pre-built components
3. **Markdown Rendering**: `marked` library for AI response formatting
4. **WebSocket Pattern**: Service layer abstracts connection management with automatic reconnection
5. **Routing Strategy**: Vue Router with optional authentication (supports guest users)
6. **Styling Architecture**: CSS variables + component-scoped styles + global utilities
7. **Error Handling**: Centralized error notifications via Element Plus ElNotification
8. **Type Safety**: TypeScript interfaces for all data structures and API contracts
9. **Guest User Support**: Allow unauthenticated access for quick consultations without registration
10. **4 Confirmation Points**: human_confirm, statute_confirm, case_confirm, document_confirm aligned with backend state machine

---

## ⚠️ Backend Alignment Corrections (v2.0 — AUTHORITATIVE)

> This section was added after verifying the design against the **actual Phase 1–3 backend**
> (`backend/app/api/websocket.py`, `backend/app/api/routes.py`, `backend/app/auth/router.py`,
> `backend/app/main.py`) and the **existing frontend scaffold** (`frontend/src/**`).
> **Where this section conflicts with older prose below, THIS SECTION WINS.**

### Correction 1 — Integration model is **WebSocket-primary**

The backend only streams responses, phase transitions, and confirmation prompts through the
**WebSocket message loop** (`_handle_message` / `_handle_confirm` in `websocket.py`). The REST
`POST /messages` and `POST /confirm` endpoints run the graph independently and do **not** push
anything over the socket. Therefore:

- **User messages** are sent over the WebSocket: `{ "type": "message", "content": "..." }`
- **Confirmations** are sent over the WebSocket: `{ "type": "confirm", "action": "...", "data": {...} }`
- REST is used **only** for: create session, load/resume session (GET), and optional login.

The older prose describing `sessionStore.sendMessage()` → REST `POST /messages` and
`confirmAction()` → REST `POST /confirm` is **superseded**. Use `wsManager.sendMessage()` and
`wsManager.sendConfirm()` as implemented in `frontend/src/services/websocket.ts`.

### Correction 2 — Correct Server→Client WebSocket event names

The backend emits these exact `type` values (see `websocket.py`). The frontend MUST switch on these:

| Purpose | ❌ Old design name | ✅ Actual backend name |
|---|---|---|
| Phase transition | `phase_change` | **`phase_update`** (fields: `from`, `to`, `data`) |
| Confirmation prompt | `awaiting_confirm` | **`confirm_request`** (fields: `phase`, `data`) |
| Assistant reply | `message` | *(not emitted)* — replies arrive via `stream_start`/`stream`/`stream_end` |
| Session end | *(unhandled)* | **`complete`** (field: `summary`) |

Full server event set: `connected`, `processing`, `stream_start`, `stream`, `stream_end`,
`phase_update`, `confirm_request`, `complete`, `error`, `pong`, `feedback_received`.
These are already correctly typed in `frontend/src/types/websocket.ts`.

### Correction 3 — Confirmation actions are WS verbs, not `action_type`

Over the WebSocket, confirmations use an `action` verb plus a `data` payload, matching
`_handle_confirm`:

| Phase | `confirm_request` type | Supported `action` verbs |
|---|---|---|
| `human_confirm` | case facts | `approve`, `reject` (`data.modification`) |
| `statute_confirm` | statutes | `approve`, `remove` (`data.indices`), `add` (`data.queries`), `skip` |
| `case_confirm` | precedent cases | `approve`, `remove`, `add`, `skip` |
| `document_confirm` | legal document | `approve`, `reject` (`data.modification`), `change_type` (`data.document_type`) |

The old `action_type: "case_precedent"` mapping is **removed** — the REST confirm endpoint only
accepts `case | statute | document` and returns HTTP 400 otherwise. Frontend confirmations go
over the WS, so the phase itself (`case_confirm`) selects the UI, and the verb is sent as `action`.

### Correction 4 — REST base path & session endpoints

The active `main.py` mounts `routes.py` at prefix **`/api/v1`**. The real endpoints are:

- `POST /api/v1/sessions` (create; guest = omit `user_id`)
- `GET  /api/v1/sessions/{id}` (load/resume — returns `recent_messages`, `current_phase`, `state_data`)
- `POST /api/v1/sessions/{id}/messages` *(exists but not used in WS-primary flow)*
- `POST /api/v1/sessions/{id}/confirm` *(exists but not used in WS-primary flow)*
- `GET  /api/v1/sessions` (list)

> **Action item for implementation:** the existing `frontend/src/services/api.ts` currently calls
> `/api/sessions/` (from the *unmounted* `session_routes.py`). It MUST be repointed to `/api/v1/...`
> and its `getSession` response shape aligned to `SessionStatusResponse`
> (`recent_messages`, `state_data`) from `routes.py`.

### Correction 5 — Guest-first authentication (login optional)

Decision: **Guest-first, login optional.** The WebSocket endpoint performs **no** auth check, and
`POST /api/v1/sessions` supports anonymous creation (`is_guest=True`, temp UUID). Therefore:

- The default flow (Home → Start Consultation → Chat) requires **no login**.
- Router guards MUST treat an **empty/absent token as a valid guest** — never redirect guests to `/login`.
- The WebSocket URL MUST be built **without** a `token` query param when the token is empty, so the
  URL never contains the literal strings `"null"` or `"undefined"`
  (i.e. `ws://host/ws/{id}` for guests, `...?token={jwt}` only when a real token exists).
- `/auth/login` is **not currently mounted** and returns `{ access_token, refresh_token, token_type,
  expires_in, user: { id, username, ... } }` at path `/auth/login` (not `/api/v1/auth/login`, not
  `{token, user_id}`). The Login page is **optional** for MVP; if enabled, it must use this real
  contract and read `user.id` / `access_token`. Login failure must never block the guest path.

### Correction 6 — Reuse the existing scaffold

`frontend/src/` already contains an aligned scaffold: `stores/session.ts` (WS-primary, correct
event handling), `stores/app.ts` (auth/guest + history), `services/websocket.ts` (reconnect +
heartbeat), `services/api.ts` (needs prefix fix per Correction 4), and `types/*` (correct protocol
types). Implementation SHALL build on these files rather than replacing them. The **missing** pieces
to build are: Element Plus integration, and the chat components
(`ChatView`, `MessageList`, `MessageBubble`, `MessageInput`, `ConfirmDialog`) under
`src/components/chat/`, which are referenced by the router but do not yet exist.

---

## Backend Workflow Integration

### 11-Node Sequential State Machine

The frontend is designed to integrate with the backend's exact 11-node sequential workflow:

```
intake 
  ↓
scoring 
  ↓
human_confirm (HITL Confirmation #1 - Case Facts)
  ↓
statute_retrieval 
  ↓
statute_confirm (HITL Confirmation #2 - Statutes)
  ↓
case_search 
  ↓
case_confirm (HITL Confirmation #3 - Precedent Cases)
  ↓
document_generation 
  ↓
document_scoring 
  ↓
document_confirm (HITL Confirmation #4 - Legal Document)
  ↓
complete
```

### 4 HITL Confirmation Points

The frontend `ConfirmDialog.vue` component dynamically adapts to handle all 4 distinct confirmation types:

| Phase | Confirmation Type | Action Type | Data Structure | UI Display |
|-------|------------------|-------------|----------------|------------|
| **human_confirm** | Case facts confirmation | `case` | `CaseConfirmData` | Markdown-rendered case summary |
| **statute_confirm** | Statutes confirmation | `statute` | `StatuteConfirmData` | Table of retrieved statutes |
| **case_confirm** | Precedent cases confirmation | `case` (WS uses phase + action verb) | `CaseSearchConfirmData` | Table of precedent cases |
| **document_confirm** | Legal document confirmation | `document` | `DocumentConfirmData` | Markdown-rendered legal document |

### Phase Detection Logic

The frontend determines which confirmation type to display based on the `currentPhase` value received from WebSocket events:

```typescript
// In ConfirmDialog.vue
const confirmType = computed(() => {
  const phase = sessionStore.currentPhase
  if (phase === 'human_confirm') return 'case'
  if (phase === 'statute_confirm') return 'statute'
  if (phase === 'case_confirm') return 'case_precedent'
  if (phase === 'document_confirm') return 'document'
  return 'case' // Fallback
})
```

### API Endpoint Mapping

All 4 confirmation types use the same backend endpoint with different `action_type` values:

```
POST /api/v1/sessions/{session_id}/confirm

Request Body:
{
  "action_type": "case" | "statute" | "case_precedent" | "document",
  "confirmed": true | false,
  "feedback": "optional user feedback",
  "modifications": {"added": [], "removed": []}
}
```

The frontend Session Store automatically maps the phase to the correct action_type when calling the API.

---

## Architecture

### High-Level Component Hierarchy


```
┌─────────────────────────────────────────────────────────────────┐
│                         App.vue (Root)                          │
│                    - Global error boundary                       │
│                    - Router view container                       │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ├─── Vue Router
                              │
      ┌───────────────────────┼───────────────────────┐
      │                       │                       │
┌─────▼──────┐       ┌────────▼────────┐     ┌──────▼──────┐
│ Login.vue  │       │    Home.vue     │     │ ChatView    │
│            │       │                 │     │  .vue       │
│ - Username │       │ - Welcome text  │     │             │
│ - Password │       │ - Start button  │     │ - Header    │
│ - Submit   │       │ - Logout button │     │ - Messages  │
│            │       │                 │     │ - Input     │
└────────────┘       └─────────────────┘     │ - Dialogs   │
                                               └─────────────┘
                                                      │
                    ┌─────────────────────────────────┼───────────────────────┐
                    │                                 │                       │
          ┌─────────▼──────────┐         ┌───────────▼──────────┐   ┌───────▼────────┐
          │  MessageList.vue   │         │  MessageInput.vue    │   │ ConfirmDialog  │
          │                    │         │                      │   │     .vue       │
          │ - MessageBubble[]  │         │ - Textarea           │   │                │
          │ - TypingIndicator  │         │ - Send button        │   │ - Type-specific│
          │ - Auto-scroll      │         │ - Loading state      │   │   content      │
          └────────────────────┘         └──────────────────────┘   │ - Actions      │
                    │                                                │ - Feedback     │
          ┌─────────▼──────────┐                                    └────────────────┘
          │ MessageBubble.vue  │
          │                    │
          │ - Role (user/AI)   │
          │ - Markdown render  │
          │ - Timestamp        │
          └────────────────────┘
                    │
          ┌─────────▼──────────┐
          │ StreamingText.vue  │
          │                    │
          │ - Partial content  │
          │ - Cursor animation │
          │ - Markdown support │
          └────────────────────┘
```

### Data Flow Architecture

```
┌──────────────┐         REST API          ┌─────────────────┐
│              │◄──────────────────────────►│                 │
│  Vue         │                            │  Backend API    │
│  Components  │         WebSocket          │  (FastAPI)      │
│              │◄══════════════════════════►│                 │
└──────┬───────┘                            └─────────────────┘
       │
       │ read/write
       │
┌──────▼───────────────────────────────────────────────────┐
│             Pinia Stores (Reactive State)                │
│  ┌────────────────────┐      ┌─────────────────────┐    │
│  │  Session Store     │      │    Auth Store       │    │
│  │  - sessionId       │      │    - token          │    │
│  │  - messages[]      │      │    - userId         │    │
│  │  - currentPhase    │      │    - username       │    │
│  │  - connected       │      │    - isAuthenticated│    │
│  │  - processing      │      │                     │    │
│  │  - confirmation    │      │                     │    │
│  └────────────────────┘      └─────────────────────┘    │
└──────────────────────────────────────────────────────────┘
       │                              │
       │ uses                         │ uses
       │                              │
┌──────▼──────────────────────────────▼──────────────────┐
│              Service Layer                             │
│  ┌──────────────────┐      ┌───────────────────────┐  │
│  │  API Service     │      │  WebSocket Service    │  │
│  │  - createSession │      │  - connect()          │  │
│  │  - sendMessage   │      │  - disconnect()       │  │
│  │  - getSession    │      │  - send()             │  │
│  │  - confirm       │      │  - on('message')      │  │
│  │  - login         │      │  - reconnect logic    │  │
│  └──────────────────┘      └───────────────────────┘  │
└────────────────────────────────────────────────────────┘
```


### Technology Stack Justification

| Technology | Purpose | Justification |
|------------|---------|---------------|
| **Vue 3** | Frontend framework | Composition API provides excellent TypeScript support, reactive system ideal for real-time updates |
| **TypeScript** | Type safety | Catches errors at compile-time, improves IDE experience, documents data structures |
| **Pinia** | State management | Official Vue state manager, simpler than Vuex, excellent TypeScript support |
| **Vue Router** | Routing | Official router with authentication guards and dynamic routing |
| **Element Plus** | UI components | Vue 3-native component library, saves development time, professional appearance |
| **Vite** | Build tool | Fast HMR, modern ES modules, optimized production builds |
| **marked** | Markdown parser | Lightweight, secure, renders AI responses with formatting |

---

## Components and Interfaces

### Vue Components

#### Core View Components

**Login.vue**
- **Purpose**: User authentication interface
- **Key Properties**: 
  - `formData: { username: string, password: string }`
  - `loading: Ref<boolean>`
  - `errorMessage: Ref<string>`
- **Key Methods**:
  - `handleSubmit(): Promise<void>` - Authenticates user and redirects to home

**Home.vue**
- **Purpose**: Landing page with consultation start action
- **Key Properties**:
  - `loading: Ref<boolean>`
- **Key Methods**:
  - `startNewConsultation(): Promise<void>` - Creates session and navigates to chat
  - `handleLogout(): Promise<void>` - Logs out user

**ChatView.vue**
- **Purpose**: Main chat interface container
- **Route Params**: `sessionId?: string`
- **Key Properties**:
  - `loading: Ref<boolean>`
  - `error: Ref<string>`
- **Key Methods**:
  - Lifecycle: `onMounted()` - Loads session and connects WebSocket
  - Lifecycle: `onBeforeUnmount()` - Disconnects WebSocket

#### Chat Sub-Components

**MessageList.vue**
- **Purpose**: Display all chat messages with auto-scroll
- **Key Properties**:
  - `messagesContainer: Ref<HTMLElement | null>`
- **Computed Properties**:
  - `displayMessages: ComputedRef<Message[]>` - Messages with optional streaming message
- **Key Methods**:
  - `scrollToBottom(): void` - Auto-scrolls to latest message

**MessageBubble.vue**
- **Purpose**: Render individual message with markdown support
- **Props**:
  - `role: 'user' | 'assistant'`
  - `content: string`
  - `timestamp?: string`
  - `isStreaming?: boolean`
- **Computed Properties**:
  - `renderedContent: ComputedRef<string>` - Sanitized markdown HTML
  - `bubbleClass: ComputedRef<object>` - CSS classes based on role and state

**MessageInput.vue**
- **Purpose**: User message input with send functionality
- **Key Properties**:
  - `messageContent: Ref<string>`
  - `sending: Ref<boolean>`
- **Computed Properties**:
  - `isDisabled: ComputedRef<boolean>` - Whether input is disabled
  - `canSend: ComputedRef<boolean>` - Whether message can be sent
- **Key Methods**:
  - `handleSend(): Promise<void>` - Sends message to backend
  - `handleKeydown(event: KeyboardEvent): void` - Handles Enter/Shift+Enter

**ConfirmDialog.vue**
- **Purpose**: Handle HITL confirmations (case, statute, document)
- **Key Properties**:
  - `feedbackText: Ref<string>`
  - `processing: Ref<boolean>`
- **Computed Properties**:
  - `confirmData: ComputedRef<ConfirmationData>` - Current confirmation data
  - `confirmType: ComputedRef<string>` - Type of confirmation
  - `dialogTitle: ComputedRef<string>` - Dynamic dialog title
  - `confirmContent: ComputedRef<any>` - Content to display
- **Key Methods**:
  - `handleApprove(): Promise<void>` - Approves confirmation
  - `handleReject(): Promise<void>` - Rejects with feedback

### TypeScript Interfaces

#### Message Types
```typescript
interface Message {
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  phase?: string
}

interface StreamingMessage extends Message {
  isComplete: boolean
}
```

#### Session Types
```typescript
interface SessionInfo {
  session_id: string
  user_id: string
  is_guest: boolean
  current_phase: string
  intake_score: number
  document_score: number
  created_at: string
  updated_at: string
}

interface SessionStatus {
  session_id: string
  user_id: string
  current_phase: string
  created_at: string
  updated_at: string
  message_count: number
  recent_messages: Message[]
  state_data: {
    intake_score: number
    document_score: number
    metadata: any
  }
}
```

#### Confirmation Types
```typescript
interface ConfirmationData {
  action_type: 'case' | 'statute' | 'document'
  data: CaseConfirmData | StatuteConfirmData | DocumentConfirmData
  message?: string
}

interface CaseConfirmData {
  structured_case: any
  professional_description: string
  intake_score: number
  actions: string[]
}

interface StatuteConfirmData {
  statutes: Statute[]
  total: number
  actions: string[]
}

interface DocumentConfirmData {
  document: {
    type: string
    content: string
  }
  doc_score: number
  document_type: string
  actions: string[]
}

interface Statute {
  title: string
  content: string
  relevance_score?: number
}
```

#### WebSocket Event Types
```typescript
type WebSocketEvent =
  | ConnectedEvent
  | PhaseChangeEvent
  | MessageEvent
  | AwaitingConfirmEvent
  | StreamStartEvent
  | StreamEvent
  | StreamEndEvent
  | ProcessingEvent
  | ErrorEvent

interface ConnectedEvent {
  type: 'connected'
  session_id: string
  phase: string
  message: string
}

interface PhaseChangeEvent {
  type: 'phase_change'
  from: string
  to: string
  data: any
}

interface MessageEvent {
  type: 'message'
  content: string
  phase: string
  metadata: any
}

interface AwaitingConfirmEvent {
  type: 'awaiting_confirm'
  phase: string
  data: any
}

interface StreamStartEvent {
  type: 'stream_start'
  phase: string
}

interface StreamEvent {
  type: 'stream'
  content: string
}

interface StreamEndEvent {
  type: 'stream_end'
  phase: string
  metadata: {
    content_length: number
    timestamp: string
  }
}

interface ProcessingEvent {
  type: 'processing'
  phase: string
  message: string
}

interface ErrorEvent {
  type: 'error'
  message: string
  recoverable: boolean
}
```

### Pinia Stores

#### Session Store (stores/session.ts)
- **Purpose**: Manage consultation session state and WebSocket connection
- **State Properties**:
  - `sessionId: string | null`
  - `messages: Message[]`
  - `currentPhase: string`
  - `connected: boolean`
  - `processing: boolean`
  - `awaitingConfirmation: boolean`
  - `confirmationData: ConfirmationData | null`
  - `streamingMessage: Message | null`
  - `wsConnection: WebSocket | null`
- **Key Actions**:
  - `createSession(): Promise<void>`
  - `loadSession(sessionId: string): Promise<void>`
  - `sendMessage(content: string): Promise<void>`
  - `connectWebSocket(): Promise<void>`
  - `disconnectWebSocket(): void`
  - `confirmAction(action: object): Promise<void>`
  - `handleWebSocketMessage(event: WebSocketEvent): void`
- **Getters**:
  - `recentMessages: ComputedRef<Message[]>`
  - `isConnected: ComputedRef<boolean>`
  - `isProcessing: ComputedRef<boolean>`

#### Auth Store (stores/auth.ts)
- **Purpose**: Manage authentication state and JWT tokens
- **State Properties**:
  - `token: string | null`
  - `userId: string | null`
  - `username: string | null`
  - `isAuthenticated: boolean`
- **Key Actions**:
  - `login(username: string, password: string): Promise<void>`
  - `logout(): void`
  - `loadTokenFromStorage(): void`
- **Getters**:
  - `authHeader: ComputedRef<object>`

### Service Modules

#### API Service (services/api.ts)
- **Purpose**: Centralized HTTP API client with error handling
- **Key Methods**:
  - `login(username: string, password: string): Promise<{token: string, user_id: string}>`
  - `createSession(userId?: string): Promise<SessionInfo>`
  - `getSession(sessionId: string): Promise<SessionStatus>`
  - `sendMessage(sessionId: string, message: string): Promise<object>`
  - `confirmAction(sessionId: string, action: object): Promise<object>`
  - `listSessions(userId?: string, limit?: number, offset?: number): Promise<object>`

#### WebSocket Service (services/websocket.ts)
- **Purpose**: WebSocket connection management with automatic reconnection
- **Key Methods**:
  - `connect(url: string, token: string, onMessage: Function, onError: Function): Promise<WebSocket>`
  - `disconnect(): void`
  - `send(message: any): void`
- **Internal Methods**:
  - `scheduleReconnect(): void` - Handles reconnection with exponential backoff

---

## Component Design

### 1. App.vue (Root Component)

**Responsibility**: Root application container, global error handling, router view

**Template Structure**:
```vue
<template>
  <div id="app" class="app-container">
    <router-view />
  </div>
</template>
```

**Composition API Logic**:
```typescript
import { onErrorCaptured } from 'vue'
import { ElNotification } from 'element-plus'

// Global error handler
onErrorCaptured((error) => {
  console.error('[App Error]', error)
  ElNotification.error({
    title: 'Application Error',
    message: 'An unexpected error occurred',
  })
  return false // Prevent propagation
})
```

**Styling**: Minimal - sets viewport height, removes default margins

---

### 2. Login.vue

**Responsibility**: User authentication form with guest access option

**Props**: None

**State** (Local Reactive):
```typescript
const formData = reactive({
  username: '',
  password: '',
})
const loading = ref(false)
const errorMessage = ref('')
```

**Methods**:
```typescript
async function handleSubmit() {
  loading.value = true
  errorMessage.value = ''
  
  try {
    await authStore.login(formData.username, formData.password)
    router.push('/')
  } catch (error) {
    errorMessage.value = error.message || 'Login failed'
  } finally {
    loading.value = false
  }
}

async function continueAsGuest() {
  // No authentication needed - just navigate to home
  router.push('/')
}
```

**Template Structure**:
- Element Plus `el-card` for container
- `el-form` with username and password `el-input` fields
- `el-button` for submit (shows loading spinner when processing)
- **NEW**: `el-button` with type "text" for "Continue as Guest" link
- Error message display using `el-alert`


---

### 3. Home.vue

**Responsibility**: Landing page with welcome message and "Start New Consultation" action

**Props**: None

**State**:
```typescript
const authStore = useAuthStore()
const sessionStore = useSessionStore()
const router = useRouter()
const loading = ref(false)
```

**Methods**:
```typescript
async function startNewConsultation() {
  loading.value = true
  
  try {
    await sessionStore.createSession()
    router.push(`/chat/${sessionStore.sessionId}`)
  } catch (error) {
    ElNotification.error({
      title: 'Failed to Create Session',
      message: error.message,
    })
  } finally {
    loading.value = false
  }
}

async function handleLogout() {
  await authStore.logout()
  router.push('/login')
}
```

**Template Structure**:
- Header bar with username and logout button
- Centered card with welcome text
- Primary `el-button` for starting consultation
- System description and usage tips

---

### 4. ChatView.vue

**Responsibility**: Main chat interface container

**Props**: 
- `sessionId` (from route params)

**State**:
```typescript
const sessionStore = useSessionStore()
const route = useRoute()
const sessionId = computed(() => route.params.sessionId as string)
const loading = ref(true)
const error = ref('')
```

**Lifecycle Hooks**:
```typescript
onMounted(async () => {
  try {
    if (sessionId.value) {
      // Existing session - load and connect
      await sessionStore.loadSession(sessionId.value)
      await sessionStore.connectWebSocket()
    } else {
      // New session - create and redirect
      await sessionStore.createSession()
      router.replace(`/chat/${sessionStore.sessionId}`)
    }
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  sessionStore.disconnectWebSocket()
})
```

**Template Structure**:
```vue
<template>
  <div class="chat-view">
    <div class="chat-header">
      <div class="session-info">
        <span>Session: {{ sessionId }}</span>
        <el-tag :type="connectionStatusType">
          {{ sessionStore.connected ? 'Connected' : 'Disconnected' }}
        </el-tag>
      </div>
      <div class="phase-indicator">
        Phase: {{ sessionStore.currentPhase }}
      </div>
    </div>
    
    <MessageList class="chat-messages" />
    
    <MessageInput v-if="!sessionStore.awaitingConfirmation" class="chat-input" />
    
    <ConfirmDialog v-if="sessionStore.awaitingConfirmation" />
  </div>
</template>
```


**Styling**:
- Flexbox column layout filling viewport height
- Header: fixed height, flex-row for info display
- Messages: flex-grow, overflow-y auto
- Input: fixed height at bottom

---

### 5. MessageList.vue

**Responsibility**: Display all chat messages with auto-scroll

**Props**: None (reads from Session Store)

**State**:
```typescript
const sessionStore = useSessionStore()
const messagesContainer = ref<HTMLElement | null>(null)
```

**Computed**:
```typescript
const displayMessages = computed(() => {
  const messages = sessionStore.messages
  if (sessionStore.streamingMessage) {
    return [...messages, sessionStore.streamingMessage]
  }
  return messages
})
```

**Methods**:
```typescript
function scrollToBottom() {
  nextTick(() => {
    if (messagesContainer.value) {
      messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
    }
  })
}
```

**Watchers**:
```typescript
watch(() => sessionStore.messages.length, scrollToBottom)
watch(() => sessionStore.streamingMessage?.content, scrollToBottom)
```

**Template Structure**:
```vue
<template>
  <div ref="messagesContainer" class="message-list">
    <MessageBubble 
      v-for="(message, index) in displayMessages"
      :key="index"
      :role="message.role"
      :content="message.content"
      :timestamp="message.timestamp"
      :is-streaming="message === sessionStore.streamingMessage"
    />
    
    <div v-if="sessionStore.processing" class="typing-indicator">
      <span></span><span></span><span></span>
    </div>
  </div>
</template>
```

---

### 6. MessageBubble.vue

**Responsibility**: Render individual message with markdown support

**Props**:
```typescript
interface Props {
  role: 'user' | 'assistant'
  content: string
  timestamp?: string
  isStreaming?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  isStreaming: false,
})
```

**Computed**:
```typescript
const renderedContent = computed(() => {
  if (props.role === 'assistant') {
    // Render markdown for AI responses
    return DOMPurify.sanitize(marked.parse(props.content))
  }
  return props.content
})

const bubbleClass = computed(() => ({
  'message-bubble': true,
  'message-bubble--user': props.role === 'user',
  'message-bubble--assistant': props.role === 'assistant',
  'message-bubble--streaming': props.isStreaming,
}))
```


**Template Structure**:
```vue
<template>
  <div :class="bubbleClass">
    <div 
      v-if="role === 'assistant'" 
      class="message-content" 
      v-html="renderedContent"
    />
    <div v-else class="message-content">
      {{ content }}
    </div>
    
    <div v-if="isStreaming" class="streaming-cursor"></div>
    
    <div v-if="timestamp" class="message-timestamp">
      {{ formatTimestamp(timestamp) }}
    </div>
  </div>
</template>
```

**Styling**:
- User messages: right-aligned, blue background
- Assistant messages: left-aligned, gray background
- Streaming cursor: blinking animation
- Markdown styling: code blocks, lists, emphasis

---

### 7. MessageInput.vue

**Responsibility**: User message input with send button

**Props**: None

**State**:
```typescript
const sessionStore = useSessionStore()
const messageContent = ref('')
const sending = ref(false)
```

**Computed**:
```typescript
const isDisabled = computed(() => 
  sessionStore.processing || sending.value || !sessionStore.connected
)

const canSend = computed(() => 
  messageContent.value.trim().length > 0 && !isDisabled.value
)
```

**Methods**:
```typescript
async function handleSend() {
  if (!canSend.value) return
  
  const content = messageContent.value.trim()
  messageContent.value = ''
  sending.value = true
  
  try {
    await sessionStore.sendMessage(content)
  } catch (error) {
    ElNotification.error({
      title: 'Failed to Send Message',
      message: error.message,
    })
    messageContent.value = content // Restore on error
  } finally {
    sending.value = false
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    handleSend()
  }
}
```

**Template Structure**:
```vue
<template>
  <div class="message-input">
    <el-input
      v-model="messageContent"
      type="textarea"
      :rows="3"
      :disabled="isDisabled"
      placeholder="Type your message... (Shift+Enter for new line)"
      @keydown="handleKeydown"
    />
    <el-button
      type="primary"
      :disabled="!canSend"
      :loading="sending"
      @click="handleSend"
    >
      Send
    </el-button>
  </div>
</template>
```


---

### 8. ConfirmDialog.vue

**Responsibility**: Handle 4 types of HITL confirmations (human_confirm, statute_confirm, case_confirm, document_confirm)

**Props**: None (reads from Session Store)

**State**:
```typescript
const sessionStore = useSessionStore()
const feedbackText = ref('')
const processing = ref(false)
const showFeedbackInput = ref(false)
```

**Computed**:
```typescript
const confirmData = computed(() => sessionStore.confirmationData)
const confirmType = computed(() => {
  // Extract confirmation type from currentPhase
  const phase = sessionStore.currentPhase
  if (phase === 'human_confirm') return 'case'
  if (phase === 'statute_confirm') return 'statute'
  if (phase === 'case_confirm') return 'case_precedent'
  if (phase === 'document_confirm') return 'document'
  return 'case'
})

const dialogTitle = computed(() => {
  const titles = {
    case: 'Confirm Case Summary',
    statute: 'Confirm Retrieved Statutes',
    case_precedent: 'Confirm Precedent Cases',
    document: 'Confirm Legal Document',
  }
  return titles[confirmType.value] || 'Confirmation Required'
})

const confirmContent = computed(() => {
  const data = confirmData.value?.data || {}
  
  switch (confirmType.value) {
    case 'case':
      return data.structured_case || data.professional_description
    case 'statute':
      return data.statutes || []
    case 'case_precedent':
      return data.cases || []
    case 'document':
      return data.document || {}
    default:
      return null
  }
})
```

**Methods**:
```typescript
async function handleApprove() {
  processing.value = true
  
  try {
    await sessionStore.confirmAction({
      action_type: confirmType.value,
      confirmed: true,
    })
    showFeedbackInput.value = false
    feedbackText.value = ''
  } catch (error) {
    ElNotification.error({
      title: 'Confirmation Failed',
      message: error.message,
    })
  } finally {
    processing.value = false
  }
}

async function handleReject() {
  if (!feedbackText.value.trim()) {
    ElNotification.warning({
      message: 'Please provide feedback for rejection',
    })
    return
  }
  
  processing.value = true
  
  try {
    await sessionStore.confirmAction({
      action_type: confirmType.value,
      confirmed: false,
      feedback: feedbackText.value,
    })
    showFeedbackInput.value = false
    feedbackText.value = ''
  } catch (error) {
    ElNotification.error({
      title: 'Confirmation Failed',
      message: error.message,
    })
  } finally {
    processing.value = false
  }
}

function toggleFeedback() {
  showFeedbackInput.value = !showFeedbackInput.value
  if (!showFeedbackInput.value) {
    feedbackText.value = ''
  }
}
```

**Template Structure**:
```vue
<template>
  <el-dialog
    v-model="sessionStore.awaitingConfirmation"
    :title="dialogTitle"
    width="70%"
    :close-on-click-modal="false"
  >
    <!-- Case/Human Confirmation (human_confirm phase) -->
    <div v-if="confirmType === 'case'" class="confirm-content">
      <div v-html="DOMPurify.sanitize(marked.parse(confirmContent))" />
    </div>
    
    <!-- Statute Confirmation (statute_confirm phase) -->
    <div v-else-if="confirmType === 'statute'" class="confirm-content">
      <el-table :data="confirmContent" style="width: 100%">
        <el-table-column prop="title" label="Statute" />
        <el-table-column prop="content" label="Content" />
      </el-table>
    </div>
    
    <!-- Case Precedent Confirmation (case_confirm phase) -->
    <div v-else-if="confirmType === 'case_precedent'" class="confirm-content">
      <el-table :data="confirmContent" style="width: 100%">
        <el-table-column prop="title" label="Case Name" />
        <el-table-column prop="summary" label="Summary" />
      </el-table>
    </div>
    
    <!-- Document Confirmation (document_confirm phase) -->
    <div v-else-if="confirmType === 'document'" class="confirm-content">
      <div v-html="DOMPurify.sanitize(marked.parse(confirmContent.content || ''))" />
    </div>
    
    <!-- Feedback Input (shown after clicking "Reject") -->
    <el-input
      v-if="showFeedbackInput"
      v-model="feedbackText"
      type="textarea"
      :rows="4"
      placeholder="Please describe what needs to be changed..."
      style="margin-top: 16px"
    />
    
    <template #footer>
      <el-button @click="handleApprove" type="primary" :loading="processing">
        Approve
      </el-button>
      <el-button @click="toggleFeedback" :loading="processing">
        {{ showFeedbackInput ? 'Cancel' : 'Reject with Feedback' }}
      </el-button>
      <el-button v-if="showFeedbackInput" @click="handleReject" :loading="processing">
        Submit Feedback
      </el-button>
    </template>
  </el-dialog>
</template>
```

---

## State Management

### Session Store (stores/session.ts)

**Purpose**: Manage current consultation session state, messages, and WebSocket connection


**State Interface**:
```typescript
interface SessionState {
  sessionId: string | null
  messages: Message[]
  currentPhase: string
  connected: boolean
  processing: boolean
  awaitingConfirmation: boolean
  confirmationData: ConfirmationData | null
  streamingMessage: Message | null
  wsConnection: WebSocket | null
}

interface Message {
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  phase?: string
}

interface ConfirmationData {
  action_type: 'case' | 'statute' | 'document'
  data: any
  message?: string
}
```

**State**:
```typescript
const state = reactive<SessionState>({
  sessionId: null,
  messages: [],
  currentPhase: 'intake',
  connected: false,
  processing: false,
  awaitingConfirmation: false,
  confirmationData: null,
  streamingMessage: null,
  wsConnection: null,
})
```

**Actions**:
```typescript
async function createSession() {
  const authStore = useAuthStore()
  const response = await apiService.createSession()
  
  state.sessionId = response.session_id
  state.messages = []
  state.currentPhase = 'intake'
}

async function loadSession(sessionId: string) {
  const response = await apiService.getSession(sessionId)
  
  state.sessionId = sessionId
  state.messages = response.recent_messages || []
  state.currentPhase = response.current_phase
}

async function sendMessage(content: string) {
  if (!state.sessionId) throw new Error('No active session')
  
  // Optimistically add user message
  const userMessage: Message = {
    role: 'user',
    content,
    timestamp: new Date().toISOString(),
  }
  state.messages.push(userMessage)
  
  // Send via REST API
  const response = await apiService.sendMessage(state.sessionId, content)
  
  // Update state with response
  state.currentPhase = response.current_phase
  state.awaitingConfirmation = !!response.awaiting_action
}

async function connectWebSocket() {
  if (!state.sessionId) throw new Error('No session ID')
  
  const authStore = useAuthStore()
  const wsUrl = `ws://localhost:8000/ws/${state.sessionId}`
  
  // Token is optional - null for guest users
  const token = authStore.isAuthenticated ? authStore.token : null
  
  state.wsConnection = await websocketService.connect(
    wsUrl,
    token,
    handleWebSocketMessage,
    handleWebSocketError
  )
  
  state.connected = true
}

function disconnectWebSocket() {
  if (state.wsConnection) {
    websocketService.disconnect()
    state.wsConnection = null
    state.connected = false
  }
}

async function confirmAction(action: {
  action_type: string
  confirmed: boolean
  feedback?: string
  modifications?: any
}) {
  if (!state.sessionId) throw new Error('No active session')
  
  const response = await apiService.confirmAction(state.sessionId, action)
  
  state.currentPhase = response.current_phase
  state.awaitingConfirmation = false
  state.confirmationData = null
  
  // Add confirmation messages to history
  if (response.messages) {
    state.messages.push(...response.messages)
  }
}
```


**WebSocket Event Handlers**:
```typescript
function handleWebSocketMessage(event: any) {
  switch (event.type) {
    case 'connected':
      state.currentPhase = event.phase
      if (event.message) {
        state.messages.push({
          role: 'assistant',
          content: event.message,
          timestamp: new Date().toISOString(),
        })
      }
      break
      
    case 'phase_change':
      state.currentPhase = event.to
      break
      
    case 'message':
      state.messages.push({
        role: 'assistant',
        content: event.content,
        timestamp: new Date().toISOString(),
        phase: event.phase,
      })
      state.processing = false
      break
      
    case 'awaiting_confirm':
      state.awaitingConfirmation = true
      state.confirmationData = {
        action_type: event.phase.replace('_confirm', ''),
        data: event.data,
        message: event.data.message,
      }
      state.processing = false
      break
      
    case 'stream_start':
      state.streamingMessage = {
        role: 'assistant',
        content: '',
        timestamp: new Date().toISOString(),
        phase: event.phase,
      }
      break
      
    case 'stream':
      if (state.streamingMessage) {
        state.streamingMessage.content += event.content
      }
      break
      
    case 'stream_end':
      if (state.streamingMessage) {
        state.messages.push(state.streamingMessage)
        state.streamingMessage = null
      }
      state.processing = false
      break
      
    case 'processing':
      state.processing = true
      break
      
    case 'error':
      state.processing = false
      ElNotification.error({
        title: 'Error',
        message: event.message,
      })
      break
      
    default:
      console.warn('Unknown WebSocket event type:', event.type)
  }
}

function handleWebSocketError(error: Error) {
  state.connected = false
  ElNotification.error({
    title: 'Connection Error',
    message: error.message,
  })
}
```

**Getters**:
```typescript
const recentMessages = computed(() => state.messages.slice(-50))
const isConnected = computed(() => state.connected)
const isProcessing = computed(() => state.processing)
```

---

### Auth Store (stores/auth.ts)

**Purpose**: Manage authentication state and JWT tokens

**State Interface**:
```typescript
interface AuthState {
  token: string | null
  userId: string | null
  username: string | null
  isAuthenticated: boolean
}
```


**State**:
```typescript
const state = reactive<AuthState>({
  token: null,
  userId: null,
  username: null,
  isAuthenticated: false,
})
```

**Actions**:
```typescript
async function login(username: string, password: string) {
  const response = await apiService.login(username, password)
  
  state.token = response.token
  state.userId = response.user_id
  state.username = username
  state.isAuthenticated = true
  
  // Persist to localStorage
  localStorage.setItem('auth_token', response.token)
  localStorage.setItem('user_id', response.user_id)
  localStorage.setItem('username', username)
}

function logout() {
  state.token = null
  state.userId = null
  state.username = null
  state.isAuthenticated = false
  
  // Clear localStorage
  localStorage.removeItem('auth_token')
  localStorage.removeItem('user_id')
  localStorage.removeItem('username')
}

function loadTokenFromStorage() {
  const token = localStorage.getItem('auth_token')
  const userId = localStorage.getItem('user_id')
  const username = localStorage.getItem('username')
  
  if (token && userId && username) {
    state.token = token
    state.userId = userId
    state.username = username
    state.isAuthenticated = true
  }
}
```

**Getters**:
```typescript
const authHeader = computed(() => {
  if (state.token) {
    return { Authorization: `Bearer ${state.token}` }
  }
  return {}
})
```

---

## Service Layer

### API Service (services/api.ts)

**Purpose**: Centralized HTTP API client with error handling

**Base Configuration**:
```typescript
const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

class ApiError extends Error {
  constructor(
    public status: number,
    public statusText: string,
    message: string
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const authStore = useAuthStore()
  
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...options.headers,
  }
  
  // Only add Authorization header if user is authenticated
  if (authStore.isAuthenticated && authStore.token) {
    headers['Authorization'] = `Bearer ${authStore.token}`
  }
  
  const response = await fetch(`${BASE_URL}${endpoint}`, {
    ...options,
    headers,
  })
  
  if (!response.ok) {
    if (response.status === 401) {
      // Unauthorized - clear auth and redirect to login
      // Note: For guest users, 401 should not occur as backend supports guest access
      authStore.logout()
      window.location.href = '/login'
    }
    
    const errorData = await response.json().catch(() => ({}))
    throw new ApiError(
      response.status,
      response.statusText,
      errorData.detail || 'Request failed'
    )
  }
  
  return response.json()
}
```


**API Methods**:
```typescript
export const apiService = {
  // Authentication
  async login(username: string, password: string) {
    return request<{ token: string; user_id: string }>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
  },
  
  // Session management
  async createSession(userId?: string) {
    return request<{
      session_id: string
      user_id: string
      created_at: string
      ws_url: string
    }>('/api/v1/sessions', {
      method: 'POST',
      body: JSON.stringify({ user_id: userId, auto_mode: false }),
    })
  },
  
  async getSession(sessionId: string) {
    return request<{
      session_id: string
      user_id: string
      current_phase: string
      created_at: string
      updated_at: string
      message_count: number
      recent_messages: Message[]
      state_data: any
    }>(`/api/v1/sessions/${sessionId}`)
  },
  
  async sendMessage(sessionId: string, message: string) {
    return request<{
      session_id: string
      current_phase: string
      messages: Message[]
      data: any
      awaiting_action: string | null
    }>(`/api/v1/sessions/${sessionId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    })
  },
  
  async confirmAction(
    sessionId: string,
    action: {
      action_type: string
      confirmed: boolean
      feedback?: string
      modifications?: any
    }
  ) {
    return request<{
      session_id: string
      action_type: string
      current_phase: string
      messages: Message[]
      data: any
    }>(`/api/v1/sessions/${sessionId}/confirm`, {
      method: 'POST',
      body: JSON.stringify(action),
    })
  },
  
  async listSessions(userId?: string, limit = 20, offset = 0) {
    const params = new URLSearchParams({
      limit: limit.toString(),
      offset: offset.toString(),
    })
    if (userId) params.set('user_id', userId)
    
    return request<{
      total: number
      sessions: any[]
    }>(`/api/v1/sessions?${params}`)
  },
}
```

---

### WebSocket Service (services/websocket.ts)

**Purpose**: WebSocket connection management with automatic reconnection

**Configuration**:
```typescript
const MAX_RECONNECT_ATTEMPTS = 3
const RECONNECT_DELAYS = [1000, 2000, 4000] // Exponential backoff

interface WebSocketCallbacks {
  onMessage: (event: any) => void
  onError: (error: Error) => void
  onOpen?: () => void
  onClose?: () => void
}
```


**Implementation**:
```typescript
class WebSocketService {
  private ws: WebSocket | null = null
  private wsUrl: string = ''
  private callbacks: WebSocketCallbacks | null = null
  private reconnectAttempts = 0
  private reconnectTimeout: number | null = null
  
  async connect(
    url: string,
    token: string | null,  // Token can be null for guest users
    onMessage: (event: any) => void,
    onError: (error: Error) => void
  ): Promise<WebSocket> {
    // Build WebSocket URL with optional token parameter
    this.wsUrl = token ? `${url}?token=${token}` : url
    this.callbacks = { onMessage, onError }
    
    return new Promise((resolve, reject) => {
      try {
        this.ws = new WebSocket(this.wsUrl)
        
        this.ws.onopen = () => {
          console.log('[WS] Connected')
          this.reconnectAttempts = 0
          this.callbacks?.onOpen?.()
          resolve(this.ws!)
        }
        
        this.ws.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data)
            this.callbacks?.onMessage(data)
          } catch (error) {
            console.error('[WS] Failed to parse message:', error)
          }
        }
        
        this.ws.onerror = (error) => {
          console.error('[WS] Error:', error)
          this.callbacks?.onError(new Error('WebSocket error occurred'))
        }
        
        this.ws.onclose = (event) => {
          console.log('[WS] Closed:', event.code, event.reason)
          this.callbacks?.onClose?.()
          
          // Attempt reconnection if not a normal closure
          if (event.code !== 1000 && this.reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
            this.scheduleReconnect()
          } else if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
            this.callbacks?.onError(new Error('Max reconnection attempts reached'))
          }
        }
      } catch (error) {
        reject(error)
      }
    })
  }
  
  private scheduleReconnect() {
    const delay = RECONNECT_DELAYS[this.reconnectAttempts] || 4000
    
    console.log(`[WS] Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts + 1}/${MAX_RECONNECT_ATTEMPTS})`)
    
    this.reconnectTimeout = window.setTimeout(() => {
      this.reconnectAttempts++
      this.connect(
        this.wsUrl.split('?')[0],
        new URLSearchParams(this.wsUrl.split('?')[1]).get('token') || '',
        this.callbacks!.onMessage,
        this.callbacks!.onError
      )
    }, delay)
  }
  
  disconnect() {
    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout)
      this.reconnectTimeout = null
    }
    
    if (this.ws) {
      this.ws.close(1000, 'Client disconnect')
      this.ws = null
    }
    
    this.reconnectAttempts = 0
  }
  
  send(message: any) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message))
    } else {
      throw new Error('WebSocket is not connected')
    }
  }
}

export const websocketService = new WebSocketService()
```

---

## Components and Interfaces

This section provides a comprehensive reference of all components, interfaces, stores, and services in the Phase 4 Frontend MVP.

### Vue Components

| Component | Path | Purpose | Key Props | Key Events |
|-----------|------|---------|-----------|------------|
| **App.vue** | `src/App.vue` | Root application container | None | None |
| **Login.vue** | `src/views/Login.vue` | User authentication form | None | None |
| **Home.vue** | `src/views/Home.vue` | Landing page with session creation | None | None |
| **ChatView.vue** | `src/components/chat/ChatView.vue` | Main chat interface container | `sessionId` (route param) | None |
| **MessageList.vue** | `src/components/chat/MessageList.vue` | Display all chat messages | None | None |
| **MessageBubble.vue** | `src/components/chat/MessageBubble.vue` | Individual message rendering | `role`, `content`, `timestamp`, `isStreaming` | None |
| **MessageInput.vue** | `src/components/chat/MessageInput.vue` | User message input field | None | None |
| **ConfirmDialog.vue** | `src/components/chat/ConfirmDialog.vue` | HITL confirmation modal | None | None |

### Pinia Stores

| Store | Path | Purpose | State Properties | Key Actions |
|-------|------|---------|------------------|-------------|
| **Session Store** | `src/stores/session.ts` | Manage consultation session state | `sessionId`, `messages`, `currentPhase`, `connected`, `processing`, `awaitingConfirmation`, `confirmationData`, `streamingMessage`, `wsConnection` | `createSession()`, `loadSession()`, `sendMessage()`, `connectWebSocket()`, `disconnectWebSocket()`, `confirmAction()`, `handleWebSocketMessage()` |
| **Auth Store** | `src/stores/auth.ts` | Manage authentication state | `token`, `userId`, `username`, `isAuthenticated` | `login()`, `logout()`, `loadTokenFromStorage()` |

### Service Modules

| Service | Path | Purpose | Key Methods |
|---------|------|---------|-------------|
| **API Service** | `src/services/api.ts` | HTTP REST API client | `login()`, `createSession()`, `getSession()`, `sendMessage()`, `confirmAction()`, `listSessions()` |
| **WebSocket Service** | `src/services/websocket.ts` | WebSocket connection manager | `connect()`, `disconnect()`, `send()` |

### TypeScript Interfaces Reference

**Core Data Models**:
- `Message`: Chat message structure
- `SessionInfo`: Session metadata
- `SessionStatus`: Full session state
- `ConfirmationData`: HITL confirmation payload
- `CaseConfirmData`, `StatuteConfirmData`, `DocumentConfirmData`: Type-specific confirmation data

**WebSocket Event Types**:
- `ConnectedEvent`, `PhaseChangeEvent`, `MessageEvent`
- `AwaitingConfirmEvent`, `StreamStartEvent`, `StreamEvent`, `StreamEndEvent`
- `ProcessingEvent`, `ErrorEvent`, `PongEvent`

**Store State Types**:
- `SessionState`: Session store state structure
- `AuthState`: Auth store state structure

**Service Types**:
- `ApiError`: Custom API error class
- `WebSocketCallbacks`: WebSocket callback interface

---

## Data Models

### TypeScript Interfaces

**Message Types**:
```typescript
interface Message {
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  phase?: string
}

interface StreamingMessage extends Message {
  isComplete: boolean
}
```


**Session Types**:
```typescript
interface SessionInfo {
  session_id: string
  user_id: string
  is_guest: boolean
  current_phase: string
  intake_score: number
  document_score: number
  created_at: string
  updated_at: string
}

interface SessionStatus {
  session_id: string
  user_id: string
  current_phase: string
  created_at: string
  updated_at: string
  message_count: number
  recent_messages: Message[]
  state_data: {
    intake_score: number
    document_score: number
    metadata: any
  }
}
```

**Confirmation Types**:
```typescript
interface ConfirmationData {
  action_type: 'case' | 'statute' | 'case_precedent' | 'document'
  data: CaseConfirmData | StatuteConfirmData | CasePrecedentConfirmData | DocumentConfirmData
  message?: string
}

interface CaseConfirmData {
  structured_case: any
  professional_description: string
  intake_score: number
  actions: string[]
}

interface StatuteConfirmData {
  statutes: Statute[]
  total: number
  actions: string[]
}

interface CasePrecedentConfirmData {
  cases: CasePrecedent[]
  total: number
  actions: string[]
}

interface DocumentConfirmData {
  document: {
    type: string
    content: string
  }
  doc_score: number
  document_type: string
  actions: string[]
}

interface Statute {
  title: string
  content: string
  relevance_score?: number
}

interface CasePrecedent {
  title: string
  summary: string
  relevance_score?: number
}
```

**WebSocket Event Types**:
```typescript
type WebSocketEvent =
  | ConnectedEvent
  | PhaseChangeEvent
  | MessageEvent
  | AwaitingConfirmEvent
  | StreamStartEvent
  | StreamEvent
  | StreamEndEvent
  | ProcessingEvent
  | ErrorEvent
  | PongEvent

interface ConnectedEvent {
  type: 'connected'
  session_id: string
  phase: string
  message: string
}

interface PhaseChangeEvent {
  type: 'phase_change'
  from: string
  to: string
  data: any
}

interface MessageEvent {
  type: 'message'
  content: string
  phase: string
  metadata: any
}

interface AwaitingConfirmEvent {
  type: 'awaiting_confirm'
  phase: string
  data: any
}

interface StreamStartEvent {
  type: 'stream_start'
  phase: string
}

interface StreamEvent {
  type: 'stream'
  content: string
}

interface StreamEndEvent {
  type: 'stream_end'
  phase: string
  metadata: {
    content_length: number
    timestamp: string
  }
}

interface ProcessingEvent {
  type: 'processing'
  phase: string
  message: string
}

interface ErrorEvent {
  type: 'error'
  message: string
  recoverable: boolean
}

interface PongEvent {
  type: 'pong'
}
```

---

## Routing Configuration

### Route Definitions (router/index.ts)

```typescript
import { createRouter, createWebHistory, RouteRecordRaw } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    name: 'Home',
    component: () => import('@/views/Home.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/chat/:sessionId?',
    name: 'Chat',
    component: () => import('@/components/chat/ChatView.vue'),
    meta: { requiresAuth: true },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})
```


### Navigation Guards

```typescript
router.beforeEach((to, from, next) => {
  const authStore = useAuthStore()
  
  // Load token from storage on first navigation
  if (!authStore.isAuthenticated) {
    authStore.loadTokenFromStorage()
  }
  
  // Allow all routes - authentication is optional (guest support)
  // Only login page has special handling
  if (to.name === 'Login' && authStore.isAuthenticated) {
    // Redirect to home if already authenticated
    next({ name: 'Home' })
  } else {
    next()
  }
})

export default router
```

**Guest User Handling**:
- Authentication is **optional** - users can access all routes without logging in
- If no JWT token exists, API calls will proceed without Authorization header
- Backend will automatically create guest sessions with temporary user IDs
- Guest sessions will have `is_guest=true` flag in the backend

---

## Styling Architecture

### CSS Organization

**File Structure**:
```
src/styles/
├── reset.css        # CSS reset/normalize
├── variables.css    # CSS custom properties
├── main.css         # Global styles
└── utilities.css    # Utility classes
```

### reset.css

```css
/* Modern CSS reset */
*, *::before, *::after {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

html, body {
  height: 100%;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

#app {
  height: 100%;
}
```

### variables.css

```css
:root {
  /* Colors */
  --color-primary: #409EFF;
  --color-success: #67C23A;
  --color-warning: #E6A23C;
  --color-danger: #F56C6C;
  --color-info: #909399;
  
  --color-text-primary: #303133;
  --color-text-regular: #606266;
  --color-text-secondary: #909399;
  --color-text-placeholder: #C0C4CC;
  
  --color-border: #DCDFE6;
  --color-border-light: #E4E7ED;
  --color-border-lighter: #EBEEF5;
  
  --color-background: #FFFFFF;
  --color-background-light: #F5F7FA;
  
  /* Chat-specific colors */
  --color-user-bubble: #409EFF;
  --color-assistant-bubble: #F4F4F5;
  --color-user-text: #FFFFFF;
  --color-assistant-text: #303133;
  
  /* Spacing */
  --spacing-xs: 4px;
  --spacing-sm: 8px;
  --spacing-md: 16px;
  --spacing-lg: 24px;
  --spacing-xl: 32px;
  
  /* Border radius */
  --radius-sm: 4px;
  --radius-md: 8px;
  --radius-lg: 12px;
  
  /* Shadows */
  --shadow-sm: 0 2px 4px rgba(0, 0, 0, 0.1);
  --shadow-md: 0 4px 8px rgba(0, 0, 0, 0.12);
  --shadow-lg: 0 8px 16px rgba(0, 0, 0, 0.15);
  
  /* Transitions */
  --transition-fast: 0.15s ease;
  --transition-base: 0.3s ease;
  --transition-slow: 0.5s ease;
}
```


### main.css

```css
/* Global styles */
body {
  background-color: var(--color-background-light);
  color: var(--color-text-primary);
}

/* Scrollbar styling */
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

::-webkit-scrollbar-track {
  background: var(--color-background-light);
}

::-webkit-scrollbar-thumb {
  background: var(--color-border);
  border-radius: var(--radius-sm);
}

::-webkit-scrollbar-thumb:hover {
  background: var(--color-text-placeholder);
}
```

### Component-Scoped Styles

**ChatView.vue styles**:
```css
<style scoped>
.chat-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background-color: var(--color-background);
}

.chat-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--spacing-md);
  background-color: var(--color-background-light);
  border-bottom: 1px solid var(--color-border);
}

.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: var(--spacing-md);
}

.chat-input {
  border-top: 1px solid var(--color-border);
  padding: var(--spacing-md);
  background-color: var(--color-background);
}
</style>
```

**MessageBubble.vue styles**:
```css
<style scoped>
.message-bubble {
  display: flex;
  flex-direction: column;
  margin-bottom: var(--spacing-md);
  max-width: 70%;
  animation: fadeIn var(--transition-fast);
}

.message-bubble--user {
  align-self: flex-end;
}

.message-bubble--user .message-content {
  background-color: var(--color-user-bubble);
  color: var(--color-user-text);
  border-radius: var(--radius-lg) var(--radius-lg) 0 var(--radius-lg);
}

.message-bubble--assistant {
  align-self: flex-start;
}

.message-bubble--assistant .message-content {
  background-color: var(--color-assistant-bubble);
  color: var(--color-assistant-text);
  border-radius: var(--radius-lg) var(--radius-lg) var(--radius-lg) 0;
}

.message-content {
  padding: var(--spacing-md);
  word-wrap: break-word;
  box-shadow: var(--shadow-sm);
}

.message-timestamp {
  font-size: 12px;
  color: var(--color-text-secondary);
  margin-top: var(--spacing-xs);
  padding: 0 var(--spacing-sm);
}

.streaming-cursor {
  display: inline-block;
  width: 8px;
  height: 16px;
  background-color: currentColor;
  animation: blink 1s infinite;
  margin-left: 2px;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes blink {
  0%, 50% { opacity: 1; }
  51%, 100% { opacity: 0; }
}

/* Markdown content styling */
.message-content :deep(h1),
.message-content :deep(h2),
.message-content :deep(h3) {
  margin-top: var(--spacing-md);
  margin-bottom: var(--spacing-sm);
}

.message-content :deep(p) {
  margin-bottom: var(--spacing-sm);
}

.message-content :deep(ul),
.message-content :deep(ol) {
  margin-left: var(--spacing-lg);
  margin-bottom: var(--spacing-sm);
}

.message-content :deep(code) {
  background-color: rgba(0, 0, 0, 0.05);
  padding: 2px 6px;
  border-radius: var(--radius-sm);
  font-family: 'Courier New', monospace;
}

.message-content :deep(pre) {
  background-color: rgba(0, 0, 0, 0.05);
  padding: var(--spacing-md);
  border-radius: var(--radius-md);
  overflow-x: auto;
  margin-bottom: var(--spacing-sm);
}

.message-content :deep(strong) {
  font-weight: 600;
}

.message-content :deep(em) {
  font-style: italic;
}
</style>
```


**TypingIndicator styles**:
```css
<style scoped>
.typing-indicator {
  display: flex;
  align-items: center;
  padding: var(--spacing-md);
  gap: var(--spacing-xs);
}

.typing-indicator span {
  width: 8px;
  height: 8px;
  background-color: var(--color-text-placeholder);
  border-radius: 50%;
  animation: bounce 1.4s infinite ease-in-out both;
}

.typing-indicator span:nth-child(1) {
  animation-delay: -0.32s;
}

.typing-indicator span:nth-child(2) {
  animation-delay: -0.16s;
}

@keyframes bounce {
  0%, 80%, 100% {
    transform: scale(0);
  }
  40% {
    transform: scale(1);
  }
}
</style>
```

---

## Error Handling

### Error Handling Strategy

**Layers**:
1. **Service Layer**: Catch and transform API/WebSocket errors
2. **Store Actions**: Handle business logic errors
3. **Component Level**: Display user-friendly error messages
4. **Global Handler**: Catch uncaught errors

### API Error Handling

```typescript
// services/api.ts
class ApiError extends Error {
  constructor(
    public status: number,
    public statusText: string,
    message: string,
    public data?: any
  ) {
    super(message)
    this.name = 'ApiError'
  }
  
  get isUnauthorized() {
    return this.status === 401
  }
  
  get isNotFound() {
    return this.status === 404
  }
  
  get isServerError() {
    return this.status >= 500
  }
  
  get isClientError() {
    return this.status >= 400 && this.status < 500
  }
}

async function handleApiError(error: unknown): Promise<never> {
  if (error instanceof ApiError) {
    if (error.isUnauthorized) {
      const authStore = useAuthStore()
      authStore.logout()
      router.push('/login')
      throw new Error('Session expired. Please log in again.')
    }
    
    if (error.isNotFound) {
      throw new Error('Resource not found')
    }
    
    if (error.isServerError) {
      throw new Error('Server error. Please try again later.')
    }
    
    throw error
  }
  
  if (error instanceof Error) {
    throw error
  }
  
  throw new Error('An unexpected error occurred')
}
```

### WebSocket Error Handling

```typescript
// services/websocket.ts
function handleWebSocketError(event: Event, callbacks: WebSocketCallbacks) {
  console.error('[WS] Error:', event)
  
  const error = new Error('WebSocket connection error')
  callbacks.onError(error)
  
  // Trigger reconnection logic
  scheduleReconnect()
}

function handleWebSocketClose(event: CloseEvent, callbacks: WebSocketCallbacks) {
  if (event.code === 1000) {
    // Normal closure
    console.log('[WS] Connection closed normally')
    return
  }
  
  if (event.code === 1006) {
    // Abnormal closure - attempt reconnect
    console.warn('[WS] Abnormal closure, attempting reconnect')
    scheduleReconnect()
  } else {
    // Other error codes
    const error = new Error(`WebSocket closed with code ${event.code}: ${event.reason}`)
    callbacks.onError(error)
  }
}
```


### Component Error Handling Pattern

```typescript
// Example in MessageInput.vue
async function handleSend() {
  if (!canSend.value) return
  
  const content = messageContent.value.trim()
  messageContent.value = ''
  sending.value = true
  
  try {
    await sessionStore.sendMessage(content)
  } catch (error) {
    // Display user-friendly error
    ElNotification.error({
      title: 'Failed to Send Message',
      message: error instanceof Error ? error.message : 'An error occurred',
      duration: 5000,
    })
    
    // Restore message content on error
    messageContent.value = content
    
    // Log for debugging
    console.error('[MessageInput] Send failed:', error)
  } finally {
    sending.value = false
  }
}
```

### Global Error Handler

```typescript
// main.ts
app.config.errorHandler = (err, instance, info) => {
  console.error('[Global Error]', err, info)
  
  ElNotification.error({
    title: 'Application Error',
    message: 'An unexpected error occurred. Please refresh the page.',
    duration: 0, // Persistent
  })
}

window.addEventListener('unhandledrejection', (event) => {
  console.error('[Unhandled Rejection]', event.reason)
  
  ElNotification.error({
    title: 'Error',
    message: 'An unexpected error occurred',
  })
  
  event.preventDefault()
})
```

---

## WebSocket Integration

### Connection Flow

```
┌─────────────┐
│ Component   │
│ Mount       │
└──────┬──────┘
       │
       ▼
┌─────────────────────┐
│ sessionStore.       │
│ connectWebSocket()  │
└──────┬──────────────┘
       │
       ▼
┌─────────────────────┐
│ websocketService.   │
│ connect()           │
└──────┬──────────────┘
       │
       ▼
┌─────────────────────┐
│ WebSocket           │
│ new WebSocket(url)  │
└──────┬──────────────┘
       │
       ├─────► onopen ─────► callbacks.onOpen()
       │
       ├─────► onmessage ──► parse JSON ──► callbacks.onMessage(data)
       │
       ├─────► onerror ────► callbacks.onError(error)
       │
       └─────► onclose ────► check code ──► reconnect or notify
```

### Event Routing Logic

```typescript
// stores/session.ts
function handleWebSocketMessage(event: WebSocketEvent) {
  switch (event.type) {
    case 'connected':
      handleConnected(event)
      break
      
    case 'phase_change':
      handlePhaseChange(event)
      break
      
    case 'message':
      handleMessage(event)
      break
      
    case 'awaiting_confirm':
      handleAwaitingConfirm(event)
      break
      
    case 'stream_start':
      handleStreamStart(event)
      break
      
    case 'stream':
      handleStream(event)
      break
      
    case 'stream_end':
      handleStreamEnd(event)
      break
      
    case 'processing':
      handleProcessing(event)
      break
      
    case 'error':
      handleError(event)
      break
      
    default:
      console.warn('[WS] Unknown event type:', event.type)
  }
}
```


### Streaming Text Handling

**Accumulation Strategy**:
```typescript
// Store state
streamingMessage: {
  role: 'assistant',
  content: '',
  timestamp: '',
  isStreaming: true
}

// On stream_start
function handleStreamStart(event: StreamStartEvent) {
  state.streamingMessage = {
    role: 'assistant',
    content: '',
    timestamp: new Date().toISOString(),
    phase: event.phase,
    isStreaming: true,
  }
}

// On stream chunk
function handleStream(event: StreamEvent) {
  if (state.streamingMessage) {
    state.streamingMessage.content += event.content
  }
}

// On stream_end
function handleStreamEnd(event: StreamEndEvent) {
  if (state.streamingMessage) {
    state.messages.push({
      ...state.streamingMessage,
      isStreaming: false,
    })
    state.streamingMessage = null
  }
  state.processing = false
}
```

### Reconnection Logic

**Exponential Backoff Implementation**:
```typescript
const RECONNECT_DELAYS = [1000, 2000, 4000] // 1s, 2s, 4s
let reconnectAttempts = 0

function scheduleReconnect() {
  if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
    ElNotification.error({
      title: 'Connection Failed',
      message: 'Unable to reconnect to server. Please refresh the page.',
      duration: 0, // Persistent
    })
    return
  }
  
  const delay = RECONNECT_DELAYS[reconnectAttempts] || 4000
  
  console.log(`[WS] Reconnecting in ${delay}ms (attempt ${reconnectAttempts + 1}/${MAX_RECONNECT_ATTEMPTS})`)
  
  setTimeout(() => {
    reconnectAttempts++
    connect(wsUrl, token, onMessage, onError)
  }, delay)
}
```

---

## Testing Strategy

### Unit Testing Approach

**Tools**: Vitest + Vue Test Utils

**Test Coverage Targets**:
- **Stores**: 80% coverage (actions, getters, state mutations)
- **Services**: 90% coverage (API client, WebSocket service)
- **Components**: 70% coverage (user interactions, prop handling)
- **Utilities**: 95% coverage (helper functions, formatters)

**Store Tests Example**:
```typescript
// stores/__tests__/session.spec.ts
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useSessionStore } from '../session'
import { apiService } from '@/services/api'

vi.mock('@/services/api')

describe('Session Store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })
  
  it('creates a new session', async () => {
    const mockResponse = {
      session_id: 'test-session-id',
      user_id: 'test-user',
      created_at: '2024-01-01T00:00:00Z',
      ws_url: '/ws/test-session-id',
    }
    
    vi.mocked(apiService.createSession).mockResolvedValue(mockResponse)
    
    const store = useSessionStore()
    await store.createSession()
    
    expect(store.sessionId).toBe('test-session-id')
    expect(store.messages).toEqual([])
    expect(store.currentPhase).toBe('intake')
  })
  
  it('handles WebSocket message event', () => {
    const store = useSessionStore()
    
    store.handleWebSocketMessage({
      type: 'message',
      content: 'Hello from AI',
      phase: 'intake',
      metadata: {},
    })
    
    expect(store.messages).toHaveLength(1)
    expect(store.messages[0].content).toBe('Hello from AI')
    expect(store.messages[0].role).toBe('assistant')
  })
})
```


**Component Tests Example**:
```typescript
// components/__tests__/MessageInput.spec.ts
import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import MessageInput from '../MessageInput.vue'
import { createPinia, setActivePinia } from 'pinia'

describe('MessageInput', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })
  
  it('disables send button when input is empty', () => {
    const wrapper = mount(MessageInput)
    const button = wrapper.find('button')
    
    expect(button.attributes('disabled')).toBeDefined()
  })
  
  it('enables send button when input has content', async () => {
    const wrapper = mount(MessageInput)
    const textarea = wrapper.find('textarea')
    
    await textarea.setValue('Test message')
    const button = wrapper.find('button')
    
    expect(button.attributes('disabled')).toBeUndefined()
  })
  
  it('sends message on Enter key', async () => {
    const wrapper = mount(MessageInput)
    const textarea = wrapper.find('textarea')
    
    await textarea.setValue('Test message')
    await textarea.trigger('keydown', { key: 'Enter' })
    
    // Verify message was sent (mock store action)
    expect(wrapper.vm.messageContent).toBe('')
  })
  
  it('does not send message on Shift+Enter', async () => {
    const wrapper = mount(MessageInput)
    const textarea = wrapper.find('textarea')
    
    await textarea.setValue('Test message')
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: true })
    
    // Verify message was NOT sent
    expect(wrapper.vm.messageContent).toBe('Test message')
  })
})
```

**Service Tests Example**:
```typescript
// services/__tests__/api.spec.ts
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { apiService } from '../api'

global.fetch = vi.fn()

describe('API Service', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })
  
  it('sends correct headers for authenticated request', async () => {
    const mockResponse = {
      ok: true,
      json: async () => ({ data: 'test' }),
    }
    
    vi.mocked(fetch).mockResolvedValue(mockResponse as any)
    
    await apiService.getSession('test-session-id')
    
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/sessions/test-session-id'),
      expect.objectContaining({
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
          'Authorization': expect.stringMatching(/^Bearer .+/),
        }),
      })
    )
  })
  
  it('handles 401 error by logging out', async () => {
    const mockResponse = {
      ok: false,
      status: 401,
      statusText: 'Unauthorized',
      json: async () => ({ detail: 'Unauthorized' }),
    }
    
    vi.mocked(fetch).mockResolvedValue(mockResponse as any)
    
    await expect(apiService.getSession('test-session-id')).rejects.toThrow()
    
    // Verify auth store logout was called (mock authStore)
  })
})
```

### Integration Testing Approach

**Scope**: End-to-end user workflows

**Key Scenarios**:
1. **Login Flow**: Login → Home → Start Consultation
2. **Message Flow**: Send message → Receive response → Display in chat
3. **HITL Flow**: Receive confirmation → Approve/Reject → Continue workflow
4. **Error Recovery**: Network failure → Reconnect → Resume session

**Tools**: Playwright or Cypress

**Example Test**:
```typescript
// e2e/chat-flow.spec.ts
import { test, expect } from '@playwright/test'

test('complete consultation flow', async ({ page }) => {
  // Login
  await page.goto('http://localhost:5173/login')
  await page.fill('input[type="text"]', 'testuser')
  await page.fill('input[type="password"]', 'password')
  await page.click('button[type="submit"]')
  
  // Start consultation
  await page.waitForURL('/')
  await page.click('text=Start New Consultation')
  
  // Wait for chat page
  await page.waitForURL(/\/chat\/.*/)
  
  // Send message
  await page.fill('textarea', 'I need help with a contract dispute')
  await page.click('button:has-text("Send")')
  
  // Wait for AI response
  await page.waitForSelector('.message-bubble--assistant')
  
  // Verify message appeared
  const messages = await page.locator('.message-bubble').count()
  expect(messages).toBeGreaterThanOrEqual(2) // User + AI
})
```

---

## Performance Considerations

### Optimization Strategies

**1. Virtual Scrolling** (Future Enhancement):
- Implement for message lists > 100 messages
- Use `vue-virtual-scroller` library
- Render only visible messages

**2. Lazy Loading**:
- Route-based code splitting (already configured with Vue Router)
- Lazy load heavy components (ConfirmDialog)

**3. Debouncing**:
- Debounce textarea input for validation
- Throttle WebSocket reconnection attempts

**4. Message List Optimization**:
```typescript
// Use computed property for filtered messages
const displayMessages = computed(() => {
  // Show last 50 messages by default
  return state.messages.slice(-50)
})

// Implement "Load More" for older messages
async function loadOlderMessages() {
  const oldestTimestamp = state.messages[0]?.timestamp
  // Fetch from API with pagination
}
```

**5. WebSocket Message Batching**:
```typescript
// Batch rapid stream chunks for efficient rendering
let streamBuffer = ''
let streamTimeout: number | null = null

function handleStream(event: StreamEvent) {
  streamBuffer += event.content
  
  if (streamTimeout) clearTimeout(streamTimeout)
  
  streamTimeout = setTimeout(() => {
    if (state.streamingMessage) {
      state.streamingMessage.content += streamBuffer
      streamBuffer = ''
    }
  }, 50) // Batch every 50ms
}
```

---

## Security Considerations

### XSS Prevention

**Markdown Rendering**:
```typescript
import DOMPurify from 'dompurify'
import { marked } from 'marked'

function renderMarkdown(content: string): string {
  const rawHtml = marked.parse(content)
  return DOMPurify.sanitize(rawHtml, {
    ALLOWED_TAGS: ['p', 'br', 'strong', 'em', 'ul', 'ol', 'li', 'code', 'pre', 'h1', 'h2', 'h3'],
    ALLOWED_ATTR: [],
  })
}
```


### Token Storage

**LocalStorage Security**:
- Store JWT token in localStorage (acceptable for MVP)
- Clear on logout
- Validate token expiration on each request

**Future Enhancement** (Post-MVP):
- HttpOnly cookies for token storage
- Refresh token rotation
- CSRF protection

### HTTPS Enforcement

**Production Configuration**:
```typescript
// vite.config.ts (production)
export default defineConfig({
  server: {
    https: true, // For production
  },
  build: {
    sourcemap: false, // Disable source maps in production
  },
})
```

### CORS Configuration

**Backend CORS Settings** (already configured in backend):
```python
# main.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://yourdomain.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## Deployment Configuration

### Environment Variables

**.env.development**:
```env
VITE_API_BASE_URL=http://localhost:8000
VITE_WS_BASE_URL=ws://localhost:8000
VITE_APP_NAME=Legal AI Consultation
```

**.env.production**:
```env
VITE_API_BASE_URL=https://api.yourdomain.com
VITE_WS_BASE_URL=wss://api.yourdomain.com
VITE_APP_NAME=Legal AI Consultation
```

### Build Configuration

**vite.config.ts**:
```typescript
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          'element-plus': ['element-plus'],
          'markdown': ['marked', 'dompurify'],
          'vue-vendor': ['vue', 'vue-router', 'pinia'],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8000',
        ws: true,
      },
    },
  },
})
```

### Docker Configuration

**Dockerfile**:
```dockerfile
# Build stage
FROM node:20-alpine AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# Production stage
FROM nginx:alpine

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
```

**nginx.conf**:
```nginx
server {
  listen 80;
  server_name _;
  
  root /usr/share/nginx/html;
  index index.html;
  
  location / {
    try_files $uri $uri/ /index.html;
  }
  
  location /api/ {
    proxy_pass http://backend:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection 'upgrade';
    proxy_set_header Host $host;
    proxy_cache_bypass $http_upgrade;
  }
  
  location /ws/ {
    proxy_pass http://backend:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "Upgrade";
    proxy_set_header Host $host;
  }
}
```

---

## Implementation Roadmap

### Phase 4.1: Foundation (Days 1-3)

**Tasks**:
1. Initialize Vue 3 + Vite project
2. Install and configure dependencies (Pinia, Vue Router, Element Plus, marked)
3. Set up project structure (folders, files)
4. Create CSS variables and reset styles
5. Implement Auth Store (with guest user support)
6. Create Login component (with "Continue as Guest" option)
7. Set up routing with optional authentication

**Deliverables**:
- Working login page with guest access
- Auth state persistence
- All routes accessible to guest users


### Phase 4.2: Core Chat Interface (Days 4-7)

**Tasks**:
1. Implement Session Store
2. Create API Service layer
3. Build Home component
4. Develop ChatView component
5. Create MessageList component
6. Build MessageBubble component with markdown support
7. Implement MessageInput component
8. Test REST API integration

**Deliverables**:
- Working chat interface
- Message sending and receiving
- Markdown rendering for AI responses
- Session persistence

### Phase 4.3: WebSocket Integration (Days 8-10)

**Tasks**:
1. Implement WebSocket Service
2. Integrate WebSocket connection in Session Store
3. Add WebSocket event routing
4. Implement streaming text display
5. Add typing indicator
6. Handle connection status display
7. Implement reconnection logic
8. Test real-time message flow

**Deliverables**:
- WebSocket connection management
- Real-time streaming text
- Automatic reconnection
- Connection status indicators

### Phase 4.4: HITL Confirmations (Days 11-13)

**Tasks**:
1. Create ConfirmDialog component with 4 confirmation type support
2. Implement case confirmation UI (human_confirm phase)
3. Implement statute confirmation UI (statute_confirm phase)
4. Implement case precedent confirmation UI (case_confirm phase)
5. Implement document confirmation UI (document_confirm phase)
6. Integrate confirmation actions with backend (dynamic action_type mapping)
7. Add feedback input for rejections
8. Test all 4 confirmation flows with backend

**Deliverables**:
- Working HITL confirmation dialogs for all 4 types
- Dynamic phase-to-action-type mapping
- Approve/reject functionality
- Feedback submission

### Phase 4.5: Polish and Testing (Days 14-16)

**Tasks**:
1. Add loading states and spinners
2. Improve error handling and notifications
3. Add responsive design fixes (desktop only)
4. Write unit tests for stores
5. Write component tests
6. Conduct integration testing
7. Fix bugs and usability issues
8. Performance optimization
9. Documentation updates

**Deliverables**:
- Polished UI with loading states
- Comprehensive error handling
- Test coverage > 70%
- Bug-free MVP

---

## Appendix

### A. File Structure

```
frontend/
├── public/
│   └── favicon.ico
├── src/
│   ├── assets/
│   │   └── logo.png
│   ├── components/
│   │   ├── chat/
│   │   │   ├── ChatView.vue
│   │   │   ├── MessageList.vue
│   │   │   ├── MessageBubble.vue
│   │   │   ├── MessageInput.vue
│   │   │   ├── ConfirmDialog.vue
│   │   │   └── TypingIndicator.vue
│   │   └── common/
│   │       └── LoadingSpinner.vue
│   ├── router/
│   │   └── index.ts
│   ├── services/
│   │   ├── api.ts
│   │   └── websocket.ts
│   ├── stores/
│   │   ├── auth.ts
│   │   └── session.ts
│   ├── styles/
│   │   ├── reset.css
│   │   ├── variables.css
│   │   ├── main.css
│   │   └── utilities.css
│   ├── types/
│   │   ├── api.ts
│   │   ├── websocket.ts
│   │   └── store.ts
│   ├── utils/
│   │   ├── markdown.ts
│   │   └── formatters.ts
│   ├── views/
│   │   ├── Login.vue
│   │   └── Home.vue
│   ├── App.vue
│   └── main.ts
├── .env.development
├── .env.production
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
└── README.md
```

### B. Dependencies

**package.json** (Core Dependencies):
```json
{
  "dependencies": {
    "vue": "^3.4.0",
    "vue-router": "^4.3.0",
    "pinia": "^2.1.7",
    "element-plus": "^2.5.0",
    "@element-plus/icons-vue": "^2.3.0",
    "marked": "^12.0.0",
    "dompurify": "^3.0.8"
  },
  "devDependencies": {
    "@vitejs/plugin-vue": "^5.0.0",
    "typescript": "~5.4.0",
    "vite": "^5.2.0",
    "vue-tsc": "^2.0.0",
    "@vue/test-utils": "^2.4.0",
    "vitest": "^1.3.0",
    "@types/dompurify": "^3.0.5"
  }
}
```


### C. TypeScript Configuration

**tsconfig.json**:
```json
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "module": "ESNext",
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "skipLibCheck": true,
    
    /* Bundler mode */
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "preserve",
    
    /* Linting */
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    
    /* Path mapping */
    "baseUrl": ".",
    "paths": {
      "@/*": ["./src/*"]
    }
  },
  "include": ["src/**/*.ts", "src/**/*.d.ts", "src/**/*.tsx", "src/**/*.vue"],
  "references": [{ "path": "./tsconfig.node.json" }]
}
```

### D. Browser Compatibility

**Supported Browsers**:
- Chrome 90+
- Firefox 88+
- Edge 90+
- Safari 14+

**Polyfills** (if needed for older browsers):
- Not required for MVP (targeting modern browsers only)

**Testing Matrix**:
| Browser | Version | Status |
|---------|---------|--------|
| Chrome  | 120+    | ✅ Primary |
| Firefox | 120+    | ✅ Tested |
| Edge    | 120+    | ✅ Tested |
| Safari  | 16+     | ✅ Tested |

### E. Known Limitations (MVP)

1. **No Mobile Support**: Layout optimized for desktop only (min-width: 1024px)
2. **No Offline Support**: Requires active internet connection
3. **No Session History**: Cannot view or resume past sessions (will be added post-MVP)
4. **Limited Error Recovery**: Some errors require page refresh
5. **No File Uploads**: Cannot attach documents (future feature)
6. **No Audio/Video**: Text-only communication
7. **Limited Accessibility**: Basic ARIA labels only (full a11y post-MVP)
8. **No Internationalization**: English only

---

## Correctness Properties

For this UI-focused frontend application, we define **frontend-specific correctness properties** that should hold true across the application lifecycle:

### Property 1: Message Order Consistency

**Description**: Messages in the Session Store SHALL always be ordered chronologically by timestamp (oldest first).

**Validates**: Requirement 7 (Message List Component), Requirement 12 (Session Store State Management)

**Test Strategy**: Unit test with synthetic message arrays, integration test with real WebSocket events

---

### Property 2: WebSocket Reconnection Limit

**Description**: The WebSocket service SHALL NOT attempt more than MAX_RECONNECT_ATTEMPTS (3) reconnection attempts after abnormal closure.

**Validates**: Requirement 4 (WebSocket Connection Management), Requirement 15 (WebSocket Service Layer)

**Test Strategy**: Unit test simulating WebSocket close events, verify reconnection counter

---

### Property 3: Authentication State Consistency

**Description**: IF a JWT token exists in Auth Store, THEN isAuthenticated SHALL be true. IF no token exists, THEN isAuthenticated SHALL be false.

**Test Strategy**: Unit test for Auth Store mutations (login, logout, loadTokenFromStorage)

---

### Property 4: Streaming Message Completion

**Description**: IF a streaming message is in progress (streamingMessage !== null), THEN the message SHALL eventually be moved to messages array on stream_end event.

**Test Strategy**: Integration test simulating WebSocket stream events (stream_start → stream → stream_end)

---

### Property 5: Confirmation Dialog Visibility

**Description**: The ConfirmDialog SHALL be visible IF AND ONLY IF awaitingConfirmation is true AND confirmationData is not null.

**Test Strategy**: Component test for ConfirmDialog, verify v-if condition

---

**Testing Approach:**

In addition to property verification, the frontend uses:

1. **Unit Tests** (60% of test pyramid):
   - Component behavior testing with Vue Test Utils
   - Store action and mutation testing with Pinia
   - Service layer testing with mocked fetch/WebSocket
   - Utility function testing for formatters and helpers

2. **Integration Tests** (30% of test pyramid):
   - API integration tests verifying request/response handling
   - WebSocket flow tests verifying event routing and state updates
   - Store integration tests verifying interactions between stores and services

3. **End-to-End Tests** (10% of test pyramid):
   - Critical user flows (login → create session → send message → receive response)
   - HITL confirmation flows (receive confirmation → approve/reject → continue)
   - Cross-browser validation (Chrome, Firefox, Edge, Safari)

4. **Manual Testing**:
   - UI/UX validation for visual design and user experience
   - Accessibility testing with screen readers
   - Responsive design validation (desktop only for MVP)

This testing strategy provides comprehensive coverage appropriate for a UI-focused feature.

---

## Error Handling

### Error Categories

**1. Network Errors**:
- HTTP request failures (timeout, connection refused)
- WebSocket connection failures
- Recovery: Retry with exponential backoff, user notification

**2. Authentication Errors**:
- Invalid credentials (401)
- Token expiration (401)
- Recovery: Redirect to login, clear auth state

**3. Validation Errors**:
- Empty message input
- Invalid session ID
- Recovery: Display inline validation messages

**4. Server Errors**:
- 500 Internal Server Error
- Unexpected API responses
- Recovery: Display error notification, log for debugging

**5. Client Errors**:
- Unhandled exceptions in components
- WebSocket message parsing errors
- Recovery: Global error handler, fallback UI

### Error Notification Strategy

**User-Facing Messages**:
- **Critical**: Red notification, persistent until dismissed
- **Warning**: Yellow notification, 8 seconds
- **Info**: Blue notification, 5 seconds
- **Success**: Green notification, 3 seconds

**Developer Logging**:
- Console.error for all errors
- Include context (session ID, user ID, component name)
- Stack traces in development mode only

---

## Testing Strategy

### Testing Pyramid

```
         /\
        /  \    E2E Tests (10%)
       /____\   - Critical user flows
      /      \  - Cross-browser validation
     /        \
    /__________\ Integration Tests (30%)
   /            \ - API integration
  /              \ - WebSocket flows
 /________________\ - Store interactions
/                  \
|  Unit Tests (60%) |
|  - Components     |
|  - Stores         |
|  - Services       |
|  - Utilities      |
└──────────────────┘
```

### Unit Test Requirements

**Coverage Targets**:
- Stores: 80%
- Services: 90%
- Components: 70%
- Utilities: 95%

**Key Test Cases**:
1. Auth Store: login, logout, token persistence
2. Session Store: WebSocket event handling, message accumulation
3. API Service: request formatting, error handling, token injection
4. WebSocket Service: connection, reconnection, message routing
5. Components: user interactions, prop validation, event emissions

### Integration Test Requirements

**Critical Flows**:
1. Authentication flow (login → home → logout)
2. Session creation and chat initiation
3. Message sending and receiving
4. HITL confirmation (approve/reject)
5. WebSocket reconnection after network failure
6. Error recovery and user notification

**Tools**: Playwright for E2E automation

### Manual Testing Checklist

- [ ] Login with valid credentials
- [ ] Login with invalid credentials (error displayed)
- [ ] Logout and verify redirect to login
- [ ] Start new consultation session
- [ ] Send message and receive AI response
- [ ] Receive streaming text with typing animation
- [ ] Approve case confirmation
- [ ] Reject case confirmation with feedback
- [ ] WebSocket disconnection → reconnection
- [ ] Browser refresh → session persistence
- [ ] Network failure → error notification
- [ ] Empty message submission (validation error)
- [ ] Long message (> 1000 chars) display
- [ ] Markdown rendering in AI responses
- [ ] Cross-browser compatibility (Chrome, Firefox, Edge, Safari)

---

## Summary

This design document provides a comprehensive technical specification for the Phase 4 Frontend MVP. The architecture leverages Vue 3's Composition API, Pinia for state management, and Element Plus for UI components to deliver a professional, real-time chat interface.

**Key Highlights**:
- **Modular Component Design**: Clear separation of concerns with reusable components
- **Centralized State Management**: Pinia stores handle session and authentication state
- **Service Layer Abstraction**: API and WebSocket services decouple communication logic
- **Type Safety**: TypeScript interfaces document all data structures
- **Error Resilience**: Multi-layer error handling with automatic recovery
- **Real-Time Updates**: WebSocket integration with streaming text and reconnection
- **Security**: XSS prevention, token management, HTTPS enforcement

**Implementation Timeline**: 16 days (Developer 2)

**Success Criteria**:
- Users can log in and start consultations
- Real-time chat with streaming AI responses
- HITL confirmations for case, statute, and document
- Desktop browser support (Chrome, Firefox, Edge, Safari)
- Test coverage > 70%
- No critical bugs in core workflows

---

**Document Version**: 1.0  
**Created**: Phase 4 Design Phase  
**Status**: Design Complete  
**Next Phase**: Task Creation and Implementation

