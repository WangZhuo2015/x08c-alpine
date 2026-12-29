 # Included in the private GPU image only. No display owner or USB login.
 echo "GPU probe=$tag"
 gpu_draw() {
  if [ -e /dev/mmcblk0 ]; then echo "unexpected storage"; return 1; fi
  if [ "$(grep -c ' matches$' /snapshot)" != 5 ]; then
   echo 'SKIP clock profile mismatch'; return 77
  fi
  /bin/gpu-launch check || return 1
  if [ ! -c /dev/dri/renderD128 ]; then echo 'SKIP no render node'; return 77; fi
  for f in /dev/dri/renderD128 /dev/pvr_sync; do
   [ -c "$f" ] || continue
   chown 65534:65534 "$f" && chmod 0600 "$f" || return 1
  done
  echo 'interrupts before draw'
  grep -Ei 'pvr|rgx|clark| 217 ' /proc/interrupts
  /bin/gpu-launch draw
 }
 log "GPU preflight $tag"
 gpu_draw >/gpu.log 2>&1
 result=$?
 while read -r line; do log "GPU $line"; done </gpu.log
 cat /gpu.log
 echo "gpu_result=$result"
 log "GPU result=$result"
 echo 'interrupts after draw'
 grep -Ei 'pvr|rgx|clark| 217 ' /proc/interrupts
