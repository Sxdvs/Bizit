#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
if [[ $# != 1 || ! "$1" =~ ^https://[a-zA-Z0-9.-]+$ ]]; then
    echo "Usage: bash deploy/timeweb/install.sh https://your-domain.example" >&2
    exit 2
fi
origin="$1"
public="$(dirname -- "$root")/public_html"
assets="$root/deploy/timeweb"
venv="$root/.timeweb-venv"

if [[ "$(basename -- "$root")" != bizit || ! -d "$public" || -L "$public" ]]; then
    echo "Clone into the bizit folder next to the site's public_html." >&2
    exit 2
fi
if [[ -L "$public/static" || -L "$public/index.wsgi" || -L "$public/.htaccess" ]]; then
    echo "Use a dedicated site directory without symbolic links for Bizit." >&2
    exit 2
fi
if [[ -f "$public/.htaccess" ]] && ! cmp -s "$public/.htaccess" "$assets/htaccess"; then
    echo "The site's .htaccess already exists. Use a separate site or back up and move that file first." >&2
    exit 2
fi
if [[ -f "$public/index.wsgi" ]] && ! cmp -s "$public/index.wsgi" "$assets/index.wsgi"; then
    echo "The site already has a different WSGI entry point. Use a separate site for Bizit." >&2
    exit 2
fi

cd -- "$root"
if [[ ! -x "$venv/bin/python" ]]; then
    if ! python3.10 -m venv "$venv"; then
        python3.10 -m pip install --user virtualenv
        python3.10 -m virtualenv "$venv"
    fi
fi
"$venv/bin/python" -m pip install -r "$assets/requirements.txt"
install -d -m 700 "$root/.timeweb-data"
if [[ ! -e "$root/.env" ]]; then
    (
        umask 077
        cat "$assets/hosting.env.example"
        printf '\nOAUTH_PUBLIC_ORIGIN=%s\nTELEGRAM_WEB_URL=%s\n' "$origin" "$origin"
    ) > "$root/.env"
fi
chmod 600 "$root/.env"
"$venv/bin/python" -c 'from app.services.oauth import origin; import sys; sys.exit(0 if origin() == sys.argv[1] else "Check OAUTH_PUBLIC_ORIGIN and COOKIE_SECURE in .env.")' "$origin"
"$venv/bin/python" -m scripts.timeweb init
install -d -m 755 "$public/static"
cp -R "$root/app/static/." "$public/static/"
install -m 644 "$assets/htaccess" "$public/.htaccess"
install -m 755 "$assets/index.wsgi" "$public/index.wsgi"
echo "Bizit is installed. Open $origin/api/health to verify the site."
