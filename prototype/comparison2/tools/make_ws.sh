#!/bin/sh
# make_ws.sh <aye|ts> <name> [folder with the starting program]
C=$(cd "$(dirname "$0")/.." && pwd); D=$(cd "$C/../.." && pwd); W=$C/ws/$2
mkdir -p $W; cp $C/spec/SPEC.md $C/spec/FAKE.md $W/; cp $C/spec/visible/stage0.json $W/scenarios.json
for c in check test next; do printf '#!/bin/sh\nexec python3 %s/tools/tool.py %s %s %s "$@"\n' $C $1 $W $c > $W/$c; chmod +x $W/$c; done
if [ $1 = aye ]; then
  python3 -c "d=open('$D/DESIGN.md').read(); open('$W/GUIDE.md','w').write(d.split('<!-- guide:start -->')[1].split('<!-- guide:end -->')[0].strip()+'\n')"
  printf '#!/bin/sh\nAYE_LOG=%s.lookups exec python3 %s/prototype/aye.py "$@"\n' $W $D > $W/aye; chmod +x $W/aye
fi
[ -n "$3" ] && cp -R "$3"/. $W/
exit 0
