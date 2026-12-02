"""Time read-only dashboard requests without printing records or credentials."""
from time import perf_counter
from fastapi.testclient import TestClient
from spartment.dashboard.app import app
from spartment.dashboard.runtime import connections


def main():
    cases = [
        ('metadata', '/api/snapshot'),
        ('dashboard cold', '/api/dashboard'),
        ('dashboard repeat', '/api/dashboard'),
        ('filter quarterly', '/api/dashboard?grain=quarterly'),
        ('catalog', '/api/datasets'),
        ('billing rows', '/api/datasets/fact_billing/rows'),
        ('metadata repeat', '/api/snapshot'),
        ('forced refresh', '/api/snapshot?refresh=true'),
        ('dashboard after refresh', '/api/dashboard'),
    ]
    with TestClient(app) as client:
        for label, path in cases:
            start = perf_counter()
            result = client.get(path)
            elapsed = perf_counter() - start
            print(f'{label}: HTTP {result.status_code}, {elapsed:.3f} seconds', flush=True)
            if result.status_code != 200:
                raise RuntimeError(result.json().get('detail', 'Benchmark request failed.'))
        stats = connections.pool.get_stats()
        print('Database connections opened:', stats.get('connections_num', 0))


if __name__ == '__main__':
    main()
