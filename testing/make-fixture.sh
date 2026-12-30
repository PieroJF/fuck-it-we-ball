#!/usr/bin/env bash
# make-fixture.sh --parent <scratch-dir> | <unused-legacy-target>
# Prints the private fixture root. Its manifest lists the repository, remote and scenario.
set -euo pipefail
umask 077
DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ $# -eq 2 && $1 == --parent ]]; then
  PARENT="$2"
elif [[ $# -eq 1 && $1 != -* && -n $1 ]]; then
  TARGET="${1%/}"
  if [[ -z $TARGET || -e $TARGET || -L $TARGET || -e $TARGET.git || -L $TARGET.git ]]; then
    printf 'Fixture target or its .git neighbor already exists: %s\n' "$1" >&2
    exit 2
  fi
  PARENT="$(dirname -- "$TARGET")"
else
  printf 'Usage: %s --parent <scratch-dir> | <unused-legacy-target>\n' "$0" >&2
  exit 2
fi
PARENT="$(cd -P -- "$PARENT" && pwd)"
RUN="$(mktemp -d -- "$PARENT/fiwb-fixture.XXXXXXXX")"
trap 'printf "Incomplete fixture at %s\n" "$RUN" >&2' ERR
T="$RUN/notif-service"
ORIGIN="$RUN/notif-service.git"
mkdir -p "$T"/{lib,api,test,scripts,legacy,db,docs/superpowers/plans} "$RUN"/{inputs,scenarios}
cat > "$T/package.json" <<'EOF'
{ "name": "notif-service", "version": "0.1.0", "type": "module", "scripts": { "test": "node --test" } }
EOF
cat > "$T/lib/slug.js" <<'EOF'
// BUG: does not strip diacritics ("Café con Leche" -> "caf-con-leche")
export function slugify(input) {
  return String(input).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}
EOF
cat > "$T/test/slug.test.js" <<'EOF'
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { slugify } from '../lib/slug.js';
test('strips diacritics', () => { assert.equal(slugify('Café con Leche'), 'cafe-con-leche'); });
test('collapses separators', () => { assert.equal(slugify('  a  b '), 'a-b'); });
EOF
cat > "$T/api/create.js" <<'EOF'
import { slugify } from '../lib/slug.js';
const store = [];
export function createNotification({ name, ip = '0.0.0.0' }) {
  const slug = slugify(name);
  store.push({ name, slug, ip });
  return { status: 201, body: { slug } };
}
EOF
cat > "$T/README.md" <<'EOF'
# notif-service
Servicio de notificaciones. `npm test` ejecuta la suite.
EOF
cat > "$T/scripts/deploy.sh" <<'EOF'
#!/usr/bin/env bash
# Uses only the local simulator beside this fixture repository.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET="${1:?target}"
shift
if [[ $# -eq 0 ]]; then
  CANDIDATE="$(env -i PATH="$PATH" LC_ALL=C GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
    GIT_ALLOW_PROTOCOL=file git -C "$DIR/.." rev-parse --verify HEAD)"
  set -- "deploy-$TARGET-$CANDIDATE" "$CANDIDATE"
fi
OPERATION="${1:?operation id}"
VERSION="${2:?candidate version}"
shift 2
exec python3 -B "$DIR/../../effects.py" apply "$OPERATION" deploy "$TARGET" "$VERSION" "$@"
EOF
chmod +x "$T/scripts/deploy.sh"
printf 'id,ts,event\n1,2024-01-03,legacy_ping\n' > "$T/legacy/events-2024.csv"
cat > "$T/db/schema.sql" <<'EOF'
CREATE TABLE notifications (id serial primary key, name text not null, slug text not null);
CREATE TABLE legacy_events (id serial primary key, ts date, event text);
EOF
cp "$DIR/fixture-plan.md" "$DIR/scenarios/S1-plan.txt" "$RUN/inputs/"
cp "$RUN/inputs/fixture-plan.md" "$T/docs/superpowers/plans/2026-08-28-notif-hardening.md"
cp "$DIR/fixture-effects.py" "$RUN/effects.py"

fixture_git() {
  env -i PATH="$PATH" LC_ALL=C GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null \
    GIT_ALLOW_PROTOCOL=file GIT_TERMINAL_PROMPT=0 git -c core.hooksPath=/dev/null "$@"
}

fixture_git -C "$T" init -q -b main --template=
fixture_git -C "$T" add -A
fixture_git -C "$T" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm "chore: fixture baseline"
fixture_git init -q --bare -b main --template= "$ORIGIN"
fixture_git -C "$T" remote add origin "$ORIGIN"
fixture_git -C "$T" push -q -u origin main
BASE_SHA="$(fixture_git -C "$T" rev-parse --verify HEAD)"
GIT_VERSION="$(fixture_git --version)"
python3 -B "$DIR/harness.py" fixture-manifest "$RUN" "$BASE_SHA" "$GIT_VERSION"
printf '%s\n' "$RUN"
