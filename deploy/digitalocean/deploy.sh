#!/usr/bin/env bash
# Create Padhoc on DigitalOcean App Platform in one command:
#
#   deploy/digitalocean/deploy.sh --repo <owner>/<repo> [--branch main] [--region ams] [--name padhoc] [--yes]
#   deploy/digitalocean/deploy.sh --repo <owner>/<repo> --dry-run    # validate and print the spec
#
# Needs doctl (logged in: `doctl auth init`) and openssl. DigitalOcean must have access to the
# GitHub repository (the first app you create from GitHub in the control panel sets that up).
# It generates the master key here, creates the app from deploy/digitalocean/app.yaml, waits
# for the first deploy and prints the address and the one-time link that creates the first admin.
set -euo pipefail

repo="padhoc/padhoc"
branch="main"
region="ams"
name="padhoc"
assume_yes=false
dry_run=false

usage() { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) repo="$2"; shift 2 ;;
    --branch) branch="$2"; shift 2 ;;
    --region) region="$2"; shift 2 ;;
    --name) name="$2"; shift 2 ;;
    --yes|-y) assume_yes=true; shift ;;
    --dry-run) dry_run=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

for tool in doctl openssl awk sed; do
  command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
doctl account get >/dev/null 2>&1 || { echo "doctl is not logged in: run \`doctl auth init\`" >&2; exit 1; }
[[ "$repo" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { echo "--repo must look like owner/name" >&2; exit 2; }
[[ "$name" =~ ^[a-z][a-z0-9-]{1,30}[a-z0-9]$ ]] || { echo "--name: lowercase letters, digits and dashes" >&2; exit 2; }

here="$(cd "$(dirname "$0")" && pwd)"
spec="$(mktemp)"
trap 'rm -f "$spec"' EXIT

# The key only ever exists in this temporary spec and, encrypted, in App Platform.
master_key="$(openssl rand -base64 32)"
awk -v key="$master_key" -v repo="$repo" -v branch="$branch" -v region="$region" -v name="$name" '
  /^name: / { print "name: " name; next }
  /^region: / { print "region: " region; next }
  /^ *repo: / { sub(/repo: .*/, "repo: " repo) }
  /^ *branch: / { sub(/branch: .*/, "branch: " branch) }
  { print }
  /- key: PADHOC_MASTER_KEY$/ {
    match($0, /^ */); pad = ""
    for (i = 0; i < RLENGTH + 2; i++) pad = pad " "
    print pad "value: \"" key "\""
  }
' "$here/app.yaml" > "$spec"

doctl apps spec validate "$spec" >/dev/null
if $dry_run; then
  sed "s|$master_key|<generated master key>|" "$spec"
  echo "the spec is valid; nothing was created" >&2
  exit 0
fi

cat <<EOF
This creates the App Platform app "$name" in $region from github.com/$repo ($branch):
  web      API, console, MCP server and worker   \$10/month
  db       dev Postgres, also holds the files     \$7/month
  migrate  pre-deploy job                         billed per second while it runs
EOF
if ! $assume_yes; then
  read -r -p "Create it? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "nothing created"; exit 0; }
fi

echo "creating the app and waiting for the first deploy (the image build takes a few minutes)..."
app_id="$(doctl apps create --spec "$spec" --wait --format ID --no-header)"
url="$(doctl apps get "$app_id" --format DefaultIngress --no-header)"

link=""
for _ in $(seq 1 30); do
  link="$(doctl apps logs "$app_id" web --type run 2>/dev/null | grep -o 'https\{0,1\}://[^ ]*/setup?token=[A-Za-z0-9_-]*' | tail -1 || true)"
  [[ -n "$link" ]] && break
  sleep 5
done

echo
echo "Padhoc is running at $url"
if [[ -n "$link" ]]; then
  echo "Create the first admin with this one-time link (valid for 24 hours):"
  echo "  $link"
else
  echo "Find the one-time setup link in the runtime logs: doctl apps logs $app_id web --type run"
fi
echo "Agents connect to $url/mcp with a token you create in the console."
