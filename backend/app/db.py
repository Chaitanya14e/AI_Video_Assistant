from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING
from .config import settings


class DatabaseManager:
    client: AsyncIOMotorClient | None = None
    db: AsyncIOMotorDatabase | None = None

    async def connect(self) -> None:
        if self.client is None:
            self.client = AsyncIOMotorClient(
                settings.MONGODB_URI,
                serverSelectionTimeoutMS=10000,
            )
            self.db = self.client[settings.MONGODB_DB_NAME]
            await self.ensure_indexes()

    async def ensure_indexes(self) -> None:
        if self.db is None:
            return
        await self.db.videos.create_index([("created_at", DESCENDING)])
        await self.db.chunks.create_index([("video_id", ASCENDING), ("chunk_index", ASCENDING)])
        await self.db.chat_messages.create_index([("video_id", ASCENDING), ("created_at", ASCENDING)])

    async def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None
            self.db = None

    def get_db(self) -> AsyncIOMotorDatabase:
        if self.db is None:
            raise RuntimeError("Database is not initialized")
        return self.db


db_manager = DatabaseManager()
