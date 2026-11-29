#!/bin/bash
# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
#--------------------------------------------------------------
#   Script: launch_shoreside.sh
#  Mission: uMOOS_C2/missions/03_c2_shoreside
#--------------------------------------------------------------
ME=$(basename "$0")
HERE=$(cd "$(dirname "$0")" && pwd)
TREE_BIN=$(cd "$HERE/../../bin" 2>/dev/null && pwd)
[ -n "$TREE_BIN" ] && export PATH="$TREE_BIN:$PATH"

TIME_WARP=1
JUST_MAKE="no"
AUTO="no"
PMV="no"
MOOS_PORT="9000"
PSHARE_PORT="9200"
WEB_PORT="8800"
VNAMES="abe"
PASSWORD="${UMC2_PASSWORD:-takecontrol!}"

for ARGI; do
    if [ "${ARGI}" = "--help" -o "${ARGI}" = "-h" ]; then
        echo "$ME [OPTIONS] [time_warp]"
        echo "  --pmv                also run pMarineViewer, side by side"
        echo "  --just_make, -j      only build the targ file"
        echo "  --auto               launched by launch.sh; no uMAC"
        echo "  --mport=9000         MOOSDB port"
        echo "  --pshare=9200        shoreside pShare port"
        echo "  --web=8800           uMOOS_C2 web port"
        echo "  --vnames=abe         colon-separated vehicle names (cmd folio)"
        echo "  --password=<str>     operator password for other devices"
        exit 0
    elif [ "${ARGI//[^0-9]/}" = "$ARGI" -a "$TIME_WARP" = 1 ]; then
        TIME_WARP=$ARGI
    elif [ "${ARGI}" = "--pmv" ]; then
        PMV="yes"
    elif [ "${ARGI}" = "--just_make" -o "${ARGI}" = "-j" ]; then
        JUST_MAKE="yes"
    elif [ "${ARGI}" = "--auto" ]; then
        AUTO="yes"
    elif [ "${ARGI:0:8}" = "--mport=" ]; then
        MOOS_PORT="${ARGI#--mport=}"
    elif [ "${ARGI:0:9}" = "--pshare=" ]; then
        PSHARE_PORT="${ARGI#--pshare=}"
    elif [ "${ARGI:0:6}" = "--web=" ]; then
        WEB_PORT="${ARGI#--web=}"
    elif [ "${ARGI:0:9}" = "--vnames=" ]; then
        VNAMES="${ARGI#--vnames=}"
    elif [ "${ARGI:0:11}" = "--password=" ]; then
        PASSWORD="${ARGI#--password=}"
    else
        echo "$ME: bad arg: $ARGI"
        exit 1
    fi
done

cd "$HERE"
nsplug meta_shoreside.moos targ_shoreside.moos -i -f MOOS_PORT=$MOOS_PORT \
       PSHARE_PORT=$PSHARE_PORT WARP=$TIME_WARP PMV=$PMV WEB_PORT=$WEB_PORT \
       VNAMES=$VNAMES PASSWORD=$PASSWORD
[ "$JUST_MAKE" = "yes" ] && exit 0

pAntler targ_shoreside.moos >& /dev/null &
if [ "$AUTO" = "no" ]; then
    uMAC targ_shoreside.moos
    kill -- -$$
fi
