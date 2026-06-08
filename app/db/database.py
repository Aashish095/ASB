from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import declarative_base

from app.core.config import settings
from app.core.logging import logger

Base = declarative_base()
print("database -> ", settings.database_url)
engine = create_async_engine(
    settings.database_url,
    echo=False,
    poolclass=NullPool,
    connect_args={
        'server_settings': {
            'application_name': 'scheme-builder-code'
        },
        "timeout": 30,
        'command_timeout': 60
    }
)

#create async session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

async def get_db_session():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Initialize database connection."""
    try:
        from app.db.models import ProcessRun, ProcessStep, StepData, Scheme  # noqa: F401

        async with engine.begin() as conn:
            logger.info("Tables: %s", list(Base.metadata.tables.keys()))
            await conn.run_sync(Base.metadata.create_all)
            logger.info("Database tables initialized")
    except Exception as e:
        logger.error("Database initialization failed: %s", e)
        raise


async def close_db():
    """Closed db connection"""
    await engine.dispose()
    logger.info("Database connection closed")
