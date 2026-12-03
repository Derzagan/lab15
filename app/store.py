"""Хранилище TaskTracker в Redis: общее состояние для всех реплик приложения."""
import re
from datetime import date

from werkzeug.security import check_password_hash, generate_password_hash

PRIORITIES = ("low", "medium", "high", "critical")


class ValidationError(Exception):
    pass


class AuthError(Exception):
    pass


def validate_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$", email or ""))


def validate_password(password: str) -> bool:
    password = password or ""
    return (len(password) >= 8 and any(c.isdigit() for c in password)
            and any(c.isalpha() for c in password))


class TaskStore:
    """Пользователи и задачи. Ключи Redis:
    user:<email>          — хэш пароля
    tasks:<email>         — множество id задач пользователя
    task:<id>             — hash с полями задачи
    seq:task              — счётчик id
    """

    def __init__(self, redis_client):
        self.r = redis_client

    # --- пользователи ------------------------------------------------------
    def register(self, email: str, password: str) -> None:
        if not validate_email(email):
            raise ValidationError("Некорректный e-mail")
        if not validate_password(password):
            raise ValidationError("Пароль: не менее 8 символов, буквы и цифры")
        if not self.r.set(f"user:{email}", generate_password_hash(password), nx=True):
            raise ValidationError("Пользователь уже существует")

    def check_login(self, email: str, password: str) -> None:
        stored = self.r.get(f"user:{email}")
        if not stored or not check_password_hash(stored, password):
            raise AuthError("Неверный логин или пароль")

    # --- задачи ------------------------------------------------------------
    def create_task(self, owner: str, title: str, priority: str = "medium", deadline: str = "") -> dict:
        title = (title or "").strip()
        if not title:
            raise ValidationError("Название задачи обязательно")
        if priority not in PRIORITIES:
            raise ValidationError("Неизвестный приоритет")
        if deadline:
            date.fromisoformat(deadline)
        task_id = self.r.incr("seq:task")
        task = {"id": task_id, "owner": owner, "title": title, "priority": priority,
                "status": "todo", "deadline": deadline or ""}
        pipe = self.r.pipeline()
        pipe.hset(f"task:{task_id}", mapping=task)
        pipe.sadd(f"tasks:{owner}", task_id)
        pipe.execute()
        return task

    def _get(self, owner: str, task_id: int) -> dict:
        task = self.r.hgetall(f"task:{task_id}")
        if not task or task.get("owner") != owner:
            raise KeyError(task_id)
        return task

    def complete_task(self, owner: str, task_id: int) -> None:
        self._get(owner, task_id)
        self.r.hset(f"task:{task_id}", "status", "done")

    def delete_task(self, owner: str, task_id: int) -> None:
        self._get(owner, task_id)
        pipe = self.r.pipeline()
        pipe.delete(f"task:{task_id}")
        pipe.srem(f"tasks:{owner}", task_id)
        pipe.execute()

    def list_tasks(self, owner: str, query: str = "") -> list[dict]:
        ids = sorted(int(i) for i in self.r.smembers(f"tasks:{owner}"))
        pipe = self.r.pipeline()
        for i in ids:
            pipe.hgetall(f"task:{i}")
        tasks = [t for t in pipe.execute() if t]
        q = (query or "").strip().lower()
        return [t for t in tasks if q in t["title"].lower()] if q else tasks

    def statistics(self, owner: str) -> dict:
        tasks = self.list_tasks(owner)
        done = sum(1 for t in tasks if t["status"] == "done")
        total = len(tasks)
        return {"total": total, "done": done, "todo": total - done,
                "percent_done": round(done * 100 / total, 1) if total else 0.0}
