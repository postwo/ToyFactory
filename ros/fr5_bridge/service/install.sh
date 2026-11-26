#!/usr/bin/env bash
# 터미널을 닫거나 다시 켜도 계속 돌도록 사용자 systemd 서비스를 설치한다.
# 사용: install.sh [endpoint] [bridge]   (인자가 없으면 둘 다)
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$dir/../.env" ] || { echo ".env 가 없습니다. .env.example 을 복사해 채우세요." >&2; exit 1; }
units="$HOME/.config/systemd/user"
mkdir -p "$units"
sed "s|@SERVICE_DIR@|$dir|" "$dir/toyfactory-fr5@.service" > "$units/toyfactory-fr5@.service"
systemctl --user daemon-reload
[ "$#" -gt 0 ] || set -- endpoint bridge
for name in "$@"; do
  systemctl --user enable "toyfactory-fr5@$name"
  systemctl --user restart "toyfactory-fr5@$name"
done
# 로그아웃하거나 재부팅해도 유지한다.
loginctl enable-linger "$USER" || echo "linger 설정 실패: sudo loginctl enable-linger $USER 를 실행하세요."
systemctl --user --no-pager status 'toyfactory-fr5@*' || true
