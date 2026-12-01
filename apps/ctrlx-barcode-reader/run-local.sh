#!/usr/bin/env bash
# Run the app WITHOUT building a snap - the fastest development loop.
#
#   ./run-local.sh                      web UI + settings only (Data Layer disabled)
#   ./run-local.sh --login              the same, but like a device opened without the ctrlX menu (IXON web view):
#                                         the API needs a token, the page shows its login screen (or an anonymous
#                                         view, if the app offers one); dev users kit-admin (ctrlX admin),
#                                         kit-configure, kit-operate, kit-view, kit-none (no permission) - the password
#                                         is the user name (src/app/dev_login.py). APP_DEV_TOKEN_SECONDS=60: tokens
#                                         expire after a minute (the "Session expired" login)
#   (eval "$(../../tools/ctrlx.py env)"; ./run-local.sh)
#                                       + Data Layer provider against the default device of
#                                         devices.toml (or set CTRLX_HOST/CTRLX_SSL_PORT/...): a COREvirtual
#                                         (port forwarding, seen from the App Build Environment;
#                                          needs ctrlx-datalayer installed in the venv + the
#                                          ctrlx-datalayer .deb on this machine)
#
# Open http://127.0.0.1:8080/<snap-name>/  (auth disabled locally via APP_DEV_NO_AUTH=1; --login: APP_DEV_LOGIN=1)
# App data is emulated in ./.dev/solutions/activeConfiguration/<snap-name>/settings.json
#
# OpenCV, numpy, zxing-cpp and Aravis are not on the build VM: README.md "Local development" puts them
# into .dev/pylib and .dev/aravis (git-ignored); PyGObject is the VM's python3-gi. Without them the web UI
# runs, reads end with "Aravis is not available".
#
# UI feedback overlay (dev only, the kit's tools/ui-feedback/overlay.js): Alt+click an element of the page, type a
# note -> ./.dev/feedback.json; the skill /ui-feedback works through the notes. APP_DEV_FEEDBACK=0 ./run-local.sh: off.
# Reaching the page from outside the VM (port forwarding): APP_DEV_HTTP_HOST=0.0.0.0 ./run-local.sh
set -euo pipefail
cd "$(dirname "$0")"
eval "$(./dev-env.sh)"
if [ "${1:-}" = "--login" ]; then
  export APP_DEV_LOGIN=1
  unset APP_DEV_NO_AUTH
else
  export APP_DEV_NO_AUTH=1
fi
overlay="$(cd ../.. && pwd)/tools/ui-feedback/overlay.js"
if [ "${APP_DEV_FEEDBACK:-}" != "0" ] && [ -f "$overlay" ]; then
  export APP_DEV_FEEDBACK="$overlay"
else
  unset APP_DEV_FEEDBACK
fi
exec python3 -m app.main
