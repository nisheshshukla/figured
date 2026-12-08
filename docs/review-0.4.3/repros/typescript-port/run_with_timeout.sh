#!/bin/bash
# usage: run_with_timeout.sh SECONDS cmd args...   prints "KILLED after Ns (still running)" on timeout
secs=$1; shift
"$@" > ${TMPDIR:-/tmp}/rwt.$$ 2>&1 &
pid=$!
( sleep $secs; kill -9 $pid 2>/dev/null && echo "   $* -> KILLED after ${secs}s (still running)" ) &
killer=$!
wait $pid 2>/dev/null; kill $killer 2>/dev/null; wait $killer 2>/dev/null
grep -v "^ *[0-9]*: 0x\|^$\|<--- \|Mark-Compact\|Scavenge\|^=====\|Native stack trace" ${TMPDIR:-/tmp}/rwt.$$ | head -3; rm -f ${TMPDIR:-/tmp}/rwt.$$
