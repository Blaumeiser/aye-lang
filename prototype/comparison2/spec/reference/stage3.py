"""Reference of the service at stage 3 (the specification after change 3; stage 0 = before any change)."""
from core import Service

STAGE = 3


def new_service(fake):
    return Service(STAGE, fake)
