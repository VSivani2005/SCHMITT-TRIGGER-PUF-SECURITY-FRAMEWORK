#!/usr/bin/env bash
# Simulate puf_top with Icarus Verilog (>= 11). Takes ~1-3 minutes.
# BEHAV_CLK replaces the MMCM primitive with a behavioural model.
set -e
cd "$(dirname "$0")"
iverilog -g2012 -DBEHAV_CLK -o puf_sim.vvp ../rtl/*.v tb_puf_top.v
vvp puf_sim.vvp
