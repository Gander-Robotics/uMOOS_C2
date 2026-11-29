# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<

#--------------------------------------------------------
# The CMakeLists.txt for:                       uMOOS_C2
# Author(s):                              Raymond Turrisi
#--------------------------------------------------------

pymoos2_add_package_app(NAME uMOOS_C2 PACKAGE umoos_c2 REQUIRES fastapi uvicorn)
