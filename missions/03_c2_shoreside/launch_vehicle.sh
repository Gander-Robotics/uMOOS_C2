#!/bin/bash
# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
#--------------------------------------------------------------
#   Script: launch_vehicle.sh
#  Mission: uMOOS_C2/missions/03_c2_shoreside
#--------------------------------------------------------------
ME=$(basename "$0")
HERE=$(cd "$(dirname "$0")" && pwd)

TIME_WARP=1
JUST_MAKE="no"
AUTO="no"
VNAME="abe"
VTYPE="kayak"
VLEN="4"
MOOS_PORT="9001"
PSHARE_PORT="9201"
SHORE_IP="localhost"
SHORE_PSHARE="9200"
START_POS="x=0,y=-20,heading=180,speed=0"
RETURN_PT="0,-20"
LOITER_X="80"
LOITER_Y="-120"
COLOR="yellow"

for ARGI; do
    if [ "${ARGI}" = "--help" -o "${ARGI}" = "-h" ]; then
        echo "$ME [OPTIONS] [time_warp]"
        echo "  --just_make, -j      only build the targ files"
        echo "  --auto               launched by launch.sh; no uMAC"
        echo "  --vname=abe          vehicle name"
        echo "  --vtype=kayak        shape: kayak, heron, auv, ship, mokai ..."
        echo "  --vlen=4             length in meters"
        echo "  --mport=9001         MOOSDB port"
        echo "  --pshare=9201        this vehicle's pShare port"
        echo "  --shore_ip=localhost --shore_pshare=9200"
        echo "  --start_pos=x=0,y=-20,heading=180,speed=0"
        echo "  --return_pt=0,-20    default return point"
        echo "  --loiter=80,-120     default loiter center"
        echo "  --color=yellow"
        exit 0
    elif [ "${ARGI//[^0-9]/}" = "$ARGI" -a "$TIME_WARP" = 1 ]; then
        TIME_WARP=$ARGI
    elif [ "${ARGI}" = "--just_make" -o "${ARGI}" = "-j" ]; then
        JUST_MAKE="yes"
    elif [ "${ARGI}" = "--auto" ]; then
        AUTO="yes"
    elif [ "${ARGI:0:8}" = "--vname=" ]; then
        VNAME="${ARGI#--vname=}"
    elif [ "${ARGI:0:8}" = "--vtype=" ]; then
        VTYPE="${ARGI#--vtype=}"
    elif [ "${ARGI:0:7}" = "--vlen=" ]; then
        VLEN="${ARGI#--vlen=}"
    elif [ "${ARGI:0:8}" = "--mport=" ]; then
        MOOS_PORT="${ARGI#--mport=}"
    elif [ "${ARGI:0:9}" = "--pshare=" ]; then
        PSHARE_PORT="${ARGI#--pshare=}"
    elif [ "${ARGI:0:11}" = "--shore_ip=" ]; then
        SHORE_IP="${ARGI#--shore_ip=}"
    elif [ "${ARGI:0:15}" = "--shore_pshare=" ]; then
        SHORE_PSHARE="${ARGI#--shore_pshare=}"
    elif [ "${ARGI:0:12}" = "--start_pos=" ]; then
        START_POS="${ARGI#--start_pos=}"
    elif [ "${ARGI:0:12}" = "--return_pt=" ]; then
        RETURN_PT="${ARGI#--return_pt=}"
    elif [ "${ARGI:0:9}" = "--loiter=" ]; then
        LOITER_X="${ARGI#--loiter=}"; LOITER_Y="${LOITER_X#*,}"; LOITER_X="${LOITER_X%%,*}"
    elif [ "${ARGI:0:8}" = "--color=" ]; then
        COLOR="${ARGI#--color=}"
    else
        echo "$ME: bad arg: $ARGI"
        exit 1
    fi
done

cd "$HERE"
nsplug meta_vehicle.moos targ_$VNAME.moos -i -f VNAME=$VNAME VTYPE=$VTYPE VLEN=$VLEN MOOS_PORT=$MOOS_PORT \
       PSHARE_PORT=$PSHARE_PORT SHORE_IP=$SHORE_IP SHORE_PSHARE=$SHORE_PSHARE \
       WARP=$TIME_WARP START_POS=$START_POS COLOR=$COLOR
nsplug meta_vehicle.bhv targ_$VNAME.bhv -i -f VNAME=$VNAME RETURN_PT=$RETURN_PT LOITER_X=$LOITER_X LOITER_Y=$LOITER_Y
[ "$JUST_MAKE" = "yes" ] && exit 0

pAntler targ_$VNAME.moos >& /dev/null &
if [ "$AUTO" = "no" ]; then
    uMAC targ_$VNAME.moos
    kill -- -$$
fi
