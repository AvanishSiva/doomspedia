variable "name" {
  description = "Prefix for every resource name."
  type        = string
  default     = "doomspedia"
}

variable "image_tag" {
  description = "Tag of the image in ECR to run, e.g. the git short SHA."
  type        = string
}

variable "alert_email" {
  description = "Where the budget alert goes."
  type        = string
}

variable "budget_currency" {
  description = "Your account's billing currency (USD unless you changed it)."
  type        = string
  default     = "USD"
}

variable "reserved_concurrency" {
  description = "Most copies of the Lambda running at once. -1 means no reservation."
  type        = number
  default     = 5
}

variable "cors_origins" {
  description = "Web origins allowed to call the API from a browser. Never \"*\"."
  type        = list(string)
  default     = ["http://localhost:5173"]

  validation {
    condition     = !contains(var.cors_origins, "*")
    error_message = "cors_origins must list real origins, not \"*\"."
  }
}

variable "meta_pixel_id" {
  default = ""
}

variable "meta_test_event_code" {
  default = ""
}

