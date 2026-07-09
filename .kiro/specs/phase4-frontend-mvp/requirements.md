# Requirements Document: Phase 4 Frontend MVP

## Introduction

This document specifies the requirements for Phase 4 of the legal AI consultation system: building a usable web interface that enables users to interact with the AI agent through chat, receive real-time updates via WebSocket, and confirm actions during the consultation workflow.

The frontend MVP focuses on desktop-only support with core functionality, explicitly excluding advanced features like flow visualization, session history, document editing, and mobile responsiveness for post-MVP phases.

## Glossary

- **Frontend_App**: The Vue 3 web application that users interact with in their browser
- **Backend_API**: The FastAPI REST API server (from Phase 2) that processes consultation requests
- **WebSocket_Server**: The WebSocket endpoint (from Phase 3) that pushes real-time updates to clients
- **Session**: A single consultation conversation between a user and the AI agent
- **Message**: A single text communication from either the user or the AI agent
- **Phase**: A stage in the consultation workflow (intake, scoring, human_confirm, statute_retrieval, document_generation, etc.)
- **HITL_Confirmation**: Human-in-the-loop confirmation where the user must approve or modify AI-generated content (case summary, statute list, or legal document)
- **Guest_User**: An unauthenticated user with a temporary session (temporary UUID)
- **Registered_User**: An authenticated user with a persistent account (to be implemented in Phase 5)
- **Element_Plus**: A Vue 3 UI component library providing pre-built interface elements
- **Pinia_Store**: A Vue state management store that holds reactive application data
- **Session_Store**: The Pinia store managing current session state and messages
- **Auth_Store**: The Pinia store managing authentication state and JWT tokens
- **Markdown_Renderer**: A component using the `marked` library to display formatted text from the AI agent
- **Streaming_Text**: Text content delivered incrementally from the WebSocket, displayed with a typing animation effect

---

## Requirements

### Requirement 1: Element Plus UI Library Integration

**User Story:** As a developer, I want to use Element Plus UI components, so that I can build a professional-looking interface quickly without custom styling every component.

#### Acceptance Criteria

1. THE Frontend_App SHALL install the `element-plus` npm package and its peer dependency `@element-plus/icons-vue`
2. THE Frontend_App SHALL register Element Plus globally in `main.ts` before mounting the Vue app
3. THE Frontend_App SHALL import Element Plus CSS styles in `main.ts`
4. WHEN Element Plus is registered, THE Frontend_App SHALL be able to use Element Plus components (el-button, el-input, el-card, el-dialog, etc.) in any Vue component without additional imports

---

### Requirement 2: User Authentication

**User Story:** As a user, I want to log in with my username and password, so that I can access the legal consultation system.

#### Acceptance Criteria

1. THE Frontend_App SHALL display a Login page component with username and password input fields
2. WHEN a user submits the login form, THE Frontend_App SHALL send a POST request to `/api/v1/auth/login` with username and password
3. WHEN the Backend_API returns a JWT token, THE Auth_Store SHALL store the token in both Pinia state and browser localStorage
4. WHEN the Backend_API returns a JWT token, THE Frontend_App SHALL redirect the user to the Home page
5. IF the Backend_API returns an authentication error (401), THE Frontend_App SHALL display an error message to the user
6. WHEN the Frontend_App initializes, THE Auth_Store SHALL check localStorage for an existing JWT token and restore the authentication state
7. WHEN a JWT token exists in Auth_Store, THE Frontend_App SHALL include it in the `Authorization: Bearer <token>` header for all API requests

---

### Requirement 3: Session Creation

**User Story:** As a user, I want to start a new consultation session, so that I can ask the AI agent about my legal issue.

#### Acceptance Criteria

1. THE Frontend_App SHALL display a "Start New Consultation" button on the Home page
2. WHEN the user clicks "Start New Consultation", THE Frontend_App SHALL send a POST request to `/api/v1/sessions` with the user_id from Auth_Store
3. WHEN the Backend_API returns a session_id and ws_url, THE Session_Store SHALL store the session_id
4. WHEN a session_id is stored, THE Frontend_App SHALL navigate to the Chat page with the session_id as a route parameter
5. IF the Backend_API returns an error, THE Frontend_App SHALL display an error notification using Element Plus `ElNotification`

---

### Requirement 4: WebSocket Connection Management

**User Story:** As a user, I want real-time updates during my consultation, so that I can see the AI's progress and responses immediately.

#### Acceptance Criteria

1. WHEN the Chat page component mounts, THE Frontend_App SHALL establish a WebSocket connection to the ws_url from Session_Store
2. THE Frontend_App SHALL include the JWT token as a query parameter in the WebSocket URL (e.g., `ws://localhost:8000/ws/{session_id}?token={jwt}`)
3. WHEN the WebSocket connection opens successfully, THE Session_Store SHALL set a `connected` state to true
4. WHEN the WebSocket receives a message, THE Frontend_App SHALL parse the JSON payload and route it to the appropriate handler based on the `type` field
5. IF the WebSocket connection closes unexpectedly, THE Frontend_App SHALL attempt to reconnect up to 3 times with exponential backoff (1s, 2s, 4s delays)
6. WHEN the Chat page component unmounts, THE Frontend_App SHALL close the WebSocket connection gracefully
7. IF reconnection fails after 3 attempts, THE Frontend_App SHALL display a persistent error notification and disable the message input field

---

### Requirement 5: WebSocket Event Handling

**User Story:** As a user, I want to see different types of updates from the AI agent, so that I understand what the system is doing at each stage.

#### Acceptance Criteria

1. WHEN the WebSocket receives a `type: "connected"` event, THE Session_Store SHALL store the current phase from the event data
2. WHEN the WebSocket receives a `type: "phase_change"` event, THE Session_Store SHALL update the current phase to the `to` value from the event data
3. WHEN the WebSocket receives a `type: "message"` event, THE Session_Store SHALL append the message content to the messages array with role "assistant"
4. WHEN the WebSocket receives a `type: "awaiting_confirm"` event, THE Session_Store SHALL store the confirmation data and set an `awaitingConfirmation` flag to true
5. WHEN the WebSocket receives a `type: "stream_start"` event, THE Session_Store SHALL initialize a new streaming message object
6. WHEN the WebSocket receives a `type: "stream"` event, THE Session_Store SHALL append the chunk to the current streaming message content
7. WHEN the WebSocket receives a `type: "stream_end"` event, THE Session_Store SHALL finalize the streaming message and add it to the messages array
8. WHEN the WebSocket receives a `type: "processing"` event, THE Session_Store SHALL set a `processing` flag to true and store the processing message
9. WHEN the WebSocket receives a `type: "error"` event, THE Frontend_App SHALL display an error notification with the error message
10. IF the WebSocket receives an event with an unknown `type`, THE Frontend_App SHALL log a warning to the console and ignore the event

---

### Requirement 6: Chat View Component

**User Story:** As a user, I want a chat interface, so that I can have a conversation with the AI agent about my legal issue.

#### Acceptance Criteria

1. THE Chat View SHALL display a header showing the session_id and current phase
2. THE Chat View SHALL display a MessageList component in the main content area
3. THE Chat View SHALL display a MessageInput component at the bottom of the view
4. THE Chat View SHALL display a loading spinner WHILE the session is being initialized
5. IF the session fails to load, THE Chat View SHALL display an error message with a "Go Back" button
6. THE Chat View SHALL apply CSS styling to fill the viewport height and arrange components in a column layout

---

### Requirement 7: Message List Component

**User Story:** As a user, I want to see all messages in my consultation, so that I can review the conversation history.

#### Acceptance Criteria

1. THE MessageList SHALL display all messages from the Session_Store messages array in chronological order (oldest first)
2. WHEN a new message is added to the messages array, THE MessageList SHALL automatically scroll to the bottom to show the latest message
3. THE MessageList SHALL render each message using a MessageBubble component, passing the message role and content as props
4. THE MessageList SHALL display user messages aligned to the right with a distinct background color
5. THE MessageList SHALL display assistant messages aligned to the left with a different background color
6. IF the Session_Store processing flag is true, THE MessageList SHALL display a typing indicator animation at the end of the message list

---

### Requirement 8: Message Bubble Component with Markdown Rendering

**User Story:** As a user, I want to see formatted AI responses with proper markdown rendering, so that legal text, lists, and emphasis are displayed clearly.

#### Acceptance Criteria

1. THE MessageBubble SHALL accept `role` and `content` as props
2. WHEN the role is "user", THE MessageBubble SHALL display the content as plain text in a right-aligned bubble
3. WHEN the role is "assistant", THE MessageBubble SHALL parse the content using the `marked` library and render the HTML output
4. THE MessageBubble SHALL apply CSS sanitization to prevent XSS attacks from rendered markdown HTML
5. THE MessageBubble SHALL style markdown elements (headings, lists, bold, italic, code blocks) with appropriate typography
6. THE MessageBubble SHALL display timestamps for each message in a small, muted font below the content

---

### Requirement 9: Streaming Text Component

**User Story:** As a user, I want to see AI responses appear gradually like someone is typing, so that I know the system is actively generating the response.

#### Acceptance Criteria

1. WHEN the Session_Store has an active streaming message, THE MessageList SHALL display a StreamingText component for the incomplete message
2. THE StreamingText SHALL display the current streaming content with a blinking cursor animation at the end
3. WHEN new chunks are appended to the streaming content, THE StreamingText SHALL update the displayed text without flickering or re-rendering the entire message
4. WHEN the stream ends (stream_end event), THE StreamingText SHALL be replaced with a standard MessageBubble component
5. THE StreamingText SHALL support markdown rendering for the partial content using the `marked` library

---

### Requirement 10: Message Input Component

**User Story:** As a user, I want to type and send messages to the AI agent, so that I can describe my legal issue or answer follow-up questions.

#### Acceptance Criteria

1. THE MessageInput SHALL display a multiline text input field (textarea) for the user to type messages
2. THE MessageInput SHALL display a "Send" button next to the input field
3. WHEN the user clicks the "Send" button, THE Frontend_App SHALL send the message content to the Backend_API via POST `/api/v1/sessions/{session_id}/messages`
4. WHEN the user presses Enter (without Shift), THE MessageInput SHALL submit the message (same behavior as clicking "Send")
5. WHEN the user presses Shift+Enter, THE MessageInput SHALL insert a newline character without submitting
6. WHILE the Session_Store processing flag is true, THE MessageInput SHALL disable the input field and "Send" button
7. WHILE the Session_Store awaitingConfirmation flag is true, THE MessageInput SHALL hide the standard input field and show a confirmation dialog instead
8. WHEN a message is successfully sent, THE MessageInput SHALL clear the text input field
9. IF the message content is empty or only whitespace, THE MessageInput SHALL not allow submission and display a validation error

---

### Requirement 11: Confirmation Dialog Component

**User Story:** As a user, I want to confirm or modify AI-generated content (case summary, statutes, or documents), so that I can ensure the information is accurate before proceeding.

#### Acceptance Criteria

1. WHEN the Session_Store awaitingConfirmation flag is true, THE Frontend_App SHALL display a ConfirmDialog component as a modal overlay
2. THE ConfirmDialog SHALL display the confirmation type (case, statute, or document) in the dialog title
3. THE ConfirmDialog SHALL display the content to be confirmed (case summary text, statute list, or document preview) in a scrollable area
4. WHEN the confirmation type is "case", THE ConfirmDialog SHALL display an "Approve" button and a "Reject with Feedback" button
5. WHEN the confirmation type is "statute", THE ConfirmDialog SHALL display an "Approve" button and options to add/remove statute items
6. WHEN the confirmation type is "document", THE ConfirmDialog SHALL display an "Approve" button and a "Request Changes" button with a feedback textarea
7. WHEN the user clicks "Approve", THE Frontend_App SHALL send a POST request to `/api/v1/sessions/{session_id}/confirm` with `{confirmed: true, action_type: "<type>"}`
8. WHEN the user clicks "Reject with Feedback" or "Request Changes", THE ConfirmDialog SHALL display a textarea for user feedback
9. WHEN the user submits feedback, THE Frontend_App SHALL send a POST request to `/api/v1/sessions/{session_id}/confirm` with `{confirmed: false, action_type: "<type>", feedback: "<user_input>"}`
10. WHEN the Backend_API responds to the confirm request, THE Session_Store SHALL clear the awaitingConfirmation flag and hide the ConfirmDialog
11. THE ConfirmDialog SHALL use Element Plus `el-dialog` component for the modal container
12. THE ConfirmDialog SHALL render markdown content using the `marked` library for case summaries and document previews

---

### Requirement 12: Session Store State Management

**User Story:** As a developer, I want a centralized session state store, so that components can access and update session data reactively.

#### Acceptance Criteria

1. THE Session_Store SHALL be a Pinia store defined in `stores/session.ts`
2. THE Session_Store SHALL maintain state properties: `sessionId`, `messages`, `currentPhase`, `connected`, `processing`, `awaitingConfirmation`, `confirmationData`, `streamingMessage`
3. THE Session_Store SHALL provide an action `createSession()` that calls the Backend_API to create a new session and stores the session_id
4. THE Session_Store SHALL provide an action `sendMessage(content)` that calls the Backend_API to send a user message
5. THE Session_Store SHALL provide an action `connectWebSocket()` that establishes the WebSocket connection and sets up event listeners
6. THE Session_Store SHALL provide an action `disconnectWebSocket()` that closes the WebSocket connection
7. THE Session_Store SHALL provide an action `handleWebSocketEvent(event)` that routes WebSocket events to the appropriate state updates
8. THE Session_Store SHALL provide an action `confirmAction(confirmed, feedback, modifications)` that sends the confirmation request to the Backend_API
9. THE Session_Store SHALL provide a getter `recentMessages` that returns the last 50 messages
10. WHEN any state property changes, Vue components using that state SHALL reactively update their display

---

### Requirement 13: Auth Store State Management

**User Story:** As a developer, I want a centralized authentication state store, so that components can check login status and access user information.

#### Acceptance Criteria

1. THE Auth_Store SHALL be a Pinia store defined in `stores/auth.ts`
2. THE Auth_Store SHALL maintain state properties: `token`, `userId`, `username`, `isAuthenticated`
3. THE Auth_Store SHALL provide an action `login(username, password)` that calls the Backend_API authentication endpoint and stores the JWT token
4. THE Auth_Store SHALL provide an action `logout()` that clears the token from state and localStorage
5. THE Auth_Store SHALL provide an action `loadTokenFromStorage()` that retrieves the JWT token from localStorage on app initialization
6. THE Auth_Store SHALL provide a getter `authHeader` that returns `{Authorization: "Bearer <token>"}` for use in API requests
7. WHEN the token is set or cleared, THE Auth_Store SHALL update the `isAuthenticated` property accordingly
8. WHEN the user logs out, THE Frontend_App SHALL redirect to the Login page

---

### Requirement 14: API Service Layer

**User Story:** As a developer, I want a centralized API service, so that I can make HTTP requests with consistent error handling and authentication headers.

#### Acceptance Criteria

1. THE Frontend_App SHALL define an API service module in `services/api.ts`
2. THE API service SHALL provide a function `createSession()` that sends POST `/api/v1/sessions` with the JWT token
3. THE API service SHALL provide a function `sendMessage(sessionId, message)` that sends POST `/api/v1/sessions/{sessionId}/messages` with the JWT token
4. THE API service SHALL provide a function `getSession(sessionId)` that sends GET `/api/v1/sessions/{sessionId}` with the JWT token
5. THE API service SHALL provide a function `confirmAction(sessionId, action)` that sends POST `/api/v1/sessions/{sessionId}/confirm` with the JWT token
6. THE API service SHALL provide a function `login(username, password)` that sends POST `/api/v1/auth/login`
7. WHEN any API request fails with a 401 status, THE API service SHALL clear the Auth_Store token and redirect to the Login page
8. WHEN any API request fails with a network error, THE API service SHALL throw an error with a user-friendly message
9. THE API service SHALL use the `fetch` API or a library like `axios` for HTTP requests

---

### Requirement 15: WebSocket Service Layer

**User Story:** As a developer, I want a WebSocket service, so that I can manage WebSocket connections with automatic reconnection logic.

#### Acceptance Criteria

1. THE Frontend_App SHALL define a WebSocket service module in `services/websocket.ts`
2. THE WebSocket service SHALL provide a function `connect(sessionId, token, onMessage, onError)` that establishes a WebSocket connection to `/ws/{sessionId}`
3. THE WebSocket service SHALL append the JWT token as a query parameter: `/ws/{sessionId}?token={token}`
4. WHEN the WebSocket connection opens, THE WebSocket service SHALL call a provided `onOpen` callback function
5. WHEN the WebSocket receives a message, THE WebSocket service SHALL parse the JSON and call the `onMessage` callback with the event object
6. IF the WebSocket connection closes unexpectedly (code !== 1000), THE WebSocket service SHALL attempt to reconnect up to 3 times
7. THE WebSocket service SHALL use exponential backoff for reconnection delays (1 second, 2 seconds, 4 seconds)
8. WHEN reconnection succeeds, THE WebSocket service SHALL call the `onOpen` callback again
9. IF reconnection fails after 3 attempts, THE WebSocket service SHALL call the `onError` callback with a failure message
10. THE WebSocket service SHALL provide a function `disconnect()` that closes the WebSocket connection gracefully (code 1000)
11. THE WebSocket service SHALL provide a function `send(message)` that sends a JSON-serialized message to the WebSocket server

---

### Requirement 16: Routing and Navigation

**User Story:** As a user, I want clear navigation between pages, so that I can move between the home page, login page, and chat interface.

#### Acceptance Criteria

1. THE Frontend_App SHALL define routes in `main.ts` or a separate router configuration file using Vue Router
2. THE Frontend_App SHALL define a route `/` that maps to the Home page component
3. THE Frontend_App SHALL define a route `/login` that maps to the Login page component
4. THE Frontend_App SHALL define a route `/chat/:sessionId?` that maps to the ChatView component, where sessionId is an optional route parameter
5. WHEN a user navigates to `/chat` without a sessionId parameter, THE Frontend_App SHALL call the Session_Store createSession action to create a new session and update the route to `/chat/:sessionId`
6. WHEN a user navigates to `/chat/:sessionId`, THE Frontend_App SHALL load the session from the Backend_API and establish the WebSocket connection
7. IF the Auth_Store isAuthenticated flag is false, THE Frontend_App SHALL redirect any route except `/login` to the Login page
8. THE Frontend_App SHALL use Vue Router navigation guards to enforce authentication checks

---

### Requirement 17: Home Page Component

**User Story:** As a user, I want a home page with an introduction and a clear call-to-action, so that I understand what the system does and can start a consultation easily.

#### Acceptance Criteria

1. THE Home page SHALL display a title "Legal AI Consultation System"
2. THE Home page SHALL display a brief description of the system's purpose (1-2 sentences)
3. THE Home page SHALL display a prominent "Start New Consultation" button using Element Plus `el-button` with type "primary"
4. WHEN the user clicks "Start New Consultation", THE Frontend_App SHALL navigate to the `/chat` route without a sessionId
5. THE Home page SHALL display the current username from Auth_Store in the top-right corner
6. THE Home page SHALL display a "Logout" button in the top-right corner

---

### Requirement 18: Desktop Browser Compatibility

**User Story:** As a user, I want the application to work on my desktop browser, so that I can access the system from my computer.

#### Acceptance Criteria

1. THE Frontend_App SHALL render correctly in Google Chrome version 90 or later
2. THE Frontend_App SHALL render correctly in Mozilla Firefox version 88 or later
3. THE Frontend_App SHALL render correctly in Microsoft Edge version 90 or later
4. THE Frontend_App SHALL render correctly in Safari version 14 or later on macOS
5. THE Frontend_App SHALL use CSS Flexbox or Grid for layout to ensure consistent rendering across browsers
6. THE Frontend_App SHALL NOT implement mobile-responsive design (viewport width < 768px is explicitly out of scope for MVP)

---

### Requirement 19: Error Handling and User Feedback

**User Story:** As a user, I want clear error messages when something goes wrong, so that I understand what happened and can take corrective action.

#### Acceptance Criteria

1. WHEN any API request fails, THE Frontend_App SHALL display an error notification using Element Plus `ElNotification` with type "error"
2. THE error notification SHALL display a user-friendly message (not raw error codes or stack traces)
3. WHEN the WebSocket connection fails and cannot reconnect, THE Frontend_App SHALL display a persistent error message at the top of the Chat View
4. WHEN the user submits an empty message, THE MessageInput SHALL display a validation error message below the input field
5. WHEN the Backend_API returns a validation error (400), THE Frontend_App SHALL display the specific validation error message from the response
6. THE Frontend_App SHALL log detailed error information to the browser console for debugging purposes
7. WHEN an unexpected error occurs in a Vue component, THE Frontend_App SHALL catch the error with a global error handler and display a generic error notification

---

### Requirement 20: Loading States and User Feedback

**User Story:** As a user, I want visual feedback when the system is working, so that I know my actions are being processed.

#### Acceptance Criteria

1. WHILE a session is being created, THE Home page "Start New Consultation" button SHALL display a loading spinner and disable the button
2. WHILE a message is being sent, THE MessageInput "Send" button SHALL display a loading spinner and disable the button
3. WHILE the Backend_API is processing a user message (processing flag is true), THE MessageList SHALL display a typing indicator animation
4. WHILE a confirmation action is being processed, THE ConfirmDialog buttons SHALL display loading spinners and be disabled
5. WHILE the WebSocket is connecting, THE Chat View header SHALL display a "Connecting..." status indicator
6. WHEN the WebSocket is connected, THE Chat View header SHALL display a "Connected" status indicator with a green icon
7. IF the WebSocket is disconnected, THE Chat View header SHALL display a "Disconnected" status indicator with a red icon
8. All loading indicators SHALL use Element Plus `el-loading` or custom CSS animations

---

## Explicitly Excluded from MVP (Phase 4)

The following features are **intentionally omitted** from Phase 4 and deferred to future phases:

### 1. Flow Visualization
- Visual representation of the consultation workflow graph
- Node highlighting to show current phase
- Progress bar or stepper component

### 2. Session History List
- Page displaying all previous consultation sessions
- Search and filter functionality for sessions
- Session deletion

### 3. Document Editor
- In-app editing of generated legal documents
- Rich text editing toolbar
- Save and export edited documents

### 4. Mobile Responsive Design
- Layouts optimized for viewport widths < 768px
- Touch gesture support
- Mobile-specific navigation patterns

### 5. Dark Mode
- User preference for dark/light theme
- Theme switcher component
- Dark mode color palette

### 6. Satisfaction Rating
- Post-consultation feedback form
- Star rating or thumbs up/down
- Feedback submission to backend

### 7. Advanced Authentication
- Single Sign-On (SSO) integration
- Social login (Google, GitHub, etc.)
- Multi-factor authentication (MFA)
- Password reset flow

### 8. Accessibility Enhancements
- Full ARIA labels for screen readers
- Keyboard-only navigation support
- High contrast mode

### 9. Internationalization (i18n)
- Multi-language support
- Language switcher
- Localized date/time formatting

### 10. Performance Optimizations
- Virtual scrolling for long message lists
- Code splitting and lazy loading
- Service worker for offline support

---

## Appendix: WebSocket Event Protocol Reference

This section documents the WebSocket event types that the Frontend_App must handle, as defined in Phase 3.

### Event Type: `connected`
```json
{
  "type": "connected",
  "session_id": "uuid",
  "phase": "intake",
  "message": "Welcome message"
}
```

### Event Type: `phase_change`
```json
{
  "type": "phase_change",
  "from": "intake",
  "to": "human_confirm",
  "data": {}
}
```

### Event Type: `message`
```json
{
  "type": "message",
  "content": "AI response text",
  "phase": "intake",
  "metadata": {}
}
```

### Event Type: `awaiting_confirm`
```json
{
  "type": "awaiting_confirm",
  "phase": "human_confirm",
  "data": {
    "structured_case": {},
    "actions": ["approve", "reject"],
    "message": "Please confirm..."
  }
}
```

### Event Type: `stream_start`
```json
{
  "type": "stream_start",
  "phase": "document_generation"
}
```

### Event Type: `stream`
```json
{
  "type": "stream",
  "content": "chunk of text"
}
```

### Event Type: `stream_end`
```json
{
  "type": "stream_end",
  "phase": "document_generation",
  "metadata": {"content_length": 1234}
}
```

### Event Type: `processing`
```json
{
  "type": "processing",
  "phase": "statute_retrieval",
  "message": "Searching statutes..."
}
```

### Event Type: `error`
```json
{
  "type": "error",
  "message": "Error description",
  "recoverable": true
}
```

---

## Appendix: Backend API Endpoints Reference

### POST `/api/v1/sessions`
**Request:**
```json
{
  "user_id": "optional-uuid",
  "auto_mode": false
}
```
**Response:**
```json
{
  "session_id": "uuid",
  "user_id": "uuid",
  "created_at": "ISO 8601 timestamp",
  "ws_url": "/ws/uuid"
}
```

### POST `/api/v1/sessions/{session_id}/messages`
**Request:**
```json
{
  "message": "User message text"
}
```
**Response:**
```json
{
  "session_id": "uuid",
  "current_phase": "intake",
  "messages": [],
  "data": {},
  "awaiting_action": "confirm_case"
}
```

### GET `/api/v1/sessions/{session_id}`
**Response:**
```json
{
  "session_id": "uuid",
  "user_id": "uuid",
  "current_phase": "intake",
  "created_at": "ISO 8601 timestamp",
  "updated_at": "ISO 8601 timestamp",
  "message_count": 10,
  "recent_messages": [],
  "state_data": {}
}
```

### POST `/api/v1/sessions/{session_id}/confirm`
**Request:**
```json
{
  "action_type": "case|statute|document",
  "confirmed": true,
  "feedback": "optional feedback text",
  "modifications": {"added": [], "removed": []}
}
```
**Response:**
```json
{
  "session_id": "uuid",
  "action_type": "case",
  "current_phase": "statute_retrieval",
  "messages": [],
  "data": {}
}
```

### GET `/api/v1/sessions?limit=20&offset=0`
**Response:**
```json
{
  "total": 100,
  "sessions": [
    {
      "session_id": "uuid",
      "user_id": "uuid",
      "is_guest": false,
      "current_phase": "intake",
      "intake_score": 85,
      "document_score": 0.95,
      "created_at": "ISO 8601 timestamp",
      "updated_at": "ISO 8601 timestamp"
    }
  ]
}
```

---

**Document Version:** 1.0  
**Created:** Phase 4 Requirements  
**Status:** Initial Draft  
**Maintained by:** Legal AI Agent Development Team
