"""Gunicorn configuration for handling ~1000 req/s.

Run:
    gunicorn -c gunicorn.conf.py wsgi:app

Scalability notes
-----------------
* workers  = 2 * CPU_count + 1  — saturates every core for CPU-bound work
* worker_class = "gthread"      — threads handle I/O wait concurrently per worker
* threads  = 4                  — each worker can handle 4 concurrent requests
* Total concurrent capacity ≈ workers × threads

For true 1 000 req/s at low latency swap SQLite for PostgreSQL and point
DATABASE_URL at a pooled connection string (PgBouncer or SQLAlchemy pool).
"""
import multiprocessing
import os

bind = os.environ.get('GUNICORN_BIND', '0.0.0.0:5000')
workers = multiprocessing.cpu_count() * 2 + 1
worker_class = 'gthread'
threads = 4
worker_connections = 1000

timeout = 30
keepalive = 5
max_requests = 1000        # recycle workers to prevent memory leaks
max_requests_jitter = 100  # randomise recycling so all workers don't restart simultaneously

preload_app = True         # load the app once in the master — saves memory via COW

os.makedirs('logs', exist_ok=True)
accesslog = 'logs/access.log'
errorlog = 'logs/error.log'
loglevel = 'info'

forwarded_allow_ips = '*'  # trust X-Forwarded-For from any upstream proxy
