#!/usr/bin/env python3
"""
Capsula CLI Entry Point
Este arquivo existe APENAS para expor capsula.client.capsula_cli
como módulo oficial: python -m capsula.cli
"""

from capsula.client.capsula_cli import main_cli

def main():
    main_cli()

if __name__ == "__main__":
    main()