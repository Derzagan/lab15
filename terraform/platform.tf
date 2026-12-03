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

# Prometheus: сбор метрик (без оператора — экономия памяти).
# Цели находятся автоматически по аннотациям prometheus.io/scrape у подов.
resource "helm_release" "prometheus" {
  name       = "prometheus"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "prometheus"
  version    = "31.0.2"
  namespace  = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait       = true
  timeout    = 900

  values = [yamlencode({
    alertmanager             = { enabled = false }
    prometheus-pushgateway   = { enabled = false }
    prometheus-node-exporter = { enabled = false }
    kube-state-metrics       = { resources = { requests = { cpu = "10m", memory = "32Mi" }, limits = { memory = "96Mi" } } }
    configmapReload          = { prometheus = { resources = { requests = { cpu = "5m", memory = "10Mi" } } } }
    server = {
      retention        = var.prometheus_retention
      global           = { scrape_interval = "10s", evaluation_interval = "30s" }
      persistentVolume = { enabled = true, size = "2Gi" }
      resources = {
        requests = { cpu = "100m", memory = "200Mi" }
        limits   = { memory = "450Mi" }
      }
    }
  })]

  depends_on = [helm_release.ingress_nginx]
}

# Grafana: визуализация метрик. Одна копия, без sidecar-контейнеров,
# источник данных и дашборд подключаются при старте (provisioning).
resource "helm_release" "grafana" {
  name       = "grafana"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "grafana"
  version    = "10.5.15"
  namespace  = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait       = true
  timeout    = 900

  values = [yamlencode({
    admin              = { existingSecret = kubernetes_secret_v1.grafana_admin.metadata[0].name }
    deploymentStrategy = { type = "Recreate" }
    resources          = { requests = { cpu = "50m", memory = "100Mi" }, limits = { memory = "300Mi" } }
    "grafana.ini" = {
      server       = { root_url = "https://${var.grafana_domain}" }
      date_formats = { default_timezone = "browser" }
      analytics    = { reporting_enabled = false, check_for_updates = false }
    }
    ingress = {
      enabled          = true
      ingressClassName = "nginx"
      hosts            = [var.grafana_domain]
      annotations      = { "cert-manager.io/cluster-issuer" = "lab-ca" }
      tls              = [{ secretName = "grafana-tls", hosts = [var.grafana_domain] }]
    }
    datasources = { "datasources.yaml" = { apiVersion = 1, datasources = [{
      name = "Prometheus", type = "prometheus", uid = "prometheus", access = "proxy", isDefault = true
      url  = "http://prometheus-server.monitoring"
    }] } }
    dashboardProviders = { "dashboardproviders.yaml" = { apiVersion = 1, providers = [{
      name    = "default", orgId = 1, folder = "", type = "file", disableDeletion = false, editable = true
      options = { path = "/var/lib/grafana/dashboards/default" }
    }] } }
    dashboardsConfigMaps = { default = kubernetes_config_map_v1.taskapp_dashboard.metadata[0].name }
  })]

  depends_on = [helm_release.prometheus, helm_release.platform]
}

# Дашборд Grafana для приложения (подключается к Grafana как файл)
resource "kubernetes_config_map_v1" "taskapp_dashboard" {
  metadata {
    name      = "grafana-dashboards-taskapp"
    namespace = kubernetes_namespace_v1.monitoring.metadata[0].name
  }
  data = {
    "taskapp.json" = file("${path.module}/dashboards/taskapp.json")
  }
}

# Локальный чарт: удостоверяющий центр (CA) для HTTPS-сертификатов
resource "helm_release" "platform" {
  name      = "platform"
  chart     = "${path.module}/charts/platform"
  namespace = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait      = true

  depends_on = [helm_release.cert_manager]
}
