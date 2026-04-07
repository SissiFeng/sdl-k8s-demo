terraform {
  required_version = ">= 1.6"

  required_providers {
    railway = {
      source  = "terraform-community-providers/railway"
      version = "~> 0.4"
    }
  }
}

provider "railway" {
  token = var.railway_token
}

# ── Project ──────────────────────────────────────────────────────────────────
resource "railway_project" "sdl" {
  name        = "sdl-k8s-demo"
  description = "SDL Experiment Queue API"
}

# ── Service ──────────────────────────────────────────────────────────────────
resource "railway_service" "api" {
  name       = "api"
  project_id = railway_project.sdl.id

  # Railway builds from the Dockerfile at the repo root.
  # Connect your GitHub repo in the Railway dashboard or via railway link.
  source = {
    repo = "https://github.com/YOUR_ORG/sdl-k8s-demo"
  }
}

# ── Environment variables ─────────────────────────────────────────────────────
resource "railway_variable" "num_workers" {
  project_id     = railway_project.sdl.id
  service_id     = railway_service.api.id
  environment_id = railway_project.sdl.default_environment_id

  name  = "NUM_WORKERS"
  value = "4"
}

resource "railway_variable" "log_level" {
  project_id     = railway_project.sdl.id
  service_id     = railway_service.api.id
  environment_id = railway_project.sdl.default_environment_id

  name  = "LOG_LEVEL"
  value = "INFO"
}
