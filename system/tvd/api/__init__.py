"""Web server (SDD S7).

main.py       the FastAPI app: mounts the two routers below and the built dashboard
jobs.py       upload a video, list jobs, fetch results
job_store.py  the job queue, its single worker, job.json on disk
review.py     review queue, decisions, export, statistics
"""
