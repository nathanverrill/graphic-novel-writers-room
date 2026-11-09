#!/usr/bin/env bash
# Release a pushed commit to the VM: code only, never the book's files.
#
#   deploy/gcp/release.sh <commit>          # back up, check nobody is working, deploy, wait for healthy
#   deploy/gcp/release.sh --rollback        # go back to the commit before the current one
#   DRY=1 deploy/gcp/release.sh <commit>    # only say what it would do
#   FORCE=1 ...                             # deploy even if someone saved in the last 15 minutes
#
# What it does on the VM, in order:
#   1. backup: /home/nathan/backups/<YYYYMMDD-HHMMSS>-before-release-<commit>/ with the code,
#      .env, the running image's id, and the book's production/ and drafts/ (renders are not
#      copied; they are not touched by a release)
#   2. stops if the app log shows a POST or PUT in the last 15 minutes (someone is saving)
#   3. checks out the commit (detached; fails safely if it would overwrite the book's live edits)
#   4. pulls the images tagged with the commit if REGISTRY is set, else builds them on the VM.
#      CI pushes to REGISTRY=ghcr.io/nathanverrill/graphic-novel-writers-room on main. The repo
#      is private, so the VM logs in once: a classic GitHub token with read:packages only,
#        echo <token> | sudo docker login ghcr.io -u nathanverrill --password-stdin
#   5. sets APP_TAG in .env, recreates app, sheets and art, waits for /healthz
#   6. not healthy in 3 minutes: puts back the previous commit and tag, and says so
#
# Each release is a line in ~/writers-room/.releases (time, commit, tag), which --rollback reads.
set -euo pipefail

PROJECT=${PROJECT:-voltaic-quest-502915-u7}
ZONE=${ZONE:-us-central1-a}
NAME=${NAME:-writers-room}
DIR=${DIR:-/home/nathan/writers-room}
BACKUPS=${BACKUPS:-/home/nathan/backups}
BOOK=${BOOK:-prosperity-book}
REGISTRY=${REGISTRY:-}

target=${1:?usage: release.sh <commit> | --rollback}
if [ "$target" != "--rollback" ]; then
  # must be a commit the VM can fetch: pushed, not just local
  sha=$(git rev-parse --verify "$target^{commit}")
  git branch -r --contains "$sha" | grep -q . || { echo "commit $sha is not pushed"; exit 1; }
else
  sha=--rollback
fi

gcloud compute ssh "$NAME" --project "$PROJECT" --zone "$ZONE" --command "
  set -euo pipefail
  cd $DIR
  DC='sudo docker compose -f docker-compose.yml -f deploy/gcp/caddy.yml'
  sha='$sha'
  prev_sha=\$(sudo git rev-parse HEAD)
  prev_tag=\$(grep '^APP_TAG=' .env | cut -d= -f2 || true)

  if [ \"\$sha\" = --rollback ]; then
    [ -f .releases ] && [ \$(wc -l < .releases) -ge 2 ] || { echo 'no earlier release in .releases'; exit 1; }
    sha=\$(tail -2 .releases | head -1 | cut -f2)
    echo \"== rollback to \$sha\"
  fi
  short=\${sha:0:7}
  tag=\$short; [ -n '$REGISTRY' ] && tag=\$sha   # CI tags the registry images with the full commit

  echo \"== now: \$prev_sha (tag \${prev_tag:-none}); releasing \$sha\"
  if [ -n \"${DRY:-}\" ]; then echo 'DRY: stopping here'; exit 0; fi

  echo '== 1. backup'
  b=$BACKUPS/\$(date -u +%Y%m%d-%H%M%S)-before-release-\$short
  sudo mkdir -p \$b
  sudo tar czf \$b/code.tgz --exclude=campaigns --exclude=instances --exclude=backups --exclude=art/data \
       --exclude=sheets/characters --exclude=logs --exclude=secrets --exclude=.git .
  sudo cp .env \$b/env
  sudo docker inspect -f '{{.Image}}' writers-room-app-1 | sudo tee \$b/app-image-id >/dev/null || true
  sudo tar czf \$b/book-text.tgz --exclude='campaigns/$BOOK/production/previous' campaigns/$BOOK/production campaigns/$BOOK/drafts
  echo \"   \$b\"

  echo '== 2. is anyone saving?'
  if sudo docker logs --since 15m writers-room-app-1 2>&1 | grep -E '\"(POST|PUT) ' | grep -v healthz | tail -3 | grep .; then
    [ -n \"${FORCE:-}\" ] || { echo 'someone saved in the last 15 minutes: not releasing (FORCE=1 to override)'; exit 1; }
  fi

  echo '== 3. checkout'
  sudo git fetch -q origin
  if sudo git diff --name-only \$prev_sha \$sha -- campaigns/ | grep -q .; then
    echo 'this commit changes files under campaigns/; a release is code only. Files:'
    sudo git diff --name-only \$prev_sha \$sha -- campaigns/ | head -20
    exit 1
  fi
  sudo git checkout -q --detach \$sha

  echo '== 4. images'
  if [ -n '$REGISTRY' ]; then
    REGISTRY='$REGISTRY' APP_TAG=\$tag \$DC pull app sheets art
  else
    REGISTRY=writers-room APP_TAG=\$tag GIT_SHA=\$short \$DC build app sheets art
  fi

  echo '== 5. start'
  uid=\$(grep '^ROOM_UID=' .env | cut -d= -f2); gid=\$(grep '^ROOM_GID=' .env | cut -d= -f2)
  sudo mkdir -p state && sudo chown \${uid:-1000}:\${gid:-1000} state   # job records (app/jobs.py)
  set_env() { if grep -q \"^\$1=\" .env; then sudo sed -i \"s|^\$1=.*|\$1=\$2|\" .env; else echo \"\$1=\$2\" | sudo tee -a .env >/dev/null; fi; }
  set_env APP_TAG \$tag
  [ -n '$REGISTRY' ] && set_env REGISTRY '$REGISTRY' || set_env REGISTRY writers-room
  \$DC up -d --no-deps app sheets art
  for i in \$(seq 1 36); do
    s=\$(sudo docker inspect -f '{{.State.Health.Status}}' writers-room-app-1 2>/dev/null || echo none)
    [ \"\$s\" = healthy ] && break; sleep 5
  done
  if [ \"\$s\" != healthy ]; then
    echo \"== 6. app is \$s after 3 minutes: putting back \$prev_sha\"
    sudo docker logs --tail 40 writers-room-app-1 || true
    sudo git checkout -q --detach \$prev_sha
    if [ -n \"\$prev_tag\" ]; then set_env APP_TAG \$prev_tag; else sudo sed -i '/^APP_TAG=/d;/^REGISTRY=/d' .env; fi
    \$DC up -d --no-deps --build app sheets art
    exit 1
  fi
  printf '%s\t%s\t%s\n' \"\$(date -u +%FT%TZ)\" \$sha \$tag | sudo tee -a .releases >/dev/null
  curl -s localhost:8000/healthz; echo
  echo \"== released \$short\"
"
