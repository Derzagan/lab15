variable "cluster_name" {
  description = "Имя Kubernetes-кластера"
  type        = string
  default     = "cloud-lab"
}

variable "app_domain" {
  description = "Домен приложения (*.localtest.me указывает на 127.0.0.1)"
  type        = string
  default     = "taskapp.localtest.me"
}

variable "grafana_domain" {
  type    = string
  default = "grafana.localtest.me"
}

variable "prometheus_retention" {
  description = "Срок хранения метрик (FinOps: экономия диска)"
  type        = string
  default     = "2d"
}
