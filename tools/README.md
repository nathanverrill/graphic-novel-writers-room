# Sprint tools: shared code

The eight sprint tools (riff, spine, nemesis, canon, forge, station, easel, persona) each
deploy to Cloud Run from their own folder (`gcloud run deploy --source <tool>/`), so each
folder carries its own copy of `store.py`. `tools/store.py` is the one to edit:

    scripts/sync_tools.sh          # copy tools/store.py into every tool
    python -m pytest tests/test_tools.py   # fails if any copy differs

Run all eight locally, each on its own port (8101-8108), state in `<tool>/data/`:

    docker compose -f tools.compose.yml up -d --build
