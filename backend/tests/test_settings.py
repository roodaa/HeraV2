"""Tests de la configuration lue depuis les variables d'environnement."""

from app.config.settings import Settings


def test_cors_origins_from_comma_separated_env(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://hera.example.fr, http://localhost:3000")

    assert Settings().cors_origins == ["https://hera.example.fr", "http://localhost:3000"]


def test_cors_origins_single_value(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://hera.example.fr")

    assert Settings().cors_origins == ["https://hera.example.fr"]
