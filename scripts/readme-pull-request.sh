#!/usr/bin/env bash
# Run after readme-downloads.py on a fresh checkout of main.
set -euo pipefail

branch=automation/readme-downloads
ref=refs/heads/$branch
files=(README.md linux/README.md)
remote=$(git ls-remote origin "$ref")
previous=${remote%%[[:space:]]*}
if [[ -n $previous ]]; then
    git fetch --depth=1 origin "$ref"
fi

# Compare with the pending proposal as well as main. A retry after a failed
# PR creation should still open the PR without publishing another commit.
if [[ -z $previous ]] || ! git diff --quiet "$previous" -- "${files[@]}"; then
    git switch -c "$branch"
    git -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
        commit -m 'docs: refresh published downloads' -- "${files[@]}"
    git push --force-with-lease="$ref:$previous" origin "HEAD:$ref"
fi

existing=$(gh pr list --state open --base main --head "$branch" --json number --jq '.[0].number // empty')
if [[ -z $existing ]]; then
    gh pr create --base main --head "$branch" \
        --title 'docs: обновить ссылки на опубликованные сборки' \
        --body 'Проверьте версии и ссылки на пакеты в README и руководстве Linux перед слиянием.'
fi
