terraform {
  required_version = ">= 1.6"
  required_providers {
    kind       = { source = "tehcyx/kind", version = "~> 0.13" }
    helm       = { source = "hashicorp/helm", version = "~> 3.3" }
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 3.6" }
    random     = { source = "hashicorp/random", version = "~> 3.9" }
    local      = { source = "hashicorp/local", version = "~> 2.5" }
  }
}
