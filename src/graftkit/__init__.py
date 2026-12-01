"""The graftkit package."""

from importlib.metadata import version

from .greeting import greet

__version__ = version("graftkit")

__all__ = ["__version__", "greet"]
