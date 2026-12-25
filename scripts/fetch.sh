#!/usr/bin/env bash
set -u

OUT=downloads
ERR=work/errors
mkdir -p "$OUT" "$ERR" work
: > "$OUT/manifest.txt"
printf '%s\n' "${URLS:-}" > work/urls.txt

COOKIE_ARGS=()
if [ -s work/cookies.txt ]; then
  COOKIE_ARGS=(--cookies work/cookies.txt)
fi

# default = yt-dlp's normal client selection. The rest are fallbacks for
# YouTube's "Sign in to confirm you're not a bot" check.
CLIENTS=(web_embedded web_safari ios tv android_vr default)

success=0
while IFS= read -r u; do
  u="${u%$'\r'}"
  u="$(printf '%s' "$u" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
  [ -z "$u" ] && continue
  case "$u" in
    \#*) continue ;;
    http://*|https://*) ;;
    *) echo "skip non-http URL: $u"; continue ;;
  esac

  echo "=== URL: $u"
  got=0
  for client in "${CLIENTS[@]}"; do
    echo "--- trying client: $client"
    args=("${COOKIE_ARGS[@]}" --no-warnings --newline --no-progress)
    if [ "$client" != "default" ]; then
      args+=(--extractor-args "youtube:player_client=$client")
    fi
    if [ -n "${SECTIONS:-}" ]; then
      args+=(--download-sections "$SECTIONS" --force-keyframes-at-cuts)
    fi
    args+=(
      -f "bv*[height<=${HEIGHT:-480}][ext=mp4]+ba[ext=m4a]/b[height<=${HEIGHT:-480}][ext=mp4]/b[height<=${HEIGHT:-480}]/best[height<=${HEIGHT:-480}]/best"
      --merge-output-format mp4
      --playlist-end "${MAX_ITEMS:-1}"
      -o "$OUT/%(id)s - %(title).100s.%(ext)s"
      "$u"
    )
    log="$ERR/${client}.log"
    if yt-dlp "${args[@]}" > "$log" 2>&1; then
      echo "OK client=$client"
      printf '%s\tOK\tclient=%s\n' "$u" "$client" >> "$OUT/manifest.txt"
      got=1
      success=$((success + 1))
      break
    else
      echo "client $client failed:"
      tail -n 3 "$log" || true
    fi
  done

  if [ "$got" -eq 0 ]; then
    echo "--- trying Invidious fallback"
    invlog="$ERR/invidious.log"
    if python3 scripts/invidious_fetch.py --url "$u" --height "${HEIGHT:-480}" --sections "${SECTIONS:-}" --out-dir "$OUT" > "$invlog" 2>&1; then
      echo "OK invidious"
      printf '%s\tOK\tfallback=invidious\n' "$u" >> "$OUT/manifest.txt"
      got=1
      success=$((success + 1))
    else
      echo "invidious fallback failed:"
      tail -n 8 "$invlog" || true
      echo "FAILED: $u"
      printf '%s\tFAILED\n' "$u" >> "$OUT/manifest.txt"
    fi
  fi
done < work/urls.txt

echo "URLs with at least one download: $success"
[ "$success" -gt 0 ]
