FROM node:24-alpine AS frontend
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home campus
RUN python -c "from urllib.request import urlretrieve; urlretrieve('https://truststore.pki.rds.amazonaws.com/ap-southeast-2/ap-southeast-2-bundle.pem', '/srv/rds.pem')"
COPY server.py migrate.py schema.sql ./
COPY --from=frontend /web/dist ./dist
USER campus
EXPOSE 8080
CMD ["gunicorn", "--bind=0.0.0.0:8080", "--workers=1", "--threads=5", "server:app"]
