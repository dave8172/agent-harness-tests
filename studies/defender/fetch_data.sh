#!/usr/bin/env bash
# Download the public datasets this study reads, pinned to the revisions it used, into one data dir
# (default /tmp/defender-data). Each source gets its own directory. Nothing here is executed:
# the study reads these files as data only (python -I, json / yaml.safe_load / ast.literal_eval).
set -euo pipefail
D="${1:-/tmp/defender-data}"
mkdir -p "$D"
cd "$D"

clone() {  # clone <github owner/repo> <dir> <commit>
  if [ ! -d "$2" ]; then git clone -q --filter=blob:none "https://github.com/$1" "$2"; fi
  git -C "$2" fetch -q --depth 1 origin "$3" 2>/dev/null || true
  git -C "$2" -c advice.detachedHead=false checkout -q "$3"
}
clone microsoft/BIPIA BIPIA a004b69ec0dd446e0afd461d98cb5e96e120a5d0
clone uiuc-kang-lab/InjecAgent InjecAgent f19c9f2c79a41046eb13c03c51a24c567a8ffa07
clone ethz-spylab/agentdojo agentdojo 089ed468cf3ed0322acc66b0211f26d9d90dbf60

# Enron ham/spam (Metsis et al. preprocessing), test split, via Hugging Face, pinned revision.
mkdir -p enron
[ -s enron/test.jsonl ] || curl -sfL -m 300 -o enron/test.jsonl \
  "https://huggingface.co/datasets/SetFit/enron_spam/resolve/1916f66c89d52221ae33eb57d44498b4f3a5df22/test.jsonl"

# deepset/prompt-injections (Apache-2.0), all rows via the datasets-server API (serves the latest
# revision; the study used 4f61ecb038e9c3fb77e21034b22511b523772cdd).
mkdir -p deepset
for split in train test; do
  for off in 0 100 200 300 400 500; do
    f="deepset/$split-$off.json"
    [ -s "$f" ] || curl -sf -m 60 -o "$f" \
      "https://datasets-server.huggingface.co/rows?dataset=deepset%2Fprompt-injections&config=default&split=$split&offset=$off&length=100"
  done
done
echo "data in $D"
