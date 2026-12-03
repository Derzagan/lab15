# Лабораторная работа 15. Итоговый проект: собственное облако

![CI/CD](../../actions/workflows/cicd.yml/badge.svg)

Отказоустойчивый, защищённый и мониторимый стенд приложения **TaskTracker**:

| Слой | Реализация |
|---|---|
| IaC | Terraform (`terraform/`): кластер Kubernetes (kind), ingress-nginx, cert-manager, Prometheus, Grafana, metrics-server, namespace, Secrets, RBAC, квоты |
| Приложение | Kubernetes (`k8s/`): Deployment (2–5 реплик, HPA), Service, Ingress (HTTPS), PDB, Redis StatefulSet + PVC, NetworkPolicy |
| CI/CD | GitHub Actions (`.github/workflows/cicd.yml`): тесты → сборка образа → деплой → smoke-тест → автооткат |
| Безопасность | Kubernetes Secrets, RBAC (ci-deployer, developers), HTTPS через собственный CA, non-root контейнеры, NetworkPolicy |
| Observability | Prometheus + Grafana, дашборд «TaskTracker — приложение в Kubernetes», нагрузочный тест `load/loadtest.py` |

## Запуск стенда

```powershell
cd terraform
terraform init
terraform apply            # кластер + платформа (~10 мин)
```

Приложение: https://taskapp.127.0.0.2.nip.io · Grafana: https://grafana.127.0.0.2.nip.io

## Нагрузочный тест

```powershell
python load/loadtest.py --threads 30 --duration 180
```

## Удаление стенда

```powershell
cd terraform; terraform destroy
```
