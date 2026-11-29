# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest

PLUG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "plug_pMarineViewer.moos")


@pytest.fixture
def pmv_plug_lines():
    from pymoos2.core.MissionReader import MissionReader
    assert os.path.isfile(PLUG), PLUG
    return MissionReader(PLUG, "pMarineViewer").get_config_lines()
