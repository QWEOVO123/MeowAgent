from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


class Database:
    def __init__(self, url: str):
        self.engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")

        self.factory = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self):
        Base.metadata.create_all(self.engine)
        # create_all leaves existing SQLite tables unchanged.
        with self.engine.begin() as conn:
            mcp = {col[1] for col in conn.exec_driver_sql("PRAGMA table_info(mcp_connections)")}
            if mcp and "enabled" not in mcp:
                conn.exec_driver_sql("ALTER TABLE mcp_connections ADD COLUMN enabled BOOLEAN NOT NULL DEFAULT 1")
            fields = {col[1] for col in conn.exec_driver_sql("PRAGMA table_info(conversations)")}
            if fields and "access_mode" not in fields:
                conn.exec_driver_sql("ALTER TABLE conversations ADD COLUMN access_mode VARCHAR(16) NOT NULL DEFAULT 'workspace'")
            if fields and "workspace" not in fields:
                conn.exec_driver_sql("ALTER TABLE conversations ADD COLUMN workspace TEXT")
            columns = {col[1] for col in conn.exec_driver_sql("PRAGMA table_info(model_providers)")}
            if columns and "native_tool_search" not in columns:
                conn.exec_driver_sql(
                    "ALTER TABLE model_providers ADD COLUMN native_tool_search BOOLEAN NOT NULL DEFAULT 0"
                )

    @contextmanager
    def session(self):
        with self.factory.begin() as session:
            yield session
