# Shared core of "Cloudflare tokens as code" (cloudflare-token-manager: manage-cloudflare-tokens).
#
# tofu.sh copies this file into the repo's token folder as zz-managed-core.tf before every run
# (the repo git-ignores it). The repo's own tokens.tf holds ONLY a `locals` block with:
#   expires_on      one end date for every token (a refresh is a one-line change)
#   user_tokens     map: key => { name, env, user = [...], account = [...], zone = [...] }
#   account_tokens  map: key => { name, env, account = [...], zone = [...] }      (may be {})
#   r2_tokens       map: key => { name, env_id, env_secret, bucket, permissions = [...] } (may be {})
# Write `name` first and the env field(s) on the next line(s): tokens_file.py reads them that way.
#
# Resource addresses are cloudflare_api_token.user["<key>"], cloudflare_account_token.account["<key>"]
# and cloudflare_api_token.r2["<key>"]. Keep them: a repo that moves from its own copy of these
# resources to this core then plans with no change and needs no `moved` blocks.

locals {
  levels = {
    zone    = "com.cloudflare.api.account.zone"
    account = "com.cloudflare.api.account"
    user    = "com.cloudflare.api.user"
    bucket  = "com.cloudflare.edge.r2.bucket"
  }

  # Every (level, name) pair any token uses, looked up once each. values(), not merge(): a user and
  # an account token with the same key must both count.
  wanted = toset(flatten([
    [for t in concat(values(local.user_tokens), values(local.account_tokens)) : concat(
      [for p in t.zone : "zone|${p}"],
      [for p in t.account : "account|${p}"],
      [for p in try(t.user, []) : "user|${p}"],
    )],
    [for t in values(local.r2_tokens) : [for p in t.permissions : "bucket|${p}"]],
  ]))
}

data "cloudflare_api_token_permission_groups_list" "group" {
  for_each = local.wanted
  name     = split("|", each.key)[1]
  scope    = local.levels[split("|", each.key)[0]]

  lifecycle {
    # one() below returns null (no error) for an empty list, so a name that matches nothing is
    # stopped here, by name, instead of surfacing later as an unrelated error.
    postcondition {
      condition     = length([for g in self.result : g if g.name == split("|", each.key)[1]]) == 1
      error_message = "Permission \"${split("|", each.key)[1]}\" (level ${split("|", each.key)[0]}) must match exactly one Cloudflare permission group."
    }
  }
}

locals {
  # one() fails the plan when a name matches several groups (and the postcondition above when it
  # matches none): never guess an id.
  group_id = { for k, d in data.cloudflare_api_token_permission_groups_list.group : k => one([
    for g in d.result : g.id if g.name == split("|", k)[1]
  ]) }

  resources = {
    zone    = jsonencode({ "com.cloudflare.api.account.${var.account_id}" = { "com.cloudflare.api.account.zone.*" = "*" } })
    account = jsonencode({ "com.cloudflare.api.account.${var.account_id}" = "*" })
    user    = jsonencode({ "com.cloudflare.api.user.${var.user_id}" = "*" })
  }
}

resource "cloudflare_api_token" "user" {
  # A rotation makes the new token before it deletes the old one, so there is never a moment with
  # no working token; the new value is in the (encrypted) state before the old one is gone.
  lifecycle {
    create_before_destroy = true
  }

  for_each   = local.user_tokens
  name       = each.value.name
  expires_on = local.expires_on
  policies = [
    for level in ["account", "zone", "user"] : {
      effect    = "allow"
      resources = local.resources[level]
      # Sorted by id, levels account-zone-user: the order Cloudflare stores them in, so an unchanged
      # token plans as unchanged whatever order the names are written in.
      permission_groups = [for id in sort([for p in each.value[level] : local.group_id["${level}|${p}"]]) : { id = id }]
    } if length(each.value[level]) > 0
  ]
}

resource "cloudflare_account_token" "account" {
  lifecycle {
    create_before_destroy = true
  }

  for_each   = local.account_tokens
  account_id = var.account_id
  name       = each.value.name
  expires_on = local.expires_on
  policies = [
    for level in ["account", "zone"] : {
      effect            = "allow"
      resources         = local.resources[level]
      permission_groups = [for id in sort([for p in each.value[level] : local.group_id["${level}|${p}"]]) : { id = id }]
    } if length(each.value[level]) > 0
  ]
}

# One R2 bucket per token, for code on R2's S3 API (LiveSync, rclone, aws s3). User-owned, so the
# "Create Additional Tokens" seed can make it. R2's S3 key pair comes from the token: access key id
# = the token's id, secret = hex SHA-256 of the token's value (Cloudflare R2 docs, "Get S3 API
# credentials from an API token"). Such a token works ONLY on the S3 API; Cloudflare's REST API
# refuses it. NOT YET TESTED LIVE: prove it with an S3 list call after the first apply.
resource "cloudflare_api_token" "r2" {
  lifecycle {
    create_before_destroy = true
  }

  for_each   = local.r2_tokens
  name       = each.value.name
  expires_on = local.expires_on
  policies = [{
    effect = "allow"
    resources = jsonencode({
      "com.cloudflare.edge.r2.bucket.${var.account_id}_${try(each.value.jurisdiction, "default")}_${each.value.bucket}" = "*"
    })
    permission_groups = [for id in sort([for p in each.value.permissions : local.group_id["bucket|${p}"]]) : { id = id }]
  }]
}

# Which .env variable each value belongs in, for tofu.sh. Names only.
output "env_names" {
  value = merge(
    { for k, t in local.user_tokens : "user.${k}" => t.env },
    { for k, t in local.account_tokens : "account.${k}" => t.env },
    { for k, t in local.r2_tokens : "r2.${k}.id" => t.env_id },
    { for k, t in local.r2_tokens : "r2.${k}.secret" => t.env_secret },
  )
}

# The values: sensitive, so plan and apply print <sensitive>. Only tofu.sh reads them, one at a
# time, straight into dotenvx on stdin. An imported token has no value here (Cloudflare shows a value
# only when it is made), so its entry is null until it is rotated.
output "values" {
  sensitive = true
  value = merge(
    { for k, t in cloudflare_api_token.user : "user.${k}" => t.value },
    { for k, t in cloudflare_account_token.account : "account.${k}" => t.value },
    { for k, t in cloudflare_api_token.r2 : "r2.${k}.id" => t.id },
    { for k, t in cloudflare_api_token.r2 : "r2.${k}.secret" => t.value == null ? null : sha256(t.value) },
  )
}
