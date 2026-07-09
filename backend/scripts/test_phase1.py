"""
Phase 1 测试脚本

测试数据库连接、模型创建和 Alembic 迁移
"""
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# 测试导入所有模型
try:
    from app.models import Base, User, Session, Message, Document, ConsultationSummary, TokenUsage
    print("✅ 所有模型导入成功")
    print(f"   - User")
    print(f"   - Session")
    print(f"   - Message")
    print(f"   - Document")
    print(f"   - ConsultationSummary")
    print(f"   - TokenUsage")
except Exception as e:
    print(f"❌ 模型导入失败: {e}")
    sys.exit(1)


async def test_database_connection():
    """测试数据库连接"""
    print("\n=== 测试数据库连接 ===")
    
    # 从环境变量读取数据库 URL
    import os
    database_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db")
    
    try:
        engine = create_async_engine(database_url, echo=True)
        
        async with engine.begin() as conn:
            # 测试简单查询
            result = await conn.execute(text("SELECT 1"))
            print(f"✅ 数据库连接成功: {result.scalar()}")
        
        await engine.dispose()
        return True
    except Exception as e:
        print(f"❌ 数据库连接失败: {e}")
        return False


async def test_create_tables():
    """测试表创建"""
    print("\n=== 测试表创建 ===")
    
    import os
    from sqlalchemy import text
    
    database_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db")
    
    try:
        engine = create_async_engine(database_url, echo=False)
        
        # 创建所有表
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        
        print("✅ 表创建成功")
        
        # 验证表是否存在
        async with engine.begin() as conn:
            result = await conn.execute(text("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public'
                ORDER BY table_name
            """))
            tables = [row[0] for row in result]
            
            expected_tables = ['users', 'sessions', 'messages', 'documents', 'consultation_summaries', 'token_usage_log']
            
            print(f"\n已创建的表:")
            for table in tables:
                status = "✅" if table in expected_tables else "⚠️"
                print(f"  {status} {table}")
            
            missing_tables = set(expected_tables) - set(tables)
            if missing_tables:
                print(f"\n❌ 缺失的表: {missing_tables}")
                return False
        
        await engine.dispose()
        return True
        
    except Exception as e:
        print(f"❌ 表创建失败: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_insert_data():
    """测试插入数据"""
    print("\n=== 测试数据插入 ===")
    
    import os
    import uuid
    from datetime import datetime
    
    database_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db")
    
    try:
        engine = create_async_engine(database_url, echo=False)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        
        async with async_session() as session:
            # 创建测试用户
            test_user = User(
                id=uuid.uuid4(),
                username="test_user",
                email="test@example.com",
                hashed_password="hashed_password_here",
                role="user",
                is_active=True
            )
            session.add(test_user)
            await session.commit()
            print(f"✅ 用户创建成功: {test_user.username}")
            
            # 创建测试会话
            session_id = f"test_session_{uuid.uuid4().hex[:8]}"
            test_session = Session(
                id=uuid.uuid4(),
                session_id=session_id,
                user_id=test_user.id,
                current_phase="intake",
                intake_score=75,
                document_score=0.0,
                session_metadata={"test": "data"}
            )
            session.add(test_session)
            await session.commit()
            print(f"✅ 会话创建成功: {test_session.session_id}")
            
            # 创建测试消息
            test_message = Message(
                id=uuid.uuid4(),
                session_id=session_id,
                role="user",
                content="这是测试消息",
                phase="intake"
            )
            session.add(test_message)
            await session.commit()
            print(f"✅ 消息创建成功: {test_message.id}")
            
            # 查询验证
            from sqlalchemy import select
            result = await session.execute(select(User).where(User.username == "test_user"))
            user = result.scalar_one_or_none()
            
            if user:
                print(f"✅ 数据查询成功: {user.username} (ID: {user.id})")
            else:
                print("❌ 数据查询失败")
                return False
        
        await engine.dispose()
        return True
        
    except Exception as e:
        print(f"❌ 数据插入失败: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """主测试函数"""
    print("=" * 60)
    print("Phase 1 数据持久化基础测试")
    print("=" * 60)
    
    # 测试 1: 数据库连接
    connection_ok = await test_database_connection()
    if not connection_ok:
        print("\n❌ 数据库连接失败，终止测试")
        return False
    
    # 测试 2: 表创建
    tables_ok = await test_create_tables()
    if not tables_ok:
        print("\n❌ 表创建失败，终止测试")
        return False
    
    # 测试 3: 数据插入
    insert_ok = await test_insert_data()
    if not insert_ok:
        print("\n❌ 数据插入失败，终止测试")
        return False
    
    print("\n" + "=" * 60)
    print("✅ Phase 1 所有测试通过！")
    print("=" * 60)
    return True


if __name__ == "__main__":
    from sqlalchemy import text
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
