output "bucket_name" {
  description = "Use as the GitHub environment variable TF_STATE_BUCKET."
  value       = aws_s3_bucket.state.id
}
