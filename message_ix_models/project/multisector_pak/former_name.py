"""The command ``mix-models nest-pak``, the former name of ``multisector-pak``."""

from copy import copy

import click

from .cli import cli as _cli


@click.pass_context
def _callback(ctx, *args, **kwargs):
    click.echo("nest-pak is now called multisector-pak; please use the new name.", err=True)
    return _cli.callback(*args, **kwargs)


cli = copy(_cli)
cli.name = "nest-pak"
cli.hidden = True
cli.callback = _callback
