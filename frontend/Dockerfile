FROM nginx:1.27-alpine

# Static site
COPY index.html style.css app.js /usr/share/nginx/html/

# Reverse-proxy config (serves site + proxies /api to the backend)
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
