# Medical Report Intelligence

An in-progress full-stack application for making medical reports easier to understand.

## Current status

This project is currently a scaffold and is still in progress. It does not yet provide report upload, extraction or summaries.

- React 19 + Vite frontend
- FastAPI backend with a health endpoint
- psycopg2 / PostgreSQL database driver
- Docker Compose setup for local development

## Tech stack

- React 19
- Vite
- FastAPI
- Python
- PostgreSQL (via psycopg2)
- Docker Compose

## Repository structure

```text
frontend/           React + Vite frontend
backend/            FastAPI backend
docker-compose.yml  Local services configuration
```

## Running locally

```bash
docker compose up --build
```

## Roadmap

- Medical report upload
- Text and data extraction from uploaded reports
- Structured, easy-to-read report summaries
