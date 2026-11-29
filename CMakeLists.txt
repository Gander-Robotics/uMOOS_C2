# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
#=======================================================================
# uMOOS_C2: browser C2 console for MOOS-IvP, a pymoos2 package app
#=======================================================================
cmake_minimum_required(VERSION 3.10)
project(uMOOS_C2 NONE)

get_filename_component(UMOOS_C2_BIN_DIR "${CMAKE_SOURCE_DIR}/bin" ABSOLUTE)
get_filename_component(UMOOS_C2_LIB_DIR "${CMAKE_SOURCE_DIR}/lib" ABSOLUTE)
set(EXECUTABLE_OUTPUT_PATH "${UMOOS_C2_BIN_DIR}" CACHE PATH "")
set(LIBRARY_OUTPUT_PATH    "${UMOOS_C2_LIB_DIR}" CACHE PATH "")

#=======================================================================
# Find pymoos2
#   Python: -DPYMOOS2_PYTHON, the active venv, ../venv, or python3 on PATH
#=======================================================================
find_program(PYMOOS2_PYTHON NAMES python3 python
             HINTS ENV VIRTUAL_ENV "${CMAKE_SOURCE_DIR}/../venv" PATH_SUFFIXES bin)
execute_process(COMMAND "${PYMOOS2_PYTHON}" -m pymoos2 --cmake-dir
                OUTPUT_VARIABLE PyMOOS2_DIR OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
find_package(PyMOOS2 QUIET)
if(NOT PyMOOS2_FOUND)
  message(FATAL_ERROR "pymoos2 is not importable with ${PYMOOS2_PYTHON}. Install it there "
                      "(pip install pymoos2 fastapi uvicorn websockets pillow), or point the build "
                      "at the Python that has it: PYMOOS2_PYTHON=<python> ./build.sh")
endif()

add_subdirectory(src)
