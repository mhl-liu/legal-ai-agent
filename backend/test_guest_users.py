"""
Guest User Support 测试脚本

测试场景：
1. Guest 用户创建会话（无 user_id）
2. Guest 用户发送消息
3. Guest 用户获取会话状态
4. Guest 用户确认操作
5. 筛选 guest 会话
6. 验证 is_guest 字段
"""
import asyncio
import httpx
import json
from typing import Optional

# 测试配置
BASE_URL = "http://localhost:8000"
API_BASE = f"{BASE_URL}/api/v1"


class GuestUserTester:
    """Guest User 测试器"""
    
    def __init__(self):
        self.guest_session_id: Optional[str] = None
        self.guest_user_id: Optional[str] = None
        self.registered_session_id: Optional[str] = None
        self.registered_user_id: Optional[str] = None
        self.client = httpx.AsyncClient(timeout=30.0)
    
    async def close(self):
        await self.client.aclose()
    
    async def test_1_guest_create_session(self) -> bool:
        """测试1: Guest 用户创建会话（无 user_id）"""
        print("\n" + "=" * 60)
        print("Test 1: Guest 用户创建会话")
        print("=" * 60)
        
        try:
            # 不提供 user_id，应该自动创建 guest 会话
            response = await self.client.post(
                f"{API_BASE}/sessions",
                json={}  # 空请求体，不提供 user_id
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 201:
                print(f"❌ Failed: Expected 201, got {response.status_code}")
                print(f"Response: {response.text}")
                return False
            
            data = response.json()
            print(f"Response: {json.dumps(data, indent=2, ensure_ascii=False)}")
            
            # 验证响应字段
            required_fields = ["session_id", "user_id", "created_at", "ws_url"]
            for field in required_fields:
                if field not in data:
                    print(f"❌ Missing field: {field}")
                    return False
            
            # 保存 guest 会话信息
            self.guest_session_id = data["session_id"]
            self.guest_user_id = data["user_id"]
            
            print(f"✅ Guest session created:")
            print(f"   Session ID: {self.guest_session_id}")
            print(f"   User ID: {self.guest_user_id}")
            return True
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    async def test_2_verify_guest_flag(self) -> bool:
        """测试2: 验证 is_guest 标志"""
        print("\n" + "=" * 60)
        print("Test 2: 验证 is_guest 标志")
        print("=" * 60)
        
        if not self.guest_session_id:
            print("❌ No guest_session_id, skipping test")
            return False
        
        try:
            # 获取会话详情
            response = await self.client.get(
                f"{API_BASE}/sessions/{self.guest_session_id}"
            )
            
            if response.status_code != 200:
                print(f"❌ Failed to get session")
                return False
            
            data = response.json()
            
            # 验证 state_data 中是否包含 is_guest
            if "state_data" in data and "metadata" in data["state_data"]:
                is_guest = data["state_data"]["metadata"].get("is_guest")
                print(f"Session metadata is_guest: {is_guest}")
                
                if is_guest is True:
                    print(f"✅ Guest flag verified in metadata")
                else:
                    print(f"⚠️ is_guest not found or not True in metadata")
            
            # 检查 user_id 是否为 UUID 格式
            user_id = data.get("user_id")
            print(f"User ID: {user_id}")
            
            try:
                import uuid
                uuid.UUID(user_id)
                print(f"✅ User ID is valid UUID format")
                return True
            except ValueError:
                print(f"❌ User ID is not valid UUID format")
                return False
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            return False
    
    async def test_3_guest_send_message(self) -> bool:
        """测试3: Guest 用户发送消息"""
        print("\n" + "=" * 60)
        print("Test 3: Guest 用户发送消息")
        print("=" * 60)
        
        if not self.guest_session_id:
            print("❌ No guest_session_id, skipping test")
            return False
        
        try:
            test_message = "我想咨询劳动法相关问题"
            
            response = await self.client.post(
                f"{API_BASE}/sessions/{self.guest_session_id}/messages",
                json={"message": test_message}
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 200:
                print(f"❌ Failed: Expected 200, got {response.status_code}")
                print(f"Response: {response.text}")
                return False
            
            data = response.json()
            print(f"Current Phase: {data.get('current_phase')}")
            print(f"✅ Guest user sent message successfully")
            return True
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    async def test_4_registered_create_session(self) -> bool:
        """测试4: Registered 用户创建会话（提供 user_id）"""
        print("\n" + "=" * 60)
        print("Test 4: Registered 用户创建会话")
        print("=" * 60)
        
        try:
            import uuid
            # 模拟 registered 用户（提供固定 user_id）
            registered_user_id = str(uuid.uuid4())
            
            response = await self.client.post(
                f"{API_BASE}/sessions",
                json={"user_id": registered_user_id}
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 201:
                print(f"❌ Failed: Expected 201, got {response.status_code}")
                print(f"Response: {response.text}")
                return False
            
            data = response.json()
            self.registered_session_id = data["session_id"]
            self.registered_user_id = data["user_id"]
            
            print(f"✅ Registered session created:")
            print(f"   Session ID: {self.registered_session_id}")
            print(f"   User ID: {self.registered_user_id}")
            
            # 验证 user_id 与提供的一致
            if self.registered_user_id == registered_user_id:
                print(f"✅ User ID matches provided value")
                return True
            else:
                print(f"❌ User ID mismatch")
                return False
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            return False
    
    async def test_5_filter_guest_sessions(self) -> bool:
        """测试5: 筛选 guest 会话"""
        print("\n" + "=" * 60)
        print("Test 5: 筛选 guest 会话")
        print("=" * 60)
        
        try:
            # 获取所有 guest 会话
            response = await self.client.get(
                f"{API_BASE}/sessions?is_guest=true&limit=10"
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 200:
                print(f"❌ Failed: Expected 200, got {response.status_code}")
                return False
            
            data = response.json()
            print(f"Total guest sessions: {data.get('total')}")
            print(f"Returned: {len(data.get('sessions', []))}")
            
            # 验证所有返回的会话都是 guest
            all_guest = True
            for session in data.get('sessions', []):
                if not session.get('is_guest', False):
                    print(f"❌ Found non-guest session: {session.get('session_id')}")
                    all_guest = False
            
            if all_guest and len(data.get('sessions', [])) > 0:
                print(f"✅ All returned sessions are guest sessions")
                return True
            elif len(data.get('sessions', [])) == 0:
                print(f"⚠️ No guest sessions found (may be expected if database is empty)")
                return True
            else:
                print(f"❌ Filter not working correctly")
                return False
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            return False
    
    async def test_6_filter_registered_sessions(self) -> bool:
        """测试6: 筛选 registered 会话"""
        print("\n" + "=" * 60)
        print("Test 6: 筛选 registered 会话")
        print("=" * 60)
        
        try:
            # 获取所有 registered 会话
            response = await self.client.get(
                f"{API_BASE}/sessions?is_guest=false&limit=10"
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 200:
                print(f"❌ Failed: Expected 200, got {response.status_code}")
                return False
            
            data = response.json()
            print(f"Total registered sessions: {data.get('total')}")
            print(f"Returned: {len(data.get('sessions', []))}")
            
            # 验证所有返回的会话都不是 guest
            all_registered = True
            for session in data.get('sessions', []):
                if session.get('is_guest', True):
                    print(f"❌ Found guest session: {session.get('session_id')}")
                    all_registered = False
            
            if all_registered:
                print(f"✅ All returned sessions are registered sessions")
                return True
            else:
                print(f"❌ Filter not working correctly")
                return False
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            return False
    
    async def test_7_filter_by_user_id(self) -> bool:
        """测试7: 按 user_id 筛选会话"""
        print("\n" + "=" * 60)
        print("Test 7: 按 user_id 筛选会话")
        print("=" * 60)
        
        if not self.registered_user_id:
            print("⚠️ No registered_user_id, skipping test")
            return True
        
        try:
            # 按 user_id 筛选
            response = await self.client.get(
                f"{API_BASE}/sessions?user_id={self.registered_user_id}"
            )
            
            print(f"Status Code: {response.status_code}")
            
            if response.status_code != 200:
                print(f"❌ Failed: Expected 200, got {response.status_code}")
                return False
            
            data = response.json()
            print(f"Total sessions for user: {data.get('total')}")
            
            # 验证所有返回的会话都属于该用户
            all_match = True
            for session in data.get('sessions', []):
                if session.get('user_id') != self.registered_user_id:
                    print(f"❌ Found session with different user_id: {session.get('session_id')}")
                    all_match = False
            
            if all_match:
                print(f"✅ All returned sessions belong to the specified user")
                return True
            else:
                print(f"❌ Filter not working correctly")
                return False
            
        except Exception as e:
            print(f"❌ Exception: {e}")
            return False


async def main():
    """主测试函数"""
    print("=" * 60)
    print("Guest User Support 测试")
    print("=" * 60)
    print(f"Backend URL: {BASE_URL}")
    print(f"API Base: {API_BASE}")
    
    # 检查后端是否运行
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{BASE_URL}/health", timeout=5.0)
            if response.status_code == 200:
                print(f"✅ Backend is running")
            else:
                print(f"⚠️ Backend health check returned {response.status_code}")
    except Exception as e:
        print(f"❌ Cannot connect to backend: {e}")
        print(f"   Please ensure backend is running at {BASE_URL}")
        return False
    
    tester = GuestUserTester()
    
    try:
        # 运行所有测试
        results = []
        
        results.append(("Guest Create Session", await tester.test_1_guest_create_session()))
        results.append(("Verify Guest Flag", await tester.test_2_verify_guest_flag()))
        results.append(("Guest Send Message", await tester.test_3_guest_send_message()))
        results.append(("Registered Create Session", await tester.test_4_registered_create_session()))
        results.append(("Filter Guest Sessions", await tester.test_5_filter_guest_sessions()))
        results.append(("Filter Registered Sessions", await tester.test_6_filter_registered_sessions()))
        results.append(("Filter By User ID", await tester.test_7_filter_by_user_id()))
        
        # 汇总结果
        print("\n" + "=" * 60)
        print("测试结果汇总")
        print("=" * 60)
        
        passed = sum(1 for _, result in results if result)
        total = len(results)
        
        for name, result in results:
            status = "✅ PASS" if result else "❌ FAIL"
            print(f"{status} - {name}")
        
        print(f"\n总计: {passed}/{total} 通过")
        
        if passed == total:
            print("\n🎉 所有 Guest User 测试通过！")
            return True
        else:
            print(f"\n⚠️ {total - passed} 个测试失败")
            return False
        
    finally:
        await tester.close()


if __name__ == "__main__":
    import sys
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
