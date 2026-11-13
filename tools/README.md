# The tools

Sheets and the Art Department (reached through the app at `/sheets` and `/art`), and the eight
sprint tools (riff, spine, nemesis, canon, forge, station, easel, persona), each on
127.0.0.1:8101-8108. All run from `tools/compose.yml`, built from this folder:

    docker compose -f tools/compose.yml up -d --build

None holds an API key or mounts a world. They read worlds and call models through the app
(`ROOM_URL`, app/routes/gateway.py), on a world's own key: Sheets and Art with
`sheets/sheets.py`'s `Endpoint`, the sprint tools with `room.py`. The sprint tools share
`store.py` (their state, in the bucket `tool-<name>`) and `room.py`; each image copies both.
Sheets and Art keep a working folder in their bucket with `filesync.py`. All storage is boto3
alone, any S3 store by config (`S3_ENDPOINT` and the rest, in tools/compose.yml).
