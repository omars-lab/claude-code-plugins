# Example tokens.tf for a repo (cloudflare-token-manager: manage-cloudflare-tokens). A locals block ONLY: the
# resources, outputs and provider come from the shared core, copied in on each run.
# Write `name` first and the env field(s) on the next line(s).

locals {
  # One end date for every token, so a refresh is a one-line change.
  expires_on = "2027-12-01T00:00:00Z"

  # User tokens: owned by your login. Levels: zone (every zone in the account), account, user.
  user_tokens = {
    # The read token: `make tokens-plan` and the audit use it. It must list token rows.
    read = {
      name    = "managed · example-repo read (CF_READ_TOKEN)"
      env     = "CF_READ_TOKEN"
      user    = ["API Tokens Read"]
      account = ["Workers R2 Storage Read"]
      zone    = []
    }
    r2_admin = {
      name    = "managed · example-repo R2 admin (CF_R2_ADMIN_TOKEN)"
      env     = "CF_R2_ADMIN_TOKEN"
      user    = []
      account = ["Workers R2 Storage Write"]
      zone    = []
    }
  }

  # Account tokens (cfat_...): need a seed that also holds Account API Tokens Edit.
  account_tokens = {}

  # One R2 bucket each, for code on R2's S3 API. The S3 key pair goes into env_id / env_secret.
  r2_tokens = {
    app_bucket = {
      name        = "managed · example-repo R2 app-bucket (R2_ACCESS_KEY_ID)"
      env_id      = "R2_ACCESS_KEY_ID"
      env_secret  = "R2_SECRET_ACCESS_KEY"
      bucket      = "app-bucket"
      permissions = ["Workers R2 Storage Bucket Item Write"]
    }
  }
}
