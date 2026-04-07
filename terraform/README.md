# Terraform — Railway IaC

Provisions the SDL Experiment Queue API on [Railway](https://railway.app) using the
[terraform-community-providers/railway](https://registry.terraform.io/providers/terraform-community-providers/railway/latest)
provider.

## Prerequisites

- [Terraform ≥ 1.6](https://developer.hashicorp.com/terraform/install)
- A Railway account and API token — generate at <https://railway.app/account/tokens>

## Usage

```bash
# 1. Initialise providers
terraform init

# 2. Preview changes
export TF_VAR_railway_token="your-token-here"
terraform plan

# 3. Apply
terraform apply

# 4. Get the deployed URL
terraform output service_url
```

> **Tip:** store `TF_VAR_railway_token` in a `.env` file (gitignored) and `source` it before running Terraform commands. Never pass the token via `-var` in shell history.

## State

By default Terraform stores state locally in `terraform.tfstate`. For team use, configure a remote backend (S3, Terraform Cloud, etc.) in `main.tf`.

## Tear down

```bash
terraform destroy
```
