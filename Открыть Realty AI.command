#!/bin/bash
set -eu
cd "$(dirname "$0")"
url=http://127.0.0.1:8877
ready(){ curl -fsS --noproxy '*' --max-time 1 "$url/api/health" 2>/dev/null | grep -q '"realty":"workspace"'; }
if ready; then open "$url"; exit 0; fi
(for i in {1..100}; do if ready; then open "$url"; break; fi; sleep .3; done) &
exec ./start.sh
