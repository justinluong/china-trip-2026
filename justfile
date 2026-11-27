port := "8026"
chrome := "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

default:
    @just --list

# --- code: run before committing --------------------------------------------------------

# Create the .venv with the dev tools.
[group('code')]
install:
    uv sync

# Lint, format and typecheck the build script.
[group('code')]
clean:
    uv run ruff check --fix scripts
    uv run ruff format scripts
    uv run ty check scripts

# --- build ------------------------------------------------------------------------------

# Build the sanitised site into dist/public, then scan it for private values.
[group('build')]
build-public:
    uv run scripts/build.py

# Build the full copy with booking details into dist/private. Never published.
[group('build')]
build-private:
    uv run scripts/build.py --private

# Scan dist/public for any value from private/private.json. Fails on a leak.
[group('build')]
check-public:
    uv run scripts/build.py --check

# Redraw the home screen icons from scripts/icon.html.
[group('build')]
make-icons:
    "{{chrome}}" --headless --hide-scrollbars --window-size=180,180 --screenshot=app/icon-180.png scripts/icon.html
    "{{chrome}}" --headless --hide-scrollbars --window-size=512,512 --screenshot=app/icon-512.png scripts/icon.html

# --- preview ----------------------------------------------------------------------------

# Live-reload the private build at localhost:8028. Rebuilds on every save. No offline cache.
[group('preview')]
dev-private:
    uv run scripts/dev.py

# Live-reload the private build on your phone too. Same wifi only; private data goes over plain HTTP.
[group('preview')]
dev-private-phone:
    uv run scripts/dev.py --lan

# Live-reload the sanitised build at localhost:8028.
[group('preview')]
dev-public:
    uv run scripts/dev.py --public

# Build and serve the sanitised site at localhost:8026.
[group('preview')]
serve-public: build-public
    uv run python -m http.server {{port}} --bind 127.0.0.1 --directory dist/public

# Build and serve the private copy at localhost:8026. This machine only.
[group('preview')]
serve-private: build-private
    uv run python -m http.server {{port}} --bind 127.0.0.1 --directory dist/private

# --- publish: the sanitised site for friends --------------------------------------------

# One-time: create the public GitHub repo and push main. The repo holds no private data.
[group('publish')]
create-github-repo:
    gh repo create china-trip-2026 --public --source . --remote origin --push

# Publish dist/public to the gh-pages branch. Rebuilds and leak-checks first.
[group('publish')]
publish-public: build-public
    #!/usr/bin/env bash
    set -euo pipefail
    remote=$(git remote get-url origin)
    cd dist/public
    rm -rf .git
    git init -q -b gh-pages
    git add -A
    git commit -q -m "publish: build $(cat build-id.txt)"
    git push -f "$remote" gh-pages
    rm -rf .git

# One-time, after the first publish: serve the gh-pages branch with GitHub Pages.
[group('publish')]
enable-github-pages:
    gh api -X POST "repos/{owner}/{repo}/pages" -f "source[branch]=gh-pages" -f "source[path]=/"

# Print the address of the published site.
[group('publish')]
show-site-url:
    @gh api "repos/{owner}/{repo}/pages" --jq .html_url
