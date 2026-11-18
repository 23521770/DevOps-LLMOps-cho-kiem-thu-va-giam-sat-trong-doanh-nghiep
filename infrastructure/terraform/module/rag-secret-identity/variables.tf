variable "aws_account_id" {
  type        = string
  description = "Account đã được provider/root và preflight đối soát."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Account phải có đúng 12 chữ số."
  }
}

variable "oidc_bucket_name" {
  type        = string
  description = "Bucket riêng chỉ chứa hai tài liệu OIDC công khai; không dùng bucket state."
  validation {
    condition     = can(regex("^nt548-g5-oidc-public-[0-9]{12}-[a-z0-9]{4,10}$", var.oidc_bucket_name))
    error_message = "Tên bucket phải theo nt548-g5-oidc-public-ACCOUNT-suffix, không có dấu chấm."
  }
}

variable "public_jwks_json" {
  type        = string
  description = "JWKS public đã được preflight xác minh, lấy từ API server; tuyệt đối không phải private key."
  validation {
    condition = try(
      length(setsubtract(toset(keys(jsondecode(var.public_jwks_json))), toset(["keys"]))) == 0 &&
      length(jsondecode(var.public_jwks_json).keys) > 0 &&
      length(jsondecode(var.public_jwks_json).keys) <= 5 &&
      length(distinct([for key in jsondecode(var.public_jwks_json).keys : key.kid])) == length(jsondecode(var.public_jwks_json).keys) &&
      alltrue([for key in jsondecode(var.public_jwks_json).keys :
        length(setsubtract(toset(keys(key)), toset(["kty", "use", "kid", "alg", "n", "e"]))) == 0 &&
        key.kty == "RSA" && key.use == "sig" && key.alg == "RS256" && key.e == "AQAB" &&
        can(regex("^[A-Za-z0-9_-]+$", key.kid)) && can(regex("^[A-Za-z0-9_-]{342,}$", key.n))
      ]), false
    )
    error_message = "JWKS cần 1–5 RSA/RS256 public keys, kid khác nhau, modulus tối thiểu 2048 bit; không chấp nhận private fields."
  }
}
