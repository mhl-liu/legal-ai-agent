"""
Phase 3 Test Script - WebSocket Real-Time Push

测试 WebSocket 实时推送功能：
1. WebSocket 连接/断开
2. phase_change 事件
3. awaiting_confirm 事件  
4. message 事件
5. 用户消息发送
6. 确认动作发送
7. 重连机制（3次重试）

运行方式：
    docker-compose exec backend python test_phase3.py
"""
import asyncio
import json
import websockets
import httpx
from datetime import datetime
from typing import Dict, List

# 配置
BASE_URL = "http://localhost:8000"
WS_URL = "ws://localhost:8000"

# 测试结果收集
test_results = []


def log_test(name: str, status: str, details: str = ""):
    """记录测试结果"""
    result = {
        "test": name,
        "status": status,
        "details": details,
        "timestamp": datetime.now().isoformat()
    }
    test_results.append(result)
    
    emoji = "✅" if status == "PASS" else "❌" if status == "FAIL" else "⏭️"
    print(f"{emoji} {name}: {status}")
    if details:
        print(f"   {details}")


async def test_1_create_session():
    """测试1: 创建会话"""
    print("\n" + "="*60)
    print("测试1: 创建会话（REST API）")
    print("="*60)
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BASE_URL}/api/v1/sessions",
                json={}
            )
            
            if response.status_code == 201:
                data = response.json()
                session_id = data.get("session_id")
                ws_url = data.get("ws_url")
                
                log_test(
                    "创建会话",
                    "PASS",
                    f"session_id={session_id}, ws_url={ws_url}"
                )
                return session_id
            else:
                log_test(
                    "创建会话",
                    "FAIL",
                    f"HTTP {response.status_code}: {response.text}"
                )
                return None
    except Exception as e:
        log_test("创建会话", "FAIL", str(e))
        return None


async def test_2_websocket_connection(session_id: str):
    """测试2: WebSocket 连接"""
    print("\n" + "="*60)
    print("测试2: WebSocket 连接与断开")
    print("="*60)
    
    try:
        async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
            # 等待连接确认消息
            message = await asyncio.wait_for(ws.recv(), timeout=5.0)
            data = json.loads(message)
            
            if data.get("type") == "connected":
                log_test(
                    "WebSocket 连接",
                    "PASS",
                    f"收到 connected 消息，phase={data.get('phase')}"
                )
                return True
            else:
                log_test(
                    "WebSocket 连接",
                    "FAIL",
                    f"未收到 connected 消息，收到: {data.get('type')}"
                )
                return False
    except asyncio.TimeoutError:
        log_test("WebSocket 连接", "FAIL", "连接超时")
        return False
    except Exception as e:
        log_test("WebSocket 连接", "FAIL", str(e))
        return False


async def test_3_send_message_and_receive_events(session_id: str):
    """测试3: 发送消息并接收事件"""
    print("\n" + "="*60)
    print("测试3: 发送用户消息并接收实时事件")
    print("="*60)
    
    received_events = []
    
    try:
        async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
            # 跳过连接消息
            await ws.recv()
            
            # 发送用户消息
            user_message = {
                "type": "message",
                "content": "我想咨询一个劳动纠纷，公司拖欠我三个月工资"
            }
            await ws.send(json.dumps(user_message))
            log_test("发送用户消息", "PASS", user_message["content"])
            
            # 接收服务器响应（最多15秒）
            timeout_time = asyncio.get_event_loop().time() + 15.0
            
            while asyncio.get_event_loop().time() < timeout_time:
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=2.0)
                    data = json.loads(message)
                    event_type = data.get("type")
                    
                    received_events.append(event_type)
                    
                    if event_type == "processing":
                        log_test(
                            "收到 processing 事件",
                            "PASS",
                            f"phase={data.get('phase')}, message={data.get('message')}"
                        )
                    elif event_type == "message":
                        log_test(
                            "收到 message 事件",
                            "PASS",
                            f"phase={data.get('phase')}, content_length={len(data.get('content', ''))}"
                        )
                    elif event_type == "phase_change":
                        log_test(
                            "收到 phase_change 事件",
                            "PASS",
                            f"from={data.get('from')} → to={data.get('to')}"
                        )
                    elif event_type == "awaiting_confirm":
                        log_test(
                            "收到 awaiting_confirm 事件",
                            "PASS",
                            f"phase={data.get('phase')}"
                        )
                        break  # 收到确认请求，停止接收
                    elif event_type == "error":
                        log_test(
                            "收到 error 事件",
                            "FAIL",
                            data.get("message")
                        )
                        break
                    
                except asyncio.TimeoutError:
                    # 2秒内没有新消息，继续等待
                    continue
                except Exception as e:
                    log_test("接收消息异常", "FAIL", str(e))
                    break
            
            # 验证必须的事件类型
            if "processing" in received_events:
                log_test("验证事件完整性", "PASS", f"共收到 {len(received_events)} 个事件")
            else:
                log_test("验证事件完整性", "FAIL", f"缺少 processing 事件")
            
            return len(received_events) > 0
            
    except Exception as e:
        log_test("发送消息测试", "FAIL", str(e))
        return False


async def test_4_confirm_action(session_id: str):
    """测试4: 发送确认动作"""
    print("\n" + "="*60)
    print("测试4: 发送确认动作")
    print("="*60)
    
    try:
        async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
            # 跳过连接消息
            await ws.recv()
            
            # 发送确认动作
            confirm_message = {
                "type": "confirm",
                "action": "approve",
                "data": {}
            }
            await ws.send(json.dumps(confirm_message))
            log_test("发送确认动作", "PASS", "action=approve")
            
            # 等待响应
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=5.0)
                data = json.loads(message)
                log_test(
                    "收到确认响应",
                    "PASS",
                    f"type={data.get('type')}"
                )
                return True
            except asyncio.TimeoutError:
                log_test("收到确认响应", "FAIL", "超时")
                return False
                
    except Exception as e:
        log_test("确认动作测试", "FAIL", str(e))
        return False


async def test_5_ping_pong():
    """测试5: Ping-Pong 心跳"""
    print("\n" + "="*60)
    print("测试5: Ping-Pong 心跳机制")
    print("="*60)
    
    # 创建临时会话
    session_id = await test_1_create_session()
    if not session_id:
        log_test("Ping-Pong 测试", "SKIP", "无法创建会话")
        return False
    
    try:
        async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
            # 跳过连接消息
            await ws.recv()
            
            # 发送 ping
            await ws.send(json.dumps({"type": "ping"}))
            
            # 等待 pong
            message = await asyncio.wait_for(ws.recv(), timeout=3.0)
            data = json.loads(message)
            
            if data.get("type") == "pong":
                log_test("Ping-Pong", "PASS", "收到 pong 响应")
                return True
            else:
                log_test("Ping-Pong", "FAIL", f"收到 {data.get('type')} 而非 pong")
                return False
                
    except asyncio.TimeoutError:
        log_test("Ping-Pong", "FAIL", "超时")
        return False
    except Exception as e:
        log_test("Ping-Pong", "FAIL", str(e))
        return False


async def test_6_reconnection():
    """测试6: 重连机制（客户端重试）"""
    print("\n" + "="*60)
    print("测试6: 重连机制（模拟断线重连）")
    print("="*60)
    
    # 创建会话
    session_id = await test_1_create_session()
    if not session_id:
        log_test("重连测试", "SKIP", "无法创建会话")
        return False
    
    try:
        # 第一次连接
        async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
            await ws.recv()  # 跳过连接消息
            log_test("首次连接", "PASS", "连接成功")
        
        # 模拟断线后重连
        await asyncio.sleep(0.5)
        
        retry_count = 0
        max_retries = 3
        
        while retry_count < max_retries:
            try:
                async with websockets.connect(f"{WS_URL}/ws/{session_id}") as ws:
                    message = await asyncio.wait_for(ws.recv(), timeout=3.0)
                    data = json.loads(message)
                    
                    if data.get("type") == "connected":
                        log_test(
                            f"重连尝试 {retry_count + 1}/{max_retries}",
                            "PASS",
                            f"重连成功，phase={data.get('phase')}"
                        )
                        return True
                    
            except Exception as e:
                retry_count += 1
                log_test(
                    f"重连尝试 {retry_count}/{max_retries}",
                    "FAIL" if retry_count >= max_retries else "RETRY",
                    str(e)
                )
                await asyncio.sleep(1.0)
        
        return False
        
    except Exception as e:
        log_test("重连测试", "FAIL", str(e))
        return False


async def main():
    """主测试流程"""
    print("\n" + "="*60)
    print("Phase 3 - WebSocket Real-Time Push 测试")
    print("="*60)
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 创建一个持久会话用于多个测试
    session_id = await test_1_create_session()
    
    if not session_id:
        print("\n❌ 无法创建会话，测试中止")
        return
    
    # 执行测试套件
    await test_2_websocket_connection(session_id)
    await test_3_send_message_and_receive_events(session_id)
    await test_4_confirm_action(session_id)
    await test_5_ping_pong()
    await test_6_reconnection()
    
    # 统计结果
    print("\n" + "="*60)
    print("测试总结")
    print("="*60)
    
    pass_count = sum(1 for r in test_results if r["status"] == "PASS")
    fail_count = sum(1 for r in test_results if r["status"] == "FAIL")
    skip_count = sum(1 for r in test_results if r["status"] == "SKIP")
    total_count = len(test_results)
    
    print(f"总计: {total_count} 个测试")
    print(f"✅ 通过: {pass_count}")
    print(f"❌ 失败: {fail_count}")
    print(f"⏭️  跳过: {skip_count}")
    print(f"成功率: {pass_count/total_count*100:.1f}%")
    
    print(f"\n结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 详细结果（JSON 格式）
    print("\n" + "="*60)
    print("详细结果（JSON）")
    print("="*60)
    print(json.dumps(test_results, indent=2, ensure_ascii=False))
    
    # 返回退出码
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
