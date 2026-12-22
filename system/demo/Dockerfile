# Static demo of the dashboard with saved results. Built by tools/build_demo.py.
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY start.sh /start.sh
COPY site /srv
ENV PORT=3000
EXPOSE 3000
CMD ["sh", "/start.sh"]
