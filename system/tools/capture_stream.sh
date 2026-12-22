#!/usr/bin/env bash
# Record a fixed-length segment from a YouTube live stream or a direct HLS (.m3u8) URL.
#
#   tools/capture_stream.sh <url> <camera_id> [minutes=60] [max_height=1080]
#
# Output: data/raw/<camera_id>/<yyyymmdd-HHMMSS>.mp4 (no audio).
# Every capture is logged in data/raw/SOURCES.csv (URL, time, length) for the report.
# Tips: record in daylight; start during a GREEN phase so the first red start is observed (SDD 3.7).
# YouTube bot check: set COOKIES_BROWSER=chrome (or safari/firefox) to reuse a logged-in session.
set -euo pipefail

url="${1:?url}"; cam="${2:?camera_id}"; mins="${3:-60}"; maxh="${4:-1080}"
secs=$((mins * 60))
dir="data/raw/${cam}"; mkdir -p "$dir"
ts="$(date +%Y%m%d-%H%M%S)"
out="${dir}/${ts}.mp4"

if [[ "$url" == *.m3u8* || "$url" == rtsp://* ]]; then
  ffmpeg -hide_banner -loglevel warning -y -i "$url" -t "$secs" -an -c:v copy "$out"
else
  cookies=(); [[ -n "${COOKIES_BROWSER:-}" ]] && cookies=(--cookies-from-browser "$COOKIES_BROWSER")
  # yt-dlp's native HLS downloader: on some networks ffmpeg cannot reach googlevideo directly.
  # A live stream never ends, so stop it after the requested duration (exit 124 = stopped on time).
  # Record to MPEG-TS (survives being stopped mid-stream), then remux to MP4.
  ts_file="${out%.mp4}.ts"
  timeout "$secs" yt-dlp ${cookies[@]+"${cookies[@]}"} -q --no-part --hls-use-mpegts \
    --downloader native -f "bv*[height<=${maxh}]/b[height<=${maxh}]" -o "$ts_file" "$url" \
    || [[ $? -eq 124 ]] || { echo "yt-dlp failed"; exit 1; }
  [[ -s "$ts_file" ]] || { echo "nothing recorded (network/bot check?)"; exit 1; }
  ffmpeg -hide_banner -loglevel error -y -i "$ts_file" -an -c:v copy "$out" && rm -f "$ts_file"
fi

[[ -f data/raw/SOURCES.csv ]] || echo "file,camera_id,url,captured_at,minutes,terms_note" > data/raw/SOURCES.csv
echo "${out},${cam},${url},${ts},${mins}," >> data/raw/SOURCES.csv
echo "saved $out"
