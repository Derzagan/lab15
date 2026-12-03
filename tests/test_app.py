"""Модульные и интеграционные тесты TaskTracker (Redis подменяется fakeredis)."""
import fakeredis
import pytest

from app.store import AuthError, TaskStore, ValidationError, validate_email, validate_password
from app.web import create_app


@pytest.fixture
def r():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def store(r):
    s = TaskStore(r)
    s.register("student@college.kz", "Qwerty123")
    return s


@pytest.fixture
def client(r):
    app = create_app(r)
    app.config["TESTING"] = True
    return app.test_client()


def login(client):
    return client.post("/auth", data={"email": "student@college.kz", "password": "Qwerty123",
                                      "action": "register"}, follow_redirects=True)


@pytest.mark.parametrize("email,ok", [("a@b.kz", True), ("user@", False), ("@mail.ru", False), ("x y@a.kz", False)])
def test_validate_email(email, ok):
    assert validate_email(email) is ok


def test_validate_password():
    assert validate_password("Qwerty123") and not validate_password("12345678") and not validate_password("")


def test_register_duplicate_and_login(store):
    with pytest.raises(ValidationError):
        store.register("student@college.kz", "Qwerty123")
    store.check_login("student@college.kz", "Qwerty123")
    with pytest.raises(AuthError):
        store.check_login("student@college.kz", "Wrong1234")


def test_create_list_search(store):
    store.create_task("student@college.kz", "  Отчёт по лабе  ", "high", "2026-12-20")
    store.create_task("student@college.kz", "Купить хлеб", "low")
    tasks = store.list_tasks("student@college.kz")
    assert [t["title"] for t in tasks] == ["Отчёт по лабе", "Купить хлеб"]
    assert [t["title"] for t in store.list_tasks("student@college.kz", "ОТЧЁТ")] == ["Отчёт по лабе"]


@pytest.mark.parametrize("title,priority", [("", "low"), ("Задача", "urgent")])
def test_create_invalid(store, title, priority):
    with pytest.raises(ValidationError):
        store.create_task("student@college.kz", title, priority)


def test_complete_delete_stats(store):
    t = store.create_task("student@college.kz", "A")
    store.create_task("student@college.kz", "B")
    store.complete_task("student@college.kz", t["id"])
    assert store.statistics("student@college.kz") == {"total": 2, "done": 1, "todo": 1, "percent_done": 50.0}
    store.delete_task("student@college.kz", t["id"])
    assert store.statistics("student@college.kz")["total"] == 1
    with pytest.raises(KeyError):
        store.complete_task("other@mail.kz", 2)


def test_web_flow(client):
    assert "Вход / регистрация" in client.get("/").get_data(as_text=True)
    login(client)
    page = client.post("/add", data={"title": "Задача из теста"}, follow_redirects=True).get_data(as_text=True)
    assert "Задача из теста" in page
    assert "выполнена" in client.get("/done/1", follow_redirects=True).get_data(as_text=True)
    assert "Задача из теста" not in client.get("/delete/1", follow_redirects=True).get_data(as_text=True)
    assert "Вход / регистрация" in client.get("/logout", follow_redirects=True).get_data(as_text=True)


def test_web_errors(client):
    bad = {"email": "user@", "password": "Qwerty123", "action": "register"}
    assert client.post("/auth", data=bad).status_code == 400
    login(client)
    assert client.post("/add", data={"title": ""}).status_code == 400


def test_api_and_probes(client):
    assert client.post("/api/tasks", json={"title": "API"}).status_code == 201
    assert client.post("/api/tasks", json={"title": ""}).status_code == 400
    assert client.get("/api/tasks").get_json()["stats"]["total"] == 1
    assert client.get("/healthz").get_json()["status"] == "ok"
    assert client.get("/readyz").status_code == 200


def test_metrics_endpoint(client):
    client.get("/healthz")
    body = client.get("/metrics").get_data(as_text=True)
    assert "taskapp_http_requests_total" in body and "taskapp_http_request_duration_seconds" in body
