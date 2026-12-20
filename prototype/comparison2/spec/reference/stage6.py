"""Reference of the service at stage 6 (the specification after change 6; stage 0 = before any change)."""
from core import Service

STAGE = 6


def new_service(fake):
    return Service(STAGE, fake)
