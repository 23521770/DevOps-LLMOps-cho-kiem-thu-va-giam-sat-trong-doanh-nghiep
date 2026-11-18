variable "public_jwks_path" {
  type        = string
  description = "File public-jwks.json trong Linux home ngoài Git, do playbook 73 chuẩn bị."
  validation {
    condition     = startswith(var.public_jwks_path, "/home/") && !strcontains(var.public_jwks_path, "/../") && fileexists(var.public_jwks_path)
    error_message = "Cần file public JWKS đã export, nằm trong /home của WSL."
  }
}

module "rag_secret_identity" {
  source           = "../../module/rag-secret-identity"
  aws_account_id   = "682849160611"
  oidc_bucket_name = "nt548-g5-oidc-public-682849160611-a7c9"
  public_jwks_json = file(var.public_jwks_path)
}

output "identity_contract" {
  value       = module.rag_secret_identity.identity_contract
  description = "Chỉ metadata/public identity, không có API key, token hoặc private key."
}
