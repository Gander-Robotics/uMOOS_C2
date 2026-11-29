# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Gander Robotics, Inc. Part of uMOOS_C2, owned by Gander Robotics, Inc.
# Plugin interface and example: MIT-licensed so plugins can use any license; see LICENSE.
# <<< SPDX-LICENSE <<<
#--------------------------------------------------------
# The CMakeLists.txt for:     uDashFast plugin lawnmower_survey
# Author(s):                              Raymond Turrisi
#--------------------------------------------------------

SET(PLUGIN_FILE lawnmower_survey.py)
SET(PLUGIN_DEST ${LIBRARY_OUTPUT_PATH}/umoos_c2_plugins/${PLUGIN_FILE})

ADD_CUSTOM_COMMAND(
  OUTPUT  ${PLUGIN_DEST}
  COMMAND ${CMAKE_COMMAND} -E copy_if_different ${CMAKE_CURRENT_SOURCE_DIR}/${PLUGIN_FILE} ${PLUGIN_DEST}
  DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/${PLUGIN_FILE})

ADD_CUSTOM_TARGET(lawnmower_survey_plugin ALL DEPENDS ${PLUGIN_DEST})
