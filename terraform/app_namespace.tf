# ---------------------------------------------------------------------------
# Пространство имён приложения: квоты, Secrets, RBAC
# ---------------------------------------------------------------------------
resource "kubernetes_namespace_v1" "app" {
  metadata {
    name   = "taskapp"
    labels = { "app.kubernetes.io/part-of" = "taskapp" }
  }
}

# FinOps: ограничение ресурсов на всё пространство имён
resource "kubernetes_resource_quota_v1" "app" {
  metadata {
    name      = "taskapp-quota"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  spec {
    hard = {
      "requests.cpu"    = "1"
      "requests.memory" = "1Gi"
      "limits.cpu"      = "3"
      "limits.memory"   = "2Gi"
      pods              = "15"
    }
  }
}

resource "kubernetes_limit_range_v1" "app" {
  metadata {
    name      = "taskapp-limits"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  spec {
    limit {
      type            = "Container"
      default_request = { cpu = "50m", memory = "64Mi" }
      default         = { cpu = "500m", memory = "256Mi" }
    }
  }
}

# Secrets: ключ сессий Flask и пароль Redis генерируются Terraform
resource "random_password" "flask_secret" {
  length  = 48
  special = false
}

resource "random_password" "redis" {
  length  = 32
  special = false
}

resource "kubernetes_secret_v1" "app" {
  metadata {
    name      = "taskapp-secrets"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  data = {
    SECRET_KEY     = random_password.flask_secret.result
    REDIS_PASSWORD = random_password.redis.result
  }
}

# RBAC 1: сервисный аккаунт для CI/CD — права только в namespace taskapp,
# без доступа к Secrets и к другим пространствам имён
resource "kubernetes_service_account_v1" "ci" {
  metadata {
    name      = "ci-deployer"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
}

resource "kubernetes_role_v1" "ci" {
  metadata {
    name      = "ci-deployer"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  rule {
    api_groups = ["", "apps", "networking.k8s.io", "autoscaling", "policy", "monitoring.coreos.com", "cert-manager.io"]
    resources = ["deployments", "statefulsets", "replicasets", "services", "configmaps", "persistentvolumeclaims",
    "ingresses", "horizontalpodautoscalers", "poddisruptionbudgets", "servicemonitors", "certificates", "networkpolicies"]
    verbs = ["get", "list", "watch", "create", "update", "patch"]
  }
  rule {
    api_groups = [""]
    resources  = ["pods", "pods/log", "events", "endpoints"]
    verbs      = ["get", "list", "watch"]
  }
}

resource "kubernetes_role_binding_v1" "ci" {
  metadata {
    name      = "ci-deployer"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.ci.metadata[0].name
  }
  subject {
    kind      = "ServiceAccount"
    name      = kubernetes_service_account_v1.ci.metadata[0].name
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
}

resource "kubernetes_secret_v1" "ci_token" {
  metadata {
    name        = "ci-deployer-token"
    namespace   = kubernetes_namespace_v1.app.metadata[0].name
    annotations = { "kubernetes.io/service-account.name" = kubernetes_service_account_v1.ci.metadata[0].name }
  }
  type                           = "kubernetes.io/service-account-token"
  wait_for_service_account_token = true
}

# RBAC 2: разработчики (группа developers) — только чтение в namespace taskapp
resource "kubernetes_role_binding_v1" "developers_view" {
  metadata {
    name      = "developers-view"
    namespace = kubernetes_namespace_v1.app.metadata[0].name
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "ClusterRole"
    name      = "view"
  }
  subject {
    kind      = "Group"
    name      = "developers"
    api_group = "rbac.authorization.k8s.io"
  }
}

# kubeconfig с ограниченными правами для CI/CD runner
resource "local_sensitive_file" "ci_kubeconfig" {
  filename = "${path.module}/kubeconfig-ci.yaml"
  content = yamlencode({
    apiVersion        = "v1"
    kind              = "Config"
    clusters          = [{ name = var.cluster_name, cluster = { server = kind_cluster.this.endpoint, "certificate-authority-data" = base64encode(kind_cluster.this.cluster_ca_certificate) } }]
    users             = [{ name = "ci-deployer", user = { token = kubernetes_secret_v1.ci_token.data["token"] } }]
    contexts          = [{ name = "ci", context = { cluster = var.cluster_name, user = "ci-deployer", namespace = "taskapp" } }]
    "current-context" = "ci"
  })
}
