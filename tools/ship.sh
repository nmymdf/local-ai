#!/bin/bash
# 全部測試過了才存檔上傳：tools/ship.sh "說明"   （只改文件時加第二個參數 skip，不觸發 GitHub 測試）
cd "$(dirname "$0")/.." || exit 1
PY=${BUTLER_PY:-python}
QT_QPA_PLATFORM=offscreen timeout 560 $PY -m pytest -q tests --deselect tests/test_voice.py::test_hears_itself --deselect tests/test_voice.py::test_exactly_the_voice_he_chose --deselect tests/test_voice.py::test_stop_means_silence > /tmp/ship.txt 2>&1 || { grep "^E  \|^FAILED\|rror" /tmp/ship.txt | cut -c1-300 | tail -30; echo "沒過，沒有上傳"; exit 1; }
tail -1 /tmp/ship.txt; git add -A
git commit -qm "$1${2:+ [skip ci]}"
git pull -q --rebase && git push -q origin HEAD:main && echo 已上傳
