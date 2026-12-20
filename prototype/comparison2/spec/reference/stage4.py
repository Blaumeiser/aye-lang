"""Reference of the service at stage 4 (the specification after change 4; stage 0 = before any change)."""
from core import Service

STAGE = 4


def new_service(fake):
    return Service(STAGE, fake)
