"""Reference of the service at stage 2 (the specification after change 2; stage 0 = SPEC.md as it is)."""
from core import Service

STAGE = 2


def new_service(fake):
    return Service(STAGE, fake)
