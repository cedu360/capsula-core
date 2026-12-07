from setuptools import setup, find_packages

setup(
    name="capsula",
    version="13.1",
    packages=find_packages(include=["capsula", "capsula.*"]),
    python_requires=">=3.10",
    entry_points={
        "console_scripts": [
            "capsula=capsula.client.capsula_cli:main_cli",
        ]
    },
)