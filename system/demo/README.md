# TVD demo

Read-only dashboard with saved results. No upload, no processing, no database.
**Keep this repository private:** the footage is for research use and may not be redistributed.

Deploy settings:
- Builder: Dockerfile
- Health check path: `/healthz` (`/` answers 401 without the password)
- Environment variables: `DEMO_PASSWORD` (required), `DEMO_USER` (optional, default `demo`)

Run locally: `docker build -t tvd-demo . && docker run --rm -p 3000:3000 -e DEMO_PASSWORD=... tvd-demo`
