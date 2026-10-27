"""Process-wide wiring for tasks: settings, database, storage, job app."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from procrastinate import App
from sqlalchemy.ext.asyncio import AsyncSession

from sealpod_core.config import Settings, get_settings
from sealpod_core.db import Database, get_database
from sealpod_core.jobs import get_app
from sealpod_core.services import outbox
from sealpod_core.storage import Storage, get_storage


class Runtime:
    def __init__(self) -> None:
        self._settings: Settings | None = None
        self._db: Database | None = None
        self._storage: Storage | None = None
        self._app: App | None = None

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = get_settings()
        return self._settings

    @property
    def db(self) -> Database:
        if self._db is None:
            self._db = get_database()
        return self._db

    @property
    def storage(self) -> Storage:
        if self._storage is None:
            self._storage = get_storage()
        return self._storage

    @property
    def app(self) -> App:
        if self._app is None:
            self._app = get_app()
        return self._app

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.db.session() as session:
            yield session

    async def commit(self, session: AsyncSession) -> None:
        """Commit, then defer whatever the services queued."""
        await session.commit()
        await outbox.flush(session, self.app)

    def reset(
        self,
        *,
        settings: Settings | None = None,
        db: Database | None = None,
        storage: Storage | None = None,
        app: App | None = None,
    ) -> None:
        self._settings, self._db, self._storage, self._app = settings, db, storage, app


runtime = Runtime()
