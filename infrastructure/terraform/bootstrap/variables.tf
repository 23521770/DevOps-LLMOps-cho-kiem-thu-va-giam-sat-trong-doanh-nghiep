variable "aws_region" {
  description = "Region AWS đã được nhóm xác nhận. Kiểm tra định dạng không chứng minh dịch vụ đã dùng được."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]+$", var.aws_region))
    error_message = "Điền region đúng định dạng, ví dụ ap-southeast-1, sau khi xác minh tài khoản và vùng triển khai."
  }
}

variable "aws_account_id" {
  description = "ID tài khoản AWS được phép triển khai; provider từ chối thông tin xác thực thuộc tài khoản khác."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id)) && var.aws_account_id != "000000000000"
    error_message = "Điền ID tài khoản AWS gồm 12 chữ số đã xác minh; không dùng giá trị toàn số 0."
  }
}

variable "state_bucket_name" {
  description = "Tên bucket state duy nhất trong AWS partition; đồ án chỉ dùng chữ thường, chữ số và dấu gạch nối."
  type        = string
  nullable    = false

  validation {
    condition = (
      length(var.state_bucket_name) >= 3 &&
      length(var.state_bucket_name) <= 63 &&
      can(regex("^[a-z0-9][a-z0-9-]*[a-z0-9]$", var.state_bucket_name)) &&
      !can(regex("^(xn--|sthree-|amzn-s3-demo-)", var.state_bucket_name)) &&
      !can(regex("(-s3alias|--ol-s3|--x-s3|--table-s3)$", var.state_bucket_name))
    )
    error_message = "Tên bucket dài 3–63 ký tự, chỉ gồm chữ thường, số và dấu gạch nối; đầu/cuối là chữ hoặc số, không dùng tiền tố/hậu tố S3 dành riêng."
  }
}

variable "owner" {
  description = "Thành viên hoặc vai trò chịu trách nhiệm về bucket state, rà soát quyền và khôi phục dữ liệu."
  type        = string
  nullable    = false

  validation {
    condition     = length(trimspace(var.owner)) >= 2 && length(var.owner) <= 128
    error_message = "Điền người hoặc vai trò phụ trách rõ ràng, dài 2–128 ký tự."
  }
}
