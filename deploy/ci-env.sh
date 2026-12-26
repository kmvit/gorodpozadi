# Disposable test stack only. Do not source on a live installation.
export SITE_DOMAIN=portal.example.com
export PORTAL_PORT="${CI_TEST_PORT:-28137}"
export RELEASE_SHA="${GITHUB_SHA:-localcheck}"
export COMPOSE_PROJECT_NAME="gpverify"
export DJANGO_SECRET_KEY="$(openssl rand -hex 36)"
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
export ENABLE_REGISTRATION=0
