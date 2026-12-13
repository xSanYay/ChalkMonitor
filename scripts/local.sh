#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

settings=.env.local
default_port=8677
backend=developer
port=$default_port
api_key=
project=
location=asia-south1

load_settings() {
    if [[ ! -f "$settings" ]]; then
        return 1
    fi
    while IFS='=' read -r key value; do
        case "$key" in
            GEMINI_BACKEND) backend=$value ;;
            PORT) port=$value ;;
            GEMINI_API_KEY) api_key=$value ;;
            GOOGLE_CLOUD_PROJECT) project=$value ;;
            GOOGLE_CLOUD_LOCATION) location=$value ;;
        esac
    done < "$settings"
    return 0
}

valid_port() {
    [[ "$1" =~ ^[1-9][0-9]{0,4}$ ]] && (( $1 <= 65535 ))
}

case "${1:-}" in
    setup)
        if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
            printf 'Install Python 3.11 or newer, then rerun make dev setup.\n' >&2
            exit 1
        fi

        bash scripts/build-frontend.sh
        load_settings || true

        while true; do
            read -r -p "1. Choose Gemini Live backend (developer or vertex) [$backend]: " answer
            backend=${answer:-$backend}
            [[ "$backend" == developer || "$backend" == vertex ]] && break
            printf 'Enter developer or vertex.\n'
            backend=developer
        done

        if [[ "$backend" == developer ]]; then
            project=
            location=asia-south1
            while true; do
                if [[ -n "$api_key" ]]; then
                    read -r -s -p "2. Gemini API key [configured, press Enter to keep]: " answer
                else
                    read -r -s -p "2. Gemini API key: " answer
                fi
                printf '\n'
                api_key=${answer:-$api_key}
                [[ -n "$api_key" ]] && break
                printf 'Enter a Gemini API key.\n'
            done
        else
            api_key=
            while true; do
                read -r -p "2. Google Cloud project ID${project:+ [$project]}: " answer
                project=${answer:-$project}
                [[ -n "$project" ]] && break
                printf 'Enter a Google Cloud project ID.\n'
            done
            read -r -p "3. Google Cloud location [$location]: " answer
            location=${answer:-$location}
            if [[ -z "${GOOGLE_APPLICATION_CREDENTIALS:-}" && ! -f "${CLOUDSDK_CONFIG:-$HOME/.config/gcloud}/application_default_credentials.json" ]]; then
                printf 'Note: No local Application Default Credentials found. Run: gcloud auth application-default login\n'
            fi
        fi

        while true; do
            read -r -p "Choose the local port [$port]: " answer
            port=${answer:-$port}
            valid_port "$port" && break
            printf 'Enter a port from 1 to 65535.\n'
            port=$default_port
        done

        need_install=0
        if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
            printf 'Creating .venv\n'
            python3 -m venv .venv
            need_install=1
        fi
        reqs_hash=$(cksum requirements.txt)
        if [[ "$need_install" -eq 1 || ! -f .venv/.reqs-stamp ]] || [[ "$(cat .venv/.reqs-stamp)" != "$reqs_hash" ]]; then
            printf 'Installing Python dependencies in .venv\n'
            .venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
            printf '%s\n' "$reqs_hash" > .venv/.reqs-stamp
        else
            printf 'Python dependencies up to date in .venv\n'
        fi

        temporary_settings=$(mktemp .env.local.XXXXXX)
        trap 'rm -f -- "$temporary_settings"' EXIT
        {
            printf 'GEMINI_BACKEND=%s\n' "$backend"
            printf 'PORT=%s\n' "$port"
            if [[ "$backend" == developer ]]; then
                printf 'GEMINI_API_KEY=%s\n' "$api_key"
            else
                printf 'GOOGLE_CLOUD_PROJECT=%s\n' "$project"
                printf 'GOOGLE_CLOUD_LOCATION=%s\n' "$location"
            fi
        } > "$temporary_settings"
        mv -- "$temporary_settings" "$settings"
        printf 'Setup complete. Start Chalk Monitor with make dev run.\n'
        ;;
    run)
        if ! load_settings || [[ ! -x .venv/bin/python ]]; then
            printf 'Run make dev setup first.\n' >&2
            exit 1
        fi
        if ! valid_port "$port" || [[ "$backend" != developer && "$backend" != vertex ]]; then
            printf 'Invalid local settings. Rerun make dev setup.\n' >&2
            exit 1
        fi

        unset K_SERVICE
        export GEMINI_BACKEND="$backend"
        if [[ "$backend" == developer ]]; then
            unset GOOGLE_CLOUD_PROJECT GOOGLE_CLOUD_LOCATION
            GEMINI_API_KEY=${GEMINI_API_KEY:-${GOOGLE_API_KEY:-$api_key}}
            if [[ -z "$GEMINI_API_KEY" ]]; then
                printf 'Gemini API key is missing. Rerun make dev setup.\n' >&2
                exit 1
            fi
            export GEMINI_API_KEY
        else
            unset GEMINI_API_KEY GOOGLE_API_KEY
            GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT:-$project}
            GOOGLE_CLOUD_LOCATION=${GOOGLE_CLOUD_LOCATION:-$location}
            if [[ -z "$GOOGLE_CLOUD_PROJECT" || -z "$GOOGLE_CLOUD_LOCATION" ]]; then
                printf 'Vertex project or location is missing. Rerun make dev setup.\n' >&2
                exit 1
            fi
            export GOOGLE_CLOUD_PROJECT GOOGLE_CLOUD_LOCATION
        fi

        bash scripts/build-frontend.sh
        printf 'Open http://127.0.0.1:%s (%s backend). Press Ctrl+C to stop.\n' "$port" "$backend"
        exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "$port"
        ;;
    *)
        printf 'Usage: %s {setup|run}\n' "$0" >&2
        exit 1
        ;;
esac
