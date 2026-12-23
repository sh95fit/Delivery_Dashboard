#!/usr/bin/env bash
# [P8-b-2a-1] 서울 25개 구 경계 생성 — 원천 vuski/admdongkor ver20261001 (통계청 SGIS 행정동, 2026-10-01 기준)
# 행안부 10자리 코드(adm_cd2) 앞 2자리 11 = 서울, 앞 5자리로 구 병합. 결과만 커밋 (원본 34.6MB는 커밋 안 함)
set -euo pipefail
SRC=https://raw.githubusercontent.com/vuski/admdongkor/master/ver20261001/HangJeongDong_ver20261001.geojson
TMP=${TMPDIR:-/tmp}/hjd_20261001.geojson
OUT=frontend/public/geo/seoul_gu_20261001.json
[ -s "$TMP" ] || curl -fL -o "$TMP" "$SRC"
npx -y mapshaper "$TMP" \
  -filter 'String(adm_cd2).slice(0,2)=="11"' \
  -each 'sgg_cd=String(adm_cd2).slice(0,5), gu=adm_nm.split(" ")[1]' \
  -dissolve sgg_cd copy-fields=gu \
  -simplify 12% keep-shapes \
  -o "$OUT" format=geojson precision=0.00001
node -e "const g=require('./$OUT');const n=g.features.map(f=>f.properties.gu);console.log('구',n.length,n.join(','));if(n.length!==25)process.exit(1)"
ls -l "$OUT"
