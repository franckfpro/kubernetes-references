
# Récupération du fichier kubeconfig en sortie
output "kubeconfig" {
  description = "Fichier de configuration pour se connecter au cluster avec kubectl"
  value       = ovh_cloud_project_kube.ff_cluster.kubeconfig
  sensitive   = true
}
