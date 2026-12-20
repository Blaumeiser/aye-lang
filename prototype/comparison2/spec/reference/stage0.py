"""Reference of the service at stage 0 (the specification after change 0; stage 0 = before any change)."""
from core import Service

STAGE = 0


def new_service(fake):
    return Service(STAGE, fake)
