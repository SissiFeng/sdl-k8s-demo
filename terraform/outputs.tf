output "project_id" {
  description = "Railway project ID"
  value       = railway_project.sdl.id
}

output "service_id" {
  description = "Railway service ID for the API"
  value       = railway_service.api.id
}

output "service_url" {
  description = "Public URL of the deployed API service"
  value       = railway_service.api.url
}
