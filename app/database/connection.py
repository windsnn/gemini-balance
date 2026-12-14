"""
数据库连接池模块
"""
import ssl
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote_plus
from databases import Database
from sqlalchemy import create_engine, MetaData
from sqlalchemy.ext.declarative import declarative_base

from app.config.config import settings
from app.log.logger import get_database_logger

logger = get_database_logger()


def create_mysql_ssl_context(app_settings: Any) -> Optional[ssl.SSLContext]:
    """
    根据配置构建 MySQL TLS/SSL 上下文。
    TiDB Cloud Starter 等云数据库要求公网连接使用 TLS 1.2+ 加密。
    """
    if not getattr(app_settings, "MYSQL_SSL", False):
        return None

    ca_file = (getattr(app_settings, "MYSQL_SSL_CA", "") or "").strip()
    verify_cert = getattr(app_settings, "MYSQL_SSL_VERIFY_CERT", True)

    if ca_file:
        ctx = ssl.create_default_context(cafile=ca_file)
    else:
        ctx = ssl.create_default_context()
        # 若运行环境缺少系统 CA 根证书，尝试回退到 certifi 证书包
        if not ctx.get_ca_certs():
            try:
                import certifi

                ctx.load_verify_locations(cafile=certifi.where())
            except Exception:
                pass

    ctx.minimum_version = ssl.TLSVersion.TLSv1_2

    if not verify_cert:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    return ctx


def build_database_url(app_settings: Any) -> str:
    """根据配置构建 SQLAlchemy / databases 连接 URL"""
    if app_settings.DATABASE_TYPE == "sqlite":
        data_dir = Path("data")
        data_dir.mkdir(exist_ok=True)
        db_path = data_dir / app_settings.SQLITE_DATABASE
        return f"sqlite:///{db_path}"
    elif app_settings.DATABASE_TYPE == "mysql":
        if app_settings.MYSQL_SOCKET:
            return (
                f"mysql+pymysql://{app_settings.MYSQL_USER}:{quote_plus(app_settings.MYSQL_PASSWORD)}"
                f"@/{app_settings.MYSQL_DATABASE}?unix_socket={app_settings.MYSQL_SOCKET}"
            )
        return (
            f"mysql+pymysql://{app_settings.MYSQL_USER}:{quote_plus(app_settings.MYSQL_PASSWORD)}"
            f"@{app_settings.MYSQL_HOST}:{app_settings.MYSQL_PORT}/{app_settings.MYSQL_DATABASE}"
        )
    else:
        raise ValueError("Unsupported database type. Please set DATABASE_TYPE to 'sqlite' or 'mysql'.")


def get_mysql_engine_kwargs(app_settings: Any) -> Dict[str, Any]:
    """构建同步 SQLAlchemy Engine 的连接参数"""
    kwargs: Dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_recycle": getattr(app_settings, "MYSQL_POOL_RECYCLE", 240),
    }
    ssl_ctx = create_mysql_ssl_context(app_settings)
    if ssl_ctx is not None:
        kwargs["connect_args"] = {"ssl": ssl_ctx}
    return kwargs


def get_async_database_kwargs(app_settings: Any) -> Dict[str, Any]:
    """构建异步 databases.Database 连接池参数"""
    kwargs: Dict[str, Any] = {
        "min_size": getattr(app_settings, "MYSQL_POOL_MIN_SIZE", 1),
        "max_size": getattr(app_settings, "MYSQL_POOL_MAX_SIZE", 20),
        "pool_recycle": getattr(app_settings, "MYSQL_POOL_RECYCLE", 240),
    }
    ssl_ctx = create_mysql_ssl_context(app_settings)
    if ssl_ctx is not None:
        kwargs["ssl"] = ssl_ctx
    return kwargs


# 数据库URL
DATABASE_URL = build_database_url(settings)

# 创建数据库引擎
# pool_pre_ping=True: 在从连接池获取连接前执行简单的 "ping" 测试，确保连接有效
if settings.DATABASE_TYPE == "sqlite":
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    engine = create_engine(DATABASE_URL, **get_mysql_engine_kwargs(settings))

# 创建元数据对象
metadata = MetaData()

# 创建基类
Base = declarative_base(metadata=metadata)

# 创建数据库连接池，并配置连接池参数，在sqlite中不使用连接池
# pool_recycle 默认 240 秒（4 分钟），小于 TiDB Cloud 公网端点 340 秒及常见云库空闲超时阈值
if settings.DATABASE_TYPE == "sqlite":
    database = Database(DATABASE_URL)
else:
    database = Database(DATABASE_URL, **get_async_database_kwargs(settings))

async def connect_to_db():
    """
    连接到数据库
    """
    try:
        await database.connect()
        logger.info(f"Connected to {settings.DATABASE_TYPE}")
    except Exception as e:
        logger.error(f"Failed to connect to database: {str(e)}")
        raise


async def disconnect_from_db():
    """
    断开数据库连接
    """
    try:
        await database.disconnect()
        logger.info(f"Disconnected from {settings.DATABASE_TYPE}")
    except Exception as e:
        logger.error(f"Failed to disconnect from database: {str(e)}")
