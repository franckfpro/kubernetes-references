variable "service_name" {
  description = "L'identifiant du projet Public Cloud OVH (ex: 1234567890abcdef...)"
  type        = string
}

variable "region" {
  description = "La région OVH où déployer le cluster (ex: GRA7, SBG5, BHS5) GRA11 est en plan Free avec moins de AZ"
  type        = string
  default     = "GRA11"
}

variable "cluster_name" {
  description = "Le nom du cluster Kubernetes"
  type        = string
  default     = "ff-test-cluster-k8s"
}

variable "kube_version" {
  description = "La version de Kubernetes souhaitée (laisser vide pour la dernière version stable par défaut)"
  type        = string
  default     = ""
}

variable "node_flavor" {
  description = "Le modèle d'instance pour les workers (b2-7 est un bon point de départ avec 2 vCPU et 7 Go de RAM)"
  type        = string
  default     = "b2-7"
}

variable "provider_endpoint" {
  description = "Specify which API endpoint to use. It can be set using the OVH_ENDPOINT environment variable. e.g. ovh-eu or ovh-ca."
  type        = string
  default     = "ovh-eu"
}

variable "provider_application_key" {
  description = "The API Application Key. If omitted, the OVH_APPLICATION_KEY environment variable is used."
  type        = string
  default     = ""
}

variable "provider_application_secret" {
  description = "The API Application Secret. If omitted, the OVH_APPLICATION_SECRET environment variable is used."
  type        = string
  default     = ""
}

variable "provider_consumer_key" {
  description = "The API Consumer key. If omitted, the OVH_CONSUMER_KEY environment variable is used."
  type        = string
  default     = ""
}
