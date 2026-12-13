"""Acceso a la tabla DynamoDB."""
from functools import lru_cache

import boto3

from app.config import get_settings


@lru_cache
def get_table():
    """Tabla de la aplicación. Se crea al primer uso para reutilizarla entre invocaciones."""
    settings = get_settings()
    if not settings.table_name:
        raise RuntimeError("La variable de entorno TABLE_NAME no está definida")
    return boto3.resource("dynamodb").Table(settings.table_name)
