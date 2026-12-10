terraform {
  required_version = ">= 1.17.0"
  required_providers {
    ovh = {
      source  = "ovh/ovh"
      version = "~> 2.27.0"
    }
  }
}

provider "ovh" {
  endpoint           = var.provider_endpoint
  application_key    = var.provider_application_key
  application_secret = var.provider_application_secret
  consumer_key       = var.provider_consumer_key
}
