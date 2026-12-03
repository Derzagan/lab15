output "app_url" {
  value = "https://${var.app_domain}"
}

output "grafana_url" {
  value = "https://${var.grafana_domain}"
}

output "grafana_admin_password" {
  value     = random_password.grafana_admin.result
  sensitive = true
}

output "kubeconfig_admin" {
  value = kind_cluster.this.kubeconfig_path
}
