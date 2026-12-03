"""Веб-приложение TaskTracker: HTML-интерфейс, JSON API, health-проверки и метрики Prometheus."""
import os
import socket
import time

import redis
from flask import Flask, g, jsonify, redirect, render_template_string, request, session, url_for
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from app.store import AuthError, TaskStore, ValidationError

VERSION = os.environ.get("APP_VERSION", "dev")
POD = socket.gethostname()

REQUESTS = Counter("taskapp_http_requests_total", "HTTP-запросы", ["method", "endpoint", "status"])
LATENCY = Histogram("taskapp_http_request_duration_seconds", "Время обработки запроса", ["endpoint"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))
TASKS_CREATED = Counter("taskapp_tasks_created_total", "Созданные задачи")
INFO = Gauge("taskapp_info", "Версия приложения", ["version", "pod"])
INFO.labels(VERSION, POD).set(1)

PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>TaskTracker</title>
<style>
 body{font-family:Segoe UI,Arial,sans-serif;background:#f3f5f9;margin:0;color:#1f2937}
 header{background:#2f5bea;color:#fff;padding:14px 28px;display:flex;justify-content:space-between;align-items:center}
 header b{font-size:20px} .meta{font-size:13px;opacity:.9}
 main{max-width:860px;margin:24px auto;background:#fff;padding:24px 28px;border-radius:10px;box-shadow:0 2px 10px #0001}
 input,select{padding:8px;border:1px solid #cbd5e1;border-radius:6px;margin:4px 6px 4px 0}
 button{padding:8px 14px;border:0;border-radius:6px;background:#2f5bea;color:#fff;cursor:pointer}
 table{width:100%;border-collapse:collapse;margin-top:14px} td,th{padding:8px;border-bottom:1px solid #e5e7eb;text-align:left}
 .done{color:#16a34a;font-weight:600}.todo{color:#d97706;font-weight:600}
 .err{background:#fee2e2;color:#991b1b;padding:8px 12px;border-radius:6px}
 .stats{display:flex;gap:14px;margin:10px 0}.stats div{background:#eef2ff;padding:10px 14px;border-radius:8px}
 footer{text-align:center;color:#6b7280;font-size:13px;margin:10px}
</style></head><body>
<header><b>TaskTracker</b><span class="meta">версия <b id="version">{{ version }}</b> · под <b id="pod">{{ pod }}</b>
{% if user %} · {{ user }} · <a style="color:#fff" href="/logout">Выход</a>{% endif %}</span></header>
<main>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
{% if not user %}
 <h2>Вход / регистрация</h2>
 <form method="post" action="/auth">
  <input name="email" id="email" placeholder="E-mail">
  <input name="password" id="password" type="password" placeholder="Пароль">
  <button name="action" value="login">Войти</button>
  <button name="action" value="register">Регистрация</button>
 </form>
{% else %}
 <h2>Мои задачи</h2>
 <div class="stats"><div>Всего: <b>{{ stats.total }}</b></div><div>Выполнено: <b>{{ stats.done }}</b></div>
 <div>Прогресс: <b>{{ stats.percent_done }}%</b></div></div>
 <form method="post" action="/add">
  <input name="title" placeholder="Название задачи">
  <select name="priority"><option>low</option><option selected>medium</option><option>high</option><option>critical</option></select>
  <input name="deadline" type="date"><button>Добавить</button>
 </form>
 <form method="get" action="/"><input name="q" value="{{ q }}" placeholder="Поиск"><button>Найти</button></form>
 <table><tr><th>#</th><th>Название</th><th>Приоритет</th><th>Срок</th><th>Статус</th><th></th></tr>
 {% for t in tasks %}<tr><td>{{ t.id }}</td><td>{{ t.title }}</td><td>{{ t.priority }}</td><td>{{ t.deadline or "—" }}</td>
 <td class="{{ t.status }}">{{ "выполнена" if t.status=="done" else "в работе" }}</td>
 <td>{% if t.status!="done" %}<a href="/done/{{ t.id }}">✓</a>{% endif %} <a href="/delete/{{ t.id }}">✕</a></td></tr>{% endfor %}
 </table>
{% endif %}
</main><footer>Kubernetes · Terraform · GitHub Actions · Prometheus · Grafana</footer></body></html>"""


def make_redis():
    return redis.Redis(host=os.environ.get("REDIS_HOST", "localhost"), port=int(os.environ.get("REDIS_PORT", 6379)),
                       password=os.environ.get("REDIS_PASSWORD") or None, decode_responses=True,
                       socket_timeout=2, socket_connect_timeout=2)


def create_app(redis_client=None) -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret")
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1")
    r = redis_client or make_redis()
    store = TaskStore(r)

    @app.before_request
    def _start():
        g.t0 = time.perf_counter()

    @app.after_request
    def _metrics(resp):
        endpoint = request.url_rule.rule if request.url_rule else "unknown"
        if endpoint != "/metrics":
            LATENCY.labels(endpoint).observe(time.perf_counter() - g.t0)
            REQUESTS.labels(request.method, endpoint, resp.status_code).inc()
        return resp

    def render(error=None, status=200):
        user = session.get("user")
        q = request.args.get("q", "")
        tasks = store.list_tasks(user, q) if user else []
        stats = store.statistics(user) if user else {}
        html = render_template_string(PAGE, version=VERSION, pod=POD, user=user, tasks=tasks,
                                      stats=stats, q=q, error=error)
        return html, status

    @app.get("/")
    def index():
        return render()

    @app.post("/auth")
    def auth():
        email, pwd = request.form.get("email", ""), request.form.get("password", "")
        try:
            if request.form.get("action") == "register":
                store.register(email, pwd)
            store.check_login(email, pwd)
        except (AuthError, ValidationError) as e:
            return render(str(e), 400)
        session["user"] = email
        return redirect(url_for("index"))

    @app.post("/add")
    def add():
        user = session.get("user")
        if not user:
            return redirect(url_for("index"))
        try:
            store.create_task(user, request.form.get("title", ""), request.form.get("priority", "medium"),
                              request.form.get("deadline", ""))
        except (ValidationError, ValueError) as e:
            return render(str(e), 400)
        TASKS_CREATED.inc()
        return redirect(url_for("index"))

    @app.get("/done/<int:tid>")
    def done(tid):
        if session.get("user"):
            store.complete_task(session["user"], tid)
        return redirect(url_for("index"))

    @app.get("/delete/<int:tid>")
    def delete(tid):
        if session.get("user"):
            store.delete_task(session["user"], tid)
        return redirect(url_for("index"))

    @app.get("/logout")
    def logout():
        session.clear()
        return redirect(url_for("index"))

    # --- JSON API (используется нагрузочным тестом) ---------------------------
    @app.post("/api/tasks")
    def api_create():
        data = request.get_json(silent=True) or {}
        try:
            task = store.create_task(data.get("owner", "load@test.kz"), data.get("title", ""),
                                     data.get("priority", "medium"))
        except ValidationError as e:
            return jsonify(error=str(e)), 400
        TASKS_CREATED.inc()
        return jsonify(task), 201

    @app.get("/api/tasks")
    def api_list():
        owner = request.args.get("owner", "load@test.kz")
        return jsonify(tasks=store.list_tasks(owner, request.args.get("q", ""))[-50:],
                       stats=store.statistics(owner), pod=POD, version=VERSION)

    # --- health и метрики ------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok", pod=POD, version=VERSION)

    @app.get("/readyz")
    def readyz():
        try:
            r.ping()
        except redis.RedisError:
            return jsonify(status="redis unavailable"), 503
        return jsonify(status="ready")

    @app.get("/metrics")
    def metrics():
        return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=8000)
