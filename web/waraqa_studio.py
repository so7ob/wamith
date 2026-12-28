"""Compatibility entry point for the modular local studio."""

if __package__:
    from .main import create_demo, launch, main
else:
    from main import create_demo, launch, main

__all__ = ["create_demo", "launch", "main"]

if __name__ == "__main__":
    main()
