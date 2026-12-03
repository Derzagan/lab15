"""Проверка отказоустойчивости (RTO/RPO): удаление пода приложения и пода Redis."""
import json, os, ssl, subprocess, threading, time, urllib.request
BASE = "https://taskapp.127.0.0.2.nip.io"
KC = ["kubectl", "--kubeconfig", os.environ.get("KUBECONFIG", "terraform/kubeconfig-admin.yaml"), "-n", "taskapp"]
ctx = ssl._create_unverified_context()

def get(path, timeout=2):
    with urllib.request.urlopen(BASE + path, timeout=timeout, context=ctx) as r:
        return r.status, json.loads(r.read())

def probe(path, stop, stats):
    while not stop.is_set():
        try:
            st, _ = get(path); stats["ok"] += st == 200; stats["fail"] += st != 200
        except Exception:
            stats["fail"] += 1; stats.setdefault("first_fail", time.time())
            stats["last_fail"] = time.time()
        time.sleep(0.2)

def scenario(title, pod, path):
    stats = {"ok": 0, "fail": 0}; stop = threading.Event()
    th = threading.Thread(target=probe, args=(path, stop, stats)); th.start(); time.sleep(2)
    t0 = time.time(); subprocess.run(KC + ["delete", "pod", pod, "--wait=false"], capture_output=True)
    # ждём, пока под будет пересоздан и снова готов
    time.sleep(3)
    subprocess.run(KC + ["wait", "--for=condition=ready", "pod", "-l", f"app={pod.split('-')[0]}", "--timeout=180s"],
                   capture_output=True)
    ready = time.time() - t0; time.sleep(3); stop.set(); th.join()
    down = stats["last_fail"] - stats["first_fail"] + 0.2 if "first_fail" in stats else 0
    print(f"{title}: удалён {pod}; под снова Ready через {ready:.1f} с; "
          f"проверок {path}: успешно {stats['ok']}, ошибок {stats['fail']}, простой сервиса ≈ {down:.1f} с")

def main():
    app_pod = subprocess.run(KC + ["get", "pods", "-l", "app=taskapp", "-o", "jsonpath={.items[0].metadata.name}"],
                             capture_output=True, text=True).stdout
    before = get("/api/tasks?owner=load0@test.kz")[1]["stats"]["total"]
    print(f"Задач у load0@test.kz до теста: {before}")
    scenario("Сценарий 1 (отказ пода приложения)", app_pod, "/healthz")
    scenario("Сценарий 2 (отказ Redis)", "redis-0", "/readyz")
    for _ in range(30):
        try:
            after = get("/api/tasks?owner=load0@test.kz")[1]["stats"]["total"]; break
        except Exception:
            time.sleep(1)
    print(f"Задач у load0@test.kz после перезапуска Redis: {after} -> потеряно записей: {before - after}")


if __name__ == "__main__":
    main()
