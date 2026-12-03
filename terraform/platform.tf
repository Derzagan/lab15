# ---------------------------------------------------------------------------
# Платформенные сервисы: Ingress, сертификаты, мониторинг
# ---------------------------------------------------------------------------
resource "helm_release" "ingress_nginx" {
  name             = "ingress-nginx"
  repository       = "https://kubernetes.github.io/ingress-nginx"
  chart            = "ingress-nginx"
  version          = "4.15.1"
  namespace        = "ingress-nginx"
  create_namespace = true
  wait             = true
  timeout          = 900

  values = [yamlencode({
    controller = {
      hostPort          = { enabled = true }
      service           = { type = "NodePort" }
      nodeSelector      = { "ingress-ready" = "true" }
      tolerations       = [{ key = "node-role.kubernetes.io/control-plane", operator = "Exists", effect = "NoSchedule" }]
      publishService    = { enabled = false }
      extraArgs         = { "publish-status-address" = "localhost" }
      admissionWebhooks = { enabled = false }
      resources         = { requests = { cpu = "50m", memory = "90Mi" } }
      metrics           = { enabled = true }
      podAnnotations    = { "prometheus.io/scrape" = "true", "prometheus.io/port" = "10254" }
    }
  })]
}

resource "helm_release" "cert_manager" {
  name             = "cert-manager"
  repository       = "https://charts.jetstack.io"
  chart            = "cert-manager"
  version          = "v1.21.3"
  namespace        = "cert-manager"
  create_namespace = true
  wait             = true
  timeout          = 900

  values = [yamlencode({
    crds       = { enabled = true }
    resources  = { requests = { cpu = "10m", memory = "40Mi" } }
    webhook    = { resources = { requests = { cpu = "10m", memory = "20Mi" } } }
    cainjector = { resources = { requests = { cpu = "10m", memory = "40Mi" } } }
  })]
}

# Пароль администратора Grafana хранится в Kubernetes Secret
resource "random_password" "grafana_admin" {
  length  = 20
  special = false
}

resource "kubernetes_namespace_v1" "monitoring" {
  metadata {
    name = "monitoring"
  }
}

resource "kubernetes_secret_v1" "grafana_admin" {
  metadata {
    name      = "grafana-admin"
    namespace = kubernetes_namespace_v1.monitoring.metadata[0].name
  }
  data = {
    admin-user     = "admin"
    admin-password = random_password.grafana_admin.result
  }
}

resource "helm_release" "monitoring" {
  name       = "kps"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = "94.4.1"
  namespace  = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait       = true
  timeout    = 1200

  values = [yamlencode({
    alertmanager          = { enabled = false }
    kubeEtcd              = { enabled = false }
    kubeControllerManager = { enabled = false }
    kubeScheduler         = { enabled = false }
    kubeProxy             = { enabled = false }
    prometheus = {
      prometheusSpec = {
        retention                               = var.prometheus_retention
        scrapeInterval                          = "10s"
        serviceMonitorSelectorNilUsesHelmValues = false
        podMonitorSelectorNilUsesHelmValues     = false
        resources = {
          requests = { cpu = "100m", memory = "300Mi" }
          limits   = { memory = "700Mi" }
        }
      }
    }
    grafana = {
      admin         = { existingSecret = kubernetes_secret_v1.grafana_admin.metadata[0].name }
      resources     = { requests = { cpu = "50m", memory = "128Mi" } }
      "grafana.ini" = { server = { root_url = "https://${var.grafana_domain}" } }
      ingress = {
        enabled          = true
        ingressClassName = "nginx"
        hosts            = [var.grafana_domain]
        annotations      = { "cert-manager.io/cluster-issuer" = "lab-ca" }
        tls              = [{ secretName = "grafana-tls", hosts = [var.grafana_domain] }]
      }
      sidecar = { dashboards = { enabled = true, label = "grafana_dashboard", searchNamespace = "ALL" } }
    }
    prometheus-node-exporter = { resources = { requests = { cpu = "10m", memory = "20Mi" } } }
  })]

  depends_on = [helm_release.ingress_nginx, helm_release.cert_manager]
}

# Локальный чарт: удостоверяющий центр (CA) для HTTPS и дашборд Grafana
resource "helm_release" "platform" {
  name      = "platform"
  chart     = "${path.module}/charts/platform"
  namespace = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait      = true

  depends_on = [helm_release.cert_manager, helm_release.monitoring]
}
