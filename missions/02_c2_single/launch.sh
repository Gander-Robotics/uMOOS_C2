#!/bin/bash
# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
#--------------------------------------------------------------
#   Script: launch.sh
#  Mission: uMOOS_C2/missions/02_c2_single
#--------------------------------------------------------------
ME=$(basename "$0")
HERE=$(cd "$(dirname "$0")" && pwd)
TREE_BIN=$(cd "$HERE/../../bin" 2>/dev/null && pwd)
[ -n "$TREE_BIN" ] && export PATH="$TREE_BIN:$PATH"

TIME_WARP=1
JUST_MAKE="no"
PMV="no"
VNAME="abe"
MOOS_PORT="9000"
WEB_PORT="8800"
PASSWORD="${UMC2_PASSWORD:-takecontrol!}"

for ARGI; do
    if [ "${ARGI}" = "--help" -o "${ARGI}" = "-h" ]; then
        echo "$ME [OPTIONS] [time_warp]"
        echo "  --pmv              also run pMarineViewer, side by side"
        echo "  --just_make, -j    only build the targ files"
        echo "  --port=9000        MOOSDB port"
        echo "  --web=8800         uMOOS_C2 web port"
        echo "  --password=<str>   operator password for other devices"
        echo "                     (default: \$UMC2_PASSWORD or takecontrol!)"
        exit 0
    elif [ "${ARGI//[^0-9]/}" = "$ARGI" -a "$TIME_WARP" = 1 ]; then
        TIME_WARP=$ARGI
    elif [ "${ARGI}" = "--pmv" ]; then
        PMV="yes"
    elif [ "${ARGI}" = "--just_make" -o "${ARGI}" = "-j" ]; then
        JUST_MAKE="yes"
    elif [ "${ARGI:0:7}" = "--port=" ]; then
        MOOS_PORT="${ARGI#--port=}"
    elif [ "${ARGI:0:6}" = "--web=" ]; then
        WEB_PORT="${ARGI#--web=}"
    elif [ "${ARGI:0:11}" = "--password=" ]; then
        PASSWORD="${ARGI#--password=}"
    else
        echo "$ME: bad arg: $ARGI"
        exit 1
    fi
done

cd "$HERE"
if [ "$JUST_MAKE" = "no" ]; then
    # another mission on these ports would make pAntler attach the new apps to the old MOOSDB
    for P in $MOOS_PORT $WEB_PORT; do
        lsof -nP -iTCP:$P -sTCP:LISTEN >/dev/null 2>&1 && { echo "$ME: port $P is in use; another mission is running" >&2; exit 1; }
    done
fi
nsplug meta_abe.moos targ_abe.moos -i -f VNAME=$VNAME MOOS_PORT=$MOOS_PORT \
       WARP=$TIME_WARP PMV=$PMV WEB_PORT=$WEB_PORT PASSWORD=$PASSWORD
nsplug meta_abe.bhv targ_abe.bhv -i -f VNAME=$VNAME RETURN_PT=0,-20 LOITER_X=80 LOITER_Y=-120
[ "$JUST_MAKE" = "yes" ] && exit 0

pAntler targ_abe.moos >& /dev/null &
uMAC targ_abe.moos
kill -- -$$
