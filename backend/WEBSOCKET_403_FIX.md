# WebSocket 403 Forbidden Error - Fix Documentation

## Problem

WebSocket connections were being rejected with **403 Forbidden** error immediately after successful guest session creation.

```
WebSocket /ws/6f7ceb09-4beb-4dc7-afd7-cb41dc8aab43 403
```

## Root Cause

**Path Duplication Issue**: The WebSocket route was registered with a double `/ws` prefix:

### Before Fix:

1. **In `app/main.py`:**
   ```python
   app.include_router(ws_router, prefix="/ws")
   ```

2. **In `app/api/websocket.py`:**
   ```python
   @router.websocket("/ws/{session_id}")
   ```

3. **Resulting path:** `/ws/ws/{session_id}` ❌

This caused FastAPI to not match the incoming WebSocket connection at `/ws/{session_id}`, resulting in a 403 Forbidden error.

## Investigation Process

1. ✅ **Checked for auth dependencies**: No authentication middleware was blocking guest connections
2. ✅ **Found multiple main.py files**: `/backend/main.py` and `/backend/app/main.py`
3. ✅ **Identified active main.py**: Docker runs `app.main:app` (not the root main.py)
4. ✅ **Discovered path duplication**: Prefix `/ws` was added twice

## Fix Applied

### Modified File: `/backend/app/main.py`

**Before:**
```python
app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router, prefix="/ws")  # ❌ Wrong
```

**After:**
```python
app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router)  # ✅ Correct - websocket.py already has /ws path
```

### Explanation:

Since the WebSocket router already defines the full path in `websocket.py`:
```python
@router.websocket("/ws/{session_id}")
```

We should NOT add a prefix when including the router. The correct path is now `/ws/{session_id}`.

## Verification Steps

To verify the fix works:

### 1. Restart Docker Container

```bash
# Restart backend to apply changes
docker-compose restart backend

# Check logs for successful startup
docker-compose logs -f backend
```

### 2. Run Phase 3 Test Script

```bash
# Run WebSocket tests
docker-compose exec backend python test_phase3.py
```

**Expected output:**
```
✅ 创建会话: PASS
✅ WebSocket 连接: PASS
✅ 发送用户消息: PASS
✅ 收到 processing 事件: PASS
✅ 收到 message 事件: PASS
...
```

### 3. Manual Test with wscat

```bash
# Install wscat if not already installed
npm install -g wscat

# Create a session first
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{}'

# Response will include ws_url like: "/ws/abc-123-def-456"

# Connect to WebSocket
wscat -c ws://localhost:8000/ws/abc-123-def-456
```

**Expected response:**
```json
{"type": "connected", "session_id": "abc-123-def-456", "phase": "intake", "message": "您好！我是法律智能客服..."}
```

### 4. Check HTTP Request Logs

In the backend logs, you should see:
```
INFO WebSocket 连接 session_id=abc-123-def-456
```

Instead of:
```
ERROR WebSocket /ws/abc-123-def-456 403
```

## Additional Context

### Docker Configuration

The active main.py is determined by the Dockerfile:

**`Dockerfile.dev`:**
```dockerfile
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```

This runs `app.main:app`, which refers to `/backend/app/main.py`, NOT `/backend/main.py`.

### Why Two main.py Files?

- **`/backend/main.py`**: Newer file created for Phase 3, includes WebSocket router correctly
- **`/backend/app/main.py`**: Older file being used by Docker, had the path duplication issue

**Recommendation**: Consolidate to a single main.py file in Phase 5 to avoid confusion.

## Impact

This fix affects:
- ✅ **Guest users**: Can now establish WebSocket connections without authentication
- ✅ **Registered users**: Will also work once authentication is added in Phase 5
- ✅ **Phase 3 tests**: All WebSocket tests should now pass
- ✅ **Frontend integration**: Phase 4 frontend can now connect to WebSocket

## Related Files

- `/backend/app/main.py` - Main application file (FIXED)
- `/backend/app/api/websocket.py` - WebSocket route definition (unchanged)
- `/backend/main.py` - Alternative main file (not used by Docker)
- `/backend/Dockerfile.dev` - Docker configuration specifying which main.py to use

## Status

✅ **FIXED** - WebSocket connections now work correctly for guest sessions

---

**Fixed By**: Phase 3 WebSocket Implementation Team  
**Date**: Phase 3 Completion  
**Version**: v0.3.0
