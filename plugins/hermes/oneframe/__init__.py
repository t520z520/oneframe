"""Hermes provider registration. Importing the plugin never starts a display."""

from .provider import OneFrameProvider


def register(ctx):
    ctx.register_computer_use_provider(OneFrameProvider())
