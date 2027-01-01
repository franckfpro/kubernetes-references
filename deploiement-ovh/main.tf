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

# Peut également être créé par l'API Kubernetes:
# https://docs.ovhcloud.com/fr/guides/public-cloud/containers-orchestration/managed-kubernetes/managing-nodes#cr%C3%A9er-un-pool-de-n%C5%93uds
# kubectl apply -f new-nodepool.yaml
# apiVersion: kube.cloud.ovh.com/v1alpha1
# kind: NodePool
# metadata:
#   name: my-new-node-pool
# spec:
#   antiAffinity: false
#   autoscale: false
#   autoscaling:
#     scaleDownUnneededTimeSeconds: 600
#     scaleDownUnreadyTimeSeconds: 1200
#     scaleDownUtilizationThreshold: "0.5"
#   desiredNodes: 3
#   flavor: b2-7
#   maxNodes: 100
#   minNodes: 0
#   monthlyBilled: false
