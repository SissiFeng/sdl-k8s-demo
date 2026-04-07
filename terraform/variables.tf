variable "railway_token" {
  description = "Railway API token. Generate at https://railway.app/account/tokens. Pass via TF_VAR_railway_token env var or -var flag — never hardcode."
  type        = string
  sensitive   = true
}
