# Implementation Plan: Phase 4 Frontend MVP

> **Integration model:** WebSocket-primary (send messages & confirmations over WS; REST only for
> create/load session and optional login). **Auth:** Guest-first, login optional.
> See `design.md` → "Backend Alignment Corrections (v2.0 — AUTHORITATIVE)".
>
> Builds on the existing scaffold in `frontend/src/` (session store, websocket service, types are
> already backend-aligned). Missing pieces: Element Plus, chat components, API prefix fix, guards.

- [x] 1. Install and register Element Plus
  - Add `element-plus` and `@element-plus/icons-vue` to `frontend/package.json` dependencies and install
  - Register Element Plus globally in `src/main.ts` and import its CSS before `app.mount`
  - Verify components (`el-button`, `el-input`, `el-card`, `el-dialog`) resolve without per-file imports
  - _Requirements: 1.1, 1.2, 1.3, 1.4_

- [x] 2. Fix API service to match the mounted backend (`/api/v1`)
  - Repoint `src/services/api.ts` session calls from `/api/sessions/*` to `/api/v1/sessions/*`
  - Align `getSession` response type to `SessionStatusResponse` (`recent_messages`, `current_phase`, `state_data`)
  - Keep the guest-safe `request()` helper: attach `Authorization` header only when a token exists
  - Point `authApi.login` at the real contract (`access_token`, `user.id`); never throw into the guest path
  - _Requirements: 3.2, 14.1, 14.2, 14.4, 14.6, 14.7_

- [x] 3. Harden WebSocket service for guest connections
  - In `src/services/websocket.ts`, ensure the WS URL is built WITHOUT a `token` query param when the
    token is empty (no literal `null`/`undefined` in the URL)
  - Confirm reconnect (exponential backoff) and heartbeat behavior; expose `onStateChange`/`onMessage`
  - _Requirements: 4.1, 4.2, 4.5, 4.6, 15.1, 15.2, 15.3, 15.6, 15.7, 15.10, 15.11_

- [x] 4. Verify Session Store event handling against backend protocol
  - Confirm `src/stores/session.ts` handles `connected`, `processing`, `stream_start/stream/stream_end`,
    `phase_update`, `confirm_request`, `complete`, `error`
  - Confirm `sendMessage` and `sendConfirm` route through `wsManager` (WS-primary)
  - Add a `recentMessages` getter (last 50) if not present
  - _Requirements: 5.1–5.10, 12.1–12.10_

- [x] 5. Auth/guest routing guards
  - Add Vue Router `beforeEach` guard that treats empty token as a valid guest (no redirect to `/login`)
  - Keep `/login` reachable but optional; `/` and `/chat/:sessionId?` accessible to guests
  - _Requirements: 16.1–16.8, 13.5, 13.7_

- [x] 6. Build `MessageBubble.vue`
  - Props `role`, `content`, `timestamp`, `isStreaming`
  - Render assistant markdown via `marked` + sanitize output (guard against XSS)
  - Render user content as plain text; show muted timestamp; style headings/lists/code
  - _Requirements: 8.1–8.6, 9.5_

- [x] 7. Build `MessageList.vue`
  - Render `displayMessages` (store messages + optional streaming message) via `MessageBubble`
  - Auto-scroll to bottom on new messages / streaming updates
  - Show typing indicator when `isProcessing` is true; blinking cursor for streaming message
  - _Requirements: 7.1–7.6, 9.1–9.4, 20.3_

- [x] 8. Build `MessageInput.vue`
  - Multiline textarea + Send button; Enter to send, Shift+Enter for newline
  - Disable while `!canSendMessage` (disconnected/processing/streaming/completed); block empty submits
  - Hidden when a confirmation is pending (`ConfirmDialog` takes over)
  - Call `sessionStore.sendMessage(content)` (WS-primary); clear input on success
  - _Requirements: 10.1–10.9, 20.2_

- [x] 9. Build `ConfirmDialog.vue` for all 4 confirmation points
  - Use `el-dialog`; select UI by `pendingConfirm.phase`
  - human_confirm: markdown case summary + Approve / Reject(with `data.modification`)
  - statute_confirm: statutes table + Approve / Remove(`indices`) / Add(`queries`) / Skip
  - case_confirm: precedent cases table + Approve / Remove / Add / Skip
  - document_confirm: markdown document + Approve / Reject(feedback) / Change type(`document_type`)
  - Emit via `sessionStore.sendConfirm(action, data)` (WS-primary); clear pending on send
  - _Requirements: 11.1–11.12, 20.4_

- [x] 10. Build `ChatView.vue` container
  - Route param `sessionId?`; on mount: create session if absent (then `router.replace`), else resume
  - Header shows session id, current phase, and connection status (Connecting/Connected/Disconnected)
  - Layout: header + `MessageList` (flex-grow) + `MessageInput`/`ConfirmDialog`; loading + error states
  - Disconnect WS on unmount
  - _Requirements: 6.1–6.6, 4.3, 4.7, 20.5, 20.6, 20.7, 19.3_

- [x] 11. Finalize Home, Login, and error/loading UX
  - Home: title, description, "Start New Consultation" (loading state) → `/chat`; show user/guest + optional logout
  - Login (optional): username/password + "Continue as Guest"; real login contract; error via `el-alert`
  - Global error notifications via `ElNotification`; empty-message validation feedback
  - _Requirements: 17.1–17.6, 2.1–2.7, 19.1, 19.2, 19.4, 19.7, 20.1_

- [x] 12. Type-check, build, and smoke-test end-to-end
  - Run `npm run type-check` and `npm run build`; fix type/build errors
  - Manual smoke test (guest): create session → send message → observe streaming → hit a confirm → approve
  - Confirm no `null`/`undefined` appears in the WS URL for guests
  - _Requirements: 18.1–18.6, 4.1–4.7_
