"""Нагрузочный тест TaskTracker: N потоков в течение T секунд через Ingress (HTTPS).

python load/loadtest.py --threads 30 --duration 180
"""
import argparse
import json
import random
import ssl
import threading
import time
import urllib.request
from collections import Counter

BASE = "https://taskapp.127.0.0.2.nip.io"
CTX = ssl._create_unverified_context()  # сертификат выдан собственным CA стенда


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=10) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return 0


def worker(stop, stats, lat, lock, wid):
    owner = f"load{wid % 5}@test.kz"
    while time.time() < stop:
        t0 = time.perf_counter()
        roll = random.random()
        if roll < 0.35:
            st = call("POST", "/api/tasks", {"owner": owner, "title": f"Нагрузка {random.randint(1, 10**6)}",
                                              "priority": random.choice(["low", "medium", "high"])})
        elif roll < 0.85:
            st = call("GET", f"/api/tasks?owner={owner}")
        elif roll < 0.95:
            st = call("GET", "/")
        else:
            st = call("POST", "/api/tasks", {"title": ""})  # ожидаемая ошибка 400
        with lock:
            stats[st] += 1
            lat.append(time.perf_counter() - t0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=30)
    ap.add_argument("--duration", type=int, default=180)
    a = ap.parse_args()
    stats, lat, lock = Counter(), [], threading.Lock()
    stop = time.time() + a.duration
    print(f"Нагрузка: {a.threads} потоков, {a.duration} с -> {BASE}")
    th = [threading.Thread(target=worker, args=(stop, stats, lat, lock, i)) for i in range(a.threads)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    total = sum(stats.values())
    lat.sort()
    p = lambda q: lat[int(len(lat) * q) - 1] * 1000 if lat else 0  # noqa: E731
    print(f"Всего запросов: {total}, RPS: {total / a.duration:.1f}")
    print("Коды ответов:", dict(sorted(stats.items())))
    print(f"Задержка: p50={p(0.5):.0f} мс, p95={p(0.95):.0f} мс, p99={p(0.99):.0f} мс")


if __name__ == "__main__":
    main()
