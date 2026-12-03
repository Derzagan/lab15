# metrics-server: метрики CPU/памяти подов для HorizontalPodAutoscaler
resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.14.0"
  namespace  = "kube-system"
  wait       = true

  values = [yamlencode({
    args      = ["--kubelet-insecure-tls"]
    resources = { requests = { cpu = "20m", memory = "40Mi" } }
  })]

  depends_on = [kind_cluster.this]
}
