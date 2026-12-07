"""
Cliente Capsula
"""
# NÃO importar main_cli aqui para evitar circular import
# O main_cli é importado diretamente pelo entry point do setup.py
from .capsula_client import CapsulaClient

__all__ = ['CapsulaClient']