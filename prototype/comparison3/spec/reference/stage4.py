"""Reference of the service at stage 4 (the specification after change 4; stage 0 = SPEC.md as it is)."""
from core import Service

STAGE = 4


def new_service(fake):
    return Service(STAGE, fake)
