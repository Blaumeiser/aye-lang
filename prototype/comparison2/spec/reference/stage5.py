"""Reference of the service at stage 5 (the specification after change 5; stage 0 = before any change)."""
from core import Service

STAGE = 5


def new_service(fake):
    return Service(STAGE, fake)
