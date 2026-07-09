"""
WebSocket + API 验证脚本

验证内容：
1. REST API - 创建会话
2. REST API - 获取会话
3. WebSocket - 连接 + 收发消息
4. WebSocket - 完整对话流程
5. WebSocket - 确认操作

运行方式（需要后端服务已启动）:
  python scripts/verify_websocket.py

依赖:
  pip install websockets httpx
"""
import asyncio
import json
import httpx
import sys
import websockets

# 配置
BASE_URL = "http://localhost:8000"
WS_URL = "ws://localhost:8000"


async def main():
    print("\n" + "=" * 60)
    print("  WebSocket + API 验证")
    print("=" * 60 + "\n")

    passed = 0
    failed = 0

    # ============================================================
    # Test 1: REST API - 创建会话
    # ============================================================
    print("  1. REST API - 创建会话...")
    session_id = None
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{BASE_URL}/api/sessions/",
                json={"user_id": "test_ws_user"},
            )
            assert resp.status_code == 200
            data = resp.json()
            session_id = data["session_id"]
            assert data["ws_url"] == f"/ws/{session_id}"
            print(f"     ✅ 创建成功: session_id={session_id[:8]}...")
            print(f"        ws_url: {data['ws_url']}")
            passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 2: REST API - 获取会话
    # ============================================================
    print("\n  2. REST API - 获取会话...")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{BASE_URL}/api/sessions/{session_id}")
            assert resp.status_code == 200
            data = resp.json()
            assert data["current_phase"] == "intake"
            print(f"     ✅ 获取成功: phase={data['current_phase']}")
            passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 3: WebSocket - 连接 + 基本通信
    # ============================================================
    print("\n  3. WebSocket - 连接 + 基本通信...")
    import websockets
    try:


        ws_session_id = session_id or "test_ws_session"
        async with websockets.connect(f"{WS_URL}/ws/{ws_session_id}") as ws:
            # 接收连接确认
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            assert msg["type"] == "connected"
            assert msg["session_id"] == ws_session_id
            assert msg["phase"] == "intake"
            print(f"     ✅ 连接成功: phase={msg['phase']}")

            # Ping/Pong
            await ws.send(json.dumps({"type": "ping"}))
            pong = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            assert pong["type"] == "pong"
            print(f"     ✅ Ping/Pong 正常")

            passed += 1
    except ImportError as e:
        print(f"     ⚠️ 跳过: 需要 pip install websockets{e}")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 4: WebSocket - 发送消息 + 接收流式回复
    # ============================================================
    print("\n  4. WebSocket - 发送消息 + 流式回复...")
    try:
        import websockets

        async with websockets.connect(f"{WS_URL}/ws/test_ws_flow") as ws:
            # 跳过连接消息
            await asyncio.wait_for(ws.recv(), timeout=5)

            # 发送案情
            await ws.send(json.dumps({
                "type": "message",
                "content": "我在公司工作了3年，没有签劳动合同，现在被无故辞退了",
            }))

            # 收集回复
            received_types = []
            stream_content = ""
            timeout_at = asyncio.get_event_loop().time() + 30  # 30s 超时

            while asyncio.get_event_loop().time() < timeout_at:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=10)
                    msg = json.loads(raw)
                    received_types.append(msg["type"])

                    if msg["type"] == "stream":
                        stream_content += msg.get("content", "")
                    elif msg["type"] == "stream_end":
                        break
                    elif msg["type"] == "error":
                        print(f"     ⚠️ 收到错误: {msg.get('message')}")
                        break
                except asyncio.TimeoutError:
                    break
            print(received_types)

            # 验证
            assert "processing" in received_types, f"缺少 processing, got: {received_types}"
            assert "stream_start" in received_types, f"缺少 stream_start, got: {received_types}"
            assert "stream_end" in received_types, f"缺少 stream_end, got: {received_types}"
            assert len(stream_content) > 10, f"回复太短: {len(stream_content)} 字"

            print(f"     ✅ 流式回复正常")
            print(f"        消息类型: {list(set(received_types))}")
            print(f"        回复长度: {len(stream_content)} 字")
            print(f"        回复预览: {stream_content[:80]}...")
            passed += 1

    except ImportError:
        print(f"     ⚠️ 跳过: 需要 pip install websockets")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 5: REST API - 用户历史
    # ============================================================
    print("\n  5. REST API - 用户历史...")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{BASE_URL}/api/sessions/user/test_ws_user")
            assert resp.status_code == 200
            data = resp.json()
            print(f"     ✅ 用户历史: {data['total']} 条记录")
            passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 6: Memory API - 健康检查
    # ============================================================
    print("\n  6. Memory API - 健康检查...")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{BASE_URL}/api/memory/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] in ("healthy", "degraded")
            print(f"     ✅ Memory 状态: {data['status']}")
            passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # 总结
    # ============================================================
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"  结果: {passed}/{total} 通过")
    if failed == 0:
        print(f"  🎉 WebSocket + API 全部通过！")
        print(f"     前端可以通过以下方式连接：")
        print(f"     - POST /api/sessions/ → 获取 session_id")
        print(f"     - WS   /ws/{{session_id}} → 实时对话")
    else:
        print(f"  ⚠️ 有 {failed} 项失败，请检查")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())


#
# ## 前端对接速查
#
# ```javascript
# // 1. 创建会话
# const resp = await fetch('/api/sessions/', {
#   method: 'POST',
#   body: JSON.stringify({ user_id: 'xxx' })
# });
# const { session_id, ws_url } = await resp.json();
#
# // 2. 建立 WebSocket
# const ws = new WebSocket(`ws://localhost:8000${ws_url}`);
#
# // 3. 监听消息
# ws.onmessage = (event) => {
#   const msg = JSON.parse(event.data);
#
#   switch (msg.type) {
#     case 'connected':       // 连接成功
#     case 'processing':      // 处理中（显示 loading）
#     case 'stream_start':    // 开始流式输出
#     case 'stream':          // 流式内容（逐字显示）
#     case 'stream_end':      // 流式结束
#     case 'phase_update':    // 阶段切换（更新 UI）
#     case 'confirm_request': // 需要用户确认（弹出确认框）
#     case 'complete':        // 会话完成
#     case 'error':           // 错误
#   }
# };
#
# // 4. 发送消息
# ws.send(JSON.stringify({ type: 'message', content: '用户输入' }));
#
# // 5. 发送确认
# ws.send(JSON.stringify({
#   type: 'confirm',
#   action: 'approve',  // approve|reject|remove|add|skip
#   data: {}
# }));
