"""Bounded connection reuse and one immutable published-batch cache per server."""
from contextlib import contextmanager
from threading import RLock
from time import monotonic

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def configure_connection(conn):
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.read_only = True
    with conn.pipeline():
        conn.execute("SET statement_timeout = '15s'")
        conn.execute("SET TIME ZONE 'Asia/Manila'")


class Connections:
    def __init__(self):
        self.lock = RLock()
        self.pool = None
        self.dsn = None

    @contextmanager
    def connection(self, dsn):
        with self.lock:
            if self.dsn != dsn or self.pool is None:
                self.close()
                self.pool = ConnectionPool(dsn, min_size=0, max_size=4, open=False,
                    timeout=12, reconnect_timeout=10, max_idle=300,
                    kwargs={'autocommit': True, 'connect_timeout': 10, 'row_factory': dict_row},
                    configure=configure_connection)
                self.dsn = dsn
                self.pool.open(wait=False)
            pool = self.pool
        with pool.connection() as conn:
            with conn.transaction():
                yield conn

    def close(self):
        with self.lock:
            if self.pool is not None:
                self.pool.close()
            self.pool = self.dsn = None


class PublicationCache:
    """The loader runs under a single-flight lock and publishes only on success."""
    def __init__(self, ttl=60, clock=monotonic):
        self.lock = RLock()
        self.ttl = ttl
        self.clock = clock
        self.clear()

    def clear(self):
        with self.lock:
            self.namespace = None
            self.payload = {}
            self.checked_at = None

    def get(self, namespace, section, loader, force=False):
        with self.lock:
            if namespace != self.namespace:
                self.clear()
                self.namespace = namespace
            fresh = self.checked_at is not None and self.clock() - self.checked_at < self.ttl
            if not force and fresh and section in self.payload:
                return self.payload
            # A fresh transaction validates the batch whenever a section is missing.
            # Existing sections may be reused only after the loader checks that batch.
            try:
                candidate = loader(self.payload, section)
            except Exception:
                self.checked_at = None
                raise
            self.payload = candidate
            self.checked_at = self.clock()
            return candidate

    def observe(self, namespace, meta):
        with self.lock:
            if namespace != self.namespace:
                return
            previous = self.payload.get('snapshot')
            if previous and previous['batch_id'] != meta['batch_id'] and meta['completed_at'] >= previous['completed_at']:
                self.payload = {}
                self.checked_at = None


connections = Connections()
publications = PublicationCache()


def close_runtime():
    connections.close()
    publications.clear()
