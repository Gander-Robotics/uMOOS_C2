#!/bin/bash
# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
# Builds uMOOS_C2: bin/uMOOS_C2 and lib/umoos_c2_plugins/.
#   ./build.sh [cmake build args, e.g. -j4]
#   PYMOOS2_PYTHON=<python> ./build.sh   to choose the interpreter with pymoos2
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
cmake -S "$HERE" -B "$HERE/build" ${PYMOOS2_PYTHON:+-DPYMOOS2_PYTHON="$PYMOOS2_PYTHON"}
cmake --build "$HERE/build" "$@"
