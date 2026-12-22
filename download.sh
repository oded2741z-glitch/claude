#!/bin/bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root: sudo bash download.sh"
    exit 1
fi

APT_PACKAGES="unclutter evtest ffmpeg x11vnc vlc onboard gir1.2-atspi-2.0"
CHROME_URL="https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb"
CHROME_DEB="google-chrome-stable_current_amd64.deb"
ATTEMPTS=5

OUT="$(cd "$(dirname "$0")" && pwd)/kiosk-offline"
DEB_DIR="${OUT}/debs"

for cmd in wget apt-ftparchive dpkg-deb; do
    if ! command -v "${cmd}" >/dev/null; then
        echo "Missing command: ${cmd}"
        exit 1
    fi
done

if [ "${1:-}" = "--clean" ]; then
    echo "Removing previous downloads"
    rm -rf "${OUT}"
fi

mkdir -p "${DEB_DIR}"
rm -f "${OUT}/complete"
MISSING=()

echo "[1/3] Updating package lists"
updated=0
for attempt in $(seq 1 "${ATTEMPTS}"); do
    if apt-get -o Acquire::Retries=3 update --error-on=any; then
        updated=1
        break
    fi
    echo "  retry ${attempt}/${ATTEMPTS}: apt-get update"
    sleep 5
done
if [ "${updated}" -ne 1 ]; then
    echo "Failed to update package lists. Check the internet connection and run download.sh again."
    exit 1
fi

cd "${DEB_DIR}"
rm -f ./*_i386.deb

echo "[2/3] Downloading Google Chrome"
CHROME_DEPS=""
if [ "$(dpkg-deb -f "${CHROME_DEB}" Package 2>/dev/null || true)" != "google-chrome-stable" ]; then
    rm -f "${CHROME_DEB}"
    for attempt in $(seq 1 "${ATTEMPTS}"); do
        if wget --tries=3 --timeout=60 -q -O "${CHROME_DEB}.part" "${CHROME_URL}" \
            && [ "$(dpkg-deb -f "${CHROME_DEB}.part" Package 2>/dev/null || true)" = "google-chrome-stable" ]; then
            mv "${CHROME_DEB}.part" "${CHROME_DEB}"
            break
        fi
        rm -f "${CHROME_DEB}.part"
        echo "  retry ${attempt}/${ATTEMPTS}: google-chrome-stable"
        sleep 5
    done
fi
if [ -s "${CHROME_DEB}" ]; then
    while IFS= read -r group; do
        alts="$(tr '|' '\n' <<< "${group}" | sed 's/(.*)//; s/:any//; s/[[:space:]]//g' | grep -v '^$' || true)"
        pick=""
        for alt in ${alts}; do
            info="$(apt-cache show --no-all-versions "${alt}:amd64" 2>/dev/null || true)"
            if grep -q '^Version:' <<< "${info}"; then
                pick="${alt}"
                break
            fi
        done
        if [ -z "${pick}" ]; then
            for alt in ${alts}; do
                pick="$(apt-cache showpkg "${alt}" 2>/dev/null | sed -n '/^Reverse Provides:/,$p' | sed -n '2p' | awk '{print $1}' | sed 's/:.*//' || true)"
                if [ -n "${pick}" ]; then
                    break
                fi
            done
        fi
        if [ -n "${pick}" ]; then
            CHROME_DEPS="${CHROME_DEPS} ${pick}"
        fi
    done < <(dpkg-deb -f "${CHROME_DEB}" Depends | tr ',' '\n')
else
    MISSING+=("google-chrome-stable")
fi

echo "[3/3] Downloading apt packages"
mapfile -t PKGS < <(apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks --no-replaces --no-enhances ${APT_PACKAGES} ${CHROME_DEPS} \
    | grep -E '^[a-z0-9]' | sed 's/:amd64$//' | grep -v ':' | grep -vx 'google-chrome-stable' | sort -u)

total="${#PKGS[@]}"
count=0
for pkg in "${PKGS[@]}"; do
    count=$((count + 1))
    info="$(apt-cache show --no-all-versions "${pkg}:amd64" 2>/dev/null || true)"
    ver="$(sed -n 's/^Version: //p' <<< "${info}" | head -n 1)"
    arch="$(sed -n 's/^Architecture: //p' <<< "${info}" | head -n 1)"
    if [ -z "${ver}" ] || { [ "${arch}" != "amd64" ] && [ "${arch}" != "all" ]; }; then
        continue
    fi
    file="${pkg}_${ver//:/%3a}_${arch}.deb"
    if [ -s "${file}" ]; then
        continue
    fi
    echo "  [${count}/${total}] ${pkg}"
    ok=0
    for attempt in $(seq 1 "${ATTEMPTS}"); do
        rm -f "${file}"
        if apt-get -o Acquire::Retries=3 download "${pkg}:amd64" >/dev/null 2>&1 && [ -s "${file}" ]; then
            ok=1
            break
        fi
        echo "    retry ${attempt}/${ATTEMPTS}"
        sleep 5
    done
    if [ "${ok}" -ne 1 ]; then
        rm -f "${file}"
        MISSING+=("${pkg}")
    fi
done

apt-ftparchive packages . > Packages
for pkg in ${APT_PACKAGES} google-chrome-stable; do
    if ! grep -q "^Package: ${pkg}$" Packages; then
        MISSING+=("${pkg}")
    fi
done

if [ "${#MISSING[@]}" -gt 0 ]; then
    echo
    echo "Not downloaded (${#MISSING[@]}):"
    for m in $(printf '%s\n' "${MISSING[@]}" | sort -u); do
        echo "  ${m}"
    done
    echo
    echo "Run download.sh again to continue. Files already downloaded are kept."
    exit 1
fi

touch "${OUT}/complete"

echo
echo "Done. Files saved to: ${OUT}"
echo "Copy setup.sh and the kiosk-offline folder to the tablet."
