#!/bin/sh
set -e

echo "[Desenho Vivo AR] Aplicando migrações Alembic..."
alembic upgrade head

echo "[Desenho Vivo AR] Inicializando API..."
exec "$@"
