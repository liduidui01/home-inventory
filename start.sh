#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$project_dir"
export HOME_INVENTORY_PREVIEW=0
export HOME_INVENTORY_OWNER_TOKEN="$(php -r 'echo bin2hex(random_bytes(32));')"
printf '%s\n' "Open http://localhost:8080/items#owner=$HOME_INVENTORY_OWNER_TOKEN (Ctrl+C to stop)"
exec php -S 127.0.0.1:8080 -t public router.php
