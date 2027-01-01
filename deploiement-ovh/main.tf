# Création du cluster Kubernetes (inclut le control plane managé par OVH)
resource "ovh_cloud_project_kube" "ff_cluster" {
  service_name = var.service_name
  name         = var.cluster_name
  region       = var.region
  version      = var.kube_version != "" ? var.kube_version : null
}

# Création du pool de nœuds contenant 3 nodes
resource "ovh_cloud_project_kube_nodepool" "node_pool" {
  service_name  = var.service_name
  kube_id       = ovh_cloud_project_kube.ff_cluster.id
  name          = "ff-node-pool"
  flavor_name   = var.node_flavor
  desired_nodes = 3
  min_nodes     = 3
  max_nodes     = 3
}

