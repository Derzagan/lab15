variable "cluster_name" {
  description = "Имя Kubernetes-кластера"
  type        = string
  default     = "cloud-lab"
}

variable "app_domain" {
  description = "Домен приложения (*.127.0.0.2.nip.io указывает на 127.0.0.2)"
  type        = string
  default     = "taskapp.127.0.0.2.nip.io"
}

variable "grafana_domain" {
  type    = string
  default = "grafana.127.0.0.2.nip.io"
}

variable "prometheus_retention" {
  description = "Срок хранения метрик (FinOps: экономия диска)"
  type        = string
  default     = "2d"
}
