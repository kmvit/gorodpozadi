#!/bin/zsh
set -eu
cd "$(dirname "$0")"
echo 'Обработчик Mac для «Город позади». Для остановки нажмите Ctrl+C.'
.venv/bin/python -m local_editor.client status worker
exec .venv/bin/python -m local_editor.client worker
