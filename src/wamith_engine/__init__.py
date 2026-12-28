"""Wamith public API. Importing this module opens no files or connections."""

__version__ = "0.1.0"


def recognize_page(
    source, *, page=1, model="baseline", profile="quality", mode="auto", models=None
):
    from .reader import Engine

    return Engine(models).recognize_page(
        source, page=page, model=model, profile=profile, mode=mode
    )


def __getattr__(name):
    if name == "Engine":
        from .reader import Engine

        return Engine
    raise AttributeError(name)
