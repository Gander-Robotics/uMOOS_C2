#!/bin/bash
# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
#--------------------------------------------------------------
#   Script: launch.sh
#  Mission: uMOOS_C2/missions/03_c2_shoreside
#  Launches abe (kayak, 9001/9201), with --amt=2 also ben (heron,
#  9002/9202), then the shoreside (9000/9200) with uMOOS_C2 on the web
#  port, then uMAC. Refuses to start if another mission holds the ports:
#  pAntler would otherwise attach the new apps to the old MOOSDB.
#--------------------------------------------------------------
ME=$(basename "$0")
HERE=$(cd "$(dirname "$0")" && pwd)

TIME_WARP=1
JUST_MAKE=""
PMV=""
WEB=""
PASSWORD=""
AMT=1

for ARGI; do
    if [ "${ARGI}" = "--help" -o "${ARGI}" = "-h" ]; then
        echo "$ME [OPTIONS] [time_warp]"
        echo "  --amt=1            vehicles: 1 (abe) or 2 (abe, ben)"
        echo "  --pmv              also run pMarineViewer on the shoreside"
        echo "  --just_make, -j    only build the targ files"
        echo "  --web=8800         uMOOS_C2 web port"
        echo "  --password=<str>   operator password for other devices"
        exit 0
    elif [ "${ARGI//[^0-9]/}" = "$ARGI" -a "$TIME_WARP" = 1 ]; then
        TIME_WARP=$ARGI
    elif [ "${ARGI:0:6}" = "--amt=" ]; then
        AMT="${ARGI#--amt=}"
    elif [ "${ARGI}" = "--pmv" ]; then
        PMV="--pmv"
    elif [ "${ARGI}" = "--just_make" -o "${ARGI}" = "-j" ]; then
        JUST_MAKE="-j"
    elif [ "${ARGI:0:6}" = "--web=" ]; then
        WEB="$ARGI"
    elif [ "${ARGI:0:11}" = "--password=" ]; then
        PASSWORD="$ARGI"
    else
        echo "$ME: bad arg: $ARGI"
        exit 1
    fi
done

cd "$HERE"
if [ -z "$JUST_MAKE" ]; then
    PORTS="9000 9001 9200 9201 ${WEB#--web=}"; [ -z "$WEB" ] && PORTS="$PORTS 8800"
    [ "$AMT" -ge 2 ] && PORTS="$PORTS 9002 9202"
    for P in $PORTS; do
        lsof -nP -iTCP:$P -sTCP:LISTEN >/dev/null 2>&1 && { echo "$ME: port $P is in use; another mission is running" >&2; exit 1; }
    done
fi
VNAMES="abe"
./launch_vehicle.sh --auto --vname=abe --vtype=kayak --vlen=4 --color=yellow --mport=9001 --pshare=9201 \
    --start_pos=x=0,y=-20,heading=180,speed=0 --return_pt=0,-20 --loiter=80,-120 $JUST_MAKE $TIME_WARP
if [ "$AMT" -ge 2 ]; then
    VNAMES="abe:ben"
    ./launch_vehicle.sh --auto --vname=ben --vtype=heron --vlen=4 --color=dodger_blue --mport=9002 --pshare=9202 \
        --start_pos=x=-60,y=-40,heading=180,speed=0 --return_pt=-60,-40 --loiter=-60,-130 $JUST_MAKE $TIME_WARP
fi
./launch_shoreside.sh --auto --mport=9000 --pshare=9200 --vnames=$VNAMES $PMV $WEB $PASSWORD $JUST_MAKE $TIME_WARP
[ -n "$JUST_MAKE" ] && exit 0

uMAC targ_shoreside.moos
kill -- -$$
